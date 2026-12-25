"""A conexão de cada cópia da função do banco do piloto com o teto de conexões cheio (contato/conexao_da_funcao.py, 23/12/2026), no Postgres de teste. O
papel tem o teto que a migração dá, e cada ConexaoDaFuncao faz o papel de uma cópia da função na nuvem."""
from __future__ import annotations

import threading
import time
from urllib.parse import urlsplit

import psycopg
import pytest

from contato import conexao_da_funcao as cf
from contato import copias_do_sentido, db, toque
from contato.compras_na_memoria import ComprasNaMemoria
from contato.lambdas import compras_banco, compras_migracao
from tests.conftest import url_admin_teste
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto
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


def test_a_conexao_que_caiu_sem_a_funcao_saber_e_trocada_e_a_boa_continua(copias, url):
    """O banco reiniciou, ou outra cópia fechou esta conexão como órfã. A cópia congelada não fica sabendo, e a pessoa não pode receber o erro."""
    hora = [1000.0]
    copia = copias(agora=lambda: hora[0])
    primeira = copia.abrir()
    hora[0] += cf.CONFERE_DEPOIS_DE_S + 1
    assert copia.abrir() is primeira                            # parada, conferida e boa
    with psycopg.connect(url, autocommit=True) as outra:
        outra.execute("SELECT pg_terminate_backend(%s)", (primeira.info.backend_pid,))
    hora[0] += cf.CONFERE_DEPOIS_DE_S + 1
    segunda = copia.abrir()
    assert segunda is not primeira and segunda.execute("SELECT 1 AS um").fetchone()["um"] == 1


def test_a_conexao_atravessa_o_intervalo_entre_um_toque_e_outro():
    assert 300 < cf.PARADA_NO_MAXIMO_S < cf.OCIOSA_NO_BANCO_S       # o relógio toca de 5 em 5 minutos (compras_toque.tf)
    assert cf.PODEM_FICAR == copias_do_sentido.COPIAS <= compras_migracao.TETO_DE_CONEXOES / 2


def _abertas(url):
    """Quem conta é o dono do banco. Contada com o usuário da função, a conexão da própria conta ainda aparecia, fechando, na conta seguinte."""
    with psycopg.connect(url_admin_teste()) as con:
        return con.execute("SELECT count(*) FROM pg_stat_activity WHERE usename = %s", (urlsplit(url).username,)).fetchone()[0]


def _toque(**mais):
    r = compras_banco.handler({"op": "toque", "segura_ms": 1, **mais})
    assert r["ok"] is True and r["resultado"]["copia"] == toque.COPIA
    return r["resultado"]


def test_o_toque_deixa_a_conexao_aberta_e_as_compras_na_memoria(url, piloto, monkeypatch):  # noqa: F811
    """A primeira busca de uma pessoa nesta cópia não abre conexão e não lê as compras de novo."""
    dono, papel = piloto
    with db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA) as con:
        _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(TR, 1, [_texto(1)]))
    _ao_app(monkeypatch, dono, papel)
    monkeypatch.setattr(compras_banco, "_compras", ComprasNaMemoria())
    r = _toque(abre=True)
    assert (r["conexao"], r["compras"], r["abertas"], r["orfas"]) == (True, 1, 1, 0)
    aberta, versao = compras_banco._guardada._con, compras_banco._compras.versao
    lidas = []
    monkeypatch.setattr(ComprasNaMemoria, "_guardar", lambda self, linhas: lidas.append(linhas))
    assert compras_banco.handler({"op": "ping"})["ok"] is True and compras_banco._guardada._con is aberta and not aberta.closed
    assert compras_banco._compras.atualizar(aberta, com_vetores=True).versao == versao and lidas == []
    assert _toque()["conexao"] is True and compras_banco._guardada._con is aberta            # o toque seguinte usa a mesma, sem precisar de licença


def test_sem_licenca_a_copia_sem_conexao_nao_abre_uma(url, piloto, monkeypatch):  # noqa: F811
    _ao_app(monkeypatch, *piloto)
    assert _toque() == {"toque": "ok", "copia": toque.COPIA, "conexao": False, "ms_para_aprontar": pytest.approx(0, abs=50)} and _abertas(url) == 0


