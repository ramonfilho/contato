"""O texto padrão do edital: nada da compra âncora fica nele, todo item citado existe, e a numeração sai certa."""
from __future__ import annotations

import re

import pytest

from contato import redator_conferencia as conferencia
from contato import texto_do_edital as te
from contato.redator_ficha import TRIBUTOS_NO_PRECO
from scripts.edital import monta_textos, roteiros

FAMILIAS = sorted(p.stem for p in te.PASTA.glob("*.txt"))


def test_as_familias_que_o_edital_usa():
    assert set(FAMILIAS) >= {"pregao_licitacao", "pregao_saude", "concorrencia_obras", "minuta_pregao"}


@pytest.mark.parametrize("nome", FAMILIAS)
def test_nada_da_compra_ancora_ficou_no_texto_padrao(nome):
    texto = "\n".join(x.texto for s in te.familia(nome) for x in s.linhas)
    assert not re.search(r"(?i)equ[ií]deo|\bração\b|curral|caf[eé] mo[ií]do|limpeza destinad|bacia de deten|ferrugem|assinado por|informe o c[oó]digo", texto)
    assert not re.search(r"\b\d{3}\.\d{3}\.\d{3}-\d\d\b|R\$ ?\d", texto), "CPF ou valor de uma compra"
    assert not re.search(r"(?i)matr[ií]cula\s*(?:n?[º°o.:]*\s*)\d", texto), "matrícula de uma pessoa"
    assert not re.search(r"(?<![\d.])\d{1,3}/2026\b", texto), "número de processo de 2026"
    assert not re.search(r"(?i)\b(?:grijalva|karina|b[aá]rbara|fabiana|eust[aá]quio|leonan|matheus|mariana|andressa)\b", texto), "nome de quem assinou a compra âncora"
    assert not re.search(r"(?i)\b(?:no|do|ao) (?:neste|deste)", texto)


@pytest.mark.parametrize("nome", FAMILIAS)
def test_todo_item_citado_existe_no_mesmo_arquivo(nome):
    familia = te.familia(nome)
    nomes = {x.id for s in familia for x in s.linhas if x.id} | {s.chave for s in familia}
    citados = {c for s in familia for x in s.linhas for c in te._ITEM.findall(x.texto)}
    assert citados <= nomes, citados - nomes


def _arquivo(tmp_path, monkeypatch, texto):
    (tmp_path / "ensaio.txt").write_text(texto, encoding="utf-8")
    monkeypatch.setattr(te, "PASTA", tmp_path)
    te.familia.cache_clear()


def test_numera_escolhe_e_preenche(tmp_path, monkeypatch):
    _arquivo(tmp_path, monkeypatch, "# fonte\n== um | Primeira\n1|A compra de {objeto}.\n2#x|Dentro do item.\na|uma alínea;\na|outra.\n1?rp|Só no registro.\n"
                                    "== dois | Segunda | rp\n1|Some sem registro.\n== tres | Terceira\n1|Vale o item {item:x} da seção {secao:um}, e {prazo}.\n>|bloco\n1?!tem.bloco|Sem bloco.\n")
    partes = te.montar("ensaio", {"rp": False}, {"objeto": "ração"}, {"bloco": [("1", "Do termo.")]}, faltas={"prazo": "o prazo"}, primeira=2)
    assert [p.chave for p in partes] == ["um", "tres"]
    assert partes[0].texto == "2.1. A compra de ração.\n\n2.1.1. Dentro do item.\n\na) uma alínea;\n\nb) outra."
    assert partes[1].texto == "3.1. Vale o item 2.1.1 da seção 2, e [FALTA: o prazo].\n\n3.2. Do termo."
    assert partes[1].linhas[1] == ("3.2. Do termo.", False)
    assert [p.chave for p in te.montar("ensaio", {"rp": True}, {"objeto": "x", "prazo": "y"}, {"bloco": []}, faltas={})] == ["um", "dois", "tres"]
    te.familia.cache_clear()


def test_o_arquivo_fora_do_formato_e_recusado(tmp_path, monkeypatch):
    _arquivo(tmp_path, monkeypatch, "== um | Primeira\n1|{sem_nome}\n>|nao_existe\n")
    with pytest.raises(te.TextoInvalido, match="nao_existe"):
        te.montar("ensaio", {}, {"sem_nome": "x"}, {}, faltas={})
    with pytest.raises(te.TextoInvalido, match="sem_nome"):
        te.montar("ensaio", {}, {}, {"nao_existe": []}, faltas={})
    with pytest.raises(te.TextoInvalido, match="fora do formato"):
        te.ler_linha("9|texto")
    te.familia.cache_clear()


def test_o_que_o_leitor_do_pdf_deixou_nao_passa_da_conferencia_de_forma():
    for nome in FAMILIAS:
        for s in te.familia(nome):
            for x in s.linhas:
                sem_campos = te._CAMPO.sub("campo", te._ITEM.sub("1", x.texto)).replace("_", "")
                assert not [p for p in conferencia.problemas(sem_campos, conferencia.Fatos([sem_campos], 2026)) if p.tipo == "forma" and p.trecho != "XX"], (nome, s.chave, x.texto[:80])


def test_toda_frase_que_o_sistema_acrescentou_cita_a_regra():
    """A frase que não é da prefeitura diz o artigo. A que só entra quando o termo não diz pode mandar ler o termo ou o edital, porque não cria regra."""
    for nome, secao, frase, artigos in monta_textos.frases_do_sistema():
        assert artigos or secao == "quando o termo não diz" and re.search(r"Termo de Referência|Edital|[Nn]ão será admitida a subcontratação|não poderá ser objeto de cessão|podem ser somadas|condições de habilitação|reserva de cargos", frase), (nome, secao, frase)


def test_o_decreto_que_nao_e_de_contagem_nao_entra():
    texto = "\n".join(x.texto for nome in FAMILIAS for s in te.familia(nome) for x in s.linhas)
    assert "18.242" not in texto, "é o decreto do registro de preços de Belo Horizonte"
    assert not re.search(r"m[ée]todos do art\. 24 do Decreto Municipal nº 847", texto), "o art. 24 manda o contrato fixar o prazo e o método"


def test_nenhum_edital_pede_tributo_que_acabou_em_2027():
    """O PIS e a Cofins acabaram em 01/01/2027 (Emenda Constitucional 132/2023 e Lei Complementar 214/2025, art. 542). O termo de obra traz a mesma frase."""
    textos = [x.texto for nome in FAMILIAS for s in te.familia(nome) for x in s.linhas]
    assert not [x for x in textos if re.search(r"(?i)\b(pis|co-? ?fins)\b|10\.833|10\.637", x)]
    assert textos.count(TRIBUTOS_NO_PRECO) == 1 and "3|" + TRIBUTOS_NO_PRECO in roteiros.OBRAS["trocas"].values()
