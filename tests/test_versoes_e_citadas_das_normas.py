"""Versões por data, dia da releitura e normas citadas e não guardadas (migração 0042, Decisões 104, 105 e 106, 22/12/2026).

A gravação guarda a linha antiga de um artigo antes de trocá-la, a varredura mensal grava o dia em que leu cada norma no portal, e a
norma citada nos decretos e fora da base fica no banco com quem a cita. Banco: o Postgres de teste. Nenhum teste abre a internet.
"""
from __future__ import annotations

import datetime as dt

import pytest

from contato import atualizacao_da_noite as an
from contato import db
from contato import normas_por_artigo as npa
from contato.lambdas import compras_banco
from tests.test_atualizacao_da_noite import AMBIENTE, HOJE, Banco, CsvFalso, S3Falso, diario, semente  # noqa: F401
from tests.test_catalogo_das_normas import _base, _usuario
from tests.test_normas_atualizacao import cliente, paginas_do_portal

DIA_1, DIA_2 = dt.date(2026, 12, 22), dt.date(2027, 1, 21)
LEI_8987 = {"esfera": "federal", "tipo": "lei", "numero": 8987, "ano": 1995, "citada_em": ["decreto 1838/2012", "decreto 200/2013"]}
LGPD = {"esfera": "federal", "tipo": "lei", "numero": 13709, "ano": 2018, "citada_em": ["decreto 846/2023"]}
DECRETO_855 = {"esfera": "municipal", "tipo": "decreto", "numero": 855, "ano": 2023}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _linha(texto: str, artigo: str = "1") -> dict:
    return npa.conferir_linha({"norma": "decreto", "numero": 9001, "ano": 2025, "artigo": artigo, "texto": texto, "capitulo": None,
                               "secao": None, "situacao": None, "arquivo_origem": "teste.md"}, "teste")


def _anteriores(con) -> list[tuple]:
    return [tuple(dict(x).values()) for x in con.execute(
        "SELECT artigo, ordem, texto, situacao, vista_desde, substituida_em FROM norma_artigo_anterior ORDER BY id").fetchall()]


def test_o_texto_trocado_fica_guardado_com_as_duas_datas_e_repetir_nao_guarda_de_novo(con):
    npa.gravar(con, [_linha("Art. 1º Antigo."), _linha("Art. 2º Fica.", "2")], hoje=DIA_1)
    assert _anteriores(con) == []
    novas = [_linha("Art. 1º Novo."), _linha("Art. 2º Fica.", "2")]
    r = npa.gravar(con, novas, hoje=DIA_2)
    assert (r.novas, r.mudadas, r.iguais) == (0, 1, 1)
    assert _anteriores(con) == [("1", 1, "Art. 1º Antigo.", "vigente", "2026-12-22", "2027-01-21")]
    assert npa.gravar(con, novas, hoje=dt.date(2027, 2, 20)).iguais == 2 and len(_anteriores(con)) == 1
    achado = npa.buscar(con, norma="decreto 9001/2025", artigo="1")
    assert [x["texto"] for x in achado] == ["Art. 1º Novo."]
    assert [(x["norma"], x["texto"]) for x in npa.anteriores_de(con, achado)] == [("Decreto 9.001/2025", "Art. 1º Antigo.")]


def test_a_base_inteira_repetida_nao_guarda_texto_anterior(con):
    npa.gravar(con, _base(), hoje=DIA_1)
    assert npa.gravar(con, _base(), hoje=DIA_2).mudadas == 0 and _anteriores(con) == []


def test_a_releitura_grava_o_dia_e_as_citadas_e_repetir_nao_muda(con):
    npa.gravar(con, _base(), hoje=DIA_1)
    fora = {"esfera": "municipal", "tipo": "decreto", "numero": 9999, "ano": 2024}
    pedido = {"dia": "2026-12-22", "relidas": [DECRETO_855, fora], "citadas": [LEI_8987, LGPD]}
    r = compras_banco.executar(con, "normas.releitura", pedido)
    assert (r["conferidas"], r["fora_do_catalogo"], r["citadas_novas"]) == (1, ["Decreto 9.999/2024"], 2)
    r = compras_banco.executar(con, "normas.releitura", pedido)
    assert (r["conferidas"], r["citadas_novas"], r["citadas_mudadas"]) == (0, 0, 0)
    estado = npa.estado_do_catalogo(con)
    dias = {x["norma"]: x["conferida_em"] for x in estado["normas"]}
    assert dias["Decreto 855/2023"] == "2026-12-22" and dias["Lei 14.133/2021"] is None
    assert [x["norma"] for x in estado["citadas_nao_guardadas"]] == ["Lei 8.987/1995", "Lei 13.709/2018"]


