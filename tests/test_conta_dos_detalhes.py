"""A conta dos detalhes que separam preço (contato/conta_dos_detalhes.py), com compras inventadas."""
import datetime as dt
import json
import random

import pytest

from contato import conta_dos_detalhes as conta
from contato.detalhe_do_preco import ARQUIVO, dois

CATALOGO = [("PILHA", "PILHA, TAMANHO: PALITO , MODELO: AAA, VOLTAGEM: 1,5 V"), ("PILHA", "PILHA, TAMANHO: GRANDE , MODELO: D, VOLTAGEM: 1,5 V"),
            ("SACO PLÁSTICO LIXO", "SACO PLÁSTICO LIXO, CAPACIDADE: 100 L, COR: PRETA, LARGURA: 75 CM, ALTURA: 105 CM"),
            ("SACO PLÁSTICO LIXO", "SACO PLÁSTICO LIXO, CAPACIDADE: 30 L, COR: AZUL, LARGURA: 59 CM, ALTURA: 62 CM"),
            ("PAPEL SULFITE", "PAPEL SULFITE, FORMATO: A4, GRAMATURA: 75 G/M2, COR: BRANCA"), ("PAPEL SULFITE", "PAPEL SULFITE, FORMATO: A3, GRAMATURA: 90 G/M2"),
            ("PNEU", "PNEU, LARGURA: 185 MM, TIPO: RADIAL"), ("BOLA DE TÊNIS", "BOLA DE TÊNIS, TIPO: OFICIAL"), ("BOLA DE TÊNIS DE MESA", "BOLA DE TÊNIS DE MESA, PESO: 2,74 G"),
            ("CAMISA", "CAMISA, MATERIAL: 100% ALGODÃO, COR: BRANCA"), ("CAMISA", "CAMISA, MATERIAL: 100% POLIÉSTER, COR: BRANCO"), ("CAMISA", "CAMISA, MATERIAL: NÃO APLICÁVEL, COR: DIVERSAS"),
            ("ESPÁTULA", "ESPÁTULA, MATERIAL: AÇO INOXIDÁVEL, MATERIAL CABO: MADEIRA"), ("ESPÁTULA", "ESPÁTULA, MATERIAL: PVC - CLORETO DE POLIVINILA, MATERIAL CABO: PLÁSTICO"),
            ("LIVRO ATA", "LIVRO ATA, QUANTIDADE FOLHAS: 100 FL"), ("LIVRO ATA", "LIVRO ATA, QUANTIDADE FOLHAS: 50 UN"), ("CÂMARA AR", "CÂMARA AR, TAMANHO ARO: 18"), ("CÂMARA AR", "CÂMARA AR, TAMANHO ARO: 16")]
NOMES = conta.do_catalogo(CATALOGO)


def ditos(texto):
    return conta.detalhes(texto, NOMES[conta.de_quem_e(texto, NOMES)])


@pytest.mark.parametrize("texto,nome", [("BOLA DE TÊNIS DE MESA, PESO 2,74 G", "BOLA DE TÊNIS DE MESA"), ("Bolas de tenis oficial", "BOLA DE TÊNIS"), ("sacos plásticos para lixo 100 litros", "SACO PLÁSTICO LIXO")])
def test_a_compra_e_do_item_pelo_qual_o_texto_dela_comeca(texto, nome):
    assert NOMES[conta.de_quem_e(texto, NOMES)].nome == nome


def test_o_item_citado_no_meio_do_texto_nao_conta():
    assert conta.de_quem_e("CARREGADOR DE PILHA PALITO", NOMES) is None


@pytest.mark.parametrize("texto", [
    "SACO PLÁSTICO LIXO, CAPACIDADE 100 L, COR PRETA,LARGURA 75 CM", "Saco Plástico Lixo capacidade: 100, largura: 75, cor: preta", "SACO PLÁSTICO LIXO, COR: PRETA , CAPACIDADE: 100 LITROS, LARGURA: 750 MM"])
