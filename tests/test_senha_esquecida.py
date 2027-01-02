"""Quem esqueceu a senha troca a própria senha (27/12/2026): o código no e-mail, a troca, os limites e a resposta igual para quem não tem cadastro. O envio é de mentira."""
import re
import secrets

import pytest
from psycopg.conninfo import make_conninfo

from contato import acesso_do_piloto as acesso
from contato import aviso_de_lentidao, db, envio_de_email, senha_esquecida
from contato import tela_da_senha_esquecida as paginas
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco, compras_migracao
from tests.test_registro_de_acesso import CHAVE, _id, _pede, con  # noqa: F401 - a mesma prefeitura de teste
from tests.test_troca_da_senha import NOVA, OUTRA_NOVA, _entra  # noqa: F401
from tests.test_troca_da_senha import equipe as do_dono  # noqa: F401

PEDIR, TROCAR = paginas.ROTA, paginas.ROTA_DO_CODIGO
ENDERECO = "200.1.2.3"


@pytest.fixture
def equipe(do_dono, banco_url):  # noqa: F811
    """A mesma prefeitura, numa conexão aberta com o usuário do ar (compras_app), que não é dono de nada. Tudo o que se grava e se lê aqui passa pelas permissões da nuvem."""
    papel = f"teste_compras_app_{secrets.token_hex(4)}"
    chave_do_papel = secrets.token_hex(12)
    compras_migracao.conceder(do_dono, chave_do_papel, papel)
    con = db.abrir(make_conninfo(banco_url, **{"user": papel, "password": chave_do_papel}))
    assert tuple(con.execute("SELECT current_user AS u, session_user AS s").fetchone()) == (papel, papel)
    yield con
    con.close()
    do_dono.execute(f'DROP OWNED BY "{papel}"')
    do_dono.execute(f'DROP ROLE "{papel}"')


@pytest.fixture
def caixa(monkeypatch):
    """O envio de mentira: guarda o que sairia, e falha quando o teste manda."""
    caixa = type("Caixa", (list,), {"fora": False})()

    def mentira(remetente, para, assunto, texto):
        if caixa.fora:
            raise ConnectionError(f"nao deu para {para}")
        caixa.append((para, assunto, texto))
        return "numero-da-mensagem"
    monkeypatch.setenv(envio_de_email.VARIAVEL_DO_REMETENTE, "sistema@exemplo.invalid")
    monkeypatch.setattr(envio_de_email, "pela_aws", mentira)
    return caixa


def _pedido(con, nome, endereco=ENDERECO):  # noqa: F811
    return _pede(con, PEDIR, metodo="POST", campos={"email": f"{nome}@teste.invalid"}, endereco=endereco)


def _codigo(caixa, qual=-1):
    return re.search(r"^\d{6}$", caixa[qual][2], re.M).group()


def _troca(con, nome, codigo, nova=NOVA, repete=None, endereco=ENDERECO):  # noqa: F811
    return _pede(con, TROCAR, metodo="POST", campos={"email": f"{nome}@teste.invalid", "codigo": codigo, "senha": nova, "senha2": repete or nova}, endereco=endereco)


def _passam(con, minutos):  # noqa: F811
    con.execute("UPDATE codigo_da_senha SET pedido_em = pedido_em - make_interval(mins => %(m)s), vence_em = vence_em - make_interval(mins => %(m)s)", {"m": minutos})
    con.commit()


def _errado(codigo):
    return f"{(int(codigo) + 1) % 10 ** 6:06d}"


@pytest.mark.parametrize("nome", ["comum", "central", "bring"])
def test_quem_esqueceu_troca_a_propria_senha_com_o_codigo_do_email(equipe, caixa, nome):
    aberta = tela.abrir_sessao("s" * 40, _id(equipe, nome))
    assert _pedido(equipe, nome)["statusCode"] == 200
    para, assunto, texto = caixa[0]
    assert (para, len(caixa)) == (f"{nome}@teste.invalid", 1) and "http" not in texto and "Contagem" in texto and "Se não foi você" in texto and _codigo(caixa) not in assunto
    volta = _troca(equipe, nome, _codigo(caixa)[:3] + " " + _codigo(caixa)[3:])
    assert volta["statusCode"] == 303 and volta["headers"]["location"].endswith("/entrar?feito=senha") and "Max-Age=0" in volta["cookies"][0]
    assert _entra(equipe, nome, NOVA) and not _entra(equipe, nome, CHAVE)
    with pytest.raises(acesso.AcessoNegado):        # a sessão aberta antes acabou
        acesso.conferir_sessao(equipe, {"usuario_id": _id(equipe, nome), "aberta_em": tela._abertura_da_sessao(aberta)})
    assert visual.SENHA_TROCADA in _pede(equipe, "/entrar", consulta="feito=senha")["body"]


