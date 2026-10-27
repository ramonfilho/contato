"""Banco: a migração roda do zero e em cima de banco antigo, a guarda de instância recusa o banco
errado, a escrita é atômica, e a chave de envio não entra duas vezes."""
import shutil
import sqlite3

import pytest

from contato import db, envio

TABELAS_DO_DESENHO = {
    "schema_version", "meta",
    "municipio", "orgao", "pessoa", "porta", "oportunidade",
    "conta_envio", "mensagem", "resposta", "bloqueio", "nao_contatar",
    "varredura", "post_instagram", "interacao_instagram", "seguidores_dia", "runs",
}
VISOES_DO_DESENHO = {"heartbeat", "calendario_cidade", "gargalo", "destino"}


@pytest.fixture
def banco(tmp_path):
    con = db.conectar("venda", tmp_path / "venda.db")
    yield con
    con.close()


def _copiar_0001(pasta):
    pasta.mkdir()
    shutil.copy(db.PASTA_MIGRACOES / "0001_init.sql", pasta / "0001_init.sql")
    return pasta


def _porta(con, pessoa_id=7, endereco="ana@exemplo.mg.gov.br"):
    """Uma cidade, um órgão, uma pessoa e uma porta de e-mail dela, para as mensagens dos testes."""
    with db.escrever(con):
        con.execute("INSERT OR IGNORE INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute(
            "INSERT OR IGNORE INTO orgao (cnpj, ibge, tipo, razao) "
            "VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura Exemplo')"
        )
        con.execute(
            "INSERT OR IGNORE INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) "
            "VALUES (?, '11111111000111', 'Ana Exemplo', 'secretario', 'dom_amm')",
            (pessoa_id,),
        )
        cursor = con.execute(
            "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (?, 'email', ?, 'dom_amm')",
            (pessoa_id, endereco),
        )
    return int(cursor.lastrowid)


def test_migracao_do_zero_cria_exatamente_as_tabelas_do_desenho(banco):
    assert db.versao_atual(banco) == len(db.listar_migracoes())
    assert set(db.tabelas(banco)) == TABELAS_DO_DESENHO
    visoes = {linha[0] for linha in banco.execute("SELECT name FROM sqlite_master WHERE type = 'view'")}
    assert visoes == VISOES_DO_DESENHO
    assert db.instancia_do_banco(banco) == "venda"


def test_wal_busy_timeout_e_foreign_keys(banco):
    assert banco.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert banco.execute("PRAGMA busy_timeout").fetchone()[0] == db.BUSY_TIMEOUT_MS
    assert banco.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_reabrir_nao_reaplica_a_migracao(tmp_path):
    caminho = tmp_path / "venda.db"
    db.conectar("venda", caminho).close()
    con = db.conectar("venda", caminho)
    assert db.migrar(con) == []
    assert con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(db.listar_migracoes())
    con.close()


def test_banco_de_uma_instancia_e_recusado_pela_outra(tmp_path):
    caminho = tmp_path / "dados.db"
    db.conectar("venda", caminho).close()
    with pytest.raises(db.BancoErrado):
        db.conectar("partido", caminho)


def test_caminho_que_cita_a_outra_instancia_e_recusado(tmp_path):
    with pytest.raises(db.BancoErrado):
        db.conectar("venda", tmp_path / "partido.db")