def test_o_mesmo_detalhe_escrito_de_outro_jeito_e_o_mesmo(texto):
    assert ditos(texto) == {"CAPACIDADE": ((100000.0,), "ml", ""), "LARGURA": ((750.0,), "mm", ""), "COR": "preta"}


def test_o_texto_livre_so_diz_a_medida_que_nao_pode_ser_de_outro_rotulo():
    assert ditos("SACO PLASTICO LIXO 100 LITROS") == {"CAPACIDADE": ((100000.0,), "ml", "")}
    assert ditos("SACO PLASTICO LIXO 75 CM") == {}                                        # largura ou altura?
    assert ditos("SACO PLASTICO LIXO 30 L OU 100 L") == {}
    assert ditos("PAPEL SULFITE A4 BRANCO") == {"FORMATO": "a4", "COR": "branca"}
    assert ditos("CAMARA AR, TAMANHO ARO: 18") == ditos("CAMARA AR ARO 18") == {"TAMANHO ARO": ((18.0,), "", "")}


def test_a_cor_e_o_material_escritos_de_outro_jeito_sao_os_mesmos():
    assert ditos("CAMISA, MATERIAL: 100% ALGODÃO, COR: BRANCO") == ditos("camisa branca 100% algodão") == {"MATERIAL": "100algodao", "COR": "branca"}
    assert ditos("CAMISA, MATERIAL: 100% POLIÉSTER")["MATERIAL"] != ditos("CAMISA, MATERIAL: 100% ALGODÃO")["MATERIAL"]                # os dois são 100%
    assert ditos("ESPATULA, MATERIAL: INOX")["MATERIAL"] == ditos("ESPÁTULA, MATERIAL: AÇO INOX")["MATERIAL"] == "acoinoxidavel" and ditos("ESPATULA, MATERIAL: PVC") == {"MATERIAL": "pvc"}
    assert conta.por_extenso("pvc", NOMES[("espatula",)].valores["MATERIAL"]) == "PVC"


def test_a_cor_e_o_material_que_nao_se_sabe_de_quem_sao_nao_contam():
    assert ditos("CAMISA, MATERIAL: NÃO APLICÁVEL, COR: DIVERSAS") == {}
    assert ditos("ESPATULA DE PLASTICO") == {}                                              # a espátula ou o cabo?
    assert ditos("SACO PLASTICO LIXO PRETO") == {"COR": "preta"}                            # o plástico é do nome


def test_a_folha_contada_de_tres_jeitos_e_a_mesma():
    assert ditos("LIVRO ATA, QUANTIDADE FOLHAS: 100") == ditos("LIVRO ATA, QUANTIDADE FOLHAS: 100 UN") == ditos("LIVRO ATA, QUANTIDADE FOLHAS: 100 FL") == {"QUANTIDADE FOLHAS": ((100.0,), "", "")}


def test_aplicacao_e_codigo_de_pneu_nao_sao_detalhe():
    assert [conta.grupo(r) for r in ("COR", "MATERIAL CABO", "APLICAÇÃO", "NÚMERO DE REFERÊNCIA QUÍMICA", "CAPACIDADE", "TAMANHO", "TIPO GOLA", "NÚMERO")] == ["cor", "material", "", "", "medida", "tamanho", "tipo", "numero"]
    assert conta.medida("185/65 R14") is conta.medida("185 R14") is conta.medida("23/8") is None
    assert conta.medida("3/4 POL") == ((.75,), "pol", "") and conta.medida("2,74 a seguir", "g") == ((2740.0,), "mg", "")


@pytest.mark.parametrize("unidade,texto,venda", [
    ("UNIDADE", "PILHA AAA", "unidade"), ("UNIDADE 0,00", "PILHA AAA", "unidade"), ("Pacote 100,00 UN", "SACO", "100 un"), ("Embalagem 100 UN", "SACO", "100 un"), ("Quilograma", "ARROZ", "quilo"),
    ("PACOTE", "SACO PLASTICO LIXO", None), ("Embalagem UN", "PILHA", None),                # não diz quantas traz
    ("UNIDADE", "PILHA AAA CARTELA COM 4 UNIDADES", None), ("UN", "SACO PLASTICO LIXO 30L PCT 10", None)])      # a "unidade" é um punhado
