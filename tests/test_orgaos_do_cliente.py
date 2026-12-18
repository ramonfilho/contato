"""A lista de órgãos do cliente no banco e a rotina que acha o órgão que faltava (18/12/2026).

O portal é o simulado de tests/test_compras_leitor.py (respostas gravadas de verdade, nenhuma chamada à rede) e a função do banco do
piloto é a de verdade sobre o Postgres de teste. Os órgãos de fora da lista são fictícios (CNPJ inventado), cada um com a esfera e o
poder que o portal declararia."""
from __future__ import annotations

import json

import pytest

from contato import compras_leitor, config, db, orgaos_do_cliente
from contato.lambdas import EventoInvalido, compras_banco
from test_compras_leitor import CLIENTE, CNPJ, HOJE, IBGE, SEM_LIMITE, Portal, cliente

MUNICIPAL = "22222222000101"   # um fundo municipal do Executivo que a lista não tem
ESTADUAL = "33333333000102"    # um órgão do Estado
PREVIDENCIA = "44444444000103"  # municipal do Executivo, mas o nome é de previdência
CAMARA = "18561209000190"      # a Câmara: está na semente como exceção


class PortalComOrgaos(Portal):
    """O portal de mentira com compras de vários órgãos de fora: {cnpj: (nome, esfera, poder)}."""

    def __init__(self, orgaos: dict, **kw) -> None:
        super().__init__(**kw)
        self.orgaos = orgaos

    def do_municipio(self, q: dict) -> tuple[int, bytes]:
        codigo, corpo = super().do_municipio(q)
        if codigo != 200:
            return codigo, corpo
        dados = json.loads(corpo)
        tudo = [i for pagina in self.paginas for i in pagina]
        proprios = len(tudo)
        n = int(q["pagina"])
        fatia = []
        for posicao, item in enumerate(dados["data"], start=(n - 1) * 50):
            if posicao >= proprios:
                cnpj = list(self.orgaos)[(posicao - proprios) % len(self.orgaos)]
                nome, esfera, poder = self.orgaos[cnpj]
                item["orgaoEntidade"] = {"cnpj": cnpj, "razaoSocial": nome, "esferaId": esfera, "poderId": poder}
                item["numeroControlePNCP"] = f"{cnpj}-1-{posicao:06d}/2026"
            fatia.append(item)
        dados["data"] = fatia
        return codigo, json.dumps(dados).encode()


ORGAOS = {MUNICIPAL: ("FUNDO MUNICIPAL DE TESTE", "M", "E"), ESTADUAL: ("INSTITUTO ESTADUAL DE TESTE", "E", "E"),
          PREVIDENCIA: ("INSTITUTO DE PREVIDÊNCIA DE TESTE", "M", "E"), CAMARA: ("CAMARA MUNICIPAL DE CONTAGEM", "M", "L")}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


def situacao(con, cnpj: str):
    linha = con.execute("SELECT situacao FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
    return linha[0] if linha else None


def ler(pedir, portal=None, cliente_do_banco=None):
    portal = portal or PortalComOrgaos(ORGAOS)
    portal.outros = 8
    base = cliente_do_banco or compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)
    return compras_leitor.ler_compras(pedir, cliente(portal), base, HOJE, SEM_LIMITE, modalidades=[6]), base


def test_a_semente_traz_os_25_orgaos_incluidos_e_as_excecoes_com_motivo(con, pedir):
    r = pedir("orgaos_do_cliente.listar", {})
    assert len(r["cnpjs"]) == 25 and CNPJ in r["cnpjs"] and CAMARA not in r["cnpjs"] and r["excecoes"] == 6 and r["em_duvida"] == 0
    linhas = con.execute("SELECT motivo, origem, decidido_em FROM orgao_do_cliente").fetchall()
    assert len(linhas) == 31 and all(l["motivo"] and l["origem"] == "semente" and l["decidido_em"] for l in linhas)
    assert situacao(con, CAMARA) == "excecao" and situacao(con, "66108837000167") == "excecao"


def test_a_configuracao_nao_traz_mais_a_lista_de_cnpjs():
    assert "cnpjs" not in config.carregar("compras").dados["cliente"]


def test_a_leitura_inclui_o_municipal_do_executivo_e_manda_o_resto_para_a_duvida(con, pedir):
    r, _ = ler(pedir)
    assert r["orgaos"]["incluidos"] == [{"cnpj": MUNICIPAL, "nome": "FUNDO MUNICIPAL DE TESTE", "compras": 2}]
    assert situacao(con, MUNICIPAL) == "incluido" and situacao(con, ESTADUAL) == "duvida" and situacao(con, PREVIDENCIA) == "duvida"
    assert r["orgaos"]["em_duvida"] == 2 and r["orgaos"]["orgaos_vistos"] == 4
    motivo = con.execute("SELECT motivo, origem FROM orgao_do_cliente WHERE cnpj = %s", (MUNICIPAL,)).fetchone()
    assert "municipal do Poder Executivo" in motivo["motivo"] and motivo["origem"] == "rotina"


def test_a_excecao_da_camara_nunca_muda_mesmo_que_o_portal_a_chame_de_municipal(con, pedir):
    ler(pedir)
    assert situacao(con, CAMARA) == "excecao"
    assert CAMARA not in pedir("orgaos_do_cliente.listar", {})["cnpjs"]


