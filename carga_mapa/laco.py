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
6- com a chave CARGA_GRAVA_PUBLICACAO ligada (08/12/2026), cada item novo vira também uma linha da tabela única
   publicacao (publicacao.py, migração 0006 do contato), em paralelo com a tabela compra, e cada dia lido ganha a sua
   linha no registro de leitura: quantas compras o PNCP disse ter no dia e quantas o banco tem.
7- com a mesma chave, depois de ler os três dias abertos até o fim, a rodada confere no registro os dias fechados dos
   últimos 30 dias (reler_incompletos). O dia sem linha no registro, ou com menos de 98% do total do PNCP no banco, é
   relido do começo, do mais novo para o mais velho, em lotes de 10 páginas, até o teto de páginas da releitura ou o
   fim do tempo da rodada. Cada lote passa pelo mesmo caminho do item 3 e guarda o seu cursor, então a rodada seguinte
   continua de onde esta parou. O dia relido até o fim que continua abaixo espera 24 horas pela releitura seguinte, e
   o dia que continua abaixo dois dias depois de entrar na releitura vira o evento leitura.incompleta, que a regra do
   barramento manda ao tópico de alerta por e-mail, uma vez por dia.
8- com a chave CARGA_GRAVA_CONTRATOS ligada junto com a do item 6 (08/12/2026), a rodada lê também a lista de contratos
   do PNCP, depois de todo o trabalho das compras e só com o tempo que sobrou. O contrato não tem proposta aberta,
   então ele não é lido nos dias abertos: o dia entra na conferência quando fecha, e a conferência dos contratos olha
   365 dias para trás, do mais novo para o mais velho (é assim que os 12 meses passados entram). O mecanismo é o do
   item 7, com a mesma regra de 98%, a mesma espera de 24 horas e o mesmo alerta, e muda o que a Lista diz: a rota, o
   nome no registro (contrato), o teto de páginas por rodada (CARGA_PAGINAS_CONTRATOS) e o destino, que é só o arquivo
   bruto e a tabela publicacao, com a etapa contrato. A leitura de contratos só pede página com mais de 150 s de
   tempo na função, porque um pedido dessa lista leva até 119 s no pior caso.
Saída: uma linha de JSON no log por modalidade, com páginas lidas, itens novos, compras abertas, eventos enviados,
compras gravadas no banco, o atraso da fonte (agora menos a hora do item mais novo que o PNCP mostrou) e, quando a
releitura rodou, o resumo dela em "releitura". Erro do PNCP ou da Lambda banco não mexe no cursor e faz a função
terminar com erro, para o alarme do CloudWatch contar. O PNCP fora no meio da releitura só para a releitura.

O que este laço não cobre: o dia de compras fechado há mais de 30 dias e o dia de contratos fechado há mais de 365.
A reserva diária (reconciliar, chamada por fluxos/carga_diaria.yaml) relê o dia anterior pela rota atualizacao e guarda
só o arquivo bruto, sem gravar no banco. O contrato que muda depois de lido também fica de fora: a prorrogação não
devolve o contrato à lista do dia em que ele foi publicado, e só aparece na lista por data de atualização, que este
laço não lê (medido em 08/12/2026, em O_QUE_EXISTE.md).
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from carga_mapa import armazem as arm
from carga_mapa import compra, evento, pncp, publicacao

# A função para de pedir página quando faltam 120 s, ou um quinto do tempo dela quando ela tem menos de 10 minutos. Um
# pedido ao PNCP leva até 108 s no pior caso (três tentativas de 30 s com esperas de 6 e 12 s, pncp.py), e a margem de
# 25 s de antes era menor que o tempo de uma página lenta do Portal.
MARGEM_MS = 120_000


