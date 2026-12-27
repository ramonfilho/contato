"""A prova do login por secretaria (item 0.4 do fluxo da compra): cada secretaria lê e altera só o processo dela, e o setor central
vê e altera todos. Tudo passa pela função do banco com o usuário restrito, como na nuvem, e cada pessoa entra com e-mail e senha.
As 31 secretarias do cadastro são cruzadas duas a duas, e depois de cada tentativa o banco é comparado com o de antes."""
from __future__ import annotations

from dataclasses import dataclass, field

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import compras_banco, compras_migracao
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401 - piloto é a fixture do banco com o usuário restrito
from tests.test_processo_da_compra import AGORA, gravar_compra

SENHA = "senha-de-teste-123"
SISTEMA = "edital-com-ia"

@pytest.fixture(autouse=True)
def sem_a_trava_das_etapas(monkeypatch):
    """Aqui se testa o movimento em si. Que ele só vale depois do edital pronto está em tests/test_compra_em_andamento.py."""
    from contato import processo_da_compra as p
    monkeypatch.setattr(p, "PRIMEIRA_ETAPA_FORA_DA_PAGINA", "pedido")


def chamar(op, **campos):
    return compras_banco.handler({"op": op, **campos})


def certo(op, **campos):
    resposta = chamar(op, **campos)
    assert resposta["ok"] is True, resposta
    return resposta["resultado"]


def entrar(email):
    r = certo("acesso.entrar", email=email, chave=SENHA)
    assert r["entrou"] is True
    return r["usuario"]["id"]


@dataclass
class Cidade:
    dono: psycopg.Connection
    url_do_app: str
    central: int = 0
    usuarios: dict[str, int] = field(default_factory=dict)   # secretaria: o id que o login devolveu
    processos: dict[str, int] = field(default_factory=dict)  # secretaria: o processo que ela abriu

    def retrato(self):
        """Tudo o que existe nas três tabelas do processo, lido pelo dono do banco, que a regra de acesso não filtra."""
        return {t: [tuple(l) for l in self.dono.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()]
                for t in ("processo", "movimento_do_processo", "compra_publicada_do_processo")}


def montar(piloto, monkeypatch, secretarias):  # noqa: F811
    """O banco do piloto com o cadastro inteiro, o central e uma pessoa por secretaria da lista, cada uma com um processo aberto por ela."""
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True  # cria as tabelas, o usuário restrito e o cadastro
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara=SENHA)
    for s in secretarias:
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{s}@teste.invalid", nome=s, papel="secretaria", secretaria=s,
                             senha_clara=SENHA)
    gravar_compra(con, "COMPRA-1")
    _ao_app(monkeypatch, dono, papel)
    c = Cidade(con, _url_do_app(dono, papel), central=entrar("central@teste.invalid"))
    for s in secretarias:
        c.usuarios[s] = entrar(f"{s}@teste.invalid")
        c.processos[s] = certo("processo.abrir", usuario_id=c.usuarios[s], sistema=SISTEMA, secretaria=s, referencia="2026/1", titulo=s)["id"]
        certo("processo.avancar", usuario_id=c.usuarios[s], processo_id=c.processos[s], para_etapa="conferencia")
        certo("processo.ligar_compra", usuario_id=c.central, processo_id=c.processos[s], chave_compra="COMPRA-1")
    return c


@pytest.fixture
def cidade(piloto, monkeypatch):  # noqa: F811
    """As 31 secretarias do cadastro."""
    secretarias = [s["slug"] for s in acesso.carregar_cadastro()["secretarias"]]
    assert len(secretarias) == 31
    c = montar(piloto, monkeypatch, secretarias)
    yield c
    c.dono.close()


@pytest.fixture
def duas(piloto, monkeypatch):  # noqa: F811
    """Só duas secretarias, para o teste que não precisa cruzar todas."""
    c = montar(piloto, monkeypatch, ["saude", "educacao"])
    yield c
    c.dono.close()


def test_cada_secretaria_le_so_o_processo_dela(cidade):
    for s, usuario in cidade.usuarios.items():
        lista = certo("acesso.processos", usuario_id=usuario, sistema=SISTEMA)["processos"]
        assert [(p["id"], p["secretaria_slug"]) for p in lista] == [(cidade.processos[s], s)]
        cascata = certo("acesso.cascata", usuario_id=usuario)
        assert [x["slug"] for x in cascata["secretarias"]] == [s]
        assert {x["slug"]: x["processos"] for x in cascata["sistemas"]}[SISTEMA] == 1
        for outra, processo in cidade.processos.items():
            lido = certo("processo.ler", usuario_id=usuario, processo_id=processo)
            if outra == s:
                assert lido["processo"]["secretaria_slug"] == s and len(lido["historico"]) == len(lido["compras_publicadas"]) == 1
            else:
                assert lido is None, f"{s} leu o processo de {outra}"


