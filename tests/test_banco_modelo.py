"""A cópia do banco migrado (tests/banco_modelo.py) tem de dar o mesmo esquema que as migrações de verdade. Cada teste
aqui abre um banco pela migração de verdade e outro pela cópia, e compara o catálogo do Postgres e as linhas das tabelas
dos dois."""
import json
import shutil
import subprocess
import sys

import pytest

from contato import db, guarda
from tests.banco_modelo import RELACOES_DO_COMECO, VARIAVEL_DESLIGA, Modelos, sql_da_copia

# Cada consulta devolve linhas de texto. O nome do esquema sai trocado por <esquema> antes da comparação.
CATALOGO = {
    "relações": """
        SELECT c.relname, c.relkind, c.relpersistence, c.relrowsecurity, c.relforcerowsecurity,
               coalesce(c.reloptions::text, ''), coalesce(c.relacl::text, ''),
               coalesce(obj_description(c.oid, 'pg_class'), ''), c.relispartition,
               coalesce(pg_get_expr(c.relpartbound, c.oid), '')
        FROM pg_class c WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind <> 't'""",
    "colunas na ordem": """
        SELECT c.relname, row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum), a.attname,
               format_type(a.atttypid, a.atttypmod), a.attnotnull, a.attidentity, a.attgenerated,
               coalesce(pg_get_expr(d.adbin, d.adrelid), ''), coalesce(a.attacl::text, ''),
               coalesce(col_description(c.oid, a.attnum), ''), coalesce(co.collname, '')
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        LEFT JOIN pg_collation co ON co.oid = a.attcollation AND a.attcollation <> 100
        WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind <> 't' AND a.attnum > 0
          AND NOT a.attisdropped""",
    "restrições": """
        SELECT c.relname, k.conname, k.contype, pg_get_constraintdef(k.oid)
        FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
        WHERE k.connamespace = current_schema()::regnamespace""",
    "índices": "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema()",
    "visões": "SELECT viewname, definition FROM pg_views WHERE schemaname = current_schema()",
    "funções": """
        SELECT p.proname, pg_get_functiondef(p.oid), coalesce(p.proacl::text, '')
        FROM pg_proc p WHERE p.pronamespace = current_schema()::regnamespace""",
    "gatilhos": """
        SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid), t.tgenabled
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        WHERE c.relnamespace = current_schema()::regnamespace AND NOT t.tgisinternal""",
    "políticas": """
        SELECT tablename, policyname, permissive, roles::text, cmd, coalesce(qual, ''), coalesce(with_check, '')
        FROM pg_policies WHERE schemaname = current_schema()""",
    "sequências": """
        SELECT sequencename, data_type::text, start_value, increment_by, max_value, cycle, coalesce(last_value, 0)
        FROM pg_sequences WHERE schemaname = current_schema()""",
    "tipos": """
        SELECT t.typname, t.typtype, coalesce(pg_catalog.format_type(t.typbasetype, t.typtypmod), ''),
               coalesce((SELECT string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder) FROM pg_enum e
                         WHERE e.enumtypid = t.oid), '')
        FROM pg_type t WHERE t.typnamespace = current_schema()::regnamespace AND t.typtype IN ('e', 'd')""",
    "esquema": "SELECT coalesce(nspacl::text, '') FROM pg_namespace WHERE nspname = current_schema()",
}
# As colunas que guardam a hora em que o banco foi criado ou migrado: elas mudam de um banco para o outro.
HORAS = {"schema_version": {"aplicada_em"}}
HORA_DA_IDENTIDADE = "criado_em"


def esquema_de(con):
    return con.execute("SELECT current_schema()").fetchone()[0]


def retrato(con):
    """O catálogo do esquema e as linhas de cada tabela, com o nome do esquema trocado por <esquema>."""
    esquema = esquema_de(con)
    partes = {}
    for nome, consulta in CATALOGO.items():
        linhas = [json.dumps([str(v) for v in linha], ensure_ascii=False) for linha in con.execute(consulta).fetchall()]
        partes[nome] = sorted(linha.replace(esquema, "<esquema>") for linha in linhas)
    for (tabela,) in con.execute("SELECT c.relname FROM pg_class c WHERE c.relnamespace = current_schema()::regnamespace "
                                 "AND c.relkind IN ('r', 'p')").fetchall():
        linhas = []
        for (linha,) in con.execute(f'SELECT to_jsonb(t) FROM "{tabela}" t').fetchall():
            for coluna in HORAS.get(tabela, ()):
                linha.pop(coluna, None)
            if tabela == guarda.TABELA_DA_IDENTIDADE and linha.get("chave") == HORA_DA_IDENTIDADE:
                linha["valor"] = "<hora>"
            linhas.append(json.dumps(linha, sort_keys=True, ensure_ascii=False).replace(esquema, "<esquema>"))
        partes[f"linhas de {tabela}"] = sorted(linhas)
    return partes


def compara(de_verdade, copiado):
    assert set(de_verdade) == set(copiado)
    for parte in de_verdade:
        assert de_verdade[parte] == copiado[parte], parte


