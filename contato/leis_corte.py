"""Corta o texto de uma norma em dispositivos: o caput, cada parágrafo, cada inciso, cada alínea e cada item, com o texto literal (Decisão 335, 27/12/2026).

Para que serve: a lei fica guardada inteira no sistema, e quem escreve ou confere um documento da compra abre só o pedaço que precisa.
Entrada: as linhas da norma (um parágrafo da página por linha) ou a árvore em JSON que o portal normas.leg.br publica. O texto é dado, nunca instrução.
O que acontece:
1- cortar_lei: a norma escrita em artigos (lei, decreto, resolução). O corte por artigo é o de contato/normas_corte.py, e aqui cada artigo vira dispositivos.
2- cortar_itens: a norma escrita em itens numerados (norma regulamentadora, instrução técnica dos Bombeiros). O item 24.3.1 faz o papel do artigo.
3- da_arvore: o JSON do normas.leg.br, que já vem separado e diz qual redação de cada dispositivo vale hoje e qual saiu, e quando.
A nota da redação ("Inciso acrescido pela Lei nº 14.770") sai do texto e vai para o campo dela, porque não é texto da lei.
Saída: a lista de Dispositivo na ordem da norma. Nenhuma linha some: a que não abre dispositivo novo continua no anterior.
Como se prova: tests/test_leis_corte.py, e a comparação da Lei 14.133 do normas.leg.br com a da Câmara, artigo por artigo.
"""
from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Any

from contato import normas_corte

_INVISIVEIS = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff\ufffe]")
_ROMANO = r"[IVXLCDM]+"
_ORDINAL = r"(?:\s?[ºª°]|o(?=[\s.\-–]))?"
_LETRA = r"(?:-[A-Z]{1,2}(?=[\s.\-–,)]|$))?"      # colada no número: em "Art. 1º - A lei" o A é do texto
_ART = re.compile(rf"^(Art\.?\s*\d+{_ORDINAL}{_LETRA}\s*[.\-–—]?)\s*(.*)$", re.DOTALL)
_PAR = re.compile(rf"^(§\s*(\d+){_ORDINAL}({_LETRA})\s*[.\-–—]?)\s*(.*)$", re.DOTALL)
_PAR_UNICO = re.compile(r"^(Par[áa]grafo\s+[úu]nico\s*[.\-–—:]?)\s*(.*)$", re.DOTALL | re.IGNORECASE)
_INCISO = re.compile(rf"^(({_ROMANO})({_LETRA})\s*[\-–—.)])\s*(.*)$", re.DOTALL)
_ALINEA = re.compile(r"^(([a-z]{1,2}(?:\.\d+)?)\s?\))\s*(.*)$", re.DOTALL)
_ITEM = re.compile(r"^((\d{1,2})\s?[.)\-–])\s+(.*)$", re.DOTALL)
_FIM_DA_PAGINA = re.compile(r"^(Este texto )?n[ãa]o substitui (o|a) |^PUB D\.O\.U\.", re.IGNORECASE)
_ASSINATURA = re.compile(r"^([A-ZÁÉÍÓÚÂÊÔÃÕÇÜ'.\s]{6,60}|(Diretor|Presidente|Ministr|Secret[áa]ri|Governador|Bras[íi]lia,|Palácio d).{0,80})$")
_GLOSSARIO = re.compile(r"^GLOSS[ÁA]RIO\b.{0,40}$", re.IGNORECASE)
_ANEXO = re.compile(rf"^(ANEXO|Anexo)\s*(?:N?[ºo°]?\s*({_ROMANO}(?:-[A-Z])?|\d{{1,2}}|[A-Z]|ÚNICO|Único))?\s*(?=$|[\s:.\-–(])\s*[:.\-–]?\s*(.*)$")
_NUMERADO = re.compile(r"^((\d{1,3}(?:\.\d{1,3})*)\.?)\s+(\S.*)$", re.DOTALL)
_PALAVRAS_DA_NOTA = (r"acrescid|reda[çc][ãa]o|revogad|vetad|\bvide\b|renumerad|suprimid|publicad|retificad|inclu[íi]d|inserid|alterad|vig[êe]ncia|"
                     r"efeitos|declarad|promulgad|restabelecid|transformad|prorrogad|regulamentad|primitivo|inconstitucional")
