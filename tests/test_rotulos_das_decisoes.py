"""Os rótulos do modelo forte nas decisões guardadas (contato/rotulos_das_decisoes.py, 23/12/2026)."""
from __future__ import annotations

import copy
from collections import Counter

import pytest

from contato import classificador_das_decisoes as cl
from contato import db
from contato import decisoes_no_banco as dnb
from contato import regra_no_texto_completado as rt
from contato import rotulos_das_decisoes as rd
from contato.lambdas import compras_banco
from tests.test_decisoes_no_banco import con, linha  # noqa: F401 - con é o banco de teste com as migrações do piloto

ROTULOS = rd.carregar()


def antiga(rotulo: dict, **mudar) -> dict:
    base = linha(tribunal=rotulo["tribunal"], numero=rotulo["numero"], chave=rotulo["chave"], como_causa="leitura")
    base.update(mudar)
    return base


def test_o_arquivo_tem_as_367_com_a_origem_e_sem_as_duas_de_mesma_ementa():
    assert len(ROTULOS) == 367 and Counter(x["tribunal"] for x in ROTULOS) == {"TCE-MG": 274, "TCU": 93}
    assert Counter(x["como_causa"] for x in ROTULOS) == {dnb.ORIGENS_DO_MODELO_FORTE[0]: 333, dnb.ORIGENS_DO_MODELO_FORTE[1]: 34}
    assert not [x for x in ROTULOS if "1153865" in x["numero"] or "1179334" in x["numero"]]


def test_so_ha_classe_da_tabela_ou_o_id_que_o_codigo_ja_tinha_para_o_defeito_sem_classe():
    ids = Counter(x["causa_id"] for x in ROTULOS if x["causa_id"])
    assert set(ids) - set(cl.CAUSAS) == {"outra_causa_na_ementa"} and ids["outra_causa_na_ementa"] == 19
    assert all(len(x["trecho"]) <= 280 for x in ROTULOS)


def test_nenhum_resultado_contradiz_o_grupo():
    for x in ROTULOS:
        if x["tribunal"] == "TCE-MG":
            assert (x["resultado"] == "improcedente") <= (x["grupo"] == "improcedente"), x["numero"]
            assert ("irregularidade sanada" in x["resultado"]) <= (x["grupo"] == "sanada_pela_administracao"), x["numero"]


def test_grava_uma_vez_e_a_segunda_nao_muda_nada(con):  # noqa: F811
    alvo = ROTULOS[:5]
    dnb.gravar(con, [antiga(x) for x in alvo])
    assert rd.gravar(con, ROTULOS) == {"rotulos": 367, "mudadas": 5, "fora_do_banco": 362}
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


# ---------------------------------------------------------------------------
# A 0045: as 11 decisões de Minas relidas com o texto inteiro, 7 delas com alguma mudança
# ---------------------------------------------------------------------------

SQL_0045 = (compras_banco.PASTA / "0045_rotulos_das_decisoes_de_texto_completado.sql").read_text(encoding="utf-8")
CHAVES_0045 = {"27836-1327bb43", "27711-271af78d", "27729-6b4aefd8", "28050-1fa51ac1", "27703-ac72765d", "28090-25833cff", "28213-13d7ebe0"}
DAS_SETE = [x for x in ROTULOS if x["chave"] in CHAVES_0045]


def _gravadas(con) -> dict:  # noqa: F811
    linhas = con.execute(f"SELECT chave, {', '.join(rd.ROTULO)} FROM decisao_do_tribunal").fetchall()  # noqa: S608
    return {x["chave"]: {c: x[c] for c in rd.ROTULO} for x in linhas}


