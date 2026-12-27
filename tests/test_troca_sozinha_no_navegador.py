"""A página que se troca sozinha não passa na frente do clique da pessoa, num navegador de verdade e sem janela (27/12/2026).

Três páginas se trocam sem ninguém clicar: a do documento, quando a escrita acaba, a dos preços, quando eles ficam prontos, e a que espera o sistema voltar.
Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador do Playwright. O motor é escolhido por CONTATO_TESTE_NAVEGADOR.
O que acontece: o teste prende a resposta que faz a página se trocar, a página nova e a página do clique, e solta cada uma na ordem que quer provar. Assim o clique cai sempre no mesmo instante.
Saída: a página em que a pessoa clicou. Quando ela desiste do clique, a página se troca depois.
Sem o Playwright ou sem o navegador instalado, o arquivo é pulado."""
from __future__ import annotations

import json
import re

import pytest

from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests import test_compra_em_andamento as caminho
from tests.site_da_compra_apoio import CHAVE
from tests.test_compra_no_navegador import Pessoa, site  # noqa: F401 - as fixtures da compra
from tests.test_espera_no_navegador import NO_MENU, navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")


class Esperando(Pessoa):
    """A pessoa numa página que espera um resultado. Os pedidos do resultado, da troca e do clique ficam presos, cada um na sua lista, até o teste soltar."""

    def __init__(self, navegador, site):  # noqa: F811
        super().__init__(navegador, site, "saude", 1280, [])
        self.enderecos, self.presos, self.aqui = {}, {"resultado": [], "troca": [], "clique": []}, ""
        self.pg.route("**/*", self._passa_ou_prende)

    def _passa_ou_prende(self, rota):
        for nome, endereco in self.enderecos.items():
            if re.search(endereco, rota.request.url) and rota.request.is_navigation_request() == (nome != "resultado"):
                self.presos[nome].append(rota)
                return
        rota.continue_()

    def pediu(self, nome, em_ms=10_000):
        for _ in range(em_ms // 20):
            if self.presos[nome]:
                return True
            self.pg.wait_for_timeout(20)
        return False

    def saiu(self, nome):
        assert self.pediu(nome), f"o pedido não saiu: {nome}"

    def solta(self, nome):
        self.saiu(nome)
        self.presos[nome].pop().continue_()

    def responde(self, acabou: bool):
        """A resposta da pergunta que a página faz sozinha. É a mesma nas três, porque cada uma só lê os campos dela, e a que espera o sistema só olha o código."""
        self.saiu("resultado")
        dados = {"terminou": acabou, "segundos": 1, "ultima": 0, "prontas": 0, "todas": 0, "partes": [], "prontos": 0, "faltam": int(not acabou)}
        self.presos["resultado"].pop().fulfill(status=503 if self.aqui == "/plano-anual" and not acabou else 200, content_type="application/json", body=json.dumps(dados))

    def meio(self, alvo):
        """O ponto do clique do mouse, medido antes: durante a troca de página, a tela não responde a quem a mede."""
        alvo.scroll_into_view_if_needed()
        caixa = alvo.bounding_box()
        return caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2

    def no_menu(self, nome):
        return self.pg.locator(NO_MENU.format(nome))

    def chega_a(self, endereco):
        playwright.expect(self.pg).to_have_url(re.compile(endereco), timeout=8_000)


def _compra(site, monkeypatch, parada):  # noqa: F811
    monkeypatch.setattr(caminho, "certo", lambda op, **campos: site.chamar(op, campos))
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    compra = caminho.abrir(quem["saude"])
    caminho.ate(quem["saude"], quem["central"], compra, parada)
    return compra


def _na_escrita(p, monkeypatch):
    compra = _compra(p.site, monkeypatch, "estudo-tecnico")
    p.pg.goto(f"{p.site.raiz}/documento?processo={compra}&tipo=estudo_tecnico&de=compras")
    p.aqui, p.enderecos["resultado"] = "/documento", "pedaco=1"
    p.clica("Escrever o estudo técnico")
    p.pg.locator("[data-escrita]").wait_for()


def _nos_precos(p, monkeypatch):
    compra = _compra(p.site, monkeypatch, "pesquisa-de-precos")
    p.aqui, p.enderecos["resultado"] = "/precos", "prepara=1"
    p.pg.goto(f"{p.site.raiz}/precos?processo={compra}&de=compras")
    p.pg.locator("[data-procura-os-precos]").wait_for()


def _no_sistema_que_caiu(p, monkeypatch):
    def cai(*_):
        raise RuntimeError("tempo esgotado")
    monkeypatch.setitem(visual.SISTEMAS_NA_NAVEGACAO, "plano-anual", "Plano anual")          # é a página que espera com o menu do lado
    p.aqui = "/plano-anual"
    with monkeypatch.context() as fora:
        fora.setattr(tela._Plano, "itens", cai)
        p.pg.goto(p.site.raiz + "/plano-anual")
    p.pg.locator("[data-volta]").wait_for()
    p.enderecos["resultado"] = "/plano-anual"


PAGINAS = {"a_escrita_que_acabou": _na_escrita, "os_precos_prontos": _nos_precos, "o_sistema_que_voltou": _no_sistema_que_caiu}


@pytest.fixture(params=PAGINAS)
def esperando(request, navegador, site, monkeypatch):  # noqa: F811
    p = Esperando(navegador, site)
    PAGINAS[request.param](p, monkeypatch)
    p.responde(acabou=False)             # quase sempre o clique cai entre duas perguntas. A próxima sai em 1 a 3 segundos
    yield p
    # a queda do sistema é deste teste, e o motor do Safari escreve um aviso para cada pergunta que a troca de página corta
    defeitos = [d for d in p.defeitos if "503" not in d and "due to access control checks" not in d]
    assert not defeitos, "\n".join(defeitos)


@pytest.mark.parametrize("oque", ["link", "formulario"])
def test_o_clique_ganha_do_resultado_que_chega_depois_dele(esperando, oque):
    p = esperando
    alvo, pedido, fim = (p.no_menu("fornecedores"), "/fornecedores", "/fornecedores") if oque == "link" else (p.pg.locator("form[data-ui-sair] button").first, "/sair", "/entrar")
    p.enderecos["clique"] = pedido
    p.pg.mouse.click(*p.meio(alvo))
    p.saiu("clique")
    if p.pediu("resultado", 4_500):       # o motor do Safari só deixa sair a pergunta dos preços. As outras duas ele corta sozinho enquanto a página do clique não chega
        p.responde(acabou=True)
    p.pg.wait_for_timeout(1_000)          # tempo de sobra para a página se trocar
    p.solta("clique")
    p.chega_a(fim)


def test_o_clique_ganha_da_troca_que_ja_tinha_comecado(esperando):
    """O navegador já pediu a página nova, e ela chega logo depois do clique. O pacote de interface segura o clique até a tela pintar, e no motor do Safari ela para de pintar quando a
    troca começa: são 200 milissegundos. Aqui a tela não pinta em nenhum dos dois, como numa máquina ocupada, e a página nova cai sempre dentro dessa espera."""
    p = esperando
    ponto = p.meio(p.no_menu("fornecedores"))
    p.pg.evaluate("window.requestAnimationFrame = () => 0")
    p.enderecos["troca"] = p.aqui
    p.responde(acabou=True)
    p.saiu("troca")
    p.pg.mouse.click(*ponto)
    p.solta("troca")
    p.chega_a("/fornecedores")


def test_a_pagina_se_troca_depois_quando_a_pessoa_desiste_do_clique(esperando):
    p = esperando
    p.enderecos.update(clique="/fornecedores", troca=p.aqui)
    p.pg.mouse.click(*p.meio(p.no_menu("fornecedores")))
    p.saiu("clique")
    if p.pediu("resultado", 4_500):
        p.responde(acabou=True)
    p.pg.wait_for_timeout(700)
    assert not p.presos["troca"]
    p.pg.keyboard.press("Escape")
    if p.pediu("resultado", 15_000 if not p.presos["troca"] else 20):
        p.responde(acabou=True)
    p.solta("troca")
    playwright.expect(p.pg.locator("[data-procura-os-precos], [data-volta]")).to_have_count(0)
    assert re.search(p.aqui, p.pg.url)