_NOTA = re.compile(_PALAVRAS_DA_NOTA, re.IGNORECASE)
_SAIU = re.compile(r"^\(?\s*(revogad|vetad|suprimid|exclu[íi]d)", re.IGNORECASE)


@dataclass(frozen=True)
class Dispositivo:
    artigo: str                       # 6, 44-A, 24.3.1 ou Anexo III
    dispositivo: str                  # caput, § 2º, "§ 1º, II", parágrafo único
    rotulo: str                       # como a fonte escreve
    texto: str
    parte: str | None = None          # título, capítulo e seção
    nota: str | None = None
    endereco: str | None = None       # vazio quando a fonte só tem o endereço da norma
    situacao: str = "em_vigor"
    saiu_em: str | None = None

    @property
    def em_vigor(self) -> bool:
        return self.situacao == "em_vigor"


def so_espacos(texto: str) -> str:
    """O texto com cada sequência de espaços e quebras de linha trocada por um espaço, sem os caracteres que não aparecem. Nada mais muda."""
    return re.sub(r"\s+", " ", _INVISIVEIS.sub("", texto)).strip()


def impressao(texto: str) -> str:
    """A impressão digital do texto (sha256). A quebra de linha que a fonte muda de lugar não conta como mudança."""
    return hashlib.sha256(so_espacos(texto).encode("utf-8")).hexdigest()


def _parenteses_do_fim(texto: str) -> int:
    """Onde abre o parêntese que fecha no fim do texto, ou -1. Anda de trás para a frente, porque a expressão regular travava no artigo comprido."""
    fim = len(texto.rstrip(" .;"))
    if not fim or texto[fim - 1] != ")":
        return -1
    abertos = 0
    for i in range(fim - 1, max(-1, fim - 2000), -1):
        abertos += (texto[i] == ")") - (texto[i] == "(")
        if not abertos:
            return i
    return -1


def separa_nota(texto: str) -> tuple[str, str | None]:
    """'...unidade. (Parágrafo acrescido pela Lei nº 14.770)' vira o texto e a nota. Texto que é só a nota fica inteiro."""
    notas: list[str] = []
    while (i := _parenteses_do_fim(texto)) > 0 and texto[:i].strip() and _NOTA.search(texto, i):
        notas.insert(0, so_espacos(texto[i:].rstrip(" .;")[1:-1]))
        texto = texto[:i].rstrip()
    return texto, " | ".join(notas) or None


def _situacao(texto: str) -> str:
    m = _SAIU.match(texto)
    if not m or len(texto) > 400:
        return "em_vigor"
    return "vetado" if m.group(1).lower().startswith("vet") else "revogado"


def _paragrafo(numero: str, letra: str) -> str:
    return f"§ {numero}" + ("º" if int(numero) < 10 else "") + re.sub(r"\s", "", letra)


