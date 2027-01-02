"""O papel que se assina espera o campo que alguém ainda pode preencher, e a página avisa antes (28/12/2026). Depois que o texto não muda mais, ele sai com a falta marcada (31/12/2026).

O caso é o da prova no ar: a pessoa disse o dia da compra no Complete o pedido, e o PDF da requisição saiu com "Falta o prazo da compra"."""
from __future__ import annotations

import base64
import html
import io
import json
import re
import zipfile

import pytest

from contato import acesso_do_piloto as acesso
from contato import complemento_do_pedido, db, documento_em_pdf, requisicao_da_compra, tela_da_compra
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_dotacao_da_compra import VELHA, texto_do_pdf
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_a_requisicao, com_precos, documento, liberar  # noqa: F401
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
    r = baixa(site, "saude", compra, "requisicao")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("tipo=requisicao#falta-no-papel")
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    aviso = pagina.split('id="falta-no-papel"')[1].split("</div></div>")[0]
    assert "Corrija a parte de cada um" in aviso and "O PDF da requisição só sai com tudo preenchido" in pagina
    assert "o prazo da compra" in aviso and "Preencher antes do PDF" in pagina and "Baixar em PDF" not in pagina
    # o documento do pedido é a própria página do pedido, e o PDF leva ao primeiro campo vazio dela
    r = baixa(site, "saude", compra, "pedido")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/completar?processo={compra}#primeiro-vazio")
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "data-atencao>" in pagina and "Completar o pedido</a>" in pagina and "Baixar em PDF" not in pagina
    assert "Falta preencher: Quem pede, Por que a secretaria precisa, Data" in json.loads(baixa(site, "saude", compra, "pedido&na_tela=1")["body"])["aviso"]
    # o botão de baixar todos deixa os dois de fora, e diz quais são. Ele fica no painel Documentos da lista Compras
    documentos = lambda: site.pagina("saude", "/compras", f"processo={compra}&painel=documentos")  # noqa: E731
    assert "Ainda não sai em PDF, porque falta preencher:" in documentos()
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True
    assert "O setor de compras devolve com o motivo, a secretaria preenche" in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert "Ainda não saem em PDF, porque falta preencher:" in documentos()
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


@pytest.mark.parametrize("parada", ["estudo-tecnico", "termo-de-referencia", "edital"])
def test_depois_da_etapa_1_o_botao_e_continuar_a_compra_e_a_atencao_so_vem_com_campo_vazio(banco, quem, site, cadastro, parada):  # noqa: F811
    """A página leva aonde o botão da lista Compras leva (Ramon, 02/01/2027)."""
    compra = abrir(quem["saude"])
    assert "Avançar para a próxima etapa" in site.pagina("saude", "/completar", f"processo={compra}")
    ate(quem["saude"], quem["central"], compra, parada)
    vazio, _ = site.pagina("saude", "/completar", f"processo={compra}"), responde(banco, quem["saude"], compra)
    cheio = site.pagina("saude", "/completar", f"processo={compra}")
    for pagina in (vazio, cheio):
        assert ">Continuar a compra</button>" in pagina and "Avançar para a próxima etapa" not in pagina
    assert 'data-atencao>' in vazio and 'data-atencao hidden>' in cheio
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    destino = html.unescape(tela_da_compra.continuar_a_compra("", {"usuario": {"id": quem["saude"], "papel": "secretaria"}}, lida))
    assert destino in html.unescape(site.pagina("saude", "/compras"))


@pytest.mark.parametrize("parada,cita", [("termo-de-referencia", True), ("edital", False)])
def test_a_pergunta_so_cita_a_verba_vazia_onde_ela_se_preenche(banco, quem, cadastro, parada, cita):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        complemento_do_pedido._gravar(a, quem["saude"], compra, "dotacao", None, {"seguiu": True}, [], "Escrito por quem fez o pedido.", confirmado=False)
    ate(quem["saude"], quem["central"], compra, parada)
    envia = lambda endereco: certo("complemento.trocar_endereco", usuario_id=quem["saude"], processo_id=compra, endereco=endereco, motivo=RESPOSTAS["motivo"], seguir=False)  # noqa: E731
    assert envia("").get("faltam") == (["endereco", "verba"] if cita else ["endereco"])
    assert envia("Rua B, 20").get("faltam") == (["verba"] if cita else None)


def test_o_completar_o_pedido_some_quando_so_falta_a_verba_de_outra_pessoa(banco, quem, site, cadastro):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        complemento_do_pedido._gravar(a, quem["saude"], compra, "dotacao", None, {"seguiu": True}, [], "Escrito por quem fez o pedido.", confirmado=False)
    ate(quem["saude"], quem["central"], compra, "edital")
    onde = [("/completar", f"processo={compra}"), ("/compras", f"processo={compra}&painel=etapas"), ("/compras", f"processo={compra}&painel=documentos")]
    assert all("#primeiro-vazio" not in site.pagina("saude", *o) for o in onde)
    assert "Falta preencher: Verba." in site.pagina("saude", *onde[0])
    assert json.loads(baixa(site, "saude", compra, "pedido&na_tela=1")["body"])["link"][0] == "Ver o pedido"
    assert all("#primeiro-vazio" in site.pagina("central", *o) for o in onde[:2])          # no edital, quem escolhe é o setor de compras


