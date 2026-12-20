"""Conta secoes por estrutura, acha as frases que se repetem e os campos que mudam."""

import re
import statistics
from collections import Counter, defaultdict

from scripts.modelo_de_documento.segmenta import sa
from scripts.modelo_de_documento.titulos import norma
from scripts.modelo_de_documento.estruturas import assunto, slug
from scripts.modelo_de_documento.grupos import representantes
from scripts.modelo_de_documento.itens import itens, fichas, chave, parecido, PONT

LIXO = re.compile(
    r"^\W*(PREFEITURA DE CONTAGEM|PREFEITURA DO MUNICIPIO|ESTADO DE MINAS( GERAIS)?|FOLHA:?|FL\.?|RUBRICA|PAGINA \d+|PAG\.? ?\d+|TERMO DE REFERENCIA ?/ ?PROJETO BASICO|SIMPLIFICADO|COMPLETO|\d{1,3} ?/ ?\d{1,3}|\d{1,3}|SUS)\W*$"
)
MEIO = re.compile(
    r"\s*(PREFEITURA DE CONTAGEM\s+)?TERMO DE REFER[ÊE]NCIA\s*/\s*PROJETO B[ÁA]SICO(\s+Estado de Minas Gerais)?(\s+(COMPLETO|SIMPLIFICADO))?\s*"
)


def limpa(linhas):
    R = []
    for l in linhas:
        l = MEIO.sub(" ", l)
        s = sa(re.sub(r"\s+", " ", l).strip())
        s2 = re.sub(
            r"(PREFEITURA DE CONTAGEM|ESTADO DE MINAS GERAIS|TERMO DE REFERENCIA ?/ ?PROJETO BASICO|SIMPLIFICADO|COMPLETO|FOLHA:?)",
            "",
            s,
        )
        if not re.sub(r"[\W\d]", "", s2) and s != s2:
            continue
        if LIXO.match(s):
            continue
        R.append(l)
    return R


def anexos(t):
    """lista de anexos que veio colada no titulo volta para o texto da secao"""
    m = re.match(r"^(?:D?OS )?ANEXOS (ANEXO I\b.*)$", re.sub(r"\s+", " ", t))
    return re.sub(r"\s+(?=ANEXO [IVX]+\b)", "\n", m[1]).split("\n") if m else []


def titulo_limpo(t):
    t = re.sub(r"\s+", " ", MEIO.sub(" ", t))
    t = re.sub(r"\s*PREFEITURA D[EO] (MUNIC[ÍI]PIO DE )?CONTAGEM.*$", "", t)
    t = re.sub(r"^((?:D[OA]S? )?OBJETO)\b(?! DA CONTRATA).*$", r"\1", t)
    t = re.sub(r"^(IDENTIFICA[ÇC][ÃA]O DAS [ÁA]REAS REQUISITANTE E T[ÉE]CNICA)\b.*$", r"\1", t)
    t = re.sub(r"^((?:D?OS )?ANEXOS) ANEXO I\b.*$", r"\1", t)
    t = re.sub(
        r"^(DE ACORDO DA SUPERINTEND[ÊE]NCIA|(?:DA )?APROVA[ÇC][ÃA]O DO ORDENADOR D[AE]S? DESPESAS?)\b.*$", r"\1", t
    )  # nome do servidor colado no titulo
    return re.sub(r"\s*[.:;\-–]+\s*$", "", t).strip()


def secoes_da_estrutura(tipo, D):
    """por documento: lista de (chave_da_secao, titulo, n, linhas)"""
    m = representantes(D)
    cc = Counter()
    tot = Counter()
    P = []
    for x in D:
        L = []
        for y in x["secoes"]:
            t = norma(titulo_limpo(y["titulo"]))
            a = assunto(tipo, t, y["n"], None)
            L.append(
                [
                    a or slug(m.get(norma(y["titulo"]), t)),
                    titulo_limpo(y["titulo"]),
                    y["n"],
                    limpa(anexos(y["titulo"]) + y["linhas"]),
                    slug(m.get(norma(y["titulo"]), t)),
                    y["pagina"],
                ]
            )
        P.append(L)
        c = Counter(l[0] for l in L)
        for k, v in c.items():
            tot[k] += 1
            cc[k] += v > 1
    # mesmo assunto duas vezes no mesmo documento em 1 de cada 4 ou mais: cada titulo vira uma secao
    for L in P:
        vistos = set()
        for l in L:
            if cc[l[0]] >= max(1, 0.25 * tot[l[0]]) and cc[l[0]]:
                l[0] = l[4]
            while l[0] in vistos:
                l[0] += "_2"
            vistos.add(l[0])
    return P


