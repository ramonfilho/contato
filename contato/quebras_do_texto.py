"""Onde um parágrafo foi cortado no lugar errado: o número da lei que virou número de cláusula, o número solto, a frase cortada e a numeração que pula.

Para que serve: o texto padrão do edital e o termo antigo são lidos de PDF, e a linha que começa por "14.133, de 2021, quais sejam:" parece uma cláusula nova. Entrada: os parágrafos.
O que acontece: `marca` diz se o número do começo é mesmo de uma cláusula, `continua` diz se o parágrafo é o resto do de cima, e `achar` lê um texto pronto e devolve cada quebra.
Quem usa: scripts/edital/paragrafos.py (o texto padrão), contato/leitura_do_termo.py (o termo) e contato/edital_conferencia.py, que reprova o documento com quebra.
Como se prova: tests/test_quebras_do_texto.py.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

_NUMERO = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})*)(\s*\.?\s*[-–)]?)\s*")
_DE_LEI = re.compile(r"^\s*\d{1,3}(?:\.\d{3})+(?=\s*(?:[/,;)]|-\d|de\s+\d|\.?$|\.\s+[a-zà-ÿ])|\.\d{3}\b)|^\s*\d{1,3}(?:\.\d{3}){2,}\b")      # 14.133/2021, 6.481, de 2008, CEP, valor. O "4.102. Será" é cláusula
_RESTO = re.compile(r"^[,;.:/)\]%º°ª]")
_MEDIDA = re.compile(r"(?i)^(?:(?:dias?|m[eê]s|meses|anos?|horas?|minutos?|segundos?|mg|kg|g|ml|l|m|cm|mm|km|m²|m³|reais|centavos|unidades?|por cento|de (?:19|20)\d\d)\b|\([a-zà-ÿ][a-zà-ÿ ,]{1,60}\))")
_FIM = re.compile(r"[.;:!?”\"]\)?$|[.;:!?]$")
_LIGA = re.compile(r"(?:^|[;,.:)\s])(?:e|ou|e/ou),?$")
_PEDE = re.compile(r"(?i)(?:(?:^|[\s(])(?:[aà]s?|os?|aos?|d[aeo]s?|em|n[ao]s?|nums?|numas?|por|pel[ao]s?|com|sem|sob|sobre|para|at[eé]|entre|que|cuj[ao]s?|se|como|conforme|mediante|ap[oó]s|perante|desde|segundo|"
                   r"durante|contra|seus?|suas?|est[ae]s?|dest[ae]s?|nest[ae]s?|artigos?|incisos?|par[aá]grafos?|(?:sub)?ite(?:m|ns)|al[ií]neas?|r\$|n[º°o]\.?|n\.|arts?\.?|"
                   r"(?:leis?|decretos?)(?:\s+(?:complementar|federal|municipal|estadual))+)|§+)$")
_CITA_ITEM = re.compile(r"(?i)\b(?:sub)?ite(?:m|ns)\s+\d{1,2}(?:\.\d{1,3})*\.?(?:\s*(?:,|e|a|ou)\s*\d{1,2}(?:\.\d{1,3})*\.?)*\s*(?:,|e|a|ou)$")
_TRACO = re.compile(r"^\s*[-–]\s")
_DE_LISTA = re.compile(r"^\s*(?:[a-zA-Z]{1,2}\)|[a-z]\.\s|[IVXL]{1,6}\s*[-–.)]\s|[-–•●▪❖]\s)")
_ALINEA = re.compile(r"^\s*([a-z]{1,2})\)\s*")
_FRASE_NO_CAMPO = re.compile(r"(?i)\b(?:ser[aá]|vig[eê]ncia|prazo|valor) de (?:a|o) [a-zà-ÿ]")            # "será de a vigência contratual encontra-se": entrou uma frase onde cabia um valor
_SOLTO = re.compile(r"^[\d\s.,/º°%()-]*$")


def marca(texto: str) -> tuple[str | None, str]:
    """(número da cláusula, o texto sem ele). O número de lei, a medida e o prazo que abrem a frase não são número de cláusula."""
    m = _NUMERO.match(texto)
    if not m or _DE_LEI.match(texto):
        return None, texto
    numero, sinal, resto = re.sub(r"\s", "", m.group(1)), m.group(2).strip(), texto[m.end():]
    if not resto or _RESTO.match(resto) or _MEDIDA.match(resto):
        return None, texto
    if "." not in numero and not sinal and not (resto.split()[0].isupper() and len(resto.split()[0]) > 1):
        return None, texto
    return numero, resto


def titulo(texto: str) -> bool:
    """Uma linha de título: curta e sem ponto, ou toda em maiúsculas."""
    t = marca(texto)[1]
    return not _FIM.search(t) and (t.upper() == t or len(t) <= 75 and t[:1].isupper() and not corta(t))


def corta(texto: str) -> bool:
    """A frase para numa palavra que pede outra: "do art. 155 da Lei nº", "conforme o disposto no item"."""
    t = texto.rstrip()
    return bool(_PEDE.search(t)) and not _LIGA.search(t)


def continua(antes: str, texto: str) -> bool:
    """O parágrafo é o resto da frase de cima, e não uma cláusula nova."""
    antes, texto = antes.rstrip(), texto.strip()
    if not antes or not texto or _FIM.search(antes):
        return False
    comeca_por_numero, (numero, resto) = bool(_NUMERO.match(texto)), marca(texto)
    if (corta(antes) or antes.endswith(",")) and not comeca_por_numero and not _DE_LISTA.match(texto):
        return True                                      # "de responsabilidade da" + "CONTRATADA."
    if comeca_por_numero and (corta(antes) or _CITA_ITEM.search(antes)) and (numero is None or resto[:1].islower()):
        return True
    if comeca_por_numero and numero is None:
        return not titulo(antes)
    if _TRACO.match(texto):                              # "microempreendedor individual" + "- MEI, nos limites": o traço é da frase, e não de uma lista
        return len(antes) > 75 and not _TRACO.match(antes) and not titulo(antes) and not _LIGA.search(antes)
    return bool(_RESTO.match(texto)) or numero is not None and resto[:1].islower() and corta(antes)


def _segue(antes: list[int], agora: list[int]) -> bool:
    return agora == [*antes, 1] or any(agora == [*antes[:k], antes[k] + 1] for k in range(len(antes)))


_SEM_NORMA = re.compile(r"(?i)\b(?:caput d[oe]|inciso [IVXL]+ d[oe]|§ ?\d+º? d[oe]) (?:caput do )?art\. ?\d+\.?$")          # "o inciso VIII do caput do art. 20.": falta dizer de que norma


def desmontada(textos: Sequence[str]) -> set[int]:
    """Os parágrafos que são pedaços de uma tabela lida linha a linha, com as colunas misturadas. Só vale quando há três ou mais por perto: um título em maiúsculas não é tabela."""
    maus = []
    for n, t in enumerate(textos, 1):
        palavras = re.findall(r"[A-Za-zÀ-ÿ]{2,}", t)
        gritadas = sum(p.isupper() for p in palavras)
        if len(palavras) >= 3 and not t.rstrip().endswith((".", ";", ":")) and (gritadas >= 0.4 * len(palavras) or len(re.findall(r"\d+", t)) >= 4) or re.search(r"(?i)\bcep:? ?\d{2}\.?\d{3}", t) or (gritadas >= 5 and gritadas >= 0.5 * len(palavras) and re.search(r"\d", t)):
            maus.append(n)
    sai: set[int] = set()
    grupo: list[int] = []
    for n in [*maus, len(textos) + 99]:
        if grupo and n - grupo[-1] > 4:
            if len(grupo) >= 3:
                sai.update(range(grupo[0], grupo[-1] + 1))
            grupo = []
        grupo.append(n)
    return sai


def achar(textos: Sequence[str], *, com_quadro: bool = False) -> list[tuple[int, str]]:
    """[(número do parágrafo, o que há de errado)] num pedaço de documento já numerado, na ordem em que se lê. `com_quadro` diz que há uma tabela depois do último parágrafo."""
    sai: list[tuple[int, str]] = []
    ultimo: list[int] | None = None
    abriu: list[int] | None = None                       # o item que terminou em dois pontos: o que vem dentro dele é lista, e item de lista pode começar por minúscula
    letra = 0
    for n, bruto in enumerate(textos, 1):
        m, a = re.match(r"^(\d{1,3}(?:\.\d{1,3})+)\.\s+", bruto), _ALINEA.match(bruto)
        corpo = (bruto[m.end():] if m else bruto[a.end():] if a else bruto).strip()
        if m:
            agora = [int(x) for x in m.group(1).split(".")]
            if (ultimo is not None and not _segue(ultimo, agora)) or (ultimo is None and any(x != 1 for x in agora[1:])):
                sai.append((n, "a numeração pula"))
            if abriu is not None and agora[:len(abriu)] != abriu:
                abriu = None
            ultimo, letra = agora, 0
        elif a:
            esta = sum((ord(c) - 96) * 26 ** k for k, c in enumerate(reversed(a.group(1))))
            if esta not in (1, letra + 1):
                sai.append((n, "a letra da alínea pula"))
            letra = esta
        if not corpo or _SOLTO.match(corpo) or _DE_LEI.match(corpo):
            sai.append((n, "é um número solto"))
        elif _RESTO.match(corpo):
            sai.append((n, "começa por vírgula ou por outro sinal"))
        elif m and corpo[:1].islower() and abriu is None:
            sai.append((n, "começa no meio de uma frase"))
        if _SEM_NORMA.search(corpo) and not re.search(r"(?i)\b(?:lei|decreto|regulamento|constitui[cç][aã]o)\b", corpo):
            sai.append((n, "cita o artigo sem dizer de que norma"))
        if corta(corpo) or (corpo.endswith(",") and abriu is None and not a and not _DE_LISTA.match(textos[n] if n < len(textos) else "")):
            sai.append((n, "a frase está cortada no fim"))
        if _FRASE_NO_CAMPO.search(corpo):
            sai.append((n, "tem uma frase onde cabia um valor"))
        if corpo.endswith(":"):
            abriu = ultimo or [0]
            if n == len(textos) and not com_quadro and "a seguir" not in corpo:
                sai.append((n, "anuncia uma lista que não vem"))
    return sai
