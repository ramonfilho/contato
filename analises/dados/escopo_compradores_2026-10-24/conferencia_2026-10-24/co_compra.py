#!/usr/bin/env python3
"""Conferência de 24/10/2026: co-compra medida no PNCP de Minas (2024 a 2026), SAAE e hospital pela natureza jurídica,
distribuição inteira de compradores por cidade e RPPS do Brasil pela lista oficial. python3 puro.

Rode: python3 -I co_compra.py co_compra_2026-10-24.json
"""
import csv
import json
import collections as C
import os
import sys

D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # dados/escopo_compradores_2026-10-24
R = os.path.dirname(os.path.dirname(D))  # estrategia/escritorio_2026-10
fino = {x["cnpj"]: x for x in csv.DictReader(open(f"{D}/MG_fino_2026-10-24_cnpjs_classificados.csv", encoding="utf-8"))}
mun = {x["codigo_ibge"]: x for x in csv.DictReader(open(f"{D}/MG_fino_2026-10-24_por_municipio.csv", encoding="utf-8"))}
compras = json.load(open(f"{D}/pncp/compras_classificadas_mg.json", encoding="utf-8"))
FAIXAS = ("ate20", "20a100", "mais100")


def nucleo(grupos):
    return any(not g.startswith("G9") for g in grupos)


# quem comprou, pelo tipo da classificação fina (CNPJ do órgão)
comp = C.defaultdict(list)
for c in compras:
    f = fino.get(c["cnpj"])
    if f and nucleo(c["grupos"]):
        comp[f["tipo"]].append((f["codigo_ibge"], c))
pref = {i for i, _ in comp["prefeitura"]}
out = {"prefeituras_compradoras": len(pref)}

REDE = ("FUNDACAO MUNICIPAL DE SAUDE DE", "FUNDACAO MUNICIPAL DE SAUDE E ASSISTENCIA", "FUMESC", "FUNDACAO DE SAUDE TRES MARIAS")


def hosp_ok(x):
    """Hospital com orçamento próprio: fora a natureza 1031 (órgão da administração direta) e fora a fundação municipal
    de saúde que toca a rede inteira (essa é a própria Saúde da cidade)."""
    return x["natureza"] != "1031" and not any(r in x["razao_social"] for r in REDE)


def cidades(t, filtro=None):
    return {x["codigo_ibge"] for x in fino.values() if x["tipo"] == t and (filtro is None or filtro(x))}


FILTRO = {"saae_autarquia": lambda x: x["natureza"] == "1120", "hosp_estrito": hosp_ok}
MAPA = {"camara": "camara", "saae": "saae", "saae_autarquia": "saae", "rpps": "rpps",
        "hosp": "hospital_fundacao_saude", "hosp_estrito": "hospital_fundacao_saude"}
existe = {k: cidades(t, FILTRO.get(k)) for k, t in MAPA.items()}
cc = {}
for k, t in MAPA.items():
    base = existe[k].intersection(pref)
    filt = FILTRO.get(k)
    lista = [(i, c) for i, c in comp[t] if i in base and (filt is None or filt(fino[c["cnpj"]]))]
    compr = {i for i, _ in lista}
    cc[k] = {"base": len(base), "compraram": len(compr), "co_compra": round(len(compr) / len(base), 4) if base else None,
             "compras": [{"mun": c["mun"], "valor": c["valor"], "grupos": c["grupos"], "modal": c["modal"],
                          "objeto": c["objeto"][:170], "url": c["url"]} for i, c in lista]}
# consórcio: sede numa cidade cuja prefeitura comprou
cons = {k: x for k, x in fino.items() if x["tipo"] == "consorcio"}
cons_base = {k for k, x in cons.items() if x["codigo_ibge"] in pref}
cons_compr = {c["cnpj"] for c in compras if c["cnpj"] in cons_base and nucleo(c["grupos"])}
cc["consorcio"] = {"base": len(cons_base), "compraram": len(cons_compr),
                   "co_compra": round(len(cons_compr) / len(cons_base), 4) if cons_base else None,
                   "existem_no_fino": len(cons), "matrizes": sum(1 for x in cons.values() if x["matriz"] == "1"),
                   "compras": [{"orgao": c["orgao"], "valor": c["valor"], "grupos": c["grupos"], "objeto": c["objeto"][:120]}
                               for c in compras if c["cnpj"] in cons_base and nucleo(c["grupos"])]}
out["co_compra"] = cc


def por_faixa(s):
    r = C.Counter(mun[i]["faixa"] for i in s if i in mun)
    return {f: r.get(f, 0) for f in FAIXAS}


for k in existe:
    out[f"existe_{k}_por_faixa_MG"] = por_faixa(existe[k])
out["hosp_estrito_cidades"] = sorted(mun[i]["municipio"] for i in existe["hosp_estrito"])
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, v in cc.items():
    print(k, "base", v["base"], "compraram", v["compraram"], "co-compra", v["co_compra"])
print({k: v for k, v in out.items() if k not in ("co_compra",)})