def margem_ms(contexto: object) -> int:
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    return MARGEM_MS if restante is None else min(MARGEM_MS, restante() // 5)


@dataclass(frozen=True)
class Config:
    rota: str = "publicacao"
    modalidades: tuple[int, ...] = (8,)  # 8 é dispensa, a compra com janela de 3 dias úteis
    uf: str | None = None  # None é o Brasil inteiro (Ramon, 13/11/2026: "5.1- é Brasil.")
    barramento: str = "default"
    balde: str = ""
    paginas_max: int = 12
    funcao_banco: str = ""  # a Lambda banco do contato que grava as compras, e vazio não grava
    grava_publicacao: bool = False  # liga a tabela publicacao, o registro de leitura e a releitura dos dias incompletos
    paginas_releitura: int = 30  # o teto de páginas da releitura por rodada, além do tempo da função
    grava_contratos: bool = False  # liga a leitura da lista de contratos, e só vale junto com grava_publicacao
    paginas_contratos: int = 10  # a fatia de contratos por rodada: 10 páginas de 500 são até 5.000 contratos
    grava_marca: bool = True  # desligada, a Lambda banco grava a publicação sem a marca de produto (migração 0008)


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
        grava_publicacao=ambiente.get("CARGA_GRAVA_PUBLICACAO", "") == "1",
        paginas_releitura=int(ambiente.get("CARGA_PAGINAS_RELEITURA", "30")),
        grava_contratos=ambiente.get("CARGA_GRAVA_CONTRATOS", "") == "1",
        paginas_contratos=int(ambiente.get("CARGA_PAGINAS_CONTRATOS", "10")),
        # A marca só desliga com o "0" escrito. Sem a variável ela fica ligada, porque a falha dela nunca impede a
        # gravação da publicação, e o pedido à Lambda banco só muda quando a chave está desligada.
        grava_marca=ambiente.get("CARGA_GRAVA_MARCA", "1") != "0",
    )


def _chave(item: dict, campo: str) -> tuple[str, str]:
    return str(item.get("numeroControlePNCP")), str(item.get(campo) or "")


