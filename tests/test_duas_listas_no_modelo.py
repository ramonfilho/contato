"""A busca curta manda ao modelo a lista do que a pessoa digitou e, quando ela não aprova nada, a lista com os outros nomes da coisa ao lado dela (contato/tela_compras_parecidas.py, 28/12/2026).

A régua do Ramon: até 3 segundos de espera e até 1 centavo de dólar por busca. O banco e o modelo daqui são de papel, com demora, e contam o que foi pedido.
"""
from __future__ import annotations

import threading
import time

import pytest

from contato import base_de_leitura, juiz_da_base_de_leitura as juiz, tela_compras_parecidas as parecidas

TR = "termo_de_referencia"
chaves = lambda r: [c["chave_compra"] for c in r["compras"]]  # noqa: E731


class Papel:
    """`listas` são as compras sem e com os outros nomes. `serve` são as que o modelo chama de igual. A resposta de cada pergunta demora `modelo_s`, e os nomes chegam em `nomes_s`."""

    def __init__(self, sem, com, serve=(), modelo_s=0.4, nomes_s=0.05, letras=20):
        self.sem, self.com, self.serve, self.modelo_s, self.nomes_s, self.letras = sem, com, set(serve), modelo_s, nomes_s, letras
        self.pedidos, self.perguntas, self.relacoes, self.vez, self.trava = [], [], [], set(), threading.Lock()

    def _compra(self, k, letras):
        return {"chave_compra": k, "objeto": f"{k} ".ljust(self.letras, "x")[:letras], "linhas_da_mesma_compra": [k], "mesma_secretaria": False, "documentos": {},
                "bate_por": "perto" if k.startswith("p") else "palavra", "digitada": k.startswith("d")}

    def banco(self, op, argumentos, **_):
        if op != "compras_para_escolher.candidatas":
            return {"candidatas": argumentos["candidatas"]}
        self.pedidos.append(argumentos)
        quais = self.sem if argumentos.get("so_o_digitado") else self.com
        with self.trava:                      # como no banco: quem lê uma lista sem resposta fica com a vez de a perguntar, e quem vem depois espera
            com_outra = tuple(quais) in self.vez
            self.vez.add(tuple(quais))
        nome = "-".join(quais)
        cada = max(base_de_leitura.MENOS_LETRAS_NA_BUSCA_CURTA, argumentos.get("letras", 10 ** 6) // max(1, len(quais)))
        return {"candidatas": [self._compra(k, cada) for k in quais], "chave_da_resposta": f"escolha {nome}", "resposta_guardada": None, "com_outra_pessoa": com_outra,
                "das_iguais": {"chave": f"iguais {nome}", "guardada": None, "com_outra_pessoa": com_outra}}

    def _anota(self, qual, candidatas):
        self.perguntas.append((qual, tuple(c["chave_compra"] for c in candidatas)))
        time.sleep(self.modelo_s)
        return [c["chave_compra"] for c in candidatas if c["chave_compra"] in self.serve]

    def julgar(self, _objeto, candidatas):
        iguais = self._anota("escolha", candidatas)
        return {"escolha": iguais[0], "votos": [f"igual {iguais[0]}"] * 2, "custo_usd": 0.0} if iguais else {"escolha": None, "votos": ["nenhuma"] * 2, "custo_usd": 0.0}

    def iguais(self, _objeto, candidatas):
        iguais = self._anota("iguais", candidatas)
        return {"iguais": [iguais] * 3, "parecidas": [[]] * 3, "inteira": True, "custo_usd": 0.0}

    def relacionar(self, _objeto, compras):
        self.relacoes += [c["chave"] for c in compras]
        time.sleep(self.modelo_s)
        return {"relacao": {c["chave"]: juiz.IGUAL if c["chave"] in self.serve else juiz.NENHUMA for c in compras}, "duvida": [], "custo_usd": 0.0}

    def soltar(self, _assunto, soltas):
        for nome in soltas:
            self.vez.discard(tuple(nome.partition(" ")[2].split("-")))

    def listar(self, **mais):
        chegam = time.perf_counter() + self.nomes_s

        def nomes(espera=False):
            time.sleep(max(0.0, chegam - time.perf_counter()) if espera else 0)
            return {"nomes": ["outro"], "comum": None}
        nomes.prontos = lambda: time.perf_counter() >= chegam
        guarda = type("Guarda", (), {"espera": True, "ler": lambda _, assunto, nomes_, _s=None: ({}, [n for n in nomes_ if assunto != "relacao"]), "soltar": lambda _, a, n: self.soltar(a, n),
                                     "guardar": lambda *_: None, "contar": lambda *_: None})()
        inicio = time.perf_counter()
        r = parecidas.listar(self.banco, 1, tipo=TR, objeto="poste", vetor=None, julgar=self.julgar, iguais=self.iguais, relacionar=self.relacionar, nomes=nomes, guarda=guarda,
                             **{"em_partes": True, **mais})
        return r, time.perf_counter() - inicio


def test_sem_o_que_a_pessoa_digitou_a_outra_lista_vai_ao_lado_da_primeira():
    papel = Papel(["p1", "p2"], ["p1", "p2", "n1"], serve=["n1"])
    r, levou = papel.listar()
    assert chaves(r) == ["n1"] and r["sugerida"] == "n1" and r["modelo_disse"] == "escolheu" and not r["falta_completar"] and r["medida"]["duas_listas"]
    assert levou < papel.nomes_s + 1.6 * papel.modelo_s, "a segunda lista esperou pela primeira, em vez de sair assim que os nomes chegaram"


def test_quando_os_nomes_nao_mudam_a_lista_nada_se_pergunta_de_novo_nem_se_espera_por_si_mesma():
    for serve in (["p1"], []):
        papel = Papel(["p1", "p2"], ["p1", "p2"], serve=serve)
        r, levou = papel.listar()
        assert chaves(r) == serve and not r["falta_completar"] and sorted(q for q, _ in papel.perguntas) == ["escolha", "iguais"]
        assert levou < 2 * papel.modelo_s and papel.pedidos[1]["nomes"] == ["outro"]


def test_com_o_que_a_pessoa_digitou_a_primeira_aprova_e_a_vez_da_outra_lista_fica_solta():
    papel = Papel(["d1", "p1"], ["d1", "p1", "n1"], serve=["d1", "n1"])
    r, _ = papel.listar()
    assert chaves(r) == ["d1"] and r["falta_completar"] and {quais for _, quais in papel.perguntas} == {("d1", "p1")}
    resto, levou = papel.listar(em_partes=False, na_tela=["d1"], ja_gastou_usd=r["gastou_usd"])
    assert chaves(resto) == ["d1", "n1"] and not resto["falta_completar"] and levou < 2 * papel.modelo_s, "o pedido seguinte esperou pela vez que a própria página deixou presa"


def test_a_primeira_que_o_digitado_nao_salva_da_lugar_a_segunda():
    papel = Papel(["d1"], ["d1", "n1"], serve=["n1"], modelo_s=0.3)
    r, _ = papel.listar()
    assert chaves(r) == ["n1"] and not r["falta_completar"]


def test_sem_nenhuma_certa_a_segunda_nao_espera_a_primeira_acabar(monkeypatch):
    """31/12/2026: a página não passa de 3 s desde o clique. Com o que a pessoa digitou na lista, a segunda espera até ESPERA_DA_PRIMEIRA_S, e só continua esperando se uma compra já tem lugar certo."""
    monkeypatch.setattr(parecidas, "ESPERA_DA_PRIMEIRA_S", 0.2)
    papel = Papel(["d1"], ["d1", "n1"], serve=["n1"], modelo_s=0.6)
    r, levou = papel.listar()
    assert chaves(r) == ["n1"] and levou < 1.1, "a segunda só saiu quando a primeira acabou"
    assert parecidas.PRAZO_DA_LISTA_S <= parecidas.PRAZO_DAS_DUAS_S < 3 and not hasattr(parecidas, "PRAZO_SEM_NADA_S")


def test_sem_nada_para_mostrar_a_pagina_espera_a_segunda_em_vez_de_pagar_outra_vez(monkeypatch):
    """31/12/2026: a lista pode passar um pouco de 3 s, e a resposta que chega nessa espera já é a final. O pedido do resto pagaria a segunda lista de novo e passaria de 1 centavo."""
    monkeypatch.setattr(parecidas, "PRAZO_DA_LISTA_S", 0.9)
    monkeypatch.setattr(parecidas, "PRAZO_DAS_DUAS_S", 1.0)
    monkeypatch.setattr(parecidas, "TEMPO_DA_PERGUNTA_S", 0.1)
    papel = Papel([], ["n1"], serve=["n1"], modelo_s=1.0)
    papel.nomes_s = 0.3
    r, levou = papel.listar()
    assert chaves(r) == ["n1"] and not r["falta_completar"] and 1.2 < levou < 2.0


def test_a_que_so_a_primeira_lista_aprovou_nao_some():
    papel = Papel(["p1", "p2"], ["p2", "n1"], serve=["p1", "n1"])
    r, _ = papel.listar()
    assert chaves(r) == ["n1", "p1"] and r["sugerida"] == "n1" and r["relacoes"] == {"n1": "igual", "p1": "igual"}


def test_o_que_a_primeira_aprovou_sai_quando_a_segunda_demora(monkeypatch):
    monkeypatch.setattr(parecidas, "PRAZO_DAS_DUAS_S", 0.6)
    monkeypatch.setattr(parecidas, "TEMPO_DA_PERGUNTA_S", 0.1)
    papel = Papel(["p1"], ["p1", "n1"], serve=["p1", "n1"])
    papel.nomes_s = 0.3
    r, levou = papel.listar()
    assert chaves(r) == ["p1"] and r["falta_completar"] and 0.55 < levou < 0.75
    # com listas que gastam o teto, o pedido do resto pagaria de novo as respostas que se perderam: a página fica com o que a primeira aprovou
    cara = Papel(["p1", *(f"n{i}" for i in range(19))], ["p1", *(f"m{i}" for i in range(19))], serve=["p1"], letras=210)
    cara.nomes_s = 0.3
    r, _ = cara.listar()
    assert chaves(r) == ["p1"] and not r["falta_completar"] and r["gastou_usd"] <= parecidas.TETO_DA_BUSCA_USD


def test_as_duas_listas_cabem_no_teto_de_um_centavo():
    """A pior busca de 28/12/2026 fez 33 perguntas e custou 1,03 centavo de dólar. A conta é feita antes de perguntar, porque a segunda lista sai sem esperar a primeira."""
    nomes = lambda letra: [f"{letra}{i}" for i in range(14)]  # noqa: E731
    papel = Papel(nomes("n"), nomes("m"), modelo_s=0.3, letras=300)
    r, _ = papel.listar()
    primeira, segunda = papel.pedidos
    assert "letras" not in primeira and 0 < segunda["letras"] < 14 * 300 and r["gastou_usd"] <= parecidas.TETO_DA_BUSCA_USD
    assert 0 < sum(k.startswith("m") for k in papel.relacoes) < parecidas.RELACOES_DA_LISTA + parecidas.RELACOES_DO_NOME
    papel.listar(em_partes=False, ja_gastou_usd=r["gastou_usd"])
    assert papel.pedidos[-1]["letras"] == segunda["letras"], "o pedido do resto pagaria por outra lista"
    leve = Papel(["p1", "p2"], ["p1", "p2", "n1"], modelo_s=0.1)
    leve.listar()
    assert "letras" not in leve.pedidos[1], "a busca que cabe no teto lê a mesma lista que a busca igual vai ler depois"


@pytest.mark.parametrize(("letras", "cada"), [(None, 210), (4200, 210), (3500, 170), (100, 150)])
def test_o_banco_encolhe_o_texto_das_compras_e_nao_tira_nenhuma(letras, cada):
    juntas = [{"chave_compra": str(n), "objeto": "[Portal] - " + "x" * 500, "bate_por": "perto"} for n in range(20)]
    lidas = base_de_leitura._as_que_o_modelo_le(juntas, letras)
    assert len(lidas) == base_de_leitura.PARA_LER_NA_BUSCA_CURTA and {len(c["objeto"]) for c in lidas} == {cada}
