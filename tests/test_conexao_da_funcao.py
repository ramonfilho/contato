"""A conexão de cada cópia da função do banco do piloto com o teto de conexões cheio (contato/conexao_da_funcao.py, 23/12/2026), no Postgres de teste. O
papel tem o teto que a migração dá, e cada ConexaoDaFuncao faz o papel de uma cópia da função na nuvem."""
from __future__ import annotations

import threading
import time

import psycopg
import pytest

from contato import conexao_da_funcao as cf
from contato import db
from contato.lambdas import compras_banco, compras_migracao
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401 - a fixture do banco do piloto


@pytest.fixture
def url(piloto):  # noqa: F811
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    return _url_do_app(dono, papel)


@pytest.fixture
def copias(url):
    """nova() dá uma cópia da função, com a conexão dela. Todas fecham no fim."""
    todas = []

    def nova(**mais):
        todas.append(cf.ConexaoDaFuncao(lambda: db.conectar_restrito("compras", url), **mais))
        return todas[-1]
    yield nova
    for c in todas:
        c.fechar()


def _encher(url, quantas=compras_migracao.TETO_DE_CONEXOES):
    return [psycopg.connect(url, autocommit=True) for _ in range(quantas)]


def test_com_o_teto_cheio_a_funcao_espera_e_grava_quando_uma_sai(url, piloto, monkeypatch, capsys):  # noqa: F811
    """O caso das 18:44 de 23/12/2026: 10 conexões abertas, e a chamada seguinte voltava com erro."""
    _ao_app(monkeypatch, *piloto)
    presas = _encher(url)
    solta = threading.Timer(0.6, presas.pop().close)
    solta.start()
    try:
        inicio = time.monotonic()
        r = compras_banco.handler({"op": "prova.gravar", "texto": "uma vez"})
        assert r["ok"] is True and 0.4 < time.monotonic() - inicio < 5
        assert "o teto estava cheio: esperou" in capsys.readouterr().err
    finally:
        solta.join()
        for c in presas:
            c.close()
    linhas = compras_banco.handler({"op": "prova.ler"})["resultado"]
    assert str(linhas).count("uma vez") == 1


def test_a_espera_tem_fim_e_o_erro_continua_acendendo_o_alarme(url, piloto, monkeypatch):  # noqa: F811
    _ao_app(monkeypatch, *piloto)
    monkeypatch.setattr(cf, "ESPERA_S", 0.5)
    presas = _encher(url)
    try:
        r = compras_banco.handler({"op": "ping"})
    finally:
        for c in presas:
            c.close()
    assert r["ok"] is False and "OperationalError: nao deu para abrir" in r["erro"] and "too many connections" in r["erro"]


def test_dois_picos_de_20_paginas_passam_no_teto_de_10(url, copias):
    """Cada página faz 3 chamadas, uma depois da outra, e cada chamada vai para uma cópia livre ou para uma nova, como a AWS faz."""
    livres, trava, falhas = [], threading.Lock(), []

    def chamada():
        with trava:
            copia = livres.pop() if livres else copias()
        try:
            copia.abrir().execute("SELECT pg_sleep(0.05)")
        except db.Error as erro:
            falhas.append(str(erro))
        finally:
            copia.soltar()
            with trava:
                livres.append(copia)

    def pagina():
        for _ in range(3):
            chamada()
    for _ in range(2):
        abertas = [threading.Thread(target=pagina) for _ in range(20)]
        for t in abertas:
            t.start()
        for t in abertas:
            t.join()
        assert falhas == []
        # as cópias paradas do primeiro pico não podem segurar o segundo
        assert sum(1 for c in livres if c._con is not None) <= cf.PODEM_FICAR


def test_com_poucas_abertas_a_conexao_fica_para_a_proxima_operacao(copias):
    copia = copias()
    primeira = copia.abrir()
    copia.soltar()
    assert copia.abrir() is primeira


def test_a_conexao_parada_demais_ou_derrubada_pelo_banco_e_trocada_antes_do_uso(copias):
    hora = [1000.0]
    copia = copias(agora=lambda: hora[0])
    primeira = copia.abrir()
    hora[0] += cf.PARADA_NO_MAXIMO_S + 1
    segunda = copia.abrir()
    assert segunda is not primeira and primeira.closed and segunda.execute("SELECT 1 AS um").fetchone()["um"] == 1
    assert cf.PARADA_NO_MAXIMO_S < cf.OCIOSA_NO_BANCO_S       # a função troca antes de o banco derrubar


def test_o_papel_leva_o_teto_e_o_tempo_da_conexao_parada(url, piloto):  # noqa: F811
    dono, papel = piloto
    with psycopg.connect(url) as app, psycopg.connect(dono) as admin:
        assert app.execute("SHOW idle_session_timeout").fetchone()[0] == "5min"
        assert admin.execute("SELECT rolconnlimit FROM pg_roles WHERE rolname = %s", (papel,)).fetchone()[0] == compras_migracao.TETO_DE_CONEXOES == 10


def test_outro_erro_de_abertura_nao_espera():
    dormiu = []

    def cai():
        raise db.OperationalError("connection refused")
    with pytest.raises(db.OperationalError, match="refused"):
        cf.ConexaoDaFuncao(cai, dormir=dormiu.append).abrir()
    assert dormiu == []
