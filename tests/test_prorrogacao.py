"""A conferência de prorrogação: a fila dos contratos a reler, a gravação e a leitura do Portal (09/12/2026).

O Portal do teste é um dicionário de endereço para resposta, e nenhum pedido sai para a rede. O dia do teste da fila
é 09/12/2026, e o contrato entra nela quando acaba até 08/04/2027. O banco é o Postgres de teste.
"""
from __future__ import annotations

import http.client
import json
import re
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest

from carga_mapa import prorrogacao as leitor
from contato import db, marca, prorrogacao, publicacao
from contato.lambdas import banco
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest
from tests.test_marca import termos

AGORA = "2026-12-09T10:00:00-03:00"
LISTA = termos({"termo": "software de ouvidoria"})
OUVIDORIA = "Licença de software de ouvidoria"
CNPJ = "11111111000111"


def chave(numero: int) -> str:
    return f"{CNPJ}-2-{numero:06d}/2025"


def contrato(numero: int, objeto: str = OUVIDORIA, etapa: str = "contrato", **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": chave(numero), "etapa": etapa, "objeto": objeto, "cnpj_orgao": CNPJ,
            "orgao": "MUNICIPIO DE EXEMPLOPOLIS", **campos}


CONTRATOS = [
    contrato(1, vigencia_fim="2027-02-01"),                 # perto do fim
    contrato(2, vigencia_fim="2026-10-01"),                 # vencido
    contrato(3, vigencia_fim="2027-12-31"),                 # longe do fim
    contrato(4, "Aquisição de merenda escolar", vigencia_fim="2026-10-01"),  # sem marca de produto
    contrato(5, vigencia_fim="2026-10-01", cancelada=1),    # cancelado
    contrato(6),                                            # sem data de fim
    contrato(7, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),     # compra, que não tem vigência
]


@pytest.fixture
def com_a_lista(monkeypatch):
    monkeypatch.setattr(marca, "termos", lambda caminho=None: LISTA)


@pytest.fixture
def con(novo_banco_url, com_a_lista):
    conexao = db.conectar("venda", novo_banco_url())
    publicacao.gravar(conexao, CONTRATOS)
    yield conexao
    conexao.close()


def fila(con, **argumentos) -> list[str]:
    return [item["chave_origem"] for item in prorrogacao.a_conferir(con, "pncp", agora=AGORA, **argumentos)["contratos"]]


