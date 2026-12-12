"""A consulta livre de leitura (contato/consulta_livre.py e a operação consulta.ler da função do banco).

Entra um esquema migrado do Postgres de teste. Cada teste manda uma consulta pela função do banco e confere a trava que
deveria segurar: comando duplo, gravação disfarçada, a visão bloqueada (pelo nome), estouro de tempo e
estouro de linhas. Nenhum teste fala com a AWS."""
from __future__ import annotations

import json

import pytest

from contato import consulta_livre, db
from contato.consulta_livre import ConsultaRecusada
from contato.lambdas import EventoInvalido, banco
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest


@pytest.fixture
def con(url_dona):  # noqa: F811 - a fixture importada
    conexao = db.conectar("venda", url_dona, migrar_ao_abrir=False)
    yield conexao
    conexao.close()


def ler(con, sql):
    return banco.executar(con, "consulta.ler", {"sql": sql})


def test_a_operacao_esta_na_lista_e_recusa_campo_estranho(con):
    assert "consulta.ler" in banco.OPERACOES
    with pytest.raises(EventoInvalido):
        banco.executar(con, "consulta.ler", {"sql": "SELECT 1", "limite": 9999})
    with pytest.raises(EventoInvalido):
        banco.executar(con, "consulta.ler", {})


def test_le_devolve_colunas_linhas_e_as_tabelas_lidas(con):
    resposta = ler(con, "SELECT count(*) AS linhas FROM publicacao;")
    assert resposta["colunas"] == ["linhas"] and resposta["linhas"] == [[0]]
    assert resposta["total"] == 1 and resposta["cortada"] is False
    assert resposta["tabelas_lidas"] == ["publicacao"]
    assert resposta["limite_linhas"] == 500 and resposta["limite_segundos"] == 10
    com_with = ler(con, "WITH n AS (SELECT generate_series(1, 3) AS i) SELECT i, i * 2 AS dobro FROM n ORDER BY i DESC")
    assert com_with["linhas"] == [[3, 6], [2, 4], [1, 2]]
    assert not con.in_transaction


def test_data_hora_e_decimal_saem_como_o_json_aceita(con):
    resposta = ler(con, "SELECT DATE '2026-12-11' AS dia, 1.50::numeric AS valor, now() AS hora, NULL AS vazio, "
                        "ARRAY[1, 2] AS lista")
    json.dumps(resposta)
    assert resposta["linhas"][0][0] == "2026-12-11" and resposta["linhas"][0][1] == "1.50"
    assert resposta["linhas"][0][3] is None and resposta["linhas"][0][4] == [1, 2]


@pytest.mark.parametrize("sql", [
    "SELECT 1; DELETE FROM historico_de_execucao_dos_programas_com_custo_e_erro",
    "SELECT 1; SELECT 2",
    "SELECT ';' AS texto",
])
def test_comando_duplo_e_recusado_antes_de_chegar_ao_banco(con, sql, monkeypatch):
    monkeypatch.setattr(con, "execute", lambda *a, **k: pytest.fail("a consulta chegou ao banco"))
    with pytest.raises(ConsultaRecusada, match="um comando so"):
        ler(con, sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM schema_version",
    "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job) VALUES ('x')",
    "EXPLAIN ANALYZE DELETE FROM schema_version",
    "  selecta",
    "",
    None,
    "SELECT 1 -- comentario",
    "SELECT 1 /* comentario */",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT pg_advisory_lock(1)",
    "SELECT \"pg_terminate_backend\" (1)",
    "SELECT pg_sleep(1)",
    "SELECT query_to_xml('SELECT * FROM pes' || 'soa', true, false, '')",
    "SELECT nextval('alguma_seq')",
    "SELECT * FROM U&\"\\0070essoa\"",
])
def test_o_que_nao_e_leitura_simples_e_recusado_no_texto(con, sql, monkeypatch):
    monkeypatch.setattr(con, "execute", lambda *a, **k: pytest.fail("a consulta chegou ao banco"))
    with pytest.raises(ConsultaRecusada):
        ler(con, sql)


