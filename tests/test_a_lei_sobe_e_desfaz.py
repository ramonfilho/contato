"""As mudanças 0069 e 0070 do banco do piloto, a da lei guardada e a das obrigações lidas (27/12/2026, Decisão 335).

Aqui se prova que elas sobem da 0068, que dá para voltar e subir de novo com o mesmo banco, que nenhuma tabela em uso é tocada, e que a função documentos_parados só atende ao usuário do ar."""
import shutil
import uuid
from pathlib import Path

import psycopg
import pytest

from contato import db
from contato.lambdas import compras_banco, compras_migracao
from tests.test_banco_na_frente import _retrato

DESFAZ = Path(__file__).resolve().parents[1] / "scripts" / "desfaz_o_banco_ate_a_0068.sql"
ABERTAS = """SELECT proname AS f FROM pg_proc WHERE prosecdef AND prorettype <> 'trigger'::regtype AND pronamespace = current_schema()::regnamespace
  AND EXISTS (SELECT 1 FROM aclexplode(coalesce(proacl, acldefault('f', proowner))) a WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE')"""


@pytest.fixture
def na_0068(novo_banco_url, tmp_path):
    """A conexão com um banco na 0068, a pasta que vai até a 0070 e a URL."""
    pastas = {}
    for teto in (68, 70):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    url = novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=pastas[68])
    yield con, pastas[70], url
    con.close()


@pytest.fixture
def papel(na_0068):
    """O nome de um usuário do ar só deste teste."""
    con, _, _ = na_0068
    nome = f"compras_app_{uuid.uuid4().hex[:10]}"
    yield nome
    con.execute("RESET ROLE")
    con.execute(f'DROP OWNED BY "{nome}"')
    con.execute(f'DROP ROLE "{nome}"')


def test_sobe_da_0068_desfaz_e_sobe_de_novo_com_o_mesmo_banco(na_0068, papel):
    con, ate_70, _ = na_0068
    antes = _retrato(con)
    assert db.migrar(con, ate_70) == [69, 70]
    depois = _retrato(con)
    assert [linha.split("(")[0].rsplit(".", 1)[-1] for linha in antes - depois] == ["documentos_parados"]    # do que existia, só a permissão dela muda
    compras_migracao.conceder(con, "senha-so-do-teste", papel)
    con.execute("INSERT INTO lei_guardada SELECT 'lei-1-2020', 'lei', 1, 2020, 'federal', 'Brasil', 'Lei 1/2020', NULL, 'x', 'x', TRUE, 1, 1, 'x', 'x', 'x'")
    con.execute(DESFAZ.read_text(encoding="utf-8"))
    voltou = {linha for linha in _retrato(con) if papel not in linha}
    assert db.versao_atual(con) == 68 and not [linha for linha in voltou - antes if not linha.startswith("tabela ") and "documentos_parados" not in linha]
    assert db.migrar(con, ate_70) == [69, 70] and {linha.split(" ")[1] for linha in _retrato(con) if linha.startswith("tabela ")} == {
        linha.split(" ")[1] for linha in depois if linha.startswith("tabela ")}
    with pytest.raises(psycopg.errors.RaiseException, match="nao esta na 0070"):
        con.execute("DELETE FROM schema_version WHERE versao = 70")
        con.execute(DESFAZ.read_text(encoding="utf-8"))


def test_a_mudanca_nao_espera_nenhuma_tabela_em_uso(na_0068):
    con, ate_70, url = na_0068
    tabelas = [x["t"] for x in con.execute("SELECT relname AS t FROM pg_class WHERE relnamespace = current_schema()::regnamespace AND relkind = 'r' AND relname <> 'schema_version'").fetchall()]
    assert len(tabelas) > 60
    with psycopg.connect(url) as outra:                                 # outra sessão com a trava mais forte em todas as tabelas que já existem
        outra.execute("LOCK TABLE " + ", ".join(f'"{t}"' for t in tabelas) + " IN ACCESS EXCLUSIVE MODE")
        con.execute("SET lock_timeout = '3s'")
        assert db.migrar(con, ate_70) == [69, 70]
        outra.rollback()


def test_documentos_parados_so_atende_ao_usuario_do_ar(na_0068, papel):
    con, ate_70, _ = na_0068
    assert "documentos_parados" in {x["f"] for x in con.execute(ABERTAS).fetchall()}
    db.migrar(con, ate_70)
    compras_migracao.conceder(con, "senha-so-do-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    assert con.execute("SELECT * FROM documentos_parados('2026-12-27T00:00:00')").fetchall() == []
    con.execute("RESET ROLE")
    con.execute("SET ROLE compras_acesso")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("SELECT * FROM documentos_parados('2026-12-27T00:00:00')")
    con.execute("RESET ROLE")
    # nenhuma outra função que passa por cima da regra de acesso atende a qualquer usuário. A de gatilho fica fora da conta, porque ninguém consegue chamá-la
    assert con.execute(ABERTAS).fetchall() == []
