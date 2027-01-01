"""A pergunta do detalhe que muda o preço, no servidor (contato/detalhe_do_preco.py), sem modelo de IA."""
from urllib.parse import urlencode

import pytest

from contato import detalhe_do_preco as detalhe
from contato import tela_do_piloto as tela
from contato import tela_visual as visual

PILHA = {"nome": "PILHA", "rotulo": "TAMANHO", "diferenca": 1.2, "respostas": [["grande", 490, 7.7], ["palito", 1340, 1.9]]}
SACO = {"nome": "SACO PLÁSTICO LIXO", "rotulo": "CAPACIDADE", "diferenca": .68, "respostas": [["30 L", 1477, 13.5], ["100 L", 3700, 30.2]]}
POLO = {"nome": "CAMISETA", "rotulo": "TIPO GOLA", "diferenca": .33, "respostas": [["careca", 2660, 18.7], ["polo", 900, 37.6]]}
SWITCH = {"nome": "SWITCH", "rotulo": "QUANTIDADE PORTAS", "diferenca": 15, "respostas": [["8", 810, 147.5], ["24", 900, 1938.0]]}
CAMISA = {"nome": "CAMISA", "rotulo": "COR", "diferenca": .5, "respostas": [["azul", 119, 23.0], ["branca", 3270, 18.4]]}
PORTA = {"nome": "PORTA", "rotulo": "MATERIAL", "diferenca": 2.6, "respostas": [["aço inoxidável", 138, 2013.5], ["madeira", 1788, 263.9]]}
VASSOURA = {"nome": "VASSOURA", "rotulo": "MATERIAL CABO", "diferenca": .5, "respostas": [["alumínio", 108, 14.8], ["roxa", 20, 10.0]]}
DA_PILHA = {"tipo": "material", "codigo": 7, "descricao": "PILHA, NOME: PILHA"}


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setattr(detalhe, "_itens", lambda: {tuple(detalhe.palavras(i["nome"])): i for i in (PILHA, SACO, POLO, SWITCH, CAMISA, PORTA, VASSOURA)})
    for guardado in (detalhe._palavras_de, detalhe._respostas):
        guardado.cache_clear()
    yield
    for guardado in (detalhe._palavras_de, detalhe._respostas):
        guardado.cache_clear()


def test_a_pergunta_esta_ligada_a_partir_de_15_por_cento(monkeypatch):
    monkeypatch.delenv(detalhe.CHAVE, raising=False)
    assert detalhe.ligada() and detalhe.MUDA_O_PRECO == .15


def test_sem_o_numero_ou_com_a_chave_em_nao_nada_aparece(ligada, monkeypatch):
    assert detalhe.pergunta("pilha", "PILHA, NOME: PILHA")
    monkeypatch.setattr(detalhe, "MUDA_O_PRECO", None)
    assert detalhe.pergunta("pilha", "PILHA, NOME: PILHA") is None
    monkeypatch.setattr(detalhe, "MUDA_O_PRECO", .15)
    monkeypatch.setenv(detalhe.CHAVE, "nao")
    assert detalhe.pergunta("pilha", "PILHA, NOME: PILHA") is None


def test_a_diferenca_menor_que_o_numero_nao_pergunta(ligada, monkeypatch):
    monkeypatch.setattr(detalhe, "MUDA_O_PRECO", .5)
    assert detalhe.pergunta("camiseta branca", "CAMISETA, COR: BRANCA") is None and detalhe.pergunta("pilha", "PILHA")


def test_as_perguntas_e_o_que_entra_no_texto(ligada):
    assert detalhe.pergunta("saco de lixo preto", "SACO PLÁSTICO LIXO, COR: PRETA") == {"pergunta": "Qual a capacidade?", "respostas": [("30 L", "capacidade 30 L"), ("100 L", "capacidade 100 L")]}
    assert detalhe.pergunta("camiseta branca", "CAMISETA, COR: BRANCA") == {"pergunta": "Qual o tipo de gola?", "respostas": [("careca", "tipo de gola careca"), ("polo", "tipo de gola polo")]}
    assert detalhe.pergunta("switch gerenciável", "SWITCH") == {"pergunta": "Qual a quantidade de portas?", "respostas": [("8", "8 portas"), ("24", "24 portas")]}


@pytest.mark.parametrize("texto,descricao", [
    ("saco de lixo 100 litros", "SACO PLÁSTICO LIXO, COR: PRETA"), ("saco de lixo 60l", "SACO PLÁSTICO LIXO, COR: PRETA"), ("pilha palito", "PILHA"), ("pilha, tamanho palito", "PILHA"),      # o texto já diz
    ("camisa gola polo", "CAMISETA, COR: BRANCA"), ("pilha", "PILHA, TAMANHO: PALITO , MODELO: AAA"),                    # o item escolhido já diz
    ("bola", "BOLA FUTEBOL, MATERIAL: COURO")])                                                                          # o item não tem detalhe medido