def test_com_o_teto_cheio_o_toque_desiste_na_hora_e_nao_acende_o_alarme(url, piloto, monkeypatch, capsys):  # noqa: F811
    """A vaga é das pessoas, e ninguém espera pelo toque."""
    _ao_app(monkeypatch, *piloto)
    presas, inicio = _encher(url), time.monotonic()
    try:
        r = _toque(abre=True)
    finally:
        for c in presas:
            c.close()
    assert r["conexao"] is False and "sem_banco" not in r and time.monotonic() - inicio < 1 and capsys.readouterr().err == ""


def test_o_toque_com_o_banco_fora_escreve_a_linha_do_alarme_e_a_funcao_continua(url, piloto, monkeypatch, capsys):  # noqa: F811
    _ao_app(monkeypatch, *piloto)

    def cai():
        raise db.OperationalError("nao deu para abrir o banco: connection refused")
    monkeypatch.setattr(compras_banco, "_guardada", cf.ConexaoDaFuncao(cai))
    assert "connection refused" in _toque(abre=True)["sem_banco"]
    erro = capsys.readouterr().err
    assert all(pedaco in erro for pedaco in ("[compras-banco]", "OperationalError", "nao deu para abrir"))        # o padrão do filtro (alerta.tf)


def test_o_toque_fecha_as_conexoes_das_copias_que_a_aws_descartou(url, piloto, monkeypatch, copias):  # noqa: F811
    """Depois da publicação, as 5 cópias novas acham 5 conexões das cópias antigas. Elas saem no primeiro toque, e a recém-usada fica."""
    _ao_app(monkeypatch, *piloto)
    monkeypatch.setattr(cf, "ORFA_DEPOIS_DE_S", 0.3)
    antigas = [copias() for _ in range(cf.PODEM_FICAR)]
    for c in antigas:
        c.abrir()
    time.sleep(0.5)
    em_uso = copias()
    em_uso.abrir().execute("SELECT 1")
    r = _toque(abre=True)
    assert (r["orfas"], r["abertas"]) == (cf.PODEM_FICAR, 2)
    for _ in range(50):                                   # o banco leva alguns milésimos para encerrar cada uma
        if _abertas(url) == 2:
            break
        time.sleep(0.02)
    assert _abertas(url) == 2 and em_uso.abrir().execute("SELECT 1 AS um").fetchone()["um"] == 1
    assert not compras_banco._guardada._con.closed        # a do toque fica aberta para a primeira pessoa


def test_cinco_copias_tocadas_juntas_ficam_com_cinco_conexoes(url, copias):
    """Três toques seguidos nas mesmas 5 cópias: as conexões são as mesmas do primeiro."""
    cinco = [copias() for _ in range(copias_do_sentido.COPIAS)]
    primeiras = [c.abrir() for c in cinco]
    for _ in range(2):
        assert [c.abrir() for c in cinco] == primeiras and [c.recolher() for c in cinco] == [{"abertas": 5, "orfas": 0}] * 5
    assert _abertas(url) == 5
    for c in cinco:                                       # e o pedido de uma pessoa, que conta as abertas, não fecha nenhuma
        c.soltar()
    assert _abertas(url) == 5


def test_o_papel_leva_o_teto_e_o_tempo_da_conexao_parada(url, piloto):  # noqa: F811
    dono, papel = piloto
    with psycopg.connect(url) as app, psycopg.connect(dono) as admin:
        assert app.execute("SHOW idle_session_timeout").fetchone()[0] == "7min"
        assert admin.execute("SELECT rolconnlimit FROM pg_roles WHERE rolname = %s", (papel,)).fetchone()[0] == compras_migracao.TETO_DE_CONEXOES == 10


def test_outro_erro_de_abertura_nao_espera():
    dormiu = []

    def cai():
        raise db.OperationalError("connection refused")
    with pytest.raises(db.OperationalError, match="refused"):
        cf.ConexaoDaFuncao(cai, dormir=dormiu.append).abrir()
    assert dormiu == []
