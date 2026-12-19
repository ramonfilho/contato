"""A carga do catálogo federal em lotes (19/12/2026, migração 0016): os mesmos itens inventados do teste da carga inteira, repartidos em
lotes, no Postgres de teste com as migrações do piloto. A medida com os 347.425 materiais reais está na descrição da PR."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from contato import catalogo_federal as cf
from contato import catalogo_federal_em_lotes as lotes
from contato import db
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_catalogo_federal import MATERIAIS, SERVICOS, _arquivo

PASTA_PILOTO = db.PASTA_MIGRACOES.parent / "migracoes_compras"
ETAG = '"6b26481a-7bdf3a6"'


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=PASTA_PILOTO)
    yield conexao
    conexao.close()


def itens_do(tmp_path: Path, texto: str = MATERIAIS, tipo: str = "material") -> list[list]:
    """Os itens do arquivo na forma que a Lambda manda: listas na ordem de CAMPOS_DO_ITEM, sem o tipo."""
    return [list(linha[1:]) for linha in cf.ler_arquivo(_arquivo(tmp_path, f"{tipo}.csv", texto), tipo)[0]]


def carga_completa(con, itens, tamanho=2, tipo="material", dia="2026-12-19", etag=ETAG):
    aberta = lotes.abrir(con, tipo, "catmat.csv", dia, etag, "2026-12-19 09:02")
    partes = [itens[i:i + tamanho] for i in range(0, len(itens), tamanho)]
    for numero, parte in enumerate(partes, start=1):
        lotes.gravar_lote(con, aberta["carga_id"], numero, parte)
    return aberta["carga_id"], len(partes)


def fechar(con, carga_id, n_lotes, itens, **extra):
    return lotes.fechar(con, carga_id, n_lotes, len(itens), hashlib.sha256(b"x").hexdigest(), **extra)


def tabela(con):
    return [tuple(x) for x in con.execute("SELECT * FROM item_do_catalogo_federal ORDER BY tipo, codigo").fetchall()]


def test_a_carga_em_lotes_deixa_a_mesma_tabela_que_a_carga_inteira(con, novo_banco_url, tmp_path):
    outra = db.conectar("compras", novo_banco_url(), pasta_migracoes=PASTA_PILOTO)
    try:
        cf.carregar(outra, _arquivo(tmp_path, "m.csv", MATERIAIS), "material", hoje="2026-12-19")
        itens = itens_do(tmp_path)
        carga_id, n = carga_completa(con, itens, tamanho=2)
        r = fechar(con, carga_id, n, itens)
        assert (r["linhas_no_arquivo"], r["novos"], r["alterados"], r["sem_mudanca"], r["fora_do_arquivo"]) == (5, 5, 0, 0, 0)
        assert tabela(con) == tabela(outra)
    finally:
        outra.close()


def test_so_o_fechar_marca_o_item_ausente_e_so_com_o_arquivo_inteiro(con, tmp_path):
    itens = itens_do(tmp_path)
    c1, n1 = carga_completa(con, itens, tamanho=3)
    fechar(con, c1, n1, itens)
    menos = [i for i in itens if i[0] != 23329]
    aberta = lotes.abrir(con, "material", "catmat.csv", "2026-12-26", '"v2"', None)
    lotes.gravar_lote(con, aberta["carga_id"], 1, menos[:2])
    marcas = lambda: con.execute("SELECT count(*) FROM item_do_catalogo_federal WHERE fora_do_arquivo_em IS NOT NULL").fetchone()[0]  # noqa: E731
    assert marcas() == 0     # lote gravado, carga ainda aberta: nada marcado
    with pytest.raises(lotes.EntradaInvalida, match="nao tem os lotes de 1 a 2"):
        lotes.fechar(con, aberta["carga_id"], 2, len(menos), "a" * 64)
    assert marcas() == 0
    lotes.gravar_lote(con, aberta["carga_id"], 2, menos[2:])
    with pytest.raises(lotes.EntradaInvalida, match="queda de mais de 10%"):   # 4 de 5 itens: nesta amostra pequena a trava da queda dispara
        lotes.fechar(con, aberta["carga_id"], 2, len(menos), "a" * 64)
    r = lotes.fechar(con, aberta["carga_id"], 2, len(menos), "a" * 64, aceita_queda=True)
    assert (r["novos"], r["alterados"], r["sem_mudanca"], r["fora_do_arquivo"]) == (0, 0, 4, 1)
    assert con.execute("SELECT fora_do_arquivo_em FROM item_do_catalogo_federal WHERE codigo = 23329").fetchone()[0] == "2026-12-26"
    assert con.execute("SELECT count(*) FROM lote_da_carga_do_catalogo_federal WHERE carga_id = %s AND codigos IS NOT NULL",
                       (aberta["carga_id"],)).fetchone()[0] == 0   # os códigos guardados saem no fechamento


def test_a_semana_seguinte_com_o_mesmo_arquivo_nao_regrava_nenhuma_linha(con, tmp_path):
    itens = itens_do(tmp_path)
    c1, n1 = carga_completa(con, itens)
    fechar(con, c1, n1, itens)
    antes = [tuple(x) for x in con.execute("SELECT codigo, xmin::text FROM item_do_catalogo_federal ORDER BY codigo").fetchall()]
    c2, n2 = carga_completa(con, itens, dia="2026-12-26", etag='"v2"')
    r = fechar(con, c2, n2, itens)
    assert (r["novos"], r["alterados"], r["sem_mudanca"], r["fora_do_arquivo"]) == (0, 0, 5, 0)
    assert [tuple(x) for x in con.execute("SELECT codigo, xmin::text FROM item_do_catalogo_federal ORDER BY codigo").fetchall()] == antes


def test_item_que_volta_no_arquivo_perde_a_marca(con, tmp_path):
    itens = itens_do(tmp_path)
    c1, n1 = carga_completa(con, itens)
    fechar(con, c1, n1, itens)
    menos = [i for i in itens if i[0] != 23329]
    c2, n2 = carga_completa(con, menos, dia="2026-12-26", etag='"v2"')
    fechar(con, c2, n2, menos, aceita_queda=True)
    c3, n3 = carga_completa(con, itens, dia="2027-01-02", etag='"v3"')
    r = fechar(con, c3, n3, itens)
    assert (r["alterados"], r["fora_do_arquivo"]) == (1, 0)
    assert con.execute("SELECT fora_do_arquivo_em FROM item_do_catalogo_federal WHERE codigo = 23329").fetchone()[0] is None


def test_repetir_um_lote_nao_grava_nem_conta_duas_vezes(con, tmp_path):
    itens = itens_do(tmp_path)
    aberta = lotes.abrir(con, "material", "catmat.csv", "2026-12-19", ETAG, None)
    primeiro = lotes.gravar_lote(con, aberta["carga_id"], 1, itens[:3])
    de_novo = lotes.gravar_lote(con, aberta["carga_id"], 1, itens[:3])
    assert (primeiro["repetido"], de_novo["repetido"], de_novo["novos"]) == (False, True, 3)
    lotes.gravar_lote(con, aberta["carga_id"], 2, itens[3:])
    r = lotes.fechar(con, aberta["carga_id"], 2, 5, "b" * 64)
    assert (r["novos"], r["linhas_no_arquivo"]) == (5, 5)
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 5


def test_fechar_recusa_soma_errada_codigo_em_dois_lotes_e_queda_grande(con, tmp_path):
    itens = itens_do(tmp_path)
    aberta = lotes.abrir(con, "material", "catmat.csv", "2026-12-19", ETAG, None)
    lotes.gravar_lote(con, aberta["carga_id"], 1, itens[:3])
    lotes.gravar_lote(con, aberta["carga_id"], 2, itens[2:])   # o item 3 veio nos dois lotes
    with pytest.raises(lotes.EntradaInvalida, match="somam 6"):
        lotes.fechar(con, aberta["carga_id"], 2, 5, "c" * 64)
    with pytest.raises(lotes.EntradaInvalida, match="mais de um lote"):
        lotes.fechar(con, aberta["carga_id"], 2, 6, "c" * 64)
    assert con.execute("SELECT estado FROM carga_do_catalogo_federal WHERE id = %s", (aberta["carga_id"],)).fetchone()[0] == "aberta"

    limpo = lotes.abrir(con, "servico", "catser.csv", "2026-12-19", '"s1"', None)
    servicos = itens_do(tmp_path, SERVICOS, "servico")
    lotes.gravar_lote(con, limpo["carga_id"], 1, servicos)
    lotes.fechar(con, limpo["carga_id"], 1, 3, "d" * 64)
    pequena = lotes.abrir(con, "servico", "catser.csv", "2026-12-26", '"s2"', None)
    lotes.gravar_lote(con, pequena["carga_id"], 1, servicos[:1])
    with pytest.raises(lotes.EntradaInvalida, match="queda de mais de 10%"):
        lotes.fechar(con, pequena["carga_id"], 1, 1, "e" * 64)
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal WHERE fora_do_arquivo_em IS NOT NULL").fetchone()[0] == 0
    r = lotes.fechar(con, pequena["carga_id"], 1, 1, "e" * 64, aceita_queda=True)
    assert r["fora_do_arquivo"] == 2


def test_abrir_repete_sem_baixar_retoma_ou_abandona(con, tmp_path):
    itens = itens_do(tmp_path)
    a = lotes.abrir(con, "material", "catmat.csv", "2026-12-19", ETAG, None)
    lotes.gravar_lote(con, a["carga_id"], 1, itens[:2])
    retomada = lotes.abrir(con, "material", "catmat.csv", "2026-12-19", ETAG, None)
    assert (retomada["carga_id"], retomada["lotes_gravados"], retomada["ja_carregada"]) == (a["carga_id"], [1], False)
    outra_versao = lotes.abrir(con, "material", "catmat.csv", "2026-12-26", '"v2"', None)
    assert outra_versao["carga_id"] != a["carga_id"] and outra_versao["lotes_gravados"] == []
    assert con.execute("SELECT estado FROM carga_do_catalogo_federal WHERE id = %s", (a["carga_id"],)).fetchone()[0] == "abandonada"
    with pytest.raises(lotes.EntradaInvalida, match="abandonada"):
        lotes.gravar_lote(con, a["carga_id"], 2, itens[2:])
    lotes.gravar_lote(con, outra_versao["carga_id"], 1, itens)
    lotes.fechar(con, outra_versao["carga_id"], 1, 5, "f" * 64)
    de_novo = lotes.abrir(con, "material", "catmat.csv", "2026-12-27", '"v2"', None)
    assert de_novo["ja_carregada"] is True and de_novo["carga_id"] == outra_versao["carga_id"]
    assert lotes.fechar(con, outra_versao["carga_id"], 1, 5, "f" * 64)["ja_fechada"] is True
    assert con.execute("SELECT count(*) FROM carga_do_catalogo_federal WHERE estado = 'aberta'").fetchone()[0] == 0


def test_carga_feita_pela_linha_de_comando_nunca_e_a_mesma_versao_da_fonte(con, tmp_path):
    cf.carregar(con, _arquivo(tmp_path, "m.csv", MATERIAIS), "material", hoje="2026-12-19")
    assert lotes.abrir(con, "material", "catmat.csv", "2026-12-26", ETAG, None)["ja_carregada"] is False


@pytest.mark.parametrize("mudanca, trecho", [
    (lambda i: i[:1] + [i[0][:-1] + ["suspenso"]], "situacao"),
    (lambda i: [i[0][:2] + ["x"] + i[0][3:]] + i[1:], "grupo_codigo tem de ser um inteiro"),
    (lambda i: [[i[0][0]] + [""] + i[0][2:]], "descricao tem de ser um texto"),
    (lambda i: [i[0][:1], i[1]], "lista de 9 campos"),
    (lambda i: [i[0], i[0]], "repetido no lote"),
    (lambda i: [], "1 a 20000"),
])
def test_lote_fora_do_formato_e_recusado_sem_gravar(con, tmp_path, mudanca, trecho):
    itens = itens_do(tmp_path)
    aberta = lotes.abrir(con, "material", "catmat.csv", "2026-12-19", ETAG, None)
    with pytest.raises(lotes.EntradaInvalida, match=trecho):
        lotes.gravar_lote(con, aberta["carga_id"], 1, mudanca(itens))
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM lote_da_carga_do_catalogo_federal").fetchone()[0] == 0


def test_as_quatro_operacoes_passam_pela_funcao_do_banco_e_so_aceitam_os_campos_delas(con, tmp_path):
    itens = itens_do(tmp_path)
    aberta = compras_banco.executar(con, "catalogo.abrir", {"tipo": "material", "arquivo": "catmat.csv", "dia": "2026-12-19", "fonte_etag": ETAG})
    g = compras_banco.executar(con, "catalogo.gravar", {"carga_id": aberta["carga_id"], "lote": 1, "itens": itens})
    assert g["novos"] == 5
    f = compras_banco.executar(con, "catalogo.fechar", {"carga_id": aberta["carga_id"], "lotes": 1, "linhas_no_arquivo": 5, "sha256": "a" * 64})
    assert f["novos"] == 5
    assert compras_banco.executar(con, "catalogo.estado", {})["material"]["itens_no_arquivo"] == 5
    for op, extra in (("catalogo.estado", {"x": 1}), ("catalogo.abrir", {"tipo": "material"}), ("catalogo.gravar", {"carga_id": 1}),
                      ("catalogo.fechar", {"carga_id": 1})):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, op, extra)
    with pytest.raises(EventoInvalido, match="so carga aberta"):
        compras_banco.executar(con, "catalogo.gravar", {"carga_id": aberta["carga_id"], "lote": 2, "itens": itens})
    assert {"catalogo.abrir", "catalogo.gravar", "catalogo.fechar", "catalogo.estado"} <= set(compras_banco.OPERACOES)
    assert "catalogo" in compras_banco.OPERACOES   # a operação das tabelas do banco continua
