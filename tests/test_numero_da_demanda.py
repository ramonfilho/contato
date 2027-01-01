"""O número da demanda que a pessoa escreve (contato/plano_anual.py, procurar_demanda): sem ano vale o da compra, e o de outro ano volta dito como de outro ano."""
import pytest

from contato import plano_anual

LINHA_26 = {"ano": 2026, "numero": 458, "classe": "CARIMBOS", "valor": 2500.0}
LINHA_27 = {"ano": 2027, "numero": 76, "classe": "LOCAÇÃO", "valor": 25000.0}
DEMANDAS = {"630/2026": [LINHA_26], "46/2026": [LINHA_26], "46/2027": [LINHA_27]}


@pytest.mark.parametrize("escrito, ano, situacao, demanda, linhas", [
    ("46", 2027, "achada", "46/2027", [LINHA_27]), ("46", 2026, "achada", "46/2026", [LINHA_26]),
    (" 46 / 27 ", 2027, "achada", "46/2027", [LINHA_27]), ("DFD nº 0046-2027", 2027, "achada", "46/2027", [LINHA_27]), (630, 2026, "achada", "630/2026", [LINHA_26]),
    ("46/2026", 2027, "de_outro_ano", "46/2026", [LINHA_26]), ("630/26", 2027, "de_outro_ano", "630/2026", [LINHA_26]), ("46/2027", 2026, "de_outro_ano", "46/2027", [LINHA_27]),
    ("999/2026", 2027, "de_outro_ano", "999/2026", []),
    ("630", 2027, "nao_achada", "630/2027", []), ("46/2028", 2028, "nao_achada", "46/2028", []),           # o número só existe em outro ano: não é trocado
    ("1.630/2026", 2026, "nao_achada", "1630/2026", [])])
def test_a_demanda_volta_com_o_ano_dela_e_nunca_trocada_em_silencio(escrito, ano, situacao, demanda, linhas):
    assert plano_anual.procurar_demanda(escrito, DEMANDAS, ano) == {"situacao": situacao, "demanda": demanda, "ano": int(demanda[-4:]), "linhas": linhas}


@pytest.mark.parametrize("escrito", [None, "", "não tenho", "0", "630/202", "630/2026/1", "123456/2026", "2026/630"])
def test_o_que_nao_e_um_numero_de_demanda_nao_vira_outro_numero(escrito):
    assert plano_anual.procurar_demanda(escrito, DEMANDAS, 2026) == {"situacao": "sem_numero", "demanda": None, "ano": None, "linhas": []}
