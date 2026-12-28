"""Ponto 2, a varredura das páginas: abre toda página de cada papel, em 390, 1280 e 1800 de largura, e procura o que um servidor não devia ver.

Entrada: as telas do telas.txt da prova das telas e as de TELAS_DAS_ETAPAS, que são a compra, os documentos e os preços em cada etapa.
O que acontece: lê todo texto da página, inclusive o que só aparece depois (avisos escondidos, listas fechadas), e procura frase proibida, palavra de sistema, travessão e data fora do formato
do Brasil. Depois confere o nome de cada botão, o rótulo de cada campo e o texto cortado. As frases que só aparecem quando algo falha saem da leitura do código das telas.
Saída: paginas.jsonl, com uma linha por tela, largura e motor, e achados_das_paginas.txt, com cada achado uma vez, onde aparece e em que arquivo e linha está."""
from __future__ import annotations

import ast
import importlib
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from comum import AVISO, IMPEDE, LISTA, NAO_RODOU, Anota, Pessoa
from lugar import aberto

LARGURAS = (390, 1280, 1800)
PARADAS = ("estudo-tecnico", "enviado", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "pronto")
DOCUMENTOS = {"estudo-tecnico": ("pedido", "estudo_tecnico"), "enviado": ("estudo_tecnico",), "termo-de-referencia": ("termo_de_referencia",), "requisicao": ("requisicao",),
              "edital": ("edital", "minuta_do_contrato"), "pronto": ("pedido", "estudo_tecnico", "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato")}
