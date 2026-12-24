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

from contato import compras_para_escolher as escolher
from contato import tela_compras_parecidas as parecidas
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
    """A página aberta. `regra(campos)` diz o que fazer com cada busca: "responde", "segura" (nunca volta) ou "cai" (502). `regra_de_fora` diz o mesmo
    da busca em outros órgãos."""

    def __init__(self, navegador, site, monkeypatch):  # noqa: F811
        self.site, self.buscas, self.regra, self.presas, self.erros = site, [], lambda campos: "responde", [], []
        self.regra_de_fora = lambda campos: "responde"
        self.pg = navegador.new_context(locale="pt-BR").new_page()
        self.pg.clock.install()
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)))
        self.pg.route("**/*", self._responder)

    def _responder(self, rota):
        pedido, partes = rota.request, urlsplit(rota.request.url)
        corpo = pedido.post_data or ""
        campos = {k: v[0] for k, v in parse_qs(corpo).items()}
        if campos.get("acao") in ("buscar", "de_fora"):
            if campos["acao"] == "buscar":
                self.buscas.append(campos)
            destino = (self.regra if campos["acao"] == "buscar" else self.regra_de_fora)(campos)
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


def test_trocar_volta_com_a_que_o_servidor_escolheu_marcada(pagina, processo):  # noqa: F811
    pagina.abrir(processo)
    marcada = pagina.pg.locator("#lista input:checked")
    playwright.expect(marcada).to_have_count(1)
    outra = _mostradas(pagina.pg.content())[1]
    assert marcada.get_attribute("value") != outra
    pagina.pg.check(f"#lista input[value='{outra}']")
    pagina.pg.click("text=Continuar com a selecionada")
    playwright.expect(pagina.pg.locator("text=vai para")).to_be_visible()
    pagina.abrir(processo, "&trocar=1")
    assert pagina.pg.locator("#lista input:checked").count() == 1 and marcada.get_attribute("value") == outra and len(pagina.buscas) == 1


def test_trocar_a_de_outro_orgao_e_continuar_sem_mexer_nao_troca_a_compra(pagina, processo):  # noqa: F811
    pagina.site.ligar_a_busca_de_fora()
    pagina.site.juiz(None)
    pagina.abrir(processo)
    fora = pagina.pg.locator("#de-fora li.compra")
    playwright.expect(fora).to_have_count(3)
    segunda = pagina.pg.locator("#de-fora input[name='escolha']").nth(1)
    chave = segunda.get_attribute("value")
    segunda.check()
    pagina.pg.click("#de-fora >> text=Continuar com a selecionada")
    playwright.expect(pagina.pg.locator("text=vai para")).to_be_visible()
    pagina.abrir(processo, "&trocar=1")
    playwright.expect(fora).to_have_count(3)
    assert [i.get_attribute("value") for i in pagina.pg.locator("#lista input:checked").all()] == [chave]
    assert "A sua escolha atual é “Aquisição de café de fora 2”" in pagina.pg.inner_text("main")
    pagina.pg.locator("form:has(#contagem-1) >> text=Continuar com a selecionada").click()      # nenhuma marcada em Contagem: o navegador não envia
    assert pagina.pg.locator("text=vai para").count() == 0
    pagina.pg.click("#de-fora >> text=Continuar com a selecionada")
    playwright.expect(pagina.pg.locator("text=vai para")).to_be_visible()
    pagina.abrir(processo)
    assert "Aquisição de café de fora 2" in pagina.pg.inner_text("main")


def _ultima(pagina):
    p = pagina.site.fonte.pedido_para_escolher(pagina.site.quem, pagina.processo, TR, None)
    return (p["estado"]["escolha"] or {}).get("chave_compra")


@pytest.fixture
def com_escolha(pagina, processo, usuarios, compras, con):  # noqa: F811
    """A página com a compra do terceiro cartão já escolhida, e a sugerida no primeiro."""
    pagina.site.quem, pagina.processo = usuarios["saude"], processo
    pagina.escolher = lambda chave: escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="contagem", chave_compra=chave, sugerida=compras["leite"],
                                                      mostradas=[compras["leite"], compras["cafe"], compras["cha"]], texto_buscado="café")
    pagina.escolher(compras["cha"])
    return pagina