@pytest.fixture(autouse=True)
def copia_ligada(monkeypatch):
    """Estes testes conferem a cópia, então ela fica ligada aqui mesmo quando a suíte roda com
    CONTATO_TESTE_MIGRA_SEMPRE=1."""
    monkeypatch.delenv(VARIAVEL_DESLIGA, raising=False)


@pytest.fixture
def modelos(modelos_do_banco):
    """Um Modelos só deste teste, para a primeira abertura migrar de verdade e a segunda copiar."""
    return Modelos(modelos_do_banco.migrar_de_verdade)


def test_o_texto_da_copia_tira_so_o_que_o_esquema_novo_nao_aceita():
    dump = ("\\restrict abc\nSET x = 1;\nSELECT pg_catalog.set_config('search_path', '', false);\n"
            "CREATE SCHEMA t_um;\nCREATE TABLE t_um.a (x text CHECK (x = btrim(x, ' \\t\r')));\n"
            "\\ linha que começa com barra dentro de uma função\n\\unrestrict abc\n")
    assert sql_da_copia(dump, "t_um") == ("SET x = 1;\nCREATE TABLE t_um.a (x text CHECK (x = btrim(x, ' \\t\r')));\n"
                                          "\\ linha que começa com barra dentro de uma função\n")
    # o SET de uma configuração que o servidor não conhece sai (o pg_dump 17 escreve transaction_timeout)
    assert sql_da_copia(dump, "t_um", {"y"}).startswith("CREATE TABLE t_um.a")
    assert sql_da_copia(dump, "t_um", {"x"}).startswith("SET x = 1;\nCREATE TABLE")


def test_o_pg_dump_esta_instalado():
    # Sem o pg_dump a cópia não acontece e a suíte só fica mais lenta. Este teste avisa quando isso acontece.
    assert shutil.which("pg_dump"), "o pg_dump não está no PATH: instale o cliente do Postgres 16"


@pytest.mark.parametrize("instancia", ["venda", "partido"])
def test_o_esquema_copiado_e_igual_ao_migrado_de_verdade(instancia, novo_banco_url, modelos, monkeypatch):
    monkeypatch.setattr(db, "migrar", modelos.migrar)
    primeiro = db.conectar(instancia, novo_banco_url())  # migra de verdade e fotografa
    copiado = db.conectar(instancia, novo_banco_url())
    monkeypatch.setattr(db, "migrar", modelos.migrar_de_verdade)
    de_verdade = db.conectar(instancia, novo_banco_url())
    try:
        assert modelos.recusadas == {} and modelos.copias == 1
        assert esquema_de(copiado) != esquema_de(primeiro)
        compara(retrato(de_verdade), retrato(copiado))
        assert retrato(primeiro)["linhas de schema_version"] == retrato(copiado)["linhas de schema_version"]
        assert db.versao_atual(copiado) == len(db.listar_migracoes())
        assert db.instancia_do_banco(copiado) == instancia
    finally:
        for con in (primeiro, copiado, de_verdade):
            con.close()


def test_a_copia_devolve_a_lista_de_migracoes_e_a_segunda_abertura_nao_migra_nada(novo_banco_url, modelos):
    todas = [numero for numero, _, _ in db.listar_migracoes()]
    for _ in range(2):
        url = novo_banco_url()
        con = db.conectar("venda", url, migrar_ao_abrir=False)
        assert modelos.migrar(con) == todas
        assert modelos.migrar(con) == []
        con.close()
    assert modelos.copias == 1


def test_a_copia_guarda_a_data_de_criacao_do_banco_novo(novo_banco_url, modelos, monkeypatch):
    monkeypatch.setattr(db, "migrar", modelos.migrar)
    db.conectar("venda", novo_banco_url()).close()
    url = novo_banco_url()
    con = db.conectar("venda", url, migrar_ao_abrir=False)
    criado_em = con.execute("SELECT valor FROM meta WHERE chave = 'criado_em'").fetchone()[0]
    modelos.migrar(con)
    tabela = guarda.TABELA_DA_IDENTIDADE
    assert con.execute(f"SELECT valor FROM {tabela} WHERE chave = 'criado_em'").fetchone()[0] == criado_em
    con.close()


def test_esquema_fora_do_comeco_migra_de_verdade(novo_banco_url, modelos):
    db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False).close()
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    modelos.migrar(con)  # fotografa
    con.close()
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    con.execute("CREATE TABLE do_teste (x int)")
    assert Modelos.identidade_do_comeco(con) is None
    modelos.migrar(con)
    assert modelos.copias == 0
    assert db.versao_atual(con) == len(db.listar_migracoes())
    con.close()


def test_o_comeco_e_o_que_o_conectar_deixa(novo_banco_url):
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    relacoes = {(nome, tipo) for nome, tipo in con.execute(
        "SELECT relname::text, relkind::text FROM pg_class WHERE relnamespace = current_schema()::regnamespace "
        "AND relkind <> 't'").fetchall()}
    assert relacoes == RELACOES_DO_COMECO
    assert set(Modelos.identidade_do_comeco(con)) == {"instancia", "criado_em", "criado_por"}
    con.close()