def test_a_0045_corrige_o_rotulo_da_manha_e_deixa_igual_ao_arquivo(con):  # noqa: F811
    assert len(DAS_SETE) == 7
    outra = antiga(next(x for x in ROTULOS if x["chave"] not in CHAVES_0045), como_causa=dnb.ORIGENS_DO_MODELO_FORTE[0])
    dnb.gravar(con, [antiga(x, como_causa=dnb.ORIGENS_DO_MODELO_FORTE[0]) for x in DAS_SETE] + [outra])
    with db.escrever(con):
        assert con.execute(SQL_0045).rowcount == 7
    gravadas = _gravadas(con)
    # o resumo da Denúncia 1114474 foi consertado depois da 0045 (contato/resumo_e_artigo_das_decisoes.py)
    assert gravadas["28090-25833cff"].pop("decisao").startswith("parcialmente procedente, multa, ")
    esperadas = {x["chave"]: {c: x[c] for c in rd.ROTULO} for x in DAS_SETE}
    del esperadas["28090-25833cff"]["decisao"]
    assert {c: gravadas[c] for c in esperadas} == esperadas
    assert gravadas[outra["chave"]] == {c: outra[c] for c in rd.ROTULO}
    assert rd.gravar(con, ROTULOS)["mudadas"] == 0


def test_sem_os_rotulos_da_manha_a_0045_nao_muda_nada_e_o_modulo_grava_o_certo(con):  # noqa: F811
    dnb.gravar(con, [antiga(DAS_SETE[0]), antiga(DAS_SETE[1], como_causa="regra")])
    with db.escrever(con):
        assert con.execute(SQL_0045).rowcount == 0
    assert rd.gravar(con, ROTULOS)["mudadas"] == 1
    assert _gravadas(con)[DAS_SETE[0]["chave"]] == {c: DAS_SETE[0][c] for c in rd.ROTULO}
    assert _gravadas(con)[DAS_SETE[1]["chave"]]["como_causa"] == "regra"


# ---------------------------------------------------------------------------
# As duas que a regra deixou aguardando classificação (Denúncias 1160157 e 1164069)
# ---------------------------------------------------------------------------

def test_as_duas_aguardando_recebem_o_rotulo_e_nenhuma_outra_linha_muda(con):  # noqa: F811
    das_18 = rt.carregar()
    duas = {"27828-7ce9e02c", "28066-301e93cd"}
    como_no_ar = [linha(**{c: x[c] for c in rd.CHAVE}, **rt.rotulo_da_regra(x)) for x in das_18]
    outras = [linha(**{c: x[c] for c in (*rd.CHAVE, *rd.ROTULO)}) for x in ROTULOS if x["chave"] not in duas]
    dnb.gravar(con, [linha(), *como_no_ar, *outras])

    def foto():
        return {(x["numero"], x["chave"]): dict(x) for x in con.execute("SELECT * FROM decisao_do_tribunal").fetchall()}

    antes = foto()
    assert {k[1] for k, x in antes.items() if x["grupo"] == "a_ler"} == duas
    assert rd.gravar(con, ROTULOS) == {"rotulos": 367, "mudadas": 2, "fora_do_banco": 0}
    depois = foto()
    assert antes.keys() == depois.keys() and {k[1] for k in antes if antes[k] != depois[k]} == duas
    for x in (x for x in ROTULOS if x["chave"] in duas):
        assert {c: depois[(x["numero"], x["chave"])][c] for c in rd.ROTULO} == {c: x[c] for c in rd.ROTULO}
    com_causa = [sum(x["grupo"] == "com_causa" for x in f.values()) for f in (antes, depois)]
    assert com_causa[1] == com_causa[0] + 1
    # a operação das 18 roda logo depois, na mesma função, e não desfaz as duas
    assert rt.gravar(con, das_18)["mudadas"] == 0 and rd.gravar(con, ROTULOS)["mudadas"] == 0 and foto() == depois


def test_o_trecho_das_duas_e_copia_da_ementa_inteira():
    ementas = {x["chave"]: x["ementa"] for x in rt.carregar()}
    assert all(x["trecho"] in ementas[x["chave"]] for x in ROTULOS if x["chave"] in ementas)