def test_o_codigo_vale_15_minutos_uma_vez_e_so_para_a_pessoa(equipe, caixa):
    _pedido(equipe, "comum")
    certo = _codigo(caixa)
    assert _troca(equipe, "central", certo)["statusCode"] == 400            # trocado de pessoa, sem pedido dela
    _pedido(equipe, "central")
    assert certo == _codigo(caixa) or _troca(equipe, "central", certo)["statusCode"] == 400
    assert _troca(equipe, "comum", certo)["statusCode"] == 303
    assert _troca(equipe, "comum", certo, OUTRA_NOVA)["statusCode"] == 400 and _entra(equipe, "comum", NOVA)
    _passam(equipe, 14)
    assert _troca(equipe, "central", _codigo(caixa))["statusCode"] == 303
    _pedido(equipe, "bring")
    _passam(equipe, 15)
    vencido = _troca(equipe, "bring", _codigo(caixa))
    assert vencido["statusCode"] == 400 and paginas.CODIGO_ERRADO in vencido["body"] and _entra(equipe, "bring", CHAVE)
    assert paginas.VALE_MINUTOS == senha_esquecida.VALE_MINUTOS


def test_dois_pedidos_seguidos_o_clique_repetido_nao_manda_outro_e_depois_so_o_mais_novo_vale(equipe, caixa):
    _pedido(equipe, "comum")
    assert _pedido(equipe, "comum")["statusCode"] == 200 and len(caixa) == 1
    _passam(equipe, 2)
    _pedido(equipe, "comum")
    velho, novo = _codigo(caixa, 0), _codigo(caixa, 1)
    assert velho == novo or _troca(equipe, "comum", velho)["statusCode"] == 400
    assert _troca(equipe, "comum", novo)["statusCode"] == 303


def test_a_conta_apagada_bloqueada_ou_com_a_senha_ja_trocada_nao_usa_o_codigo(equipe, caixa):
    central = _id(equipe, "central")
    for nome, muda in (("comum", lambda alvo: acesso.mudar_usuario(equipe, central, alvo, bloqueado=True)), ("colega.central", lambda alvo: acesso.mudar_usuario(equipe, central, alvo, senha_clara=OUTRA_NOVA))):
        _pedido(equipe, nome)
        muda(_id(equipe, nome))
        assert _troca(equipe, nome, _codigo(caixa))["statusCode"] == 400, nome
    outro = _id(equipe, "comum")
    acesso.mudar_usuario(equipe, central, outro, bloqueado=False)
    _passam(equipe, 2)
    _pedido(equipe, "comum")
    acesso.apagar_conta(equipe, central, outro)
    assert _troca(equipe, "comum", _codigo(caixa))["statusCode"] == 400
    _passam(equipe, 2)
    _pedido(equipe, "comum")
    assert caixa[-1][0] == paginas.CAIXA_DE_TESTE


def test_a_tela_responde_igual_para_quem_nao_tem_cadastro(equipe, caixa):
    def iguais(faz):
        a, b = faz("comum"), faz("ninguem")
        assert a["statusCode"] == b["statusCode"] and a["body"].replace("comum@", "ninguem@") == b["body"] and a.get("cookies") == b.get("cookies")
        return a
    iguais(lambda nome: _pedido(equipe, nome))
    assert [c[0] for c in caixa] == ["comum@teste.invalid", paginas.CAIXA_DE_TESTE] and "ninguem" not in caixa[1][2]
    certo = _codigo(caixa, 0)
    for _ in range(4):
        assert paginas.CODIGO_ERRADO in iguais(lambda nome: _troca(equipe, nome, _errado(certo) if nome == "comum" else _errado(_codigo(caixa, 1))))["body"]
    assert paginas.MUITOS_ERROS in iguais(lambda nome: _troca(equipe, nome, _errado(certo) if nome == "comum" else _errado(_codigo(caixa, 1))))["body"]
    assert _troca(equipe, "comum", certo)["statusCode"] == 400 and _entra(equipe, "comum", CHAVE)      # no quinto erro o código morre, e a senha de antes segue valendo
    for _ in range(2):
        _passam(equipe, 2)
        iguais(lambda nome: _pedido(equipe, nome))
    _passam(equipe, 2)
    assert iguais(lambda nome: _pedido(equipe, nome))["statusCode"] == 429 and len(caixa) == 6


