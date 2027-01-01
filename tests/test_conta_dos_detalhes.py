"""A conta dos detalhes que separam preço (contato/conta_dos_detalhes.py), com compras inventadas."""
import datetime as dt
import json
import random

import pytest

from contato import conta_dos_detalhes as conta
from contato.detalhe_do_preco import ARQUIVO, MUDA_O_PRECO, dois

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
    assert {v: len(c) for v, c in conta.juntas(alicate, True).items()} == {milimetros(150.0): 140, milimetros(180.0): 30}              # 6 o quê? O 6 pol não está mais na lista
    assert list(conta.juntas({milimetros(2100.0): [compra(20, "", 1)], milimetros(2128.0): [compra(20, "", 2)], milimetros(2200.0): [compra(20, "", 3)]}, True)) == [milimetros(2100.0), milimetros(2200.0)]


def test_o_numero_em_milimetros_sem_a_unidade_e_a_mesma_medida():
    """160 é 16 cm no alicate de corte, 297 é 29,7 cm no papel e 1.260 é 1,26 m no móvel."""
    for mm in (160.0, 297.0, 1260.0):
        assert {v: len(c) for v, c in conta.juntas({milimetros(mm): [compra(20, "", k) for k in range(30)], ((mm,), "", ""): [compra(90, "", k) for k in range(25)]}, True).items()} == {milimetros(mm): 55}
    assert set(conta.juntas({((v,), "", ""): [compra(20, "", 1)] for v in (4.0, 8.0, 24.0)}, True)) == {((v,), "", "") for v in (4.0, 8.0, 24.0)}              # as portas do switch nunca têm unidade


@pytest.mark.parametrize("dito,serve", [
    ("a definir", False), ("variado", False), ("diversos", False), ("diverso mm", False), ("20 a/", False), ("polímeros sintéticos, solventes alifáticos e adi -", False), ("c/ cabo de", False), ("recarregável com tinta tr", False), ("resolução full hd", True),
    ("70% algodão, 08% poliamida, 10% poliester, 02% po-", False), ("comando e supervisão de uma unidade auxiliar de te", False), ("carta/ofício/a4/a5/a6/b5/fotográfico", False), ("dc: 200u/60", False),
    ("300/500 v", True), ("> ou = 750 v", True), ("sem gola", True), ("não gerenciável", True), ("2,5 frenchs", True), ("c/ 3 rolos", True), ("aço e plástico", True), ("tipo a", True), ("velocidade variável", True)])
def test_a_resposta_que_nao_diz_nada_ou_vem_cortada_nao_serve(dito, serve):
    assert (conta.diz_algo(dito) and conta.inteira(dito)) is serve


def test_a_resposta_de_um_produto_so_nao_e_detalhe():
    """O preço do "5 modos de iluminação" é o daquela lanterna, e não o do tipo de foco."""
    catalogo = [("PILHA", f"PILHA, TAMANHO: {t}, VOLTAGEM: {v} V") for t, v in (("PALITO", 1), ("PALITO", 2), ("GRANDE", 1), ("GRANDE", 2), ("GIGANTE", 9))]
    nomes = conta.do_catalogo(catalogo)
    n, itens = nomes[("pilha",)], conta.no_catalogo(catalogo, nomes)[("pilha",)]
    compras = [*(compra(2, "palito", k) for k in range(60)), *(compra(8, "grande", k) for k in range(40)), *(compra(90, "gigante", k) for k in range(40))]
    assert [r[0] for r in conta.do_item(compras)["respostas"]] == ["gigante", "grande", "palito"]
    assert [r[0] for r in conta.do_item(compras, n=n, itens=itens)["respostas"]] == ["grande", "palito"]
    assert conta.do_item([c for c in compras if c.detalhes["TAMANHO"] != "grande"], n=n, itens=itens) is None                  # sobrou uma resposta só


@pytest.mark.parametrize("um,outro,mesma", [
    ("giratória", "giratório", True), ("de sobrepor", "sobrepor", True), ("bivolt v", "110/220 v", True), ("diesel", "óleo diesel", True), ("c/ tampa", "com tampa", True), ("com tampa", "sem tampa", False),
    ("magenta", "ciano", False), ("yellow", "amarela", True), ("220/380 v", "127/220 v", False), ("gravável", "regravável", False), ("abs", "acrilonitrila-butadieno-estireno (abs)", True)])
