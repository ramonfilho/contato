"""A prova das telas: abre cada tela num motor e numa largura, clica com o mouse em cada botão, link e campo, e lista o que não responde, o que fica cortado e o que fica sobreposto.

Entrada: python scripts/prova_das_telas <webkit|chromium> <largura> [--telas "novo pedido, usuários"] [--saida pasta]. Sem --telas, vale o [telas: ...] da variável MENSAGEM, e sem ele,
todas as do telas.txt. O banco vem de CONTATO_TESTE_BANCO_URL. O que acontece: cada clique acontece numa tela recém-aberta, com o banco no molde (casa.py).
Saída: uma imagem de cada tela e o arquivo defeitos_<motor>_<largura>.txt na pasta. O texto que a página diz mostrar e que a imagem não tem é defeito. No GitHub quem chama é .github/workflows/telas.yml.
Um elemento responde quando, em até 400 milissegundos do clique, a tela muda, ou sai um pedido, uma janela ou um arquivo. O campo também responde recebendo o cursor."""
from __future__ import annotations

import argparse
import base64
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI), str(AQUI.parents[1])]
LARGURA_DO_MENU_EM_GAVETA = 960
LIMITE_DA_TELA = 150      # segundos. A tela mais demorada leva 30

# os elementos que se clicam. Dos repetidos, que são a mesma coisa em linhas da mesma lista, ficam o primeiro e o último
MARCA = r"""(raiz) => {
  const todos = [...document.querySelectorAll(raiz)].flatMap(r => [...r.querySelectorAll('a[href], button, summary, input:not([type=hidden]), select, textarea, [role=button], label:has(~ [data-prova-radio]), li label')]);
  const serve = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && e.checkVisibility({ visibilityProperty: true }) && !e.closest('[hidden], .ui-fora, .sr-only, template, [inert]') && !e.matches('.ui-fora, .skip, .ui-pular'); };
  const vistos = {}, lista = [...new Set(todos)].filter(serve);
  lista.forEach(e => { const dono = e.closest('tr, li, details'), valor = e.tagName === 'BUTTON' && !/^\d|-/.test(e.value) ? e.value : '';
    const forma = e.tagName + '|' + e.className + '|' + (dono ? dono.tagName + (e.name || '').replace(/\d+/g, 'n') + valor : Math.random()); (vistos[forma] = vistos[forma] || []).push(e); });
  const fica = new Set(Object.values(vistos).flatMap(v => v.length > 2 ? [v[0], v[v.length - 1]] : v));
  return lista.filter(e => fica.has(e)).map((e, n) => { e.setAttribute('data-prova', n);
    return [n, e.tagName.toLowerCase() + ' "' + (e.innerText || e.getAttribute('aria-label') || e.name || e.id || '').replace(/\s+/g, ' ').trim().slice(0, 50) + '"', e.disabled || e.getAttribute('aria-disabled') === 'true']; });
}"""
VIGIA = """() => { window.__mudou = []; const m = s => window.__mudou.push(s);
  new MutationObserver(l => l.forEach(x => { if (x.attributeName !== 'data-prova') m(x.type); })).observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
  ['focusin', 'change', 'toggle', 'submit'].forEach(g => document.addEventListener(g, () => m(g), true)); window.addEventListener('scroll', () => m('scroll'), true);
  // a outra aba quem abre é o navegador, e o motor do Safari às vezes não conta isso ao programa: basta o clique chegar ao link sem ninguém o cancelar
  window.addEventListener('click', e => setTimeout(() => { if (!e.defaultPrevented && e.target.closest('a[target=_blank]')) m('outra aba'); })); }"""
# o cursor que só para no elemento conta para o campo. No motor do Chrome ele para também no botão que não faz nada
MUDOU = """n => { const e = document.querySelector(`[data-prova='${n}']`), campo = !!e && e.matches('input, select, textarea, label');
  return !window.__mudou || window.__mudou.some(x => campo || x !== 'focusin') || (!!e && ((e.matches('label') && !!e.control && e.control.checked) || (e.type === 'radio' && e.checked))); }"""
