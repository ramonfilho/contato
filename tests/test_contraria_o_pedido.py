"""O item que contraria o pedido e as três opções da linha (contato/contraria_o_pedido.py), sem modelo e sem banco."""
import pytest

from contato import contraria_o_pedido as regra


def item(descricao, codigo=1, tipo="material"):
    return {"tipo": tipo, "codigo": codigo, "descricao": descricao}


@pytest.mark.parametrize("texto,contraria,serve", [
    # os casos do teste de 31/12/2026 e das duas últimas provas
    ("arroz branco tipo 1 pacote de 5 kg", "ARROZ BENEFICIADO, TIPO: BRANCO , SUBGRUPO: INTEGRAL , CLASSE: LONGO FINO", "ARROZ BENEFICIADO, TIPO: AGULHINHA/BRANCO , SUBGRUPO: POLIDO , QUALIDADE: TIPO 1"),
    ("soro fisiológico 0,9% 500 ml", "CLORETO DE SÓDIO, CONCENTRAÇAO: 0,9 % , FORMA FARMACEUTICA: SPRAY NASAL", "CLORETO DE SÓDIO, CONCENTRAÇAO: 0,9 % , FORMA FARMACEUTICA: SOLUÇÃO INJETÁVEL"),
    ("ventilador de coluna turbo, 6p com 3 velocidades e 40 cm de diâmetro, 110v", "VENTILADOR, TIPO: COLUNA , TIPO HÉLICE: 03 PÁS , DIÂMETRO: 40 CM", "VENTILADOR, TIPO: COLUNA , TENSÃO ALIMENTAÇÃO: 110/220 V, DIÂMETRO: 40 CM"),
    ("escova de aço tipo copo, fio 0,5 torcido, 3 pol, rosca 14mm", "ESCOVA, MATERIAL: AÇO , DIÂMETRO: 60 MM, ROSCA: M14", "ESCOVA, MATERIAL: AÇO , DIÂMETRO: 75 MM, ROSCA: M14"),
    ("xampu todo tipo de cabelo, frasco mín 400ml", "XAMPU, CARACTERÍSTICAS ADICIONAIS: Frasco com 350 a 400 ml", "XAMPU, CARACTERÍSTICAS ADICIONAIS: Frasco com 400 a 500 ml"),
    ("copo descartável 200ml de plástico branco leitoso", "COPO DESCARTÁVEL, MATERIAL: POLIPROPILENO , CAPACIDADE: 200 ML, COR: BRANCO", "COPO DESCARTÁVEL, MATERIAL: PLÁSTICO , CAPACIDADE: 200 ML"),
    # a mesma regra noutras coisas
    ("forno 32 litros 220v", "FORNO, CAPACIDADE: 32 L, VOLTAGEM: 110 V", "FORNO, CAPACIDADE: 32 L, VOLTAGEM: 110 / 220 V"), ("furadeira bivolt", "FURADEIRA, VOLTAGEM: 127 V", "FURADEIRA, VOLTAGEM: BIVOLT"),
    ("vergalhão CA-50 de 10mm, barra de 12m", "VERGALHÃO, TIPO: CA-60 , COMPRIMENTO: 12 M, BITOLA: 10 MM", "VERGALHÃO, TIPO: CA-50 , COMPRIMENTO: 12 M, DIÂMETRO: 3/8 POL"),
    ("protetor de câmara de ar aro 25", "PROTETOR CÂMARA DE AR, TAMANHO ARO: 24", "PROTETOR CÂMARA DE AR, TAMANHO ARO: 25"),
    ("certificado digital e-CNPJ A1", "EMISSAO DE CERTIFICADO DIGITAL A3", "EMISSAO DE CERTIFICADO DIGITAL A1"), ("fralda geriátrica tam G", "FRALDA, TAMANHO: ADULTO MÉDIO", "FRALDA, TAMANHO: ADULTO GRANDE E EXTRA GRANDE"),
    ("fralda geriátrica G", "FRALDA, TAMANHO: ADULTO EXTRA GRANDE XG", "FRALDA, TAMANHO: ADULTO GRANDE"), ("água mineral sem gás", "ÁGUA MINERAL NATURAL, TIPO: COM GÁS", "ÁGUA MINERAL NATURAL, TIPO: SEM GÁS"),
    ("mesa com oito cadeiras", "MESA, CARACTERÍSTICAS ADICIONAIS: 6 CADEIRAS", "MESA, CARACTERÍSTICAS ADICIONAIS: 8 (oito) cadeiras"), ("papel higiênico folha dupla", "PAPEL HIGIÊNICO, QUANTIDADE FOLHAS: SIMPLES", "PAPEL HIGIÊNICO, QUANTIDADE FOLHAS: DUPLA"),
    ("caixa d'água de polietileno 20.000 litros", "CAIXA D'ÁGUA, MATERIAL: FIBRA VIDRO E RESINA , CAPACIDADE: 20.000 L", "CAIXA D'ÁGUA, MATERIAL: PLÁSTICO , CAPACIDADE: 20.000 L"),
    ("seringa 200ml até 300 PSI", "SERINGA, APLICAÇÃO: ATÉ 1200 PSI , CAPACIDADE: CERCA 200 ML", "SERINGA, APLICAÇÃO: ATÉ 300 PSI , CAPACIDADE: CERCA 200 ML"),
    ("camisa azul de algodão", "CAMISA, MATERIAL: ALGODÃO , COR: BRANCA", "CAMISA, MATERIAL: ALGODÃO , COR: BRANCA/AZUL")])
