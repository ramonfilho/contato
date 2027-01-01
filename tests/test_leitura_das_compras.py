"""O programa que lê cada compra antes da IA (contato/leitura_das_compras.py), sem banco e sem modelo. Os textos são de compras publicadas."""
from __future__ import annotations

import pytest

from contato import busca_de_precos as busca
from contato import juiz_dos_precos, pesquisa_de_precos
from contato import leitura_das_compras as leitura
from contato import trava_das_unidades as trava

ACUCAR = {"texto": "ACUCAR TIPO CRISTAL BRANCO DE ORIGEM VEGETAL CONSTITUIDO FUNDAMENTALMENTE DE SACAROSE DE CANA DE ACUCAR", "unidade": "PACOTE", "quantidade": 350}
GELADEIRA = {"texto": "REFRIGERADOR DE 1 PORTA DE 250 A 300 LITROS", "unidade": "PEÇA", "quantidade": 10}
DETERGENTE = {"texto": "detergente neutro 500 ml", "unidade": "unidade", "quantidade": 500}
AGULHA = {"texto": "AGULHA 40 X 1 2MM", "unidade": "UNIDADE", "quantidade": 16950}
VAN = {"texto": "locação de veículo tipo van com motorista", "unidade": "unidade", "quantidade": 3}
PAPEL = {"texto": "PAPEL HIGIÃªNICO, ROLO MEDINDO 10 CM X 30 METROS, FARDO CONTENDO 64 UNIDADES, FOLHA DUPLA", "unidade": "UNIDADE", "quantidade": 180}
IMPRESSORA = {"texto": "impressora laser monocromática", "unidade": "unidade", "quantidade": 10}
NOMES = {id(GELADEIRA): ["geladeira 1 porta"], id(AGULHA): ["agulha hipodérmica 40 x 1,2 mm"], id(DETERGENTE): ["detergente líquido neutro"]}


def ler(item, descricao, unidade="UNIDADE", quantidade=10):
    return leitura.ler(item, {"id": 1, "descricao": descricao, "unidade": unidade, "quantidade": quantidade}, NOMES.get(id(item), ()))


@pytest.mark.parametrize(("item", "descricao", "unidade", "cabem"), [
    (ACUCAR, "AÇÚCAR CRISTAL - AÇÚCAR CRISTAL 5KG AÇÚCAR: TIPO CRISTAL, DE ORIGEM VEGETAL, BRANCO", "UNIDADE", None),        # a que a IA recusava por não dizer o peso
    (DETERGENTE, "DETERGENTE LIQUIDO 500 ML NEUTRO", "UN", None),
    (AGULHA, "AGULHA HIPODERMICA DESC, TAMANHO 40 X 12 CAIXA COM 100 UNID, ESTERIL COM REGISTRO NA ANVISA", "CAIXA", 100),
    (AGULHA, "AGULHA 1,20 X 40 MM -", "UNIDADE", None),
    (IMPRESSORA, "IMPRESSORA A LASER - IMPRESSORA LASER COM PADRÃO DE COR MONOCROMÁTICO RESOLUÇÃO 1200 X 1200 DPI", "UNIDADE", None)])
def test_a_compra_que_diz_tudo_entra_sem_a_ia(item, descricao, unidade, cabem):
    r = ler(item, descricao, unidade)
    assert (r["decide"], r["cabem"], r["falta"]) == ("entra", cabem, "")


@pytest.mark.parametrize(("item", "descricao", "unidade", "motivo"), [
    (GELADEIRA, "REFRIGERADOR 400 LITROS 1 PORTA", "UN", 'a compra diz "400 LITROS", e o pedido é de 250 a 300 litros'),
    (GELADEIRA, "GELADEIRA FROSTFREE COM DUAS PORTAS 300 LITROS", "UN", 'pede 1 porta, e esta é de 2 portas'),
    (GELADEIRA, "Refrigerador Doméstico capacidade: 480, cor: branca", "UN", 'a compra diz "capacidade: 480", e o pedido é de 250 a 300 litros'),
    (GELADEIRA, "REFRIGERANTE LATA 250 ML", "UN", 'a compra é de outra coisa: "REFRIGERANTE LATA 250 ML"'),
    (DETERGENTE, "DETERGENTE NEUTRO GALAO DE 5 LITROS", "UN", 'a compra diz "5 LITROS", e o pedido é de 500 mililitros'),
    (AGULHA, "AGULHA ACUPUNTURA, TAMANHO: 0,25 X 40 MM", "UN", 'pede 40 x 1 2mm, e esta é de 0,25 X 40 MM'),
    (AGULHA, "AGULHA HIPODERMICA 25 X 0,7 MM", "UN", 'pede 40 x 1 2mm, e esta é de 25 X 0,7 MM'),
    (VAN, "Locação de Veículos - Leves / Pesados - Sem Motorista VEÍCULO TIPO VAN", "DIA", 'a compra diz "Sem Motorista"'),
    (IMPRESSORA, "IMPRESSORA LASER COLORIDA", "UN", 'a compra diz "COLORIDA", e o pedido diz "monocromatica"'),
    (IMPRESSORA, "LOCACAO DE IMPRESSORA LASER MONOCROMATICA", "UN", "é aluguel, e não compra"),
    (IMPRESSORA, "MANUTENÇÃO PREVENTIVA DE IMPRESSORA LASER", "UN", 'a compra é do serviço: "MANUTENÇÃO PREVENTIVA DE IMPRESSORA LASER"'),
    (PAPEL, "PAPEL HIGIENICO FOLHA DUPLA 10CM X 300 METROS FARDO COM 64 ROLOS", "FARDO", 'pede 10 cm x 30 metros, e esta é de 10CM X 300 METROS'),
    (PAPEL, "Papel Higiênico comprimento: 300, largura: 10, quantidade folhas: dupla", "Fardo 64 RO", 'pede 10 cm x 30 metros, e esta é de comprimento 300, largura 10')])