GERAIS = ("/", "/compras", "/pedido", "/busca?q=papel", "/fornecedores", "/usuarios", "/plano-anual", "/custo-ia", "/esqueci-a-senha", "/nao-existe")
# as três frases que o Ramon proibiu, e as da mesma família, que vão para a lista dele
REGRAS = (
    ("frase proibida", AVISO, re.compile(r"tente de novo|tente novamente|tentar outra vez", re.IGNORECASE)),
    ("frase parecida com a proibida", LISTA, re.compile(r"tentar de novo|tentar novamente|tente outra vez|tente mais tarde", re.IGNORECASE)),
    ("palavra de sistema", AVISO, re.compile(r"\b(log-?in|log-?out|tokens?|cookies?|back-?end|front-?end|api|time-?out|caches?|null|none|undefined|nan|traceback|exception|https?|json|sql|query|slug|payload|"
                                             r"requests?|deploy|bugs?|uploads?|downloads?|templates?|prompts?|llm|embeddings?|hash|strings?|array|lambda|debug|admin|default|endpoint|scripts?|banco de dados|id)\b", re.IGNORECASE)),
    ("pedaço de código na tela", IMPEDE, re.compile(r"\b[a-zà-ú]+_[a-zà-ú_]+\b|\$?\{[a-z_. ]+\}|%\([a-z]+\)s|&(?:nbsp|amp|lt|gt|quot|#\d+);|</?(?:br|b|p|div|span|strong|a)\b[^>]*>")),
    ("travessão", AVISO, re.compile("\u2014")),
    ("traço médio", LISTA, re.compile("\u2013")),
    ("data fora do formato do Brasil", AVISO, re.compile(r"\b(?:19|20)\d{2}[-/](?:0\d|1[0-2])[-/][0-3]\d\b|(?<![\d/.])\d{1,2}/\d{1,2}/\d{2}(?![\d/])|(?<![\d/.])\d{1,2}/(?:1[3-9]|[2-9]\d)/(?:19|20)\d{2}\b|"
                                                         r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}(?:,|\b)|\b\d{1,2}:\d{2} ?[AP]M\b")))
ENDERECO = re.compile(r"https?://\S+|\b[\w.-]+@[\w.-]+\b|\b[\w-]+(?:\.[\w-]+)*\.(?:gov|com|org)(?:\.br)?\S*", re.IGNORECASE)      # endereço e e-mail não são palavra de sistema
LE = r"""() => {
  const limpo = t => (t || '').replace(/\s+/g, ' ').trim(), visto = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && e.checkVisibility({ visibilityProperty: true }); };
  const textos = new Set([limpo(document.title)]), anda = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = anda.nextNode(); n; n = anda.nextNode()) { const e = n.parentElement; if (e && !e.closest('script, style, noscript') && limpo(n.data)) { const bloco = e.closest('p, li, td, th, h1, h2, h3, h4, button, a, label, summary, legend, option, dt, dd, caption') || e; const t = limpo(bloco.textContent); textos.add(t.length < 700 ? t : limpo(n.data)); } }
  document.querySelectorAll('template').forEach(t => { const x = limpo(t.content.textContent.replace(/\{n\}/g, '1')); if (x) textos.add(x.slice(0, 700)); });
  document.querySelectorAll('[placeholder], [title], [aria-label], [alt], [data-confirma], [data-aviso]').forEach(e => ['placeholder', 'title', 'aria-label', 'alt', 'data-confirma', 'data-aviso'].forEach(a => { if (limpo(e.getAttribute(a))) textos.add(limpo(e.getAttribute(a))); }));
  const dito = e => (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map(i => limpo((document.getElementById(i) || {}).textContent)).join(' ').trim();
  const nome = e => limpo(e.getAttribute('aria-label')) || dito(e) || limpo(e.textContent) || limpo(e.title) || limpo(e.value) || [...e.querySelectorAll('img[alt], svg title')].map(x => limpo(x.alt || x.textContent)).join(' ').trim();
  const onde = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.name ? '[name=' + e.name + ']' : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  const semNome = [...document.querySelectorAll('button, [role=button], a[href], summary, input[type=submit], input[type=button], input[type=image]')].filter(e => visto(e) && !e.closest('[aria-hidden=true]') && !nome(e)).map(onde);
  const semRotulo = [...document.querySelectorAll('input, select, textarea')].filter(e => !/^(hidden|submit|button|image|reset)$/.test(e.type) && (visto(e) || e.type === 'file') && !e.closest('[aria-hidden=true], [inert]') && !limpo(e.getAttribute('aria-label')) && !dito(e)
    && ![...(e.labels || [])].some(l => limpo(l.textContent)) && !limpo(e.title)).map(e => onde(e) + (e.placeholder ? ' só com a dica "' + e.placeholder + '"' : ''));
  const cortado = [...document.querySelectorAll('main *, .topo *, body > footer *')].filter(e => visto(e) && !e.closest('.sr-only, svg, [aria-hidden=true]') && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())).filter(e => { const c = getComputedStyle(e);
    return (/hidden|clip/.test(c.overflowX) && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0) || (/hidden|clip/.test(c.overflowY) && e.scrollHeight > e.clientHeight + 3 && e.clientHeight > 0); }).map(e => limpo(e.textContent).slice(0, 80));
  return { textos: [...textos].filter(Boolean), semNome: [...new Set(semNome)], semRotulo: [...new Set(semRotulo)], cortado: [...new Set(cortado)] }; }"""
ABRE_TUDO = "() => document.querySelectorAll('main details:not([open])').forEach(d => { d.open = true; })"


def do_texto(texto: str) -> list[tuple[str, str, str]]:
    """O que as regras acham num texto: a regra, a gravidade e o pedaço da frase em volta."""
    sem_endereco, achados = ENDERECO.sub(" ", texto.replace("<b>Café</b>", "Café")), []      # a empresa de nome <b>Café</b> é da prova dos fornecedores, e aparecer como texto é o certo
    for regra, gravidade, procura in REGRAS:
        for m in procura.finditer(sem_endereco):
            achados.append((regra, gravidade, f"{m[0]}: {sem_endereco[max(0, m.start() - 45):m.end() + 45].strip()}"))
    return achados


def frases_do_codigo(codigo: Path) -> list[tuple[str, int, str]]:
    """Cada texto escrito no código das telas, com o arquivo e a linha. Não entram os textos que explicam o programa nem os comentários."""
    frases = []
    for arquivo in sorted((codigo / "contato").glob("*.py")):
        fonte = arquivo.read_text(encoding="utf-8")
        if not re.search(r"tela|visual", arquivo.stem) and "br-message" not in fonte and "<p" not in fonte:
            continue
        arvore = ast.parse(fonte)
        explica = {id(no.body[0].value) for no in ast.walk(arvore) if isinstance(no, (ast.Module, ast.FunctionDef, ast.ClassDef)) and no.body and isinstance(no.body[0], ast.Expr)}
        do_log = {id(x) for no in ast.walk(arvore) if isinstance(no, ast.Call) and getattr(no.func, "id", getattr(no.func, "attr", "")) in ("print", "compile", "getenv", "para_o_log") for x in ast.walk(no)}
        frases += [(arquivo.name, no.lineno, no.value) for no in ast.walk(arvore) if isinstance(no, ast.Constant) and isinstance(no.value, str) and len(no.value) > 3 and id(no) not in explica | do_log]
    for arquivo in sorted((codigo / "contato" / "tela_estatica").glob("*.js")):
        if "min" in arquivo.stem or arquivo.stat().st_size > 400_000:
            continue
        for n, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1):
            sem_nota = re.sub(r"(^|\s)//.*$", "", linha)
            frases += [(arquivo.name, n, x[1] or x[2] or x[3]) for x in re.finditer(r"'((?:[^'\\]|\\.){4,})'|\"((?:[^\"\\]|\\.){4,})\"|`((?:[^`\\]|\\.){4,})`", sem_nota)]
    return frases


def onde_no_codigo(trecho: str, frases: list[tuple[str, int, str]]) -> str:
    """O arquivo e a linha do texto. Vazio quando ele veio do dado, como o nome de uma compra de outro órgão."""
    achado, _, frase = trecho.partition(": ")
    for tamanho in (40, 24, 14):
        i = max(frase.find(achado), 0)
        pedaco = frase[max(0, i - tamanho // 3):i + len(achado) + tamanho].strip()
        for arquivo, linha, texto in frases:
            if len(pedaco) > 8 and pedaco in " ".join(texto.split()):
                return f"{arquivo}:{linha}"
    return ""


def as_telas(lugar, prova) -> list[dict]:
    """As telas de cada papel: as do telas.txt, as gerais para quem aprova, e a compra, os documentos e os preços em cada etapa."""
    lista = [t for t in prova.telas(lugar.numeros) if lugar.onde == "copia" or not t["passos"]]
    for t in lista:      # a cópia tem mais gente do que a prova das telas, e a pessoa que o passo clica pode estar em outra página da lista
        if t["endereco"] == "/usuarios" and (nome := re.search(r"tr:has-text\('([^']+)'\)", " ".join(t["passos"]))):
            t["endereco"] += "?usuarios-busca=" + quote(nome[1])
    for quem in ("central", "saude", "educacao", "aprova"):
        ja = {t["endereco"] for t in lista if t["perfil"] == quem and not t["passos"]}
        lista += [{"perfil": quem, "nome": rota, "endereco": rota, "passos": [], "onde": "main"} for rota in GERAIS if rota not in ja and not (quem == "educacao" and rota != "/compras")]
    for quem in ("central", "saude", "aprova"):
        for parada in PARADAS:
            n = lugar.numeros.get(f"saude:{parada}")
            rotas = [f"/compra?processo={n}", *(f"/documento?processo={n}&tipo={t}" for t in DOCUMENTOS.get(parada, ())), *([f"/precos?processo={n}", f"/precos?processo={n}&tabela=1"] if parada in ("pesquisa-de-precos", "pronto") else [])]
            for rota in rotas if quem != "aprova" or parada in ("enviado", "termo-de-referencia", "pronto") else ():
                nome = rota.split("?")[0].strip("/") + (" " + rota.split("tipo=")[1].replace("_", " ") if "tipo=" in rota else "") + (" na tabela" if "tabela" in rota else "")
                lista.append({"perfil": quem, "nome": f"{nome}, na etapa {parada}", "endereco": rota, "passos": [], "onde": "main", "sem_numero": n is None})
    return lista


def olha(pg, tela: dict, prova) -> list[tuple[str, str, str]]:
    """Os achados da página aberta: primeiro como ela abre, e depois com todas as partes fechadas abertas."""
    achados = []
    for vez in ("como abre", "com tudo aberto"):
        if vez == "com tudo aberto":
            if not pg.locator("main details:not([open])").count():
                break
            pg.evaluate(ABRE_TUDO)
            pg.wait_for_timeout(250)
        lido = pg.evaluate(LE)
        achados += [a for t in lido["textos"] for a in do_texto(t)]
        achados += [("botão sem nome", IMPEDE, x) for x in lido["semNome"]] + [("campo sem rótulo", AVISO, x) for x in lido["semRotulo"]] + [("texto cortado", AVISO, x) for x in lido["cortado"]]
        for ruim in pg.evaluate(prova.OLHA, tela["onde"]):
            regra, _, resto = ruim.partition(": ")
            achados.append((regra if regra.startswith(("texto", "sai", "a página", "um por")) else "letra pequena", LISTA if regra.startswith(("letra", "um por")) else AVISO, resto or ruim))
    return list(dict.fromkeys(achados))


def roda(a) -> int:
    prova = importlib.import_module("scripts.prova_das_telas.__main__")
    anota, frases, juntos = Anota("paginas", a.saida, a.onde, a.motor), frases_do_codigo(Path(a.codigo).resolve()), defaultdict(lambda: defaultdict(set))
    for arquivo, linha, texto in frases:
        for regra, gravidade, trecho in do_texto(texto):
            if regra in ("frase proibida", "frase parecida com a proibida", "travessão"):
                juntos[(regra, gravidade, trecho)]["código"].add(f"{arquivo}:{linha}")
    no_codigo = [f"{regra} em {min(onde['código'])}: {trecho.partition(': ')[2]}" for (regra, gravidade, trecho), onde in juntos.items() if gravidade != LISTA]
    anota("frases escritas no código das telas, inclusive as que só aparecem quando algo falha", not no_codigo, "; ".join(no_codigo[:5]), gravidade=AVISO, etapa="código")
    with aberto(a) as (lugar, navegador):
        for largura in (a.largura,) if a.largura else LARGURAS:
            gente: dict[str, Pessoa] = {}
            for tela in as_telas(lugar, prova):
                nome = f"{tela['perfil']}, {tela['nome']}, {largura}"
                if a.so and not nome.startswith(a.so):
                    continue
                if tela.get("sem_numero") or "{" in tela["endereco"]:
                    anota(nome, NAO_RODOU, "não há compra nesta etapa neste lugar", etapa=tela["nome"])
                    continue
                if lugar.onde == "copia":
                    lugar.volta_ao_comeco()
                quem = gente.get(tela["perfil"]) or gente.setdefault(tela["perfil"], Pessoa(navegador, lugar, tela["perfil"], largura=largura, altura=844 if largura < 500 else 900))
                quem.pg.close()
                quem.pg, quem.erros = quem.aba(), []
                try:
                    codigo = quem.abre(tela["endereco"])
                    faz = prova.Prova(lugar, navegador, a.motor, largura, a.saida)
                    for passo in tela["passos"]:
                        faz.passo(quem.pg, passo)
                    quem.pg.wait_for_timeout(350)
                    achados = olha(quem.pg, tela, prova)
                except Exception as erro:  # noqa: BLE001 - a tela que não abre é um achado, e as outras seguem
                    anota(nome, False, f"a tela não abriu: {type(erro).__name__}: {str(erro)[:200]}", etapa=tela["nome"], imagem=quem.foto(a.saida, nome))
                    continue
                achados += [("erro no código da página", IMPEDE, e) for e in quem.erros]
                if codigo >= 400 and "nao-existe" not in tela["endereco"]:
                    achados.append(("a página responde com erro", LISTA, f"{codigo} em {tela['endereco'].split('?')[0]} para {tela['perfil']}"))
                for regra, gravidade, trecho in achados:
                    chave = juntos[(regra, gravidade, re.sub(r"\d{3,}", "N", trecho))]
                    chave["telas"].add(f"{tela['perfil']}, {tela['nome']}"), chave["larguras"].add(largura), chave["motores"].add(a.motor)
                graves = [x for x in achados if x[1] != LISTA]
                anota(nome, not graves, "; ".join(f"{r}: {t}" for r, _, t in graves[:6]), gravidade=IMPEDE if any(g == IMPEDE for _, g, _ in graves) else AVISO, etapa=tela["nome"],
                      imagem=quem.foto(a.saida, f"{nome}_{a.motor}") if graves else "", segundos=quem.tempos[-1][1])
            for quem in gente.values():
                quem.fecha()
    escreve_os_achados(a, juntos, frases)
    return anota.resumo()


def escreve_os_achados(a, juntos: dict, frases: list) -> None:
    arquivo = a.saida / f"achados_das_paginas_{a.motor}{'_' + str(a.largura) if a.largura else ''}.txt"
    linhas = []
    for (regra, gravidade, trecho), onde in sorted(juntos.items(), key=lambda x: ({IMPEDE: 0, AVISO: 1, LISTA: 2}[x[0][1]], x[0][0], -len(x[1]["telas"]))):
        telas, lugar = sorted(onde["telas"]), "; ".join(sorted(onde["código"])) or onde_no_codigo(trecho, frases)
        linhas.append(f"[{gravidade}] {regra} | {trecho} | " + (f"{len(telas)} tela(s): {' / '.join(telas[:3])} | larguras {sorted(onde['larguras'])}" if telas else "só quando algo falha")
                      + f" | {lugar or 'veio do dado, e não do código das telas'}")
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"{len(linhas)} achados em {arquivo}")
