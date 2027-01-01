"""A demanda (DFD) e o item do plano anual: o número digitado acha o item sem modelo, e quem não tem o número recebe o que o modelo leu e o programa conferiu (contato/demanda_no_plano.py)."""
from __future__ import annotations

import html
import json
import re

import pytest

from contato import complemento_do_pedido, db, demanda_no_plano, orcamento_da_prefeitura, redator, requisicao_da_compra, tela_do_complemento
from contato import tela_do_piloto as tela
from tests.test_complemento_pela_tela import HOJE, _campos, con, fonte, pedido, saude, tok, tratar  # noqa: F401 - as peças de teste de lá

ANO = HOJE.year
LINHA = {"id_pca": "p", "ano": 2026, "numero": 458, "classe": "SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS", "grupo": "OUTRO GRUPO", "descricao": None, "valor": 2500.0, "data": "2026-03-25"}
OUTRA = {**LINHA, "numero": 7, "classe": "CAFÉ, CHÁ E CHOCOLATE", "valor": 900.0}


@pytest.fixture
def mapa(monkeypatch):
    """O plano de mentira de semear_plano: a demanda 12 é o item 7, a 13 são os itens 7 e 8, e a 14 tem outro valor no PDF."""
    monkeypatch.setattr(demanda_no_plano, "mapa", lambda: {"p": {f"12/{ANO}": [[7, 12000.0]], f"13/{ANO}": [[7, 12000.0], [8, 18000.0]], f"14/{ANO}": [[8, 99.0]], f"15/{ANO}": [[99, 5.0]]}})


def test_o_mapa_do_pdf_traz_os_dois_planos_e_nenhum_nome():
    planos = demanda_no_plano.mapa()
    assert {p[-4:]: (len(d), sum(len(v) for v in d.values())) for p, d in planos.items()} == {"2026": (570, 580), "2027": (510, 510)}
    assert planos["18715508000131-0-000001/2026"]["630/2026"] == [[458, 2500.0]]
    assert all(re.fullmatch(r"\d+/20\d\d", d) and all(isinstance(x, (int, float)) for par in v for x in par) for p in planos.values() for d, v in p.items())


@pytest.mark.parametrize("escrito,achada", [("630/2026", "630/2026"), ("DFD 0630/26", "630/2026"), (" 630 - 2026 ", "630/2026"), ("630", "630/2027"), ("nº 44", "44/2026"), ("630/2025", None), ("63", None), ("não sei", None), ("", None), (None, None)])
def test_o_numero_se_escreve_de_qualquer_jeito_e_sem_o_ano_vale_o_da_compra(escrito, achada):
    assert demanda_no_plano.achar(escrito, {"630/2026": 1, "630/2027": 1, "44/2026": 1}, 2027) == achada


# O que a pessoa escreve e a demanda achada, numa compra de 2027. A página lê do mesmo jeito (tests/test_perguntas_do_preco_no_navegador.py usa esta lista).
ESCRITAS = [("517 2026", None), ("517.2026", None), ("517 de 2026", None), ("517/2026", None), ("517\\2026", None), ("517 26", None), ("517", "517/2027"), ("517 2027", "517/2027"), ("517 de 27", "517/2027"),
            ("630 2026", "630/2026"), ("630.2026", "630/2026"), ("630 DE 2026", "630/2026"), ("630\u20132026", "630/2026"), ("630\\26", "630/2026"), ("DFD nº 630.26", "630/2026"),
            ("1.541/2026", "1541/2026"), ("1541/2026", "1541/2026"), ("1.541", "1541/2026"), ("1.541 de 2026", "1541/2026"), ("1.541/2027", None),
            ("630/2026 e 517/2027", None), ("630 e 517", None), ("630, 517", None), ("630/2026 517", None), ("630/202", None), ("6302026", None), ("2026/630", None), ("630 517", None)]


@pytest.mark.parametrize("escrito,achada", ESCRITAS)
def test_o_ano_escrito_nunca_se_perde_e_dois_numeros_nao_acham_nada(escrito, achada):
    assert demanda_no_plano.achar(escrito, {"517/2027": 1, "630/2026": 1, "630/2027": 1, "1541/2026": 1}, 2027) == achada


