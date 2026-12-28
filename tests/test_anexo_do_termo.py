"""O termo aprovado vai inteiro como Anexo I, o edital e o contrato apontam o item dele, e a conferência procura cada campo da ficha no lugar em que ele tem de aparecer."""
from __future__ import annotations

from datetime import date

import pytest

from contato import anexo_do_termo as anexo
from contato import edital, edital_conferencia, ficha_do_termo, leitura_do_termo
from tests.test_edital import COMPRA, TERMO

HOJE = date(2027, 1, 4)


def _escreve(tipo: str, termo: list[dict], compra: dict, outro: list | None = None) -> edital.RedacaoDoEdital:
    r = edital.RedacaoDoEdital(tipo, compra, None, lambda p, e: None, termo=termo, hoje=HOJE, outro=outro or [])
    r.resumo = r.escrever()
    return r


def _dados(r: edital.RedacaoDoEdital) -> list[dict]:
    return [p.dados() | {"quadros": p.quadros} for p in r.partes]


def test_o_termo_vai_inteiro_e_letra_por_letra():
    r = _escreve(edital.EDITAL, TERMO, COMPRA)
    do_anexo = [p for p in r.partes if p.chave.startswith(anexo.PREFIXO)]
    assert [p.texto for p in do_anexo] == [p["texto"] for p in TERMO]
    assert do_anexo[1].titulo == "Anexo I, item 2: Execução do objeto"
    assert "item 2 (“Execução do objeto”) do Termo de Referência, Anexo I deste Edital" in next(p.texto for p in r.partes if p.chave == "execucao")


@pytest.mark.parametrize("estraga, o_que", [(lambda ps: [p for p in ps if p["chave"] != "anexo_i_02"], "o texto do Anexo I, item 2: Execução do objeto"),
                                            (lambda ps: [{**p, "texto": p["texto"].replace("item 2 (“Execução do objeto”)", "item 9 (“Execução do objeto”)")} for p in ps], "a remissão ao item 9 do termo")])
def test_anexo_faltando_e_remissao_errada_reprovam(estraga, o_que):
    ps = _dados(_escreve(edital.EDITAL, TERMO, COMPRA))
    assert not anexo.conferir(ps, TERMO, True)
    assert o_que in {e["o_que"] for e in anexo.conferir(estraga(ps), TERMO, True)}


def test_o_numero_do_item_e_o_que_o_termo_da_prefeitura_imprime():
    assert anexo.numero({"ordem": 4, "texto": "5.1 Condições\n\n5.1.1 O produto\n\n5.2 A entrega"}) == "5" and anexo.numero({"ordem": 4, "texto": "A entrega em 14.133/2021"}) == "4"


def test_valor_diferente_do_termo_e_gestor_que_sumiu_reprovam():
    termo = [*TERMO, {"ordem": 90, "chave": "valor_estimado", "titulo": "Estimativa do valor", "texto": "O custo estimado total da contratação é de R$ 378.018,56."},
             {"ordem": 91, "chave": "gestao_e_fiscalizacao", "titulo": "Gestor e fiscal", "texto": "A gestão será exercida pelo servidor Carlos Maximo – matrícula 132051.\n\nA fiscalização será exercida pela servidora Ana Souza, matrícula nº 103036."}]
    ficha = ficha_do_termo.do_termo(leitura_do_termo.pelo_programa(termo, COMPRA), COMPRA)
    assert ficha["regras"]["gestor"]["texto"] == "Carlos Maximo, matrícula 132051" and ficha["regras"]["fiscal"]["texto"] == "Ana Souza, matrícula 103036"
    ps = _dados(_escreve(edital.MINUTA, termo, COMPRA))
    achados = {d["o_que"] for d in edital_conferencia.fora_do_lugar(ficha, edital.MINUTA, ps)}
    assert "o valor estimado" in achados and "o gestor do contrato" not in achados
    sem_nome = [{**p, "texto": p["texto"].replace("Ana Souza", "a ser designado")} for p in ps]
    assert "o fiscal do contrato" in {d["o_que"] for d in edital_conferencia.fora_do_lugar(ficha, edital.MINUTA, sem_nome)}


def test_dois_prazos_no_termo_viram_um_no_edital():
    termo = [dict(p) for p in TERMO]
    termo[1] = {**termo[1], "texto": termo[1]["texto"] + "\n\nO produto recusado será trocado no prazo de 2 dias úteis.\n\nA substituição do item recusado será feita no prazo de 5 dias úteis."}
    texto = next(p.texto for p in _escreve(edital.EDITAL, termo, COMPRA).partes if p.chave == "execucao")
    assert "prevalece o prazo de 5 dias úteis" in texto


def test_o_limite_antigo_do_termo_perde_para_a_lei_do_dia_da_publicacao():
    termo = [*TERMO, {"ordem": 92, "chave": "participacao", "titulo": "Participação", "texto": "Não se aplica a participação exclusiva de microempresas, porque o valor supera o limite de R$ 80.000,00."}]
    compra = {**COMPRA, "itens": [{"id": 1, "texto": "Colete balístico", "quantidade": 60, "unidade": "unidade", "tipo": "material"}], "precos": {"total": 132000.0, "itens": [{"item_id": 1, "unitario": 2200.0, "total": 132000.0}]}}
    assert [p.regime for p in _escreve(edital.EDITAL, termo, compra).participacao()] == ["exclusivo"]
    velho = edital.RedacaoDoEdital(edital.EDITAL, compra, None, lambda p, e: None, termo=termo, hoje=date(2026, 12, 15))
    assert [p.regime for p in velho.participacao()] == ["cota"]          # negar a exclusividade não é negar a cota de 25% (LC 123, art. 48, III)