def test_outra_pasta_transacao_aberta_e_a_variavel_migram_de_verdade(novo_banco_url, modelos, monkeypatch, tmp_path):
    chamadas = []
    modelos.migrar_de_verdade = lambda con, pasta: chamadas.append(pasta) or []
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    modelos.migrar(con, tmp_path)
    con.execute("BEGIN")
    modelos.migrar(con)
    con.execute("ROLLBACK")
    monkeypatch.setenv(VARIAVEL_DESLIGA, "1")
    modelos.migrar(con)
    monkeypatch.delenv(VARIAVEL_DESLIGA)
    assert chamadas == [tmp_path, db.PASTA_MIGRACOES, db.PASTA_MIGRACOES]
    assert modelos.fotografias == {} and modelos.copias == 0
    con.close()


def test_sem_pg_dump_migra_de_verdade_e_nao_fotografa(novo_banco_url, modelos_do_banco):
    modelos = Modelos(modelos_do_banco.migrar_de_verdade, pg_dump="")
    for _ in range(2):
        con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
        modelos.migrar(con)
        assert db.versao_atual(con) == len(db.listar_migracoes())
        con.close()
    assert modelos.fotografias == {} and modelos.copias == 0


def test_pg_dump_que_falha_deixa_a_instancia_migrando_de_verdade(novo_banco_url, tmp_path, modelos_do_banco):
    falso = tmp_path / "pg_dump"
    falso.write_text("#!/bin/sh\necho 'pg_dump: erro de teste' >&2\nexit 1\n")
    falso.chmod(0o755)
    modelos = Modelos(modelos_do_banco.migrar_de_verdade, pg_dump=str(falso))
    for _ in range(2):
        con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
        modelos.migrar(con)
        assert db.versao_atual(con) == len(db.listar_migracoes())
        con.close()
    assert modelos.copias == 0 and modelos.fotografias == {}
    assert list(modelos.recusadas.values()) == ["o pg_dump saiu com 1: pg_dump: erro de teste"]


def test_dump_do_pg_dump_17_com_configuracao_que_o_servidor_16_nao_conhece_copia(novo_banco_url, tmp_path,
                                                                                    modelos_do_banco):
    # O caso da CI de 19/12/2026: o pg_dump 17 do runner escreve SET transaction_timeout = 0, e o Postgres 16 recusava a
    # cópia inteira. O pg_dump de mentira acrescenta uma linha assim à saída do pg_dump de verdade.
    falso = tmp_path / "pg_dump"
    falso.write_text(f"""#!{sys.executable}
import subprocess, sys
r = subprocess.run([{shutil.which("pg_dump")!r}, *sys.argv[1:]], capture_output=True)
sys.stderr.buffer.write(r.stderr)
sys.stdout.buffer.write(r.stdout.replace(b"SET lock_timeout = 0;\\n",
                                         b"SET lock_timeout = 0;\\nSET parametro_que_o_servidor_nao_conhece = 0;\\n", 1))
sys.exit(r.returncode)
""")
    falso.chmod(0o755)
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    bruto = subprocess.run([str(falso), "--schema-only", "--schema", "public", con.info.dsn], capture_output=True)
    con.close()
    assert b"SET lock_timeout = 0;\nSET parametro_que_o_servidor_nao_conhece = 0;\n" in bruto.stdout
    modelos = Modelos(modelos_do_banco.migrar_de_verdade, pg_dump=str(falso))
    for _ in range(2):
        con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
        modelos.migrar(con)
        assert db.versao_atual(con) == len(db.listar_migracoes())
        con.close()
    (_, sql), = modelos.fotografias.values()
    assert "SET lock_timeout = 0;" in sql and "parametro_que_o_servidor_nao_conhece" not in sql
    assert modelos.recusadas == {} and modelos.copias == 1


def test_copia_que_falha_desfaz_tudo_e_migra_de_verdade(novo_banco_url, modelos):
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    modelos.migrar(con)
    con.close()
    (chave, (origem, _)), = modelos.fotografias.items()
    modelos.fotografias[chave] = (origem, "CREATE TABLE antes_do_erro (x int); SELECT nao_existe();")
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    assert modelos.migrar(con) == [numero for numero, _, _ in db.listar_migracoes()]
    assert modelos.copias == 0
    assert con.execute("SELECT to_regclass('antes_do_erro')").fetchone()[0] is None
    con.close()
    # depois da falha a instância migra de verdade, sem tentar a cópia outra vez
    assert modelos.fotografias == {} and list(modelos.recusadas.values())[0].startswith("a cópia falhou: ")
    con = db.conectar("venda", novo_banco_url(), migrar_ao_abrir=False)
    modelos.migrar(con)
    assert modelos.copias == 0 and db.versao_atual(con) == len(db.listar_migracoes())
    con.close()
