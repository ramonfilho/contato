"""Os nomes do dia a dia de cada família e de cada variedade do Catálogo Federal vão do pacote para o banco e acham a família (contato/nomes_das_familias.py e contato/compras_por_item.py)."""
from __future__ import annotations

import pytest

from contato import compras_por_item, escolha_do_item, nomes_das_familias
from tests.test_compras_por_item import con  # noqa: F401

POUCOS = "M|FITA ADESIVA|fita adesiva|durex\nM|DENTIFRÍCIO|dentifricio|pasta dente\nM|DENTE ARTIFICIAL|dente resina|dente\nS|TRANSPORTE ESCOLAR|van escolar"


@pytest.fixture
def nomes(con, tmp_path, monkeypatch, usuario_do_ar):  # noqa: F811
    """As famílias no banco, gravadas e lidas pelo usuário que a função do banco usa no ar."""
    arquivo = tmp_path / "nomes.txt"
    arquivo.write_text(POUCOS, encoding="utf-8")
    variedades = tmp_path / "variedades.txt"
    variedades.write_text("", encoding="utf-8")
    monkeypatch.setattr(nomes_das_familias, "ARQUIVO", arquivo)
    monkeypatch.setattr(nomes_das_familias, "ARQUIVO_DAS_VARIEDADES", variedades)
    monkeypatch.setattr(compras_por_item, "LOTES_DAS_VARIEDADES", ("catalogo 9001", "catalogo 9002"))
    con.commit()
    usuario_do_ar.conceder(con.execute("SELECT current_schema() AS s").fetchone()["s"])
    con.execute(f'SET ROLE "{usuario_do_ar.papel}"')
    yield lambda *textos: compras_por_item.familias_dos_textos(con, list(textos)), lambda: compras_por_item.gravar_os_nomes(con), arquivo
    con.execute("RESET ROLE")


def test_o_nome_do_dia_a_dia_acha_a_familia_e_o_nome_inteiro_vale_mais_do_que_o_pedaco(nomes):
    acha, gravar, arquivo = nomes
    assert acha("durex largo") == {} and gravar() == {"nomes": 7} and gravar() == {"nomes": 0}      # o arquivo igual não se grava de novo
    assert acha("durex largo") == {(False, "FITA ADESIVA"): 1.0} and acha("van escolar da zona rural") == {(True, "TRANSPORTE ESCOLAR"): 1.0} and acha("xyzw") == {} == acha("")
    notas = acha("pasta de dente")
    assert notas[False, "DENTIFRÍCIO"] == 1.0 and notas[False, "DENTE ARTIFICIAL"] < 0.5
    arquivo.write_text(POUCOS.replace("|durex", "|fita durex larga"), encoding="utf-8")      # o pacote novo troca os nomes velhos
    assert gravar() == {"nomes": 7} and acha("xerox") == {} and acha("fita durex larga")[False, "FITA ADESIVA"] == 1.0


def test_o_arquivo_do_pacote_tem_as_familias_que_o_pais_compra():
    familias = {familia for _, _, familia, _ in nomes_das_familias.do_arquivo()}
    assert len(familias) > 11000 and {"FITA ADESIVA", "DENTIFRÍCIO"} <= familias


def _gravar_tudo(gravar):
    return [n for n in iter(lambda: gravar()["nomes"], 0)]


def test_o_nome_inteiro_da_variedade_traz_o_item_e_o_pedaco_nao(nomes, con):  # noqa: F811
    """Em 31/12/2026 "muda de três marias" não trazia a BUGANVÍLIA nem entre os candidatos, e "videocolonoscópio" não trazia o COLONOSCÓPIO."""
    _, gravar, arquivo = nomes
    assert _gravar_tudo(gravar) == [7]
    variedades = arquivo.with_name("variedades.txt")
    variedades.write_text("1001 1002|tr maria|primavera\n1003|videocolonoscopio", encoding="utf-8")
    acha = lambda texto: compras_por_item.itens_pelo_nome(con, texto)
    assert _gravar_tudo(gravar) == [2, 1] and gravar() == {"nomes": 0}      # um lote por chamada, e o arquivo igual não se grava de novo
    assert acha("muda de três marias") == [((False, 1001), ["tr", "maria"]), ((False, 1002), ["tr", "maria"])] and acha("Videocolonoscópio adulto") == [((False, 1003), ["videocolonoscopio"])]
    assert acha("bolacha maria") == [] == acha("") and compras_por_item.parecidas(con, "muda de três marias") == []      # a conta das compras não muda
    variedades.write_text("1003|videocolonoscopio", encoding="utf-8")
    assert _gravar_tudo(gravar) == [1] and acha("muda de três marias") == [] and len(acha("videocolonoscópio")) == 1


