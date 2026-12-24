"""O resumo do Catálogo Federal que a busca do Novo pedido lê (migração 0049) acompanha o que a carga semanal grava.

Entrada: um catálogo de poucas linhas no banco de teste, gravado, mudado e retirado pelos comandos que a carga usa (INSERT, ON CONFLICT e UPDATE).
Saída: o item novo é achado, o texto velho deixa de achar, o inativo e o que saiu do arquivo somem, e o usuário restrito da nuvem consegue ler."""
import pytest

from contato import db, encaixe_no_catalogo
from contato.lambdas import compras_banco
from tests.test_documentos_da_compra import como_compras_app  # noqa: F401 - a fixture do papel restrito da nuvem
from tests.test_pedido_pelo_catalogo import semear_catalogo


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    semear_catalogo(conexao)
    yield conexao
    conexao.close()


def _acha(con, texto):
    item = encaixe_no_catalogo.encaixar(con, texto)["item"]
    return item and item["codigo"]


def _resumidos(con):
    return [l["codigo"] for l in con.execute("SELECT codigo FROM item_ativo_do_catalogo ORDER BY codigo").fetchall()]


GRAVA = ("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
         "VALUES ('material', %s, %s, %s, 1, 'GRUPO', %s, '2026-12-24') "
         "ON CONFLICT (tipo, codigo) DO UPDATE SET descricao = excluded.descricao, pdm_nome = excluded.pdm_nome, situacao = excluded.situacao")


def test_o_resumo_acompanha_o_item_novo_o_mudado_o_inativo_e_o_que_saiu(con, request):
    assert _resumidos(con) == [1001, 1002, 1003, 2001]                              # o inativo da semente fica fora
    request.getfixturevalue("como_compras_app")                                    # a carga e a busca rodam com o usuário restrito
    con.execute(GRAVA, (3001, "BIOMBO, MATERIAL: AÇO", "BIOMBO", "ativo"))
    assert _acha(con, "biombo de aço") == 3001
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "ativo"))
    assert _acha(con, "biombo") is None and _acha(con, "armário de aço") == 3001
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "inativo"))
    assert _acha(con, "armário") is None and 3001 not in _resumidos(con)
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "ativo"))
    con.execute("UPDATE item_do_catalogo_federal SET fora_do_arquivo_em = '2026-12-24' WHERE codigo IN (3001, 1003)")
    assert _acha(con, "armário") is None and _acha(con, "caneta") is None and _resumidos(con) == [1001, 1002, 2001]


def test_o_nome_comprido_cabe_e_o_mesmo_codigo_de_material_e_de_servico_nao_se_misturam(con):
    con.execute(GRAVA, (2001, "X" * 57 + " " + "PALAVRA " * 900, None, "ativo"))
    assert _acha(con, "palavra") == 2001 and encaixe_no_catalogo.encaixar(con, "limpeza predial")["item"]["tipo"] == "servico"


def test_a_busca_usa_o_indice_do_resumo_e_nao_le_a_tabela_grande_inteira(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    semear_catalogo(conexao, extra=20_000)
    conexao.execute("ANALYZE item_ativo_do_catalogo")
    planos = []

    class Espia:
        def execute(self, sql, parametros=None):
            if "item_ativo_do_catalogo" in sql:
                planos.append("\n".join(l[0] for l in conexao.execute("EXPLAIN " + sql, parametros).fetchall()))
            return conexao.execute(sql, parametros)
    assert encaixe_no_catalogo.encaixar(Espia(), "cadeira de madeira")["item"] is not None
    assert planos and all("item_ativo_do_catalogo_busca" in p and "Seq Scan on item_do_catalogo_federal" not in p for p in planos)
    conexao.close()