# onde a pessoa clicaria: o meio da primeira linha do elemento, porque o link que quebra em duas linhas tem um vazio no meio da caixa
PONTO = """n => { const e = document.querySelector(`[data-prova='${n}']`), r = e.getClientRects()[0], x = r.left + Math.min(r.width / 2, 300), y = r.top + r.height / 2, t = document.elementFromPoint(x, y);
  const parado = e => { for (let p = e; p && p !== document.body; p = p.parentElement) if (/sticky|fixed/.test(getComputedStyle(p).position)) return p; return null; }; const faixa = t && parado(t), noAlto = faixa && faixa.getBoundingClientRect().top < innerHeight / 2;
  const dele = t && (e === t || e.contains(t) || (t.closest('label') && t.closest('label').control === e));
  return [x, y, dele ? '' : !t ? 'fora da janela' : t.closest('.ui-avisos') ? 'aviso' : t.closest('.topo, thead') || (faixa && noAlto) ? 'alto' : faixa ? 'pé' : t.tagName + '.' + t.className, document.activeElement === e]; }"""
# a rolagem que a própria página começou acabou: dez quadros seguidos na mesma altura. Conta quadros porque na máquina lenta ela começa e acaba mais tarde
PARADA = """() => new Promise(r => { let y = scrollY, iguais = 0, vezes = 0; const olha = () => { iguais = scrollY === y ? iguais + 1 : 0; y = scrollY;
  if (iguais > 9 || ++vezes > 300) r(); else requestAnimationFrame(olha); }; requestAnimationFrame(olha); })"""
# o que sai da janela, o que fica cortado, a letra pequena e um texto por cima do outro. Só conta o que se vê
OLHA = r"""(raiz) => {
  const w = document.documentElement.clientWidth, ruim = [], nome = e => e.tagName.toLowerCase() + ' "' + (e.innerText || e.value || '').replace(/\s+/g, ' ').trim().slice(0, 60) + '"';
  const visto = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && e.checkVisibility({ visibilityProperty: true }) && parseFloat(getComputedStyle(e).opacity) > .05
    && !e.closest('.sr-only, .ui-ouvinte, .ui-fora, .skip, .ui-pular, svg, [aria-hidden=true], .ui-esqueleto, option') && !(e.closest('thead') && getComputedStyle(e.closest('thead')).position === 'absolute'); };
  const corta = (e, r) => { const q = { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; for (let p = e; p && p !== document.body; p = p.parentElement) { const c = getComputedStyle(p);
    if (/hidden|auto|scroll|clip/.test(c.overflowX + c.overflowY)) { const s = p.getBoundingClientRect(); q.left = Math.max(q.left, s.left); q.right = Math.min(q.right, s.right); q.top = Math.max(q.top, s.top); q.bottom = Math.min(q.bottom, s.bottom); } } return q; };
  if (document.documentElement.scrollWidth > w) ruim.push('a página rola de lado: ' + document.documentElement.scrollWidth + ' de ' + w);
  const els = [...document.querySelectorAll(raiz)].flatMap(r => [...r.querySelectorAll('*')]).filter(visto);
  els.filter(e => e.hidden).forEach(e => ruim.push('devia estar escondido: ' + nome(e)));      // a classe do botão passa por cima do hidden
  els.forEach(e => { const r = corta(e, e.getBoundingClientRect()), c = getComputedStyle(e);
    if ((r.right > w + 1 || r.left < -1) && r.right - r.left > 2 && !e.closest('.lateral')) ruim.push('sai da janela: ' + nome(e));
    if (e.matches('button, .br-button, .br-tag, label, h1, h2, th, summary') && /hidden|clip/.test(c.overflowX) && e.scrollWidth > e.clientWidth + 1) ruim.push('texto cortado de lado: ' + nome(e));
    if (e.matches('input:not([type=search])') && e.value && e.scrollWidth > e.clientWidth + 1 && !(e.closest('.br-input') || e.parentElement).querySelector('.nome-inteiro:not(:empty)')) ruim.push('texto cortado no campo: ' + nome(e));
    if (e.matches('select') && e.selectedOptions[0]) { const regua = document.createElement('canvas').getContext('2d'), dito = e.selectedOptions[0].text; regua.font = c.font;
      if (regua.measureText(dito).width > e.clientWidth - parseFloat(c.paddingLeft) - Math.max(parseFloat(c.paddingRight), 18) + 1) ruim.push('texto cortado na lista de escolha: "' + dito + '"'); }
    if (e.matches('button, .br-button, .br-tag') && e.scrollHeight > e.clientHeight + 3) ruim.push('texto passa da altura: ' + nome(e)); });
  const folhas = els.filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()) || e.matches('input, select, textarea'));
  folhas.filter(e => !/^(radio|checkbox)$/.test(e.type)).forEach(e => { if (parseFloat(getComputedStyle(e).fontSize) < 13.99) ruim.push('letra de ' + getComputedStyle(e).fontSize + ': ' + nome(e)); });
  // a faixa e a barra que ficam presas na janela são medidas no lugar delas na página: o que passa por baixo a pessoa rola, e o clique confere (PONTO)
  const presas = els.filter(e => getComputedStyle(e).position === 'sticky' && !e.closest('table')).map(e => [e, e.style.cssText]);
  presas.forEach(([e]) => { e.style.setProperty('position', 'relative', 'important'); e.style.setProperty('inset', 'auto', 'important'); });
  const porCima = '.topo, thead, .ui-avisos, .ui-senha-botao, .ui-escolha-seta', caixas = folhas.filter(e => !e.closest(porCima)).map(e => { const a = document.createRange(); a.selectNodeContents(e);
    return [e, corta(e, e.matches('input, select, textarea') ? e.getBoundingClientRect() : a.getBoundingClientRect())]; });
  caixas.forEach(([a, r], i) => caixas.slice(i + 1).forEach(([b, s]) => { if (a.contains(b) || b.contains(a)) return;
    if (Math.min(r.right, s.right) - Math.max(r.left, s.left) > 3 && Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top) > 3) ruim.push('um por cima do outro: ' + nome(a) + ' e ' + nome(b)); }));
  presas.forEach(([e, antes]) => { e.style.cssText = antes; });
  return [...new Set(ruim)]; }"""