def test_o_que_contraria_o_pedido_tem_motivo_e_o_que_serve_nao_tem(texto, contraria, serve):
    assert regra.motivo(texto, item(contraria)) and not regra.motivo(texto, item(serve))


@pytest.mark.parametrize("texto,descricao", [
    ("placa em pvc 200x200mm", "PLACA IDENTIFICAÇÃO, MATERIAL: PVC , COMPRIMENTO: 20 CM, ALTURA: 20 CM, ESPESSURA: 2 MM"),      # a espessura que ninguém pediu
    ("placa em pvc 200x200mm", "PLACA IDENTIFICAÇÃO, ESPESSURA: 2 MM"), ("alça de ferro pra carregar galão de plástico", "ALÇA, MATERIAL: AÇO GALVANIZADO"),
    ("repelente concentração até 25%", "REPELENTE, CONCENTRAÇÃO: ATÉ 25%"), ("gasolina octanagem mínima 87", "GASOLINA, ÍNDICE DE OCTANAGEM: IAD 87 MIN"),
    ("caixa d'água altura máxima 2,85 m", "CAIXA D'ÁGUA, DIÂMETRO: 3 M"), ("ar condicionado 18000 btus", "APARELHO AR CONDICIONADO, CAPACIDADE: 18.000 BTU/H, TENSÃO: 220 V"),
    ("gerador mínimo 180 kVA", "GERADOR, POTÊNCIA: 200 KVA"), ("café gourmet pacote de 500g", "CAFÉ, TIPO: GOURMET , EMPACOTAMENTO: VÁCUO"), ("", "CANETA")])
def test_o_item_que_so_cala_ou_diz_a_mesma_coisa_de_outro_jeito_nao_contraria(texto, descricao):
    assert regra.motivo(texto, item(descricao)) == ""


def test_servico_ou_material_sai_do_texto_so_quando_ele_e_claro():
    buffet, movel, arroz, venda = item("BUFFET", tipo="servico"), item("BUFFET, MATERIAL: MDF"), item("ARROZ, TIPO: 1"), item("FORNECIMENTO DE REFEICOES", tipo="servico")
    assert regra.pede("preciso de manutenção de elevador", [movel]) == "servico" and regra.pede("arroz branco", [arroz, venda]) == "material"
    assert regra.pede("buffet de frios", [buffet, movel]) == regra.pede("gerador com instalação, diária", [item("GERADOR")]) == regra.pede("passagem de ônibus", [venda]) == ""
    assert [i["tipo"] for i in regra.as_tres("conserto de pneu", [item("PNEU", 1), item("REPARO DE PNEU", 2, "servico")])] == ["servico", "material"]


def ordem(texto, descricoes, do_modelo=0, tipo=""):
    return [i["codigo"] for i in regra.as_tres(texto, [item(d, n) for n, d in enumerate(descricoes)], tipo, do_modelo)]


def test_as_tres_nao_repetem_o_produto_e_rodar_de_novo_nao_muda_nada():
    itens = [item(d, n) for n, d in enumerate(["ARROZ, SUBGRUPO: INTEGRAL", "ARROZ, SUBGRUPO: POLIDO , QUALIDADE: TIPO 1", "ARROZ, QUALIDADE: TIPO 1 , SUBGRUPO: POLIDO", "ARROZ, SUBGRUPO: POLIDO", "ARROZ BENEFICIADO"])]
    saida = regra.as_tres("arroz branco", itens)
    assert [i["codigo"] for i in saida] == [1, 3, 0, 2, 4] and regra.as_tres("arroz branco", saida) == saida and len(itens) == 5


