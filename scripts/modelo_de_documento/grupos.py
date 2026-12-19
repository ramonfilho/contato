"""Título representante de cada grupo de títulos iguais, e o agrupamento de documentos por títulos parecidos."""

from collections import Counter

from scripts.modelo_de_documento.titulos import norma, igual


def representantes(docs):
    c = Counter(norma(y["titulo"]) for x in docs for y in x["secoes"])
    reps = []
    mapa = {}
    for t, n in c.most_common():
        r = next((r for r in reps if igual(t, r)), None)
        if r is None:
            reps.append(t)
            r = t
        mapa[t] = r
    return mapa


def agrupa(docs, corte, mapa):
    cj = [frozenset(mapa[norma(y["titulo"])] for y in x["secoes"]) for x in docs]
    g = [[i] for i in range(len(docs))]
    sim = lambda a, b: sum(len(cj[i] & cj[j]) / max(1, len(cj[i] | cj[j])) for i in a for j in b) / (len(a) * len(b))
    while True:
        m, a, b = max(((sim(g[a], g[b]), a, b) for a in range(len(g)) for b in range(a + 1, len(g))), default=(0, 0, 0))
        if m < corte:
            break
        g[a] += g[b]
        del g[b]
    return sorted(g, key=lambda x: -len(x))
