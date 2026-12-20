"""Quebra a secao em itens, le as fichas (palavras e valores com tipo) e compara itens entre documentos."""

import re, difflib

from scripts.modelo_de_documento.segmenta import sa

MES = r"(?:janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
EXT = r"(?:\s*\(\s*[A-Za-zÀ-ÿ ]{2,60}\)|\s*\[[^\]]{2,30}\])?"
MARCA = re.compile(
    r'^\s*(?:(?:\d{1,2}\s*\.\s*)(?:\d{1,3}\s*\.?\s*)*(?:\d{1,3})?[.)\-–]*\s+|\d{1,2}(?:\.\d{1,3})+[.)\-–]*\s*(?=[A-ZÀ-Ý“"(])|[a-zA-Z]\s?\)\s*[-–.]?\s*|[IVX]{1,5}\s*[-–—.)]\s+|[•●▪➢✓\-–*·]\s+)'
)


def itens(linhas):
    """lista de textos, um por item numerado, letra ou marcador. Linha sem marca continua o item de cima"""
    I = []
    for l in linhas:
        t = re.sub(r"\s+", " ", l).strip()
        if not t:
            continue
        m = MARCA.match(t)
        if m or not I:
            t = t[m.end() :] if m else t
            I.append(t)
        elif (
            re.match(r"^[A-ZÀ-Ý0-9 ,/\-–()ºª.]{6,90}:?$", t)
            and not re.search(r"[a-zà-ÿ]", t)
            and re.search(r"[.;:]$", I[-1])
        ):
            I.append(t)
        elif re.match(r"^[A-ZÀ-Ý][\wÀ-ÿ/ ºª.()]{1,40}:", t) and re.search(r"[.;:]$|^[^:]{2,60}: ?\S", I[-1]):
            I.append(t)
        else:
            if re.search(r"[a-zà-ÿ]-$", I[-1]) and re.match(r"^[a-zà-ÿ]", t):
                I[-1] = I[-1] + t
            else:
                I[-1] += " " + t
    return [re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s+", " ", i)).strip() for i in I if re.search(r"[A-Za-zÀ-ÿ]{2}", i)]


TIPOS = [
    (
        "data",
        re.compile(
            r"\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\d{1,2}º?\s+de\s+"
            + MES
            + r"(?:\s+de)?\s+\d{4}|_{1,}\s*/\s*_{1,}\s*/\s*_*\d*",
            re.I,
        ),
    ),
    ("valor", re.compile(r"R\$\s*(?:[\d.,]+\d|_+|[xX]+)?" + EXT)),
    ("percentual", re.compile(r"\d+(?:[.,]\d+)?\s*%" + EXT + r"|\d+(?:[.,]\d+)?\s*\([^)]{3,50}por cento\)")),
    (
        "prazo",
        re.compile(
            r"\d{1,4}"
            + EXT
            + r"\s*(?:dias?|meses|m[eê]s|anos?|horas?|h|minutos?)\b(?:\s+(?:corridos|[uú]teis|consecutivos))?",
            re.I,
        ),
    ),
    ("hora", re.compile(r"\d{1,2}\s*(?:h\d{0,2}|:\d{2})(?:min)?\b")),
    ("numero", re.compile(r"\d[\d./\-]*\d|\d|_{3,}|\b[xX]{2,}\b")),
]
IGUAL = {"ARTIGO": "ART", "ARTIGOS": "ART", "ARTS": "ART", "INC": "INCISO", "INCISOS": "INCISO"}
PALAVRA = re.compile(r"[A-Za-zÀ-ÿ]+(?:\([a-z]{1,3}\))?|[^\sA-Za-zÀ-ÿ\d]")


def fichas(t):
    """[(chave, literal, espaco_antes)] chave '<tipo>' para valor, palavra sem acento para o resto"""
    F = []
    i = 0
    while i < len(t):
        if t[i] == " ":
            i += 1
            continue
        ant = i > 0 and t[i - 1] == " "
        for nome, r in TIPOS:
            m = r.match(t, i)
            if m and (i == 0 or not t[i - 1].isalnum() or nome == "numero"):
                lit = m[0].rstrip()
                if nome == "numero":
                    lit = lit.rstrip("./-") or lit
                # numero de lei, artigo e decreto faz parte da frase, e o valor entra na chave
                F.append((f"<{nome}>", lit, ant))
                i += len(lit)
                break
        else:
            m = PALAVRA.match(t, i)
            if not m:
                i += 1
                continue
            F.append((IGUAL.get(sa(m[0]), sa(m[0])), m[0], ant))
            i = m.end()
    return F


PONT = re.compile(r"^[^\w<]+$")


def chave(F):
    return tuple(k for k, _, _ in F if not PONT.match(k) and k not in ("N", "O", "A", "º", "ª"))


def parecido(a, b, corte=0.85):
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb or 2 * min(la, lb) / (la + lb) < corte:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.quick_ratio() < corte:
        return 0.0
    r = sm.ratio()
    return r if r >= corte else 0.0
