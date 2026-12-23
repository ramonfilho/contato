"""A regra escrita no texto inteiro das 18 decisões de Minas (contato/regra_no_texto_completado.py, 23/12/2026)."""
from __future__ import annotations

import copy
import datetime as dt

import pytest

from contato import decisoes_no_banco as dnb
from contato import regra_no_texto_completado as rt
from contato import rotulos_das_decisoes as rd
from tests.test_decisoes_no_banco import con, linha  # noqa: F401 - con é o banco de teste com as migrações do piloto

LINHAS = rt.carregar()
# As únicas trocas entre o rótulo guardado e o da regra no texto inteiro. As outras 14 ficam iguais nos dez campos.
MUDAM = {
    "27828-7ce9e02c": {"grupo": "a_ler", "resultado": "aguardando classificação (a ler)", "decisao": "a ler, arquivamento"},
    "28066-301e93cd": {"grupo": "a_ler", "resultado": "aguardando classificação (parcialmente procedente)",
                       "decisao": "parcialmente procedente, multa, arquivamento, sem sanção por ausência de dolo ou erro grosseiro"},
    "28191-0b508a96": {"decisao": "extinto sem mérito (perda de objeto ou semelhante), multa, determinação, arquivamento"},
    "28313-1b432776": {"decisao": "parcialmente procedente, recomendação, arquivamento"},
}
ESPERADO = {x["chave"]: {**x["guardado"], **MUDAM.get(x["chave"], {})} for x in LINHAS}


def guardada(x: dict) -> dict:
    return linha(tribunal=x["tribunal"], numero=x["numero"], chave=x["chave"], natureza=x["natureza"], **x["guardado"])


def de_modelo() -> list[dict]:
    return [linha(**{c: r[c] for c in (*rd.CHAVE, *rd.ROTULO)}) for r in rd.carregar() if tuple(r[c] for c in rd.CHAVE) not in rt.DEZOITO]


def foto(con) -> dict:  # noqa: F811
    """Todas as colunas de todas as linhas, com o dia da gravação e o id."""
    return {(x["tribunal"], x["numero"], x["chave"]): {c: x[c] for c in x.keys()}
            for x in con.execute("SELECT * FROM decisao_do_tribunal").fetchall()}


def test_a_regra_no_texto_inteiro_da_a_tabela():
    assert {x["chave"]: rt.rotulo_da_regra(x) for x in LINHAS} == ESPERADO


def test_muda_so_as_da_tabela_e_nenhuma_outra_decisao(con):  # noqa: F811
    outras = [*de_modelo(), linha(), linha(numero="Denúncia 1164069", chave="28066-outra", grupo="improcedente", resultado="improcedente",
                                           causa="", causa_id="", causas=[], documento="", artigo="", trecho="", como_causa="")]
    dnb.gravar(con, [*outras, *(guardada(x) for x in LINHAS)], hoje=dt.date(2026, 12, 20))
    antes = foto(con)
    assert sum(x["como_causa"] in dnb.ORIGENS_DE_MODELO for x in antes.values()) == 365
    assert rt.gravar(con, LINHAS) == {"conferidas": 18, "mudadas": 4, "ja_certas": 14, "com_outro_rotulo": 0, "fora_do_banco": 0}
    depois = foto(con)
    assert antes.keys() == depois.keys()
    assert {k[2] for k in antes if antes[k] != depois[k]} == set(MUDAM)
    assert {k[2]: {c: depois[k][c] for c in rd.ROTULO} for k in rt.DEZOITO} == ESPERADO
    assert rt.gravar(con, LINHAS)["mudadas"] == 0 and foto(con) == depois


def test_a_trava_recusa_chave_fora_da_lista_e_nao_grava_nada(con):  # noqa: F811
    dnb.gravar(con, [*de_modelo(), *(guardada(x) for x in LINHAS)])
    antes = foto(con)
    intrusa = {**copy.deepcopy(LINHAS[0]), **{c: rd.carregar()[0][c] for c in rd.CHAVE}}
    for ruim in ([*LINHAS, intrusa], [intrusa, *LINHAS[1:]], LINHAS[1:], [*LINHAS, LINHAS[0]], []):
        with pytest.raises(rt.ForaDaLista):
            rt.gravar(con, ruim)
    assert foto(con) == antes


def test_so_as_duas_que_ficaram_aguardando_tem_rotulo_do_modelo_forte():
    assert len(rt.DEZOITO) == 18
    do_modelo = rt.DEZOITO.intersection(tuple(x[c] for c in rd.CHAVE) for x in rd.carregar())
    assert {k[2] for k in do_modelo} == {"27828-7ce9e02c", "28066-301e93cd"}


@pytest.mark.parametrize("origem", ["modelo", "leitura", *dnb.ORIGENS_DO_MODELO_FORTE])
def test_a_das_18_que_ganhou_rotulo_depois_nao_e_tocada(con, origem):  # noqa: F811
    x = next(x for x in LINHAS if x["chave"] == "28066-301e93cd")
    dnb.gravar(con, [linha(numero=x["numero"], chave=x["chave"], como_causa=origem)])
    antes = foto(con)
    assert rt.gravar(con, LINHAS) == {"conferidas": 18, "mudadas": 0, "ja_certas": 0, "com_outro_rotulo": 1, "fora_do_banco": 17}
    assert foto(con) == antes


def test_o_rotulo_sem_origem_dado_depois_tambem_fica(con):  # noqa: F811
    """O par de modelos grava "improcedente" sem origem nenhuma: só o rótulo inteiro igual ao guardado é trocado."""
    x = next(x for x in LINHAS if x["chave"] == "27828-7ce9e02c")
    dnb.gravar(con, [{**guardada(x), "resultado": "aguardando classificação (a ler)", "decisao": "a ler, arquivamento"}])
    antes = foto(con)
    assert rt.gravar(con, LINHAS)["com_outro_rotulo"] == 1
    assert foto(con) == antes
