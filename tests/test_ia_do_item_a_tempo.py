"""A escolha do item do pedido pelo modelo responde dentro dos 3 segundos (01/01/2027): o que vem antes da pergunta fica pronto, o banco tem limite, e a resposta atrasada fica guardada."""
import builtins
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from contato import compras_por_item, encaixe_no_catalogo, escolha_do_item
from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem, tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_item_ja_escolhido import _linha, _pessoa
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


ITENS = [{"tipo": "material", "codigo": c, "descricao": d, "classe": "", "orgaos": 1, "exemplo": ""} for c, d in ((1001, "PAPEL SULFITE"), (1002, "TOALHA DE PAPEL"), (1003, "CANETA ESFEROGRÁFICA"))]


class _ModeloLento:
    """Responde o terceiro item, com certeza, só quando é solto."""
    def __init__(self):
        self.solta, self.perguntas, self.tempos = threading.Event(), 0, []

    def __call__(self, chave, corpo, tempo):
        self.perguntas += 1
        self.tempos.append(tempo)
        if not self.solta.wait(min(tempo, 5)):
            raise juiz.ErroDoJuiz("TimeoutError")
        return {"content": [{"type": "text", "text": "3, 1, 2, 96"}], "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 12}}


def test_a_resposta_que_passou_do_prazo_fica_guardada_e_o_proximo_pedido_igual_nao_paga(con, fonte, na_nuvem, monkeypatch, capsys):  # noqa: F811
    modelo = _ModeloLento()
    monkeypatch.setattr(juiz, "chamar", modelo)
    monkeypatch.setattr(escolha_do_item, "PRAZO_S", 0.4)
    monkeypatch.setattr(compras_por_item, "finalistas", lambda *_: ITENS)
    saude, saiu = _pessoa(con, "saude")["id"], []
    guardados = lambda: fonte.chamar("pedido.guardado", {"usuario_id": saude, "texto": "resma"})["guardado"]
    comeco = time.monotonic()
    primeira = _linha(fonte, "saude", "escolher", "resma")
    assert time.monotonic() - comeco < 1.5 and '<option value="material:1001" selected>' in primeira["body"] and not guardados()      # a pessoa não esperou por ela
    modelo.solta.set()
    assert _espera(guardados) and modelo.tempos[0] > escolha_do_item.ATRASADA_S
    assert '<option value="material:1003" selected>' in _linha(fonte, "educacao", "linha", "resma")["body"]
    assert _linha(fonte, "educacao", "escolher", "resma")["statusCode"] == 204 and modelo.perguntas == 1
    assert compras_banco.executar(con, "item_ja_escolhido.por_pensar", {"prefeitura": "contagem", "quantos": 5}) == {"textos": []}
    assert _espera(lambda: saiu.append(capsys.readouterr().out) or '"evento": "item-atrasado"' in "".join(saiu)) and '"custo": 0.00424' in "".join(saiu)


@pytest.mark.parametrize("demora", [0.0, 0.4])
def test_o_servico_que_o_modelo_escolheu_fica_nas_tres_na_hora_e_na_resposta_atrasada(demora):
    """"Caçamba de entulho" começa pelo nome de um material, e o que se compra é o serviço. Uma versão tirava da linha o que não era material (01/01/2027)."""
    itens = [{**ITENS[0], "tipo": t, "codigo": c, "descricao": d} for c, t, d in (
        (1, "material", "CAÇAMBA, NOME: CACAMBA"), (2, "servico", "LOCACAO CONTEINER (CONTAINER)"), (3, "material", "CACAMBA DE CAMINHAO, NOME: CACAMBA DE CAMINHAO"))]
    atrasadas = []

    def modelo(chave, corpo, tempo):
        time.sleep(demora)
        return {"content": [{"type": "text", "text": "1, 2, 3, 90"}], "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 12}}
    na_hora = escolha_do_item.escolher("caçamba de entulho", lambda _: itens, "chave", modelo, prazo_s=0.2, atrasada=atrasadas.append)
    assert na_hora["ia"] == ("atrasou" if demora else "respondeu") and _espera(lambda: bool(atrasadas) == bool(demora))
    for saida in (na_hora, *atrasadas):
        assert len(saida["a_vista"]) == 3 and "LOCACAO CONTEINER (CONTAINER)" in [i["descricao"] for i in saida["a_vista"]]


def test_a_pergunta_atrasada_que_caiu_nao_e_feita_de_novo(monkeypatch):
    """Uma segunda pergunta igual passaria de 1 centavo de dólar."""
    vezes = []

    class Caiu:
        def __enter__(self):
            vezes.append(1)
            time.sleep(0.1)
            raise ConnectionResetError

        def __exit__(self, *_):
            return False
    monkeypatch.setattr(nuvem, "conexao", lambda host: Caiu())
    monkeypatch.setattr(juiz, "REPETE_ATE_S", 0.05)
    with pytest.raises(juiz.ErroDoJuiz, match="ConnectionResetError"):
        juiz.chamar("segredo-x", {"model": "m"})
    assert len(vezes) == 1


def test_o_registro_diz_se_o_modelo_respondeu_e_quanto_demoraram_o_banco_e_ele(con, fonte, na_nuvem, monkeypatch, capsys):  # noqa: F811
    modelo = _ModeloLento()
    monkeypatch.setattr(juiz, "chamar", modelo)
    monkeypatch.setattr(escolha_do_item, "PRAZO_S", 0.5)
    monkeypatch.setattr(compras_por_item, "finalistas", lambda *_: time.sleep(0.1) or ITENS)

    def eventos(texto):
        capsys.readouterr()
        _linha(fonte, "saude", "escolher", texto)
        escrito = capsys.readouterr().out
        assert texto not in escrito
        return [json.loads(l) for l in escrito.splitlines() if '"evento"' in l and "item-atrasado" not in l]      # a atrasada chega no meio do pedido seguinte
    (demorou,) = eventos("resma azul")
    modelo.solta.set()
    (respondeu,) = eventos("resma verde")
    (ja_guardado,) = eventos("resma verde")
    assert (demorou["por"], demorou["ia"]) == ("conta", "atrasou") and (respondeu["por"], respondeu["ia"]) == ("escolha", "respondeu") and ja_guardado["por"] == "guardado"
    for e in (demorou, respondeu):
        assert 100 <= e["ms_do_banco"] <= e["ms"] and 0 <= e["ms_do_modelo"] <= e["ms"]
    assert demorou["ms_do_modelo"] > respondeu["ms_do_modelo"]
    monkeypatch.setattr(juiz, "chamar", lambda *_, **__: 1 / 0)
    assert eventos("resma rosa")[0]["ia"] == "falhou"