def test_a_recusa_clara_traz_o_trecho_da_compra(item, descricao, unidade, motivo):
    r = ler(item, descricao, unidade)
    assert (r["decide"], r["veredito"], r["porque"]) == ("sai", "outro", motivo)


@pytest.mark.parametrize(("item", "descricao", "unidade", "motivo"), [
    (AGULHA, "AGULHA HIPODERMICA 40X1,2MM.", "CAIXA", "A compra é por caixa, e o texto não diz quantas unidades vêm nela."),
    (PAPEL, "PAPEL HIGIENICO FOLHA DUPLA PACOTE COM 04 UNIDADES", "PACOTE", "A compra vem com 4, e o pedido é com 64."),
    (VAN, "LOCAÇÃO DE VEÍCULO TIPO VAN COM MOTORISTA", "UNIDADE", "O texto da compra não diz se o preço é por dia, por mês ou pelo contrato inteiro."),
    (DETERGENTE, "DETERGENTE NEUTRO 500 ML CAIXA COM 24 UNIDADES", "UNIDADE", "O texto diz que vêm 24, e não diz se o preço é o de uma unidade ou o de todas.")])
def test_a_compra_do_mesmo_item_sem_conta_segura_sai_sem_ser_chamada_de_outro_item(item, descricao, unidade, motivo):
    r = ler(item, descricao, unidade)
    assert (r["decide"], r["veredito"], r["porque"]) == ("sai", "duvida", motivo)


@pytest.mark.parametrize("descricao", ["REFRIGERADOR 260 LITROS UMA PORTA", "GELADEIRA DE 1 PORTA, CAPACIDADE 250 L", "GELADEIRA 01 (UMA) PORTA DE 240 A 260 LITROS"])
def test_a_medida_que_cabe_na_faixa_do_pedido_serve(descricao):
    assert ler(GELADEIRA, descricao)["veredito"] == "mesmo"


def test_a_palavra_que_o_pedido_nao_diz_no_comeco_da_compra_fica_para_a_ia():
    assert ler(DETERGENTE, "DETERGENTE ENZIMATICO NEUTRO 500 ML")["decide"] == "duvida"
    # a que vem depois, numa compra que diz tudo, é detalhe
    assert ler(DETERGENTE, "DETERGENTE NEUTRO 500 ML - DETERGENTE LIQUIDO NEUTRO 500 ML - DETERGENTE EMBALADO EM FRASCO, TESTADO DERMATOLOGICAMENTE")["decide"] == "entra"


def test_a_medida_que_a_compra_nao_diz_fica_escrita_e_o_rotulo_do_catalogo_conta_como_dita():
    ventilador = {"texto": "ventilador de coluna 160 W", "unidade": "unidade", "quantidade": 20}
    assert ler(ventilador, "VENTILADOR DE COLUNA")["falta"] == "não diz a potência"
    assert ler(ventilador, "Ventilador tipo: coluna, potência motor: 180")["falta"] == ""


def test_o_aluguel_ganha_a_medida_do_tempo_e_o_pedido_sem_ela_pergunta_a_pessoa():
    assert ler(VAN, "LOCAÇÃO DE VEÍCULO TIPO VAN COM MOTORISTA", "DIA")["por"] == "diária" == ler(VAN, "LOCAÇÃO DIÁRIA DE VEÍCULO TIPO VAN COM MOTORISTA")["por"]
    por_mes = {**VAN, "texto": "locação mensal de veículo tipo van com motorista"}
    assert ler(por_mes, "LOCAÇÃO DE VEÍCULO TIPO VAN COM MOTORISTA, VALOR MENSAL")["veredito"] == "mesmo"
    assert ler(por_mes, "LOCAÇÃO DE VEÍCULO TIPO VAN COM MOTORISTA", "DIARIA")["porque"] == "A compra é por diária, e o pedido é por mês."


