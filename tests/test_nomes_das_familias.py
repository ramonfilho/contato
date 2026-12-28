"""Os nomes do dia a dia de cada família do Catálogo Federal vão do pacote para o banco e acham a família (contato/nomes_das_familias.py e contato/compras_por_item.py)."""
from __future__ import annotations

import pytest

from contato import compras_por_item, nomes_das_familias
from tests.test_compras_por_item import con  # noqa: F401

POUCOS = "M|FITA ADESIVA|fita adesiva|durex\nM|DENTIFRÍCIO|dentifricio|pasta dente\nM|DENTE ARTIFICIAL|dente resina|dente\nS|TRANSPORTE ESCOLAR|van escolar"


@pytest.fixture
def nomes(con, tmp_path, monkeypatch, usuario_do_ar):  # noqa: F811
    """As famílias no banco, gravadas e lidas pelo usuário que a função do banco usa no ar."""
    arquivo = tmp_path / "nomes.txt"
    arquivo.write_text(POUCOS, encoding="utf-8")
    monkeypatch.setattr(nomes_das_familias, "ARQUIVO", arquivo)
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
