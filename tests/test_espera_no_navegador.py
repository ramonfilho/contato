"""A espera da página das compras parecidas num navegador de verdade, sem janela (contato/tela_estatica/tela.js, 24/12/2026).

Entrada: a tela sobre o banco de teste e o Chromium do Playwright. Nada sai para a rede: cada pedido do navegador é respondido aqui, pela
própria tela, e o relógio da página é adiantado, para o teste não esperar 20 segundos.
O que acontece: o teste segura ou derruba o pedido completo, o pedido só pelas palavras, ou os dois, e lê o que a página mostra.
Saída: as 3 compras pelas palavras aos 20 s, a lista antiga com a frase do pedido dela, e nenhum aviso de erro.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
from __future__ import annotations

import base64
import os
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from contato import compras_para_escolher as escolher
from contato import nuvem, tela_do_documento
from contato import fornecedores_na_tela as fornecedores
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from tests.test_complemento_pela_tela import _campos
from tests.test_compras_para_escolher import TR, _de_fora, _mostradas, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures da página
from tests.test_tela_do_piloto import BASE, SEGREDO

playwright = pytest.importorskip("playwright.sync_api")
RAIZ = "https://tela.invalid"
VARIAVEL_DO_NAVEGADOR = "CONTATO_TESTE_NAVEGADOR"      # chromium, webkit ou firefox
# Marca cada pergunta que a página faz ao servidor com um número, e guarda as que ela ainda não leu. O teste olha essa lista antes de adiantar o relógio.
PERGUNTAS_ABERTAS = """(() => {
  const buscar = window.fetch, abertas = window.perguntasAbertas = new Set();
  window.umPasso = () => new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = r; c.port2.postMessage(0); });
  window.fetch = (onde, como) => {
    const numero = String(Math.random()), cabecalhos = new Headers(como && como.headers);
    cabecalhos.set('x-pergunta', numero);
    abertas.add(numero);
    const resposta = buscar(onde, { ...como, headers: cabecalhos });
    resposta.then(r => r.clone().text()).catch(() => {}).then(umPasso).then(umPasso).then(() => abertas.delete(numero));
    return resposta;
  };
})()"""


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
    da busca em outros órgãos, e `outras`, das outras perguntas, pela ação ("conferir", "relacoes"). `acoes` guarda a ordem das perguntas. `no_clique` diz se a página pedida já com a lista "responde" ou "nao_vem" (204: o navegador fica onde estava, com a
    espera na tela). `enderecos` guarda as páginas pedidas."""

    def __init__(self, navegador, site, monkeypatch):  # noqa: F811
        self.site, self.buscas, self.regra, self.presas, self.erros = site, [], lambda campos: "responde", [], []
        self.regra_de_fora, self.no_clique, self.enderecos = lambda campos: "responde", "responde", []
        self.outras, self.acoes = {}, []
        self.pg = navegador.new_context(locale="pt-BR").new_page()
        self.pg.clock.install()
        self.pg.add_init_script(PERGUNTAS_ABERTAS)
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
        regra = {"buscar": self.regra, "de_fora": self.regra_de_fora, **self.outras}.get(campos.get("acao"))
        self.acoes += [campos["acao"]] if "acao" in campos else []
        if regra:
            if campos["acao"] == "buscar":
                self.buscas.append(campos)
            destino = regra(campos)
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
            rota.fulfill(status=200, content_type="text/html", body=f"<style>@view-transition{{navigation:auto}}</style><p>vai para {r['headers']['location']}</p>")      # com a regra da troca de página, como toda tela do sistema
            return
        dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
        rota.fulfill(status=r["statusCode"], headers=r["headers"], body=dados)

    def abrir(self, processo, mais=""):  # noqa: F811
        self.pg.goto(f"{RAIZ}{BASE}/compras-parecidas?processo={processo}&tipo={TR}{mais}")

    def passar(self, segundos):
        """Adianta o relógio da página de meio em meio segundo, e só depois de ela ler o que tinha perguntado. O relógio fica parado enquanto isso: antes, o tempo que a máquina do
        GitHub gastava entre um passo e outro contava como tempo da página, e a mesma página passava ou falhava conforme a máquina (27/12/2026)."""
        fim = self._agora() + int(segundos * 1000)
        self.parar()
        self._ler_as_respostas()
        while (falta := fim - self._agora()) > 0:
            self.pg.clock.run_for(min(500, falta))
            self._ler_as_respostas()
        self.pg.clock.resume()

    def parar(self):
        """O relógio da página fica parado até o próximo `passar`. Quem o para antes do clique tira da conta o tempo que a máquina leva para a página abrir."""
        for folga in (100, 400, 1500):
            try:
                return self.pg.clock.pause_at((self._agora() + folga) / 1000)
            except playwright.Error:      # a máquina levou mais do que a folga para responder, e o relógio já tinha passado do ponto
                continue

    def _agora(self):
        return self.pg.evaluate("Date.now()")

    def _ler_as_respostas(self):
        """Espera a página ler as respostas que estão a caminho. A que o teste segura fica de fora."""
        for _ in range(1500):
            abertas = set(self.pg.evaluate("async () => { await umPasso(); return [...perguntasAbertas]; }"))
            if not abertas - {rota.request.headers.get("x-pergunta") for rota in self.presas}:
                return
            self.pg.wait_for_timeout(2)
        raise AssertionError("a página perguntou, e a resposta não chegou")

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
    assert p.erros == []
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


def _recado(pagina):
    """A frase no alto da lista sobre a busca que não respondeu em 20 segundos."""
    return pagina.pg.eval_on_selector_all("#lista .recado-da-busca", "l => l.map(e => e.textContent).join(' ')")


@pytest.mark.parametrize("caso", ["a pessoa espera", "a pessoa já marcou uma", "não responde mais"])
def test_sem_resposta_em_20_segundos_o_botao_acende_e_o_sistema_segue_procurando_sozinho(pagina, processo, caso):  # noqa: F811
    """27/12/2026: o Procurar de novo ficava apagado depois da busca que não voltou, e a pessoa só saía dali mudando o texto."""
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator("#lista input:checked")).to_have_count(1)
    pagina.regra = lambda campos: "segura"
    pagina.procurar("reforma de praça")
    pagina.passar(19)
    assert pagina.pg.locator("form.procurar button").is_disabled() and _recado(pagina) == ""
    antes = len(pagina.buscas)
    pagina.passar(2)
    botao = pagina.pg.locator("form.procurar button")
    assert botao.is_enabled() and not pagina.esperando and len(pagina.buscas) == antes + 1 and _recado(pagina) == parecidas.CONTINUA_PROCURANDO
    if caso == "não responde mais":
        pagina.passar(21)
        assert _recado(pagina) == f"{parecidas.PAROU_DE_PROCURAR} {parecidas.SEGUE_COM_A_LISTA}" and botao.is_enabled() and not pagina.esperando
        return
    if caso == "a pessoa já marcou uma":
        pagina.pg.locator("#lista li.compra label").nth(1).click()
    pagina.entregar(pagina.presas[-1])
    if caso == "a pessoa espera":
        playwright.expect(pagina.pg.locator(".lista-antiga")).to_have_text("As compras abaixo respondem ao pedido “reforma de praça”.")
        playwright.expect(pagina.pg.locator(".ui-aviso")).to_contain_text(parecidas.CHEGOU_DEPOIS)
        assert _recado(pagina) == "" and pagina.cartoes >= 1 and botao.is_disabled()
        return
    ver = pagina.pg.get_by_role("button", name=parecidas.VER_AS_QUE_CHEGARAM)      # a lista em que ela está mexendo não some, e o botão traz a nova
    playwright.expect(ver).to_be_visible()
    assert _recado(pagina) == parecidas.CHEGOU_DEPOIS + parecidas.VER_AS_QUE_CHEGARAM
    assert pagina.pg.locator("#lista input:checked").count() == 1 and pagina.pg.locator(".lista-antiga").inner_text().endswith("“aquisição de café”.")
    ver.click()
    playwright.expect(pagina.pg.locator(".lista-antiga")).to_have_text("As compras abaixo respondem ao pedido “reforma de praça”.")
    assert _recado(pagina) == ""


def test_a_primeira_lista_que_nao_veio_em_20_segundos_entra_sozinha_quando_a_busca_responde(pagina, processo):  # noqa: F811
    pagina.regra = lambda campos: "segura"
    pagina.abrir(processo)
    pagina.passar(21)
    assert not pagina.esperando and pagina.pg.get_by_role("button", name="Procurar compras parecidas").is_enabled() and _recado(pagina) == parecidas.CONTINUA_PROCURANDO
    pagina.entregar(pagina.presas[-1])
    playwright.expect(pagina.pg.locator("#lista li.compra")).to_have_count(3)
    assert _recado(pagina) == ""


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


