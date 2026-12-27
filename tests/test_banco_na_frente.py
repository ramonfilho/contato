"""As mudanças 0059 a 0068 do banco do piloto subiram sozinhas, antes dos pacotes que as usam (27/12/2026).

Para que serve: cada pacote esperava o outro por causa do número da mudança. Com as dez já no banco, cada um sobe quando fica pronto. Aqui se prova que elas só acrescentam, que
dá para voltar à 0058 e subir de novo com o mesmo resultado, e que a limpeza do dado de teste leva o que as tabelas novas guardam."""
import shutil
from pathlib import Path

import psycopg
import pytest

from contato import acesso_do_piloto, db
from contato.lambdas import compras_banco

DESFAZ = Path(__file__).resolve().parents[1] / "scripts" / "desfaz_o_banco_ate_a_0058.sql"
# tudo o que o esquema tem, uma linha por objeto, com a definição: tabela, visão, coluna, ligação, regra, índice, gatilho e função, e quem pode usar
RETRATO = """
SELECT 'tabela ' || c.relname || ' ' || c.relkind::text || ' ' || c.relrowsecurity || ' ' || coalesce(c.relacl::text, '') AS linha FROM pg_class c WHERE relnamespace = current_schema()::regnamespace AND relkind IN ('r', 'v')
UNION ALL SELECT 'coluna ' || c.relname || ' ' || a.attname || ' ' || format_type(a.atttypid, a.atttypmod) || ' ' || a.attnotnull || ' ' || coalesce(pg_get_expr(d.adbin, d.adrelid), '') || ' '
  || coalesce(a.attacl::text, '') FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
  WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
UNION ALL SELECT 'ligacao ' || c.relname || ' ' || conname || ' ' || pg_get_constraintdef(k.oid) FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid WHERE c.relnamespace = current_schema()::regnamespace
UNION ALL SELECT 'indice ' || tablename || ' ' || indexdef FROM pg_indexes WHERE schemaname = current_schema()
UNION ALL SELECT 'regra ' || p::text FROM pg_policies p WHERE schemaname = current_schema()
UNION ALL SELECT 'gatilho ' || c.relname || ' ' || pg_get_triggerdef(g.oid) FROM pg_trigger g JOIN pg_class c ON c.oid = g.tgrelid WHERE c.relnamespace = current_schema()::regnamespace AND NOT g.tgisinternal
UNION ALL SELECT 'funcao ' || pg_get_functiondef(f.oid) || ' ' || coalesce(f.proacl::text, '') FROM pg_proc f WHERE f.pronamespace = current_schema()::regnamespace AND f.prokind = 'f'
  AND NOT EXISTS (SELECT 1 FROM pg_depend e WHERE e.objid = f.oid AND e.deptype = 'e')"""


def _retrato(con) -> set[str]:
    return {linha["linha"] for linha in con.execute(RETRATO).fetchall()}


@pytest.fixture
def na_0058(novo_banco_url, tmp_path):
    """A conexão com um banco na 0058, e a pasta que vai até a 0068, sem as que vierem depois."""
    pastas = {}
    for teto in (58, 68):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pastas[58])
    yield con, pastas[68]
    con.close()


def test_sobe_da_0058_desfaz_e_sobe_de_novo_com_o_mesmo_banco(na_0058):
    con, ate_68 = na_0058
    antes = _retrato(con)
    assert db.migrar(con, ate_68) == list(range(59, 69))
    depois = _retrato(con)
    con.execute(DESFAZ.read_text(encoding="utf-8"))
    assert db.versao_atual(con) == 58 and _retrato(con) == antes
    assert db.migrar(con, ate_68) == list(range(59, 69)) and _retrato(con) == depois


def test_as_dez_so_acrescentam(na_0058):
    """Do banco da 0058, só duas linhas mudam: o nome do campo da compra, que passa a aceitar mais, e a coluna ve_custo, que o papel de leitura passa a poder ler."""
    con, ate_68 = na_0058
    antes = _retrato(con)
    db.migrar(con, ate_68)
    mudou = sorted(linha.split(" ", 3)[:3] for linha in antes - _retrato(con))
    assert mudou == [["coluna", "usuario", "ve_custo"], ["ligacao", "campo_da_compra", "campo_da_compra_campo_check"]]


def test_o_desfazer_para_quando_ja_ha_dado(na_0058):
    con, ate_68 = na_0058
    db.migrar(con, ate_68)
    depois = _retrato(con)
    con.execute("INSERT INTO dotacao_do_orcamento VALUES (2026, 1, '1131', 'Fundo Municipal de Saúde', '10.302.0017', '2100', 'Ação de teste', '33903900', '1500', 1000)")
    with pytest.raises(psycopg.errors.RaiseException, match="ja ha dado em dotacao_do_orcamento"):
        con.execute(DESFAZ.read_text(encoding="utf-8"))
    con.rollback()
    assert db.versao_atual(con) == 68 and _retrato(con) == depois


def test_a_limpeza_de_teste_leva_o_que_as_tabelas_novas_guardam(na_0058):
    con, ate_68 = na_0058
    db.migrar(con, ate_68)
    um = lambda sql, *valores: con.execute(sql, valores).fetchone()["id"]  # noqa: E731
    acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
    secretaria, sistema = um("SELECT min(id) AS id FROM secretaria"), um("SELECT min(id) AS id FROM sistema")
    pessoa = um("INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id) SELECT prefeitura_id, 'prova@teste.invalid', 'Prova', 'x', 'secretaria', id FROM secretaria WHERE id = %s RETURNING id", secretaria)
    compra = um("INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em, aberto_por) VALUES (%s, %s, 'P-1', 'Prova', 'x', %s) RETURNING id", sistema, secretaria, pessoa)
    item = um("INSERT INTO item_do_pedido (processo_id, texto, quantidade) VALUES (%s, 'luva', 1) RETURNING id", compra)
    documento = um("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, comecou_em, chamado_em) VALUES (%s, 'estudo_tecnico', 1, %s, 'x', 'x') RETURNING id", compra, pessoa)
    con.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', 'pedido', 'pesquisa-de-precos', %s, 'x')",
                (compra, pessoa))   # a trava da 0061 só deixa anotar a empresa na etapa dos preços
    con.execute("INSERT INTO ficha_da_compra (processo_id, documento_id, ficha, por, usuario_id, gravada_em) VALUES (%s, %s, '{}', 'sistema', %s, 'x')", (compra, documento, pessoa))
    con.execute("INSERT INTO consulta_a_empresa (processo_id, item_id, acao, empresa, dia, usuario_id, feita_em) VALUES (%s, %s, 'consultou', 'Empresa', '2026-12-27', %s, 'x')", (compra, item, pessoa))
    con.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, item_id, valor, origem, confirmado, usuario_id, gravado_em) VALUES (%s, 'variacao', %s, '{}', 'prova', TRUE, %s, 'x')",
                (compra, item, pessoa))
    saiu = con.execute("SELECT apagar_dado_de_teste() AS n").fetchone()["n"]
    assert saiu["processo"] == saiu["usuario"] == saiu["item_do_pedido"] == 1
    for tabela in ("ficha_da_compra", "consulta_a_empresa", "complemento_do_pedido"):
        assert con.execute(f"SELECT count(*) AS n FROM {tabela}").fetchone()["n"] == 0
