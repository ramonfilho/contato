"""A troca da senha (27/12/2026): a própria pessoa troca a dela dizendo a atual, quem administra os acessos troca a de quem esqueceu, e a entrada diz a quem pedir."""
import datetime as dt
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import tela_do_piloto as tela
from contato import tela_dos_acessos, usuarios_na_tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from tests.vizinhos import TempoDoModulo
from tests.test_registro_de_acesso import BASE, CHAVE, SEGREDO, _id, _pede, con  # noqa: F401 - a mesma prefeitura de teste

NOVA, OUTRA_NOVA = "chave-nova-do-teste", "outra-chave-do-teste"
NEGADO = {"mudou": False, "motivo": "negado"}


@pytest.fixture
def equipe(con):  # noqa: F811
    """As pessoas de sempre, mais uma colega da Central de compras e a conta da Bring, que vê o custo de IA."""
    prefeitura = acesso.carregar_cadastro()["prefeitura"]["slug"]
    for nome, ve_custo in (("colega.central", False), ("bring", True)):
        acesso.criar_usuario(con, prefeitura=prefeitura, email=f"{nome}@teste.invalid", nome=nome, papel="central", senha_clara=CHAVE, ve_custo=ve_custo)
    return con


def _entra(con, nome, senha):  # noqa: F811
    return compras_banco.executar(con, "acesso.entrar", {"email": f"{nome}@teste.invalid", "chave": senha})["entrou"]


def _muda(con, quem, alvo, **mudanca):  # noqa: F811
    return compras_banco.executar(con, "acesso.mudar_usuario", {"usuario_id": _id(con, quem), "alvo_id": _id(con, alvo), **mudanca})


def _abre(con, sessao, rota="/"):  # noqa: F811
    return tela.tratar({"requestContext": {"http": {"method": "GET"}}, "rawPath": BASE + rota, "cookies": [f"{tela.COOKIE}={sessao}"]}, tela.fonte_direta(con), SEGREDO, BASE)


def _minha(con, quem, atual=CHAVE, nova=NOVA, repetida=None):  # noqa: F811
    return _pede(con, "/minha-senha", quem, "POST", {"senha_atual": atual, "senha": nova, "senha2": nova if repetida is None else repetida})


def _da_pessoa(con, quem, alvo, nova=NOVA, repetida=None):  # noqa: F811
    return _pede(con, "/usuarios", quem, "POST", {"acao": "mudar", "muda": "senha", "alvo": str(_id(con, alvo)), "senha": nova, "senha2": nova if repetida is None else repetida})


def _envelhece(con, nome):  # noqa: F811
    """Uma sessão aberta uma hora atrás, como a de quem está com a página aberta em outro computador."""
    return tela.abrir_sessao(SEGREDO, _id(con, nome), dt.datetime.now().timestamp() - 3600)


@pytest.mark.parametrize("quem", ["central", "ana", "comum", "bring"])
def test_cada_pessoa_troca_a_propria_senha_e_so_o_navegador_dela_continua_aberto(equipe, quem):
    aberta = _envelhece(equipe, quem)
    assert _abre(equipe, aberta)["statusCode"] == 200
    r = _minha(equipe, quem)
    assert r["statusCode"] == 303 and r["headers"]["location"] == f"{BASE}/minha-senha?feito=trocada" and "registro" not in r
    nova_sessao = r["cookies"][0].split(";")[0].partition("=")[2]
    assert _abre(equipe, nova_sessao)["statusCode"] == 200
    fechada = _abre(equipe, aberta)
    assert fechada["statusCode"] == 303 and fechada["headers"]["location"] == f"{BASE}/entrar"
    assert _entra(equipe, quem, NOVA) is True and _entra(equipe, quem, CHAVE) is False
    linha = equipe.execute("SELECT o_que, pagina, usuario_id, processo_id FROM registro_de_acesso WHERE pagina = 'minha-senha' ORDER BY id DESC").fetchone()
    assert (linha["o_que"], linha["usuario_id"]) == ("mudou", _id(equipe, quem))
    assert tela_dos_acessos.frase({**linha, "detalhe": None}, {}) == "Trocou a própria senha"
    assert NOVA not in str([dict(l) for l in equipe.execute("SELECT to_jsonb(r) AS l FROM registro_de_acesso r").fetchall()])


