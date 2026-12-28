"""O cadastro em cascata e o acesso por secretaria do piloto (contato/acesso_do_piloto.py), num esquema vazio do Postgres
de teste. As senhas são de usuários fictícios, só de teste."""
import ast
import datetime as dt
import json
from pathlib import Path

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import EventoInvalido, compras_banco

RAIZ = Path(__file__).resolve().parents[1]
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"
CHAVE_EDUCACAO = "educacao-teste-0003"


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    yield conexao
    conexao.close()


@pytest.fixture
def ids(con):
    return {
        "central": acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste",
                                        papel="central", senha_clara=CHAVE_CENTRAL),
        "saude": acesso.criar_usuario(con, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste",
                                      papel="secretaria", secretaria="saude", senha_clara=CHAVE_SAUDE),
        "educacao": acesso.criar_usuario(con, prefeitura="contagem", email="educacao@teste.invalid",
                                         nome="Educacao de teste", papel="secretaria", secretaria="educacao",
                                         senha_clara=CHAVE_EDUCACAO),
    }


@pytest.fixture
def com_processos(con, ids):
    for secretaria, n in (("saude", 3), ("educacao", 2), ("transcon", 1)):
        for i in range(n):
            acesso.registrar_processo(con, sistema="plano-anual", secretaria=secretaria, referencia=f"{secretaria}-{i}",
                                      titulo=f"Item {i} de {secretaria}")
    acesso.registrar_processo(con, sistema="gestao-de-contratos", secretaria="saude", referencia="c-1", titulo="Contrato")
    return con


def referencias(resposta):
    return sorted(p["referencia"] for p in resposta["processos"])


