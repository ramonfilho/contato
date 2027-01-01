"""A trava de bom senso dos preços: a leitura certa de cada compra, e o valor absurdo que não vira preço. Os casos são da base de 27/12/2026, com o número que saiu errado."""
from __future__ import annotations

import datetime as dt

import pytest

from contato import bom_senso_dos_precos as bom
from contato import busca_de_precos as busca
from contato import leitura_das_compras as leitura

HOJE = dt.date(2026, 12, 27)
RACAO = {"texto": "ração seca para cães adultos, proteína bruta mínima de 21%", "unidade": "quilo", "quantidade": 3000.0}
SACO = "RACAO SECA PARA CAES ADULTOS 20KG, EMBALAGEM COM 20 KG, SODIO NO MINIMO 2.000MG/KG, OMEGA 6 NO MINIMO 15G/KG"
LAVAGEM = {"texto": "prestação de serviços de lavanderia hospitalar", "unidade": "serviço", "quantidade": 22500.0}


def compra(n, preco, descricao, unidade="UNIDADE", quantidade=500.0, veredito="mesmo", cabem=None, orgao=None, nota=0.9):
    return {"id": n, "preco": preco, "descricao": descricao, "unidade": unidade, "quantidade": quantidade, "veredito": veredito, "cabem": cabem, "por": None, "porque": "", "falta": "", "a_mais": "",
            "orgao_id": orgao or n, "empresa_id": n, "compra": f"contrato {n}", "dia": HOJE - dt.timedelta(days=30 + n), "nota": nota}


def valor(item, linhas, daqui=frozenset()):
    """O caminho da pesquisa: a referência, a releitura, a conta e a trava. Volta o preço do meio, o motivo de ficar a cotar e as compras."""
    ref = bom.referencia(item, linhas, daqui)
    precos = [{**p, "referencia": ref} for p in busca.escolher_conferidos(bom.reler(item, linhas, ref, daqui), HOJE, item["quantidade"])]
    return busca.meio([p["vale"] for p in precos if p["usa"]]), bom.a_cotar(precos), precos


def escolhida(precos, medida):
    """O preço do meio com a medida que a pessoa escolheu, e não a que já estava no valor."""
    return busca.meio([p["vale"] for p in busca.da_faixa(precos, medida) if p["usa"]])


def test_o_preco_do_saco_escrito_como_preco_do_quilo_vira_o_do_quilo():
    por_quilo = [compra(n, p, "RACAO SECA PARA CAES ADULTOS", "QUILOGRAMA") for n, p in ((1, 5.6), (2, 6.0), (3, 6.4))]
    meio, a_cotar, precos = valor(RACAO, [compra(9, 116.08, SACO, "KG"), *por_quilo])
    saco = next(p for p in precos if p["id"] == 9)
    assert (saco["cabem"], saco["vale"], saco["usa"]) == (20.0, 5.8, True) and saco["porque"] == "o preço é o da embalagem inteira, que tem 20 quilos"
    assert meio == pytest.approx(5.9) and a_cotar == ""


def test_o_quilo_que_diz_o_saco_e_ja_tem_o_preco_do_quilo_fica_como_esta():
    por_quilo = [compra(n, p, "RACAO SECA PARA CAES ADULTOS", "QUILOGRAMA") for n, p in ((1, 5.6), (2, 6.0), (3, 6.4))]
    saco = next(p for p in valor(RACAO, [compra(9, 4.09, "RACAO PARA CAES ADULTOS EM SACOS DE 20KG", "KG"), *por_quilo])[2] if p["id"] == 9)
    assert (saco["cabem"], saco["vale"], saco["usa"]) == (None, 4.09, True)


def test_sem_com_o_que_conferir_o_preco_de_duas_leituras_nao_entra_na_conta():
    meio, _, precos = valor(RACAO, [compra(1, 116.08, SACO, "KG"), compra(2, 4.09, "RACAO PARA CAES ADULTOS EM SACOS DE 20KG", "KG")])
    assert meio is None and {p["motivo"] for p in precos} == {bom.DA_EMBALAGEM}


def test_o_preco_do_contrato_inteiro_nao_vira_o_de_uma_lavagem():
    inteiros = [compra(n, p, "PRESTACAO DE SERVICOS DE LAVANDERIA HOSPITALAR", quantidade=q) for n, p, q in ((1, 448145.07, 1.0), (2, 745175.0, 24.0), (3, 57000.0, 12.0), (7, 81000.0, 30.0))]
    meio, a_cotar, precos = valor(LAVAGEM, inteiros)
    assert meio is None and a_cotar == bom.SO_CONTRATOS and {p["motivo"] for p in precos} == {bom.DO_CONTRATO}
    # quando há compra contada, ela dá o preço, e a do contrato inteiro continua fora
    contadas = [compra(n, p, "PRESTACAO DE SERVICOS DE LAVANDERIA HOSPITALAR", quantidade=9000.0) for n, p in ((4, 21.0), (5, 24.0), (6, 28.0))]
    assert valor(LAVAGEM, [*inteiros, *contadas])[0] == pytest.approx(24.0)