def test_so_entra_a_linha_da_secretaria_com_o_valor_do_pdf(monkeypatch):
    monkeypatch.setattr(demanda_no_plano, "mapa", lambda: {"p": {"630/2026": [[458, 2500.0]], "1/2026": [[7, 901.0]], "2/2026": [[300, 1.0]]}, "q": {"3/2026": [[458, 2500.0]]}})
    assert demanda_no_plano.da_secretaria([LINHA, OUTRA]) == {"630/2026": [{c: LINHA[c] for c in demanda_no_plano.CAMPOS}]}


@pytest.mark.parametrize("resposta,numero", [
    ({"resposta": "esta", "linha": 458, "trecho": "carimbos"}, 458), ({"resposta": "esta", "linha": "458", "trecho": "Serviços de manufatura"}, 458),
    ({"resposta": "esta", "linha": 458, "trecho": "café"}, None), ({"resposta": "esta", "linha": 458, "trecho": ""}, None), ({"resposta": "esta", "linha": 458, "trecho": "de"}, None),
    ({"resposta": "esta", "linha": 301, "trecho": "carimbos"}, None), ({"resposta": "duvida", "linha": 458, "trecho": "carimbos"}, None), ({"resposta": "nao_esta", "linha": None}, None), (["esta"], None)])
def test_o_programa_confere_a_linha_o_trecho_e_a_secretaria(resposta, numero):
    linha = demanda_no_plano.do_modelo(f"Aqui está: {json.dumps(resposta)}", [LINHA, OUTRA])
    assert (linha and linha["numero"]) == numero
    assert demanda_no_plano.do_modelo("{quebrado}", [LINHA]) is demanda_no_plano.do_modelo("", [LINHA]) is None


def test_a_frase_diz_o_item_o_trecho_e_o_valor():
    uma, duas = demanda_no_plano.valor_de([LINHA], "630/2026"), demanda_no_plano.valor_de([LINHA, OUTRA], "9/2026")
    assert demanda_no_plano.frase(uma) == ("Esta compra está no plano anual de contratações de 2026, no item 458 (demanda 630/2026): “SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS”, com valor previsto de R$ 2.500,00.")
    assert "nos itens 458 e 7 (demanda 9/2026)" in demanda_no_plano.frase(duas) and demanda_no_plano.frase(duas).count("valor previsto") == 2
    assert demanda_no_plano.frase({"no_plano": True}) == demanda_no_plano.NO_PLANO and demanda_no_plano.pergunta_da_tela([LINHA]) == "Está no plano anual de 2026, no item 458?"


def test_a_pergunta_ao_modelo_leva_so_as_linhas_recebidas_e_nao_sai_sem_linha():
    itens = [{"texto": "carimbo", "quantidade": 3, "descricao": None, "classe_nome": "CARIMBOS", "grupo_nome": None}]
    p = demanda_no_plano.pergunta(itens, [LINHA, OUTRA], "Transcon")
    assert "458 | SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS (OUTRO GRUPO) | R$ 2.500,00 | 2026-03\n7 | CAFÉ" in p["texto"] and "carimbo, quantidade 3. Classe: CARIMBOS" in p["texto"]
    assert demanda_no_plano.pergunta(itens, [], "Transcon") is None


def _abre(fonte, saude, pedido):  # noqa: F811
    return tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]


def _do_plano(corpo: str) -> str:
    return re.search(r'<fieldset data-assunto="plano".*?</fieldset>', corpo, re.S)[0]


def _confirma(fonte, saude, pedido, **mais):  # noqa: F811
    campos = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro", "plano": "sim",
                                                     "motivo": "A secretaria precisa de papel sulfite. O contrato antigo acabou."} | mais
    return tratar(fonte, "/completar", "POST", campos, sessao=saude)


