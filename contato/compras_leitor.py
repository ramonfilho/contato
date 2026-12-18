"""Os leitores do portal federal de compras (PNCP) que rodam FORA da rede privada, sem banco e sem segredo (18/12/2026).

Entrada: o evento de uma das três operações da função carga-mapa-compras-leitor (contato/lambdas/compras_leitor.py), a
configuração da instância (instancias/compras.toml: [cliente] com os CNPJs, [leitor] com a data inicial das compras e
[piloto] com o nome da função do banco do piloto) e o dia de hoje. A mesma entrada vale para o relógio da nuvem e para o
disparo simulado: o relógio só manda um evento, e quem quiser provar a rotina manda o mesmo evento à mão.
O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e a internet não alcança o
banco. Esta peça lê o portal com os leitores de contato/plano_anual.py e contato/compras_do_orgao.py e grava pela função do
banco do piloto (operações plano_anual.gravar, compras_do_orgao.estado e compras_do_orgao.gravar_pagina), igual à cópia
noturna (contato/compras_contratos.py).
1- compras.ler: para cada CNPJ do cliente, cada ano-calendário desde a data inicial e cada uma das 13 modalidades, lê o
   portal de 50 em 50 compras e grava página por página. Pergunta antes à função do banco onde cada modalidade parou no ciclo de
   hoje: modalidade concluída é pulada, a que parou no meio continua da página seguinte, e `refazer` lê tudo de novo (a segunda
   leitura grava 0 linhas, porque só a compra nova ou mudada é escrita). Quando o tempo da função está acabando, ela para antes
   de abrir a página seguinte e devolve completo = false com a lista do que falta. A chamada seguinte continua dali.
2- plano.ler: lê o plano anual de cada CNPJ para um ano (ou o ano corrente e o seguinte) e grava cada plano inteiro. Plano
   é gravado de uma vez, porque o item que o portal deixou de trazer só se sabe olhando o plano todo.
3- plano.rotina: o que o relógio chama. Lê o ano corrente (a conferência mensal) e o seguinte (o plano novo, que aparece
   sozinho na primeira rodada depois de publicado). O campo modo (anual ou mensal) só diz qual relógio chamou.
Saída: um dicionário com `completo` (false quando ficou pela metade), `pendentes`, as contagens e o resumo. Falha do portal
ou leitura que não bate com o total do portal sobe como exceção, para a invocação ficar marcada como falha.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from carga_mapa import pncp
from contato import compras_do_orgao, config, nuvem, plano_anual

OP_PLANO = "plano_anual.gravar"
OP_ESTADO = "compras_do_orgao.estado"
OP_PAGINA = "compras_do_orgao.gravar_pagina"
LIMITE_DO_PEDIDO_BYTES = 5 * 1024 * 1024  # o limite de uma Lambda é 6 MB
MARGEM_DA_COMPRA_S = 150.0  # uma página de compras pode levar duas tentativas de 55 s mais as esperas
MARGEM_DO_PLANO_S = 120.0  # as três janelas do plano de um órgão, de 3 s entre pedidos, cabem com folga
TEMPO_PADRAO_S = 840.0
FUSO_DE_BRASILIA = dt.timezone(dt.timedelta(hours=-3))

Pedir = Callable[[str, dict], Any]


class LeitorFalhou(RuntimeError):
    """A leitura não pôde seguir (configuração, função do banco recusou ou pedido grande demais)."""


class Prazo:
    """O tempo que a função ainda tem. `cabe(margem)` diz se dá para começar mais uma leitura."""

    def __init__(self, segundos: float, relogio: Callable[[], float] = time.monotonic) -> None:
        self._relogio = relogio
        self._fim = relogio() + segundos

    def cabe(self, margem_s: float) -> bool:
        return self._relogio() + margem_s < self._fim


def hoje_em_brasilia() -> dt.date:
    return dt.datetime.now(FUSO_DE_BRASILIA).date()


def cliente_da_config(cfg: config.Config) -> dict:
    """Os CNPJs, a data inicial das compras e o nome da função do banco do piloto, todos lidos da configuração."""
    cliente = cfg.dados.get("cliente")
    if not isinstance(cliente, dict) or not cliente.get("cnpjs"):
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [cliente] com cnpjs")
    desde = (cfg.dados.get("leitor") or {}).get("compras_desde")
    funcao = (cfg.dados.get("piloto") or {}).get("funcao_do_banco")
    if not desde or not funcao:
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} precisa de [leitor].compras_desde e [piloto].funcao_do_banco")
    try:
        data = dt.date.fromisoformat(desde)
    except ValueError:
        raise LeitorFalhou(f"[leitor].compras_desde tem de ser AAAA-MM-DD: {desde!r}") from None
    return {"cnpjs": list(cliente["cnpjs"]), "compras_desde": data, "funcao_do_banco": funcao}


def pedir_ao_piloto(funcao: str, api: Any = None) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos}, api=api)
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise LeitorFalhou(f"a funcao do banco do piloto recusou {op}: {str(erro)[:300]}")
        return resposta["resultado"]
    return pedir


def _tamanho(argumentos: dict) -> int:
    return len(json.dumps(argumentos, ensure_ascii=False).encode("utf-8"))


def janelas_de_compras(desde: dt.date, hoje: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Uma janela por ano-calendário, da data inicial (ou 1º de janeiro) até 31 de dezembro (ou hoje). O portal recusa mais de 365 dias."""
    return [(max(desde, dt.date(ano, 1, 1)), min(hoje, dt.date(ano, 12, 31))) for ano in range(desde.year, hoje.year + 1)]