def test_gravacao_disfarcada_de_leitura_e_recusada_pelo_banco_e_nao_grava(con):
    versao = db.versao_atual(con)
    for sql in (
        "WITH apagadas AS (DELETE FROM schema_version RETURNING *) SELECT count(*) FROM apagadas",
        "WITH novas AS (UPDATE schema_version SET version = version + 100 RETURNING *) SELECT * FROM novas",
        "SELECT 1 AS um INTO tabela_que_nao_pode_nascer",
        "SELECT * FROM schema_version FOR UPDATE",
    ):
        with pytest.raises(Exception) as erro:  # noqa: PT011 - o tipo vem do Postgres e muda com a consulta
            ler(con, sql)
        assert not isinstance(erro.value, AssertionError)
        assert not con.in_transaction
    assert db.versao_atual(con) == versao
    assert "tabela_que_nao_pode_nascer" not in db.tabelas(con)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM pessoa",
    "SELECT count(*) FROM forma_de_contato",
    "SELECT count(*) FROM public.\"pessoa\" AS p",
    "SELECT 1 FROM publicacao WHERE objeto ILIKE '%PORTA%'",
    "SELECT p.nome FROM municipio m JOIN Pessoa p ON true",
])
def test_pessoa_e_porta_passam_na_conferencia_do_texto(sql):
    assert consulta_livre.validar(sql) == sql


def test_pessoa_e_porta_sao_lidas_desde_11_12_2026(con):
    for tabela in ("pessoa", "forma_de_contato"):
        resposta = ler(con, f"SELECT count(*) AS n FROM {tabela}")
        assert resposta["linhas"] == [[0]] and resposta["tabelas_lidas"] == [tabela]
    assert not con.in_transaction


@pytest.mark.parametrize("sql", [
    "SELECT * FROM destino",
    "SELECT count(*) FROM (SELECT * FROM Destino) AS d",
    "SELECT count(*) FROM public.\"destino\" AS d",
])
def test_a_visao_destino_continua_recusada_pelo_nome(con, sql, monkeypatch):
    monkeypatch.setattr(con, "execute", lambda *a, **k: pytest.fail("a consulta chegou ao banco"))
    with pytest.raises(ConsultaRecusada, match="destino"):
        ler(con, sql)


def test_estouro_de_tempo_cancela_a_consulta_e_devolve_o_teto_ao_padrao(con, monkeypatch):
    padrao = con.execute("SHOW statement_timeout").fetchone()[0]
    monkeypatch.setattr(consulta_livre, "LIMITE_MS", 200)
    with pytest.raises(Exception, match="statement timeout"):
        ler(con, "SELECT count(*) FROM generate_series(1, 2000000000)")
    assert not con.in_transaction
    assert con.execute("SHOW statement_timeout").fetchone()[0] == padrao
    assert ler(con, "SELECT 1 AS um")["linhas"] == [[1]]


def test_estouro_de_linhas_corta_em_500_e_avisa(con):
    no_limite = ler(con, "SELECT i FROM generate_series(1, 500) AS i")
    assert no_limite["total"] == 500 and no_limite["cortada"] is False
    acima = ler(con, "SELECT i FROM generate_series(1, 100000) AS i ORDER BY i")
    assert acima["total"] == 500 and acima["cortada"] is True
    assert acima["linhas"][0] == [1] and acima["linhas"][-1] == [500]


def test_pela_funcao_do_banco_a_recusa_volta_como_resposta_e_a_conexao_continua_boa(na_banco):  # noqa: F811
    contagem = banco.handler({"op": "consulta.ler", "sql": "SELECT count(*) AS n FROM publicacao"}, None)
    assert contagem["ok"] is True and contagem["resultado"]["linhas"] == [[0]]
    recusada = banco.handler({"op": "consulta.ler", "sql": "SELECT * FROM destino"}, None)
    assert recusada["ok"] is False and "ConsultaRecusada" in recusada["erro"] and "destino" in recusada["erro"]
    disfarcada = banco.handler(
        {"op": "consulta.ler", "sql": "WITH x AS (DELETE FROM schema_version RETURNING *) SELECT * FROM x"}, None)
    assert disfarcada["ok"] is False
    assert banco.handler({"op": "ping"}, None)["resultado"] == "pong"
    assert banco.handler({"op": "catalogo"}, None)["resultado"]["versao_esquema"] == db.versao_atual(banco._conexao)
