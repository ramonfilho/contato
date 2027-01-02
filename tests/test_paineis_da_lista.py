"""Os três botões de cada compra na lista Compras: o que cada um abre, o que custa no banco e quem pode abrir (contato/tela_da_compra.py, 02/01/2027). O clique é o de
tests/test_paineis_da_lista_no_navegador.py."""
import html
import json
import re

import pytest

from contato import tela_da_compra as tc
from contato import tela_do_piloto as tela
from tests.test_compra_em_andamento import abrir, banco, com_precos, piloto, quem  # noqa: F401
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO
from tests.test_tela_da_compra import da_etapa, dois, site  # noqa: F401


def sem_sair(banco, usuario_id, **campos):  # noqa: F811
    """O envio que o programa da página faz: ela não troca, e a resposta é em JSON."""
    sessao = tela.abrir_sessao(SEGREDO, usuario_id)
    r = tela.tratar({"rawPath": f"{BASE}/compra", "rawQueryString": "", "cookies": [f"{tela.COOKIE}={sessao}"], "headers": {"x-requested-with": "interface"}, "requestContext": {"http": {"method": "POST"}},
                     "body": tela.urlencode({"token": tela.token_do_formulario(SEGREDO, sessao), "acao": "anotar", **campos})}, tela.fonte_direta(banco), SEGREDO, BASE)
    return r, json.loads(r["body"]) if r["body"].startswith("{") else {}


def no_registro(banco):  # noqa: F811
    """A última linha do registro de acesso: (o que houve, o detalhe)."""
    l = banco.execute("SELECT o_que, detalhe FROM registro_de_acesso ORDER BY id DESC LIMIT 1").fetchone()
    return l["o_que"], l["detalhe"]