def conferida(numero: int, **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": chave(numero), **campos}


# ---------------------------------------------------------------------------------------------------------
# A fila e a gravação, no banco


def test_a_fila_tem_so_o_contrato_marcado_perto_do_fim_ou_vencido(con):
    resposta = prorrogacao.a_conferir(con, "pncp", agora=AGORA)
    assert (resposta["hoje"], resposta["vence_ate"]) == ("2026-12-09", "2027-04-08")
    assert [item["chave_origem"] for item in resposta["contratos"]] == [chave(1), chave(2)]
    assert resposta["contratos"][0] == {"fonte": "pncp", "chave_origem": chave(1), "cnpj_orgao": CNPJ,
                                        "vigencia_fim": "2027-02-01", "conferida_em": None}
    assert fila(con, limite=1) == [chave(1)]
    assert prorrogacao.a_conferir(con, "outra_fonte", agora=AGORA)["contratos"] == []


def test_o_contrato_conferido_sai_da_fila_ate_a_hora_pedida_e_o_prorrogado_sai_de_vez(con):
    assert prorrogacao.gravar(con, [conferida(1, fim_da_vigencia_no_contrato="2027-02-01")], agora=AGORA) == {
        "gravadas": 1, "sem_publicacao": 0}
    assert fila(con) == [chave(2)]  # sem hora pedida vale o começo de hoje, e o conferido hoje fica fora
    assert fila(con, conferidas_antes_de="2026-12-09T12:00:00-03:00") == [chave(2), chave(1)]  # o nunca conferido antes
    prorrogacao.gravar(con, [conferida(2, fim_da_vigencia_nos_aditivos="2027-12-31", aditivos=1)], agora=AGORA)
    assert fila(con, conferidas_antes_de="2026-12-09T12:00:00-03:00") == [chave(1)]  # prorrogado para longe
    prorrogacao.gravar(con, [conferida(1, aditivos=1, rescindido=True)], agora=AGORA)
    assert fila(con, conferidas_antes_de="2026-12-09T12:00:00-03:00") == []  # a rescisão lida encerra a conferência


def test_a_segunda_conferencia_troca_a_primeira_e_o_contrato_fora_da_base_nao_entra(con):
    prorrogacao.gravar(con, [conferida(1, fim_da_vigencia_no_contrato="2027-02-01")], agora=AGORA)
    depois = "2026-12-16T10:00:00-03:00"
    assert prorrogacao.gravar(con, [conferida(1, fim_da_vigencia_nos_aditivos="2028-02-01", aditivos=2),
                                    conferida(99)], agora=depois) == {"gravadas": 1, "sem_publicacao": 1}
    linhas = con.execute("SELECT * FROM publicacao WHERE conferida_em IS NOT NULL").fetchall()
    assert len(linhas) == 1
    assert (linhas[0]["conferida_em"], linhas[0]["fim_da_vigencia_no_contrato"],
            linhas[0]["fim_da_vigencia_nos_aditivos"], linhas[0]["aditivos"], linhas[0]["rescindido"]) == (
        depois, None, "2028-02-01", 2, 0)
    with db.escrever(con):  # a conferência sai junto com a publicação apagada
        con.execute("DELETE FROM publicacao WHERE chave_origem = %s", (chave(1),))
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao WHERE conferida_em IS NOT NULL").fetchone()["n"] == 0


def test_o_contrato_vencido_ha_mais_de_doze_meses_sai_da_fila(con):
    publicacao.gravar(con, [contrato(8, vigencia_fim="2025-12-09"), contrato(9, vigencia_fim="2025-12-08")])
    resposta = prorrogacao.a_conferir(con, "pncp", agora=AGORA)
    assert resposta["vencido_desde"] == "2025-12-09"  # 365 dias antes de hoje
    assert [item["chave_origem"] for item in resposta["contratos"]] == [chave(1), chave(2), chave(8)]
    # A conferência antiga que achou um fim dentro dos 12 meses devolve o contrato 9 à fila.
    prorrogacao.gravar(con, [conferida(9, fim_da_vigencia_nos_aditivos="2026-06-30", aditivos=1)],
                       agora="2026-12-01T10:00:00-03:00")
    assert fila(con) == [chave(1), chave(2), chave(8), chave(9)]


@pytest.mark.parametrize("conferencias", [
    "nao e lista", [{"fonte": "pncp"}], [{"chave_origem": "x"}], [conferida(1, campo_a_mais=1)],
    [conferida(1, fim_da_vigencia_no_contrato="31/12/2026")], [conferida(1, fim_da_vigencia_nos_aditivos="2026-02-30")],
    [conferida(1, aditivos=-1)], [conferida(1, aditivos=True)], [conferida(1, rescindido="sim")],
    [{"fonte": "PNCP", "chave_origem": "x"}],
])
def test_gravar_recusa_a_lista_fora_da_regra_sem_gravar_nada(con, conferencias):
    with pytest.raises(ValueError):
        prorrogacao.gravar(con, conferencias, agora=AGORA)
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao WHERE conferida_em IS NOT NULL").fetchone()["n"] == 0


@pytest.mark.parametrize("argumentos", [
    {"fonte": "PNCP"}, {"fonte": "pncp", "limite": 0}, {"fonte": "pncp", "conferidas_antes_de": "2026-12-09"},
])
def test_a_fila_recusa_pedido_fora_da_regra(con, argumentos):
    with pytest.raises(ValueError):
        prorrogacao.a_conferir(con, agora=AGORA, **argumentos)


# ---------------------------------------------------------------------------------------------------------
# A leitura do Portal


PORTAL_DO_LEITOR = leitor.Portal  # a classe de verdade, guardada antes de um teste trocar leitor.Portal


class PortalDeTeste:
    """As respostas do Portal por endereço. O endereço que falta responde 500, o valor OSError simula a rede fora e
    a exceção pronta é levantada como está. A lista de respostas é gasta uma por pedido, e a última vale para os
    pedidos seguintes. O corpo em bytes vai como está, para simular a página que não é JSON."""

    def __init__(self, respostas: dict) -> None:
        self.respostas = respostas
        self.pedidos: list[str] = []
        self.esperas: list[float] = []

    def buscar(self, url: str) -> tuple[int, bytes]:
        self.pedidos.append(url)
        resposta = self.respostas.get(url, (500, None))
        if isinstance(resposta, list):
            resposta = resposta.pop(0) if len(resposta) > 1 else resposta[0]
        if resposta is OSError:
            raise OSError("sem rede")
        if isinstance(resposta, Exception):
            raise resposta
        codigo, corpo = resposta
        if isinstance(corpo, bytes):
            return codigo, corpo
        return codigo, b"" if corpo is None else json.dumps(corpo).encode("utf-8")

    def portal(self) -> leitor.Portal:
        return PORTAL_DO_LEITOR(buscar=self.buscar, dormir=self.esperas.append, relogio=lambda: 0.0)


def fila_de_mentira(numeros: tuple[int, ...] = (1, 2, 3)):
    """A fila e a gravação de mentira, para o teste olhar só a leitura do Portal e o resumo da rodada."""
    fila = [{"fonte": "pncp", "chave_origem": chave(n), "vigencia_fim": "2026-10-01"} for n in numeros]
    gravadas: list[dict] = []

    def pedir(pedido: dict) -> dict:
        if pedido["op"] == "prorrogacoes.a_conferir":
            return {"contratos": fila[: pedido["limite"]]}
        gravadas.extend(pedido["conferencias"])
        return {"gravadas": len(pedido["conferencias"])}

    return pedir, gravadas

URL_1 = "https://www.pncp.gov.br/api/pncp/v1/orgaos/11111111000111/contratos/2025/1"
URL_2 = "https://www.pncp.gov.br/api/pncp/v1/orgaos/11111111000111/contratos/2025/2"


def test_o_endereco_sai_da_chave_do_contrato():
    assert leitor.endereco(chave(1)) == URL_1
    assert leitor.endereco("11111111000111-1-000001/2025") is None  # a chave de compra não é de contrato
    assert leitor.endereco("") is None


def test_ler_contrato_junta_a_pagina_e_os_termos_com_intervalo_entre_os_pedidos():
    fonte = PortalDeTeste({
        URL_1: (200, {"dataVigenciaFim": "2026-12-31", "numeroControlePNCP": chave(1)}),
        URL_1 + "/termos": (200, [{"dataVigenciaFim": "2027-06-30T00:00:00", "tipoTermoContratoId": 2},
                                  {"dataVigenciaFim": "2027-12-31", "tipoTermoContratoNome": "Termo Aditivo"},
                                  {"tipoTermoContratoId": 3}]),
    })
    assert leitor.ler_contrato(fonte.portal(), chave(1)) == {
        "fim_da_vigencia_no_contrato": "2026-12-31", "fim_da_vigencia_nos_aditivos": "2027-12-31", "aditivos": 3,
        "rescindido": False}
    assert fonte.pedidos == [URL_1, URL_1 + "/termos"] and fonte.esperas == [3.0]


@pytest.mark.parametrize("termos_do_portal, esperado", [
    ((204, None), {"fim_da_vigencia_nos_aditivos": None, "aditivos": 0, "rescindido": False}),
    ((200, {"data": [{"dataVigenciaFim": "2027-01-31"}]}),
     {"fim_da_vigencia_nos_aditivos": "2027-01-31", "aditivos": 1, "rescindido": False}),
    ((200, [{"tipoTermoContratoId": 1}]), {"fim_da_vigencia_nos_aditivos": None, "aditivos": 1, "rescindido": True}),
    ((200, [{"tipoTermoContratoNome": "Termo de Rescisão"}]),
     {"fim_da_vigencia_nos_aditivos": None, "aditivos": 1, "rescindido": True}),
    ((200, [{"dataVigenciaFim": "sem data"}, "texto solto"]),
     {"fim_da_vigencia_nos_aditivos": None, "aditivos": 1, "rescindido": False}),
])
def test_ler_contrato_aceita_as_formas_da_lista_de_termos(termos_do_portal, esperado):
    fonte = PortalDeTeste({URL_1: (200, {"dataVigenciaFim": "2026-12-31"}), URL_1 + "/termos": termos_do_portal})
    assert leitor.ler_contrato(fonte.portal(), chave(1)) == {"fim_da_vigencia_no_contrato": "2026-12-31", **esperado}


def test_o_portal_que_nao_responde_deixa_o_contrato_para_depois_e_o_404_vira_conferencia_vazia():
    assert leitor.ler_contrato(PortalDeTeste({}).portal(), chave(1)) is None                      # 500 na página
    assert leitor.ler_contrato(PortalDeTeste({URL_1: OSError}).portal(), chave(1)) is None        # rede fora
    assert leitor.ler_contrato(PortalDeTeste({URL_1: (200, {})}).portal(), chave(1)) is None      # 500 nos termos
    assert leitor.ler_contrato(PortalDeTeste({URL_1: (200, [])}).portal(), chave(1)) is None      # página que não é contrato
    assert leitor.ler_contrato(PortalDeTeste({URL_1: (404, None)}).portal(), chave(1)) == leitor.VAZIA
    fora_do_formato = PortalDeTeste({})
    assert leitor.ler_contrato(fora_do_formato.portal(), "chave-de-outra-fonte") == leitor.VAZIA
    assert fora_do_formato.pedidos == []


@pytest.mark.parametrize("primeira", [(503, None), OSError, http.client.IncompleteRead(b"")])
def test_o_pedido_que_cai_ganha_uma_segunda_tentativa_seis_segundos_depois(primeira):
    """A rede fora, a conexão cortada no meio e o erro do Portal (5xx) ganham a segunda tentativa, 6 s depois."""
    fonte = PortalDeTeste({URL_1: [primeira, (200, {"dataVigenciaFim": "2026-12-31"})], URL_1 + "/termos": (204, None)})
    portal = fonte.portal()
    assert leitor.ler_contrato(portal, chave(1)) == {**leitor.VAZIA, "fim_da_vigencia_no_contrato": "2026-12-31"}
    assert fonte.pedidos == [URL_1, URL_1, URL_1 + "/termos"]
    assert fonte.esperas == [6.0, 3.0, 3.0]  # a pausa da segunda tentativa e o intervalo de cada pedido seguinte
    assert (portal.pedidos, portal.segundas_tentativas, portal.recusa) == (3, 1, None)


def test_a_segunda_tentativa_e_a_ultima_e_a_falha_diz_o_pedido_o_codigo_e_as_tentativas():
    fonte = PortalDeTeste({URL_1: [(503, None), (502, None), (200, {"dataVigenciaFim": "2026-12-31"})]})
    assert leitor.ler_com_falha(fonte.portal(), chave(1)) == (
        None, {"pedido": "contrato", "codigo": 502, "tentativas": 2})
    assert fonte.pedidos == [URL_1, URL_1]  # a terceira resposta, que seria boa, nunca é pedida
    nos_termos = PortalDeTeste({URL_1: (200, {"dataVigenciaFim": "2026-12-31"}), URL_1 + "/termos": OSError})
    assert leitor.ler_com_falha(nos_termos.portal(), chave(1)) == (
        None, {"pedido": "termos", "codigo": 0, "tentativas": 2})
    assert nos_termos.pedidos == [URL_1, URL_1 + "/termos", URL_1 + "/termos"]
    sem_segunda = PortalDeTeste({URL_1: (400, None)})  # o erro do pedido (4xx) não muda com outra tentativa
    assert leitor.ler_com_falha(sem_segunda.portal(), chave(1)) == (
        None, {"pedido": "contrato", "codigo": 400, "tentativas": 1})
    assert sem_segunda.pedidos == [URL_1]


@pytest.mark.parametrize("resposta, recusa", [
    ((403, None), "HTTP 403"), ((429, None), "HTTP 429"), ((200, b"<html>captcha</html>"), "HTTP 200 sem JSON"),
])
def test_a_recusa_e_a_pagina_que_nao_e_json_nao_ganham_segunda_tentativa(resposta, recusa):
    fonte = PortalDeTeste({URL_1: resposta})
    portal = fonte.portal()
    assert leitor.ler_com_falha(portal, chave(1)) == (
        None, {"pedido": "contrato", "codigo": resposta[0], "tentativas": 1})
    assert fonte.pedidos == [URL_1] and fonte.esperas == [] and portal.recusa == recusa
    nos_termos = PortalDeTeste({URL_1: (200, {"dataVigenciaFim": "2026-12-31"}), URL_1 + "/termos": resposta})
    portal = nos_termos.portal()
    assert leitor.ler_com_falha(portal, chave(1)) == (
        None, {"pedido": "termos", "codigo": resposta[0], "tentativas": 1})
    assert nos_termos.pedidos == [URL_1, URL_1 + "/termos"] and portal.recusa == recusa


def test_a_rodada_le_a_fila_grava_o_que_achou_e_para_quando_o_tempo_acaba(con, monkeypatch):
    """A rodada chama as operações como a Lambda banco as executa, e a hora do banco fica presa em 09/12/2026 para a
    fila do teste não mudar com o calendário."""
    monkeypatch.setattr(db, "agora_iso", lambda: AGORA)
    with db.escrever(con):  # fica na fila só o contrato 2, que venceu em 01/10/2026
        con.execute("DELETE FROM publicacao WHERE chave_origem = %s", (chave(1),))
    fonte = PortalDeTeste({URL_2: (200, {"dataVigenciaFim": "2026-10-01"}),
                           URL_2 + "/termos": (200, [{"dataVigenciaFim": "2099-10-01", "tipoTermoContratoId": 2}])})

    def pedir(pedido: dict) -> dict:
        return banco.executar(con, pedido["op"], {campo: valor for campo, valor in pedido.items() if campo != "op"})

    agora = datetime(2026, 12, 9, 10)
    assert leitor.conferir(pedir, fonte.portal(), agora, tem_tempo=lambda: False) == {
        "na_fila": 1, "conferidos": 0, "gravados": 0, "sem_resposta": 0, "prorrogados": 0, "rescindidos": 0,
        "com_termo": 0, "com_fim_nos_termos": 0, "parou_no_teto": False, "contratos_com_termo": [],
        "falhas": [], "pedidos_ao_portal": 0, "segundas_tentativas": 0, "recusa_do_portal": None}
    assert leitor.conferir(pedir, fonte.portal(), agora) == {
        "na_fila": 1, "conferidos": 1, "gravados": 1, "sem_resposta": 0, "prorrogados": 1, "rescindidos": 0,
        "com_termo": 1, "com_fim_nos_termos": 1, "parou_no_teto": False, "contratos_com_termo": [chave(2)],
        "falhas": [], "pedidos_ao_portal": 2, "segundas_tentativas": 0, "recusa_do_portal": None}
    linha = con.execute("SELECT * FROM publicacao WHERE conferida_em IS NOT NULL").fetchone()
    assert (linha["chave_origem"], linha["fim_da_vigencia_nos_aditivos"], linha["aditivos"]) == (chave(2), "2099-10-01", 1)
    assert leitor.conferir(pedir, fonte.portal(), agora)["na_fila"] == 0  # prorrogado, não volta à fila


def test_a_rodada_conta_o_contrato_sem_resposta_e_nao_grava_nada_dele(con, monkeypatch):
    monkeypatch.setattr(db, "agora_iso", lambda: AGORA)
    with db.escrever(con):
        con.execute("DELETE FROM publicacao WHERE chave_origem = %s", (chave(1),))

    def pedir(pedido: dict) -> dict:
        return banco.executar(con, pedido["op"], {campo: valor for campo, valor in pedido.items() if campo != "op"})

    resumo = leitor.conferir(pedir, PortalDeTeste({}).portal(), datetime(2026, 12, 9, 10))
    assert (resumo["na_fila"], resumo["conferidos"], resumo["gravados"], resumo["sem_resposta"]) == (1, 0, 0, 1)
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao WHERE conferida_em IS NOT NULL").fetchone()["n"] == 0


def test_a_lambda_banco_devolve_a_fila_e_grava_a_conferencia(na_banco, com_a_lista, monkeypatch):
    monkeypatch.setattr(db, "agora_iso", lambda: AGORA)  # a fila não muda com o calendário
    assert {"prorrogacoes.a_conferir", "prorrogacoes.gravar"} <= set(banco.OPERACOES)
    dono = db.conectar("venda", na_banco)
    publicacao.gravar(dono, [contrato(2, vigencia_fim="2026-10-01")])
    dono.close()
    fila_da_lambda = banco.handler({"op": "prorrogacoes.a_conferir", "fonte": "pncp"}, None)
    assert fila_da_lambda["ok"] is True
    assert [item["chave_origem"] for item in fila_da_lambda["resultado"]["contratos"]] == [chave(2)]
    gravada = banco.handler({"op": "prorrogacoes.gravar", "conferencias": [conferida(2, aditivos=0)]}, None)
    assert gravada["ok"] is True and gravada["resultado"] == {"gravadas": 1, "sem_publicacao": 0}
    assert banco.handler({"op": "prorrogacoes.a_conferir", "fonte": "pncp"}, None)["resultado"]["contratos"] == []
    assert banco.handler({"op": "prorrogacoes.a_conferir"}, None)["ok"] is False
    assert banco.handler({"op": "prorrogacoes.a_conferir", "fonte": "pncp", "etapa": "contrato"}, None)["ok"] is False
    assert banco.handler({"op": "prorrogacoes.gravar", "conferencias": [{"fonte": "pncp"}]}, None)["ok"] is False
    assert banco.handler({"op": "prorrogacoes.gravar"}, None)["ok"] is False


def test_a_rodada_para_no_teto_de_pedidos_e_diz_qual_contrato_tinha_termo():
    """Sem banco: a fila e a gravação são de mentira, para o teste olhar só o teto e o resumo da rodada."""
    fila = [{"fonte": "pncp", "chave_origem": chave(n), "vigencia_fim": "2026-10-01"} for n in (1, 2, 3)]
    gravadas: list[dict] = []

    def pedir(pedido: dict) -> dict:
        if pedido["op"] == "prorrogacoes.a_conferir":
            return {"contratos": fila[: pedido["limite"]]}
        gravadas.extend(pedido["conferencias"])
        return {"gravadas": len(pedido["conferencias"])}

    respostas: dict = {}
    for n in (1, 2, 3):
        respostas[leitor.endereco(chave(n))] = (200, {"dataVigenciaFim": "2026-10-01"})
        respostas[leitor.endereco(chave(n)) + "/termos"] = (204, None)
    respostas[leitor.endereco(chave(2)) + "/termos"] = (200, [{"tipoTermoContratoId": 3}])  # apostilamento sem data
    agora = datetime(2026, 12, 9, 10)
    resumo = leitor.conferir(pedir, PortalDeTeste(respostas).portal(), agora, teto_de_pedidos=5)
    assert (resumo["conferidos"], resumo["gravados"], resumo["pedidos_ao_portal"], resumo["parou_no_teto"]) == (2, 2, 4, True)
    assert (resumo["com_termo"], resumo["com_fim_nos_termos"], resumo["contratos_com_termo"]) == (1, 0, [chave(2)])
    assert [gravada["chave_origem"] for gravada in gravadas] == [chave(1), chave(2)]
    sem_teto = leitor.conferir(pedir, PortalDeTeste(respostas).portal(), agora)
    assert (sem_teto["conferidos"], sem_teto["pedidos_ao_portal"], sem_teto["parou_no_teto"]) == (3, 6, False)


@pytest.mark.parametrize("valor, esperado", [(None, 120), ("40", 40), ("1", 120), ("muitos", 120)])
def test_o_teto_de_pedidos_vem_da_variavel_da_funcao_e_o_valor_errado_cai_no_padrao(monkeypatch, valor, esperado):
    if valor is None:
        monkeypatch.delenv("CARGA_PEDIDOS_PRORROGACAO", raising=False)
    else:
        monkeypatch.setenv("CARGA_PEDIDOS_PRORROGACAO", valor)
    assert leitor.teto_do_ambiente() == esperado


def test_a_entrada_da_funcao_pede_a_fila_do_tamanho_do_teto_e_escreve_o_resumo_no_log(monkeypatch, capsys):
    pedidos: list[dict] = []

    class BancoDeTeste:
        def __init__(self, cliente: object, funcao: str) -> None:
            assert funcao == "banco-de-teste"

        def _pedir(self, pedido: dict) -> dict:
            pedidos.append(pedido)
            return {"compras": [], "total": 0} if pedido["op"] == "compras_abertas.a_conferir" else {"contratos": []}

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda nome: None))
    monkeypatch.setattr(leitor.publicacao, "BancoLambda", BancoDeTeste)
    monkeypatch.setenv("CARGA_FUNCAO_BANCO", "banco-de-teste")
    monkeypatch.setenv("CARGA_PEDIDOS_PRORROGACAO", "40")
    resumo = leitor.handler({}, None)
    # as duas filas vazias, nada a gravar: primeiro as compras abertas, depois a prorrogação
    assert [pedido["op"] for pedido in pedidos] == ["compras_abertas.a_conferir", "prorrogacoes.a_conferir"]
    assert pedidos[1]["limite"] == 20 and resumo["na_fila"] == 0  # 40 pedidos são 20 contratos
    assert resumo["compras_abertas"]["na_fila"] == 0
    linha = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (linha["conferencia"], linha["teto_de_pedidos"], linha["pedidos_ao_portal"]) == ("prorrogacao", 40, 0)
    assert linha["compras_abertas"]["abertas_com_produto"] == 0


