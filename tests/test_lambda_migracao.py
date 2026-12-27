"""A Lambda da migração (contato/lambdas/migracao.py): lê o estado sem mudar nada, aplica o que falta com o dono,
concede as permissões da carga e recusa o pacote que traz a migração de 02/12/2026 do ramo pausado."""
from __future__ import annotations

import shutil
import uuid

import psycopg
import pytest
from psycopg import sql

from contato import db
from contato.lambdas import migracao


def _pasta_ate_a_5(destino):
    destino.mkdir()
    for numero, _, arquivo in db.listar_migracoes():
        if numero <= 5:
            shutil.copy(arquivo, destino / arquivo.name)
    return destino


@pytest.fixture
def banco_na_5(novo_banco_url, tmp_path):
    """Um esquema reivindicado pela venda e parado na versão 5, como o banco da nuvem antes da 0006."""
    url = novo_banco_url()
    db.conectar("venda", url, pasta_migracoes=_pasta_ate_a_5(tmp_path / "ate_a_5")).close()
    return url


@pytest.fixture
def na_migracao(banco_na_5, monkeypatch):
    """O ambiente da função: a instância e a URL do dono na variável que config.segredo lê."""
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-migracao")
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", banco_na_5)
    return banco_na_5


@pytest.fixture
def restrito(banco_na_5):
    """Um usuário restrito só deste teste e o esquema derivado dele, apagados no fim."""
    admin = psycopg.connect(banco_na_5, autocommit=True)
    esquema = admin.execute("SELECT current_schema()").fetchone()[0]
    papel = f"t_migra_{uuid.uuid4().hex[:12]}"
    derivado = f"{esquema}_derivado"
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(papel)))
    yield papel, derivado, esquema
    admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(derivado)))
    admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(papel)))
    admin.close()


def _versao(url):
    con = db.conectar_leitura("venda", url)
    try:
        return db.versao_atual(con)
    finally:
        con.close()


def test_estado_le_a_versao_e_as_linhas_sem_mudar_nada(na_migracao):
    resposta = migracao.handler({"op": "estado"})
    assert resposta["ok"] is True, resposta
    resultado = resposta["resultado"]
    assert resultado["versao"] == 5
    assert "0006_publicacao" in resultado["pacote"]
    assert resultado["linhas"]["compra"] == 0
    assert "publicacao" not in resultado["linhas"]
    assert _versao(na_migracao) == 5


def test_migrar_aplica_o_que_falta_e_concede_as_permissoes_da_carga(na_migracao, restrito):
    papel, derivado, esquema = restrito
    ultima = db.listar_migracoes()[-1][0]
    resposta = migracao.handler({"op": "migrar", "papel": papel, "derivado": derivado})
    assert resposta["ok"] is True, resposta
    resultado = resposta["resultado"]
    assert (resultado["versao_antes"], resultado["versao"]) == (5, ultima)
    assert resultado["aplicadas"] == list(range(6, ultima + 1))
    assert {"publicacao", "progresso_da_leitura_por_data_e_fonte"} <= set(resultado["tabelas"])
    assert f"SELECT, INSERT, UPDATE em {esquema}.publicacao" in resultado["permissoes"]
    admin = psycopg.connect(na_migracao, autocommit=True)
    pode = admin.execute(
        "SELECT has_table_privilege(%s, %s, 'INSERT')", (papel, f"{esquema}.progresso_da_leitura_por_data_e_fonte")
    ).fetchone()[0]
    admin.close()
    assert pode is True
    # Rodar de novo não aplica nada e devolve as mesmas permissões.
    de_novo = migracao.handler({"op": "migrar", "papel": papel, "derivado": derivado})["resultado"]
    assert (de_novo["versao_antes"], de_novo["aplicadas"]) == (ultima, [])
    assert de_novo["permissoes"] == resultado["permissoes"]


def test_o_pacote_com_a_migracao_de_02_12_e_recusado_sem_tocar_no_banco(na_migracao, tmp_path, monkeypatch):
    pasta = _pasta_ate_a_5(tmp_path / "ramo_pausado")
    (pasta / "0006_contrato_publicado.sql").write_text("CREATE TABLE contrato_publicado (id BIGINT);\n", encoding="utf-8")
    monkeypatch.setattr(migracao, "PASTA", pasta)
    for op in ("migrar", "estado"):
        resposta = migracao.handler({"op": op})
        assert resposta["ok"] is False
        assert "0006_contrato_publicado" in resposta["erro"]
    assert _versao(na_migracao) == 5


def test_sem_a_url_do_dono_a_resposta_diz_o_que_falta(monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.delenv("CONTATO_VENDA_BANCO_URL", raising=False)
    resposta = migracao.handler({"op": "migrar"})
    assert resposta["ok"] is False
    assert migracao.SCRIPT_DO_SEGREDO in resposta["erro"]


@pytest.mark.parametrize(
    "evento",
    [{"op": "apagar"}, {"op": "estado", "papel": "x"}, {"op": "migrar", "papel": "a; DROP ROLE b"},
     {"op": "migrar", "tabela": "compra"}, "migrar"],
)
def test_evento_fora_da_lista_fechada_e_recusado_antes_do_banco(evento, monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.delenv("CONTATO_VENDA_BANCO_URL", raising=False)
    resposta = migracao.handler(evento)
    assert resposta["ok"] is False
    assert migracao.SCRIPT_DO_SEGREDO not in resposta["erro"]


def test_o_limite_da_migracao_e_900_s_a_cli_espera_930_s_e_os_lotes_continuam_parando_aos_300_s():
    """As migrações 0028 e 0029 montam índice e tabela sobre a publicacao inteira e precisam de mais que os 300 s de antes. O limite da
    função sobe ao máximo da Lambda, a espera da CLI na publicação fica 30 s acima dele, o trabalho da publicação ganha folga para os
    15 minutos, e as operações em lote param como antes, porque o programa da busca dos termos espera 330 s por chamada."""
    import re
    import time
    from pathlib import Path
    from types import SimpleNamespace
    raiz = Path(__file__).resolve().parents[1]
    funcao = (raiz / "carga_mapa" / "terraform" / "migracao.tf").read_text(encoding="utf-8")
    assert re.search(r"^  timeout = 900$", funcao, re.MULTILINE)
    publica = (raiz / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = publica[publica.index("- name: migração do banco (função na rede privada"):]
    assert "--cli-read-timeout 930 --payload '{\"op\": \"migrar\"}'" in passo[:600]
    trabalho = publica[publica.index("\n  publica:\n"):]
    assert "    timeout-minutes: 45\n" in trabalho[:trabalho.index("    steps:")]
    assert migracao.LIMITE_DOS_LOTES_MS == 300_000
    assert migracao._restante_dos_lotes(object()) is None
    restante = migracao._restante_dos_lotes(SimpleNamespace(get_remaining_time_in_millis=lambda: 900_000))
    assert 299_000 < restante() <= 300_000
    curto = migracao._restante_dos_lotes(SimpleNamespace(get_remaining_time_in_millis=lambda: 120_000))
    time.sleep(0.01)
    assert 119_000 < curto() < 120_000
