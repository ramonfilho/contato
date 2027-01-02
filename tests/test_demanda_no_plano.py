"""O item do plano anual na resposta da pergunta: a demanda digitada é a única certeza, os lugares possíveis aparecem sem marca, e o que não se acha é dito (contato/demanda_no_plano.py)."""
from __future__ import annotations

import html
import re

import pytest

from contato import complemento_do_pedido, db, demanda_no_plano, plano_anual
from contato import tela_do_piloto as tela
from tests.test_complemento_pela_tela import HOJE, _campos, con, fonte, pedido, saude, tok, tratar  # noqa: F401 - as peças de teste de lá

ANO = HOJE.year                                                     # o plano de semear_plano é o deste ano
LINHA = {"id_pca": "p", "ano": 2026, "numero": 458, "classe": "SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS", "valor": 2500.0}
OUTRA = {**LINHA, "numero": 7, "classe": "CAFÉ, CHÁ E CHOCOLATE", "valor": 900.0}


@pytest.fixture
def mapa(monkeypatch):
    """O plano de mentira de semear_plano, com a compra no mesmo ano: a demanda 12 é o item 7, a 13 são os itens 7 e 8, a 14 tem outro valor no PDF, e a 15 é de item que não é desta secretaria."""
    monkeypatch.setattr(complemento_do_pedido, "ano_da_compra", lambda _hoje: ANO)
    monkeypatch.setattr(demanda_no_plano, "mapa", lambda: {"p": {f"12/{ANO}": [[7, 12000.0]], f"13/{ANO}": [[7, 12000.0], [8, 18000.0]], f"14/{ANO}": [[8, 99.0]], f"15/{ANO}": [[99, 5.0]], f"16/{ANO}": [[7, 12000.0], [99, 5.0]]}})
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda *_a: pytest.fail("a busca no plano não usa IA"))


def test_o_mapa_do_pdf_traz_os_dois_planos_e_nenhum_nome():
    planos = demanda_no_plano.mapa()
    assert {p[-4:]: (len(d), sum(len(v) for v in d.values())) for p, d in planos.items()} == {"2026": (570, 580), "2027": (510, 510)}
    assert planos["18715508000131-0-000001/2026"]["630/2026"] == [[458, 2500.0]]
    assert all(re.fullmatch(r"\d+/20\d\d", d) and all(isinstance(x, (int, float)) for par in v for x in par) for p in planos.values() for d, v in p.items())


@pytest.mark.parametrize("escrito,lida", [
    ("517 2026", (517, 2026)), ("517.2026", (517, 2026)), ("517 de 2026", (517, 2026)), ("517\\26", (517, 2026)), ("630\u20132026", (630, 2026)), ("DFD nº 630.26", (630, 2026)), ("517", (517, 2027)),
    ("1.541/2026", (1541, 2026)), ("1.541", (1541, 2027)), ("1.541 de 2026", (1541, 2026)),
    ("630/2026 e 517/2027", None), ("630 e 517", None), ("630, 517", None), ("630/2026 517", None), ("630 517", None), ("6302026", None), ("0", None)])
def test_o_ano_escrito_nunca_se_perde_e_dois_numeros_nao_sao_lidos(escrito, lida):
    assert plano_anual.ler_demanda(escrito, 2027) == lida


def test_so_e_certeza_a_demanda_com_todos_os_itens_na_secretaria_e_com_o_valor_do_pdf(monkeypatch):
    monkeypatch.setattr(demanda_no_plano, "mapa", lambda: {"p": {"630/2026": [[458, 2500.0]], "1/2026": [[7, 901.0]], "2/2026": [[300, 1.0]], "4/2026": [[458, 2500.0], [300, 1.0]]}, "q": {"3/2026": [[458, 2500.0]]}})
    assert demanda_no_plano.da_secretaria([LINHA, OUTRA]) == {"630/2026": [{c: LINHA[c] for c in demanda_no_plano.CAMPOS}]}


def test_os_lugares_possiveis_sao_ate_tres_e_a_classe_do_catalogo_vem_antes():
    linhas = [{**LINHA, "numero": n, "classe": c} for n, c in enumerate(("CAFÉ, CHÁ E CHOCOLATE", "PAPEL E PAPELÃO", "ARTIGOS PARA ESCRITÓRIO", "ARTIGOS PARA ESCRITÓRIO", "ARTIGOS PARA ESCRITÓRIO", "TECIDOS"), 1)]
    acha = lambda **item: [l["numero"] for l in demanda_no_plano.possiveis([item], linhas, complemento_do_pedido.semelhancas)]          # noqa: E731
    assert acha(texto="papel sulfite", classe_nome="Artigos para escritório") == [3, 4, 5]
    assert acha(texto="papel sulfite") == [2] and acha(texto="ambulância") == []


