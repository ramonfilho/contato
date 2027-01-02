"""O papel que se assina espera o campo que alguém ainda pode preencher, e a página avisa antes (28/12/2026). Depois que o texto não muda mais, ele sai com a falta marcada (31/12/2026).

O caso é o da prova no ar: a pessoa disse o dia da compra no Complete o pedido, e o PDF da requisição saiu com "Falta o prazo da compra"."""
from __future__ import annotations

import base64
import io
import json
import re
import zipfile

import pytest

from contato import acesso_do_piloto as acesso
from contato import complemento_do_pedido, db, documento_em_pdf, requisicao_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_dotacao_da_compra import VELHA, texto_do_pdf
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

# a mesma regra de tests/confere_pdf.py (ramo redator-novo-ajustes), que lê o PDF dos documentos escritos pelo redator
POR_PREENCHER = re.compile(r"\[(?:FALTA|a secretaria informa)|\bFalta (?:dizer|[ao]s?) ")
RESPOSTAS = {"motivo": {"motivo": "A unidade nova precisa de cadeiras.", "data": "2027-03-15", "prioridade": "alta", "vinculo": ""},
             "entrega": {"endereco": "Rua A, 10", "partes": 1, "cada_dias": 0, "prazo_dias": 15, "prazo_uteis": True},
             "plano": {"no_plano": True}, "dotacao": {"codigo": VELHA}}


def responde(banco, usuario, compra, confirmado=True, **outras):  # noqa: F811
    with acesso.acao_do_usuario(banco, usuario) as a:
        for assunto, valor in {**RESPOSTAS, **outras}.items():
            complemento_do_pedido._gravar(a, usuario, compra, assunto, None, valor, [], "Escrito por quem fez o pedido.", confirmado=confirmado)


def baixa(site, pessoa, compra, tipo):  # noqa: F811
    return site.abre(pessoa, "/documento/baixar", f"processo={compra}&tipo={tipo}")


def no_pdf(r) -> str:
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/pdf", r["headers"]
    return texto_do_pdf(base64.b64decode(r["body"]))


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
        lido = no_pdf(baixa(site, "saude", compra, tipo))
        assert not POR_PREENCHER.search(lido), (tipo, POR_PREENCHER.search(lido))
        assert tipo != "requisicao" or "Prazo: 15/03/2027" in lido
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert 'id="falta-no-papel"' not in pagina and "Baixar em PDF" in pagina


def test_sem_a_resposta_a_pagina_avisa_e_o_papel_nao_sai(com_precos, banco, quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra, confirmado=False)
    ate_a_requisicao(quem, termo="A vigência do contrato é de 12 meses.", compra=compra)
    for tipo, falta in (("requisicao", "o prazo da compra"), ("pedido", "confirmar o motivo e a data")):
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


def test_o_clique_no_botao_recebe_o_que_falta_e_nunca_uma_pagina(banco, quem, site, cadastro):  # noqa: F811
    """O clique pede com na_tela=1. Em 02/01/2027 ele recebia a página do pedido, salvava completar.html e dizia PDF baixado."""
    compra = abrir(quem["saude"])
    recusa = baixa(site, "saude", compra, "pedido&na_tela=1")
    dito = json.loads(recusa["body"])
    assert recusa["statusCode"] == 409 and "Falta preencher: Por que a secretaria precisa" in dito["aviso"] and dito["link"][0] == "Completar o pedido" and dito["link"][1].endswith("#primeiro-vazio")
    assert "modelo" not in dito["aviso"].lower()
    for tipo in ("mapa_de_precos", "todos", "termo_de_referencia", "requisicao"):
        r = baixa(site, "saude", compra, f"{tipo}&na_tela=1")
        assert r["statusCode"] == 409 and json.loads(r["body"])["aviso"], tipo
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "#primeiro-vazio" in pagina and "Baixar em PDF" not in pagina
    responde(banco, quem["saude"], compra)
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "Baixar em PDF" in pagina and 'data-ui-baixa="pdf"' in pagina
    assert not POR_PREENCHER.search(no_pdf(baixa(site, "saude", compra, "pedido&na_tela=1")))


@pytest.mark.parametrize("etapa,segura", [("estudo-tecnico", True), ("pesquisa-de-precos", False), ("edital", False)])
def test_os_tamanhos_por_confirmar_so_seguram_o_pdf_enquanto_a_pagina_os_pergunta(etapa, segura):
    compra = {"processo": {"referencia": "P-1", "etapa": etapa, "aberto_por": 1}, "pessoas": {"1": {"nome": "Ana", "cargo": "Gerente", "matricula": "1"}}, "campos": {}, "falta_no_pedido": []}
    partes = [{"ordem": 6, "titulo": "Entrega", "texto": f"P: 20. [FALTA: {complemento_do_pedido.CONFIRMAR['variacao']}]", "quadros": []}]
    assert bool(documento_em_pdf.o_que_segura(compra, "pedido", partes)) is segura


