"""A espera da página das compras parecidas num navegador de verdade, sem janela (contato/tela_estatica/tela.js, 24/12/2026).

Entrada: a tela sobre o banco de teste e o Chromium do Playwright. Nada sai para a rede: cada pedido do navegador é respondido aqui, pela
própria tela, e o relógio da página é adiantado, para o teste não esperar 20 segundos.
O que acontece: o teste segura ou derruba o pedido completo, o pedido só pelas palavras, ou os dois, e lê o que a página mostra.
Saída: as 3 compras pelas palavras aos 20 s, a lista antiga com a frase do pedido dela, e nenhum aviso de erro.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
from __future__ import annotations

import base64
import os
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import compras_para_escolher as escolher
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from tests.test_compras_para_escolher import TR, _de_fora, _mostradas, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures da página
from tests.test_tela_do_piloto import BASE, SEGREDO

playwright = pytest.importorskip("playwright.sync_api")
RAIZ = "https://tela.invalid"
VARIAVEL_DO_NAVEGADOR = "CONTATO_TESTE_NAVEGADOR"      # chromium, webkit ou firefox


@pytest.fixture
def navegador():
    with playwright.sync_playwright() as p:
        try:
            aberto = getattr(p, os.environ.get(VARIAVEL_DO_NAVEGADOR, "chromium")).launch(headless=True)
        except playwright.Error as erro:
            pytest.skip(f"sem o navegador do Playwright: {str(erro)[:80]}")
        yield aberto
        aberto.close()


class Pagina:
    """A página aberta. `regra(campos)` diz o que fazer com cada busca: "responde", "segura" (nunca volta) ou "cai" (502). `regra_de_fora` diz o mesmo
    da busca em outros órgãos. `no_clique` diz se a página pedida já com a lista "responde" ou "nao_vem" (204: o navegador fica onde estava, com a
    espera na tela). `enderecos` guarda as páginas pedidas."""

    def __init__(self, navegador, site, monkeypatch):  # noqa: F811
        self.site, self.buscas, self.regra, self.presas, self.erros = site, [], lambda campos: "responde", [], []
        self.regra_de_fora, self.no_clique, self.enderecos = lambda campos: "responde", "responde", []
        self.pg = navegador.new_context(locale="pt-BR").new_page()
        self.pg.clock.install()
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)))
        self.pg.route("**/*", self._responder)

    def _responder(self, rota):
        pedido, partes = rota.request, urlsplit(rota.request.url)
        corpo = pedido.post_data or ""
        campos = {k: v[0] for k, v in parse_qs(corpo).items()}
        if pedido.method == "GET" and pedido.is_navigation_request():
            self.enderecos.append(partes.path.removeprefix(BASE) + (f"?{partes.query}" if partes.query else ""))
            if "lista=1" in partes.query and self.no_clique == "nao_vem":
                rota.fulfill(status=204)
                return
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
    pagina.site.documentos = {c["chave"]: True for c in pagina.site.resposta["resultado"]["compras"]}
    pagina.abrir(processo)
    pagina.passar(4)
    fora = pagina.pg.locator("#de-fora li.compra")
    playwright.expect(fora).to_have_count(3)
    segunda = pagina.pg.locator("#de-fora input[name='escolha']").nth(1)
    chave = segunda.get_attribute("value")
    segunda.check()
    pagina.pg.click("#de-fora >> text=Continuar com a selecionada")
    playwright.expect(pagina.pg.locator("text=vai para")).to_be_visible()
    pagina.abrir(processo, "&trocar=1")
    pagina.passar(4)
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
        com_escolha.pg.locator("#lista input:checked").focus()      # no Safari o clique marca a opção sem pôr o foco nela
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


# ---------- o clique em Compras parecidas, na página dos processos: a busca começa nele, num pedido só (24/12/2026)

@pytest.fixture
def nos_processos(pagina, processo):  # noqa: F811
    pagina.pg.goto(f"{RAIZ}{BASE}/processos")
    pagina.link, pagina.endereco = pagina.pg.get_by_role("link", name="Compras parecidas"), f"/compras-parecidas?processo={processo}"
    return pagina


def test_o_clique_mostra_a_espera_na_hora_e_a_frase_muda_com_o_tempo(nos_processos):
    nos_processos.no_clique = "nao_vem"
    nos_processos.link.click()
    pg, frase = nos_processos.pg, nos_processos.pg.locator("#conteudo .espera")
    assert pg.inner_text("#conteudo h1") == "Compras parecidas" and frase.inner_text() == parecidas.FRASES_DA_ESPERA[0][1]
    assert pg.locator("table").count() == 0 and pg.evaluate("document.activeElement.id") == "conteudo"      # o leitor de tela segue para a espera
    vistas = [frase.inner_text()]
    for segundos in (5.5, 5, 5):
        nos_processos.passar(segundos)
        vistas.append(frase.inner_text())
    assert vistas == [f for _, f in parecidas.FRASES_DA_ESPERA] and nos_processos.enderecos == ["/processos", nos_processos.endereco + "&lista=1"]


def test_a_pagina_do_clique_chega_com_a_lista_num_pedido_so(nos_processos, compras):  # noqa: F811
    nos_processos.link.click()
    pg = nos_processos.pg
    playwright.expect(pg.locator("#lista li.compra")).to_have_count(3)
    nos_processos.passar(21)
    assert nos_processos.buscas == [] and not nos_processos.esperando and pg.locator("#lista input:checked").get_attribute("value") == compras["leite"]
    assert nos_processos.enderecos == ["/processos", nos_processos.endereco + "&lista=1"]
    assert pg.url == f"{RAIZ}{BASE}{nos_processos.endereco}"                 # o endereço fica limpo, e recarregar abre a página na hora, com a espera
    pg.reload()
    playwright.expect(pg.locator("#lista li.compra")).to_have_count(3)
    assert nos_processos.enderecos[2:] == [nos_processos.endereco] and len(nos_processos.buscas) == 1


def test_a_busca_do_clique_que_nao_acabou_segue_na_pagina_descontando_o_que_ja_esperou(nos_processos, monkeypatch):
    """O servidor desiste aos 5 s e devolve a página com a espera. A frase é a dos 5 s, o pedido só pelas palavras sai aos 12 s do clique, e a lista dele
    entra aos 20."""
    por_vir = parecidas._Pagina.lista_por_vir
    monkeypatch.setattr(parecidas._Pagina, "lista_por_vir", lambda pg, ja=0.0: por_vir(pg, 5.0 if ja else 0.0))
    listar = nos_processos.site.fonte.tres_compras

    def busca(*a, **k):
        if "adiantada" in k and not nos_processos.buscas:      # a do clique
            raise TimeoutError
        return listar(*a, **k)
    monkeypatch.setattr(nos_processos.site.fonte, "tres_compras", busca)
    nos_processos.regra = lambda campos: "responde" if _so_palavras(campos) else "segura"
    nos_processos.link.click()
    frase = nos_processos.pg.locator("#carregando .espera")
    playwright.expect(frase).to_have_text(parecidas.FRASES_DA_ESPERA[1][1])
    nos_processos.passar(5.5)
    assert [_so_palavras(b) for b in nos_processos.buscas] == [False] and frase.inner_text() == parecidas.FRASES_DA_ESPERA[2][1]
    nos_processos.passar(2)
    assert [_so_palavras(b) for b in nos_processos.buscas] == [False, True] and nos_processos.esperando
    nos_processos.passar(8)
    assert not nos_processos.esperando and nos_processos.cartoes == 3


@pytest.mark.parametrize("tecla", ["ControlOrMeta", "Shift"])
def test_abrir_em_outra_aba_ou_janela_segue_pelo_endereco_comum(nos_processos, tecla):
    nos_processos.pg.evaluate("window.addEventListener('click', function (e) { window.travou = e.defaultPrevented; e.preventDefault(); })")
    nos_processos.link.click(modifiers=[tecla])
    assert nos_processos.pg.evaluate("window.travou") is False and nos_processos.pg.locator("table").count() == 1
    assert nos_processos.link.get_attribute("href").endswith(nos_processos.endereco)


@pytest.mark.parametrize("como", ["voltou_para_ca", "a_pagina_nao_veio"])
def test_a_tabela_dos_processos_volta_quando_a_espera_nao_serve_mais(nos_processos, como):
    nos_processos.no_clique = "nao_vem"
    nos_processos.link.click()
    nos_processos.passar(1)
    assert nos_processos.pg.locator("table").count() == 0
    if como == "voltou_para_ca":                 # o Voltar do navegador traz a página como ela estava, guardada na memória
        nos_processos.pg.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
    else:
        nos_processos.passar(30)
    assert nos_processos.link.is_visible() and nos_processos.pg.inner_text("#conteudo h1") == "Processos de compra"
    nos_processos.no_clique = "responde"
    nos_processos.link.click()                   # e o clique seguinte funciona como o primeiro
    playwright.expect(nos_processos.pg.locator("#lista li.compra")).to_have_count(3)


def test_quem_volta_a_mexer_na_pagina_abre_o_caminho_antes_do_clique(nos_processos):
    """Um pedido leve no primeiro movimento depois de 20 s, e não um por movimento."""
    leves, pg = [], nos_processos.pg
    pg.on("request", lambda r: leves.append(r.url) if r.url.endswith("/no-ar") else None)
    pg.mouse.move(300, 300)
    assert leves == []                           # a página acabou de abrir, e o caminho está aberto
    for vez in (1, 2):
        nos_processos.passar(21)
        for x in (320, 340, 360):
            pg.mouse.move(x, 300)
        pg.keyboard.press("Tab")
        nos_processos.passar(0.5)
        assert leves == [f"{RAIZ}{BASE}/no-ar"] * vez


def test_quem_ja_escolheu_ve_a_escolha_no_clique(nos_processos):
    nos_processos.link.click()
    nos_processos.pg.click("text=Seguir sem modelo")
    playwright.expect(nos_processos.pg.locator("text=vai para")).to_be_visible()
    nos_processos.pg.goto(f"{RAIZ}{BASE}/processos")
    nos_processos.link.click()
    playwright.expect(nos_processos.pg.get_by_role("link", name="Trocar")).to_be_visible()
    assert nos_processos.buscas == [] and nos_processos.cartoes == 0 and "lista=1" not in nos_processos.pg.url


# ---------- o documento das compras de outros órgãos ----------

A, B, C, D, E = (c["chave"] for c in _de_fora(*((n, "igual", None, {}) for n in range(1, 6))))
VENDO, TEM, NAO_TEM = "Vendo se tem termo de referência", "Com termo de referência que serve de modelo", "Sem termo de referência que sirva de modelo"
NAO_DEU = "Não deu para ver se tem termo de referência"


@pytest.fixture
def de_fora(pagina, processo, con):  # noqa: F811
    """A página enquanto o sistema abre o documento de 5 compras de fora iguais ao pedido. Ele ainda não abriu nenhuma, e por isso os cartões não apareceram."""
    site, pagina.con = pagina.site, con  # noqa: F811
    site.ligar_a_busca_de_fora()
    site.juiz(None)
    site.documentos = {}
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": _de_fora((1, "igual", None, {"escolhida_pelo_juiz": True}), (2, "igual", None, {}), (3, "igual", None, {})),
                                               "reserva": _de_fora((4, "igual", None, {}), (5, "igual", None, {}))}}
    pagina.abrir(processo)
    pagina.passar(2.5)
    assert _na_tela(pagina) == [] and pagina.pg.locator("#de-fora .espera").is_visible() and len(site.adiantados) == 1
    return pagina


def _na_tela(pagina):
    """Os cartões de fora à vista: (chave, marcada, a etiqueta do documento)."""
    return pagina.pg.evaluate("""() => { const vista = e => e.offsetParent && getComputedStyle(e).visibility === 'visible';
        return [...document.querySelectorAll('#de-fora li.compra')].filter(vista).map(c => [c.querySelector('input').value, c.querySelector('input').checked,
            [...c.querySelectorAll('[data-quando]')].filter(vista).map(e => e.innerText.trim()).join(' | ')]); }""")


def _sinal(pagina):
    """A frase do alto da lista de fora."""
    return " ".join(pagina.pg.evaluate("""() => [...document.querySelectorAll('#de-fora [data-sinal] > *')].filter(e => getComputedStyle(e).visibility === 'visible')
        .map(e => e.innerText.trim()).join(' | ')""").split())


def _mexeu(antes, depois):
    """O que mudou de lugar ou de tamanho na página, com 1 ponto de folga para o arredondamento."""
    return [(a, b) for a, b in zip(antes, depois, strict=True) if a[0] != b[0] or abs(a[1] - b[1]) > 1 or abs(a[2] - b[2]) > 1]


def _lugares(pagina):
    """Onde está cada cartão e cada botão da página: o que a pessoa pode estar para clicar. O movimento de entrada da página já acabou."""
    pagina.pg.evaluate("() => document.getAnimations().forEach(a => a.finish())")
    return pagina.pg.evaluate("() => [...document.querySelectorAll('li.compra, button, summary')].filter(e => e.offsetParent && !e.closest('[data-sinal]')).map(e => { const r = e.getBoundingClientRect(); "
                              "return [e.innerText.slice(0, 40), Math.round(r.top), Math.round(r.height)]; })")


def _gravada(pagina):
    pagina.pg.click("#de-fora >> text=Continuar com a selecionada")
    pagina.pg.wait_for_selector("text=vai para")
    return pagina.con.execute("SELECT chave_compra, sugerida, mostradas FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()


CONFERINDO, UMA, VARIAS = parecidas.CONFERINDO, parecidas.ACHOU_UMA.format("termo de referência"), parecidas.ACHOU_VARIAS
NENHUMA = "Nenhuma destas compras tem termo de referência que sirva de modelo."


def test_os_cartoes_de_fora_aparecem_quando_se_acha_a_primeira_que_tem_e_depois_nada_muda_de_lugar(de_fora):
    """25/12/2026: em 22 de 24 cliques o cartão trocava de lugar debaixo do mouse. A página espera, com as frases de sempre, e os cartões já nascem na ordem."""
    assert "Um momento" in de_fora.pg.inner_text("#de-fora .espera") and de_fora.pg.locator("section >> text=As mais próximas em Contagem").is_visible()      # Contagem não espera
    de_fora.site.documentos = {A: False}
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == []
    de_fora.site.documentos = {A: False, B: True}
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == [[B, True, TEM], [C, False, VENDO], [D, False, VENDO]] and _sinal(de_fora) == CONFERINDO      # a que já se sabe que não tem ficou atrás
    antes = _lugares(de_fora)
    de_fora.site.documentos = {A: False, B: True, C: False, D: True, E: True}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[B, True, TEM], [C, False, NAO_TEM], [D, False, TEM]] and _mexeu(antes, _lugares(de_fora)) == []
    assert _sinal(de_fora) == f"{UMA} Mostrar na lista"
    perguntas = len(de_fora.site.pedidos)
    de_fora.passar(10)
    assert len(de_fora.site.pedidos) == perguntas                                                # de todas já se sabe: a página para de perguntar
    de_fora.pg.click("text=Mostrar na lista")                                                    # só a pessoa muda a lista
    assert _na_tela(de_fora) == [[B, True, TEM], [D, False, TEM], [E, False, TEM]] and _sinal(de_fora) == ""
    assert de_fora.pg.evaluate("() => [document.activeElement.value, document.activeElement.checked]") == [E, False]
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"], linha["mostradas"]) == (B, B, [B, D, E])


def test_no_teto_de_20_segundos_os_cartoes_aparecem_na_ordem_do_momento(de_fora):
    """Ramon, 23/12/2026, 15:45:45: "teto de 20 segundos com múltiplos avisos"."""
    frases = set()
    for segundo in range(4, 20, 2):
        de_fora.site.documentos = {A: False, B: False} if segundo > 12 else {}
        de_fora.passar(2)
        frases.add(de_fora.pg.inner_text("#de-fora .espera"))
    assert len(frases) >= 3 and _na_tela(de_fora) == []                                          # 18,5 s
    de_fora.passar(3)
    assert _na_tela(de_fora) == [[C, True, VENDO], [D, False, VENDO], [E, False, VENDO]]         # as que ainda podem ter vêm antes das que não têm
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: False}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[C, True, NAO_TEM], [D, False, TEM], [E, False, NAO_TEM]] and _sinal(de_fora) == ""     # a marca não muda sem o clique da pessoa


def test_o_clique_na_compra_que_ja_vem_selecionada_e_escolha_da_pessoa(de_fora):
    """No motor do Safari esse clique não mudava nada na opção nem dava o foco, e a página trocava a seleção depois dele."""
    de_fora.passar(19)
    assert [m for _, m, _ in _na_tela(de_fora)] == [True, False, False]
    de_fora.pg.locator("#de-fora li.compra label").first.click()
    de_fora.pg.mouse.click(5, 5)                                                                 # e depois ela clica num lugar vazio da página
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: True}
    de_fora.passar(3.5)
    assert _sinal(de_fora) == f"{VARIAS.format('termo de referência', n=2)} Mostrar na lista"
    de_fora.pg.click("text=Mostrar na lista")
    assert _na_tela(de_fora) == [[D, False, TEM], [E, False, TEM], [A, True, NAO_TEM]]           # nem o pedido dela tira a que ela escolheu
    assert _gravada(de_fora)["chave_compra"] == A


def test_quem_nao_escolheu_e_pede_as_que_o_sistema_achou_ganha_a_primeira_selecionada(de_fora):
    de_fora.passar(19)
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: False}
    de_fora.passar(3.5)
    assert [m for _, m, _ in _na_tela(de_fora)] == [True, False, False]
    de_fora.pg.click("text=Mostrar na lista")
    assert _na_tela(de_fora) == [[D, True, TEM], [A, False, NAO_TEM], [B, False, NAO_TEM]]
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"], linha["mostradas"]) == (D, D, [D, A, B])


@pytest.mark.parametrize("largura", [1366, 390])
@pytest.mark.parametrize("documentos", [{A: False}, {B: True}, {A: False, B: True, C: False, D: True, E: True}, dict.fromkeys((A, B, C, D, E), False)])
def test_o_mouse_parado_num_cartao_clica_nele_depois_que_a_resposta_chega(de_fora, largura, documentos):
    """O ensaio da conferência do pacote: o mouse já está em cima, a resposta chega, e a pessoa clica no mesmo ponto."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 900})
    de_fora.passar(19)
    antes = _lugares(de_fora)
    for n, chave in enumerate((A, B, C)):
        rotulo = de_fora.pg.locator("#de-fora li.compra:visible label").nth(n)
        rotulo.scroll_into_view_if_needed()
        caixa = rotulo.bounding_box()
        x, y = caixa["x"] + 40, caixa["y"] + caixa["height"] / 2
        de_fora.pg.mouse.move(x, y)
        de_fora.site.documentos = documentos
        de_fora.passar(3.5)
        de_fora.pg.mouse.click(x, y)
        assert [k for k, m, _ in _na_tela(de_fora) if m] == [chave]
    de_fora.pg.evaluate("() => window.scrollTo(0, 0)")
    assert _mexeu(antes, _lugares(de_fora)) == []