def test_a_senha_atual_errada_nao_troca_nada_e_na_quinta_a_conta_espera(equipe):
    for n in range(5):
        r = _minha(equipe, "comum", atual="nao-e-esta-senha")
        assert r["statusCode"] == 400 and "A senha atual não confere." in r["body"] and "nao-e-esta-senha" not in r["body"] and NOVA not in r["body"], n
    r = _minha(equipe, "comum")
    assert r["statusCode"] == 429 and "daqui a 15 minutos" in r["body"] and _entra(equipe, "comum", CHAVE) is False
    detalhes = [l["detalhe"] for l in equipe.execute("SELECT detalhe FROM registro_de_acesso WHERE pagina = 'minha-senha' ORDER BY id").fetchall()]
    assert detalhes == ["senha-atual-errada"] * 5 + ["senha-errada-cinco-vezes"]
    # passada a espera, a senha de sempre continua valendo para trocar
    depois = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=16)
    acesso.trocar_a_propria_senha(equipe, _id(equipe, "comum"), atual=CHAVE, nova=NOVA, agora=depois)
    assert _entra(equipe, "comum", NOVA) is True


@pytest.mark.parametrize("campos,frase", [
    ({"atual": ""}, "Digite a sua senha atual."), ({"nova": "curta"}, usuarios_na_tela.SENHA_CURTA), ({"repetida": OUTRA_NOVA}, visual.SENHAS_DIFERENTES),
    ({"nova": CHAVE}, "A senha nova é igual à atual."),
])
def test_a_senha_nova_fora_da_regra_volta_com_a_frase_no_campo(equipe, campos, frase):
    antes = equipe.execute("SELECT senha_hash FROM usuario WHERE id = %s", (_id(equipe, "ana"),)).fetchone()
    r = _minha(equipe, "ana", **campos)
    assert r["statusCode"] == 400 and f'data-ui-erro="{frase}' in r["body"] and all(s not in r["body"] for s in (CHAVE, NOVA, OUTRA_NOVA))
    assert equipe.execute("SELECT senha_hash FROM usuario WHERE id = %s", (_id(equipe, "ana"),)).fetchone() == antes


def test_quem_administra_troca_a_senha_ate_de_outra_pessoa_da_central_e_ela_sai_de_onde_estava(equipe):
    aberta = _envelhece(equipe, "colega.central")
    r = _da_pessoa(equipe, "central", "colega.central")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"feito=senha&quem={_id(equipe, 'colega.central')}")
    assert _abre(equipe, aberta)["statusCode"] == 303 and _entra(equipe, "colega.central", NOVA) is True and _entra(equipe, "colega.central", CHAVE) is False
    assert _da_pessoa(equipe, "ana", "comum", OUTRA_NOVA)["statusCode"] == 303 and _entra(equipe, "comum", OUTRA_NOVA) is True
    lido = compras_banco.executar(equipe, "registro_de_acesso.ler", {"usuario_id": _id(equipe, "central"), "o_que": "mudou"})
    frases = {tela_dos_acessos.frase(l, {x["id"]: x["nome"] for x in lido["pessoas"]}) for l in lido["linhas"]}
    assert {"Trocou a senha de colega.central", "Trocou a senha de comum"} <= frases
    assert _da_pessoa(equipe, "central", "comum", NOVA, OUTRA_NOVA)["statusCode"] == 400 and _entra(equipe, "comum", OUTRA_NOVA) is True


def test_ninguem_troca_por_aqui_a_propria_senha_a_da_bring_nem_a_de_quem_nao_administra(equipe):
    for quem, alvo in (("central", "central"), ("central", "bring"), ("ana", "ana"), ("ana", "central"), ("ana", "educacao")):
        assert _da_pessoa(equipe, quem, alvo)["statusCode"] == 403 and _entra(equipe, alvo, CHAVE) is True, (quem, alvo)
    assert _da_pessoa(equipe, "comum", "educacao")["statusCode"] == 404
    # a troca da senha não abre as outras mudanças: a conta da Central continua sem bloqueio e sem apagar pela tela
    assert _muda(equipe, "central", "colega.central", bloqueado=True) == NEGADO and _muda(equipe, "central", "colega.central", cria_acessos=True) == NEGADO
    assert _pede(equipe, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "apagar", "palavra": "APAGAR", "alvo": str(_id(equipe, "colega.central"))})["statusCode"] == 403


def test_a_conta_apagada_nao_volta_com_senha_nova_nem_desbloqueada(equipe):
    alvo = _id(equipe, "educacao")
    acesso.apagar_conta(equipe, _id(equipe, "central"), alvo)
    for mudanca in ({"senha": NOVA}, {"bloqueado": False}):
        assert compras_banco.executar(equipe, "acesso.mudar_usuario", {"usuario_id": _id(equipe, "central"), "alvo_id": alvo, **mudanca}) == NEGADO
    assert compras_banco.executar(equipe, "acesso.trocar_a_propria_senha", {"usuario_id": alvo, "atual": CHAVE, "nova": NOVA}) == NEGADO


