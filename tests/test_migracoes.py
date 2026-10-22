"""Migrações e trava (roadmap 1.5): o esquema aplica do zero e só uma vez, dois processos escrevendo juntos
esperam a trava em vez de cair com database is locked, e dois processos abrindo um banco novo ao mesmo
tempo aplicam cada migração uma vez só. Os processos são de verdade (subprocess), não threads."""
import subprocess
import sys

import pytest

from contato import db

ESCRITOR = r"""
import sys
from contato import db
instancia, caminho, prefixo, n = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
con = db.conectar(instancia, caminho)
for i in range(n):
    with db.escrever(con):
        con.execute(
            "INSERT INTO municipio (ibge, nome, uf) VALUES (?, ?, 'MG')",
            (f"{prefixo}{i:06d}", f"cidade {prefixo} {i}"),
        )
con.close()
print("ok", prefixo, n)
"""


def _escritores(caminho, linhas, quantos=2):
    """Lança `quantos` processos ao mesmo tempo, cada um gravando `linhas` municípios no mesmo banco."""
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", ESCRITOR, "venda", str(caminho), str(k), str(linhas)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for k in range(quantos)
    ]
    resultados = []
    for proc in procs:
        saida, erro = proc.communicate(timeout=300)
        resultados.append((proc.returncode, saida, erro))
    return resultados


def _conferir(caminho, resultados, esperado):
    for codigo, saida, erro in resultados:
        assert codigo == 0, erro
        assert "locked" not in erro.lower()
        assert saida.startswith("ok")
    con = db.conectar("venda", caminho)
    try:
        assert con.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == esperado
        total = len(db.listar_migracoes())
        assert db.versao_atual(con) == total
        assert con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == total
        assert con.execute("SELECT COUNT(*) FROM meta WHERE chave = 'instancia'").fetchone()[0] == 1
    finally:
        con.close()


def test_dois_processos_escrevendo_juntos_nao_dao_database_is_locked(tmp_path):
    caminho = tmp_path / "venda.db"
    db.conectar("venda", caminho).close()
    _conferir(caminho, _escritores(caminho, 300, quantos=2), 600)


def test_tres_processos_abrindo_um_banco_novo_ao_mesmo_tempo(tmp_path):
    """A primeira rodada de todas: ninguém aplicou o esquema ainda, e a versão é relida sob a trava."""
    caminho = tmp_path / "venda.db"
    assert not caminho.exists()
    _conferir(caminho, _escritores(caminho, 60, quantos=3), 180)


def test_migracao_aplica_do_zero_e_so_uma_vez(tmp_path):
    con = db.conectar("venda", tmp_path / "venda.db")
    total = len(db.listar_migracoes())
    assert total >= 1
    assert db.versao_atual(con) == total
    assert db.migrar(con) == []
    versoes = [linha[0] for linha in con.execute("SELECT versao FROM schema_version ORDER BY versao")]
    assert versoes == list(range(1, total + 1))
    assert not con.in_transaction
    con.close()


def test_declaracoes_separa_por_ponto_e_virgula_e_entende_trigger_e_texto():
    sql = (
        "-- cabecalho\n"
        "CREATE TABLE a (id INTEGER);  -- comentario no fim da linha\n"
        "\n"
        "CREATE TRIGGER t BEFORE INSERT ON a\n"
        "BEGIN\n"
        "  SELECT RAISE(ABORT, 'ponto;e;virgula no texto');\n"
        "END;\n"
        "-- fim\n"
    )
    itens = db.declaracoes(sql)
    assert len(itens) == 2
    assert itens[0].lstrip("-cabeçalho \n").startswith("CREATE TABLE a")
    assert "CREATE TRIGGER t" in itens[1]
    assert itens[1].rstrip().endswith("END;")


def test_declaracoes_recusa_sql_sem_ponto_e_virgula_no_fim():
    with pytest.raises(db.MigracaoInvalida):
        db.declaracoes("CREATE TABLE sem_fim (id INTEGER)")
    assert db.declaracoes("-- so comentario\n\n") == []


def test_migracao_sem_ponto_e_virgula_no_fim_nao_entra(tmp_path):
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    (pasta / "0001_init.sql").write_text("CREATE TABLE a (id INTEGER)", encoding="utf-8")
    with pytest.raises(db.MigracaoInvalida):
        db.conectar("venda", tmp_path / "venda.db", pasta_migracoes=pasta)