def test_os_cartoes_de_fora_que_chegam_nao_empurram_o_de_contagem_que_esta_debaixo_do_mouse(de_fora):
    """Eles entram acima dos de Contagem, que a pessoa já podia estar lendo."""
    de_fora.pg.set_viewport_size({"width": 1366, "height": 700})
    contagem = de_fora.pg.locator("section:has(#h-perto) li.compra")
    contagem.nth(1).scroll_into_view_if_needed()
    caixa = contagem.nth(1).locator("label").bounding_box()
    x, y = caixa["x"] + 40, caixa["y"] + caixa["height"] / 2
    de_fora.pg.mouse.move(x, y)
    de_fora.site.documentos = {A: True}
    de_fora.passar(2.5)
    assert len(_na_tela(de_fora)) == 3 and abs(contagem.nth(1).locator("label").bounding_box()["y"] - caixa["y"]) < 2
    de_fora.pg.mouse.click(x, y)
    assert contagem.nth(1).locator("input").is_checked()


def test_a_parecida_que_tem_o_documento_espera_as_iguais(de_fora, processo):  # noqa: F811
    """Ela só vem na frente quando já se sabe que nenhuma igual o tem, e nunca vem selecionada."""
    de_fora.site.resposta["resultado"].update(compras=_de_fora((1, "igual", None, {}), (2, "parecida", None, {}), (3, "nenhuma", None, {})), reserva=[])
    de_fora.abrir(processo)
    de_fora.site.documentos = {B: True, C: True}
    de_fora.passar(4)
    assert _na_tela(de_fora) == []
    de_fora.site.documentos = {A: False, B: True, C: True}
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == [[B, False, TEM], [A, False, NAO_TEM], [C, False, TEM]] and _sinal(de_fora) == ""


