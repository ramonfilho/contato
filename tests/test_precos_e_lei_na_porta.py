"""A pesquisa de preços e as obrigações da lei pela porta única da resposta guardada (28/12/2026, contato/respostas_guardadas.py), com o usuário do ar no banco."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from contato import db, juiz_dos_precos, leis_obrigacoes
from contato import respostas_guardadas as porta
from contato.lambdas.compras_banco import PASTA, EventoInvalido
from tests.test_leis_obrigacoes import UMA, _guarda_a_lei, _le, _pedir, _usuario, con  # noqa: F401 - con é a fixture

ITEM = {"texto": "Papel sulfite A4", "unidade": "caixa", "quantidade": 5}
COMPRA = {"descricao": "PAPEL SULFITE A4 75 G", "unidade": "CX"}
DO_PAR = {"veredito": "mesmo", "cabem": None, "porque": ""}


def test_a_chave_do_preco_leva_o_item_a_compra_e_a_faixa_da_quantidade():
    chave = juiz_dos_precos.chave_da_compra(ITEM, COMPRA)
    assert chave == juiz_dos_precos.chave_da_compra({**ITEM, "texto": "papel  sulfite a4", "unidade": "Caixa", "quantidade": 12}, {**COMPRA, "descricao": "Papel sulfite A4  75 g"})
    outras = [juiz_dos_precos.chave_da_compra({**ITEM, **muda}, COMPRA) for muda in ({"texto": "Papel sulfite A3"}, {"unidade": "resma"}, {"quantidade": 13})]
    outras += [juiz_dos_precos.chave_da_compra(ITEM, {**COMPRA, **muda}) for muda in ({"descricao": "PAPEL SULFITE A4 90 G"}, {"unidade": "PCT"})]
    outras += [juiz_dos_precos.chave_da_compra(ITEM, COMPRA, True), juiz_dos_precos.chave_do_item(ITEM)]
    assert len({chave, *outras}) == 8


def test_a_primeira_resposta_do_preco_vale_sempre_e_so_na_prefeitura_dela(con):  # noqa: F811
    chave, outra = juiz_dos_precos.chave_da_compra(ITEM, COMPRA), {**DO_PAR, "veredito": "outro", "porque": "o papel é outro"}
    assert porta.primeiras(con, "par_de_precos", {chave: DO_PAR}, prefeitura=1) == {chave: DO_PAR}
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '9 years'")
    assert porta.primeiras(con, "par_de_precos", {chave: outra}, prefeitura=1) == {chave: DO_PAR}
    assert porta.primeiras(con, "par_de_precos", {chave: outra}, prefeitura=2) == {chave: outra}
    torta = {**DO_PAR, "veredito": "talvez"}      # a fora do formato serve a quem perguntou, e não fica guardada
    assert porta.primeiras(con, "par_de_precos", {"a" * 64: torta}, prefeitura=1) == {"a" * 64: torta} and porta.ler(con, "par_de_precos", ["a" * 64], prefeitura=1) == {}
    with pytest.raises(porta.EntradaInvalida):
        porta.primeiras(con, "par_de_precos", {chave: DO_PAR})      # sem saber de quem é


def test_vinte_pares_contam_como_uma_pergunta_sem_pagar(con):  # noqa: F811
    pares = {f"{n:064x}": DO_PAR for n in range(60)}
    assert porta.primeiras(con, "par_de_precos", pares, prefeitura=1) == pares
    assert con.execute("SELECT count(*) AS n FROM chamada_de_ia").fetchone()["n"] == 0      # quem acabou de pagar não conta como sem pagar
    assert len(porta.ler(con, "par_de_precos", list(pares), prefeitura=1)) == 60
    assert [(x["passo"], x["itens"]) for x in con.execute("SELECT passo, itens FROM chamada_de_ia").fetchall()] == [("pesquisa_de_precos", 3)]


@pytest.fixture
def lei(con, operacoes_com_o_usuario_do_ar):  # noqa: F811
    """A compra de raticida, com a lei no banco e uma IA que anota as instruções que recebeu."""
    quem, ditas = _usuario(con), []
    _guarda_a_lei(con)
    _le(con, UMA)

    def ia(instrucao, texto, modelo):
        ditas.append("fatos" if instrucao == leis_obrigacoes.instrucao_dos_fatos() else "escolha")
        return json.dumps({"objeto": "raticida", "jeito": "só entrega", "uso": "escolas", "fatos": {"limpeza_ou_veneno": "sim"}}) if ditas[-1] == "fatos" else ia.escolha

    ia.escolha = json.dumps([[1, "vale", 9, "é raticida"]])

    def compra():
        ditas.clear()
        r = leis_obrigacoes.obrigacoes_da_compra(_pedir(con), ia, quem, secretaria="Saúde", objeto="Raticida")
        return ditas[:], len(r["obrigacoes"])
    return ia, compra, quem


def test_a_resposta_da_lei_vence_quando_a_pergunta_ou_o_artigo_muda(lei, monkeypatch):
    _, compra, _ = lei
    assert compra() == (["fatos", "escolha"], 1) and compra() == ([], 1)
    abre = leis_obrigacoes.candidatas
    with monkeypatch.context() as m:
        m.setattr(leis_obrigacoes, "candidatas", lambda *a, **k: [{**o, "impressao": "f" * 64} for o in abre(*a, **k)])      # o artigo ganhou outra redação
        assert compra() == (["escolha"], 1)
    perguntas = leis_obrigacoes.fatos()
    novas = {**perguntas, "limpeza_ou_veneno": {**perguntas["limpeza_ou_veneno"], "pergunta": "Mata bicho?"}}
    monkeypatch.setattr(leis_obrigacoes, "fatos", lambda: novas)
    assert compra() == (["fatos", "escolha"], 1)


def test_a_escolha_da_lei_so_o_programa_grava_e_a_pela_metade_nao_fica(con, lei):  # noqa: F811
    ia, compra, quem = lei
    certa, ia.escolha = ia.escolha, '{"resposta": "não sei"}'
    with pytest.raises(leis_obrigacoes.PedidoInvalido):
        compra()
    ia.escolha = certa
    assert compra() == (["escolha"], 1)
    with pytest.raises(EventoInvalido, match="so o programa grava"):
        _pedir(con)("respostas_guardadas.guardar", {"usuario_id": quem, "assunto": "obrigacoes_da_compra", "respostas": {"a" * 64: {"escolha": []}}})


def test_duas_pessoas_com_a_mesma_compra_pagam_a_lei_uma_vez(con, lei, banco_url, monkeypatch):  # noqa: F811
    """As perguntas da lei passam dos 2 s que uma página espera. Quem chega depois espera o tempo da pergunta, como na pesquisa de preços, e não paga de novo."""
    ia, _, quem = lei
    monkeypatch.setattr(porta, "ESPERA_S", 0.3)
    pagas, juntas, outra = [], threading.Barrier(2), db.conectar("compras", banco_url, pasta_migracoes=PASTA)

    def lenta(instrucao, texto, modelo):
        pagas.append("fatos" if instrucao == leis_obrigacoes.instrucao_dos_fatos() else "escolha")
        time.sleep(1.2)
        return ia(instrucao, texto, modelo)

    def compra(conexao):
        juntas.wait(5)
        return leis_obrigacoes.obrigacoes_da_compra(_pedir(conexao), lenta, quem, secretaria="Saúde", objeto="Raticida")["obrigacoes"]
    with ThreadPoolExecutor(2) as fila:
        uma, segunda = fila.map(compra, (con, outra))
    outra.close()
    assert uma == segunda and len(uma) == 1 and sorted(pagas) == ["escolha", "fatos"]
