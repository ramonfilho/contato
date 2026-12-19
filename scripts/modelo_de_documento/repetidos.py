"""O mesmo documento repetido entre as duas fontes conta uma vez só, e 5 termos ficam de reserva para a prova.

1- pares: semelhança de Jaccard entre as sequências de 6 palavras de cada par de documentos do mesmo tipo.
2- numeros: número do processo, do edital e da modalidade, lidos do começo do edital e do aviso.
3- unicos: dois documentos são o mesmo quando a semelhança passa de 0,97 sem número de processo diferente, quando têm o
   mesmo número na mesma secretaria, ou quando são da mesma compra com semelhança de 0,7 ou mais. O grupo fica
   representado pela versão mais nova do piloto.
4- reserva: 5 termos sorteados com a semente 20261219, fora dos que o leitura_modelos.json já trazia, ficam fora da
   conta para a prova.
As correções de tipo e de secretaria vêm do revisado_a_mao.json, na mesma ordem em que foram feitas: o tipo depois do
agrupamento e antes do sorteio, a secretaria depois do sorteio.
"""

import itertools
import random
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from scripts.modelo_de_documento.classifica import sa

SEMENTE_DA_RESERVA = 20261219


def _sh(t, k=6):
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))
    w = re.findall(r"[a-z0-9]+", t)
    return {hash(" ".join(w[i : i + k])) for i in range(len(w) - k + 1)}


def pares(docs, txt):
    D = [d for d in docs if d["tipo"] in ("tr", "etp", "edital", "aviso")]
    H = {d["id"]: _sh((Path(txt) / f"{d['id']}.txt").read_text()) for d in D}
    out = []
    for a, b in itertools.combinations(D, 2):
        x, y = H[a["id"]], H[b["id"]]
        i = len(x & y)
        j = i / max(1, len(x | y))
        c = i / max(1, min(len(x), len(y)))
        if j > 0.4 and a["tipo"] == b["tipo"]:
            out.append((round(j, 2), round(c, 2), a["id"], b["id"], a["tipo"]))
    return out


def chaves(t):
    c = re.sub(r"\s+", " ", sa(t)[:9000])
    r = {}
    for k, p in dict(
        proc=r"PROCESSO (?:ADMINISTRATIVO |LICITATORIO )*(?:DE LICITACAO )?(?:NUMERO|N)?\W{0,6}(\d{1,3}) ?/ ?(20\d\d)",
        ed=r"(?:EDITAL (?:DE LICITACAO )?(?:NUMERO|N)?|EDITAL)\W{0,6}(\d{1,3}) ?/ ?(20\d\d)",
        mod=r"(?:PREGAO ELETR\w+|CONCORRENCIA \w+|DISPENSA ELETR\w+|CREDENCIAMENTO|CHAMAMENTO PUBLICO|CHAMADA PUBLICA"
        r"|PREGAO PRESENCIAL)\W{0,3}(?:NUMERO|N)?\W{0,6}(\d{1,3}) ?/ ?(20\d\d)",
    ).items():
        m = re.search(p, c)
        r[k] = f"{int(m[1])}/{m[2]}" if m else None
    return r


def numeros(docs, txt):
    for d in docs:
        if d["tipo"] in ("edital", "aviso"):
            d["num"] = chaves((Path(txt) / f"{d['id']}.txt").read_text())


def unicos(docs, lista_de_pares):
    """Grava grupo e repetido_de em cada documento."""
    por_id = {d["id"]: d for d in docs}
    P = {}
    for j, c, a, b, t in lista_de_pares:
        P[tuple(sorted((a, b)))] = j
    pai = {i: i for i in por_id}

    def r(x):
        while pai[x] != x:
            x = pai[x]
        return x

    def compra(i):
        return i.rsplit("-", 1)[0] if i.startswith("pncp") else i

    L = list(por_id.values())
    for i, a in enumerate(L):
        for b in L[i + 1 :]:
            if a["tipo"] != b["tipo"] or a["tipo"] in ("outro",):
                continue
            j = P.get(tuple(sorted((a["id"], b["id"]))), 0)
            na, nb = a.get("num") or {}, b.get("num") or {}
            mesmo_num = (
                bool(
                    na.get("proc")
                    and na["proc"] == nb.get("proc")
                    or na.get("ed")
                    and na["ed"] == nb.get("ed")
                    and na.get("mod") == nb.get("mod")
                )
                and a["secretaria"] == b["secretaria"]
            )
            difere = bool(na.get("proc") and nb.get("proc") and na["proc"] != nb["proc"])
            mesma = compra(a["id"]) == compra(b["id"])
            if (j >= 0.97 and not difere) or mesmo_num or (mesma and j >= 0.7):
                pai[r(b["id"])] = r(a["id"])
    g = defaultdict(list)
    for i in por_id:
        g[r(i)].append(i)

    # representa o grupo a versão mais nova do piloto (maior número de compra e de documento)
    def ordem(i):
        d = por_id[i]
        p = i.split("-")
        return (
            d["extracao"] == "nativo",
            i.startswith("pncp"),
            [int(x) for x in (p[3], p[2], p[4])] if i.startswith("pncp") else [0],
        )

    for ids in g.values():
        ids.sort(key=ordem, reverse=True)
        for i in ids:
            por_id[i]["grupo"] = ids[0]
            por_id[i]["repetido_de"] = None if i == ids[0] else ids[0]


def reserva(docs, revisado):
    """Aplica o tipo corrigido à mão, sorteia os 5 termos de reserva e aplica a secretaria corrigida à mão."""
    por_id = {d["id"]: d for d in docs}
    for i, t in revisado["tipo_corrigido"]["documentos"].items():
        por_id[i]["tipo"] = t
    u = [d for d in docs if not d["repetido_de"]]
    lidos = {d["grupo"] for d in docs if d["id"].startswith("mod-")}  # termos que o leitura_modelos.json já trazia
    cand = sorted(d["id"] for d in u if d["tipo"] == "tr" and d["id"] not in lidos)
    res = sorted(random.Random(SEMENTE_DA_RESERVA).sample(cand, 5))
    for d in docs:
        d["reserva"] = d["grupo"] in res
    for i, s in revisado["secretaria_corrigida"]["documentos"].items():
        por_id[i]["secretaria"] = s
    return res
