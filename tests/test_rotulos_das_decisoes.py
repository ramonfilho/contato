"""Os rótulos do modelo forte nas decisões guardadas (contato/rotulos_das_decisoes.py, 23/12/2026)."""
from __future__ import annotations

import copy
from collections import Counter

import pytest

from contato import classificador_das_decisoes as cl
from contato import decisoes_no_banco as dnb
from contato import rotulos_das_decisoes as rd
from tests.test_decisoes_no_banco import con, linha  # noqa: F401 - con é o banco de teste com as migrações do piloto

ROTULOS = rd.carregar()


def antiga(rotulo: dict, **mudar) -> dict:
    base = linha(tribunal=rotulo["tribunal"], numero=rotulo["numero"], chave=rotulo["chave"], como_causa="leitura")
    base.update(mudar)
    return base


def test_o_arquivo_tem_as_365_com_a_origem_e_sem_as_duas_de_mesma_ementa():
    assert len(ROTULOS) == 365 and Counter(x["tribunal"] for x in ROTULOS) == {"TCE-MG": 272, "TCU": 93}
    assert Counter(x["como_causa"] for x in ROTULOS) == {dnb.ORIGENS_DO_MODELO_FORTE[0]: 333, dnb.ORIGENS_DO_MODELO_FORTE[1]: 32}
    assert not [x for x in ROTULOS if "1153865" in x["numero"] or "1179334" in x["numero"]]


def test_so_ha_classe_da_tabela_ou_o_id_que_o_codigo_ja_tinha_para_o_defeito_sem_classe():
    ids = Counter(x["causa_id"] for x in ROTULOS if x["causa_id"])
    assert set(ids) - set(cl.CAUSAS) == {"outra_causa_na_ementa"} and ids["outra_causa_na_ementa"] == 20
    assert all(len(x["trecho"]) <= 280 for x in ROTULOS)


def test_nenhum_resultado_contradiz_o_grupo():
    for x in ROTULOS:
        if x["tribunal"] == "TCE-MG":
            assert (x["resultado"] == "improcedente") <= (x["grupo"] == "improcedente"), x["numero"]
            assert ("irregularidade sanada" in x["resultado"]) <= (x["grupo"] == "sanada_pela_administracao"), x["numero"]


def test_grava_uma_vez_e_a_segunda_nao_muda_nada(con):  # noqa: F811
    alvo = ROTULOS[:5]
    dnb.gravar(con, [antiga(x) for x in alvo])
    assert rd.gravar(con, ROTULOS) == {"rotulos": 365, "mudadas": 5, "fora_do_banco": 360}
    for x in alvo:
        gravada = con.execute(f"SELECT {', '.join(rd.ROTULO)} FROM decisao_do_tribunal WHERE numero = %s AND chave = %s",  # noqa: S608
                              (x["numero"], x["chave"])).fetchone()
        assert {c: gravada[c] for c in rd.ROTULO} == {c: x[c] for c in rd.ROTULO}
    assert rd.gravar(con, ROTULOS)["mudadas"] == 0


def test_so_troca_a_origem_antiga_e_nao_toca_nas_outras_decisoes(con):  # noqa: F811
    da_regra = linha(numero="Denúncia 1", chave="1", como_causa="regra")
    corrigida = antiga(ROTULOS[0], como_causa="modelo")
    dnb.gravar(con, [da_regra, corrigida])
    assert rd.gravar(con, ROTULOS)["mudadas"] == 0
    assert {x["como_causa"] for x in con.execute("SELECT como_causa FROM decisao_do_tribunal").fetchall()} == {"regra", "modelo"}


def test_o_estado_conta_o_rotulo_novo_como_de_modelo(con):  # noqa: F811
    com_causa = next(x for x in ROTULOS if x["grupo"] == "com_causa" and x["tribunal"] == "TCE-MG")
    dnb.gravar(con, [antiga(com_causa)])
    rd.gravar(con, ROTULOS)
    assert dnb.estado(con)["por_tribunal"]["TCE-MG"]["com_causa_por_modelo"] == 1
    assert [x["numero"] for x in dnb.buscar(con, so_rotuladas_por_modelo=True)] == [com_causa["numero"]]


@pytest.mark.parametrize("mudanca", [{"grupo": "outro"}, {"como_causa": "leitura"}, {"trecho": ""}, {"sobra": 1}])
def test_linha_fora_do_formato_recusa_o_arquivo(mudanca):
    ruim = copy.deepcopy(next(x for x in ROTULOS if x["grupo"] == "com_causa"))
    ruim.update(mudanca)
    with pytest.raises(rd.RotuloInvalido):
        rd._confere(ruim, 1)