class _Montador:
    """Junta as linhas de um artigo em dispositivos, guardando onde cada um está: o inciso pertence ao último parágrafo, e a alínea, ao último inciso."""

    def __init__(self, artigo: str, parte: str | None) -> None:
        self.artigo, self.parte = artigo, parte
        self.par = self.inc = self.ali = ""
        self.feitos: list[Dispositivo] = []

    def _abre(self, dispositivo: str, rotulo: str, texto: str) -> None:
        self.feitos.append(Dispositivo(self.artigo, dispositivo, so_espacos(rotulo), texto.strip(), self.parte))

    def _junta(self, *pedacos: str) -> str:
        return ", ".join(p for p in pedacos if p)

    def linha(self, linha: str) -> None:
        if m := _PAR.match(linha):
            self.par, self.inc, self.ali = _paragrafo(m.group(2), m.group(3)), "", ""
            self._abre(self.par, m.group(1), m.group(4))
        elif m := _PAR_UNICO.match(linha):
            self.par, self.inc, self.ali = "parágrafo único", "", ""
            self._abre(self.par, m.group(1), m.group(2))
        elif m := _INCISO.match(linha):
            self.inc, self.ali = m.group(2) + re.sub(r"\s", "", m.group(3)), ""
            self._abre(self._junta(self.par, self.inc), m.group(1), m.group(4))
        elif m := _ALINEA.match(linha):
            self.ali = m.group(2)
            self._abre(self._junta(self.par, self.inc, self.ali), m.group(1), m.group(3))
        elif self.ali and (m := _ITEM.match(linha)):
            self._abre(self._junta(self.par, self.inc, self.ali, m.group(2)), m.group(1), m.group(3))
        else:
            self.continua(linha)

    def continua(self, linha: str) -> None:
        d = self.feitos[-1]
        self.feitos[-1] = replace(d, texto=f"{d.texto}\n{linha}".strip())


def fecha(dispositivos: Iterable[Dispositivo]) -> list[Dispositivo]:
    """Separa a nota, diz a situação e numera o dispositivo que a norma escreve duas vezes com o mesmo rótulo."""
    vistos: dict[tuple[str, str], int] = {}
    saida = []
    for d in dispositivos:
        texto, nota = separa_nota(d.texto)
        if not texto:
            continue
        chave = (d.artigo, d.dispositivo)
        vistos[chave] = vistos.get(chave, 0) + 1
        nome = d.dispositivo if vistos[chave] == 1 else f"{d.dispositivo} ({vistos[chave]})"
        saida.append(replace(d, texto=texto, nota=d.nota or nota, dispositivo=nome, situacao=_situacao(texto) if d.em_vigor else d.situacao))
    return saida


def dispositivos_do_artigo(artigo: str, linhas: Sequence[str], parte: str | None = None) -> list[Dispositivo]:
    """As linhas de um artigo (a primeira começa por "Art.") em dispositivos, sem fechar."""
    montador = _Montador(artigo, parte)
    m = _ART.match(linhas[0])
    montador._abre("caput", m.group(1) if m else "", m.group(2) if m else linhas[0])
    for linha in linhas[1:]:
        montador.linha(linha)
    return montador.feitos


def _anexos(linhas: Sequence[str]) -> list[Dispositivo]:
    """Cada anexo é um artigo de nome "Anexo III", com um dispositivo só. A tabela do anexo fica como a página a escreve, uma célula por linha."""
    saida: list[Dispositivo] = []
    vistos: dict[str, int] = {}
    for linha in linhas:
        m = _ANEXO.match(linha) if len(linha) < 200 else None
        if m:
            nome = f"Anexo {m.group(2)}" if m.group(2) else "Anexo"
            vistos[nome] = vistos.get(nome, 0) + 1
            nome += f" ({vistos[nome]})" if vistos[nome] > 1 else ""
            saida.append(Dispositivo(nome, "texto", so_espacos(linha[:m.start(3)]) or m.group(1), m.group(3), nome))
        elif saida:
            saida[-1] = replace(saida[-1], texto=f"{saida[-1].texto}\n{linha}".strip())
    return saida


_FAIXA = re.compile(r"^Arts?\.\s*(\d+)\s*[ºo°]?\s+a\s+(\d+)\s*[ºo°]?\s*\.?\s*\(?\s*(Revogad|Vetad)[oa]s?\b(.*)$")


def _abre_a_faixa(linha: str) -> list[str]:
    """"Art. 41 a 50. (Revogados pelo ...)" vira uma linha por artigo. Sem isso o corte vê um salto e perde os artigos que vêm depois."""
    m = _FAIXA.match(linha)
    if not m or not 0 < int(m.group(2)) - int(m.group(1)) < 200:
        return [linha]
    return [f"Art. {n}{'º' if n < 10 else '.'} ({m.group(3)}o{m.group(4)}" for n in range(int(m.group(1)), int(m.group(2)) + 1)]


