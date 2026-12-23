"""O índice próprio da busca de compra parecida (contato/indice_da_busca.py, migração 0033) e a rodada dele.

A prova principal é a comparação: numa base sorteada, a lista que sai do índice é igual à do caminho antigo, com a mesma ordem, nota e contagem
de contratos, depois da montagem e depois das novidades (publicação nova, mudada, cancelada e apagada). O resto confere a queda no meio da
montagem, o freio de disco, o direito do usuário restrito e a volta da migração."""
from __future__ import annotations

import random
import uuid

import pytest
from psycopg import sql

from carga_mapa import permissoes
from contato import compra_parecida_na_captacao as parecida
from contato import db, indice_da_busca
from contato.jobs import indice_da_busca as rodada

AGORA = "2026-12-20T10:00:00-03:00"
PALAVRAS = ("limpeza piscina manutencao chafariz praca aquisicao papel sulfite computadores escolas onibus transporte escolar medicamentos "
            "vigilancia patrimonial predial conservacao eventual futura registro precos servicos municipio educacao saude").split()
PEDIDOS = ("limpeza de piscina", "manutenção de chafariz da praça", "aquisição de computadores para escolas", "transporte escolar por ônibus",
           "registro de preços para eventual aquisição de medicamentos", "serviços de vigilância patrimonial", "papel", "foguete lunar")


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


def _poe(con, chave, objeto, *, fonte="pncp", etapa="compra", esfera="M", uf="MG", cancelada=0, data="2026-06-01", compra=None):
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, cancelada, "
        "publicada_em, assinada_em, chave_compra, situacao, lido_em, atualizado_em) VALUES (%s, %s, %s, '18715508000131', 'Prefeitura X', %s, %s, 'Contagem', "
        "%s, 10.0, %s, %s, %s, %s, 'Divulgada', %s, %s)",
        (fonte, chave, etapa, esfera, uf, objeto, cancelada, data if "T" in data else None, None if "T" in data else data, compra, AGORA, AGORA))


def _sorteia(con, sorte, quantas, prefixo):
    for n in range(quantas):
        contrato = sorte.random() < 0.6
        hora = "" if sorte.random() < 0.3 else f"T{sorte.randrange(24):02}:00:00-03:00"
        _poe(con, f"{prefixo}-{n:05}", " ".join(sorte.choices(PALAVRAS, k=sorte.randint(1, 7))), etapa="contrato" if contrato else "compra",
             fonte="tce_mg" if sorte.random() < 0.15 else "pncp", esfera=sorte.choice("MMMFE"), uf=sorte.choice(("MG", "MG", "SP", "BA")),
             cancelada=int(sorte.random() < 0.05), data=f"{sorte.choice((2023, 2024, 2025, 2026))}-{sorte.randint(1, 12):02}-{sorte.randint(1, 28):02}{hora}",
             compra=f"compra-{sorte.randrange(60)}" if contrato and sorte.random() < 0.8 else None)


def _lista(resposta):
    return [(c["grupo"], c["fonte"], c["chave_origem"], c["semelhanca"], c["contratos_da_compra"], c["data"]) for c in resposta["compras"]]


def _iguais(con, monkeypatch, **opcoes):
    """As duas buscas, pedido por pedido. Devolve quantas compras saíram, para o teste não passar com lista vazia."""
    con.execute("ANALYZE publicacao")
    total = 0
    for objeto in PEDIDOS:
        nova = parecida.buscar(con, objeto=objeto, **opcoes)
        with monkeypatch.context() as sem:
            sem.setattr(indice_da_busca, "buscar", lambda *a, **k: None)
            antiga = parecida.buscar(con, objeto=objeto, **opcoes)
        assert nova["indice_proprio"] is True and antiga["indice_proprio"] is False
        assert _lista(nova) == _lista(antiga), objeto
        assert nova["candidatas_lidas"] == antiga["candidatas_lidas"] and nova["candidatas_cortadas"] == antiga["candidatas_cortadas"]
        assert nova["palavras_do_pedido"] == antiga["palavras_do_pedido"]
        total += len(nova["compras"])
    return total


def _monta(con, **opcoes):
    return indice_da_busca.montar(con, mb_por_segundo=1e6, avisa=lambda _: None, **opcoes)


def _novidades(con):
    return indice_da_busca.novidades(con, mb_por_segundo=1e6, avisa=lambda _: None)