def test_a_embalagem_dentro_da_outra_conta_pelo_total():
    def vem(descricao, unidade="FARDO"):
        return trava.quantas_vem({"descricao": descricao, "unidade": unidade})
    assert vem("FARDO CONTENDO 16 PACOTES COM 04 UNIDADES") == {64} == vem("16 PACOTES COM 4 ROLOS DE 30 M CADA, TOTALIZANDO 64 ROLOS POR FARDO")
    assert vem("COPO CX C/2.500.", "CAIXA") == {2500}
    papel = {"texto": "papel sulfite A3 pacote com 500 folhas", "unidade": "PACOTE", "quantidade": 60}
    assert ler(papel, "PAPEL SULFITE A3 CAIXA COM 05 PACOTES DE 500 FOLHAS", "CAIXA")["cabem"] == 5


def test_o_acento_trocado_pela_fonte_e_a_marca_de_referencia_nao_atrapalham():
    assert busca.direito("PAPEL HIGIÃªNICO") == "PAPEL HIGIêNICO"
    copo = {"texto": "copo descartável 200 ml marca de referência Alfa ou similar", "unidade": "unidade", "quantidade": 100}
    assert ler(copo, "COPO DESCARTAVEL 200ML")["falta"] == ""


def test_o_pedido_do_catalogo_fica_com_o_nome_que_a_pessoa_escreveu():
    item = {**DETERGENTE, "escrito": "detergente neutro 500 ml", "texto": "detergente neutro 500 ml DETERGENTE SANEANTE, ASPECTO FÍSICO: LÍQUIDO , TIPO: NEUTRO , DEGRADABILIDADE: BIODEGRADÁVEL"}
    assert ler(item, "DETERGENTE NEUTRO 500 ML")["falta"] == ""


def test_antes_da_ia_a_compra_achada_por_outra_palavra_nao_da_preco():
    tablet = {"texto": "tablet", "unidade": "unidade", "quantidade": 10}
    assert not leitura.pode_servir(tablet, {"id": 1, "descricao": "DOCE NÃO CONFEITADO, FORMA APRESENTAÇÃO TABLETE", "unidade": "UN", "quantidade": 10})
    assert leitura.pode_servir(tablet, {"id": 1, "descricao": "TABLET 64 GB 4 GB RAM", "unidade": "UN", "quantidade": 10})


@pytest.mark.parametrize(("texto", "volume"), [("250 A 300 LITROS", {(250000, 300000)}), ("ENTRE 75 E 85 L", {(75000, 85000)}), ("CX 12-500 ML", {(500, 500)}), ("100 LITROS - 2 TORNEIRAS", {(100000, 100000)})])
def test_a_faixa_de_medidas_guarda_as_duas_pontas(texto, volume):
    assert busca.faixas(texto)["volume"] == volume


def test_a_faixa_que_o_pedido_diz_nao_ganha_a_folga_da_medida_solta():
    freezer = {"texto": "freezer horizontal de 400 a 439 litros", "unidade": "unidade", "quantidade": 6}
    assert ler(freezer, "FREEZER HORIZONTAL, MINIMO DE 513 L")["decide"] == "sai"
    assert ler(freezer, "FREEZER HORIZONTAL 420 LITROS")["decide"] == "entra"
    alugado = {**freezer, "texto": "locação de freezer horizontal de 400 a 439 litros", "unidade": "serviço"}
    assert "513 L" in ler(alugado, "LOCAÇÃO DE FREEZER HORIZONTAL, MINIMO DE 513 L", "DIARIAS")["porque"]


def test_o_diametro_o_ph_e_o_biodegradavel_contam():
    ventilador = {"texto": "ventilador de coluna com diâmetro aproximado de 500mm potência 160W", "unidade": "unidade", "quantidade": 20}
    assert "65 CM" in ler(ventilador, "VENTILADOR DE COLUNA, POTÊNCIA 160 W, DIÂMETRO 65 CM")["porque"]
    assert ler(ventilador, "VENTILADOR DE COLUNA, POTÊNCIA 160 W, DIÂMETRO DE 40CM")["decide"] != "sai"
    assert "10,5" in ler(DETERGENTE, "Detergente líquido 500 ml, ph 10,5 a 11,5")["porque"]
    assert ler(DETERGENTE, "Detergente neutro 500 ml, ph 6,5 a 7,5")["decide"] == "entra"
    copo = {"texto": "copo descartável biodegradável 200 ml", "unidade": "unidade", "quantidade": 100}
    assert ler(copo, "COPO DESCARTAVEL 200ML")["falta"] == 'não diz "biodegradável"'


