"""O cadastro de usuários pela tela do piloto (migração 0032, contato/acesso_do_piloto.py e contato/tela_do_piloto.py), num banco
de teste. A prova de 20/12/2026 tem quatro pontos: o central cria um usuário de secretaria pela tela e o novo usuário entra e vê só
a secretaria dele, o usuário de secretaria é barrado na tela e na operação, e criar com e-mail que já existe não sobrescreve
ninguém. Usuários e senhas são fictícios."""
import base64
import re
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"
CHAVE_NOVA = "senha-inicial-0003"


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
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


def tratar(fonte, *args, sem_token=False, **kw):
    """Todo envio de formulário leva o token da sessão, como a página o põe escondido, salvo no teste que prova a recusa sem ele."""
    corpo, sessao = kw.get("corpo"), kw.get("sessao")
    if len(args) > 2 and corpo is None:
        corpo = args[2]
        args = args[:2] + args[3:]
    if corpo is not None and sessao and not sem_token and "token" not in corpo and args[0] == "/usuarios":
        corpo = {**corpo, "token": tela.token_do_formulario(SEGREDO, sessao)}
    kw["corpo"] = corpo
    return tela.tratar(pedido(*args, **kw), fonte, SEGREDO, BASE)


def entrar(fonte, email, chave):
    r = tratar(fonte, "/entrar", "POST", {"email": email, "senha": chave})
    cookie = next((c for c in r.get("cookies", []) if c.startswith(tela.COOKIE + "=")), "")
    return r, cookie.split(";")[0].split("=", 1)[1] if cookie else None


def formulario(**extra):
    return {"nome": "Maria da Educacao", "email": "Maria@Teste.invalid", "papel": "secretaria", "secretaria": "educacao",
            "senha": CHAVE_NOVA, "senha2": CHAVE_NOVA, **extra}


def total_de_usuarios(con):
    return con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"]


def test_o_central_cria_usuario_de_secretaria_pela_tela_e_o_novo_usuario_ve_so_a_secretaria_dele(fonte, con):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    pagina = tratar(fonte, "/usuarios", sessao=central)
    assert pagina["statusCode"] == 200 and "Novo usuário" in pagina["body"] and "saude@teste.invalid" in pagina["body"]
    assert 'href="/prefeituras/compras/usuarios"' in pagina["body"]
    assert pagina["body"].count('<option value="') >= 31   # as 31 secretarias do cadastro aparecem no formulário
    r = tratar(fonte, "/usuarios", "POST", formulario(), sessao=central)
    assert r["statusCode"] == 303 and r["headers"]["location"] .startswith(BASE + "/usuarios?feito=criado&quem=")
    depois = tratar(fonte, "/usuarios", sessao=central, consulta=r["headers"]["location"].partition("?")[2])
    assert "maria@teste.invalid" in depois["body"] and "Maria da Educacao" in depois["body"] and "Maria da Educacao foi cadastrado e já pode entrar" in depois["body"]
    assert CHAVE_NOVA not in depois["body"] and "scrypt" not in depois["body"]   # a lista nunca traz senha nem resumo dela
    gravado = con.execute("SELECT papel, ve_custo, senha_hash, prefeitura_id, secretaria_id FROM usuario WHERE email = 'maria@teste.invalid'").fetchone()
    assert gravado["papel"] == "secretaria" and gravado["ve_custo"] is False and gravado["senha_hash"] != CHAVE_NOVA
    assert acesso.senha_confere(CHAVE_NOVA, gravado["senha_hash"])
    # o novo usuário entra com a senha inicial e vê só a secretaria dele
    resposta, nova = entrar(fonte, "maria@teste.invalid", CHAVE_NOVA)
    assert resposta["statusCode"] == 303 and nova
    inicio = tratar(fonte, "/", sessao=nova)["body"]
    assert "Educação" in inicio and "Saúde" not in inicio and "Obras" not in inicio
    cascata = fonte.cascata(acesso.autenticar(con, "maria@teste.invalid", CHAVE_NOVA).id)
    assert [s["slug"] for s in cascata["secretarias"]] == ["educacao"]
    painel = tratar(fonte, "/plano-anual", sessao=nova)["body"]
    assert "Item da saude" not in painel