def _recomeca(linhas: Sequence[str]) -> bool:
    """Os artigos do anexo começam no 1º e são pelo menos três."""
    artigos = [x for x in linhas if re.match(r"^Art\.?\s*\d", x)]
    return len(artigos) >= 3 and re.match(r"^Art\.?\s*1\s*[ºo°]", artigos[0]) is not None


def cortar_lei(linhas: Sequence[str]) -> list[Dispositivo]:
    """A norma escrita em artigos. Os anexos entram depois do último artigo, cada um com o texto inteiro."""
    linhas = list(linhas)
    linhas = linhas[:next((i for i, x in enumerate(linhas) if _FIM_DA_PAGINA.match(x)), len(linhas))]
    linhas = [y for x in linhas for y in _abre_a_faixa(x)]
    regulamento = next((i for i, x in enumerate(linhas) if i and len(x) < 200 and _ANEXO.match(x) and _recomeca(linhas[i:])), None)
    if regulamento is not None:       # o decreto que aprova um regulamento: o Anexo I do Decreto 10.030 tem os artigos dele, a partir do 1º
        nome = f"Anexo {_ANEXO.match(linhas[regulamento]).group(2) or ''}".strip()
        dentro = [replace(d, artigo=d.artigo if d.artigo.startswith("Anexo") else f"{nome}, art. {d.artigo}") for d in cortar_lei(linhas[regulamento + 1:])]
        fora = cortar_lei(linhas[:regulamento])
        usados = {d.artigo for d in fora}
        return fora + [d for d in dentro if d.artigo not in usados]
    ultimo = max((i for i, x in enumerate(linhas) if re.match(r"^Art\.?\s*\d", x)), default=-1)
    corte = next((i for i in range(ultimo + 1, len(linhas)) if len(linhas[i]) < 200 and _ANEXO.match(linhas[i])), len(linhas))
    fim = corte
    while fim > ultimo + 1 and _ASSINATURA.match(linhas[fim - 1]):
        fim -= 1
    artigos, _ = normas_corte.cortar(linhas[:fim], tolerante=True)
    saida: list[Dispositivo] = []
    for a in artigos:
        parte = " / ".join(x for x in (a["capitulo"], a["secao"]) if x) or None
        saida += dispositivos_do_artigo(a["artigo"], a["linhas"], parte)
    return fecha(saida + _anexos(linhas[corte:]))


def _segue(numero: tuple[int, ...], anterior: tuple[int, ...]) -> bool:
    """O item é o próximo do mesmo nível (com salto de até 3, por causa do item revogado), o primeiro filho, ou o próximo de um nível acima."""
    if not anterior:
        return numero[-1] <= 1 or len(numero) == 1
    if numero[:-1] == anterior and numero[-1] <= 2:
        return True
    k = len(numero) - 1
    return k < len(anterior) and numero[:k] == anterior[:k] and 0 < numero[k] - anterior[k] <= 3


