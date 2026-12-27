"""Os órgãos com potencial de compra, entregues pela aba "Órgãos com potencial" da planilha (14/12/2026).

Decisão do Ramon de 14/12/2026: "A entrega dos órgãos potenciais deve acontecer por planilha, assim como as dúvidas".
O arquivo confere as duas pontas, sem rede:
1- a operação situacao_do_orgao.orgaos_com_potencial da função do banco (contato/situacao.py), no Postgres de teste,
   com os órgãos e o dia de tests/test_situacao.py. A regra de quem ainda não tem o produto é a da consulta da
   situação, e um teste compara as duas respostas linha por linha.
2- a rodada que escreve a aba (carga_mapa/orgaos_com_potencial.py) e a carona dela na função da conferência de
   prorrogação, com a API do Google e a função do banco simuladas.
"""
from __future__ import annotations

import json
import re
import sys
import types
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

from carga_mapa import orgaos_com_potencial as aba
from carga_mapa import planilha_das_duvidas as pl
from carga_mapa import prorrogacao as funcao_da_conferencia
from contato import publicacao, situacao
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_duvidas_da_classificacao import ID_DA_PLANILHA, PEM_DE_TESTE
from tests.test_situacao import (  # noqa: F401 - fixtures
    AGORA,
    PARES,
    cnpj,
    com_a_lista,
    con,
    consultar,
    gravar_lido,
    ler_o_periodo,
    pub,
)

RAIZ = Path(__file__).resolve().parents[1]
NOMES = {"ouvidoria": "Ouvidoria, e-SIC e pesquisa", "atendimento": "Atendimento ao cidadão"}
VALE = {"vigencia_fim": "2027-12-31"}        # vale por mais de 120 dias depois do dia do teste (09/12/2026)
VENCEU = {"vigencia_fim": "2026-10-01"}
VENCE_LOGO = {"vigencia_fim": "2027-02-01"}  # acaba 54 dias depois do dia do teste
COMPRA_ABERTA = {"etapa": "compra", "encerra_em": "2026-12-20T18:00:00-03:00"}


def potencial(con, **argumentos) -> dict:
    return situacao.orgaos_com_potencial(con, agora=AGORA, pares=PARES, nomes=NOMES, **argumentos)


def por_orgao(resposta: dict) -> dict[int, dict]:
    return {int(orgao["cnpj_do_orgao"]): orgao for orgao in resposta["orgaos"]}


def seis_casos(con) -> None:
    """Um órgão em cada caso da regra: tem, tem tudo, contrato vencido, vence, em dúvida e compra aberta."""
    gravar_lido(con, [pub(1, 1, **VALE), pub(2, 1, **VALE), pub(11, 1, **VENCEU), pub(12, 1, **VENCE_LOGO),
                      pub(22, 1, **COMPRA_ABERTA)])
    publicacao.gravar(con, [pub(21, 1, **VALE)])  # achado pelo termo e ainda não lido: vale como dúvida
    ler_o_periodo(con)


# ---------- a operação da função do banco ----------

def test_o_orgao_sem_contrato_nenhum_entra_com_todos_os_produtos_do_tipo_dele(con):
    ler_o_periodo(con)
    resposta = potencial(con)
    # só os tipos que compram algum produto têm linha: as três prefeituras e as três Câmaras do mapa do teste
    assert sorted(por_orgao(resposta)) == [1, 2, 11, 12, 21, 22] and resposta["orgaos_lidos"] == 6
    assert resposta["proxima"] is None and resposta["periodo_lido_inteiro"] is True
    assert resposta["dias_para_vencer"] == situacao.DIAS_PARA_VENCER and resposta["produtos"] == NOMES
    prefeitura, camara = por_orgao(resposta)[1], por_orgao(resposta)[2]
    assert prefeitura == {"cnpj_do_orgao": cnpj(1), "orgao": "MUNICIPIO DE A", "tipo_de_orgao": "prefeitura",
                          "municipio": "Cidade A", "uf": "MG", "ainda_nao_tem": ["ouvidoria", "atendimento"],
                          "contrato_vencido": [], "vence": [], "comprando_agora": [], "em_duvida": []}
    assert camara["ainda_nao_tem"] == ["ouvidoria"] and camara["tipo_de_orgao"] == "camara"