def test_a_compra_de_uma_unidade_so_vale_quando_combina_com_as_outras():
    pneu = {"texto": "pneu 175/70 R13", "unidade": "unidade", "quantidade": 80.0}
    outras = [compra(n, p, "PNEU 175/70 R13", quantidade=40.0) for n, p in ((1, 210.0), (2, 230.0), (3, 250.0))]
    usadas = {p["id"]: p["usa"] for p in valor(pneu, [*outras, compra(4, 240.0, "PNEU 175/70 R13", quantidade=1.0), compra(5, 19200.0, "PNEU 175/70 R13", quantidade=1.0)])[2]}
    assert usadas == {1: True, 2: True, 3: True, 4: True, 5: False}


def test_a_caixa_com_doze_e_a_unidade_do_item_quando_os_outros_pagaram_pela_caixa():
    giz = {"texto": "giz pastel oleoso com 12 cores", "unidade": "unidade", "quantidade": 800.0}
    divididas = [compra(n, p, "GIZ PASTEL OLEOSO", "Caixa 12,00 UN", veredito="outra_unidade", cabem=12.0) for n, p in ((1, 5.03), (2, 9.0), (3, 14.0))]
    por_caixa = [compra(n, p, "GIZ PASTEL OLEOSO 12 CORES") for n, p in ((4, 10.0), (5, 12.0), (6, 13.0))]
    meio, a_cotar, _ = valor(giz, [*divididas, *por_caixa])
    assert meio == pytest.approx(11.0) and a_cotar == ""
    # e a caneta avulsa continua dividida, porque os outros pagaram pela caneta
    caneta = {"texto": "caneta azul para quadro branco", "unidade": "unidade", "quantidade": 300.0}
    avulsas = [compra(n, p, "CANETA AZUL PARA QUADRO BRANCO") for n, p in ((4, 2.0), (5, 2.2), (6, 2.4))]
    caixa = compra(1, 26.4, "CANETA AZUL PARA QUADRO BRANCO", "Caixa 12,00 UN", veredito="outra_unidade", cabem=12.0)
    assert next(p for p in valor(caneta, [caixa, *avulsas])[2] if p["id"] == 1)["vale"] == 2.2


MANGUEIRA = {"texto": "MANGUEIRA LED C ESTROBINHO OURO", "unidade": "UNIDADE", "quantidade": 100.0}
ROLO = "MANGUEIRA DE LED, 13MM DE DIÂMETRO, CORTE A CADA METRO, 40 LEDS POR METRO COM ESTROBINHOS, 220 VOLTS. ROLO COM 100 METROS CONTENDO: 5 CABOS DE FORÇA"


def test_o_preco_do_rolo_inteiro_nao_vira_o_do_metro():
    """A mangueira de LED saiu a R$ 1.360,80, contra R$ 13,84 pagos: as compras dos outros são do rolo de 100 metros, e o item diz só "unidade"."""
    rolos = [compra(n, 1360.8, ROLO, "UN", 20.0) for n in range(1, 6)] + [compra(6, 1360.8, ROLO[:90], "UN", 6.0)]        # a última perdeu o fim do texto, e tem o mesmo preço
    meio, _, precos = valor(MANGUEIRA, rolos)
    assert meio == 13.61 and {p["motivo"] for p in precos} == {""} and {p["sugerida"] for p in precos} == {True}        # o metro é o mais provável, e a pessoa pode trocar
    assert [escolhida(precos, medida) for medida in ("por metro", "por rolo de 100 metros")] == [13.61, 1360.8]
    meio, a_cotar, precos = valor(MANGUEIRA, [*rolos, compra(9, 13.84, "MANGUEIRA LED C ESTROBINHO OURO", quantidade=100.0, orgao=77)], frozenset({77}))
    assert meio == pytest.approx(13.61, abs=0.01) and a_cotar == "" and sum(p["porque"] == "o preço é o da embalagem inteira, que tem 100 metros" for p in precos) == 6