def _com_camisetas(quem):  # noqa: F811
    """Um pedido de 40 camisetas, com o que a pessoa enviou na página dele."""
    compra = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "40", "texto": "camiseta de malha", "unidade": "unidade"}])["id"]
    certo("compra.mudar_a_forma", usuario_id=quem["saude"], processo_id=compra, forma="licitacao")
    [v] = certo("complemento.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["variacoes"]
    return compra, v


def _envia(quem, compra, variacao, seguir):  # noqa: F811
    return certo("complemento.confirmar", usuario_id=quem["saude"], processo_id=compra, motivo={"motivo": "A unidade nova precisa de camisetas.", "data": "2027-05-10"},
                 entrega={"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False}, variacoes=[variacao], plano={"no_plano": True}, dotacao={"codigo": VELHA}, seguir=seguir)


def test_os_tamanhos_se_confirmam_na_pagina_e_entram_na_pergunta_do_avancar(banco, quem, site, cadastro):  # noqa: F811
    compra, v = _com_camisetas(quem)
    dela = {"item_id": v["item_id"], "nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}, {"nome": "M", "quantidade": "30"}]}
    assert "Confirmo estes tamanhos" in site.pagina("saude", "/completar", f"processo={compra}")
    assert _envia(quem, compra, {**dela, "confirmado": False}, False) == {"feito": False, "faltam": ["tamanhos"]}
    assert _envia(quem, compra, {**dela, "confirmado": False}, True)["feito"] is True
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["falta_no_pedido"] == ["tamanhos"]
    assert "Falta preencher: Tamanhos." in json.loads(baixa(site, "saude", compra, "pedido&na_tela=1")["body"])["aviso"]
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["falta_no_pedido"] == []
    papel = no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "Tamanhos informados pela secretaria" in papel and "10 de tamanho P e 30 de tamanho M" in papel and not POR_PREENCHER.search(papel)


def test_a_sugestao_de_tamanhos_em_que_ninguem_mexeu_nao_vira_informacao_da_secretaria(banco, quem, site, cadastro):  # noqa: F811
    compra, v = _com_camisetas(quem)
    assert _envia(quem, compra, {"item_id": v["item_id"], "nome": v["nome"], "partes": v["partes"], "confirmado": False}, True)["feito"] is True
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    papel = no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "informados pela secretaria" not in papel and not POR_PREENCHER.search(papel)


def _edita(quem, compra, v, quantidade):  # noqa: F811
    trocas = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["trocas"]
    assert certo("compra.trocar_item", usuario_id=quem["saude"], processo_id=compra, visto=trocas[-1]["id"] if trocas else 0,
                 itens=[{"item_id": v["item_id"], "tipo": None, "codigo": None, "quantidade": quantidade, "texto": "camiseta de malha", "unidade": "unidade"}])["trocou"] == 1
    return certo("complemento.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["variacoes"][0]


def test_mudar_a_quantidade_refaz_a_sugestao_dos_tamanhos_e_pede_o_clique_de_novo(banco, quem, site, cadastro):  # noqa: F811
    """Compra 754, no site, em 02/01/2027: de 100 para 130, os tamanhos ficavam com a soma velha."""
    compra, v = _com_camisetas(quem)
    assert _envia(quem, compra, {"item_id": v["item_id"], "nome": v["nome"], "partes": v["partes"], "confirmado": True}, False)["feito"] is True
    for quantidade in ("130", "90"):
        nova = _edita(quem, compra, v, quantidade)
        assert sum(int(p["quantidade"]) for p in nova["partes"]) == int(quantidade) and nova["confirmado"] is False and "nao_fecha" not in nova


def test_os_numeros_que_a_pessoa_escreveu_ficam_e_a_soma_velha_nao_prende_nem_vai_a_documento(banco, quem, site, cadastro):  # noqa: F811
    compra, v = _com_camisetas(quem)
    dela = {"item_id": v["item_id"], "nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}, {"nome": "M", "quantidade": "30"}]}
    assert _envia(quem, compra, {**dela, "confirmado": True}, False)["feito"] is True
    nova = _edita(quem, compra, v, "130")
    assert nova["partes"] == dela["partes"] and nova["confirmado"] is False and nova["nao_fecha"] is True
    assert _envia(quem, compra, {**dela, "confirmado": False}, False) == {"feito": False, "faltam": ["tamanhos"]}
    assert "deu 40, e o pedido é de 130" in _envia(quem, compra, {**dela, "confirmado": True}, False)["recusado"]
    for confirmado in (False, True):
        assert _envia(quem, compra, {**dela, "confirmado": confirmado}, True)["feito"] is True
        lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
        assert lida["falta_no_pedido"] == ["tamanhos"] and "10 de tamanho P" not in json.dumps(lida["pedido"], ensure_ascii=False)
    assert "Falta preencher: Tamanhos." in json.loads(baixa(site, "saude", compra, "pedido&na_tela=1")["body"])["aviso"]
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    papel = no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "130" in papel and "tamanho P" not in papel


@pytest.mark.parametrize("erro,falta,volta", [
    ({"motivo": {"motivo": "A unidade nova precisa de camisetas.", "data": "2020-01-02"}}, ["data"], {"data": "2020-01-02"}),
    ({"entrega": {"endereco": "Rua", "partes": "1", "prazo_dias": "15", "prazo_uteis": False}}, ["endereco"], {"endereco": "Rua"}),
    ({"entrega": {"endereco": "Rua A, 10", "partes": "3", "cada_dias": "", "prazo_dias": "15", "prazo_uteis": False}}, ["entrega"], {"partes": "3"})])
def test_sim_seguir_sempre_segue_e_o_campo_errado_volta_como_ela_escreveu(banco, quem, cadastro, erro, falta, volta):  # noqa: F811
    compra, v = _com_camisetas(quem)
    envio = {"usuario_id": quem["saude"], "processo_id": compra, "motivo": {"motivo": "A unidade nova precisa de camisetas.", "data": "2027-05-10"}, "entrega": {"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False},
             "variacoes": [{"item_id": v["item_id"], "nome": v["nome"], "partes": v["partes"], "confirmado": True}], "plano": {"no_plano": True}, "dotacao": {"codigo": VELHA}, **erro}
    assert certo("complemento.confirmar", **envio, seguir=False).get("recusado")
    assert certo("complemento.confirmar", **envio, seguir=True)["feito"] is True
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["falta_no_pedido"] == falta
    assert certo("complemento.ler", usuario_id=quem["saude"], processo_id=compra)["rascunho"]["campos"] == volta


def test_os_tamanhos_confirmados_saem_como_sempre(banco, quem, site, cadastro):  # noqa: F811
    compra, v = _com_camisetas(quem)
    assert _envia(quem, compra, {"item_id": v["item_id"], "nome": v["nome"], "partes": v["partes"], "confirmado": True}, False)["feito"] is True
    papel = no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "de tamanho" in papel and "informados pela secretaria" not in papel and not POR_PREENCHER.search(papel)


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


def test_o_pedido_sem_resposta_espera_ate_a_compra_ficar_pronta_e_depois_so_espera_o_cadastro(com_precos, banco, quem, site):  # noqa: F811
    """Os dados do pedido mudam até a compra ficar pronta para publicar, e até lá o papel espera por eles (Ramon, 02/01/2027: o PDF só sai completo). Depois ninguém os escreve mais, e ele sai com a
    falta marcada. O cargo e a matrícula ainda se preenchem na tela Usuários, e só eles seguram o papel."""
    compra = abrir(quem["saude"])
    espera = lambda: (baixa(site, "saude", compra, "pedido")["headers"].get("location"), json.loads(baixa(site, "saude", compra, "pedido&na_tela=1")["body"]))  # noqa: E731
    ate(quem["saude"], quem["central"], compra, "fim", termo="A vigência é de 12 meses.")
    onde, dito = espera()
    assert onde.endswith(f"/completar?processo={compra}#primeiro-vazio") and "Por que a secretaria precisa, Data" in dito["aviso"] and dito["link"][0] == "Completar o pedido"
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    onde, dito = espera()
    assert onde.endswith(f"/completar?processo={compra}") and dito == {"aviso": "O PDF ainda não sai. Falta preencher: o cargo e a matrícula, na tela Usuários.", "link": ["Ver o pedido", onde]}
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "Os dados deste pedido não mudam mais." in pagina and dito["aviso"] in pagina and "Falta confirmar o motivo e a data" in pagina and "Baixar em PDF" not in pagina
    banco.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE id = %s", (quem["saude"],))
    lido = no_pdf(baixa(site, "saude", compra, "pedido"))
    assert "Falta confirmar o motivo e a data" in " ".join(lido.split()) and "tela Usuários" not in lido
    assert "Baixar em PDF" in site.pagina("saude", "/completar", f"processo={compra}")


def test_a_conta_apagada_nao_prende_o_documento_do_pedido(com_precos, banco, quem, site):  # noqa: F811
    """A conta apagada não volta à tela Usuários, e ninguém consegue pôr o cargo e a matrícula dela."""
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)          # o resto do pedido está preenchido, e só o cadastro dela falta
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=compra)
    assert baixa(site, "central", compra, "pedido")["statusCode"] == 303
    banco.execute("SELECT apagar_conta(%s, %s)", (quem["saude"], db.agora_iso()))
    lido = no_pdf(baixa(site, "central", compra, "pedido"))
    assert "Falta o cargo e a matrícula" in lido and "tela Usuários" not in lido