def test_o_periodo_que_ainda_nao_foi_lido_inteiro_nao_tira_ninguem_da_lista(con):
    resposta = potencial(con)
    assert resposta["periodo_lido_inteiro"] is False and len(resposta["orgaos"]) == 6


def test_cada_caso_da_regra_cai_na_coluna_certa_e_quem_tem_tudo_sai(con):
    seis_casos(con)
    orgaos = por_orgao(potencial(con))
    # a Câmara de A tem o único produto vendido a ela e sai. A prefeitura de A tem a ouvidoria e fica pelo atendimento.
    assert 2 not in orgaos and orgaos[1]["ainda_nao_tem"] == ["atendimento"]
    assert (orgaos[1]["contrato_vencido"], orgaos[1]["vence"], orgaos[1]["em_duvida"]) == ([], [], [])
    assert orgaos[11]["ainda_nao_tem"] == ["ouvidoria", "atendimento"] and orgaos[11]["contrato_vencido"] == ["ouvidoria"]
    assert orgaos[12]["vence"] == ["ouvidoria"] and orgaos[12]["contrato_vencido"] == []
    # o contrato em dúvida que vale por mais de 120 dias não conta como "tem": o órgão continua na lista, sinalizado
    assert orgaos[21]["em_duvida"] == ["ouvidoria"] and "ouvidoria" in orgaos[21]["ainda_nao_tem"]
    assert (orgaos[21]["vence"], orgaos[21]["contrato_vencido"]) == ([], [])
    assert orgaos[22]["comprando_agora"] == ["ouvidoria"] and orgaos[22]["ainda_nao_tem"] == ["ouvidoria"]


def test_a_lista_e_a_consulta_da_situacao_dizem_a_mesma_coisa_linha_por_linha(con):
    seis_casos(con)
    da_consulta = consultar(con, limite=500)["linhas"]
    falta_na_consulta: dict[str, list[str]] = {}
    for linha in da_consulta:
        assert linha["ainda_nao_tem"] is (linha["situacao"] != situacao.TEM)
        if linha["ainda_nao_tem"]:
            falta_na_consulta.setdefault(linha["cnpj_do_orgao"], []).append(linha["produto"])
    da_lista = {orgao["cnpj_do_orgao"]: sorted(orgao["ainda_nao_tem"]) for orgao in potencial(con)["orgaos"]}
    assert da_lista == {orgao: sorted(produtos) for orgao, produtos in falta_na_consulta.items()}
    por_situacao = {(linha["cnpj_do_orgao"], linha["produto"]): linha for linha in da_consulta}
    for orgao in potencial(con)["orgaos"]:
        for campo, nome in (("contrato_vencido", situacao.CONTRATO_VENCIDO), ("vence", situacao.VENCE),
                            ("comprando_agora", situacao.COMPRANDO_AGORA)):
            assert orgao[campo] == [produto for produto in orgao["ainda_nao_tem"]
                                    if por_situacao[(orgao["cnpj_do_orgao"], produto)]["situacao"] == nome]
        assert orgao["em_duvida"] == [produto for produto in orgao["ainda_nao_tem"]
                                      if por_situacao[(orgao["cnpj_do_orgao"], produto)]["contratos_em_duvida"] > 0]


def test_a_regra_de_quem_ainda_nao_tem_mora_numa_constante_so(con, monkeypatch):
    assert situacao.SITUACOES_EM_QUE_O_ORGAO_JA_TEM == (situacao.TEM,)
    assert [nome for nome in situacao.SITUACOES if not situacao.ainda_nao_tem(nome)] == [situacao.TEM]
    seis_casos(con)
    # trocar a constante muda a consulta e a lista de uma vez, sem outro lugar para mexer
    monkeypatch.setattr(situacao, "SITUACOES_EM_QUE_O_ORGAO_JA_TEM", (situacao.TEM, situacao.SEM_EVIDENCIA))
    assert consultar(con, cnpj=cnpj(1), produto="atendimento")["linhas"][0]["ainda_nao_tem"] is False
    assert 1 not in por_orgao(potencial(con))