# ---------- as compras ----------

def ler_compras(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
                cnpj: str | None = None, modalidades: Sequence[int] | None = None, refazer: bool = False) -> dict:
    ciclo = hoje.isoformat()
    todas = tuple(modalidades or compras_do_orgao.MODALIDADES)
    r: dict[str, Any] = {"ciclo": ciclo, "completo": True, "pendentes": [], "modalidades_concluidas": 0, "modalidades_puladas": 0,
                         "paginas_lidas": 0, "compras_novas": 0, "compras_mudadas": 0, "compras_iguais": 0, "por_modalidade": {}}
    for orgao in ([cnpj] if cnpj else cliente["cnpjs"]):
        for inicio, fim in janelas_de_compras(cliente["compras_desde"], hoje):
            estado = pedir(OP_ESTADO, {"cnpj": orgao, "ano": inicio.year, "ciclo": ciclo})["modalidades"]
            for modalidade in todas:
                antes = estado.get(str(modalidade))
                if antes and antes["concluida"] and not refazer:
                    r["modalidades_puladas"] += 1
                    continue
                numero = antes["proxima_pagina"] if antes and not refazer else 1
                recebidos = antes["recebidos"] if antes and not refazer else 0
                while True:
                    if not prazo.cabe(MARGEM_DA_COMPRA_S):
                        r["completo"] = False
                        r["pendentes"].append(f"{orgao}/{inicio.year}/modalidade {modalidade}/pagina {numero}")
                        break
                    pagina, linhas = compras_do_orgao.ler_pagina(
                        cliente_pncp, orgao, inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d"), modalidade, numero)
                    recebidos += len(pagina.itens)
                    pedido = {"cnpj": orgao, "inicio": inicio.isoformat(), "fim": fim.isoformat(), "ciclo": ciclo,
                              "modalidade": modalidade, "pagina": numero, "total_paginas": pagina.total_paginas,
                              "total_na_fonte": pagina.total_registros, "recebidos_ate_aqui": recebidos, "linhas": linhas}
                    if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                        raise LeitorFalhou(f"a pagina {numero} da modalidade {modalidade} nao cabe num pedido so a funcao do banco do piloto")
                    gravado = pedir(OP_PAGINA, pedido)
                    r["paginas_lidas"] += 1
                    for chave, soma in (("novas", "compras_novas"), ("mudadas", "compras_mudadas"), ("iguais", "compras_iguais")):
                        r[soma] += gravado[chave]
                    if not gravado["conferiu"]:
                        raise compras_do_orgao.LeituraIncompleta(
                            f"o portal disse ter {gravado['total_na_fonte']} compras de {orgao} na modalidade {modalidade} "
                            f"entre {inicio} e {fim}, e vieram {gravado['recebidos']}: a modalidade recomeca na proxima chamada")
                    if gravado["concluida"]:
                        r["modalidades_concluidas"] += 1
                        r["por_modalidade"][f"{orgao}/{inicio.year}/{modalidade}"] = {
                            "total_na_fonte": gravado["total_na_fonte"], "no_banco": gravado["no_banco"]}
                        break
                    numero += 1
    return r


# ---------- o plano anual ----------

def _plano_como_json(plano: plano_anual.PlanoLido) -> dict:
    return {"id_pca": plano.id_pca, "cnpj_orgao": plano.cnpj_orgao, "ano": plano.ano, "cabecalho": plano.cabecalho, "itens": plano.itens}


def ler_plano(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
              anos: Sequence[int], cnpj: str | None = None) -> dict:
    r: dict[str, Any] = {"anos": list(anos), "completo": True, "pendentes": [], "planos": []}
    for orgao in ([cnpj] if cnpj else cliente["cnpjs"]):
        for ano in anos:
            if not prazo.cabe(MARGEM_DO_PLANO_S):
                r["completo"] = False
                r["pendentes"].append(f"{orgao}/{ano}")
                continue
            lidos = plano_anual.ler_plano(cliente_pncp, orgao, ano, hoje)
            if not lidos:
                r["planos"].append({"cnpj": orgao, "ano": ano, "id_pca": None, "situacao": "nenhum plano publicado"})
            for plano in lidos:
                pedido = {"plano": _plano_como_json(plano)}
                if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                    raise LeitorFalhou(f"o plano {plano.id_pca} nao cabe num pedido so a funcao do banco do piloto")
                g = pedir(OP_PLANO, pedido)
                r["planos"].append({"cnpj": orgao, "ano": ano, **g, "situacao": "sem mudança" if g["sem_mudanca"] else "mudou"})
    gravados = [p for p in r["planos"] if p["id_pca"]]
    if not gravados:
        r["resumo"] = "nenhum plano publicado"
    elif all(p["sem_mudanca"] for p in gravados):
        r["resumo"] = "sem mudança"
    else:
        r["resumo"] = "; ".join(f"{p['id_pca']}: {p['novos']} novos, {p['alterados']} alterados, {p['retirados']} retirados"
                                for p in gravados if not p["sem_mudanca"])
    return r


# ---------- a porta das três operações ----------

OPERACOES = ("compras.ler", "plano.ler", "plano.rotina")
CAMPOS = {"compras.ler": {"hoje", "cnpj", "modalidades", "refazer"}, "plano.ler": {"hoje", "cnpj", "ano"},
          "plano.rotina": {"hoje", "modo"}}
MODOS = ("anual", "mensal")


def rodar(op: str, argumentos: Mapping[str, Any], cliente: Mapping[str, Any], pedir: Pedir, *, prazo: Prazo,
          cliente_de_compras: pncp.Cliente | None = None, cliente_do_plano: pncp.Cliente | None = None) -> dict:
    """Valida o evento e roda a operação. Evento com campo fora da lista, CNPJ que não é do cliente ou data mal escrita é recusado."""
    if op not in OPERACOES:
        raise ValueError(f"operacao {op!r} fora de {list(OPERACOES)}")
    if set(argumentos) - CAMPOS[op]:
        raise ValueError(f"{op} aceita so {sorted(CAMPOS[op])}")
    try:
        hoje = dt.date.fromisoformat(argumentos["hoje"]) if "hoje" in argumentos else hoje_em_brasilia()
    except (TypeError, ValueError):
        raise ValueError("hoje tem de ser uma data AAAA-MM-DD") from None
    cnpj = argumentos.get("cnpj")
    if cnpj is not None and cnpj not in cliente["cnpjs"]:
        raise ValueError("cnpj fora da lista do cliente em instancias/compras.toml")
    if op == "compras.ler":
        modalidades = argumentos.get("modalidades")
        if modalidades is not None and (not isinstance(modalidades, list) or not modalidades or any(
                isinstance(m, bool) or m not in compras_do_orgao.MODALIDADES for m in modalidades)):
            raise ValueError("modalidades tem de ser uma lista de codigos de 1 a 13")
        refazer = argumentos.get("refazer", False)
        if not isinstance(refazer, bool):
            raise ValueError("refazer tem de ser verdadeiro ou falso")
        return ler_compras(pedir, cliente_de_compras or pncp.cliente_contratos(), cliente, hoje, prazo,
                           cnpj=cnpj, modalidades=modalidades, refazer=refazer)
    if op == "plano.ler":
        ano = argumentos.get("ano")
        if ano is not None and (isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= hoje.year + 1):
            raise ValueError("ano tem de ser um inteiro entre 2000 e o ano seguinte")
        anos = [ano] if ano is not None else plano_anual.anos_da_rotina(hoje)
        return ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo, anos=anos, cnpj=cnpj)
    modo = argumentos.get("modo", "mensal")
    if modo not in MODOS:
        raise ValueError(f"modo tem de ser um de {list(MODOS)}")
    return {"modo": modo, **ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo,
                                      anos=plano_anual.anos_da_rotina(hoje), cnpj=cnpj)}
