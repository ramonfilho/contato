"""O laço do PNCP: a função Lambda que o relógio da AWS (EventBridge Scheduler) chama de N em N minutos.

Entrada: o cursor de cada modalidade, guardado no armazém (S3) em estado/pncp_<rota>_<modalidade>.json, e a consulta
do PNCP do dia de hoje. O cursor diz em que página a leitura anterior parou, o piso (a hora do primeiro item daquela
página) e quais itens daquela página já foram vistos.
O que acontece:
1- a leitura recomeça na página do cursor, porque a lista do dia vem em ordem crescente de hora (medido em 13/11/2026)
   e o que é novo aparece no fim. Quando o primeiro item dessa página é desconhecido e mais novo que o piso, a lista
   andou (na rota atualizacao, uma compra alterada vai para o fim) e a leitura recua página por página até achar item
   conhecido ou mais velho que o piso.
2- item novo é o que está no piso ou depois dele e não está na lista de vistos. A chave é o número de controle mais a
   hora, então a mesma compra alterada conta como nova na rota atualizacao.
3- os itens novos vão para o arquivo bruto com a data, as compras com proposta ainda aberta viram o evento
   compra.aberta no barramento, cada item novo vira uma linha da tabela compra no banco do contato (compra.py, pela
   Lambda banco, desde 16/11/2026), e só depois o cursor é gravado. Se a função cair no meio, a rodada seguinte lê de
   novo, e o evento e a linha saem repetidos em vez de se perder (entrega de pelo menos uma vez, e a linha repetida só
   atualiza a mesma compra).
4- ontem e anteontem continuam abertos (DIAS_ABERTOS): cada rodada lê o fim da lista de hoje e depois o fim das listas
   de ontem e de anteontem, cada dia com o seu cursor, porque o PNCP entrega o fim da lista de um dia depois da
   meia-noite (medido em 08/12/2026: em 11 de 15 dias úteis, de 30% a 81% das dispensas do dia). O arquivo de estado
   guarda o cursor de hoje no nível de cima, como sempre guardou, e os cursores dos dias abertos em "abertos".
5- a leitura para quando acaba a lista, quando chega ao teto de páginas ou quando o tempo da função está no fim, e a
   rodada seguinte continua de onde esta parou.
Saída: uma linha de JSON no log por modalidade, com páginas lidas, itens novos, compras abertas, eventos enviados,
compras gravadas no banco e o atraso da fonte (agora menos a hora do item mais novo que o PNCP mostrou). Erro do PNCP
ou da Lambda banco não mexe no cursor e faz a função terminar com erro, para o alarme do CloudWatch contar.

O que este laço não cobre: item que entra com hora mais velha que o piso, e os dias em que o laço ficou parado. A
varredura diária (fluxos/carga_diaria.yaml) relê o dia inteiro e fecha esses buracos.
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from carga_mapa import armazem as arm
from carga_mapa import compra, evento, pncp

# A função para de pedir página quando faltam 25 s, que cobrem um pedido de 4 s, o S3, o barramento e a gravação no
# banco (a Lambda banco fria, dentro da VPC, e um lote de 100 compras por chamada).
MARGEM_MS = 25_000


@dataclass(frozen=True)
class Config:
    rota: str = "publicacao"
    modalidades: tuple[int, ...] = (8,)  # 8 é dispensa, a compra com janela de 3 dias úteis
    uf: str | None = None  # None é o Brasil inteiro (Ramon, 13/11/2026: "5.1- é Brasil.")
    barramento: str = "default"
    balde: str = ""
    paginas_max: int = 12
    funcao_banco: str = ""  # a Lambda banco do contato que grava as compras, e vazio não grava


def config_do_ambiente(ambiente: Mapping[str, str] = os.environ) -> Config:
    modalidades = tuple(int(m) for m in ambiente.get("CARGA_MODALIDADES", "8").split(",") if m.strip())
    return Config(
        rota=ambiente.get("CARGA_ROTA", "publicacao"),
        modalidades=modalidades or (8,),
        uf=ambiente.get("CARGA_UF") or None,
        barramento=ambiente.get("CARGA_BARRAMENTO", "default"),
        balde=ambiente.get("CARGA_BALDE", ""),
        paginas_max=int(ambiente.get("CARGA_PAGINAS_MAX", "12")),
        funcao_banco=ambiente.get("CARGA_FUNCAO_BANCO", ""),
    )


def _chave(item: dict, campo: str) -> tuple[str, str]:
    return str(item.get("numeroControlePNCP")), str(item.get(campo) or "")


def ler_novos(cliente: pncp.Cliente, rota: str, dia: str, modalidade: int, cursor: dict | None, *,
              uf: str | None = None, paginas_max: int = 12, tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """Lê o fim da lista do dia e devolve {'novos', 'cursor', 'fim', 'paginas', 'mais_nova'}."""
    campo = pncp.CAMPO_HORA[rota]
    mesmo_dia = bool(cursor) and cursor.get("dia") == dia
    vistos = {tuple(par) for par in cursor.get("vistos", [])} if mesmo_dia else set()
    piso = cursor.get("piso") if mesmo_dia else None
    lidas: dict[int, pncp.Pagina] = {}

    def pega(numero: int) -> pncp.Pagina:
        if numero not in lidas:
            lidas[numero] = cliente.pagina(rota, dia, modalidade, numero, uf)
        return lidas[numero]

    def pode_mais() -> bool:
        return len(lidas) < paginas_max and tem_tempo()

    def precisa_recuar(pagina: pncp.Pagina) -> bool:
        if not pagina.itens:
            return True  # a página do cursor ficou depois do fim da lista (o PNCP responde 204)
        if piso is None:
            return False
        primeiro = _chave(pagina.itens[0], campo)
        return primeiro not in vistos and primeiro[1] >= piso

    inicio = int(cursor.get("pagina") or 1) if mesmo_dia else 1
    pagina = pega(inicio)
    if pagina.total_paginas and inicio > pagina.total_paginas:  # a lista encolheu
        inicio = pagina.total_paginas
        pagina = pega(inicio)
    while inicio > 1 and pode_mais() and precisa_recuar(pagina):
        inicio -= 1
        pagina = pega(inicio)

    novos: list[dict] = []
    desta_rodada: set[tuple[str, str]] = set()
    numero = inicio
    while True:
        pagina = pega(numero)
        for item in pagina.itens:
            chave = _chave(item, campo)
            if chave in vistos or chave in desta_rodada or (piso is not None and chave[1] < piso):
                continue
            desta_rodada.add(chave)
            novos.append(item)
        fim = numero >= pagina.total_paginas
        if fim or not pode_mais():
            break
        numero += 1

    chaves_ultima = [_chave(item, campo) for item in pagina.itens]
    if pagina.itens:
        cursor_novo = {"dia": dia, "pagina": numero, "piso": chaves_ultima[0][1], "vistos": [list(c) for c in chaves_ultima]}
    elif mesmo_dia:
        cursor_novo = dict(cursor)  # página vazia no meio do dia: o cursor fica onde estava
    else:
        cursor_novo = {"dia": dia, "pagina": 1, "piso": None, "vistos": []}
    return {
        "novos": novos,
        "cursor": cursor_novo,
        "fim": fim,
        "paginas": len(lidas),
        "mais_nova": chaves_ultima[-1][1] if chaves_ultima else None,
    }


def _atraso_s(mais_nova: str | None, agora: datetime) -> int | None:
    if not mais_nova:
        return None
    try:
        return int((agora - datetime.fromisoformat(mais_nova[:19])).total_seconds())
    except ValueError:
        return None


# Quantos dias para trás continuam abertos, além de hoje: ontem e anteontem. O PNCP entrega o fim da lista de um dia
# depois da meia-noite, e a leitura que fechava o dia na primeira rodada depois da meia-noite perdia esse fim.
DIAS_ABERTOS = 2


def dias_da_rodada(agora: datetime) -> list[str]:
    """Hoje primeiro, depois ontem e anteontem, porque a compra de hoje é a que ainda aceita proposta."""
    return [(agora - timedelta(days=n)).strftime("%Y%m%d") for n in range(DIAS_ABERTOS + 1)]


def _cursores(estado: dict | None, dias: list[str]) -> dict[str, dict]:
    """Um cursor por dia desta rodada. O estado antigo, de um cursor só, vale como o cursor do dia que ele traz."""
    if not estado:
        return {}
    guardados = dict(estado.get("abertos") or {})
    if estado.get("dia"):
        guardados[estado["dia"]] = {k: v for k, v in estado.items() if k != "abertos"}
    return {dia: cursor for dia, cursor in guardados.items() if dia in dias}


def _estado(cursores: dict[str, dict], hoje: str) -> dict:
    """O cursor de hoje no nível de cima, como o arquivo sempre guardou, e os dos dias abertos em 'abertos'."""
    estado = dict(cursores.get(hoje) or {})
    abertos = {dia: cursores[dia] for dia in sorted(cursores) if dia != hoje}
    if abertos:
        estado["abertos"] = abertos
    return estado


def rodar_modalidade(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                     tem_tempo: Callable[[], bool] = lambda: True, gravador=None) -> dict:
    """Uma modalidade: lê, guarda o bruto, publica os eventos, grava as compras no banco e grava o cursor, nessa ordem.

    A rodada lê hoje, ontem e anteontem, cada dia a partir do seu cursor, e o teto de páginas vale para os três juntos.
    Sem gravador (a rodada local e a configuração sem CARGA_FUNCAO_BANCO), nada vai para o banco."""
    campo = pncp.CAMPO_HORA[cfg.rota]
    chave_e = arm.chave_estado(cfg.rota, modalidade)
    hoje = agora.strftime("%Y%m%d")
    dias = dias_da_rodada(agora)
    cursores = _cursores(arm.ler_json(armazem, chave_e), dias)
    resumo = {"rota": cfg.rota, "modalidade": modalidade, "paginas": 0, "novos": 0, "abertas": 0, "eventos": 0,
              "falhas": 0, "gravadas": 0, "atraso_fonte_s": None, "dia": hoje, "dias": [], "fim": False}
    for dia in dias:
        if resumo["dias"] and (resumo["paginas"] >= cfg.paginas_max or not tem_tempo()):
            break  # o teto chegou antes deste dia: a rodada seguinte continua daqui
        cursor = cursores.get(dia)
        lido = ler_novos(cliente, cfg.rota, dia, modalidade, cursor, uf=cfg.uf,
                         paginas_max=cfg.paginas_max - resumo["paginas"], tem_tempo=tem_tempo)
        resumo["dias"].append(dia)
        resumo["paginas"] += lido["paginas"]
        resumo["novos"] += len(lido["novos"])
        if lido["novos"]:
            pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": cfg.rota, "dia": dia,
                      "modalidade": modalidade, "itens": lido["novos"]}
            armazem.gravar(arm.chave_bruta(cfg.rota, dia, modalidade, agora, lido["cursor"]["pagina"]),
                           json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
            lista = evento.entradas(lido["novos"], cfg.barramento, agora, campo)
            resumo["abertas"] += len(lista)
            if lista:
                publicado = evento.publicar(publicador, lista)
                resumo["eventos"] += publicado["enviados"]
                resumo["falhas"] += publicado["falhas"]
            if gravador is not None:
                resumo["gravadas"] += gravador.gravar(compra.linhas(lido["novos"], campo))
        if lido["cursor"] != cursor:
            cursores[dia] = lido["cursor"]
            arm.gravar_json(armazem, chave_e, _estado(cursores, hoje))
        if dia == hoje:
            resumo["atraso_fonte_s"] = _atraso_s(lido["mais_nova"], agora)
        if not lido["fim"]:
            break  # a lista deste dia não acabou: a rodada seguinte continua daqui
    else:
        resumo["fim"] = True  # as listas de hoje, de ontem e de anteontem foram lidas até o fim
    return resumo


def rodar(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
          tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print,
          gravador=None) -> dict:
    """Todas as modalidades da configuração. Devolve {'modalidades': [...], 'erros': [...], 'pedidos': n}."""
    resumos: list[dict] = []
    erros: list[str] = []
    for modalidade in cfg.modalidades:
        if not tem_tempo():
            erros.append(f"modalidade {modalidade}: sem tempo nesta rodada")
            continue
        try:
            resumo = rodar_modalidade(cfg, modalidade, cliente, armazem, publicador, agora, tem_tempo, gravador)
        except (pncp.FonteFora, compra.CompraNaoGravada) as erro:
            erros.append(str(erro))
            registrar(json.dumps({"laco": "pncp", "modalidade": modalidade, "erro": str(erro)}, ensure_ascii=False))
            continue
        if resumo["falhas"]:
            erros.append(f"modalidade {modalidade}: o barramento recusou {resumo['falhas']} eventos")
        resumos.append(resumo)
        registrar(json.dumps({"laco": "pncp", **resumo}, ensure_ascii=False))
    return {"modalidades": resumos, "erros": erros, "pedidos": cliente.pedidos}


def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda. As peças da nuvem (S3 e EventBridge) nascem aqui, do ambiente."""
    import boto3  # só existe na nuvem e na imagem

    cfg = config_do_ambiente()
    if not cfg.balde:
        raise RuntimeError("falta a variavel CARGA_BALDE com o nome do bucket")

    def tem_tempo() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > MARGEM_MS

    gravador = compra.GravadorLambda(boto3.client("lambda"), cfg.funcao_banco) if cfg.funcao_banco else None
    resultado = rodar(cfg, pncp.Cliente(), arm.ArmazemS3(cfg.balde), boto3.client("events"), evento.agora_brasilia(),
                      tem_tempo, gravador=gravador)
    if resultado["erros"]:
        print(json.dumps({"laco": "pncp", "erros": resultado["erros"]}, ensure_ascii=False), file=sys.stderr, flush=True)
        raise RuntimeError("; ".join(resultado["erros"]))
    return resultado


