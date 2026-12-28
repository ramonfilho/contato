"""A cláusula cortada no lugar errado: o número da lei que virou cláusula, o número solto, a frase cortada e a numeração que pula."""
from __future__ import annotations

import itertools

import pytest

from contato import edital, edital_conferencia, leitura_do_termo, quebras_do_texto
from contato import texto_do_edital as te
from scripts.edital import paragrafos

FAMILIAS = sorted(p.stem for p in te.PASTA.glob("*.txt"))


@pytest.mark.parametrize(("antes", "texto"), [
    ("quaisquer das infrações previstas no art. 155 da Lei nº", "14.133, de 2021, quais sejam:"),
    ("nos termos do § 3º, art. 90 da Lei Federal", "14.133/2021"),
    ("regulamentada pelo Decreto nº", "8.538/2015."),
    ("aprovada pelo Decreto nº", "6.481, de 12 de junho de 2008;"),
    ("os documentos referentes ao subitem 6.6.4.1 e", "6.6.4.3 deverão ser apresentados admitindo-se o somatório dos valores."),
    ("para as sociedades cooperativas mencionadas no artigo 34 da Lei nº 11.488/2007, para o microempreendedor individual", "- MEI, nos limites previstos da Lei Complementar nº 123/2006."),
    ("Todas as despesas do transporte dos itens são de responsabilidade da", "CONTRATADA."),
    ("O prazo para a entrega é de", "10 (dez) dias úteis."),
    ("Entrega na Rua Boaventura, 401, Bairro Universitário,", "Contagem, de segunda a sexta-feira."),
])
def test_o_resto_da_frase_volta_para_o_paragrafo_de_cima(antes, texto):
    assert quebras_do_texto.continua(antes, texto)


@pytest.mark.parametrize(("antes", "texto"), [
    ("reconhece os direitos da Administração previstos nos artigos 138 e 139 da mesma Lei", "21.9 O prazo de vigência do contrato será de 12 (doze) meses."),
    ("ESPECIFICAÇÃO DA ME E EPP", "11.12.1 Os documentos comprobatórios da regularidade fiscal."),
    ("Garantia da contratação", "4.102. Será exigida a garantia da contratação."),
    ("multas moratórias e punitivas aplicadas pela Administração à contratada; e", "4.108.3 obrigações trabalhistas e previdenciárias de qualquer natureza."),
    ("Que o custo do licitante ultrapassa o valor da proposta; e,", "II - Inexistirem custos de oportunidade."),
    ("kit A", "- kit B"),
    ("Na inexecução parcial, a multa é a seguinte", "14.4.3. 30% (trinta por cento), no caso de inexecução total."),
    ("A sessão pública poderá ser reaberta:", "13.1.1. Nas hipóteses de provimento de recurso."),
])
def test_a_clausula_nova_continua_nova(antes, texto):
    assert not quebras_do_texto.continua(antes, texto)


def test_o_numero_que_abre_a_frase_nao_e_numero_de_clausula():
    assert quebras_do_texto.marca("10 (dez) dias úteis contados da ordem.")[0] is None
    assert quebras_do_texto.marca("30 dias depois da entrega.")[0] is None
    assert quebras_do_texto.marca("14.133/2021, quando for o caso.")[0] is None
    assert quebras_do_texto.marca("9.2.1. Os lances são abertos.") == ("9.2.1", "Os lances são abertos.")
    assert quebras_do_texto.marca("4. A entrega é parcelada.") == ("4", "A entrega é parcelada.")


def test_a_conferencia_acha_cada_tipo_de_quebra():
    textos = ["19.1. Comete infração o fornecedor que cometer as previstas no art. 155 da Lei nº", "19.2. , de 2021, quais sejam:", "19.3. /2015.", "19.5. deverão ser apresentados.", "a) Uma alínea;", "c) Outra."]
    achadas = quebras_do_texto.achar(textos)
    assert {(1, "a frase está cortada no fim"), (2, "começa por vírgula ou por outro sinal"), (3, "é um número solto"), (4, "a numeração pula"), (6, "a letra da alínea pula")} <= set(achadas)
    assert (4, "começa no meio de uma frase") in quebras_do_texto.achar(["1.1. Um.", "1.2. Dois.", "1.3. Três.", "1.4. deverão ser apresentados."])
    assert quebras_do_texto.achar(["2.1. São critérios de desempate:", "2.1.1. disputa final;", "2.1.2. sorteio.", "2.2. Conforme a lei.", "a) primeira;", "b) segunda."]) == []