class Recusa(Exception):
    """A recusa como a AWS devolve: o motivo em `response`, e uma frase que traz o e-mail da pessoa."""

    def __init__(self, motivo, para):
        super().__init__(f"An error occurred ({motivo}): the address {para} failed the check")
        self.response = {"Error": {"Code": motivo}}


@pytest.mark.parametrize("so_a_pessoa", [True, False], ids=["so-a-pessoa", "todo-mundo"])
@pytest.mark.parametrize("motivo", ["MessageRejected", "BadRequestException", "SendingPausedException", "TooManyRequestsException", "AccessDeniedException", "ConnectionError"])
def test_a_recusa_do_servico_de_email_nao_diz_quem_tem_cadastro_e_a_equipe_e_avisada(equipe, caixa, monkeypatch, capsys, motivo, so_a_pessoa):
    """No modo de teste da AWS o e-mail da pessoa é recusado e a caixa de teste aceita. Nada do que se faz depois do pedido pode sair diferente para quem tem cadastro."""
    aceito, tentados = _pedido(equipe, "central"), {}

    def servico(remetente, para, assunto, texto):
        tentados.setdefault("ninguem" if para == paginas.CAIXA_DE_TESTE else para.partition("@")[0], []).append(re.search(r"^\d{6}$", texto, re.M).group())
        if para != paginas.CAIXA_DE_TESTE or not so_a_pessoa:
            raise ConnectionError(f"nao deu para {para}") if motivo == "ConnectionError" else Recusa(motivo, para)
        return "numero-da-mensagem"
    monkeypatch.setattr(envio_de_email, "pela_aws", servico)

    def iguais(faz):
        a, b = ({**r, "body": r["body"].replace(f"{nome}@", "alguem@")} for nome in ("comum", "ninguem") for r in [faz(nome)])
        assert a == b                                                                  # a resposta inteira: status, cabeçalhos, cookies e corpo
        return a
    erra = lambda nome: _troca(equipe, nome, _errado(tentados[nome][-1]))              # noqa: E731
    pedidos = [iguais(lambda nome: _pedido(equipe, nome)), iguais(lambda nome: _pedido(equipe, nome))]           # o segundo é o clique repetido
    assert pedidos[0] == pedidos[1] == {**aceito, "body": aceito["body"].replace("central@", "alguem@")}         # a mesma página de quando o e-mail sai
    assert [paginas.CODIGO_ERRADO in iguais(erra)["body"] for _ in range(4)] == [True] * 4 and paginas.MUITOS_ERROS in iguais(erra)["body"]
    for esperado in (200, 200, 429):
        _passam(equipe, 2)
        pedidos.append(iguais(lambda nome: _pedido(equipe, nome)))
        assert pedidos[-1]["statusCode"] == esperado
    for pagina in pedidos:
        assert paginas.QUEM_AJUDA in pagina["body"] and not re.search(r"tent(e|ar)\b|de novo|novamente|outra vez|(peça|pedir) outro", pagina["body"], re.I)
    assert len(tentados["comum"]) == len(tentados["ninguem"]) == 3 and _entra(equipe, "comum", CHAVE)
    guardado = "SELECT count(*) AS pedidos, sum(erros) AS erros, count(usado_em) AS usados FROM codigo_da_senha WHERE pessoa = %s"
    assert len({tuple(equipe.execute(guardado, (senha_esquecida._resumo("pessoa", f"{nome}@teste.invalid"),)).fetchone()) for nome in ("comum", "ninguem")}) == 1
    falhas = "SELECT count(*) AS n FROM registro_de_acesso WHERE usuario_id = %s AND detalhe = 'email-nao-saiu'"
    assert equipe.execute(falhas, (_id(equipe, "comum"),)).fetchone()["n"] == 3           # é onde a equipe vê quem ficou sem o código

    linhas, emails = [(1000.0 + n, x) for n, x in enumerate(capsys.readouterr().err.splitlines())], []
    monkeypatch.setenv(aviso_de_lentidao.VARIAVEL_DO_TOPICO, "arn:de:mentira")
    aviso_de_lentidao.conferir(agora=lambda: 1200.0, mandar=lambda *email: emails.append(email),
                               ler=lambda grupos, frases, inicio, fim: [x for x in linhas if inicio <= x[0] < fim and any(f in x[1] for f in frases)])
    [(assunto, corpo)] = emails
    quantos = 3 if so_a_pessoa else 6
    assert assunto == aviso_de_lentidao.ASSUNTO_RECUSA and f"recusou {quantos} e-mails" in corpo and f"{motivo} ({quantos})" in corpo and "@" not in corpo


