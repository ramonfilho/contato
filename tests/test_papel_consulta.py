"""O papel do banco só de leitura da consulta livre (carga_mapa/permissoes.aplicar_consulta e contato/consulta_livre.py).

Entra um esquema migrado do Postgres de teste e dois papéis com nome sorteado, apagados no fim: o da consulta e o que
faz as vezes do usuário restrito. Os testes conferem o que o papel lê e o que fica fora, e que o próprio banco recusa a
tabela bloqueada quando a conferência do texto e a do plano são tiradas do caminho."""
from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg import sql

from carga_mapa import permissoes
from contato import consulta_livre, db
from contato.lambdas import banco, migracao
from tests.test_lambdas import url_dona  # noqa: F401 - fixture do pytest


@pytest.fixture
def con(url_dona):  # noqa: F811 - a fixture importada
    conexao = db.conectar("venda", url_dona, migrar_ao_abrir=False)
    yield conexao
    conexao.close()


@pytest.fixture
def papeis(con):
    consulta, membro = f"t_consulta_{uuid.uuid4().hex[:12]}", f"t_membro_{uuid.uuid4().hex[:12]}"
    con.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(membro)))
    yield consulta, membro
    if con.in_transaction:
        con.execute("ROLLBACK")
    for papel in (consulta, membro):
        if con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone():
            con.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(papel)))
            con.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(papel)))


def esquema_de(con):
    return str(con.execute("SELECT current_schema()").fetchone()[0])


def pode(con, papel, relacao, privilegio="SELECT"):
    return con.execute("SELECT has_table_privilege(%s, %s, %s)",
                       (papel, f"{esquema_de(con)}.{relacao}", privilegio)).fetchone()[0]


def test_o_papel_le_as_10_tabelas_e_fica_sem_a_visao_destino(con, papeis):
    consulta, membro = papeis
    primeira = permissoes.aplicar_consulta(con, membro, papel=consulta, esquema=esquema_de(con))
    assert primeira["criado"] is True and primeira["papel"] == consulta and primeira["membro"] == membro
    assert primeira["fora"] == ["destino"]
    # As 10 tabelas da migração 0013, com pessoa e porta desde 11/12/2026, a tabela das cidades de cada consórcio
    # (0016), a dos contratos do Tribunal (0019), a das palavras guardadas para a busca (0029) e as 2 visões fora a destino.
    # Os nomes antigos das cinco tabelas da migração 0014 entram como visão, até a migração que os apaga.
    assert primeira["leitura"] == sorted([
        "calendario_cidade", "heartbeat", "progresso_da_leitura_por_data_e_fonte", "identidade_do_banco_e_ponto_de_parada_de_cada_fonte", "municipio", "orgao",
        "pessoa", "forma_de_contato", "publicacao", "contrato_potencial", "historico_de_execucao_dos_programas_com_custo_e_erro", "schema_version",
        "publicacao_produto", "leitura_fonte", "porta", "runs", "meta", "cidades_que_compoem_cada_consorcio",
        "contrato_do_tribunal_de_contas_de_minas", "classificacao_do_contrato_potencial",
        "comparacao_do_contrato_com_outra_fonte", "termo_do_contrato", "palavras_da_publicacao", *permissoes.INDICE_DA_BUSCA])
    assert set(primeira["leitura"]) | set(primeira["fora"]) == set(db.tabelas(con)) | set(db.visoes(con))
    for relacao in primeira["leitura"]:
        assert pode(con, consulta, relacao)
        assert not pode(con, consulta, relacao, "INSERT")
    for relacao in primeira["fora"]:
        assert not pode(con, consulta, relacao)
    assert con.execute("SELECT pg_has_role(%s, %s, 'MEMBER')", (membro, consulta)).fetchone()[0]
    assert not con.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname = %s", (consulta,)).fetchone()[0]
    segunda = permissoes.aplicar_consulta(con, membro, papel=consulta, esquema=esquema_de(con))
    assert segunda == {**primeira, "criado": False}


