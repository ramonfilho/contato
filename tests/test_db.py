"""Banco: a migração roda do zero e em cima de banco antigo, a guarda de instância recusa o banco
errado, a escrita é atômica, e a chave de envio não entra duas vezes."""
import shutil

import pytest

from contato import db, envio

TABELAS_DO_DESENHO = {
    "schema_version", "meta",
    "municipio", "orgao", "produto", "compra", "situacao", "pessoa", "oportunidade", "contato",
    "proposta", "descadastro", "documento_empresa", "plataforma", "ata", "emenda", "marca",
    "conta_envio", "canal_pessoa", "mensagem", "fila_envio", "resposta", "bloqueio", "ligacao",
    "porta", "varredura", "gargalo", "calendario_cidade", "post_instagram", "onda", "onda_estado",
    "nao_contatar", "orgao_partidario", "forca_local", "comissao",
    "runs", "heartbeat",
}


@pytest.fixture
def banco(tmp_path):
    con = db.conectar("venda", tmp_path / "venda.db")
    yield con
    con.close()


def _copiar_0001(pasta):
    pasta.mkdir()
    shutil.copy(db.PASTA_MIGRACOES / "0001_init.sql", pasta / "0001_init.sql")
    return pasta


def test_migracao_do_zero_cria_todas_as_tabelas(banco):
    assert db.versao_atual(banco) == len(db.listar_migracoes())
    assert TABELAS_DO_DESENHO <= set(db.tabelas(banco))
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
    with pytest.raises(Exception):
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
    with pytest.raises(RuntimeError):
        with db.escrever(banco):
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
    primeiro = envio.registrar(banco, pessoa_id=7, canal="email", passo="primeira", texto="Bom dia")
    assert primeiro > 0
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(banco, pessoa_id=7, canal="email", passo="primeira", texto="Bom dia de novo")
    assert banco.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 1
    assert banco.execute("SELECT COUNT(*) FROM fila_envio").fetchone()[0] == 1
    assert banco.execute("SELECT estado FROM mensagem WHERE id = ?", (primeiro,)).fetchone()[0] == "fila"
    assert not banco.in_transaction


def test_passo_diferente_gera_mensagem_nova(banco):
    envio.registrar(banco, pessoa_id=7, canal="email", passo="primeira", texto="Bom dia")
    envio.registrar(banco, pessoa_id=7, canal="email", passo="cobranca_1", texto="Passando de novo")
    assert banco.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 2


def test_linha_de_comando_recusa_uso_errado(capsys):
    assert db.main(["migrar"]) == 2
    assert db.main(["apagar", "venda"]) == 2
    assert db.main(["migrar", "outra"]) == 2
    assert "uso:" in capsys.readouterr().err