def ordena(P, K):
    antes = Counter()
    for L in P:
        ks = [l[0] for l in L if l[0] in K]
        for i, a in enumerate(ks):
            for b in ks[i + 1 :]:
                antes[a, b] += 1
    pos = {k: statistics.mean([i / len(L) for L in P for i, l in enumerate(L) if l[0] == k]) for k in K}
    R = sorted(K, key=lambda k: pos[k])
    for _ in range(len(R)):  # troca vizinhos enquanto a maioria dos documentos disser o contrario
        mudou = False
        for i in range(len(R) - 1):
            if antes[R[i + 1], R[i]] > antes[R[i], R[i + 1]]:
                R[i], R[i + 1] = R[i + 1], R[i]
                mudou = True
        if not mudou:
            break
    return R


def frases(ocs, n_docs):
    """ocs: [(doc, posicao, texto)]. Devolve frases vistas em metade ou mais dos documentos que tem a secao"""
    G = {}
    for d, p, t in ocs:
        f = fichas(t)
        k = chave(f)
        if len(k) > 1 or (k and len(k[0]) > 5):
            G.setdefault(k, []).append((d, p, t, f))
    U = sorted(G, key=lambda k: (-len({o[0] for o in G[k]}), -len(k)))
    cl = []
    for k in U:
        melhor = None
        mr = 0
        for c in cl:
            r = parecido(k, c[0], 0.85)
            if r > mr:
                mr = r
                melhor = c
            if r == 1:
                break
        if melhor:
            melhor[1].extend(G[k])
        else:
            cl.append([k, list(G[k])])
    minimo = max(3, n_docs / 2)
    R = []
    nd = lambda o: len({x[0] for x in o})
    # segunda passada: frase de mesmo comeco e fim com um trecho do meio que muda
    cl.sort(key=lambda c: -nd(c[1]))
    resto = [c for c in cl if nd(c[1]) < minimo and len(c[0]) >= 8]
    cl = [c for c in cl if nd(c[1]) >= minimo]
    novo = []
    for k, o in resto:
        melhor = None
        mr = 0
        for c in novo:
            r = parecido(k, c[0], 0.68)
            if r > mr:
                mr = r
                melhor = c
        if melhor:
            melhor[1].extend(o)
        else:
            novo.append([k, list(o)])
    for c in novo:
        if nd(c[1]) >= minimo:
            m = molde(*c)
            if m["fixas"] >= 8 and m["fixas"] >= 0.6 * len(c[0]):
                cl.append(c)
    for k, o in cl:
        ds = {x[0] for x in o}
        if len(ds) < minimo:
            continue
        R.append(molde(k, o) | {"documentos": len(ds), "pos": statistics.mean(x[1] for x in o), "_docs": ds})
    return sorted(R, key=lambda r: r["pos"])


VN = lambda v: re.sub(r"(?<!\d)0+(?=\d)", "", re.sub(r"[\s.,/\-]", "", sa(v)))


