"""A IA cheia, num navegador de verdade e sem janela: a página abre com o que o programa sabe, pede de novo sozinha quando a API disse e troca sem apagar a escolha da pessoa (01/01/2027).

Entrada: o site de teste, com a IA que recusa até o teste soltar. O que se prova: a verba, as três de modelo, as compras parecidas de Contagem e de outros órgãos, as etiquetas e os preços.
Nenhuma página diz que houve erro nem pede para tentar de novo. Sem o Playwright ou sem o navegador instalado, o arquivo é pulado. Ver contato/espera_da_ia.py."""
from __future__ import annotations

import re
import threading
import time

import pytest

from contato import espera_da_ia, orcamento_da_prefeitura, tela_do_piloto
from contato import juiz_da_base_de_leitura as juiz
from tests.test_compra_no_navegador import site as site_da_compra  # noqa: F401
from tests.test_compras_para_escolher import _de_fora, compras, con, processo, site, usuarios  # noqa: F401
from tests.test_espera_no_navegador import TRES, _de_fora_com, _na_tela, navegador, pagina  # noqa: F401
from tests.test_precos_no_navegador import Pessoa, _compra, _modelo_na_porta
from tests.test_precos_no_navegador import site as site_dos_precos  # noqa: F401
from tests.test_quadros_em_uso_no_navegador import MARCADA, Espera

playwright = pytest.importorskip("playwright.sync_api")
RUIM = re.compile(r"tente|tentar de novo|não respondeu|falhou|\berro\b|indispon", re.I)


def _cheia(segundos: float) -> juiz.ErroDoJuiz:
    erro = juiz.ErroDoJuiz("HTTP 429")
    erro.volte_em = segundos
    return erro


def _recusa(segundos: float):
    def pergunta(*_, **__):
        raise _cheia(segundos)
    return pergunta


# ---------- as compras parecidas ----------

@pytest.mark.parametrize("caso", ["esperou", "escolheu", "no_clique"])
def test_a_lista_de_contagem_abre_na_hora_e_se_marca_sozinha_quando_a_ia_volta(pagina, processo, compras, monkeypatch, caso):  # noqa: F811
    monkeypatch.setattr(tela_do_piloto, "julgar_candidatas", _recusa(30))
    pagina.abrir(processo, "&lista=1" if caso == "no_clique" else "")
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    marcada = pagina.pg.locator("#lista input[name=escolha]:checked")
    assert marcada.count() == 0 and not pagina.esperando and not RUIM.search(pagina.pg.inner_text("#conteudo"))
    dela = pagina.pg.locator("#lista input[name=escolha]").nth(2)
    if caso == "escolheu":
        dela.check(force=True)
    antes = len(pagina.buscas)
    pagina.passar(25)
    assert len(pagina.buscas) == antes      # antes da hora a página não pergunta
    pagina.passar(7)                        # a IA ainda está cheia: nada muda na tela, e a página marca outra hora
    assert marcada.count() == int(caso == "escolheu") and len(pagina.buscas) == antes + (caso != "escolheu")
    valor = dela.get_attribute("value")
    pagina.site.juiz(compras["leite"])
    pagina.passar(32)
    assert marcada.get_attribute("value") == (valor if caso == "escolheu" else compras["leite"]) and not pagina.esperando
    total = len(pagina.buscas)
    pagina.passar(60)
    assert len(pagina.buscas) == total      # respondida, a página não pergunta mais


def test_a_cada_recusa_seguida_a_pagina_espera_mais_para_pedir_de_novo(pagina, processo, compras, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela_do_piloto, "julgar_candidatas", _recusa(0.6))      # o que a API diz é pouco, e quem faz crescer é a página
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    ditas, esperas, desde = len(pagina.buscas), [], 0
    while len(esperas) < 5 and desde < 60:
        pagina.passar(1)
        desde += 1
        if len(pagina.buscas) > ditas:
            ditas, desde = len(pagina.buscas), esperas.append(desde) or 0
    assert len(esperas) == 5 and all(menos - 1 <= e <= menos * 1.25 + 2 for e, menos in zip(esperas, (5, 10, 20, 40, 40), strict=True)), esperas