def test_a_unidade_de_venda(unidade, texto, venda):
    assert conta.unidade_de_venda(unidade, texto) == venda


def compra(preco, detalhe, k, *, unidade="unidade", quantidade=None, dia=None, tribunal=False):
    return conta.Compra(k % 30, dia or dt.date(2024, 1, 1) + dt.timedelta(days=k * 7 % 700), quantidade or 10 + k * 13 % 90, preco * (1 + k % 7 / 50), unidade, tribunal, {"TAMANHO": detalhe} if detalhe else {})


def test_o_detalhe_com_os_dois_precos_do_meio_e_quantas_compras():
    compras = [*(compra(2, "palito", k) for k in range(60)), *(compra(8, "grande", k) for k in range(40)), *(compra(50, "", k) for k in range(40))]
    achado = conta.do_item(compras)
    assert (achado["rotulo"], achado["compras_com"] + achado["compras_sem"], [r[:2] for r in achado["respostas"]]) == ("TAMANHO", 100, [("grande", 40), ("palito", 60)])
    assert achado["diferenca"] == pytest.approx(3, abs=.1) and {achado["com"], achado["sem"]} == {2.12, 8.48}      # a compra que não diz o tamanho fica fora dos dois lados


def test_o_segundo_detalhe_vem_junto_e_o_que_nao_se_pergunta_sai():
    compras = [c._replace(detalhes={**c.detalhes, "COR": "azul" if k % 3 else "preta"}, preco=c.preco * (1 if k % 3 else 1.6)) for k, c in
               enumerate([*(compra(2, "palito", k) for k in range(90)), *(compra(8, "grande", k) for k in range(90))])]
    achado = conta.do_item(compras)
    assert (achado["rotulo"], achado["segundo"]["rotulo"]) == ("TAMANHO", "COR") and achado["segundo"]["diferenca"] >= .15
    assert conta.do_item(compras, frozenset(["TAMANHO"]))["rotulo"] == "COR" and conta.do_item(compras, frozenset(["COR"]))["segundo"] is None


def polegadas(n):
    return (n,), "pol", ""


def milimetros(n):
    return (n,), "mm", ""


def test_a_mesma_medida_em_duas_unidades_e_uma_resposta_so():
    """6 pol são 15,24 cm. Fica a que mais compras dizem."""
    alicate = {polegadas(6.0): [compra(20, "", k) for k in range(60)], milimetros(150.0): [compra(20, "", k) for k in range(40)], milimetros(180.0): [compra(30, "", k) for k in range(30)],
               ((6.0,), "", ""): [compra(20, "", k) for k in range(25)]}
    assert {v: len(c) for v, c in conta.juntas(alicate, True).items()} == {polegadas(6.0): 125, milimetros(180.0): 30}
    alicate[milimetros(150.0)] *= 2
    assert {v: len(c) for v, c in conta.juntas(alicate, True).items()} == {milimetros(150.0): 140, milimetros(180.0): 30, ((6.0,), "", ""): 25}
    assert len(conta.juntas({milimetros(150.0): [compra(20, "", 1)], milimetros(152.0): [compra(20, "", 2)]}, True)) == 2                # na mesma unidade, são duas medidas


def test_a_bitola_do_cano_de_outro_preco_nao_se_junta():
    cano = {polegadas(1.0): [compra(18, "", k) for k in range(60)], milimetros(25.0): [compra(1, "", k) for k in range(90)]}
    assert len(conta.juntas(cano, True)) == 2


def test_a_caixa_nao_se_compara_com_a_unidade():
    assert conta.do_item([*(compra(2, "palito", k) for k in range(60)), *(compra(200, "grande", k, unidade="100 un") for k in range(40))]) is None


