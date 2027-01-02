"""O pacote de interface nas telas do piloto, num navegador de verdade e sem janela (27/12/2026). O lado do servidor está em tests/test_pacote_de_interface.py.

Entrada: a tela inteira num endereço deste computador, sobre o banco de teste, com demora ou queda postas de propósito.
O que acontece: o teste clica e escreve como uma pessoa, e lê a tela, os pedidos que chegaram ao servidor e o que ficou gravado.
Saída: um clique vale um envio, a espera aparece no botão, o erro sai embaixo do campo, o que foi escrito volta, e a pessoa volta para onde estava.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
from __future__ import annotations

import base64
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import orcamento_da_prefeitura
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato import troca_do_item
from tests import test_compra_em_andamento as em_andamento
from tests.test_compra_em_andamento import PARTES
from tests.test_espera_no_navegador import navegador, pedido_cortado  # noqa: F401 - a fixture do navegador
from tests.test_telas_sem_corte_no_navegador import CHAVE, con  # noqa: F401 - o banco com as pessoas, o catálogo e as compras

playwright = pytest.importorskip("playwright.sync_api")
expect, B, SEGREDO = playwright.expect, tela.BASE_PADRAO, "s" * 40


class Casa:
    """O site no computador: `demora` segura cada página, `cai` derruba os próximos envios antes de gravar, e `grava_e_cai` grava e perde a resposta."""

    def __init__(self, con):  # noqa: F811
        self.fonte, self.demora, self.cai, self.grava_e_cai, self.pedidos = tela.fonte_direta(con), 0.0, 0, 0, []
        self.con = con
        casa, self.vez = self, threading.Lock()      # o Safari abre conexão sem pedir nada, e um servidor de uma linha só pararia nela. O banco atende um de cada vez

        class Porta(BaseHTTPRequestHandler):
            def _atende(self):
                partes, metodo = urlsplit(self.path), self.command
                corpo = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
                evento = {"rawPath": partes.path, "rawQueryString": partes.query, "body": corpo, "requestContext": {"http": {"method": metodo}}, "headers": dict(self.headers.items()),
                          "cookies": [c.strip() for c in (self.headers.get("cookie") or "").split(";") if c.strip()]}
                campos = {k: v[0] for k, v in parse_qs(corpo).items()}
                if "/static/" not in partes.path:
                    casa.pedidos.append((metodo, partes.path.removeprefix(B), campos))
                    time.sleep(casa.demora)
                envio = metodo == "POST" and campos.get("acao") not in ("linha", "escolher", "medidas", "modelo", "as_tres", "rascunho")      # o que a página pergunta e guarda sozinha não é envio da pessoa
                if envio and casa.cai:
                    casa.cai -= 1
                    r = tela.resposta_da_queda(evento, B)
                else:
                    with casa.vez:
                        r = tela.tratar(evento, casa.fonte, SEGREDO, B)
                    if envio and casa.grava_e_cai:
                        casa.grava_e_cai -= 1
                        r = tela.resposta_da_queda(evento, B)
                dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
                try:
                    self.send_response(r["statusCode"])
                    for k, v in [*r["headers"].items(), *(("set-cookie", c.replace("; Secure", "")) for c in r.get("cookies", [])), ("content-length", str(len(dados)))]:
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(dados)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            do_GET = do_POST = do_HEAD = _atende

            def log_message(self, *_a):
                pass
        self.porta = ThreadingHTTPServer(("127.0.0.1", 0), Porta)
        threading.Thread(target=self.porta.serve_forever, daemon=True).start()
        self.raiz = f"http://127.0.0.1:{self.porta.server_port}{B}"

    def le(self, consulta):
        """A leitura do teste espera a vez dela. O servidor usa a mesma conexão, e no meio de um pedido ela correria com o acesso de quem está na página."""
        with self.vez:
            return self.con.execute(consulta).fetchall()

    def quantos(self, metodo, rota, **campos):
        return len([1 for m, r, c in self.pedidos if (m, r) == (metodo, rota) and all(c.get(k) == v for k, v in campos.items())])


class Pessoa:
    def __init__(self, casa, navegador, quem="central", entra=True, **contexto):  # noqa: F811
        self.casa, self.erros = casa, []
        self.ctx = navegador.new_context(**{"locale": "pt-BR", "viewport": {"width": 1280, "height": 800}, "reduced_motion": "reduce", **contexto})
        self.aba()
        if entra:
            self.abrir("/entrar")
            self.entrar(quem)

    def aba(self):
        self.pg = self.ctx.new_page()
        self.pg.set_default_timeout(10_000)
        # o motor do Chrome avisa quando a página seguinte corta a troca com movimento, e nada se perde (tests/test_espera_no_navegador.py)
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)) if "Transition was skipped" not in str(e) and not pedido_cortado(e) else None)

    def continua_o_pedido(self):
        """O Novo pedido abre sempre vazio, e o que ficou pela metade volta pelo Continuar da lista Compras (02/01/2027)."""
        self.abrir("/compras")
        self.pg.locator("[data-pela-metade]").get_by_role("link", name=re.compile("Continuar o pedido")).first.click()
        self.pg.wait_for_url(re.compile(r"/pedido(\?|$)"))

    def abrir(self, rota):
        self.pg.goto(self.casa.raiz + rota)

    def entrar(self, quem="central"):
        self.pg.fill("#email", f"{quem}@teste.invalid")
        self.pg.fill("#senha", CHAVE)
        self.pg.click("form button[type=submit]")
        self.pg.wait_for_url(lambda u: "/entrar" not in u)

    def clicar(self, seletor, vezes=1):
        """O mouse no meio do botão, sem esperar que ele aceite o clique."""
        alvo = self.pg.locator(seletor)
        alvo.scroll_into_view_if_needed()
        c = alvo.bounding_box()
        for _ in range(vezes):
            self.pg.mouse.click(c["x"] + c["width"] / 2, c["y"] + c["height"] / 2)

    def anota(self, seletor, quando=130):
        """Guarda na aba como o elemento estava `quando` milissegundos depois do clique. Lê-se na página seguinte, com `anotado`."""
        self.pg.evaluate("""([s, ms]) => document.addEventListener('click', () => setTimeout(() => { const e = document.querySelector(s), c = getComputedStyle(e);
            sessionStorage.setItem('anotado', JSON.stringify([e.innerText.trim(), e.getAttribute('aria-disabled'), c.backgroundColor, !!e.querySelector('.ui-roda'),
              document.querySelector('main').hasAttribute('data-ui-coberta')])); }, ms), { capture: true, once: true })""", [seletor, quando])

    def anotado(self):
        return self.pg.evaluate("JSON.parse(sessionStorage.getItem('anotado'))")

    def escrever(self, n, texto, quantidade="2"):
        self.pg.fill(f"#t_{n}", texto)
        self.pg.fill(f"#n_{n}", quantidade)


def _abertos(con, consulta: str = "SELECT id, referencia FROM processo") -> list:
    """Os pedidos no banco. O servidor do teste usa esta mesma conexão, e a página Complete o pedido continua perguntando depois de abrir: a consulta que cai no meio de uma leitura dela corre com o
    acesso de quem está na página, e não vê nenhum pedido. Por isso a lista vazia é lida de novo, por até 5 segundos."""
    ate = time.time() + 5
    while not (achados := con.execute(consulta).fetchall()) and time.time() < ate:
        time.sleep(0.05)
    return achados


@pytest.fixture
def casa(con):  # noqa: F811
    aberta = Casa(con)
    yield aberta
    aberta.porta.shutdown()
    aberta.porta.server_close()


@pytest.fixture
def pessoa(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador)
    yield p
    assert p.erros == []


NO_ALTO_DO_PEDIDO = ".cabeca-compra + .sub"      # o número do pedido e a hora em que ele abriu, embaixo do nome da página. O aviso verde saiu (Ramon, 02/01/2027, ponto 71.1)
AVANCA = re.compile("^(Avançar para a próxima etapa|Continuar a compra)$")      # o mesmo botão da página do pedido, na etapa 1 e depois dela
NA_COMPRA = re.compile(r"/compra\?processo=")
CPF = "123.456.789" + "-09"      # inventado, e partido em dois porque a conferência de segredo barra o número inteiro
CINZA = "rgb(205, 212, 218)"
LARGO = """() => { const raiz = document.documentElement, w = raiz.clientWidth, passa = () => raiz.scrollWidth > w;
  if (!passa()) return [];
  const culpados = [...document.querySelectorAll('body *')].filter(e => { const antes = e.style.display; e.style.setProperty('display', 'none', 'important'); const some = !passa(); e.style.display = antes; return some; });
  return ['a janela rola de lado: ' + raiz.scrollWidth + ' de ' + w].concat(culpados.slice(-3).map(e => e.outerHTML.slice(0, 160))); }"""      # quem estica a página, do mais de fora ao mais de dentro


# ---------------------------------------------------------------------------------------------------------
# A espera e o clique repetido (1, 2, 10 e 11 do catálogo).

def test_cinco_cliques_em_entrar_mandam_um_envio_e_o_botao_fica_cinza_na_hora(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, entra=False)
    p.abrir("/entrar")
    assert p.pg.evaluate("document.activeElement.id") == "email"                                 # o cursor já está no primeiro campo (19)
    p.pg.fill("#email", "central@teste.invalid"), p.pg.fill("#senha", CHAVE)
    casa.demora = 0.8
    p.anota("form button[type=submit]")
    p.clicar("form button[type=submit]", 5)
    p.pg.wait_for_url(lambda u: "/entrar" not in u)
    assert p.anotado()[:4] == ["Entrar", "true", CINZA, True] and casa.quantos("POST", "/entrar") == 1


def test_o_clique_no_menu_responde_na_hora_cobre_a_pagina_de_cinza_e_vai_uma_vez_so(pessoa, casa):
    casa.demora = 1.0
    casa.pedidos.clear()
    pessoa.anota("nav.lateral a[href$='/usuarios']", 600)
    pessoa.clicar("nav.lateral a[href$='/usuarios']", 4)
    pessoa.pg.wait_for_url("**/usuarios")
    assert pessoa.anotado() == ["Usuários", "true", CINZA, True, True] and casa.quantos("GET", "/usuarios") == 1


def test_quatro_cliques_em_abrir_pedido_gravam_um_pedido_e_a_pagina_dele_diz_o_numero(casa, navegador, con):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    casa.demora = 0.6
    p.clicar("button[value=abrir]", 4)
    p.pg.wait_for_url("**/completar?processo=*")
    gravado = _abertos(con)
    assert len(gravado) == 1 and casa.quantos("POST", "/pedido", acao="abrir") == 1
    expect(p.pg.locator(NO_ALTO_DO_PEDIDO)).to_contain_text(f"{gravado[0]['referencia']}, aberto")
    expect(p.pg).not_to_have_url(re.compile("feito="))
    casa.demora = 0
    p.pg.reload()
    expect(p.pg.locator("h1")).to_have_text("Documento do pedido")
    assert p.pg.locator(".ui-aviso").count() == 0
    p.pg.locator(".fita a.nome").click()                                                          # quem para no meio acha o pedido guardado, e a página da compra diz o que falta
    expect(p.pg.locator("h1")).to_have_text("O que foi pedido (1)"), expect(p.pg.locator(".fita a.nome")).to_have_text("2 bola futsal")
    expect(p.pg.locator("#responder h2")).to_contain_text("Falta completar o pedido.")
    p.abrir("/pedido")
    assert p.pg.input_value("#t_1") == "" and p.erros == []                                      # o rascunho do pedido aberto não volta


# ---------------------------------------------------------------------------------------------------------
# O erro no campo (14, 15 e 16).

def test_a_frase_do_erro_sai_quando_a_pessoa_deixa_o_campo_e_some_quando_ela_conserta(pessoa):
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    pg.click("#u-email")
    pg.keyboard.type("ana@contagem")
    erro = pg.locator("#u-email ~ .ui-erro")
    assert erro.count() == 0                                                                     # nunca enquanto ela escreve
    pg.keyboard.press("Tab")
    expect(erro).to_have_text(visual.AVISO_DO_EMAIL)
    assert pg.locator("#u-email").get_attribute("aria-invalid") == "true" and pg.locator("#u-email").get_attribute("aria-describedby") == erro.get_attribute("id")
    pg.click("#u-email")
    pg.keyboard.press("End")
    pg.keyboard.type(".mg.gov.br")
    expect(erro).to_have_count(0)
    pg.fill("#u-senha", "curta")
    pg.keyboard.press("Tab")                                                                     # o primeiro Tab para no Mostrar, que ainda é do campo
    assert pg.locator("form[aria-label='Novo usuário'] .ui-erro").count() == 0
    pg.keyboard.press("Tab")
    expect(pg.locator("form[aria-label='Novo usuário'] .ui-erro")).to_have_text("A senha precisa de pelo menos 10 caracteres.")


def test_com_varios_erros_a_caixa_do_alto_leva_a_cada_campo(pessoa, casa):
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    casa.pedidos.clear()
    pg.click("text=Cadastrar usuário")
    linhas = pg.locator(".ui-resumo li a")
    assert linhas.count() == 5 and casa.quantos("POST", "/usuarios") == 0
    for n, campo in enumerate(("u-nome", "u-email", "u-secretaria-ui", "u-senha", "u-senha2")):
        linhas.nth(n).click()
        assert pg.evaluate("document.activeElement.id") == campo


def test_o_erro_que_so_o_servidor_acha_volta_no_campo_com_o_resto_preenchido(pessoa):
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    pg.evaluate("document.querySelectorAll('[data-email-cadastrado]').forEach(e => e.removeAttribute('data-email-cadastrado'))")      # outra pessoa cadastrou agora há pouco
    pg.fill("#u-nome", "Ana"), pg.fill("#u-email", "saude@teste.invalid"), pg.fill("#u-secretaria-ui", "saude"), pg.keyboard.press("Tab")
    pg.fill("#u-senha", CHAVE), pg.fill("#u-senha2", CHAVE)
    pg.click("text=Cadastrar usuário")
    expect(pg.locator("#u-email ~ .ui-erro")).to_have_text(visual.EMAIL_REPETIDO)
    assert pg.locator(".br-message.danger").is_hidden() and pg.evaluate("document.activeElement.id") == "u-email"
    assert (pg.input_value("#u-nome"), pg.input_value("#u-secretaria"), pg.input_value("#u-secretaria-ui")) == ("Ana", "saude", "Secretaria Municipal de Saúde")


def test_a_senha_errada_devolve_o_email_e_poe_o_cursor_na_senha(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, entra=False)
    p.abrir("/entrar")
    p.pg.fill("#email", "central@teste.invalid"), p.pg.fill("#senha", "errada-errada")
    p.pg.click("form button[type=submit]")
    expect(p.pg.locator(".br-message.danger")).to_be_visible()
    assert (p.pg.input_value("#email"), p.pg.input_value("#senha"), p.pg.evaluate("document.activeElement.id")) == ("central@teste.invalid", "", "senha")


# ---------------------------------------------------------------------------------------------------------
# O que foi escrito não se perde (3, 16, 20, 21 e 46).

CPF = "123.456.789-" + "09"      # inventado, e partido para a trava de dado pessoal da CI não o ler como um de verdade


def test_o_rascunho_volta_com_todas_as_linhas_e_com_o_item_que_a_pessoa_escolheu(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    for n in range(1, 8):
        if n > visual.LINHAS_QUE_ABREM:
            p.pg.click("[data-mais-uma]")
        p.escrever(n, f"bola futsal {n}" if n < 7 else "exame de " + CPF, str(n))
    p.pg.click("#i_1-campo")
    p.pg.keyboard.press("Escape")
    p.pg.locator("tr[data-linha='1'] [data-outro-item]").click()                        # a pessoa deixou a linha 1 sem item do catálogo
    p.pg.fill("#u_2-ui", "metro cub")
    p.pg.keyboard.press("Tab")
    expect(p.pg.locator(".ui-rascunho")).to_contain_text("O rascunho foi salvo às")
    p.pg.wait_for_timeout(900)
    guardado = p.pg.evaluate("JSON.stringify(localStorage)")
    assert "bola futsal 6" in guardado and CPF not in guardado                       # o CPF não fica guardado no computador
    p.pg.close(), p.aba()
    p.continua_o_pedido()
    expect(p.pg.locator(".ui-rascunho")).to_contain_text("Recuperamos o rascunho de")
    assert [p.pg.input_value(f"#t_{n}") for n in range(1, 8)] == [*(f"bola futsal {n}" for n in range(1, 7)), ""] and p.pg.input_value("#n_7") == "7"
    expect(p.pg.locator("select#i_6")).to_have_count(1)
    assert (p.pg.input_value("#i_1"), p.pg.input_value("#i_2"), p.pg.input_value("#u_2")) == (visual.SEM_ITEM, p.pg.input_value("#i_6"), "metro cúbico") and p.erros == []
    p.pg.click("text=Sair")                                                                       # o pedido pela metade espera por ela, e some quando outra pessoa entra
    expect(p.pg.locator(".ui-faixa")).to_contain_text("Você saiu do sistema.")
    p.entrar("central")
    p.pg.wait_for_function("() => document.querySelector('form[data-ui-sair]') && !(JSON.stringify(localStorage) + JSON.stringify(sessionStorage)).includes('bola futsal')")


@pytest.mark.parametrize("largura", [1385, 390])
def test_o_pedido_aberto_limpa_o_novo_pedido_e_o_que_ainda_nao_abriu_volta(casa, navegador, con, largura):  # noqa: F811
    """02/01/2027: a página do pedido saiu sem o aviso de pedido aberto, que apagava o rascunho, e o texto já enviado voltava no pedido seguinte."""
    p = Pessoa(casa, navegador, "saude", viewport={"width": largura, "height": 900})
    textos = lambda: [c.input_value() for c in p.pg.locator("textarea[name^=t_]").all()]  # noqa: E731
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "7"), p.escrever(2, "starship", "10")
    p.pg.click("h1")
    expect(p.pg.locator("tr[data-linha='2'] [data-outro-item]")).to_be_visible()
    expect(p.pg.locator(".ui-rascunho")).to_contain_text("O rascunho foi salvo às")
    p.pg.click("button[value=abrir]")
    p.pg.wait_for_url(re.compile("/completar"))
    assert len(_abertos(con)) == 1
    p.pg.wait_for_function("() => !location.search.includes('feito')")                        # abrir esta página de novo não apaga o rascunho seguinte
    p.abrir("/pedido")
    p.pg.wait_for_timeout(800)
    assert set(textos()) == {""} and p.pg.input_value("#n_1") == "" and p.pg.locator("[data-outro-item]:visible").count() == 0
    p.escrever(1, "foguete", "3")
    p.pg.click("h1")
    p.pg.wait_for_timeout(900)
    p.abrir("/pedido")
    p.pg.wait_for_timeout(800)
    assert set(textos()) == {""}, "o Novo pedido abre vazio, também com um pedido pela metade"
    p.continua_o_pedido()
    expect(p.pg.locator("#t_1")).to_have_value("foguete")
    assert p.pg.input_value("#n_1") == "3" and p.erros == []


@pytest.mark.parametrize("largura", [1385, 390])
def test_o_pedido_editado_e_salvo_nao_deixa_rascunho_para_nenhum_outro(casa, navegador, con, largura):  # noqa: F811
    if not troca_do_item.no_banco(con):
        pytest.skip("a edição do pedido depende das migrações 0077 e 0078")
    p = Pessoa(casa, navegador, "saude", viewport={"width": largura, "height": 900})
    textos = lambda: [c.input_value() for c in p.pg.locator("textarea[name^=t_]").all() if c.input_value()]  # noqa: E731
    guardado = lambda: p.pg.evaluate("[...Object.entries(localStorage), ...Object.entries(sessionStorage)].filter(([k]) => /rascunho|ui:envio/.test(k)).map(([k, v]) => k + ' ' + v)")  # noqa: E731
    numeros = []
    for texto in ("starship", "foguete"):
        p.abrir("/pedido")
        p.escrever(1, texto, "7")
        p.pg.click("h1")
        expect(p.pg.locator("tr[data-linha='1'] [data-outro-item]")).to_be_visible()
        p.pg.click("button[value=abrir]")
        p.pg.wait_for_url(re.compile("/completar"))
        numeros.append(re.search(r"processo=(\d+)", p.pg.url)[1])
    for k, novo in enumerate(("capsula dragon", "")):                                     # a segunda vez salva só a quantidade
        p.abrir(f"/pedido?troca={numeros[0]}")
        expect(p.pg.locator("#t_1")).to_have_value("starship" if k == 0 else "capsula dragon")
        if novo:
            p.escrever(1, novo, "8")
        else:
            p.pg.fill("#n_1", "9")
        p.pg.click("h1")
        expect(p.pg.locator("tr[data-linha='1'] [data-outro-item]")).to_be_visible()
        p.pg.wait_for_timeout(900)
        assert guardado(), "a edição que ainda não foi salva fica guardada"
        p.pg.click("button[value=abrir]")
        p.pg.wait_for_url(re.compile("/completar"))
        p.pg.wait_for_timeout(300)
        assert guardado() == []
        p.abrir("/pedido")
        p.pg.wait_for_timeout(500)
        assert textos() == []
        p.abrir(f"/pedido?troca={numeros[1]}")
        p.pg.wait_for_timeout(500)
        assert textos() == ["foguete"] and p.pg.input_value("#n_1") == "7"
        p.abrir(f"/pedido?troca={numeros[0]}")
        p.pg.wait_for_timeout(500)
        assert textos() == ["capsula dragon"] and p.pg.input_value("#n_1") == ("8" if k == 0 else "9")
    assert p.erros == []


QUEDAS = pytest.mark.parametrize("queda", ["cai", "grava_e_cai"], ids=["caiu antes de gravar", "gravou e a resposta se perdeu"])


@QUEDAS
def test_o_pedido_que_cai_no_envio_fica_guardado_sai_de_novo_sozinho_e_grava_um(casa, navegador, con, queda):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "7")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    setattr(casa, queda, 1)
    p.pg.click("button[value=abrir]")
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    assert "de novo" not in p.pg.inner_text("body") and len(con.execute("SELECT 1 FROM processo").fetchall()) == (queda == "grava_e_cai")
    expect(p.pg.locator(NO_ALTO_DO_PEDIDO)).to_contain_text(re.compile(r"PED-\d{4}-\w+, aberto"))      # ninguém clicou outra vez
    envios = [c for _, _, c in casa.pedidos if c.get("acao") == "abrir"]
    assert len(_abertos(con)) == 1 and len(envios) == 2 and len({c["pagina"] for c in envios}) == 1 and envios[1]["t_1"] == "bola futsal"
    p.abrir("/pedido")                                                                             # o envio deu certo, e o formulário abre em branco e sem aviso de queda
    assert p.pg.input_value("#t_1") == "" and p.pg.locator(".ui-faixa").count() == 0 and p.erros == []


@QUEDAS
def test_o_cadastro_que_cai_no_envio_nao_sai_da_pagina_guarda_a_senha_e_entra_uma_vez(pessoa, casa, con, queda):  # noqa: F811
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    pg.fill("#u-nome", "Ana"), pg.fill("#u-email", "ana@teste.invalid"), pg.select_option("#u-papel", "central"), pg.fill("#u-senha", CHAVE), pg.fill("#u-senha2", CHAVE)
    setattr(casa, queda, 1)
    pg.click("text=Cadastrar usuário")
    expect(pg.locator(".ui-faixa")).to_contain_text(visual.SAI_SOZINHO)
    assert [pg.input_value(c) for c in ("#u-nome", "#u-email", "#u-papel", "#u-senha", "#u-senha2")] == ["Ana", "ana@teste.invalid", "central", CHAVE, CHAVE]
    assert pg.evaluate("document.querySelector('#u-nome').closest('[inert]') !== null && document.querySelector('.ui-faixa').closest('[inert]') === null")      # nada muda enquanto espera, e a frase se lê
    pg.wait_for_url(re.compile("feito=criado"))
    assert len(con.execute("SELECT 1 FROM usuario WHERE email = 'ana@teste.invalid'").fetchall()) == 1 and casa.quantos("POST", "/usuarios") == 2 and pessoa.erros == []
    outra = Pessoa(casa, pessoa.ctx.browser, "ana")                                                 # a senha que ela escreveu uma vez só vale
    assert "/entrar" not in outra.pg.url


@QUEDAS
def test_a_troca_da_propria_senha_que_cai_no_envio_guarda_as_tres_e_vale_uma_vez(pessoa, casa, con, queda):  # noqa: F811
    pg, nova = pessoa.pg, "outra senha bem comprida 9"
    pessoa.abrir("/minha-senha")
    pg.fill("#s-atual", CHAVE), pg.fill("#s-senha", nova), pg.fill("#s-senha2", nova)
    setattr(casa, queda, 1)
    pg.click("text=Trocar a minha senha >> visible=true")
    expect(pg.locator(".ui-faixa")).to_contain_text(visual.SAI_SOZINHO)
    assert [pg.input_value(c) for c in ("#s-atual", "#s-senha", "#s-senha2")] == [CHAVE, nova, nova]
    # a troca encerra as sessões. Se ela já tinha sido gravada, o envio repetido chega com a sessão encerrada, e a pessoa entra com a senha nova
    pg.wait_for_url(re.compile("feito=trocada" if queda == "cai" else "/entrar"))
    assert casa.quantos("POST", "/minha-senha") == 2 and pessoa.erros == []
    if queda == "grava_e_cai":
        pg.fill("#email", "central@teste.invalid"), pg.fill("#senha", nova)
        pg.click("form button[type=submit]")
        pg.wait_for_url(lambda u: "/entrar" not in u)


def _na_requisicao(casa, monkeypatch):
    """(quem pede, o endereço da página da requisição de uma compra na etapa 6). É nela que se escreve o número do SEI (Ramon, 02/01/2027, ponto 73.11)."""
    monkeypatch.setattr(em_andamento, "chamar", lambda op, **campos: {"ok": True, "resultado": casa.fonte._chamar(op, campos)})
    saude, central = (casa.fonte.entrar(f"{quem}@teste.invalid", CHAVE)["usuario"]["id"] for quem in ("saude", "central"))
    compra = em_andamento.abrir(saude)
    em_andamento.ate(saude, central, compra, "requisicao")
    em_andamento.escrever(saude, compra, "requisicao")
    return saude, f"/documento?processo={compra}&tipo=requisicao"


def _o_texto_voltou(pg):
    """A página diz que o que a pessoa escreveu está de volta: pela faixa do pacote de interface ou pela frase do formulário, a que chegar primeiro."""
    expect(pg.locator(".ui-faixa:visible, [data-voltou]:visible").filter(has_text="está de volta").first).to_be_visible()


@QUEDAS
def test_o_campo_da_compra_que_cai_no_envio_grava_sozinho(casa, navegador, con, monkeypatch, queda):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    dono, requisicao = _na_requisicao(casa, monkeypatch)
    p.abrir(requisicao)
    p.pg.fill("#c-sei", "2026.0001")
    setattr(casa, queda, 1)
    p.pg.click("#sei button[type=submit]")
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    expect(p.pg.locator(".ui-aviso")).to_contain_text("Número do SEI gravado.")
    assert "2026.0001" in p.pg.inner_text("main") and casa.quantos("POST", "/documento", processo_no_sei="2026.0001") == 2 and p.erros == []
    assert len(con.execute("SELECT 1 FROM envio_da_tela").fetchall()) == 1


def test_quem_sai_da_pagina_que_guarda_o_envio_acha_o_texto_no_formulario(casa, navegador, con):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "7")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    casa.cai = 1
    p.pg.click("button[value=abrir]")
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    p.continua_o_pedido()
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    assert (p.pg.input_value("#t_1"), p.pg.input_value("#n_1")) == ("bola futsal", "7") and not con.execute("SELECT 1 FROM processo").fetchall()


def test_o_envio_que_cai_sempre_para_depois_de_tres_e_o_texto_volta_no_formulario(casa, navegador, con):  # noqa: F811
    """O sistema está de pé e só este envio cai. A página não insiste para sempre: ela abre a lista, e o que a pessoa escreveu espera por ela no formulário."""
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "7")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    casa.cai = 9
    p.pg.click("button[value=abrir]")
    p.pg.wait_for_url("**/compras/compras", timeout=30_000)
    assert casa.quantos("POST", "/pedido", acao="abrir") == 4 and not con.execute("SELECT 1 FROM processo").fetchall()
    expect(p.pg.locator(".ui-faixa")).to_contain_text("está guardado, e volta quando você abrir Novo pedido")      # o que aconteceu, e onde está o texto
    casa.cai = 0
    p.continua_o_pedido()
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    assert (p.pg.input_value("#t_1"), p.pg.input_value("#n_1")) == ("bola futsal", "7")


@QUEDAS
def test_quem_entra_de_novo_em_outra_aba_enquanto_a_pagina_espera_nao_perde_o_texto(casa, navegador, con, monkeypatch, queda):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    dono, requisicao = _na_requisicao(casa, monkeypatch)
    p.abrir(requisicao)
    p.pg.fill("#c-sei", "2026.0001")
    setattr(casa, queda, 1)
    p.pg.click("#sei button[type=submit]")
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    velho = next(c for c in p.ctx.cookies() if c["name"] == tela.COOKIE)
    p.ctx.add_cookies([{**velho, "value": tela.abrir_sessao(SEGREDO, dono)}])
    expect(p.pg.locator("#c-sei")).to_have_value("2026.0001")
    assert casa.quantos("POST", "/documento", acao="anotar_o_sei") == 2 and "Envio recusado" not in p.pg.inner_text("main") and p.erros == []
    if queda == "cai":
        _o_texto_voltou(p.pg)
        assert not casa.le("SELECT 1 FROM envio_da_tela")
        p.pg.click("#sei button[type=submit]")                                                          # a pessoa salva, e grava uma vez
        expect(p.pg.locator(".ui-aviso")).to_contain_text("Número do SEI gravado.")
    assert len(casa.le("SELECT 1 FROM envio_da_tela")) == 1


def _evento(sessao, campos, **cabecalhos):
    from urllib.parse import urlencode
    return {"rawPath": f"{B}/compra", "rawQueryString": "", "body": urlencode(campos), "requestContext": {"http": {"method": "POST"}},
            "headers": {"content-type": "application/x-www-form-urlencoded", **cabecalhos}, "cookies": [f"{tela.COOKIE}={sessao}"]}


def test_so_o_reenvio_da_pagina_volta_e_o_registro_diz_que_foi_recusado(con, monkeypatch):  # noqa: F811
    fonte, linhas = tela.fonte_direta(con), []
    monkeypatch.setattr(tela.Fonte, "registrar", lambda self, linha: linhas.append(linha))
    dono = fonte.entrar("central@teste.invalid", CHAVE)["usuario"]["id"]
    nova = tela.abrir_sessao(SEGREDO, dono)
    velho = tela.token_do_formulario(SEGREDO, tela.abrir_sessao(SEGREDO, dono))
    campos = {"token": velho, "acao": "aprovou", "por": "autoridade", "etapa": "aprovacoes", "processo": "5", "ui_envio": "3f1c9a52-7b0e-4f6d-9c1a-aa0000000001"}
    comum = tela.tratar(_evento(nova, campos), fonte, SEGREDO, B)
    assert comum["statusCode"] == 403 and "Envio recusado" in comum["body"]
    volta = tela.tratar(_evento(nova, {**campos, "reenvio": "1"}), fonte, SEGREDO, B)
    assert (volta["statusCode"], volta["headers"].get("location")) == (303, f"{B}/compra?processo=5") and "registro" not in volta
    na_pagina = tela.tratar(_evento(nova, {**campos, "reenvio": "1"}, **{"x-requested-with": "interface"}), fonte, SEGREDO, B)
    assert na_pagina["statusCode"] == 403 and json.loads(na_pagina["body"]) == {"aviso": tela.SEM_SABER}      # a primeira vez pode ter sido gravada
    assert [l["o_que"] for l in linhas] == ["recusado"] * 3


def _so_falta_escrever(casa, dono, compra):
    """A verba sai da lei do orçamento, o cargo e a matrícula saem do cadastro, e a compra segue sem modelo. Assim o Avançar não pergunta por campo vazio, e o teste fala só do texto que volta."""
    with casa.vez:
        orcamento_da_prefeitura.carregar(casa.con)
        casa.con.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE papel = 'secretaria'")
        casa.fonte._chamar("compras_para_escolher.escolher", {"usuario_id": dono, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "bola"})


GUARDADOS_NA_ABA = "Object.keys(sessionStorage).filter(k => k === 'ui:envio' || k.startsWith('completar:'))"


@pytest.mark.parametrize("queda", ["cai", "grava_e_cai", "cai sempre"], ids=["caiu uma vez", "gravou e a resposta se perdeu", "caiu sempre"])
def test_complete_o_pedido_que_cai_no_envio_volta_uma_vez_com_o_texto_mais_novo(casa, navegador, con, queda):  # noqa: F811
    """O rascunho do banco tem o texto de antes, e o envio que caiu leva o mais novo. Volta um só, o mais novo, e os dois somem quando o envio é aceito."""
    p, antes, novo = Pessoa(casa, navegador, "saude"), "O motivo de antes, que foi para o rascunho.", "O motivo mais novo, que saiu no envio."
    dono = casa.fonte.entrar("saude@teste.invalid", CHAVE)["usuario"]["id"]
    compra = casa.fonte.abrir_pedido(dono, "saude", [{"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "bola", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "bola"}}], "pacote")["id"]
    _so_falta_escrever(casa, dono, compra)
    p.abrir(f"/completar?processo={compra}")
    p.pg.fill("[name=endereco]", "Rua das Compras, 100, Centro")
    # à vista ou recolhida. Achar e marcar vão num passo só: em dois, a resposta do modelo trocava o campo no meio, e o teste marcava o que já tinha saído da página
    p.pg.evaluate("""() => { ['[name=plano][value=sim]', '[name=aconteceu][value=acabou]'].forEach(qual => { const r = document.querySelector(qual); r.checked = true;
                             ['input', 'change'].forEach(q => r.dispatchEvent(new Event(q, { bubbles: true }))); }); }""")
    with p.pg.expect_response(lambda r: "acao=rascunho" in (r.request.post_data or ""), timeout=20_000):
        p.pg.fill("#motivo", antes)
    p.pg.fill("#motivo", novo)
    setattr(casa, "cai" if queda == "cai sempre" else queda, 4 if queda == "cai sempre" else 1)
    p.pg.get_by_role("button", name=AVANCA).click()
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    envios = lambda: [c for m, r, c in casa.pedidos if (m, r) == ("POST", "/completar") and "ui_envio" in c]
    motivos = "SELECT valor FROM complemento_do_pedido WHERE assunto = 'motivo' AND confirmado"
    confirmados = lambda: [(json.loads(v) if isinstance(v, str) else v)["motivo"] for (v,) in casa.le(motivos)]
    if queda == "cai sempre":
        p.pg.wait_for_function("() => document.querySelector('#conteudo') && !document.querySelector('[data-volta]')", timeout=40_000)      # depois da quarta vez ela abre a página
        assert len(envios()) == 4 and not casa.le(motivos)
        if "/completar" not in p.pg.url:
            p.abrir(f"/completar?processo={compra}")
        expect(p.pg.locator("#motivo")).to_have_value(novo)
        ditas = p.pg.locator(".ui-faixa:visible, [data-rascunho]:visible").all_inner_texts()
        assert len(ditas) == 1 and "ainda não foi confirmado" in ditas[0], ditas            # uma frase só, a do servidor
        p.abrir("/compras")                                                                        # ela sai sem mexer em nada
        p.abrir(f"/completar?processo={compra}")
        expect(p.pg.locator("#motivo")).to_have_value(novo)
        p.pg.get_by_role("button", name=AVANCA).click()
    p.pg.wait_for_url(NA_COMPRA, timeout=20_000)
    assert len({c["ui_envio"] for c in envios()[:2]}) == 1 and confirmados() == [novo]
    assert p.pg.evaluate(GUARDADOS_NA_ABA) == [] and novo not in str(casa.le("SELECT resposta::text FROM envio_da_tela"))
    p.abrir(f"/completar?processo={compra}")
    expect(p.pg.locator("#motivo")).to_have_value(novo)
    assert p.pg.locator(".ui-faixa:visible, [data-rascunho]:visible").count() == 0 and p.erros == []


# escrever e clicar vão num passo só: em dois, numa máquina lenta, o rascunho saía antes do clique, e com a sessão vencida era ele que levava a pessoa à entrada
ESCREVE_E_CONFIRMA = """([motivo, clica]) => { const forma = document.querySelector('[data-completar]'), plano = forma.querySelector('[name=plano][value=sim]');
  const mexe = (c) => ['input', 'change'].forEach(q => c.dispatchEvent(new Event(q, { bubbles: true })));
  const acabou = forma.querySelector('[name=aconteceu][value=acabou]');          // o clique escreve a frase, e o texto dela entra no lugar
  plano.checked = acabou.checked = true; mexe(plano); mexe(acabou);
  Object.entries({ endereco: 'Rua das Compras, 100, Centro', motivo }).forEach(([nome, texto]) => { forma.elements[nome].value = texto; mexe(forma.elements[nome]); });
  if (clica) forma.querySelector('button[value=confirmar]').click(); }"""
# a cópia que a aba guarda vale 60 segundos. Aqui ela envelhece na hora, e o teste não espera
ENVELHECE_A_COPIA = """() => Object.keys(sessionStorage).filter(k => k.startsWith('completar:')).forEach(k => {
  const copia = JSON.parse(sessionStorage.getItem(k)); copia.quando -= 61000; sessionStorage.setItem(k, JSON.stringify(copia)); })"""
SEM_ESCREVER, SEM_CLICAR, OUTRA_ABA, QUATRO_QUEDAS = "a sessao venceu e ela so clica", "a pagina leva sozinha a entrada", "ela entrou de novo em outra aba", "os quatro envios cairam"
SAI_DA_ESPERA, COM_RASCUNHO = "ela sai da pagina de espera", "os quatro envios cairam com o rascunho guardado"


def _vence(p, dono):
    """O cookie de verdade, vencido há 1 minuto."""
    velho = next(c for c in p.ctx.cookies() if c["name"] == tela.COOKIE)
    p.ctx.add_cookies([{**velho, "value": tela.abrir_sessao(SEGREDO, dono, agora=time.time() - tela.VALIDADE_SEGUNDOS - 60)}])


@pytest.mark.parametrize("volta", ["a sessao venceu", SEM_ESCREVER, SEM_CLICAR, OUTRA_ABA, QUATRO_QUEDAS, SAI_DA_ESPERA, COM_RASCUNHO])
def test_o_texto_que_volta_nao_troca_sem_aviso_o_que_a_colega_confirmou(casa, navegador, con, volta):  # noqa: F811
    """A colega confirma o mesmo pedido com a página da secretaria aberta, e o envio da secretaria não chega ao banco. O texto volta numa página nova, com o "visto" da página em que ela escreveu:
    o primeiro Confirmar é recusado com a explicação e com o texto dela, e o segundo vale. Com o rascunho guardado, a frase do alto já avisou, e o aviso é um só."""
    dela, da_colega = "O motivo que a secretaria escreveu.", "O motivo que a central confirmou."
    p, colega = Pessoa(casa, navegador, "saude"), Pessoa(casa, navegador, "central")
    dono = casa.fonte.entrar("saude@teste.invalid", CHAVE)["usuario"]["id"]
    compra = casa.fonte.abrir_pedido(dono, "saude", [{"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "bola", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "bola"}}], "pacote")["id"]
    pagina, feito, motivos = f"/completar?processo={compra}", NA_COMPRA, "SELECT valor FROM complemento_do_pedido WHERE assunto = 'motivo' AND confirmado ORDER BY id"
    confirmados = lambda: [(json.loads(v) if isinstance(v, str) else v)["motivo"] for (v,) in casa.le(motivos)]
    confirma = p.pg.get_by_role("button", name=AVANCA)
    _so_falta_escrever(casa, dono, compra)
    p.abrir(pagina)
    if volta == SEM_ESCREVER:      # ela já confirmou uma vez, e a página que ela abre de novo vem toda preenchida
        p.pg.evaluate(ESCREVE_E_CONFIRMA, [dela, True])
        p.pg.wait_for_url(feito, timeout=20_000)
        p.abrir(pagina)
    elif volta == COM_RASCUNHO:
        with p.pg.expect_response(lambda r: "acao=rascunho" in (r.request.post_data or ""), timeout=20_000):
            p.pg.locator("label[for=aconteceu-1]").click()
            p.pg.fill("#motivo", "O motivo de antes, que foi para o rascunho.")
    colega.abrir(pagina)
    colega.pg.evaluate(ESCREVE_E_CONFIRMA, [da_colega, True])
    colega.pg.wait_for_url(feito, timeout=20_000)
    antes = confirmados()
    assert antes[-1] == da_colega
    if volta in ("a sessao venceu", SEM_ESCREVER, SEM_CLICAR):
        _vence(p, dono)
        if volta == SEM_ESCREVER:
            confirma.click()
        else:
            p.pg.evaluate(ESCREVE_E_CONFIRMA, [dela, volta != SEM_CLICAR])
        p.pg.wait_for_url(re.compile("/entrar"), timeout=20_000)
        p.pg.evaluate(ENVELHECE_A_COPIA)
        p.entrar("saude")
    elif volta == OUTRA_ABA:
        velho = next(c for c in p.ctx.cookies() if c["name"] == tela.COOKIE)
        p.ctx.add_cookies([{**velho, "value": tela.abrir_sessao(SEGREDO, dono)}])
        p.pg.evaluate(ESCREVE_E_CONFIRMA, [dela, True])
        expect(p.pg.locator("h1")).to_have_text("Envio recusado")
    else:
        casa.cai = 9 if volta == SAI_DA_ESPERA else 4
        p.pg.evaluate(ESCREVE_E_CONFIRMA, [dela, True])
        expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
        if volta == SAI_DA_ESPERA:
            p.abrir("/compras")
        else:
            p.pg.wait_for_function("() => document.querySelector('#conteudo') && !document.querySelector('[data-volta]')", timeout=40_000)      # depois da quarta vez ela abre a página
            assert casa.cai == 0
        casa.cai = 0
    if "/completar" not in p.pg.url or volta == OUTRA_ABA:
        p.abrir(pagina)
    expect(p.pg.locator("#motivo")).to_have_value(dela)
    assert p.pg.locator("[name=visto]:visible").count() == 0
    if volta == COM_RASCUNHO:
        expect(p.pg.locator("[data-rascunho]")).to_contain_text("Outra pessoa confirmou este pedido, e confirmar agora troca o que ela gravou.")
    else:
        confirma.click()
        expect(p.pg.locator(".br-message.danger")).to_contain_text("Nada foi gravado: outra pessoa confirmou este pedido depois que você abriu a página. O que você escreveu está abaixo", timeout=20_000)
        expect(p.pg.locator("#motivo")).to_have_value(dela)
    assert confirmados() == antes
    confirma.click()      # avisada uma vez, ela decide
    p.pg.wait_for_url(feito, timeout=20_000)
    assert confirmados() == [*antes, dela] and p.erros == [] and colega.erros == []


def test_a_correcao_que_volta_nao_troca_sem_aviso_a_da_colega(casa, navegador, con):  # noqa: F811
    """O mesmo na correção de uma parte do documento: a sessão vence, a colega corrige a mesma parte, e o texto volta com a linha que a pessoa tinha na tela."""
    dela, da_colega, certo = "O texto que a secretaria escreveu nesta parte.", "A correção que a colega gravou nesta parte.", lambda op, **campos: casa.fonte._chamar(op, campos)
    p = Pessoa(casa, navegador, "saude")
    dono = casa.fonte.entrar("saude@teste.invalid", CHAVE)["usuario"]["id"]
    compra = casa.fonte.abrir_pedido(dono, "saude", [{"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "bola", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "bola"}}], "pacote")["id"]
    certo("compras_para_escolher.escolher", usuario_id=dono, processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[], texto_buscado="bola")
    documento = certo("documento.comecar", usuario_id=dono, processo_id=compra, tipo="estudo_tecnico")["documento_id"]
    certo("documento.partes", usuario_id=dono, documento_id=documento, redator="Redator de teste", partes=PARTES)
    for parte in PARTES:
        for estado in ("escrevendo", "conferindo", "pronta"):
            certo("documento.gravar_parte", usuario_id=dono, documento_id=documento, ordem=parte["ordem"], estado=estado, texto="Texto da parte.")
    certo("documento.terminar", usuario_id=dono, documento_id=documento)
    p.abrir(f"/documento?processo={compra}&tipo=estudo_tecnico")
    abre, caixa, salva = p.pg.locator('[data-abre="corrigir-1"]'), p.pg.locator("#texto-1"), p.pg.locator("#corrigir-1 button[type=submit]")
    abre.click()
    expect(caixa).to_be_focused()      # o campo escondido não fica com o cursor
    da_tela = int(p.pg.input_value("#corrigir-1 [name=sobre]"))
    assert certo("documento.corrigir_parte", usuario_id=dono, processo_id=compra, tipo="estudo_tecnico", ordem=1, texto=da_colega, sobre=da_tela)["gravada"] is True
    caixa.fill(dela)
    _vence(p, dono)
    salva.click()
    p.pg.wait_for_url(re.compile("/entrar"), timeout=20_000)
    p.entrar("saude")
    expect(p.pg.locator(".grupo-compras:not([hidden]) h2").first).to_have_text("Sua última compra")
    p.abrir(f"/documento?processo={compra}&tipo=estudo_tecnico")
    expect(caixa).to_have_value(dela)
    if not caixa.is_visible():
        abre.click()
    salva.click()
    expect(p.pg.locator(".br-message.danger")).to_contain_text("Outra pessoa mudou esta parte enquanto você escrevia. O seu texto está na caixa.", timeout=20_000)
    expect(caixa).to_have_value(dela)
    da_parte = lambda: certo("documento.ler", usuario_id=dono, processo_id=compra, tipo="estudo_tecnico")["partes"][0]["texto"]
    with casa.vez:
        assert da_parte() == da_colega
    salva.click()      # avisada uma vez, ela decide
    p.pg.wait_for_url(re.compile("feito=corrigiu"), timeout=20_000)
    with casa.vez:
        assert da_parte() == dela
    assert p.erros == []


@pytest.mark.parametrize("quem", ["saude", "central"], ids=["a mesma pessoa entrou de novo", "outra pessoa entrou"])
def test_o_clique_com_a_sessao_velha_devolve_o_texto_so_a_quem_o_escreveu(casa, navegador, con, monkeypatch, quem):  # noqa: F811
    """A sessão foi trocada em outra aba com a página aberta. O envio leva 403, nada é gravado, e o que a pessoa escreveu volta no formulário."""
    p = Pessoa(casa, navegador, "saude")
    dono, requisicao = _na_requisicao(casa, monkeypatch)
    p.abrir(requisicao)
    p.pg.fill("#c-sei", "2026.0001")
    espera = p.pg
    p.ctx.clear_cookies()
    p.aba()
    p.abrir("/entrar")
    p.entrar(quem)
    espera.click("#sei button[type=submit]")
    expect(espera.locator("h1")).to_have_text("Envio recusado")
    assert casa.quantos("POST", "/documento", processo_no_sei="2026.0001") == 1 and not casa.le("SELECT 1 FROM envio_da_tela")
    espera.click("text=Voltar ao início")
    expect(espera.locator("h1")).not_to_have_text("Envio recusado")      # sem isto, o goto de baixo atropelava a troca de página que ainda vinha
    espera.wait_for_load_state()
    if quem == "central":
        assert "2026.0001" not in espera.evaluate("JSON.stringify(sessionStorage) + JSON.stringify(localStorage)")
        return
    espera.goto(casa.raiz + requisicao)
    expect(espera.locator("#c-sei")).to_have_value("2026.0001")
    _o_texto_voltou(espera)
    espera.click("#sei button[type=submit]")
    expect(espera.locator(".ui-aviso")).to_contain_text("Número do SEI gravado.")
    assert "2026.0001" in espera.inner_text("main") and len(casa.le("SELECT 1 FROM envio_da_tela")) == 1 and p.erros == []


@pytest.mark.parametrize("saiu", [True, False], ids=["pelo Sair", "sem sair"])
@pytest.mark.parametrize("quem", ["central", "saude"], ids=["a mesma pessoa", "outra pessoa"])
def test_o_texto_guardado_volta_so_para_quem_escreveu(casa, navegador, con, quem, saiu):  # noqa: F811
    """O motivo escrito na página da compra, na mesma aba: a pessoa o acha quando volta, também depois do Sair, e a seguinte não o acha na página, na página com erro nem na memória do navegador."""
    escrito, memoria = "O telhado do galpão caiu ontem.", "JSON.stringify(sessionStorage) + JSON.stringify(localStorage)"
    p = Pessoa(casa, navegador)
    dono = casa.fonte.entrar("central@teste.invalid", CHAVE)["usuario"]["id"]
    compra = casa.fonte.abrir_pedido(dono, "saude", [{"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "bola", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "bola"}}], "pacote")["id"]
    casa.fonte._chamar("compras_para_escolher.escolher", {"usuario_id": dono, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "bola"})
    p.abrir(f"/compra?processo={compra}")
    forma, motivo = p.pg.locator("[name=forma_da_compra]"), p.pg.locator("[name=motivo_da_forma]")
    forma.select_option("emergencia")
    motivo.fill(escrito)
    p.pg.evaluate("([d, c, t]) => { sessionStorage.setItem('completar:' + d + ':' + c, t); sessionStorage.setItem('lista:/compras#x', t); }", [dono, compra, escrito])
    if saiu:
        p.pg.locator("form[data-ui-sair] button").first.click()
        p.pg.wait_for_url(re.compile("/entrar"))
        assert escrito not in p.pg.evaluate(memoria)
        p.entrar(quem)
    else:      # a sessão foi trocada em outra aba, e o envio é recusado
        p.pg.wait_for_timeout(300)
        p.ctx.clear_cookies()
        desta = p.pg
        p.aba()
        p.abrir("/entrar")
        p.entrar(quem)
        p.pg = desta
        p.pg.locator("form[data-guarda]", has=motivo).locator("button[type=submit]").first.click()
        expect(p.pg.locator("h1")).to_have_text("Envio recusado")
    if quem == "central":
        p.abrir(f"/compra?processo={compra}")
        expect(motivo).to_have_value(escrito)
        expect(forma).to_have_value("emergencia")
        return
    # a página com erro vem antes de qualquer outra da compra, e sem o botão, que trocaria a cópia da aba pela desta pessoa
    p.abrir("/compras")
    guardado = p.pg.evaluate(memoria)
    with p.pg.expect_navigation():
        p.pg.evaluate("""async (onde) => { const t = await (await fetch(onde)).text(), f = new DOMParser().parseFromString(t, 'text/html').querySelector('[name=forma_da_compra]').form;
          f.action = onde.split('?')[0]; f.noValidate = true; document.body.append(document.adoptNode(f)); f.elements.forma_da_compra.value = 'emergencia'; HTMLFormElement.prototype.submit.call(f); }""",
                      f"{casa.raiz}/compra?processo={compra}")
    expect(p.pg.locator(".br-message.danger").first).to_be_visible()
    assert motivo.input_value() == "" and escrito not in p.pg.content()
    assert escrito not in guardado and escrito not in p.pg.evaluate(memoria)


def test_o_reenvio_com_a_sessao_acabada_leva_a_entrada_e_devolve_o_texto(casa, navegador, con, monkeypatch):  # noqa: F811
    """A sessão acabou enquanto o sistema estava fora do ar. O reenvio leva à entrada, a pessoa entra, e o que ela escreveu está no formulário."""
    p = Pessoa(casa, navegador, "saude")
    dono, requisicao = _na_requisicao(casa, monkeypatch)
    p.abrir(requisicao)
    p.pg.fill("#c-sei", "2026.0001")
    casa.cai = 1
    p.pg.click("#sei button[type=submit]")
    expect(p.pg.locator(".espera span")).to_have_text(visual.ENVIO_GUARDADO)
    p.ctx.clear_cookies()
    p.pg.wait_for_url(re.compile("/entrar"), timeout=20_000)
    p.entrar("saude")
    if "/documento?" not in p.pg.url:
        p.abrir(requisicao)
    expect(p.pg.locator("#c-sei")).to_have_value("2026.0001")
    _o_texto_voltou(p.pg)
    assert not casa.le("SELECT 1 FROM envio_da_tela") and p.erros == []


def test_sair_do_cadastro_pela_metade_pergunta_antes(pessoa):
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    pg.click("nav.lateral a[href$='/compras/compras']")                                                # sem nada escrito não há pergunta
    pg.wait_for_url("**/compras/compras")
    pessoa.abrir("/usuarios")
    pg.fill("#u-nome", "Ana")
    pg.click("nav.lateral a[href$='/compras/compras']")
    expect(pg.locator("dialog[open] h2")).to_have_text("Sair sem salvar?")
    pg.keyboard.press("Escape")                                                                   # o Esc nunca descarta
    assert pg.url.endswith("/usuarios") and pg.input_value("#u-nome") == "Ana"
    pg.click("nav.lateral a[href$='/compras/compras']")
    pg.click("dialog[open] >> text=Continuar editando")
    assert pg.locator("dialog").count() == 0 and pg.input_value("#u-nome") == "Ana"
    pg.click("nav.lateral a[href$='/compras/compras']")
    pg.click("dialog[open] >> text=Descartar")
    pg.wait_for_url("**/compras/compras")


# ---------------------------------------------------------------------------------------------------------
# Os avisos e o desfazer (24, 25 e 27).

def test_o_aviso_da_mudanca_desfaz_no_proprio_botao(pessoa, con):  # noqa: F811
    pg, bloqueado = pessoa.pg, lambda: con.execute("SELECT acesso_bloqueado_em FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["acesso_bloqueado_em"]
    con.execute("UPDATE usuario SET nome = 'Paulo' WHERE email = 'saude@teste.invalid'")
    pessoa.abrir("/usuarios")
    pg.locator("tr", has_text="saude@teste.invalid").locator("summary").click()
    pg.click("text=Bloquear o acesso")
    expect(pg.locator(".ui-aviso")).to_contain_text("O acesso de Paulo foi bloqueado.")
    assert bloqueado()
    pg.click(".ui-aviso >> text=Desfazer")
    expect(pg.locator(".ui-aviso")).to_contain_text("O acesso de Paulo foi desbloqueado.")
    assert not bloqueado()


def test_o_aviso_de_certo_some_sozinho_e_a_faixa_de_erro_fica(pessoa):
    pessoa.abrir("/usuarios")
    pessoa.pg.evaluate("UI.aviso('Gravado.', { tempo: 700 }); UI.aviso('Falta o contrato.', { tipo: 'erro' })")
    expect(pessoa.pg.locator(".ui-aviso")).to_have_count(1)
    expect(pessoa.pg.locator(".ui-aviso")).to_have_count(0, timeout=3000)
    assert pessoa.pg.locator(".ui-faixa").inner_text().strip() == "Falta o contrato."


# ---------------------------------------------------------------------------------------------------------
# A senha, a sessão e a volta (22, 28, 45, 49 e 50).

def test_mostrar_a_senha_mostra_e_o_envio_a_esconde_antes(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, entra=False)
    p.abrir("/entrar")
    p.pg.fill("#email", "central@teste.invalid"), p.pg.fill("#senha", CHAVE)
    botao = p.pg.locator(".ui-senha-botao")
    assert botao.inner_text() == "Mostrar"
    botao.click()
    assert (botao.inner_text(), p.pg.get_attribute("#senha", "type"), p.pg.evaluate("document.activeElement.id")) == ("Esconder", "text", "senha")
    p.pg.evaluate("window.addEventListener('submit', () => sessionStorage.setItem('tipo', document.getElementById('senha').type))")
    p.pg.click("form button[type=submit]")
    p.pg.wait_for_url(lambda u: "/entrar" not in u)
    assert p.pg.evaluate("sessionStorage.getItem('tipo')") == "password"


def test_a_janela_avisa_antes_do_fim_da_sessao_e_da_mais_tempo(casa, navegador, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela, "VALIDADE_SEGUNDOS", 62)
    p = Pessoa(casa, navegador)
    p.abrir("/usuarios")
    p.pg.fill("#u-nome", "Ana")
    expect(p.pg.locator("dialog[open] h2")).to_have_text("O seu tempo de acesso está acabando", timeout=6000)
    monkeypatch.setattr(tela, "VALIDADE_SEGUNDOS", 3600)
    for _ in range(12):                                                                           # o Tab nunca chega ao que está atrás da janela. No Safari ele pode parar na página, sem nada escolhido
        p.pg.keyboard.press("Tab")
        assert p.pg.evaluate("document.activeElement === document.body || !!document.activeElement.closest('dialog')")
    p.pg.click("dialog button.ui-principal")
    expect(p.pg.locator("dialog")).to_have_count(0)
    p.pg.wait_for_function("() => JSON.parse(localStorage.getItem('ui:fim')) - Date.now() > 3000000")
    ate = json.loads(base64.urlsafe_b64decode(p.ctx.cookies()[0]["value"].split(".")[0]))["ate"]
    assert ate - time.time() > 3000 and p.pg.input_value("#u-nome") == "Ana"
    p.pg.fill("#u-nome", "")
    p.pg.locator("tr", has_text="saude@teste.invalid").locator("summary").click()
    expect(p.pg.locator("main")).to_contain_text("Preencha o campo Nome.")                        # a frase chega 30 ms depois do clique e empurra a tabela. No meio do clique seguinte, o botão foge do mouse
    p.pg.click("text=Bloquear o acesso")                                                          # o formulário aberto antes da renovação ainda vale
    expect(p.pg.locator(".ui-aviso")).to_contain_text("foi bloqueado")


def test_a_sessao_que_acabou_leva_a_entrada_e_devolve_a_pagina_com_o_texto(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "9")
    expect(p.pg.locator(".ui-rascunho")).to_contain_text("O rascunho foi salvo às")
    p.pg.wait_for_timeout(900)
    p.ctx.clear_cookies()
    p.pg.click("nav.lateral a[href$='/compras/compras']")
    expect(p.pg.locator(".ui-faixa")).to_contain_text("O seu tempo de acesso acabou.")
    p.entrar("saude")
    expect(p.pg.locator("h1")).to_have_text("Compras")
    p.continua_o_pedido()
    expect(p.pg.locator("#t_1")).to_have_value("bola futsal")


def test_voltar_pela_trilha_abre_a_lista_na_mesma_altura(casa, navegador):  # noqa: F811
    p = Pessoa(casa, navegador, viewport={"width": 1280, "height": 420})
    p.abrir("/usuarios")
    p.pg.evaluate("window.scrollTo(0, 260)")
    p.pg.wait_for_timeout(150)
    p.pg.click("a.logo")                                                                          # o Início, pela barra do alto, que não sai da tela
    p.pg.wait_for_url(re.compile(r"/compras/$"))
    p.pg.evaluate("() => { const a = document.createElement('a'); a.href = document.querySelector(\"nav.lateral a[href$='/usuarios']\").href; a.setAttribute('data-ui-voltar', ''); "
                  "a.textContent = 'voltar'; document.querySelector('main').prepend(a); a.click(); }")
    p.pg.wait_for_url("**/usuarios")
    p.pg.wait_for_function("() => window.scrollY > 200")
    assert abs(p.pg.evaluate("window.scrollY") - 260) <= 2


# ---------------------------------------------------------------------------------------------------------
# A internet, o teclado, o arquivo e o dia (9, 30, 51 e 53).

SEM_REDE = ("() => { Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => !window.caiu }); window.caiu = true; window.semRede = window.fetch;"
            " window.fetch = (...a) => window.caiu ? Promise.reject(new TypeError('sem rede')) : window.semRede(...a); window.dispatchEvent(new Event('offline')); }")
VOLTOU_A_REDE = "() => { window.caiu = false; window.dispatchEvent(new Event('online')); }"


def test_sem_internet_o_pedido_espera_e_sai_sozinho_quando_ela_volta(casa, navegador, con):  # noqa: F811
    p = Pessoa(casa, navegador, "saude")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal", "7")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    p.pg.evaluate(SEM_REDE)
    p.pg.click("button[value=abrir]")
    expect(p.pg.locator("button[value=abrir]")).to_have_text("Esperando a internet voltar")
    assert casa.quantos("POST", "/pedido", acao="abrir") == 0 and p.pg.input_value("#t_1") == "bola futsal"
    p.pg.evaluate(VOLTOU_A_REDE)
    expect(p.pg.locator(NO_ALTO_DO_PEDIDO)).to_contain_text(re.compile(r"PED-\d{4}-\w+, aberto"))
    assert casa.quantos("POST", "/pedido", acao="abrir") == 1 == len(_abertos(con))


def test_sem_internet_a_faixa_diz_e_o_cadastro_sai_sozinho_da_pagina_quando_ela_volta(pessoa, casa):
    pg = pessoa.pg
    pessoa.abrir("/usuarios")
    pg.fill("#u-nome", "Ana"), pg.fill("#u-email", "ana@teste.invalid"), pg.select_option("#u-papel", "central"), pg.fill("#u-senha", CHAVE), pg.fill("#u-senha2", CHAVE)
    casa.pedidos.clear()
    pg.evaluate(SEM_REDE)
    expect(pg.locator(".ui-rede")).to_contain_text("A internet caiu. O que você escreveu continua aqui")
    pg.click("text=Cadastrar usuário")
    expect(pg.locator("form[aria-label='Novo usuário'] .ui-faixa")).to_have_text("O sistema ainda não respondeu. O envio continua sozinho, sem repetir o registro.")
    assert casa.quantos("POST", "/usuarios") == 0 and pg.input_value("#u-nome") == "Ana" and pg.input_value("#u-senha") == CHAVE
    pg.evaluate(VOLTOU_A_REDE)
    expect(pg.locator(".ui-aviso")).to_contain_text("Ana foi cadastrado")
    assert casa.quantos("POST", "/usuarios") == 1


def test_o_cursor_ja_esta_no_primeiro_campo_quando_a_pagina_acaba_de_carregar(casa, navegador):  # noqa: F811
    """27/12/2026: o cursor chegava um instante depois, e num computador ocupado a primeira letra do e-mail se perdia ("entral@"), e a entrada era recusada.

    A conta é feita antes de qualquer outra tarefa do navegador: o cursor que esperar um instante, como o do setTimeout, chega depois dela em qualquer computador."""
    p = Pessoa(casa, navegador)
    p.ctx.add_init_script("document.addEventListener('ui:pronto', () => queueMicrotask(() => { window.naHora = document.activeElement.id || document.activeElement.tagName; }))")
    p.abrir("/pedido")
    assert p.pg.evaluate("window.naHora") == "pd-secretaria-campo"
    p.ctx.clear_cookies()
    p.abrir("/entrar")
    assert p.pg.evaluate("window.naHora") == "email"
    chega = """async forma => { document.activeElement.blur(); document.querySelector('main').insertAdjacentHTML('beforeend', forma);
      for (let i = 0; i < 9; i++) await null; return document.activeElement.id; }"""
    # o formulário que chega depois: pula o campo desligado e o só de leitura, e o que traz erro do servidor fica com o cursor no erro
    assert p.pg.evaluate(chega, '<form data-ui-primeiro-campo><input id="a1" disabled><input id="a2" readonly><fieldset disabled><input id="a3"></fieldset><input id="a4"></form>') == "a4"
    assert p.pg.evaluate(chega, '<form data-ui-primeiro-campo><label for="b1">A</label><input id="b1"><label for="b2">B</label><input id="b2" data-ui-erro="Escreva o nome."></form>') == "b2"


@pytest.mark.parametrize("tipo", ["certo", "erro"])      # o que some sozinho, no pé da janela, e a faixa que fica no alto da página
def test_fechar_o_aviso_pelo_teclado_devolve_o_cursor_ao_lugar(casa, navegador, tipo):  # noqa: F811
    """27/12/2026: o cursor sumia com o aviso, e quem não usa o mouse recomeçava do alto da página."""
    p = Pessoa(casa, navegador)
    p.abrir("/pedido")
    for antes, depois in (("#t_1", "t_1"), (None, "conteudo")):
        p.pg.evaluate("tipo => { document.activeElement.blur(); UI.aviso('Gravado.', { tipo, tempo: 60000 }); }", tipo)
        if antes:
            p.pg.locator(antes).focus()
        fechar = p.pg.locator("main .ui-faixa .ui-fecha, .ui-aviso .ui-fecha").first
        fechar.focus()
        p.pg.keyboard.press("Enter")
        expect(fechar).to_have_count(0)
        assert p.pg.evaluate("document.activeElement.id") == depois


def test_da_entrada_ao_pedido_aberto_so_com_o_teclado(casa, navegador, con):  # noqa: F811
    p = Pessoa(casa, navegador, entra=False)
    p.abrir("/entrar")
    teclas = lambda *quais: [p.pg.keyboard.press(t) for t in quais]  # noqa: E731
    p.pg.keyboard.type("central@teste.invalid"), teclas("Tab"), p.pg.keyboard.type(CHAVE), teclas("Enter")
    p.pg.wait_for_url(re.compile(r"/compras/$"))
    p.abrir("/pedido")
    p.pg.keyboard.type("EDUCACAO"), teclas("Enter", "Enter")
    assert p.pg.input_value("#pd-secretaria") == "educacao" and p.pg.evaluate("document.activeElement.id") == "t_1"
    p.pg.keyboard.type("bola futsal"), teclas("Enter"), p.pg.keyboard.type("3"), teclas("Enter")
    p.pg.keyboard.type("caix"), teclas("Enter")                                                   # a unidade, escrevendo um pedaço do nome (9)
    assert p.pg.input_value("#u_1") == "caixa"
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    p.pg.locator("button[value=abrir]").focus()
    assert p.pg.evaluate("getComputedStyle(document.activeElement).outlineStyle") == "solid"
    teclas("Enter")
    expect(p.pg.locator(NO_ALTO_DO_PEDIDO)).to_contain_text(", aberto")
    assert dict(_abertos(con, "SELECT texto, unidade FROM item_do_pedido")[0]) == {"texto": "bola futsal", "unidade": "caixa"}


def test_o_dia_se_escreve_em_portugues_mesmo_num_computador_em_ingles(casa, navegador, con):  # noqa: F811
    con.execute("UPDATE usuario SET ve_custo = true WHERE email = 'central@teste.invalid'")
    p = Pessoa(casa, navegador, locale="en-US")
    p.abrir("/custo-ia")
    p.pg.click("#c-de"), p.pg.keyboard.type("31022026"), p.pg.keyboard.press("Tab")
    assert p.pg.input_value("#c-de") == "31/02/2026"                                              # as barras entram sozinhas
    expect(p.pg.locator("#c-de ~ .ui-erro")).to_have_text(visual.ESCREVA_O_DIA)
    p.pg.fill("#c-de", "")
    p.pg.click("#c-de"), p.pg.keyboard.type("01/12/2020")
    expect(p.pg.locator(".ui-erro")).to_have_count(0)
    p.pg.click("text=Filtrar")
    p.pg.wait_for_url("**de=01%2F12%2F2020**")
    assert p.pg.input_value("#c-de") == "01/12/2020" and p.pg.locator("input[type=date]").count() == 0
    with p.pg.expect_download() as baixado:
        p.pg.click("text=Exportar para planilha")
    assert baixado.value.suggested_filename == "custo-de-ia.csv"
    expect(p.pg.locator(".ui-aviso")).to_contain_text("Planilha gerada com")


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_nome_inteiro_da_secretaria_se_le_no_cadastro_e_no_pedido(casa, navegador, largura):  # noqa: F811
    """No ar, em 27/12/2026, o nome da secretaria saía cortado no cadastro de usuário. O mais comprido tem 85 letras."""
    p = Pessoa(casa, navegador, viewport={"width": largura, "height": 800})
    for rota, campo in (("/usuarios", "#u-secretaria-ui"), ("/pedido", "#pd-secretaria-campo")):
        p.abrir(rota)
        p.pg.fill(campo, "previdencia")
        p.pg.keyboard.press("Tab")
        nome = p.pg.input_value(campo)
        assert len(nome) == 85
        inteiro = p.pg.locator(".br-input", has=p.pg.locator(campo)).locator(".nome-inteiro")
        if largura == 390:
            expect(inteiro).to_have_text(nome)
            assert p.pg.evaluate(LARGO) == [], rota
        else:
            expect(inteiro).to_be_hidden()
            assert p.pg.locator(campo).evaluate("c => c.scrollWidth <= c.clientWidth + 1"), rota


@pytest.mark.parametrize("largura", [390, 1280, 1440, 1920])      # de 1440 em diante, o nome alargava a coluna da tabela, e o botão fugia também para o lado
def test_sair_do_campo_da_secretaria_nao_move_o_botao_e_o_primeiro_clique_chega(casa, navegador, largura):  # noqa: F811
    """27/12/2026: a saída do campo punha o nome inteiro da secretaria embaixo dele, o botão descia 25 pontos no meio do clique, e no motor do Safari o clique em Salvar o que aprova não chegava."""
    p = Pessoa(casa, navegador, viewport={"width": largura, "height": 900}, reduced_motion="reduce")
    p.abrir("/usuarios")
    p.pg.locator("details.muda-usuario:visible summary").first.click()
    painel = p.pg.locator("details.muda-usuario[open]:visible form[aria-label$='aprova']").first
    campo, botao = painel.locator("[role=combobox]"), painel.get_by_role("button", name="Salvar o que aprova")
    botao.evaluate("b => b.scrollIntoView({ block: 'center' })")
    campo.focus()

    def meio():      # apertado, o botão encolhe um pouco em volta do mesmo ponto
        c = botao.bounding_box()
        return c["x"] + c["width"] / 2, c["y"] + c["height"] / 2
    antes = meio()
    p.pg.keyboard.type("previdencia")
    if p.pg.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('[role=listbox], [role=option]')", list(antes)):
        painel.get_by_role("option").click()      # a lista aberta fica na frente do botão: a pessoa escolhe a secretaria com o mouse e vai ao botão
        antes = meio()
    p.pg.mouse.move(*antes)
    p.pg.evaluate("document.addEventListener('click', e => sessionStorage.setItem('clicou', e.target.closest('button') ? 'no botão' : 'fora'), true)")
    p.pg.mouse.down()
    p.pg.wait_for_timeout(120)
    # um ponto de folga: com o meio do botão em cima de meio ponto, o arredondamento cai para um lado com ele solto e para o outro com ele apertado. O defeito era de 25 pontos
    assert max(abs(a - b) for a, b in zip(meio(), antes, strict=True)) <= 1 and len(campo.input_value()) == 85      # a única que serve já ficou escolhida
    p.pg.mouse.up()
    p.pg.wait_for_function("sessionStorage.getItem('clicou') === 'no botão'")


@pytest.mark.parametrize("largura", [390, 1280])
def test_mudar_o_texto_e_clicar_em_abrir_pedido_nao_move_o_botao(casa, navegador, largura):  # noqa: F811
    """O recado de conferir os itens fica em cima do botão, e saía da página no meio do clique de quem mudava um texto e ia direto a Abrir pedido."""
    p = Pessoa(casa, navegador, "saude", viewport={"width": largura, "height": 900}, reduced_motion="reduce")
    p.abrir("/pedido")
    p.escrever(1, "bola futsal")
    expect(p.pg.locator("#i_1-campo")).to_be_visible()
    p.pg.locator("#t_1").focus()
    p.pg.keyboard.press("End"), p.pg.keyboard.type(" 2")
    botao = p.pg.locator("button[value=abrir]")
    botao.evaluate("b => b.scrollIntoView({ block: 'center' })")
    antes, parada = botao.bounding_box(), None
    while antes != parada:                                                                        # a pessoa aperta o botão parado: a página acaba de se ajeitar antes
        parada = antes
        p.pg.wait_for_timeout(150)
        antes = botao.bounding_box()
    p.pg.mouse.move(antes["x"] + antes["width"] / 2, antes["y"] + antes["height"] / 2)
    p.pg.evaluate("document.addEventListener('click', e => { window.__clicou = e.target.closest('button') ? 'no botão' : 'fora'; }, true)")
    p.pg.mouse.down()
    p.pg.wait_for_timeout(120)
    agora = botao.bounding_box()
    assert abs(agora["y"] + agora["height"] / 2 - antes["y"] - antes["height"] / 2) <= 1
    p.pg.mouse.up()
    p.pg.wait_for_function("window.__clicou === 'no botão'")


def test_nada_foge_do_padrao_nem_corta_com_a_letra_a_200_por_cento(pessoa):
    """O conferidor do pacote (botão sem nome, campo sem nome à vista, letra pequena), e a janela pela metade, que é o que o zoom de 200% faz."""
    for rota in ("/", "/pedido", "/processos", "/usuarios", "/fornecedores", "/busca?q=papel"):
        pessoa.pg.set_viewport_size({"width": 640, "height": 450})
        pessoa.abrir(rota)
        assert pessoa.pg.evaluate("UI.conferir()") == [], rota
        assert pessoa.pg.evaluate(LARGO) == [], rota
        pessoa.pg.set_viewport_size({"width": 1280, "height": 900})
        pessoa.pg.evaluate("document.documentElement.style.fontSize = '200%'")
        pessoa.pg.wait_for_timeout(100)
        assert pessoa.pg.evaluate(LARGO) == [], rota
        assert pessoa.pg.evaluate("parseFloat(getComputedStyle(document.querySelector('main p')).fontSize)") >= 28, rota      # a letra segue o tamanho escolhido no navegador


@pytest.mark.parametrize("largura", [390, 1280])
def test_os_comportamentos_valem_na_pagina_da_compra(casa, navegador, largura):  # noqa: F811
    """O botão que responde na hora, o envio único, o aviso do que foi gravado, a queda que devolve o texto e a volta para a lista, na página que é a casa da compra."""
    p = Pessoa(casa, navegador, viewport={"width": largura, "height": 800})
    pg, dono = p.pg, casa.fonte.entrar("central@teste.invalid", CHAVE)["usuario"]["id"]
    compra = casa.fonte.abrir_pedido(dono, "educacao", [{"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "bola", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "bola"}}], "pacote")["id"]
    p.abrir("/compras")
    pg.locator(f"a[href*='processo={compra}']").first.click()
    pg.wait_for_url("**/completar?*")          # o pedido ainda não foi confirmado, e Continuar leva a ele. O nome da compra, no alto, leva à página dela
    pg.locator(".fita a.nome").click()
    pg.wait_for_url("**/compra?*")
    pg.locator("[data-abre=campos-forma]").click()
    pg.locator("label[for=forma-emergencia]").click()
    pg.fill("#motivo-da-forma", "A quadra da escola ficou sem bola.")
    casa.demora = 0.8
    p.anota("#campos-forma button[type=submit]")
    p.clicar("#campos-forma button[type=submit]", 5)
    expect(pg.locator(".ui-aviso")).to_contain_text("Forma da compra gravada.")
    casa.demora = 0.0
    escrito, desligado, cor, roda, _ = p.anotado()
    assert desligado == "true" and roda and cor == CINZA, (escrito, desligado, cor, roda)
    assert casa.quantos("POST", "/compra", acao="mudar_a_forma") == 1 and "A quadra da escola ficou sem bola." in pg.inner_text("#forma")
    assert pg.evaluate("UI.conferir()") == [] and pg.evaluate(LARGO) == []
    pg.locator("a[data-ui-voltar]", has_text="Compras").first.click()
    pg.wait_for_url("**/compras*")
    assert p.erros == []