def test_o_que_a_compra_diz_de_passagem_nao_a_tira():
    geladeira = {"texto": "geladeira 1 porta de 250 a 300 litros", "unidade": "unidade", "quantidade": 10}
    assert ler(geladeira, "GELADEIRA CAPACIDADE 262 LITROS, 1 PORTA, GAVETA 2,5 LITROS")["decide"] == "entra"
    ventilador = {"texto": "ventilador de coluna 160 W", "unidade": "unidade", "quantidade": 20}
    assert ler(ventilador, "VENTILADOR, TIPO COLUNA, POTÊNCIA MOTOR 1/5 HP")["decide"] != "sai"
    copo = {"texto": "copo descartável 200 ml embalagem com 100 unidades", "unidade": "pacote", "quantidade": 100}
    assert ler(copo, "COPO DESCARTÁVEL 200 ML", "Saco 100,00 UN")["decide"] == "entra"


def test_a_ponta_fina_nao_e_a_media():
    caneta = {"texto": "CANETA ESFEROGRAFICA AZUL ESCRITA MEDIA CORPO HEXAGONAL QUE ASSEGURA O CONFORTO", "unidade": "unidade", "quantidade": 1000}
    assert ler(caneta, "CANETA ESFEROGRÁFICA, TIPO ESCRITA FINA 0.7, COR TINTA AZUL")["decide"] == "sai"
    assert ler(caneta, "CANETA ESFEROGRÁFICA AZUL TIPO ESCRITA MÉDIA")["decide"] == "entra"


def test_a_palavra_que_nasce_do_nome_do_item_e_outra_coisa():
    agulha = {"texto": "agulha 40 x 1,2 mm", "unidade": "unidade", "quantidade": 16950}
    fio = ler(agulha, "Fio De Sutura Agulhado material fio: catgut cromado, tipo agulha: agulha 1/2 círculo")
    assert fio["decide"] == "duvida" and not fio["comeca"]
    assert ler(agulha, "AGULHAS DESCARTÁVEIS 40 X 1,2 MM")["decide"] == "entra"


@pytest.mark.parametrize(("pedido", "descricao"), [
    ("tomada 2p t 10a conjunto montado para sobrepor", "TOMADA 2P+T 10A, CONJUNTO MONTADO PARA EMBUTIR"),
    ("luva de procedimento tamanho pequeno nitrílica", "LUVA DE PROCEDIMENTO NITRILICA TAMANHO GRANDE"),
    ("luva de procedimento nitrílica", "LUVA DE PROCEDIMENTO DE LÁTEX NATURAL"),
    ("joelho pvc roscável 90 graus", "JOELHO PVC SOLDAVEL 90 GRAUS")])
def test_o_lado_contrario_do_que_o_pedido_diz_sai(pedido, descricao):
    assert ler({"texto": pedido, "unidade": "unidade", "quantidade": 10}, descricao)["decide"] == "sai"


def test_o_pacote_de_dez_placas_nao_e_o_de_cinco():
    placa = {"texto": "placa de eva com gliter pacote com 05 placas", "unidade": "pacote", "quantidade": 7}
    assert ler(placa, "PLACA DE EVA COM GLITER PCT C/ 10 UN", "PACOTE")["porque"] == "A compra vem com 10, e o pedido é com 5."


def test_o_registro_de_outro_diametro_nominal_sai():
    registro = {"texto": "REGISTRO DE ESFERA PVC COM VOLANTE VS SOLDAVEL DN 25 MM COM CORPO DIVIDIDO", "unidade": "unidade", "quantidade": 150}
    assert ler(registro, "REGISTRO DE ESFERA, PVC, COM VOLANTE, VS, SOLDAVEL, DN 25 MM, COM CORPO DIVIDIDO")["decide"] == "entra"
    assert "DN 50 MM" in ler(registro, "REGISTRO DE ESFERA, PVC, COM VOLANTE, VS, SOLDAVEL, DN 50 MM, COM CORPO DIVIDIDO")["porque"]


def test_as_faixas_que_so_se_encostam_nao_sao_a_mesma():
    geladeira = {"texto": "geladeira 1 porta de 250 a 300 litros", "unidade": "unidade", "quantidade": 10}
    assert ler(geladeira, "GELADEIRA 1 PORTA, CAPACIDADE 300 A 350 L")["decide"] == ler(geladeira, "GELADEIRA 1 PORTA 240 LITROS")["decide"] == "sai"
    assert ler(geladeira, "GELADEIRA 1 PORTA, CAPACIDADE 280 A 320 L")["decide"] == ler(geladeira, "GELADEIRA 1 PORTA 300 LITROS")["decide"] == "entra"