# a página acabou de entrar. Enquanto o miolo aparece aos poucos (tela.css, 0,35 segundo), a foto do motor do Safari o desenha com a opacidade do começo, que é 0, e a pessoa já lê o texto na janela
PARADA = """async () => { const correm = () => document.getAnimations().some(a => a.playState === 'running' && a.effect.getComputedTiming().endTime <= 1500), fim = Date.now() + 3000;
  while (correm() && Date.now() < fim) await new Promise(r => setTimeout(r, 30));
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }"""
# onde está cada texto da tela, em pontos da página inteira, que são os da foto. Fica fora o que acompanha a janela quando ela rola
TEXTOS = r"""(raiz) => { const presa = e => { for (let p = e; p; p = p.parentElement) if (/fixed|sticky/.test(getComputedStyle(p).position)) return true; return false; };
  return [...document.querySelectorAll(raiz)].flatMap(r => [...r.querySelectorAll('*')]).filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())
    && e.checkVisibility({ visibilityProperty: true }) && !e.closest('.sr-only, .ui-ouvinte, .ui-fora, .skip, .ui-pular, svg, option, .ui-esqueleto') && !presa(e)).map(e => {
    const a = document.createRange(); a.selectNodeContents(e); let { left, right, top, bottom } = a.getClientRects()[0] || e.getBoundingClientRect();
    for (let p = e; p && p !== document.body; p = p.parentElement) if (/hidden|auto|scroll|clip/.test(getComputedStyle(p).overflow)) { const s = p.getBoundingClientRect(); left = Math.max(left, s.left); right = Math.min(right, s.right); top = Math.max(top, s.top); bottom = Math.min(bottom, s.bottom); }
    return [e.tagName.toLowerCase() + ' "' + e.innerText.replace(/\s+/g, ' ').trim().slice(0, 60) + '"', Math.floor(left + scrollX), Math.floor(top + scrollY), Math.ceil(right - left), Math.ceil(bottom - top)]; })
    .filter(([, x, y, l, a]) => l > 4 && a > 4 && x >= 0 && y >= 0); }"""
