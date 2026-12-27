"""Uma compra inteira, do pedido até o edital pronto para publicar, clicando nos botões da página, com o sistema rodando no computador (27/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py), o banco de teste e o navegador do Playwright, no motor do Safari (WebKit) ou do Chrome (Chromium), escolhido por
CONTATO_TESTE_NAVEGADOR. As larguras são 1280 e 1800.
O que acontece: a secretaria e o setor de compras, cada um na sua sessão, levam a compra pelas 9 etapas. Em cada página o teste procura botão morto (caminho que não abre), volta
errada (o Voltar que não leva à página de onde a pessoa veio) e peça cortada (a página que passa da janela, ou o texto que não cabe na caixa dele).
Saída: a compra na etapa 9, e a lista dos defeitos, que tem de ser vazia. CONTATO_FOTOS guarda uma foto de cada página na pasta que ela disser.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import complemento_do_pedido, db, pesquisa_de_precos, tela_do_piloto
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from tests import medidas_de_mentira
from tests.site_da_compra_apoio import CHAVE, Site, cadastrar
from tests.test_complemento_pela_tela import semear_plano
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_pedido_pelo_catalogo import semear_catalogo

playwright = pytest.importorskip("playwright.sync_api")
RESUMO = pesquisa_de_precos.resumo      # o de verdade: o site de teste põe um preço de exemplo no lugar dele, e aqui a página mostra o que o banco calculou

# o que passa da janela, ou não cabe na própria caixa. A tabela e o quadro podem rolar dentro deles, e quem rola não conta
CORTES = """() => {
  const saida = [], largura = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > largura + 1) saida.push('a pagina passa da janela em ' + (document.documentElement.scrollWidth - largura) + ' pontos');
  const rola = (e) => { for (let p = e.parentElement; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowX)) return true; return false; };
  document.querySelectorAll('#conteudo *').forEach((e) => {
    const c = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (!c.width || !c.height || s.visibility === 'hidden' || e.closest('svg') || e.closest('.sr-only') || e.closest('[hidden]') || rola(e)) return;
    if (c.right > largura + 1 || c.left < -1) saida.push(e.tagName + '.' + e.className + ' sai da janela');
    const caixa = e.parentElement.closest('.bloco,.proximo,.aprovar,.texto,.linha-compra,.fim-do-documento,.barra-da-leitura,.etapas,.fita,.area-tabela');
    if (caixa && c.right > caixa.getBoundingClientRect().right + 1) saida.push(e.tagName + ' passa da caixa: ' + e.textContent.trim().slice(0, 40));
    if (/BUTTON|A|TH|TD|H1|H2|LABEL/.test(e.tagName) && s.overflow === 'hidden' && s.textOverflow !== 'ellipsis' && e.scrollWidth > e.clientWidth + 1) saida.push(e.tagName + ' corta: ' + e.textContent.trim().slice(0, 40));
  });
  return [...new Set(saida)].slice(0, 6);
}"""


class Pessoa:
    """Uma pessoa com a sessão dela. Toda página que ela abre passa pela conferência."""

    def __init__(self, navegador, site, quem, largura, defeitos):  # noqa: F811
        self.site, self.quem, self.defeitos, self.vistos, self.largura = site, quem, defeitos, set(), largura
        self.ctx = navegador.new_context(viewport={"width": largura, "height": 800})
        self.pg = self.ctx.new_page()
        self.pg.set_default_timeout(12_000)
        self.pg.on("pageerror", lambda e: defeitos.append(f"{quem}: erro de script: {e}"))
        # a foto do Playwright põe uma folha de estilo na página, e a política do site a recusa: esse aviso só existe quando há foto
        da_foto = lambda m: bool(os.environ.get("CONTATO_FOTOS")) and "apply a stylesheet" in m.text  # noqa: E731
        self.pg.on("console", lambda m: defeitos.append(f"{quem}: console: {m.text[:160]}") if m.type == "error" and not da_foto(m) else None)
        self.pg.goto(site.raiz + "/entrar")
        self.pg.fill("#email", f"{quem}@teste.invalid")
        self.pg.fill("#senha", CHAVE)
        self.pg.click("form button[type=submit]")
        self.pg.wait_for_url(re.compile(r"/compras/?$"))

    def clica(self, nome, dentro="#conteudo", exato=True, vai=""):
        alvo = self.pg.locator(dentro).get_by_role("link", name=nome, exact=exato).or_(self.pg.locator(dentro).get_by_role("button", name=nome, exact=exato)).locator("visible=true").first
        assert alvo.is_enabled(), f"{self.quem}: o botão {nome} está apagado"
        alvo.click()
        if vai:
            self.pg.wait_for_url(re.compile(vai))
        return self

    def espera(self, texto):
        self.pg.locator("#conteudo", has_text=texto).first.wait_for()
        return self

    def confere(self, onde):
        """Botão morto, volta errada e corte, em toda página nova."""
        self.pg.wait_for_load_state()
        cortes = self.pg.evaluate(CORTES)
        self.defeitos.extend(f"{self.quem}, {self.largura}, {onde}: {c}" for c in cortes)
        for href in self.pg.eval_on_selector_all("#conteudo a[href]", "l => l.map(a => a.href)"):
            caminho = href.split("#")[0]
            # o teste não sai para a internet: o portal nacional não atende a máquina do GitHub, e o link para ele esperava 30 segundos até cair
            if caminho in self.vistos or caminho == self.pg.url.split("#")[0] or urlsplit(caminho).netloc != urlsplit(self.pg.url).netloc:
                continue
            self.vistos.add(caminho)
            r = self.ctx.request.get(caminho, max_redirects=0)
            if r.status != 200:
                self.defeitos.append(f"{self.quem}, {onde}: o caminho {href} respondeu {r.status}")
        soltos = self.pg.eval_on_selector_all("#conteudo button:not([disabled])", "l => l.filter(b => !b.form && !b.hasAttribute('data-fecha') && !b.closest('[class*=ui-]')).map(b => b.textContent.trim())")
        self.defeitos.extend(f"{self.quem}, {onde}: o botão {s} não faz nada" for s in soltos)
        if pasta := os.environ.get("CONTATO_FOTOS"):
            Path(pasta).mkdir(parents=True, exist_ok=True)
            self.pg.wait_for_timeout(700)                                # a página termina de aparecer
            n = len(list(Path(pasta).glob("*.png"))) + 1
            self.pg.screenshot(path=f"{pasta}/{n:03d}_{self.largura}_{self.quem}_{re.sub(r'[^a-z0-9]+', '-', onde.lower())}.png", full_page=True)
        return self

    def volta_para(self, texto, endereco):
        """O Voltar leva à página de onde a pessoa veio."""
        self.pg.locator("a[data-de-volta]").first.wait_for(state="attached")
        dito = self.pg.locator("a[data-de-volta]").first.inner_text().strip()
        if dito != texto:
            self.defeitos.append(f"{self.quem}: o botão diz {dito} em vez de {texto}")
        self.pg.locator("#fim a[data-de-volta], .rodape-da-escolha a[data-de-volta]").first.click()
        self.pg.wait_for_url(re.compile(endereco))
        return self


@pytest.fixture
def site(novo_banco_url, monkeypatch):
    url = novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    db.migrar(con, compras_banco.PASTA)
    from contato import acesso_do_piloto
    acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
    semear_catalogo(con)
    cadastrar(con)
    con.close()
    s = Site(url, monkeypatch)
    monkeypatch.setattr(pesquisa_de_precos, "resumo", RESUMO)
    yield s
    s.fecha()


def _cadastra_quem_aprova(navegador, site, central, largura, defeitos):  # noqa: F811
    """Criar o acesso e dizer o que a pessoa aprova são um formulário só."""
    central.pg.goto(site.raiz + "/usuarios")
    central.pg.fill("#u-nome", "Ana Lima")
    central.pg.fill("#u-email", "ana@teste.invalid")
    if central.pg.locator("select[name=secretaria]").first.is_visible():
        central.pg.locator("select[name=secretaria]").first.select_option("saude")
    else:
        central.pg.get_by_role("combobox").first.fill("Municipal de Saúde")
        central.pg.get_by_role("option", name=re.compile("Municipal de Saúde")).first.click()
    central.pg.fill("#u-senha", CHAVE)
    central.pg.fill("#u-senha2", CHAVE)
    for caixa in ("#u-aprova_estudo", "#u-aprova_termo"):
        central.pg.locator(f"label[for={caixa[1:]}]").click()
    central.confere("usuarios com quem aprova").clica("Cadastrar usuário")
    central.pg.locator("tr", has_text="ana@teste.invalid").get_by_text("Aprova: Estudo técnico e termo de referência").first.wait_for()
    central.confere("usuario cadastrado")
    return Pessoa(navegador, site, "ana", largura, defeitos)


def _abre_o_pedido(p, central):
    p.confere("lista vazia").clica("Nova compra")
    p.pg.wait_for_url(re.compile("/pedido"))
    if central:
        p.pg.select_option("select[name=secretaria]", "saude") if p.pg.locator("select[name=secretaria]").is_visible() else _escolhe_a_secretaria(p)
    p.pg.fill("#t_1", "papel sulfite a4 branco")
    p.pg.fill("#n_1", "1.000")
    p.pg.fill("#t_2", "papel toalha")
    p.pg.fill("#n_2", "40")
    p.pg.press("#n_2", "Tab")
    for n in (1, 2):
        p.pg.locator(f"[name=i_{n}]").first.wait_for(state="attached")
    p.clica("Abrir pedido")
    p.pg.wait_for_url(re.compile(r"/completar\?processo="))
    p.confere("complete o pedido")
    if not p.pg.input_value("#endereco"):
        p.pg.fill("#endereco", "Rua Dois, 225, Centro")
    if not p.pg.locator("[name=dotacao][value^='1']:checked").count():
        p.pg.get_by_label("É registro de preços", exact=False).check()


def _abre_a_compra(p, central, site):
    _abre_o_pedido(p, central)
    if central:      # a compra simples, sem pergunta do preço: o clique leva direto à escolha do modelo
        quem = site.con().execute("SELECT id FROM usuario ORDER BY id LIMIT 1").fetchone()["id"]
        site.con().execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) VALUES (%s, 'objeto', %s, '[]', 'O pedido já diz tudo.', "
                         "true, false, %s, %s)", (parse_qs(urlsplit(p.pg.url).query)["processo"][0], json.dumps(medidas_de_mentira.SIMPLES), quem, db.agora_iso()))
        site.con().commit()
        p.clica("Confirmar e seguir", vai=r"/compras-parecidas\?processo=")
        p.pg.get_by_text("completo. Os documentos já saem com estes dados.").first.wait_for()      # o aviso de certo sai do corpo da página
        return
    # a pesquisa do que muda o preço ainda não terminou, e ninguém espera por ela: o clique também leva direto à escolha do modelo
    p.clica("Confirmar e seguir", vai=r"/compras-parecidas\?processo=").volta_para("Voltar para a compra", r"/compra\?processo=")
    p.espera("O próximo passo é escolher o modelo.").confere("compra aberta")


@pytest.mark.parametrize("largura", [390, 1280, 1800])
@pytest.mark.parametrize("responde", [True, False])
def test_a_linha_do_plano_que_chega_depois_entra_sozinha_na_pagina_da_compra(navegador, site, monkeypatch, responde, largura):  # noqa: F811
    """Quem confirma segue em menos de 3 segundos com o modelo ainda pensando. Na página da compra a linha entra sozinha, com o aviso, ou a página diz o que falta e deixa escolher ali."""
    semear_plano(site.con())
    solta, defeitos = threading.Event(), []
    monkeypatch.setattr(tela_do_piloto, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 2, 1\nSERVEM: 2"} if solta.wait(40) and responde else {})
    monkeypatch.setattr(complemento_do_pedido, "ESPERA_DO_PLANO", 40 if responde else 5)
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    p.pg.goto(site.raiz + "/compras")
    _abre_o_pedido(p, False)
    numero, clicou = parse_qs(urlsplit(p.pg.url).query)["processo"][0], time.monotonic()
    p.clica("Confirmar e seguir", vai=r"/compras-parecidas\?processo=")
    assert time.monotonic() - clicou < 3
    p.pg.get_by_text("Falta só confirmar a linha do plano anual").first.wait_for()
    p.pg.wait_for_load_state("networkidle")                  # a lista de compras termina de chegar. Cortada pelo endereço novo, ela vira erro no Safari
    p.pg.goto(f"{site.raiz}/compra?processo={numero}")
    falta, marcada = p.pg.locator("#linha-do-plano"), lambda: p.pg.locator("#linha-do-plano [name=plano]:checked").get_attribute("value")
    falta.get_by_text("ainda está comparando").wait_for()
    assert marcada() == "7"
    p.confere("falta a linha do plano")
    p.pg.locator("#etapa-estudo-tecnico [data-abre]").hover()                 # quem está com o mouse num botão mais abaixo não perde o lugar
    onde = lambda: round(p.pg.locator("#etapa-estudo-tecnico").bounding_box()["y"])
    antes = onde()
    if responde:
        solta.set()
        falta.get_by_text("O sistema preencheu a linha do plano. Confira e confirme.").wait_for()
        p.pg.get_by_text("O sistema preencheu a linha do plano anual.").first.wait_for()
        assert marcada() == "8" and onde() == antes
        p.confere("a linha do plano chegou")
    else:
        falta.get_by_text("Escolha você a linha.").wait_for()
        assert marcada() == "7" and onde() == antes
        falta.locator("[name=plano_outra]").fill("99")
        p.clica("Confirmar a linha").espera("esta linha não está no plano anual").confere("a linha errada")
        falta.locator("[name=plano_outra]").fill("8")
    p.clica("Confirmar a linha")
    p.pg.get_by_text("Linha do plano anual confirmada.").first.wait_for()
    assert not falta.count() and "A compra está na linha 8 do plano anual" in p.pg.inner_text("#completa")
    solta.set()
    # a linha errada responde 400, que o navegador anota como erro. No celular, o nome das colunas de "O que foi pedido" fica escondido de propósito
    assert [d for d in defeitos if "status of 400" not in d and not re.search(r": TH\b|: THEAD\b", d)] == []


def _escolhe_a_secretaria(p):
    campo = p.pg.get_by_role("combobox").first
    campo.fill("Saúde")
    p.pg.get_by_role("option", name=re.compile("Saúde")).first.click()


def _segue_sem_modelo(p):
    p.clica("Escolher o modelo")
    p.pg.wait_for_url(re.compile("/compras-parecidas"))
    # escrever sem modelo vem depois das compras que existem, e está na janela sem a pessoa rolar a página
    p.pg.locator(".compras-parecidas .compra").first.wait_for()
    sem_modelo = p.pg.get_by_role("button", name="Escrever sem modelo").first.bounding_box()
    assert p.pg.evaluate("window.scrollY") == 0 and sem_modelo["y"] + sem_modelo["height"] <= 800, sem_modelo
    ordem = p.pg.eval_on_selector_all(".compras-parecidas .compra, .rodape-da-escolha", "l => l.map(e => e.className)")
    assert len(ordem) >= 2 and "rodape-da-escolha" in ordem[-1] and not any("rodape-da-escolha" in o for o in ordem[:-1]), ordem
    p.confere("modelo").volta_para("Voltar para a compra", r"/compra\?processo=")
    p.clica("Modelo", dentro=".etapas", exato=False)
    p.clica("Escrever sem modelo")
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    p.espera("O próximo passo é o estudo técnico.").confere("modelo escolhido")


def _escolhe_a_parecida(p):
    p.pg.locator(".compras-parecidas .compra").first.wait_for()
    p.confere("compras parecidas").clica("Continuar com esta", vai=r"/compra\?processo=")
    p.espera("O próximo passo é o estudo técnico.").confere("modelo escolhido")
    p.pg.locator(".modelo-da-compra", has_text="papel").wait_for()


def _escreve(p, botao):
    """Manda escrever e confere que o tempo dito é o que passou no relógio."""
    p.clica(botao)
    p.pg.wait_for_url(re.compile("/documento"))
    p.confere("antes de escrever")
    antes = time.monotonic()
    p.clica(botao, exato=False)
    p.espera("O sistema está escrevendo.").confere("escrevendo")
    p.pg.locator("text=/Escrito em/").first.wait_for(timeout=60_000)
    passou = time.monotonic() - antes
    dito = p.pg.locator(".br-message .message-title").first.inner_text()
    segundos = sum(int(n) * (60 if u.startswith("min") else 1) for n, u in re.findall(r"(\d+) (minuto|segundo)", dito))
    if abs(segundos - passou) > 4:
        p.defeitos.append(f"a tela diz {dito}, e no relógio passaram {passou:.0f} segundos")
    p.confere("documento escrito")


def _corrige(p, ordem, texto):
    p.pg.click(f"#parte-{ordem} [data-abre]")
    p.pg.fill(f"#texto-{ordem}", texto)
    p.pg.click(f"#corrigir-{ordem} button[type=submit]")
    p.pg.wait_for_url(re.compile("feito=|/documento"))
    p.pg.locator(f"#parte-{ordem}", has_text=texto[:30]).wait_for()


def _envia(p):
    p.clica(p.pg.locator("#fim form button.primary").first.inner_text().strip(), dentro="#fim")
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))


def _abre_da_lista(p):
    p.pg.goto(p.site.raiz + "/compras")
    p.confere("lista").clica("Abrir a compra")
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    return p.confere("compra")


def _tres_empresas_respondem(p):
    """A página dos preços ainda não traz a pesquisa nem o lugar da resposta das empresas, e o envio sem preço é recusado. Aqui a pesquisa e três respostas para cada item entram
    pelas operações do banco que a página vai chamar (contato/pesquisa_de_precos.py). Devolve o valor da compra que o banco calculou."""
    quem = p.site.con().execute("SELECT id FROM usuario WHERE email = %s", (f"{p.quem}@teste.invalid",)).fetchone()["id"]
    dela = {"usuario_id": quem, "processo_id": int(re.search(r"processo=(\d+)", p.pg.url)[1])}
    for item in p.site.chamar("precos.ler", dela)["itens"]:
        for empresa, valor in (("Empresa A", "10"), ("Empresa B", "11"), ("Empresa C", "12")):
            r = p.site.chamar("precos.anotar", {**dela, "item_id": item["item_id"], "acao": "cotou", "empresa": empresa, "valor": valor, "dia": db.agora_iso()[:10]})
            assert "recusado" not in r, r
    return visual.reais(Decimal(r["total"]))


@pytest.mark.parametrize("largura", [1280, 1800])
@pytest.mark.parametrize("quem_abre", ["saude", "central"])
def test_a_compra_inteira_pelos_botoes_da_pagina(navegador, site, quem_abre, largura):  # noqa: F811
    defeitos: list[str] = []
    central = Pessoa(navegador, site, "central", largura, defeitos)
    dela = Pessoa(navegador, site, "saude", largura, defeitos) if quem_abre == "saude" else central
    # na compra que a secretaria abre, quem aprova o estudo e o termo é uma pessoa nomeada na tela Usuários. Na outra, ninguém foi nomeado, e aprova o setor de compras
    aprova = _cadastra_quem_aprova(navegador, site, central, largura, defeitos) if quem_abre == "saude" else central
    central.pg.goto(site.raiz + "/compras")
    _abre_a_compra(dela, quem_abre == "central", site)
    (_segue_sem_modelo if quem_abre == "saude" else _escolhe_a_parecida)(dela)

    # o responsável e o prazo, e o número do SEI
    dela.pg.click("#etapa-estudo-tecnico [data-abre]")
    dela.pg.fill("#resp-estudo-tecnico", "Sara Almeida")
    dela.pg.fill("#prazo-estudo-tecnico", "30/12/2026")
    dela.pg.click("#campos-estudo-tecnico button[type=submit]")
    dela.pg.locator("#etapa-estudo-tecnico", has_text="Sara Almeida").wait_for()
    dela.pg.fill("#c-sei", "2026.00012345-6")
    dela.pg.click("#campos-sei button[type=submit]")
    dela.pg.locator("#sei", has_text="2026.00012345-6").wait_for()
    dela.confere("responsavel e prazo")

    # o estudo técnico: escreve, corrige, escreve uma parte de novo, envia, volta com o motivo e é aprovado
    _escreve(dela, "Escrever o estudo técnico")
    _corrige(dela, 4, "A despesa corre por conta da dotação 10.302.0001.")
    dela.pg.click("#parte-2 .ferramentas button")
    dela.pg.locator("text=/Escrito em/").first.wait_for(timeout=30_000)
    if "dotação 10.302.0001" not in dela.pg.inner_text("#parte-4"):
        defeitos.append("escrever a parte 2 de novo apagou a correção da parte 4")
    _envia(dela)
    dela.espera("A compra está com Ana Lima." if aprova is not central else "espera a sua resposta").confere("estudo enviado")
    if aprova is not central:                                            # o setor de compras vê com quem está, e não tem o botão
        assert _abre_da_lista(central).espera("A compra está com Ana Lima.").pg.locator("#conteudo").get_by_role("button", name="Aprovar").count() == 0
    _abre_da_lista(aprova).clica("Ler o estudo técnico", vai="/documento")
    aprova.confere("estudo para aprovar").volta_para("Voltar para a compra", r"/compra\?processo=")
    aprova.clica("Ler o estudo técnico", vai="/documento")
    for botao in ("Aprovar", "Devolver com o motivo"):                   # no fim do documento e na barra que acompanha a leitura
        assert aprova.pg.locator("#fim").get_by_text(botao, exact=True).count() == 1 and aprova.pg.locator("[data-barra]").get_by_text(botao, exact=True).count() == 1
    aprova.clica("Devolver com o motivo", dentro="[data-barra]")
    aprova.pg.fill("#motivo", "Falta dizer para quantos meses é a compra.")
    aprova.confere("devolvendo").clica("Devolver à secretaria")
    aprova.pg.wait_for_url(re.compile(r"/compra\?processo="))
    _abre_da_lista(dela).espera("Falta dizer para quantos meses é a compra.").clica("Corrigir e enviar", vai="/documento")
    dela.confere("estudo devolvido")
    _corrige(dela, 1, "A compra atende a 12 meses de uso.")
    _envia(dela)
    _abre_da_lista(aprova).clica("Aprovar")
    aprova.espera("Falta conferir os preços e enviar.")

    # os preços
    valor = _tres_empresas_respondem(_abre_da_lista(dela))
    dela.clica("Conferir os preços", vai="/precos").espera(valor)
    dela.confere("precos").clica("Enviar ao setor de compras")
    dela.pg.wait_for_url(re.compile(r"/compra\?processo="))
    _abre_da_lista(central).clica("Conferir e fechar o valor", vai="/precos").espera(valor)
    central.confere("precos para fechar").clica("Fechar o valor")
    central.pg.wait_for_url(re.compile(r"/compra\?processo="))

    # o termo e a requisição, aprovados pela barra e pela página da compra
    for botao, nome, quem in (("Escrever o termo de referência", "Ler o termo de referência", aprova), ("Escrever a requisição", "Ler a requisição", central)):
        _abre_da_lista(dela)
        _escreve(dela, botao)
        _envia(dela)
        _abre_da_lista(quem).clica(nome, vai="/documento")
        quem.confere(nome).clica("Aprovar", dentro="#fim")
        quem.pg.wait_for_url(re.compile(r"/compra\?processo="))
    central.espera("Falta registrar a aprovação do orçamento").confere("orcamento").clica("Registrar: há dinheiro")
    central.espera("O próximo passo é o edital e a minuta.")

    # o edital com a minuta: o dado que falta segura o envio
    _escreve(central, "Escrever o edital e a minuta")
    assert central.pg.locator("#fim").get_by_role("button", name="Mandar para as aprovações").is_disabled()
    _corrige(central, 2, "A sessão pública será em 20/01/2027, pela plataforma da prefeitura.")
    central.clica("Minuta do contrato", dentro=".abas-do-edital", vai="tipo=minuta_do_contrato")
    central.pg.locator("text=/Escrito em/").first.wait_for(timeout=30_000)
    central.confere("minuta").clica("Mandar para as aprovações", dentro="#fim")
    central.espera("Falta registrar a aprovação do jurídico").confere("juridico")

    # das aprovações a pessoa abre cada documento, e o Voltar traz de volta para elas
    for n in range(central.pg.locator(".documentos-da-compra a").count()):
        central.pg.locator(".documentos-da-compra a").nth(n).click()
        central.pg.wait_for_url(re.compile("/documento|/precos"))
        central.confere(f"documento {n} pelas aprovações").volta_para("Voltar para as aprovações", r"/compra\?processo=\d+").espera("Falta registrar a aprovação do jurídico")
    central.clica("Registrar: parecer favorável")
    central.espera("Falta registrar a aprovação da autoridade").confere("autoridade").clica("Registrar: autorizada")
    central.espera("O edital está pronto para publicar.").confere("pronto")
    _abre_da_lista(dela).espera("O edital está pronto para publicar.").confere("pronto para a secretaria")
    # o aviso de cada documento segue a etapa da compra: ninguém lê "falta enviar" num documento que já passou
    dela.clica("Pedido", dentro=".etapas", exato=False, vai="tipo=pedido")
    dela.espera("O pedido está pronto desde que foi aberto").espera("A compra está na etapa 9 de 9").confere("pedido no fim")
    assert dela.pg.locator("#conteudo", has_text="Falta enviar").count() == 0
    assert not site.recusados, site.recusados
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
