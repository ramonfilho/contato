"""Acha as secoes de nivel 1 de um documento: candidatos numerados, e a melhor cadeia crescente de numeros."""

import re
import unicodedata
from collections import Counter

sa = lambda t: "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").upper()
CHAVE = re.compile(
    r"\b(OBJETO|JUSTIFICATIVA|OBRIGAC|REQUISITO|GARANTIA|PAGAMENTO|MEDIC|SANC|PENALIDADE|VIGENCIA|PRAZO|GESTAO|FISCALIZAC|HABILITAC|RECURSO|DISPOSIC|ANEXO|JULGAMENTO|PROPOSTA|CREDENCIAMENTO|PARTICIPACAO|CONTRATACAO|SUBCONTRATA|REAJUST|ORCAMENT|DOTAC|ESTIMATIVA|SOLUCAO|NECESSIDADE|LEVANTAMENTO|PARCELAMENTO|RESULTADO|PROVIDENCIA|IMPACTO|VIABILIDADE|CONCLUSAO|INTRODUCAO|DESCRIC|RESPONSABILIDADE|RISCO|CRITERIO|ESCLARECIMENTO|IMPUGNAC|ADJUDICAC|HOMOLOGAC|ENTREGA|RECEBIMENTO|EXTINCAO|RESCISAO|ALTERAC|FUNDAMENTA|EXECUCAO|VISTORIA|VISITA|LEI|DADOS|FORNECEDOR|APROVACAO|QUANTIDADE|VALOR|PRECO|EQUIPE|CONSORCIO|ENCERRAMENTO|LANCES|SESSAO|CORRELATA|ALINHAMENTO|PLANEJAMENTO|POSICIONAMENTO|DEFINIC|ELABORAC|REFERENCIA|MODELO|ADEQUAC|ACESSO|TRIBUTOS|NORMAS|PECAS|CRONOGRAMA|LOCAL|FONTE|CONDIC|ATA|CONTRATO)"
)
NUM = re.compile(r"^[\s\[|_“\"\'’]*(\d{1,2})\s*(?:\.0)?\s*[.,)\-–—:]*\s*[-–—]?\s*(.*\S)\s*$")


def limpa(txt):
    """linhas com a pagina, sem cabecalho nem rodape que se repete nas paginas"""
    pgs = txt.split("\f")
    n = len(pgs)
    c = Counter()
    for p in pgs:
        c.update({re.sub(r"\d+", "#", re.sub(r"\s+", " ", l.strip())) for l in p.split("\n") if l.strip()})
    L = []
    for k, p in enumerate(pgs, 1):
        for l in p.split("\n"):
            if not l.strip():
                continue
            ch = re.sub(r"\d+", "#", re.sub(r"\s+", " ", l.strip()))
            if n >= 4 and c[ch] >= max(3, 0.4 * n):
                continue
            L.append((k, l.rstrip()))
    return L


def candidatos(L):
    C = []
    for i, (p, l) in enumerate(L):
        # numero sozinho na linha, com o titulo em maiusculas na linha de baixo
        if (
            re.match(r"^\s*\d{1,2}\s*[.)]\s*$", l)
            and i + 1 < len(L)
            and L[i + 1][1].strip().isupper()
            and not re.match(r"^\s*\d", L[i + 1][1])
        ):
            l = l.rstrip() + " " + L[i + 1][1].strip()
        if re.match(r"^\W*(l|I|sb|i|t|L)\s*[.,]\s+OB[JI]ETO\W*$", l):
            l = "1. OBJETO"
        m = NUM.match(l)
        if not m:
            continue
        num, t = int(m[1]), m[2].strip()
        if num == 0 or re.match(r"^\d", t):
            continue
        if not re.match(r'^[A-Za-zÀ-ÿ"“(]', t):
            continue
        s = sa(t)
        letras = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
        if len(letras) < 4:
            continue
        maius = sum(c.isupper() for c in letras) / len(letras)
        tab = len(re.findall(r"\S\s{3,}\S", l.strip()[2:]))
        nota = 0.0
        cab = t.split(":")[0] if ":" in t[:80] else t
        mb = sum(c.isupper() for c in re.sub(r"[^A-Za-zÀ-ÿ]", "", cab)) / max(1, len(re.sub(r"[^A-Za-zÀ-ÿ]", "", cab)))
        if max(maius, mb) > 0.85:
            nota += 3
        elif re.match(r"^[A-ZÀ-Ý]", t) and len(t) < 90:
            nota += 1
        else:
            nota -= 1.5
        if CHAVE.search(sa(cab)):
            nota += 2
        if len(cab) > 140:
            nota -= 2
        if tab >= 1:
            nota -= 0.4 * min(tab, 4) if CHAVE.search(sa(cab)) and max(maius, mb) > 0.85 else 2.5 * tab
        if re.search(r"[;,]$", t):
            nota -= 2
        if "R$" in t:
            nota -= 3
        if re.search(r"\.{4,}\s*\d*$|\s\d{1,3}$", t) and maius > 0.5:
            nota -= 1
        if re.match(
            r"^(DE|DO|DA)?\s*(JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)",
            s,
        ):
            continue
        if re.match(
            r"^(UNIDADES?|UN|DIAS?|MESES|HORAS?|ANOS?|KG|M2|M²|CM|MM|LITROS?|CAIXAS?|PACOTES?|FRASCOS?|COMPRIMIDOS?)\b",
            s,
        ):
            continue
        C.append(dict(i=i, p=p, n=num, t=t, nota=nota))
    return C