def test_nenhuma_secretaria_altera_o_processo_de_outra(cidade):
    antes = cidade.retrato()
    for s, usuario in cidade.usuarios.items():
        for outra, processo in cidade.processos.items():
            if outra == s:
                continue
            for op, campos in (("avancar", {"para_etapa": "edital"}), ("devolver", {"para_etapa": "pedido", "motivo": "Volta."}),
                               ("assinar", {}), ("ligar_compra", {"chave_compra": "COMPRA-1"})):
                resposta = chamar(f"processo.{op}", usuario_id=usuario, processo_id=processo, **campos)
                assert resposta["ok"] is False and "fora do alcance" in resposta["erro"], (s, outra, op, resposta)
            resposta = chamar("processo.abrir", usuario_id=usuario, sistema=SISTEMA, secretaria=outra, referencia="2026/9", titulo="x")
            assert resposta["ok"] is False and "fora do alcance" in resposta["erro"], (s, outra, resposta)
    assert cidade.retrato() == antes


def test_o_processo_de_outra_secretaria_responde_igual_ao_que_nao_existe(duas):
    usuario, alheio = duas.usuarios["saude"], duas.processos["educacao"]
    for op, campos in (("avancar", {"para_etapa": "edital"}), ("devolver", {"para_etapa": "pedido", "motivo": "Volta."}), ("assinar", {})):
        assert (chamar(f"processo.{op}", usuario_id=usuario, processo_id=alheio, **campos)
                == chamar(f"processo.{op}", usuario_id=usuario, processo_id=999_999, **campos))


def test_o_banco_recusa_a_escrita_alheia_mesmo_com_o_programa_errado(cidade):
    """A segunda barreira: o SQL é escrito à mão, sem nenhuma conferência do programa, e quem recusa é a regra de acesso do banco."""
    antes = cidade.retrato()
    movimento = ("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) "
                 "VALUES (%s, 'avanco', 'conferencia', 'edital', %s, %s)")
    ligacao = "INSERT INTO compra_publicada_do_processo (processo_id, chave_compra, usuario_id, ligada_em) VALUES (%s, 'COMPRA-1', %s, %s)"
    abertura = ("INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em) "
                "SELECT sistema_id, %s, 'intruso', 'x', %s FROM processo LIMIT 1")
    ids_das_secretarias = {l["slug"]: l["id"] for l in cidade.dono.execute("SELECT id, slug FROM secretaria").fetchall()}
    app = db.conectar_restrito("compras", cidade.url_do_app)
    try:
        for s, usuario in cidade.usuarios.items():
            with acesso.visao_do_usuario(app, usuario) as v:  # leitura sem filtro nenhum
                assert [l["id"] for l in v.execute("SELECT id FROM processo").fetchall()] == [cidade.processos[s]]
                for tabela in ("movimento_do_processo", "compra_publicada_do_processo"):
                    assert [l["processo_id"] for l in v.execute(f"SELECT processo_id FROM {tabela}").fetchall()] == [cidade.processos[s]]
            for outra, processo in cidade.processos.items():
                if outra == s:
                    continue
                for comando, valores in ((movimento, (processo, usuario, AGORA)), (ligacao, (processo, usuario, AGORA)),
                                         (abertura, (ids_das_secretarias[outra], AGORA))):
                    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
                        with acesso.acao_do_usuario(app, usuario) as a:
                            a.execute(comando, valores)
        # ninguém assina o movimento com o nome de outra pessoa, nem a secretaria liga compra ao próprio processo
        for comando, valores in ((movimento, (cidade.processos["saude"], cidade.central, AGORA)),
                                 (ligacao, (cidade.processos["saude"], cidade.usuarios["saude"], AGORA))):
            with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
                with acesso.acao_do_usuario(app, cidade.usuarios["saude"]) as a:
                    a.execute(comando, valores)
        # nem o setor central muda ou apaga o que já foi gravado
        for comando in ("UPDATE processo SET titulo = 'x'", "UPDATE processo SET secretaria_id = 1", "DELETE FROM processo",
                        "UPDATE movimento_do_processo SET motivo = 'x'", "DELETE FROM movimento_do_processo",
                        "UPDATE compra_publicada_do_processo SET ligada_em = 'x'", "DELETE FROM compra_publicada_do_processo"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with acesso.acao_do_usuario(app, cidade.central) as a:
                    a.execute(comando)
    finally:
        app.close()
    assert cidade.retrato() == antes


def test_sem_usuario_na_sessao_o_usuario_restrito_nao_le_nem_grava_processo(duas):
    antes = duas.retrato()
    app = psycopg.connect(duas.url_do_app, autocommit=True)
    try:
        for tabela in antes:
            assert app.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0
        for tabela, coluna in (("processo", "titulo"), ("movimento_do_processo", "feito_em"), ("compra_publicada_do_processo", "ligada_em")):
            assert app.execute(f"UPDATE {tabela} SET {coluna} = 'x'").rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            app.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) "
                        "VALUES (%s, 'avanco', 'conferencia', 'edital', %s, %s)", (duas.processos["saude"], duas.central, AGORA))
    finally:
        app.close()
    assert duas.retrato() == antes