def test_o_corte_e_um_parametro_desligado_por_padrao(con):
    seis_casos(con)
    assert potencial(con)["so_com_contrato_ou_compra"] is False and sorted(por_orgao(potencial(con))) == [1, 11, 12, 21, 22]
    cortada = potencial(con, so_com_contrato_ou_compra=True)
    # a prefeitura de A só tem o atendimento em falta, sem contrato nem compra achados, e sai com o corte
    assert cortada["so_com_contrato_ou_compra"] is True and sorted(por_orgao(cortada)) == [11, 12, 21, 22]
    assert cortada["orgaos_lidos"] == 6


def test_as_paginas_pelo_cnpj_somam_a_lista_inteira(con):
    seis_casos(con)
    inteira, juntada, depois_de, paginas = potencial(con)["orgaos"], [], None, 0
    while True:
        pagina = potencial(con, limite=2, depois_de=depois_de)
        assert pagina["orgaos_lidos"] <= 2
        juntada, depois_de, paginas = juntada + pagina["orgaos"], pagina["proxima"], paginas + 1
        if depois_de is None:
            break
    assert juntada == inteira and paginas == 3


def test_a_operacao_esta_na_lista_fechada_da_funcao_do_banco_e_recusa_pedido_torto(con):
    assert "situacao_do_orgao.orgaos_com_potencial" in banco.OPERACOES
    ler_o_periodo(con)
    resposta = banco.executar(con, "situacao_do_orgao.orgaos_com_potencial", {"limite": 2000})
    assert len(resposta["orgaos"]) == 6 and json.dumps(resposta)  # com o catálogo de verdade, e a resposta cabe em JSON
    assert set(resposta["orgaos"][0]["ainda_nao_tem"]) <= set(resposta["produtos"])
    with pytest.raises(EventoInvalido, match="so depois_de, limite e so_com_contrato_ou_compra"):
        banco.executar(con, "situacao_do_orgao.orgaos_com_potencial", {"produto": "ouvidoria"})
    for torto in ({"limite": 2001}, {"depois_de": ["a", "b"]}, {"so_com_contrato_ou_compra": "sim"}):
        with pytest.raises(PedidoInvalido):
            banco.executar(con, "situacao_do_orgao.orgaos_com_potencial", torto)


# ---------- a rodada que escreve a aba ----------

def orgao(numero: int, tipo: str = "prefeitura", municipio: str = "Cidade A", uf: str = "MG", **listas) -> dict:
    return {"cnpj_do_orgao": cnpj(numero), "orgao": f"ORGAO {numero}", "tipo_de_orgao": tipo, "municipio": municipio,
            "uf": uf, "ainda_nao_tem": ["ouvidoria"], "contrato_vencido": [], "vence": [], "comprando_agora": [],
            "em_duvida": [], **listas}


def pagina(orgaos: list[dict], proxima: str | None = None) -> dict:
    return {"hoje": "2026-12-14", "periodo_lido_inteiro": True, "dias_para_vencer": 120, "produtos": NOMES,
            "so_com_contrato_ou_compra": False, "orgaos_lidos": len(orgaos), "orgaos": orgaos, "proxima": proxima}


class _Banco:
    """A função do banco simulada: devolve as páginas na ordem e anota cada pedido."""

    def __init__(self, paginas: list[dict]) -> None:
        self.paginas, self.pedidos = list(paginas), []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        return self.paginas[len(self.pedidos) - 1]