def test_a_frase_do_papel_diz_o_item_a_citacao_e_o_valor():
    uma, duas = demanda_no_plano.valor_de([LINHA], "630/2026"), demanda_no_plano.valor_de([LINHA, OUTRA], "9/2026")
    assert demanda_no_plano.frase(uma) == "Esta compra está no plano anual de contratações de 2026, no item 458 (demanda 630/2026): “SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS”, com valor previsto de R$ 2.500,00."
    assert "nos itens 458 e 7 (demanda 9/2026)" in demanda_no_plano.frase(duas) and demanda_no_plano.frase({"no_plano": True}) == demanda_no_plano.NO_PLANO


def _abre(fonte, saude, pedido):  # noqa: F811
    return tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]


def _do_plano(corpo: str) -> str:
    return html.unescape(re.search(r'<fieldset data-assunto="plano".*?</fieldset>', corpo, re.S)[0])


def _procura(fonte, saude, pedido, demanda, plano=""):  # noqa: F811
    return _do_plano(tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "demanda", "demanda": demanda, "plano": plano}, sessao=saude)["body"])


def _confirma(fonte, saude, pedido, **mais):  # noqa: F811
    campos = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro", "motivo": "O contrato antigo acabou.", "seguir": "1"} | mais
    return tratar(fonte, "/completar", "POST", campos, sessao=saude)


