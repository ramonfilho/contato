"""A tela de processos de compra do piloto (/processos) e a página inicial sem o Plano anual (20/12/2026), num banco de teste.
Quem vê o quê é a regra de acesso por linha do Postgres, e não o Python da tela. Usuários e senhas são fictícios."""
import base64
import re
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


def abrir(con, quem, secretaria, titulo, referencia="PED-001"):
    pessoa = acesso.autenticar(con, f"{quem}@teste.invalid", CHAVES[quem]).id
    return processo_da_compra.abrir(con, pessoa, sistema="edital-com-ia", secretaria=secretaria, referencia=referencia, titulo=titulo)


def test_a_secretaria_ve_so_os_processos_dela_e_o_central_ve_todos(fonte, con):
    saude, educacao, central = (sessao_de(fonte, q) for q in ("saude", "educacao", "central"))
    dela = abrir(con, "saude", "saude", "Compra de teste de luvas")["id"]
    abrir(con, "central", "educacao", "Merenda", "E-1")
    minha = tratar(fonte, "/processos", sessao=saude, consulta="aberto=1")["body"]
    assert "Compra de teste de luvas" in minha and "PED-001" in minha and "Sua última compra" in minha and "Merenda" not in minha
    da_educacao = tratar(fonte, "/processos", sessao=educacao)["body"]
    assert "Compra de teste de luvas" not in da_educacao and "Merenda" in da_educacao
    do_central = tratar(fonte, "/processos", sessao=central)["body"]
    # a da educação foi aberta pelo próprio setor de compras, e por isso também espera por ele
    assert "Compra de teste de luvas" in do_central and "Merenda" in do_central and "Saúde" in do_central and "Sua última compra" in do_central and "Estão com outras pessoas (1)" in do_central
    assert "PED-001 · " not in minha and "PED-001 · " in do_central
    assert "Compra de teste de luvas" in tratar(fonte, "/", sessao=saude)["body"]
    assert "Compra de teste de luvas" not in tratar(fonte, "/", sessao=educacao)["body"]
    assert "Compra de teste de luvas" in tratar(fonte, "/", sessao=central)["body"]


@pytest.mark.parametrize("quem", ["saude", "central"])
def test_toda_compra_comeca_no_pedido_e_o_formulario_abrir_processo_saiu(fonte, con, quem):
    """Decisões 259 e 291. O Início e a lista têm o botão Novo pedido, com e sem compra aberta, e o envio da página de antes não abre nada."""
    s = sessao_de(fonte, quem)
    for _ in range(2):
        for rota in ("/", "/compras", "/processos"):
            corpo = tratar(fonte, rota, sessao=s)["body"]
            assert "Abrir processo" not in corpo and '<a class="br-button primary" href="/prefeituras/compras/pedido">Novo pedido</a>' in corpo
            cancela = quem == "central" and "Nenhuma compra em andamento." not in corpo          # só quem abriu o pedido o cancela, na própria lista (Decisão 414)
            assert ("Cancelar o pedido</button>" in corpo) == cancela
            assert re.findall(r'<form\b[^>]*action="([^"]+)"', corpo) == [f"{BASE}/busca", f"{BASE}/sair", *([f"{BASE}/compras"] if "Filtrar as compras" in corpo else []), *([f"{BASE}/compra"] if cancela else [])]
            assert "Filtrar as compras" in corpo or "<h1>Compras</h1>" not in corpo
            assert ("Nenhuma compra em andamento." in corpo) == (con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0)
        abrir(con, "central", "saude", "Luvas") if con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0 else None
    velho = tratar(fonte, "/processos", "POST", {"sistema": "edital-com-ia", "secretaria": "saude", "referencia": "P-2", "titulo": "Da página de antes"}, sessao=s)
    assert velho["statusCode"] == 405 and con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    assert "processo.abrir_pela_tela" not in compras_banco.OPERACOES and tratar(fonte, "/processos")["statusCode"] == 303      # sem sessão leva ao login


@pytest.mark.parametrize("quem", ["saude", "central"])
def test_o_inicio_nao_lista_as_secretarias(fonte, quem):
    corpo = tratar(fonte, "/", sessao=sessao_de(fonte, quem))["body"]
    assert "Secretarias" not in corpo and "Secretaria Municipal de Obras" not in corpo and "lista-simples" not in corpo
    assert corpo.count("Secretaria Municipal de Saúde") == (1 if quem == "saude" else 0)      # só a etiqueta de quem entrou, no alto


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
        menu = inicio[inicio.index('<nav class="lateral"'):inicio.index("</nav>")]
        assert 'href="/prefeituras/compras/compras" aria-current="page"' in menu and "Processos de compra" not in inicio and "Novo pedido" not in menu
        assert tratar(fonte, "/plano-anual", sessao=s)["statusCode"] == 404
        assert tratar(fonte, "/plano-anual/1", sessao=s)["statusCode"] == 404
    # para voltar, basta devolver o dicionário
    monkeypatch.setattr(tela_visual, "SISTEMAS_NA_NAVEGACAO", {"plano-anual": "Plano anual"})
    s = sessao_de(fonte, "saude")
    assert "Plano anual" in tratar(fonte, "/", sessao=s)["body"] and tratar(fonte, "/plano-anual", sessao=s)["statusCode"] == 200