def cortar_itens(linhas: Sequence[str]) -> list[Dispositivo]:
    """A norma escrita em itens numerados. O número faz o papel do artigo, e no anexo ele vem depois do nome do anexo ("Anexo I, 1.2")."""
    saida: list[Dispositivo] = []
    titulos: dict[tuple[int, ...], str] = {}
    anterior: tuple[int, ...] = ()
    anexo = nome_do_anexo = ""
    montador: _Montador | None = None

    def guarda() -> None:
        if montador:
            saida.extend(montador.feitos)
    for linha in linhas:
        m = _ANEXO.match(linha) if len(linha) < 200 else None
        if m and (linha.startswith("ANEXO") or not montador):
            guarda()
            anexo = f"Anexo {m.group(2)}" if m.group(2) else "Anexo"
            nome_do_anexo, anterior, titulos = so_espacos(linha), (), {}
            montador = _Montador(anexo, nome_do_anexo)
            montador._abre("caput", so_espacos(linha[:m.start(3)]) or m.group(1), m.group(3))
            continue
        if montador and _GLOSSARIO.match(linha):
            guarda()
            anexo, nome_do_anexo, anterior, titulos = "Glossário", "Glossário", (), {}
            montador = _Montador(anexo, None)
            montador._abre("texto", so_espacos(linha), "")
            continue
        n = _NUMERADO.match(linha) if anexo != "Glossário" else None
        numero = tuple(int(x) for x in n.group(2).split(".")) if n else ()
        if n and _segue(numero, anterior):
            guarda()
            texto = n.group(3)
            pais = [titulos[numero[:k]] for k in range(1, len(numero)) if numero[:k] in titulos]
            parte = " / ".join([x for x in (nome_do_anexo, *pais) if x]) or None
            titulos = {k: v for k, v in titulos.items() if k == numero[:len(k)]}
            if len(texto) < 160 and texto.rstrip()[-1:] not in ".;:":
                titulos[numero] = so_espacos(f"{n.group(2)} {texto}")
            anterior = numero
            montador = _Montador(", ".join(x for x in (anexo, n.group(2)) if x), parte)
            montador._abre("caput", n.group(1), texto)
        elif montador and anexo == "Glossário":
            montador.continua(linha)          # a definição não é inciso nem alínea do último item
        elif montador:
            montador.linha(linha)
    guarda()
    return fecha(saida)


# ---------- a árvore do normas.leg.br ----------

_NIVEIS_DA_PARTE = ("livro", "parte", "titulo", "capitulo", "secao", "subsecao")
_FILHOS_NO_TEXTO = ("bloco.de.alteracao", "omissis", "pena")
_ANTIGA = "NotInForce"


def _limpo(texto: Any) -> str:
    # A marca de parágrafo separa palavras. A de link não: "da <span>Constituição Federal</span>." ficaria com um espaço antes do ponto.
    sem_blocos = re.sub(r"</?(?:lx:)?(?:p|br|div|li)\b[^>]*>", " ", str(texto or ""))
    return so_espacos(html.unescape(re.sub(r"<[^>]+>", "", sem_blocos)))


def lista(valor: Any) -> list:
    return valor if isinstance(valor, list) else [valor] if valor else []


def _tipo(no: dict) -> str:
    tipo = no.get("legislationType")
    return tipo["@id"].split("tipo.dispositivo:")[-1] if isinstance(tipo, dict) else ""


def _versoes(no: dict) -> tuple[dict | None, list[dict]]:
    """A redação de hoje (a última que não saiu) e as que saíram."""
    todas = lista(no.get("workExample"))
    hoje = [v for v in todas if v.get("legislationLegalForce") != _ANTIGA]
    atual = max(hoje, key=lambda v: v.get("legislationDate") or "") if hoje else None
    return atual, [v for v in todas if v is not atual]


def _nota_da_versao(versao: dict) -> str | None:
    notas = [_limpo(versao.get("publisherNote"))]
    for mudou in lista(versao.get("legislationConsolidates")):
        notas.append(f"Redação de {versao.get('legislationDate')}: {mudou.get('name')}" if mudou.get("name") else "")
    return " | ".join(n for n in notas if n) or None


def _texto_dos_filhos(no: dict) -> list[str]:
    """O bloco que altera outra lei entra no texto do dispositivo que o abre, com o rótulo de cada linha."""
    atual, _ = _versoes(no)
    linhas = [so_espacos(f"{_limpo((atual or {}).get('name'))} {_limpo((atual or {}).get('text'))}")]
    for filho in lista(no.get("hasPart")):
        linhas += _texto_dos_filhos(filho)
    return [x for x in linhas if x]


