"""A busca de compras parecidas não passa do prazo: do clique até a lista são no máximo 7 segundos, e o que ficou preso dá lugar à lista das mais perto, sem aviso (31/12/2026)."""
from __future__ import annotations

import threading
import time

import pytest

from contato import juiz_da_base_de_leitura as juiz, tela_compras_parecidas as parecidas
from tests.test_compras_para_escolher import TR

PRAZO, RESERVA = 0.9, 0.5


@pytest.fixture(autouse=True)
def prazo_curto(monkeypatch):
    for nome, segundos in {"PRAZO_DA_BUSCA_S": PRAZO, "RESERVA_DAS_MAIS_PERTO_S": RESERVA, "TEMPO_DO_BANCO_S": 0.3, "TEMPO_DA_PERGUNTA_S": 0.05, "PRAZO_MINIMO_DO_MODELO_S": 0.1,
                           "PRAZO_DA_LISTA_S": 0.5, "PRAZO_DAS_DUAS_S": 0.6, "ESPERA_DA_PRIMEIRA_S": 0.3}.items():
        monkeypatch.setattr(parecidas, nome, segundos)


class Busca:
    """A busca com uma parte presa (`presa`: modelo, vetor, nomes ou documentos) por `quanto` segundos, ou que cai, com quanto "erro"."""

    def __init__(self, presa="", quanto=0.0, a_reserva_aponta="p2", objeto="poste"):
        self.presa, self.quanto, self.aponta, self.solta, self.ops, self.objeto = presa, quanto, a_reserva_aponta, threading.Event(), [], objeto

    def passa(self, parte, erro):
        if parte == self.presa:
            if self.quanto == "erro":
                raise erro
            self.solta.wait(self.quanto)

    def banco(self, op, arg, **_):
        self.ops.append((op.split(".")[-1], arg))
        compra = lambda k, por: {"chave_compra": k, "objeto": k, "linhas_da_mesma_compra": [k], "mesma_secretaria": False, "documentos": {}, **({"bate_por": por, "digitada": True} if por else {})}  # noqa: E731
        if op == "respostas_guardadas.ler":
            return {"respostas": {}}
        if op.endswith(".preparar"):
            return None
        if arg.get("so_as_mais_perto"):
            return {"candidatas": [compra(f"p{n}", None) for n in range(1, 6)]}
        self.passa("documentos", RuntimeError("o banco caiu"))
        return {"candidatas": [compra("nova", "palavra"), compra("p1", "palavra")]}

    def julgar(self, objeto, lista):
        self.passa("modelo", juiz.ErroDoJuiz("fora do ar"))
        dita = "nova" if lista[0]["chave_compra"] == "nova" else self.aponta
        return {"escolha": dita, "parecida": None, "votos": [f"igual {dita}"] * 3, "custo_usd": 0.001}

    def iguais(self, objeto, lista):
        self.passa("modelo", juiz.ErroDoJuiz("fora do ar"))
        return {"iguais": [["nova"]] * 3, "parecidas": [[]] * 3, "inteira": True, "custo_usd": 0.001}

    def nomes(self, espera=False):
        self.passa("nomes", None)
        return {"nomes": ["outro"], "comum": None}

    def vetor(self, objeto):
        self.passa("vetor", RuntimeError("o vetor caiu"))
        return "vetor", {}

    def listar(self, **mais):
        inicio = time.perf_counter()
        try:
            r = parecidas.listar(self.banco, 1, tipo=TR, objeto=self.objeto, vetor=self.vetor, julgar=self.julgar, iguais=self.iguais, nomes=self.nomes, **mais)
        finally:
            levou = time.perf_counter() - inicio
            self.solta.set()
        return [c["chave_compra"] for c in r["compras"]], r, levou


@pytest.mark.parametrize(("presa", "quanto"), [(p, q) for p in ("modelo", "documentos", "vetor", "nomes") for q in (7.0, 30.0, "erro") if (p, q) != ("nomes", "erro")])
def test_a_parte_presa_ou_que_cai_nao_segura_a_lista_nem_vira_aviso(presa, quanto):
    """Os nomes só ficam presos: adiantar_os_nomes não levanta erro, e sem eles a busca é a do pedido."""
    chaves, r, levou = Busca(presa, quanto).listar()
    assert levou < PRAZO + 0.4 and len(chaves) == 3 and not r["falta_completar"] and r["medida"]["as_mais_perto"]
    # com o modelo de pé, a que ele aponta vem na frente e selecionada. Com ele fora, saem as 3 mais perto
    assert (chaves, r["sugerida"], r["modelo_disse"]) == ((["p1", "p2", "p3"], None, "falhou") if presa == "modelo" else (["p2", "p1", "p3"], "p2", "escolheu"))