SUSPEITAS = [
    ("tesoura escolar sem ponta 5 polegadas", "TESOURA ESCOLAR COM PONTA ARREDONDADA 5 POLEGADAS", "COM PONTA"), ("gravação de spot de áudio sem efeitos", "GRAVAÇÃO DE SPOT DE ÁUDIO COM EFEITOS", "COM EFEITOS"),
    ("tinta guache caixa com 12 cores", "TINTA GUACHE 12 CORES - KIT 1", "KIT"), ("linha de pedreiro lisa 100 metros", "LINHA LISA PARA PEDREIRO 100 METROS", "LINHA LISA PARA PEDREIRO 100 METROS"),
    ("protetor de tireoide adulto", "PROTETOR DE TIREOIDE TAMANHO INFANTIL E ADULTO", "INFANTIL E ADULTO"), ("impressora laser monocromática", "IMPRESSORA MULTIFUNCIONAL LASER MONOCROMÁTICA", "MULTIFUNCIONAL"),
    ("impressora laser monocromática", "CILINDRO PARA IMPRESSORA LASER MONOCROMATICA", "CILINDRO PARA IMPRESSORA LASER MONOCROMATICA"), ("agulha 13 x 4,5 mm", "AGULHA GENGIVAL 13 X 4,5 MM", "GENGIVAL")]


@pytest.mark.parametrize(("pedido", "descricao", "trecho"), SUSPEITAS)
def test_a_palavra_sozinha_nao_recusa_e_a_ia_le_a_compra(pedido, descricao, trecho):
    """Em 01/01/2027 o programa recusava a tesoura, a linha e a guache certas com motivo falso, e a IA nem via a compra. A dúvida não dá o preço que aparece antes da IA nem ocupa o lugar de outra na busca."""
    item, compra = {"texto": pedido, "unidade": "unidade", "quantidade": 10}, {"id": 1, "descricao": descricao, "unidade": "UNIDADE", "quantidade": 10}
    lida = leitura.ler(item, compra)
    assert (lida["decide"], lida["suspeita"]) == ("duvida", trecho)
    assert not leitura.pode_servir(item, compra) and not juiz_dos_precos.nao_tira(item)(compra)


def test_a_ia_decide_a_suspeita_e_sem_resposta_ela_fica_fora_da_conta():
    def decidiu(pedido, descricao, resposta):
        item, compra = {"texto": pedido, "unidade": "unidade", "quantidade": 10}, {"id": 1, "descricao": descricao, "unidade": "UNIDADE"}
        dado = {"stop_reason": "end_turn", "content": [{"type": "text", "text": resposta}], "usage": {"input_tokens": 1, "output_tokens": 1}}
        (r,) = juiz_dos_precos.conferir(item, [compra], "chave", lambda _chave, _corpo: dado)["respostas"]
        return r["veredito"], r["porque"]
    tesoura, cilindro = SUSPEITAS[0][:2], SUSPEITAS[6][:2]
    assert decidiu(*tesoura, "1: ENTRA") == ("mesmo", "")
    assert decidiu(*cilindro, "1: SAI | CILINDRO PARA IMPRESSORA | peça da impressora") == ("outro", 'a compra diz "CILINDRO PARA IMPRESSORA" (peça da impressora)')
    assert decidiu(*tesoura, "não sei") == ("duvida", juiz_dos_precos.SEM_CONFIRMAR)


def test_a_embalagem_que_so_a_ia_le_nao_para_o_preco_que_aparece_antes():
    luva = {"texto": "LUVA DE LIMPEZA EM LATEX P AMARELA", "unidade": "unidade", "quantidade": 1000}
    compra = {"id": 1, "descricao": "LUVA DE LÁTEX AMARELA PARA LIMPEZA TAMANHO P, EMBALAGEM COM 01 PAR", "unidade": "PAR", "quantidade": 10}
    lida = leitura.ler(luva, compra)
    assert (lida["decide"], lida["veredito"]) == ("duvida", "duvida") and "suspeita" not in lida
    assert leitura.pode_servir(luva, compra) and juiz_dos_precos.nao_tira(luva)(compra)


def test_o_pedido_de_uma_palavra_e_o_que_diz_mais():
    assert leitura.so_o_nome({"texto": "TABLET"}) and not leitura.so_o_nome({"texto": "tablet 64 gb"}) and not leitura.so_o_nome({"texto": "cadeira giratória"})


def test_o_pacote_sem_tamanho_avisa_de_que_tamanho_sao_os_precos():
    usados = [{"descricao": f"AÇÚCAR CRISTAL 5KG {n}", "unidade": "PACOTE", "vale": 18.0 + n} for n in range(3)]
    dito = pesquisa_de_precos._so_de_um_tamanho({"texto": "açúcar cristal", "unidade": "pacote", "quantidade": 350}, usados)
    assert dito["frase"] == "O pedido não diz quanto vem em cada pacote. Estes preços são de pacotes de 5 quilos."
    assert pesquisa_de_precos._so_de_um_tamanho({"texto": "açúcar cristal 5 kg", "unidade": "pacote", "quantidade": 350}, usados) is None