def molde(k, o):
    import difflib

    porlit = Counter(x[2] for x in o if chave(x[3]) == k)
    base = porlit.most_common(1)[0][0]
    B = fichas(base)
    visto = set()
    M = []
    for d, p, t, f in o:
        if d in visto:
            continue
        visto.add(d)
        M.append(f)
    kb = [x[0] for x in B]
    n = len(M)
    ok = [0] * len(B)
    vals = [Counter() for _ in B]
    for f in M:
        for i, j, l in difflib.SequenceMatcher(None, kb, [x[0] for x in f], autojunk=False).get_matching_blocks():
            for q in range(l):
                ok[i + q] += 1
                if len(kb[i + q]) > 2 and kb[i + q][0] == "<":
                    vals[i + q][VN(f[j + q][1]), f[j + q][1]] += 1
    S_ = []
    for i, (kk, lit, esp) in enumerate(B):
        if len(kk) > 2 and kk[0] == "<" and ok[i] >= 0.6 * n:
            c = Counter()
            for (v, _), q in vals[i].items():
                c[v] += q
            lei = kk == "<numero>" and any(
                x[0] in ("LEI", "DECRETO", "ART", "INCISO", "PORTARIA", "INSTRUCAO", "COMPLEMENTAR")
                for x in B[max(0, i - 9) : i]
            )
            if c.most_common(1)[0][1] >= (0.55 if lei else 0.9) * sum(c.values()):
                S_.append(("f", lit, esp, None))
            else:
                mais = Counter()
                for (v, l), q in vals[i].items():
                    mais[v] += q
                nomes = {}
                for (v, l), q in sorted(vals[i].items(), key=lambda z: z[1]):
                    nomes[v] = l
                S_.append(("c", kk[1:-1], esp, [[nomes[v], q] for v, q in mais.most_common(5)]))
        elif ok[i] >= 0.6 * n or (PONT.match(kk) and ok[i] >= 0.4 * n):
            S_.append(("f", lit, esp, None))
        else:
            S_.append(("c", "texto", esp, None))
    # junta campo de texto vizinho, separado por no maximo uma palavra
    J = []
    for s in S_:
        if s[0] == "c" and s[1] == "texto":
            if J and J[-1][0] == "c" and J[-1][1] == "texto":
                continue
            if len(J) > 1 and J[-1][0] == "f" and J[-2][0] == "c" and J[-2][1] == "texto":
                J.pop()
                continue
        J.append(s)
    txt = ""
    campos = []
    for a, l, esp, v in J:
        txt += (" " if esp and txt else "") + (l if a == "f" else "{" + l + "}")
        if a == "c":
            e = {"tipo": l}
            if v and l in ("prazo", "percentual"):
                e["valores_vistos"] = [{"valor": x, "documentos": q} for x, q in v]
            campos.append(e)
    fixas = sum(1 for s in J if s[0] == "f" and re.search(r"\w", s[1]))
    return {"texto": re.sub(r"\s+([,.;:])", r"\1", txt), "campos": campos, "fixas": fixas}


def monta(docs, E):
    g = defaultdict(list)
    for i, e in E.items():
        if e:
            g[e].append(docs[i])
    R = {}
    for e, D in g.items():
        tipo = D[0]["tipo"]
        P = secoes_da_estrutura(tipo, D)
        n = len(D)
        c = Counter(l[0] for L in P for l in L)
        K = [k for k in c if c[k] >= max(2, 0.1 * n)]
        sec = []
        for k in ordena(P, K):
            T = Counter()
            ocs = []
            tem = []
            tam = {}
            for x, L in zip(D, P):
                for l in L:
                    if l[0] != k:
                        continue
                    tem.append(x)
                    it = itens(l[3])
                    tam[x["id"] + x["origem"]] = it
                    T[l[1]] += 1
                    ocs += [(x["id"] + x["origem"], i / max(1, len(it)), t) for i, t in enumerate(it)]
            tn = Counter()
            for t, q in T.items():
                tn[norma(t)] += q
            top = tn.most_common(1)[0][0]
            lit = Counter({t: q for t, q in T.items() if norma(t) == top}).most_common(1)[0][0]
            F = frases(ocs, len(tem))
            sec.append(
                dict(
                    chave=k,
                    titulo=lit,
                    documentos=len(tem),
                    avulsos=sum(x["origem"] == "avulso" for x in tem),
                    titulos=[[t, q] for t, q in tn.most_common()],
                    frases=F,
                    _tem=[x["id"] + x["origem"] for x in tem],
                    _itens=tam,
                )
            )
        raras = Counter(l[1] for L in P for l in L if l[0] not in K)
        R[e] = dict(tipo=tipo, documentos=n, D=D, secoes=sec, raras=raras)
        # abertura: o que vem antes da secao 1
        ocs = []
        tem = 0
        for x in D:
            it = itens(limpa([(a if isinstance(a, str) else a[-1]) for a in x["abertura"]])[:60])
            if it:
                tem += 1
            ocs += [(x["id"] + x["origem"], i / max(1, len(it)), t) for i, t in enumerate(it)]
        R[e]["abertura"] = dict(documentos=tem, frases=frases(ocs, tem) if tem > 1 else [])
    return R