def _no_papel(fonte, saude, pedido) -> str:  # noqa: F811
    return html.unescape(tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"])


def _lida(con, fonte, pedido) -> dict:  # noqa: F811
    return fonte.compra(con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"], int(pedido))


def test_com_o_numero_o_item_vai_a_pagina_ao_papel_ao_estudo_e_a_requisicao(con, fonte, saude, pedido, mapa, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda _p: pytest.fail("com o número, o modelo não entra"))
    bloco = _do_plano(_abre(fonte, saude, pedido))
    lista = json.loads(html.unescape(re.search(r"data-demandas>(.*?)</script>", bloco)[1]))
    assert set(lista) == {f"12/{ANO}", f"13/{ANO}"}, "a demanda com outro valor e a de item que não é desta secretaria ficam de fora"
    assert lista[f"12/{ANO}"] == {"pergunta": f"Está no plano anual de {ANO}, no item 7?", "trecho": ["“GRUPO”. Valor previsto: R$ 12.000,00."]}
    assert "A compra está no plano anual de contratações?" in bloco and " checked" not in bloco and "Item 7" not in bloco
    assert _confirma(fonte, saude, pedido, demanda="12").get("statusCode") == 303
    dito = f"Esta compra está no plano anual de contratações de {ANO}, no item 7 (demanda 12/{ANO}): “GRUPO”, com valor previsto de R$ 12.000,00."
    lida = _lida(con, fonte, pedido)
    assert dito in _no_papel(fonte, saude, pedido) and lida["pedido"]["linha_do_plano"]["texto"] == dito
    assert requisicao_da_compra._do_pedido(lida, "linha_do_plano") == dito
    assert any(dito in f for f in redator.fatos_da_compra({"itens": [], "titulo": "papel", "secretaria_nome": "Saúde", "pedido": lida["pedido"]})), "o estudo técnico recebe o item e o trecho"
    volta = _do_plano(_abre(fonte, saude, pedido))
    assert f'value="12/{ANO}"' in volta and f"Está no plano anual de {ANO}, no item 7?" in volta and "“GRUPO”. Valor previsto: R$ 12.000,00." in volta and 'value="sim" checked' in volta


def test_o_numero_que_nao_e_da_secretaria_nao_vai_ao_papel(con, fonte, saude, pedido, mapa):  # noqa: F811
    assert _confirma(fonte, saude, pedido, demanda=f"15/{ANO}")["statusCode"] == 303
    assert _lida(con, fonte, pedido)["pedido"]["linha_do_plano"]["texto"] == demanda_no_plano.NO_PLANO and f"15/{ANO}" not in _no_papel(fonte, saude, pedido)


@pytest.mark.parametrize("escrito", ["12 {outro}", "12.{outro}", "12 de {outro}"])
def test_o_numero_com_outro_ano_nao_leva_ao_papel_o_item_deste(con, fonte, saude, pedido, mapa, escrito):  # noqa: F811
    assert _confirma(fonte, saude, pedido, demanda=escrito.format(outro=ANO - 1))["statusCode"] == 303
    assert _lida(con, fonte, pedido)["pedido"]["linha_do_plano"]["texto"] == demanda_no_plano.NO_PLANO


@pytest.mark.parametrize("ao_lado", ["/2027", " - 2027", " 2027", "-2027", ".2027"])
def test_o_ano_ao_lado_do_codigo_da_verba_nao_vira_fonte_no_papel_com_a_demanda(con, fonte, saude, pedido, mapa, ao_lado):  # noqa: F811
    orcamento_da_prefeitura.carregar(con)
    con.commit()
    codigo = "1131.10.301.0016.2110.33903000"
    _confirma(fonte, saude, pedido, demanda="12", dotacao="outra", dotacao_mais=codigo + ao_lado)
    papel = re.sub("<[^>]+>", " ", _no_papel(fonte, saude, pedido))
    assert not re.search(re.escape(codigo) + r"[ ./–-]*2027", papel)


def test_a_pagina_recusada_volta_com_o_numero_e_com_o_item(fonte, saude, pedido, mapa):  # noqa: F811
    volta = _do_plano(_confirma(fonte, saude, pedido, demanda=f"13/{ANO}", plano="", data="01/01/2020")["body"])
    assert "nos itens 7 e 8?" in volta and volta.count("Valor previsto") >= 2 and 'value="sim" checked' in volta
    errada = _do_plano(_confirma(fonte, saude, pedido, demanda="999", plano="", data="01/01/2020")["body"])
    assert "Não achei a demanda 999 entre as da sua secretaria" in errada and " checked" not in errada


@pytest.mark.parametrize("resposta,item", [('{"resposta":"esta","linha":7,"trecho":"GRUPO"}', "7"), ('{"resposta":"duvida","linha":7,"trecho":"GRUPO"}', None), ('{"resposta":"nao_esta"}', None), ('{"resposta":"esta","linha":7,"trecho":"OUTRA COISA"}', None)])
def test_sem_o_numero_o_modelo_le_uma_vez_e_na_duvida_a_pergunta_fica_em_branco(con, fonte, saude, pedido, mapa, monkeypatch, resposta, item):  # noqa: F811
    feitas = []
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda p: feitas.append(p) or {"plano": resposta})
    assert "data-sem-demanda" in _abre(fonte, saude, pedido) and not feitas, "abrir a página não chama o modelo do plano"
    pede = {"token": tok(saude), "processo": pedido, "acao": "plano"}
    bloco = tratar(fonte, "/completar", "POST", pede, sessao=saude)["body"]
    assert [list(p) for p in feitas] == [["plano"]] and feitas[0]["plano"]["modelo"] == tela_do_complemento.MODELOS["plano"] and "7 | GRUPO" in feitas[0]["plano"]["texto"]
    so_a_vista = re.sub(r"<script.*?</script>", "", bloco, flags=re.S)
    if item:
        assert f"Está no plano anual de {ANO}, no item 7?" in so_a_vista and 'value="sim" checked' in so_a_vista and "Sugerida" in so_a_vista and f'name="plano_item" value="{ANO}/7"' in so_a_vista
        assert _lida(con, fonte, pedido)["pedido"]["linha_do_plano"]["texto"] == complemento_do_pedido.SEM_RESPOSTA_DO_PLANO, "sem a pessoa confirmar, o papel não diz que está"
    else:
        assert "GRUPO" not in so_a_vista and " checked" not in so_a_vista and demanda_no_plano.EM_DUVIDA in so_a_vista
    tratar(fonte, "/completar", "POST", pede, sessao=saude)
    assert len(feitas) == 1 and "data-sem-demanda" not in _abre(fonte, saude, pedido)
    assert _confirma(fonte, saude, pedido, **({"plano_item": f"{ANO}/7"} if item else {}))["statusCode"] == 303
    assert ("no item 7: “GRUPO”" in _no_papel(fonte, saude, pedido)) is bool(item)


def test_o_modelo_fora_do_ar_deixa_a_pessoa_responder_e_pode_ser_chamado_de_novo(fonte, saude, pedido, mapa, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda _p: {})
    bloco = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "plano"}, sessao=saude)["body"]
    assert tela_do_complemento.SEM_O_MODELO in bloco and "data-sem-demanda" in bloco and " checked" not in bloco