def test_o_que_ja_foi_dito_nao_se_pergunta(ligada, texto, descricao):
    assert detalhe.pergunta(texto, descricao) is None


def test_a_cor_e_o_material(ligada):
    assert detalhe.pergunta("camisa", "CAMISA, TAMANHO: M") == {"pergunta": "Qual a cor?", "respostas": [("azul", "cor azul"), ("branca", "cor branca")]}
    assert detalhe.pergunta("porta", "PORTA, LARGURA: 80 CM")["pergunta"] == "Qual o material?"
    assert detalhe.pergunta("vassoura", "VASSOURA, MATERIAL: PIAÇAVA, TIPO: MADEIRA")["respostas"][0] == ("alumínio", "material do cabo alumínio")      # o material da vassoura não é o do cabo
    assert [detalhe._frase(r) for r in ("MATERIAL CABO", "MATERIAL BASE", "COR FILTROS", "COR DA COBERTURA")] == ["Qual o material do cabo?", "Qual o material da base?", "Qual a cor dos filtros?", "Qual a cor da cobertura?"]


def test_quando_o_item_ja_diz_o_primeiro_detalhe_a_pergunta_e_a_do_segundo(ligada, monkeypatch):
    monkeypatch.setitem(PORTA, "segundo", {"rotulo": "LARGURA", "diferenca": .15, "respostas": [["70 cm", 90, 200.0], ["80 cm", 80, 240.0]]})
    assert detalhe.pergunta("porta", "PORTA, TIPO: LISA")["pergunta"] == "Qual o material?"
    assert detalhe.pergunta("porta", "PORTA, MATERIAL: MADEIRA") == {"pergunta": "Qual a largura?", "respostas": [("70 cm", "largura 70 cm"), ("80 cm", "largura 80 cm")]}
    assert detalhe.pergunta("porta 80 cm", "PORTA, MATERIAL: MADEIRA") is detalhe.pergunta("porta", "PORTA, MATERIAL: MADEIRA, LARGURA: 80 CM") is None
    PORTA["segundo"]["diferenca"] = .149                                                   # o segundo também tem de chegar a 15%
    assert detalhe.pergunta("porta", "PORTA, MATERIAL: MADEIRA") is None


@pytest.mark.parametrize("nome,rotulo,descricao,diz", [
    ("CONEXÃO", "BITOLA", "CONEXÃO, BITOLA I: 22 MM", True), ("FITA", "COMPRIMENTO NOMINAL", "FITA, COMPRIMENTO: 20 M", True), ("SENSOR ELETRÔNICO", "TIPO", "SENSOR ELETRÔNICO, TIPO SENSOR: UMIDADE", True),
    ("QUADRO", "LARGURA", "QUADRO, DIMENSÕES: 60 X 90 CM", True), ("QUADRO", "DIMENSÕES", "QUADRO, LARGURA: 60 CM, ALTURA: 90 CM", True),
    ("CILINDRO IMPRESSORA", "TIPO IMPRESSORA", "CILINDRO IMPRESSORA, TIPO CILINDRO: ORIGINAL", False), ("CAMISETA", "TIPO", "CAMISETA, TIPO MANGA: CURTA", False), ("PÁ", "COMPRIMENTO", "PÁ, COMPRIMENTO CABO: 1 M", False), ("QUADRO", "LARGURA", "QUADRO, TAMANHO: GRANDE", False)])
def test_o_detalhe_dito_com_outro_rotulo(nome, rotulo, descricao, diz):
    assert detalhe.ja_diz(descricao, {"nome": nome, "rotulo": rotulo, "respostas": []}) is diz


@pytest.mark.parametrize("texto,descricao", [("camisa branco", "CAMISA"), ("camisas brancas", "CAMISA"), ("camisa", "CAMISA, CARACTERÍSTICAS ADICIONAIS: GOLA AZUL"),                             # a cor noutro rótulo
                                             ("porta de inox", "PORTA"), ("porta", "PORTA, TIPO: MADEIRA"), ("porta de alumínio", "PORTA"), ("porta", "PORTA, PADRÃO MADEIRA: CEDRO")])
def test_a_cor_ou_o_material_dito_de_outro_jeito_nao_se_pergunta(ligada, monkeypatch, texto, descricao):
    monkeypatch.setitem(VASSOURA, "rotulo", "MATERIAL")                                    # o alumínio da resposta de outro item também conta
    assert detalhe.pergunta(texto, descricao) is None