def test_o_cadastro_de_contagem_e_dado_e_tem_a_cascata_na_ordem(con):
    cad = acesso.carregar_cadastro()
    assert [s["slug"] for s in cad["sistemas"]] == ["edital-com-ia", "plano-anual", "gestao-de-contratos", "pesquisa-de-precos"]
    contagens = {t: con.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]
                 for t in ("prefeitura", "setor", "sistema", "secretaria")}
    assert contagens == {"prefeitura": 1, "setor": 1, "sistema": 4, "secretaria": len(cad["secretarias"])}
    acesso.semear_cadastro(con, cad)  # de novo: nao duplica
    assert con.execute("SELECT count(*) AS n FROM sistema").fetchone()["n"] == 4
    arvore = ast.parse(Path(acesso.__file__).read_text(encoding="utf-8"))
    textos = [n.value.lower() for n in ast.walk(arvore) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not [t for t in textos[1:] if "contagem" in t]  # a cidade e dado: o codigo so a cita na explicacao do topo


def test_o_central_ve_todas_as_secretarias_e_todos_os_processos(com_processos, ids):
    c = acesso.cascata(com_processos, ids["central"])
    assert (c["prefeitura"]["slug"], c["setor"]["slug"]) == ("contagem", "compras")
    assert c["usuario"] == {"nome": "Central de teste", "papel": "central", "ve_custo": False, "cria_acessos": False, "sessoes_valem_desde": 0}
    assert [s["slug"] for s in c["sistemas"]] == ["edital-com-ia", "plano-anual", "gestao-de-contratos", "pesquisa-de-precos"]
    assert len(c["secretarias"]) == len(acesso.carregar_cadastro()["secretarias"])
    r = acesso.processos(com_processos, ids["central"], "plano-anual")
    assert len(r["processos"]) == 6
    assert {p["secretaria_slug"] for p in r["processos"]} == {"saude", "educacao", "transcon"}


def test_a_secretaria_ve_so_os_processos_dela(com_processos, ids):
    r = acesso.processos(com_processos, ids["saude"], "plano-anual")
    assert referencias(r) == ["saude-0", "saude-1", "saude-2"]
    assert {p["secretaria_slug"] for p in r["processos"]} == {"saude"}
    r2 = acesso.processos(com_processos, ids["educacao"], "plano-anual")
    assert referencias(r2) == ["educacao-0", "educacao-1"]
    c = acesso.cascata(com_processos, ids["saude"])
    assert [s["slug"] for s in c["secretarias"]] == ["saude"]
    assert {s["slug"]: s["processos"] for s in c["sistemas"]} == {
        "edital-com-ia": 0, "plano-anual": 3, "gestao-de-contratos": 1, "pesquisa-de-precos": 0}


def test_secretaria_nao_le_linha_de_outra_nem_por_consulta_direta_no_banco(com_processos, ids):
    """A segunda barreira: mesmo uma consulta escrita a mao, sem filtro nenhum, volta so com as linhas da propria secretaria."""
    with acesso.visao_do_usuario(com_processos, ids["saude"]) as v:
        todas = v.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id").fetchall()
        assert {l["slug"] for l in todas} == {"saude"}
        assert v.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 4
        assert v.execute("SELECT count(*) AS n FROM secretaria WHERE slug = 'educacao'").fetchone()["n"] == 0
        assert v.execute("SELECT count(*) AS n FROM processo WHERE secretaria_id = "
                         "(SELECT id FROM secretaria WHERE slug = 'educacao')").fetchone()["n"] == 0


def test_o_papel_de_leitura_nao_escreve_nem_le_usuario(com_processos, ids):
    with acesso.visao_do_usuario(com_processos, ids["saude"]) as v:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            v.execute("SELECT senha_hash FROM usuario")
    with acesso.visao_do_usuario(com_processos, ids["saude"]) as v:
        with pytest.raises(psycopg.errors.Error):
            v.execute("UPDATE processo SET titulo = 'x'")
    with acesso.visao_do_usuario(com_processos, ids["saude"]) as v:
        with pytest.raises(psycopg.errors.Error):
            v.execute("DELETE FROM processo")
    assert com_processos.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 7


def test_sessao_sem_usuario_no_banco_nao_le_linha_nenhuma(com_processos):
    com_processos.execute("BEGIN")
    try:
        com_processos.execute("SET LOCAL ROLE compras_acesso")
        for tabela in ("prefeitura", "setor", "sistema", "secretaria", "processo"):
            assert com_processos.execute(f"SELECT count(*) AS n FROM {tabela}").fetchone()["n"] == 0
    finally:
        com_processos.execute("ROLLBACK")


def test_o_usuario_nao_se_promove_trocando_a_variavel_dentro_da_transacao_de_outro(com_processos, ids):
    """Cada visao abre a propria transacao e termina em ROLLBACK: o papel e as variaveis nao vazam para a seguinte."""
    with acesso.visao_do_usuario(com_processos, ids["central"]) as v:
        assert v.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 7
    assert not com_processos.in_transaction
    with acesso.visao_do_usuario(com_processos, ids["saude"]) as v:
        assert v.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 4
        assert v.execute("SELECT current_user AS u").fetchone()["u"] == acesso.PAPEL_DE_LEITURA
    assert com_processos.execute("SELECT current_user AS u").fetchone()["u"] != acesso.PAPEL_DE_LEITURA


def test_central_de_uma_prefeitura_nao_ve_a_de_outra(com_processos, ids):
    outro = {**acesso.carregar_cadastro(), "prefeitura": {"slug": "outra-cidade", "nome": "Prefeitura de Teste"},
             "secretarias": [{"slug": "sec-da-outra", "nome": "Secretaria de Obras", "administracao": "direta"}]}
    # outro cadastro na mesma tabela: o setor e os sistemas tambem sao da outra prefeitura
    acesso.semear_cadastro(com_processos, outro)
    acesso.registrar_processo(com_processos, sistema="plano-anual", secretaria="sec-da-outra", referencia="o-1", titulo="Obra")
    assert com_processos.execute(
        "SELECT count(*) AS n FROM processo p JOIN sistema si ON si.id = p.sistema_id JOIN setor st ON st.id = si.setor_id "
        "JOIN secretaria se ON se.id = p.secretaria_id WHERE st.prefeitura_id <> se.prefeitura_id").fetchone()["n"] == 0
    chave_outra = acesso.criar_usuario(com_processos, prefeitura="outra-cidade", email="central@outra.invalid",
                                       nome="Central da outra", papel="central", senha_clara="outra-teste-0004")
    c = acesso.cascata(com_processos, chave_outra)
    assert c["prefeitura"]["slug"] == "outra-cidade"
    assert [s["slug"] for s in c["secretarias"]] == ["sec-da-outra"]
    assert referencias(acesso.processos(com_processos, chave_outra, "plano-anual")) == ["o-1"]
    assert len(acesso.processos(com_processos, ids["central"], "plano-anual")["processos"]) == 6
    sec_central_contagem = acesso.cascata(com_processos, ids["central"])
    assert "sec-da-outra" not in {s["slug"] for s in sec_central_contagem["secretarias"]}


def test_secretaria_de_outra_prefeitura_e_recusada_no_cadastro_do_usuario(con):
    with pytest.raises(acesso.CadastroInvalido):
        acesso.criar_usuario(con, prefeitura="contagem", email="x@teste.invalid", nome="X", papel="secretaria",
                             secretaria="nao-existe", senha_clara="qualquer-teste-1234")
    with pytest.raises(acesso.CadastroInvalido):
        acesso.criar_usuario(con, prefeitura="contagem", email="y@teste.invalid", nome="Y", papel="central",
                             secretaria="saude", senha_clara="qualquer-teste-1234")
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel) "
                    "SELECT id, 'z@teste.invalid', 'Z', 'x', 'secretaria' FROM prefeitura")