def _no_papel(fonte, saude, pedido) -> str:  # noqa: F811
    return html.unescape(tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"])


def _marcado(bloco: str) -> list[str]:
    return re.findall(r'name="plano" type="radio" value="([^"]*)" checked', bloco)


def test_com_a_demanda_certa_a_pergunta_chega_respondida_e_o_item_vai_ao_papel(fonte, saude, pedido, mapa):  # noqa: F811
    bloco = _procura(fonte, saude, pedido, "12")
    assert f"Está no plano anual de {ANO}, no item 7?" in bloco and "“GRUPO”. Valor previsto: R$ 12.000,00." in bloco and _marcado(bloco) == ["sim"]
    assert _confirma(fonte, saude, pedido, demanda="12", plano="sim")["statusCode"] == 303
    assert f"Esta compra está no plano anual de contratações de {ANO}, no item 7 (demanda 12/{ANO}): “GRUPO”, com valor previsto de R$ 12.000,00." in _no_papel(fonte, saude, pedido)
    de_volta = _do_plano(_abre(fonte, saude, pedido))
    assert f'value="12/{ANO}"' in de_volta and "no item 7?" in de_volta and _marcado(de_volta) == ["sim"]
    assert "nos itens 7 e 8?" in _procura(fonte, saude, pedido, "13")
    assert _marcado(_procura(fonte, saude, pedido, "")) == [f"{ANO}/7"], "sem o número, o item que ela já confirmou continua marcado"


def test_sem_a_demanda_os_lugares_possiveis_aparecem_sem_marca_e_o_escolhido_vai_ao_papel(fonte, saude, pedido, mapa):  # noqa: F811
    bloco = _do_plano(_abre(fonte, saude, pedido))
    assert "podem ser o desta compra" in bloco and "Sim, no item 7: “GRUPO”. Valor previsto: R$ 12.000,00." in bloco and "item 8" not in bloco and "Sim, em outro item" in bloco and _marcado(bloco) == []
    assert _confirma(fonte, saude, pedido, plano=f"{ANO}/7")["statusCode"] == 303
    assert f"no plano anual de contratações de {ANO}, no item 7: “GRUPO”" in _no_papel(fonte, saude, pedido)
    assert _marcado(_do_plano(_abre(fonte, saude, pedido))) == [f"{ANO}/7"]


@pytest.mark.parametrize("escrita", ["14", "15", "16", "999"])
def test_a_demanda_sem_certeza_e_dita_e_o_numero_dela_nao_vai_ao_papel(fonte, saude, pedido, mapa, escrita):  # noqa: F811
    bloco = _procura(fonte, saude, pedido, escrita)
    assert f"Não encontramos a demanda {escrita}/{ANO} no plano da sua secretaria." in bloco and _marcado(bloco) == []
    assert _confirma(fonte, saude, pedido, demanda=escrita, plano="sim")["statusCode"] == 303
    papel = _no_papel(fonte, saude, pedido)
    assert demanda_no_plano.NO_PLANO in papel and "no item" not in papel


def test_quando_nada_serve_a_pagina_diz_que_nao_encontrou(con, fonte, saude, pedido, mapa):  # noqa: F811
    with db.escrever(con):
        con.execute("UPDATE item_do_plano_anual SET retirado_em = %s WHERE numero_item = 7", (db.agora_iso(),))
    bloco = _do_plano(_abre(fonte, saude, pedido))
    assert f"Não encontramos esta compra no plano de {ANO} da sua secretaria." in bloco and _marcado(bloco) == [] and "Sim, em outro item" not in bloco
    assert f"Escreva só o número da demanda, como 630/{ANO}." in _procura(fonte, saude, pedido, "não sei")
    comprida = _procura(fonte, saude, pedido, f"999999/{ANO}")          # a segunda conferência no site, em 02/01/2027
    assert f"Não encontramos a demanda 999999/{ANO} no plano da sua secretaria. Confira o número." in comprida and "Escreva só" not in comprida
    assert _confirma(fonte, saude, pedido, demanda=f"999999/{ANO}", plano="sim")["statusCode"] == 303


def test_a_demanda_de_outro_ano_e_so_um_lugar_possivel(fonte, saude, pedido, mapa, monkeypatch):  # noqa: F811
    monkeypatch.setattr(complemento_do_pedido, "ano_da_compra", lambda _hoje: ANO + 1)
    bloco = _procura(fonte, saude, pedido, f"12/{ANO}")
    assert f"A demanda 12/{ANO} é do plano de {ANO}, e esta compra é de {ANO + 1}." in bloco and "Sim, no item 7" in bloco and _marcado(bloco) == []
    assert _confirma(fonte, saude, pedido, demanda=f"12/{ANO}", plano=f"{ANO}/7")["statusCode"] == 303
    assert f"no item 7 (demanda 12/{ANO})" in _no_papel(fonte, saude, pedido) and _marcado(_do_plano(_abre(fonte, saude, pedido))) == [f"{ANO}/7"]


def test_o_item_de_fora_da_secretaria_e_o_de_outra_demanda_sao_recusados(con, fonte, saude, pedido, mapa):  # noqa: F811
    with db.escrever(con):          # o item 99 existe, e é da educação: a saúde não pode dizer que a compra dela está nele
        con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_nome, valor_total, data_desejada, lido_em) "
                    "SELECT id_pca, 99, cnpj_orgao, ano, 'EDUCAÇÃO', 'GRUPO', 'GRUPO', 5, data_desejada, lido_em FROM item_do_plano_anual WHERE numero_item = 7")
        con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                    "SELECT id_pca, 99, (SELECT id FROM secretaria WHERE slug = 'educacao'), 'EDUCAÇÃO', 'portal', 'portal', calculada_em FROM secretaria_do_item_do_plano WHERE numero_item = 7")
    for campos, diz in (({"plano": f"{ANO}/99"}, "não está no plano anual da sua secretaria"), ({"plano": f"{ANO}/8", "demanda": "12", "acao": "confirmar", "seguir": ""}, "é de outro item do plano")):
        r = _confirma(fonte, saude, pedido, **{"acao": "seguir"} | campos)
        assert r["statusCode"] == 400 and diz in html.unescape(r["body"])
    assert _confirma(fonte, saude, pedido, acao="seguir", plano=f"{ANO}/8", demanda="12")["statusCode"] == 303          # quem segue não fica presa, e o plano continua por responder
    assert con.execute("SELECT confirmado FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'plano' ORDER BY id DESC LIMIT 1", (pedido,)).fetchone()["confirmado"] is False


def test_o_nao_continua_nao_mesmo_com_a_demanda_escrita(fonte, saude, pedido, mapa):  # noqa: F811
    assert _confirma(fonte, saude, pedido, demanda="12", plano="fora")["statusCode"] == 303
    assert "não está no plano anual de contratações" in _no_papel(fonte, saude, pedido) and _marcado(_do_plano(_abre(fonte, saude, pedido))) == ["fora"]
