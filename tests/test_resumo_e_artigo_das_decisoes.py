"""O resumo e o artigo consertados nas decisões guardadas (contato/resumo_e_artigo_das_decisoes.py, 23/12/2026)."""
from __future__ import annotations

import copy

import pytest

from contato import decisoes_no_banco as dnb
from contato import resumo_e_artigo_das_decisoes as ra
from contato import rotulos_das_decisoes as rd
from tests.test_decisoes_no_banco import con, linha  # noqa: F401 - con é o banco de teste com as migrações do piloto

LINHAS = ra.carregar()


def guardada(x: dict, **mudar) -> dict:
    return linha(**{**{c: x[c] for c in rd.CHAVE}, **x["guardado"], **mudar})


def foto(con) -> dict:  # noqa: F811
    return {(x["tribunal"], x["numero"], x["chave"]): dict(x) for x in con.execute("SELECT * FROM decisao_do_tribunal").fetchall()}


def test_o_arquivo_traz_99_resumos_e_5_artigos():
    assert len(LINHAS) == 100
    assert sum("decisao" in x["novo"] for x in LINHAS) == 99 and sum("artigo" in x["novo"] for x in LINHAS) == 5
    for x in LINHAS:
        if "decisao" in x["novo"]:
            assert x["novo"]["decisao"] == x["guardado"]["decisao"].replace(", multa", "", 1)


def test_muda_so_o_resumo_e_o_artigo_das_100_e_a_segunda_vez_nao_muda_nada(con):  # noqa: F811
    do_modelo = [linha(**{c: x[c] for c in (*rd.CHAVE, *rd.ROTULO)}) for x in rd.carregar()]
    dnb.gravar(con, [linha(), *do_modelo, *(guardada(x) for x in LINHAS)])
    antes = foto(con)
    assert ra.gravar(con, LINHAS) == {"conferidas": 100, "mudadas": 100, "ja_certas": 0, "com_outro_rotulo": 0, "fora_do_banco": 0}
    depois = foto(con)
    assert antes.keys() == depois.keys()
    assert {k for k in antes if antes[k] != depois[k]} == {ra._chave(x) for x in LINHAS}
    for x in LINHAS:
        assert {c: depois[ra._chave(x)][c] for c in rd.ROTULO} == {**x["guardado"], **x["novo"]}
    assert ra.gravar(con, LINHAS)["ja_certas"] == 100 and foto(con) == depois


@pytest.mark.parametrize("mudanca", [{"como_causa": "modelo"}, {"decisao": "outro resumo"}, {"grupo": "a_ler"}])
def test_a_que_ganhou_outro_rotulo_nao_e_tocada(con, mudanca):  # noqa: F811
    dnb.gravar(con, [guardada(LINHAS[0], **mudanca)])
    antes = foto(con)
    assert ra.gravar(con, LINHAS)["com_outro_rotulo"] == 1 and foto(con) == antes


def test_a_trava_recusa_outro_campo_e_decisao_do_modelo():
    do_modelo = {**copy.deepcopy(LINHAS[0]), **{c: rd.carregar()[0][c] for c in rd.CHAVE}}
    outro_campo = {**copy.deepcopy(LINHAS[0]), "novo": {"grupo": "a_ler"}}
    de_origem = copy.deepcopy(LINHAS[0])
    de_origem["guardado"]["como_causa"] = "leitura"
    for ruim in (do_modelo, outro_campo, de_origem, {**LINHAS[0], "novo": {}}):
        with pytest.raises(ra.ForaDaTrava):
            ra._confere([ruim])
    with pytest.raises(ra.ForaDaTrava):
        ra._confere([LINHAS[0], LINHAS[0]])