def test_login_certo_errado_e_email_desconhecido(con, ids):
    u = acesso.autenticar(con, "SAUDE@teste.invalid ", CHAVE_SAUDE)
    assert (u.id, u.papel, u.secretaria_id is not None) == (ids["saude"], "secretaria", True)
    with pytest.raises(acesso.AcessoNegado) as errado:
        acesso.autenticar(con, "saude@teste.invalid", "senha-errada-123")
    with pytest.raises(acesso.AcessoNegado) as desconhecido:
        acesso.autenticar(con, "ninguem@teste.invalid", "senha-errada-123")
    assert str(errado.value) == str(desconhecido.value)
    senha = con.execute("SELECT senha_hash FROM usuario WHERE id = %s", (ids["saude"],)).fetchone()["senha_hash"]
    assert CHAVE_SAUDE not in senha and senha.startswith("scrypt$")


def test_cinco_erros_seguidos_bloqueiam_ate_a_senha_certa_e_o_bloqueio_expira(con, ids):
    inicio = dt.datetime(2026, 12, 18, 10, 0, tzinfo=db.FUSO)
    for _ in range(4):
        with pytest.raises(acesso.AcessoNegado):
            acesso.autenticar(con, "saude@teste.invalid", "errada-teste-999", inicio)
    with pytest.raises(acesso.AcessoNegado):
        acesso.autenticar(con, "saude@teste.invalid", "errada-teste-999", inicio)  # o quinto erro
    with pytest.raises(acesso.ContaBloqueada):
        acesso.autenticar(con, "saude@teste.invalid", CHAVE_SAUDE, inicio + dt.timedelta(minutes=14))
    assert acesso.autenticar(con, "saude@teste.invalid", CHAVE_SAUDE, inicio + dt.timedelta(minutes=16)).id == ids["saude"]
    # um acerto zera a contagem: quatro erros, um acerto e mais quatro erros nao bloqueiam
    for _ in range(4):
        with pytest.raises(acesso.AcessoNegado):
            acesso.autenticar(con, "educacao@teste.invalid", "errada-teste-999", inicio)
    acesso.autenticar(con, "educacao@teste.invalid", CHAVE_EDUCACAO, inicio)
    for _ in range(4):
        with pytest.raises(acesso.AcessoNegado):
            acesso.autenticar(con, "educacao@teste.invalid", "errada-teste-999", inicio)
    assert acesso.autenticar(con, "educacao@teste.invalid", CHAVE_EDUCACAO, inicio).id == ids["educacao"]


def test_senha_curta_e_recusada(con):
    with pytest.raises(acesso.CadastroInvalido):
        acesso.hash_da_senha("curta")


def test_o_arquivo_de_usuarios_de_exemplo_carrega(con):
    exemplo = json.loads((RAIZ / "instancias" / "compras_piloto_usuarios_exemplo.json").read_text(encoding="utf-8"))
    assert acesso.semear_usuarios(con, exemplo["usuarios"], exemplo["prefeitura"]) == 2
    papeis = {l["email"]: l["papel"] for l in con.execute("SELECT email, papel FROM usuario").fetchall()}
    assert sorted(papeis.values()) == ["central", "secretaria"]


def test_as_operacoes_da_lambda_do_banco_entram_pelo_login_e_leem_em_nome_do_usuario(com_processos, ids):
    for op in ("acesso.entrar", "acesso.cascata", "acesso.processos"):
        assert op in compras_banco.OPERACOES
    entrou = compras_banco.executar(com_processos, "acesso.entrar", {"email": "saude@teste.invalid", "chave": CHAVE_SAUDE})
    assert entrou["entrou"] is True and entrou["usuario"]["id"] == ids["saude"]
    json.dumps(entrou)
    recusada = compras_banco.executar(com_processos, "acesso.entrar", {"email": "saude@teste.invalid", "chave": "errada-teste-999"})
    assert recusada["motivo"] == "recusada" and recusada["entrou"] is False
    r = compras_banco.executar(com_processos, "acesso.processos", {"usuario_id": ids["saude"], "sistema": "plano-anual"})
    assert referencias(r) == ["saude-0", "saude-1", "saude-2"]
    json.dumps(compras_banco.executar(com_processos, "acesso.cascata", {"usuario_id": ids["saude"]}))
    assert compras_banco.executar(com_processos, "acesso.processos", {"usuario_id": ids["saude"], "sistema": "nao-existe"}) is None
    with pytest.raises(EventoInvalido):
        compras_banco.executar(com_processos, "acesso.processos", {"usuario_id": ids["saude"]})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(com_processos, "acesso.entrar", {"email": "x", "chave": "y", "a_mais": 1})
