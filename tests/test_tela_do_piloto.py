"""A tela do piloto (contato/tela_do_piloto.py) sobre um banco de teste: login, sessão, cascata e o que cada usuário vê.
Os usuários e as senhas são fictícios."""
import base64
import re
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, tela_do_piloto as tela

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    with db.escrever(conexao):
        conexao.execute(acesso.ESQUEMA_SQL)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste",
                         papel="central", senha_clara=CHAVE_CENTRAL)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste",
                         papel="secretaria", secretaria="saude", senha_clara=CHAVE_SAUDE)
    for secretaria in ("saude", "educacao"):
        acesso.registrar_processo(conexao, sistema="plano-anual", secretaria=secretaria, referencia=f"{secretaria}-1",
                                  titulo=f"Item da {secretaria}")
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def pedido(rota, metodo="GET", corpo=None, sessao=None, base64_=False):
    evento = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": []}
    if sessao:
        evento["cookies"].append(f"{tela.COOKIE}={sessao}")
    if corpo is not None:
        texto = urlencode(corpo)
        evento["body"] = base64.b64encode(texto.encode()).decode() if base64_ else texto
        evento["isBase64Encoded"] = base64_
    return evento


def tratar(fonte, *args, **kw):
    return tela.tratar(pedido(*args, **kw), fonte, SEGREDO, BASE)


def entrar(fonte, email, chave):
    r = tratar(fonte, "/entrar", "POST", {"email": email, "senha": chave})
    cookie = next((c for c in r.get("cookies", []) if c.startswith(tela.COOKIE + "=")), "")
    return r, cookie.split(";")[0].split("=", 1)[1] if cookie else None


def test_sem_sessao_a_pagina_inicial_e_a_do_sistema_levam_ao_login(fonte):
    for rota in ("/", "/plano-anual"):
        r = tratar(fonte, rota)
        assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/entrar"
    assert "type=\"password\"" in tratar(fonte, "/entrar")["body"]


def test_login_certo_abre_sessao_so_https_e_mostra_a_cascata(fonte):
    r, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/"
    atributos = r["cookies"][0]
    assert "HttpOnly" in atributos and "Secure" in atributos and "SameSite=Lax" in atributos and f"Path={BASE}" in atributos
    pagina = tratar(fonte, "/", sessao=sessao)
    assert pagina["statusCode"] == 200 and pagina["headers"]["cache-control"] == "no-store"
    corpo = pagina["body"]
    assert "Prefeitura de Contagem" in corpo and "Setor de compras" in corpo and "Saude de teste" in corpo
    for nome in ("Edital com IA", "Compras e licitações", "Gestão de contratos", "Pesquisa de preços"):
        assert nome in corpo
    assert corpo.index("Edital com IA") < corpo.index("Compras e licitações") < corpo.index("Gestão de contratos")
    assert "Secretaria Municipal de Saúde" in corpo and "Secretaria Municipal de Educação" not in corpo


