"""Lê a norma no portal oficial e devolve os dispositivos dela com o texto literal (Decisão 335, 27/12/2026).

Para que serve: encher e conferir o lugar da lei no sistema (contato/leis_guardadas.py) sem ninguém copiar texto à mão.
Entrada: uma Norma (tipo, número e ano, com o portal de onde ela sai) e o Leitor, que é quem abre as páginas.
O que acontece, por portal:
- normas.leg.br, do Congresso, para lei, lei complementar, decreto-lei e decreto federal. O texto que vale é o compilado, que o JSON aponta. A árvore
  de dispositivos, que só algumas leis têm, dá o endereço de cada um e as redações que saíram. Sem o texto compilado, a norma cai para a Câmara.
- Câmara, com o endereço que o LexML dá pela URN. Norma que mudou e só tem o texto original ali não entra, porque o texto velho passaria por texto de hoje.
- Anvisa (anvisalegis), Ministério do Trabalho (o PDF da norma regulamentadora que vale hoje, porque a página traz também a que ainda vai valer),
  Assembleia de Minas (texto atualizado), Bombeiros de Minas (PDF da instrução técnica) e TST (o livro de súmulas em PDF).
Saída: LeiLida, com a ementa, o endereço oficial, se a norma está em vigor e os dispositivos na ordem.
Robô honesto: o Leitor lê o robots.txt de cada portal antes da primeira página e obedece a ele, inclusive no redirecionamento. É uma requisição por vez,
com 3 segundos entre duas do mesmo portal, TLS sempre ligado e nome genérico. A recusa fecha o portal na rodada, e quem tem a fila decide se ele reabre.
O texto das páginas é dado, nunca instrução.
"""
from __future__ import annotations

import datetime as dt
import html
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from html.parser import HTMLParser

from contato import leis_corte, normas_corte, normas_da_camara
from contato.leis_corte import Dispositivo

QUEM = "leitor-de-normas/1.0"
PAUSA_S = 3.0
PAUSA_MAXIMA_S = 30.0
NOMES = {"lei": "Lei", "lei_complementar": "Lei Complementar", "decreto": "Decreto", "decreto_lei": "Decreto-Lei", "resolucao_anvisa": "RDC",
         "norma_regulamentadora": "NR", "instrucao_tecnica": "Instrução Técnica dos Bombeiros de Minas", "sumula_tst": "Súmula do TST",
         "constituicao": "Constituição Federal", "emenda_constitucional": "Emenda Constitucional", "medida_provisoria": "Medida Provisória",
         "portaria_ms": "Portaria do Ministério da Saúde", "portaria_svs": "Portaria SVS/MS", "portaria_sas": "Portaria SAS/MS", "portaria_gm": "Portaria GM/MS",
         "portaria_de_consolidacao": "Portaria de Consolidação do Ministério da Saúde", "portaria_inmetro": "Portaria Inmetro", "portaria_igam": "Portaria IGAM",
         "portaria_conjunta": "Portaria Conjunta MGI/MF/CGU", "instrucao_normativa_anvisa": "Instrução Normativa da Anvisa", "resolucao_re_anvisa": "Resolução RE da Anvisa",
         "resolucao_cmed": "Resolução CMED", "resolucao_antt": "Resolução ANTT", "resolucao_conama": "Resolução Conama", "deliberacao_copam": "Deliberação Normativa Copam",
         "resolucao_cofen": "Resolução Cofen", "resolucao_coffito": "Resolução Coffito", "resolucao_cfmv": "Resolução CFMV", "resolucao_confea": "Resolução Confea",
         "decisao_normativa_confea": "Decisão Normativa Confea", "resolucao_cau": "Resolução CAU/BR", "resolucao_fnde": "Resolução CD/FNDE", "resolucao_cnas": "Resolução CNAS",
         "resolucao_contran": "Resolução Contran"}
_URN = {"lei": "lei", "lei_complementar": "lei.complementar", "decreto": "decreto", "decreto_lei": "decreto.lei", "constituicao": "constituicao",
        "emenda_constitucional": "emenda.constitucional"}
_PASTA_DO_TRABALHO = ("https://www.gov.br/trabalho-e-emprego/pt-br/acesso-a-informacao/participacao-social/conselhos-e-orgaos-colegiados/"
                      "comissao-tripartite-partitaria-permanente/normas-regulamentadora/normas-regulamentadoras-vigentes/")
