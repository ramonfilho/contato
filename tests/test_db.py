"""Banco: a migração roda do zero e em cima de banco antigo, a guarda de instância recusa o banco
errado, a escrita é atômica, e a chave de envio não entra duas vezes.

Desde 05/11/2026 (fase 1 do porte) o banco é o Postgres de teste de scripts/postgres_teste.sh: cada teste
ganha um esquema novo pela fixture banco_url (tests/conftest.py), e a URL faz o papel do caminho do arquivo."""
import shutil

import pytest

from contato import config, db, envio

TABELAS_DO_DESENHO = {
    "schema_version", "meta",
    "municipio", "orgao", "pessoa", "porta", "oportunidade",
    "conta_envio", "mensagem", "resposta", "bloqueio", "nao_contatar",
    "varredura", "post_instagram", "interacao_instagram", "seguidores_dia", "runs",
    "publicacao", "progresso_da_leitura_por_data_e_fonte",  # migração 0006 (08/12/2026): a tabela única das publicações e o registro de leitura
    "contrato_potencial",  # migração 0008 (08/12/2026): a marca de qual publicação cita qual produto do catálogo
    "conferencia_de_prorrogacao",  # migração 0009 (09/12/2026): o que a releitura do contrato perto do fim achou
}
# publicacao_produto e leitura_fonte: os nomes antigos de contrato_potencial e de progresso_da_leitura_por_data_e_fonte,
# que a migração 0012 (11/12/2026) deixou como visão até os programas de fora do repositório serem trocados.
VISOES_DO_DESENHO = {"heartbeat", "calendario_cidade", "gargalo", "destino", "publicacao_produto", "leitura_fonte"}
URL_QUE_CITA_O_PARTIDO = "postgresql://127.0.0.1:5499/partido"


@pytest.fixture
def banco(banco_url):
    con = db.conectar("venda", banco_url)
    yield con
    con.close()


def _copiar_0001(pasta):
    pasta.mkdir()
    shutil.copy(db.PASTA_MIGRACOES / "0001_init.sql", pasta / "0001_init.sql")
    return pasta


def _porta(con, pessoa_id=7, endereco="ana@exemplo.mg.gov.br"):
    """Uma cidade, um órgão, uma pessoa e uma porta de e-mail dela, para as mensagens dos testes."""
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG') ON CONFLICT DO NOTHING")
        con.execute(
            "INSERT INTO orgao (cnpj, ibge, tipo, razao) "
            "VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura Exemplo') ON CONFLICT DO NOTHING"
        )
        con.execute(
            "INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) "
            "VALUES (%s, '11111111000111', 'Ana Exemplo', 'secretario', 'dom_amm') ON CONFLICT DO NOTHING",
            (pessoa_id,),
        )
        linha = con.execute(
            "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (%s, 'email', %s, 'dom_amm') RETURNING id",
            (pessoa_id, endereco),
        ).fetchone()
    return int(linha[0])


def test_migracao_do_zero_cria_exatamente_as_tabelas_do_desenho(banco):
    assert db.versao_atual(banco) == len(db.listar_migracoes())
    assert set(db.tabelas(banco)) == TABELAS_DO_DESENHO
    assert set(db.visoes(banco)) == VISOES_DO_DESENHO
    assert db.instancia_do_banco(banco) == "venda"


def test_trava_consultiva_lock_timeout_e_chaves_estrangeiras(banco):
    """A trava consultiva segura a escrita dentro do db.escrever, o lock_timeout de 30 segundos espera no lugar de
    falhar, e a chave estrangeira é sempre conferida (o Postgres não tem como desligá-la)."""
    assert banco.execute("SHOW lock_timeout").fetchone()[0] == "30s"
    travas = "SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
    assert banco.execute(travas).fetchone()[0] == 0
    with db.escrever(banco):
        assert banco.execute(travas).fetchone()[0] == 1
        assert banco.in_transaction
    assert banco.execute(travas).fetchone()[0] == 0
    assert not banco.in_transaction
    with pytest.raises(db.IntegrityError), db.escrever(banco):
        banco.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '9999999', 'prefeitura', 'Sem cidade')")
    assert not banco.in_transaction


