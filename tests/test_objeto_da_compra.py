"""O que o objeto exige, as perguntas do preço, a sobra de outra compra e o valor preliminar: sem rede, sem banco e sem modelo."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from contato import medidas_do_preco as medidas
from contato import objeto_regulado as regulado
from contato import pesquisa_do_objeto as pesquisa
from contato import sobra_de_outra_compra as sobra
from contato import valor_preliminar as valor
from contato import valores_do_objeto as valores

HOJE = dt.date(2026, 12, 27)


def compra(texto: str, quantidade: str = "10", unidade: str = "unidade", titulo: str = "") -> dict:
    return {"titulo": titulo or texto, "itens": [{"texto": texto, "quantidade": quantidade, "unidade": unidade}], "entrega": {}}


@pytest.mark.parametrize(("texto", "chave", "norma"), [
    ("ração seca para cães adultos", "racao", "Decreto 12.031/2024"), ("carne bovina moída para a merenda", "alimento", "Lei 1.283/1950"), ("clonazepam 2 mg, comprimido", "medicamento", "RDC 16/2014"),
    ("raticida em bloco parafinado", "saneante", "RDC 682/2022"), ("organização de corrida de rua", "prova_na_rua", "Lei 14.597/2023"), ("recarga de gás GLP P-45", "glp", "Resolução 958/2023"),
    ("vigilância armada, posto de 12 horas", "vigilancia", "Lei 14.967/2024"), ("transporte escolar na zona rural", "transporte_escolar", "Código de Trânsito"), ("link dedicado de internet", "telecom", "Lei 9.472/1997"),
    ("reforma da escola", "obra", "Lei 5.194/1966"), ("ensaio de proficiência", "proficiencia", "RDC 978/2025"), ("embarcação autônoma elétrica", "barco_autonomo", "NORMAM-205")])
def test_cada_objeto_tem_a_norma_dele(texto, chave, norma):
    c = compra(texto)
    assert [o["chave"] for o in regulado.do_objeto(c)] == [chave]
    assert any(x["norma"].startswith(norma) and x["endereco"].startswith("https://") for x in regulado.exigencias(c, HOJE))


@pytest.mark.parametrize("texto", ["cadeira de escritório", "geladeira para vacinas usada", "caderno de desenho", "capacitação de professores"])
def test_objeto_comum_nao_ganha_exigencia(texto):
    assert not regulado.exigencias(compra(texto))


def test_a_autorizacao_do_exercito_vale_pelo_dia_da_assinatura():
    c = compra("colete balístico nível III-A")
    assert any("Autorização do Exército" in x["exigencia"] for x in regulado.exigencias(c, HOJE))
    assert any("Comunicação" in x["exigencia"] for x in regulado.exigencias(c, dt.date(2026, 9, 1)))


def test_fechar_tira_o_registro_que_a_racao_nao_tem():
    d = regulado.fechar({"objeto": "Ração.", "requisitos": [
        {"exigencia": "registro", "medida": "registro em vigor no órgão que regula a alimentação animal, com o número impresso na embalagem", "confere": "rótulo", "origem": "x"},
        {"exigencia": "proteína", "medida": "no mínimo 21%", "confere": "rótulo", "origem": "x"}]}, compra("ração seca para cães adultos"), HOJE)
    ditas = [r["medida"] for r in d["requisitos"]]
    assert not any("impresso na embalagem" in x for x in ditas)
    assert "no mínimo 21%" in ditas
    assert any("Isento de Registro" in x for x in ditas)


def test_norma_revogada_vira_a_que_vale():
    assert regulado.trocar_norma("Conforme a Portaria nº 18 - D LOG, de 2006.") == "Conforme a Portaria COLOG 289/2026 do Exército."


MINUTOS = {"item": 1, "nome": "minutos por sessão", "peso": 3, "pergunta": "Quantos minutos dura cada sessão?", "por_que": "O preço muda com o tempo.", "so_dela": False,
           "procura": "sessão hidroginástica", "unidade": ["minutos", "hora"], "opcoes": []}
LINHAS = [valores.Linha("Betim", "Aula de hidroginástica, sessão com duração de 30 minutos"), valores.Linha("Ibirité", "hidroginástica: sessão de 30 (trinta) minutos, duas vezes por semana"),
          valores.Linha("Sabará", "sessão de hidroginástica de 50 minutos"), valores.Linha("Betim", "sessão de hidroginástica com 30 minutos"), valores.Linha("Lagoa", "o pedido chega em 30 dias")]


def modelo(medidas_: list, ditos: list = (), simples: bool = False):
    """O modelo de mentira: a primeira chamada diz as medidas, e a segunda, os valores."""
    vistas = []

    def perguntar(sistema: str, entrada: str) -> str:
        vistas.append(entrada)
        return json.dumps({"valores": list(ditos)} if sistema == medidas.SISTEMA_DOS_VALORES else {"simples": simples, "medidas": medidas_})
    perguntar.vistas = vistas
    return perguntar


def test_a_sugestao_sai_do_que_ja_esta_guardado_sem_ir_ao_portal():
    perguntar, pediram = modelo([MINUTOS], [{"medida": 1, "valor": "30 minutos", "linhas": [1, 2, 3, 4]}]), []
    p = pesquisa.pesquisar(compra("aula de hidroginástica"), de_contagem=[], do_que_temos=lambda textos: pediram.append(textos) or LINHAS, perguntar=perguntar)
    q = medidas.perguntas(p)[0]
    assert (q["sugestao"], q["origem"]) == ("30 minutos", "o valor mais comum em 2 de 3 órgãos que compraram o mesmo")       # Betim conta uma vez, e a linha de 50 minutos não diz 30
    assert pediram == [["aula de hidroginástica"], ["sessão hidroginástica"]] and "30 dias" not in perguntar.vistas[1]
    assert medidas.valendo(p) == [] and medidas.perguntas(p)[0]["sugestao"] == "30 minutos"          # sem confirmação, a sugestão fica só na página


def test_o_programa_confere_cada_linha_que_o_modelo_cita():
    um_so = [valores.Linha("Betim", "sessão de hidroginástica de 45 minutos"), *LINHAS]
    p = pesquisa.pesquisar(compra("aula de hidroginástica"), de_contagem=[], do_que_temos=lambda _: um_so, perguntar=modelo([MINUTOS], [{"medida": 1, "valor": "45 minutos", "linhas": [1, 2, 3, 4]}]))
    assert medidas.perguntas(p)[0]["sugestao"] == ""
    de_contagem = [pesquisa.Termo("Município de Contagem", "A sessão de hidroginástica dura 45 minutos.", contagem=True)]
    p = pesquisa.pesquisar(compra("aula de hidroginástica"), de_contagem=de_contagem, do_que_temos=lambda _: [], perguntar=modelo([MINUTOS], [{"medida": 1, "valor": "45 minutos", "linhas": [1]}]))
    assert medidas.perguntas(p)[0]["origem"] == "a compra anterior de Contagem deste objeto"


def test_o_dado_que_so_a_prefeitura_sabe_nao_vem_de_outro_orgao():
    dela, perguntar = {**MINUTOS, "so_dela": True}, modelo([{**MINUTOS, "so_dela": True}], [{"medida": 1, "valor": "30 minutos", "linhas": [1, 2]}])
    p = pesquisa.pesquisar(compra("aula de hidroginástica"), de_contagem=[], do_que_temos=lambda _: LINHAS, perguntar=perguntar)
    assert dela["so_dela"] and medidas.perguntas(p)[0]["sugestao"] == "" and len(perguntar.vistas) == 1 and not pesquisa.falta_sugestao(p)


def test_a_opcao_tambem_vira_sugestao():
    tipo = {**MINUTOS, "nome": "tipo de algicida", "pergunta": "O algicida é de choque ou de manutenção?", "procura": "algicida", "unidade": [], "opcoes": ["choque", "manutenção"]}
    linhas = [valores.Linha("a", "ALGICIDA para piscina, tipo: choque"), valores.Linha("b", "algicida de choque, 1 litro"), valores.Linha("c", "algicida manutenção")]
    p = pesquisa.pesquisar(compra("algicida para piscina"), de_contagem=[], do_que_temos=lambda _: linhas, perguntar=modelo([tipo], [{"medida": 1, "valor": "choque", "linhas": [1, 2, 3]}]))
    assert medidas.perguntas(p)[0]["sugestao"] == "choque"


def test_compra_simples_nao_pergunta_e_ninguem_recebe_mais_de_tres():
    p = pesquisa.pesquisar(compra("caneta azul"), de_contagem=[], do_que_temos=lambda _: [], perguntar=modelo([], simples=True))
    assert medidas.perguntas(p) == [] and medidas.avisos(p) == []
    cinco = [{**MINUTOS, "nome": f"medida {n}", "pergunta": f"Quanto é a {n}?"} for n in "abcde"]
    assert len(medidas.perguntas(medidas.ler(json.dumps({"medidas": cinco}), compra("aula")))) == 3


def test_a_fonte_e_o_modelo_fora_do_ar_nao_derrubam_a_pesquisa():
    def cai(*_a):
        raise ConnectionError
    p = pesquisa.pesquisar(compra("sessão"), de_contagem=[], do_que_temos=cai, perguntar=modelo([MINUTOS]))
    assert medidas.perguntas(p)[0]["sugestao"] == "" and "guardado não respondeu" in p["faltou"][0]
    p = pesquisa.pesquisar(compra("sessão"), de_contagem=[], do_que_temos=lambda _: LINHAS, perguntar=cai)
    assert medidas.perguntas(p) == [] and "modelo não respondeu" in p["faltou"][0]


COMPRAS = [{"chave": f"{n:014d}-1-000007/2026", "orgao": f"Cidade {n}", "uf": "MG", "municipio": f"Cidade {n}", "objeto": "Aulas de hidroginástica para idosos"} for n in range(1, 9)]


def test_o_portal_so_e_lido_fora_da_tela_uma_vez_e_o_que_ele_disse_fica_guardado():
    pedido, abertas, pausas = compra("aula de hidroginástica"), [], []
    p = pesquisa.pesquisar(pedido, de_contagem=[], do_que_temos=lambda _: [], perguntar=modelo([MINUTOS]))
    assert pesquisa.falta_sugestao(p)
    texto = "O professor dá a aula de hidroginástica.\nCada sessão de hidroginástica dura 30 minutos, com NBR 10152.\n"
    p2 = pesquisa.completar(p, pedido, compras=[{**COMPRAS[0], "municipio": "Contagem"}, *COMPRAS], texto=lambda chave, objeto: abertas.append(chave) or texto,
                            perguntar=modelo([], [{"medida": 1, "valor": "30 minutos", "linhas": [1, 2, 3, 4, 5]}]), dormir=pausas.append)
    assert len(abertas) == 5 and pausas == [3, 3, 3, 3] and medidas.perguntas(p2)[0]["sugestao"] == "30 minutos"
    assert p2["guardadas"][0]["endereco"] == "https://pncp.gov.br/app/editais/00000000000001/2026/7" and p2["repetidos"][0]["o_que"] == "NBR 10152"
    assert not pesquisa.falta_sugestao(p2) and pesquisa.completar(p2, pedido, compras=COMPRAS, texto=None, perguntar=None) == p2
    # a próxima compra do mesmo objeto lê dali
    seguinte = compra("aulas de hidroginástica na piscina")
    guardadas = pesquisa.do_mesmo_objeto(seguinte, [(compra("caneta azul"), p2), (pedido, p2)])
    p3 = pesquisa.pesquisar(seguinte, de_contagem=[], do_que_temos=lambda _: [], perguntar=modelo([MINUTOS], [{"medida": 1, "valor": "30 minutos", "linhas": [1, 2]}]), guardadas=guardadas)
    assert len(guardadas) == 5 and medidas.perguntas(p3)[0]["sugestao"] == "30 minutos" and not pesquisa.falta_sugestao(p3)
    assert pesquisa.do_mesmo_objeto(compra("caneta azul"), [(pedido, p2)]) == []


def test_o_portal_que_recusa_para_a_leitura():
    abertas = []

    def recusa(chave, _objeto):
        abertas.append(chave)
        raise ConnectionError
    pedido = compra("aula de hidroginástica")
    p = pesquisa.pesquisar(pedido, de_contagem=[], do_que_temos=lambda _: [], perguntar=modelo([MINUTOS]))
    assert pesquisa.completar(p, pedido, compras=COMPRAS, texto=recusa, perguntar=None, dormir=lambda _: None) == p and len(abertas) == 1


def test_a_leitura_que_volta_depois_nao_apaga_a_resposta_da_pessoa():
    p = medidas.ler(json.dumps({"medidas": [MINUTOS]}), compra("aula"))
    respondida = medidas.responder(p, {"i1_minutos_por_sessao": "40 minutos"})
    nova = {**p, "medidas": [{**p["medidas"][0], "sugestao": "30 minutos", "origem": "x"}]}
    assert medidas.valendo(pesquisa.juntar(nova, respondida))[0]["vale"] == "40 minutos" and pesquisa.juntar(nova, None) == nova


def test_nada_de_outra_compra_passa():
    velho = "O Município de Godoy Moreira realizou o KMON RIDE 2024 pelo processo 123/2024."
    assert sobra.sobras("A compra anterior deste serviço foi feita por credenciamento.", [velho], "plantão médico")
    assert sobra.sobras("O trajeto segue o KMON RIDE 2024.", [velho], "corrida de rua")
    assert sobra.sobras("Como no Município de Godoy Moreira.", [velho], "plantão")
    assert not sobra.sobras("O Município de Contagem paga em 30 dias.", [velho], "plantão")
    d = sobra.limpar({"solucao": "Uma prova na rua. Ela repete o KMON RIDE 2024.", "requisitos": []}, [velho], "corrida")
    assert d["solucao"] == "Uma prova na rua."


def test_a_conta_das_quantidades_e_o_valor_preliminar():
    assert "4 por dia, o que mantém 2 profissionais" in valor.contas(compra("plantão médico de 12 horas", "1460", "plantão"))[0]
    assert "200 por mês" in valor.contas(compra("ração", "2400", "quilograma"))[0]
    assert "40 unidades, a quantidade que a secretaria informou" in valor.contas(compra("exoesqueleto", "40"))[0]          # nenhum item fica sem conta
    c = compra("ração", "2400", "quilograma")
    item = {"unitario": 10.5, "total": 25200.0, "precos": 5, "menor": 9.0, "maior": 12.0, "de": "2026-02-01", "ate": "2026-11-30", "compras": []}
    c["preliminar"] = {"feita_em": "2026-12-27", "itens": [item], "total": 25200.0}
    assert "2.400 vezes R$ 10,50, igual a R$ 25.200,00" in valor.texto(c)
    assert valor.quadro(c)["linhas"] == [["1", "2.400", "R$ 10,50", "R$ 25.200,00", "5"]]
    assert valor.TRES_EMPRESAS in valor.texto(compra("ração"))          # sem a consulta de preços, o programa diz de onde o valor sai, e o modelo não escreve esta parte


def test_nao_pergunta_o_numero_que_o_pedido_ja_diz():
    d = {"medidas": [{**MINUTOS, "nome": "tamanho do botijão", "pergunta": "O botijão é de 13 kg ou de 45 kg?"}]}
    assert medidas.ler(json.dumps(d), compra("recarga de gás em cilindro P-45"))["medidas"] == []


def test_a_quantidade_de_outra_prova_nao_vem_e_a_exigencia_repetida_sai():
    corrida = {**compra("organização de corrida de rua", "1", "evento"), "titulo": "Corrida de rua", "objeto": {"medidas": [
        {"nome": "medalhas de participação", "sugestao": "5000 medalhas", "resposta": "", "origem": "termo de outro município", "peso": 2, "por_que": ""}]}}
    d = pesquisa.fechar({"requisitos": [{"exigencia": "Medalhas", "medida": "1 por inscrito", "confere": "contagem", "origem": "x"}, {"exigencia": "medalhas", "medida": "2", "confere": "", "origem": "x"}]}, corrida)
    assert "5000 medalhas" not in json.dumps(d, ensure_ascii=False) and [r["medida"] for r in d["requisitos"] if r["exigencia"].lower() == "medalhas"] == ["1 por inscrito"]


def test_a_pergunta_por_numero_que_o_pedido_diz_nao_sai():
    p = medidas.ler(json.dumps({"medidas": [{**MINUTOS, "pergunta": "São 44 horas por semana?"}, MINUTOS]}), compra("vigilante 44 horas"))
    assert [m["nome"] for m in p["medidas"]] == ["minutos por sessão"]


@pytest.mark.parametrize(("texto", "exigencia"), [
    ("capacete de segurança", "Certificado de Aprovação (CA)"), ("seguro da frota de veículos", "Autorização da seguradora"), ("gasolina comum", "Autorização da Agência Nacional do Petróleo"),
    ("manutenção de ar-condicionado", "Plano de Manutenção, Operação e Controle (PMOC)"), ("seringa descartável 5 ml", "Registro ou notificação na Anvisa"), ("notebook 14 polegadas", "Homologação da Anatel"),
    ("transporte escolar com condutor", "Tacógrafo no veículo"), ("cloro granulado para piscina", "Licença sanitária local"), ("dipirona 500 mg", "Teto de preço do medicamento"),
    ("medição de ruído nas salas", "Método de medição do ruído"), ("barco autônomo para a represa", "Centro de operação"), ("corrida de rua de 5 km", "Atendimento médico no evento")])
def test_as_exigencias_novas(texto, exigencia):
    assert exigencia in [x["exigencia"] for x in regulado.exigencias(compra(texto))]


@pytest.mark.parametrize("texto", ["curso de excel para servidores", "papel a4 75 g", "camiseta de malha", "serviço de limpeza predial", "mesa de escritório"])
def test_objeto_comum_diz_que_nao_ha_exigencia(texto):
    assert regulado.exigencias(compra(texto)) == [] and regulado.regras(compra(texto))["objeto_1"]["texto"].startswith("Nenhuma agência pede")


def test_a_tinta_da_impressora_e_o_seguro_que_nao_e_seguro_ficam_fora():
    assert regulado.exigencias(compra("tinta para impressora")) == [] and regulado.exigencias(compra("ambiente seguro para crianças")) == []