def test_o_resumo_da_rodada_diz_o_codigo_e_a_chave_de_cada_contrato_sem_resposta():
    pedir, gravadas = fila_de_mentira()
    boa = (200, {"dataVigenciaFim": "2026-10-01"})
    fonte = PortalDeTeste({
        leitor.endereco(chave(1)): (503, None),  # o Portal fora nas duas tentativas
        leitor.endereco(chave(2)): boa, leitor.endereco(chave(2)) + "/termos": OSError,  # a rede fora nos termos
        leitor.endereco(chave(3)): [(500, None), boa], leitor.endereco(chave(3)) + "/termos": (204, None),
    })
    resumo = leitor.conferir(pedir, fonte.portal(), datetime(2026, 12, 9, 10))
    assert resumo["falhas"] == [
        {"chave_origem": chave(1), "pedido": "contrato", "codigo": 503, "tentativas": 2},
        {"chave_origem": chave(2), "pedido": "termos", "codigo": 0, "tentativas": 2}]
    assert (resumo["sem_resposta"], resumo["conferidos"], resumo["gravados"]) == (2, 1, 1)
    assert (resumo["pedidos_ao_portal"], resumo["segundas_tentativas"], resumo["recusa_do_portal"]) == (8, 3, None)
    assert [gravada["chave_origem"] for gravada in gravadas] == [chave(3)]  # a segunda tentativa salvou o contrato 3