def test_o_pedido_de_uma_palavra_so_avisa_que_o_preco_muda_com_o_tipo():
    usados, item = [{"descricao": "TABLET 64 GB", "unidade": "UN", "vale": 1000.0}], {"texto": "Tablet", "descricao": None, "unidade": "unidade", "quantidade": 10}
    assert pesquisa_de_precos._o_pedido_diz_pouco(item, usados, False)["frase"].startswith('O pedido só diz "tablet", sem medida nem tipo.')
    assert pesquisa_de_precos._o_pedido_diz_pouco(item, usados, True) is None is pesquisa_de_precos._o_pedido_diz_pouco({**item, "texto": "tablet 64 gb"}, usados, False)


def test_a_medida_sem_valor_nao_e_a_sugerida():
    def linha(n, faixa, vale):
        return {"id": n, "faixa": faixa, "vale": vale, "usa": True, "antigo": False, "nota": 0.9, "veredito": "mesmo", "falta": "", "motivo": "", "sugerida": faixa == "por diária", "preco": vale, "por": faixa.removeprefix("por ")}
    linhas = busca.da_faixa([linha(1, "por diária", 20.0), linha(2, "por diária", 80.0), linha(3, "por diária", 270.0), linha(4, "por mês", 649.0)], "por diária")
    usados = [l for l in pesquisa_de_precos._a_que_da_valor(linhas) if l["usa"]]
    assert [l["vale"] for l in usados] == [649.0] and usados[0]["sugerida"]


EXTINTOR = {"texto": "extintor de pó químico ABC 4 kg", "unidade": "unidade", "quantidade": 50}
CARGA = "CARGA EXTINTOR INCÊNDIO, TIPO CARGA: PÓ QUÍMICO SECO CLASSE: ABC , CAPACIDADE CARGA: 4 KG"


@pytest.mark.parametrize("descricao", [CARGA, "Carga Extintor Incêndio tipo carga: pó químico seco, capacidade carga: 4 Recarga de extintor de pó ABC 4 Kg", "RECARGA DE EXTINTOR PO QUIMICO ABC 4KG", "CARGAS E RECARGAS DE EXTINTORES DE INCENDIO",
                                       "SERVIÇO DE CARGA DE EXTINTOR ABC 4 KG"])
@pytest.mark.parametrize("pedido", ["extintor de pó químico ABC 4 kg", "extintor de incêndio com carga de pó químico ABC de 4 kg"])
def test_a_carga_do_extintor_nao_da_o_preco_do_extintor_novo(descricao, pedido):
    """O extintor novo de R$ 125 saiu a R$ 35 em 31/12/2026, que é o preço de encher de novo um usado."""
    r = ler({**EXTINTOR, "texto": pedido}, descricao)
    assert r["decide"] == "sai" and r["porque"].startswith("a compra é do serviço:")


def test_o_extintor_que_diz_a_carga_dele_e_o_pedido_da_carga_continuam():
    for nova in ("EXTINTOR DE INCÊNDIO COM CARGA DE PÓ QUÍMICO SECO (PQS - ABC) - 4 KG", "EXTINTOR DE INCÊNDIO TIPO ABC, CARGA DE PÓ QUÍMICO SECO (PQS), CAPACIDADE 4 KG"):
        assert ler(EXTINTOR, nova)["decide"] != "sai"
    do_catalogo = {"texto": "extintor abc 4 kg CARGA EXTINTOR INCÊNDIO, CAPACIDADE CARGA: 4 KG", "escrito": "extintor abc 4 kg"}
    for pedido in ({"texto": "recarga de extintor ABC 4 kg"}, {"texto": "carga de extintor ABC 4 kg"}, {"texto": "serviço de recarga de extintores ABC 4 kg"}, do_catalogo):
        assert ler({**EXTINTOR, **pedido}, CARGA)["decide"] != "sai" and ler({**EXTINTOR, **pedido}, "RECARGA DE EXTINTOR ABC 4 KG")["decide"] != "sai", pedido


def test_o_gas_que_se_compra_pela_carga_e_a_peca_chamada_carga_nao_sao_servico():
    gas = {"texto": "gás de cozinha botijão de 13 kg", "unidade": "unidade", "quantidade": 100}
    assert ler(gas, "CARGA DE GÁS DE COZINHA BOTIJÃO 13 KG")["decide"] != "sai"
    grampeador = {"texto": "grampeador cirúrgico", "unidade": "unidade", "quantidade": 10}
    assert "serviço" not in ler(grampeador, "CARGA PARA GRAMPEADOR CIRURGICO 4.8 MM")["porque"]