def test_quem_errou_uma_vez_acerta_na_segunda_e_o_erro_na_senha_nao_gasta_o_codigo(equipe, caixa):
    _pedido(equipe, "comum")
    certo = _codigo(caixa)
    for codigo, nova, repete, frase in (("12345", NOVA, None, paginas.SEIS_NUMEROS), (certo, "curta", None, paginas.SENHA_CURTA), (certo, NOVA, OUTRA_NOVA, visual.SENHAS_DIFERENTES), (_errado(certo), NOVA, None, paginas.CODIGO_ERRADO)):
        volta = _troca(equipe, "comum", codigo, nova, repete)
        assert volta["statusCode"] == 400 and frase in volta["body"] and nova not in volta["body"]
    assert _troca(equipe, "comum", certo)["statusCode"] == 303


def test_mil_tentativas_nao_entram_e_nao_enchem_a_caixa_da_pessoa(equipe, caixa):
    for n in range(900):
        _pedido(equipe, "comum" if n % 2 else f"inventado{n}")
        _troca(equipe, "comum", _errado(_codigo(caixa, 0)))
    assert len([c for c in caixa if c[0] == "comum@teste.invalid"]) <= 3 and len(caixa) <= 400 and _entra(equipe, "comum", CHAVE)
    assert _pedido(equipe, "central")["statusCode"] == 429 and _pedido(equipe, "central", "200.9.9.9")["statusCode"] == 200      # o endereço espera, e o de outra rede não
    assert _entra(equipe, "comum", CHAVE)                                    # errar o código não bloqueia a entrada


def test_o_registro_de_acesso_diz_de_quem_foi_sem_o_codigo_nem_a_senha(equipe, caixa):
    _pedido(equipe, "comum")
    _troca(equipe, "comum", _errado(_codigo(caixa)))
    _troca(equipe, "comum", _codigo(caixa))
    linhas = equipe.execute("SELECT usuario_id, o_que, pagina, detalhe, host(endereco) AS de, registro_de_acesso::text AS tudo FROM registro_de_acesso ORDER BY id DESC LIMIT 3").fetchall()[::-1]
    assert [(x["usuario_id"], x["o_que"], x["pagina"], x["detalhe"], x["de"]) for x in linhas] == [
        (_id(equipe, "comum"), o_que, "esqueci-a-senha", porque, ENDERECO) for o_que, porque in (("abriu", "pediu-o-codigo"), ("recusado", "codigo-que-nao-vale"), ("mudou", "trocou-a-senha-com-o-codigo"))]
    guardado = str(equipe.execute("SELECT codigo_da_senha::text AS t FROM codigo_da_senha").fetchall()) + str([x["tudo"] for x in linhas])
    assert not any(x in guardado for x in ("comum@", NOVA, ENDERECO + '"', f",{_codigo(caixa)},"))
    lido = compras_banco.executar(equipe, "registro_de_acesso.ler", {"usuario_id": _id(equipe, "central")})
    assert lido["leu"] and "trocou-a-senha-com-o-codigo" in str(lido)


def test_sem_remetente_a_tela_diz_a_quem_pedir_e_o_erro_do_servico_nao_leva_o_email_ao_log(equipe, caixa, monkeypatch, capsys):
    caixa.fora = True
    _pedido(equipe, "comum")
    assert "ConnectionError" in (log := capsys.readouterr().err) and "comum@" not in log
    monkeypatch.delenv(envio_de_email.VARIAVEL_DO_REMETENTE)
    assert paginas.EMAIL_NAO_SAIU in _pedido(equipe, "central")["body"]
    assert f'href="/prefeituras/compras{PEDIR}"' in _pede(equipe, "/entrar")["body"] and _pede(equipe, TROCAR)["statusCode"] == 200


