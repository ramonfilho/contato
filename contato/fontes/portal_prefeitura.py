"""O portal da prefeitura: quem chefia cada secretaria, e o telefone, o e-mail, o WhatsApp e o formulário que o site publica.

Entrada: as prefeituras do banco da instância (orgao.tipo = 'prefeitura', da carga da Receita e do Siconfi) e o site
de cada uma. O banco não guarda o endereço do site, então o leitor descobre qual dos sete padrões abre.
Processamento:
1- os sete padrões de endereço, na ordem (o nome da cidade sem acento e sem espaço é "s"):
   1 https://www.s.mg.gov.br, 2 https://s.mg.gov.br, 3 o mesmo de 1 sem "de, da, do, das, dos, e" no nome,
   4 o mesmo de 1 com hífen entre as palavras, 5 https://www.prefeituras.mg.gov.br, 6 https://www.pms.mg.gov.br e
   7 https://www.s.com.br. O primeiro que abre uma página que fala da cidade e da prefeitura vale. Em 29/10/2026, numa
   amostra de 40 cidades de MG, o padrão 1 abriu 34 (alguns redirecionam para o endereço sem www, ou para www1 e
   novo), 3 responderam 403 e 3 só abriram em outro padrão.
2- cada pedido leva o User-Agent da fase 0 (comum.USER_AGENT), espera pelo menos 1 s do pedido anterior ao mesmo site,
   tem tempo limite e tenta de novo só em queda de conexão ou erro 5xx. HTTP 401, 403, 429 e 451, ou uma página de
   desafio (Cloudflare, captcha), registram o site como bloqueado com o código e o leitor passa ao próximo, sem nova
   tentativa e sem disfarce.
3- da página inicial o leitor acha o link da página de secretarias (secretarias, estrutura organizacional,
   organograma) e o da página de contato (contato, fale conosco, ouvidoria, e não a de telefones úteis, que lista Polícia e Correios). Quando o índice de
   secretarias não traz o titular, ele abre até 8 subpáginas de secretaria, as de compras, administração e fazenda
   primeiro.
4- a regra lê o titular em seis desenhos: "Secretário: Nome", "Responsável pela unidade:" com o nome na linha de
   baixo, "SECRETÁRIO MUNICIPAL DE X" com o nome na linha de baixo, "Nome / Secretário", o título da secretaria com o
   nome solto na linha de baixo (só quando a linha seguinte é horário, telefone, e-mail ou endereço) e a linha de
   tabela. Lista de vários nomes sob um rótulo de responsável não vira ninguém, porque a regra não sabe quem chefia.
5- o telefone fixo publicado vira porta. O celular fica fora, e o e-mail de domínio gratuito (gmail, hotmail) só entra
   com forma de caixa de setor. Os dois descartes entram na contagem da saída. O link do WhatsApp sai do href, ou do
   cabeçalho Location do redirecionamento (lido sem seguir). O formulário é a página de contato que tem textarea.
6- a página que lista secretarias mas não deu nenhum nome pela regra (e que não é montada por JavaScript) é "fora do
   padrão". Um trecho de até 2 KB dela, com telefone e CPF mascarados, vai ao Haiku 5.5. Sem chave, sem o SDK ou com o
   gestor de limite fechado, a página só é contada em modelo_puladas. A página que exige JavaScript (rótulos vazios,
   casca de aplicação) é contada em precisaria_navegador e não vai ao modelo, porque o texto não está nela.
Saída: uma pessoa por titular (fonte portal, com cnpj_orgao e sem ibge, sem uf), as portas (origem site_prefeitura,
setor atendimento, ouvidoria, licitacao, gabinete ou institucional, dona a pessoa quando o contato é da secretaria
dela e o órgão quando é do site todo), orgao.site e orgao.horario_atendimento. Rodar de novo atualiza as linhas sem
duplicar, e a porta que o órgão já tinha por outra origem (a Receita) fica como estava.
A fila: a prefeitura em que nenhum dos sete endereços abriu fica sem site e sem pessoa, com o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte
(portal_prefeitura.tentativa.<cnpj>), e vai para o fim da fila da rodada seguinte, atrás das que nunca foram tentadas
(comum.fila). O site que bloqueia continua com a marca dele (portal_prefeitura.bloqueado.<cnpj>) e fora da fila.
"""
from __future__ import annotations

import binascii
import gzip
import http.client
import json
import logging
import random
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from contato import db, limite, segredos
from contato.fontes import comum
from contato.fontes.receita import email_da_porta
from contato.fontes.tse import BASE_LEGAL_VENDA

LOG = logging.getLogger("contato.fontes.portal_prefeitura")

FONTE = "portal"  # pessoa.fonte
ORIGEM = "site_prefeitura"  # forma_de_contato.origem

# A rede: 3 tentativas com espera de 2 e 4 s (teto de 20 s), mais até 25% de sorteio. O portal pequeno cai com
# facilidade, mas insistir nele é pior do que seguir para o próximo, e por isso são 3 e não 6.
TENTATIVAS = 3
ESPERA_BASE_S = 2.0
ESPERA_TETO_S = 20.0
TEMPO_LIMITE_S = 20.0
PAUSA_S = 1.0  # o mínimo entre dois pedidos ao mesmo site
MAXIMO_PAGINA_BYTES = 2 * 1024 * 1024
HTTP_DE_NOVO = {408, 425, 500, 502, 503, 504}
HTTP_BLOQUEIO = {401, 403, 429, 451}
ERROS_DE_REDE = (ConnectionError, TimeoutError, socket.timeout, urllib.error.URLError, http.client.HTTPException,
                 ssl.SSLError, UnicodeError)
MAXIMO_TITULARES = 40  # por prefeitura: 30 secretarias e controladorias já é uma prefeitura grande
PAGINAS_POR_SITE = 16  # teto de pedidos de página por prefeitura (a inicial, 2 de secretarias, 2 de contato, 8 de subpágina...)
SUBPAGINAS = 8
NUMERO_DE_PADROES = 7

# O desafio que uma página de 200 pode trazer no lugar do conteúdo.
MARCAS_DE_DESAFIO = (
    "just a moment", "cf-chl", "attention required", "checking your browser", "verify you are human",
    "_incapsula_resource", "ddos-guard", "g-recaptcha", "h-captcha", "hcaptcha", "px-captcha", "access denied",
    "request unsuccessful", "you have been blocked",
)

