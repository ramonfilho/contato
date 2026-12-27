"""O perfil que cria os acessos da secretaria (migração 0054). Cada proibição é provada chamando a operação direto, como faria quem não passa pela tela, e as
principais também direto no Postgres, com o papel compras_acesso."""
import re
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

CHAVE, NOVA = "chave-de-teste-longa", "outra-chave-de-teste"
SEGREDO, BASE = "s" * 40, "/prefeituras/compras"
PESSOAS = {"central": ("central", None, False), "outro.central": ("central", None, False), "ana": ("secretaria", "saude", True), "bia": ("secretaria", "saude", True),
           "comum": ("secretaria", "saude", False), "colega": ("secretaria", "saude", False), "educacao": ("secretaria", "educacao", False)}


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    cadastro = acesso.carregar_cadastro()["prefeitura"]["slug"]
    for nome, (papel, secretaria, poder) in PESSOAS.items():
        n = acesso.criar_usuario(conexao, prefeitura=cadastro, email=f"{nome}@teste.invalid", nome=nome, papel=papel, senha_clara=CHAVE, secretaria=secretaria)
        conexao.execute("UPDATE usuario SET cria_acessos = %s, sessoes_valem_desde = 0 WHERE id = %s", (poder, n))
    yield conexao
    conexao.close()


def _id(con, nome):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (f"{nome}@teste.invalid",)).fetchone()["id"]


def _linha(con, nome):
    return dict(con.execute("SELECT papel, secretaria_id, cria_acessos, acesso_bloqueado_em, senha_hash FROM usuario WHERE email = %s", (f"{nome}@teste.invalid",)).fetchone())


def _cria(con, quem, papel="secretaria", secretaria="saude", **mais):
    return compras_banco.executar(con, "acesso.criar_usuario", {"usuario_id": _id(con, quem), "email": "novo@teste.invalid", "nome": "Novo", "papel": papel,
                                                                "secretaria": secretaria, "senha": CHAVE, **mais})


def _muda(con, quem, alvo, **mudanca):
    return compras_banco.executar(con, "acesso.mudar_usuario", {"usuario_id": _id(con, quem), "alvo_id": _id(con, alvo), **mudanca})


def _entra(con, nome, chave=CHAVE):
    return compras_banco.executar(con, "acesso.entrar", {"email": f"{nome}@teste.invalid", "chave": chave})


TROCA = {"senha": NOVA}
NEGADO = {"mudou": False, "motivo": "negado"}


def test_quem_tem_o_poder_cria_bloqueia_e_troca_a_senha_do_usuario_comum_da_propria_secretaria(con):
    assert _cria(con, "ana")["criado"] is True
    novo = _linha(con, "novo")
    assert (novo["papel"], novo["secretaria_id"], novo["cria_acessos"]) == ("secretaria", _linha(con, "ana")["secretaria_id"], False)
    assert _muda(con, "ana", "novo", bloqueado=True) == {"mudou": True} and _entra(con, "novo") == {"entrou": False, "motivo": "acesso_bloqueado"}
    assert _entra(con, "novo", "chave-errada-qualquer") == {"entrou": False, "motivo": "recusada"}      # quem não sabe a senha não descobre o bloqueio
    assert _muda(con, "ana", "novo", bloqueado=False) == {"mudou": True} and _entra(con, "novo")["entrou"] is True
    assert _muda(con, "ana", "novo", **TROCA) == {"mudou": True}
    assert _entra(con, "novo")["entrou"] is False and _entra(con, "novo", NOVA)["entrou"] is True


@pytest.mark.parametrize("pedido", [
    {"secretaria": "educacao"}, {"papel": "central", "secretaria": ""}, {"cria_acessos": True}, {"papel": "central", "secretaria": "saude"}, {"secretaria": "nao-existe"}])
def test_quem_tem_o_poder_nao_cria_em_outra_secretaria_nem_central_nem_passa_o_poder(con, pedido):
    assert _cria(con, "ana", **pedido) == {"criado": False, "motivo": "negado"}
    assert con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == len(PESSOAS)