LENCOL = "LENÇOL DESCARTÁVEL USO HOSPITALAR, DIMENSOES: CERCA DE 100 X 200 CM , CARACTERÍSTICAS: C/ ELÁSTICO, GRAMATURA: "
INFANTIL, DE_VIDRO = "COPO, MATERIAL: POLIPROPILENO , CAPACIDADE: 200 ML, CARACTERÍSTICAS ADICIONAIS: ALÇAS LATERAIS , TIPO: INFANTIL", "COPO, MATERIAL: VIDRO , CAPACIDADE: 170 ML"


@pytest.mark.parametrize("texto,do_modelo,de_fora", [
    # os cinco casos que reprovaram em 31/12/2026: a regra tirava o que o modelo escolheu e trazia outra coisa da lista
    ("lençol descartável com elástico para maca 2,00 x 0,90 m", [LENCOL + "50", LENCOL + "20", LENCOL + "40"], ["MACA CLÍNICA, MATERIAL: AÇO , LARGURA: 0,90 M", "LENÇOL CAMA, MEDIDAS: 1,90 X 0,90 M", "LENÇOL DESCARTÁVEL USO HOSPITALAR"]),
    ("copo infantil de transição 170 ml com alças", [INFANTIL, INFANTIL + " , COR: AZUL", INFANTIL + " , COR: ROSA"], [DE_VIDRO, "COPO"]),
    ("carrinho contentor de lixo 600 litros", ["COLETOR LIXO, CAPACIDADE: 1.000 L", "CONTENTOR, CAPACIDADE: 1.000 L", "CARRO COLETOR LIXO, CAPACIDADE: 120 L"], ["CARRO INDUSTRIAL, MATERIAL: AÇO", "COLETOR LIXO, MATERIAL: AÇO"]),
    ("arroz branco tipo 1 pacote de 5 kg", ["ARROZ BENEFICIADO, SUBGRUPO: POLIDO", "ARROZ BENEFICIADO, SUBGRUPO: POLIDO , TIPO: ORGÂNICO", "ARROZ BENEFICIADO, SUBGRUPO: INTEGRAL"], ["JOGO DE TABULEIRO, TIPO: BRANCO", "ARROZ BENEFICIADO"]),
    ("flanela laranja 38x58 cm", ["FLANELA, COMPRIMENTO: 60 CM, LARGURA: 40 CM, COR: LARANJA", "FLANELA, COMPRIMENTO: 60 CM, LARGURA: 60 CM, COR: LARANJA", "FLANELA, COMPRIMENTO: 40 CM, LARGURA: 30 CM, COR: LARANJA"], ["FRUTA, TIPO: LARANJA PERA"])])
def test_o_que_o_modelo_escolheu_fica_e_nada_de_outro_tipo_entra(texto, do_modelo, de_fora):
    assert ordem(texto, [*do_modelo, *de_fora], 3) == list(range(len(do_modelo) + len(de_fora)))


def test_quando_as_tres_do_modelo_contrariam_so_entra_um_do_mesmo_nome_e_a_primeira_dele_fica():
    integrais = [f"ARROZ BENEFICIADO, TIPO: BRANCO , SUBGRUPO: INTEGRAL , CLASSE: {c}" for c in ("LONGO", "CURTO", "MÉDIO")]
    assert ordem("arroz branco", [*integrais, "ARROZ", "JOGO DE TABULEIRO", "ARROZ BENEFICIADO, SUBGRUPO: POLIDO"], 3)[:3] == [5, 0, 1]
    assert ordem("arroz branco", [*integrais, "ARROZ", "ARROZ BENEFICIADO"], 3)[:3] == [0, 1, 2]      # o de fora que não mostra o branco não entra


