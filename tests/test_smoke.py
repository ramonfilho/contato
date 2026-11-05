"""Fumaça: o pacote importa, as duas instâncias carregam, e segredo em texto claro é recusado."""
import re

import pytest

import contato
from contato import config, db, segredos


def test_versao_do_pacote_tem_tres_numeros():
    assert re.match(r"^\d+\.\d+\.\d+$", contato.__version__)


@pytest.mark.parametrize("nome", config.INSTANCIAS)
def test_cada_instancia_carrega_sem_segredo(nome):
    cfg = config.carregar(nome)
    assert cfg.instancia == nome
    assert "banco" not in cfg.dados["caminhos"]  # a URL do Postgres e o segredo banco_url, nunca um caminho
    assert cfg.dados["segredos"]["banco_url"] == f"CONTATO_{nome.upper()}_BANCO_URL"
    assert cfg.dados["uf"] == "MG"
    assert cfg.dados["envio"]["teto_dia_frios"] > 0
    assert cfg.dados["envio"]["tentativas_max"] == 3
    assert len(cfg.palavras_barradas) >= 4
    for chave, valor in cfg.dados["segredos"].items():
        assert config.PADRAO_NOME_VARIAVEL.match(valor), (chave, valor)


def test_as_duas_instancias_nao_compartilham_banco_nem_palavras():
    venda = config.carregar("venda")
    partido = config.carregar("partido")
    assert venda.dados["segredos"]["banco_url"] != partido.dados["segredos"]["banco_url"]
    assert venda.dados["caminhos"]["perfil_navegador"] != partido.dados["caminhos"]["perfil_navegador"]
    assert "partido" in [p.lower() for p in venda.palavras_barradas]
    assert "bring data" in [p.lower() for p in partido.palavras_barradas]


def test_instancia_desconhecida_e_recusada():
    with pytest.raises(config.ConfigError):
        config.carregar("outra")


def test_arquivo_ausente_e_recusado(tmp_path):
    with pytest.raises(config.ConfigError):
        config.carregar("venda", pasta=tmp_path)


def test_arquivo_que_diz_outra_instancia_e_recusado(tmp_path):
    (tmp_path / "venda.toml").write_text('instancia = "partido"\n', encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.carregar("venda", pasta=tmp_path)


def test_valor_em_texto_claro_na_secao_segredos_e_recusado(tmp_path):
    (tmp_path / "venda.toml").write_text(
        'instancia = "venda"\n[caminhos]\nbanco = "x.db"\n[segredos]\nanthropic = "valor-em-texto-claro"\n',
        encoding="utf-8",
    )
    with pytest.raises(config.ConfigError):
        config.carregar("venda", pasta=tmp_path)


def test_chave_suspeita_fora_da_secao_segredos_e_recusada(tmp_path):
    (tmp_path / "venda.toml").write_text(
        'instancia = "venda"\n[caminhos]\nbanco = "x.db"\n[segredos]\n[contas]\nsenha_imap = "abc"\n',
        encoding="utf-8",
    )
    with pytest.raises(config.ConfigError):
        config.carregar("venda", pasta=tmp_path)


def test_secao_obrigatoria_ausente_e_recusada(tmp_path):
    (tmp_path / "venda.toml").write_text('instancia = "venda"\n[segredos]\n', encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.carregar("venda", pasta=tmp_path)


def test_segredo_vem_da_variavel_de_ambiente(monkeypatch):
    cfg = config.carregar("venda")
    monkeypatch.setenv(cfg.dados["segredos"]["anthropic"], "valor-de-teste")
    assert config.segredo(cfg, "anthropic") == "valor-de-teste"


def test_segredo_ausente_explica_sem_vazar(monkeypatch):
    cfg = config.carregar("venda")
    monkeypatch.delenv(cfg.dados["segredos"]["anthropic"], raising=False)
    monkeypatch.setattr(config, "_keychain", lambda instancia, nome: None)
    with pytest.raises(config.ConfigError) as erro:
        config.segredo(cfg, "anthropic")
    assert "CONTATO_VENDA_ANTHROPIC" in str(erro.value)
    assert "add-generic-password" in str(erro.value)


def test_segredo_nao_declarado_e_recusado():
    cfg = config.carregar("venda")
    with pytest.raises(config.ConfigError):
        config.segredo(cfg, "inexistente")


def test_keychain_fora_do_mac_devolve_none(monkeypatch):
    def sem_security(*args, **kwargs):
        raise FileNotFoundError("security")

    monkeypatch.setattr(segredos.subprocess, "run", sem_security)
    assert config._keychain("venda", "anthropic") is None


def test_pausado_le_o_motivo(banco_url):
    """A pausa mora em meta (fase 2 do porte, 05/11/2026), no lugar do arquivo PAUSADO ao lado do banco."""
    con = db.conectar("venda", banco_url)
    assert db.pausado(con) is None
    db.pausar(con, "viagem ate 30/10")
    assert db.pausado(con) == "viagem ate 30/10"
    db.pausar(con, "   ")
    assert db.pausado(con) == "sem motivo escrito"
    db.retomar(con)
    assert db.pausado(con) is None
    con.close()