@pytest.mark.parametrize("alvo", ["educacao", "central", "bia", "ana"])
@pytest.mark.parametrize("mudanca", [{"bloqueado": True}, {"senha": NOVA}, {"cria_acessos": True}, {"cria_acessos": False}])
def test_quem_tem_o_poder_nao_muda_outra_secretaria_central_outro_com_o_poder_nem_a_si(con, alvo, mudanca):
    antes = _linha(con, alvo)
    assert _muda(con, "ana", alvo, **mudanca) == NEGADO and _linha(con, alvo) == antes


def test_o_poder_nao_se_passa_adiante_e_so_o_central_o_da_e_tira(con):
    assert _muda(con, "ana", "comum", cria_acessos=True) == NEGADO and _linha(con, "comum")["cria_acessos"] is False
    assert _muda(con, "central", "comum", cria_acessos=True) == {"mudou": True}
    assert _muda(con, "comum", "colega", bloqueado=True) == {"mudou": True}                      # agora ela pode
    assert _muda(con, "central", "comum", cria_acessos=False) == {"mudou": True}
    assert _muda(con, "comum", "colega", bloqueado=False) == NEGADO and _cria(con, "comum") == {"criado": False, "motivo": "negado"}      # e deixou de poder na hora
    assert _cria(con, "central", cria_acessos=True)["criado"] is True and _linha(con, "novo")["cria_acessos"] is True


def test_o_usuario_comum_da_secretaria_nao_ve_nem_muda_ninguem(con):
    assert compras_banco.executar(con, "acesso.usuarios", {"usuario_id": _id(con, "comum")}) == {"listou": False, "motivo": "negado"}
    assert _cria(con, "comum") == {"criado": False, "motivo": "negado"} and _muda(con, "comum", "colega", **TROCA) == NEGADO


def test_o_central_cuida_dos_usuarios_de_secretaria_e_nao_de_outro_central(con):
    assert _muda(con, "central", "ana", bloqueado=True) == {"mudou": True} and _entra(con, "ana")["motivo"] == "acesso_bloqueado"
    assert _muda(con, "central", "outro.central", bloqueado=True) == NEGADO and _muda(con, "central", "outro.central", **TROCA) == NEGADO
    assert _cria(con, "central", papel="central", secretaria="", cria_acessos=True)["motivo"] == "invalido"


def test_quem_foi_bloqueado_para_na_hora_em_toda_operacao(con):
    ana = _id(con, "ana")
    _muda(con, "central", "ana", bloqueado=True)
    assert _muda(con, "central", "comum", bloqueado=True) == {"mudou": True}
    assert compras_banco.executar(con, "acesso.criar_usuario", {"usuario_id": ana, "email": "x@teste.invalid", "nome": "X", "papel": "secretaria", "secretaria": "saude",
                                                                "senha": CHAVE}) == {"criado": False, "motivo": "negado"}
    for op, mais in (("acesso.cascata", {}), ("processo.listar", {}), ("busca.buscar", {"q": "papel"}), ("fornecedores.listar", {})):
        with pytest.raises(acesso.AcessoNegado, match=tela.FORA_DO_CADASTRO):
            compras_banco.executar(con, op, {"usuario_id": ana, **mais})


def test_cada_um_ve_so_os_usuarios_de_que_cuida(con):
    lista = lambda quem: {u["nome"]: u["muda"] for u in compras_banco.executar(con, "acesso.usuarios", {"usuario_id": _id(con, quem)})["usuarios"]}  # noqa: E731
    assert lista("ana") == {"ana": False, "bia": False, "comum": True, "colega": True}
    assert lista("central") == {n: p[0] == "secretaria" for n, p in PESSOAS.items()}


