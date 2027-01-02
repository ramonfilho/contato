"""A cópia das intenções de registro de preços que estão no prazo, lida dos dados abertos do Compras.gov.br (02/01/2027).

Para que serve: o governo não deixa procurar um item em todas as intenções. Ele dá a lista das intenções e, para cada uma, os itens e os lugares da entrega. Com a cópia, a procura é no banco do sistema.
Entrada: a API https://dadosabertos.compras.gov.br/modulo-irp, sem senha. O termo de uso geral do gov.br não proíbe programa, e a API não publica um próprio.
De quanto em quanto tempo: o governo não diz quando a lista muda. Em dezembro de 2026 entraram umas 24 intenções por dia útil e quase nenhuma no fim de semana, e cada uma fica aberta uns 8 dias úteis.
Por isso é uma cópia por dia útil, de manhã cedo, no relógio dos pagamentos (contato/lambdas/compras_leitor.py).
O que acontece:
1- lê a lista das abertas com fim de hoje em diante, e o banco diz quais ainda estão sem os itens: as novas e as que mudaram. Nos dias comuns são umas 24, duas chamadas cada uma;
2- lê os itens e os lugares dessas, uma de cada vez, com pausa, e grava cada uma na hora. O que não couber no tempo fica para a chamada seguinte, que continua de onde esta parou;
3- a recusa do governo (401, 403 ou 429) para a cópia na hora. Duas falhas seguidas também.
Saída: {completo, pendentes, na_lista, lidas, ilegiveis}. A hora da cópia só anda quando nenhuma falta (contato/intencoes_de_registro.py).
Como se prova: tests/test_intencoes_de_registro.py, com respostas de verdade do governo, gravadas em 02/01/2027.
"""
from __future__ import annotations

import datetime as dt
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from contato.intencoes_de_registro import codigo_do_item
from contato.porta_do_cpf import para_o_log

BASE = "https://dadosabertos.compras.gov.br/modulo-irp/"
LISTA, ITENS, LUGARES = "1_consultarIrps", "3_consultarItensIrp", "4_consultarLocaisEntregaItemIrp"
QUEM_PEDE = "consulta-dados-abertos/1.0"      # sem o nome da empresa nem da prefeitura
LIMITE_S = 60
POR_PAGINA = 500                       # o máximo da API
PAUSA_S = 1.5
ESPERAS_S = (5.0, 20.0)                # antes da segunda e da terceira tentativa
RECUSAS = (401, 403, 429)
MARGEM_S = 60.0                        # uma intenção com tudo lento ainda cabe
ATE_QUANDO = dt.timedelta(days=364)    # a API aceita um período de até 1 ano
TIPOS = {"Material": "material", "Serviço": "servico"}

Pedir = Callable[[str, dict], Any]


class GovernoFora(RuntimeError):
    """O governo não respondeu, respondeu com erro ou mandou uma lista que não fecha."""


class IntencaoIlegivel(GovernoFora):
    """O governo responde, mas não devolve esta intenção, ou a devolve fora do formato. Ela fica sem itens, com o motivo no registro, e não segura a data das outras."""


class GovernoRecusou(GovernoFora):
    """O governo disse para parar. Nada mais é pedido nesta rodada."""


def buscar_na_rede(endereco: str) -> tuple[int, bytes]:
    """(o código da resposta, o corpo). A conexão que não abre, ou que não fecha o certificado, levanta OSError."""
    try:
        with urllib.request.urlopen(urllib.request.Request(endereco, headers={"User-Agent": QUEM_PEDE, "Accept": "application/json"}), timeout=LIMITE_S) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as erro:
        return erro.code, b""


class Portal:
    def __init__(self, buscar: Callable[[str], tuple[int, bytes]] | None = None, dormir: Callable[[float], None] = time.sleep) -> None:
        self._buscar, self._dormir, self.pedidos = buscar or buscar_na_rede, dormir, 0

    def _pagina(self, rota: str, campos: dict[str, Any]) -> dict[str, Any]:
        motivo = ""
        for espera in (0.0, *ESPERAS_S):
            self._dormir(espera + (PAUSA_S if self.pedidos else 0.0))
            self.pedidos += 1
            try:
                codigo, corpo = self._buscar(f"{BASE}{rota}?{urllib.parse.urlencode(campos)}")
                if codigo == 200:
                    return json.loads(corpo)
            except (OSError, ValueError, http.client.HTTPException) as erro:          # a conexão caiu, ou o corpo veio cortado
                motivo = type(erro).__name__
                continue
            motivo = f"HTTP {codigo}"
            if codigo in RECUSAS:
                raise GovernoRecusou(f"{rota}: {motivo}")
            if codigo < 500:
                raise IntencaoIlegivel(f"{rota}: {motivo}")
        raise GovernoFora(f"{rota}: {motivo}")

    def tudo(self, rota: str, campos: dict[str, Any]) -> list[dict[str, Any]]:
        """Todas as páginas. O total que o governo diz tem de ser o que chegou."""
        linhas: list[dict[str, Any]] = []
        for numero in range(1, 41):
            dados = self._pagina(rota, {**campos, "pagina": numero, "tamanhoPagina": POR_PAGINA})
            linhas += dados.get("resultado") or []
            if numero >= int(dados.get("totalPaginas") or 0):
                break
        if len(linhas) != int(dados.get("totalRegistros") or 0):
            raise GovernoFora(f"{rota}: o governo disse {dados.get('totalRegistros')} linhas, e chegaram {len(linhas)}")
        return linhas