@pytest.mark.parametrize("mais", ["", "&trocar=1"], ids=["na_lista", "no_trocar"])
def test_continuar_com_esta_fica_ao_lado_de_abrir_esta_compra(com_escolha, compras, processo, mais, con):  # noqa: F811
    """Ramon, 26/12/2026: "eu poderia ter ao lado também botão de continuar com esta, em vez de ter que abrir para continuar"."""
    if not mais:
        con.execute("DELETE FROM escolha_da_compra_parecida")
    com_escolha.abrir(processo, mais)
    cartoes = com_escolha.pg.locator("#lista li.compra")
    playwright.expect(cartoes).to_have_count(3)
    centro = lambda onde: (lambda c: c["y"] + c["height"] / 2)(onde.bounding_box())  # noqa: E731
    for cartao in cartoes.all():
        abrir, seguir = cartao.locator("summary"), cartao.get_by_role("button", name="Continuar com esta")
        assert seguir.is_visible() and seguir.bounding_box()["x"] > abrir.bounding_box()["x"] + abrir.bounding_box()["width"] and abs(centro(abrir) - centro(seguir)) < 2
    segundo = cartoes.nth(1)
    chave = segundo.locator("input").get_attribute("value")
    segundo.locator("summary").click()                                                   # aberta, o botão vai para o fim dela, e continua um só
    assert centro(segundo.get_by_role("button", name="Continuar com esta")) > centro(segundo.locator(".aberta")) and segundo.locator("[name=seguir_com]").count() == 1
    segundo.locator("summary").click()
    segundo.get_by_role("button", name="Continuar com esta").click()
    playwright.expect(com_escolha.pg.locator("text=vai para")).to_be_visible()
    assert _ultima(com_escolha) == chave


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
    espera, vistas = pagina.pg.locator("#de-fora .espera span:not(.ui-conta)"), []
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
    else:                                                                   # depois de insistir sozinho volta o botão, e a busca seguinte recomeça da primeira frase
        pagina.regra_de_fora = lambda campos: "cai"
        pagina.presas[0].fulfill(status=502, body="")
        pagina.passar(5)
        playwright.expect(espera).to_be_hidden()
        pagina.regra_de_fora = lambda campos: "segura"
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


# ---------- o clique em Trocar o modelo, na página da compra: a busca começa nele, num pedido só (24/12/2026)

@pytest.fixture
def nos_processos(pagina, processo, usuarios, compras, monkeypatch):  # noqa: F811
    """A página da compra com o pedido confirmado (27/12/2026): o sistema não achou compra igual, escreve o estudo sem modelo, e quem quer um modelo clica em Trocar o modelo. A busca corre nesse clique."""
    pagina.site.juiz(None)
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DO_REDATOR, "o-redator")
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento: None)
    pagina.site.quem = usuarios["saude"]

    def pede(metodo, consulta="", campos=None):
        return tela.tratar({"rawPath": f"{BASE}/completar", "rawQueryString": consulta, "body": urlencode(campos or {}), "cookies": [f"{tela.COOKIE}={pagina.site.sessao}"],
                            "requestContext": {"http": {"method": metodo}}}, pagina.site.fonte, SEGREDO, BASE)
    campos = _campos(pede("GET", f"processo={processo}")["body"])
    r = pede("POST", campos={**campos, "token": tela.token_do_formulario(SEGREDO, pagina.site.sessao), "processo": processo, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"})
    assert r["statusCode"] == 303, r["statusCode"]
    pagina.site.juiz(compras["leite"])
    pagina.pg.goto(f"{RAIZ}{BASE}/compra?processo={processo}")
    pagina.link, pagina.endereco = pagina.pg.get_by_role("link", name="Trocar o modelo"), f"/compras-parecidas?processo={processo}&tipo=estudo_tecnico&de=compra&trocar=1"
    pagina.da_compra = f"/compra?processo={processo}"
    return pagina


def test_o_clique_mostra_a_espera_na_hora_e_a_frase_muda_com_o_tempo(nos_processos):
    nos_processos.no_clique = "nao_vem"
    nos_processos.link.click()
    pg, frase = nos_processos.pg, nos_processos.pg.locator("#conteudo .espera span:not(.ui-conta)")
    assert pg.inner_text("#conteudo h1") == "Compras parecidas" and frase.inner_text() == parecidas.FRASES_DA_ESPERA[0][1]
    assert pg.locator("table").count() == 0 and pg.evaluate("document.activeElement.id") == "conteudo"      # o leitor de tela segue para a espera
    vistas = [frase.inner_text()]
    for segundos in (5.5, 5, 5):
        nos_processos.passar(segundos)
        vistas.append(frase.inner_text())
    assert vistas == [f for _, f in parecidas.FRASES_DA_ESPERA] and nos_processos.enderecos == [nos_processos.da_compra, nos_processos.endereco + "&lista=1"]


def test_a_pagina_do_clique_chega_com_a_lista_num_pedido_so(nos_processos, compras):  # noqa: F811
    nos_processos.link.click()
    pg = nos_processos.pg
    playwright.expect(pg.locator("#lista li.compra")).to_have_count(3)
    nos_processos.passar(21)
    # nada vem marcado: o que vale agora é "sem modelo", e trocar é escolha da pessoa
    assert nos_processos.buscas == [] and not nos_processos.esperando and pg.locator("#lista input:checked").count() == 0
    assert nos_processos.enderecos == [nos_processos.da_compra, nos_processos.endereco + "&lista=1"]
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
    nos_processos.parar()                        # a página abre com 5 s contados, e o tempo que a máquina leva até a conferência não pode entrar nos 5,5 s seguintes (27/12/2026)
    nos_processos.link.click()
    nos_processos.pg.clock.run_for(100)          # o clique só pede a página no quadro seguinte, e o quadro também é do relógio
    frase = nos_processos.pg.locator("#carregando .espera span:not(.ui-conta)")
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
    assert nos_processos.link.is_visible() and nos_processos.pg.inner_text("#responder h2") == "O sistema está escrevendo o estudo técnico."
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
    cartao = nos_processos.pg.locator("#lista li.compra").first
    cartao.locator("input[type=radio]").check(force=True)
    nos_processos.pg.get_by_role("button", name="Continuar com a selecionada").click()
    playwright.expect(nos_processos.pg.locator("text=vai para")).to_be_visible()
    nos_processos.pg.goto(f"{RAIZ}{BASE}{nos_processos.da_compra}")
    nos_processos.pg.locator(".etapas a", has_text="Modelo").click()      # com o modelo escolhido, o caminho até ele é a etapa que já passou
    playwright.expect(nos_processos.pg.get_by_role("link", name="Trocar")).to_be_visible()
    assert nos_processos.buscas == [] and nos_processos.cartoes == 0 and "lista=1" not in nos_processos.pg.url


# ---------- a troca animada de uma página para a outra (27/12/2026) ----------

NO_MENU = "nav.lateral a[href$='/{}']"


def test_o_segundo_clique_durante_a_troca_de_pagina_nao_vira_erro(nos_processos):
    """Quem clica de novo antes de a troca acabar faz o navegador cortar a animação, e ele avisava disso com um erro que ninguém tratava ("Transition was skipped"). O instante em que ele
    corta muda com a máquina. Por isso o teste corta cada troca no começo, com a função do próprio navegador, e dá o segundo clique em seguida."""
    pg = nos_processos.pg
    pg.add_init_script("addEventListener('pagereveal', e => { window.cortou = !!e.viewTransition; if (e.viewTransition) e.viewTransition.skipTransition(); });")
    for nome, titulo in (("compras", "Compras"), ("fornecedores", "Fornecedores")):
        pg.click(NO_MENU.format(nome))
        playwright.expect(pg.locator("h1")).to_have_text(titulo)
        while pg.evaluate("window.cortou === undefined"):      # o título já está na página antes de ela aparecer
            time.sleep(.02)
        assert pg.evaluate("window.cortou") is True
    assert nos_processos.erros == []


def test_o_clique_no_comeco_da_pagina_nova_chega_ao_botao(nos_processos):
    """A página nova entrava na animação da troca, e o navegador não entrega clique ao que está nela: o clique dos primeiros 100 a 150 ms se perdia. Aqui a animação fica parada no começo,
    e por isso o clique cai sempre dentro dela, em qualquer máquina."""
    pg = nos_processos.pg
    pg.add_init_script("""addEventListener('pagereveal', e => { if (e.viewTransition) e.viewTransition.ready.then(() => {
        const partes = document.getAnimations().filter(a => (a.effect.pseudoElement || '').startsWith('::view-transition')); partes.forEach(a => a.pause()); window.trocando = partes.length; }); });
        addEventListener('click', e => { window.clicado = (e.target.closest('a, button') || e.target).textContent.trim(); e.preventDefault(); }, true);""")
    pg.click(NO_MENU.format("compras"))
    playwright.expect(pg.locator("h1")).to_have_text("Compras")
    while pg.evaluate("window.trocando === undefined"):
        time.sleep(.02)
    alvo = pg.locator(NO_MENU.format("fornecedores"))
    caixa = alvo.bounding_box()
    pg.mouse.click(caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2)
    assert pg.evaluate("[window.trocando > 0, window.clicado]") == [True, alvo.text_content().strip()]


# ---------- o documento das compras de outros órgãos ----------

A, B, C, D, E = (c["chave"] for c in _de_fora(*((n, "igual", None, {}) for n in range(1, 6))))
VENDO, TEM, NAO_TEM = "Vendo se tem termo de referência", "Com termo de referência que serve de modelo", "Sem termo de referência que sirva de modelo"
NAO_DEU = "Não deu para ver se tem termo de referência"


def _de_fora_com(site, *compras, reserva=(), **resultado):
    site.ligar_a_busca_de_fora()
    site.juiz(None)
    site.documentos = {}
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": _de_fora(*compras), "reserva": _de_fora(*reserva), **resultado}}


TRES = (1, "igual", None, {"escolhida_pelo_juiz": True}), (2, "igual", None, {}), (3, "igual", None, {})


@pytest.fixture
def de_fora(pagina, processo, con):  # noqa: F811
    """A página com as 3 compras de fora na tela, iguais ao pedido, e mais 2 que ela não mostra. O sistema ainda não abriu o documento de nenhuma, e nenhuma vem selecionada."""
    pagina.con = con
    _de_fora_com(pagina.site, *TRES, reserva=((4, "igual", None, {}), (5, "igual", None, {})))
    pagina.abrir(processo)
    pagina.passar(0.5)
    for _ in range(60):                                                                          # na máquina lenta do GitHub os cartões demoram a entrar
        if len(_na_tela(pagina)) == 3:
            break
        time.sleep(0.05)
    assert _na_tela(pagina) == [[A, False, VENDO], [B, False, VENDO], [C, False, VENDO]] and len(pagina.site.adiantados) == 1
    return pagina


def _na_tela(pagina):
    """Os cartões de fora à vista: (chave, marcada, a etiqueta do documento)."""
    return pagina.pg.evaluate("""() => { const vista = e => e.offsetParent && getComputedStyle(e).visibility === 'visible';
        return [...document.querySelectorAll('#de-fora li.compra')].filter(vista).map(c => [c.querySelector('input').value, c.querySelector('input').checked,
            [...c.querySelectorAll('[data-quando]')].filter(vista).map(e => e.innerText.trim()).join(' | ')]); }""")


def _sinal(pagina):
    """A frase logo abaixo dos cartões de fora."""
    return " ".join(pagina.pg.evaluate("""() => [...document.querySelectorAll('#de-fora [data-sinal] [data-quando]')].filter(e => getComputedStyle(e).visibility === 'visible')
        .map(e => e.innerText.trim()).join(' ')""").split())


def _mexeu(antes, depois):
    """O que mudou de lugar ou de tamanho na página, com 1 ponto de folga para o arredondamento."""
    return [(a, b) for a, b in zip(antes, depois, strict=True) if a[0] != b[0] or abs(a[1] - b[1]) > 1 or abs(a[2] - b[2]) > 1]


def _lugares(pagina):
    """Onde está cada cartão e cada botão da página: o que a pessoa pode estar para clicar. O movimento de entrada da página já acabou."""
    pagina.pg.evaluate("() => document.getAnimations().filter(a => a.effect.getComputedTiming().endTime !== Infinity).forEach(a => a.finish())")
    return pagina.pg.evaluate("() => [...document.querySelectorAll('li.compra, button, summary')].filter(e => e.offsetParent && !e.closest('[data-sinal]')).map(e => { const r = e.getBoundingClientRect(); "
                              "return [e.querySelector('.sem-escolha') ? 'o de continuar' : e.innerText.slice(0, 40), Math.round(r.top), Math.round(r.height)]; })")


def _botao(pagina):
    """O que diz o botão de continuar das compras de fora."""
    return pagina.pg.locator("#de-fora .acoes button").inner_text().strip()


def _gravada(pagina):
    pagina.pg.click("#de-fora >> text=Continuar com a selecionada")
    pagina.pg.wait_for_selector("text=vai para")
    return pagina.con.execute("SELECT chave_compra, sugerida, mostradas FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()


CONFERINDO, CONFERINDO_MAIS = (f.format("termo de referência") for f in (parecidas.CONFERINDO, parecidas.CONFERINDO_MAIS))
NADA_SERVE, SO_CONTAGEM = parecidas.NADA_SERVE_NENHUMA, parecidas.SO_CONTAGEM_SERVE      # o botão Escrever sem modelo está na barra do pé da janela
ACHOU = {qual: frase.format("termo de referência", n=2) + " Pôr na lista" for qual, frase in parecidas.ACHOU.items()}
LONGO = "Contratação de empresa especializada para o fornecimento parcelado de gêneros alimentícios, com entrega ponto a ponto nas unidades da rede municipal de ensino, conforme o termo de referência e os anexos dele"


def test_os_cartoes_de_fora_aparecem_quando_a_busca_responde_e_depois_so_a_etiqueta_muda(de_fora):
    """O desenho de 25/12/2026: a espera pelo documento segurava os cartões de 7 a 20 segundos, e 3 já é inaceitável (Ramon, 22/12/2026, 15:33:01)."""
    antes = _lugares(de_fora)
    assert _sinal(de_fora) == ""
    de_fora.site.documentos = {A: False, B: True}
    de_fora.passar(3.5)
    # falta a C, mas ela não muda a escolha: nenhuma que vem antes da B tem o documento
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, True, TEM], [C, False, VENDO]] and (_sinal(de_fora), _botao(de_fora)) == ("", "Continuar com a selecionada")
    de_fora.site.documentos = {A: False, B: True, C: True, D: True, E: True}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, True, TEM], [C, False, TEM]] and _mexeu(antes, _lugares(de_fora)) == []      # acabou, e a seleção é a mesma
    assert _sinal(de_fora) == ""                                                                 # uma das que estão à vista tem: nada é oferecido
    perguntas = len(de_fora.site.pedidos)
    de_fora.passar(10)
    assert len(de_fora.site.pedidos) == perguntas                                                # e a página para de perguntar
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"], linha["mostradas"]) == (B, B, [A, B, C])


