"""A migração 0080 (o que a IA recebeu e respondeu) sobe antes do código que a usa, e o roteiro scripts/desfaz_o_banco_ate_a_0079.sql a desfaz (02/01/2027)."""
import shutil
from pathlib import Path

import psycopg
import pytest

from contato import chamadas_de_ia, db
from contato.lambdas import compras_banco
from tests.test_banco_na_frente import _retrato

DESFAZ = (Path(__file__).resolve().parents[1] / "scripts" / "desfaz_o_banco_ate_a_0079.sql").read_text(encoding="utf-8")
LINHA = {"passo": "novo_pedido", "documento": None, "tipo": "leitura", "tarefa": "escolha_da_compra", "modelo": "m", "custo": 0.01, "lote": False, "itens": 1,
         "uso": {"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0}, "inicio": "2027-01-02T10:00:00-03:00"}


def test_sobe_grava_como_antes_desfaz_e_sobe_de_novo(novo_banco_url, tmp_path):
    pastas = {}
    for teto in (79, 80):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pastas[79])
    try:
        antes, versao = _retrato(con), db.versao_atual(con)          # a 0079 pode ainda não estar na pasta
        with pytest.raises(psycopg.errors.RaiseException, match="nao esta na 0080"):
            con.execute(DESFAZ)
        antiga = chamadas_de_ia.gravar(con, LINHA)
        assert db.migrar(con, pastas[80]) == [80]
        nova = chamadas_de_ia.gravar(con, LINHA)
        assert [chamadas_de_ia.ler(con, n)["custo_usd"] for n in (antiga, nova)] == [0.01, 0.01]
        depois = _retrato(con)
        con.execute(DESFAZ)
        assert db.versao_atual(con) == versao < 80 and _retrato(con) == antes and chamadas_de_ia.ler(con, nova)["custo_usd"] == 0.01
        assert db.migrar(con, pastas[80]) == [80] and _retrato(con) == depois
    finally:
        con.close()


def test_quem_le_em_nome_da_pessoa_nao_alcanca_a_tabela(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    try:
        assert not con.execute("SELECT has_table_privilege('compras_acesso', 'chamada_de_ia', 'SELECT') AS pode").fetchone()["pode"]
        assert not con.execute("SELECT has_any_column_privilege('compras_acesso', 'chamada_de_ia', 'SELECT') AS pode").fetchone()["pode"]
    finally:
        con.close()
