"""A espera da página das compras parecidas num navegador de verdade, sem janela (contato/tela_estatica/tela.js, 24/12/2026).

Entrada: a tela sobre o banco de teste e o Chromium do Playwright. Nada sai para a rede: cada pedido do navegador é respondido aqui, pela
própria tela, e o relógio da página é adiantado, para o teste não esperar 20 segundos.
O que acontece: o teste segura ou derruba o pedido completo, o pedido só pelas palavras, ou os dois, e lê o que a página mostra.
Saída: as 3 compras pelas palavras aos 20 s, a lista antiga com a frase do pedido dela, e nenhum aviso de erro.
Sem o Playwright ou sem o Chromium instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import base64
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import tela_do_piloto as tela
from tests.test_compras_para_escolher import TR, _mostradas, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures da página
from tests.test_tela_do_piloto import BASE, SEGREDO

playwright = pytest.importorskip("playwright.sync_api")
RAIZ = "https://tela.invalid"


@pytest.fixture
def navegador():
    with playwright.sync_playwright() as p:
        try:
            aberto = p.chromium.launch(headless=True)
        except playwright.Error as erro:
            pytest.skip(f"sem o Chromium do Playwright: {str(erro)[:80]}")
        yield aberto
        aberto.close()


class Pagina:
    """A página aberta. `regra(campos)` diz o que fazer com cada busca: "responde", "segura" (nunca volta) ou "cai" (502)."""

    def __init__(self, navegador, site, monkeypatch):  # noqa: F811
        self.site, self.buscas, self.regra, self.presas, self.erros = site, [], lambda campos: "responde", [], []
        self.pg = navegador.new_context(locale="pt-BR").new_page()
        self.pg.clock.install()
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)))
        self.pg.route("**/*", self._responder)

    def _responder(self, rota):
        pedido, partes = rota.request, urlsplit(rota.request.url)
        corpo = pedido.post_data or ""
        campos = {k: v[0] for k, v in parse_qs(corpo).items()}
        if campos.get("acao") == "buscar":
            self.buscas.append(campos)
            destino = self.regra(campos)
            if destino == "segura":
                self.presas.append(rota)
                return
            if destino == "cai":
                rota.fulfill(status=503, body="")      # o código da tela quando o banco cai
                return
        self.entregar(rota, partes, corpo)

    def entregar(self, rota, partes=None, corpo=None):
        partes, corpo = partes or urlsplit(rota.request.url), rota.request.post_data or "" if corpo is None else corpo
        r = tela.tratar({"rawPath": partes.path, "rawQueryString": partes.query, "body": corpo, "requestContext": {"http": {"method": rota.request.method}},
                         "cookies": [f"{tela.COOKIE}={self.site.sessao}"]}, self.site.fonte, SEGREDO, BASE)
        if r["statusCode"] == 303:      # o navegador seguiria o endereço pela rede, fora do teste
            rota.fulfill(status=200, content_type="text/html", body=f"<p>vai para {r['headers']['location']}</p>")
            return
        dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
        rota.fulfill(status=r["statusCode"], headers=r["headers"], body=dados)

    def abrir(self, processo, mais=""):  # noqa: F811
        self.pg.goto(f"{RAIZ}{BASE}/compras-parecidas?processo={processo}&tipo={TR}{mais}")

    def passar(self, segundos):
        """Adianta o relógio de meio em meio segundo, com uma folga de verdade para as respostas chegarem."""
        for _ in range(int(segundos * 2)):
            self.pg.clock.run_for(500)
            self.pg.evaluate("() => new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = r; c.port2.postMessage(0); })")

    def procurar(self, texto):
        self.pg.fill("#cp-texto", texto)
        self.pg.click("form.procurar button")

    @property
    def cartoes(self):
        return self.pg.locator("#lista li.compra:visible").count()

    @property
    def esperando(self):
        return self.pg.locator("#carregando").is_visible()


@pytest.fixture
def pagina(navegador, site, monkeypatch, compras):  # noqa: F811
    p = Pagina(navegador, site, monkeypatch)
    site.juiz(compras["leite"])
    yield p
    assert [e for e in p.erros if e != "Transition was skipped"] == []      # a troca de página com movimento, que o goto do teste corta
    texto = p.pg.inner_text("body").lower()
    assert "de novo" not in texto.replace("procurar de novo", "") and "erro" not in texto.split()


def _so_palavras(campos):
    return campos.get("so_palavras") == "1"


def test_a_busca_que_volta_logo_nao_pede_as_palavras(pagina, processo):  # noqa: F811
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    pagina.passar(21)
    assert len(pagina.buscas) == 1 and not pagina.esperando and pagina.cartoes == 3 and pagina.pg.locator("#lista input:checked").count() == 1
    assert not pagina.pg.locator(".lista-antiga").is_visible()


def test_com_a_completa_parada_as_tres_pelas_palavras_entram_aos_20_segundos(pagina, processo):  # noqa: F811
    pagina.regra = lambda campos: "responde" if _so_palavras(campos) else "segura"
    pagina.abrir(processo)
    pagina.passar(11)
    assert [_so_palavras(b) for b in pagina.buscas] == [False] and pagina.esperando
    pagina.passar(7)
    assert [_so_palavras(b) for b in pagina.buscas] == [False, True] and pagina.esperando and pagina.cartoes == 0     # guardada, e a completa ainda pode vir
    assert "Só mais alguns segundos." in pagina.pg.inner_text("#carregando")
    pagina.passar(3)
    assert not pagina.esperando and pagina.cartoes == 3


def test_a_completa_que_chega_depois_dos_12_segundos_ganha_da_guardada(pagina, processo, compras):  # noqa: F811
    pagina.regra = lambda campos: "responde" if _so_palavras(campos) else "segura"
    pagina.abrir(processo)
    pagina.passar(15)
    pagina.site.juiz(compras["cha"])
    pagina.entregar(pagina.presas[0])
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    assert pagina.pg.locator("#lista input:checked").get_attribute("value") == compras["cha"] and not pagina.esperando
    pagina.passar(6)
    assert pagina.pg.locator("#lista input:checked").get_attribute("value") == compras["cha"] and len(pagina.buscas) == 2


def test_a_completa_que_cai_e_refeita_ate_os_20_segundos(pagina, processo):  # noqa: F811
    pagina.regra = lambda campos: "cai"
    pagina.abrir(processo)
    pagina.passar(18.5)
    assert len([b for b in pagina.buscas if not _so_palavras(b)]) >= 6 and any(map(_so_palavras, pagina.buscas)) and pagina.esperando
    pagina.regra = lambda campos: "segura" if _so_palavras(campos) else "responde"
    pagina.passar(1)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)


def test_sem_resposta_nenhuma_a_lista_antiga_diz_a_que_pedido_responde(pagina, processo):  # noqa: F811
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista input:checked")).to_have_count(1)
    antigas = _mostradas(pagina.pg.content())
    pagina.regra = lambda campos: "segura"
    pagina.procurar("reforma de praça")
    pagina.passar(19)
    assert pagina.esperando and pagina.cartoes == 0
    pagina.passar(2)
    assert not pagina.esperando and _mostradas(pagina.pg.content()) == antigas and pagina.pg.locator("#lista input:checked").count() == 0
    assert pagina.pg.inner_text(".lista-antiga") == "As compras abaixo respondem ao pedido “aquisição de café”." and pagina.pg.locator(".lista-antiga").is_visible()
    pagina.regra = lambda campos: "responde"                                # a busca seguinte troca a lista, e a frase some
    pagina.procurar("reforma de praça")
    playwright.expect(pagina.pg.locator(".lista-antiga")).to_have_text("As compras abaixo respondem ao pedido “reforma de praça”.")
    assert not pagina.pg.locator(".lista-antiga").is_visible() and pagina.cartoes >= 1


def test_a_busca_nova_encerra_a_anterior(pagina, processo, compras):  # noqa: F811
    pagina.regra = lambda campos: "segura" if "texto" in campos and "praça" not in campos["texto"] else "responde"
    pagina.abrir(processo)
    pagina.passar(5)
    pagina.site.juiz(None)
    pagina.procurar("reforma de praça")
    playwright.expect(pagina.pg.locator("#lista li.compra").first).to_be_visible()
    pagina.passar(21)
    assert _mostradas(pagina.pg.content())[0] == compras["obra"] and len(pagina.buscas) == 2 and not pagina.esperando


def test_trocar_mostra_as_mesmas_compras_sem_pedir_busca(pagina, processo):  # noqa: F811
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    antes = _mostradas(pagina.pg.content())
    pagina.pg.click("text=Continuar com a selecionada")
    playwright.expect(pagina.pg.locator("text=vai para")).to_be_visible()
    pagina.abrir(processo, "&trocar=1")
    assert _mostradas(pagina.pg.content()) == antes and pagina.cartoes == 3 and not pagina.esperando and len(pagina.buscas) == 1


def test_o_aviso_da_selecionada_some_quando_ela_deixa_de_ser_a_marcada(pagina, processo, compras):  # noqa: F811
    pagina.site.juiz(compras["obra"])                                       # a única sem termo de referência
    pagina.abrir(processo)
    aviso, cartao = pagina.pg.get_by_text("A compra selecionada não tem termo de referência."), "#lista input[value='{}']"
    playwright.expect(aviso).to_be_visible()
    pagina.pg.check(cartao.format(_mostradas(pagina.pg.content())[1]))
    assert not aviso.is_visible()
    pagina.pg.check(cartao.format(compras["obra"]))
    assert aviso.is_visible()
    pagina.regra = lambda campos: "segura"
    pagina.procurar("merenda")
    pagina.passar(21)
    assert pagina.pg.locator(".lista-antiga").is_visible() and not aviso.is_visible()