class _Google:
    """A API do Google Sheets e o endereço do token: as abas ficam na memória, e cada pedido é anotado."""

    def __init__(self, abas: dict | None = None, grade: int = 1000, codigo_de_erro: int | None = None,
                 falha_na_gravacao: int | None = None) -> None:
        self.abas = {titulo: [list(linha) for linha in linhas] for titulo, linhas in (abas or {}).items()}
        self.grade, self.codigo_de_erro, self.falha_na_gravacao = grade, codigo_de_erro, falha_na_gravacao
        self.pedidos, self.mudancas, self.gravacoes = [], [], 0

    def __call__(self, metodo: str, url: str, cabecalhos: dict, corpo: bytes | None) -> dict:
        self.pedidos.append((metodo, urllib.parse.unquote(url)))
        if url == pl.ENDERECO_DO_TOKEN:
            return {"access_token": "token-de-teste", "expires_in": 3600}
        if self.codigo_de_erro:
            raise urllib.error.HTTPError(url, self.codigo_de_erro, "recusado", None, None)
        caminho = urllib.parse.unquote(url.removeprefix(f"{pl.API}/{ID_DA_PLANILHA}"))
        dados = json.loads(corpo) if corpo else None
        if caminho.startswith("?fields="):
            return {"sheets": [{"properties": {"sheetId": numero, "title": titulo,
                                               "gridProperties": {"rowCount": max(self.grade, len(linhas))}}}
                               for numero, (titulo, linhas) in enumerate(self.abas.items())]}
        if caminho == ":batchUpdate":
            for pedido in dados["requests"]:
                if "addSheet" in pedido:
                    self.abas[pedido["addSheet"]["properties"]["title"]] = []
                if "appendDimension" in pedido:
                    self.grade += pedido["appendDimension"]["length"]
                self.mudancas.append(pedido)
            return {}
        casou = re.match(r"/values/'(.+)'!A(\d+)(?::H(\d+))?(:clear)?(\?valueInputOption=RAW)?$", caminho)
        linhas, inicio = self.abas[casou.group(1)], int(casou.group(2))
        if casou.group(4):
            assert metodo == "POST" and int(casou.group(3)) <= self.grade  # limpar além da grade é erro na API
            del linhas[inicio - 1:]
            return {}
        assert metodo == "PUT" and casou.group(5), "a aba só recebe gravação em modo RAW, e nunca leitura"
        self.gravacoes += 1
        if self.falha_na_gravacao == self.gravacoes:
            raise urllib.error.HTTPError(url, 500, "caiu", None, None)
        assert inicio - 1 + len(dados["values"]) <= self.grade  # gravar além da grade é erro na API de verdade
        linhas[inicio - 1:inicio - 1 + len(dados["values"])] = dados["values"]
        return {}


def _planilha(google: _Google) -> pl.Planilha:
    conta = {"client_email": "robo@projeto-de-teste.iam.gserviceaccount.com", "private_key": PEM_DE_TESTE}
    return pl.Planilha(conta, ID_DA_PLANILHA, http=google, relogio=lambda: 1_800_000_000)


def test_a_lista_pede_pagina_por_pagina_e_so_manda_o_corte_quando_ele_esta_ligado():
    do_banco = _Banco([pagina([orgao(1)], proxima=cnpj(1)), pagina([orgao(2)])])
    lista = aba.listar(do_banco)
    assert do_banco.pedidos == [{"op": aba.OPERACAO, "limite": aba.PAGINA},
                                {"op": aba.OPERACAO, "limite": aba.PAGINA, "depois_de": cnpj(1)}]
    assert [item["cnpj_do_orgao"] for item in lista["orgaos"]] == [cnpj(1), cnpj(2)]
    assert (lista["paginas"], lista["orgaos_do_mapa_lidos"], lista["incompleta"]) == (2, 2, False)
    cortado = _Banco([pagina([])])
    aba.listar(cortado, so_com_contrato_ou_compra=True)
    assert cortado.pedidos == [{"op": aba.OPERACAO, "limite": aba.PAGINA, "so_com_contrato_ou_compra": True}]