def test_quando_nenhuma_das_tres_tem_a_frase_oferece_a_outra_e_so_o_clique_a_poe_na_lista(de_fora):
    antes = _lugares(de_fora)
    de_fora.site.documentos = {A: False, B: False, C: False}
    de_fora.passar(3.5)
    assert _sinal(de_fora) == CONFERINDO
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: False}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, False, NAO_TEM], [C, False, NAO_TEM]] and _mexeu(antes, _lugares(de_fora)) == []
    assert _sinal(de_fora) == ACHOU["igual"]
    abaixo = de_fora.pg.evaluate("() => document.querySelector('#de-fora [data-sinal]').getBoundingClientRect().top - document.querySelector('#de-fora ol').getBoundingClientRect().bottom")
    assert 0 <= abaixo < 30                                                                      # logo abaixo dos cartões
    de_fora.pg.click("text=Pôr na lista")
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, False, NAO_TEM], [D, True, TEM]] and _sinal(de_fora) == ""      # os outros não saem do lugar, e ela é a primeira que tem
    assert de_fora.pg.evaluate("() => [document.activeElement.value, document.activeElement.checked]") == [D, True]
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"], linha["mostradas"]) == (D, D, [A, B, D])


def test_a_parecida_que_tem_o_documento_nao_encerra_a_procura(de_fora, processo):  # noqa: F811
    """O pedido 3 da medida de 25/12/2026, à tarde: um cartão de outra coisa já tinha edital, e a compra certa ficou na reserva sem ser aberta."""
    F = _de_fora((6, "parecida", None, {}))[0]["chave"]
    _de_fora_com(de_fora.site, *((n, "parecida", None, {}) for n in (1, 2, 3)), reserva=tuple((n, "parecida", None, {}) for n in (4, 5, 6)))
    de_fora.abrir(processo)
    de_fora.passar(1)
    antes = _lugares(de_fora)
    de_fora.site.documentos = {A: True, B: False, C: False}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, True, TEM], [B, False, NAO_TEM], [C, False, NAO_TEM]] and _sinal(de_fora) == CONFERINDO_MAIS      # a conferência ainda corre
    de_fora.site.documentos = {A: True, B: False, C: False, D: True, E: False, F: True}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, True, TEM], [B, False, NAO_TEM], [C, False, NAO_TEM]] and _sinal(de_fora) == ACHOU["outra-n"] and _mexeu(antes, _lugares(de_fora)) == []
    de_fora.pg.click("text=Pôr na lista")
    assert _na_tela(de_fora) == [[A, True, TEM], [D, False, TEM], [F, False, TEM]] and _sinal(de_fora) == ""      # quem já tem o documento não dá o lugar
    assert _gravada(de_fora)["mostradas"] == [A, D, F]