@pytest.mark.parametrize("semente", [1, 2, 3])
def test_a_lista_do_indice_e_igual_a_do_caminho_antigo_depois_da_montagem_e_das_novidades(con, monkeypatch, semente):
    sorte = random.Random(semente)
    _sorteia(con, sorte, 700, "a")
    assert parecida.buscar(con, objeto="limpeza de piscina")["indice_proprio"] is False   # sem base montada vale o caminho antigo
    feito = _monta(con, por_bloco=90)
    assert feito["blocos"] > 3 and con.execute("SELECT count(*) FROM indice_da_busca_fila").fetchone()[0] == 0
    assert _iguais(con, monkeypatch) > 20
    assert _iguais(con, monkeypatch, limite=1) > 5
    for volta in range(3):
        _sorteia(con, sorte, 60, f"n{volta}")
        chaves = [x["chave_origem"] for x in con.execute("SELECT chave_origem FROM publicacao ORDER BY chave_origem").fetchall()]
        for chave in sorte.sample(chaves, 40):
            con.execute(sorte.choice((
                "UPDATE publicacao SET cancelada = 1 - cancelada WHERE chave_origem = %s", "DELETE FROM publicacao WHERE chave_origem = %s",
                "UPDATE publicacao SET objeto = 'limpeza de piscina escolar' WHERE chave_origem = %s",
                "UPDATE publicacao SET publicada_em = '2026-12-01T09:00:00-03:00' WHERE chave_origem = %s",
                "UPDATE publicacao SET uf = 'SP', esfera = 'F' WHERE chave_origem = %s")), (chave,))
        assert _novidades(con)["mudaram"] >= 60
        assert _iguais(con, monkeypatch) > 20
    # montar de novo por cima das novidades troca o lado e dá a mesma lista
    assert _monta(con, por_bloco=200)["lado"] == 2
    assert _iguais(con, monkeypatch, limite=20) > 20


def test_o_teto_de_candidatas_corta_igual_nos_dois_caminhos(con, monkeypatch):
    monkeypatch.setattr(parecida, "MAXIMO_DE_CANDIDATAS", 40)
    sorte = random.Random(9)
    _sorteia(con, sorte, 500, "a")
    _monta(con, por_bloco=70)
    _sorteia(con, sorte, 80, "b")
    _novidades(con)
    assert _iguais(con, monkeypatch) > 10


def test_a_publicacao_nova_entra_na_rodada_e_a_cancelada_some_na_hora(con):
    _poe(con, "velha", "limpeza de piscina")
    _poe(con, "outra", "limpeza de piscina do clube")
    _monta(con)
    _poe(con, "nova", "limpeza de piscina", data="2026-07-01")
    con.execute("UPDATE publicacao SET cancelada = 1 WHERE chave_origem = 'outra'")
    chaves = lambda: [c["chave_origem"] for c in parecida.buscar(con, objeto="limpeza de piscina")["compras"]]  # noqa: E731
    assert chaves() == ["velha"]
    assert _novidades(con)["mudaram"] == 2
    assert chaves() == ["nova", "velha"]
    # a gravação que não muda nada do que a busca usa não entra na fila, e a rodada sem mudança não regrava nada
    con.execute("UPDATE publicacao SET valor_final = 5, situacao = 'Homologada'")
    assert _novidades(con)["mudaram"] == 0


def test_a_raridade_soma_so_a_publicacao_que_a_base_nao_tinha(con):
    for n in range(3):
        _poe(con, f"a{n}", "limpeza de piscina")
    _monta(con)
    for volta in range(2):   # a mesma publicação muda duas vezes, e uma nova chega em cada rodada
        con.execute("UPDATE publicacao SET publicada_em = %s WHERE chave_origem = 'a0'", (f"2026-08-0{volta + 1}T10:00:00-03:00",))
        _poe(con, f"b{volta}", "limpeza de chafariz")
        _novidades(con)
        lado = con.execute("SELECT novidade FROM indice_da_busca_controle").fetchone()["novidade"]
        somam = {x["palavra"]: x["df"] for x in con.execute(f"SELECT palavra, df FROM indice_da_busca_raridade_{lado}").fetchall()}
        assert "piscin" not in somam and somam["limpez"] == volta + 1, somam