def test_a_medida_so_tira_a_frente_quando_um_do_mesmo_nome_diz_a_pedida():
    copos = ["COPO, CAPACIDADE: 300 ML", "COPO", "COPO, CAPACIDADE: 200 ML"]
    assert ordem("copo de 200 ml", copos, 3) == [2, 0, 1]      # o que não diz medida nenhuma não passa na frente do de 300
    assert ordem("copo de 200 ml", copos[:2], 2) == [0, 1] and ordem("copo de 200 ml", [INFANTIL.replace("200", "300"), DE_VIDRO.replace("170", "200")]) == [1, 0]
    assert ordem("copo infantil de 200 ml", [INFANTIL.replace("200", "300"), DE_VIDRO.replace("170", "200")]) == [0, 1]


def test_o_que_contraria_continua_na_lista():
    gasolinas = ["GASOLINA, CLASSIFICAÇÃO: ADITIVADA", "GASOLINA, CLASSIFICAÇÃO: COMUM", "GASOLINA, CLASSIFICAÇÃO: ADITIVADA , USO: AVIAÇÃO"]
    assert ordem("gasolina comum", gasolinas, 3) == [1, 0, 2] and ordem("gasolina comum", gasolinas[:1]) == [0] and regra.as_tres("gasolina", []) == []


IMPRESSORAS = [("SERVICOS DE MANUTENCAO DE IMPRESSORAS, COPIADORAS", "servico"), ("CONJUNTO MANUTENÇÃO IMPRESSORA, TIPO IMPRESSORA: LEXMARK", "material"), ("CONJUNTO MANUTENÇÃO IMPRESSORA, TIPO IMPRESSORA: XEROX", "material")]
EXTINTORES = [("MANUTENCAO EXTINTORES / MANGUEIRAS", "servico"), ("CARGA EXTINTOR INCÊNDIO, TIPO CARGA: ÁGUA", "material"), ("CARGA EXTINTOR INCÊNDIO, TIPO CARGA: PÓ", "material")]
FORNOS = [("FORNO MICROONDAS, VOLTAGEM: 110 V", "material"), ("MANUTENCAO EM APARELHO DE MICRO - ONDAS", "servico"), ("FORNO MICROONDAS, VOLTAGEM: 220 V", "material")]
JAQUETAS = [("JAQUETA MASCULINA, MATERIAL: HELANCA", "material"), ("CONFECCAO - BORDADO - AVIAMENTO DE ROUPA", "servico"), ("CLASSIFICACAO DE PRODUTO ( MATERIAL )", "servico")]


@pytest.mark.parametrize("texto,itens,opcoes", [
    ("manutenção de impressoras", IMPRESSORAS, [0]), ("recarga de extintores", EXTINTORES, [0]), ("preciso de recarga de extintores", EXTINTORES, [0]),
    ("forno micro-ondas 32 litros", FORNOS, [0, 2]),                                                # o contrário: o conserto não é opção de quem compra o forno
    ("jaqueta de helanca", JAQUETAS, [0, 1]),                                                       # a confecção entrega a jaqueta, e a classificação não
    ("manutenção de impressoras", [*IMPRESSORAS[1:], IMPRESSORAS[1]], [0, 1, 2]),                   # sem nenhum serviço, as parecidas continuam
    ("recarga de gás de cozinha", [("GÁS LIQUEFEITO, TIPO: GLP", "material"), ("FORNECIMENTO DE GAS CANALIZADO", "servico")], [0, 1]),      # o mais provável discorda do pedido
    ("buffet de frios", [("BUFFET", "servico"), ("BUFFET, MATERIAL: MDF", "material")], [0, 1])])   # o pedido serve aos dois
def test_material_nao_e_opcao_de_quem_pede_um_servico_nem_o_contrario(texto, itens, opcoes):
    """31/12/2026: "manutenção de impressoras" mostrava o serviço certo e dois kits de peças."""
    lista = [item(d, n, tipo) for n, (d, tipo) in enumerate(itens)]
    for do_modelo in (len(lista), 0):
        saida = regra.as_tres(texto, lista, "", do_modelo)
        assert [i["codigo"] for i in regra.a_vista(texto, saida, lista[0])] == opcoes and sorted(i["codigo"] for i in saida) == list(range(len(lista)))      # nenhum some da lista


LANCHE, FANTASIA = ("FORNECIMENTO DE REFEICOES / LANCHES / SALGADOS / DOCES", "servico"), ("FANTASIA, MATERIAL: TECIDO", "material")
CAFES = [("CAFÉ, APRESENTAÇÃO: TORRADO MOÍDO", "material"), ("CAFÉ, APRESENTAÇÃO: SOLÚVEL", "material"), ("CAFÉ, APRESENTAÇÃO: GRÃO", "material")]