def test_o_que_a_pessoa_esta_escrevendo_nao_entra_na_pergunta_de_novo(pagina, processo, compras, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela_do_piloto, "julgar_candidatas", _recusa(10))
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    pagina.pg.fill("#cp-texto", "cadeira de rodas")
    pagina.site.juiz(compras["leite"])
    pagina.passar(12)
    assert pagina.buscas[-1]["texto"] == "aquisição de café" and pagina.pg.input_value("#cp-texto") == "cadeira de rodas"
    assert pagina.pg.locator("#lista input[name=escolha]:checked").get_attribute("value") == compras["leite"]


@pytest.mark.parametrize("escolheu", [False, True])
def test_as_de_outros_orgaos_aparecem_e_ganham_a_relacao_quando_a_ia_volta(pagina, processo, escolheu):  # noqa: F811
    _de_fora_com(pagina.site, *TRES)
    boa = pagina.site.resposta
    pagina.site.resposta = {"ok": True, "resultado": {"situacao": "juiz_falhou", "motivo": "HTTP 429", "volte_em": 20, "primeiras_da_busca": _de_fora(*((n, None, None, {}) for n in (1, 2, 3)))}}
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#de-fora li.compra:visible")).to_have_count(3)
    relacoes = "() => [...document.querySelectorAll('#de-fora li.compra')].map(c => c.getAttribute('data-relacao'))"
    assert "igual" not in pagina.pg.evaluate(relacoes) and not RUIM.search(pagina.pg.inner_text("#conteudo"))
    if escolheu:
        pagina.pg.locator("#de-fora li.compra input").nth(1).check(force=True)
    pagina.site.resposta = boa
    pagina.passar(22)
    assert pagina.pg.evaluate(relacoes).count("igual") == (0 if escolheu else 3)
    assert [c[1] for c in _na_tela(pagina)] == [False, escolheu, False]


def test_as_etiquetas_que_faltaram_entram_quando_a_ia_volta(pagina, processo, compras, monkeypatch):  # noqa: F811
    def cheia(*_):
        espera_da_ia._volta_em["m"] = time.time() + 15
        raise _cheia(15)
    de_sempre = tela_do_piloto.dizer_as_relacoes
    monkeypatch.setattr(tela_do_piloto, "dizer_as_relacoes", cheia)
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    pagina.passar(2)
    ditas = pagina.pg.locator("#lista li.compra[data-relacao=parecida]")
    assert pagina.acoes.count("relacoes") == 1 and ditas.count() == 0
    monkeypatch.setattr(tela_do_piloto, "dizer_as_relacoes", de_sempre)
    espera_da_ia.esquecer()
    pagina.site.relacoes = dict.fromkeys(compras.values(), "parecida")
    pagina.passar(17)
    assert pagina.acoes.count("relacoes") == 2 and ditas.count() == 2


# ---------- a verba e as três de modelo ----------

def _espera(site_, monkeypatch) -> Espera:
    e = Espera(site_, monkeypatch)
    e.lista.set()
    e.precos.set()
    return e


@pytest.mark.parametrize("escolheu", [False, True])
def test_a_verba_troca_sozinha_quando_a_ia_volta_e_a_que_a_pessoa_marcou_fica(navegador, site_da_compra, monkeypatch, escolheu):  # noqa: F811
    vezes: list[float] = []

    def perguntar(perguntas):
        vezes.append(time.monotonic())
        if len(vezes) < 3:
            espera_da_ia.avisar_a_pagina(2)
            return {}
        return {"dotacao": "DOTACOES: 2, 1"}
    monkeypatch.setattr(tela_do_piloto, "perguntar_ao_modelo", perguntar)
    orcamento_da_prefeitura.carregar(site_da_compra.con())
    e, defeitos = _espera(site_da_compra, monkeypatch), []
    compra = e.pedido()
    p = Pessoa(navegador, site_da_compra, "saude", 1280, defeitos)
    p.pg.goto(f"{site_da_compra.raiz}/completar?processo={compra}")
    frase, marcada = p.pg.locator("form[data-completar] [data-estado]"), p.pg.locator("input[name=dotacao]:checked")
    frase.get_by_text("Você já pode confirmar.").wait_for()
    antes = marcada.get_attribute("value")
    p.pg.fill("#motivo", "Texto da pessoa.")
    while not vezes:
        p.pg.wait_for_timeout(100)
    if escolheu:
        p.pg.locator("label", has_text="É registro de preços").click()
        playwright.expect(frase).not_to_contain_text("Você já pode confirmar.", timeout=12_000)
        assert len(vezes) == 1 and marcada.get_attribute("value") == "registro"      # quem já escolheu não pede de novo
    else:
        while len(vezes) < 2:
            p.pg.wait_for_timeout(100)
        p.pg.wait_for_timeout(500)
        assert "Você já pode confirmar." in frase.inner_text() and not RUIM.search(p.pg.inner_text("#conteudo"))      # a IA ainda cheia, e a pessoa livre
        playwright.expect(frase).to_contain_text("A verba está pronta para você conferir.", timeout=20_000)
        assert len(vezes) == 3 and vezes[1] - vezes[0] >= 5 and vezes[2] - vezes[1] >= 10 and marcada.get_attribute("value") != antes
    assert p.pg.input_value("#motivo") == "Texto da pessoa." and defeitos == []