FIM_DA_FOTO_DO_CHROME = 16384      # em pontos de altura: daí para baixo a foto da página inteira sai em branco nesse motor
# dos textos que a página diz mostrar, os que não deixaram tinta na foto: o pedaço deles é de uma cor só
SEM_TINTA = """async ([foto, textos]) => { const i = new Image(); i.src = 'data:image/png;base64,' + foto; await i.decode();
  const tela = document.createElement('canvas'); tela.width = i.width; tela.height = i.height; const c = tela.getContext('2d', { willReadFrequently: true }); c.drawImage(i, 0, 0);
  return textos.filter(([, x, y, l, a]) => { if (x + l > i.width || y + a > i.height) return false;
    const p = c.getImageData(x, y, l, a).data; let menor = 255, maior = 0; for (let n = 0; n < p.length; n += 4) { const v = (2 * p[n] + 5 * p[n + 1] + p[n + 2]) / 8; menor = Math.min(menor, v); maior = Math.max(maior, v); }
    return maior - menor < 40; }).map(t => t[0]); }"""
# os formulários com campo de escrever, com os escondidos abertos. O clique é contado e para aqui, sem enviar nada
FORMAS = r"""(raiz) => { window.__cliques = 0;
  window.addEventListener('click', e => { if (e.target.closest('button')) { window.__cliques++; e.preventDefault(); e.stopImmediatePropagation(); } }, true);
  const formas = [...document.querySelectorAll(raiz)].flatMap(r => [...r.querySelectorAll('form')]);
  formas.forEach(f => { for (let p = f; p; p = p.parentElement) { p.removeAttribute('hidden'); if (p.tagName === 'DETAILS') p.open = true; } });
  return formas.map((f, n) => { f.setAttribute('data-prova-forma', n); const b = [...f.elements].find(e => e.type === 'submit' && e.checkVisibility()); if (b) b.setAttribute('data-prova-botao', n);
    return [n, b ? b.innerText.trim().slice(0, 50) : '']; }).filter(x => x[1]); }"""
CAMPOS_DE_ESCREVER = "input:is(:not([type]), [type=text], [type=search], [type=email], [type=tel]):visible, textarea:visible"
# cada clique acontece numa aba nova: nada do clique anterior sobra nela, nem rascunho nem troca de página pela metade
LIMPA = "try { if (!sessionStorage.getItem('prova')) { localStorage.clear(); sessionStorage.setItem('prova', '1'); } } catch (e) { /* o navegador não guarda nada */ }"


def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c)).strip()


def telas(numeros: dict[str, int]) -> list[dict]:
    lista = []
    for linha in (AQUI / "telas.txt").read_text(encoding="utf-8").splitlines():
        if linha.strip() and not linha.startswith("#"):
            perfil, nome, endereco, passos, onde = ([p.strip() for p in linha.split(" |")] + ["", ""])[:5]
            for chave, valor in numeros.items():
                endereco = endereco.replace("{" + chave + "}", str(valor))
            lista.append({"perfil": perfil, "nome": nome, "endereco": endereco, "passos": [p.strip() for p in passos.split(" > ") if p.strip()], "onde": onde or "main"})
    return lista


def escolhidas(todas: list[dict], pedido: str | None, mensagem: str) -> list[dict]:
    """As telas pedidas. Cada nome pedido vale para toda tela que começa com ele, e nome que não existe para a prova, com a lista dos que existem."""
    if pedido is None:
        achado = re.search(r"\[telas(?::([^\]]*))?\]", mensagem)
        pedido = (achado[1] if achado else "") or ""
    nomes = [sem_acento(n) for n in re.split(r"[,;]", pedido) if n.strip()]
    perdidos = [n for n in nomes if not any(sem_acento(t["nome"]).startswith(n) for t in todas)]
    if perdidos:
        sys.exit(f"não há tela com o nome {', '.join(perdidos)}. As que há: {', '.join(t['nome'] for t in todas)}")
    return [t for t in todas if not nomes or any(sem_acento(t["nome"]).startswith(n) for n in nomes)]