@pytest.mark.parametrize("texto,itens,do_modelo,opcoes", [
    ("café preto de boa qualidade adoçado", [LANCHE, *CAFES], 3, [1, 2, 0]),                        # o texto começa pelo nome de um material, e quem entrega o café pronto é um serviço
    ("confecção de fantasias para o carnaval", [FANTASIA, ("LOCACAO DE ROUPA", "servico")], 2, [1, 0])])      # o texto começa por uma ação, e o que se compra é a fantasia pronta
def test_a_primeira_do_modelo_nunca_sai_das_opcoes_nem_quando_e_do_outro_tipo(texto, itens, do_modelo, opcoes):
    """31/12/2026: as_tres trocava a ordem, e o tipo era lido de quem tinha ficado na frente. O fornecimento de lanches sumia, e a tela mostrava três cafés em pó."""
    lista = [item(d, n, tipo) for n, (d, tipo) in enumerate(itens)]
    vistas = [i["codigo"] for i in regra.a_vista(texto, regra.as_tres(texto, lista, "", do_modelo), lista[0])]
    assert vistas == opcoes


def test_no_lugar_do_outro_tipo_so_entra_um_do_mesmo_nome():
    lista = [item(d, n, tipo) for n, (d, tipo) in enumerate([*FORNOS[:2], ("BATEDEIRA", "material"), ("FORNO MICROONDAS, VOLTAGEM: 220 V", "material"), ("FORNO MICROONDAS, VOLTAGEM: BIVOLT", "material")])]
    assert [i["codigo"] for i in regra.a_vista("forno micro-ondas", regra.as_tres("forno micro-ondas", lista, "", 2), lista[0])] == [0, 3, 4]


TIJOLO = "TIJOLO, MATERIAL: CERÂMICA , COMPRIMENTO: {} CM, ESPESSURA: 8 CM"


@pytest.mark.parametrize("texto,certos,errados", [
    ("tijolo cerâmico 8 furos", [TIJOLO.format(18) + ", QUANTIDADE FUROS: 8 UN", TIJOLO.format(20) + ", QUANTIDADE FUROS: 8 UN"], [TIJOLO.format(9) + ", QUANTIDADE FUROS: 6 UN", TIJOLO.format(11)]),
    ("tesoura sem ponta", ["TESOURA, COMPRIMENTO: 11 CM, CARACTERÍSTICAS ADICIONAIS: SEM PONTA", "TESOURA, COMPRIMENTO: 13 CM, CARACTERÍSTICAS ADICIONAIS: SEM PONTA"],
     ["TESOURA, COMPRIMENTO: 20 CM, CARACTERÍSTICAS ADICIONAIS: COM PONTA", "TESOURA, COMPRIMENTO: 21 CM, CARACTERÍSTICAS ADICIONAIS: PONTA RETA", "TESOURA, COMPRIMENTO: 22 CM"]),
    ("toalha interfolhada branca", ["TOALHA, COR: BRANCO , TIPO: INTERFOLHADO", "TOALHA, COR: BRANCA , TIPO: INTERFOLHADA"], ["TOALHA, COR: BRANCA"]),
    ("forno 32 litros 220v", ["FORNO, CAPACIDADE: 32 L, VOLTAGEM: 220 V", "FORNO, CAPACIDADE: 32 L, VOLTAGEM: BIVOLT"], ["FORNO, CAPACIDADE: 32 L", "FORNO, CAPACIDADE: 20 L, VOLTAGEM: 220 V", "FORNO, VOLTAGEM: 220 V"])])
def test_so_dizem_o_mesmo_que_o_pedido_os_que_dizem_tudo_o_que_a_pessoa_escreveu(texto, certos, errados):
    assert regra.os_que_dizem_o_mesmo(texto, [item(d) for d in [*errados, *certos]]) == [item(d) for d in certos]
    assert regra.os_que_dizem_o_mesmo(texto, []) == []


@pytest.mark.parametrize("texto", ["1/0 pol", "10/0 cm x 5", "a" * 500, "9" * 500, "5 x " * 120, "x/ s/ c/ 1.2.3,4 ml", "(" * 300])
def test_texto_estranho_nao_derruba_nem_demora(texto):
    import time
    comeco = time.perf_counter()
    regra.as_tres(texto, [item(texto, 1), item("CANETA, COMPRIMENTO: 1/0 CM", 2)])
    assert time.perf_counter() - comeco < 0.5
