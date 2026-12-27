"""As perguntas certas: a conta da quantidade, as entregas, o assunto obrigatório, a lista guardada por tipo de compra e a sugestão que só vale confirmada (27/12/2026)."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from contato import medidas_do_preco as medidas
from contato import perguntas_da_compra as p
from contato import pesquisa_do_objeto as pesquisa
from contato import redator

HOJE = dt.date(2026, 12, 27)
CAES = {"item": 1, "quem": "cães adultos", "cada_um": 0.3, "vezes_no_ano": 365, "como": "300 g por dia"}
TEOR = {"item": 1, "assunto": "material", "nome": "teor de proteína", "peso": 2, "pergunta": "Qual é o teor mínimo de proteína?", "por_que": "Mais proteína custa mais.", "so_dela": False, "sugestao": "mínimo de 22%",
        "procura": "ração proteína", "unidade": ["%"], "opcoes": []}


def compra(texto: str, quantidade: str = "2400", unidade: str = "quilograma", **mais) -> dict:
    return {"titulo": texto, "secretaria": "saude", "itens": [{"texto": texto, "quantidade": quantidade, "unidade": unidade}], "entrega": {"local": "Centro de Zoonoses"}, **mais}


def pesquisar(c: dict, resposta: dict, **mais) -> tuple[dict, list]:
    ouvidas: list = []

    def perguntar(sistema: str, entrada: str) -> str:
        ouvidas.append(entrada)
        return json.dumps(resposta if len(ouvidas) == 1 else {"valores": []}, ensure_ascii=False)
    return pesquisa.pesquisar(c, de_contagem=[], do_que_temos=lambda _: [], perguntar=perguntar, hoje=HOJE, **mais), ouvidas


RACAO = {"medidas": [TEOR], "consumo": [CAES], "validade": [{"item": 1, "meses": 12}]}


def test_a_conta_volta_da_quantidade_e_o_produto_que_vence_chega_em_partes():
    achada, _ = pesquisar(compra("ração seca para cães adultos"), RACAO)
    ditas = {q["chave"]: q["sugestao"] for q in medidas.perguntas(achada)}
    assert ditas[p.CONTA] == "22 cães adultos (300 g por dia cada um)" and ditas[p.NUMERO_DE_ENTREGAS] == "4 entregas, uma a cada 3 meses"


@pytest.mark.parametrize(("dita", "trecho"), [("22 cães adultos (300 g por dia cada um)", "são 2.409 quilograma. O pedido é de 2.400."), ("30 cães adultos (300 g por dia)", "são 3.285 quilograma. O pedido é de 2.400, e a diferença de 885"),
                                              ("22 cães, 300 g por dia", "Conta da quantidade, dita pela secretaria: 22 cães, 300 g por dia.")])
def test_a_resposta_da_secretaria_vira_a_conta_do_documento(dita, trecho):
    c = compra("ração seca para cães adultos")
    achada, _ = pesquisar(c, RACAO)
    c["objeto"] = medidas.responder(achada, {p.CONTA: dita, p.NUMERO_DE_ENTREGAS: "4 entregas, uma a cada 3 meses"})
    assert trecho in " ".join(redator.fatos_da_compra(c)) and p.na_compra(c)["entrega"]["entregas"].startswith("4 entregas")
    assert [r["exigencia"] for r in pesquisa.fechar({"requisitos": []}, c)["requisitos"] if "conta" in r["exigencia"].lower() or "entregas" in r["exigencia"]] == []


def test_a_sugestao_sem_confirmacao_nao_vira_exigencia_e_segura_o_documento():
    c = compra("ração seca para cães adultos")
    achada, _ = pesquisar(c, RACAO)
    assert medidas.valendo(achada) == [] and "22%" not in json.dumps(pesquisa.fechar({"requisitos": []}, {**c, "objeto": achada}), ensure_ascii=False) and "teor de proteína" in medidas.em_aberto(achada)
    todas = {q["chave"]: q["sugestao"] for q in [*medidas.perguntas(achada), *medidas.resto(achada)]}
    assert medidas.em_aberto(medidas.responder(achada, todas)) == [] and len(medidas.perguntas(achada)) <= 3


def test_passou_de_tres_o_que_mexe_menos_vai_para_a_lista():
    muitas = [{**TEOR, "nome": f"medida {x}", "pergunta": f"Qual é a medida {x}?", "peso": peso, "so_dela": True} for x, peso in (("a", 1), ("b", 3), ("c", 2), ("d", 3), ("e", 3))]
    achada, _ = pesquisar(compra("carrinho de gari", "40", "unidade"), {"medidas": muitas})
    assert [q["nome"][-1] for q in medidas.perguntas(achada)] == ["b", "d", "e"] and [q["nome"][-1] for q in medidas.resto(achada)] == ["c", "a"]


def test_a_compra_seguinte_do_mesmo_tipo_nao_chama_o_modelo_nem_leva_a_resposta_da_outra():
    primeira, _ = pesquisar(compra("ração seca para cães adultos"), RACAO)
    respondida = medidas.responder(primeira, {q["chave"]: "resposta de outra compra" for q in medidas.perguntas(primeira)})
    nova = compra("ração seca para cães", "1200")
    achada, ouvidas = pesquisar(nova, {}, lista=respondida["lista"])
    assert ouvidas == [] and "resposta de outra compra" not in json.dumps(achada, ensure_ascii=False) and medidas.perguntas(achada)[0]["sugestao"].startswith("11 cães adultos")
    for outra, dia in ((compra("ração úmida para gatos"), HOJE), (nova, HOJE + dt.timedelta(days=91))):
        assert p.reaproveitar(respondida["lista"], outra, medidas.VERSAO, dia) is None
    assert p.reaproveitar(respondida["lista"], nova, "outra instrução", HOJE) is None
    cadeira, elevador = ({"itens": [{"texto": f"manutenção preventiva e corretiva de {x}, com troca de peças"}]} for x in ("cadeira odontológica", "elevador de passageiros"))
    assert p._iguais(p.do_tipo(cadeira), p.do_tipo(elevador)) < p.MESMO_TIPO


def test_o_assunto_que_o_modelo_esqueceu_entra_e_a_marca_sai():
    limpeza = {**compra("posto de auxiliar de limpeza", "85", "posto"), "entrega": {"local": "escolas municipais"}}
    assert any("recesso" in q["pergunta"] for q in medidas.perguntas(pesquisar(limpeza, {"medidas": []})[0]))
    assert any("em cada escola" in q["pergunta"] for q in medidas.perguntas(pesquisar(compra("medição de ruído", "30", "escola"), {"medidas": []})[0]))
    lida = medidas.ler(json.dumps({"medidas": [{**TEOR, "nome": "camadas de Kevlar", "pergunta": "Quantas camadas de Kevlar?"}]}), compra("colete balístico", "60", "unidade"))
    assert "Kevlar" not in json.dumps(lida, ensure_ascii=False) and lida["medidas"][0]["nome"] == "camadas de aramida"


def test_o_que_o_pedido_ja_diz_sai_respondido_com_a_origem():
    m = {**medidas.ler(json.dumps({"medidas": [{**TEOR, "nome": "carga horária semanal", "unidade": ["horas"]}]}), compra("x"))["medidas"][0]}
    dita = p.preencher([m], compra("posto de limpeza com carga de 44 horas semanais", "85", "posto"))[0]
    assert (dita["resposta"], dita["origem"]) == ("44 horas semanais", "o pedido") and medidas.em_aberto({"medidas": [dita]}) == []


def test_o_que_esta_no_pedido_vence_a_conta():
    """27/12/2026: a sugestão do raticida dizia 625 porta-iscas, e o próprio pedido comprava 800."""
    compra = {"titulo": "Raticida", "itens": [{"texto": "raticida em bloco parafinado", "quantidade": "2000", "unidade": "quilograma"}, {"texto": "porta-isca com chave", "quantidade": "800", "unidade": "unidade"}]}
    q = p.da_quantidade([{"item": 1, "quem": "porta-iscas", "cada_um": 0.8, "vezes_no_ano": 4, "como": "800 g por porta-isca a cada 3 meses"}], compra)
    assert q["sugestao"] == "800 porta-iscas (como está no pedido, com 2,5 quilogramas para cada um no ano)" and "625" not in str(q) and q["origem"] == "conta do sistema, a partir de 2.000 quilogramas no ano"
    q = p.da_quantidade([{"item": 1, "quem": "piscinas", "cada_um": 1.5, "vezes_no_ano": 300, "como": "1,5 kg de cloro por dia"}], {"itens": [{"texto": "cloro", "quantidade": "1500", "unidade": "quilograma"}]})
    assert q["pergunta"] == "Quantas piscinas esta compra atende, e quanto cada uma usa?" and q["sugestao"] == "3 piscinas (1,5 kg de cloro por dia cada uma)"