def _item(codigo, descricao, tipo="material"):
    return {"tipo": tipo, "codigo": codigo, "descricao": descricao}


def test_o_item_do_nome_entra_depois_dos_lidos_menos_quando_a_mesma_familia_ja_diz_o_nome():
    lidos = [_item(n, f"CADERNO, TIPO: CAPA DURA {n}") for n in range(19)] + [_item(19, "BISCOITO, SABOR: MAIZENA")]
    outros = [_item(50, "AMIDO, ORIGEM: MILHO"), _item(51, "CADERNO, TIPO: BROCHURA"), _item(52, "AMIDO, ORIGEM: MILHO")]
    a_mais = lambda **nomes: [i["codigo"] for i in compras_por_item._com_os_do_nome(lidos, outros, {(False, int(c[1:])): n for c, n in nomes.items()})[len(lidos):]]
    assert a_mais() == [] == a_mais(i51=[["caderno", "capa", "dura"]])
    assert a_mais(i50=[["maizena"]]) == [50]      # o biscoito de maizena não responde por quem pede maizena
    assert a_mais(i50=[["maizena"]], i51=[["caderno", "brochurao"]], i52=[["maizena"]]) == [51, 50]      # o nome mais comprido primeiro, e no máximo PELO_NOME
    assert compras_por_item._com_os_do_nome(lidos, outros, {(False, 50): [["maizena"]]})[:len(lidos)] == lidos


def test_o_nome_do_dia_a_dia_nunca_tira_da_lista_o_que_a_busca_achou(monkeypatch):
    """Em 01/01/2027 "manga comprida protetor solar uv" perdeu a camisa do lugar 20, porque a palavra "manga" trouxe uma muda de mangueira e duas peças para os lugares do fim."""
    da_busca = [{**_item(n, f"CAMISA, TIPO: MANGA COMPRIDA {n}"), "orgaos": 1, "contas": {"compras": 1 - n / 100}, "pelo_nome": [], "da_busca": True} for n in range(compras_por_item.FINALISTAS)]
    do_nome = [{**_item(900 + n, "MUDA DE PLANTA, NOME POPULAR: MANGUEIRA"), "orgaos": 1, "contas": {"compras": 9.0}, "pelo_nome": [["manga"]], "da_busca": False} for n in range(6)]
    monkeypatch.setattr(compras_por_item, "candidatos", lambda con, texto, nomes: [*do_nome, *da_busca])
    lidos = compras_por_item.finalistas(None, "manga comprida protetor solar uv")
    assert [i["codigo"] for i in lidos] == [*range(compras_por_item.FINALISTAS), *range(900, 900 + compras_por_item.PELO_NOME)]
    assert set(lidos[0]) == {"tipo", "codigo", "descricao", "orgaos", "nota"}
    pergunta = escolha_do_item.corpo_na_hora("manga comprida protetor solar uv", lidos)["messages"][0]["content"]
    assert f"{len(lidos)}. Material. muda de planta" in pergunta and "manga comprida 19 " in pergunta      # o modelo lê os dois


def test_o_arquivo_das_variedades_so_tem_nome_que_a_busca_acha():
    linhas = nomes_das_familias.das_variedades()
    assert len(linhas) > 50000 and all(nome.strip() for _, texto in linhas for nome in texto.split("|"))
    assert any("tr maria" in texto.split("|") for codigo, texto in linhas if codigo == 609383)