@pytest.mark.parametrize("caso", ["foco_na_marcada", "clica_na_marcada", "clica_em_outra"])
def test_o_enter_manda_a_marcada_e_nao_a_do_primeiro_cartao(com_escolha, compras, processo, caso):  # noqa: F811
    com_escolha.abrir(processo, "&trocar=1")
    cartoes = com_escolha.pg.locator("#lista li.compra")
    playwright.expect(cartoes).to_have_count(3)
    if caso == "foco_na_marcada":
        com_escolha.pg.locator("#lista input:checked").focus()
    else:
        cartoes.nth(2 if caso == "clica_na_marcada" else 1).locator("label").click()
    com_escolha.pg.keyboard.press("Enter")
    playwright.expect(com_escolha.pg.locator("text=vai para")).to_be_visible()
    assert _ultima(com_escolha) == compras["cafe" if caso == "clica_em_outra" else "cha"]


def test_voltar_do_navegador_depois_de_continuar_com_esta_traz_a_compra_nova(com_escolha, compras, processo):  # noqa: F811
    com_escolha.abrir(processo, "&trocar=1")
    cartao = com_escolha.pg.locator("#lista li.compra").nth(1)
    cartao.locator("summary").click()
    cartao.locator("text=Continuar com esta").click()
    playwright.expect(com_escolha.pg.locator("text=vai para")).to_be_visible()
    assert _ultima(com_escolha) == compras["cafe"]
    com_escolha.pg.go_back()
    marcada = com_escolha.pg.locator("#lista input:checked")
    playwright.expect(marcada).to_have_count(1)
    com_escolha.pg.click("#lista >> text=Continuar com a selecionada")
    playwright.expect(com_escolha.pg.locator("text=vai para")).to_be_visible()
    assert _ultima(com_escolha) == compras["cafe"]


def test_procurar_de_novo_troca_a_frase_da_escolha_junto_com_a_lista(com_escolha, compras, processo, con):  # noqa: F811
    con.execute("UPDATE compra_publicada_do_orgao SET modalidade_nome = 'Pregão - Eletrônico' WHERE chave_origem = %s", (compras["cha"],))
    com_escolha.site.juiz(compras["cafe"])
    com_escolha.pg.goto(f"{RAIZ}{BASE}/compras-parecidas?processo={processo}&tipo=edital&trocar=1")
    frase = com_escolha.pg.get_by_text("A sua escolha atual é")
    playwright.expect(frase).to_be_visible()
    com_escolha.pg.select_option("#cp-forma", "dispensa")
    com_escolha.pg.click("form.procurar button")
    playwright.expect(com_escolha.pg.get_by_text("A compra escolhida não tem edital que sirva de modelo.")).to_be_visible()
    assert frase.count() == 0 and com_escolha.pg.locator("#lista input:checked").count() == 0


@pytest.mark.parametrize("fim", ["responde", "cai"])
def test_a_espera_dos_outros_orgaos_muda_de_frase_com_o_tempo(pagina, processo, fim):  # noqa: F811
    pagina.site.ligar_a_busca_de_fora()
    pagina.site.juiz(None)                                                  # sem parecida em Contagem, a busca de fora sai sozinha
    pagina.regra_de_fora = lambda campos: "segura"
    pagina.abrir(processo)
    espera, vistas = pagina.pg.locator("#de-fora .espera"), []
    playwright.expect(espera).to_be_visible()
    vistas.append(espera.inner_text())
    for _ in range(3):
        pagina.passar(5.5 if len(vistas) == 1 else 5)
        vistas.append(espera.inner_text())
    assert vistas == [f for _, f in parecidas.FRASES_DA_ESPERA_DE_FORA] and len(set(vistas)) == 4
    assert pagina.cartoes == 3 and pagina.pg.locator("#lista .br-message.danger").count() == 0      # as de Contagem ficam na tela enquanto isso
    if fim == "responde":
        pagina.entregar(pagina.presas[0])
        playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)
    else:                                                                   # sem resposta volta o botão, e a busca seguinte recomeça da primeira frase
        pagina.presas[0].fulfill(status=502, body="")
        playwright.expect(espera).to_be_hidden()
        pagina.pg.click("#de-fora button")
        assert espera.inner_text() == parecidas.ESPERA_DE_FORA
        pagina.passar(4)
        assert espera.inner_text() == parecidas.ESPERA_DE_FORA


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