def test_a_resposta_que_chega_depois_de_a_pessoa_confirmar_nao_muda_nada(con, fonte, saude, pedido, mapa):  # noqa: F811
    assert _confirma(fonte, saude, pedido, plano="fora")["statusCode"] == 303
    quem = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    fonte.o_modelo_disse(quem, int(pedido), {"plano": '{"resposta":"esta","linha":7,"trecho":"GRUPO"}'})
    assert _lida(con, fonte, pedido)["pedido"]["linha_do_plano"]["fora_do_plano"] is True


def test_a_linha_de_outra_secretaria_nao_chega_a_tela(con, fonte, saude, pedido, mapa):  # noqa: F811
    with db.escrever(con):
        con.execute("UPDATE secretaria_do_item_do_plano SET secretaria_id = (SELECT id FROM secretaria WHERE slug <> 'saude' ORDER BY id LIMIT 1) WHERE numero_item = 7")
    bloco = _do_plano(_abre(fonte, saude, pedido))
    assert f"12/{ANO}" not in bloco and "GRUPO" not in bloco


def test_o_modelo_se_troca_na_configuracao_e_o_nome_errado_nao_vale(monkeypatch):
    assert tela_do_complemento.modelo_de("COMPLEMENTO_MODELO_DA_VERBA") == "claude-sonnet-5-6"
    monkeypatch.setenv("COMPLEMENTO_MODELO_DA_VERBA", "claude-haiku-5-5")
    assert tela_do_complemento.modelo_de("COMPLEMENTO_MODELO_DA_VERBA") == "claude-haiku-5-5"
    monkeypatch.setenv("COMPLEMENTO_MODELO_DA_VERBA", "um-nome-errado")
    assert tela_do_complemento.modelo_de("COMPLEMENTO_MODELO_DA_VERBA") == "claude-sonnet-5-6"
