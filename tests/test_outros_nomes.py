"""Os outros nomes do pedido na busca em outros órgãos (contato/outros_nomes.py, Decisão 219), sem rede: o modelo e a busca são falsos."""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest

from contato import entrega_do_edital_de_fora as entrega
from contato import juiz_da_base_de_leitura as juiz
from contato import outros_nomes
from tests.test_entrega_do_edital_de_fora import OBJETO, compra, escolhe, numero_de


def test_os_nomes_saem_limpos_e_no_maximo_cinco():
    texto = "Outros nomes:\n1. Motofrete de amostras\n- motofrete de amostras\n* \"Entrega expressa de exames.\"\n\nabc\n" + "\n".join(f"nome {n}" for n in range(9))
    assert outros_nomes.ler(texto) == ["Motofrete de amostras", "Entrega expressa de exames", "nome 0", "nome 1", "nome 2"]
    assert outros_nomes.ler("x" * 141) == []


def test_o_pedido_ao_modelo_vai_sem_pensamento_e_com_o_custo():
    vistos = []

    def chamada(chave, corpo, tempo):
        vistos.append((corpo, tempo))
        return {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "Motofrete\nEntrega rápida"}], "usage": {"input_tokens": 300, "output_tokens": 60}}
    r = outros_nomes.pedir("  motoboy   para exames ", "chave-falsa", 2.5, chamada)
    assert r == {"nomes": ["Motofrete", "Entrega rápida"], "custo_usd": pytest.approx((300 * 0.10 + 60 * 0.50) / 1e6)}
    corpo, tempo = vistos[0]
    assert corpo["model"] == juiz.MODELO and corpo["thinking"] == {"type": "disabled"} and "motoboy para exames" in corpo["messages"][0]["content"] and tempo == 2.5


def test_juntar_poe_a_busca_do_pedido_primeiro_e_os_nomes_completam():
    do_pedido = [compra(1, semelhanca=0.4), compra(2, uf="SP", semelhanca=0.8)]
    dos_nomes = [[compra(3, uf="SP", semelhanca=1.0), compra(2, uf="SP", semelhanca=1.0)], [compra(4, semelhanca=0.5), compra(3, uf="SP", semelhanca=0.8)]]
    juntas = outros_nomes.juntar(do_pedido, dos_nomes)
    assert [(numero_de(c), c["nota"]) for c in juntas] == [(1, 0.1333), (2, 0.6), (4, 0.1667), (3, 0.6)] and juntas[1]["semelhanca"] == 0.8


BUSCAS = {OBJETO: [compra(1, uf="SP"), compra(2, uf="SP")], "nome a": [compra(3), compra(1, uf="SP")], "nome b": [compra(4, uf="SP", semelhanca=0.9)]}


def sugerir(monkeypatch, nomear, buscar=lambda objeto, registro: BUSCAS[objeto], ligada="1", **mais):
    monkeypatch.setenv(entrega.VARIAVEL_OUTROS_NOMES, ligada)
    return entrega.sugerir(OBJETO, documento="termo_de_referencia", prova=True, buscar=buscar, julgar=mais.get("julgar", escolhe(1)), nomear=nomear)


def test_a_chave_ligada_junta_as_buscas_com_a_do_pedido_na_frente(monkeypatch):
    r = sugerir(monkeypatch, lambda objeto: {"nomes": ["nome a", "nome b"], "custo_usd": 0.0001})
    assert [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2, 3, 4]   # a 3 é de Minas, mas só um nome a achou
    assert r["custo_do_modelo_usd"] == pytest.approx(0.0005) and r["outros_nomes"]["nomes"] == ["nome a", "nome b"] and "outros_nomes" in r["tempos_ms"]
    r = sugerir(monkeypatch, lambda objeto: pytest.fail("com a chave desligada o modelo não é chamado"), ligada="0")
    assert [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2] and "outros_nomes" not in r