def test_a_citada_que_entrou_na_base_no_mesmo_dia_sai_da_lista(con):
    # 23/12/2026: duas varreduras no mesmo dia, e os 4 decretos guardados entre elas continuavam na lista (45 em vez de 41)
    chave = {"esfera": "municipal", "tipo": "decreto", "numero": 9001, "ano": 2025, "citada_em": ["decreto 846/2023"]}
    citadas = [chave, {**chave, "ano": 0}, {**chave, "ano": 2024}, {**chave, "esfera": ""}, {**chave, "esfera": "federal"}, LGPD]
    npa.gravar_releitura(con, "2026-12-22", [], citadas)
    assert len(npa.citadas_nao_guardadas(con)) == 6
    npa.gravar(con, [_linha("Art. 1º Texto.")], hoje=DIA_1)
    npa.gravar_releitura(con, "2026-12-22", [], [LGPD])
    # saem a citação exata, a sem ano e a sem esfera. Ficam a de outro ano, a federal de mesmo número e a que não está na base
    assert {(x["esfera"], x["numero"], x["ano"]) for x in npa.citadas_nao_guardadas(con)} == {
        ("municipal", 9001, 2024), ("federal", 9001, 2025), ("federal", 13709, 2018)}


def test_a_citada_que_a_ultima_varredura_nao_achou_sai_da_lista(con):
    npa.gravar_releitura(con, "2026-12-22", [], [LEI_8987, LGPD])
    npa.gravar_releitura(con, "2027-01-21", [], [LGPD])
    assert [(x["norma"], x["vista_em"]) for x in npa.citadas_nao_guardadas(con)] == [("Lei 13.709/2018", "2027-01-21")]


def test_a_busca_diz_que_a_norma_e_citada_e_nao_esta_guardada(con):
    npa.gravar(con, _base(), hoje=DIA_1)
    npa.gravar_releitura(con, "2026-12-22", [], [LEI_8987, {"esfera": "", "tipo": "decreto_lei", "numero": 5452, "ano": None,
                                                          "citada_em": ["decreto 1870/2012"]}])
    uid = _usuario(con)

    def busca(norma, **mais):
        return compras_banco.executar(con, "normas.buscar", {"usuario_id": uid, "norma": norma, **mais})

    achado = busca("lei 8987/1995", artigo="1")
    assert achado["artigos"] == [] and achado["citada_nao_guardada"][0]["citada_em"] == ["decreto 1838/2012", "decreto 200/2013"]
    assert busca("decreto-lei federal 5452/1943")["citada_nao_guardada"][0]["norma"] == "Decreto-Lei 5.452"
    assert busca("lei estadual 8987/1995") == {"artigos": []}
    assert set(busca("decreto 855/2023", artigo="3")) == {"artigos"}
    assert busca("decreto 855/2023", artigo="3", incluir_antigas=True)["anteriores"] == []


@pytest.mark.parametrize("troca", [{"dia": "22/12/2026"}, {"dia": "2026-13-01"}, {"relidas": [{**DECRETO_855, "esfera": ""}]},
                                   {"citadas": [{**LGPD, "citada_em": []}]}, {"citadas": [{**LGPD, "tipo": "portaria"}]}, {"extra": 1}])
def test_a_releitura_recusa_o_pedido_torto(con, troca):
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "normas.releitura", {"dia": "2026-12-22", "relidas": [], "citadas": [], **troca})


def test_a_prova_no_ar_da_tudo_certo_e_nao_deixa_nada(con):
    npa.gravar(con, _base(), hoje=DIA_1)
    uid = _usuario(con)
    antes = npa.estado_do_catalogo(con)
    r = compras_banco.executar(con, "prova.versoes_das_normas", {"usuario_id": uid, "norma": "lei complementar 192/2015", "artigo": "18"})
    assert r["tudo_certo"] and len(r["passos"]) == 7, r
    assert _anteriores(con) == [] and npa.estado_do_catalogo(con) == antes
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "prova.versoes_das_normas", {"usuario_id": uid, "norma": "decreto 9999/2024", "artigo": "1"})
    assert not con.in_transaction


def test_a_noite_manda_as_normas_lidas_e_as_citadas(semente):  # noqa: F811
    banco = Banco()
    r = an.rodar(banco, AMBIENTE, hoje=HOJE, s3=S3Falso(), cliente_dos_decretos=cliente(paginas_do_portal()), cliente_do_diario=diario(),
                 abre_csv=CsvFalso())
    pedido = banco.releituras[0]
    assert len(banco.releituras) == 1 and pedido["dia"] == HOJE.isoformat()
    assert len(pedido["relidas"]) == r["decretos"]["relidos"] + len(r["decretos"]["baixados"]) == r["decretos"]["releitura"]["conferidas"]
    assert len(pedido["citadas"]) == r["decretos"]["citadas_fora_da_base"]
    assert {x["tipo"] for x in pedido["citadas"]} <= set(npa.TIPOS)


def test_lista_maior_que_o_limite_vai_em_mais_de_uma_chamada():
    banco = Banco()
    lidas = [{**DECRETO_855, "numero": n} for n in range(1, 6)]
    soma = an.grava_releitura(banco, HOJE, {"lidas_no_portal": lidas + lidas[:1], "citadas_fora_da_base": [LEI_8987]}, tamanho=2)
    assert [len(x["relidas"]) for x in banco.releituras] == [2, 2, 1] and (soma["relidas"], soma["citadas"]) == (5, 1)