def test_central_ve_todas_as_secretarias_e_a_secretaria_ve_so_a_dela_na_pagina_do_sistema(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    do_central = tratar(fonte, "/plano-anual", sessao=central)["body"]
    assert "Item da saude" in do_central and "Item da educacao" in do_central
    assert "Secretaria Municipal de Educação" in tratar(fonte, "/", sessao=central)["body"]
    da_saude = tratar(fonte, "/plano-anual", sessao=saude)["body"]
    assert "Item da saude" in da_saude and "Item da educacao" not in da_saude and "Educação" not in da_saude
    # nenhum parametro da URL escolhe a secretaria
    r = tela.tratar({**pedido("/plano-anual", sessao=saude), "rawQueryString": "secretaria=educacao"}, fonte, SEGREDO, BASE)
    assert "Item da educacao" not in r["body"]


def test_a_home_de_cada_um_dos_quatro_sistemas_abre_com_o_caminho_da_cascata(fonte):
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    for slug, nome in (("edital-com-ia", "Edital com IA"), ("plano-anual", "Compras e licitações"),
                       ("gestao-de-contratos", "Gestão de contratos"), ("pesquisa-de-precos", "Pesquisa de preços")):
        r = tratar(fonte, "/" + slug, sessao=sessao)
        assert r["statusCode"] == 200
        assert f"<h1>{nome}</h1>" in r["body"] and "Prefeitura de Contagem" in r["body"] and "Setor de compras" in r["body"]
    assert "Sem processos neste sistema." in tratar(fonte, "/edital-com-ia", sessao=sessao)["body"]
    assert tratar(fonte, "/sistema-que-nao-existe", sessao=sessao)["statusCode"] == 404
    assert tratar(fonte, "/../etc", sessao=sessao)["statusCode"] == 404


def test_senha_errada_e_email_desconhecido_recebem_a_mesma_resposta_sem_sessao(fonte):
    r1, s1 = entrar(fonte, "saude@teste.invalid", "errada-teste-999")
    r2, s2 = entrar(fonte, "ninguem@teste.invalid", "errada-teste-999")
    assert (r1["statusCode"], r2["statusCode"]) == (401, 401) and s1 is None and s2 is None
    assert r1["body"] == r2["body"] and "E-mail ou senha incorretos." in r1["body"]
    assert "cookies" not in r1


def test_cinco_erros_travam_a_conta_inclusive_para_a_senha_certa(fonte):
    for _ in range(5):
        entrar(fonte, "saude@teste.invalid", "errada-teste-999")
    r, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert r["statusCode"] == 429 and sessao is None and "bloqueado" in r["body"]


def test_sair_apaga_o_cookie_e_a_sessao_velha_nao_vale_para_outra_assinatura(fonte):
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tratar(fonte, "/sair", "POST", sessao=sessao)
    assert r["statusCode"] == 303 and "Max-Age=0" in r["cookies"][0] and f"{tela.COOKIE}=;" in r["cookies"][0]
    assert tratar(fonte, "/sair", "GET", sessao=sessao)["statusCode"] == 405
    corpo, assinatura = sessao.split(".")
    adulterado = base64.urlsafe_b64encode(base64.urlsafe_b64decode(corpo).replace(b'"u":2', b'"u":1')).decode()
    for ruim in (f"{adulterado}.{assinatura}", f"{corpo}.{'0' * 64}", "lixo", f"{corpo}.", ""):
        assert tratar(fonte, "/", sessao=ruim or None)["statusCode"] == 303


def test_sessao_vencida_ou_de_outro_segredo_e_recusada():
    valor = tela.abrir_sessao(SEGREDO, 7, agora=1_000)
    assert tela.usuario_da_sessao(SEGREDO, valor, agora=1_000 + 60) == 7
    assert tela.usuario_da_sessao(SEGREDO, valor, agora=1_000 + tela.VALIDADE_SEGUNDOS + 1) is None
    assert tela.usuario_da_sessao("y" * 40, valor, agora=1_000 + 60) is None


def test_corpo_em_base64_e_metodo_nao_aceito(fonte):
    r = tratar(fonte, "/entrar", "POST", {"email": "saude@teste.invalid", "senha": CHAVE_SAUDE}, base64_=True)
    assert r["statusCode"] == 303
    assert tratar(fonte, "/entrar", "PUT")["statusCode"] == 405
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert tratar(fonte, "/plano-anual", "POST", sessao=sessao)["statusCode"] == 405


def test_texto_da_tela_escapa_html_e_nao_traz_palavra_proibida(fonte, con):
    acesso.registrar_processo(con, sistema="plano-anual", secretaria="saude", referencia="x-1", titulo="<script>alert(1)</script>")
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    corpo = tratar(fonte, "/plano-anual", sessao=sessao)["body"]
    assert "<script>" not in corpo and "&lt;script&gt;" in corpo
    paginas = [tratar(fonte, "/entrar")["body"], tratar(fonte, "/", sessao=sessao)["body"], corpo,
               tratar(fonte, "/nada", sessao=sessao)["body"]]
    for texto in paginas:
        baixo = texto.lower()
        for proibida in ("chatbot", "ainda não", "ainda nao", "não existe", "não garant", "em breve"):
            assert proibida not in baixo
        assert not re.search(r"<style|<link|<script", baixo)  # a aparencia e a camada seguinte


def test_sem_segredo_ou_funcao_a_tela_responde_503_sem_abrir_nada(monkeypatch):
    monkeypatch.delenv(tela.VARIAVEL_SEGREDO, raising=False)
    monkeypatch.delenv(tela.VARIAVEL_FUNCAO, raising=False)
    assert tela.handler(pedido("/"), None)["statusCode"] == 503
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, "curto")
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "funcao")
    assert tela.handler(pedido("/"), None)["statusCode"] == 503


def test_funcao_do_banco_fora_do_ar_vira_502_generico(monkeypatch):
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, SEGREDO)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "funcao")
    monkeypatch.setattr(tela.nuvem, "invocar", lambda *a, **k: (_ for _ in ()).throw(tela.nuvem.NuvemErro("segredo-no-erro")))
    r = tela.handler(pedido("/entrar", "POST", {"email": "a@b.invalid", "senha": "x"}), None)
    assert r["statusCode"] == 502 and "segredo-no-erro" not in r["body"]


def test_a_fonte_pela_lambda_entrega_a_operacao_e_o_resultado(monkeypatch):
    vistos = []

    def invocar(funcao, evento, api=None):
        vistos.append((funcao, evento))
        return {"ok": True, "op": evento["op"], "resultado": {"entrou": False, "motivo": "recusada"}}

    monkeypatch.setattr(tela.nuvem, "invocar", invocar)
    assert tela.fonte_pela_lambda("f").entrar("a@b.invalid", "x") == {"entrou": False, "motivo": "recusada"}
    assert vistos == [("f", {"op": "acesso.entrar", "email": "a@b.invalid", "chave": "x"})]