def test_as_120_pessoas_da_prefeitura_pedem_na_mesma_hora_pelo_mesmo_endereco(equipe, do_dono, caixa):  # noqa: F811
    """O primeiro dia do teste: a prefeitura inteira sai para a internet por um endereço só. Cada pessoa pede até três vezes na mesma hora, e ninguém espera por causa dos outros."""
    do_dono.execute("INSERT INTO usuario (email, nome, papel, prefeitura_id, secretaria_id, senha_hash) SELECT 'pessoa' || n || '@teste.invalid', 'Pessoa ' || n, u.papel, u.prefeitura_id, "
                    "u.secretaria_id, u.senha_hash FROM usuario u, generate_series(1, 120) n WHERE u.email = 'comum@teste.invalid'")
    do_dono.commit()
    for vez in range(3):
        assert {_pedido(equipe, f"pessoa{n}")["statusCode"] for n in range(1, 121)} == {200}
        assert len({para for para, _a, _t in caixa}) == 120 and len(caixa) == 120 * (vez + 1)
        _passam(equipe, 2)
    assert _troca(equipe, "pessoa120", _codigo(caixa))["statusCode"] == 303 and _entra(equipe, "pessoa120", NOVA)
    dia = dict(senha_esquecida.LIMITE_DO_ENDERECO)[24 * 60]
    assert dia >= 120 * dict(senha_esquecida.LIMITE_DA_PESSOA)[24 * 60]      # no dia, cada uma chega ao limite dela antes do limite do endereço
    assert dict(senha_esquecida.LIMITE_DA_PESSOA) == {15: 3, 24 * 60: 10}


def test_da_primeira_a_oitava_senha_errada_a_entrada_responde_igual_para_quem_nao_tem_cadastro(equipe, caixa):
    errada = secrets.token_hex(8)

    def tenta(nome, digitada=errada):
        r = _pede(equipe, "/entrar", metodo="POST", campos={"email": f"{nome}@teste.invalid", "senha": digitada})
        return r["statusCode"], r["body"].replace(f"{nome}@", "alguem@"), r.get("cookies"), r["headers"]
    for vez in range(8):
        assert tenta("comum") == tenta("ninguem"), vez + 1
    certa = tenta("comum", CHAVE)
    assert certa == tenta("ninguem", CHAVE) and certa[0] == 401 and tela.NAO_ENTROU in certa[1] and "mesmo para a senha certa" in certa[1]
    assert equipe.execute("SELECT detalhe FROM registro_de_acesso WHERE usuario_id = %s ORDER BY id DESC LIMIT 1", (_id(equipe, "comum"),)).fetchone()["detalhe"] == "senha-errada-cinco-vezes"
    _pedido(equipe, "comum")       # quem se trancou do lado de fora cria a senha nova e entra na hora, sem esperar os 15 minutos
    assert _troca(equipe, "comum", _codigo(caixa))["statusCode"] == 303 and _entra(equipe, "comum", NOVA)


def test_a_conta_bloqueada_e_o_email_sem_cadastro_fazem_a_mesma_conta_da_senha(equipe, monkeypatch):
    """O tempo da resposta é o da conta da senha. Se um dos três a pulasse, a resposta mais rápida contaria quem tem cadastro."""
    feitas = []
    de_verdade = acesso.senha_confere
    monkeypatch.setattr(acesso, "senha_confere", lambda texto, guardada: feitas.append(guardada) or de_verdade(texto, guardada))
    for _ in range(7):
        assert not _entra(equipe, "comum", "errada-teste-999") and not _entra(equipe, "ninguem", "errada-teste-999")
    assert len(feitas) == 14


def test_nenhuma_frase_deste_caminho_manda_tentar_de_novo():
    frases = [v for m in (paginas, tela) for n, v in vars(m).items() if n.isupper() and isinstance(v, str)] + [paginas.pagina_do_pedido("/b"), paginas.pagina_do_codigo("/b", pediu=True)]
    assert not [f for f in frases if re.search(r"tent(e|ar) (de novo|novamente|outra vez)|tente ", f, re.I)]


def test_a_rotina_do_dia_apaga_os_pedidos_velhos_com_o_usuario_do_ar(equipe, caixa):
    _pedido(equipe, "comum")
    _passam(equipe, 24 * 60 + 1)
    _pedido(equipe, "central")
    compras_banco.executar(equipe, "teste.do_dia", {})
    assert equipe.execute("SELECT count(*) AS n FROM codigo_da_senha").fetchone()["n"] == 1


def test_as_duas_paginas_tem_no_aviso_de_lentidao_o_nome_que_a_pessoa_le():
    for rota, html in ((PEDIR, paginas.pagina_do_pedido("/b")), (TROCAR, paginas.pagina_do_codigo("/b", pediu=True))):
        assert f"<h1>{aviso_de_lentidao.TELAS[rota]}</h1>" in html