def test_o_rolo_vira_metro_quando_outras_compras_tem_o_preco_do_metro():
    fio = {"texto": "FIO PARALELO 2X1,5", "unidade": "UND", "quantidade": 3000.0}
    por_metro = [compra(n, p, "FIO PARALELO 2X1,5", u, 1000.0) for n, p, u in ((1, 2.9, "METRO"), (2, 3.1, "M"), (3, 3.0, "UN"))]
    meio, a_cotar, precos = valor(fio, [compra(9, 340.0, "FIO PARALELO 2X1,5 ROLO DE 100 METROS", "UN", 5.0), *por_metro])
    assert meio == pytest.approx(3.05) and next(p for p in precos if p["id"] == 9)["cabem"] == 100 and escolhida(precos, "por metro") == pytest.approx(3.05) and escolhida(precos, "por rolo de 100 metros") == 340.0


def test_cada_rolo_se_divide_pelos_metros_que_ele_diz():
    """O rolo de 50 metros era dividido pelos 100 do rolo do meio, e o metro saía pela metade."""
    rolos = [*(compra(n, 1360.0, ROLO, "UN", 20.0) for n in range(1, 5)), compra(5, 680.0, ROLO.replace("100 METROS", "50 METROS"), "UN", 20.0)]
    precos = valor(MANGUEIRA, rolos)[2]
    cinquenta = next(p for p in precos if p["id"] == 5)["leituras"]
    assert list(cinquenta) == ["por metro"] and cinquenta["por metro"] == {"cabem": 50.0, "vale": 13.6}


@pytest.mark.parametrize("item, descricao, preco", [
    ({"texto": "FITA ZEBRADA DE SINALIZAÇÃO", "unidade": "UN", "quantidade": 137.0}, "FITA ZEBRADA 70 MM ROLO COM 200 M", 17.0),         # o metro sairia a centavos: a unidade é o rolo
    ({"texto": "MANGUEIRA DE LED ROLO COM 100 METROS", "unidade": "UN", "quantidade": 100.0}, ROLO, 1360.8),                          # o item já diz o rolo
    ({"texto": "MANGUEIRA DE LED", "unidade": "UN", "quantidade": 10.0}, ROLO, 1360.8),                                               # dez rolos é um pedido comum
    ({"texto": "LOCAÇÃO DE PISO", "unidade": "UN", "quantidade": 500.0}, "LOCACAO DE BANHEIRO, SUPORTE PARA PAPEL HIGIENICO (ROLO DE 300M)", 990.0),      # o rolo é de outra coisa
])
def test_o_rolo_que_e_a_unidade_do_item_fica_como_esta(item, descricao, preco):
    assert valor(item, [compra(n, preco, descricao, "UN", 200.0) for n in (1, 2, 3)])[:2] == (preco, "")


def dividida(n, preco, descricao, unidade, tem):
    """A compra da embalagem, que o modelo já dividiu pelo que vem nela."""
    return compra(n, preco, descricao, unidade, veredito="outra_unidade", cabem=tem)


@pytest.mark.parametrize("item, linhas, meio, da_caixa", [
    # o pano de chão: um fardo no meio de compras avulsas de R$ 2 a R$ 15, que são um grupo só, com o preço espalhado
    ({"texto": "pano de chão", "unidade": "unidade", "quantidade": 1000.0},
     [dividida(1, 23.49, "PANO DE CHAO", "Fardo 12,00 UN", 12.0), *(compra(n, v, "PANO DE CHAO") for n, v in enumerate((2.0, 2.5, 3.2, 3.5, 3.6, 3.7, 4.5, 5.0, 9.0, 11.0, 15.0), 2))], 3.5, 23.49),
    # a luva: as avulsas iguais pelo texto têm todas o preço da caixa, e o pedido por unidade fica com o de uma luva
    ({"texto": "luva nitrílica para procedimento", "unidade": "unidade", "quantidade": 2.0},
     [*(dividida(n, v, "LUVA NITRILICA PARA PROCEDIMENTO", "Embalagem 100,00 UN", 100.0) for n, v in ((1, 20.0), (2, 22.0), (3, 24.0))),
      *(compra(n, v, "LUVA NITRILICA PARA PROCEDIMENTO", veredito="outro") for n, v in enumerate((18.0, 19.0, 21.0, 23.0), 4))], 0.22, 22.0),
])
def test_o_pedido_por_unidade_sai_com_o_preco_de_uma_e_a_caixa_dividida(item, linhas, meio, da_caixa):
    achado, _, precos = valor(item, linhas)
    assert achado == pytest.approx(meio, rel=0.01) and {p["faixa"] for p in precos if p["usa"]} == {"por unidade"}
    grande = next(n for p in precos for n in p.get("leituras", ()) if n != "por unidade")
    assert escolhida(precos, grande) == da_caixa