def test_as_que_nao_tem_relacao_aparecem_logo(de_fora, processo):  # noqa: F811
    """Quando o modelo também recusa as de fora, elas só ilustram o aviso, e o documento delas não muda a ordem."""
    de_fora.site.resposta["resultado"] = {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": _de_fora(*((n, "nenhuma", None, {}) for n in (1, 2, 3)))}
    de_fora.abrir(processo)
    de_fora.passar(1)
    assert _na_tela(de_fora) == [[A, False, VENDO], [B, False, VENDO], [C, False, VENDO]] and "só as mais próximas" in de_fora.pg.inner_text("#de-fora")


def test_a_que_uma_consulta_anterior_ja_abriu_aparece_sem_espera(de_fora, processo):  # noqa: F811
    de_fora.site.resposta["resultado"].update(compras=_de_fora((1, "igual", True, {"escolhida_pelo_juiz": True}), (2, "igual", None, {}), (3, "igual", False, {})), reserva=[])
    de_fora.abrir(processo)
    de_fora.passar(1)
    assert _na_tela(de_fora) == [[A, True, TEM], [B, False, VENDO], [C, False, NAO_TEM]]


def test_a_que_o_portal_recusou_nao_segura_as_outras(de_fora):
    """25/12/2026: a recusada diz que não deu para ver, sem dizer que não tem o documento."""
    de_fora.site.documentos, de_fora.site.falharam = {B: True}, [A]
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == [[B, True, TEM], [C, False, VENDO], [D, False, VENDO]]
    de_fora.site.falharam = [A, C]
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[B, True, TEM], [C, False, NAO_DEU], [D, False, VENDO]]


