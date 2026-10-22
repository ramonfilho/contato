"""Migrações e trava (roadmap 1.5): o esquema aplica do zero e só uma vez, dois processos escrevendo juntos
esperam a trava em vez de cair com database is locked, e dois processos abrindo um banco novo ao mesmo
tempo aplicam cada migração uma vez só. Os processos são de verdade (subprocess), não threads."""
import shutil
import sqlite3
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


def _pasta_com(tmp_path, *nomes):
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    for nome in nomes:
        shutil.copy(db.PASTA_MIGRACOES / nome, pasta / nome)
    return pasta


def test_0001_e_0002_do_zero_dao_a_versao_2_e_pessoa_exige_uf(tmp_path):
    """Aceite da 2.5: as duas migrações aplicam do zero, e pessoa recusa linha sem uf."""
    con = db.conectar("venda", tmp_path / "venda.db")
    assert db.versao_atual(con) >= 2
    nomes = [linha[0] for linha in con.execute("SELECT nome FROM schema_version ORDER BY versao")]
    assert nomes[:2] == ["init", "contato"]
    colunas = {linha[1]: linha for linha in con.execute("PRAGMA table_info(pessoa)")}
    assert colunas["uf"][3] == 1
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (nome, uf) VALUES ('Maria', 'MG')")
    with pytest.raises(sqlite3.IntegrityError):
        with db.escrever(con):
            con.execute("INSERT INTO pessoa (nome) VALUES ('Sem estado')")
    with pytest.raises(sqlite3.IntegrityError):
        with db.escrever(con):
            con.execute("INSERT INTO pessoa (nome, uf) VALUES ('Estado por extenso', 'Minas')")
    assert con.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 1
    assert not con.in_transaction
    con.close()


def test_0002_em_cima_de_banco_que_so_tinha_0001_guarda_as_pessoas(tmp_path):
    """O banco da manhã de 22/10 (versão 1) sobe para a 2 sem perder linha, e quem não tinha uf herda o do órgão."""
    pasta = _pasta_com(tmp_path, "0001_init.sql")
    con = db.conectar("venda", tmp_path / "venda.db", pasta_migracoes=pasta)
    assert db.versao_atual(con) == 1
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, uf, tipo) VALUES ('11111111000111', 'MG', 'prefeitura')")
        con.execute(
            "INSERT INTO pessoa (id, cnpj_orgao, uf, nome, cargo) VALUES (7, '11111111000111', 'MG', 'Ana', 'secretaria')"
        )
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome) VALUES (8, '11111111000111', 'Bento')")
        con.execute("INSERT INTO canal_pessoa (pessoa_id, plataforma, endereco) VALUES (7, 'email', 'ana@x.gov.br')")
    shutil.copy(db.PASTA_MIGRACOES / "0002_contato.sql", pasta / "0002_contato.sql")
    assert db.migrar(con, pasta) == [2]
    assert db.versao_atual(con) == 2
    linhas = con.execute("SELECT id, uf, nome, cargo, saiu FROM pessoa ORDER BY id").fetchall()
    assert [tuple(linha) for linha in linhas] == [(7, "MG", "Ana", "secretaria", 0), (8, "MG", "Bento", None, 0)]
    assert con.execute("SELECT COUNT(*) FROM canal_pessoa WHERE pessoa_id = 7").fetchone()[0] == 1
    assert "pessoa_nova" not in db.tabelas(con)
    assert "idx_porta_unica" in [linha[0] for linha in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")]
    con.close()


def test_0002_para_e_volta_atras_quando_uma_pessoa_antiga_nao_tem_uf_em_lugar_nenhum(tmp_path):
    pasta = _pasta_com(tmp_path, "0001_init.sql")
    con = db.conectar("venda", tmp_path / "venda.db", pasta_migracoes=pasta)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (nome) VALUES ('Sem orgao e sem estado')")
    shutil.copy(db.PASTA_MIGRACOES / "0002_contato.sql", pasta / "0002_contato.sql")
    with pytest.raises(sqlite3.IntegrityError):
        db.migrar(con, pasta)
    assert not con.in_transaction
    assert db.versao_atual(con) == 1
    assert con.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 1
    assert "pessoa_nova" not in db.tabelas(con)
    con.close()


def test_a_mesma_porta_e_o_mesmo_canal_nao_entram_duas_vezes(tmp_path):
    """A captura pode rodar de novo (levantamento.para_orgao, roadmap 3.6) sem duplicar porta nem canal."""
    con = db.conectar("venda", tmp_path / "venda.db")
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, nome, uf) VALUES (1, 'Ana', 'MG')")
        con.execute("INSERT INTO canal_pessoa (pessoa_id, plataforma, endereco) VALUES (1, 'email', 'ana@x.gov.br')")
        con.execute("INSERT INTO porta (orgao_id, canal, endereco, ordem) VALUES ('111', 'email', 'licitacao@x.gov.br', 1)")
    repetidos = (
        "INSERT INTO canal_pessoa (pessoa_id, plataforma, endereco) VALUES (1, 'email', 'ana@x.gov.br')",
        "INSERT INTO porta (orgao_id, canal, endereco, ordem) VALUES ('111', 'email', 'licitacao@x.gov.br', 2)",
    )
    for sql in repetidos:
        with pytest.raises(sqlite3.IntegrityError):
            with db.escrever(con):
                con.execute(sql)
    assert con.execute("SELECT COUNT(*) FROM canal_pessoa").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM porta").fetchone()[0] == 1
    con.close()
