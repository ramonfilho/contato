"""O separador de palavras sem banco (contato/palavras_como_no_postgres.py) contra o Postgres de teste, caso a caso."""
from __future__ import annotations

import pytest

from contato import base_de_leitura as leitura
from contato import db
from contato import palavras_como_no_postgres as separador

CASOS = [
    "Aquisição de materiais para limpeza e manutenção da piscina do 18º Batalhão", "ar-condicionado e/ou ventilador", "Serviços em Alegre/MG",
    "contato: joao@prefeitura.mg.gov.br ou www.prefeitura.mg.gov.br/licitacao", "n.o 12 sr.joao lei.no", "covid-19 e sars-cov-2",
    "eletro-eletrônico/informática", "contas 6.24079-46Proc. Administrativo 1", "<b>pregões</b> a<b &nbsp; x", "rodovia BR-163/PA, trecho",
    "aquisic\u00adão de \u200bserviço", "consa³rcio de municípios", "km/h. c/ fornecimento", "10.000UI/g de pomada 1.5kg", "pregao.eletronico 2.a 3a.b",
    "hospitais, pregões, papéis, bens, computadores e ônibus", "ISTO não É para os que estão", "", "123 45", "http://a.b.com/x?y=1 fim",
    "kit-lanche. pre- escolar foo_bar", "p/a1 abc/12 1/2abc item.1", "ESCOLAS MUNICIPAIS (E.M.) DE ENSINO", "d'água; a:b, c&d",
]


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


@pytest.mark.parametrize("texto", CASOS)
def test_as_palavras_sao_as_do_postgres(con, texto):
    assert separador.palavras(texto) == leitura.palavras(con, [texto])[0]


@pytest.mark.parametrize("texto", [c for c in CASOS if c])
def test_as_formas_do_pedido_sao_as_do_postgres(con, texto):
    palavras = separador.palavras(leitura.sem_endereco(texto)) or separador.palavras(texto)
    assert palavras == leitura.palavras_do_pedido(con, texto)
    usado = leitura.sem_endereco(texto) if separador.palavras(leitura.sem_endereco(texto)) else texto
    assert separador.formas_por_radical(usado) == leitura.formas_do_pedido(con, texto)


def test_o_radical_e_o_do_dicionario_do_postgres(con):
    formas = sorted({f for t in CASOS for f in leitura.formas(con, [t])[0]} | {"licitacao", "vigilancia", "que", "sao", "nos", "teriam"})
    linhas = con.execute("SELECT x.f AS f, (ts_lexize('portuguese_stem', x.f))[1] AS r FROM unnest(%s::text[]) AS x(f)", (formas,)).fetchall()
    assert {linha["f"]: linha["r"] for linha in linhas} == {f: separador.radical(f) for f in formas}
