"""O job aberto pelo usuário restrito (contato/jobs/base.py, abrir_banco), como o contêiner da carga do mapa na AWS.

O usuário do teste tem os privilégios que a carga das fontes pede no RDS: leitura, inserção e atualização em municipio,
orgao, pessoa, porta, meta e runs, e só leitura em schema_version. Ele não cria tabela, então o db.conectar de sempre
cairia no bootstrap, e com CONTATO_BANCO_RESTRITO=1 o job entra sem bootstrap e sem migração."""
import uuid
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from carga_mapa import permissoes
from contato import db
from contato.fontes import comum
from contato.jobs import base


def url_com_usuario(url, usuario):
    partes = urlsplit(url)
    netloc = f"{usuario}@{partes.hostname}" + (f":{partes.port}" if partes.port else "")
    return urlunsplit(partes._replace(netloc=netloc))


@pytest.fixture
def url_carga(novo_banco_url):
    url_dona = novo_banco_url()
    db.conectar("venda", url_dona).close()
    admin = psycopg.connect(url_dona, autocommit=True)
    esquema = admin.execute("SELECT current_schema()").fetchone()[0]
    papel = f"t_carga_{uuid.uuid4().hex[:12]}"
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(papel)))
    # O que o contato_lambda já tinha desde a tarefa 3: leitura de schema_version e escrita em runs.
    admin.execute(sql.SQL("GRANT SELECT ON {}.schema_version TO {}").format(sql.Identifier(esquema), sql.Identifier(papel)))
    admin.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON {}.historico_de_execucao_dos_programas_com_custo_e_erro TO {}").format(sql.Identifier(esquema), sql.Identifier(papel)))
    derivado = f"{esquema}_derivado"
    feitos = permissoes.aplicar(admin, papel, esquema, derivado)
    assert permissoes.aplicar(admin, papel, esquema, derivado) == feitos  # rodar de novo não muda nada
    yield url_com_usuario(url_dona, papel), derivado
    admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(derivado)))
    admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(papel)))
    admin.close()


def test_restrito_sem_a_variavel_cai_no_bootstrap(url_carga, monkeypatch):
    url_carga, _ = url_carga
    monkeypatch.delenv(base.VARIAVEL_RESTRITO, raising=False)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        base.executar("teste", lambda cfg, con: 1, ["--instancia", "venda", "--banco", url_carga])


def test_restrito_com_a_variavel_grava_runs(url_carga, monkeypatch, capsys):
    url_carga, _ = url_carga
    monkeypatch.setenv(base.VARIAVEL_RESTRITO, "1")
    assert base.executar("teste", lambda cfg, con: 4, ["--instancia", "venda", "--banco", url_carga]) == 0
    assert "[teste] ok" in capsys.readouterr().out
    con = db.conectar_restrito("venda", url_carga)
    estado, itens = con.execute("SELECT estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    assert (estado, itens) == ("ok", 4)


def test_restrito_pela_url_do_segredo(url_carga, monkeypatch):
    url_carga, _ = url_carga
    monkeypatch.setenv(base.VARIAVEL_RESTRITO, "1")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url_carga)
    assert base.executar("teste", lambda cfg, con: 2, ["--instancia", "venda"]) == 0


def test_tarefa_do_fargate_liga_o_restrito():
    from pathlib import Path

    texto = (Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform" / "fontes.tf").read_text()
    assert '{ name = "CONTATO_BANCO_RESTRITO", value = "1" }' in texto
    assert "CONTATO_IBGE_ORIGEM" not in texto  # a variável só servia ao download do IBGE, apagado em 14/12/2026
    assert '"carga_mapa.fontes", "ibge"' not in texto


def test_restrito_grava_municipio_e_meta_mas_nao_apaga_nem_cria_tabela(url_carga):
    url_carga, derivado = url_carga
    con = db.conectar_restrito("venda", url_carga)
    con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('9999999', 'Teste', 'MG')")
    con.execute("UPDATE municipio SET nome = 'Teste 2' WHERE ibge = '9999999'")
    con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES ('teste.marca', '1')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("DELETE FROM municipio WHERE ibge = '9999999'")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("CREATE TABLE nova_tabela (x int)")
    con.execute(f'CREATE VIEW "{derivado}".visao_teste AS SELECT count(*) AS n FROM municipio')
    assert con.execute(f'SELECT n FROM "{derivado}".visao_teste').fetchone()[0] == 1
    con.close()


def test_restrito_grava_e_troca_a_tentativa_sem_pessoa_dos_leitores(url_carga):
    """A marca da fila dos leitores (meta.<leitor>.tentativa.<cnpj>) só pede leitura, inserção e atualização em meta."""
    url_carga, _ = url_carga
    con = db.conectar_restrito("venda", url_carga)
    comum.gravar_tentativa(con, "pncp_assinatura", "18000001000101", "sem_edital")
    comum.gravar_tentativa(con, "pncp_assinatura", "18000001000101", "sem_assinatura")
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {"18000001000101": f"{comum.hoje()} sem_assinatura"}
    comum.gravar_tentativa(con, "pncp_assinatura", "18000001000101", comum.TENTATIVA_OK)
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {}
    con.close()


def test_o_usuario_restrito_tem_teto_de_conexoes_e_o_banco_recusa_a_nona(url_carga):
    """13/12/2026: o usuário da função do banco tem teto de 10 conexões no próprio banco. Em 12/12/2026 a carga em
    oito cadeias abriu 16 e o banco reiniciou."""
    url, _ = url_carga
    assert permissoes.TETO_DE_CONEXOES == 10
    abertas = [psycopg.connect(url) for _ in range(permissoes.TETO_DE_CONEXOES)]
    try:
        teto = abertas[0].execute("SELECT rolconnlimit FROM pg_roles WHERE rolname = current_user").fetchone()[0]
        assert teto == permissoes.TETO_DE_CONEXOES
        with pytest.raises(psycopg.OperationalError, match="too many connections for role"):
            psycopg.connect(url)
    finally:
        for con in abertas:
            con.close()
