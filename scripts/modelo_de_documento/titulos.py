"""Normaliza o título da seção e diz quando dois títulos são o mesmo."""

import difflib
import re

from scripts.modelo_de_documento.segmenta import sa


def norma(t):
    s = sa(t)
    s = re.sub(r"\(.*?(\)|$)", " ", s)
    s = re.sub(r"\bART\b.*$", " ", s)
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(DAS?|DOS?|DE|A|O|AS|OS) ", "", s)
    s = re.sub(r"^OBJETO (?!DA CONTRATACAO).*$", "OBJETO", s)
    s = re.sub(r"^(RESPONSAVE(?:L|IS) PELA ELABORACAO)( DO (TR|ETP))?.*", r"\1\2", s)
    s = re.sub(
        r"^(DE ACORDO DA SUPERINTENDENCIA|CIENTE DA SUBSECRETARIA|APROVACAO DO ORDENADOR D[AE] DESPESAS?)\b.*", r"\1", s
    )
    return s


PAL = lambda s: frozenset(
    re.sub(r"(OES|AO)$", "A", re.sub(r"(?<=[AEIO])S$", "", w))
    for w in s.split()
    if w
    not in ("DE", "DA", "DO", "DAS", "DOS", "E", "A", "O", "AS", "OS", "AO", "EM", "COM", "PARA", "SEU", "NO", "NA")
)


def igual(a, b):
    if a == b:
        return True
    lado = lambda t: {p for p in ("ANTE", "ADA", "ADO") if re.search(r"\b(CONTRAT|CREDENCI)" + p + r"S?\b", t)}
    if ("ANTE" in lado(a)) != ("ANTE" in lado(b)):
        return False
    x, y = PAL(a), PAL(b)
    if x and x == y:
        return True
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.9:
        return True
    return bool(x and y) and len(x & y) / len(x | y) >= 0.8
