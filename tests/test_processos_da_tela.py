"""A tela de processos de compra do piloto (/processos) e a página inicial sem o Plano anual (20/12/2026), num banco de teste.
Quem vê o quê é a regra de acesso por linha do Postgres, e não o Python da tela. Usuários e senhas são fictícios."""
import base64
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, processo_da_compra
from contato import tela_do_piloto as tela
from contato import tela_visual
from contato.lambdas import compras_banco

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVES = {"central": "central-teste-0001", "saude": "saude-teste-0002", "educacao": "educacao-teste-0003"}


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara=CHAVES["central"])
    for sec in ("saude", "educacao"):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=f"{sec}@teste.invalid", nome=f"{sec} de teste", papel="secretaria",
                             secretaria=sec, senha_clara=CHAVES[sec])
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def pedido(rota, metodo="GET", corpo=None, sessao=None, consulta=None):
    evento = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": []}
    if consulta is not None:
        evento["rawQueryString"] = consulta
    if sessao:
        evento["cookies"].append(f"{tela.COOKIE}={sessao}")
    if corpo is not None:
        evento["body"] = base64.b64encode(urlencode(corpo).encode()).decode()
        evento["isBase64Encoded"] = True
    return evento


def tratar(fonte, rota, metodo="GET", corpo=None, sessao=None, consulta=None, sem_token=False):
    """O envio leva o token da sessão, como o navegador leva o campo escondido do formulário. sem_token=True simula o envio forjado."""
    if corpo is not None and sessao and not sem_token and "token" not in corpo:
        corpo = {**corpo, "token": tela.token_do_formulario(SEGREDO, sessao)}
    return tela.tratar(pedido(rota, metodo, corpo, sessao, consulta), fonte, SEGREDO, BASE)


def sessao_de(fonte, quem):
    r = tratar(fonte, "/entrar", "POST", {"email": f"{quem}@teste.invalid", "senha": CHAVES[quem]})
    cookie = next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "="))
    return cookie.split(";")[0].split("=", 1)[1]


def formulario(**extra):
    return {"sistema": "gestao-de-contratos", "secretaria": "", "referencia": "PED-001", "titulo": "Compra de teste de luvas", **extra}


def test_a_secretaria_abre_processo_pela_tela_e_o_ve_outra_secretaria_nao_e_o_central_ve(fonte, con):
    saude, educacao, central = (sessao_de(fonte, q) for q in ("saude", "educacao", "central"))
    r = tratar(fonte, "/processos", "POST", formulario(secretaria="educacao"), sessao=saude)  # a secretaria forjada no formulário é ignorada
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/processos?aberto=1"
    linha = con.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE p.referencia = 'PED-001'").fetchone()
    assert linha["slug"] == "saude"
    minha = tratar(fonte, "/processos", sessao=saude, consulta="aberto=1")["body"]
    assert "Processo aberto na etapa do pedido" in minha and "Compra de teste de luvas" in minha and "PED-001" in minha
    assert "Compra de teste de luvas" not in tratar(fonte, "/processos", sessao=educacao)["body"]
    do_central = tratar(fonte, "/processos", sessao=central)["body"]
    assert "Compra de teste de luvas" in do_central and ">Secretaria</th>" in do_central and "Saúde" in do_central
    assert ">Secretaria</th>" not in minha
    inicial = tratar(fonte, "/", sessao=saude)["body"]
    assert "Compra de teste de luvas" in inicial
    assert "Compra de teste de luvas" not in tratar(fonte, "/", sessao=educacao)["body"]
    assert "Compra de teste de luvas" in tratar(fonte, "/", sessao=central)["body"]


def test_o_central_abre_processo_em_qualquer_secretaria_e_a_secretaria_so_ve_o_dela(fonte):
    central, educacao = sessao_de(fonte, "central"), sessao_de(fonte, "educacao")
    assert tratar(fonte, "/processos", "POST", formulario(secretaria="educacao", referencia="E-1", titulo="Merenda"), sessao=central)["statusCode"] == 303
    assert "Merenda" in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert "Merenda" not in tratar(fonte, "/processos", sessao=sessao_de(fonte, "saude"))["body"]