def test_a_mesma_resposta_escrita_de_dois_jeitos(um, outro, mesma):
    assert (conta._o_que_e(um) == conta._o_que_e(outro)) is mesma


def test_a_quantidade_com_e_sem_o_nome_da_coisa_e_a_mesma():
    rodas = {((2.0,), "", ""): [compra(20, "", 1)] * 2, ((2.0,), "rodizio", ""): [compra(20, "", 2)], ((4.0,), "", ""): [compra(20, "", 3)]}
    assert {v[0][0]: len(c) for v, c in conta._por_palavra(rodas, {}, "QUANTIDADE RODAS").items()} == {2.0: 3, 4.0: 1}


def test_o_que_nao_faz_sentido_perguntar():
    catalogo = [("FORNO", "FORNO, VOLTAGEM: 110 V, COR: BRANCA, MATERIAL: AÇO"), ("PEÇA MOTOSERRA", "PEÇA MOTOSERRA, TIPO: PINO, MATERIAL: AÇO, COMPRIMENTO: 3 CM"), ("CAMISETA", "CAMISETA, COR: BRANCA"),
                ("LÂMPADA LED", "LÂMPADA LED, POTÊNCIA: 9 W, COR: BRANCA"), ("PASTA", "PASTA, MATERIAL: COURO")]
    nomes = conta.do_catalogo(catalogo)
    assert [conta._nao_se_pergunta(nomes[k]) for k in (("forno",), ("peca", "motoserra"), ("camiseta",), ("lampada", "led"), ("pasta",))] == [{"COR"}, {"MATERIAL", "COMPRIMENTO"}, set(), set(), set()]


def test_o_erro_de_unidade_sai():
    """A mesa de 740 m de altura é a de 740 mm, e ninguém sabe qual delas a compra queria."""
    mesa = {milimetros(v): [compra(20, "", k) for k in range(30)] for v in (720.0, 800.0, 740000.0, 6.0)}
    assert list(conta._sem_o_absurdo(mesa, "ALTURA")) == [milimetros(720.0), milimetros(800.0)]
    cabo = {milimetros(v): [compra(20, "", k) for k in range(30)] for v in (1000.0, 5000.0, 50000.0)}
    assert conta._sem_o_absurdo(cabo, "COMPRIMENTO") == cabo


def test_o_comprimento_quase_igual_so_conta_quando_o_maior_custa_mais():
    def de(precos):
        return conta.do_item([compra(p, "", k)._replace(detalhes={"LARGURA": milimetros(mm)}) for mm, p in precos.items() for k in range(40)])
    assert de({180.0: 10, 190.0: 13, 220.0: 15, 250.0: 9}) is None                                                     # o mouse pad
    assert de({300.0: 10, 310.0: 13, 330.0: 19}) is None                                                                # o livro ata
    assert de({180.0: 10, 190.0: 13, 220.0: 15, 250.0: 19})["rotulo"] == "LARGURA" and de({180.0: 10, 190.0: 13, 220.0: 15, 400.0: 9})


def test_a_bitola_do_cano_de_outro_preco_nao_se_junta():
    cano = {polegadas(1.0): [compra(18, "", k) for k in range(60)], milimetros(25.0): [compra(1, "", k) for k in range(90)]}
    assert len(conta.juntas(cano, True, cano=True)) == 2 and len(conta.juntas(cano, True)) == 1                           # o disco de 7 pol é o de 18 cm, com o preço que for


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


def _dos_disjuntores():
    """Bipolar e bifásico são o mesmo disjuntor, e o preço dos dois juntos é outro."""
    return [*(compra(10, "bipolar", k) for k in range(40)), *(compra(20, "bifasico", k) for k in range(60)), *(compra(60, "tripolar", k) for k in range(50)), *(compra(5, "raro", k) for k in range(8))]


def test_as_respostas_iguais_sao_juntadas_e_a_conta_e_refeita():
    antes, depois = conta.do_item(_dos_disjuntores()), conta.do_item(_dos_disjuntores(), regras={"TAMANHO": {"juntas": [["bifasico", "bipolar"]]}})
    assert [(v, q) for v, q, _ in antes["respostas"]] == [("bifasico", 60), ("bipolar", 40), ("tripolar", 50)]
    assert [(v, q) for v, q, _ in depois["respostas"]] == [("bifasico", 100), ("tripolar", 50)] and depois["tambem"] == ["bipolar"] and "sai" not in depois      # fica a que mais compras dizem
    assert antes["respostas"][0][2] > depois["respostas"][0][2] > antes["respostas"][1][2]