def test_a_rodada_para_de_pedir_na_primeira_recusa_do_portal():
    pedir, gravadas = fila_de_mentira()
    fonte = PortalDeTeste({leitor.endereco(chave(1)): (429, None)})
    resumo = leitor.conferir(pedir, fonte.portal(), datetime(2026, 12, 9, 10))
    assert fonte.pedidos == [leitor.endereco(chave(1))]  # os contratos 2 e 3 não são pedidos
    assert resumo["falhas"] == [{"chave_origem": chave(1), "pedido": "contrato", "codigo": 429, "tentativas": 1}]
    assert (resumo["sem_resposta"], resumo["conferidos"], resumo["recusa_do_portal"]) == (1, 0, "HTTP 429")
    assert gravadas == []


def funcao_de_teste(monkeypatch, fonte: PortalDeTeste, compras: list[dict], contratos: list[dict]) -> None:
    """Prepara a entrada da função com o banco de mentira e o Portal de teste no lugar do Portal de verdade."""

    class BancoDeTeste:
        def __init__(self, cliente: object, funcao: str) -> None:
            assert funcao == "banco-de-teste"

        def _pedir(self, pedido: dict) -> dict:
            if pedido["op"] == "compras_abertas.a_conferir":
                return {"compras": compras, "total": len(compras)}
            if pedido["op"] == "prorrogacoes.a_conferir":
                return {"contratos": contratos}
            return {"gravadas": len(pedido.get("conferencias", [])), "atualizadas": len(pedido.get("situacoes", []))}

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda nome: None))
    monkeypatch.setattr(leitor.publicacao, "BancoLambda", BancoDeTeste)
    monkeypatch.setattr(leitor, "Portal", fonte.portal)
    monkeypatch.setenv("CARGA_FUNCAO_BANCO", "banco-de-teste")
    monkeypatch.delenv("CARGA_PEDIDOS_PRORROGACAO", raising=False)