def test_pedido_torto_e_recusado(con):
    central, ana = _id(con, "central"), _id(con, "ana")
    for ruim in ({}, {"senha": NOVA, "bloqueado": True}, {"papel": "central"}, {"ve_custo": True}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "acesso.mudar_usuario", {"usuario_id": central, "alvo_id": ana, **ruim})
    for ruim in ({"senha": "curta"}, {"bloqueado": "sim"}, {"cria_acessos": 1}):
        assert compras_banco.executar(con, "acesso.mudar_usuario", {"usuario_id": central, "alvo_id": ana, **ruim})["motivo"] == "invalido"
    assert compras_banco.executar(con, "acesso.mudar_usuario", {"usuario_id": central, "alvo_id": 99999, "bloqueado": True}) == NEGADO


@pytest.mark.parametrize("sql", [
    "UPDATE usuario SET cria_acessos = TRUE WHERE email = 'comum@teste.invalid'",                         # passar o poder adiante
    "INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id, cria_acessos) SELECT prefeitura_id, 'z@teste.invalid', 'z', 'x', 'secretaria', "
    "secretaria_id, TRUE FROM usuario WHERE email = 'comum@teste.invalid'",
    "INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel) SELECT prefeitura_id, 'z@teste.invalid', 'z', 'x', 'central' FROM usuario WHERE email = 'comum@teste.invalid'",
    "UPDATE usuario SET papel = 'central' WHERE email = 'comum@teste.invalid'",
    "UPDATE usuario SET secretaria_id = secretaria_id + 1 WHERE email = 'comum@teste.invalid'",
    "SELECT senha_hash FROM usuario", "DELETE FROM usuario"])
def test_o_postgres_recusa_mesmo_se_o_python_errar(con, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso.acao_do_usuario(con, _id(con, "ana")) as a:
        a.execute(sql)


def test_o_postgres_nao_alcanca_quem_esta_fora_da_secretaria(con):
    with acesso.acao_do_usuario(con, _id(con, "ana")) as a:
        assert a.execute("UPDATE usuario SET acesso_bloqueado_em = 'x'").rowcount == 2                     # só comum e colega
    assert [n for n in PESSOAS if _linha(con, n)["acesso_bloqueado_em"]] == ["comum", "colega"]
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("UPDATE usuario SET cria_acessos = TRUE WHERE papel = 'central'")


# ---- a tela

def _senhas(texto):
    return urlencode({"senha": texto, "senha2": texto})

def _pede(fonte, cookie, metodo="GET", corpo="", consulta="", rota="/usuarios"):
    return tela.tratar({"rawPath": BASE + rota, "rawQueryString": consulta, "body": corpo, "requestContext": {"http": {"method": metodo}}, "cookies": [f"{tela.COOKIE}={cookie}"]},
                       fonte, SEGREDO, BASE)


def test_a_tela_mostra_a_cada_um_so_o_que_ele_pode_e_fecha_a_sessao_de_quem_perdeu_o_acesso(con):
    fonte = tela.fonte_direta(con)
    sessao = {n: tela.abrir_sessao(SEGREDO, _id(con, n)) for n in PESSOAS}
    token = lambda n: tela.token_do_formulario(SEGREDO, sessao[n])  # noqa: E731
    central, ana = _pede(fonte, sessao["central"])["body"], _pede(fonte, sessao["ana"])["body"]
    assert "Secretaria, e cria os acessos dela" in central and "Deixar criar os acessos da secretaria" in central and "Tirar o poder de criar acessos" in central
    assert 'name="papel"' not in ana and "poder de criar" not in ana and "educacao@teste.invalid" not in ana and ana.count("Bloquear o acesso") == 2
    assert _pede(fonte, sessao["comum"])["statusCode"] == 404 and f'href="{BASE}/usuarios"' not in _pede(fonte, sessao["comum"], rota="/")["body"]
    assert f'href="{BASE}/usuarios"' in _pede(fonte, sessao["ana"], rota="/")["body"]
    # o formulário mexido à mão: outra secretaria e outro perfil são ignorados, e o usuário nasce comum e na secretaria dela
    r = _pede(fonte, sessao["ana"], "POST", f"token={token('ana')}&nome=N&email=n%40teste.invalid&papel=responsavel&secretaria=educacao&" + _senhas(CHAVE))
    assert r["statusCode"] == 303 and (_linha(con, "n")["cria_acessos"], _linha(con, "n")["secretaria_id"]) == (False, _linha(con, "ana")["secretaria_id"])
    r = _pede(fonte, sessao["ana"], "POST", f"token={token('ana')}&acao=mudar&alvo={_id(con, 'educacao')}&muda=bloquear")
    assert r["statusCode"] == 403 and "Você não pode mudar este usuário." in r["body"] and _linha(con, "educacao")["acesso_bloqueado_em"] is None
    r = _pede(fonte, sessao["ana"], "POST", f"token={token('ana')}&acao=mudar&alvo={_id(con, 'comum')}&muda=dar")
    assert r["statusCode"] == 403 and _linha(con, "comum")["cria_acessos"] is False
    assert _pede(fonte, sessao["ana"], "POST", f"token=errado&acao=mudar&alvo={_id(con, 'comum')}&muda=bloquear")["statusCode"] == 403
    # bloqueado: a sessão aberta fecha no pedido seguinte
    r = _pede(fonte, sessao["central"], "POST", f"token={token('central')}&acao=mudar&alvo={_id(con, 'comum')}&muda=bloquear")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"feito=bloquear&quem={_id(con, 'comum')}")
    r = _pede(fonte, sessao["comum"], rota="/processos")
    assert r["statusCode"] == 303 and r["headers"]["location"] == f"{BASE}/entrar" and "Max-Age=0" in r["cookies"][0]
    # senha trocada: a sessão de antes fecha, e a de depois abre
    velha = tela.abrir_sessao(SEGREDO, _id(con, "colega"), time.time() - 60)
    assert _pede(fonte, velha, rota="/processos")["statusCode"] == 200
    assert _pede(fonte, sessao["ana"], "POST", f"token={token('ana')}&acao=mudar&alvo={_id(con, 'colega')}&muda=senha&" + _senhas(NOVA))["statusCode"] == 303
    assert _pede(fonte, velha, rota="/processos")["statusCode"] == 303
    assert _pede(fonte, tela.abrir_sessao(SEGREDO, _id(con, "colega"), time.time() + 1), rota="/processos")["statusCode"] == 200
    assert not re.search(NOVA, _pede(fonte, sessao["ana"])["body"])