def test_o_central_tambem_cria_outro_central_sem_secretaria_e_sem_ver_o_custo(fonte, con):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    r = tratar(fonte, "/usuarios", "POST", formulario(email="outro@teste.invalid", papel="central", secretaria=""), sessao=central)
    assert r["statusCode"] == 303
    linha = con.execute("SELECT papel, secretaria_id, ve_custo FROM usuario WHERE email = 'outro@teste.invalid'").fetchone()
    assert (linha["papel"], linha["secretaria_id"], linha["ve_custo"]) == ("central", None, False)


def test_usuario_de_secretaria_e_barrado_na_tela_no_menu_e_na_operacao(fonte, con):
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    antes = total_de_usuarios(con)
    assert tratar(fonte, "/usuarios", sessao=saude)["statusCode"] == 404
    assert tratar(fonte, "/usuarios", "POST", formulario(), sessao=saude)["statusCode"] == 404
    assert 'href="/prefeituras/compras/usuarios"' not in tratar(fonte, "/plano-anual", sessao=saude)["body"]
    assert total_de_usuarios(con) == antes
    # a operação, chamada direto, também recusa
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVE_SAUDE).id
    assert compras_banco.executar(con, "acesso.usuarios", {"usuario_id": quem}) == {"listou": False, "motivo": "negado"}
    retorno = compras_banco.executar(con, "acesso.criar_usuario", {"usuario_id": quem, "email": "x@teste.invalid", "nome": "X",
                                     "papel": "secretaria", "secretaria": "saude", "senha": CHAVE_NOVA})
    assert retorno == {"criado": False, "motivo": "negado"}
    with pytest.raises(acesso.AcessoNegado):
        acesso.cadastrar_usuario(con, quem, email="y@teste.invalid", nome="Y", papel="secretaria", secretaria="saude", senha_clara=CHAVE_NOVA)
    # sem sessão, a tela leva ao login
    assert tratar(fonte, "/usuarios")["statusCode"] == 303


def test_o_postgres_recusa_o_usuario_de_secretaria_mesmo_quando_o_python_erra(con):
    """A segunda barreira: no papel compras_acesso, com a sessão de um usuário de secretaria, a tabela não devolve linha e a
    gravação é recusada pela regra de acesso por linha."""
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVE_SAUDE)
    with acesso.visao_do_usuario(con, quem.id) as v:
        assert v.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            v.execute("SELECT senha_hash FROM usuario")
    con.rollback() if con.in_transaction else None
    with pytest.raises(psycopg.errors.InsufficientPrivilege):   # a regra, e não o Python, que recusa a linha
        with acesso.acao_do_usuario(con, quem.id) as a:
            a.execute("INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id) "
                      "VALUES (%s, 'invasor@teste.invalid', 'Invasor', 'x', 'central', NULL)", (quem.prefeitura_id,))
    assert con.execute("SELECT count(*) AS n FROM usuario WHERE email = 'invasor@teste.invalid'").fetchone()["n"] == 0


def test_o_postgres_recusa_central_gravando_em_outra_prefeitura(con):
    acesso.semear_cadastro(con, {"prefeitura": {"slug": "outra", "nome": "Prefeitura de Outra"}, "setor": {"slug": "compras", "nome": "Compras"},
                                 "sistemas": [], "secretarias": [{"slug": "saude", "nome": "Saude", "administracao": "direta"}]})
    outra = con.execute("SELECT id FROM prefeitura WHERE slug = 'outra'").fetchone()["id"]
    acesso.criar_usuario(con, prefeitura="outra", email="la@teste.invalid", nome="De la", papel="central", senha_clara=CHAVE_NOVA)
    central = acesso.autenticar(con, "central@teste.invalid", CHAVE_CENTRAL)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with acesso.acao_do_usuario(con, central.id) as a:
            a.execute("INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel) VALUES (%s, 'fora@teste.invalid', 'Fora', 'x', 'central')", (outra,))
    nomes = [u["email"] for u in acesso.usuarios_da_prefeitura(con, central.id)]
    assert "la@teste.invalid" not in nomes and "central@teste.invalid" in nomes