def test_a_rodada_seguinte_ja_le_o_orgao_novo_e_grava_as_compras_dele(con, pedir):
    ler(pedir)
    assert contar_do(con, MUNICIPAL) == 0
    portal = PortalComOrgaos(ORGAOS)
    portal.outros = 8
    base = compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)
    assert MUNICIPAL in base["cnpjs"] and len(base["cnpjs"]) == 26
    r = compras_leitor.ler_compras(pedir, cliente(portal), base, HOJE, SEM_LIMITE, modalidades=[6], refazer=True)
    assert contar_do(con, MUNICIPAL) == 2 and r["compras_de_outros_orgaos"] == 6


def contar_do(con, cnpj: str) -> int:
    return con.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s", (cnpj,)).fetchone()[0]


def test_a_rodada_repetida_nao_inclui_nem_duplica_e_cada_rodada_deixa_uma_linha(con, pedir):
    ler(pedir)
    antes = con.execute("SELECT count(*) FROM compra_de_orgao_fora_da_lista").fetchone()[0]
    r2, _ = ler(pedir)
    assert r2["orgaos"]["incluidos"] == [] and r2["orgaos"]["novas_duvidas"] == [] and r2["orgaos"]["em_duvida"] == 2
    assert con.execute("SELECT count(*) FROM compra_de_orgao_fora_da_lista").fetchone()[0] == antes
    rodadas = con.execute("SELECT orgaos_vistos, incluidos, em_duvida, detalhe FROM rodada_de_orgaos ORDER BY id").fetchall()
    assert [(r["incluidos"], r["em_duvida"]) for r in rodadas] == [(1, 2), (0, 2)]
    assert json.loads(rodadas[0]["detalhe"])["incluidos"][0]["cnpj"] == MUNICIPAL


def test_as_duvidas_trazem_nome_quantidade_e_texto_da_compra_e_a_pessoa_decide(con, pedir):
    ler(pedir)
    lista = pedir("orgaos_do_cliente.duvidas", {})["duvidas"]
    estadual = next(d for d in lista if d["cnpj"] == ESTADUAL)
    assert estadual["nome"] == "INSTITUTO ESTADUAL DE TESTE" and estadual["compras"] == 2 and 0 < len(estadual["textos"]) <= 3
    assert estadual["textos"][0]["objeto"] and estadual["textos"][0]["link_do_portal"].startswith("http")
    assert "estadual" in estadual["motivo"] and "Poder Executivo" in estadual["motivo"]
    r = pedir("orgaos_do_cliente.decidir", {"cnpj": ESTADUAL, "situacao": "incluido", "dia": "2026-12-19",
                                           "motivo": "comprou pela prefeitura, conforme o texto da compra"})
    assert r["antes"] == "duvida" and r["depois"] == "incluido" and ESTADUAL in pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    ler(pedir)
    assert situacao(con, ESTADUAL) == "incluido"  # a rotina não desfaz decisão de pessoa


def test_decidir_recusa_cnpj_ruim_situacao_ruim_e_motivo_curto(pedir):
    base = {"cnpj": ESTADUAL, "situacao": "excecao", "dia": "2026-12-19", "motivo": "fica fora pelo critério do Ramon"}
    for ruim in ({"cnpj": "123"}, {"situacao": "duvida"}, {"motivo": "sim"}, {"dia": "ontem"}):
        with pytest.raises(EventoInvalido):
            pedir("orgaos_do_cliente.decidir", {**base, **ruim})
    with pytest.raises(EventoInvalido):
        pedir("orgaos_do_cliente.decidir", {**base, "extra": 1})


def test_a_funcao_do_banco_recusa_de_fora_mal_formado(con):
    base = {"cnpj": f"ibge:{IBGE}", "inicio": "2026-01-01", "fim": "2026-12-31", "ciclo": "2026-12-18", "modalidade": 6, "pagina": 1,
            "total_paginas": 1, "total_na_fonte": 0, "recebidos_ate_aqui": 0, "linhas": [], "cnpjs": [CNPJ]}
    for ruim in ("texto", [{"chave_origem": "x"}], [{c: "x" for c in orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA}]):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, "compras_do_orgao.gravar_pagina", {**base, "de_fora": ruim})


def test_a_lista_vazia_para_a_leitura_com_erro_claro(con, pedir):
    con.execute("UPDATE orgao_do_cliente SET situacao = 'duvida'")
    with pytest.raises(compras_leitor.LeitorFalhou):
        compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)


def test_o_nome_de_consorcio_ou_camara_nunca_entra_sozinho(con):
    from contato import orgaos_do_cliente as o
    for nome in ("CONSORCIO INTERMUNICIPAL DE TESTE", "CÂMARA MUNICIPAL DE OUTRA CIDADE", "REGIME PRÓPRIO DE PREVIDÊNCIA"):
        con.execute("DELETE FROM compra_de_orgao_fora_da_lista")
        con.execute("DELETE FROM orgao_do_cliente WHERE cnpj = %s", ("55555555000104",))
        compra = o.compra_de_fora({"numeroControlePNCP": "55555555000104-1-000001/2026", "objetoCompra": "teste",
                                   "orgaoEntidade": {"cnpj": "55555555000104", "razaoSocial": nome, "esferaId": "M", "poderId": "E"}})
        o.registrar_compras_de_fora(con, [compra], "2026-12-18")
        o.classificar(con, "2026-12-18")
        assert situacao(con, "55555555000104") == "duvida", nome