def test_a_linha_de_log_da_funcao_diz_o_codigo_e_a_chave_do_contrato_que_falhou(monkeypatch, capsys):
    fonte = PortalDeTeste({URL_1: (503, None)})
    funcao_de_teste(monkeypatch, fonte, compras=[],
                    contratos=[{"fonte": "pncp", "chave_origem": chave(1), "vigencia_fim": "2026-10-01"}])
    leitor.handler({}, None)
    linha = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert linha["falhas"] == [{"chave_origem": chave(1), "pedido": "contrato", "codigo": 503, "tentativas": 2}]
    assert (linha["sem_resposta"], linha["segundas_tentativas"], linha["recusa_do_portal"]) == (1, 1, None)
    assert fonte.pedidos == [URL_1, URL_1] and fonte.esperas == [6.0, 3.0]


def test_a_recusa_nas_compras_abertas_segura_tambem_os_pedidos_da_prorrogacao(monkeypatch, capsys):
    compra, outra = "11111111000111-1-000001/2025", "11111111000111-1-000002/2025"
    fonte = PortalDeTeste({leitor.endereco_da_compra(compra): (403, None)})
    funcao_de_teste(monkeypatch, fonte,
                    compras=[{"fonte": "pncp", "chave_origem": compra}, {"fonte": "pncp", "chave_origem": outra}],
                    contratos=[{"fonte": "pncp", "chave_origem": chave(1), "vigencia_fim": "2026-10-01"}])
    leitor.handler({}, None)
    linha = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert fonte.pedidos == [leitor.endereco_da_compra(compra)]  # nem a segunda compra nem o contrato são pedidos
    assert linha["compras_abertas"]["falhas"] == [{"chave_origem": compra, "codigo": 403, "tentativas": 1}]
    assert linha["compras_abertas"]["recusa_do_portal"] == "HTTP 403"
    assert (linha["recusa_do_portal"], linha["conferidos"], linha["pedidos_ao_portal"]) == ("HTTP 403", 0, 0)