class Relogio:
    """Derruba o navegador que parou de responder. O clique e a pergunta à página não têm prazo no Playwright: em 27/12/2026 o Chrome travou em 390 e em 1800 na máquina do GitHub, e as duas
    rodadas só acabaram cortadas aos 40 minutos, sem lista nenhuma. Derrubado o navegador, a espera vira erro, e a tela roda de novo num navegador novo."""

    def __init__(self, marca: str) -> None:
        self.marca, self.fim, self.caiu = marca, 0.0, False
        threading.Thread(target=self._vigia, daemon=True).start()

    def _vigia(self) -> None:
        while True:
            time.sleep(1)
            if self.fim and time.time() > self.fim:
                self.fim, self.caiu = 0.0, True
                subprocess.run(["pkill", "-9", "-f", "--", self.marca], check=False)


def abre_navegador(p, motor: str, marca: str):
    """O navegador escondido. O do Chrome leva a marca na linha de comando, que é por onde o relógio o acha. O do Safari nunca travou, e recusa opção que não conhece."""
    return getattr(p, motor).launch(args=[marca] if motor == "chromium" else [])


def prova_a_tela(prova: "Prova", tela: dict, relogio: Relogio, abre) -> None:
    """Uma tela, dentro do prazo. Se o navegador caiu no meio, ela roda mais uma vez num novo, e só a segunda queda vira defeito da tela."""
    for vez in (1, 2):
        antes, relogio.caiu, relogio.fim = len(prova.defeitos), False, time.time() + LIMITE_DA_TELA
        prova.prova(tela)
        relogio.fim = 0.0
        if not relogio.caiu and prova.navegador.is_connected():
            return
        prova.gente, prova.pg, prova.de_quem, prova.navegador = {}, None, "", abre()
        if vez == 1:
            del prova.defeitos[antes:]
            print(f"{tela['nome']}: o navegador parou de responder, e a tela roda de novo", flush=True)