def test_linha_responde_por_posicao_e_por_nome(banco):
    with db.escrever(banco):
        banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, %s, %s)", ("3106200", "Belo Horizonte", "MG"))
    linha = banco.execute("SELECT ibge, nome, uf FROM municipio WHERE uf LIKE '%G'").fetchone()
    assert (linha[0], linha["nome"], tuple(linha)) == ("3106200", "Belo Horizonte", ("3106200", "Belo Horizonte", "MG"))
    assert dict(linha) == {"ibge": "3106200", "nome": "Belo Horizonte", "uf": "MG"}
    with pytest.raises(IndexError):
        linha["coluna_que_nao_existe"]


def test_reabrir_nao_reaplica_a_migracao(banco_url):
    db.conectar("venda", banco_url).close()
    con = db.conectar("venda", banco_url)
    assert db.migrar(con) == []
    assert con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(db.listar_migracoes())
    con.close()


def test_banco_de_uma_instancia_e_recusado_pela_outra(banco_url):
    db.conectar("venda", banco_url).close()
    with pytest.raises(db.BancoErrado):
        db.conectar("partido", banco_url)


def test_url_que_cita_a_outra_instancia_e_recusada():
    with pytest.raises(db.BancoErrado):
        db.conectar("venda", URL_QUE_CITA_O_PARTIDO)


def test_variavel_de_ambiente_da_outra_instancia_e_recusada(banco_url, monkeypatch):
    monkeypatch.setenv("CONTATO_BANCO", URL_QUE_CITA_O_PARTIDO)
    with pytest.raises(db.BancoErrado):
        db.conectar("venda", banco_url)


def test_nome_sem_url_caminho_de_arquivo_e_instancia_desconhecida_sao_recusados(banco_url, tmp_path):
    with pytest.raises(db.BancoErrado):
        db.conectar("venda")
    with pytest.raises(db.BancoErrado):
        db.conectar("venda", tmp_path / "venda.db")  # caminho de arquivo nao e URL do Postgres
    with pytest.raises(db.BancoErrado):
        db.conectar("outra", banco_url)


def test_a_senha_da_url_nunca_aparece_em_erro():
    assert db.sem_senha("postgresql://contato:" + "segredo123@host:5432/venda") == "postgresql://contato:***@host:5432/venda"
    assert db.sem_senha("host=h dbname=venda pass" + "word=segredo123 user=u") == "host=h dbname=venda pass" + "word=*** user=u"
    with pytest.raises(db.BancoErrado) as erro:
        db.conectar("venda", "postgresql://contato:" + "segredo123@host:5432/partido")
    assert "segredo123" not in str(erro.value)


def test_config_abre_pelo_segredo_banco_url(banco_url, monkeypatch):
    cfg = config.carregar("venda")
    assert cfg.dados["segredos"]["banco_url"] == "CONTATO_VENDA_BANCO_URL"
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", banco_url)
    con = db.conectar(cfg)
    assert db.instancia_do_banco(con) == "venda"
    assert db.destino_do_banco(con).startswith("postgresql://")
    con.close()


def test_migracao_em_cima_de_banco_antigo(banco_url, tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    con = db.conectar("venda", banco_url, pasta_migracoes=pasta)
    assert db.versao_atual(con) == 1
    (pasta / "0002_teste.sql").write_text("CREATE TABLE teste_0002 (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    assert db.migrar(con, pasta) == [2]
    assert "teste_0002" in db.tabelas(con)
    assert db.versao_atual(con) == 2
    assert db.migrar(con, pasta) == []
    con.close()


def test_migracao_com_erro_nao_deixa_metade(banco_url, tmp_path):
    pasta = _copiar_0001(tmp_path / "migrations")
    con = db.conectar("venda", banco_url, pasta_migracoes=pasta)
    (pasta / "0002_quebrada.sql").write_text(
        "CREATE TABLE metade (id INTEGER PRIMARY KEY);\nCREATE TABLE metade (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )
    with pytest.raises(db.Error):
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


def test_escrever_aninhado_desfaz_so_o_bloco_de_dentro(banco):
    with db.escrever(banco):
        banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        with pytest.raises(db.IntegrityError), db.escrever(banco):
            banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'De novo', 'MG')")
        banco.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3100104', 'Abadia dos Dourados', 'MG')")
    assert banco.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == 2
    assert not banco.in_transaction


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
    linha = banco.execute("SELECT estado, tentativas, agendada_para FROM mensagem WHERE id = %s", (primeiro,)).fetchone()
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