@pytest.mark.parametrize(("escrito", "catalogo"), [("açúcar cristal pacote de 5 kg", "AÇÚCAR, TIPO: CRISTAL , COLORAÇÃO: BRANCA"), ("arroz tipo 1 pacote de 5 kg", "ARROZ BENEFICIADO, TIPO: AGULHINHA/BRANCO , CLASSE: LONGO FINO"),
                                                   ("cimento CP II saco de 50 kg", "CIMENTO PORTLAND, TIPO: CP II")])
def test_o_tamanho_que_a_pessoa_escreveu_vale_mesmo_com_a_descricao_do_catalogo(escrito, catalogo):
    """A página e a tabela do processo diziam "O pedido não diz quanto vem em cada pacote", com o peso escrito no pedido."""
    usados = [{"descricao": f"PACOTE DE 5 KG {n}", "unidade": "PACOTE", "vale": 18.0 + n} for n in range(3)]
    item = {"texto": escrito, "descricao": catalogo, "unidade": "saco" if "saco" in escrito else "pacote", "quantidade": 350}
    assert pesquisa_de_precos._o_pedido_diz_pouco(item, usados, False) is None
    assert "não diz quanto vem" in pesquisa_de_precos._o_pedido_diz_pouco({**item, "texto": escrito.split(" ")[0] + " comum"}, usados, False)["frase"]


@pytest.mark.parametrize("descricao, sai", [
    ("Caneta Esferográfica material: metal, material ponta: metal, cor tinta: azul", True), ("CANETA ESFEROGRÁFICA, MATERIAL ALUMÍNIO, COR TINTA AZUL", True),
    ("Caneta Esferográfica material: plástico, material ponta: metal, cor tinta: azul", False), ("Caneta Esferográfica material ponta: metal, cor tinta: azul", False), ("CANETA ESFEROGRÁFICA AZUL", False)])
def test_a_caneta_de_metal_nao_da_o_preco_da_de_plastico(descricao, sai):
    item = {"texto": "caneta esferográfica azul CANETA ESFEROGRÁFICA, MATERIAL: PLÁSTICO TRANSPARENTE , MATERIAL PONTA: LATÃO , COR TINTA: AZUL", "escrito": "caneta esferográfica azul", "unidade": "unidade", "quantidade": 3000.0}
    lida = leitura.ler(item, {"id": 1, "descricao": descricao, "unidade": "Unidade"})
    assert (lida["decide"] == "sai") is sai and (not sai or 'e o pedido diz "plastico"' in lida["porque"])


DE_OUTRO_NUMERO = [
    # os cinco de 01/01/2027, que entraram no preço
    ("PORTA DE MADEIRA FOLHA LEVE NBR 15930 DE 700 X 2100 MM DE 35 MM A 40 MM DE ESPESSURA NUCLEO COLMEIA", "PORTA DE MADEIRA, FOLHA LEVE (NBR 15930) DE 80 X 210 CM, E= 35 MM, NÚCLEO COLMEIA", "pede 700 x 2100 mm, e esta é de 80 X 210 CM"),
    ("PREGO DE ACO POLIDO COM CABECA 12 X 12", "PREGO COM CABEÇA, MATERIAL AÇO, ACABAMENTO SUPERFICIAL POLIDO, BITOLA 2 1/2 X 12 POL", "pede 12 x 12, e esta é de 2 1/2 X 12"),
    ("PINCEL CHATO REF 815 N 20", "PINCEL CHATO 815 14", "pede número 20, e esta é de número 14"),
    ("TINTA GUACHE COM 12 CORES FRASCO 15ML", "TINTA GUACHE COM 06 CORES VIVAS, COM NO MÍNIMO 15ML EM CADA FRASCO", "pede 12 cores, e esta é de 6 cores"),
    ("CASCATA DE 500 LEDS C ESTROBO ROSA", "CASCATA BLINDADA, 400 LEDS COM ESTROBOS.", "pede 500 LEDs, e esta é de 400 LEDs"),
    # os outros tipos da regra
    ("rodo de plástico 70 cm", "RODO PLASTICO 80 CM", "pede 70 cm, e esta é de 80 CM"), ("jogo de chaves de fenda com 8 peças", "JOGO DE CHAVES DE FENDA COM 6 PEÇAS", "pede 8 peças, e esta é de 6 peças"),
    ("armário alto fechado 2 portas", "ARMÁRIO ESCRITÓRIO, QUANTIDADE PORTAS: 1, TIPO ALTO", "pede 2 portas, e esta é de 1 porta"), ("perfurador de papel 2 furos", "PERFURADOR DE PAPEL 4 FUROS", "pede 2 furos, e esta é de 4 furos"),
    ("monitor 21,5 polegadas", 'MONITOR LCD 19 POLEGADAS', "pede 21,5 polegadas, e esta é de 19 POLEGADAS"), ("bota galocha n 37", "BOTA GALOCHA FORRADA N38", "pede número 37, e esta é de número 38"),
    ("colchão 188 x 78 cm espessura de 15 cm", "COLCHÃO 188 X 78 X 10 CM", "pede 188 x 78 cm, espessura 15 cm, e esta é de 188 X 78 X 10 CM"), ("registro de esfera DN 25", "REGISTRO DE ESFERA DN 50", "pede dn 25, e esta é de DN 50"),
    ("bucha com parafuso 4 80 x 50 mm", "BUCHA COM PARAFUSO 8,0 X 40MM", "pede 4 80 x 50 mm, e esta é de 8,0 X 40MM"), ("colchão 188 x 78 x 15 cm", "COLCHÃO 0,78 X 1,88 M, TAMANHOALTURA 20 CM", "pede 188 x 78 x 15 cm, e esta é de 0,78 X 1,88 M, altura 20 CM"),
    ("disco de corte diâmetro de 110 mm furo de 20 mm", "DISCO DE CORTE 230MM X 25.4MM DIÂMETRO EXTERNO 230MM", "pede 110 mm, e esta é de 230MM"), ("clips n 5", "CLIPS N 6/0 GALVANIZADO", "pede número 5, e esta é de número 6")]