def test_o_terraform_cria_a_conferencia_de_prorrogacao_com_relogio_diario_teto_e_chave_para_desligar():
    pasta = Path(__file__).resolve().parent.parent / "carga_mapa"
    tf = (pasta / "terraform" / "prorrogacao.tf").read_text(encoding="utf-8")
    funcao = re.search(r'resource "aws_lambda_function" "prorrogacao" \{(.+?)\n\}', tf, re.DOTALL).group(1)
    assert 'command = ["carga_mapa.prorrogacao.handler"]' in funcao and re.search(r"timeout\s*=\s*900\b", funcao)
    assert re.search(r"image_uri\s*=\s*var\.imagem_laco_uri", funcao)  # a mesma imagem do leitor
    assert re.search(r"CARGA_PEDIDOS_PRORROGACAO\s*=\s*tostring\(var\.pedidos_conferencia_prorrogacao\)", funcao)
    assert re.search(r"CARGA_FUNCAO_BANCO\s*=\s*var\.funcao_banco", funcao)
    # A conferência não lê nem grava cursor no S3. Desde 13/12/2026 o nome do bucket entra na função só para a rodada
    # das dúvidas da classificação, que anda de carona nela e grava em outra pasta (carga_mapa/duvidas.py).
    assert re.search(r"CARGA_BALDE\s*=\s*aws_s3_bucket\.dados\.bucket", funcao)
    programa = (pasta / "prorrogacao.py").read_text(encoding="utf-8")
    assert "chave_estado" not in programa and "chave_reserva" not in programa and "chave_releitura" not in programa
    relogio = re.search(r'resource "aws_scheduler_schedule" "prorrogacao" \{(.+?)\n\}', tf, re.DOTALL).group(1)
    assert re.search(r"schedule_expression\s*=\s*var\.horario_conferencia_prorrogacao", relogio)
    assert 'schedule_expression_timezone = "America/Sao_Paulo"' in relogio and "maximum_retry_attempts = 0" in relogio
    assert re.search(r'state\s*=\s*local\.prorrogacao_ligada \? "ENABLED" : "DISABLED"', relogio)
    assert "prorrogacao_ligada = var.conferencia_prorrogacao_ligada" in tf
    variaveis = (pasta / "terraform" / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "conferencia_prorrogacao_ligada" \{[^}]*default\s*=\s*true', variaveis, re.DOTALL)
    assert re.search(r'variable "pedidos_conferencia_prorrogacao" \{[^}]*default\s*=\s*120\b', variaveis, re.DOTALL)
    assert re.search(r'variable "horario_conferencia_prorrogacao" \{[^}]*default\s*=\s*"cron\(45 8 \* \* \? \*\)"',
                     variaveis, re.DOTALL)  # uma vez por dia, às 08:45, depois de o Portal voltar da madrugada
    laco_tf = (pasta / "terraform" / "laco.tf").read_text(encoding="utf-8")
    assert "aws_cloudwatch_log_group.prorrogacao.arn" in laco_tf  # o papel escreve no log da função nova
    assert laco_tf.count("aws_lambda_function.prorrogacao[0]") == 2  # a rodada sem repetição e o relógio que a chama
    imagem = (pasta / "Dockerfile").read_text(encoding="utf-8")
    assert "pncp.py prorrogacao.py publicacao.py rodada.py ${LAMBDA_TASK_ROOT}" in imagem  # a entrada vai na imagem do laço
    assert leitor.MARGEM_MS == 165_000 and leitor.PEDIDOS_POR_RODADA == 120


def test_o_alarme_da_conferencia_de_prorrogacao_liga_com_um_erro_e_volta_ao_normal_em_minutos():
    """A conferência roda uma vez por dia, então um erro já liga o alarme. A janela era de 1 hora desde 13/12/2026, para
    o erro do dia seguinte avisar de novo, e é de 5 minutos desde 22/12/2026 (Decisão 95), porque com 1 hora um erro só
    prendia o alarme umas 3 horas. O molde é o alarme do leitor, que roda de 15 em 15 minutos e por isso espera 3 erros
    em 1 hora."""
    pasta = Path(__file__).resolve().parent.parent / "carga_mapa"
    tf = (pasta / "terraform" / "prorrogacao.tf").read_text(encoding="utf-8")
    alarme = re.search(r'resource "aws_cloudwatch_metric_alarm" "prorrogacao_com_erro" \{(.+?)\n\}', tf,
                       re.DOTALL).group(1)
    assert re.search(r'alarm_name\s*= "\$\{local\.nome_prorrogacao\}-com-erro"', alarme)
    assert re.search(r'namespace\s*= "AWS/Lambda"', alarme) and re.search(r'metric_name\s*= "Errors"', alarme)
    assert re.search(r"period\s*= 300\b", alarme) and re.search(r"evaluation_periods\s*= 4\b", alarme)
    assert re.search(r"datapoints_to_alarm\s*= 1\b", alarme)  # um erro basta, e as 4 janelas cobrem os 900 s da função
    assert re.search(r"threshold\s*= 1\b", alarme) and re.search(r'treat_missing_data\s*= "notBreaching"', alarme)
    assert "FunctionName = aws_lambda_function.prorrogacao[0].function_name" in alarme
    molde = (pasta / "terraform" / "laco.tf").read_text(encoding="utf-8")
    assert re.search(r"period\s*= 3600\b", molde) and re.search(r"threshold\s*= 3\b", molde)