def test_a_frase_onde_cabia_um_valor_e_achada():
    assert quebras_do_texto.achar(["21.1. O prazo de vigência do contrato será de a vigência contratual encontra-se vinculada."]) == [(1, "tem uma frase onde cabia um valor")]
    assert quebras_do_texto.achar(["21.1. No caso de a contratada não cumprir o prazo, cabe multa."]) == []


def test_o_pdf_de_contagem_nao_quebra_mais_o_numero_da_lei():
    texto = ("18.1. Comete infração administrativa o fornecedor que cometer quaisquer das infrações previstas no art. 155 da Lei nº\n14.133, de 2021, quais sejam:\n\n18.1.1. Dar causa à inexecução;\n\n"
             "18.2. O fiscal verifica o disposto no item\n1\n\n18.3. Os limites valem para o gerenciador e para os\nAssinado por 2 pessoas: MARIA DA SILVA e JOSE DE SOUZA\nparticipantes.")
    assert paragrafos.paragrafos(texto) == [
        "18.1. Comete infração administrativa o fornecedor que cometer quaisquer das infrações previstas no art. 155 da Lei nº 14.133, de 2021, quais sejam:", "18.1.1. Dar causa à inexecução;",
        "18.2. O fiscal verifica o disposto no item 1", "18.3. Os limites valem para o gerenciador e para os participantes."]
    assert len(paragrafos.junta(paragrafos.pedacos(texto))) == len(paragrafos.pedacos(texto))       # o endereço que o roteiro usa não anda


@pytest.mark.parametrize("nome", FAMILIAS)
def test_nenhum_texto_padrao_sai_com_quebra(nome):
    """Todas as situações da compra que mudam o texto: registro de preços, garantia, mão de obra, consórcio, serviço contínuo, e o termo com e sem cada bloco."""
    campos, tipo = {c: "campo" for c in te.campos_citados(nome)}, edital.MINUTA if nome == "minuta_pregao" else edital.EDITAL
    base = 1 if tipo == edital.MINUTA else 2
    for rp, garantia, dedicacao, consorcio, continuado, com_bloco in itertools.product((False, True), repeat=6):
        fatos = {"rp": rp, "garantia_exigida": garantia, "dedicacao": dedicacao, "consorcio": consorcio, "continuado": continuado, "prorrogavel": continuado, "exclusivo": not garantia, "beneficio": True, "sem_contrato": rp and not garantia, "regime_do_termo": consorcio, "por_item": rp, "por_lote": not rp and garantia, "global": not rp and not garantia,
                 "cota": garantia, "material": dedicacao, "servico": not dedicacao, "tr_habilitacao": consorcio, "tr_reserva": continuado, "tr_recebimento": consorcio, "tr_atraso": continuado, "multa_propria": rp}
        blocos = {b: [(str(edital.NIVEL_DO_BLOCO[tipo].get(b, base)), "Frase do termo.")] if com_bloco else [] for b in [*leitura_do_termo.BLOCOS, "participacao"]}
        for p in te.montar(nome, fatos, campos, blocos, faltas={}):
            achadas = quebras_do_texto.achar(p.texto.split("\n\n"))
            assert not achadas, (nome, p.chave, [(porque, p.texto.split("\n\n")[n - 1][:120]) for n, porque in achadas])


def test_o_resto_de_tabela_do_termo_vira_a_linha_que_aponta_o_quadro():
    linhas = [("1", "A entrega é parcelada."), ("1", "Estrutura principal (palco, tendas,"), ("1", "32.220-000 O atendimento é na unidade."), ("1", "O prazo é de 10 dias.")]
    assert edital._sem_pedaco(linhas, "Veja o quadro.") == [("1", "A entrega é parcelada."), ("1", "Veja o quadro."), ("1", "O prazo é de 10 dias.")]


def test_o_documento_com_quebra_e_reprovado_com_a_parte_e_o_paragrafo():
    partes = [{"ordem": 19, "chave": "sancoes", "titulo": "Sanções", "texto": "19.1. As infrações do art. 155 da Lei nº 14.133/2021.\n\n19.2. , de 2021, quais sejam:", "quadros": []}]
    achada, *_ = edital_conferencia.quebras(partes)
    assert achada == {"ordem": 19, "titulo": "Sanções", "paragrafo": 2, "trecho": "19.2. , de 2021, quais sejam:", "porque": "começa por vírgula ou por outro sinal"}