@pytest.mark.parametrize("escolheu", [False, True])
def test_as_tres_de_modelo_vem_com_a_melhor_marcada_quando_a_ia_volta(navegador, site_da_compra, monkeypatch, escolheu):  # noqa: F811
    e, defeitos = _espera(site_da_compra, monkeypatch), []
    de_sempre, voltou, cheias, depois = e.site.fonte.tres_compras, threading.Event(), [], []

    def tres(*a, **q):
        lista = de_sempre(*a, **q)
        if voltou.is_set():
            depois.append(1)
            return lista
        cheias.append(1)
        return {**lista, "sugerida": None, "modelo_disse": "falhou", "volte_em": 2.0}
    e.site.fonte.tres_compras = tres
    compra = e.pedido()
    p = Pessoa(navegador, site_da_compra, "saude", 1280, defeitos)
    p.pg.goto(f"{site_da_compra.raiz}/completar?processo={compra}")
    p.pg.get_by_text("Escolha a que serve de modelo para os documentos.").wait_for()
    assert p.pg.locator(MARCADA).count() == 0 and not RUIM.search(p.pg.inner_text("#conteudo"))
    while len(cheias) < 2:      # a página pediu de novo sozinha, e a IA ainda estava cheia
        p.pg.wait_for_timeout(100)
    if escolheu:
        p.pg.locator("label", has_text="Seguir sem modelo").click()
    voltou.set()
    if escolheu:
        p.pg.wait_for_timeout(14_000)
        assert len(cheias) == 2 and not depois      # quem já escolheu não pede de novo
        assert p.pg.locator(MARCADA).get_attribute("value") == "sem_modelo" and p.pg.get_by_text("Escolha a que serve de modelo").count() == 1
    else:
        p.pg.locator(MARCADA).wait_for(state="attached", timeout=16_000)
        assert p.pg.locator(MARCADA).get_attribute("value") != "sem_modelo"
    assert defeitos == []


# ---------- os preços ----------

def test_os_precos_provisorios_se_completam_na_hora_que_a_ia_disse(navegador, site_dos_precos, monkeypatch):  # noqa: F811
    dele, tentativas = _modelo_na_porta(monkeypatch), []
    de_sempre, volta = juiz.chamar, time.time() + 8

    def chamar(*a, **q):
        if time.time() < volta:
            tentativas.append(time.time())
            espera_da_ia._volta_em["m"] = volta
            raise _cheia(volta - time.time())
        return de_sempre(*a, **q)
    monkeypatch.setattr(juiz, "chamar", chamar)
    compra, defeitos = _compra(site_dos_precos, (("Bola de futsal oficial", 16), ("Bola de basquete adulto", 16))), []
    volta = time.time() + 8
    pg = Pessoa(navegador, site_dos_precos, "saude", 1280, defeitos).pg
    pg.goto(f"{site_dos_precos.raiz}/precos?processo={compra}&de=compras")
    pg.get_by_text("2 itens estão com o preço provisório.").wait_for(timeout=10_000)
    assert not RUIM.search(pg.inner_text("#conteudo")) and tentativas
    # o intervalo da página é de 60 segundos. O da IA vale mais, e ninguém clicou
    pg.get_by_text("Os preços provisórios se completaram em").wait_for(timeout=25_000)
    assert pg.locator("details.item-preco[data-provisorio]").count() == 0 and dele["perguntas"] and defeitos == []