@pytest.mark.parametrize(("documentos", "selecionada"), [({A: False, B: False, C: True, D: False, E: False}, C), (dict.fromkeys((A, B, C, D, E), False), None)])
def test_quando_so_a_parecida_tem_ela_e_selecionada_e_quando_nenhuma_tem_nada_e(de_fora, processo, documentos, selecionada):  # noqa: F811
    _de_fora_com(de_fora.site, (1, "igual", None, {}), (2, "igual", None, {}), (3, "parecida", None, {}), reserva=((4, "parecida", None, {}), (5, "parecida", None, {})))
    de_fora.abrir(processo)
    de_fora.passar(1)
    de_fora.site.documentos = documentos
    de_fora.passar(3.5)
    assert [k for k, marcada, _ in _na_tela(de_fora) if marcada] == [k for k in [selecionada] if k]
    assert (_sinal(de_fora), _botao(de_fora)) == (("", "Continuar com a selecionada") if selecionada else (NADA_SERVE, "Escolha uma compra"))


@pytest.mark.parametrize("ela_clicou", [False, True])
def test_a_da_mesma_coisa_posta_na_lista_passa_na_frente_so_da_que_a_pagina_selecionou(de_fora, processo, ela_clicou):  # noqa: F811
    _de_fora_com(de_fora.site, *((n, "parecida", None, {}) for n in (1, 2, 3)), reserva=((4, "igual", None, {}),))
    de_fora.abrir(processo)
    de_fora.passar(1)
    de_fora.site.documentos = {A: True, B: False, C: False, D: True}
    de_fora.passar(3.5)
    assert [m for _, m, _ in _na_tela(de_fora)] == [True, False, False]
    if ela_clicou:
        de_fora.pg.locator("#de-fora li.compra label").first.click()
    de_fora.pg.click("text=Pôr na lista")
    assert [(k, m) for k, m, _ in _na_tela(de_fora)] == [(A, ela_clicou), (B, False), (D, not ela_clicou)]


def test_o_botao_de_continuar_sem_escolha_diz_para_escolher_uma_compra(de_fora):
    recusa = lambda: de_fora.pg.evaluate("() => { const o = document.querySelector('#de-fora li.compra input'); return [o === document.activeElement, (document.querySelector('#de-fora .ui-erro') || {innerText: ''}).innerText, o.form.checkValidity()]; }")  # noqa: E731
    assert _botao(de_fora) == "Escolha uma compra"
    de_fora.pg.click("#de-fora .acoes button")
    na_primeira, frase, vale = recusa()
    assert (na_primeira, frase, vale) == (True, "Escolha uma compra para continuar.", False) and de_fora.pg.locator("text=vai para").count() == 0
    de_fora.pg.locator("#de-fora li.compra:visible label").nth(1).click()
    assert recusa()[1:] == ["", True] and _botao(de_fora) == "Continuar com a selecionada" and _gravada(de_fora)["chave_compra"] == B


def test_a_recusa_sem_escolha_nao_impede_seguir_com_a_que_a_pagina_seleciona_depois(de_fora):
    de_fora.pg.click("#de-fora .acoes button")
    de_fora.site.documentos = {A: True, B: False, C: False}
    de_fora.passar(3.5)
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"]) == (A, A)


def test_duas_achadas_entram_no_lugar_das_que_nao_estao_marcadas(de_fora):
    de_fora.pg.locator("#de-fora li.compra:visible label").nth(1).click()                        # ela marca a segunda
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: True}
    de_fora.passar(3.5)
    assert _sinal(de_fora) == ACHOU["igual-n"]
    de_fora.pg.click("text=Pôr na lista")
    assert _na_tela(de_fora) == [[D, False, TEM], [B, True, NAO_TEM], [E, False, TEM]]           # nem o pedido dela tira a que ela escolheu
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"]) == (B, None)


@pytest.mark.parametrize("quantas", [1, 2])
def test_a_so_parecida_e_oferecida_depois_das_da_mesma_coisa_e_a_frase_diz(de_fora, processo, quantas):  # noqa: F811
    parecidas_ = tuple((n, "parecida", None, {}) for n in (5, 6)[:quantas])
    _de_fora_com(de_fora.site, *TRES, reserva=((4, "igual", None, {}), *parecidas_))
    F = _de_fora((6, "parecida", None, {}))[0]["chave"]
    de_fora.abrir(processo)
    de_fora.site.documentos = {A: False, B: False, C: False, **{k: True for k in (E, F)[:quantas]}}
    de_fora.passar(4)
    assert _sinal(de_fora) == CONFERINDO                                                         # a D, da mesma coisa, ainda pode ter
    de_fora.site.documentos = {**de_fora.site.documentos, D: False}
    de_fora.passar(3.5)
    assert _sinal(de_fora) == ACHOU["parecida" if quantas == 1 else "parecida-n"]


@pytest.mark.parametrize("documentos", [{A: False, B: False, C: False, D: True, E: True}, {A: False, B: True, C: True}])
def test_a_escolha_da_pessoa_durante_a_conferencia_vale_ate_o_fim(de_fora, documentos):
    """No motor do Safari o clique num cartão não dá o foco, e a página trocava a seleção depois dele."""
    de_fora.pg.locator("#de-fora li.compra label").first.click()
    de_fora.pg.mouse.click(5, 5)                                                                 # e depois ela clica num lugar vazio da página
    de_fora.site.documentos = documentos
    de_fora.passar(3.5)
    assert [(k, m) for k, m, _ in _na_tela(de_fora)] == [(A, True), (B, False), (C, False)]
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"]) == (A, None)