def test_as_linhas_saem_em_quatro_grupos_e_dentro_do_grupo_em_ordem_de_estado_municipio_e_orgao():
    linhas = aba.linhas_da_aba([
        orgao(22, "camara", "Cidade C", "SP", comprando_agora=["ouvidoria"]),
        orgao(12, "camara", "Cidade B"),
        orgao(31, uf="AC", em_duvida=["ouvidoria"]),
        orgao(32, municipio="Cidade Z", uf="SP", vence=["ouvidoria"]),
        orgao(33, uf="AC", vence=["ouvidoria"], em_duvida=["ouvidoria"]),
        orgao(34, municipio="Cidade Z", uf="SP", contrato_vencido=["ouvidoria"]),
        orgao(11, municipio="Cidade B", ainda_nao_tem=["ouvidoria", "atendimento"], contrato_vencido=["ouvidoria"],
              vence=["atendimento"], em_duvida=["atendimento"]),
        orgao(7, "saae"), orgao(2, "camara"), orgao(1)], NOMES)
    assert [linha[0] for linha in linhas] == [
        "ORGAO 11", "ORGAO 34",                                 # com algum sistema de contrato vencido (MG antes de SP)
        "ORGAO 33", "ORGAO 32",                                 # com contrato que vence em até 120 dias (AC antes de SP)
        "ORGAO 31",                                             # só com dúvida
        "ORGAO 1", "ORGAO 2", "ORGAO 7", "ORGAO 12", "ORGAO 22"]  # sem contrato conhecido, em ordem alfabética
    # o órgão entra no primeiro grupo em que tem algum produto, e o que só tem compra aberta fica no último
    assert [aba.grupo_da_ordem(item) for item in (
        orgao(1, contrato_vencido=["a"], vence=["b"], em_duvida=["c"]), orgao(1, vence=["b"], em_duvida=["c"]),
        orgao(1, em_duvida=["c"]), orgao(1, comprando_agora=["d"]), orgao(1))] == [0, 1, 2, 3, 3]
    assert [linha[1] for linha in linhas[5:8]] == ["Prefeitura", "Câmara", "Outro (serviço de água e esgoto)"]
    assert linhas[0] == ["ORGAO 11", "Prefeitura", "Cidade B", "MG",
                         "Ouvidoria, e-SIC e pesquisa | Atendimento ao cidadão", "Ouvidoria, e-SIC e pesquisa",
                         "Atendimento ao cidadão", "Atendimento ao cidadão"]
    # a compra aberta não tem coluna: o produto dela fica só na lista dos sistemas que o órgão ainda não tem
    assert linhas[9] == ["ORGAO 22", "Câmara", "Cidade C", "SP", "Ouvidoria, e-SIC e pesquisa", "", "", ""]
    assert all(len(linha) == 8 for linha in linhas) and len(aba.cabecalho(120)) == 8
    assert aba.cabecalho(120)[6] == "Vence em até 120 dias"


def test_a_aba_e_criada_reescrita_em_pedacos_e_nunca_lida(monkeypatch):
    monkeypatch.setattr(aba, "LINHAS_POR_GRAVACAO", 2)
    velha = [aba.cabecalho(120)] + [[f"ORGAO VELHO {n}", "", "", "", "", "", "", "digitado pela pessoa"] for n in range(9)]
    google = _Google({pl.ABA_ABERTAS: [pl.CABECALHO_ABERTAS], aba.ABA: velha}, grade=10)
    do_banco = _Banco([pagina([orgao(1), orgao(2, "camara")], proxima=cnpj(2)), pagina([orgao(11, municipio="Cidade B")])])
    resumo = aba.rodar(do_banco, _planilha(google))
    assert resumo == {"aba": "Órgãos com potencial", "atualizada": True, "linhas": 3, "so_com_contrato_ou_compra": False,
                      "paginas": 2, "orgaos_do_mapa_lidos": 3, "periodo_lido_inteiro": True, "hoje": "2026-12-14"}
    aba.conferir(resumo)
    # a aba ficou só com a tabela de hoje: o que a pessoa digitou na rodada anterior sumiu, e a outra aba não mudou
    assert google.abas[aba.ABA] == [aba.cabecalho(120), *aba.linhas_da_aba(
        [orgao(1), orgao(2, "camara"), orgao(11, municipio="Cidade B")], NOMES)]
    assert google.abas[pl.ABA_ABERTAS] == [pl.CABECALHO_ABERTAS] and google.gravacoes == 2
    assert google.mudancas[-1]["updateSheetProperties"]["properties"]["gridProperties"] == {"frozenRowCount": 1}
    # só de leitura para a pessoa: o único GET da rodada é a lista das abas, e nenhum pedido lê os valores da aba
    assert [url for metodo, url in google.pedidos if metodo == "GET"] == [
        f"{pl.API}/{ID_DA_PLANILHA}?fields=sheets.properties(sheetId,title,gridProperties.rowCount)"]
    # a aba que falta é criada, e a grade curta ganha linhas antes da gravação
    monkeypatch.setattr(aba, "LINHAS_POR_GRAVACAO", 1000)
    nova = _Google({pl.ABA_ABERTAS: []}, grade=2)
    muitos = [orgao(numero) for numero in range(1, 6)]
    assert aba.rodar(_Banco([pagina(muitos)]), _planilha(nova))["linhas"] == 5 and len(nova.abas[aba.ABA]) == 6
    assert [next(iter(mudanca)) for mudanca in nova.mudancas] == ["addSheet", "appendDimension", "updateSheetProperties"]
    assert nova.mudancas[1]["appendDimension"]["length"] == 4