def test_a_pergunta_que_saiu_na_limpeza_nao_aparece_e_a_segunda_nao_toma_o_lugar(ligada, monkeypatch):
    monkeypatch.setitem(PORTA, "segundo", {"rotulo": "LARGURA", "diferenca": .15, "respostas": [["70 cm", 90, 200.0], ["80 cm", 80, 240.0]]})
    monkeypatch.setitem(PORTA, "sai", True)
    assert detalhe.pergunta("porta", "PORTA, TIPO: LISA") is None and not detalhe.na_lista("material madeira")
    assert detalhe.pergunta("porta", "PORTA, MATERIAL: MADEIRA")["pergunta"] == "Qual a largura?"                       # o item que já diz o primeiro continua com a do segundo
    assert detalhe.pergunta("porta de madeira", "PORTA, TIPO: LISA") is detalhe.pergunta("vassoura", "VASSOURA, MATERIAL CABO: MADEIRA") is None
    monkeypatch.setitem(PORTA["segundo"], "sai", True)
    detalhe._respostas.cache_clear()
    assert detalhe.pergunta("porta", "PORTA, MATERIAL: MADEIRA") is None and not detalhe.na_lista("largura 70 cm")


def test_quem_ja_escreveu_a_resposta_juntada_ja_disse_o_detalhe(ligada, monkeypatch):
    monkeypatch.setitem(POLO, "tambem", ["redonda"])
    assert detalhe.pergunta("camiseta gola redonda", "CAMISETA, COR: BRANCA") is None and detalhe.pergunta("camiseta", "CAMISETA, COR: BRANCA")
    assert detalhe.na_lista("tipo de gola careca") and not detalhe.na_lista("tipo de gola redonda")


def linha(**mais):
    return {"n": 1, "texto": "pilha", "aplicada": "pilha", "encaixe": {"opcoes": [DA_PILHA], "escolhido": "material:7"}, "marca": "", **mais}


def test_a_linha_traz_a_pergunta_sem_resposta_marcada(ligada):
    html = visual.item_da_linha(1, linha())
    assert html.count("data-detalhe=") == 1 and "Qual o tamanho?" in html and 'value="tamanho palito"' in html and "checked" not in html and visual.DETALHE_DO_PRECO in html


def test_so_a_pergunta_do_item_escolhido_aparece_e_nunca_duas_na_linha(ligada):
    html = visual.item_da_linha(1, linha(encaixe={"opcoes": [DA_PILHA], "escolhido": ""}))
    assert 'data-detalhe="material:7" hidden' in html
    forno = [{"tipo": "material", "codigo": c, "descricao": f"FORNO, VOLTAGEM: {v}"} for c, v in ((1, "110 V"), (2, "220 V"))]
    assert "data-detalhe" not in visual.item_da_linha(1, linha(medida={"rotulo": "VOLTAGEM", "itens": forno}))


def test_desligada_a_linha_e_a_de_antes(ligada, monkeypatch):
    monkeypatch.setenv(detalhe.CHAVE, "nao")
    assert "data-detalhe" not in visual.item_da_linha(1, linha())


def test_sem_javascript_a_resposta_entra_no_texto_e_o_item_fica(ligada):
    l = {"texto": "pilha", "aplicada": "pilha", "item": "material:7", "marca": tela._selo("s" * 32, "pilha", "material:7")}
    tela._por_o_detalhe("s" * 32, l, "tamanho palito")
    assert (l["texto"], l["aplicada"], l["item"], tela._quem_escolheu("s" * 32, l)) == ("pilha, tamanho palito", "pilha, tamanho palito", "material:7", "pessoa")
    tela._por_o_detalhe("s" * 32, l, "tamanho palito")                                     # com JavaScript, o texto já vem com ela
    assert l["texto"] == "pilha, tamanho palito"


@pytest.mark.parametrize("resposta", ["RESPOSTA QUE NAO EXISTE", "tamanho gigante", "palito"])
def test_a_resposta_fora_da_lista_e_recusada(ligada, resposta):
    l = {"texto": "pilha", "aplicada": "pilha", "item": "material:7", "marca": tela._selo("s" * 32, "pilha", "material:7")}
    assert tela._por_o_detalhe("s" * 32, l, resposta) is False and l["texto"] == "pilha"
    assert tela._por_o_detalhe("s" * 32, l, "") is tela._por_o_detalhe("s" * 32, l, "tamanho palito") is True


def test_sem_javascript_a_resposta_nao_escolhe_o_item_por_ninguem(ligada):
    l = {"texto": "pilha", "aplicada": "pilha", "item": "material:7", "marca": ""}
    tela._por_o_detalhe("s" * 32, l, "tamanho palito")
    assert l["texto"] == "pilha, tamanho palito" and tela._quem_escolheu("s" * 32, l) == ""


def test_a_resposta_chega_limpa_como_os_outros_campos():
    assert tela._formulario({"body": urlencode({"d_1": "tamanho\u200b palito\ufeff"})}, 10_000) == {"d_1": "tamanho palito"}