# O modelo: Haiku 5.5, a US$ 0,10 por milhão de tokens de entrada e US$ 0,50 por milhão de saída.
MODELO = "claude-haiku-5-5"
PRECO_ENTRADA_USD_MTOK = 0.10
PRECO_SAIDA_USD_MTOK = 0.50
JANELA_BYTES = 2048
SEGREDO = "anthropic"
CHAVE_META = "portal_prefeitura"  # o prefixo das chaves deste leitor em identidade_do_banco_e_ponto_de_parada_de_cada_fonte
INSTRUCAO_MODELO = (
    "Você lê um trecho da página de secretarias de uma prefeitura de Minas Gerais. Devolva o titular de cada "
    "secretaria ou setor: o nome da pessoa exatamente como está escrito no trecho, o cargo escrito junto do nome e o "
    "nome da secretaria. Ignore prefeito, vice-prefeito, vereador, telefone, e-mail, endereço e menu do site. Quando o "
    "trecho não traz o nome de quem chefia, devolva a lista vazia. Nunca devolva nome que não esteja escrito no trecho."
)
ESQUEMA_MODELO = {
    "type": "object",
    "properties": {
        "pessoas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"nome": {"type": "string"}, "cargo": {"type": "string"}, "pasta": {"type": "string"}},
                "required": ["nome", "cargo", "pasta"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["pessoas"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------------------------------------------------
# 1. Rede: pedido com pausa por site, nova tentativa e bloqueio sem retorno
# ---------------------------------------------------------------------------------------------------------------------


class FalhaDeRede(RuntimeError):
    """O pedido caiu em todas as tentativas. `tipo` é o nome do erro (URLError, TimeoutError, SSLError...)."""

    def __init__(self, url: str, tentativas: int, ultimo: BaseException | None):
        self.url, self.tentativas, self.ultimo = url, tentativas, ultimo
        self.tipo = _tipo_do_erro(ultimo)
        super().__init__(f"{url}: {tentativas} tentativas, a ultima com {type(ultimo).__name__}: {ultimo}")


class Bloqueado(RuntimeError):
    """O site recusou o pedido (HTTP 401, 403, 429, 451) ou devolveu uma página de desafio. Não há nova tentativa."""

    def __init__(self, url: str, codigo: str):
        self.url, self.codigo = url, codigo
        super().__init__(f"{url}: bloqueado ({codigo})")


@dataclass
class Resposta:
    status: int
    corpo: bytes
    url: str  # o endereço final, depois dos redirecionamentos
    cabecalhos: dict[str, str] = field(default_factory=dict)
    tentativas: int = 1


def _tipo_do_erro(erro: BaseException | None) -> str:
    """O nome curto do motivo da falha, para a contagem de quantos sites não abriram e por quê."""
    if isinstance(erro, urllib.error.URLError) and not isinstance(erro, urllib.error.HTTPError):
        razao = erro.reason
        if isinstance(razao, socket.gaierror):
            return "dns"
        if isinstance(razao, ssl.SSLError):
            return "tls"
        if isinstance(razao, (socket.timeout, TimeoutError)):
            return "tempo"
        if isinstance(razao, ConnectionRefusedError):
            return "recusou"
        if isinstance(razao, ConnectionResetError):
            return "reset"
        return "rede"
    if isinstance(erro, ssl.SSLError):
        return "tls"
    if isinstance(erro, (socket.timeout, TimeoutError)):
        return "tempo"
    if isinstance(erro, urllib.error.HTTPError):
        return f"http_{erro.code}"
    return "rede" if erro is not None else "desconhecido"


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def endereco_ascii(url: str) -> str:
    """O endereço com o caminho e a consulta em %XX e o domínio em punycode: o link "/secretaria-de-educação" que o site
    escreve com acento não vai ao soquete como está (o http.client só envia ASCII)."""
    p = urllib.parse.urlsplit(url)
    try:
        host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode("ascii")
    except UnicodeError:
        host = p.netloc
    caminho = urllib.parse.quote(p.path, safe="/%:@!$&'()*+,;=~-._")
    consulta = urllib.parse.quote(p.query, safe="=&%:@!$'()*+,;/?~-._")
    return urllib.parse.urlunsplit((p.scheme, host, caminho, consulta, ""))


def _abrir(url: str, limite_s: float, maximo_bytes: int) -> Resposta:
    pedido = urllib.request.Request(endereco_ascii(url), headers={
        "User-Agent": comum.USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.5",
        "Accept-Language": "pt-BR,pt;q=0.9", "Accept-Encoding": "gzip, identity",
    })
    try:
        with urllib.request.urlopen(pedido, timeout=limite_s) as resposta:
            corpo = resposta.read(maximo_bytes + 1)[:maximo_bytes]
            cab = {k.lower(): v for k, v in resposta.headers.items()}
            if cab.get("content-encoding", "").lower() == "gzip":
                try:
                    corpo = gzip.decompress(corpo)
                except (OSError, EOFError):
                    pass  # o corpo cortado no teto: o que veio é lido como está
            return Resposta(resposta.status, corpo, resposta.geturl(), cab)
    except urllib.error.HTTPError as erro:
        if erro.code in HTTP_DE_NOVO:
            raise
        return Resposta(erro.code, b"", url, {k.lower(): v for k, v in erro.headers.items()})


def _abrir_sem_seguir(url: str, limite_s: float) -> Resposta:
    """O pedido que não segue o redirecionamento: devolve o status e o cabeçalho Location como estão."""
    abridor = urllib.request.build_opener(_SemRedirecionar())
    pedido = urllib.request.Request(endereco_ascii(url), headers={"User-Agent": comum.USER_AGENT, "Accept": "text/html,*/*;q=0.5"})
    try:
        with abridor.open(pedido, timeout=limite_s) as resposta:
            return Resposta(resposta.status, b"", url, {k.lower(): v for k, v in resposta.headers.items()})
    except urllib.error.HTTPError as erro:
        return Resposta(erro.code, b"", url, {k.lower(): v for k, v in erro.headers.items()})


def espera(tentativa: int, base_s: float = ESPERA_BASE_S, teto_s: float = ESPERA_TETO_S,
           sorteio: Callable[[], float] = random.random) -> float:
    """A espera depois da tentativa n (1, 2, 3...): base vezes 2 elevado a n-1, mais até 25% de sorteio, com teto."""
    return min(teto_s, base_s * 2 ** (tentativa - 1) * (1 + 0.25 * sorteio()))


def chave_do_site(url: str) -> str:
    """O site de um endereço: o host sem "www", "www1" ou "novo" na frente, para a pausa valer entre eles."""
    host = urllib.parse.urlsplit(url).netloc.lower().split("@")[-1].split(":")[0]
    return re.sub(r"^(?:www\d*|novo|portal)\.", "", host)


@dataclass
class Rede:
    """O cliente HTTP do leitor. Nos testes, `abrir`, `abrir_sem_seguir`, `dormir` e `relogio` são trocados por
    funções falsas e nada vai à rede. Serve a várias threads: a pausa e os contadores ficam atrás de uma trava."""

    abrir: Callable[[str, float, int], Resposta] = _abrir
    abrir_sem_seguir: Callable[[str, float], Resposta] = _abrir_sem_seguir
    dormir: Callable[[float], None] = time.sleep
    relogio: Callable[[], float] = time.monotonic
    tentativas: int = TENTATIVAS
    espera_base_s: float = ESPERA_BASE_S
    espera_teto_s: float = ESPERA_TETO_S
    limite_s: float = TEMPO_LIMITE_S
    pausa_s: float = PAUSA_S
    maximo_bytes: int = MAXIMO_PAGINA_BYTES
    sorteio: Callable[[], float] = random.random
    pedidos: int = 0
    tentativas_extra: int = 0
    falhas: int = 0
    erros: dict[str, int] = field(default_factory=dict)
    bloqueios: dict[str, int] = field(default_factory=dict)
    _ultimo: dict[str, float] = field(default_factory=dict, repr=False)
    _trava: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _vez(self, url: str) -> None:
        """Espera até passar `pausa_s` desde o último pedido ao mesmo site, e reserva a vez antes de dormir."""
        chave = chave_do_site(url)
        with self._trava:
            agora = self.relogio()
            livre = max(agora, self._ultimo.get(chave, -1e9) + self.pausa_s)
            self._ultimo[chave] = livre
            falta = livre - agora
        if falta > 0:
            self.dormir(falta)

    def _contar(self, nome: str, quantos: int = 1, onde: str = "erros") -> None:
        with self._trava:
            tabela = getattr(self, onde)
            tabela[nome] = tabela.get(nome, 0) + quantos

    def pedir(self, url: str) -> Resposta:
        """Devolve a resposta (status 404 e parecidos voltam como resposta). Levanta Bloqueado em 401, 403, 429, 451 e
        em página de desafio, e FalhaDeRede quando todas as tentativas caem. O certificado recusado não ganha nova
        tentativa, porque não melhora com o tempo."""
        with self._trava:
            self.pedidos += 1
        ultimo: BaseException | None = None
        for n in range(1, self.tentativas + 1):
            self._vez(url)
            try:
                resposta = self.abrir(url, self.limite_s, self.maximo_bytes)
            except urllib.error.HTTPError as erro:  # 5xx e 408 chegam aqui
                ultimo = erro
            except ssl.SSLCertVerificationError as erro:
                self._contar("tls")
                raise FalhaDeRede(url, n, erro) from erro
            except ERROS_DE_REDE as erro:
                ultimo = erro
            else:
                if resposta.status in HTTP_BLOQUEIO:
                    self._contar(str(resposta.status), onde="bloqueios")
                    raise Bloqueado(url, str(resposta.status))
                if resposta.status == 200 and desafio(resposta.corpo):
                    self._contar("desafio", onde="bloqueios")
                    raise Bloqueado(url, "desafio")
                with self._trava:
                    self.tentativas_extra += n - 1
                resposta.tentativas = n
                return resposta
            self._contar(_tipo_do_erro(ultimo))
            if isinstance(ultimo, (socket.gaierror,)) or _tipo_do_erro(ultimo) == "dns":
                break  # o nome não existe: tentar de novo só gasta 12 s a cada vez
            if n < self.tentativas:
                self.dormir(espera(n, self.espera_base_s, self.espera_teto_s, self.sorteio))
        with self._trava:
            self.tentativas_extra += max(0, n - 1)
            self.falhas += 1
        raise FalhaDeRede(url, n, ultimo)

    def location(self, url: str) -> str | None:
        """O destino do redirecionamento de `url`, lido sem seguir. None quando a resposta não redireciona."""
        self._vez(url)
        with self._trava:
            self.pedidos += 1
        try:
            resposta = self.abrir_sem_seguir(url, self.limite_s)
        except ERROS_DE_REDE:
            return None
        if resposta.status in HTTP_BLOQUEIO:
            self._contar(str(resposta.status), onde="bloqueios")
            return None
        if 300 <= resposta.status < 400:
            return resposta.cabecalhos.get("location")
        return None


def desafio(corpo: bytes) -> bool:
    """A página curta de 200 que é o desafio de um firewall e não o site (a página inteira passa de 8 KB)."""
    if len(corpo) > 12000:
        return False
    texto = corpo.decode("utf-8", errors="ignore").lower()
    return any(m in texto for m in MARCAS_DE_DESAFIO)


def decodificar(corpo: bytes, cabecalhos: dict[str, str] | None = None) -> str:
    """O texto da página: o charset do cabeçalho, depois o da meta, depois UTF-8 e por fim Windows-1252 (a página de
    Ponto dos Volantes é Latin-1 sem declarar)."""
    candidatos: list[str] = []
    tipo = (cabecalhos or {}).get("content-type", "")
    m = re.search(r"charset=([\w\-]+)", tipo, re.IGNORECASE)
    if m:
        candidatos.append(m.group(1))
    m = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", corpo[:4096], re.IGNORECASE)
    if m:
        candidatos.append(m.group(1).decode("ascii", errors="ignore"))
    candidatos += ["utf-8", "cp1252"]
    for nome in candidatos:
        try:
            return corpo.decode(nome)
        except (LookupError, UnicodeDecodeError):
            continue
    return corpo.decode("latin-1", errors="replace")


# ---------------------------------------------------------------------------------------------------------------------
# 2. Os sete padrões de endereço
# ---------------------------------------------------------------------------------------------------------------------

CONECTIVOS = frozenset({"de", "da", "do", "das", "dos", "e"})


def _minusculo(texto: str) -> str:
    return comum.sem_acento(texto).lower()


def padroes(cidade: str) -> list[tuple[int, str]]:
    """Os endereços a tentar, em ordem, como (número do padrão, URL). O padrão que repete um anterior (nome de uma
    palavra só, ou sem conectivo) sai da lista, e quem repete mantém o número do primeiro."""
    palavras = re.sub(r"[^a-z0-9 ]", " ", _minusculo(cidade)).split()
    s = "".join(palavras)
    sem_conectivo = "".join(p for p in palavras if p not in CONECTIVOS)
    hifen = "-".join(palavras)
    todos = [
        (1, f"https://www.{s}.mg.gov.br/"),
        (2, f"https://{s}.mg.gov.br/"),
        (3, f"https://www.{sem_conectivo}.mg.gov.br/"),
        (4, f"https://www.{hifen}.mg.gov.br/"),
        (5, f"https://www.prefeitura{s}.mg.gov.br/"),
        (6, f"https://www.pm{s}.mg.gov.br/"),
        (7, f"https://www.{s}.com.br/"),
    ]
    repetidos, saida = set(), []
    for numero, url in todos:
        if url not in repetidos:
            repetidos.add(url)
            saida.append((numero, url))
    return saida


# ---------------------------------------------------------------------------------------------------------------------
# 3. A página: o HTML vira linhas de texto, links e formulários
# ---------------------------------------------------------------------------------------------------------------------

LINHA_DE_BLOCO = frozenset({
    "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "ul", "ol", "table",
    "header", "footer", "nav", "dt", "dd", "dl", "address", "form", "label", "aside", "main", "hr", "blockquote",
    "caption", "figure", "figcaption", "option", "select", "button", "legend", "fieldset", "details", "summary",
})
IGNORADOS = frozenset({"script", "style", "noscript", "svg", "template", "iframe", "canvas", "object"})
PADRAO_WHATSAPP = re.compile(
    r"^(?:https?://)?(?:wa\.me/|api\.whatsapp\.com/send|web\.whatsapp\.com/send|wa\.link/|whatsapp://send)", re.IGNORECASE)
CASCAS = {"root", "app", "__next", "__nuxt"}


def decodificar_cfemail(codigo: str) -> str | None:
    """O e-mail que o Cloudflare esconde em data-cfemail: o primeiro byte é a chave e cada byte seguinte vem em XOR."""
    try:
        cru = binascii.unhexlify(codigo.strip())
    except (binascii.Error, ValueError):
        return None
    if len(cru) < 3:
        return None
    chave = cru[0]
    try:
        return bytes(b ^ chave for b in cru[1:]).decode("utf-8")
    except UnicodeDecodeError:
        return None


@dataclass
class Formulario:
    acao: str
    textareas: int = 0
    campos: int = 0
    senha: bool = False


@dataclass
class Pagina:
    url: str
    titulo: str = ""
    linhas: list[str] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)  # (href absoluto, texto visível)
    formularios: list[Formulario] = field(default_factory=list)
    texto_visivel: int = 0
    casca_de_aplicacao: bool = False
    aviso_de_javascript: bool = False
    emails_cf: list[str] = field(default_factory=list)


class _Leitor(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.linhas: list[str] = []
        self.atual: list[str] = []
        self.ignorando: list[str] = []
        self.titulo, self.no_titulo = "", False
        self.links: list[tuple[str, str]] = []
        self.ancoras: list[list[Any]] = []  # [href ou None, partes do texto] de cada <a> aberto
        self.formularios: list[Formulario] = []
        self.form_aberto: Formulario | None = None
        self.cf: list[str] = []
        self.cf_usados = 0
        self.casca = False
        self.noscript_texto: list[str] = []

    def quebrar(self) -> None:
        texto = re.sub(r"[ \t\r\n\xa0​]+", " ", "".join(self.atual)).strip()
        if texto:
            self.linhas.append(texto)
        self.atual = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if self.ignorando:
            if tag in IGNORADOS:
                self.ignorando.append(tag)
            return
        if tag in IGNORADOS:
            self.ignorando.append(tag)
            return
        if tag == "title":
            self.no_titulo = True
        if a.get("id") in CASCAS or "ng-version" in a or tag == "app-root":
            self.casca = True
        if "data-cfemail" in a:
            email = decodificar_cfemail(a["data-cfemail"])
            if email:
                self.cf.append(email)
        if tag in LINHA_DE_BLOCO:
            self.quebrar()
        if tag in {"td", "th"}:
            self.atual.append(" | ")
        if tag == "form":
            self.form_aberto = Formulario(urllib.parse.urljoin(self.base, a.get("action", "")))
            self.formularios.append(self.form_aberto)
        elif self.form_aberto is not None:
            if tag == "textarea":
                self.form_aberto.textareas += 1
            elif tag == "input":
                tipo = a.get("type", "text").lower()
                if tipo == "password":
                    self.form_aberto.senha = True
                if tipo not in {"hidden", "submit", "button", "image", "reset", "checkbox", "radio"}:
                    self.form_aberto.campos += 1
        if tag == "a":
            href = a.get("href", "").strip()
            baixo = href.lower()
            alvo = None
            if baixo.startswith("mailto:"):
                endereco = urllib.parse.unquote(href[7:]).split("?")[0].strip()
                self.atual.append(f" [[mailto:{endereco}]] ")
            elif baixo.startswith("tel:"):
                self.atual.append(f" [[tel:{re.sub(r'[^0-9+]', '', urllib.parse.unquote(href[4:]))}]] ")
            elif PADRAO_WHATSAPP.match(href):
                self.atual.append(f" [[wa:{href}]] ")
            elif href and not baixo.startswith(("javascript:", "#", "data:")):
                alvo = urllib.parse.urljoin(self.base, href)
            self.ancoras.append([alvo, []])
        if tag == "img" and a.get("alt") and self.ancoras:
            self.ancoras[-1][1].append(a["alt"])

    def handle_endtag(self, tag: str) -> None:
        if self.ignorando:
            if self.ignorando[-1] == tag:
                self.ignorando.pop()
            return
        if tag == "title":
            self.no_titulo = False
        if tag in LINHA_DE_BLOCO:
            self.quebrar()
        if tag == "form":
            self.form_aberto = None
        if tag == "a" and self.ancoras:
            alvo, partes = self.ancoras.pop()
            if alvo:
                self.links.append((alvo, re.sub(r"\s+", " ", " ".join(partes)).strip()))

    def handle_data(self, dado: str) -> None:
        if self.ignorando:
            if self.ignorando[-1] == "noscript":
                self.noscript_texto.append(dado)
            return
        if self.no_titulo:
            self.titulo += dado
            return
        if "protected]" in dado and self.cf_usados < len(self.cf):
            dado = re.sub(r"\[\s*email\W{0,6}protected\s*\]", self._proximo_cf, dado)
        self.atual.append(dado)
        if self.ancoras:
            self.ancoras[-1][1].append(dado)

    def _proximo_cf(self, _achado: re.Match) -> str:
        email = self.cf[self.cf_usados] if self.cf_usados < len(self.cf) else ""
        self.cf_usados += 1
        return email


OFUSCADO = re.compile(r"\s*[\[(]\s*(?:at|arroba)\s*[\])]\s*", re.IGNORECASE)


def ler_pagina(url: str, texto_html: str) -> Pagina:
    """O HTML visível como linhas. O link mailto:, tel: ou de WhatsApp aparece na linha como [[mailto:x]], [[tel:x]] ou
    [[wa:x]], e o e-mail que o Cloudflare esconde volta ao texto."""
    leitor = _Leitor(url)
    try:
        leitor.feed(texto_html)
        leitor.close()
    except Exception as erro:  # noqa: BLE001  (HTML quebrado: o que já foi lido é o que vale)
        LOG.debug("html quebrado em %s: %s", url, erro)
    leitor.quebrar()
    linhas = [OFUSCADO.sub("@", linha) if "." in linha else linha for linha in leitor.linhas]
    pagina = Pagina(url=url, titulo=re.sub(r"\s+", " ", leitor.titulo).strip(), linhas=linhas, links=leitor.links,
                    formularios=leitor.formularios, emails_cf=leitor.cf)
    pagina.texto_visivel = sum(len(linha) for linha in linhas)
    pagina.casca_de_aplicacao = leitor.casca
    noscript = " ".join(leitor.noscript_texto).lower()
    pagina.aviso_de_javascript = "javascript" in noscript and any(p in noscript for p in ("enable", "habilit", "ativ"))
    return pagina


# ---------------------------------------------------------------------------------------------------------------------
# 4. Texto sem marca, nome de pessoa e título de secretaria
# ---------------------------------------------------------------------------------------------------------------------

MARCA_DE_LINK = re.compile(r"\[\[(?:mailto|tel|wa):[^\]]*\]\]")
CONECTORES = frozenset({"de", "da", "do", "das", "dos", "e", "di", "del", "du", "van", "von", "der", "la", "le"})


def _base(texto: str) -> str:
    """Minúscula e sem acento, com o mesmo comprimento do original quando ele vem em caracteres compostos."""
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def limpa(linha: str) -> str:
    """A linha sem as marcas [[mailto:...]], [[tel:...]] e [[wa:...]] e sem o separador de célula de tabela nas pontas.
    Duas palavras coladas pelo HTML ("Municipal" + "CHEFE") voltam a ter espaço quando a segunda é toda em maiúscula."""
    texto = re.sub(r"\s+", " ", MARCA_DE_LINK.sub(" ", linha)).strip(" |")
    texto = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý]{3,}\b)", " ", texto)
    # "ResponsávelMarcos Aurélio", "EndereçoRua João Pinheiro": o rótulo colado no valor pelo HTML sem espaço
    return re.sub(r"\b(Respons[aá]vel|Endere[cç]o|Telefones?|E-?mail|Hor[aá]rio|Secret[aá]ri[oa]|Diretor[a]?|Coordenador[a]?|"
                  r"Chefe|Cargo|Nome|Contato|Fone|Whats[aA]pp)(?=[A-ZÀ-Ý][a-zà-ÿ])", r"\1 ", texto)


# Palavra que nunca faz parte do nome de uma pessoa: o vocabulário da prefeitura, do endereço, do menu do site e da
# interface (cookies, login), em minúscula e sem acento. Uma linha com uma delas não é nome.
PALAVRAS_QUE_NAO_SAO_NOME = frozenset(["secretaria", "secretarias", "secretario", "secretaria", "municipal", "municipais", "prefeitura", "prefeito", "prefeita", "vice", "departamento", "departamentos", "setor", "setores", "gabinete", "coordenadoria", "coordenacao", "diretoria", "divisao", "assessoria", "ouvidoria", "controladoria", "procuradoria", "juridico", "juridica", "administracao", "administrativa", "administrativo", "financas", "fazenda", "planejamento", "obras", "servicos", "servico", "urbanos", "urbano", "saude", "educacao", "cultura", "turismo", "esporte", "esportes", "lazer", "agricultura", "pecuaria", "meio", "ambiente", "transporte", "transportes", "transito", "habitacao", "assistencia", "social", "desenvolvimento", "economico", "rural", "industria", "comercio", "trabalho", "governo", "comunicacao", "tecnologia", "seguranca", "publica", "publico", "defesa", "civil", "protecao", "licitacao", "licitacoes", "compras", "contratos", "convenios", "tributos", "tributaria", "tesouraria", "contabilidade", "patrimonio", "almoxarifado", "recursos", "humanos", "rh", "pessoal", "fundo", "conselho", "tutelar", "camara", "vereadores", "vereador", "legislativo", "estrutura", "organizacional", "telefone", "telefones", "fone", "fax", "email", "mail", "endereco", "horario", "horarios", "funcionamento", "atendimento", "contato", "contatos", "fale", "conosco", "ver", "mais", "clique", "aqui", "saiba", "leia", "acesse", "portal", "transparencia", "sic", "esic", "lgpd", "noticias", "agenda", "galeria", "fotos", "videos", "links", "uteis", "cidade", "municipio", "municipios", "estado", "minas", "gerais", "brasil", "centro", "bairro", "rua", "avenida", "av", "praca", "rodovia", "travessa", "alameda", "estrada", "lote", "cep", "numero", "predio", "sala", "andar", "segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo", "feriado", "atribuicoes", "atribuicao", "responsavel", "titular", "gestor", "gestora", "diretor", "diretora", "chefe", "coordenador", "coordenadora", "interino", "interina", "nao", "informado", "disponivel", "vago", "vaga", "cargo", "nome", "login", "cadastro", "senha", "entrar", "buscar", "busca", "pesquisar", "cookies", "acessibilidade", "contraste", "mapa", "pessoa", "fisica", "juridica", "posto", "unidade", "central", "hospital", "escola", "creche", "cras", "creas", "ubs", "inicio", "principal", "home", "pagina", "voltar", "menu", "rodape", "site", "webmail", "intranet", "servidor", "servidores", "holerite", "editais", "edital", "concursos", "concurso", "diario", "oficial", "leis", "lei", "decretos", "decreto", "portarias", "portaria", "publicacoes", "publicacao", "arquivos", "arquivo", "documentos", "documento", "download", "baixar", "imprimir", "compartilhar", "facebook", "instagram", "youtube", "twitter", "whatsapp", "telegram", "linkedin", "siga", "redes", "sociais", "copyright", "direitos", "reservados", "desenvolvido", "politica", "privacidade", "termos", "uso", "ltda", "eireli", "epp", "mei", "cnpj", "cpf", "sobre", "historia", "hino", "bandeira", "brasao", "simbolos", "dados", "geral", "organograma", "estrutura", "competencias", "competencia", "equipe", "quadro", "funcionarios", "vigilancia", "sanitaria", "epidemiologica", "ambiental", "fiscalizacao", "arrecadacao", "protocolo", "ouvidor", "prefeito", "vice", "presidente", "presidencia", "dirigente", "gerencia", "gerencias", "superintendencia", "superintendencias", "nucleo", "nucleos", "secao", "comissao", "supervisao", "subsecretaria", "analise", "tecnica", "tecnico", "legal", "padronizacao", "material", "cadastros", "cadastro", "fornecedores", "gestao", "pessoas", "projetos", "programa", "programas", "planos", "plano", "apoio", "controle", "interno", "relacoes", "institucionais", "instituto", "servidores", "conveniados", "convenio", "auditoria", "infraestrutura", "engenharia", "manutencao", "frota", "almoxarifados", "requisicoes", "atendimentos", "bolsa", "familia", "cadunico", "unico", "beneficios", "beneficio", "clinica", "clinico", "hospitalar", "estatistica", "depto", "dpto", "assessor", "assessora", "contabil", "contabeis", "financeiro", "financeira", "distrito", "distritos", "povoado", "povoados", "comunidade", "comunidades", "vila", "loteamento", "regiao", "zona", "dispensas", "dispensa", "inexigibilidades", "inexigibilidade", "calendario", "eventos", "evento", "consulta", "consultas", "solicitacao", "solicitacoes", "solicitar", "emissao", "agendamento", "certidao", "certidoes", "alvara", "alvaras", "boleto", "iptu", "issqn", "parcelamento", "divida", "dividas", "ativa", "extrato", "prestacao", "contas", "balanco", "relatorio", "relatorios", "licenca", "licencas", "fiscal", "fiscais"])
TITULO_DE_PESSOA = re.compile(
    r"^(?:dr[ªa]?|dra|prof[ªa]?|profa|eng[ºo°]?|adv[ºo°ª]?|sr[ªa]?|sra|cel|ten|maj|sgt|vereador[a]?|enf[ªa]?|ir)\.?\s+",
    re.IGNORECASE)
RABO_DE_CARGO = re.compile(
    r"\s*[\(\[–\-]?\s*(?:interin[oa]|respondendo|em exerc[ií]cio|licenciad[oa]|substitut[oa])\s*[\)\]]?\s*$",
    re.IGNORECASE)
PALAVRA_DE_NOME = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-]*\.?$")


def _capitalizar(palavra: str) -> str:
    if len(palavra) == 2 and palavra.endswith("."):
        return palavra.upper()
    return "-".join("'".join(p[:1].upper() + p[1:].lower() for p in parte.split("'")) for parte in palavra.split("-"))


def nome_proprio(texto: str) -> str:
    """"LAUDICÉIA OSÓRIO LEITE" vira "Laudicéia Osório Leite", com de, da, do, das, dos e e em minúscula."""
    saida = []
    for i, palavra in enumerate(texto.split()):
        saida.append(palavra.lower() if palavra.lower() in CONECTORES and i else _capitalizar(palavra))
    return " ".join(saida)


def nome_valido(texto: str, cidade: str = "") -> str | None:
    """O nome de uma pessoa lido numa linha, ou None. Devolve o nome limpo (sem título pessoal e sem "(interino)"), em
    maiúscula e minúscula normais. Recusa linha com número, arroba ou dois-pontos, com palavra do vocabulário da
    prefeitura ou do menu (PALAVRAS_QUE_NAO_SAO_NOME), com menos de 2 ou mais de 8 palavras, ou que é o nome da cidade."""
    t = limpa(texto)
    t = RABO_DE_CARGO.sub("", t).strip(" .,;:-\u2013\u2014|/")
    t = re.sub(r"\s*\(\s*[A-Za-zÀ-ÿ' ]{2,25}\s*\)\s*", " ", t).strip()  # o apelido: "Marcos Aquino Alves (Buião)"
    t = TITULO_DE_PESSOA.sub("", t).strip()
    if not t or len(t) > 70 or re.search(r"[0-9@:/\\|()\[\]{}<>_=+*#$%&?!\"]", t):
        return None
    palavras = t.split()
    if not 2 <= len(palavras) <= 8:
        return None
    for p in palavras:
        if not PALAVRA_DE_NOME.match(p):
            return None
        if re.fullmatch(r"[A-Za-zÀ-ÿ]{3,}\.", p):
            return None  # "Depto.", "Coord.", "Secr.": abreviatura de setor (o "Jr." de dois caracteres passa)
    if palavras[0].lower() in CONECTORES or palavras[-1].lower() in CONECTORES:
        return None
    tudo_maiusculo = t.isupper()
    reais = 0
    for p in palavras:
        baixo = p.lower()
        if baixo in CONECTORES:
            continue
        if _base(p).strip(".") in PALAVRAS_QUE_NAO_SAO_NOME:
            return None
        if not tudo_maiusculo and not p[0].isupper():
            return None
        if len(p.strip(".")) >= 2:
            reais += 1
        elif not p.endswith("."):
            return None  # letra solta sem ponto
    if reais < 2:
        return None
    if cidade and _base(t).replace("-", " ") in {comum.sem_acento(cidade).lower()}:
        return None
    return nome_proprio(t) if tudo_maiusculo else " ".join(palavras)


INICIO_DE_PASTA = re.compile(
    r"^(?:secretaria|subsecretaria|departamento|setor|controladoria|procuradoria|gabinete|diretoria|coordenadoria|"
    r"coordenacao|chefia|assessoria|ouvidoria|divisao|superintendencia|fundo|comissao|junta|agencia|escritorio|unidade|"
    r"defesa civil|vigilancia|procon|controle interno|licitacoes?|compras|tesouraria|contabilidade|recursos humanos|"
    r"almoxarifado|patrimonio|protocolo|arrecadacao|controlador geral|chefe de gabinete|procurador geral|ouvidor)\b")
PREPOSICOES = frozenset({"de", "da", "do", "das", "dos", "e", "a", "o", "em", "para", "com", "no", "na", "nos", "nas"})


def eh_titulo_de_pasta(texto: str) -> bool:
    """A linha é o título de uma secretaria ou setor ("Secretaria Municipal de Saúde", "PROCURADORIA JURÍDICA"): começa
    por uma palavra de órgão, é curta, sem ponto final, sem número e quase toda em maiúscula inicial."""
    t = limpa(texto)
    if t.isupper():
        t = t.rstrip(".")
    if not t or len(t) > 110 or t.endswith(".") or re.search(r"[0-9@:|]", t):
        return False
    if not INICIO_DE_PASTA.match(_base(t)):
        return False
    palavras = t.split()
    if len(palavras) > 14:
        return False
    minusculas = [p for p in palavras if p.lower() not in PREPOSICOES and p[:1].islower()]
    return len(minusculas) <= 3


PASTAS_DE_UMA_PALAVRA = frozenset({"saude", "obras", "social", "esporte", "lazer", "cultura", "turismo", "fazenda", "governo",
                                   "gestao", "frota", "meio"})


def limpar_pasta(titulo: str) -> str:
    """A pasta como o banco guarda: o título sem "Secretaria Municipal de", em maiúscula e minúscula normais."""
    t = re.sub(r"\s*[-–]\s*arquivos?\s*$", "", limpa(titulo), flags=re.IGNORECASE).strip(" .:-–")
    if t.isupper() and (len(t.split()) > 1 or len(t) > 5 or _base(t) in PASTAS_DE_UMA_PALAVRA):
        t = nome_proprio(t)  # a sigla de até 5 letras (CRAS, CREAS, SIAT) fica, e "SAÚDE" e "OBRAS" são palavras
    t = re.sub(r"^(?:subsecretaria|secretaria)(?:\s+municipal)?(?:\s+(?:de|da|do|das|dos))?\s+(?=\S)", "", t,
               flags=re.IGNORECASE)
    return (t[:1].upper() + t[1:]).strip()


def papel_do_cargo(cargo: str, pasta: str = "") -> str:
    """O papel_publico da pessoa: secretário, controlador, procurador, chefe de gabinete, diretor ou servidor. Vale o cargo
    escrito ("Diretora da Unidade de Educação Infantil" é diretora mesmo dentro da Secretaria de Educação), e a pasta só
    decide quando o cargo não diz nada ("Responsável pela unidade")."""
    do_cargo, da_pasta = _papel_no_texto(_base(cargo)), _papel_no_texto(_base(pasta))
    if do_cargo in (None, "diretor"):
        if da_pasta in ("controlador", "procurador", "chefe_gabinete"):
            return da_pasta  # "Diretor" do Departamento de Controle Interno é o controlador da prefeitura
        return do_cargo or da_pasta or "servidor"
    return do_cargo


def _papel_no_texto(texto: str) -> str | None:
    if re.search(r"controlador|controladoria|controle interno", texto):
        return "controlador"
    if re.search(r"procurador|procuradoria", texto):
        return "procurador"
    if re.search(r"chefe de gabinete|chefia de gabinete|gabinete", texto):
        return "chefe_gabinete"
    if re.search(r"secretari[oa]\b", texto):
        return "secretario"
    if re.search(r"diretor|diretoria|departamento|divisao|coordenador|coordenadoria|superintend", texto):
        return "diretor"
    return None


# O rótulo que antecede o nome do titular. "Secretaria" sem acento só vale com dois-pontos, porque
# "Secretaria Municipal de Saúde - Rua X" é o órgão e não o cargo.
ROTULO_DE_TITULAR = re.compile(
    r"^(?P<rot>(?:secret[aá]ri[oa](?:\s+(?:interin[oa]|municipal|adjunt[oa]))*(?:\s+(?:de|da|do|das|dos)\s+[^:–\-]{2,70}?)?"
    r"|respons[aá]vel(?:\s+(?:pela|pelo|da|do|legal)\s+[a-zà-ÿ ]{2,25})?"
    r"|titular|gestor[a]?|diretor[a]?(?:\s+(?:de|da|do|das|dos)\s+[^:–\-]{2,60}?)?"
    r"|chefe(?:\s+(?:de|da|do)\s+[a-zà-ÿ ]{2,30})?|coordenador[a]?|controlador[a]?|procurador[a]?"
    r"|prefeito(?:\(a\))?|prefeita|vice-prefeito(?:\(a\))?|vice-prefeita|encarregad[oa]))"
    r"\s*(?P<sep>[:\-–])\s*(?P<val>.*)$", re.IGNORECASE)
ROTULO_SEM_SEPARADOR = re.compile(r"^(?P<rot>respons[aá]vel)\s+(?P<val>[A-ZÀ-Ý].*)$", re.IGNORECASE)
CARGO_DE_SECRETARIO = re.compile(
    r"^(?P<cargo>secret[aá]ri[oa](?:\s+(?:interin[oa]|municipal|adjunt[oa]))*)\s+(?:de|da|do|das|dos)\s+(?P<pasta>.+)$",
    re.IGNORECASE)
NOME_E_CARGO = re.compile(
    r"^(?P<nome>.+?)\s*[/\-–|,]\s*(?P<cargo>(?:secret[aá]ri[oa]|diretor[a]?|chefe|controlador[a]?|procurador[a]?|"
    r"coordenador[a]?)\b.{0,70})$", re.IGNORECASE)
ENDERECO_NA_LINHA = re.compile(
    r"^(?:rua|av\.?|avenida|pra[cç]a|p[cç]a\.?|rodovia|travessa|alameda|estrada|largo|r\.|bairro|cep|endere[cç]o)\b",
    re.IGNORECASE)
FAIXA_DE_HORA = re.compile(
    r"\b\d{1,2}\s?(?:h|:|hs)\s?\d{0,2}\s*(?:h|hs|horas)?\s*(?:às|as|a|à|até|-|–|ao)\s*\d{1,2}\s?(?:h|:|hs)?\s?\d{0,2}",
    re.IGNORECASE)
DIA_DA_SEMANA = re.compile(r"\b(?:seg|ter|qua|qui|sex|s[aá]b|dom)\w*\b|dias? [uú]teis", re.IGNORECASE)
ROTULO_DE_AGENDA = re.compile(r"^(?:ver|leia|saiba|acesse|clique|mais)\b", re.IGNORECASE)
PADRAO_FONE = re.compile(r"\(\s*\d{2}\s*\)|\b\d{4,5}\s?[-.]\s?\d{4}\b")


def eh_campo(linha: str) -> bool:
    """A linha é um dado de contato (horário, telefone, e-mail, endereço) ou um "Ver mais": o que vem logo depois do nome
    do titular num cartão de secretaria."""
    cru = linha
    t = limpa(linha)
    if not t:
        return False
    return bool(
        MARCA_DE_LINK.search(cru) or "@" in t or FAIXA_DE_HORA.search(t) or PADRAO_FONE.search(t)
        or ENDERECO_NA_LINHA.match(t) or ROTULO_DE_AGENDA.match(_base(t)) or re.match(r"(?i)^hor[aá]rio", t)
        or re.match(r"(?i)^(?:tel|fone|e-?mail|contato|ramal)\b", t)
        or re.match(r"(?i)^(?:24\s?(?:h|horas)|plant[aã]o)\b", t)
    )


@dataclass
class Titular:
    nome: str
    cargo: str | None
    pasta: str | None
    regra: str  # rotulo, rotulo_abaixo, cargo_acima, barra, titulo_nome, tabela ou modelo
    linha: int  # a linha do nome na página
    titulo: int | None  # a linha do título da secretaria, quando a regra achou
    papel: str = "servidor"
    telefones: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    url: str = ""


NAO_E_TITULO = frozenset({"contato", "contatos", "fale conosco", "localizacao", "onde estamos", "informacoes", "dados",
                          "atendimento", "endereco", "telefone", "e-mail", "email", "horario"})


def _titulos(linhas: list[str]) -> list[int]:
    """As linhas que abrem uma secretaria: o título reconhecido, a linha logo acima de "Atribuições" e a linha curta
    logo acima de "Endereço:" (o cartão de CRAS, CREAS ou fiscal de obras)."""
    saida = []
    n = len(linhas)
    for i, linha in enumerate(linhas):
        t = limpa(linha)
        proxima = limpa(linhas[i + 1]) if i + 1 < n else ""
        if eh_titulo_de_pasta(t):
            saida.append(i)
        elif 2 <= len(t) <= 80 and not re.search(r"[0-9@:|]", t) and _base(t) not in NAO_E_TITULO:
            if re.match(r"(?i)^atribui[cç]", proxima) and not re.match(r"(?i)^atribui", t) or _base(proxima).startswith("endereco") and not ROTULO_DE_TITULAR.match(t):
                saida.append(i)
    return saida


def nomes_do_valor(valor: str, cidade: str = "") -> list[str]:
    """Os nomes que um valor de rótulo traz. O valor inteiro é um nome só ("Frederico Nascimento Silva e Lima"), a não
    ser que um "e" ligue dois pedaços com 2 palavras ou mais cada um ("Andreia Almeida Dias e Tiago Vitor Corcini"), e
    barra, ponto e vírgula e vírgula antes de maiúscula separam nomes."""
    nomes = []
    for segmento in re.split(r"\s*[|;/]\s*|,\s+(?=[A-ZÀ-Ý])", valor):
        segmento = segmento.strip()
        if not segmento:
            continue
        partes = re.split(r"\s+e\s+(?=[A-ZÀ-Ý])", segmento)
        if len(partes) > 1 and all(len(p.split()) >= 2 for p in partes):
            achados = [nome_valido(p, cidade) for p in partes]
        else:
            achados = [nome_valido(segmento, cidade)]
        nomes += [a for a in achados if a]
    return nomes


def combina_com_email(titulo: str | None, emails: Iterable[str]) -> int:
    """Quantos e-mails têm no endereço (antes do arroba) uma palavra do título da secretaria: saude@ combina com "Saúde",
    adm@ com "Administração e Finanças", controleinterno@ com "Controladoria Geral"."""
    if not titulo:
        return 0
    palavras = [w for w in re.split(r"[^a-z]+", _base(titulo)) if len(w) >= 4 and w not in PREPOSICOES]
    total = 0
    for email in emails:
        local = _base(email.split("@", 1)[0])
        pedacos = [p for p in re.split(r"[^a-z]+", local) if len(p) >= 3]
        if any(w.startswith(p) or (len(w) >= 5 and p.startswith(w[:5])) for p in pedacos for w in palavras):
            total += 1
    return total


def titulo_do_cartao(linhas: list[str], i: int) -> int | None:
    """Nos portais em que cada unidade abre numa janela ("×", "Informações", "Público", o título, o endereço com o telefone e
    "Responsável pela unidade:"), o título da unidade é a linha logo depois de "Público", seja ela qual for ("Correios",
    "Prefeitura Municipal Sede"). Devolve o índice dessa linha para o rótulo da linha i, ou None fora desse desenho."""
    for j in range(i - 1, max(-1, i - 9), -1):
        if _base(limpa(linhas[j])) == "publico":
            for k in range(j + 1, i):
                if limpa(linhas[k]):
                    return k
            return None
    return None


def ler_titulares(linhas: list[str], cidade: str = "", contagem: Counter | None = None) -> list[Titular]:
    """O titular de cada secretaria que a página traz, pelas seis regras do docstring do módulo. `contagem` recebe o que
    a regra viu e não gravou (prefeito_ignorado, varios_nomes, rotulo_sem_valor, segundo_nome_na_unidade,
    pasta_incerta)."""
    contagem = contagem if contagem is not None else Counter()
    titulos = _titulos(linhas)
    titulos_set = set(titulos)
    achados: list[tuple[Titular, int | None]] = []  # (titular, a linha do título da unidade, a chave da unidade)
    usadas: set[int] = set()
    titulos_usados: set[int] = set()  # os títulos que algum titular já tomou como a sua secretaria
    desenho: Counter = Counter()  # onde o título fica em relação ao nome, nas unidades que o e-mail confirma
    incertos: list[tuple[int, int | None, int | None]] = []  # (posição em achados, título acima, título abaixo)

    def titulo_acima(i: int, alcance: int = 12) -> int | None:
        for j in range(i - 1, max(-1, i - alcance - 1), -1):
            if j in titulos_set:
                return j
        return None

    def titulo_abaixo(i: int, alcance: int = 30) -> int | None:
        for j in range(i + 1, min(len(linhas), i + alcance + 1)):
            if j in titulos_set:
                return j
        return None

    def registrar(nome: str, cargo: str | None, pasta_txt: str | None, regra: str, i: int, tit: int | None) -> None:
        if tit is not None and tit >= 0:
            titulos_usados.add(tit)
        pasta = limpar_pasta(pasta_txt) if pasta_txt else None
        achados.append((Titular(nome, cargo, pasta or None, regra, i, tit, papel_do_cargo(cargo or "", pasta_txt or "")),
                        tit))
        usadas.add(i)

    for i, bruta in enumerate(linhas):
        t = limpa(bruta)
        if not t or i in usadas:
            continue
        # a) rótulo: "Secretário: Nome" ou "Responsável pela unidade:" com os nomes nas linhas de baixo
        m = ROTULO_DE_TITULAR.match(t)
        if m is None:
            sem_separador = ROTULO_SEM_SEPARADOR.match(t)
            if sem_separador and nome_valido(sem_separador.group("val"), cidade):
                m = sem_separador  # "Responsável Marcos Aurélio Marques": o rótulo e o nome em elementos vizinhos
        if m:
            rot, val = m.group("rot").strip(), m.group("val").strip()
            sep = m.groupdict().get("sep") or ":"
            if _base(rot).startswith(("prefeit", "vice")):
                contagem["prefeito_ignorado"] += 1
                continue
            if sep != ":" and rot.lower().startswith("secretaria"):
                continue  # "Secretaria de Saúde - Rua X" é o órgão, e a secretária com acento não cai aqui
            mc = CARGO_DE_SECRETARIO.match(rot)
            tit = titulo_do_cartao(linhas, i)
            if tit is None:
                tit = titulo_acima(i)
            if tit is not None and re.match(r"(?i)^(?:prefeitura|prefeit[oa]|vice)\b", limpa(linhas[tit])):
                contagem["prefeito_ignorado"] += 1  # "Prefeitura Municipal de X / Responsável: ..." é o cartão do prefeito
                continue
            if tit is None and (longe := titulo_acima(i, 80)) is not None and longe not in titulos_usados:
                tit = longe  # a descrição das atribuições separa o título do rótulo, e vale se nenhum titular usou o título
            pasta_txt = mc.group("pasta") if mc else (limpa(linhas[tit]) if tit is not None else None)
            cargo_do_rotulo: str | None = rot
            if mc and rot.lower().startswith("secretaria ") and val:
                # "Secretaria Municipal de X: Nome": a própria linha é a unidade, e a pasta leva a palavra "Secretaria" para o papel
                tit, cargo_do_rotulo, pasta_txt = i, None, rot
            if val:
                validos, onde = nomes_do_valor(val, cidade), i
            else:
                validos, onde = [], i + 1
                for k in range(i + 1, min(len(linhas), i + 9)):
                    achado = nome_valido(linhas[k], cidade)
                    if not achado:
                        break
                    validos.append(achado)
            if len(validos) == 1:
                registrar(validos[0], cargo_do_rotulo, pasta_txt, "rotulo" if val else "rotulo_abaixo", onde, tit)
            elif len(validos) > 1:
                contagem["varios_nomes"] += 1
            else:
                contagem["rotulo_sem_valor"] += 1
            continue
        # b) "SECRETÁRIO MUNICIPAL DE X" com o nome na linha de baixo
        mc = CARGO_DE_SECRETARIO.match(t)
        if mc and i + 1 < len(linhas) and ":" not in t and len(t) <= 110 and re.match(r"(?i)^secret(?:ário|ario|ária)\b", t):
            n = nome_valido(linhas[i + 1], cidade)
            if n:
                registrar(n, nome_proprio(mc.group("cargo")) if t.isupper() else mc.group("cargo"), mc.group("pasta"),
                          "cargo_acima", i + 1, i)
                continue
        # c) "Nome / Secretário": a secretaria é a do título mais perto cujo título combina com o e-mail do bloco
        m = NOME_E_CARGO.match(t)
        if m:
            n = nome_valido(m.group("nome"), cidade)
            if n:
                cargo = m.group("cargo").strip()
                mc = CARGO_DE_SECRETARIO.match(cargo)
                acima, abaixo = titulo_acima(i, 40), titulo_abaixo(i)
                emails = [e for k in range(i, min(len(linhas), i + 14)) for e in re.findall(
                    r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", linhas[k]) if abaixo is None or k < abaixo]
                escolhido: int | None = None
                if mc:
                    pasta_txt = mc.group("pasta")
                else:
                    ponto_acima = combina_com_email(limpa(linhas[acima]) if acima is not None else None, emails)
                    ponto_abaixo = combina_com_email(limpa(linhas[abaixo]) if abaixo is not None else None, emails)
                    if ponto_abaixo > ponto_acima:
                        escolhido = abaixo
                        desenho["abaixo"] += 1
                    elif ponto_acima > ponto_abaixo:
                        escolhido = acima
                        desenho["acima"] += 1
                    else:
                        incertos.append((len(achados), acima, abaixo))
                    pasta_txt = limpa(linhas[escolhido]) if escolhido is not None else None
                registrar(n, cargo, pasta_txt, "barra", i, escolhido if escolhido is not None else -1 - i)
                continue
        # e) linha de tabela: "Secretaria de Saúde | Nome | telefone"
        if " | " in bruta:
            celulas = [c.strip() for c in bruta.split(" | ") if c.strip()]
            if len(celulas) >= 2:
                pastas = [c for c in celulas if eh_titulo_de_pasta(c)]
                nomes_c = [n for n in (nome_valido(c, cidade) for c in celulas) if n]
                if len(pastas) == 1 and len(nomes_c) == 1:
                    registrar(nomes_c[0], None, pastas[0], "tabela", i, -1 - i)
                    continue
        # d) título da secretaria, nome solto, e logo depois um campo de contato
        if i in titulos_set and i + 1 < len(linhas) and (i + 1) not in usadas and " | " not in linhas[i + 1]:
            n = nome_valido(linhas[i + 1], cidade)
            if n and (i + 2 >= len(linhas) or eh_campo(linhas[i + 2]) or (i + 2) in titulos_set):
                registrar(n, None, t, "titulo_nome", i + 1, i)
    # O nome sem e-mail que o confirme segue o desenho que o resto da página mostra, quando ele é sempre o mesmo:
    # 3 unidades ou mais confirmadas pelo e-mail com o título embaixo (ou em cima) e nenhuma no outro lado.
    for posicao, acima, abaixo in incertos:
        lado = None
        if desenho["abaixo"] >= 3 and not desenho["acima"] and abaixo is not None:
            lado = abaixo
        elif desenho["acima"] >= 3 and not desenho["abaixo"] and acima is not None:
            lado = acima
        titular, _ = achados[posicao]
        if lado is None:
            contagem["pasta_incerta"] += 1
            continue
        titular.pasta = limpar_pasta(limpa(linhas[lado])) or None
        titular.titulo = lado
        achados[posicao] = (titular, lado)
        contagem["pasta_pelo_desenho"] += 1
    unidades_com_titular: set[int | None] = set()
    nomes_repetidos: set[tuple[str, str]] = set()
    saida: list[Titular] = []
    # (o teto vem depois da escolha: a lista de cada prefeitura passa de 40 só quando o organograma inteiro está na página)
    for titular, unidade in achados:
        if unidade is not None and unidade >= 0:
            if unidade in unidades_com_titular:
                contagem["segundo_nome_na_unidade"] += 1
                continue
            unidades_com_titular.add(unidade)
        chave = (comum.sem_acento(titular.nome), comum.sem_acento(titular.pasta or ""))
        if chave in nomes_repetidos:
            continue
        if titular.pasta and any(
                comum.sem_acento(outro.nome) == chave[0] and mesma_pasta(outro.pasta, titular.pasta) for outro in saida):
            contagem["mesma_pessoa_na_mesma_pasta"] += 1
            continue
        nomes_repetidos.add(chave)
        saida.append(titular)
    if len(saida) > MAXIMO_TITULARES:
        # o organograma inteiro (cada cargo de assessoria é uma "unidade"): ficam os de maior papel, na ordem da página
        ordem = {"secretario": 0, "controlador": 1, "procurador": 1, "chefe_gabinete": 1, "diretor": 2, "servidor": 3}
        mantidos = sorted(range(len(saida)), key=lambda k: (ordem.get(saida[k].papel, 4), k))[:MAXIMO_TITULARES]
        contagem["titulares_acima_do_teto"] += len(saida) - MAXIMO_TITULARES
        saida = [saida[k] for k in sorted(mantidos)]
    return saida


# ---------------------------------------------------------------------------------------------------------------------
# 5. Telefone, e-mail, WhatsApp e horário
# ---------------------------------------------------------------------------------------------------------------------

TELEFONE = re.compile(
    r"(?<![\d/.,\-])(?:(?:\+?55[\s.\-]*)?\(?\s*0?(?P<ddd>[1-9]\d)\s*\)?[\s.\-]*)?(?P<n1>9?\d{4})(?P<sep>\s?[.\-]\s?|\s)?(?P<n2>\d{4})(?!\d)")
ROTULO_DE_TELEFONE = re.compile(r"\b(?:tel|telefone|telefones|fone|fones|fax|contato|ligue|whats\w*|zap|ramal|central|ouvidoria|"
                                r"atendimento|plant[aã]o)\b", re.IGNORECASE)
LINHA_JURIDICA = re.compile(r"\b(?:lei|decreto|portaria|processo|edital|cnpj|cpf|inscri\w+|protocolo n|of[ií]cio|resolu\w+)\b",
                            re.IGNORECASE)


@dataclass
class Telefone:
    numero: str  # DDD mais número, só dígitos
    tipo: str  # fixo ou celular
    ddd_inferido: bool = False
    linha: int = 0


def telefones_da_linha(linha: str, ddd_do_site: str | None = None) -> tuple[list[Telefone], Counter]:
    """Os telefones de uma linha. O número com DDD (entre parênteses, depois do 55 ou do rótulo "Telefone") vale em
    qualquer lugar, e o sem DDD só vale com um rótulo de telefone na linha, e usa o DDD do site. Dois números colados num
    só rótulo ("31 3883-1152 | 31 3883-1153") saem os dois. Linha de lei, decreto, processo e CNPJ não conta, a menos
    que traga rótulo de telefone. Devolve também a contagem do que foi recusado."""
    achados: list[Telefone] = []
    recusas: Counter = Counter()
    texto = MARCA_DE_LINK.sub(" ", linha)
    rotulo = bool(ROTULO_DE_TELEFONE.search(texto))
    if LINHA_JURIDICA.search(texto) and not rotulo:
        return achados, recusas
    for m in TELEFONE.finditer(texto):
        ddd, n1, n2 = m.group("ddd"), m.group("n1"), m.group("n2")
        parenteses = "(" in texto[max(0, m.start() - 1):m.start("n1")]
        inferido = False
        if not ddd:
            if not rotulo or ddd_do_site is None:
                if rotulo:
                    recusas["sem_ddd"] += 1
                continue
            if n1[0] == "1" or n1[0] == "0":
                continue
            if not m.group("sep"):
                recusas["numero_sem_separador"] += 1  # "Brasil, 35240000, Telefone:..." é o CEP, e não um telefone sem DDD
                continue
            ddd, inferido = ddd_do_site, True
        elif not (parenteses or rotulo or m.group(0).lstrip().startswith(("+", "55"))):
            # "31 3883-1152" sem rótulo e sem parênteses: pode ser data, protocolo ou ano. Só vale com o 31 conhecido.
            if ddd_do_site is not None and ddd != ddd_do_site:
                continue
        numero = ddd + n1 + n2
        if len(numero) == 11 and numero[2] == "9":
            achados.append(Telefone(numero, "celular", inferido))
        elif len(numero) == 10 and numero[2] in "2345":
            if n1[:2] in {"19", "20"} and n2[:2] in {"19", "20"} and not parenteses:
                continue  # 2022-2024
            achados.append(Telefone(numero, "fixo", inferido))
        else:
            recusas["numero_invalido"] += 1
    return achados, recusas


def telefone_do_marcador(marcador: str, ddd_do_site: str | None = None) -> Telefone | None:
    """O número de um [[tel:+5534999999999]] (só para a linha que não traz o número escrito)."""
    digitos = re.sub(r"\D", "", marcador)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    inferido = False
    if len(digitos) in (8, 9) and ddd_do_site:
        digitos, inferido = ddd_do_site + digitos, True
    if len(digitos) == 11 and digitos[2] == "9":
        return Telefone(digitos, "celular", inferido)
    if len(digitos) == 10 and digitos[2] in "2345":
        return Telefone(digitos, "fixo", inferido)
    return None


def ddd_do_site(paginas: Iterable[Pagina]) -> str | None:
    """O DDD mais comum entre os números escritos com parênteses nas páginas do site: a cidade só tem um."""
    contagem: Counter = Counter()
    for pagina in paginas:
        for linha in pagina.linhas:
            for m in re.finditer(r"(?:\(\s*0?([1-9]\d)\s*\)|\b(?:tel|fone|telefone|fax)\w*\s*[:\-]?\s*0?([1-9]\d))\s*9?\d{4}[\s.\-]?\d{4}",
                                 MARCA_DE_LINK.sub(" ", linha), re.IGNORECASE):
                contagem[m.group(1) or m.group(2)] += 1
    return contagem.most_common(1)[0][0] if contagem else None


def telefones_da_pagina(linhas: list[str], inicio: int = 0, fim: int | None = None, ddd: str | None = None,
                        recusas: Counter | None = None) -> list[Telefone]:
    """Os telefones das linhas [inicio, fim) de uma página, sem repetir número. O número escrito na linha vale mais que
    o do link tel: da mesma linha."""
    recusas = recusas if recusas is not None else Counter()
    saida: dict[str, Telefone] = {}
    for n in range(inicio, min(len(linhas), fim if fim is not None else len(linhas))):
        linha = linhas[n]
        escritos, r = telefones_da_linha(linha, ddd)
        recusas.update(r)
        for t in escritos:
            t.linha = n
            saida.setdefault(t.numero, t)
        if not escritos:
            for m in re.finditer(r"\[\[tel:([^\]]*)\]\]", linha):
                t = telefone_do_marcador(m.group(1), ddd)
                if t:
                    t.linha = n
                    saida.setdefault(t.numero, t)
        else:
            for m in re.finditer(r"\[\[tel:([^\]]*)\]\]", linha):
                t = telefone_do_marcador(m.group(1), ddd)
                if t and t.numero not in saida and not any(e.numero == t.numero for e in escritos):
                    recusas["tel_href_diferente_do_texto"] += 1
    return list(saida.values())


# O e-mail: o filtro é o do leitor de editais do PNCP (o endereço que parece de uma pessoa fica fora quando o domínio é
# gratuito), copiado para cá porque este módulo não importa de outra frente.
EMAIL_NO_TEXTO = re.compile(r"(?<![\w.%+\-])[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
DOMINIOS_GRATUITOS = frozenset({
    "gmail", "googlemail", "hotmail", "outlook", "live", "msn", "yahoo", "ymail", "bol", "uol", "terra", "ig",
    "icloud", "me", "globo", "globomail", "r7", "oi", "zipmail", "protonmail", "proton",
})
SINAL_FORTE_NO_NOME = ("licit", "cpl", "pregao", "pregoeiro", "compra", "contrat")
FORMA_DE_SETOR = (
    "prefeitura", "pref", "pm", "secretaria", "setor", "depart", "divisao", "diretoria", "coorden", "gerencia", "adm",
    "gabinete", "contato", "atendimento", "juridic", "procurad", "controlad", "controle", "financ", "fazenda", "tribut",
    "almox", "patrimonio", "suprimento", "planejamento", "obras", "saude", "educacao", "social", "cultura", "projeto",
    "governo", "gestao", "comissao", "camara", "agricultura", "transito", "transporte", "ambiente", "turismo",
    "esporte", "engenharia", "infra", "habitacao", "assistencia", "ouvidoria", "protocolo", "faleconosco", "sic",
    "esic", "cras", "creas", "conselho", "rh", "pessoal", "tesouraria", "contabilidade", "arrecadacao", "imprensa",
    "comunicacao", "defesacivil", "vigilancia",
)
PRIMEIROS_NOMES = frozenset(["adriana", "adriano", "alessandra", "alexandre", "aline", "amanda", "ana", "andre", "andrea", "andreia", "angela", "antonio", "beatriz", "bruna", "bruno", "camila", "carla", "carlos", "carolina", "claudia", "claudio", "cristiane", "cristina", "daniel", "daniela", "danilo", "debora", "denise", "diego", "douglas", "edson", "eduardo", "elaine", "eliane", "elisa", "emerson", "erica", "fabiana", "fabio", "felipe", "fernanda", "fernando", "flavia", "flavio", "francisco", "gabriel", "gabriela", "geraldo", "gilberto", "giovana", "gisele", "guilherme", "gustavo", "helena", "henrique", "igor", "isabela", "jessica", "joana", "joao", "jorge", "jose", "josiane", "juliana", "juliano", "julio", "karina", "larissa", "leandro", "leticia", "lucas", "luciana", "luciano", "lucimara", "luis", "luiz", "marcela", "marcelo", "marcia", "marcio", "marco", "marcos", "maria", "mariana", "marina", "mario", "marta", "mateus", "matheus", "mauricio", "michele", "monica", "natalia", "nelson", "patricia", "pedro", "priscila", "rafael", "rafaela", "raquel", "regina", "renata", "renato", "ricardo", "roberta", "roberto", "rodrigo", "rogerio", "ronaldo", "rosana", "rosangela", "samuel", "sandra", "sergio", "silvia", "simone", "sonia", "tatiana", "thiago", "tiago", "valeria", "vanessa", "vinicius", "vitor", "wagner", "wanderson", "wellington", "william", "fulano", "fulana", "beltrano", "ciclano"])
NOME_NA_LINHA_PALAVRA = r"(?:[A-ZÀ-Ý][A-Za-zÀ-ÿ'\-]+|[A-ZÀ-Ý]\.)"
EXTENSOES_DE_ARQUIVO = ("png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js", "ico", "pdf")
DOMINIOS_DE_FORNECEDOR = re.compile(
    r"betha|ipm\.com|atende\.net|consulplus|7leoes|portalfacil|prefeituramoderna|wordpress|wix|sentry|example\.|"
    r"dominio\.com|seudominio|email\.com|exemplo", re.IGNORECASE)


def _palavras_de_nome(nomes: Iterable[str]) -> set[str]:
    return {p for nome in nomes for p in re.split(r"[^a-z]+", _minusculo(nome)) if len(p) >= 4}


def _tem_sinal_de_setor(palavra: str) -> bool:
    return any(s in palavra for s in SINAL_FORTE_NO_NOME + FORMA_DE_SETOR + ("municip", "secao"))


def parece_pessoal(endereco: str, nomes: Iterable[str] = (), cidade: str = "") -> bool:
    """O endereço parece de uma pessoa: um pedaço dele é (ou começa com) palavra de um nome de `nomes`, ou começa com
    um primeiro nome comum, ou, em domínio gratuito, junta um pedaço de setor a uma palavra sem sinal de setor."""
    local, dominio = endereco.lower().split("@", 1)
    cidade_min = _minusculo(cidade)
    retirar = {dominio.split(".")[0], cidade_min.replace(" ", "")} | set(cidade_min.split())
    for pedaco in sorted((r for r in retirar if len(r) >= 4), key=len, reverse=True):
        local = local.replace(pedaco, " ")
    palavras = {w for w in _palavras_de_nome(nomes) - set(cidade_min.split()) if not _tem_sinal_de_setor(w)}
    pedacos = [p for p in re.split(r"[^a-z]+", local) if len(p) >= 3]
    if dominio.split(".")[0] in DOMINIOS_GRATUITOS:
        longos = [p for p in pedacos if len(p) >= 4]
        if any(_tem_sinal_de_setor(p) for p in longos) and any(
            re.search("[aeiou]", p) and not _tem_sinal_de_setor(p) for p in longos
        ):
            return True
    for pedaco in pedacos:
        if any(pedaco.startswith(w) or (len(w) >= 5 and pedaco.endswith(w)) for w in palavras):
            return True
        if pedaco in PRIMEIROS_NOMES or any(pedaco.startswith(n) for n in PRIMEIROS_NOMES if len(n) >= 4):
            return True
    return False


def filtrar_email(endereco: str, *, site: str, cidade: str, nomes: Iterable[str] = ()) -> tuple[str | None, str | None]:
    """(endereço, None) quando o e-mail pode virar porta, ou (None, motivo). Os motivos: invalido, arquivo, fornecedor,
    de_terceiro (domínio que não é o do site nem tem o nome da cidade), gratuito_pessoal (gmail e parecidos com nome de
    gente ou sem forma de caixa de setor)."""
    email = email_da_porta(endereco.strip().rstrip(".-,;"))
    if not email:
        return None, "invalido"
    local, dominio = email.split("@", 1)
    if dominio.rsplit(".", 1)[-1] in EXTENSOES_DE_ARQUIVO:
        return None, "arquivo"
    if DOMINIOS_DE_FORNECEDOR.search(dominio):
        return None, "fornecedor"
    marca = dominio.split(".")[0]
    if marca in DOMINIOS_GRATUITOS:
        setor = any(s in _minusculo(local) for s in SINAL_FORTE_NO_NOME + FORMA_DE_SETOR)
        if not setor or parece_pessoal(email, nomes, cidade):
            return None, "gratuito_pessoal"
        return email, None
    cidade_junta = _minusculo(cidade).replace(" ", "")
    palavras_cidade = [p for p in re.split(r"[^a-z]+", _minusculo(cidade)) if len(p) >= 4]
    base = chave_do_site(site)
    if dominio == base or dominio.endswith("." + base) or base.endswith("." + dominio) \
            or (len(cidade_junta) >= 4 and cidade_junta in dominio.replace("-", "").replace(".", "")) \
            or (palavras_cidade and all(p in dominio.replace("-", "").replace(".", "") for p in palavras_cidade[:2])):
        return email, None
    return None, "de_terceiro"


def setor_do_email(local: str, titulo: str | None = None) -> str:
    """O setor da porta pelo endereço (antes do arroba) e pelo título da secretaria: licitacao, ouvidoria, gabinete,
    atendimento ou institucional."""
    def _por_texto(texto: str) -> str:
        texto = _minusculo(texto)
        if re.search(r"licit|compras|cpl|pregao|contrat", texto):
            return "licitacao"
        if re.search(r"ouvidoria|\bsic\b|esic|e-sic|ouvidor", texto):
            return "ouvidoria"
        if re.search(r"gabinete|prefeito", texto):
            return "gabinete"
        if re.search(r"contato|atendimento|faleconosco|fale conosco|protocolo|prefeitura|\bpm[a-z]*\b", texto):
            return "atendimento"
        return "institucional"

    return _por_texto(local) if _por_texto(local) != "institucional" else _por_texto(titulo or "")


def emails_da_pagina(linhas: list[str], inicio: int = 0, fim: int | None = None, *, site: str, cidade: str,
                     nomes: Iterable[str] = (), recusas: Counter | None = None) -> list[tuple[str, int]]:
    """Os e-mails que podem virar porta nas linhas [inicio, fim), como (endereço, linha), sem repetir. O que o filtro
    recusa entra em `recusas` com o motivo."""
    recusas = recusas if recusas is not None else Counter()
    repetidos: dict[str, int] = {}
    nomes = list(nomes)
    for n in range(inicio, min(len(linhas), fim if fim is not None else len(linhas))):
        linha = linhas[n]
        brutos = [m.group(1) for m in re.finditer(r"\[\[mailto:([^\]]*)\]\]", linha)]
        brutos += [m.group(0) for m in EMAIL_NO_TEXTO.finditer(MARCA_DE_LINK.sub(" ", linha))]
        for bruto in brutos:
            for pedaco in re.split(r"[,;\s]+", bruto):
                if "@" not in pedaco:
                    continue
                pedaco = re.sub(r"(?i)^e-?mail:?(?=[a-z0-9._%+\-]{3,}@)", "", pedaco)  # "E-mail" colado no endereço
                email, motivo = filtrar_email(pedaco, site=site, cidade=cidade, nomes=nomes)
                if email and email not in repetidos:
                    repetidos[email] = n
                elif motivo and email is None:
                    recusas[f"email_{motivo}"] += 1
    return list(repetidos.items())


def whatsapp_do_link(href: str) -> str | None:
    """O número (DDD mais número, 10 ou 11 dígitos) de um link de WhatsApp, ou None quando o link não traz o número."""
    destino = urllib.parse.urlsplit(href)
    candidatos = [destino.path.rsplit("/", 1)[-1]]
    consulta = urllib.parse.parse_qs(destino.query)
    candidatos += consulta.get("phone", []) + consulta.get("telefone", [])
    for c in candidatos:
        digitos = re.sub(r"\D", "", c)
        if len(digitos) in (12, 13) and digitos.startswith("55"):
            digitos = digitos[2:]
        if len(digitos) == 11 and digitos[2] == "9":
            return digitos
        if len(digitos) == 10 and digitos[2] in "2345":
            return digitos
    return None


def horario_da_pagina(linhas: list[str]) -> str | None:
    """O horário de atendimento publicado: o valor depois de "Horário de atendimento" (na mesma linha ou na de baixo), e na
    falta dele a linha com faixa de horas e dia da semana. Devolve até 120 caracteres, sem o rótulo."""
    rotulos = [(0, r"hor[aá]rios? de atendimento"), (1, r"hor[aá]rios? de funcionamento|hor[aá]rios? de expediente"),
               (2, r"hor[aá]rios?|expediente|funcionamento|atendimento")]
    for _prioridade, padrao in rotulos:
        for n, linha in enumerate(linhas):
            t = limpa(linha)
            m = re.match(rf"(?i)^(?:{padrao})\s*(?:ao p[uú]blico)?\s*[:\-–]?\s*(.*)$", t)
            if not m:
                continue
            valor = m.group(1).strip()
            if not FAIXA_DE_HORA.search(valor) and n + 1 < len(linhas) and not valor:
                valor = limpa(linhas[n + 1])
            if FAIXA_DE_HORA.search(valor) and len(valor) <= 160:
                return valor[:120].strip(" .;")
    for linha in linhas:
        t = limpa(linha)
        if FAIXA_DE_HORA.search(t) and DIA_DA_SEMANA.search(t) and len(t) <= 100:
            return t[:120].strip(" .;")
    return None


# ---------------------------------------------------------------------------------------------------------------------
# 6. Páginas que exigem JavaScript, e a escolha dos links
# ---------------------------------------------------------------------------------------------------------------------

ROTULOS_DE_DETALHE = frozenset({
    "responsavel", "endereco / telefone", "horario de funcionamento", "e-mail", "email", "telefone", "endereco",
    "secretario", "titular", "horario de atendimento", "horario", "contato",
})
VARIAVEL_VAZIA = re.compile(r"(?:\b(?:pela|pelo|do|da|de|ao|à|a|o)|\(a\)|\(o\))\s+\.\s*$", re.IGNORECASE)
FIM_DE_UNIDADE = re.compile(
    r"(?i)\b(?:siga a prefeitura|siga nas redes|redes sociais|todos os direitos|copyright|desenvolvido por|"
    r"prefeitura municipal de .{3,40}\||lista de telefones|mapa do site)\b")


def construida_por_javascript(pagina: Pagina) -> bool:
    """A página só tem o esqueleto: rótulos de detalhe sem valor ("Responsável" seguido de "Endereço / Telefone"), frases
    com a variável vazia ("Hierarquia organizacional do(a) ."), ou uma casca de aplicação com quase nenhum texto."""
    base = [_base(limpa(linha)).rstrip(":").strip() for linha in pagina.linhas]
    vazios = sum(1 for k in range(len(base) - 1) if base[k] in ROTULOS_DE_DETALHE and base[k + 1] in ROTULOS_DE_DETALHE)
    sem_variavel = sum(1 for linha in pagina.linhas if len(linha) < 90 and VARIAVEL_VAZIA.search(limpa(linha)))
    if vazios >= 2 or sem_variavel >= 2:
        return True
    if pagina.texto_visivel < 600 and (pagina.casca_de_aplicacao or pagina.aviso_de_javascript):
        return True
    return pagina.texto_visivel < 120


def _sem_fragmento(url: str) -> str:
    partes = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((partes.scheme, partes.netloc.lower(), partes.path.rstrip("/") or "/", partes.query, ""))


NAO_SEGUIR = re.compile(
    r"noticia|news|licitac|edital|\.pdf|\.docx?|\.xlsx?|\.zip|facebook\.|instagram\.|youtube\.|twitter\.|wp-content/uploads|"
    r"diario-?oficial|mailto:|tel:|whatsapp|/feed|/tag/|/category/|/page/\d|login|webmail", re.IGNORECASE)
PRIORIDADE_DAS_SUBPAGINAS = (
    r"compras|licita|suprimento|contrato", r"administra|governo|gabinete", r"fazenda|financ|planeja|tribut", r"saude",
    r"educa", r"obras|urbano|infra", r"assist|social", r"agricult|ambiente|desenvolv", r"cultura|turismo|esporte",
)


def pontuar_link_de_secretarias(href: str, texto: str) -> int:
    t = _base(texto)
    h = _base(urllib.parse.urlsplit(href).path)
    if NAO_SEGUIR.search(href) or NAO_SEGUIR.search(t):
        return 0
    if re.match(r"^secretarias?( municipais?)?( e (departamentos|setores))?$", t) or re.search(r"/secretarias?/?$", h):
        return 10
    if re.search(r"estrutura (administrativa|organizacional)|organograma", t) or re.search(r"estrutura-?(administrativa|organizacional)|organograma", h):
        return 8
    if re.search(r"secretarios|secretarias", t) or re.search(r"secretarias|secretarios", h):
        return 7
    if re.match(r"^(governo|administracao|a prefeitura|prefeitura)$", t) and re.search(r"governo|administracao|prefeitura", h):
        return 5
    return 0


def pontuar_link_de_contato(href: str, texto: str) -> int:
    t = _base(texto)
    h = _base(urllib.parse.urlsplit(href).path)
    if NAO_SEGUIR.search(href):
        return 0
    if re.match(r"^(contato|contatos|fale conosco|fale com a prefeitura|fale com o prefeito)$", t) or re.search(r"/(contato|contatos|fale-?conosco|fale-com-a-prefeitura)/?$", h):
        return 10
    if re.search(r"uteis|util\b|lista de telefones", t) or re.search(r"uteis|telefones-?uteis", h):
        return 0  # "Telefones Úteis" lista Polícia, Câmara, Correios e Copasa: o telefone dela não é o da prefeitura
    if re.search(r"atendimento|fale conosco|fale com", t) and len(t.split()) <= 4:
        return 6  # só o texto curto de menu: a notícia "amplia atendimento pediátrico" não é a página de contato
    return 0


def melhores_links(pagina: Pagina, pontuar: Callable[[str, str], int], site: str, quantos: int,
                   visitados: set[str]) -> list[str]:
    """Os links do mesmo site com maior pontuação, sem repetir endereço e sem os já visitados."""
    base = chave_do_site(site)
    candidatos: dict[str, int] = {}
    for href, texto in pagina.links:
        chave = chave_do_site(href)
        if not (chave == base or chave.endswith("." + base) or base.endswith("." + chave)):
            continue
        ponto = pontuar(href, texto)
        url = _sem_fragmento(href)
        if ponto and url not in visitados and ponto > candidatos.get(url, 0):
            candidatos[url] = ponto
    ordem = sorted(candidatos, key=lambda u: -candidatos[u])
    return ordem[:quantos]


def links_de_subpaginas(pagina: Pagina, site: str, visitados: set[str], quantos: int = SUBPAGINAS) -> list[str]:
    """Os links da página de secretarias que levam à página de uma secretaria (o texto é um título de secretaria), as de
    compras, administração e fazenda primeiro."""
    base = chave_do_site(site)
    candidatos: list[tuple[int, int, str]] = []
    repetidos: set[str] = set()
    for ordem, (href, texto) in enumerate(pagina.links):
        chave = chave_do_site(href)
        if not (chave == base or chave.endswith("." + base) or base.endswith("." + chave)):
            continue
        url = _sem_fragmento(href)
        if url in visitados or url in repetidos or NAO_SEGUIR.search(href) or not eh_titulo_de_pasta(texto):
            continue
        repetidos.add(url)
        prioridade = next((k for k, p in enumerate(PRIORIDADE_DAS_SUBPAGINAS) if re.search(p, _base(texto))),
                          len(PRIORIDADE_DAS_SUBPAGINAS))
        candidatos.append((prioridade, ordem, url))
    return [u for _p, _o, u in sorted(candidatos)[:quantos]]


# ---------------------------------------------------------------------------------------------------------------------
# 7. O site inteiro
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class PortaLida:
    canal: str  # email, telefone, whatsapp ou formulario
    endereco: str
    setor: str | None
    url: str  # a página onde o dado estava
    dono: int | None = None  # None é o órgão, e um número é a posição da pessoa em Leitura.pessoas


@dataclass
class Leitura:
    cidade: str
    estado: str = "nao_abriu"  # ok, bloqueado ou nao_abriu
    motivo: str | None = None  # o código do bloqueio (403), ou o motivo de nenhum padrão ter aberto
    padrao: int | None = None
    site: str | None = None
    tentativas: dict[int, str] = field(default_factory=dict)  # padrão: o que deu errado nele
    paginas: int = 0
    pessoas: list[Titular] = field(default_factory=list)
    portas: list[PortaLida] = field(default_factory=list)
    horario: str | None = None
    horario_url: str | None = None
    precisaria_navegador: bool = False
    bloqueio_no_meio: str | None = None
    janela_modelo: str | None = None  # o trecho de até 2 KB da página que a regra não leu
    url_da_janela: str | None = None
    descartes: Counter = field(default_factory=Counter)


def parece_da_prefeitura(pagina: Pagina, cidade: str) -> bool:
    """A página fala da cidade e da prefeitura: o nome da cidade e a palavra prefeitura ou município no título ou no começo
    do texto. Isso derruba o domínio parado, o homônimo e a loja que tem o nome da cidade."""
    cabeca = comum.sem_acento(pagina.titulo + " " + " ".join(pagina.linhas)[:4000])
    return comum.sem_acento(cidade) in cabeca and bool(re.search(r"PREFEITURA|MUNICIP|PAÇO MUNICIPAL|PACO MUNICIPAL", cabeca))


def _origem(url: str) -> str:
    partes = urllib.parse.urlsplit(url)
    return f"{partes.scheme}://{partes.netloc.lower()}{partes.path or '/'}"


def _janela_do_modelo(pagina: Pagina) -> str:
    """Até 2 KB da página, com um quarto antes da primeira linha de cargo ou de título e o resto depois, e o telefone e o
    CPF trocados por marcas (o trecho sai da máquina)."""
    linhas = [limpa(linha) for linha in pagina.linhas]
    alvo = next((n for n, linha in enumerate(linhas) if re.search(r"(?i)\bsecret[aá]ri[oa]\b.*|respons[aá]vel|titular|gestor", linha)
                 and not eh_titulo_de_pasta(linha)), None)
    if alvo is None:
        alvo = next((n for n, linha in enumerate(linhas) if eh_titulo_de_pasta(linha)), 0)
    antes = "\n".join(linhas[max(0, alvo - 8):alvo])
    depois = "\n".join(linhas[alvo:alvo + 60])
    corte_antes = antes.encode("utf-8")[-(JANELA_BYTES // 4):].decode("utf-8", errors="ignore")
    corte_depois = depois.encode("utf-8")[:JANELA_BYTES - len(corte_antes.encode("utf-8")) - 1].decode("utf-8", errors="ignore")
    return mascarar(f"{corte_antes}\n{corte_depois}".strip())


CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
TELEFONE_NO_TRECHO = re.compile(r"\(?\b0?\d{2}\)?[\s.-]*9?\d{4}[\s.-]?\d{4}\b")


def mascarar(texto: str) -> str:
    """Troca CPF e telefone por marcas antes de o trecho sair da máquina."""
    return TELEFONE_NO_TRECHO.sub("[TELEFONE]", CPF.sub("[CPF]", texto))


def setor_da_pasta(pasta: str | None) -> str:
    texto = _base(pasta or "")
    if re.search(r"licit|compras|suprimento|contrato", texto):
        return "licitacao"
    if "ouvidoria" in texto:
        return "ouvidoria"
    if re.search(r"gabinete|governo", texto):
        return "gabinete"
    return "institucional"


TERCEIRO_NA_LINHA = re.compile(
    r"\b(?:policia|bombeiros?|samu|camara municipal|camara de vereadores|cartorio|correios?|copasa|cemig|banco|"
    r"caixa economica|cooperativa|escola|colegio|creche|hospital|delegacia|forum|sindicato|rodoviaria|aeroporto|"
    r"viacao|igreja|emater|faculdade|universidade|estadual|federal|detran|inss|siat|conselho tutelar|taxi|farmacia|"
    r"supermercado|radio|hotel|pousada|presidio|cadeia|funerari[ao]|empresas? de)\b")
CARGO_NO_INICIO = re.compile(
    r"^(?:secretari|assessor|coordenador|diretor|chefe|procurador|controlador|ouvidor|responsavel|gerente|supervisor|"
    r"presidente|fiscal|tesoureir|contador|vice|prefeit[oa]\b)")


def telefone_nao_e_do_orgao(linhas: list[str], n: int) -> str | None:
    """O motivo de o telefone da linha n não ser o da prefeitura, ou None. O motivo é um terceiro (Polícia, Câmara, Correios,
    Copasa, escola, estadual...) na linha ou nas duas de cima, ou uma pessoa ou um cargo na linha de cima: o número que
    vem logo abaixo de "Assessor Jurídico" é dele e não da central. A palavra "prefeitura" na linha ou antes dela anula o
    terceiro (o cabeçalho "Prefeitura Municipal de X" vale)."""
    for k in range(n, max(-1, n - 3), -1):
        b = _base(limpa(linhas[k]))
        if "prefeitura" in b:
            break
        if TERCEIRO_NA_LINHA.search(b):
            return "telefone_de_terceiro"
    if n > 0:
        anterior = limpa(linhas[n - 1])
        # "Secretaria de Educação" (sem acento) é a unidade e "Secretária" é o cargo: o número abaixo da unidade é dela
        unidade = bool(re.match(r"(?:Secretaria|SECRETARIA|Departamento|DEPARTAMENTO|Setor|Diretoria|Coordenadoria|Procuradoria|"
                                r"Controladoria|Ouvidoria)\b", anterior)) and eh_titulo_de_pasta(anterior)
        if anterior and not unidade and not MARCA_DE_LINK.search(anterior) and not re.search(r"\d{4}", anterior) and (
                nome_valido(anterior) or CARGO_NO_INICIO.match(_base(anterior))):
            return "telefone_de_pessoa_ou_cargo"
    return None


def unidade_do_telefone(linhas: list[str], n: int) -> str | None:
    """O título da secretaria ou do setor a que o telefone da linha n pertence, ou None. Vale o título que vem antes do
    número na mesma linha ("Secretaria de Saúde(33) 3351-1666") e o da linha de cima ("Secretaria da Cultura" e, embaixo,
    "(37) 3272-1504", a lista de "Fones úteis" dos portais). O título da própria prefeitura e o do gabinete do prefeito
    são o órgão e não contam."""
    atual = limpa(MARCA_DE_LINK.sub(" ", linhas[n]))
    achado = TELEFONE.search(atual)
    candidatos = []
    if achado and achado.start() > 0:
        candidatos.append(atual[:achado.start()].strip(" :-–|/"))
    if n > 0:
        candidatos.append(limpa(linhas[n - 1]))
    for candidato in candidatos:
        if candidato and eh_titulo_de_pasta(candidato):
            base = _base(candidato)
            if "prefeitura" in base or "gabinete" in base or "atendimento" in base:
                return None
            return limpar_pasta(candidato)
    return None


def mesma_pasta(a: str | None, b: str | None) -> bool:
    """Os dois nomes de pasta ("Cultura" e "Cultura e Turismo") falam da mesma secretaria."""
    if not a or not b:
        return False
    x, y = comum.sem_acento(a).lower().strip(), comum.sem_acento(b).lower().strip()
    return x == y or (len(x) >= 4 and len(y) >= 4 and (x in y or y in x))


def email_de_outra_pessoa(email: str, nome: str) -> bool:
    """O endereço tem a forma "nome.sobrenome" e nenhuma das duas partes é do titular: é a caixa de outro servidor, que a
    página só deixou perto da secretaria. "nadia.ferraz@" não é da Renata, "juliana.prado@" é da Juliana Prado."""
    pedacos = [p for p in re.split(r"[._\-]+", _minusculo(email.split("@", 1)[0])) if p]
    if len(pedacos) != 2 or any(len(p) < 3 or not p.isalpha() for p in pedacos):
        return False
    if any(_tem_sinal_de_setor(p) for p in pedacos):
        return False
    palavras = [w for w in _palavras_de_nome([nome]) if len(w) >= 3]
    return not any(p.startswith(w) or w.startswith(p) for p in pedacos for w in palavras)


def _contatos_da_unidade(titular: Titular, linhas: list[str], limites: list[int], ddd: str | None, *, site: str,
                         cidade: str, url: str, descartes: Counter) -> None:
    """Preenche telefones e e-mails do titular com os da unidade dele: das linhas do título (ou do nome) até o próximo
    título, no máximo 10 linhas depois do nome e antes de qualquer rodapé."""
    inicio = titular.linha
    if titular.titulo is not None and 0 <= titular.titulo < titular.linha:
        inicio = titular.titulo
    fim = min([b for b in limites if b > titular.linha] + [titular.linha + 11])
    fim = min(fim, titular.linha + 11, len(linhas))  # o último titular da página não tem 10 linhas depois
    for n in range(titular.linha, fim):
        if FIM_DE_UNIDADE.search(linhas[n]) or limpa(linhas[n]) in ("×", "✕", "✖"):
            fim = n
            break
    fixos = [t for t in telefones_da_pagina(linhas, inicio, fim, ddd, descartes)]
    for t in fixos:
        if t.tipo == "celular":
            descartes["telefone_celular"] += 1
        else:
            titular.telefones.append(t.numero)
    for email, _n in emails_da_pagina(linhas, inicio, fim, site=site, cidade=cidade, nomes=[titular.nome],
                                      recusas=descartes):
        if email_de_outra_pessoa(email, titular.nome):
            descartes["email_de_outra_pessoa"] += 1
            continue
        titular.emails.append(email)
    titular.telefones = titular.telefones[:2]
    titular.emails = titular.emails[:2]
    titular.url = url


def ler_site(rede: Rede, cidade: str, *, subpaginas: int = SUBPAGINAS, paginas_max: int = PAGINAS_POR_SITE) -> Leitura:
    """Abre o site da prefeitura pelos sete padrões e lê a página inicial, as de secretarias e de contato e as subpáginas
    de secretaria. Nunca levanta erro de rede: o motivo fica em `estado` e `motivo`. Não chama o modelo, só guarda o
    trecho da página que a regra não leu em `janela_modelo`."""
    leitura = Leitura(cidade=cidade)
    visitados: set[str] = set()
    pagina_inicial: Pagina | None = None

    def baixar(url: str) -> Pagina | None:
        if leitura.paginas >= paginas_max or leitura.bloqueio_no_meio:
            return None
        visitados.add(_sem_fragmento(url))
        try:
            resposta = rede.pedir(url)
        except Bloqueado as erro:
            leitura.bloqueio_no_meio = erro.codigo
            return None
        except FalhaDeRede as erro:
            leitura.descartes[f"pagina_{erro.tipo}"] += 1
            return None
        leitura.paginas += 1
        tipo = resposta.cabecalhos.get("content-type", "").lower()
        if resposta.status != 200 or not resposta.corpo or (tipo and "html" not in tipo and "xml" not in tipo):
            leitura.descartes[f"pagina_http_{resposta.status}"] += 1
            return None
        visitados.add(_sem_fragmento(resposta.url))
        return ler_pagina(resposta.url, decodificar(resposta.corpo, resposta.cabecalhos))

    # 1- os sete padrões, em ordem, parando no primeiro que abre uma página da prefeitura
    for numero, url in padroes(cidade):
        tentativas = [url] + ([url.replace("https://", "http://", 1)] if url.startswith("https://") else [])
        for k, endereco in enumerate(tentativas):
            try:
                resposta = rede.pedir(endereco)
            except Bloqueado as erro:
                leitura.estado, leitura.motivo, leitura.padrao = "bloqueado", erro.codigo, numero
                leitura.tentativas[numero] = f"bloqueado_{erro.codigo}"
                return leitura
            except FalhaDeRede as erro:
                leitura.tentativas[numero] = erro.tipo
                if erro.tipo == "tls" and k == 0:
                    continue  # certificado vencido ou errado: a versão http do mesmo endereço ainda é a mesma página
                break
            leitura.paginas += 1
            tipo = resposta.cabecalhos.get("content-type", "").lower()
            if resposta.status != 200 or not resposta.corpo or (tipo and "html" not in tipo):
                leitura.tentativas[numero] = f"http_{resposta.status}"
                break
            candidata = ler_pagina(resposta.url, decodificar(resposta.corpo, resposta.cabecalhos))
            if not parece_da_prefeitura(candidata, cidade):
                leitura.tentativas[numero] = "outro_site" if candidata.texto_visivel > 200 else "pagina_vazia"
                if candidata.texto_visivel <= 200 and (candidata.casca_de_aplicacao or candidata.aviso_de_javascript):
                    leitura.tentativas[numero] = "casca_de_javascript"
                break
            pagina_inicial = candidata
            leitura.padrao, leitura.site = numero, _origem(resposta.url)
            visitados.add(_sem_fragmento(resposta.url))
            break
        if pagina_inicial is not None:
            break
    if pagina_inicial is None:
        motivos = Counter(leitura.tentativas.values())
        leitura.motivo = motivos.most_common(1)[0][0] if motivos else "sem_resposta"
        return leitura
    leitura.estado = "ok"
    site = leitura.site or pagina_inicial.url
    paginas_lidas: list[Pagina] = [pagina_inicial]
    if construida_por_javascript(pagina_inicial):
        leitura.precisaria_navegador = True

    # 2- as páginas de secretarias e de contato, achadas pelos links da página inicial
    secretarias: list[Pagina] = []
    for url in melhores_links(pagina_inicial, pontuar_link_de_secretarias, site, 2, visitados):
        pagina = baixar(url)
        if pagina is not None:
            secretarias.append(pagina)
            paginas_lidas.append(pagina)
    contatos: list[Pagina] = []
    for url in melhores_links(pagina_inicial, pontuar_link_de_contato, site, 2, visitados):
        pagina = baixar(url)
        if pagina is not None:
            contatos.append(pagina)
            paginas_lidas.append(pagina)
    if not secretarias:
        leitura.descartes["sem_pagina_de_secretarias"] += 1

    # 3- o titular de cada secretaria, e se o índice não traz os nomes, as subpáginas
    ddd = ddd_do_site(paginas_lidas)
    pessoas: list[Titular] = []
    repetidas: list[Titular] = []  # a mesma pessoa lida de novo em outra página: não grava, mas conta na repetição do telefone
    nomes_vistos: set[tuple[str, str]] = set()

    def juntar(achados: list[Titular], pagina: Pagina, subpagina: bool = False) -> None:
        titulos = _titulos(pagina.linhas)
        inicios = sorted(set(titulos) | {a.titulo for a in achados if a.titulo is not None and a.titulo >= 0}
                         | {a.linha for a in achados})
        for a in achados:
            chave = (comum.sem_acento(a.nome), comum.sem_acento(a.pasta or ""))
            if chave in nomes_vistos:
                continue
            if a.pasta and any(nome == chave[0] and mesma_pasta(pasta, a.pasta) for nome, pasta in nomes_vistos):
                leitura.descartes["mesma_pessoa_na_mesma_pasta"] += 1  # a mesma secretária em outra página, com a pasta escrita de outro jeito
                _contatos_da_unidade(a, pagina.linhas, inicios, ddd, site=site, cidade=cidade, url=pagina.url,
                                     descartes=Counter())
                repetidas.append(a)
                continue
            if subpagina and not a.pasta:
                primeiro = re.split(r"\s+[-–|]\s+", pagina.titulo)[0].strip()
                if primeiro and eh_titulo_de_pasta(primeiro):
                    a.pasta = limpar_pasta(primeiro)
            nomes_vistos.add(chave)
            _contatos_da_unidade(a, pagina.linhas, inicios, ddd, site=site, cidade=cidade, url=pagina.url,
                                 descartes=leitura.descartes)
            pessoas.append(a)

    for pagina in secretarias:
        juntar(ler_titulares(pagina.linhas, cidade, leitura.descartes), pagina)
        if construida_por_javascript(pagina):
            leitura.precisaria_navegador = True
    titulos_com_link = sum(1 for _h, texto in (secretarias[0].links if secretarias else []) if eh_titulo_de_pasta(texto))
    if secretarias and len(pessoas) < max(2, titulos_com_link // 2):
        lidas_com_nome = 0
        for url in links_de_subpaginas(secretarias[0], site, visitados, subpaginas):
            pagina = baixar(url)
            if pagina is None:
                continue
            paginas_lidas.append(pagina)
            achados = ler_titulares(pagina.linhas, cidade, leitura.descartes)
            if achados:
                lidas_com_nome += 1
            juntar(achados, pagina, subpagina=True)
            if construida_por_javascript(pagina):
                leitura.precisaria_navegador = True
                leitura.descartes["subpagina_com_javascript"] += 1
            elif not achados:
                leitura.descartes["subpagina_sem_nome"] += 1
        if not pessoas and not leitura.precisaria_navegador:
            for pagina in secretarias + [p for p in paginas_lidas if p not in secretarias and p is not pagina_inicial]:
                if len(_titulos(pagina.linhas)) >= 2 or any(re.search(r"(?i)secret[aá]ri[oa]\s*:|respons[aá]vel", linha)
                                                              for linha in pagina.linhas):
                    if not any(nome_valido(linha, cidade) for linha in pagina.linhas):
                        leitura.descartes["pagina_sem_nome_de_pessoa"] += 1  # menu e lei: o modelo não tem o que ler
                        continue
                    leitura.janela_modelo, leitura.url_da_janela = _janela_do_modelo(pagina), pagina.url
                    break
    # O número ou o e-mail que 3 secretarias ou mais repetem é o do órgão (a central, "pmsce@"), e não o de cada uma.
    fones_repetidos = [t for t, n in Counter(
        t for p in pessoas + repetidas for t in dict.fromkeys(p.telefones)).most_common() if n >= 3]
    emails_repetidos = [e for e, n in Counter(
        e for p in pessoas + repetidas for e in dict.fromkeys(p.emails)).most_common() if n >= 3]
    for p in pessoas:
        p.telefones = [t for t in p.telefones if t not in fones_repetidos]
        p.emails = [e for e in p.emails if e not in emails_repetidos]
    leitura.descartes["telefone_repetido_virou_do_orgao"] += len(fones_repetidos)
    leitura.descartes["email_repetido_virou_do_orgao"] += len(emails_repetidos)
    leitura.pessoas = pessoas
    unidades_com_email = {e for p in pessoas for e in p.emails}
    unidades_com_fone = {t for p in pessoas for t in p.telefones}

    # 4- os contatos do órgão: telefone, e-mail, WhatsApp, formulário e horário da página inicial e das de contato
    fonte_geral = contatos + [pagina_inicial]
    nomes_das_pessoas = [p.nome for p in pessoas]
    telefones_gerais: list[tuple[Telefone, str, str]] = [
        (Telefone(t, "fixo"), "atendimento", pessoas[0].url) for t in fones_repetidos[:2]]
    emails_gerais: list[tuple[str, int, str]] = [
        (e, 0, pessoas[0].url) for e in emails_repetidos[:2]]
    telefones_de_unidade: list[tuple[Telefone, str, str]] = []
    for pagina in fonte_geral:
        for t in telefones_da_pagina(pagina.linhas, 0, None, ddd, leitura.descartes):
            if t.tipo == "celular":
                leitura.descartes["telefone_celular"] += 1
            elif (motivo := telefone_nao_e_do_orgao(pagina.linhas, t.linha)):
                leitura.descartes[motivo] += 1
            elif t.numero in unidades_com_fone or t.numero in {x[0].numero for x in telefones_gerais}:
                continue
            elif (unidade := unidade_do_telefone(pagina.linhas, t.linha)) is not None:
                telefones_de_unidade.append((t, unidade, pagina.url))
            else:
                telefones_gerais.append((t, setor_do_email("", pagina.linhas[t.linha]), pagina.url))
        for email, n in emails_da_pagina(pagina.linhas, site=site, cidade=cidade, nomes=nomes_das_pessoas,
                                         recusas=leitura.descartes):
            if email not in unidades_com_email and email not in {x[0] for x in emails_gerais}:
                emails_gerais.append((email, n, pagina.url))
    # O número que "Fones úteis" põe sob o título de uma secretaria é dela: vai para a ficha do titular quando o leitor achou
    # um, e para o órgão (setor institucional) quando não achou. O que três unidades repetem é a central, e não de cada uma.
    unidades_por_numero: dict[str, set[str]] = {}
    for t, unidade, _url in telefones_de_unidade:
        unidades_por_numero.setdefault(t.numero, set()).add(comum.sem_acento(unidade).lower())
    for t, unidade, url in telefones_de_unidade:
        if t.numero in unidades_com_fone or t.numero in {x[0].numero for x in telefones_gerais}:
            continue
        dono = next((p for p in pessoas if mesma_pasta(p.pasta, unidade)), None)
        if len(unidades_por_numero[t.numero]) >= 3:
            telefones_gerais.append((t, "institucional", url))
        elif dono is not None and len(dono.telefones) < 3:
            dono.telefones.append(t.numero)
            unidades_com_fone.add(t.numero)
            leitura.descartes["telefone_da_unidade_ligado_ao_titular"] += 1
        else:
            telefones_gerais.append((t, "da_unidade", url))
    centrais = [x for x in telefones_gerais if x[1] != "da_unidade"][:3]
    das_unidades = [x for x in telefones_gerais if x[1] == "da_unidade"][:6]
    for t, setor, url in centrais + das_unidades:
        if setor == "da_unidade":
            setor = "institucional"  # o telefone de uma secretaria sem titular achado: do órgão, e não a central
        elif setor == "institucional":
            setor = "atendimento"
        leitura.portas.append(PortaLida("telefone", t.numero, setor, url))

    for email, _n, url in emails_gerais[:6]:
        leitura.portas.append(PortaLida("email", email, setor_do_email(email.split("@", 1)[0]), url))
    for i, p in enumerate(pessoas):
        for numero in p.telefones:
            leitura.portas.append(PortaLida("telefone", numero, setor_da_pasta(p.pasta), p.url, i))
        for email in p.emails:
            leitura.portas.append(PortaLida("email", email, setor_do_email(email.split("@", 1)[0], p.pasta), p.url, i))
    _whatsapp(rede, fonte_geral, leitura)
    _formulario(contatos + [pagina_inicial], leitura)
    for pagina in contatos + [pagina_inicial]:
        horario = horario_da_pagina(pagina.linhas)
        if horario:
            leitura.horario, leitura.horario_url = horario, pagina.url
            break
    return leitura


def _whatsapp(rede: Rede, paginas: list[Pagina], leitura: Leitura) -> None:
    """O WhatsApp que o site publica: o link wa.me ou api.whatsapp.com da página, ou o link de texto "WhatsApp" que redireciona
    (o destino sai do cabeçalho Location, sem seguir o redirecionamento). Fica de fora o número perto do nome de uma
    pessoa e o link sem número."""
    repetidos: set[str] = set()
    consultas = 0
    for pagina in paginas:
        candidatos: list[tuple[str, int | None]] = []
        for n, linha in enumerate(pagina.linhas):
            for m in re.finditer(r"\[\[wa:([^\]]*)\]\]", linha):
                candidatos.append((m.group(1), n))
        for href, texto in pagina.links:
            if re.search(r"(?i)whats", _base(texto) + " " + _base(href)) and not PADRAO_WHATSAPP.match(href):
                candidatos.append((href, None))
        for href, n in candidatos:
            numero = whatsapp_do_link(href)
            if numero is None and consultas < 2 and not PADRAO_WHATSAPP.match(href) \
                    and chave_do_site(href) == chave_do_site(leitura.site or ""):
                consultas += 1
                destino = rede.location(href)
                numero = whatsapp_do_link(destino) if destino else None
                if numero is None:
                    leitura.descartes["whatsapp_sem_numero"] += 1
                    continue
            elif numero is None:
                leitura.descartes["whatsapp_sem_numero"] += 1
                continue
            if numero in repetidos:
                continue
            vizinhas = pagina.linhas[max(0, (n or 0) - 1):(n or 0) + 2] if n is not None else []
            if any(nome_valido(re.sub(r"(?i)whats\w*|zap|prefeitura|atendimento|ouvidoria|contato", " ", limpa(v)),
                               leitura.cidade) for v in vizinhas):
                leitura.descartes["whatsapp_perto_de_nome"] += 1
                continue
            repetidos.add(numero)
            leitura.portas.append(PortaLida("whatsapp", numero, "atendimento", pagina.url))


def _formulario(paginas: list[Pagina], leitura: Leitura) -> None:
    """A página com formulário de mensagem (textarea e ao menos dois campos, sem senha) vira a porta formulario."""
    for pagina in paginas:
        for form in pagina.formularios:
            if form.textareas >= 1 and form.campos >= 2 and not form.senha:
                setor = "ouvidoria" if re.search(r"(?i)ouvidoria|esic|e-sic", pagina.url + pagina.titulo) else "atendimento"
                leitura.portas.append(PortaLida("formulario", pagina.url, setor, pagina.url))
                return


# ---------------------------------------------------------------------------------------------------------------------
# 8. A página que a regra não leu vai ao Haiku 5.5
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class UsoModelo:
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    puladas: dict[str, int] = field(default_factory=dict)
    falhas_seguidas: int = 0
    desligado: str | None = None  # o motivo, quando um erro da API desliga o modelo até o fim da rodada

    @property
    def custo_usd(self) -> float:
        return round((self.tokens_entrada * PRECO_ENTRADA_USD_MTOK + self.tokens_saida * PRECO_SAIDA_USD_MTOK) / 1e6, 6)

    def pular(self, motivo: str) -> None:
        self.puladas[motivo] = self.puladas.get(motivo, 0) + 1


# O erro da API que se repetiria em toda página (pedido inválido, chave recusada, sem crédito, sem permissão, modelo
# que não existe) desliga o modelo até o fim da rodada, e três falhas seguidas de outro tipo (429, 5xx, rede) também.
HTTP_DESLIGA_O_MODELO = frozenset({400, 401, 402, 403, 404})
FALHAS_PARA_DESLIGAR = 3


def _erros_da_api() -> tuple[type[BaseException], ...]:
    """As classes de erro do SDK: APIStatusError (a API respondeu 4xx ou 5xx) e APIConnectionError (a rede caiu antes
    da resposta, tempo esgotado incluído). Sem o SDK instalado, nenhuma."""
    try:
        import anthropic
    except ImportError:
        return ()
    return anthropic.APIStatusError, anthropic.APIConnectionError


def _cliente_anthropic(chave: str):
    import anthropic  # o SDK só é preciso quando a chave existe

    return anthropic.Anthropic(api_key=chave)


def titulares_pelo_modelo(
    janela: str,
    cidade: str,
    instancia: str,
    variavel: str,
    *,
    uso: UsoModelo | None = None,
    leitor_keychain: Callable[[str, str], str | None] | None = None,
    fabrica_cliente: Callable[[str], Any] = _cliente_anthropic,
    portao: Callable[[str], tuple[bool, str]] = limite.pode_chamar_modelo,
    erros_api: Callable[[], tuple[type[BaseException], ...]] = _erros_da_api,
) -> list[Titular]:
    """Manda o trecho ao Haiku 5.5 e devolve os titulares que ele achou e que estão escritos no trecho.

    A chave vem de contato/segredos.py (variável de ambiente, depois o Keychain). Sem chave, sem o SDK anthropic ou com o
    gestor de limite fechado, a chamada é pulada com aviso no log, conta em `uso.puladas` e a lista sai vazia. O valor da
    chave nunca é impresso. O erro da API que sobra das novas tentativas do SDK não derruba a rodada: 400 a 404 ou três
    falhas seguidas desligam o modelo até o fim dela. O nome que o modelo devolve só vale se está escrito no trecho e
    passa por nome_valido, e é isso que impede o modelo de inventar pessoa."""
    uso = uso if uso is not None else UsoModelo()
    if uso.desligado:
        uso.pular("desligado")
        return []
    try:
        chave = segredos.ler(instancia, variavel, SEGREDO, leitor_keychain=leitor_keychain)
    except segredos.SegredoAusente:
        LOG.warning("modelo pulado: a chave %r da instancia %s nao existe (defina %s ou grave no Keychain)",
                    SEGREDO, instancia, variavel)
        uso.pular("sem_chave")
        return []
    pode, motivo = portao(f"portal_prefeitura.{instancia}")
    if not pode:
        LOG.warning("modelo pulado pelo gestor de limite: %s", motivo)
        uso.pular("limite")
        return []
    try:
        cliente = fabrica_cliente(chave)
    except ImportError:
        LOG.warning("modelo pulado: o pacote anthropic nao esta instalado")
        uso.pular("sem_sdk")
        return []
    try:
        resposta = cliente.messages.create(
            model=MODELO,
            max_tokens=800,
            thinking={"type": "disabled"},
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_MODELO}},
            system=INSTRUCAO_MODELO,
            messages=[{"role": "user", "content": f"<cidade>{cidade}</cidade>\n<trecho>\n{janela}\n</trecho>"}],
        )
    except erros_api() as erro:
        status = getattr(erro, "status_code", None)
        uso.falhas_seguidas += 1
        uso.pular(f"erro_http_{status}" if status else "erro_conexao")
        LOG.warning("modelo: a chamada caiu com %s%s depois das novas tentativas do SDK", type(erro).__name__,
                    f" (HTTP {status})" if status else "")
        if status in HTTP_DESLIGA_O_MODELO:
            uso.desligado = f"HTTP {status}"
        elif uso.falhas_seguidas >= FALHAS_PARA_DESLIGAR:
            uso.desligado = f"{uso.falhas_seguidas} falhas seguidas"
        if uso.desligado:
            LOG.warning("modelo desligado ate o fim da rodada (%s)", uso.desligado)
        return []
    uso.falhas_seguidas = 0
    uso.chamadas += 1
    uso.tokens_entrada += int(getattr(resposta.usage, "input_tokens", 0) or 0)
    uso.tokens_saida += int(getattr(resposta.usage, "output_tokens", 0) or 0)
    if getattr(resposta, "stop_reason", None) == "refusal":
        LOG.warning("o modelo recusou o trecho")
        return []
    texto = next((b.text for b in resposta.content if getattr(b, "type", "") == "text"), "")
    try:
        lista = json.loads(texto).get("pessoas") or []
    except (ValueError, AttributeError):
        LOG.warning("o modelo devolveu algo que nao e o JSON pedido")
        return []
    comparavel = comum.sem_acento(janela)
    achados: list[Titular] = []
    for item in lista:
        nome = nome_valido(str(item.get("nome") or ""), cidade)
        cargo = " ".join(str(item.get("cargo") or "").split()) or None
        pasta = " ".join(str(item.get("pasta") or "").split())
        if not nome or comum.sem_acento(nome) not in comparavel:
            continue
        if cargo and re.match(r"(?i)^(?:vice-)?prefeit", cargo):
            continue
        achados.append(Titular(nome, cargo, limpar_pasta(pasta) if pasta else None, "modelo", -1, None,
                               papel_do_cargo(cargo or "", pasta)))
    return achados


# ---------------------------------------------------------------------------------------------------------------------
# 9. Banco: orgao.site, orgao.horario_atendimento, pessoa e porta
# ---------------------------------------------------------------------------------------------------------------------


def prefeituras(con: db.Conexao, uf: str) -> dict[str, tuple[str, str, str | None]]:
    """{cnpj: (cidade, ibge, site já lido)} das prefeituras do banco na UF."""
    return {
        linha[0]: (linha[1], linha[2], linha[3])
        for linha in con.execute(
            "SELECT o.cnpj, m.nome, m.ibge, o.site FROM orgao o JOIN municipio m ON m.ibge = o.ibge "
            "WHERE o.tipo = 'prefeitura' AND m.uf = %s ORDER BY o.cnpj",
            (uf,),
        )
    }


def bloqueado_antes(con: db.Conexao, cnpj: str) -> str | None:
    """"AAAA-MM-DD código" quando um site já bloqueou o leitor numa rodada anterior. O job não tenta de novo."""
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (f"portal_prefeitura.bloqueado.{cnpj}",)).fetchone()
    return linha[0] if linha else None


def gravar_bloqueio(con: db.Conexao, cnpj: str, codigo: str) -> None:
    with db.escrever(con):
        con.execute(
            "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
            (f"portal_prefeitura.bloqueado.{cnpj}", f"{comum.hoje()} {codigo}"),
        )


def _porta_do_orgao(con: db.Conexao, cnpj: str, p: PortaLida, agora: str, contagem: Counter) -> None:
    existente = con.execute(
        "SELECT id, origem, setor FROM forma_de_contato WHERE cnpj_orgao = %s AND canal = %s AND endereco = %s",
        (cnpj, p.canal, p.endereco),
    ).fetchone()
    if existente is None:
        con.execute(
            "INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (cnpj, p.canal, p.endereco, p.setor, ORIGEM, p.url, agora),
        )
        contagem[f"portas_{p.canal}"] += 1
    elif existente[1] == ORIGEM:
        con.execute("UPDATE forma_de_contato SET setor = %s, fonte_url = %s, lido_em = %s WHERE id = %s", (p.setor, p.url, agora, existente[0]))
        contagem[f"portas_{p.canal}"] += 1
    else:
        if existente[2] is None and p.setor:
            con.execute("UPDATE forma_de_contato SET setor = %s WHERE id = %s", (p.setor, existente[0]))
        contagem["portas_de_outra_origem"] += 1


def _porta_da_pessoa(con: db.Conexao, pessoa_id: int, p: PortaLida, agora: str, contagem: Counter) -> None:
    existente = con.execute(
        "SELECT id FROM forma_de_contato WHERE pessoa_id = %s AND canal = %s AND endereco = %s", (pessoa_id, p.canal, p.endereco)
    ).fetchone()
    if existente is None:
        con.execute(
            "INSERT INTO forma_de_contato (pessoa_id, canal, endereco, setor, origem, fonte_url, lido_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (pessoa_id, p.canal, p.endereco, p.setor, ORIGEM, p.url, agora),
        )
    else:
        con.execute("UPDATE forma_de_contato SET setor = %s, fonte_url = %s, lido_em = %s WHERE id = %s", (p.setor, p.url, agora, existente[0]))
    contagem[f"portas_{p.canal}"] += 1


def gravar(con: db.Conexao, cnpj: str, leitura: Leitura, instancia: str = "venda") -> Counter:
    """Grava a leitura de um site: orgao.site e orgao.horario_atendimento, uma pessoa por titular (com o órgão, sem ibge) e
    as portas. Rodar de novo atualiza sem duplicar. A porta que o órgão já tinha por outra origem (a Receita, com setor
    institucional) fica como estava, e só ganha o setor quando não tinha."""
    agora = db.agora_iso()
    base_legal = BASE_LEGAL_VENDA if instancia == "venda" else None
    contagem: Counter = Counter()
    with db.escrever(con):
        con.execute(
            "UPDATE orgao SET site = %s, horario_atendimento = COALESCE(%s, horario_atendimento), atualizado_em = %s WHERE cnpj = %s",
            (leitura.site, leitura.horario, agora, cnpj),
        )
        ids: dict[int, int] = {}
        for posicao, a in enumerate(leitura.pessoas):
            id_fonte = f"{cnpj}:{comum.sem_acento(a.nome)}:{comum.sem_acento(a.pasta or '')}"
            con.execute(
                "INSERT INTO pessoa (cnpj_orgao, ibge, nome, cargo, pasta, papel_publico, fonte, id_fonte, url_fonte, "
                "base_legal, lido_em) VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET nome = excluded.nome, "
                "cargo = excluded.cargo, pasta = excluded.pasta, papel_publico = excluded.papel_publico, "
                "url_fonte = excluded.url_fonte, lido_em = excluded.lido_em",
                (cnpj, a.nome, a.cargo, a.pasta, a.papel, FONTE, id_fonte, a.url or leitura.site, base_legal, agora),
            )
            ids[posicao] = con.execute("SELECT id FROM pessoa WHERE fonte = %s AND id_fonte = %s", (FONTE, id_fonte)).fetchone()[0]
            contagem["pessoas"] += 1
        for p in leitura.portas:
            if p.dono is None:
                _porta_do_orgao(con, cnpj, p, agora, contagem)
            elif p.dono in ids:
                _porta_da_pessoa(con, ids[p.dono], p, agora, contagem)
    return contagem


# ---------------------------------------------------------------------------------------------------------------------
# 10. A rodada inteira
# ---------------------------------------------------------------------------------------------------------------------


def levantar(
    con: db.Conexao,
    instancia: str,
    variavel_chave: str,
    *,
    uf: str = "MG",
    max_orgaos: int = 0,
    cnpjs: Iterable[str] | None = None,
    refazer: bool = False,
    trabalhadores: int = 6,
    usar_modelo: bool = True,
    rede: Rede | None = None,
    uso: UsoModelo | None = None,
    modelo: Callable[..., list[Titular]] = titulares_pelo_modelo,
    leitor: Callable[..., Leitura] = ler_site,
) -> dict[str, Any]:
    """Lê o site de cada prefeitura do banco e grava. A leitura (rede e regra) roda em `trabalhadores` threads, uma
    cidade por thread, e o banco e o modelo ficam na thread principal. `max_orgaos` conta só os sites tentados nesta
    rodada. A prefeitura com site já gravado (e sem `refazer`) e a que bloqueou antes são puladas. A prefeitura em que
    nenhum endereço abriu numa rodada anterior é tentada por último (comum.fila), e a que não abre nesta rodada ganha
    o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte."""
    rede = rede or Rede()
    uso = uso if uso is not None else UsoModelo()
    alvo = prefeituras(con, uf)
    escolhidos = set(cnpjs) if cnpjs is not None else None
    contagem: dict[str, Any] = {
        "prefeituras_no_banco": len(alvo), "ja_lidos": 0, "bloqueados_antes": 0, "tentados": 0, "abriram": 0,
        "por_padrao": {}, "bloqueados": {}, "nao_abriram": {}, "precisaria_navegador": 0, "sem_pagina_de_secretarias": 0,
        "com_titular": 0, "titulares": 0, "fora_do_padrao": 0, "pelo_modelo": 0, "pessoas": 0, "portas_email": 0,
        "portas_telefone": 0, "portas_whatsapp": 0, "portas_formulario": 0, "portas_de_outra_origem": 0,
        "com_horario": 0, "paginas_lidas": 0, "descartes": {}, "do_fim_da_fila": 0,
    }
    tentativas = comum.tentativas_sem_pessoa(con, CHAVE_META)
    pendentes: list[str] = []
    for cnpj in comum.fila(alvo, tentativas):
        if escolhidos is not None and cnpj not in escolhidos:
            continue
        if alvo[cnpj][2] and not refazer:
            contagem["ja_lidos"] += 1
            continue
        if bloqueado_antes(con, cnpj):
            contagem["bloqueados_antes"] += 1
            continue
        pendentes.append(cnpj)
        if max_orgaos and len(pendentes) >= max_orgaos:
            break
    descartes: Counter = Counter()
    por_padrao: Counter = Counter()
    bloqueados: Counter = Counter()
    nao_abriram: Counter = Counter()
    with ThreadPoolExecutor(max_workers=max(1, trabalhadores)) as piscina:
        futuros = {piscina.submit(leitor, rede, alvo[cnpj][0]): cnpj for cnpj in pendentes}
        for futuro in futuros:
            cnpj = futuros[futuro]
            cidade = alvo[cnpj][0]
            try:
                leitura = futuro.result()
            except Exception as erro:  # noqa: BLE001  (uma cidade que quebra não derruba a rodada)
                LOG.warning("%s (%s): a leitura quebrou: %s: %s", cidade, cnpj, type(erro).__name__, erro)
                contagem["tentados"] += 1
                contagem["do_fim_da_fila"] += cnpj in tentativas
                nao_abriram["erro_do_leitor"] += 1
                comum.gravar_tentativa(con, CHAVE_META, cnpj, "erro_do_leitor")
                continue
            contagem["tentados"] += 1
            contagem["do_fim_da_fila"] += cnpj in tentativas
            contagem["paginas_lidas"] += leitura.paginas
            descartes.update(leitura.descartes)
            if leitura.estado == "bloqueado":
                bloqueados[str(leitura.motivo)] += 1
                gravar_bloqueio(con, cnpj, str(leitura.motivo))
                continue
            if leitura.estado != "ok":
                nao_abriram[str(leitura.motivo)] += 1
                comum.gravar_tentativa(con, CHAVE_META, cnpj, str(leitura.motivo))
                continue
            contagem["abriram"] += 1
            por_padrao[str(leitura.padrao)] += 1
            if leitura.bloqueio_no_meio:
                bloqueados[f"no_meio_{leitura.bloqueio_no_meio}"] += 1
                gravar_bloqueio(con, cnpj, leitura.bloqueio_no_meio)
            contagem["precisaria_navegador"] += bool(leitura.precisaria_navegador)
            contagem["sem_pagina_de_secretarias"] += bool(leitura.descartes.get("sem_pagina_de_secretarias"))
            if leitura.janela_modelo:
                contagem["fora_do_padrao"] += 1
                if usar_modelo:
                    achados = modelo(leitura.janela_modelo, cidade, instancia, variavel_chave, uso=uso)
                    for a in achados:
                        a.url = leitura.url_da_janela or leitura.site or ""
                    leitura.pessoas += achados
                    contagem["pelo_modelo"] += bool(achados)
            contagem["com_titular"] += bool(leitura.pessoas)
            contagem["titulares"] += len(leitura.pessoas)
            contagem["com_horario"] += bool(leitura.horario)
            gravado = gravar(con, cnpj, leitura, instancia)
            for chave in ("pessoas", "portas_email", "portas_telefone", "portas_whatsapp", "portas_formulario",
                          "portas_de_outra_origem"):
                contagem[chave] += gravado[chave]
            if cnpj in tentativas:
                comum.gravar_tentativa(con, CHAVE_META, cnpj, comum.TENTATIVA_OK)  # o site abriu: sai do fim da fila
    with db.escrever(con):
        comum.gravar_marca(con, CHAVE_META, comum.hoje())
        comum.gravar_contagem(con, "portal_prefeitura.abriram", contagem["abriram"])
    contagem.update({
        "por_padrao": dict(sorted(por_padrao.items())), "bloqueados": dict(bloqueados), "nao_abriram": dict(nao_abriram),
        "descartes": dict(sorted(descartes.items())), "pedidos": rede.pedidos, "tentativas_extra": rede.tentativas_extra,
        "pedidos_perdidos": rede.falhas, "erros_de_rede": dict(rede.erros), "modelo_chamadas": uso.chamadas,
        "modelo_puladas": dict(uso.puladas), "tokens_entrada": uso.tokens_entrada, "tokens_saida": uso.tokens_saida,
        "custo_usd": uso.custo_usd, "modelo_desligado": uso.desligado,
    })
    return contagem
