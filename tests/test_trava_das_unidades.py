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


def test_precos_espalhados_viram_aviso_e_a_faixa_da_maioria_ja_vem_com_a_conta():
    precos = [{"id": n, "vale": v, "usa": True, "veredito": "mesmo", "antigo": False, "motivo": "", "nota": 0.9} for n, v in enumerate((47.0, 50.0, 55.0, 1300.0, 1366.0, 1400.0, 1390.0))]
    assert busca.espalhou(precos) == {"menor": 47.0, "maior": 1400.0} and busca.espalhou(precos[:3]) is None
    com = busca.dar_faixas(precos, {n: "de pessoa" if n < 3 else "de site" for n in range(7)})
    # a maioria é de site: a conta já sai dela, e a outra faixa está a um clique
    assert {p["faixa"] for p in com if p["sugerida"]} == {"de site"} == {p["faixa"] for p in com if p["usa"]}
    assert [p["vale"] for p in busca.da_faixa(com, "de pessoa") if p["usa"]] == [47.0, 50.0, 55.0]
    assert busca.espalhou(com) is None and "o valor deste item usa de site" in com[0]["motivo"]
    assert all("faixa" not in p for p in busca.dar_faixas(precos, {n: "um só" for n in range(7)}))


def test_dois_tipos_de_preco_parecido_viram_uma_faixa_so():
    """Um botão por faixa só quando a diferença é de verdade: entre R$ 47 e R$ 55 não há o que escolher."""
    precos = [{"id": n, "vale": v, "usa": True, "veredito": "mesmo", "antigo": False, "motivo": "", "nota": 0.9} for n, v in enumerate((47.0, 55.0, 1300.0))]
    com = busca.dar_faixas(precos, {0: "de pessoa", 1: "de empresa", 2: "de site"})
    assert [p["faixa"] for p in com] == ["de pessoa ou de empresa", "de pessoa ou de empresa", "de site"]
    assert all("faixa" not in p for p in busca.dar_faixas(precos[:2], {0: "de pessoa", 1: "de empresa"}))


def test_a_medida_so_se_pergunta_quando_decide_o_valor_e_o_pedido_pequeno_fica_na_unidade_dele():
    def um(n, vale, por=None):
        return {"id": n, "vale": vale, "usa": por is None, "por": por, "veredito": "mesmo", "antigo": False, "motivo": "", "nota": 0.9}
    copos = [*(um(n, 0.1) for n in range(5)), um(9, 30.0, "quilo")]
    lavagem = [um(0, 90000.0), *(um(n, 11.0 + n / 10, "quilo") for n in range(1, 5))]
    assert not busca.pergunta_a_medida(copos, 5000) and busca.pergunta_a_medida(lavagem, 22500) and busca.pergunta_a_medida(lavagem, 2)
    aos_milhares, poucos = (busca.dar_faixas(lavagem, {}, q, por_medida=True) for q in (22500, 2))
    assert {p["faixa"] for p in aos_milhares if p["usa"]} == {"por quilo"} and {p["faixa"] for p in poucos if p["usa"]} == {"por unidade"}


def test_o_milhar_com_ponto_com_espaco_e_sem_nada_e_a_mesma_medida():
    """O Tribunal tira a pontuação. O "12 000 BTUS" dele virava zero, e a compra igual saía da conta como se fosse de outra medida."""
    assert len({tuple(busca.medidas(f"AR CONDICIONADO {t} BTUS")["btu"]) for t in ("12.000", "12 000", "12000")}) == 1
    assert busca.medidas("GALAO 1.5 L")["volume"] == {1500.0} and busca.medidas("PACOTE 0.500 KG")["peso"] == {500.0} and busca.medidas("FRASCO 2 500 ML")["volume"] == {500.0}