def ler_novos(cliente: pncp.Cliente, rota: str, dia: str, modalidade: int, cursor: dict | None, *,
              uf: str | None = None, paginas_max: int = 12, tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """Lê o fim da lista do dia e devolve {'novos', 'cursor', 'fim', 'paginas', 'mais_nova', 'total'}.

    O total é quantos registros o PNCP disse ter no dia. Ele vem nulo quando o dia já tinha itens vistos e o PNCP
    devolveu só página vazia, porque aí a resposta não diz nada sobre o tamanho da lista."""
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
    totais = [lida.total_registros for lida in lidas.values() if lida.itens]
    return {
        "novos": novos,
        "cursor": cursor_novo,
        "fim": fim,
        "paginas": len(lidas),
        "mais_nova": chaves_ultima[-1][1] if chaves_ultima else None,
        "total": max(totais) if totais else (None if vistos else 0),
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

# A conferência dos dias fechados (08/12/2026). A rodada olha o registro de leitura dos últimos 30 dias, e o dia conta
# como completo quando o banco tem pelo menos 98% do total que o PNCP disse ter. O corte de 98% sai de duas medições de
# 08/12/2026: o dia completo tem no banco o total do PNCP ou um pouco mais, e a compra que entra no meio da lista foi no
# máximo 1% do dia (28 de 2.787 em 26/11). O dia que continua abaixo dois dias depois de entrar na releitura vira alerta.
DIAS_CONFERIDOS = 30
MINIMO_GRAVADO_PCT = 98
DIAS_ATE_ALERTA = 2
HORAS_ENTRE_RELEITURAS = 24  # o dia relido até o fim que continua abaixo espera isto pela releitura seguinte
HORAS_ENTRE_ALERTAS = 24  # o mesmo dia não vira e-mail mais de uma vez neste intervalo
LOTE_RELEITURA = 10  # páginas por lote: cada lote é gravado e guarda o cursor antes do lote seguinte

# A lista de contratos (08/12/2026). A conferência dela olha 12 meses para trás (decisão 870 do Ramon: "A primeira
# versão lê 12 meses da lista de contratos"), e é por ela que o passado entra, sem script rodado à mão. O dia de semana
# teve de 7.918 a 9.709 contratos nos 6 dias medidos, que são 16 a 20 páginas de 500.
DIAS_CONFERIDOS_CONTRATOS = 365
# Um pedido da lista de contratos levou de 17 a 43 s na medição e leva até 119 s no pior caso (pncp.py). A leitura de
# contratos só pede página com mais do que isso de tempo na função, e os 30 s a mais são para gravar a página. Numa
# função de 120 s ela nunca roda, e numa de 600 s cabem perto de 10 páginas por rodada.
MARGEM_CONTRATOS_MS = 150_000


def dias_da_rodada(agora: datetime) -> list[str]:
    """Hoje primeiro, depois ontem e anteontem, porque a compra de hoje é a que ainda aceita proposta."""
    return [(agora - timedelta(days=n)).strftime("%Y%m%d") for n in range(DIAS_ABERTOS + 1)]


def dias_fechados(agora: datetime, conferidos: int = DIAS_CONFERIDOS) -> list[date]:
    """Os dias que saíram da janela aberta e ainda estão na conferência, do mais novo para o mais velho."""
    return [agora.date() - timedelta(days=n) for n in range(DIAS_ABERTOS + 1, conferidos + 1)]


@dataclass(frozen=True)
class Lista:
    """O que muda de uma lista do PNCP para a outra na conferência dos dias fechados (reler_incompletos)."""
    rota: str  # a rota do PNCP, uma das chaves de pncp.CAMPO_HORA
    modalidade: int  # a modalidade da lista, e 0 na lista de contratos, que não separa por modalidade
    nome: str  # o nome da lista no registro de leitura
    dias: int  # quantos dias para trás a conferência olha
    paginas: int  # o teto de páginas por rodada
    contratos: bool = False  # a lista de contratos grava só o bruto e a tabela publicacao, sem evento e sem compra


def lista_de_compras(cfg: Config, modalidade: int) -> Lista:
    return Lista(rota=cfg.rota, modalidade=modalidade, nome=publicacao.lista_de(modalidade), dias=DIAS_CONFERIDOS,
                 paginas=cfg.paginas_releitura)


def lista_de_contratos(cfg: Config) -> Lista:
    return Lista(rota=pncp.ROTA_CONTRATOS, modalidade=0, nome=publicacao.LISTA_CONTRATOS,
                 dias=DIAS_CONFERIDOS_CONTRATOS, paginas=cfg.paginas_contratos, contratos=True)


def completo(linha: dict | None) -> bool:
    """O dia do registro com pelo menos 98% do total da fonte no banco. Dia sem linha no registro não é completo."""
    if not linha:
        return False
    total = linha.get("total_fonte")
    return total is None or int(linha.get("total_gravado") or 0) * 100 >= int(total) * MINIMO_GRAVADO_PCT


def _momento(texto: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(texto)[:19])
    except ValueError:
        return None


def _ha_menos_de(marca: object, agora: datetime, horas: int) -> bool:
    momento = _momento(marca) if marca else None
    return momento is not None and agora - momento < timedelta(hours=horas)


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


def _despachar(cfg: Config, modalidade: int, dia: str, lido: dict, armazem, publicador, agora: datetime,
               gravador, banco, resumo: dict) -> None:
    """Os itens novos de um dia: o bruto, o evento, a tabela compra e a tabela publicacao, nessa ordem."""
    if not lido["novos"]:
        return
    campo = pncp.CAMPO_HORA[cfg.rota]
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
    if banco is not None:
        resumo["publicacoes"] += banco.gravar_publicacoes(publicacao.linhas(lido["novos"], campo))


def rodar_modalidade(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                     tem_tempo: Callable[[], bool] = lambda: True, gravador=None, banco=None) -> dict:
    """Uma modalidade: lê, guarda o bruto, publica os eventos, grava as compras no banco e grava o cursor, nessa ordem.

    A rodada lê hoje, ontem e anteontem, cada dia a partir do seu cursor, e o teto de páginas vale para os três juntos.
    Sem gravador (a rodada local e a configuração sem CARGA_FUNCAO_BANCO), nada vai para o banco. Com o banco (a chave
    CARGA_GRAVA_PUBLICACAO), cada item vai também para a tabela publicacao e cada dia lido vai para o registro de
    leitura, no fim da rodada."""
    chave_e = arm.chave_estado(cfg.rota, modalidade)
    hoje = agora.strftime("%Y%m%d")
    dias = dias_da_rodada(agora)
    cursores = _cursores(arm.ler_json(armazem, chave_e), dias)
    resumo = {"rota": cfg.rota, "modalidade": modalidade, "paginas": 0, "novos": 0, "abertas": 0, "eventos": 0,
              "falhas": 0, "gravadas": 0, "publicacoes": 0, "atraso_fonte_s": None, "dia": hoje, "dias": [],
              "fim": False}
    leituras: list[dict] = []
    for dia in dias:
        if resumo["dias"] and (resumo["paginas"] >= cfg.paginas_max or not tem_tempo()):
            break  # o teto chegou antes deste dia: a rodada seguinte continua daqui
        cursor = cursores.get(dia)
        lido = ler_novos(cliente, cfg.rota, dia, modalidade, cursor, uf=cfg.uf,
                         paginas_max=cfg.paginas_max - resumo["paginas"], tem_tempo=tem_tempo)
        resumo["dias"].append(dia)
        resumo["paginas"] += lido["paginas"]
        resumo["novos"] += len(lido["novos"])
        _despachar(cfg, modalidade, dia, lido, armazem, publicador, agora, gravador, banco, resumo)
        if lido["total"] is not None:
            leituras.append(publicacao.leitura(dia, modalidade, lido["total"]))
        if lido["cursor"] != cursor:
            cursores[dia] = lido["cursor"]
            arm.gravar_json(armazem, chave_e, _estado(cursores, hoje))
        if dia == hoje:
            resumo["atraso_fonte_s"] = _atraso_s(lido["mais_nova"], agora)
        if not lido["fim"]:
            break  # a lista deste dia não acabou: a rodada seguinte continua daqui
    else:
        resumo["fim"] = True  # as listas de hoje, de ontem e de anteontem foram lidas até o fim
    if banco is not None and leituras:
        banco.gravar_leituras(leituras)
    return resumo


def _despachar_contratos(cfg: Config, dia: str, lido: dict, armazem, agora: datetime, banco, resumo: dict) -> None:
    """Os contratos novos de um dia: o bruto e a tabela publicacao. Contrato não vira evento nem linha da tabela compra."""
    if not lido["novos"]:
        return
    rota = pncp.ROTA_CONTRATOS
    pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": rota, "dia": dia, "itens": lido["novos"]}
    armazem.gravar(arm.chave_bruta(rota, dia, 0, agora, lido["cursor"]["pagina"]),
                   json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
    resumo["publicacoes"] += banco.gravar_publicacoes(
        publicacao.linhas_contratos(lido["novos"], pncp.CAMPO_HORA[rota], cfg.uf))


def _leitura(cfg: Config, lista: Lista, dia: str, total: int) -> dict:
    """A linha do registro do dia. Com a UF na configuração o total do PNCP é do Brasil e não serve de régua."""
    if lista.contratos:
        return publicacao.leitura_contratos(dia, None if cfg.uf else total)
    return publicacao.leitura(dia, lista.modalidade, total)


def reler_incompletos(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                      tem_tempo: Callable[[], bool], gravador, banco, lista: Lista | None = None) -> dict:
    """A conferência e o conserto dos dias fechados: compara o registro de leitura e relê o dia abaixo de 98%.

    Sem a Lista, a conferência é a da lista de compras da modalidade, com 30 dias. Com a Lista dos contratos
    (lista_de_contratos), ela olha 365 dias e manda cada lote só para o bruto e para a tabela publicacao.

    Entra o registro dos dias fechados dos últimos 30 dias (leituras.ler) e o estado da releitura, guardado no armazém
    em estado/pncp_releitura_<rota>_<modalidade>.json: o cursor de cada dia em releitura, a hora em que cada dia foi
    relido até o fim e a hora do último alerta de cada dia.
    O dia sem linha no registro, ou abaixo de 98%, é relido do começo, do mais novo para o mais velho, em lotes de
    LOTE_RELEITURA páginas. Cada lote vai para o bruto, o evento, a tabela compra e a tabela publicacao, atualiza a
    linha do dia no registro e guarda o cursor. O teto de páginas da releitura e o tempo da rodada param o trabalho, e
    a rodada seguinte continua do cursor. O dia relido até o fim que continua abaixo espera 24 horas.
    Sai o resumo da releitura, com os dias mexidos, os dias que continuam abaixo e os dias que viraram alerta."""
    lista = lista or lista_de_compras(cfg, modalidade)
    fechados = dias_fechados(agora, lista.dias)
    isos = [data.isoformat() for data in fechados]
    registro = {linha["dia"]: linha for linha in banco.ler_leituras(publicacao.FONTE, lista.nome, isos[-1])}
    chave_r = arm.chave_releitura(lista.rota, lista.modalidade)
    guardado = arm.ler_json(armazem, chave_r) or {}
    estado = {parte: {dia: valor for dia, valor in (guardado.get(parte) or {}).items() if dia in isos}
              for parte in ("cursores", "relidos", "alertados")}
    resumo = {"dias": [], "paginas": 0, "novos": 0, "abertas": 0, "eventos": 0, "falhas": 0, "gravadas": 0,
              "publicacoes": 0, "abaixo": [], "alertas": [], "erro": None}

    def falta() -> int:
        return lista.paginas - resumo["paginas"]

    try:
        for data, iso in zip(fechados, isos):
            # na lista de contratos, o dia com cursor guardado ainda não foi lido até o fim, mesmo quando o registro o
            # dá por completo (com a UF na configuração o registro não tem o total do PNCP)
            no_meio = lista.contratos and iso in estado["cursores"]
            if not no_meio and (completo(registro.get(iso))
                                or _ha_menos_de(estado["relidos"].get(iso), agora, HORAS_ENTRE_RELEITURAS)):
                continue
            dia = data.strftime("%Y%m%d")
            # com menos de 2 páginas a leitura só repetiria a página do cursor, sem andar
            while falta() >= 2 and tem_tempo():
                lido = ler_novos(cliente, lista.rota, dia, lista.modalidade, estado["cursores"].get(iso), uf=cfg.uf,
                                 paginas_max=min(LOTE_RELEITURA, falta()), tem_tempo=tem_tempo)
                resumo["paginas"] += lido["paginas"]
                if lido["total"] is None:
                    break  # o PNCP devolveu página vazia para um dia que tinha itens: a rodada seguinte tenta de novo
                resumo["novos"] += len(lido["novos"])
                if iso not in resumo["dias"]:
                    resumo["dias"].append(iso)
                if lista.contratos:
                    _despachar_contratos(cfg, dia, lido, armazem, agora, banco, resumo)
                else:
                    _despachar(cfg, modalidade, dia, lido, armazem, publicador, agora, gravador, banco, resumo)
                registro[iso] = banco.gravar_leituras([_leitura(cfg, lista, dia, lido["total"])])[0]
                if lido["fim"]:
                    estado["cursores"].pop(iso, None)
                    estado["relidos"][iso] = agora.isoformat(timespec="seconds")
                else:
                    estado["cursores"][iso] = lido["cursor"]
                arm.gravar_json(armazem, chave_r, estado)
                if lido["fim"]:
                    break
            else:
                break  # o teto de páginas ou o tempo da rodada acabou: a rodada seguinte continua deste dia
    except pncp.FonteFora as erro:
        resumo["erro"] = str(erro)  # o PNCP caiu no meio da releitura, e o cursor do lote anterior já está guardado

    pendentes: list[dict] = []
    for data, iso in zip(fechados, isos):
        linha = registro.get(iso)
        if linha is None:
            continue  # o dia ainda não foi conferido
        if completo(linha):
            estado["alertados"].pop(iso, None)
            continue
        resumo["abaixo"].append(iso)
        # o dia entra na releitura quando sai da janela aberta, ou na primeira vez que o registro o viu, o que vier depois
        entrou = max(_momento(linha.get("primeira_leitura_em")) or agora,
                     datetime.combine(data + timedelta(days=DIAS_ABERTOS + 1), time.min))
        if (agora - entrou >= timedelta(days=DIAS_ATE_ALERTA)
                and not _ha_menos_de(estado["alertados"].get(iso), agora, HORAS_ENTRE_ALERTAS)):
            pendentes.append(linha)
    if pendentes:
        detalhe = {"fonte": publicacao.FONTE, "lista": lista.nome, "minimo_pct": MINIMO_GRAVADO_PCT,
                   "quantos": len(pendentes),
                   "dias": ". ".join(f"{linha['dia']}: {linha['total_gravado']} de {linha['total_fonte']}"
                                     for linha in pendentes)}
        publicado = evento.publicar(publicador, [evento.entrada_leitura_incompleta(cfg.barramento, detalhe)])
        resumo["falhas"] += publicado["falhas"]
        if publicado["enviados"]:
            for linha in pendentes:
                estado["alertados"][linha["dia"]] = agora.isoformat(timespec="seconds")
            resumo["alertas"] = [linha["dia"] for linha in pendentes]
    if estado != guardado:
        arm.gravar_json(armazem, chave_r, estado)
    return resumo


def rodar(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
          tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print,
          gravador=None, banco=None, cliente_contratos: pncp.Cliente | None = None,
          tem_tempo_contratos: Callable[[], bool] | None = None) -> dict:
    """Todas as modalidades da configuração. Devolve {'modalidades': [...], 'erros': [...], 'pedidos': n}.

    Com o banco, a releitura dos dias incompletos roda depois que os três dias abertos foram lidos até o fim, porque a
    compra de hoje é a que ainda aceita proposta. Com o banco e a chave dos contratos, a lista de contratos vem por
    último, com o tempo que as compras deixaram, e o resumo dela sai em 'contratos'."""
    resumos: list[dict] = []
    erros: list[str] = []
    for modalidade in cfg.modalidades:
        if not tem_tempo():
            erros.append(f"modalidade {modalidade}: sem tempo nesta rodada")
            continue
        try:
            resumo = rodar_modalidade(cfg, modalidade, cliente, armazem, publicador, agora, tem_tempo, gravador, banco)
        except (pncp.FonteFora, compra.CompraNaoGravada) as erro:
            erros.append(str(erro))
            registrar(json.dumps({"laco": "pncp", "modalidade": modalidade, "erro": str(erro)}, ensure_ascii=False))
            continue
        falhas = resumo["falhas"]
        if banco is not None and resumo["fim"] and tem_tempo():
            try:
                resumo["releitura"] = reler_incompletos(cfg, modalidade, cliente, armazem, publicador, agora,
                                                        tem_tempo, gravador, banco)
                falhas += resumo["releitura"]["falhas"]
            except compra.CompraNaoGravada as erro:
                resumo["releitura"] = {"erro": str(erro)}
                erros.append(f"modalidade {modalidade}: releitura: {erro}")
        if falhas:
            erros.append(f"modalidade {modalidade}: o barramento recusou {falhas} eventos")
        resumos.append(resumo)
        registrar(json.dumps({"laco": "pncp", **resumo}, ensure_ascii=False))
    resultado = {"modalidades": resumos, "erros": erros, "pedidos": cliente.pedidos}
    if banco is not None and cfg.grava_contratos:
        leitor = cliente_contratos or cliente
        resultado["contratos"] = rodar_contratos(cfg, leitor, armazem, publicador, agora,
                                                 tem_tempo_contratos or tem_tempo, banco, erros)
        registrar(json.dumps({"laco": "pncp", "lista": publicacao.LISTA_CONTRATOS, **resultado["contratos"]},
                             ensure_ascii=False))
        if leitor is not cliente:
            resultado["pedidos"] += leitor.pedidos
    resumo_da_marca = getattr(banco, "resumo_da_marca", None)
    if resumo_da_marca is not None:
        # A marca de produto que falha não impede a publicação nem vira erro da rodada: ela entra contada aqui, e o
        # recálculo (contato.marca.recalcular) marca depois o que ficou sem marca.
        resultado["marca"] = resumo_da_marca()
        registrar(json.dumps({"laco": "pncp", "marca": resultado["marca"]}, ensure_ascii=False))
    return resultado


def rodar_contratos(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                    tem_tempo: Callable[[], bool], banco, erros: list[str]) -> dict:
    """A lista de contratos na rodada: a conferência dos dias fechados dos últimos 365 dias, uma fatia por rodada.

    Entra o tempo que as compras deixaram. Sem tempo para um pedido inteiro, a rodada não pede página nenhuma e diz
    isso no resumo. O PNCP fora só para a leitura de contratos, e a Lambda banco que recusa a gravação vira erro da
    rodada, como nas compras."""
    if not tem_tempo():
        return {"sem_tempo": True}
    try:
        resumo = reler_incompletos(cfg, 0, cliente, armazem, publicador, agora, tem_tempo, None, banco,
                                   lista_de_contratos(cfg))
    except compra.CompraNaoGravada as erro:
        erros.append(f"contratos: {erro}")
        return {"erro": str(erro)}
    if resumo["falhas"]:
        erros.append(f"contratos: o barramento recusou {resumo['falhas']} eventos")
    return resumo


def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda. As peças da nuvem (S3 e EventBridge) nascem aqui, do ambiente."""
    import boto3  # só existe na nuvem e na imagem

    cfg = config_do_ambiente()
    if not cfg.balde:
        raise RuntimeError("falta a variavel CARGA_BALDE com o nome do bucket")
    margem = margem_ms(contexto)

    def tem_tempo() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > margem

    cliente_lambda = boto3.client("lambda") if cfg.funcao_banco else None
    gravador = compra.GravadorLambda(cliente_lambda, cfg.funcao_banco) if cfg.funcao_banco else None
    banco = (publicacao.BancoLambda(cliente_lambda, cfg.funcao_banco, marcar=cfg.grava_marca)
             if cfg.funcao_banco and cfg.grava_publicacao else None)
    def tem_tempo_contratos() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > max(margem, MARGEM_CONTRATOS_MS)

    resultado = rodar(cfg, pncp.Cliente(), arm.ArmazemS3(cfg.balde), boto3.client("events"), evento.agora_brasilia(),
                      tem_tempo, gravador=gravador, banco=banco, cliente_contratos=pncp.cliente_contratos(),
                      tem_tempo_contratos=tem_tempo_contratos)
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
    margem = margem_ms(contexto)

    def tem_tempo() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > margem

    resultado = reconciliar(cfg, pncp.Cliente(), arm.ArmazemS3(cfg.balde), boto3.client("events"), agora, dia, tem_tempo)
    incompletas = [r["modalidade"] for r in resultado["modalidades"] if not r["fim"] or r["falhas"]]
    if incompletas:
        raise RuntimeError(f"reconciliacao do dia {dia} incompleta nas modalidades {incompletas}")
    return resultado


def main(argv: list[str] | None = None) -> int:
    """Rodada local de leitura, sem AWS: python3 -m carga_mapa.laco <pasta> [paginas_max]. Lê o PNCP de verdade,
    guarda o bruto e o cursor na pasta e mostra os eventos e as compras que sairiam, sem mandar nada a lugar nenhum.
    Com CARGA_GRAVA_PUBLICACAO=1 no ambiente, a rodada local também monta as publicações e a releitura, em memória."""
    argumentos = sys.argv[1:] if argv is None else argv
    if not argumentos:
        print("uso: python3 -m carga_mapa.laco <pasta de saida> [paginas_max]", file=sys.stderr)
        return 2
    cfg = config_do_ambiente({**os.environ, "CARGA_PAGINAS_MAX": argumentos[1] if len(argumentos) > 1 else "3"})
    publicador = evento.PublicadorMemoria()
    gravador = compra.GravadorMemoria()
    banco = publicacao.BancoMemoria() if cfg.grava_publicacao else None
    resultado = rodar(cfg, pncp.Cliente(), arm.ArmazemPasta(argumentos[0]), publicador, evento.agora_brasilia(),
                      gravador=gravador, banco=banco, cliente_contratos=pncp.cliente_contratos())
    contratos = [p for p in banco.publicacoes.values() if p["etapa"] == publicacao.ETAPA_CONTRATO] if banco else []
    print(json.dumps({"pedidos": resultado["pedidos"], "erros": resultado["erros"],
                      "eventos_que_sairiam": len(publicador.entradas),
                      "compras_que_seriam_gravadas": len(gravador.linhas),
                      "publicacoes_que_seriam_gravadas": len(banco.publicacoes) if banco else 0,
                      "contratos_que_seriam_gravados": len(contratos)}, ensure_ascii=False))
    return 1 if resultado["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
