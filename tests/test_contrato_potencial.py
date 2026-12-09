"""O contrato potencial lido pela Lambda banco: a lista com filtro por produto e página, e as contagens (09/12/2026).

Os termos são montados na mão, como em tests/test_marca.py, para o teste não depender dos vereditos do catálogo. O
banco é o Postgres de teste.
"""
from __future__ import annotations

import pytest

from contato import contrato_potencial, db, marca, publicacao
from contato.lambdas import banco
from tests.test_banco_restrito_carga import url_carga  # noqa: F401 - fixture do pytest
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest
from tests.test_marca import termos

LISTA = (*termos({"termo": "chatbot"}, produto="atendimento"),
         *termos({"termo": "e-SIC", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                 {"termo": "software de ouvidoria"}))


def linha(n: int, objeto: str, etapa: str = "contrato", **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": f"{n:014d}-2-000001/2026", "etapa": etapa, "objeto": objeto,
            "cnpj_orgao": f"{n:014d}", "orgao": f"MUNICIPIO {n}", **campos}


PUBLICACOES = [
    linha(1, "Licença de chatbot e de software de ouvidoria", tipo="Contrato (termo inicial)", valor_final=12000.0,
          vigencia_inicio="2026-01-01", vigencia_fim="2026-12-31"),
    linha(2, "Portal da transparência com e-SIC", tipo="Empenho", valor_final=800.0, vigencia_fim="2027-03-31"),
    linha(3, "Aquisição de merenda escolar", tipo="Empenho"),
    linha(4, "Contratação de chatbot para o atendimento", etapa="compra", valor_estimado=5000.0,
          encerra_em="2026-12-20T18:00:00-03:00"),
]


@pytest.fixture
def com_a_lista(monkeypatch):
    monkeypatch.setattr(marca, "termos", lambda caminho=None: LISTA)


@pytest.fixture
def con(novo_banco_url, com_a_lista):
    conexao = db.conectar("venda", novo_banco_url())
    publicacao.gravar(conexao, PUBLICACOES)
    yield conexao
    conexao.close()


def chaves(resposta: dict) -> list[tuple[str, str]]:
    return [(item["chave_origem"][:14].lstrip("0"), item["produto"]) for item in resposta["linhas"]]


def test_listar_devolve_uma_linha_por_publicacao_e_produto_com_os_dados_da_publicacao(con):
    resposta = contrato_potencial.listar(con)
    assert chaves(resposta) == [("1", "atendimento"), ("1", "ouvidoria"), ("2", "ouvidoria"), ("4", "atendimento")]
    assert resposta["proxima"] is None
    primeira = resposta["linhas"][0]
    assert set(primeira) == {campo for campo, _ in contrato_potencial.CAMPOS}
    assert (primeira["termo"], primeira["evidencia"], primeira["etapa"]) == ("chatbot", "especifico", "contrato")
    assert (primeira["orgao"], primeira["cnpj_orgao"]) == ("MUNICIPIO 1", "00000000000001")
    assert primeira["objeto"] == "Licença de chatbot e de software de ouvidoria"
    assert (primeira["valor_final"], primeira["vigencia_inicio"], primeira["vigencia_fim"]) == (
        12000.0, "2026-01-01", "2026-12-31")
    assert primeira["tipo_do_documento"] == "Contrato (termo inicial)"
    empenho, compra = resposta["linhas"][2], resposta["linhas"][3]
    assert (empenho["tipo_do_documento"], empenho["termo"], empenho["evidencia"]) == ("Empenho", "e-SIC", "pacote")
    assert (compra["etapa"], compra["valor_estimado"], compra["encerra_em"]) == (
        "compra", 5000.0, "2026-12-20T18:00:00-03:00")


def test_listar_filtra_por_produto(con):
    assert chaves(contrato_potencial.listar(con, produto="ouvidoria")) == [("1", "ouvidoria"), ("2", "ouvidoria")]
    assert chaves(contrato_potencial.listar(con, produto="atendimento")) == [("1", "atendimento"), ("4", "atendimento")]
    assert contrato_potencial.listar(con, produto="camara") == {"linhas": [], "proxima": None}


def test_a_pagina_seguinte_continua_da_chave_devolvida_sem_repetir_linha(con):
    primeira = contrato_potencial.listar(con, limite=3)
    assert chaves(primeira) == [("1", "atendimento"), ("1", "ouvidoria"), ("2", "ouvidoria")]
    assert primeira["proxima"] == ["pncp", "00000000000002-2-000001/2026", "ouvidoria"]
    segunda = contrato_potencial.listar(con, depois_de=primeira["proxima"], limite=3)
    assert chaves(segunda) == [("4", "atendimento")] and segunda["proxima"] is None
    cheia = contrato_potencial.listar(con, limite=4)  # a página que termina junto com a lista não promete outra
    assert len(cheia["linhas"]) == 4 and cheia["proxima"] is None
    com_filtro = contrato_potencial.listar(con, produto="ouvidoria", limite=1)
    assert chaves(com_filtro) == [("1", "ouvidoria")]
    assert chaves(contrato_potencial.listar(con, "ouvidoria", com_filtro["proxima"], 1)) == [("2", "ouvidoria")]


@pytest.mark.parametrize("argumentos", [
    {"produto": "Ouvidoria"}, {"produto": 7}, {"produto": "x; DROP TABLE publicacao"},
    {"limite": 0}, {"limite": 501}, {"limite": True}, {"limite": "10"},
    {"depois_de": "pncp"}, {"depois_de": ["pncp", "chave"]}, {"depois_de": ["pncp", "chave", 3]},
])
def test_listar_recusa_pedido_fora_da_regra(con, argumentos):
    with pytest.raises(publicacao.PedidoInvalido):
        contrato_potencial.listar(con, **argumentos)


def test_contar_devolve_as_publicacoes_por_tipo_e_os_contratos_potenciais_por_produto(con):
    resposta = contrato_potencial.contar(con)
    assert resposta["publicacoes"] == 4
    assert resposta["publicacoes_por_tipo"] == [
        {"etapa": "compra", "tipo_do_documento": None, "total": 1},
        {"etapa": "contrato", "tipo_do_documento": "Contrato (termo inicial)", "total": 1},
        {"etapa": "contrato", "tipo_do_documento": "Empenho", "total": 2},
    ]
    assert resposta["contratos_potenciais"] == 4
    assert resposta["contratos_potenciais_por_produto"] == [
        {"produto": "atendimento", "total": 2, "por_etapa": {"compra": 1, "contrato": 1},
         "por_evidencia": {"especifico": 2}},
        {"produto": "ouvidoria", "total": 2, "por_etapa": {"contrato": 2},
         "por_evidencia": {"especifico": 1, "pacote": 1}},
    ]


def test_a_base_vazia_conta_zero(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    try:
        assert contrato_potencial.contar(conexao) == {"publicacoes": 0, "publicacoes_por_tipo": [],
                                                      "contratos_potenciais": 0,
                                                      "contratos_potenciais_por_produto": []}
        assert contrato_potencial.listar(conexao) == {"linhas": [], "proxima": None}
    finally:
        conexao.close()


def test_a_lambda_banco_lista_e_conta_e_recusa_campo_a_mais(na_banco, com_a_lista):
    assert {"contratos_potenciais.listar", "contratos_potenciais.contar"} <= set(banco.OPERACOES)
    dono = db.conectar("venda", na_banco)
    publicacao.gravar(dono, PUBLICACOES)
    dono.close()
    resposta = banco.handler({"op": "contratos_potenciais.listar", "produto": "ouvidoria", "limite": 1}, None)
    assert resposta["ok"] is True
    assert chaves(resposta["resultado"]) == [("1", "ouvidoria")]
    seguinte = banco.handler({"op": "contratos_potenciais.listar", "produto": "ouvidoria",
                              "depois_de": resposta["resultado"]["proxima"]}, None)
    assert chaves(seguinte["resultado"]) == [("2", "ouvidoria")] and seguinte["resultado"]["proxima"] is None
    contagem = banco.handler({"op": "contratos_potenciais.contar"}, None)
    assert contagem["ok"] is True and contagem["resultado"]["contratos_potenciais"] == 4
    assert banco.handler({"op": "contratos_potenciais.listar", "etapa": "contrato"}, None)["ok"] is False
    assert banco.handler({"op": "contratos_potenciais.contar", "produto": "ouvidoria"}, None)["ok"] is False
    assert banco.handler({"op": "contratos_potenciais.listar", "limite": 9999}, None)["ok"] is False


def test_o_usuario_restrito_da_nuvem_le_os_contratos_potenciais(url_carga, com_a_lista):
    url, _ = url_carga  # a URL do usuário restrito e o esquema das visões, que este teste não usa
    restrito = db.conectar_restrito("venda", url)
    try:
        publicacao.gravar(restrito, PUBLICACOES)
        assert len(contrato_potencial.listar(restrito)["linhas"]) == 4
        assert contrato_potencial.contar(restrito)["publicacoes"] == 4
    finally:
        restrito.close()


def test_a_comparacao_conta_a_compra_que_esta_nas_duas_tabelas_e_a_que_esta_so_numa(con):
    """A publicação 4 de PUBLICACOES é uma compra. Na tabela compra entram ela e uma que a publicacao não tem."""
    hora = "2026-12-09T10:00:00-03:00"
    with db.escrever(con):
        for numero_controle in (PUBLICACOES[3]["chave_origem"], "00000000000009-1-000001/2026"):
            con.execute("INSERT INTO compra (numero_controle, lido_em, atualizado_em) VALUES (%s, %s, %s)",
                        (numero_controle, hora, hora))
    assert contrato_potencial.comparar_compra_com_publicacao(con) == {
        "na_tabela_compra": 2, "na_tabela_publicacao": 1, "nas_duas": 1, "so_na_tabela_compra": 1,
        "so_na_tabela_publicacao": 0}
    publicacao.gravar(con, [linha(5, "Compra de papel", etapa="compra")])
    assert contrato_potencial.comparar_compra_com_publicacao(con)["so_na_tabela_publicacao"] == 1


def test_a_lambda_banco_compara_as_duas_tabelas_de_compra(na_banco, com_a_lista):
    dono = db.conectar("venda", na_banco)
    publicacao.gravar(dono, PUBLICACOES)
    dono.close()
    resposta = banco.handler({"op": "compras.comparar_com_publicacao"}, None)
    assert resposta["ok"] is True and resposta["resultado"]["na_tabela_publicacao"] == 1
    assert resposta["resultado"]["nas_duas"] == 0
    assert banco.handler({"op": "compras.comparar_com_publicacao", "fonte": "pncp"}, None)["ok"] is False