def test_o_postgres_so_deixa_o_central_mudar_a_colega_mesmo_se_o_python_errar(equipe):
    with acesso.acao_do_usuario(equipe, _id(equipe, "central")) as a:
        mudou = {l["email"].split("@")[0] for l in a.execute("UPDATE usuario SET erros_seguidos = 0 RETURNING email").fetchall()}
    assert mudou == {"ana", "comum", "educacao", "colega.central"}      # nem ele mesmo, nem a conta da Bring
    with acesso.acao_do_usuario(equipe, _id(equipe, "ana")) as a:
        assert {l["email"] for l in a.execute("UPDATE usuario SET erros_seguidos = 0 RETURNING email").fetchall()} == {"comum@teste.invalid"}


def test_a_tela_de_usuarios_oferece_a_troca_de_quem_ela_alcanca_e_leva_cada_um_a_dele(equipe):
    corpo = _pede(equipe, "/usuarios", "central")["body"]
    ofertas = {n: f'aria-label="Trocar a senha de {n}"' in corpo for n in ("ana", "comum", "colega.central", "central", "bring")}
    assert ofertas == {"ana": True, "comum": True, "colega.central": True, "central": False, "bring": False}
    assert corpo.count("Trocar a minha senha") == 1 and usuarios_na_tela.QUEM_DIGITA in corpo and corpo.count('value="apagar"') == 3
    assert usuarios_na_tela.MINIMO_DA_SENHA == acesso.TAMANHO_MINIMO_DA_SENHA
    for quem in ("ana", "comum", "central", "bring"):
        assert f'href="{BASE}/minha-senha"' in _pede(equipe, "/compras", quem)["body"], quem
    pagina = _pede(equipe, "/minha-senha", "comum")["body"]
    assert all(f'name="{c}" type="password"' in pagina for c in ("senha_atual", "senha", "senha2"))
    assert "A sua senha foi trocada." in _pede(equipe, "/minha-senha", "comum", consulta="feito=trocada")["body"]


def test_a_entrada_diz_a_quem_pedir_quando_a_senha_foi_esquecida(equipe):
    corpo = _pede(equipe, "/entrar")["body"]
    assert visual.ESQUECEU_A_SENHA in corpo and "esqueci-a-senha" not in corpo
    velho = _pede(equipe, "/esqueci-a-senha")
    assert velho["statusCode"] == 303 and velho["headers"]["location"] == f"{BASE}/entrar"
    assert _pede(equipe, "/minha-senha")["statusCode"] == 303      # quem não entrou vai para a entrada


@pytest.mark.parametrize("campos", ["acesso_bloqueado_em = 'x'", "bloqueado_ate = '2099-01-01T00:00:00-03:00'", "sessoes_valem_desde = 9999999999", "erros_seguidos = 4", "cria_acessos = TRUE"])
def test_o_banco_nao_deixa_o_central_bloquear_a_colega_por_nenhuma_coluna(equipe, campos):
    """A regra existe para a troca da senha, e só aceita a linha do jeito que a troca a deixa."""
    with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso.acao_do_usuario(equipe, _id(equipe, "central")) as a:
        a.execute(f"UPDATE usuario SET {campos} WHERE id = %s", (_id(equipe, "colega.central"),))      # noqa: S608 - texto fixo deste teste
    assert _muda(equipe, "central", "colega.central", **{"senha": NOVA}) == {"mudou": True} and _entra(equipe, "colega.central", NOVA)


def _conteiner(con):  # noqa: F811
    """Uma cópia da tela na nuvem, com o acesso guardado por 60 segundos."""
    return tela.Fonte(tela.fonte_direta(con)._chamar, 60, disparar=lambda op, a: None)


def _pede_de(con, fonte, sessao, rota="/", metodo="GET", campos=None):  # noqa: F811
    corpo = {"body": urlencode({"token": tela.token_do_formulario(SEGREDO, sessao), **campos})} if campos is not None else {}
    return tela.tratar({"requestContext": {"http": {"method": metodo}}, "rawPath": BASE + rota, "headers": {"sec-fetch-site": "same-origin"}, "cookies": [f"{tela.COOKIE}={sessao}"], **corpo},
                       fonte, SEGREDO, BASE)