def test_o_setor_central_ve_e_altera_o_processo_de_todas(cidade):
    lista = certo("acesso.processos", usuario_id=cidade.central, sistema=SISTEMA)["processos"]
    assert {p["secretaria_slug"]: p["id"] for p in lista} == cidade.processos and len(lista) == 31
    for s, processo in cidade.processos.items():
        certo("processo.devolver", usuario_id=cidade.central, processo_id=processo, para_etapa="pedido", motivo=f"Falta algo em {s}.")
        # a secretaria lê, no processo dela, a devolução que o central fez
        lido = certo("processo.ler", usuario_id=cidade.usuarios[s], processo_id=processo)
        assert lido["processo"]["etapa"] == "pedido" and lido["historico"][-1]["motivo"] == f"Falta algo em {s}."
    novo = certo("processo.abrir", usuario_id=cidade.central, sistema=SISTEMA, secretaria="saude", referencia="2026/2", titulo="Aberto pelo central")
    assert certo("processo.ler", usuario_id=cidade.usuarios["saude"], processo_id=novo["id"])["processo"]["titulo"] == "Aberto pelo central"


def test_o_central_de_outra_prefeitura_nao_ve_nem_altera(duas):
    outra = {**acesso.carregar_cadastro(), "prefeitura": {"slug": "outra-cidade", "nome": "Prefeitura de Teste"},
             "secretarias": [{"slug": "sec-da-outra", "nome": "Secretaria de Obras", "administracao": "direta"}]}
    acesso.semear_cadastro(duas.dono, outra)
    acesso.criar_usuario(duas.dono, prefeitura="outra-cidade", email="central@outra.invalid", nome="Central da outra", papel="central",
                         senha_clara=SENHA)
    de_fora = entrar("central@outra.invalid")
    antes = duas.retrato()
    assert certo("acesso.processos", usuario_id=de_fora, sistema=SISTEMA)["processos"] == []
    for processo in duas.processos.values():
        assert certo("processo.ler", usuario_id=de_fora, processo_id=processo) is None
        assert chamar("processo.avancar", usuario_id=de_fora, processo_id=processo, para_etapa="edital")["ok"] is False
        assert chamar("processo.ligar_compra", usuario_id=de_fora, processo_id=processo, chave_compra="COMPRA-1")["ok"] is False
    assert chamar("processo.abrir", usuario_id=de_fora, sistema=SISTEMA, secretaria="saude", referencia="x", titulo="x")["ok"] is False
    assert duas.retrato() == antes


def test_usuario_fora_do_cadastro_nao_faz_nada(duas):
    antes = duas.retrato()
    for op, campos in (("ler", {}), ("avancar", {"para_etapa": "edital"}), ("assinar", {})):
        resposta = chamar(f"processo.{op}", usuario_id=999_999, processo_id=duas.processos["saude"], **campos)
        assert resposta["ok"] is False and "AcessoNegado" in resposta["erro"]
    assert duas.retrato() == antes


def test_a_escrita_em_nome_de_um_usuario_nao_deixa_o_papel_nem_as_variaveis_para_a_seguinte(duas):
    app = db.conectar_restrito("compras", duas.url_do_app)
    try:
        dentro_e_fora = "SELECT current_user AS u, compras_variavel('app.papel') AS papel, compras_variavel('app.usuario_id') AS quem"
        antes = dict(app.execute(dentro_e_fora).fetchone())
        with acesso.acao_do_usuario(app, duas.central) as a:
            assert dict(a.execute(dentro_e_fora).fetchone()) == {"u": acesso.PAPEL_DE_LEITURA, "papel": "central", "quem": str(duas.central)}
        assert dict(app.execute(dentro_e_fora).fetchone()) == antes
        with pytest.raises(ZeroDivisionError):
            with acesso.acao_do_usuario(app, duas.central):
                1 / 0  # noqa: B018
        assert dict(app.execute(dentro_e_fora).fetchone()) == antes and not app.in_transaction
    finally:
        app.close()


def test_a_prova_desfeita_roda_pelo_usuario_restrito_como_no_ar_e_nao_deixa_linha(duas):
    """O mesmo caminho que a fila roda no ar depois de publicar: a função do banco, o usuário restrito e o usuário central."""
    antes = duas.retrato()
    resposta = chamar("prova.processo", usuario_id=duas.central, sistema=SISTEMA, secretaria="saude", outra="educacao")
    assert resposta["ok"] is True, resposta
    r = resposta["resultado"]
    assert r["ok"] is True and r["compra_usada"] == "COMPRA-1", [p for p in r["passos"] if not p["certo"]]
    assert duas.retrato() == antes