@pytest.mark.parametrize("largura", [1366, 390, 320])
def test_o_botao_nao_sai_do_lugar_quando_o_sistema_acha_a_segunda_compra(de_fora, largura):
    """A terceira conferência de 25/12/2026: a frase crescia com ele já à vista, e o botão pulava de debaixo do mouse."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 800})
    onde = lambda: [round(x) for x in de_fora.pg.locator("[data-mostrar]").bounding_box().values()]  # noqa: E731
    antes = _lugares(de_fora)
    de_fora.site.documentos = {A: False, B: False, C: False, D: True}
    de_fora.passar(3.5)
    com_uma = onde()
    assert _sinal(de_fora) == ACHOU["igual"]
    de_fora.site.documentos = {A: False, B: False, C: False, D: True, E: True}
    de_fora.passar(3.5)
    assert _sinal(de_fora) == ACHOU["igual-n"] and onde() == com_uma and _mexeu(antes, _lugares(de_fora)) == []


@pytest.mark.parametrize(("fez", "fica"), [("clicou nela", A), ("apertou a barra de espaço nela", A), ("só abriu para ler", B), ("não mexeu", B)])
def test_o_clique_na_que_a_pagina_selecionou_vale_tambem_na_segunda_aba(de_fora, processo, con, fez, fica):  # noqa: F811
    """A conferência de 25/12/2026: a primeira aba escolhe a B, e na segunda, aberta antes, o clique na sugerida se perdia. Quem não clica não muda a escolha da primeira."""
    de_fora.site.documentos = {A: True, B: False, C: False}
    de_fora.passar(3.5)
    assert [m for _, m, _ in _na_tela(de_fora)] == [True, False, False]                          # a segunda aba, com a A selecionada pela página
    escolher.escolher(con, _quem(de_fora), processo, tipo=TR, origem="outro_orgao", chave_compra=B, mostradas=[A, B, C], texto_buscado="café", objeto="x", orgao="y")
    if "espaço" in fez:
        de_fora.pg.locator("#de-fora li.compra input").first.focus()
        de_fora.pg.keyboard.press("Space")
    elif fez != "não mexeu":
        de_fora.pg.locator(f"#de-fora li.compra {'label' if fez == 'clicou nela' else 'summary'}").first.click()
    assert _gravada(de_fora)["chave_compra"] == fica


@pytest.mark.parametrize("na_lista", [True, False])
def test_quem_ja_escolheu_uma_de_fora_nao_ve_a_pagina_selecionar_outra(de_fora, processo, con, na_lista):  # noqa: F811
    """No Trocar vale a escolha da pessoa, também quando a busca nova não a traz."""
    escolhida = C if na_lista else "20669834000100-1-000099/2026"
    escolher.escolher(con, _quem(de_fora), processo, tipo=TR, origem="outro_orgao", chave_compra=escolhida, mostradas=[escolhida], texto_buscado="café", objeto="x", orgao="y")
    de_fora.site.documentos = {A: True, B: True, C: False}
    de_fora.abrir(processo, "&trocar=1")
    de_fora.passar(5)
    assert [(k, m) for k, m, _ in _na_tela(de_fora)] == [(A, False), (B, False), (C, na_lista)]
    assert _botao(de_fora) == ("Continuar com a selecionada" if na_lista else "Escolha uma compra")


def _sem_modelo(pagina):
    """Os botões Escrever sem modelo que a pessoa vê: onde cada um está e se está em destaque."""
    return pagina.pg.evaluate("""() => [...document.querySelectorAll('button')].filter(b => b.innerText.trim() === 'Escrever sem modelo' && b.checkVisibility({ visibilityProperty: true }))
        .map(b => [b.closest('.rodape-da-escolha') ? 'rodape-da-escolha' : 'junto da frase', getComputedStyle(b).color === 'rgb(255, 255, 255)'])""")


def _quem(pagina):
    return pagina.con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]


def _em_volta(pagina):
    """Onde está cada coisa da página que não é do pedaço de fora: o que a pessoa pode estar para clicar quando ele chega."""
    pagina.pg.evaluate("() => document.getAnimations().filter(a => a.animationName !== 'sem-o-tela-js' && a.effect.getComputedTiming().endTime !== Infinity).forEach(a => a.finish())")
    return pagina.pg.evaluate("() => [...document.querySelectorAll('li.compra, button, a, summary, h1, h2, textarea')].filter(e => e.offsetParent && !e.closest('#de-fora')).map(e => { const r = e.getBoundingClientRect(); "
                              "return [e.innerText.slice(0, 40), Math.round(r.top), Math.round(r.height)]; })")


TELAS = [(1366, 625), (1366, 768), (1920, 1080), (2560, 1300), (820, 1106), (390, 664), (320, 568)]


@pytest.mark.parametrize("largura, altura", TELAS)
def test_nada_da_pagina_anda_quando_os_cartoes_de_fora_entram(pagina, processo, con, largura, altura):  # noqa: F811
    """A conferência de 25/12/2026: os botões do fim da página desciam até 727 pontos na hora em que os cartões entravam, e o clique dado ali caía em outra compra. O lugar
    deles já fica guardado enquanto a busca corre."""
    pagina.con = con
    pagina.pg.set_viewport_size({"width": largura, "height": altura})
    for textos in (("Aquisição de café", "Prefeitura"), (LONGO, "MUNICIPIO DE SAO SEBASTIAO DA VARGEM ALEGRE DO NORTE DE MINAS - FUNDO MUNICIPAL DE SAUDE E ASSISTENCIA SOCIAL DO INTERIOR")):
        compridas = [(n, relacao, tem, {**mais, "objeto": textos[0], "orgao": textos[1]}) for n, relacao, tem, mais in TRES]
        _de_fora_com(pagina.site, *compridas)
        pagina.regra_de_fora, pagina.presas = lambda campos: "segura", []
        pagina.abrir(processo)
        pagina.passar(1)
        assert pagina.pg.locator("#de-fora .espera").is_visible() and pagina.pg.locator("#de-fora .lugar-dos-cartoes .vazia").count() == 3 and _na_tela(pagina) == []
        assert not pagina.pg.locator("#de-fora button").first.is_visible()
        for alvo in (".rodape-da-escolha button", "section:has(#h-perto) li.compra:nth-child(2) label"):
            pagina.pg.locator(alvo).scroll_into_view_if_needed()
        rolagem, antes = pagina.pg.evaluate("() => scrollY"), _em_volta(pagina)
        pagina.entregar(pagina.presas[-1])
        playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)
        assert _na_tela(pagina)[0] == [A, False, VENDO] and _mexeu(antes, _em_volta(pagina)) == [] and pagina.pg.evaluate("() => scrollY") == rolagem
        assert pagina.pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        pagina.site.documentos = {A: False, B: False, C: False}
        pagina.passar(3.5)
        assert _sinal(pagina) == NADA_SERVE and _mexeu(antes, _em_volta(pagina)) == []


def test_antes_de_o_tela_js_rodar_o_lugar_ja_esta_guardado_e_sem_ele_o_botao_volta(pagina, processo):  # noqa: F811
    """25/12/2026: a página do clique chega com a lista dentro. Até o tela.js rodar, no lugar dos cartões estava só o botão, e o que fica abaixo descia quando ele rodava."""
    _de_fora_com(pagina.site, *TRES)
    pagina.regra_de_fora = lambda campos: "segura"
    pagina.abrir(processo, "&lista=1")
    playwright.expect(pagina.pg.locator("#de-fora[aria-busy=true]")).to_have_count(1)
    rodando = _em_volta(pagina)
    pagina.pg.route("**/*.js*", lambda rota: rota.abort())
    pagina.regra_de_fora = lambda campos: "responde"
    pagina.abrir(processo, "&lista=1")
    botao = pagina.pg.locator("#de-fora > button")
    assert _mexeu(rodando, _em_volta(pagina)) == [] and pagina.pg.locator("#de-fora .vazia:visible").count() == 3 and not botao.is_visible()
    pagina.pg.evaluate("() => document.getAnimations().find(a => a.animationName === 'sem-o-tela-js').finish()")      # os 8 segundos
    botao.click()
    playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)


def test_quando_os_outros_orgaos_nao_respondem_o_sistema_insiste_e_diz_ali_mesmo_o_que_houve(pagina, processo):  # noqa: F811
    """27/12/2026: a busca de fora caía uma vez só, e a espera virava o botão sem dizer nada. Agora o sistema pede de novo sozinho, e só depois de esgotar a frase sai no lugar dela."""
    _de_fora_com(pagina.site, *TRES)
    pagina.regra_de_fora = lambda campos: "cai"
    pagina.abrir(processo)
    recado, botao = pagina.pg.locator("#de-fora .recado-da-busca"), pagina.pg.locator("#de-fora > button")
    pagina.passar(9)
    assert pagina.acoes.count("de_fora") >= 3 and recado.count() == 0 and not botao.is_visible()      # enquanto insiste, só a espera
    pagina.passar(12)
    playwright.expect(recado).to_have_text(parecidas.FORA_SEM_RESPOSTA)
    assert "de novo" not in recado.inner_text() and botao.is_visible() and pagina.erros == []
    pagina.pg.locator("section:has(#h-perto) li.compra:nth-child(2) label").click()                   # o resto da página segue igual
    assert pagina.pg.locator("section:has(#h-perto) li.compra:nth-child(2) input[name=escolha]").is_checked()
    pagina.regra_de_fora = lambda campos: "responde"
    botao.click()
    playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)
    assert recado.count() == 0


def test_os_contratos_de_outros_orgaos_que_nao_chegam_dizem_isso_no_lugar_deles(pagina, processo):  # noqa: F811
    """27/12/2026, em Fornecedores: a espera sumia e ficava só o botão. Quando a pessoa abre a empresa outra vez, o sistema pede sozinho, e o pedaço entra."""
    pagina.abrir(processo)
    html = pagina.pg.evaluate("fetch(location.href).then(r => r.text())")
    empresa = f'<details id="empresa"><summary>Empresa</summary><p>Contratos da prefeitura</p>{fornecedores._lugar_dos_outros({"cnpj": "1"}, BASE)}</details>'
    no_ar = []
    pagina.pg.route(re.compile(r"/fornecedores\?teste$"), lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=re.sub(r"(<main[^>]*>)", lambda m: m[1] + empresa, html, count=1)))
    pagina.pg.route(re.compile(r"/fornecedores\?empresa=1"), lambda r: r.fulfill(content_type="text/html", body='<div class="outros-orgaos"><p>Contrato de Betim</p></div>') if no_ar
                    else r.fulfill(status=503, body=""))
    pagina.pg.goto(f"{RAIZ}{BASE}/fornecedores?teste")
    lugar, abre = pagina.pg.locator("#empresa .outros-orgaos"), pagina.pg.locator("#empresa > summary")
    abre.click()
    pagina.passar(6)
    assert lugar.locator(".espera").is_visible() and lugar.locator(".recado-da-busca").count() == 0
    pagina.passar(15)
    playwright.expect(lugar.locator(".recado-da-busca")).to_have_text(fornecedores.OUTROS_SEM_RESPOSTA)
    assert lugar.locator("a").is_visible() and not lugar.locator(".espera").is_visible() and pagina.erros == []
    no_ar.append(1)
    abre.click(), abre.click()
    playwright.expect(lugar).to_have_text("Contrato de Betim")


def test_a_busca_de_fora_que_cai_duas_vezes_e_volta_entra_sozinha(pagina, processo):  # noqa: F811
    _de_fora_com(pagina.site, *TRES)
    vezes = []
    pagina.regra_de_fora = lambda campos: "responde" if len(vezes) >= 2 else vezes.append(1) or "cai"
    pagina.abrir(processo)
    pagina.passar(5)
    playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)
    assert pagina.pg.locator(".recado-da-busca").count() == 0


@pytest.mark.parametrize("resposta", ["nenhuma_compra", "a_busca_caiu", "so_as_mais_proximas"])
def test_o_que_esta_debaixo_do_mouse_fica_ali_quando_a_busca_nao_traz_os_tres(pagina, processo, resposta):  # noqa: F811
    """Sem os cartões, o lugar guardado some, e a página rola o mesmo tanto."""
    _de_fora_com(pagina.site)
    pagina.site.resposta["resultado"] = {"situacao": "nenhuma", "compras": [], **({"recusadas_pelo_juiz": _de_fora(*((n, "nenhuma", None, {"objeto": LONGO}) for n in (1, 2, 3)))} if "proximas" in resposta else {})}
    pagina.regra_de_fora = lambda campos: "segura"
    pagina.pg.set_viewport_size({"width": 1366, "height": 625})
    pagina.abrir(processo)
    pagina.passar(1)
    alvo = pagina.pg.locator("section:has(#h-perto) li.compra:nth-child(3) label")
    alvo.scroll_into_view_if_needed()
    caixa = alvo.bounding_box()
    x, y = caixa["x"] + 40, caixa["y"] + caixa["height"] / 2
    pagina.pg.mouse.move(x, y)
    if resposta == "a_busca_caiu":
        pagina.regra_de_fora = lambda campos: "cai"
        pagina.presas[0].fulfill(status=502, body="")
        pagina.passar(21)
        playwright.expect(pagina.pg.locator("#de-fora button[type=submit]")).to_be_visible()
        playwright.expect(pagina.pg.locator("#de-fora .recado-da-busca")).to_have_text(parecidas.FORA_SEM_RESPOSTA)
    else:
        pagina.entregar(pagina.presas[0])
        playwright.expect(pagina.pg.locator("section#de-fora")).to_be_visible()
    assert abs(alvo.bounding_box()["y"] - caixa["y"]) < 2
    pagina.pg.mouse.click(x, y)
    assert pagina.pg.locator("section:has(#h-perto) li.compra:nth-child(3) input").is_checked()
    assert ("só as mais próximas" in pagina.pg.inner_text("#de-fora")) is ("proximas" in resposta) and not pagina.pg.locator(".lugar-dos-cartoes").first.is_visible()
    assert _sinal(pagina) == ("" if "caiu" in resposta else NADA_SERVE)


@pytest.mark.parametrize("largura", [1366, 390])
@pytest.mark.parametrize("documentos", [{A: False}, {B: True}, {A: False, B: True, C: False, D: True, E: True}, dict.fromkeys((A, B, C, D, E), False), {A: False, B: False, C: False, D: True}])
def test_o_mouse_parado_num_cartao_clica_nele_depois_que_a_resposta_chega(de_fora, processo, largura, documentos):  # noqa: F811
    """O ensaio da conferência do pacote: o mouse já está em cima, a resposta chega, e a pessoa clica no mesmo ponto."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 900})
    de_fora.abrir(processo)
    de_fora.passar(0.5)
    antes = _lugares(de_fora)
    for n, chave in enumerate((A, B, C)):
        rotulo = de_fora.pg.locator("#de-fora li.compra:visible label").nth(n)
        rotulo.evaluate("e => e.scrollIntoView({ block: 'center' })")                            # a barra do pé da janela não fica por cima dele
        caixa = rotulo.bounding_box()
        x, y = caixa["x"] + 40, caixa["y"] + caixa["height"] / 2
        de_fora.pg.mouse.move(x, y)
        de_fora.site.documentos = documentos
        de_fora.passar(3.5)
        de_fora.pg.mouse.click(x, y)
        assert [k for k, m, _ in _na_tela(de_fora) if m] == [chave]
    de_fora.pg.evaluate("() => window.scrollTo(0, 0)")
    assert _mexeu(antes, _lugares(de_fora)) == []