def _da_lista(x: dict[str, Any]) -> dict[str, Any]:
    return {"unidade": x["uasgGerenciadora"], "ano": x["anoIrp"], "sequencial": x["sequencialIrp"], "orgao": " ".join((x["nomeUasgGerenciadora"] or x["uasgGerenciadora"]).split()),
            "titulo": " ".join((x["titulo"] or "sem título").split()), "aberta_em": x["dataAbertura"], "fim_em": x["dataConclusaoEstimada"], "valor": x["valorEstimado"]}


def montar(itens: list[dict[str, Any]], lugares: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cada item com o que a página mostra, e os lugares dele somados por cidade."""
    onde: dict[int, dict[tuple[str, str], float]] = {}
    for l in lugares:
        cidade = ((l.get("municipio") or "").strip(), (l.get("uf") or "").strip())
        do_item = onde.setdefault(l["numeroItem"], {})
        do_item[cidade] = do_item.get(cidade, 0) + (l.get("quantidade") or 0)
    return [{"codigo": codigo_do_item(TIPOS[i["tipoItem"]], i["codigoItem"]) if i.get("codigoItem") and i.get("tipoItem") in TIPOS else None, "nome": i["nomeItem"] or "", "unidade": i["unidadeFornecimento"] or "",
             "quantidade": i["quantidadeTotal"] or 0, "valor": i["valorEstimadoUnitario"], "sigilo": bool(i["orcamentoSigiloso"]),
             "lugares": [{"municipio": cidade, "uf": uf, "quantidade": q} for (cidade, uf), q in onde.get(i["numeroItem"], {}).items()]} for i in itens]


def ler_e_gravar(portal: Portal, pedir: Pedir, hoje: dt.date, prazo: Any) -> dict[str, Any]:
    """Uma rodada da cópia. A lista que não pôde ser lida sobe como erro, e a intenção que falhou entra em pendentes, com o motivo."""
    lista = portal.tudo(LISTA, {"situacao": "Aberta", "dataConclusaoEstimadaDe": hoje.isoformat(), "dataConclusaoEstimadaAte": (hoje + ATE_QUANDO).isoformat()})
    visto = pedir("intencoes.conferir", {"lista": [_da_lista(x) for x in lista]})
    pendentes, ilegiveis, lidas, seguidas = [], [], 0, 0
    for n, falta in enumerate(visto["faltam"]):
        nome = f'{falta["unidade"]}-{falta["ano"]}-{falta["sequencial"]}'
        if seguidas == 2 or not prazo.cabe(MARGEM_S):
            pendentes += [f'{f["unidade"]}-{f["ano"]}-{f["sequencial"]}' for f in visto["faltam"][n:]]
            break
        qual = {"uasgGerenciadora": falta["unidade"], "anoIrp": falta["ano"], "sequencialIrp": falta["sequencial"]}
        try:
            try:
                itens = montar(portal.tudo(ITENS, qual), portal.tudo(LUGARES, qual))
            except (IntencaoIlegivel, KeyError, TypeError, ValueError) as erro:
                if len(ilegiveis) == 3:          # muitas assim é a API que mudou de formato, e não a intenção
                    raise GovernoFora(f"mais de 3 fora do formato: {erro}") from None
                itens = []
                ilegiveis.append(f"{nome}: {para_o_log(erro)[:120]}")
            pedir("intencoes.gravar", {**falta, "itens": itens})
        except GovernoRecusou:
            raise
        except GovernoFora as erro:
            pendentes.append(f"{nome}: {para_o_log(erro)[:120]}")
            seguidas += 1
            continue
        lidas, seguidas = lidas + 1, 0
    return {"completo": not pendentes, "pendentes": pendentes, "na_lista": visto["na_lista"], "sairam": visto["sairam"], "lidas": lidas, "ilegiveis": ilegiveis}


def do_dia(portal: Portal, pedir: Pedir, hoje: dt.date, prazo: Any) -> dict[str, Any] | None:
    """A cópia que o relógio pede, de segunda a sexta. A que já acabou hoje não pede nada ao governo."""
    if hoje.weekday() > 4:
        return None
    antes = pedir("intencoes.estado", {})
    if antes.get("sem_a_tabela"):
        return None
    if antes["copiada_em"] and antes["copiada_em"][:10] >= hoje.isoformat() and not antes["faltam"]:
        return None
    return ler_e_gravar(portal, pedir, hoje, prazo)