@pytest.mark.parametrize("dias,motivo,sai", [
    ({"requisicao": "2027-01-10", "pedido": "2027-02-10"}, True, "10/01/2027"), ({"pedido": "2027-02-10"}, True, "10/02/2027"), ({"edital": "2027-05-01"}, True, "15/03/2027"),
    ({"edital": "2027-05-01"}, False, "01/05/2027"), ({}, True, "15/03/2027"), ({}, False, "[FALTA: o prazo da compra]")])
def test_qual_dia_vai_na_requisicao(dias, motivo, sai):
    compra = {"campos": {e: {"prazo": d} for e, d in dias.items()}, "processo": {"aberta_pelo_central": False, "aberta_por": "Ana"}, "pedido": {"motivo": {**RESPOSTAS["motivo"], "confirmado": motivo}}}
    assert f"Prazo: {sai}." in requisicao_da_compra._responsavel_e_prazo(compra)


@pytest.mark.parametrize("tipo", documento_em_pdf.SO_COMPLETO)
def test_o_gerador_recusa_o_papel_incompleto(tipo):
    compra = {"processo": {"referencia": "P-1", "etapa": "estudo-tecnico"}, "documentos": {}, "modelo": None}
    partes = [{"ordem": 1, "titulo": "A", "texto": "Prazo: [FALTA: o prazo da compra].", "quadros": []}, {"ordem": 2, "titulo": "B", "texto": "", "quadros": [{"titulo": "", "cabeca": ["x"], "linhas": [["[FALTA: o preço]"]]}]}]
    with pytest.raises(documento_em_pdf.FaltaPreencher) as erro:
        documento_em_pdf._monta(compra, tipo, partes, prefeitura="x", agora=None)
    assert erro.value.campos == ["o prazo da compra", "o preço"]


def aviso_da_falta(site, pessoa, compra, tipo):  # noqa: F811
    pagina = site.pagina(pessoa, "/documento", f"processo={compra}&tipo={tipo}")
    return pagina, pagina.split('id="falta-no-papel"')[1].split("</div></div>")[0]


def test_a_requisicao_aprovada_com_falta_sai_marcada_para_a_ccoaf(com_precos, banco, quem, site, cadastro):  # noqa: F811
    """O termo não diz a vigência, e a requisição foi aprovada assim. Ninguém mais escreve nela, e a CCOAF precisa do papel para responder."""
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    ate_a_requisicao(quem, termo="As cadeiras são entregues no posto.", compra=compra)
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True
    assert baixa(site, "central", compra, "requisicao")["statusCode"] == 303, "o setor de compras ainda pode devolver, e a secretaria preenche"
    assert andar(quem["central"], compra, "requisicao", "aprovou", "compras")["feito"] is True
    for pessoa in ("central", "saude"):
        assert "Falta o prazo do contrato" in no_pdf(baixa(site, pessoa, compra, "requisicao"))
        pagina, aviso = aviso_da_falta(site, pessoa, compra, "requisicao")
        assert "O PDF sai com a falta marcada" in aviso and "o prazo do contrato" in aviso and "Baixar em PDF" in pagina and "Preencher antes do PDF" not in pagina
    dentro = zipfile.ZipFile(io.BytesIO(base64.b64decode(baixa(site, "central", compra, "todos")["body"]))).namelist()
    assert any("Requisição" in n for n in dentro)
    # a CCOAF disse não: a secretaria escreve de novo, e o papel volta a esperar por ela
    assert liberar(quem, compra, "orcamento", "nao_ha_dinheiro", motivo="Falta o prazo.", numero="12/2026")["feito"] is True
    assert baixa(site, "saude", compra, "requisicao")["statusCode"] == 303


def test_o_pedido_sem_resposta_sai_marcado_depois_da_pesquisa_e_so_espera_o_cadastro(com_precos, banco, quem, site):  # noqa: F811
    """Os dados do pedido não mudam depois da pesquisa de preços. O cargo e a matrícula ainda se preenchem na tela Usuários, e só eles seguram o papel."""
    compra = abrir(quem["saude"])
    assert baixa(site, "saude", compra, "pedido")["statusCode"] == 303 and "Responda no Complete o pedido" in aviso_da_falta(site, "saude", compra, "pedido")[1]
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=compra)
    assert baixa(site, "saude", compra, "pedido")["statusCode"] == 303
    aviso = aviso_da_falta(site, "saude", compra, "pedido")[1]
    assert "Quem cuida dos acessos preenche na tela Usuários" in aviso and "completar o pedido" in aviso.split("isto sai marcado no papel")[1]
    banco.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE id = %s", (quem["saude"],))
    assert "Falta completar o pedido" in no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "O PDF sai com a falta marcada" in aviso_da_falta(site, "saude", compra, "pedido")[1]


def test_a_conta_apagada_nao_prende_o_documento_do_pedido(com_precos, banco, quem, site):  # noqa: F811
    """A conta apagada não volta à tela Usuários, e ninguém consegue pôr o cargo e a matrícula dela."""
    compra = ate_a_requisicao(quem, termo="A vigência é de 12 meses.")
    banco.execute("SELECT apagar_conta(%s, %s)", (quem["saude"], db.agora_iso()))
    lido = no_pdf(baixa(site, "central", compra, "pedido"))
    assert "Falta o cargo e a matrícula" in lido and "tela Usuários" not in lido