class Prova:
    def __init__(self, casa, navegador, motor: str, largura: int, saida: Path) -> None:
        self.casa, self.navegador, self.motor, self.largura, self.saida = casa, navegador, motor, largura, saida
        self.gente, self.pg, self.de_quem, self.erros, self.defeitos, self.cliques = {}, None, "", [], [], 0

    def aba(self, perfil: str):
        """Uma aba limpa da pessoa deste perfil, que já entrou no sistema. No motor do Safari ela é nova, e a do clique anterior se fecha. No do Chrome, abrir aba na máquina do GitHub
        demora mais do que o clique, e a mesma aba serve depois de esvaziada."""
        if self.pg and self.motor == "chromium" and self.de_quem == perfil:
            for _ in range(6):
                try:
                    self.pg.wait_for_timeout(120)       # a troca de página que o clique anterior começou acaba antes
                    self.pg.wait_for_load_state()
                    self.pg.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
                    return self.pg
                except Exception:  # noqa: BLE001 - a página trocou no meio
                    self.pg.wait_for_timeout(200)
        if self.pg:
            if self.motor == "chromium":                # na rodada 52167320342 a prova parou 35 minutos na troca de perfil, em 390 e em 1280: a aba se fechava com uma troca de página pela metade
                try:
                    self.pg.wait_for_timeout(400)
                    self.pg.wait_for_load_state()
                except Exception:  # noqa: BLE001 - a página trocou no meio
                    pass
            self.pg.close()
        self.de_quem = perfil
        novo = perfil not in self.gente
        if novo:
            contexto = self.navegador.new_context(locale="pt-BR", timezone_id="America/Sao_Paulo", viewport={"width": self.largura, "height": 844 if self.largura < 500 else 900})
            contexto.set_default_timeout(20_000)
            contexto.add_init_script(LIMPA)
            self.gente[perfil] = contexto
        self.pg = self.gente[perfil].new_page()
        # o motor do Chrome avisa quando a página seguinte corta a troca com movimento, e nada se perde (tests/test_espera_no_navegador.py)
        self.pg.on("pageerror", lambda e: self.erros.append(f"erro no código da página: {str(e)[:200]}") if "Transition was skipped" not in str(e) else None)
        self.pg.on("dialog", lambda d: d.accept())
        if novo and perfil != "ninguem":
            self.entra(self.pg, perfil)
        return self.pg

    def entra(self, pg, perfil: str) -> None:
        from casa import SENHA
        pg.goto(self.casa.raiz + "/entrar")
        pg.fill("#email", f"{perfil}@prova.invalid")
        pg.fill("#senha", SENHA)
        pg.click("form button[type=submit]")
        pg.wait_for_url(lambda u: "/entrar" not in u)
        pg.wait_for_load_state()
        pg.wait_for_timeout(700)       # a troca de página acaba antes de ir adiante. Cortada no meio, no Safari do Linux, a tela de entrar ficava pintada por cima da foto seguinte

    def passo(self, pg, passo: str) -> None:
        if passo.startswith("no celular "):
            if self.largura > LARGURA_DO_MENU_EM_GAVETA:
                return
            passo = passo.removeprefix("no celular ")
        verbo, _, resto = passo.partition(" ")
        if verbo == "clica":
            pg.locator(resto).first.click()
        elif verbo == "escreve":
            onde, _, texto = resto.partition(" = ")
            pg.fill(onde, texto)
        elif verbo == "tecla":
            pg.keyboard.press(resto)
        elif verbo == "espera":
            pg.locator(resto).first.wait_for()
        elif verbo == "pausa":
            pg.wait_for_timeout(int(resto))
        else:
            raise ValueError(f"passo que a prova não conhece: {passo}")

    def abre(self, tela: dict):
        pg = self.aba(tela["perfil"])
        self.casa.volta_ao_comeco()
        pg.goto(self.casa.raiz + tela["endereco"])
        if "/entrar" in pg.url and tela["perfil"] != "ninguem":      # o clique anterior foi em Sair
            self.entra(pg, tela["perfil"])
            pg.goto(self.casa.raiz + tela["endereco"])
        pg.wait_for_timeout(120)
        for passo in tela["passos"]:
            try:
                self.passo(pg, passo)
            except Exception as erro:  # a lista diz em que passo a tela parou, e a foto mostra o que havia nela
                nome = re.sub(r"[^a-z0-9]+", "-", sem_acento(tela["nome"])).strip("-")
                pg.screenshot(path=self.saida / f"{self.motor}_{self.largura}_{nome}_parou.png")
                raise RuntimeError(f"no passo {passo}, em {urlsplit(pg.url).path}: {str(erro).splitlines()[0]}") from erro
        return pg

    def clica(self, pg, n: int, rotulo: str) -> str:
        """O que há de errado com este clique, ou vazio."""
        alvo, saiu = pg.locator(f"[data-prova='{n}']"), []
        if not alvo.count():
            return f"sumiu quando a tela abriu de novo: {rotulo}"
        if pg.evaluate(PONTO, n)[2]:      # o que já está à mão fica onde está: a barra presa no pé do documento some quando a página rola até o fim
            alvo.evaluate("e => e.scrollIntoView({ block: 'nearest' })")      # sem esperar a animação de entrada, que na máquina lenta demora
            pg.wait_for_timeout(60)
        for _ in range(5):
            x, y, coberto, ja = pg.evaluate(PONTO, n)
            if coberto == "alto":                       # debaixo da barra do alto, que fica parada: a pessoa rola um pouco para cima
                pg.evaluate("window.scrollBy({ top: -200, behavior: 'instant' })")
            elif coberto == "pé":                       # e para baixo, quando é a barra que acompanha a leitura
                pg.evaluate("window.scrollBy({ top: 200, behavior: 'instant' })")
            elif coberto == "fora da janela":           # a página ainda rolava até o formulário que abriu, e levou o elemento junto: a prova espera ela parar e o traz de volta
                pg.evaluate(PARADA)
                alvo.evaluate("e => e.scrollIntoView({ block: 'nearest', behavior: 'instant' })")
            elif not coberto.startswith("HTML"):        # no começo de cada página o navegador mostra a passagem de uma para a outra, e nada recebe clique
                break
            pg.wait_for_timeout(250)
        if coberto == "aviso":                          # o aviso de certo passa por cima por 8 segundos, e tem o botão de fechar
            return ""
        if coberto:
            return f"coberto por {coberto[:60]}: {rotulo}"
        for quem, sinal in ((pg.context, "page"), (pg, "download"), (pg, "request")):
            quem.once(sinal, lambda *_a: saiu.append(1))
        pg.evaluate(VIGIA)
        antes = pg.url
        pg.mouse.click(x, y)
        self.cliques += 1
        if ja and not rotulo.startswith(("button", "a ")):
            return ""
        for _ in range(8):
            pg.wait_for_timeout(50)
            try:
                if saiu or pg.url != antes or pg.evaluate(MUDOU, n):
                    return ""
            except Exception:  # noqa: BLE001 - a página já é outra
                return ""
        return f"não responde: {rotulo}"

    def fotografa(self, pg, onde: str, arquivo: Path) -> list[str]:
        """A foto da página inteira, já parada, e os textos que a página diz mostrar e que a foto não tem. Só entra na lista o que falta em duas fotos, com um segundo entre elas."""
        faltam: list[str] | None = None
        for espera in (0, 1000):
            pg.wait_for_timeout(espera)
            pg.evaluate(PARADA)
            antes = pg.evaluate(TEXTOS, onde)
            foto = pg.screenshot(path=arquivo, full_page=True)
            depois = pg.evaluate(TEXTOS, onde)
            lugares: dict[str, list] = {}
            for nome, *lugar in depois:
                lugares.setdefault(nome, []).append(lugar)
            # o que mudou de lugar durante a foto não conta. A folga de 2 pontos é do motor do Chrome, que arredonda a altura do texto de outro jeito depois da foto da página inteira
            parados = [t for t in antes if (self.motor != "chromium" or t[2] + t[4] <= FIM_DA_FOTO_DO_CHROME) and any(all(abs(x - y) <= 2 for x, y in zip(t[1:], lugar)) for lugar in lugares.get(t[0], []))]
            mesa = pg.context.new_page()                # a conta dos pontos da foto é feita numa aba vazia, para não depender das regras da página
            try:
                sem = mesa.evaluate(SEM_TINTA, [base64.b64encode(foto).decode(), parados])
            finally:
                mesa.close()
            faltam = sem if faltam is None else [t for t in faltam if t in sem]
            if not faltam:
                return []
        return [f"a foto não mostra {len(faltam)} de {len(antes)} textos da página, a começar por: {faltam[0]}"]

    def escreve_e_clica(self, pg, raiz: str) -> list[str]:
        """O primeiro clique depois de escrever tem de chegar ao botão. Ele se perde quando a saída do campo muda o botão de lugar, e no motor do Safari também quando ela troca o que está
        dentro dele (27/12/2026)."""
        perdidos = []
        for n, rotulo in pg.evaluate(FORMAS, raiz):
            campos, botao = pg.locator(f"[data-prova-forma='{n}']").locator(CAMPOS_DE_ESCREVER), pg.locator(f"[data-prova-botao='{n}']")
            escritos = 0
            for i in range(campos.count()):
                try:
                    campos.nth(i).fill("12/12/2027" if campos.nth(i).get_attribute("data-dia", timeout=1500) is not None else "texto 12", timeout=1500)
                    escritos += 1
                except Exception:  # noqa: BLE001 - o campo só de ler, e o que a página tirou enquanto se escrevia noutro
                    continue
            if not escritos or not botao.count() or not botao.is_enabled():
                continue
            botao.evaluate("e => e.scrollIntoView({ block: 'center', behavior: 'instant' })")
            pg.wait_for_timeout(80)
            if botao.evaluate("b => { const r = b.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !t || !b.contains(t); }"):
                continue
            caixa, antes = botao.bounding_box(), pg.evaluate("window.__cliques")
            pg.mouse.click(caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2)
            self.cliques += 1
            if pg.evaluate("window.__cliques") == antes:
                perdidos.append(f'o primeiro clique depois de escrever se perde: button "{rotulo}"')
        return perdidos

    def prova(self, tela: dict) -> None:
        achados = []
        try:
            pg = self.abre(tela)
            nome = re.sub(r"[^a-z0-9]+", "-", sem_acento(tela["nome"])).strip("-")
            achados += self.fotografa(pg, tela["onde"], self.saida / f"{self.motor}_{self.largura}_{nome}.png")
            achados += pg.evaluate(OLHA, tela["onde"])
            para_clicar = pg.evaluate(MARCA, tela["onde"])
            achados += self.escreve_e_clica(self.abre(tela), tela["onde"])
            suja = True                                 # a foto inteira mexe na janela, e o primeiro clique parte da tela aberta de novo
            for n, rotulo, desligado in para_clicar:
                if desligado:                           # o botão desligado diz isso na própria aparência
                    continue
                if suja:
                    pg = self.abre(tela)
                    pg.evaluate(MARCA, tela["onde"])
                # quem só recebe o cursor não muda a tela, e ela não precisa abrir de novo. A busca é exceção: o Esc daqui de baixo apaga o que está escrito nela
                suja = not rotulo.startswith(("input", "textarea", "select", "label")) or pg.locator(f"[data-prova='{n}'][type=search]").count() > 0
                try:
                    achado = self.clica(pg, n, rotulo)
                    if achado.startswith("não responde"):      # só entra na lista o que falha de novo, com a tela recém-aberta
                        pg, suja = self.abre(tela), True
                        pg.evaluate(MARCA, tela["onde"])
                        achado = self.clica(pg, n, rotulo)
                    achados.append(achado)
                except Exception as erro:  # noqa: BLE001 - o que quebrou vira linha da lista, e a prova segue
                    achados.append(f"o clique quebrou em {rotulo}: {str(erro).splitlines()[0][:160]}")
                    suja = True
                for outra in pg.context.pages:
                    if outra != pg:
                        outra.close()
                if not suja:
                    pg.keyboard.press("Escape")
        except Exception as erro:  # noqa: BLE001
            achados.append(f"a tela não abriu como o telas.txt diz: {str(erro).splitlines()[0][:300]}")
        achados += self.erros + self.casa.pedidos
        self.erros.clear()
        self.casa.pedidos.clear()
        self.defeitos += [f"{tela['nome']} | {a}" for a in dict.fromkeys(a for a in achados if a)]


