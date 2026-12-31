"""Nenhum papel que se assina sai com campo por preencher: a página avisa antes, e o PDF só sai completo (28/12/2026).

O caso é o da prova no ar: a pessoa disse o dia da compra no Complete o pedido, e o PDF da requisição saiu com "Falta o prazo da compra"."""
from __future__ import annotations

import base64
import io
import re
import subprocess
import zipfile

import pytest

from contato import acesso_do_piloto as acesso
from contato import complemento_do_pedido, documento_em_pdf, requisicao_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_dotacao_da_compra import VELHA
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

# a mesma regra de tests/confere_pdf.py (ramo redator-novo-ajustes), que lê o PDF dos documentos escritos pelo redator
POR_PREENCHER = re.compile(r"\[(?:FALTA|a secretaria informa)|\bFalta (?:dizer|[ao]s?) ")
RESPOSTAS = {"motivo": {"motivo": "A unidade nova precisa de cadeiras.", "data": "2027-03-15", "prioridade": "alta", "vinculo": ""},
             "entrega": {"endereco": "Rua A, 10", "partes": 1, "cada_dias": 0, "prazo_dias": 15, "prazo_uteis": True},
             "plano": {"numero": 7, "ano": 2027, "classe": "CADEIRAS", "secretaria": "Saúde", "valor": 100}, "dotacao": {"codigo": VELHA}}


def responde(banco, usuario, compra, confirmado=True, **outras):  # noqa: F811
    with acesso.acao_do_usuario(banco, usuario) as a:
        for assunto, valor in {**RESPOSTAS, **outras}.items():
            complemento_do_pedido._gravar(a, usuario, compra, assunto, None, valor, [], "Escrito por quem fez o pedido.", confirmado=confirmado)


def baixa(site, pessoa, compra, tipo):  # noqa: F811
    return site.abre(pessoa, "/documento/baixar", f"processo={compra}&tipo={tipo}")


def texto_do_pdf(r) -> str:
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/pdf", r["headers"]
    return " ".join(subprocess.run(["pdftotext", "-layout", "-", "-"], input=base64.b64decode(r["body"]), capture_output=True, check=True).stdout.decode().split())


@pytest.fixture
def cadastro(banco, quem):  # noqa: F811
    """O cargo e a matrícula de quem abriu a compra, que o documento do pedido leva."""
    con = banco
    con.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE id = %s", (quem["saude"],))


def test_o_dia_dito_no_complete_o_pedido_sai_na_requisicao_e_no_pdf(com_precos, banco, quem, site, cadastro):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    ate_a_requisicao(quem, termo="A vigência do contrato é de 12 meses.", compra=compra)
    assert "Prazo: 15/03/2027." in documento(quem["saude"], compra)[1]["responsavel"]["texto"]
    for tipo in ("requisicao", "pedido", "mapa_de_precos"):
        lido = texto_do_pdf(baixa(site, "saude", compra, tipo))
        assert not POR_PREENCHER.search(lido), (tipo, POR_PREENCHER.search(lido))
        assert tipo != "requisicao" or "Prazo: 15/03/2027" in lido
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert 'id="falta-no-papel"' not in pagina and "Baixar em PDF" in pagina


def test_sem_a_resposta_a_pagina_avisa_e_o_papel_nao_sai(com_precos, banco, quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra, confirmado=False)
    ate_a_requisicao(quem, termo="A vigência do contrato é de 12 meses.", compra=compra)
    for tipo, falta in (("requisicao", "o prazo da compra"), ("pedido", "confirmar o motivo, a data e a prioridade")):
        r = baixa(site, "saude", compra, tipo)
        assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"tipo={tipo}#falta-no-papel"), tipo
        pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo={tipo}")
        aviso = pagina.split('id="falta-no-papel"')[1].split("</div></div>")[0]
        assert tipo != "requisicao" or "Corrija a parte de cada um" in aviso and "O PDF da requisição só sai com tudo preenchido" in pagina
        assert falta in aviso and "Preencher antes do PDF" in pagina and "Baixar em PDF" not in pagina, tipo
    # o botão de baixar todos deixa os dois de fora, e diz quais são
    assert "Ainda não sai em PDF, porque falta preencher:" in site.pagina("saude", "/compra", f"processo={compra}")
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True
    assert "O setor de compras devolve com o motivo, a secretaria preenche" in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert "Ainda não saem em PDF, porque falta preencher:" in site.pagina("saude", "/compra", f"processo={compra}")
    dentro = zipfile.ZipFile(io.BytesIO(base64.b64decode(baixa(site, "saude", compra, "todos")["body"]))).namelist()
    assert dentro and not [n for n in dentro if "Requisição" in n or "demanda" in n.lower()]


@pytest.mark.parametrize("dias,motivo,sai", [
    ({"requisicao": "2027-01-10", "pedido": "2027-02-10"}, True, "10/01/2027"), ({"pedido": "2027-02-10"}, True, "10/02/2027"), ({"edital": "2027-05-01"}, True, "15/03/2027"),
    ({"edital": "2027-05-01"}, False, "01/05/2027"), ({}, True, "15/03/2027"), ({}, False, "[FALTA: o prazo da compra]")])
def test_qual_dia_vai_na_requisicao(dias, motivo, sai):
    compra = {"campos": {e: {"prazo": d} for e, d in dias.items()}, "processo": {"aberta_pelo_central": False, "aberta_por": "Ana"}, "pedido": {"motivo": {**RESPOSTAS["motivo"], "confirmado": motivo}}}
    assert f"Prazo: {sai}." in requisicao_da_compra._responsavel_e_prazo(compra)


@pytest.mark.parametrize("tipo", documento_em_pdf.SO_COMPLETO)
def test_o_gerador_recusa_o_papel_incompleto(tipo):
    partes = [{"ordem": 1, "titulo": "A", "texto": "Prazo: [FALTA: o prazo da compra].", "quadros": []}, {"ordem": 2, "titulo": "B", "texto": "", "quadros": [{"titulo": "", "cabeca": ["x"], "linhas": [["[FALTA: o preço]"]]}]}]
    with pytest.raises(documento_em_pdf.FaltaPreencher) as erro:
        documento_em_pdf._monta({"processo": {"referencia": "P-1"}}, tipo, partes, prefeitura="x", agora=None)
    assert erro.value.campos == ["o prazo da compra", "o preço"]