def test_a_lista_incompleta_nao_toca_na_aba_e_vira_erro_para_o_alarme():
    google = _Google({aba.ABA: [aba.cabecalho(120), ["ORGAO DE ONTEM", "", "", "", "", "", "", ""]]})
    relogio = iter([True, False])
    resumo = aba.rodar(_Banco([pagina([orgao(1)], proxima=cnpj(1))]), _planilha(google), tem_tempo=lambda: next(relogio))
    assert resumo["atualizada"] is False and "incompleta" in resumo["erro"] and resumo["paginas"] == 1
    assert google.pedidos == [] and google.abas[aba.ABA][1][0] == "ORGAO DE ONTEM"
    with pytest.raises(aba.AbaDosOrgaosNaoEscrita, match="incompleta"):
        aba.conferir(resumo)


def test_a_planilha_que_falha_e_o_banco_que_recusa_entram_no_resumo_sem_segredo():
    recusada = aba.rodar(_Banco([pagina([orgao(1)])]), _planilha(_Google({aba.ABA: []}, codigo_de_erro=403)))
    assert recusada["atualizada"] is False and "recebeu o código 403" in recusada["erro"]
    assert "BEGIN" not in json.dumps(recusada) and "token-de-teste" not in json.dumps(recusada)
    no_meio = aba.rodar(_Banco([pagina([orgao(1)])]), _planilha(_Google({aba.ABA: []}, falha_na_gravacao=1)))
    assert no_meio["atualizada"] is False and "não foi reescrita inteira" in no_meio["erro"]

    def banco_que_recusa(pedido: dict) -> dict:
        raise RuntimeError("a Lambda banco recusou")

    sem_lista = aba.rodar(banco_que_recusa, _planilha(_Google({aba.ABA: []})))
    assert sem_lista["erro"] == "a lista dos órgãos não foi lida: RuntimeError: a Lambda banco recusou"
    sem_planilha = aba.rodar(_Banco([]), None, "sem a planilha: o parâmetro /contato/venda/chave não foi lido (X)")
    assert sem_planilha["erro"].startswith("sem a planilha") and sem_planilha["atualizada"] is False
    for resumo in (recusada, no_meio, sem_lista, sem_planilha):
        with pytest.raises(aba.AbaDosOrgaosNaoEscrita):
            aba.conferir(resumo)


# ---------- a carona na função da conferência de prorrogação ----------

class _BancoDaFuncao:
    pedidos: list[dict] = []

    def __init__(self, cliente: object, funcao: str) -> None:
        pass

    def _pedir(self, pedido: dict) -> dict:
        type(self).pedidos.append(pedido)
        if pedido["op"] == aba.OPERACAO:
            return pagina([orgao(1)])
        if pedido["op"] == "classificacoes.duvidas_abertas":
            return {"duvidas": [], "total": 0, "proxima": None, "versao_do_criterio": "2026-12-13", "texto_do_criterio": "t"}
        return {"compras": [], "total": 0} if pedido["op"] == "compras_abertas.a_conferir" else {"contratos": []}


@pytest.fixture
def funcao(monkeypatch, tmp_path):
    from carga_mapa import armazem as arm

    _BancoDaFuncao.pedidos = []
    google = _Google({aba.ABA: []})
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda nome: None))
    monkeypatch.setattr(funcao_da_conferencia.publicacao, "BancoLambda", _BancoDaFuncao)
    monkeypatch.setattr(funcao_da_conferencia.armazem, "ArmazemS3", lambda balde: arm.ArmazemPasta(tmp_path / balde))
    monkeypatch.setattr(funcao_da_conferencia.duvidas, "planilha_do_ambiente",
                        lambda clientes: {"planilha": _planilha(google), "sem_planilha": None})
    for nome, valor in {"CARGA_FUNCAO_BANCO": "banco-de-teste", "CARGA_BALDE": "balde-de-teste",
                        "CARGA_DUVIDAS_LIGADAS": "1", "CARGA_ORGAOS_COM_POTENCIAL_LIGADOS": "1"}.items():
        monkeypatch.setenv(nome, valor)
    return google


def _ops() -> list[str]:
    return [pedido["op"] for pedido in _BancoDaFuncao.pedidos]


