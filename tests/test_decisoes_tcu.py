"""Testes do leitor do Informativo de Licitações e Contratos do TCU, numa amostra pequena (sem rede)."""
import json

import pytest

from contato import decisoes_tcu as t

CABECALHO = '"KEY"|"TITULO"|"COLEGIADO"|"TEXTOACORDAO"|"ENUNCIADO"|"NUMERO"|"TEXTOINFO"\n'
AMOSTRA = CABECALHO + "\n".join([
    '"INFORMATIVO-LC-1-0"|"Informativo de Licitações e Contratos 536/2026"|"Plenário"|"<acordao_decisao_tcu colegiado=""Plenário"" numero=""2518"" ano=""2026"" >Acórdão 2518/2026 Plenário</acordao_decisao_tcu>, Representação, Relator X"|"É irregular a exclusão de licitante só por atraso no prêmio, conforme os arts. 58, § 4º, e 96 da Lei 14.133/2021. Segunda frase."|"536"|"texto do item"',
    '"INFORMATIVO-LC-2-0"|"Informativo de Licitações e Contratos 400/2023"|"Plenário"|"<acordao_decisao_tcu colegiado=""Plenário"" numero=""1"" ano=""2023"" >Acórdão 1/2023 Plenário</acordao_decisao_tcu>, Representação, Relator X"|"É irregular algo antigo."|"400"|"x"',
    '"INFORMATIVO-LC-3-0"|"Informativo de Licitações e Contratos 300/2024"|"Plenário"|""|"É regular a exigência de ISO."|"300"|"y"',
]) + "\n"


def test_le_itens_fica_com_o_ano_minimo_e_tira_o_acordao():
    itens = t.le_itens(AMOSTRA, 2024)
    assert [i["key"] for i in itens] == ["INFORMATIVO-LC-1-0", "INFORMATIVO-LC-3-0"]
    assert itens[0]["acordao"] == "2518/2026" and itens[0]["colegiado"] == "Plenário" and itens[0]["natureza"] == "Representação"
    assert itens[1]["acordao"] == ""


def test_linha_com_causa_traz_trecho_literal_e_artigo():
    i = t.le_itens(AMOSTRA, 2024)[0]
    l = t.linha_do_item(i, {"grupo": "com_causa", "causa_id": "julgamento_habilitacao_desclassificacao", "causa": "Licitante excluído", "documento": "proposta"})
    assert l["trecho"] in i["enunciado"] and l["trecho"].endswith("2021.")
    assert l["numero"] == "Acórdão 2518/2026 Plenário" and l["data"] == "2026" and l["tribunal"] == "TCU"
    assert l["artigo"].startswith("arts. 58")
    assert l["como_causa"] == "leitura" and l["causas"] == ["julgamento_habilitacao_desclassificacao"]


def test_linha_sem_causa_nao_leva_causa_nem_como_causa():
    i = t.le_itens(AMOSTRA, 2024)[1]
    l = t.linha_do_item(i, {"grupo": "improcedente"})
    assert l["causa"] == "" and l["como_causa"] == "" and l["link"] == t.LINK_DO_CSV
    assert l["numero"].startswith("Informativo LC 300/2024") and "não traz o acórdão" in l["decisao"]


def test_grupo_fora_da_lista_e_recusado():
    i = t.le_itens(AMOSTRA, 2024)[0]
    with pytest.raises(ValueError):
        t.linha_do_item(i, {"grupo": "a_ler"})


def test_item_sem_leitura_fica_de_fora_e_e_contado(tmp_path):
    itens = t.le_itens(AMOSTRA, 2024)
    linhas, sem = t.monta_linhas(itens, {"INFORMATIVO-LC-3-0": {"grupo": "sem_causa_escrita"}})
    assert len(linhas) == 1 and sem == ["INFORMATIVO-LC-1-0"]


def test_linha_do_tcu_passa_na_conferencia_do_banco():
    from contato import decisoes_no_banco as b
    i = t.le_itens(AMOSTRA, 2024)[0]
    l = t.linha_do_item(i, {"grupo": "com_causa", "causa_id": "x", "causa": "c", "documento": "d"})
    assert b.conferir_linha(l, "teste")["tribunal"] == "TCU"


def test_linha_de_comando(tmp_path):
    csv_ = tmp_path / "i.csv"; csv_.write_text(AMOSTRA, encoding="utf-8")
    lei = tmp_path / "l.jsonl"; lei.write_text(json.dumps({"key": "INFORMATIVO-LC-1-0", "grupo": "sem_causa_escrita"}) + "\n", encoding="utf-8")
    saida = tmp_path / "s.jsonl"
    assert t.main(["separar", "--csv", str(csv_), "--leituras", str(lei), "--saida", str(saida)]) == 0
    assert len(saida.read_text(encoding="utf-8").splitlines()) == 1


def test_primeira_frase_longa_nao_e_cortada():
    frase = "O gestor deve " + "justificar a escolha com estudo técnico e pesquisa de preços " * 8 + "antes da contratação."
    assert len(frase) > 280
    assert t.primeira_frase(frase + " Segunda frase.") == frase