def test_email_que_ja_existe_nao_sobrescreve_ninguem_e_a_tela_diz_o_erro(fonte, con):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    antes = con.execute("SELECT id, nome, senha_hash, papel, secretaria_id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()
    r = tratar(fonte, "/usuarios", "POST", formulario(email="SAUDE@teste.invalid", nome="Invasora", papel="central", secretaria=""), sessao=central)
    assert r["statusCode"] == 409 and "Já existe um usuário com este e-mail" in r["body"]
    depois = con.execute("SELECT id, nome, senha_hash, papel, secretaria_id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()
    assert dict(depois) == dict(antes)
    assert CHAVE_NOVA not in r["body"]
    assert total_de_usuarios(con) == 2
    assert not con.in_transaction
    # a senha antiga do usuário continua valendo, e a sessão do central segue de pé
    assert acesso.autenticar(con, "saude@teste.invalid", CHAVE_SAUDE).id == antes["id"]
    assert tratar(fonte, "/usuarios", sessao=central)["statusCode"] == 200


@pytest.mark.parametrize("campos,trecho", [
    ({"senha2": "outra-senha-1234"}, "As duas senhas não são iguais"),
    ({"senha": "curta", "senha2": "curta"}, "pelo menos 10 caracteres"),
    ({"email": "sem-arroba"}, "e-mail fora do formato"),
    ({"secretaria": ""}, "precisa de uma secretaria"),
    ({"secretaria": "nao-existe"}, "fora do cadastro desta prefeitura"),
    ({"papel": "dono"}, "Escolha o perfil"),
    ({"nome": "   "}, "texto de 1 a 120 caracteres"),
])
def test_cadastro_com_dado_fora_da_regra_volta_ao_formulario_sem_gravar(fonte, con, campos, trecho):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    r = tratar(fonte, "/usuarios", "POST", formulario(**campos), sessao=central)
    assert r["statusCode"] == 400 and trecho in r["body"]
    assert total_de_usuarios(con) == 2
    assert "senha-inicial-0003" not in r["body"] and "outra-senha-1234" not in r["body"]


def test_o_cadastro_por_script_continua_trocando_a_senha(con):
    acesso.criar_usuario(con, prefeitura="contagem", email="saude@teste.invalid", nome="Saude trocada", papel="secretaria",
                         secretaria="saude", senha_clara=CHAVE_NOVA)
    assert acesso.autenticar(con, "saude@teste.invalid", CHAVE_NOVA).nome == "Saude trocada"


def test_a_pagina_escapa_o_nome_e_nao_traz_palavra_proibida(fonte, con):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    tratar(fonte, "/usuarios", "POST", formulario(nome="<script>alert(1)</script>"), sessao=central)
    corpo = tratar(fonte, "/usuarios", sessao=central)["body"]
    assert "<script>alert" not in corpo and "&lt;script&gt;" in corpo
    baixo = corpo.lower()
    for proibida in ("chatbot", "ainda não", "ainda nao", "não existe", "não garant", "em breve"):
        assert proibida not in baixo
    assert not re.search(r"<style|<script>|style=|onclick=", baixo)


def test_a_operacao_so_aceita_os_campos_combinados(con):
    quem = acesso.autenticar(con, "central@teste.invalid", CHAVE_CENTRAL).id
    for op, args in (("acesso.usuarios", {"usuario_id": quem, "extra": 1}), ("acesso.criar_usuario", {"usuario_id": quem})):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, op, args)
    assert {"acesso.usuarios", "acesso.criar_usuario"} <= set(compras_banco.OPERACOES)


def test_envio_do_cadastro_sem_o_token_da_sessao_ou_com_token_errado_e_recusado_e_nada_e_gravado(fonte, con):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    antes = total_de_usuarios(con)
    sem = tratar(fonte, "/usuarios", "POST", formulario(), sessao=central, sem_token=True)
    assert sem["statusCode"] == 403 and "Envio recusado" in sem["body"]
    errado = tratar(fonte, "/usuarios", "POST", {**formulario(), "token": "0" * 64}, sessao=central)
    assert errado["statusCode"] == 403
    assert total_de_usuarios(con) == antes
    pagina = tratar(fonte, "/usuarios", sessao=central)["body"]
    assert f'name="token" value="{tela.token_do_formulario(SEGREDO, central)}"' in pagina