def test_a_funcao_escreve_a_aba_depois_das_duvidas_e_antes_das_conferencias(funcao, capsys):
    resumo = funcao_da_conferencia.handler({}, None)
    assert _ops() == ["classificacoes.duvidas_abertas", aba.OPERACAO, "compras_abertas.a_conferir",
                      "prorrogacoes.a_conferir"]
    assert resumo["orgaos_com_potencial"]["atualizada"] is True and resumo["orgaos_com_potencial"]["linhas"] == 1
    assert funcao.abas[aba.ABA][1][0] == "ORGAO 1"
    no_log = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert no_log["orgaos_com_potencial"]["linhas"] == 1 and no_log["duvidas_da_classificacao"]["saida"]["lotes"] == 0


def test_a_falha_da_aba_nao_derruba_as_duvidas_nem_as_conferencias_e_sobe_no_fim(funcao, capsys):
    funcao.codigo_de_erro = 403  # a planilha recusa todo pedido: as dúvidas avisam, e a aba dos órgãos vira erro
    with pytest.raises(aba.AbaDosOrgaosNaoEscrita, match="403"):
        funcao_da_conferencia.handler({}, None)
    assert _ops() == ["classificacoes.duvidas_abertas", aba.OPERACAO, "compras_abertas.a_conferir",
                      "prorrogacoes.a_conferir"]
    no_log = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert no_log["conferencia"] == "prorrogacao" and "403" in no_log["orgaos_com_potencial"]["erro"]
    assert no_log["orgaos_com_potencial"]["atualizada"] is False
    # o resumo das dúvidas está inteiro e sem o campo erro: a falha da aba não entrou nele
    assert "erro" not in no_log["duvidas_da_classificacao"] and no_log["duvidas_da_classificacao"]["saida"]["lotes"] == 0


def test_o_evento_so_dos_orgaos_e_as_duas_chaves(funcao, monkeypatch, capsys):
    resumo = funcao_da_conferencia.handler({"op": "orgaos"}, None)
    assert _ops() == [aba.OPERACAO] and set(resumo) == {"orgaos_com_potencial"}
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["conferencia"] == "so_os_orgaos"
    # o evento só das dúvidas não escreve a aba
    _BancoDaFuncao.pedidos = []
    funcao_da_conferencia.handler({"op": "duvidas"}, None)
    assert _ops() == ["classificacoes.duvidas_abertas"]
    # com a chave do corte, o pedido leva o corte. Com a chave da aba desligada, a função não pede a lista.
    _BancoDaFuncao.pedidos = []
    monkeypatch.setenv("CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA", "1")
    funcao_da_conferencia.handler({"op": "orgaos"}, None)
    assert _BancoDaFuncao.pedidos == [{"op": aba.OPERACAO, "limite": aba.PAGINA, "so_com_contrato_ou_compra": True}]
    _BancoDaFuncao.pedidos = []
    monkeypatch.setenv("CARGA_ORGAOS_COM_POTENCIAL_LIGADOS", "0")
    assert funcao_da_conferencia.handler({}, None)["orgaos_com_potencial"] is None
    assert aba.OPERACAO not in _ops()


def test_a_aba_vai_na_imagem_tem_as_duas_chaves_no_terraform_e_o_programa_nao_le_a_planilha():
    pasta = RAIZ / "carga_mapa"
    assert " orgaos_com_potencial.py " in (pasta / "Dockerfile").read_text(encoding="utf-8")
    funcao_tf = (pasta / "terraform" / "prorrogacao.tf").read_text(encoding="utf-8")
    assert 'CARGA_ORGAOS_COM_POTENCIAL_LIGADOS     = var.orgaos_com_potencial_ligados ? "1" : "0"' in funcao_tf
    assert 'CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA = var.orgaos_so_com_contrato_ou_compra ? "1" : "0"' in funcao_tf
    variaveis = (pasta / "terraform" / "variables.tf").read_text(encoding="utf-8")
    corte = variaveis.split('variable "orgaos_so_com_contrato_ou_compra"')[1].split("\n}")[0]
    assert "default     = false" in corte  # o corte nasce desligado: sem ele entra o órgão sem contrato nenhum
    codigo = (pasta / "orgaos_com_potencial.py").read_text(encoding="utf-8")
    assert ".ler(" not in codigo and ".acrescentar(" not in codigo and "import boto3" not in codigo
    assert ID_DA_PLANILHA not in codigo and "@" not in codigo