_LIVRO_DO_TST = "https://www.tst.jus.br/web/guest/livro-de-sumulas-ojs-e-pns"


class PortalRecusou(Exception):
    """O portal respondeu 401, 403, 429, 451 ou uma verificação de robô. Sem o portal, quem fechou a página foi o robots.txt, e nada foi pedido."""

    def __init__(self, motivo: str, portal: str = "", do_robo: bool = False) -> None:
        super().__init__(motivo)
        self.portal, self.do_robo = portal, do_robo


class PortalFechado(PortalRecusou):
    """O portal já recusou outra página nesta rodada, e esta nem foi pedida."""


class SemTextoDeHoje(Exception):
    """O portal respondeu, e a página não traz o texto em vigor da norma pedida."""


@dataclass(frozen=True)
class Norma:
    tipo: str
    numero: int
    ano: int
    esfera: str = "federal"
    vale_em: str = "Brasil"
    portal: str = "normas.leg.br"
    endereco: str = ""                # só para o portal que não tem endereço pela numeração
    nome_dela: str = ""               # só quando o tipo, o número e o ano não bastam: Medida Provisória 2.200-2/2001

    @property
    def chave(self) -> str:
        onde = "" if self.esfera != "municipal" else "-" + re.sub(r"[^a-z0-9]+", "-", _sem_acento(self.vale_em)).strip("-")
        return f"{self.tipo.replace('_', '-')}{onde}-{self.numero}-{self.ano}"

    @property
    def nome(self) -> str:
        if self.nome_dela:
            return self.nome_dela
        if self.tipo == "norma_regulamentadora":
            return f"NR-{self.numero}"
        if self.tipo == "constituicao":
            return NOMES[self.tipo]
        if self.tipo in ("instrucao_tecnica", "sumula_tst"):
            return f"{NOMES[self.tipo]} {self.numero}"
        rotulo = NOMES[self.tipo] + {"municipal": " Municipal", "estadual": " Estadual"}.get(self.esfera, "")
        return f"{rotulo} {self.numero:,}/{self.ano}".replace(",", ".")


@dataclass(frozen=True)
class LeiLida:
    norma: Norma
    ementa: str
    fonte: str
    endereco: str
    em_vigor: bool
    dispositivos: list[Dispositivo]


@dataclass(frozen=True)
class Pagina:
    codigo: int
    endereco: str
    corpo: bytes

    @property
    def texto(self) -> str:
        try:
            return self.corpo.decode("utf-8")
        except UnicodeDecodeError:
            return self.corpo.decode("cp1252", "replace")