def main() -> int:
    pede = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pede.add_argument("motor", choices=("webkit", "chromium"))
    pede.add_argument("largura", type=int)
    pede.add_argument("--telas")
    pede.add_argument("--saida", type=Path, default=Path("prova"))
    opcoes, comeco = pede.parse_args(), time.time()
    from playwright.sync_api import sync_playwright

    from casa import Casa
    quais = [t["nome"] for t in escolhidas(telas({}), opcoes.telas, os.environ.get("MENSAGEM", ""))]      # o nome errado para aqui, antes de montar o banco
    opcoes.saida.mkdir(parents=True, exist_ok=True)
    casa = Casa()
    try:
        with sync_playwright() as p:
            marca = f"--prova-das-telas={os.getpid()}"
            abre, relogio = (lambda: abre_navegador(p, opcoes.motor, marca)), Relogio(marca)
            prova = Prova(casa, abre(), opcoes.motor, opcoes.largura, opcoes.saida)
            for tela in telas(casa.numeros):
                if tela["nome"] in quais:
                    antes = len(prova.defeitos)
                    prova_a_tela(prova, tela, relogio, abre)
                    print(f"{tela['nome']}: {len(prova.defeitos) - antes} defeitos, {time.time() - comeco:.0f} s", flush=True)
            prova.navegador.close()
    finally:
        casa.fecha()
    resumo = f"{opcoes.motor} {opcoes.largura}: {len(quais)} telas, {prova.cliques} cliques, {len(prova.defeitos)} defeitos, {time.time() - comeco:.0f} s"
    texto = "\n".join([resumo, *(f"- {d}" for d in prova.defeitos)]) + "\n"
    (opcoes.saida / f"defeitos_{opcoes.motor}_{opcoes.largura}.txt").write_text(texto, encoding="utf-8")
    print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