def test_com_todas_recusadas_a_pagina_nao_espera_nem_diz_que_nenhuma_tem(de_fora):
    de_fora.site.falharam = [A, B, C, D, E]
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == [[A, True, NAO_DEU], [B, False, NAO_DEU], [C, False, NAO_DEU]] and _sinal(de_fora) == ""


def test_quando_nenhuma_tem_o_documento_a_pagina_diz(de_fora):
    de_fora.site.documentos = dict.fromkeys((A, B, C, D, E), False)
    de_fora.passar(2.5)
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, False, NAO_TEM], [C, False, NAO_TEM]] and _sinal(de_fora) == NENHUMA


@pytest.mark.parametrize("largura", [1366, 390, 320])
def test_as_etiquetas_cabem_no_cartao_em_qualquer_largura(de_fora, largura):
    """No celular, "Sem termo de referência que sirva de modelo" passava da borda do cartão e empurrava a página para o lado."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 800})
    for documentos in ({A: True}, {A: True, B: False, C: False, D: True, E: True}):
        de_fora.site.documentos = documentos
        de_fora.passar(3.5)
        assert len(_na_tela(de_fora)) == 3
        fora = de_fora.pg.evaluate("""() => [...document.querySelectorAll('.compra .br-tag, [data-sinal] > *')].filter(e => e.offsetParent).filter(e => {
            const dono = e.closest('.compra, [data-sinal]').getBoundingClientRect(), dela = e.getBoundingClientRect(); return dela.right > dono.right + 1 || dela.left < dono.left - 1; }).map(e => e.innerText)""")
        assert fora == [] and de_fora.pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_sem_saber_em_dois_minutos_e_meio_a_etiqueta_diz_que_nao_deu(de_fora):
    """O portal não respondeu: a página não fala em erro, e a selecionada continua."""
    de_fora.passar(150)
    assert _na_tela(de_fora) == [[A, True, NAO_DEU], [B, False, NAO_DEU], [C, False, NAO_DEU]] and _sinal(de_fora) == ""


def test_quem_escolheu_antes_de_se_saber_ve_o_documento_na_pagina_da_escolha(de_fora, processo):  # noqa: F811
    de_fora.passar(19)
    assert _gravada(de_fora)["chave_compra"] == A
    de_fora.abrir(processo)
    etiquetas = lambda: de_fora.pg.evaluate("() => [...document.querySelectorAll('[data-documento] [data-quando]')].filter(e => getComputedStyle(e).visibility === 'visible').map(e => e.innerText.trim())")  # noqa: E731
    assert etiquetas() == [VENDO]
    de_fora.site.documentos = {A: False}
    de_fora.passar(3.5)
    assert etiquetas() == [NAO_TEM]