def test_quem_impoe_a_separacao_e_o_postgres_e_nao_o_python_da_tela(con):
    """processo_da_compra.listar não filtra nada em Python: o que sai vem da regra de acesso por linha."""
    saude = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"])
    educacao = acesso.autenticar(con, "educacao@teste.invalid", CHAVES["educacao"])
    central = acesso.autenticar(con, "central@teste.invalid", CHAVES["central"])
    processo_da_compra.abrir(con, saude.id, sistema="gestao-de-contratos", secretaria="saude", referencia="S-1", titulo="Da saude")
    assert [p["referencia"] for p in processo_da_compra.listar(con, saude.id)] == ["S-1"]
    assert processo_da_compra.listar(con, educacao.id) == []
    assert [p["secretaria"] for p in processo_da_compra.listar(con, central.id)] == ["Secretaria Municipal de Saúde"]
    with acesso.visao_do_usuario(con, educacao.id) as v:
        assert v.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    with pytest.raises((processo_da_compra.ProcessoInvalido, psycopg.errors.Error)):   # abrir na secretaria dos outros
        processo_da_compra.abrir(con, educacao.id, sistema="gestao-de-contratos", secretaria="saude", referencia="X-1", titulo="Invasao")
    assert con.execute("SELECT count(*) AS n FROM processo WHERE referencia = 'X-1'").fetchone()["n"] == 0


def test_o_plano_anual_sai_do_menu_da_pagina_inicial_e_da_rota_para_os_dois_perfis(fonte, monkeypatch):
    for quem in ("saude", "central"):
        s = sessao_de(fonte, quem)
        inicio = tratar(fonte, "/", sessao=s)["body"]
        assert "Plano anual" not in inicio and "/plano-anual" not in inicio
        assert 'href="/prefeituras/compras/processos"' in inicio and "Processos de compra" in inicio
        assert tratar(fonte, "/plano-anual", sessao=s)["statusCode"] == 404
        assert tratar(fonte, "/plano-anual/1", sessao=s)["statusCode"] == 404
    # para voltar, basta devolver o dicionário
    monkeypatch.setattr(tela_visual, "SISTEMAS_NA_NAVEGACAO", {"plano-anual": "Plano anual"})
    s = sessao_de(fonte, "saude")
    assert "Plano anual" in tratar(fonte, "/", sessao=s)["body"] and tratar(fonte, "/plano-anual", sessao=s)["statusCode"] == 200


def test_processo_repetido_ou_dado_fora_da_regra_volta_ao_formulario(fonte, con):
    saude = sessao_de(fonte, "saude")
    assert tratar(fonte, "/processos", "POST", formulario(), sessao=saude)["statusCode"] == 303
    repetido = tratar(fonte, "/processos", "POST", formulario(), sessao=saude)
    assert repetido["statusCode"] == 400 and "ja tem um processo com essa referencia" in repetido["body"]
    assert tratar(fonte, "/processos", "POST", formulario(sistema="plano-anual", referencia="P-2"), sessao=saude)["statusCode"] == 400
    assert tratar(fonte, "/processos", "POST", formulario(sistema="nao-existe", referencia="P-3"), sessao=saude)["statusCode"] == 400
    assert tratar(fonte, "/processos", "POST", formulario(titulo="  ", referencia="P-4"), sessao=saude)["statusCode"] == 400
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    central = sessao_de(fonte, "central")
    assert tratar(fonte, "/processos", "POST", formulario(referencia="P-5"), sessao=central)["statusCode"] == 400  # central sem secretaria
    assert tratar(fonte, "/processos")["statusCode"] == 303   # sem sessão leva ao login


def test_abrir_processo_sem_o_token_da_sessao_e_recusado_e_nada_e_aberto(fonte, con):
    saude = sessao_de(fonte, "saude")
    pagina = tratar(fonte, "/processos", sessao=saude)["body"]
    assert f'name="token" value="{tela.token_do_formulario(SEGREDO, saude)}"' in pagina
    for corpo in (formulario(), {**formulario(), "token": "0" * 64}, {**formulario(), "token": tela.token_do_formulario(SEGREDO, "outra")}):
        r = tratar(fonte, "/processos", "POST", corpo, sessao=saude, sem_token=True)
        assert r["statusCode"] == 403 and "Envio recusado" in r["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