def test_juntar_nao_traz_resposta_que_ninguem_leu():
    """Com nove valores, a pergunta mostra oito. Juntar dois deles não abre lugar para o nono."""
    compras = [compra(4 + 6 * v, f"v{v}", k) for v in range(9) for k in range(60 - v)]
    mostradas = {r[0] for r in conta.do_item(compras)["respostas"]}
    assert mostradas == {f"v{v}" for v in range(8)}
    assert {r[0] for r in conta.do_item(compras, regras={"TAMANHO": {"juntas": [["V0", "V1"]]}})["respostas"]} == mostradas - {"v1"}


def test_a_pergunta_que_sai_fica_no_arquivo_sem_ser_perguntada():
    compras = [*(compra(2, "palito", k) for k in range(60)), *(compra(8, "aaa", k) for k in range(40))]
    inteiro = conta.do_item(compras)
    assert conta.do_item(compras, regras={"TAMANHO": {"sai": "o motivo"}}) == {**inteiro, "sai": True}
    assert conta.do_item(compras, regras={"TAMANHO": {"juntas": [["palito", "AAA"]]}}) == {**inteiro, "sai": True}              # sobrou uma resposta só
    assert conta.do_item(compras, regras={"COR": {"sai": "o motivo"}}) == inteiro


def test_a_limpeza_das_duas_leituras_esta_no_arquivo_que_vai_no_pacote():
    """Cada linha da lista vale no arquivo, e o arquivo não tem limpeza fora da lista."""
    regras = json.loads(conta.LIMPEZA.read_text(encoding="utf-8"))
    do_arquivo = {(i["nome"], d["rotulo"]): d for i in json.loads(ARQUIVO.read_text(encoding="utf-8")) for d in dois(i)}
    assert len(regras) == len({(r["nome"], r["rotulo"]) for r in regras}) > 500 and all(set(r) in ({"nome", "rotulo", "sai"}, {"nome", "rotulo", "juntas"}) for r in regras)
    assert {(r["nome"], r["rotulo"]) for r in regras if "sai" in r} == {chave for chave, d in do_arquivo.items() if d.get("sai")}
    assert {(r["nome"], r["rotulo"]) for r in regras if "juntas" in r} == {chave for chave, d in do_arquivo.items() if "tambem" in d}
    for r in (r for r in regras if "juntas" in r):
        d = do_arquivo[r["nome"], r["rotulo"]]
        mostradas = [v for v, *_ in d["respostas"]]
        assert all(len([v for v in iguais if v in mostradas]) == 1 for iguais in r["juntas"]) and set(d["tambem"]) == {v for iguais in r["juntas"] for v in iguais} - set(mostradas), r
        assert d["diferenca"] >= MUDA_O_PRECO and len(mostradas) > 1, r


def test_o_arquivo_que_vai_no_pacote_tem_so_item_detalhe_preco_e_quantidade_de_compras():
    itens = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    assert len(itens) > 500 and all(set(i) - {"sai", "tambem"} == {"nome", "rotulo", "unidade", "diferenca", "valor", "com", "sem", "compras_com", "compras_sem", "respostas", "segundo"} for i in itens)
    assert all(i["rotulo"] != "COR" for i in itens if i["nome"] == "FORNO MICROONDAS")                # a cor do micro-ondas não se pergunta
    for i in [d for i in itens for d in dois(i)]:
        assert len({r[0] for r in i["respostas"]}) == len(i["respostas"]), i["nome"]            # a mesma resposta nunca aparece duas vezes
        assert all(conta.diz_algo(r[0]) and conta.inteira(r[0]) for r in i["respostas"]), i["nome"]
        assert 2 <= len(i["respostas"]) <= conta.RESPOSTAS and i["valor"] in [r[0] for r in i["respostas"]] and min(i["compras_com"], i["compras_sem"]) >= conta.COMPRAS
        assert i["diferenca"] == pytest.approx(max(i["com"] / i["sem"], i["sem"] / i["com"]) - 1, rel=.01, abs=.01)