def _cargo(con, nome):
    return tuple(dict(con.execute("SELECT cargo, matricula FROM usuario WHERE email = %s", (f"{nome}@teste.invalid",)).fetchone()).values())


def _identifica(con, quem, alvo, cargo="Agente administrativo", matricula="1234-5"):
    return compras_banco.executar(con, "acesso.identificar_usuario", {"usuario_id": _id(con, quem), "alvo_id": _id(con, alvo), "cargo": cargo, "matricula": matricula})


@pytest.mark.parametrize(("quem", "alvo"), [("central", "central"), ("central", "outro.central"), ("central", "ana"), ("ana", "ana"), ("ana", "bia"), ("ana", "comum")])
def test_o_cargo_e_a_matricula_sao_gravados_por_quem_cuida_dos_usuarios(con, quem, alvo):
    senha = _linha(con, alvo)["senha_hash"]
    assert _identifica(con, quem, alvo, cargo="  Agente   administrativo ") == {"mudou": True}
    assert _cargo(con, alvo) == ("Agente administrativo", "1234-5") and _linha(con, alvo)["senha_hash"] == senha
    assert _identifica(con, quem, alvo, cargo="", matricula="") == {"mudou": True} and _cargo(con, alvo) == (None, None)


@pytest.mark.parametrize(("quem", "alvo"), [("ana", "educacao"), ("ana", "central"), ("comum", "comum"), ("comum", "colega")])
def test_o_cargo_e_a_matricula_ficam_fora_do_alcance_de_quem_nao_cuida(con, quem, alvo):
    assert _identifica(con, quem, alvo)["mudou"] is False and _cargo(con, alvo) == (None, None)


def test_a_matricula_grande_demais_e_recusada_com_o_limite(con):
    assert _identifica(con, "central", "ana", matricula="9" * 31) == {"mudou": False, "motivo": "invalido", "texto": "a matrícula pode ter até 30 letras e números"}