def test_quando_o_modelo_tambem_recusa_as_de_fora_elas_dizem_se_tem_o_documento(de_fora, processo):  # noqa: F811
    """Decisão 147: elas só ilustram o aviso, sem nenhuma selecionada, e nada é oferecido no lugar delas."""
    _de_fora_com(de_fora.site)
    de_fora.site.resposta["resultado"] = {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": _de_fora(*((n, "nenhuma", None, {}) for n in (1, 2, 3)))}
    de_fora.abrir(processo)
    de_fora.passar(1)
    assert _na_tela(de_fora) == [[A, False, VENDO], [B, False, VENDO], [C, False, VENDO]] and "só as mais próximas" in de_fora.pg.inner_text("#de-fora")
    assert _sinal(de_fora) == NADA_SERVE                                                         # o modelo já disse, e o documento delas não muda isso
    de_fora.site.documentos = {A: True, B: False, C: False}
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, False, "Com termo de referência"], [B, False, NAO_TEM], [C, False, NAO_TEM]] and _sinal(de_fora) == NADA_SERVE


def test_a_que_uma_consulta_anterior_ja_abriu_chega_com_a_etiqueta(de_fora, processo):  # noqa: F811
    _de_fora_com(de_fora.site, (1, "igual", True, {"escolhida_pelo_juiz": True}), (2, "igual", None, {}), (3, "igual", False, {}))
    de_fora.abrir(processo)
    de_fora.passar(1)
    assert _na_tela(de_fora) == [[A, False, TEM], [B, False, VENDO], [C, False, NAO_TEM]]
    _de_fora_com(de_fora.site, (1, "igual", False, {}), (2, "igual", True, {}), (3, "igual", False, {}))
    de_fora.abrir(processo)
    de_fora.passar(0.5)
    assert _na_tela(de_fora) == [[A, False, NAO_TEM], [B, True, TEM], [C, False, NAO_TEM]]       # já se sabe de todas: não há conferência a esperar


def test_a_que_o_portal_recusou_diz_que_nao_deu_para_ver(de_fora):
    """25/12/2026: a recusada não diz que não tem o documento, e a página segue perguntando das outras."""
    de_fora.site.documentos, de_fora.site.falharam = {B: False}, [A]
    de_fora.passar(3.5)
    assert _na_tela(de_fora) == [[A, False, NAO_DEU], [B, False, NAO_TEM], [C, False, VENDO]]
    de_fora.site.documentos, de_fora.site.falharam = {B: False, D: True}, [A, C]
    de_fora.passar(3.5)
    assert _na_tela(de_fora)[2] == [C, False, NAO_DEU] and _sinal(de_fora) == ACHOU["outra"]      # das 3 não se sabe de duas, e a frase não diz que nenhuma tem


@pytest.mark.parametrize("largura", [1366, 390, 320])
def test_as_etiquetas_cabem_no_cartao_em_qualquer_largura(de_fora, largura):
    """No celular, "Sem termo de referência que sirva de modelo" passava da borda do cartão e empurrava a página para o lado."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 800})
    for documentos in ({A: True}, {A: False, B: False, C: False, D: True, E: True}):
        de_fora.site.documentos = documentos
        de_fora.passar(3.5)
        assert len(_na_tela(de_fora)) == 3
        fora = de_fora.pg.evaluate("""() => [...document.querySelectorAll('.compra .br-tag, [data-sinal] [data-quando]')].filter(e => e.offsetParent).filter(e => {
            const dono = e.closest('.compra, [data-sinal]').getBoundingClientRect(), dela = e.getBoundingClientRect(); return dela.right > dono.right + 1 || dela.left < dono.left - 1; }).map(e => e.innerText)""")
        assert fora == [] and de_fora.pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_sem_saber_em_dois_minutos_e_meio_a_etiqueta_diz_que_nao_deu(de_fora):
    """O portal não respondeu: a página não fala em erro, e quem escolhe é a pessoa."""
    de_fora.passar(155)
    assert _na_tela(de_fora) == [[A, False, NAO_DEU], [B, False, NAO_DEU], [C, False, NAO_DEU]] and (_sinal(de_fora), _botao(de_fora)) == ("", "Escolha uma compra")


def test_na_pagina_sem_busca_os_nomes_da_coisa_sao_pedidos_antes_do_clique(pagina, processo, compras, monkeypatch):  # noqa: F811
    """No Trocar o botão espera a pessoa. A busca de fora sai já com os nomes, sem o segundo da pergunta deles (Decisão 238)."""
    _de_fora_com(pagina.site, *TRES)
    pagina.site.juiz(compras["obra"])                                                            # a única sem termo de referência
    pagina.abrir(processo)
    pagina.pg.click("#lista >> text=Continuar com a selecionada")
    pagina.pg.wait_for_selector("text=vai para")
    monkeypatch.setattr(tela, "adiantar_os_nomes", lambda objeto: lambda espera=False: {"nomes": ["obra", "reforma"], "comum": "pintura", "custo_usd": 0.0})
    pagina.abrir(processo)                                                                       # a página da escolha feita, que não busca nada
    playwright.expect(pagina.pg.locator("#de-fora input[name=nomes]")).to_have_value("obra|reforma||pintura")
    assert [e["op"] for _, e in pagina.site.pedidos if e["op"].endswith("sugerir")] == []
    pagina.pg.click("#de-fora button[type=submit]")
    playwright.expect(pagina.pg.locator("#de-fora li.compra")).to_have_count(3)
    assert [(e["nomes"], e["comum"]) for _, e in pagina.site.pedidos if e["op"].endswith("sugerir")] == [(["obra", "reforma"], "pintura")]


def test_quem_escolheu_antes_de_se_saber_ve_o_documento_na_pagina_da_escolha(de_fora, processo):  # noqa: F811
    de_fora.pg.locator("#de-fora li.compra label").first.click()
    assert _gravada(de_fora)["chave_compra"] == A
    de_fora.abrir(processo)
    etiquetas = lambda: de_fora.pg.evaluate("() => [...document.querySelectorAll('[data-documento] [data-quando]')].filter(e => getComputedStyle(e).visibility === 'visible').map(e => e.innerText.trim())")  # noqa: E731
    assert etiquetas() == [VENDO]
    de_fora.site.documentos = {A: False}
    de_fora.passar(3.5)
    assert etiquetas() == [NAO_TEM]


# ---------- a seleção assim que está decidida, a etiqueta de Contagem e o aviso de que nada serve (26/12/2026) ----------

LARGURAS = [1280, 768, 390]


def _caixas(pagina, onde="#lista"):
    """Onde está e que tamanho tem cada coisa da lista e do rodapé, também o que está escondido no lugar guardado. Do botão de continuar não conta a largura: ela é a do texto dele."""
    pagina.pg.evaluate("() => document.getAnimations().filter(a => a.effect.getComputedTiming().endTime !== Infinity).forEach(a => a.finish())")
    return pagina.pg.evaluate("""onde => [...document.querySelectorAll(`${onde} :is(li.compra, li.compra label, .documentos > *, summary, button, h2, .br-message), .rodape-da-escolha *`)]
        .map(e => { const r = e.getBoundingClientRect(); return [e.tagName, ...[r.x, r.y + scrollY, e.querySelector('.sem-escolha') ? 0 : r.width, r.height].map(Math.round)].join(' '); })""", onde)


def _em_contagem(pagina):
    """{chave: [selecionada, o que as etiquetas à vista do cartão dizem]} das compras de Contagem."""
    return pagina.pg.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#lista li.compra')].filter(c => !c.closest('#de-fora')).map(c => [c.querySelector('input').value,
        [c.querySelector('input').checked, [...c.querySelectorAll('.br-tag')].filter(e => getComputedStyle(e).visibility === 'visible').map(e => e.innerText.trim())]]))""")


