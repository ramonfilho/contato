"""A compra revogada, anulada ou suspensa não serve de modelo (Decisão 167): ela sai da busca, do Trocar e do que o redator lê, venha a notícia do Portal
Nacional (contato/documentos_da_compra.py grava a situação) ou da lista contato/compras_que_pararam.toml."""
from __future__ import annotations

import pytest

from contato import base_de_leitura, compras_que_pararam
from contato import compras_para_escolher as escolher
from contato.compras_na_memoria import ComprasNaMemoria
from tests.test_base_de_leitura import MUNICIPIO
from tests.test_compras_para_escolher import TR, _compra, compras, con, processo, usuarios  # noqa: F401 - as fixtures do banco

COPO = "18715508000131-1-000031/2024"          # a Dispensa 010/2024, que o Portal Nacional mostra como "Divulgada"


def _situacao(con, chave, situacao):
    con.execute("UPDATE compra_publicada_do_orgao SET situacao = %s WHERE chave_origem = %s", (situacao, chave))


def _na_lista(monkeypatch, *chaves):
    monkeypatch.setattr(compras_que_pararam, "LISTA", {k: {} for k in chaves})


def _candidatas(con, usuarios, objeto="aquisição de café"):
    achadas = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto=objeto)["candidatas"]
    return {c["chave_compra"]: c["linhas_da_mesma_compra"] for c in achadas}


@pytest.mark.parametrize("situacao", ["Revogada", "Anulada", "Suspensa"])
def test_a_que_o_portal_diz_que_parou_nao_aparece_e_a_que_volta_aparece_de_novo(con, compras, usuarios, situacao):  # noqa: F811
    assert compras["cafe"] in _candidatas(con, usuarios)
    memoria = ComprasNaMemoria().atualizar(con, com_vetores=False)
    versao = memoria.versao
    _situacao(con, compras["cafe"], situacao)
    assert set(_candidatas(con, usuarios)) == {compras[k] for k in ("cha", "leite", "obra")}
    # a cópia da função que já tinha a compra na memória também a perde, e o preparo feito com a versão de antes não vale mais
    assert compras["cafe"] not in {c["chave_compra"] for c in memoria.atualizar(con, com_vetores=False).compras()} and memoria.versao != versao
    _situacao(con, compras["cafe"], "Divulgada no PNCP")
    assert compras["cafe"] in _candidatas(con, usuarios)


def test_a_da_lista_nao_aparece_mesmo_divulgada_no_portal(con, compras, usuarios, monkeypatch):  # noqa: F811
    _situacao(con, compras["cafe"], "Divulgada no PNCP")
    _na_lista(monkeypatch, compras["cafe"])
    assert set(_candidatas(con, usuarios)) == {compras[k] for k in ("cha", "leite", "obra")}
    trechos = base_de_leitura.buscar(con, usuarios["central"], tipo=TR, objeto="Aquisição de café torrado e moído")
    assert compras["cafe"] not in {c["chave_compra"] for c in trechos["compras_parecidas"]}


def test_a_publicacao_nova_da_compra_que_parou_continua_servindo(con, usuarios, monkeypatch):  # noqa: F811
    velha, nova = _compra(con, 1, "Aquisição de café torrado"), _compra(con, 2, "Aquisição de café torrado")
    con.execute("UPDATE compra_publicada_do_orgao SET numero_da_compra = '33', processo = '130/2026' WHERE chave_origem = ANY(%s)", ([velha, nova],))
    assert list(_candidatas(con, usuarios).values()) == [[velha, nova]]          # as duas são a mesma compra
    _na_lista(monkeypatch, velha)
    assert _candidatas(con, usuarios) == {nova: [nova]}


def test_o_redator_nao_le_a_que_parou_depois_de_escolhida_e_a_pagina_pergunta_de_novo(con, compras, usuarios, processo):  # noqa: F811
    quem = (con, usuarios["saude"], processo)
    mostradas = [compras["cafe"], compras["cha"]]
    escolher.escolher(*quem, tipo=TR, origem="contagem", chave_compra=compras["cafe"], linhas=mostradas[:1], mostradas=mostradas, texto_buscado="café")
    assert escolher.modelo(*quem, tipo=TR)["partes"] and len(escolher.mostradas(*quem, tipo=TR)["compras"]) == 2
    _situacao(con, compras["cafe"], "Revogada")
    m = escolher.modelo(*quem, tipo=TR)
    assert (m["situacao"], m["motivo"], m["partes"]) == ("perguntar", "sem_escolha", [])
    assert escolher.mostradas(*quem, tipo=TR)["compras"] == []                 # o Trocar busca de novo, em vez de reler a lista antiga


def test_a_escolhida_que_tem_publicacao_nova_segue_com_o_documento_dela(con, compras, usuarios, processo):  # noqa: F811
    quem, linhas = (con, usuarios["saude"], processo), [compras["cafe"], compras["cha"]]
    escolher.escolher(*quem, tipo=TR, origem="contagem", chave_compra=compras["cafe"], linhas=linhas, mostradas=linhas[:1], texto_buscado="café")
    assert {p["chave_compra"] for p in escolher.modelo(*quem, tipo=TR)["partes"]} == {compras["cafe"]}
    _situacao(con, compras["cafe"], "Suspensa")
    m = escolher.modelo(*quem, tipo=TR)
    assert m["situacao"] == "escolhida" and {p["chave_compra"] for p in m["partes"]} == {compras["cha"]}


def test_a_lista_tem_as_que_o_levantamento_achou_e_nao_tem_a_que_seguiu():
    assert compras_que_pararam.LISTA[COPO]["situacao"] == "Revogada" and all(k.startswith(MUNICIPIO) for k in compras_que_pararam.LISTA)
    # a Concorrência 033/2025 teve só o aviso de anulação e foi homologada, e as outras três são a publicação nova de uma compra que parou
    seguiram = {f"{MUNICIPIO}-1-{n}" for n in ("000240/2025", "000107/2024", "000057/2025", "000216/2026")}
    assert seguiram.isdisjoint(compras_que_pararam.LISTA)


BLOCO = '[[compra]]\nchave = "18715508000131-1-000031/2024"\nnome = "x"\nsituacao = "Revogada"\ndesde = "2024-08-08"\nfonte = "y"\n'


@pytest.mark.parametrize("errado", [
    BLOCO + BLOCO, BLOCO.replace("-1-000031", "-1-31"), BLOCO.replace("Revogada", "Fracassada"), BLOCO.replace("2024-08-08", "08/08/2024"),
    BLOCO.replace('fonte = "y"\n', ""), BLOCO.replace('"y"', '" "'), BLOCO.replace("/2024", "/2024' OR 1=1")])
def test_o_bloco_errado_ou_repetido_e_recusado(errado):
    assert list(compras_que_pararam.ler(BLOCO)) == [COPO]
    with pytest.raises(ValueError, match="errado ou repetido"):
        compras_que_pararam.ler(errado)