def test_variavel_de_ambiente_da_outra_instancia_e_recusada(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTATO_BANCO", str(tmp_path / "partido.db"))
    with pytest.raises(db.BancoErrado):
        db.conectar("venda", tmp_path / "venda.db")


def test_nome_sem_caminho_e_instancia_desconhecida_sao_recusados(tmp_path):
    with pytest.raises(db.BancoErrado):
        db.conectar("venda")
    with pytest.raises(db.BancoErrado):
        db.conectar("outra", tmp_path / "x.db")


def test_migracao_em_cima_de_banco_antigo(tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    con = db.conectar("venda", tmp_path / "venda.db", pasta_migracoes=pasta)
    assert db.versao_atual(con) == 1
    (pasta / "0002_teste.sql").write_text("CREATE TABLE teste_0002 (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    assert db.migrar(con, pasta) == [2]
    assert "teste_0002" in db.tabelas(con)
    assert db.versao_atual(con) == 2
    assert db.migrar(con, pasta) == []
    con.close()


def test_migracao_com_erro_nao_deixa_metade(tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    con = db.conectar("venda", tmp_path / "venda.db", pasta_migracoes=pasta)
    (pasta / "0002_quebrada.sql").write_text(
        "CREATE TABLE metade (id INTEGER PRIMARY KEY);\nCREATE TABLE metade (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )
    with pytest.raises(sqlite3.OperationalError):
        db.migrar(con, pasta)
    assert not con.in_transaction
    assert db.versao_atual(con) == 1
    assert "metade" not in db.tabelas(con)
    con.close()


def test_numeracao_com_salto_e_recusada(tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    (pasta / "0003_salto.sql").write_text("CREATE TABLE salto (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    with pytest.raises(db.MigracaoInvalida):
        db.listar_migracoes(pasta)


def test_nome_fora_do_padrao_e_recusado(tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    (pasta / "init2.sql").write_text("", encoding="utf-8")
    with pytest.raises(db.MigracaoInvalida):
        db.listar_migracoes(pasta)


def test_escrever_desfaz_tudo_quando_o_bloco_falha(banco):
    with pytest.raises(RuntimeError), db.escrever(banco):
        banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        raise RuntimeError("falha no meio")
    assert banco.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == 0
    with db.escrever(banco):
        banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
    assert banco.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == 1


def test_chave_de_envio_e_deterministica_e_sensivel_a_cada_parte():
    chave = envio.chave_envio("venda", 7, "email", "primeira")
    assert chave == envio.chave_envio("venda", 7, "email", "primeira")
    assert len(chave) == 64
    assert chave != envio.chave_envio("venda", 7, "email", "cobranca_1")
    assert chave != envio.chave_envio("venda", 8, "email", "primeira")
    assert chave != envio.chave_envio("venda", 7, "instagram", "primeira")
    assert chave != envio.chave_envio("partido", 7, "email", "primeira")
    with pytest.raises(ValueError):
        envio.chave_envio("venda", 7, "", "primeira")


def test_a_mesma_chave_nao_entra_duas_vezes(banco):
    porta = _porta(banco)
    primeiro = envio.registrar(banco, porta_id=porta, passo="primeira", texto="Bom dia")
    assert primeiro > 0
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(banco, porta_id=porta, passo="primeira", texto="Bom dia de novo")
    assert banco.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 1
    linha = banco.execute("SELECT estado, tentativas, agendada_para FROM mensagem WHERE id = ?", (primeiro,)).fetchone()
    assert (linha["estado"], linha["tentativas"]) == ("fila", 0)
    assert linha["agendada_para"] is not None
    assert not banco.in_transaction


def test_dois_emails_da_mesma_pessoa_nao_recebem_a_primeira_duas_vezes(banco):
    envio.registrar(banco, porta_id=_porta(banco), passo="primeira", texto="Bom dia")
    outra = _porta(banco, endereco="ana.exemplo@exemplo.mg.gov.br")
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(banco, porta_id=outra, passo="primeira", texto="Bom dia")


def test_passo_diferente_gera_mensagem_nova(banco):
    porta = _porta(banco)
    envio.registrar(banco, porta_id=porta, passo="primeira", texto="Bom dia")
    envio.registrar(banco, porta_id=porta, passo="cobranca_1", texto="Passando de novo")
    assert banco.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 2


def test_porta_que_nao_existe_nao_vira_mensagem(banco):
    with pytest.raises(LookupError):
        envio.registrar(banco, porta_id=999, passo="primeira", texto="Bom dia")
    assert banco.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0


def test_linha_de_comando_recusa_uso_errado(capsys):
    assert db.main(["migrar"]) == 2
    assert db.main(["apagar", "venda"]) == 2
    assert db.main(["migrar", "outra"]) == 2
    assert "uso:" in capsys.readouterr().err