def test_a_licenca_com_16_nucleos_nao_e_embalagem():
    """Ela também diz quantos vêm em uma, mas ninguém compra por embalagem dela, e a página não pergunta."""
    licenca = {"texto": "windows server standard 2022", "unidade": "unidade", "quantidade": 2.0}
    linhas = [dividida(1, 7400.0, "WINDOWS SERVER STANDARD 2022 COM 16 NUCLEOS", "UNIDADE", 16.0), *(compra(n, v, "WINDOWS SERVER STANDARD 2022") for n, v in ((2, 400.0), (3, 450.0), (4, 6900.0), (5, 7000.0)))]
    assert not busca.em_duvida(valor(licenca, linhas)[2])


def test_entre_a_caixa_e_a_unidade_quem_decide_e_o_pedido():
    """Os outros pagaram a caneta avulsa e a caixa de 50. A avulsa de R$ 44,00 tem o preço da caixa e não diz quantas vêm nela: fica fora, com o motivo. O que a prefeitura pagou pela caixa não muda a unidade."""
    caneta = {"texto": "caneta azul", "unidade": "unidade", "quantidade": 300.0}
    outras = [*(dividida(n, v, "CANETA AZUL", "Caixa 50 UN", 50.0) for n, v in ((1, 45.0), (2, 50.0), (3, 55.0))), *(compra(n, v, "CANETA AZUL") for n, v in ((4, 0.9), (5, 1.0), (6, 44.0), (7, 46.0)))]
    for daqui in ((), (compra(9, 48.0, "CANETA AZUL", quantidade=200.0, orgao=77),)):
        meio, _, precos = valor(caneta, [*outras, *daqui], frozenset({77}))
        assert meio == 1.0 and {p["id"]: p["vale"] for p in precos if p["usa"]} == {1: 0.9, 2: 1.0, 3: 1.1, 4: 0.9, 5: 1.0}
        assert {p["motivo"] for p in precos if p["id"] in (6, 7, 9)} == {bom.PRECO_DA_CAIXA} and not any(p["o_pedido_nao_diz"] for p in precos if "o_pedido_nao_diz" in p)
        assert escolhida(precos, "por caixa com 50") == pytest.approx(47.0, abs=1.0)


CANETAS = ((0.43, 9080.0), (0.52, 6050.0), (0.5, 750.0), (0.53, 800.0), (0.7, 4000.0), (1.46, 2500.0), (2.65, 1300.0), (4.0, 1000.0), (6.07, 1000.0), (200.0, 65.0), (300.0, 65.0), (335.0, 52.0))


def test_a_caneta_da_prova_sai_com_o_preco_de_uma_mesmo_com_as_compras_longe_uma_da_outra():
    """Em 01/01/2027 a opção certa sumia, porque as canetas avulsas iam de R$ 0,43 a R$ 335,00. Sobrava a caixa com 50, e quem clicava saía com R$ 25,00 cada."""
    caneta = {"texto": "caneta esferográfica azul", "unidade": "unidade", "quantidade": 3000.0}
    linhas = [*(dividida(n, v, "CANETA ESFEROGRAFICA AZUL", "Caixa 50 UN", 50.0) for n, v in ((1, 19.4), (2, 25.0), (3, 25.0))), *(compra(n, v, "CANETA ESFEROGRAFICA AZUL", quantidade=q) for n, (v, q) in enumerate(CANETAS, 4))]
    meio, _, precos = valor(caneta, linhas)
    assert 0.5 <= meio <= 0.7 and bom.a_cotar(precos, True, True) == "" and escolhida(precos, "por caixa com 50") == 25.0


@pytest.mark.parametrize("item", ["giz pastel oleoso com 12 cores", "giz pastel oleoso caixa com 12 unidades"])
def test_o_pedido_que_diz_quantas_vem_fica_com_a_embalagem_dele(item):
    linhas = [dividida(n, v, "GIZ PASTEL OLEOSO", "Caixa 12,00 UN", 12.0) for n, v in ((1, 10.0), (2, 11.0), (3, 12.0))]
    assert bom._caixa({"texto": item, "unidade": "unidade", "quantidade": 800.0}, linhas) is None and bom._caixa({"texto": "giz pastel oleoso", "unidade": "unidade", "quantidade": 800.0}, linhas) is not None


def test_o_valor_dez_vezes_longe_da_maioria_e_reconhecido():
    lidas = [0.5, 0.52, 0.55, 0.6, 25.0]
    assert bom.da_maioria(25.0, lidas) == 0.55 and bom.da_maioria(0.05, lidas) == 0.55
    assert bom.da_maioria(5.2, [0.52, 0.52]) == 0.52 and bom.da_maioria(5.1, [0.52, 0.52]) is None and bom.da_maioria(0.52, lidas) is None and bom.da_maioria(0.52, []) is None