@pytest.mark.parametrize(("pedido", "descricao", "motivo"), DE_OUTRO_NUMERO)
def test_a_compra_que_diz_outro_numero_para_a_mesma_medida_sai_com_os_dois_numeros(pedido, descricao, motivo):
    r = ler({"texto": pedido, "unidade": "unidade", "quantidade": 10}, descricao)
    assert (r["decide"], r["veredito"], r["porque"]) == ("sai", "outro", motivo)


@pytest.mark.parametrize(("pedido", "descricao"), [
    # a mesma medida noutra unidade, e o número que o Tribunal escreve sem a vírgula ou sem a barra
    ("porta de madeira 700 x 2100 mm", "PORTA DE MADEIRA 70 X 210 CM"), ("porta de madeira 700 x 2100 mm", "PORTA DE MADEIRA 0,70 X 2,10 M"), ("porta de madeira 700 x 2100 mm", "PORTA DE MADEIRA 70 X 210"),
    ("torneira 1/2 polegada", "TORNEIRA 13 MM"), ("bucha com parafuso 4 80 x 50 mm", "BUCHA COM PARAFUSO 4,8 X 50 MM"), ("bucha com parafuso 4 80 x 50 mm", "BUCHA COM PARAFUSO 480 X 50 MM"), ("te soldável 25 mm x 1 2", "TE SOLDAVEL 25 MM X 1/2"), ("placa de forro 1250 x 625 mm", "PLACA DE FORRO COMPRIMENTO: 1.250 MM, LARGURA: 625 MM"),
    ("régua comprimento 30cm largura 3 5cm", "RÉGUA COMPRIMENTO: 30 CM, LARGURA 3,50 CM"), ("placa de eva 60 x 40 cm", "PLACA DE EVA 600X400X2MM"),
    # a compra que não diz o número, ou que o diz de outra parte da coisa
    ("rodo de plástico 40 cm", "RODO DE PLASTICO COM CABO DE 120 CM"), ("tinta guache 12 cores", "TINTA GUACHE CORES VARIADAS"), ("cascata de 500 leds", "CASCATA DE LED COM ESTROBO"), ("pincel chato ref 815 n 20", "PINCEL CHATO 815"),
    ("colchão 188 x 78 x 15 cm", "COLCHÃO 188 X 78 CM"), ("arruela diâmetro externo 34 mm", "ARRUELA DIÂMETRO INTERNO 17 MM"), ("fita 3m 10 metros", "FITA 3M"), ("bota galocha n 42", "BOTA GALOCHA N 33 AO 42"),
    # o que o próprio pedido aceita
    ("cortina com no mínimo 300 leds", "CORTINA 400 LEDS"), ("cabo de aproximadamente 120 cm", "CABO 110 CM"), ("porta com espessura de 35 mm a 40 mm", "PORTA COM ESPESSURA DE 38 MM")])
def test_o_mesmo_numero_e_o_numero_que_a_compra_nao_diz_nao_recusam(pedido, descricao):
    r = ler({"texto": pedido, "unidade": "unidade", "quantidade": 10}, descricao)
    assert r["decide"] != "sai", r["porque"]


def test_a_compra_que_diz_so_dois_dos_tres_lados_fica_com_o_aviso():
    colchao = {"texto": "colchão 188 x 78 x 15 cm", "unidade": "unidade", "quantidade": 10}
    assert ler(colchao, "COLCHÃO 188 X 78 CM")["falta"] == "não diz todas as medidas"
    assert ler(colchao, "COLCHÃO 188 X 78 X 15 CM")["falta"] == ""