def test_a_busca_que_termina_no_prazo_e_a_nova_e_a_outra_nem_comeca():
    busca = Busca()
    chaves, r, levou = busca.listar()
    assert chaves[0] == "nova" and r["sugerida"] == "nova" and levou < PRAZO - RESERVA and not any(arg.get("so_as_mais_perto") for _, arg in busca.ops)


def test_a_nova_que_chega_depois_da_reserva_comecar_ainda_vale():
    chaves, r, levou = Busca("modelo", PRAZO - RESERVA + 0.15).listar()
    assert chaves[0] == "nova" and levou < PRAZO + 0.2


def test_o_prazo_conta_desde_o_clique():
    chaves, _, levou = Busca("modelo", 30.0).listar(ja_passou_s=PRAZO - 0.2)
    assert len(chaves) == 3 and levou < 0.5


@pytest.mark.parametrize(("presa", "quanto"), [("modelo", 30.0), ("modelo", "erro"), ("documentos", 30.0), ("documentos", "erro"), ("vetor", "erro")])
def test_a_primeira_parte_que_nao_terminou_pede_o_resto_em_vez_de_dizer_que_nao_ha(presa, quanto):
    chaves, r, levou = Busca(presa, quanto).listar(em_partes=True)
    assert chaves == [] and r["falta_completar"] and levou < 0.8


def test_o_banco_preso_nos_documentos_dos_outros_nomes_nao_segura_a_primeira_parte():
    busca = Busca()
    feito, de_verdade = [], busca.banco

    def banco(op, arg, **mais):
        if arg.get("nomes"):
            feito.append(op)
            busca.solta.wait(30)
        return de_verdade(op, arg, **mais)
    busca.banco, busca.julgar, busca.nomes.__func__.prontos = banco, lambda o, c: {"escolha": None, "parecida": None, "votos": [], "custo_usd": 0.0}, lambda: False
    busca.iguais = lambda o, c: {"iguais": [[]] * 3, "parecidas": [[]] * 3, "inteira": True, "custo_usd": 0.0}
    try:
        chaves, r, levou = busca.listar(em_partes=True)
    finally:
        del Busca.nomes.prontos
    assert feito and chaves == [] and r["falta_completar"] and levou < 1.0


def test_a_pergunta_da_reserva_nao_passa_do_teto_de_gasto():
    busca = Busca("documentos", "erro")
    chaves, r, _ = busca.listar(ja_gastou_usd=0.005, ja_perdeu_usd=0.0045)
    assert chaves == ["p1", "p2", "p3"] and r["modelo_disse"] == "falhou"


def test_a_busca_que_volta_do_banco_depois_do_prazo_nao_pergunta_ao_modelo():
    busca, perguntas = Busca("documentos", PRAZO + 0.3), []
    de_verdade = busca.iguais
    busca.iguais = lambda objeto, lista: perguntas.append(lista) or de_verdade(objeto, lista)
    busca.solta.set = lambda: None
    chaves, _, _ = busca.listar()
    time.sleep(0.6)
    assert chaves == ["p2", "p1", "p3"] and perguntas == []


def test_o_texto_que_a_busca_nao_entende_e_dito_ja_na_primeira_parte():
    busca = Busca("documentos", "erro")
    busca.passa = lambda parte, erro: (_ for _ in ()).throw(RuntimeError("nenhuma palavra que a busca entenda"))
    with pytest.raises(RuntimeError):
        busca.listar(em_partes=True)


@pytest.mark.parametrize(("passou", "vale"), [("3.4", 3.4), ("0", 0.0), ("", 1.5), ("-3", 1.5), ("nan", 1.5), ("9e9", 1.5), ("25.0", 0.0)])
def test_o_tempo_que_o_navegador_manda(monkeypatch, passou, vale):
    monkeypatch.setattr(parecidas, "PRAZO_DA_BUSCA_S", 6.2)
    assert parecidas.quanto_passou({"passou": passou}, 1.5) == vale


def test_a_busca_do_alto_leva_ao_segundo_pedido_o_tempo_e_o_que_ja_gastou():
    from contato import parecidas_na_busca
    feitos = []

    class Fonte:
        def tres_compras(self, *_, **mais):
            feitos.append(mais)
            return {"compras": [], "relacoes": {}, "modelo_disse": "nenhuma", "falta_completar": len(feitos) == 1, "gastou_usd": 0.0045, "perdeu_usd": 0.0035, "medida": {}}
    assert 'data-completar="0.004500 0.003500"' in parecidas_na_busca._de_contagem(Fonte(), 1, "poste", None, em_partes=True)
    parecidas_na_busca._de_contagem(Fonte(), 1, "poste", None, ja_passou_s=3.1, gastou="0.004500 0.003500")
    parecidas_na_busca._de_contagem(Fonte(), 1, "poste", None, gastou="9 9")
    assert feitos[1:] == [{"ja_passou_s": 3.1, "ja_gastou_usd": 0.0045, "ja_perdeu_usd": 0.0035}, {}]
