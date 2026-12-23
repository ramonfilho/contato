"""O catálogo das normas guardadas (migração 0041, Decisão 104, segundo dos três pacotes, 22/12/2026).

Uma linha por norma, com a situação da norma inteira, refeita pela gravação na mesma transação. A operação normas.estado conta as
normas por esfera e situação, e normas.buscar traz a situação da norma junto de cada artigo. Banco: o Postgres de teste.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import normas_por_artigo as npa
from contato.lambdas import compras_banco

BASE = Path(__file__).resolve().parents[1] / "contato" / "dados" / "base_dos_decretos" / "decretos_contagem" / "normas_por_artigo.jsonl"
MIGRACAO = compras_banco.PASTA / "0041_catalogo_das_normas.sql"
COLUNAS = "esfera, tipo, numero, ano, artigos, versoes, situacao, revogada_por, mudou_em"


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _base() -> list[dict]:
    return [npa.conferir_linha(json.loads(x), "base") for x in BASE.read_text(encoding="utf-8").splitlines() if x.strip()]


def _catalogo(con) -> list[tuple]:
    return [tuple(dict(x).values()) for x in con.execute(f"SELECT {COLUNAS} FROM norma ORDER BY esfera, tipo, numero, ano").fetchall()]


def _usuario(con) -> int:
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara="chave-de-teste-12345")
    return con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]


def test_a_base_inteira_vira_70_normas_e_a_segunda_gravacao_nao_muda_o_catalogo(con):
    primeira = npa.gravar(con, _base(), hoje=dt.date(2026, 12, 22))
    assert primeira.normas_do_catalogo == 70
    estado = npa.estado_do_catalogo(con)
    assert estado["por_esfera_e_situacao"] == [
        {"esfera": "federal", "situacao": "revogada", "normas": 2, "artigos": 141},
        {"esfera": "federal", "situacao": "revogada_em_parte", "normas": 2, "artigos": 215},
        {"esfera": "federal", "situacao": "vigente", "normas": 3, "artigos": 302},
        {"esfera": "municipal", "situacao": "revogada", "normas": 8, "artigos": 117},
        {"esfera": "municipal", "situacao": "revogada_em_parte", "normas": 2, "artigos": 72},
        {"esfera": "municipal", "situacao": "vigente", "normas": 53, "artigos": 779},
    ]
    revogadas = {x["norma"]: x["revogada_por"] for x in estado["normas"] if x["situacao"] == "revogada"}
    assert revogadas["Decreto 11.172/2003"] == "Decreto 527/2022, art. 23"
    assert revogadas["Decreto 1.160/2019"] == "Decreto 1.379/2024, art. 3º"
    assert revogadas["Lei Complementar Municipal 247/2017"] == "Lei Complementar 380/2025, art. 76"
    em_parte = [x["norma"] for x in estado["normas"] if x["situacao"] == "revogada_em_parte"]
    assert em_parte == ["Lei 12.462/2011", "Lei Complementar Federal 123/2006", "Decreto 969/2023", "Lei Complementar Municipal 192/2015"]
    lei = next(x for x in estado["normas"] if x["norma"] == "Lei 14.133/2021")
    assert (lei["artigos"], lei["versoes"], lei["mudou_em"]) == (196, 199, "2026-12-22")
    segunda = npa.gravar(con, _base(), hoje=dt.date(2026, 12, 23))
    assert (segunda.novas, segunda.mudadas, segunda.normas_do_catalogo) == (0, 0, 0)


def test_o_preenchimento_da_migracao_da_o_mesmo_catalogo_que_a_gravacao(con):
    npa.gravar(con, _base(), hoje=dt.date(2026, 12, 22))
    pela_gravacao = _catalogo(con)
    insercao = next(x for x in db.declaracoes(MIGRACAO.read_text(encoding="utf-8")) if "INSERT INTO norma" in x)
    with db.escrever(con):
        con.execute("DELETE FROM norma")
        con.execute(insercao)
    assert _catalogo(con) == pela_gravacao and len(pela_gravacao) == 70


def test_texto_mudado_muda_o_dia_so_da_norma_que_mudou(con):
    base = _base()
    npa.gravar(con, base, hoje=dt.date(2026, 12, 22))
    alvo = next(i for i, x in enumerate(base) if (x["norma"], x["numero"]) == ("decreto", 1817))
    base[alvo] = {**base[alvo], "texto": base[alvo]["texto"] + " Corrigido."}
    r = npa.gravar(con, base, hoje=dt.date(2026, 12, 23))
    assert (r.mudadas, r.normas_do_catalogo) == (1, 1)
    dias = {x["norma"]: x["mudou_em"] for x in npa.estado_do_catalogo(con)["normas"]}
    assert dias["Decreto 1.817/2026"] == "2026-12-23" and dias["Decreto 855/2023"] == "2026-12-22"


def test_norma_com_artigo_revogado_e_artigo_vigente_fica_revogada_em_parte(con):
    with db.escrever(con):
        for artigo, situacao, por in (("1", "vigente", None), ("2", "revogada", "Decreto 1/2026, art. 9"), ("3", "vetada", None)):
            con.execute("INSERT INTO norma_artigo (esfera, tipo, numero, ano, artigo, ordem, texto, situacao, por_norma, como_soube, "
                        "arquivo_origem, carregado_em) VALUES ('estadual', 'decreto', 9001, 2025, %s, 1, 'Art.', %s, %s, 'teste', "
                        "'teste.md', '2026-12-20')", (artigo, situacao, por))
        assert npa.refazer_catalogo(con, {("estadual", "decreto", 9001, 2025)}) == 1
    assert _catalogo(con) == [("estadual", "decreto", 9001, 2025, 3, 3, "revogada_em_parte", None, "2026-12-20")]
    with db.escrever(con):
        con.execute("UPDATE norma_artigo SET situacao = 'revogada', por_norma = 'Decreto 1/2026, art. 9', carregado_em = '2026-12-21' "
                    "WHERE artigo = '1'")
        assert npa.refazer_catalogo(con, {("estadual", "decreto", 9001, 2025)}) == 1
        assert npa.refazer_catalogo(con, {("estadual", "decreto", 9001, 2025)}) == 0
    assert _catalogo(con) == [("estadual", "decreto", 9001, 2025, 3, 3, "revogada", "Decreto 1/2026, art. 9", "2026-12-21")]
    assert npa.estado_do_catalogo(con)["normas"][0]["norma"] == "Decreto Estadual 9.001/2025"


def test_normas_estado_e_a_situacao_da_norma_na_busca_pela_funcao_do_banco(con):
    assert "normas.estado" in compras_banco.OPERACOES
    base = _base()
    respostas = [compras_banco.executar(con, "normas.gravar", {"linhas": base[a:a + 200]}) for a in range(0, 200 * 4, 200)]
    assert all("normas_do_catalogo" in r for r in respostas)
    npa.gravar(con, base)
    uid = _usuario(con)
    estado = compras_banco.executar(con, "normas.estado", {"usuario_id": uid})
    assert sum(x["normas"] for x in estado["por_esfera_e_situacao"]) == 70
    revogado = compras_banco.executar(con, "normas.buscar", {"usuario_id": uid, "norma": "decreto 11172/2003", "artigo": "1",
                                                              "incluir_antigas": True})["artigos"]
    assert [(x["situacao"], x["situacao_da_norma"]) for x in revogado] == [("revogada", "revogada")]
    vigente = compras_banco.executar(con, "normas.buscar", {"usuario_id": uid, "norma": "decreto 855/2023", "artigo": "3"})["artigos"]
    assert [x["situacao_da_norma"] for x in vigente] == ["vigente"]
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "normas.estado", {"usuario_id": uid, "extra": 1})
    with pytest.raises(acesso.AcessoNegado):
        compras_banco.executar(con, "normas.estado", {"usuario_id": 99999})