def test_a_quantidade_e_o_ano_nao_passam_por_detalhe():
    """O palito só é mais barato porque foi comprado aos milhares, ou anos antes. Na mesma quantidade e no mesmo ano, os dois custam o mesmo."""
    de_muito = [*(compra(2 if k % 10 else 8, "palito", k, quantidade=5000 if k % 10 else 10) for k in range(100)), *(compra(8 if k % 10 else 2, "grande", k, quantidade=10 if k % 10 else 5000) for k in range(100))]
    antigas = [*(compra(2 if k % 10 else 8, "palito", k, dia=dt.date(2020 if k % 10 else 2026, 1, 1)) for k in range(100)),
               *(compra(8 if k % 10 else 2, "grande", k, dia=dt.date(2026 if k % 10 else 2020, 1, 1)) for k in range(100))]
    assert conta.do_item(de_muito) is conta.do_item(antigas) is None


def test_a_compra_repetida_conta_uma_vez():
    uma, outro_orgao = compra(2, "palito", 1), compra(2, "palito", 1)._replace(orgao=99, quantidade=7)
    assert conta.sem_repetidas([("PILHA AAA", uma), ("Pilha  AAA", uma), ("PILHA AAA", uma._replace(orgao=50)), ("PILHA AAA", outro_orgao)]) == [uma, outro_orgao]


def test_um_orgao_sozinho_e_poucas_compras_nao_bastam():
    de_um_so = [compra(8, "grande", k)._replace(orgao=1) for k in range(40)]
    assert conta.do_item([*(compra(2, "palito", k) for k in range(60)), *de_um_so]) is None
    assert conta.do_item([*(compra(2, "palito", k) for k in range(60)), *(compra(8, "grande", k) for k in range(19))]) is None


def test_o_acaso_nao_vira_detalhe():
    sorteio = random.Random(7)
    achados = [conta.do_item([compra(sorteio.lognormvariate(1, 1), sorteio.choice(["palito", "grande", "media", "pequena"]), k) for k in range(300)]) for _ in range(60)]
    assert sum(a is not None for a in achados) == 0


def test_a_lista_com_centenas_de_tipos_nao_vira_pergunta():
    assert conta.do_item([compra(2 + t, f"fruta{t:02d}", k) for t in range(30) for k in range(25)]) is None


@pytest.mark.parametrize("valor,dito", [(((100000.0,), "ml", ""), "100 L"), (((200.0, 300.0), "mm", "x"), "20 x 30 cm"), (((680.0, 700.0), "mm", "a"), "68 a 70 cm"), (((1.5,), "pol", ""), "1 1/2 pol"),
                                        (((75.0,), "g/m2", ""), "75 g/m²"), (((12000.0,), "btu", ""), "12.000 BTU"), ("aaa", "AAA"), ("gg", "GG"), ("a4", "A4")])
def test_o_valor_sai_como_a_pessoa_escreve(valor, dito):
    assert conta.por_extenso(valor) == dito


def test_o_arquivo_que_vai_no_pacote_tem_so_item_detalhe_preco_e_quantidade_de_compras():
    itens = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    assert len(itens) > 1000 and all(set(i) == {"nome", "rotulo", "unidade", "diferenca", "valor", "com", "sem", "compras_com", "compras_sem", "respostas", "segundo"} for i in itens)
    assert all(i["rotulo"] != "COR" for i in itens if i["nome"] == "FORNO MICROONDAS")                # a cor do micro-ondas não se pergunta
    for i in [d for i in itens for d in dois(i)]:
        assert len({r[0] for r in i["respostas"]}) == len(i["respostas"]), i["nome"]            # a mesma resposta nunca aparece duas vezes
        assert 2 <= len(i["respostas"]) <= conta.RESPOSTAS and i["valor"] in [r[0] for r in i["respostas"]] and min(i["compras_com"], i["compras_sem"]) >= conta.COMPRAS
        assert i["diferenca"] == pytest.approx(max(i["com"] / i["sem"], i["sem"] / i["com"]) - 1, rel=.01, abs=.01)