def reconciliar(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime, dia: str,
                tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print) -> dict:
    """A reserva diária: relê o dia inteiro pela rota atualizacao, sem cursor, e guarda tudo no bruto.

    A compra que ainda aceita proposta vira evento de novo, e quem ouve descarta a repetida pela chave."""
    resumos: list[dict] = []
    for modalidade in cfg.modalidades:
        lido = ler_novos(cliente, "atualizacao", dia, modalidade, None, uf=cfg.uf, paginas_max=cfg.paginas_max,
                         tem_tempo=tem_tempo)
        if lido["novos"]:
            pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": "atualizacao_dia", "dia": dia,
                      "modalidade": modalidade, "itens": lido["novos"]}
            armazem.gravar(arm.chave_bruta("atualizacao_dia", dia, modalidade, agora, lido["cursor"]["pagina"]),
                           json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
        lista = evento.entradas(lido["novos"], cfg.barramento, agora, pncp.CAMPO_HORA["atualizacao"])
        publicado = evento.publicar(publicador, lista) if lista else {"enviados": 0, "falhas": 0}
        resumo = {"reconciliacao": "pncp", "dia": dia, "modalidade": modalidade, "paginas": lido["paginas"],
                  "itens": len(lido["novos"]), "abertas": len(lista), "eventos": publicado["enviados"],
                  "falhas": publicado["falhas"], "fim": lido["fim"]}
        registrar(json.dumps(resumo, ensure_ascii=False))
        resumos.append(resumo)
    return {"modalidades": resumos, "pedidos": cliente.pedidos}


def handler_reconciliacao(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda da reserva diária. Lê o dia de ontem, ou o dia AAAAMMDD que vier em {"dia": ...}."""
    import boto3  # só existe na nuvem e na imagem

    cfg = replace(config_do_ambiente(), paginas_max=int(os.environ.get("CARGA_PAGINAS_MAX_DIA", "250")))
    agora = evento.agora_brasilia()
    pedido = evento_aws.get("dia") if isinstance(evento_aws, dict) else None
    dia = str(pedido) if pedido else (agora - timedelta(days=1)).strftime("%Y%m%d")

    def tem_tempo() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > MARGEM_MS

    resultado = reconciliar(cfg, pncp.Cliente(), arm.ArmazemS3(cfg.balde), boto3.client("events"), agora, dia, tem_tempo)
    incompletas = [r["modalidade"] for r in resultado["modalidades"] if not r["fim"] or r["falhas"]]
    if incompletas:
        raise RuntimeError(f"reconciliacao do dia {dia} incompleta nas modalidades {incompletas}")
    return resultado


def main(argv: list[str] | None = None) -> int:
    """Rodada local de leitura, sem AWS: python3 -m carga_mapa.laco <pasta> [paginas_max]. Lê o PNCP de verdade,
    guarda o bruto e o cursor na pasta e mostra os eventos e as compras que sairiam, sem mandar nada a lugar nenhum."""
    argumentos = sys.argv[1:] if argv is None else argv
    if not argumentos:
        print("uso: python3 -m carga_mapa.laco <pasta de saida> [paginas_max]", file=sys.stderr)
        return 2
    cfg = config_do_ambiente({**os.environ, "CARGA_PAGINAS_MAX": argumentos[1] if len(argumentos) > 1 else "3"})
    publicador = evento.PublicadorMemoria()
    gravador = compra.GravadorMemoria()
    resultado = rodar(cfg, pncp.Cliente(), arm.ArmazemPasta(argumentos[0]), publicador, evento.agora_brasilia(),
                      gravador=gravador)
    print(json.dumps({"pedidos": resultado["pedidos"], "erros": resultado["erros"],
                      "eventos_que_sairiam": len(publicador.entradas),
                      "compras_que_seriam_gravadas": len(gravador.linhas)}, ensure_ascii=False))
    return 1 if resultado["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