def test_quem_so_os_nomes_acharam_nunca_passa_na_frente_da_busca_do_pedido(monkeypatch):
    """Achado do julgamento cego de 23/12/2026: a compra certa foi da 1ª para a 25ª posição. Nem Minas nem o edital à vista mudam isso."""
    buscas = {OBJETO: [compra(1, uf="SP", forma="dispensa"), compra(2, uf="SP", forma=None)],
              "nome a": [compra(n, semelhanca=1.0) for n in range(3, 40)]}
    monkeypatch.setenv(entrega.VARIAVEL_OUTROS_NOMES, "1")
    for le_30, reserva in (("1", "0"), ("1", "1")):
        monkeypatch.setenv(entrega.VARIAVEL_LE_30, le_30)
        monkeypatch.setenv(entrega.VARIAVEL_RESERVA, reserva)
        r = entrega.sugerir(OBJETO, buscar=lambda objeto, registro: buscas[objeto], julgar=escolhe(None), prova=True,
                            nomear=lambda objeto: {"nomes": ["nome a"], "custo_usd": 0.0})
        lidas = [numero_de(c) for c in r["prova"]["primeiras"]]
        assert lidas[:2] == [2, 1] and len(lidas) == 30       # entre as duas do pedido, vale a ordem do edital (Decisão 203)
        assert [numero_de(c) for c in r["recusadas_pelo_juiz"]][:2] == [2, 1]


def test_a_falha_ou_a_demora_dos_nomes_nao_derruba_a_busca(monkeypatch):
    def quebra(objeto):
        raise juiz.ErroDoJuiz("HTTP 529")
    r = sugerir(monkeypatch, quebra)
    assert r["situacao"] == "encontradas" and [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2] and r["outros_nomes"]["motivo"] == "HTTP 529"
    solta = threading.Event()
    monkeypatch.setattr(entrega, "TEMPO_DOS_NOMES_S", 0.05)
    try:
        r = sugerir(monkeypatch, lambda objeto: solta.wait(5) and {})
        assert r["outros_nomes"]["motivo"] == "passou do tempo" and not solta.is_set()
    finally:
        solta.set()

    def um_nome_falha(objeto, registro):
        if objeto == "nome a":
            raise entrega.BuscaFalhou("x")
        return BUSCAS[objeto]
    r = sugerir(monkeypatch, lambda objeto: {"nomes": ["nome a", "nome b"], "custo_usd": 0.0}, buscar=um_nome_falha)
    assert [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2, 4]


def test_a_busca_de_um_nome_que_trava_fica_de_fora(monkeypatch):
    solta = threading.Event()
    monkeypatch.setattr(entrega, "TEMPO_DAS_BUSCAS_DOS_NOMES_S", 0.2)

    def buscar(objeto, registro):
        if objeto == "nome a":
            solta.wait(5)
        return BUSCAS[objeto]
    try:
        r = sugerir(monkeypatch, lambda objeto: {"nomes": ["nome a", "nome b"], "custo_usd": 0.0}, buscar=buscar)
        assert [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2, 4] and not solta.is_set()
    finally:
        solta.set()


def test_os_nomes_saem_junto_com_a_primeira_busca(monkeypatch):
    juntos = threading.Barrier(2, timeout=5)      # só passa quando os dois estão rodando ao mesmo tempo

    def buscar(objeto, registro):
        if objeto == OBJETO:
            juntos.wait()
        return BUSCAS[objeto]
    r = sugerir(monkeypatch, lambda objeto: juntos.wait() is not None and {"nomes": ["nome b"], "custo_usd": 0.0}, buscar=buscar)
    assert [numero_de(c) for c in r["prova"]["primeiras"]] == [1, 2, 4]


def test_22_mais_8_com_as_duas_chaves(monkeypatch):
    lista = [compra(n, semelhanca=0.4) for n in range(1, 31)] + [compra(n, uf="SP", semelhanca=0.9) for n in range(31, 41)]
    for nome in (entrega.VARIAVEL_LE_30, entrega.VARIAVEL_RESERVA):
        monkeypatch.setenv(nome, "1")
    assert [numero_de(c) for c in entrega.as_que_o_modelo_le(lista)] == [*range(1, 23), *range(31, 39)]


def test_a_chave_nasce_desligada_no_terraform():
    tf = (Path(entrega.__file__).resolve().parents[1] / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "busca_de_fora_outros_nomes" \{[^}]*default\s*=\s*false', tf)
    assert re.search(entrega.VARIAVEL_OUTROS_NOMES + r'\s*=\s*var\.busca_de_fora_outros_nomes \? "1" : "0"', tf)
