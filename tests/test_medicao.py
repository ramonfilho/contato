"""As duas medições só de leitura da base de contratos: o atraso de publicação e os órgãos municipais por tipo."""
from __future__ import annotations

import pytest

from contato import db, marca, medicao, publicacao
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_prorrogacao import OUVIDORIA, com_a_lista  # noqa: F401 - fixture do pytest

PREFEITURA, CAMARA, CONSORCIO, FEDERAL = "11111111000111", "22222222000122", "33333333000133", "44444444000144"
MERENDA = "Aquisição de merenda escolar"


def linha(numero: int, cnpj: str, orgao: str, objeto: str = MERENDA, etapa: str = "contrato", **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": f"{cnpj}-2-{numero:06d}/2026", "etapa": etapa, "objeto": objeto,
            "cnpj_orgao": cnpj, "orgao": orgao, "esfera": "M", "poder": "E", "municipio": "Exemplópolis", "uf": "MG",
            **campos}


LINHAS = [
    linha(1, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS", OUVIDORIA, assinada_em="2026-01-10",
          publicada_em="2026-01-20T10:00:00-03:00"),                                     # 10 dias, com marca
    linha(2, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS", assinada_em="2026-01-01",
          publicada_em="2026-04-11T09:00:00-03:00"),                                     # 100 dias
    linha(3, CAMARA, "CAMARA MUNICIPAL DE EXEMPLOPOLIS", poder="L", assinada_em="2026-02-10",
          publicada_em="2026-02-05T09:00:00-03:00"),                                     # publicado antes de assinar
    linha(4, CONSORCIO, "CONSORCIO INTERMUNICIPAL DE SAUDE DO VALE", poder="N",
          publicada_em="2026-03-01T09:00:00-03:00"),                                     # sem data de assinatura
    linha(5, FEDERAL, "MINISTERIO DE EXEMPLO", esfera="F", assinada_em="2026-01-01",
          publicada_em="2026-01-31T09:00:00-03:00"),                                     # 30 dias, fora da esfera municipal
    linha(6, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS", etapa="compra", publicada_em="2026-01-05T09:00:00-03:00"),
]


@pytest.fixture
def con(novo_banco_url, com_a_lista):  # noqa: F811
    conexao = db.conectar("venda", novo_banco_url())
    publicacao.gravar(conexao, LINHAS)
    yield conexao
    conexao.close()


def test_o_resumo_do_atraso_acha_a_mediana_os_percentis_e_deixa_o_negativo_de_fora():
    resumo = medicao.resumir_atraso({"0": 50, "10": 25, "70": 15, "100": 9, "400": 1, "-3": 2})
    assert (resumo["contratos_na_conta"], resumo["com_atraso_negativo"]) == (100, 2)
    assert (resumo["mediana"], resumo["p75"], resumo["p90"], resumo["p95"], resumo["p99"]) == (0, 10, 70, 100, 100)
    assert (resumo["acima_de_60_dias"], resumo["fracao_acima_de_60_dias"]) == (25, 0.25)
    assert (resumo["acima_de_90_dias"], resumo["fracao_acima_de_90_dias"], resumo["maior_atraso"]) == (10, 0.1, 400)
    assert medicao.resumir_atraso({"-1": 3}) == {"contratos_na_conta": 0, "com_atraso_negativo": 3}


def test_o_atraso_de_publicacao_conta_os_contratos_e_trata_a_data_que_falta_e_o_negativo_a_parte(con):
    tudo = medicao.atraso_de_publicacao(con)
    assert tudo["histograma"] == {"10": 1, "100": 1, "-5": 1, "30": 1}
    assert (tudo["sem_data_de_assinatura"], tudo["sem_data_de_publicacao_na_base_inteira"]) == (1, 0)
    assert (tudo["resumo"]["contratos_na_conta"], tudo["resumo"]["com_atraso_negativo"]) == (3, 1)
    assert (tudo["resumo"]["mediana"], tudo["resumo"]["acima_de_90_dias"]) == (30, 1)
    assert [(e["orgao"], e["municipio"], e["assinada_em"], e["publicada_em"], e["dias"]) for e in tudo["exemplos"]] == [
        ("MUNICIPIO DE EXEMPLOPOLIS", "Exemplópolis", "2026-01-01", "2026-04-11", 100)]


def test_as_fatias_do_atraso_somam_a_base_inteira(con):
    primeira = medicao.atraso_de_publicacao(con, publicada_ate="2026-02-01")
    segunda = medicao.atraso_de_publicacao(con, publicada_de="2026-02-01")
    assert primeira["histograma"] == {"10": 1, "30": 1}
    assert segunda["histograma"] == {"100": 1, "-5": 1} and segunda["sem_data_de_assinatura"] == 1
    assert medicao.atraso_de_publicacao(con, publicada_de="2026-02-01", publicada_ate="2026-03-01")["histograma"] == {"-5": 1}
    with pytest.raises(PedidoInvalido):
        medicao.atraso_de_publicacao(con, publicada_de=20260201)


@pytest.mark.parametrize("no_mapa, nome, esperado", [
    ("fundo_saude", "QUALQUER NOME", ("fundo_saude", "mapa")),
    ("outro", "SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE EXEMPLÓPOLIS", ("saae", "nome")),
    (None, "FUNDO MUNICIPAL DE SAÚDE DE EXEMPLÓPOLIS", ("fundo_saude", "nome")),
    (None, "FUNDACAO MUNICIPAL DE SAUDE", ("fundacao", "nome")),
    (None, "CONSORCIO INTERMUNICIPAL DE SAUDE", ("consorcio", "nome")),
    (None, "INSTITUTO DE PREVIDENCIA DOS SERVIDORES", ("rpps", "nome")),
    (None, "EMPRESA MUNICIPAL DE URBANIZACAO", ("empresa_publica", "nome")),
    (None, "DEPARTAMENTO MUNICIPAL DE TRANSITO", ("autarquia", "nome")),
    (None, "CAMARA MUNICIPAL DE EXEMPLOPOLIS", ("camara", "nome")),
    (None, "MUNICIPIO DE EXEMPLOPOLIS", ("prefeitura", "nome")),
    (None, "ORGAO SEM PALAVRA CONHECIDA", ("outro", "nome")),
    (None, None, ("outro", "nome")),
])
def test_o_tipo_do_orgao_vem_do_mapa_e_na_falta_dele_do_nome(no_mapa, nome, esperado):
    assert medicao.classificar(no_mapa, nome) == esperado


def test_os_orgaos_municipais_saem_por_poder_e_tipo_com_contratos_e_marcas(con):
    tudo = medicao.orgaos_municipais_por_tipo(con)
    grupos = {(g["poder"], g["tipo"]): g for g in tudo["grupos"]}
    assert set(grupos) == {("E", "prefeitura"), ("L", "camara"), ("N", "consorcio")}  # o órgão federal não entra
    prefeitura = grupos[("E", "prefeitura")]
    assert (prefeitura["orgaos"], prefeitura["contratos"], prefeitura["publicacoes"], prefeitura["metodo"]) == (1, 2, 3, "nome")
    assert (prefeitura["orgaos_com_contrato"], prefeitura["orgaos_com_contrato_marcado"]) == (1, 1)
    assert sum(prefeitura["contratos_marcados_por_produto"].values()) == 1
    assert grupos[("L", "camara")]["contratos_marcados_por_produto"] == {}
    assert "natureza" in tudo["metodo"] and "esfera" in tudo["campos_do_orgao_na_publicacao"]
    so_o_fim = medicao.orgaos_municipais_por_tipo(con, cnpj_de="2")
    assert {(g["poder"], g["tipo"]) for g in so_o_fim["grupos"]} == {("L", "camara"), ("N", "consorcio")}
    so_o_meio = medicao.orgaos_municipais_por_tipo(con, cnpj_de="2", cnpj_ate="3")
    assert [(g["tipo"], g["orgaos"]) for g in so_o_meio["grupos"]] == [("camara", 1)]


def test_as_medicoes_nao_pegam_a_trava_de_escrita_e_devolvem_o_teto_de_tempo_ao_padrao(con, monkeypatch):
    def proibida(conexao):
        raise AssertionError("a medição não pode pegar a trava de escrita")

    padrao = con.execute("SHOW statement_timeout").fetchone()[0]
    monkeypatch.setattr(db, "escrever", proibida)
    medicao.atraso_de_publicacao(con)
    medicao.orgaos_municipais_por_tipo(con)
    assert con.execute("SHOW statement_timeout").fetchone()[0] == padrao


def test_a_funcao_do_banco_tem_as_duas_medicoes_e_recusa_campo_estranho(con):
    assert {"contratos.atraso_de_publicacao", "orgaos_municipais.por_tipo"} <= set(banco.OPERACOES)
    assert banco.executar(con, "contratos.atraso_de_publicacao", {"publicada_ate": "2026-02-01"})["histograma"] == {
        "10": 1, "30": 1}
    assert len(banco.executar(con, "orgaos_municipais.por_tipo", {})["grupos"]) == 3
    for op in ("contratos.atraso_de_publicacao", "orgaos_municipais.por_tipo"):
        with pytest.raises(EventoInvalido):
            banco.executar(con, op, {"sql": "SELECT 1"})


CATALOGO = {"ouvidoria": {"termos": [
    {"termo": "ouvidoria", "veredito": "entra_com_condicao", "acompanhantes": ["software"], "conferido": False},
    {"termo": "merenda", "variantes": ["merendas"], "veredito": "nao_entra", "conferido": False},
    {"termo": "URA", "veredito": "entra", "conferido": False},
]}}


def por_termo(resultado: dict) -> dict:
    return {item["termo"]: item for item in resultado["termos"]}


def test_a_contagem_por_termo_conta_so_contrato_inclusive_o_termo_que_nao_entra_e_separa_prefeitura_e_camara(con):
    tudo = medicao.termos_nos_contratos(con, catalogo=CATALOGO)
    assert (tudo["lidos"], tudo["fim"], tudo["proxima"], tudo["termos_no_catalogo"]) == (5, True, None, 3)
    termos = por_termo(tudo)
    assert set(termos) == {"ouvidoria", "merenda"}  # URA não aparece em objeto nenhum, e a compra não é contada
    assert [termos["ouvidoria"][campo] for campo in ("so_o_termo", "achou", "prefeitura", "camara")] == [1, 1, 1, 0]
    assert [termos["merenda"][campo] for campo in ("so_o_termo", "achou", "prefeitura", "camara")] == [4, 4, 1, 1]
    assert termos["merenda"]["veredito"] == "nao_entra"
    exemplos = termos["merenda"]["exemplos"]
    assert len(exemplos) == 4 and [e["sorteio"] for e in exemplos] == sorted(e["sorteio"] for e in exemplos)
    assert {(e["objeto"], e["municipio"], e["uf"]) for e in exemplos} == {(MERENDA, "Exemplópolis", "MG")}
    assert {(e["orgao"], e["ano"]) for e in exemplos} == {
        ("MUNICIPIO DE EXEMPLOPOLIS", "2026"), ("CAMARA MUNICIPAL DE EXEMPLOPOLIS", "2026"),
        ("CONSORCIO INTERMUNICIPAL DE SAUDE DO VALE", "2026"), ("MINISTERIO DE EXEMPLO", "2026")}
    assert termos["ouvidoria"]["exemplos"][0]["sorteio"] == medicao.sorteio_do_exemplo(
        medicao.SEMENTE_DO_SORTEIO, "ouvidoria", "ouvidoria", LINHAS[0]["chave_origem"])
    assert medicao.termos_nos_contratos(con, catalogo=CATALOGO) == tudo  # a mesma semente dá o mesmo sorteio
    outra = por_termo(medicao.termos_nos_contratos(con, catalogo=CATALOGO, semente="outra"))["merenda"]["exemplos"]
    assert {e["sorteio"] for e in outra}.isdisjoint({e["sorteio"] for e in exemplos})


def test_a_contagem_por_termo_segue_as_condicoes_do_termo_e_a_mesma_regra_da_marca(con):
    sem_a_palavra = {"ouvidoria": {"termos": [
        {"termo": "ouvidoria", "veredito": "entra_com_condicao", "acompanhantes": ["hardware"], "conferido": False},
        {"termo": "software", "veredito": "entra_com_condicao", "excluem": ["licenca"], "conferido": False}]}}
    termos = por_termo(medicao.termos_nos_contratos(con, catalogo=sem_a_palavra))
    assert [(t["termo"], t["so_o_termo"], t["achou"], t["exemplos"]) for t in termos.values()] == [
        ("ouvidoria", 1, 0, []), ("software", 1, 0, [])]
    lista = marca.ler_termos(CATALOGO)
    for objeto in (OUVIDORIA, MERENDA, "Sistema de URA", "Procuradoria", "Serviço de ouvidoria"):
        texto = marca.normalizar(objeto)
        marcados = {m["termo"] for m in marca.casar(objeto, lista)}
        assert marcados == {t.termo for t in lista if t.veredito != "nao_entra" and marca.casa_no_texto(t, texto)}
    # sem catálogo no pedido valem os termos em uso, que a fixture troca por "software de ouvidoria"
    em_uso = medicao.termos_nos_contratos(con)
    assert [(t["termo"], t["achou"], t["prefeitura"]) for t in em_uso["termos"]] == [("software de ouvidoria", 1, 1)]


def test_a_contagem_por_termo_continua_de_onde_parou_e_as_fatias_somam_a_base_inteira(con, monkeypatch):
    tudo = por_termo(medicao.termos_nos_contratos(con, catalogo=CATALOGO))
    pedacos, depois, pedidos = [], None, 0
    while True:
        pedaco = medicao.termos_nos_contratos(con, catalogo=CATALOGO, depois_de=depois, maximo=2)
        pedacos.append(pedaco)
        pedidos += 1
        if pedaco["fim"]:
            break
        assert pedaco["lidos"] == 2 and pedaco["proxima"]
        depois = pedaco["proxima"]
    assert sum(p["lidos"] for p in pedacos) == 5 and pedidos == 3
    for termo, inteiro in tudo.items():
        partes = [por_termo(p)[termo] for p in pedacos if termo in por_termo(p)]
        for campo in ("so_o_termo", "achou", "prefeitura", "camara"):
            assert sum(parte[campo] for parte in partes) == inteiro[campo]
        juntos = sorted((e for parte in partes for e in parte["exemplos"]), key=lambda e: e["sorteio"])
        assert juntos[:medicao.EXEMPLOS_POR_TERMO] == inteiro["exemplos"]
    fatias = [medicao.termos_nos_contratos(con, catalogo=CATALOGO, chave_de=de, chave_ate=ate)
              for de, ate in ((None, "2"), ("2", "3"), ("3", None))]
    assert [f["lidos"] for f in fatias] == [2, 1, 2] and all(f["fim"] for f in fatias)
    assert [(t["termo"], t["achou"], t["camara"]) for t in fatias[1]["termos"]] == [("merenda", 1, 1)]
    # o relógio que passa do teto fecha o pedido depois do primeiro lote, com a chave para continuar
    monkeypatch.setattr(medicao, "LOTE_DOS_TERMOS", 2)
    horas = iter([0.0, 100.0])
    cortado = medicao.termos_nos_contratos(con, catalogo=CATALOGO, relogio=lambda: next(horas))
    assert (cortado["lidos"], cortado["fim"]) == (2, False) and cortado["proxima"]


def test_a_contagem_por_termo_so_le_e_recusa_pedido_estranho(con, monkeypatch):
    padrao = con.execute("SHOW statement_timeout").fetchone()[0]
    assert "contratos.contar_por_termo" in banco.OPERACOES
    pela_funcao = banco.executar(con, "contratos.contar_por_termo", {"catalogo": CATALOGO, "maximo": 3})
    assert (pela_funcao["lidos"], pela_funcao["fim"]) == (3, False)
    with pytest.raises(EventoInvalido):
        banco.executar(con, "contratos.contar_por_termo", {"sql": "SELECT 1"})
    for pedido in ({"catalogo": {"ouvidoria": {"termos": [{"termo": "x"}]}}}, {"catalogo": ["ouvidoria"]},
                   {"catalogo": {}}, {"maximo": 0}, {"maximo": True}, {"depois_de": 7}, {"semente": ""}):
        with pytest.raises(PedidoInvalido):
            medicao.termos_nos_contratos(con, **pedido)

    def proibida(conexao):
        raise AssertionError("a contagem por termo não pode pegar a trava de escrita")

    monkeypatch.setattr(db, "escrever", proibida)
    medicao.termos_nos_contratos(con, catalogo=CATALOGO)
    assert con.execute("SHOW statement_timeout").fetchone()[0] == padrao