def test_a_tabela_que_passa_a_ser_bloqueada_perde_a_leitura_na_rodada_seguinte(con, papeis):
    consulta, membro = papeis
    permissoes.aplicar_consulta(con, membro, papel=consulta, esquema=esquema_de(con))
    assert pode(con, consulta, "orgao")
    depois = permissoes.aplicar_consulta(con, membro, papel=consulta, esquema=esquema_de(con),
                                         bloqueadas=("pessoa", "forma_de_contato", "orgao"))
    assert "orgao" in depois["fora"] and not pode(con, consulta, "orgao")


def test_a_consulta_roda_com_o_papel_e_o_proprio_banco_recusa_a_tabela_bloqueada(con, papeis, monkeypatch):
    consulta, membro = papeis
    permissoes.aplicar_consulta(con, membro, papel=consulta, esquema=esquema_de(con))
    usuario = con.execute("SELECT current_user").fetchone()[0]
    monkeypatch.setattr(consulta_livre, "PAPEL_CONSULTA", consulta)
    resposta = banco.executar(con, "consulta.ler", {"sql": "SELECT count(*) AS n FROM publicacao"})
    assert resposta["papel"] == consulta and resposta["linhas"] == [[0]]
    for tabela in ("pessoa", "forma_de_contato"):
        contagem = banco.executar(con, "consulta.ler", {"sql": f"SELECT count(*) AS n FROM {tabela}"})
        assert contagem["papel"] == consulta and contagem["linhas"] == [[0]]
    assert con.execute("SELECT current_user").fetchone()[0] == usuario
    # Sem a conferência do texto e sem a do plano, sobra só a barreira do banco.
    monkeypatch.setattr(consulta_livre, "validar", lambda texto: texto)
    monkeypatch.setattr(consulta_livre, "_tabelas_do_plano", lambda plano, achadas: set())
    for texto in ("SELECT * FROM destino",
                  "SELECT query_to_xml('SELECT * FROM des' || 'tino', true, false, '')",
                  "WITH x AS (DELETE FROM publicacao RETURNING *) SELECT count(*) FROM x"):
        with pytest.raises(psycopg.Error) as erro:
            banco.executar(con, "consulta.ler", {"sql": texto})
        assert isinstance(erro.value, (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction))
        assert not con.in_transaction
        assert con.execute("SELECT current_user").fetchone()[0] == usuario
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        banco.executar(con, "consulta.ler", {"sql": "SELECT count(*) FROM destino"})


def test_sem_o_papel_no_banco_a_consulta_roda_com_o_usuario_da_conexao(con, monkeypatch):
    monkeypatch.setattr(consulta_livre, "PAPEL_CONSULTA", f"t_nao_existe_{uuid.uuid4().hex[:12]}")
    resposta = banco.executar(con, "consulta.ler", {"sql": "SELECT 1 AS um"})
    assert resposta["papel"] == con.execute("SELECT current_user").fetchone()[0]


def test_a_funcao_da_migracao_tem_a_operacao_e_recusa_campo_estranho(monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    assert "papel_de_consulta" in migracao.OPERACOES
    resposta = migracao.handler({"op": "papel_de_consulta", "papel": "outro"}, None)
    assert resposta["ok"] is False and "nao aceita" in resposta["erro"]


def test_a_publicacao_refaz_o_papel_por_ultimo_e_confere_a_resposta():
    # Até 11/12/2026 a operação papel_de_consulta pedia um comando de administrador no Mac. O papel do GitHub já chama
    # a função da migração, então a publicação refaz o papel sozinha, depois da migração e do pacote novo.
    from pathlib import Path

    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    migra = workflow.index("""--payload '{"op": "migrar"}'""")
    pacote = workflow.index('aws lambda update-function-code --function-name "${FUNCAO_BANCO}"')
    papel = workflow.index("""--payload '{"op": "papel_de_consulta"}'""")
    resumo = workflow.index("- name: o que ficou no ar")
    assert migra < pacote < papel < resumo
    passo = workflow[papel:resumo]
    assert 'resposta.get("ok") is True' in passo and "sys.exit(1)" in passo
    assert '"destino" in resultado["leitura"]' in passo
    # A publicação chama a função com a credencial do papel do GitHub, e nunca com perfil do Mac.
    assert "--profile" not in workflow