def _nome_do_dispositivo(tipo: str, rotulo: str) -> str:
    rotulo = so_espacos(rotulo)
    if tipo == "caput":
        return ""
    if tipo == "paragrafo":
        m = _PAR.match(rotulo + " ")
        return _paragrafo(m.group(2), m.group(3)) if m else "parágrafo único"
    return re.sub(r"\s*[\-–—.)]+$", "", rotulo)


def _anda(no: dict, parte: tuple[str, ...], artigo: str, rotulo_do_artigo: str, onde: tuple[str, ...]) -> Iterator[Dispositivo]:
    tipo = _tipo(no)
    atual, antigas = _versoes(no)
    rotulo = _limpo((atual or (antigas[-1] if antigas else {})).get("name"))
    if tipo in _NIVEIS_DA_PARTE:
        parte = (*parte[:_NIVEIS_DA_PARTE.index(tipo)], so_espacos(f"{rotulo} - {_limpo((atual or {}).get('text'))}").rstrip(" -"))
    elif tipo == "artigo":
        artigo = re.sub(r"[ºª°.\s]", "", re.sub(r"^Art\.?\s*", "", rotulo)).rstrip("-–")
        rotulo_do_artigo, onde = rotulo, ()
    elif artigo and tipo and tipo not in _FILHOS_NO_TEXTO:
        nome = _nome_do_dispositivo(tipo, rotulo)
        onde = tuple(x for x in (*onde, nome) if x)
        no_texto = [x for f in lista(no.get("hasPart")) if _tipo(f) in _FILHOS_NO_TEXTO for x in _texto_dos_filhos(f)]
        dispositivo = ", ".join(onde) or "caput"
        base = Dispositivo(artigo, dispositivo, rotulo_do_artigo if tipo == "caput" else rotulo, "", " / ".join(parte) or None)
        for versao in [v for v in antigas if _limpo(v.get("text"))]:
            fim = str(versao.get("temporalCoverage") or "").partition("/")[2][:10]
            yield replace(base, texto=_limpo(versao["text"]), nota=_nota_da_versao(versao), endereco=versao.get("@id"), situacao="alterado",
                          saiu_em=fim if re.fullmatch(r"\d{4}-\d\d-\d\d", fim) else None)
        texto = "\n".join([x for x in (_limpo((atual or {}).get("text")), *no_texto) if x])
        if atual and texto:
            yield replace(base, texto=texto, nota=_nota_da_versao(atual), endereco=no.get("@id"), situacao=_situacao(texto))
    for filho in lista(no.get("hasPart")):
        if _tipo(filho) not in _FILHOS_NO_TEXTO or not artigo:
            yield from _anda(filho, parte, artigo, rotulo_do_artigo, onde)


def da_arvore(norma: dict) -> list[Dispositivo]:
    """O JSON do normas.leg.br com os dispositivos separados (o campo hasPart). A redação que saiu vem antes da de hoje, com o dia em que saiu."""
    saida: list[Dispositivo] = []
    vistos: dict[tuple[str, str], int] = {}
    for raiz in lista(norma.get("hasPart")):
        for d in _anda(raiz, (), "", "", ()):
            if d.situacao != "alterado":
                chave = (d.artigo, d.dispositivo)
                vistos[chave] = vistos.get(chave, 0) + 1
                d = d if vistos[chave] == 1 else replace(d, dispositivo=f"{d.dispositivo} ({vistos[chave]})")
            saida.append(d)
    return saida


def impressao_da_lei(dispositivos: Iterable[Dispositivo]) -> str:
    """A impressão digital da norma inteira: muda quando entra, sai ou muda um dispositivo em vigor."""
    return hashlib.sha256("\n".join(f"{d.artigo}|{d.dispositivo}|{impressao(d.texto)}" for d in dispositivos if d.em_vigor).encode("utf-8")).hexdigest()


def texto_corrido(dispositivos: Iterable[Dispositivo]) -> str:
    """O texto da norma na ordem, com o rótulo de cada dispositivo, num espaço só."""
    return so_espacos(" ".join(f"{d.rotulo} {d.texto}" for d in dispositivos))
