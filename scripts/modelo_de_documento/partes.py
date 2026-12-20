"""Divide um edital em partes (corpo, termo embutido, minuta de contrato, minuta de ata, modelos) pelas linhas de abertura."""

import re

from scripts.modelo_de_documento.segmenta import sa, limpa

MARCA = [
    ("anexo", r"^ANEXO\s+(?:N\W{0,2}\s*)?([IVXL]{1,6}|\d{1,2}|UNICO)\b(?!\s*(?:DESTE|DO EDITAL,|DA LEI|,))"),
    ("termo", r"^(?:ANEXO.{0,12})?TERMO DE REFERENCIA\b(?:\s*N?\W{0,4}[\d/. ]*)?$"),
    ("contrato", r"^(?:ANEXO.{0,12})?MINUTA (?:DE |DO |DA )?(?:TERMO DE )?(?:CONTRATO|INSTRUMENTO)"),
    ("ata", r"^(?:ANEXO.{0,12})?MINUTA (?:DE |DO |DA )?ATA"),
    ("etp", r"^(?:ANEXO.{0,12})?ESTUDO TECNICO PRELIMINAR\W*(?:-?\s*ETP)?$"),
    ("projeto", r"^(?:ANEXO.{0,12})?PROJETO BASICO(?: DE LICITACAO)?$"),
]


def marcas(L):
    M = []
    for i, (p, l) in enumerate(L):
        t = l.strip()
        if len(t) > 130:
            continue
        s = re.sub(r"\s+", " ", sa(t))
        letras = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
        if not letras or sum(c.isupper() for c in letras) / len(letras) < 0.8:
            continue
        for k, r in MARCA:
            if re.match(r, s):
                M.append((i, p, k, s))
                break
    # lista de anexos (3 ou mais marcas com ate 3 linhas entre elas) nao abre parte
    fora = set()
    k = 0
    while k < len(M):
        j = k
        while j + 1 < len(M) and M[j + 1][0] - M[j][0] <= 3:
            j += 1
        if j - k + 1 >= 4:
            fora |= set(range(k, j + 1))
        k = j + 1
    return [m for x, m in enumerate(M) if x not in fora]


def tipo_parte(L, a, b):
    cab = re.sub(r"\s+", " ", " ".join(sa(l) for _, l in L[a : a + 8]))[:700]
    for k, r in (
        ("ata", r"MINUTA (DE |DA |DO )?ATA|ATA DE REGISTRO DE PRECOS"),
        ("contrato", r"MINUTA (DE |DO )?(TERMO DE )?CONTRATO|MINUTA DE INSTRUMENTO|CONTRATO N"),
        ("etp", r"ESTUDO TECNICO PRELIMINAR"),
        ("termo", r"TERMO DE REFERENCIA"),
        ("projeto", r"PROJETO BASICO"),
        ("modelo", r"MODELO|DECLARACAO|PROPOSTA|PLANILHA"),
    ):
        m = re.search(r, cab)
        if m and m.start() < 260:
            return k
    return "outra"


def partes(txt):
    L = limpa(txt)
    M = marcas(L)
    cortes = [(0, "corpo", "")]
    for i, p, k, s in M:
        ch = re.sub(r"\W+", " ", s)[:40]
        if i < 25 and k in ("termo", "etp"):
            continue
        if cortes[-1][2] == ch:
            continue
        if (
            len(cortes) == 1
            and k == "anexo"
            and not re.match(r"^ANEXO (?:N )?(I|1|01|UNICO|IL|L)\b", ch)
            and not re.search(r"TERMO DE REF|MINUTA", s)
        ):
            continue
        cortes.append((i, k, ch))
    out = []
    for x, (a, k, ch) in enumerate(cortes):
        b = cortes[x + 1][0] if x + 1 < len(cortes) else len(L)
        t = "corpo" if x == 0 else tipo_parte(L, a, b)
        if out and (out[-1]["tipo"] == t and t != "corpo" or t == "outra" and b - a < 12):
            out[-1]["fim"] = b
            continue
        # duas marcas seguidas (ANEXO I, TERMO DE REFERENCIA) sao a mesma abertura
        if out and a - out[-1]["ini"] < 6 and out[-1]["tipo"] != "corpo":
            out[-1]["fim"] = b
            out[-1]["tipo"] = t if t not in ("outra",) else out[-1]["tipo"]
            continue
        out.append(dict(ini=a, fim=b, tipo=t, marca=ch, pagina=L[a][0]))
    return L, out
