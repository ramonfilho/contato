"""A trava das unidades (contato/trava_das_unidades.py), a pergunta da faixa e o aviso de valor incerto (contato/busca_de_precos.py), sem banco e sem modelo."""
from __future__ import annotations

import pytest

from contato import busca_de_precos as busca
from contato import juiz_dos_precos as juiz
from contato import trava_das_unidades as trava


def item(texto, unidade, quantidade=1):
    return {"texto": texto, "unidade": unidade, "quantidade": quantidade}


def compra(descricao, unidade, quantidade=None):
    return {"id": 1, "descricao": descricao, "unidade": unidade, "quantidade": quantidade}


@pytest.mark.parametrize(("do_item", "da_compra", "cabem"), [
    (item("LIMPEZA DE CAIXA D AGUA", "LITRO", 297000), compra("LIMPEZA DE CAIXA D AGUA", "M³"), 1000), (item("CLIPPING", "MÊS", 12), compra("CLIPPING", "ANO"), 12),
    (item("ALCOOL", "LITRO"), compra("ALCOOL GALAO DE 5 LITROS", "GALAO"), 5), (item("CARTAZ", "UNIDADE"), compra("CARTAZ", "MILHEIRO"), 1000),
    (item("FITA CX C 50 UNIDADES", "UNIDADE"), compra("FITA C/50", "CAIXA"), None)])
def test_a_conta_segura_sai_da_tabela(do_item, da_compra, cabem):
    conta = trava.encaixar(do_item, da_compra)
    assert (conta["cabem"], conta["nao"], conta["por"]) == (cabem, False, None)


def test_sem_conta_segura_a_compra_nao_entra():
    assert trava.encaixar(item("TINTA", "LITRO"), compra("TINTA", "METRO"))["nao"]
    assert trava.encaixar(item("SIU 52MG", "UNIDADE"), compra("LEVONORGESTREL 52 MG", "CAIXA"))["nao"]
    assert trava.encaixar(item("MADEIRA", "UNIDADE"), compra("MADEIRA", "UNIDADE"), (1.0, "unidade", 1.0, "metro"))["nao"]
    assert trava.encaixar(item("LAVANDERIA", "SERVIÇO", 22500), compra("LAVANDERIA", "KILOGRAMA"))["por"] == "quilo"


def test_o_numero_do_lote_nao_e_medida_e_a_medida_contraria_tira():
    assert "folha" in busca.medidas("LOTE 4 AGENDA 200 FOLHAS") and 4.0 not in juiz._numeros(busca.sem_numero_do_edital("LOTE 4 AGENDA"))
    assert juiz._contradiz(item("EXTINTOR ABC 8 KG", "UNIDADE"), compra("EXTINTOR ABC 6 KG", "UNIDADE"), False)
    assert juiz._nao_diz(item("MESA DE SOM 48 CANAIS", "UNIDADE"), compra("MESA DE SOM DIGITAL", "UNIDADE")) == "não diz quantos canais"


def test_precos_espalhados_viram_aviso_e_a_faixa_escolhida_refaz_a_conta():
    precos = [{"id": n, "vale": v, "usa": True, "veredito": "mesmo", "antigo": False, "motivo": ""} for n, v in enumerate((47.0, 50.0, 55.0, 1300.0, 1366.0, 1400.0))]
    assert busca.espalhou(precos) == {"menor": 47.0, "maior": 1400.0} and busca.espalhou(precos[:3]) is None
    com = busca.dar_faixas(precos, {n: "de pessoa" if n < 3 else "de site" for n in range(6)})
    assert [p["vale"] for p in busca.da_faixa(com, "de site") if p["usa"]] == [1300.0, 1366.0, 1400.0]
    assert all("faixa" not in p for p in busca.dar_faixas(precos, {n: "um só" for n in range(6)}))