def _soltar(pagina, quantas):
    """As respostas que estavam presas chegam agora, e o navegador as lê."""
    for rota in pagina.presas[:quantas]:
        pagina.entregar(rota)
    del pagina.presas[:quantas]
    pagina.passar(0.5)


@pytest.mark.parametrize("largura", LARGURAS)
def test_a_pagina_seleciona_assim_que_a_escolha_esta_decidida_e_nao_troca_mais_sozinha(de_fora, largura):
    """Na prova de 26/12/2026 a seleção esperava a conferência inteira, com a reserva: uns 34 segundos depois dos cartões."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 800})
    antes = _caixas(de_fora)
    de_fora.site.documentos = {B: True}
    de_fora.passar(2)
    assert _na_tela(de_fora) == [[A, False, VENDO], [B, False, TEM], [C, False, VENDO]] and _botao(de_fora) == "Escolha uma compra"      # a A ainda pode ter
    de_fora.site.documentos, de_fora.site.falharam = {B: True}, [A]                              # a A não abriu agora
    de_fora.passar(1.5)
    assert _na_tela(de_fora) == [[A, False, NAO_DEU], [B, True, TEM], [C, False, VENDO]] and _botao(de_fora) == "Continuar com a selecionada"
    de_fora.site.documentos, de_fora.site.falharam = {A: True, B: True, C: True, D: True, E: True}, []      # a A abriu na segunda tentativa
    de_fora.passar(8)
    assert _na_tela(de_fora) == [[A, False, TEM], [B, True, TEM], [C, False, TEM]] and _sinal(de_fora) == "" and _caixas(de_fora) == antes
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"], linha["mostradas"]) == (B, B, [A, B, C])


def test_a_pagina_pergunta_mais_depressa_so_ate_a_escolha_e_o_preparo_segue_no_mesmo_passo(de_fora):
    perguntas = lambda: de_fora.acoes.count("conferir")  # noqa: E731
    de_fora.passar(6.5)                                                                          # 6,5 segundos desde os cartões
    antes = perguntas()
    assert antes in (3, 4) and len(de_fora.site.adiantados) == 2                                 # a cada 1,5 s, e o preparo pedido de novo só aos 6 s
    de_fora.site.documentos = {A: True}
    de_fora.passar(2)
    assert _na_tela(de_fora)[0] == [A, True, TEM] and perguntas() in (antes + 1, antes + 2)
    antes = perguntas()
    de_fora.passar(6)
    assert perguntas() in (antes + 1, antes + 2) and len(de_fora.site.adiantados) == 3           # a cada 3 s, até se saber da B e da C


@pytest.mark.parametrize("quando", ["antes da resposta", "com o botão do mouse apertado", "com a seta do teclado"])
@pytest.mark.parametrize("largura", LARGURAS)
def test_a_escolha_no_mesmo_instante_da_selecao_e_da_pessoa(de_fora, largura, quando):
    """A resposta que decide a seleção chega no meio do gesto dela."""
    de_fora.pg.set_viewport_size({"width": largura, "height": 900})
    de_fora.outras["conferir"] = lambda campos: "segura"
    de_fora.passar(1.5)
    for _ in range(60):                                                                          # na máquina lenta do GitHub a pergunta demora a sair da página
        if de_fora.presas:
            break
        de_fora.pg.wait_for_timeout(50)
    assert len(de_fora.presas) == 1
    de_fora.site.documentos = {A: True, B: False, C: False}
    terceira = de_fora.pg.locator("#de-fora li.compra:visible label").nth(2)
    terceira.scroll_into_view_if_needed()
    if quando == "antes da resposta":
        terceira.click()
        _soltar(de_fora, 1)
    elif "mouse" in quando:
        caixa = terceira.bounding_box()
        de_fora.pg.mouse.move(caixa["x"] + 40, caixa["y"] + caixa["height"] / 2)
        de_fora.pg.mouse.down()
        _soltar(de_fora, 1)
        for _ in range(40):                                                                      # na máquina lenta do GitHub a resposta demora a entrar na página
            if _na_tela(de_fora)[0][1]:
                break
            time.sleep(0.05)
        assert [m for _, m, _ in _na_tela(de_fora)] == [True, False, False]                      # o gesto dela ainda não acabou
        de_fora.pg.mouse.up()
    else:
        de_fora.pg.locator("#de-fora li.compra:visible input").nth(1).focus()
        de_fora.pg.keyboard.press("ArrowDown")
        _soltar(de_fora, 1)
    de_fora.outras.clear()
    de_fora.passar(8)
    assert [(k, m) for k, m, _ in _na_tela(de_fora)] == [(A, False), (B, False), (C, True)]
    linha = _gravada(de_fora)
    assert (linha["chave_compra"], linha["sugerida"]) == (C, A if "mouse" in quando else None)


def test_quem_marcou_uma_de_contagem_nao_ve_a_pagina_selecionar_outra_de_fora(de_fora):
    de_fora.pg.locator("section:has(#h-perto) li.compra label").nth(1).click()
    de_fora.site.documentos = {A: True, B: True, C: True}
    de_fora.passar(5)
    assert [m for _, m, _ in _na_tela(de_fora)] == [False, False, False] and [m for m, _ in _em_contagem(de_fora).values()] == [False, True, False]


def test_recarregar_voltar_e_duas_abas(navegador, de_fora, processo, monkeypatch):  # noqa: F811
    de_fora.site.documentos = {A: False, B: True}
    de_fora.passar(2)
    assert [m for _, m, _ in _na_tela(de_fora)] == [False, True, False]
    de_fora.pg.reload()                                                                          # a página recomeça, sem escolha gravada, e seleciona a mesma
    de_fora.passar(2.5)
    assert [m for _, m, _ in _na_tela(de_fora)] == [False, True, False] and de_fora.con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"] == 0
    outra = Pagina(navegador, de_fora.site, monkeypatch)                                         # a segunda aba, aberta agora, com a B selecionada pela página
    outra.con = de_fora.con
    outra.abrir(processo)
    outra.passar(2.5)
    assert [m for _, m, _ in _na_tela(outra)] == [False, True, False]
    de_fora.pg.locator("#de-fora li.compra:visible label").nth(2).click()
    assert _gravada(de_fora)["chave_compra"] == C
    assert _gravada(outra)["chave_compra"] == C and outra.erros == []                          # quem não mexeu na segunda não desfaz a escolha da primeira
    de_fora.pg.go_back()                                                                         # o Voltar do navegador traz a escolha feita, e não uma seleção nova
    de_fora.passar(5)
    assert "Compra escolhida como modelo." in de_fora.pg.inner_text("#lista") and _na_tela(de_fora) == []


def _contagem_com(pagina, compras, escolha=None, **mais):  # noqa: F811
    """A busca de Contagem com o que o modelo disse, e a de fora com as 3 compras iguais."""
    _de_fora_com(pagina.site, *TRES)
    pagina.site.juiz(escolha, **mais)


@pytest.mark.parametrize("largura", [*LARGURAS, 320])
@pytest.mark.parametrize("onde", ["contagem achou", "contagem só parecida"])
def test_a_etiqueta_de_contagem_chega_depois_dentro_do_cartao_e_nada_anda(pagina, processo, compras, largura, onde):  # noqa: F811
    leite, so_parecida = compras["leite"], "parecida" in onde
    pagina.pg.set_viewport_size({"width": largura, "height": 900})
    _contagem_com(pagina, compras, **({"parecida": leite} if so_parecida else {"escolha": leite}))
    pagina.outras["relacoes"] = lambda campos: "segura"
    pagina.abrir(processo)
    pagina.passar(1)
    antes, sem = _caixas(pagina), _em_contagem(pagina)
    outras = [k for k in sem if k != leite]
    assert len(outras) == 2 and sem[leite][0] is not so_parecida and sem[leite][1][-1] == ("Parecida com o pedido" if so_parecida else "Mesma coisa que o pedido")
    assert not any("pedido" in e for k in outras for e in sem[k][1])                             # as outras duas estão como sempre foram
    # a pergunta sai uma vez, e só depois da resposta dos outros órgãos
    assert pagina.acoes[:4] == (["buscar", "de_fora", "relacoes"] if so_parecida else ["buscar", "relacoes"]) and len(pagina.presas) == 1
    pagina.site.relacoes = {outras[0]: "parecida", outras[1]: "nenhuma"}
    _soltar(pagina, 1)
    com = _em_contagem(pagina)
    assert [com[k][1][-1] for k in outras] == ["Parecida com o pedido", "Sem relação com o pedido"] and _caixas(pagina) == antes
    assert {k: v[0] for k, v in com.items()} == {k: v[0] for k, v in sem.items()} and [e[:-1] for _, e in (com[k] for k in outras)] == [sem[k][1] for k in outras]
    assert pagina.pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    pagina.passar(10)
    assert pagina.acoes.count("relacoes") == 1


@pytest.mark.parametrize("serve", [False, True])
def test_so_quando_nenhuma_de_contagem_serve_os_cartoes_dela_saem_sem_etiqueta(pagina, processo, compras, serve):  # noqa: F811
    """26/12/2026: 7 dos 10 erros da etiqueta vinham das páginas em que a busca recusa todas, e o alto da página já diz isso. Nas outras ela fica, também a de sem relação."""
    _contagem_com(pagina, compras, parecida=compras["leite"] if serve else None)
    pagina.site.documentos = {A: False, B: False, C: False}
    pagina.site.relacoes = dict.fromkeys(compras.values(), "nenhuma")
    pagina.abrir(processo)
    pagina.passar(4)
    etiquetas = {k: [e for e in tags if "pedido" in e] for k, (_, tags) in _em_contagem(pagina).items()}
    assert len(etiquetas) == 3 and etiquetas == {k: [] if not serve else ["Parecida com o pedido" if k == compras["leite"] else "Sem relação com o pedido"] for k in etiquetas}
    assert pagina.acoes.count("relacoes") == int(serve)
    # por dentro a relação continua no cartão, e a frase de que nada serve a lê
    por_dentro = pagina.pg.evaluate("() => [...document.querySelectorAll('section:has(#h-perto) li.compra')].map(c => c.getAttribute('data-relacao'))")
    assert por_dentro == ["parecida" if serve else "nenhuma", "nenhuma", "nenhuma"] and _sinal(pagina) == (SO_CONTAGEM if serve else NADA_SERVE)


@pytest.mark.parametrize("como", ["no clique, já com a lista", "no Trocar"])
def test_a_etiqueta_tambem_chega_na_pagina_que_ja_vem_com_a_lista(pagina, processo, compras, como):  # noqa: F811
    _contagem_com(pagina, compras, compras["leite"])
    if "Trocar" in como:
        pagina.abrir(processo)
        pagina.passar(1)
        pagina.pg.click("#lista >> text=Continuar com a selecionada")
        pagina.pg.wait_for_selector("text=vai para")
    pagina.acoes.clear()
    pagina.site.relacoes = {k: "parecida" for k in compras.values()}
    pagina.abrir(processo, "&trocar=1" if "Trocar" in como else "&lista=1")
    pagina.passar(1)
    assert "buscar" not in pagina.acoes and pagina.acoes[-1] == "relacoes" and pagina.acoes.count("relacoes") == 1
    assert {k: tags[-1] for k, (_, tags) in _em_contagem(pagina).items()} == {k: "Mesma coisa que o pedido" if k == compras["leite"] else "Parecida com o pedido" for k in _em_contagem(pagina)}
    assert [k for k, (marcada, _) in _em_contagem(pagina).items() if marcada] == [compras["leite"]]


@pytest.mark.parametrize("falha", ["não volta", "cai", "o modelo não responde"])
def test_sem_a_etiqueta_o_cartao_de_contagem_fica_como_sempre(pagina, processo, compras, falha):  # noqa: F811
    _contagem_com(pagina, compras, compras["leite"])
    if "modelo" not in falha:
        pagina.outras["relacoes"] = lambda campos: "segura" if "volta" in falha else "cai"
    pagina.abrir(processo)
    pagina.passar(1)
    antes, caixas = _em_contagem(pagina), _caixas(pagina)
    pagina.passar(30)
    assert _em_contagem(pagina) == antes and _caixas(pagina) == caixas and sum("pedido" in e for _, tags in antes.values() for e in tags) == 1


def test_a_escolha_em_contagem_no_instante_em_que_a_etiqueta_chega_e_da_pessoa(pagina, processo, compras):  # noqa: F811
    _contagem_com(pagina, compras, compras["leite"])
    pagina.outras["relacoes"] = lambda campos: "segura"
    pagina.abrir(processo)
    pagina.passar(1)
    outras = [k for k in _em_contagem(pagina) if k != compras["leite"]]
    pagina.site.relacoes = dict.fromkeys(outras, "nenhuma")
    rotulo = pagina.pg.locator(f'#lista li.compra:has(input[value="{outras[1]}"]) label')
    rotulo.scroll_into_view_if_needed()
    caixa = rotulo.bounding_box()
    pagina.pg.mouse.move(caixa["x"] + 30, caixa["y"] + 10)
    pagina.pg.mouse.down()
    _soltar(pagina, 1)
    pagina.pg.mouse.up()
    assert {k: v[0] for k, v in _em_contagem(pagina).items()} == {k: k == outras[1] for k in _em_contagem(pagina)} and _em_contagem(pagina)[outras[1]][1][-1] == "Sem relação com o pedido"


@pytest.mark.parametrize("fora", ["nenhuma compra", "três sem o documento"])
@pytest.mark.parametrize(("de_contagem", "frase"), [("a parecida tem", SO_CONTAGEM), ("nenhuma tem relação", NADA_SERVE), ("a etiqueta diz que não serve", NADA_SERVE), ("sem a etiqueta", SO_CONTAGEM)])
def test_a_frase_de_que_nada_serve_olha_tambem_as_de_contagem(pagina, processo, compras, con, fora, de_contagem, frase):  # noqa: F811
    """Com uma de Contagem que serve, dizer que não há nenhuma seria falso. A obra é a única das 4 de Contagem sem termo de referência."""
    pagina.con = con
    escolha = {"a parecida tem": compras["leite"], "nenhuma tem relação": None}.get(de_contagem, compras["obra"])
    _contagem_com(pagina, compras, parecida=escolha)
    pagina.site.documentos = {A: False, B: False, C: False}
    if fora == "nenhuma compra":
        pagina.site.resposta["resultado"] = {"situacao": "nenhuma", "compras": []}
    pagina.outras["relacoes"] = lambda campos: "segura" if escolha else "responde"
    pagina.abrir(processo)
    pagina.passar(4)
    if "etiqueta" in de_contagem:
        assert _sinal(pagina) == ""                                                              # a etiqueta das outras duas de Contagem ainda está para chegar
        pagina.site.relacoes = dict.fromkeys(_em_contagem(pagina), "nenhuma") if "diz" in de_contagem else None
        antes = _caixas(pagina)
        _soltar(pagina, 1)
        assert _caixas(pagina) == antes
    assert _sinal(pagina) == frase
    assert _sem_modelo(pagina) == [["rodape-da-escolha", frase == NADA_SERVE]]
    pagina.pg.click("button:text-is('Escrever sem modelo'):visible")
    pagina.pg.wait_for_selector("text=vai para")
    assert con.execute("SELECT origem FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()["origem"] == "sem_modelo"


def test_na_pagina_da_escolha_feita_que_nao_tem_a_barra_o_escrever_sem_modelo_fica_junto_da_frase(com_escolha, usuarios, compras, processo, con):  # noqa: F811
    com_escolha.site.ligar_a_busca_de_fora()
    com_escolha.site.resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": []}}
    # a obra não tem termo de referência, e a página oferece procurar em outros órgãos
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="contagem", chave_compra=compras["obra"], sugerida=None, mostradas=[compras["obra"]], texto_buscado="café")
    com_escolha.abrir(processo)
    com_escolha.pg.click("#de-fora button[type=submit]")
    playwright.expect(com_escolha.pg.get_by_text(parecidas.NADA_SERVE_NENHUMA)).to_be_visible()
    assert _sem_modelo(com_escolha) == [["junto da frase", True]]
    com_escolha.pg.click("button:text-is('Escrever sem modelo'):visible")
    com_escolha.pg.wait_for_selector("text=vai para")
    assert con.execute("SELECT origem FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()["origem"] == "sem_modelo"