def cadeia(C, ini=1):
    """programacao dinamica: numeros crescentes, cada numero pulado custa 2, comecar acima de 1 custa 2 por numero"""
    C = [c for c in C if c["nota"] > -1]
    if not C:
        return []
    M = []
    A = []
    for j, c in enumerate(C):
        b = c["nota"] - 2.0 * (c["n"] - ini) if c["n"] - ini < 6 else -99
        a = -1
        for k in range(j):
            d = c["n"] - C[k]["n"]
            if 1 <= d <= 6 and C[k]["i"] < c["i"]:
                v = M[k] + c["nota"] - 2.0 * (d - 1)
                if v >= b:
                    b, a = v, k
        M.append(b)
        A.append(a)
    j = max(range(len(C)), key=lambda x: (M[x], x))
    out = []
    while j != -1:
        out.append(C[j])
        j = A[j]
    return out[::-1]


def sem_indice(C):
    """tira o indice: 7 ou mais titulos seguidos, numeros crescentes, a ate 4 linhas um do outro"""
    fora = set()
    k = 0
    while k < len(C):
        j = k
        while j + 1 < len(C) and C[j + 1]["i"] - C[j]["i"] <= 4 and 1 <= C[j + 1]["n"] - C[j]["n"] <= 3:
            j += 1
        if j - k + 1 >= 7:
            fora |= set(range(k, j + 1))
        k = j + 1
    return [c for x, c in enumerate(C) if x not in fora]


def titulo(L, c):
    """junta a continuacao do titulo quando ele quebra em duas linhas em maiusculas"""
    t = c["t"]
    i = c["i"] + 1
    while i < len(L) and len(t) < 200 and not t.rstrip().endswith((":", ".")):
        l = L[i][1].strip()
        lt = re.sub(r"[^A-Za-zÀ-ÿ]", "", l)
        if len(lt) < 3 or re.match(r"^\d", l) or not all(x.isupper() for x in lt) or not t.isupper():
            break
        t += " " + l
        i += 1
    return re.sub(r"\s+", " ", t).strip(), i


def secs(L, a=0, b=None):
    b = len(L) if b is None else b
    C = candidatos(L[a:b])
    for c in C:
        c["i"] += a
    cad = cadeia(sem_indice(C)) or cadeia(C)
    out = []
    for k, c in enumerate(
        cad[:-1]
    ):  # o corpo acaba em DISPOSICOES GERAIS ou ANEXOS: salto de numero depois disso e tabela
        if re.match(r"^(DAS )?(DISPOSICOES (GERAIS|FINAIS)|ANEXOS)\b", sa(c["t"])) and cad[k + 1]["n"] - c["n"] > 1:
            cad = cad[: k + 1]
            break
    for k, c in enumerate(cad):
        t, i = titulo(L, c)
        f = cad[k + 1]["i"] if k + 1 < len(cad) else b
        out.append(dict(n=c["n"], titulo=t, pagina=c["p"], ini=c["i"], fim=f, corpo_ini=i, nota=c["nota"]))
    return out


def secoes(txt):
    L = limpa(txt)
    return L, secs(L)


ROTULO = re.compile(r"^\s*([A-ZÀ-Ý][A-Za-zÀ-ÿ ºª./]{1,40}?)\s*:\s*(.*)$")
CARIMBO = re.compile(r"^\s*(\d{6,}|\d{4,}(\s|$)|\d{4}\.\d{2}\.\d{2})")


def rotulos(txt):
    """Seções do termo de ratificação e da autorização de contratação direta, que não são numeradas: cada uma começa
    num rótulo no começo da linha, seguido de dois-pontos (Objeto:, Dotação Orçamentária:, Despacho:). O rótulo tem até
    5 palavras, sem número. O carimbo da assinatura digital (o nome seguido do CPF, inteiro ou partido em pedaços de 4
    ou mais algarismos, e Dados: seguido da data) não é rótulo. O texto que veio numa linha só é quebrado antes de cada
    rótulo em maiúsculas."""
    if txt.count("\n") < 3:
        txt = re.sub(r"\s+(?=[A-ZÀ-Ý][A-ZÀ-Ý ]{2,40}:)", "\n", txt)
    M = []
    for p, l in limpa(txt):
        m = ROTULO.match(l)
        if m and len(m[1].split()) <= 5 and not re.search(r"\d|\s{3,}", m[1]) and not CARIMBO.match(m[2]):
            M.append((p, m[1].strip() + ":", True))
            if m[2].strip():
                M.append((p, m[2].rstrip(), False))
        else:
            M.append((p, l, False))
    L = [(p, l) for p, l, _ in M]
    ini = [i for i, x in enumerate(M) if x[2]]
    out = []
    for k, i in enumerate(ini):
        f = ini[k + 1] if k + 1 < len(ini) else len(M)
        out.append(dict(n=k + 1, titulo=M[i][1], pagina=M[i][0], ini=i, fim=f, corpo_ini=i + 1, nota=0))
    return L, out