@pytest.mark.parametrize("rota", ["/", "/pedido", "/minha-senha", "/usuarios", "/fornecedores", "/busca", "/acessos", "/plano-anual"])
def test_a_sessao_velha_cai_na_hora_tambem_em_outro_conteiner(equipe, rota):
    """A cópia guardada do acesso valia 60 segundos, e nesse tempo a sessão de antes da troca seguia lendo e gravando pelos outros contêineres."""
    velha, outro = _envelhece(equipe, "colega.central"), _conteiner(equipe)
    antes = _pede_de(equipe, outro, velha, rota)["statusCode"]      # guarda a cópia
    assert antes in (200, 404) and outro._cascatas
    assert _da_pessoa(equipe, "central", "colega.central")["statusCode"] == 303
    r = _pede_de(equipe, outro, velha, rota)
    assert r["statusCode"] == 303 and "/entrar" in r["headers"]["location"] and "Max-Age=0" in str(r["cookies"])


def test_a_sessao_velha_nao_grava_pela_copia_guardada_de_outro_conteiner(equipe):
    velha, outro = _envelhece(equipe, "central"), _conteiner(equipe)
    _pede_de(equipe, outro, velha, "/usuarios")
    assert _minha(equipe, "central")["statusCode"] == 303
    r = _pede_de(equipe, outro, velha, "/usuarios", "POST", {"acao": "mudar", "muda": "bloquear", "alvo": str(_id(equipe, "comum"))})
    assert r["statusCode"] == 303 and "/entrar" in r["headers"]["location"] and _entra(equipe, "comum", CHAVE)
    # e quem entra pelo navegador que tem a sessão velha entra
    r = tela.tratar({"requestContext": {"http": {"method": "POST"}}, "rawPath": BASE + "/entrar", "headers": {"sec-fetch-site": "same-origin"}, "cookies": [f"{tela.COOKIE}={velha}"],
                     "body": urlencode({"email": "central@teste.invalid", "senha": NOVA})}, outro, SEGREDO, BASE)
    assert r["statusCode"] == 303 and "/entrar" not in r["headers"]["location"]


def test_a_sessao_do_mesmo_segundo_da_troca_cai_e_a_que_entra_nele_vale(equipe, monkeypatch):
    agora = int(time.time()) + 0.2
    for programa in (acesso, tela, compras_banco):      # o relógio parado é o dos três programas que dizem a hora na entrada
        monkeypatch.setattr(programa, "time", TempoDoModulo(time=lambda: agora))
    velha = tela.abrir_sessao(SEGREDO, _id(equipe, "colega.central"), agora)
    assert _muda(equipe, "central", "colega.central", **{"senha": NOVA}) == {"mudou": True}
    assert "/entrar" in _abre(equipe, velha)["headers"]["location"]
    r = _pede(equipe, "/entrar", metodo="POST", campos={"email": "colega.central@teste.invalid", "senha": NOVA})
    assert r["statusCode"] == 303 and _abre(equipe, r["cookies"][0].split("=", 1)[1].split(";")[0])["statusCode"] == 200


def test_a_pagina_que_saiu_da_copia_guardada_pergunta_uma_vez_so_ao_banco(equipe):
    pedidos, direta = [], tela.fonte_direta(equipe)
    outro = tela.Fonte(lambda op, a, **mais: pedidos.append(op) or direta._chamar(op, a, **mais), 60, disparar=lambda op, a: None)
    sessao = _envelhece(equipe, "colega.central")
    _pede_de(equipe, outro, sessao, "/minha-senha")
    _pede_de(equipe, outro, sessao, "/minha-senha")
    _pede_de(equipe, outro, sessao, "/usuarios")
    assert pedidos == ["acesso.cascata", "acesso.sessao", "acesso.usuarios"]


def test_a_funcao_do_banco_de_antes_recusa_o_campo_novo_e_a_pagina_abre_assim_mesmo(equipe):
    """Os 11 segundos da publicação: a tela nova já manda a sessão, e a função de antes não a conhece, nem a operação acesso.sessao."""
    direta = tela.fonte_direta(equipe)

    def de_antes(op, a, **mais):
        if "sessao" in a or op == "acesso.sessao":
            raise tela.FonteIndisponivel(f"{op} recusado: EventoInvalido: {op} recebe so usuario_id")
        return direta._chamar(op, a, **mais)
    outro, sessao = tela.Fonte(de_antes, 60, disparar=lambda op, a: None), _envelhece(equipe, "colega.central")
    assert [_pede_de(equipe, outro, sessao, r)["statusCode"] for r in ("/usuarios", "/minha-senha", "/minha-senha")] == [200, 200, 200]
