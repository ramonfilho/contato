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
    assert not [o["chave"] for o in regulado.do_objeto(compra(texto)) if o["chave"] not in ("medicamento",)]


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


TERMOS = [pesquisa.Termo("Betim", "Cada sessão terá duração de 30 minutos. NBR 10152. Laudo de ensaio."), pesquisa.Termo("Ibirité", "A sessão dura 30 minutos por pessoa, conforme a NBR 10152."),
          pesquisa.Termo("Sabará", "Sessões de 45 minutos.")]


def resposta(valores: list, peso: int = 3, simples: bool = False) -> str:
    return json.dumps({"simples": simples, "medidas": [{"item": 1, "nome": "minutos por sessão", "peso": peso, "pergunta": "Quantos minutos dura cada sessão?", "por_que": "O preço muda.", "valores": valores}]})


def test_a_sugestao_e_o_valor_de_mais_orgaos_e_so_vale_o_trecho_que_existe():
    lidos = [{"termo": 1, "valor": "30 minutos", "trecho": "sessão terá duração de 30 minutos"}, {"termo": 2, "valor": "30 minutos", "trecho": "sessão dura 30 minutos"},
             {"termo": 3, "valor": "90 minutos", "trecho": "sessões de 90 minutos"}]
    p = medidas.ler(resposta(lidos), TERMOS, compra("sessão"))
    q = medidas.perguntas(p)[0]
    assert (q["sugestao"], q["origem"]) == ("30 minutos", "o valor mais comum em 2 de 2 órgãos que compraram o mesmo")
    assert medidas.valendo(medidas.responder(p, {q["chave"]: "40 minutos"}))[0]["origem"] == medidas.DA_PESSOA
    assert medidas.valendo(p)[0]["vale"] == "30 minutos"


def test_o_que_um_orgao_so_pede_nao_vira_sugestao_nem_exigencia():
    p = medidas.ler(resposta([{"termo": 3, "valor": "45 minutos", "trecho": "sessões de 45 minutos"}]), TERMOS, compra("sessão"))
    assert medidas.perguntas(p)[0]["sugestao"] == ""
    assert medidas.avisos(p)
    assert [(x["o_que"], x["orgaos"]) for x in pesquisa.que_se_repetem(TERMOS)] == [("NBR 10152", 2)]


def test_compra_simples_nao_pergunta_e_ninguem_recebe_mais_de_tres():
    assert medidas.perguntas(medidas.ler(resposta([], simples=True), TERMOS, compra("caneta"))) == []
    assert medidas.perguntas(None) == []
    muitas = {"simples": False, "medidas": medidas.ler(resposta([]), TERMOS, compra("x"))["medidas"] * 5}
    assert len(medidas.perguntas(muitas)) == 3


def test_portal_e_modelo_fora_do_ar_nao_derrubam_a_pesquisa():
    def cai(*_):
        raise TimeoutError
    p = pesquisa.pesquisar(compra("sessão"), de_contagem=TERMOS, de_fora=cai, perguntar=cai)
    assert len(p["faltou"]) == 2
    assert medidas.perguntas(p) == []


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
    assert valor.TRES_EMPRESAS in valor.texto(compra("ração"))


def test_nao_pergunta_o_numero_que_o_pedido_ja_diz():
    d = json.loads(resposta([]))
    d["medidas"][0].update(nome="tamanho do botijão", pergunta="O botijão é de 13 kg ou de 45 kg?")
    assert medidas.ler(json.dumps(d), [], compra("recarga de gás em cilindro P-45"))["medidas"] == []


def test_a_quantidade_de_outra_prova_nao_vem_e_a_exigencia_repetida_sai():
    corrida = {**compra("organização de corrida de rua", "1", "evento"), "titulo": "Corrida de rua", "objeto": {"medidas": [
        {"nome": "medalhas de participação", "sugestao": "5000 medalhas", "resposta": "", "origem": "termo de outro município", "peso": 2, "por_que": ""}]}}
    d = pesquisa.fechar({"requisitos": [{"exigencia": "Medalhas", "medida": "1 por inscrito", "confere": "contagem", "origem": "x"}, {"exigencia": "medalhas", "medida": "2", "confere": "", "origem": "x"}]}, corrida)
    assert "5000 medalhas" not in json.dumps(d, ensure_ascii=False) and [r["medida"] for r in d["requisitos"] if r["exigencia"].lower() == "medalhas"] == ["1 por inscrito"]
