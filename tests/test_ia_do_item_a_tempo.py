"""A escolha do item do pedido pelo modelo responde dentro dos 3 segundos (01/01/2027): o que vem antes da pergunta fica pronto, o banco tem limite, e a resposta atrasada fica guardada."""
import builtins
import subprocess
import sys
import time
from pathlib import Path

import pytest

from contato import compras_por_item, encaixe_no_catalogo, escolha_do_item
from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem, tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_item_ja_escolhido import _linha
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tratar  # noqa: F401


RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def na_nuvem(monkeypatch):
    """Como na função da nuvem, sem rede nenhuma. Devolve {"chave": quantas leituras, "conexoes": quantas de cada vez}."""
    feitas = {"chave": 0, "conexoes": []}
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/teste/chave")
    monkeypatch.setattr(nuvem, "na_lambda", lambda: True)
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome, **_: feitas.update(chave=feitas["chave"] + 1) or "chave")
    monkeypatch.setattr(nuvem, "abrir_antes", lambda host, quantas: feitas["conexoes"].append((host, quantas)))
    return feitas


def _espera(pronto, ate_s=3.0):
    fim = time.monotonic() + ate_s
    while not pronto() and time.monotonic() < fim:
        time.sleep(0.01)
    return pronto()


def test_a_pagina_do_pedido_ja_abre_a_conexao_com_o_modelo(con, fonte, na_nuvem):  # noqa: F811
    assert tratar(fonte, "/pedido", sessao=sessao_de(fonte, "saude"))["statusCode"] == 200
    assert _espera(lambda: na_nuvem["conexoes"]) == [(juiz.HOST, 1)]


def test_a_conexao_se_abre_enquanto_o_banco_separa_os_finalistas(con, fonte, na_nuvem, monkeypatch):  # noqa: F811
    abertas_antes_da_pergunta = []

    def escolher(texto, finalistas, chave, **_):
        itens = finalistas([])
        abertas_antes_da_pergunta.append(_espera(lambda: na_nuvem["conexoes"]))
        return {"itens": itens, "por": "escolha", "custo": 0.0, "a_vista": []}
    monkeypatch.setattr(escolha_do_item, "escolher", escolher)
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["statusCode"] == 200
    assert abertas_antes_da_pergunta == [[(juiz.HOST, 1)]]


def test_o_toque_deixa_os_modulos_da_escolha_prontos():
    """Na primeira escolha de cada cópia da função, carregar estes módulos levava de 0,6 a 0,7 s dos 3 segundos da pessoa."""
    novo = subprocess.run([sys.executable, "-c", "import sys; from contato import tela_do_piloto as t; t.handler({'toque': 'compras', 'segura_ms': 1}); antes = set(sys.modules); "
                           "from contato import escolha_do_item, item_ja_escolhido, respostas_guardadas; from carga_mapa import rodada; print(sorted(set(sys.modules) - antes))"],
                          capture_output=True, text=True, cwd=RAIZ, check=True)
    assert novo.stdout.strip() == "[]"


def test_o_prazo_conta_desde_que_o_pedido_chega(con, fonte, na_nuvem, monkeypatch):  # noqa: F811
    """Na cópia que ainda não carregou os módulos, o tempo deles também é da pessoa."""
    prazos, importar = [], builtins.__import__

    def demorado(nome, globais=None, locais=None, de=(), nivel=0):
        if "item_ja_escolhido" in (de or ()) and globais and globais.get("__name__") == tela.__name__:
            time.sleep(0.3)
        return importar(nome, globais, locais, de, nivel)
    monkeypatch.setattr(builtins, "__import__", demorado)
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, finalistas, chave, prazo_s, **_: prazos.append(prazo_s) or {"itens": finalistas([]), "por": "escolha", "custo": 0.0, "a_vista": []})
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["statusCode"] == 200 and prazos[0] <= escolha_do_item.PRAZO_S - 0.3


def test_com_a_pessoa_esperando_a_busca_do_catalogo_procura_menos_materiais_e_todos_os_servicos(con, monkeypatch):  # noqa: F811
    """O programa que pensa antes, sem prazo, diz os nomes da coisa e continua com todas as famílias."""
    procuradas, busca = [], encaixe_no_catalogo.para_o_modelo
    ditas = {(False, "ADESIVO"): .9, (False, "PELÍCULA"): .8, (True, "PINTURA"): .7, (False, "IMPRESSO"): .6, (True, "PLOTAGEM"): .5}
    monkeypatch.setattr(compras_por_item, "familias_dos_textos", lambda *_: ditas)
    monkeypatch.setattr(encaixe_no_catalogo, "para_o_modelo", lambda con_, texto, nomes: procuradas.append(nomes) or busca(con_, texto, nomes))
    assert compras_por_item.finalistas(con, "caneta azul") and compras_por_item.finalistas(con, "caneta azul", ["caneta esferográfica"])
    assert procuradas == [["ADESIVO", "PELÍCULA", "serviço pintura", "serviço plotagem"], ["ADESIVO", "PELÍCULA", "serviço pintura", "IMPRESSO", "serviço plotagem"]]


def test_o_banco_lento_nao_prende_a_pessoa_e_o_texto_fica_para_pensar_depois(con, fonte, na_nuvem, monkeypatch):  # noqa: F811
    """No ar houve espera de 5,8 s, porque a busca dos finalistas não tinha limite nenhum (31/12/2026)."""
    esperas, chamar = [], tela.Fonte.chamar

    def invocar(funcao, evento, leitura_s=nuvem.TEMPO_LEITURA_S, **_):
        if evento["op"] in ("respostas_guardadas.ler", "pedido.candidatos"):
            esperas.append(leitura_s)
        if evento["op"] == "pedido.candidatos":
            raise nuvem.NuvemErro("invocacao falhou: TimeoutError")
        return {"ok": True, "resultado": chamar(fonte, evento["op"], {k: v for k, v in evento.items() if k != "op"})}
    monkeypatch.setattr(nuvem, "invocar", invocar)
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento, **_: invocar(funcao, evento))
    assert _linha(tela.fonte_pela_lambda("banco"), "saude", "escolher", "papel sulfite")["statusCode"] == 204
    assert len(esperas) == 2 and 0 < min(esperas) <= max(esperas) <= escolha_do_item.PRAZO_S and nuvem.tempo_na_fila() <= escolha_do_item.PRAZO_S
    assert compras_banco.executar(con, "item_ja_escolhido.por_pensar", {"prefeitura": "contagem", "quantos": 5}) == {"textos": ["papel sulfite"]}