def test_a_montagem_que_cai_no_meio_deixa_o_indice_anterior_no_lugar(con, monkeypatch):
    _poe(con, "a", "limpeza de piscina")
    _monta(con)
    _poe(con, "b", "limpeza de piscina")

    def cai(*_, **__):
        raise RuntimeError("caiu")

    with monkeypatch.context() as quebrado:
        quebrado.setattr(indice_da_busca, "_grava_compras", cai)
        for roda in (_monta, _novidades):
            with pytest.raises(RuntimeError):
                roda(con)
    r = parecida.buscar(con, objeto="limpeza de piscina")
    assert r["indice_proprio"] is True and [c["chave_origem"] for c in r["compras"]] == ["a"]
    _novidades(con)   # a fila ficou inteira, e a trava foi solta
    assert len(parecida.buscar(con, objeto="limpeza de piscina")["compras"]) == 2


def test_o_ano_antes_de_2024_e_a_tabela_esvaziada_voltam_ao_caminho_antigo(con):
    _poe(con, "a", "limpeza de piscina", data="2023-05-01")
    _monta(con)
    antiga = parecida.buscar(con, objeto="limpeza de piscina", primeiro_ano=2023)
    assert antiga["indice_proprio"] is False and len(antiga["compras"]) == 1
    con.execute("TRUNCATE publicacao CASCADE")
    assert parecida.buscar(con, objeto="limpeza de piscina")["indice_proprio"] is False


def test_o_freio_segura_a_media_para_no_disco_lento_e_no_prazo():
    dormidas: list[float] = []
    agora = [0.0]
    freio = indice_da_busca.Freio(4.0, dorme=dormidas.append, relogio=lambda: agora[0], avisa=lambda _: None, ate=100.0)
    freio.passa(4_000_000, 0.25)
    assert dormidas == [0.75]
    freio.passa(4_000_000, 5.0)                       # cinco vezes o previsto: disco sem saldo
    assert dormidas[-1] == indice_da_busca.PAUSA_NA_LENTIDAO_S and freio.pausas_longas == 1
    freio.passa(4_000_000, 5.0, no_banco=0.1)         # o tempo foi do programa, e não do disco
    assert len(dormidas) == 2
    agora[0] = 101.0
    with pytest.raises(TimeoutError):
        freio.passa(1)


def test_a_rodada_monta_quando_falta_a_base_ou_quando_as_novidades_passam_do_teto(con, monkeypatch):
    for n in range(4):
        _poe(con, f"a{n}", "limpeza de piscina")
    assert rodada.rodar(con, mb_por_segundo=1e6)["rodada"] == "montagem"
    _poe(con, "b", "limpeza de piscina")
    assert rodada.rodar(con, mb_por_segundo=1e6)["rodada"] == "novidades"
    monkeypatch.setattr(indice_da_busca, "MAXIMO_NA_FILA", 0)
    _poe(con, "c", "limpeza de piscina")
    feito = rodada.rodar(con, mb_por_segundo=1e6)
    assert feito["rodada"] == "montagem" and feito["publicacoes"] == 6 and feito["lado"] == 2


def test_duas_rodadas_ao_mesmo_tempo_nao_andam_juntas(con, banco_url):
    with db.conectar("venda", banco_url) as outra, indice_da_busca._uma_por_vez(outra), pytest.raises(indice_da_busca.JaRodando):
        _monta(con)


def test_o_usuario_restrito_monta_junta_as_novidades_e_busca(con):
    papel = f"teste_indice_{uuid.uuid4().hex[:8]}"
    esquema = con.execute("SELECT current_schema() AS s").fetchone()["s"]
    nome = sql.Identifier(papel)
    con.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(nome))
    try:
        permissoes.aplicar(con, papel, esquema, esquema + "_d")
        con.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), nome))
        con.execute(sql.SQL("SET ROLE {}").format(nome))
        _poe(con, "a", "limpeza de piscina")
        _monta(con)
        _poe(con, "b", "limpeza de piscina")
        assert _novidades(con)["mudaram"] == 1
        assert len(parecida.buscar(con, objeto="limpeza de piscina")["compras"]) == 2
    finally:
        con.execute("RESET ROLE")
        con.execute(sql.SQL("DROP OWNED BY {}").format(nome))
        con.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(esquema + "_d")))
        con.execute(sql.SQL("DROP ROLE {}").format(nome))


def test_a_volta_tira_tudo_e_a_publicacao_continua_gravando(con):
    _poe(con, "a", "limpeza de piscina")
    _monta(con)
    con.execute((db.PASTA_MIGRACOES / "volta" / "0033_indice_proprio_da_busca.sql").read_text(encoding="utf-8"))
    assert [t for t in db.tabelas(con) if t.startswith("indice_da_busca")] == []
    _poe(con, "b", "limpeza de piscina")
    assert con.execute("SELECT count(*) FROM publicacao").fetchone()[0] == 2