def _sem_acento(texto: str) -> str:
    return texto.lower().translate(str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçñ", "aaaaaeeeeiiiiooooouuuucn"))


# ---------- o leitor e a regra de acesso de cada portal ----------

def _casa(padrao: str, caminho: str) -> bool:
    """O caminho começa pelo padrão do robots.txt, em que * é qualquer trecho e $ é o fim. Anda por pedaços, porque a expressão regular com muitos * trava."""
    ate_o_fim = padrao.endswith("$")
    primeiro, *resto = padrao.removesuffix("$").split("*")
    if not caminho.startswith(primeiro):
        return False
    onde = len(primeiro)
    for k, pedaco in enumerate(resto):
        if ate_o_fim and k == len(resto) - 1:
            return len(caminho) - len(pedaco) >= onde and caminho.endswith(pedaco)
        achado = caminho.find(pedaco, onde)
        if achado < 0:
            return False
        onde = achado + len(pedaco)
    return not ate_o_fim or onde == len(caminho)


class RegraDoPortal:
    """O robots.txt de um portal para o nosso nome, com * e $ nos caminhos. Vale a regra mais comprida que casa, e no empate a que libera."""

    def __init__(self, texto: str, quem: str = QUEM) -> None:
        grupos: list[tuple[list[str], list[tuple[bool, str]], list[float]]] = []
        abertos = False
        for linha in texto.splitlines():
            campo, _, valor = linha.partition("#")[0].partition(":")
            campo, valor = campo.strip().lower(), valor.strip()
            if campo == "user-agent":
                if not abertos:
                    grupos.append(([], [], []))
                grupos[-1][0].append(valor.lower())
                abertos = True
            elif grupos and campo in ("allow", "disallow", "crawl-delay"):
                abertos = False
                if campo == "crawl-delay":
                    grupos[-1][2].extend([float(valor)] if re.fullmatch(r"\d+(\.\d+)?", valor) else [])
                elif valor:
                    grupos[-1][1].append((campo == "allow", valor))
        nome = quem.partition("/")[0].lower()
        meus = [g for g in grupos if any(a != "*" and a in nome for a in g[0])] or [g for g in grupos if "*" in g[0]]
        self.regras = [r for g in meus for r in g[1]]
        self.pausa = min(PAUSA_MAXIMA_S, max([PAUSA_S, *(p for g in meus for p in g[2])]))

    def deixa(self, endereco: str) -> bool:
        partes = urllib.parse.urlsplit(endereco)
        caminho = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
        casam = [(len(padrao), libera) for libera, padrao in self.regras if _casa(padrao, caminho)]
        return max(casam)[1] if casam else True


class Leitor:
    """Abre uma página por vez. `abre` recebe o endereço e devolve (código, endereço final, corpo), e o teste passa um de mentira."""

    def __init__(self, abre: Callable[[str], tuple[int, str, bytes]] | None = None, dorme=time.sleep, relogio=time.monotonic) -> None:
        self._abre = abre or self._pela_rede
        self.dorme, self.relogio = dorme, relogio
        self._regras: dict[str, RegraDoPortal] = {}
        self._ultimo: dict[str, float] = {}
        self.fechados: dict[str, str] = {}
        self._lendo_a_regra: set[str] = set()
        self.pedidos = 0

    def _pela_rede(self, endereco: str) -> tuple[int, str, bytes]:
        leitor = self

        class SoOndePode(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                leitor.pode(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)
        pedido = urllib.request.Request(endereco, headers={"User-Agent": QUEM, "Accept": "*/*"})
        try:
            with urllib.request.build_opener(SoOndePode()).open(pedido, timeout=60) as r:
                return r.status, r.geturl(), r.read()
        except urllib.error.HTTPError as erro:
            return erro.code, endereco, b""

    def _pede(self, endereco: str) -> tuple[int, str, bytes]:
        portal = urllib.parse.urlsplit(endereco).netloc
        pausa = self._regras[portal].pausa if portal in self._regras else PAUSA_S
        espera = self._ultimo.get(portal, -pausa) + pausa - self.relogio()
        if self.pedidos and espera > 0:
            self.dorme(espera)
        self.pedidos += 1
        try:
            return self._abre(endereco)
        finally:
            self._ultimo[portal] = self.relogio()

    def pode(self, endereco: str) -> None:
        """Levanta PortalRecusou quando o portal já recusou nesta rodada, quando o robots.txt fecha a página ou quando ele não pôde ser lido."""
        partes = urllib.parse.urlsplit(endereco)
        portal = partes.netloc
        if portal in self.fechados:
            raise PortalFechado(self.fechados[portal])
        if portal in self._lendo_a_regra:
            return                          # o robots.txt que redireciona chega aqui de novo, e pedir a regra outra vez não teria fim
        if portal not in self._regras:
            self._lendo_a_regra.add(portal)
            try:
                codigo, _, corpo = self._pede(f"{partes.scheme}://{portal}/robots.txt")
            finally:
                self._lendo_a_regra.discard(portal)
            if codigo not in (200, 404, 410):
                self.fechados[portal] = f"o robots.txt de {portal} respondeu {codigo}, e sem ele o portal não se abre"
                raise PortalRecusou(self.fechados[portal], portal, codigo == 429)
            texto = corpo.decode("utf-8", "replace") if codigo == 200 and b"<html" not in corpo[:600].lower() else ""
            self._regras[portal] = RegraDoPortal(texto)
        if not self._regras[portal].deixa(endereco):
            raise PortalRecusou(f"o robots.txt de {portal} fecha esta página: {endereco[:150]}")

    def le(self, endereco: str) -> Pagina:
        self.pode(endereco)
        codigo, final, corpo = self._pede(endereco)
        portal = urllib.parse.urlsplit(endereco).netloc
        inicio = corpo[:200_000].lower()
        if codigo in (401, 403, 429, 451) or b"g-recaptcha" in inicio or b"cf-challenge" in inicio or re.search(rb"hcaptcha\.com|class=[\"']h-captcha", inicio):
            self.fechados[portal] = f"{portal} respondeu {codigo}" if codigo != 200 else f"{portal} pediu a verificação de robô"
            raise PortalRecusou(self.fechados[portal], portal, codigo in (200, 429))
        return Pagina(codigo, final, corpo)

    def reabre(self, portal: str) -> None:
        """A recusa era de uma página só, que já tinha sido recusada antes: as outras do portal podem ser pedidas."""
        self.fechados.pop(portal, None)

    def le_ou_falha(self, endereco: str) -> Pagina:
        pagina = self.le(endereco)
        if pagina.codigo != 200:
            raise SemTextoDeHoje(f"{endereco[:150]} respondeu {pagina.codigo}")
        return pagina


# ---------- da página às linhas ----------

class _Linhas(HTMLParser):
    """Um parágrafo da página por linha, sem o que a página risca, que é o texto que já saiu."""
    _VAZIAS = {"br", "img", "hr", "input", "meta", "link", "col", "area", "base", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.linhas: list[str] = []
        self._atual: list[str] = []
        self._fora: list[str] = []         # as marcas abertas dentro de um trecho que não conta

    def handle_starttag(self, tag, attrs):
        if tag in normas_corte._BLOCOS or tag in ("td", "th"):
            self.fecha()
        estilo = (dict(attrs).get("style") or "").lower()
        if tag not in self._VAZIAS and (self._fora or tag in ("script", "style", "head", "strike", "s", "del", "nav", "footer") or "line-through" in estilo):
            self._fora.append(tag)

    def handle_endtag(self, tag):
        if tag in self._fora:
            while self._fora.pop() != tag:
                pass
        if tag in normas_corte._BLOCOS or tag in ("td", "th"):
            self.fecha()

    def handle_data(self, dado):
        if not self._fora:
            self._atual.append(dado)

    def fecha(self) -> None:
        texto = leis_corte.so_espacos("".join(self._atual))
        if texto:
            self.linhas.append(texto)
        self._atual = []


def linhas_do_html(pagina: str) -> list[str]:
    leitor = _Linhas()
    leitor.feed(pagina)
    leitor.close()
    leitor.fecha()
    return leitor.linhas


_COMECA = re.compile(r"^(\d{1,3}(\.\d{1,3})*\.?\s|[a-z]{1,2}(\.\d+)?\s?\)|[IVXL]+\s?[\-–]|§|Art\.|Parágrafo|ANEXO|Anexo [IVX]+\b|SUMÁRIO|Nota\b|Tabela\b|Figura\b|Quadro\b|Gloss[áa]rio\b|[A-ZÁÉÍÓÚÂÊÔÃÕÇ\s\-–,]{8,}$)")


def paginas_do_pdf(corpo: bytes) -> list[list[str]]:
    import pypdfium2  # só quem lê PDF carrega a biblioteca
    documento = pypdfium2.PdfDocument(io.BytesIO(corpo))
    try:
        return [[leis_corte.so_espacos(x) for x in p.get_textpage().get_text_range().splitlines()] for p in documento]
    finally:
        documento.close()


def linhas_do_pdf(corpo: bytes) -> list[str]:
    """As linhas do PDF com o parágrafo inteiro numa linha só, sem o número da página e sem o cabeçalho e o rodapé que se repetem."""
    paginas = paginas_do_pdf(corpo)
    vezes = Counter(x for p in paginas for x in set(p) if x)
    repetidas = {x for x, n in vezes.items() if len(paginas) > 3 and n > len(paginas) * 0.4}
    saida: list[str] = []
    for linha in (x for p in paginas for x in p):
        if not linha or linha in repetidas or re.fullmatch(r"(p[áa]gina\s*)?\d{1,3}(\s*(de|/)\s*\d{1,3})?", linha, re.IGNORECASE):
            continue
        if saida and not _COMECA.match(linha):
            saida[-1] += "" if re.search(r"\w-$", saida[-1]) and linha[:1].islower() and " - " not in saida[-1][-3:] else " "
            saida[-1] += linha
        else:
            saida.append(linha)
    return saida


# ---------- um leitor por portal ----------

def urn(norma: Norma) -> str:
    return f"urn:lex:br:federal:{_URN[norma.tipo]}:{norma.ano};{norma.numero}"


def _e_a_norma(identificador: str, norma: Norma) -> bool:
    m = re.fullmatch(r"urn:lex:br:federal:([a-z.]+):(\d{4})-\d\d-\d\d;(\d+)", identificador or "")
    return bool(m) and (m.group(1), int(m.group(2)), int(m.group(3))) == (_URN[norma.tipo], norma.ano, norma.numero)


def _letras(texto: str) -> str:
    return re.sub(r"[\W_]+", "", texto).lower()


def com_a_arvore(dispositivos: list[Dispositivo], arvore: list[Dispositivo]) -> list[Dispositivo]:
    """O texto compilado é o que vale. A árvore dá o endereço de cada dispositivo e as redações que saíram, e também a
    pontuação, quando as letras são as mesmas: a página da Câmara escreve "préqualificação" e "econômicofinanceira".
    Em 27/12/2026 a árvore da Lei 14.133 não tinha o art. 44-A e trazia o art. 193 sem a mudança de 2023. Por isso ela nunca decide o texto de hoje."""
    hoje = {(d.artigo, d.dispositivo): d for d in arvore if d.situacao != "alterado"}
    saida, letras = [], {}
    for d in dispositivos:
        letras[(d.artigo, d.dispositivo)] = _letras(d.texto)
        igual = hoje.get((d.artigo, d.dispositivo))
        mesmo = igual is not None and _letras(igual.texto) == _letras(d.texto)
        saida.append(replace(d, texto=igual.texto, endereco=igual.endereco, nota=d.nota or igual.nota) if mesmo else d)
    return saida + [d for d in arvore if d.situacao == "alterado" and letras.get((d.artigo, d.dispositivo)) != _letras(d.texto)]


def _em_portugues(enderecos: Sequence[str], leitor: Leitor) -> list[str]:
    """As linhas do texto em português com mais artigos. A ficha às vezes traz junto uma retificação, e a da Constituição traz o texto em inglês e em francês.
    O ato das disposições transitórias dela recomeça no art. 1º, e por isso fica de fora."""
    textos = [linhas_do_html(leitor.le_ou_falha(x).texto) for x in enderecos]
    artigos = [sum(1 for x in linhas if re.match(r"^Art\.?\s*\d", x)) for linhas in textos]
    if len(textos) > 1 and not max(artigos):
        raise SemTextoDeHoje("nenhum texto atual do normas.leg.br está em português")
    linhas = textos[artigos.index(max(artigos))]
    fim = next((i for i, x in enumerate(linhas) if re.match(r"^ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS", x, re.IGNORECASE) and i > len(linhas) // 3), len(linhas))
    return linhas[:fim]


def do_congresso(norma: Norma, leitor: Leitor) -> LeiLida:
    pagina = leitor.le_ou_falha(f"https://normas.leg.br/api/public/normas?urn={urn(norma)}&tipo_documento=maior-detalhe")
    try:
        dado = json.loads(pagina.corpo)
    except ValueError:
        raise SemTextoDeHoje("normas.leg.br não devolveu JSON") from None
    if not isinstance(dado, dict) or not _e_a_norma(dado.get("legislationIdentifier", ""), norma):
        raise SemTextoDeHoje(f"normas.leg.br devolveu outra norma: {str(dado)[:80]}")
    arvore = leis_corte.da_arvore(dado)
    atuais = [e["contentUrl"].replace("/api/binario/", "/api/public/binario/") for e in leis_corte.lista(dado.get("encoding")) if e.get("contentUrl") and e.get("version") == "Current"]
    fonte, endereco = "normas.leg.br", dado["@id"]
    if atuais:
        dispositivos = leis_corte.cortar_lei(_em_portugues(atuais, leitor))
    elif arvore:
        try:
            camara = da_camara(norma, leitor)
            fonte, endereco, dispositivos = camara.fonte, camara.endereco, camara.dispositivos
        except (SemTextoDeHoje, PortalRecusou, normas_da_camara.PaginaDaCamaraMudou):
            dispositivos = arvore
    else:
        raise SemTextoDeHoje("normas.leg.br só tem a publicação original")
    if dispositivos is not arvore:
        dispositivos = com_a_arvore(dispositivos, arvore)
    revogada = dado.get("legislationLegalForce") == "NotInForce" or any(x.get("legislationRepeals") for x in leis_corte.lista(dado.get("@reverse")))
    return LeiLida(norma, leis_corte.so_espacos(dado.get("abstract") or ""), fonte, endereco, not revogada, dispositivos)


def da_camara(norma: Norma, leitor: Leitor) -> LeiLida:
    """O LexML diz o endereço da norma na Câmara. Sem a página atualizada, a publicação original só vale para a norma que nunca mudou."""
    lexml = norma.endereco or leitor.le_ou_falha(f"https://www.lexml.gov.br/urn/{urn(norma)}").texto    # o LexML não conhece toda norma de 2022 em diante
    achado = re.search(r"www2\.camara\.(?:gov|leg)\.br(/legin/[^\"&%]+?)-(?:norma|publicacaooriginal-\d+)-(p[a-z])\.html", lexml)
    if not achado:
        raise SemTextoDeHoje("o LexML não dá o endereço da norma na Câmara")
    base, fim = f"https://www2.camara.leg.br{achado.group(1)}", achado.group(2)
    tipo = (norma.tipo, norma.numero, norma.ano)
    endereco = f"{base}-normaatualizada-{fim}.html"
    pagina = leitor.le(endereco)
    if pagina.codigo != 200:
        dados = leitor.le_ou_falha(f"{base}-norma-{fim}.html").texto
        situacao = " ".join(normas_da_camara.le_dados(dados, tipo))
        original = re.search(r"(/legin/[^\"&%]+?-publicacaooriginal-\d+-p[a-z]\.html)", dados + lexml)
        if re.search(r"Altera[çd]|Revoga[çd]", situacao):
            raise SemTextoDeHoje("a norma mudou, e a Câmara só tem a publicação original")
        if not original:
            raise SemTextoDeHoje("a Câmara não dá o endereço da publicação original")
        endereco = "https://www2.camara.leg.br" + original.group(1)
        pagina = leitor.le_ou_falha(endereco)
    texto = normas_da_camara.le_texto(pagina.texto, tipo)
    revogada = any(re.match(r"\(?\s*Revogad", x) for x in texto["notas"])
    return LeiLida(norma, texto["ementa"], "Câmara dos Deputados", endereco, not revogada, leis_corte.cortar_lei(texto["texto"]))


def da_anvisa(norma: Norma, leitor: Leitor) -> LeiLida:
    endereco = ("https://anvisalegis.datalegis.net/action/ActionDatalegis.php?acao=abrirTextoAto&link=S&tipo=RDC"
                f"&numeroAto={norma.numero:08d}&seqAto=000&valorAno={norma.ano}&orgao=RDC%2FDC%2FANVISA%2FMS&codTipo=&desItem=&desItemFim="
                "&cod_modulo=134&cod_menu=1696")
    linhas = linhas_do_html(leitor.le_ou_falha(endereco).texto)
    numero = f"{norma.numero:,}".replace(",", r"\.?")
    titulo = next((i for i, x in enumerate(linhas) if re.search(rf"(\bRDC\b|COLEGIADA).*\b{numero}\b", x, re.IGNORECASE) and str(norma.ano) in x), None)
    primeiro = next((i for i, x in enumerate(linhas) if re.match(r"^Art\.?\s*1\s*[ºo°]", x)), None)
    if titulo is None or primeiro is None or primeiro < titulo:
        raise SemTextoDeHoje("a página da Anvisa não traz o título e o artigo 1º da resolução pedida")
    cabeca = linhas[titulo + 1:primeiro]
    ementa = next((x for x in cabeca if re.match(r"^(Disp[õo]e|Estabelece|Aprova|Define|Altera|Regulamenta|Institui|Consolida|Disciplina)", x)), "")
    revogada = any(re.match(r"^\(?\s*Revogad[ao]\b", x, re.IGNORECASE) for x in cabeca)
    return LeiLida(norma, ementa, "Anvisa", endereco, not revogada, leis_corte.cortar_lei(linhas[primeiro:]))


def _dia(texto: str) -> dt.date | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def pdf_da_nr(pagina: str, numero: int, hoje: dt.date) -> str:
    """O endereço do PDF da norma regulamentadora que vale hoje. A página da NR-10 traz também a que só vale em 2027."""
    ancoras = list(re.finditer(r'(?is)<a\b[^>]*href="([^"]+?\.pdf)[^"]*"[^>]*>(.*?)</a>', pagina))
    for m in ancoras:
        nome = leis_corte.so_espacos(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))))
        if not re.match(rf"^NR\s?[-–]?\s?0?{numero}\b\s*[-–]", nome):
            continue
        depois = leis_corte.so_espacos(html.unescape(re.sub(r"<[^>]+>", " ", pagina[m.end():m.end() + 1500]))).partition("NR")[0][:400]
        ate = re.search(r"[Vv]igente até\s*([\d/]+)", depois)
        desde = re.search(r"[Vv]ig[êe]ncia\s*(?:em|a partir de)\s*([\d/]+)", depois)
        if (ate and (_dia(ate.group(1)) or hoje) < hoje) or (desde and (_dia(desde.group(1)) or hoje) > hoje):
            continue
        return m.group(1)
    raise SemTextoDeHoje(f"a página da NR-{numero} não traz o PDF da norma que vale hoje")


def _sem_sumario(linhas: Sequence[str], primeiro: str) -> list[str]:
    """O sumário repete o nome dos itens antes do texto. O texto começa na última vez em que o primeiro item aparece antes do primeiro anexo."""
    fim = next((i for i, x in enumerate(linhas) if re.match(r"^(ANEXO\b|Anexo [IVX]+ d?[aà] NR)", x) and i > len(linhas) // 5), len(linhas))
    onde = [i for i, x in enumerate(linhas[:fim]) if re.match(rf"^{primeiro}\.?\s+\S", x)]
    return list(linhas[onde[-1]:]) if onde else list(linhas)


def do_trabalho(norma: Norma, leitor: Leitor, hoje: dt.date | None = None) -> LeiLida:
    pagina = leitor.le(f"{_PASTA_DO_TRABALHO}norma-regulamentadora-no-{norma.numero}-nr-{norma.numero}")
    if pagina.codigo != 200:                # a página da NR-1 se chama só nr-1
        pagina = leitor.le_ou_falha(f"{_PASTA_DO_TRABALHO}nr-{norma.numero}")
    endereco = pdf_da_nr(pagina.texto, norma.numero, hoje or dt.date.today())
    linhas = linhas_do_pdf(leitor.le_ou_falha(endereco).corpo)
    titulo = next((x for x in linhas[:12] if re.match(rf"^NR\s?[-–]?\s?0?{norma.numero}\b", x)), norma.nome)
    dispositivos = leis_corte.cortar_itens(_sem_sumario(linhas, rf"{norma.numero}\.1"))
    return LeiLida(norma, titulo[:300], "Ministério do Trabalho", endereco, True, dispositivos)


def da_assembleia(norma: Norma, leitor: Leitor) -> LeiLida:
    tipo = {"lei": "LEI", "decreto": "DEC", "lei_complementar": "LCP"}[norma.tipo]
    endereco = f"https://www.almg.gov.br/legislacao-mineira/texto/{tipo}/{norma.numero}/{norma.ano}/?cons=1"
    linhas = linhas_do_html(leitor.le_ou_falha(endereco).texto)
    primeiro = next((i for i, x in enumerate(linhas) if re.match(r"^Art\.?\s*1\s*[ºo°]", x)), None)
    if primeiro is None or not any(f"{norma.numero:,}".replace(",", ".") in x for x in linhas):
        raise SemTextoDeHoje("a página da Assembleia não traz o artigo 1º da norma pedida")
    cabeca = linhas[max(0, primeiro - 25):primeiro]
    antes = next((i for i, x in enumerate(cabeca) if re.match(r"^(O Povo|O GOVERNADOR|O Governador)", x)), len(cabeca))
    ementa = next((x for x in reversed(cabeca[:antes]) if len(x) > 25 and not re.match(r"^Texto|^\(", x)), "")
    revogada = any(re.match(r"^\(?\s*(A |O )?\S+ .*foi revogad|^\(?Revogad", x) for x in cabeca)
    # A Assembleia escreve "Art. 1º - A prevenção". O corte leria um art. 1º-A, e por isso o traço do rótulo vira meia-risca no corte e volta depois.
    corpo = [re.sub(r"^(Art\.\s*\d+[ºo°]?(?:-[A-Z])?)\s+-\s+", "\\1 – ", x) for x in linhas[primeiro:]]
    dispositivos = [replace(d, rotulo=re.sub(r"–$", "-", d.rotulo)) for d in leis_corte.cortar_lei(corpo)]
    return LeiLida(norma, ementa, "Assembleia Legislativa de Minas Gerais", endereco, not revogada, dispositivos)


def dos_bombeiros(norma: Norma, leitor: Leitor) -> LeiLida:
    linhas = linhas_do_pdf(leitor.le_ou_falha(norma.endereco).corpo)
    if not any(re.search(rf"(IT|INSTRU[ÇC][ÃA]O T[ÉE]CNICA)\D{{0,20}}0?{norma.numero}\b", x) for x in linhas[:40]):
        raise SemTextoDeHoje(f"o PDF não é o da instrução técnica {norma.numero}")
    titulo = next((x for x in linhas[:40] if "INSTRUÇÃO TÉCNICA" in x), norma.nome)
    return LeiLida(norma, titulo[:300], "Corpo de Bombeiros Militar de Minas Gerais", norma.endereco, True, leis_corte.cortar_itens(_sem_sumario(linhas, "1")))


def do_tst(norma: Norma, leitor: Leitor) -> LeiLida:
    pagina = leitor.le_ou_falha(_LIVRO_DO_TST).texto
    achado = re.search(r'href="([^"]*livrointernet[^"]*-pdf[^"]*)"', pagina, re.IGNORECASE)
    if not achado:
        raise SemTextoDeHoje("a página do TST não traz o livro de súmulas em PDF")
    linhas = [x for p in paginas_do_pdf(leitor.le_ou_falha(urllib.parse.urljoin(_LIVRO_DO_TST, achado.group(1))).corpo) for x in p if x]
    vezes = Counter(linhas)
    linhas = [x for x in linhas if vezes[x] < 40 and not re.fullmatch(r"[A-Z]-\d+", x)]     # sem o cabeçalho e o número da página
    # O índice do livro repete a súmula com o nome em minúsculas. O texto dela vem com o nome em maiúsculas.
    comeco = [i for i, x in enumerate(linhas) if re.match(rf"^SUM-{norma.numero}\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{{4,}}", x)]
    if not comeco:
        raise SemTextoDeHoje(f"o livro do TST não traz a Súmula {norma.numero}")
    i = comeco[0]
    fim = next((k for k in range(i + 1, len(linhas)) if re.match(r"^(Hist[óo]rico|Reda[çc][ãa]o original|SUM-\d+\b)", linhas[k])), len(linhas))
    texto = " ".join(linhas[i:fim])
    return LeiLida(norma, "", "Tribunal Superior do Trabalho", _LIVRO_DO_TST, "(cancelada)" not in texto.lower(), _da_sumula(norma, texto))


def _da_sumula(norma: Norma, texto: str) -> list[Dispositivo]:
    """O título, com a resolução, e depois cada item em romano. Súmula de um item só fica inteira no caput."""
    partes = re.split(r"\s(?=(?:I|II|III|IV|V|VI|VII|VIII)\s?[\-–]\s)", texto)
    saida = [Dispositivo(str(norma.numero), "caput", f"SUM-{norma.numero}", re.sub(r"^SUM-\d+\s*", "", partes[0]))]
    for parte in partes[1:]:
        m = re.match(r"^([IVX]+)\s?([\-–])\s(.*)$", parte, re.DOTALL)
        if any(d.dispositivo == m.group(1) for d in saida):
            break                           # o item repetido já é a redação antiga, que o livro traz logo depois da de hoje
        saida.append(Dispositivo(str(norma.numero), m.group(1), f"{m.group(1)} {m.group(2)}", m.group(3)))
    return saida


PORTAIS: dict[str, tuple[Callable[[Norma, Leitor], LeiLida], ...]] = {
    "normas.leg.br": (do_congresso, da_camara), "anvisa": (da_anvisa,), "trabalho": (do_trabalho,), "assembleia": (da_assembleia,),
    "bombeiros": (dos_bombeiros,), "tst": (do_tst,)}


def ler(norma: Norma, leitor: Leitor) -> LeiLida:
    """A norma no primeiro portal que tem o texto de hoje. Quando nenhum tem, SemTextoDeHoje diz o que cada um respondeu."""
    motivos: list[str] = []
    recusas: list[PortalRecusou] = []
    for portal in PORTAIS[norma.portal]:
        try:
            lida = portal(norma, leitor)
        except (SemTextoDeHoje, PortalRecusou, normas_da_camara.PaginaDaCamaraMudou) as erro:
            motivos.append(str(erro))
            recusas += [erro] if isinstance(erro, PortalRecusou) else []
            continue
        if any(d.em_vigor for d in lida.dispositivos) or not lida.em_vigor:
            if not lida.em_vigor:
                return replace(lida, dispositivos=[replace(d, situacao="revogado") if d.em_vigor else d for d in lida.dispositivos])
            return lida
        motivos.append(f"{lida.fonte} não trouxe nenhum artigo")
    pedida = next((x for x in recusas if not isinstance(x, PortalFechado)), None)
    if pedida:
        raise PortalRecusou(". ".join(motivos), pedida.portal, pedida.do_robo)
    raise PortalFechado(". ".join(motivos)) if recusas else SemTextoDeHoje(". ".join(motivos))
