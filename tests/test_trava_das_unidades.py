"""A trava das unidades (contato/trava_das_unidades.py), a pergunta da faixa e o aviso de valor incerto (contato/busca_de_precos.py), sem banco e sem modelo."""
from __future__ import annotations

import pytest

from contato import busca_de_precos as busca
from contato import juiz_dos_precos as juiz
from contato import leitura_das_compras as leitura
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
    assert leitura.contradiz(item("EXTINTOR ABC 8 KG", "UNIDADE"), compra("EXTINTOR ABC 6 KG", "UNIDADE"), False)
    assert leitura.nao_diz(item("MESA DE SOM 48 CANAIS", "UNIDADE"), compra("MESA DE SOM DIGITAL", "UNIDADE")) == "não diz quantos canais"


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
    precos = [{"id": n, "vale": v, "usa": True, "veredito": "mesmo", "antigo": False, "motivo": "", "nota": 0.9} for n, v in enumerate((47.0, 55.0, 1300.0, 1350.0))]
    com = busca.dar_faixas(precos, {0: "de pessoa", 1: "de empresa", 2: "de site", 3: "de site"})
    assert [p["faixa"] for p in com] == ["de pessoa ou de empresa", "de pessoa ou de empresa", "de site", "de site"]
    # a compra que ficou sozinha num tipo não faz uma escolha
    assert all("faixa" not in p for p in busca.dar_faixas(precos[:3], {0: "de pessoa", 1: "de empresa", 2: "de site"}))
    assert all("faixa" not in p for p in busca.dar_faixas(precos[:2], {0: "de pessoa", 1: "de empresa"}))


def test_a_medida_so_se_pergunta_quando_decide_o_valor_e_o_pedido_pequeno_fica_na_unidade_dele():
    def um(n, vale, por=None, quantidade=5000):
        return {"id": n, "vale": vale, "quantidade": quantidade, "usa": por is None, "por": por, "veredito": "mesmo", "antigo": False, "motivo": "", "nota": 0.9}
    copos = [*(um(n, 0.1) for n in range(5)), um(9, 30.0, "quilo")]
    lavagem = [*(um(n, 700000.0, quantidade=1) for n in (0, 8, 9, 10)), *(um(n, 11.0 + n / 10, "quilo") for n in range(1, 4))]
    assert not busca.pergunta_a_medida(copos, 5000) and busca.pergunta_a_medida(lavagem, 22500)
    aos_milhares, poucos = (busca.dar_faixas(lavagem, {}, q, por_medida=True) for q in (22500, 2))
    assert {p["faixa"] for p in aos_milhares if p["usa"]} == {"por quilo"} and {p["faixa"] for p in poucos if p["usa"]} == {"por unidade"}


def test_o_milhar_com_ponto_com_espaco_e_sem_nada_e_a_mesma_medida():
    """O Tribunal tira a pontuação. O "12 000 BTUS" dele virava zero, e a compra igual saía da conta como se fosse de outra medida."""
    assert len({tuple(busca.medidas(f"AR CONDICIONADO {t} BTUS")["btu"]) for t in ("12.000", "12 000", "12000")}) == 1
    assert busca.medidas("GALAO 1.5 L")["volume"] == {1500.0} and busca.medidas("PACOTE 0.500 KG")["peso"] == {500.0} and busca.medidas("FRASCO 2 500 ML")["volume"] == {500.0}


def test_o_valor_e_incerto_quando_menos_de_tres_compras_dizem_a_medida_do_pedido():
    from contato.pesquisa_de_precos import _incerto
    racao = [{"vale": 5.0 + n / 10, "usa": True, "falta": "" if n == 0 else "não diz 21% de proteína"} for n in range(5)]
    assert _incerto(racao)["frase"] == "O valor é incerto: só 1 das 5 compras diz 21% de proteína, que o pedido pede."
    assert _incerto(racao[1:])["frase"].startswith("O valor é incerto: nenhuma compra achada diz") and _incerto([{**p, "falta": ""} for p in racao]) is None


def test_a_porcentagem_e_medida_e_o_contrato_inteiro_contado_aos_milhares_sai_com_aviso():
    from contato.leitura_das_compras import contradiz, nao_diz
    from contato.pesquisa_de_precos import _incerto
    racao = {"texto": "ração para cães, proteína mínima de 21%", "unidade": "quilo"}
    assert nao_diz(racao, {"descricao": "RACAO PARA CAES ADULTOS", "unidade": "KG"}) == "não diz a porcentagem" and not nao_diz(racao, {"descricao": "RACAO CAES 22% PROTEINA", "unidade": "KG"})
    assert contradiz({"texto": "álcool 70%", "unidade": "litro"}, {"descricao": "ALCOOL 92%", "unidade": "LITRO"}, False)
    lavagem = [{"vale": 700000.0 + n, "usa": True, "falta": "", "quantidade": 1} for n in range(4)]
    assert "contrato inteiro" in _incerto(lavagem, 22500)["frase"] and _incerto(lavagem, 2) is None and "22.500" in _incerto(lavagem, 22500)["frase"]


@pytest.mark.parametrize("descricao", ["COPO 200 ML, ACONDICIONADO EM CAIXA COM 25 SACOS COM 100 UNIDADES EM CADA", "COPO 200 ML, CX C/25 PCTS DE 100 UNIDADES CADA",
                                       "COPO 200 ML, EMBALAGEM CONTENDO 100 UNIDADES. CAIXA COM 2.500 UNID. (25X100)"])
def test_a_caixa_de_pacotes_nao_vale_um_pacote(descricao):
    item = {"texto": "copo descartável 200 ml embalagem com 100 unidades", "unidade": "pacote", "quantidade": 100}
    conta = trava.encaixar(item, {"descricao": descricao, "unidade": "CAIXA", "quantidade": 10}, pelos_textos=True)
    assert conta["nao"] or conta["cabem"] == 25


@pytest.mark.parametrize("unidade, vem", [("Embalagem 100.0 UN", 100), ("Embalagem 100,00 UN", 100), ("Caixa 50.0 UN", 50), ("Caixa 1.000 UN", 1000), ("Embalagem UN", None)])
def test_a_embalagem_com_cem_luvas_nao_e_uma_luva(unidade, vem):
    conta = trava.encaixar({"texto": "luva de procedimento", "unidade": "unidade", "quantidade": 10000.0}, {"descricao": "LUVA DE PROCEDIMENTO LATEX", "unidade": unidade}, pelos_textos=True)
    assert conta["cabem"] == vem and conta["nao"] is False