def test_cada_compra_da_lista_tem_os_tres_botoes_e_nenhum_painel_vem_pronto(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    lista = site.pagina("saude", "/compras")
    assert [(n, t) for n, t in re.findall(r'data-painel="(\w+)" aria-expanded="false">([^<]+)</a>', lista)] == list(tc.PAINEIS.items())
    assert f'href="{BASE}/compras?processo={compra}&painel=historico#compra-{compra}"' in lista and 'class="painel' not in lista and "lista-etapas" not in lista
    assert ">Continuar a compra</a>" in lista and ">Ver a compra</a>" in site.pagina("central", "/compras")


def test_a_lista_nao_le_nenhuma_compra_inteira_e_o_painel_le_uma_so(banco, quem, monkeypatch):  # noqa: F811
    compra, pedidas = abrir(quem["saude"]), []
    abrir(quem["saude"])
    fonte = tela.fonte_direta(banco)
    chama = fonte._chamar
    monkeypatch.setattr(fonte, "_chamar", lambda op, campos: pedidas.append(op) or chama(op, campos))
    sessao = tela.abrir_sessao(SEGREDO, quem["saude"])
    pede = lambda rota, consulta="": tela.tratar({"rawPath": BASE + rota, "rawQueryString": consulta, "cookies": [f"{tela.COOKIE}={sessao}"], "requestContext": {"http": {"method": "GET"}}}, fonte, SEGREDO, BASE)["statusCode"]  # noqa: E731
    assert pede("/compras") == 200 and "compra.ler" not in pedidas and pedidas.count("compra.listar") <= 1
    pedidas.clear()
    assert pede("/compra", f"processo={compra}&painel=documentos") == 200 and pedidas.count("compra.ler") == 1 and "compra.listar" not in pedidas


@pytest.mark.parametrize("painel", tc.PAINEIS)
def test_por_um_painel_ninguem_abre_compra_de_outra_secretaria(site, banco, quem, painel):  # noqa: F811
    """A resposta é a mesma da compra que não existe, e nada da compra vai junto: nem o nome, nem o número."""
    compra = abrir(quem["saude"])
    dela = site.pagina("saude", "/compras")
    referencia = re.search(r"PED-[\w-]+", dela)[0]
    for pessoa in ("saude", "central"):
        assert site.abre(pessoa, "/compra", f"processo={compra}&painel={painel}")["statusCode"] == 200
        assert f'id="painel-{painel}-{compra}"' in site.pagina(pessoa, "/compras", f"processo={compra}&painel={painel}")
    for rota in ("/compra", "/compras"):
        negada, sem_compra = (site.abre("obras", rota, f"processo={n}&painel={painel}") for n in (compra, 999))
        assert negada["statusCode"] == sem_compra["statusCode"] == 404
        assert "cadeira de rodas" not in negada["body"] and referencia not in negada["body"] and "painel-" not in negada["body"]
    lista = site.pagina("obras", "/compras")
    assert "Nenhuma compra em andamento." in lista and referencia not in lista


def test_pelo_painel_ninguem_grava_em_compra_de_outra_secretaria(site, banco, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    campos = {"processo": str(compra), "etapa": "edital", "responsavel": "Intruso", "prazo": "30/12/2027", "sobre": "0"}
    antes = banco.execute("SELECT count(*) AS n FROM campo_da_compra").fetchone()["n"]
    r, dito = sem_sair(banco, quem["obras"], **campos)
    assert r["statusCode"] == 400 and set(dito) == {"aviso"} and "cadeira" not in r["body"]
    assert "cadeira" not in site.abre("obras", "/compra", campos={"acao": "anotar", **campos})["body"]
    assert banco.execute("SELECT count(*) AS n FROM campo_da_compra").fetchone()["n"] == antes and "Intruso" not in site.painel("saude", compra, "etapas")


def test_salvar_sem_sair_da_lista_troca_so_aquela_etapa_e_entra_no_registro_de_acesso(site, banco, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    campos = da_etapa(site.painel("saude", compra, "etapas"), "modelo") | {"responsavel": "Otto", "prazo": "04/01/2027"}
    r, dito = sem_sair(banco, quem["saude"], **campos)
    assert r["statusCode"] == 200 and dito["aviso"] == "Gravado." and no_registro(banco) == ("mudou", "anotar-modelo")
    assert dito["etapa"].startswith(f'<li id="etapa-{compra}-modelo"') and "Otto" in dito["etapa"] and "04/01/2027" in dito["etapa"] and dito["etapa"].count("<form") == 1
    assert "Está com você" in dito["falta"]


def test_o_aviso_do_alto_entra_e_sai_com_o_prazo(site, banco, quem, monkeypatch):  # noqa: F811
    from datetime import date
    monkeypatch.setattr(tc.avisos, "hoje", lambda: date(2027, 1, 20))
    compra = abrir(quem["saude"])
    vencido = sem_sair(banco, quem["saude"], processo=str(compra), etapa="modelo", prazo="11/01/2027", sobre="0")[1]
    assert vencido["no_alto"].startswith(f'<li id="aviso-{compra}"') and "Passou do prazo." in vencido["falta"] and f'id="aviso-{compra}"' in site.pagina("saude", "/compras")
    em_dia = sem_sair(banco, quem["saude"], **(da_etapa(site.painel("saude", compra, "etapas"), "modelo") | {"prazo": "29/01/2027"}))[1]
    assert em_dia["no_alto"] == "" and "Passou do prazo." not in em_dia["falta"]


def test_sem_sair_o_que_a_outra_pessoa_gravou_aparece_e_nada_se_perde(site, banco, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    velha = da_etapa(site.painel("central", compra, "etapas"), "edital")
    assert sem_sair(banco, quem["saude"], **velha | {"responsavel": "Otto"})[0]["statusCode"] == 200
    r, dito = sem_sair(banco, quem["central"], **velha | {"responsavel": "Olga"})
    assert r["statusCode"] == 200 and "aviso" not in dito and no_registro(banco) == ("recusado", "anotar-edital") and "outra pessoa gravou Otto." in html.unescape(dito["etapa"])
    de_novo = da_etapa(dito["etapa"], "edital")
    assert de_novo["responsavel"] == "Olga" and dois(da_etapa(site.painel("saude", compra, "etapas"), "edital"))["responsavel"] == "Otto"
    assert sem_sair(banco, quem["central"], **de_novo)[1]["aviso"] == "Gravado."
    # o dia que não existe deixa o formulário como está, com a frase no campo
    r, dito = sem_sair(banco, quem["central"], **de_novo | {"prazo": "31/02/2028"})
    assert r["statusCode"] == 400 and list(dito["erros"]) == ["prazo"]


def test_o_endereco_antigo_abre_a_lista_com_o_painel_e_o_formulario_abertos(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    r = site.abre("saude", "/compra", f"processo={compra}&preencher=edital")
    assert r["statusCode"] == 303 and r["headers"]["location"] == f"{BASE}/compras?processo={compra}&painel=etapas&preencher=edital#etapa-{compra}-edital"
    aberta = site.pagina("saude", "/compras", f"processo={compra}&painel=etapas&preencher=edital")
    assert re.search(rf'id="campos-{compra}-edital"[^>]*>', aberta)[0].count("hidden") == 0 and " hidden" in re.search(rf'id="campos-{compra}-modelo"[^>]*>', aberta)[0]
    assert site.abre("obras", "/compras", f"processo={compra}&painel=etapas&preencher=edital")["statusCode"] == 404


def test_a_compra_que_nao_esta_na_pagina_da_lista_aparece_antes_das_outras(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    fora = site.pagina("central", "/compras", f"processo={compra}&painel=historico&busca=nada-disso")
    assert "A compra deste link" in fora and fora.count(f'id="compra-{compra}"') == 1 and "Pedido aberto" in fora
    dentro = site.pagina("central", "/compras", f"processo={compra}&painel=historico")
    assert "A compra deste link" not in dentro and dentro.count(f'id="compra-{compra}"') == 1


def test_o_documento_aberto_pelo_painel_volta_para_a_lista_com_ele_aberto(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    assert f"/documento?processo={compra}&tipo=pedido&de=documentos" in site.painel("saude", compra, "documentos")
    aberto = site.pagina("saude", "/documento", f"processo={compra}&tipo=pedido&de=documentos")
    assert "Voltar para Compras" in aberto and f'href="{BASE}/compras?processo={compra}&painel=documentos#compra-{compra}" data-de-volta' in aberto