def test_a_referencia_nao_usa_o_que_o_modelo_disse_nem_a_compra_de_duas_leituras():
    linhas = [compra(1, 5.6, "RACAO SECA PARA CAES ADULTOS", "KG", veredito="outro"), compra(2, 6.0, "RACAO SECA PARA CAES ADULTOS", "KG"), compra(3, 6.4, "RACAO SECA PARA CAES ADULTOS", "KG", orgao=77),
              compra(4, 7.0, "RACAO SECA PARA CAES ADULTOS", "KG"), compra(5, 116.0, SACO, "KG"), compra(6, 90.0, "RACAO PARA GATOS", "KG", nota=0.5)]
    assert bom.referencia(RACAO, linhas, frozenset((77,))) == {"outros": {"valor": 6.0, "quantas": 3}, "daqui": {"valor": 6.4, "quantas": 1}}
    assert bom.referencia(RACAO, linhas[:2]) == {}


def test_o_valor_longe_do_que_ja_se_pagou_nao_vira_preco():
    ref = {"outros": {"valor": 6.0, "quantas": 9}, "daqui": {"valor": 5.0, "quantas": 1}}
    assert bom.longe(67.39, {"outros": ref["outros"]}) == "O valor achado, R$ 67,39, é 11 vezes o que outros órgãos pagaram (R$ 6,00), e por isso não vira preço."
    assert bom.longe(60.0, {"daqui": ref["daqui"]}) == "O valor achado, R$ 60,00, é 12 vezes o que a prefeitura já pagou (R$ 5,00), e por isso não vira preço."
    assert "é 12 vezes menor que o que outros órgãos pagaram" in bom.longe(0.5, {"outros": ref["outros"]})
    assert [bom.longe(v, ref) for v in (None, 6.0, 24.0, 1.1)] == ["", "", "", ""] and bom.longe(703453.0, {}) == ""


def test_as_compras_que_nao_concordam_entre_si_nao_dao_preco():
    def de(*valores):
        return bom.a_cotar([{"usa": True, "vale": v, "motivo": "", "referencia": {}} for v in valores])
    assert de(4.09, 130.7) == "As compras achadas vão de R$ 4,09 a R$ 130,70, longe demais uma da outra, e por isso o valor do meio delas não vira preço."
    assert de(5.0) == de(5.0, 9.0) == de(4.0, 6.0, 40.0) == "" and de(1.0, 10.0, 100.0) != ""
    assert bom.a_cotar([]) == ""


def test_o_tipo_que_a_pessoa_escolheu_nao_e_barrado_pela_referencia_que_mistura_os_tipos():
    motorizadas = [{"usa": True, "vale": v, "motivo": "", "referencia": {"outros": {"valor": 510.0, "quantas": 9}}} for v in (7000.0, 7200.0, 7400.0)]
    assert bom.a_cotar(motorizadas) != "" and bom.a_cotar(motorizadas, da_pessoa=True) == ""


def test_a_medida_zero_nao_e_medida():
    assert "volume" not in busca.medidas("SABONETE 000 ML") and busca.medidas("SABONETE 500 ML")["volume"] == {500.0}
    assert busca.medidas("PINCEL CHATO REF 815 N 0")["calibre"] == {0.0}


def test_a_compra_do_aparelho_nao_da_o_preco_do_aluguel_dele():
    aluguel, venda = {"texto": "locação de workstation", "unidade": "unidade", "quantidade": 12.0}, {"texto": "workstation", "unidade": "unidade", "quantidade": 12.0}
    comprada, alugada = compra(1, 14540.0, "WORKSTATION"), compra(2, 1400.0, "LOCACAO DE WORKSTATION")
    assert [leitura.contradiz(i, c, False) for i in (aluguel, venda) for c in (comprada, alugada)] == ["é compra, e não aluguel", "", "", "é aluguel, e não compra"]


def test_o_pedido_que_diz_o_fardo_nao_pergunta_se_o_preco_e_do_rolo():
    papel = {"texto": "papel higiênico fardo contendo 64 unidades", "unidade": "UNIDADE", "quantidade": 180}
    linhas = [{"id": n, "preco": 70.0 + n, "unidade": "FARDO", "descricao": "PAPEL HIGIÊNICO", "veredito": "outra_unidade", "cabem": 16.0} for n in range(3)]
    assert bom._caixa(papel, linhas) is None
    assert bom._caixa({**papel, "texto": "papel higiênico"}, linhas) is not None
