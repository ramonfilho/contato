#!/usr/bin/env python3
"""Conferência de 24/10/2026, contagens: RPPS pela lista oficial ligada pelo CNPJ do ente (e não pelo nome), hospital
com orçamento próprio no Brasil, co-compra do consórcio só com matrizes, e a distribuição inteira de compradores por
cidade de Minas. python3 puro.

Rode: python3 -I contagens.py contagens_2026-10-24.json
"""
import csv
import json
import collections as C
import os
import sys

D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.dirname(os.path.dirname(D))
FAIXAS = ("ate20", "20a100", "mais100")
REDE = ("FUNDACAO MUNICIPAL DE SAUDE DE", "FUNDACAO MUNICIPAL DE SAUDE E ASSISTENCIA", "FUMESC", "FUNDACAO DE SAUDE TRES MARIAS")


def hosp_ok(x):
    return x["natureza"] != "1031" and not any(r in x["razao_social"] for r in REDE)


out = {}
rp = list(csv.DictReader(open(f"{R}/dados/sistemas/rpps/cnpj_ente_ug_2025-07-31.csv", encoding="utf-8-sig"), delimiter=";"))
out["rpps_regime"] = dict(C.Counter(x["REGIME"] for x in rp))
out["rpps_situacao"] = dict(C.Counter(x["Situação"] for x in rp))
vigente = {x["CNPJ_ENTE"] for x in rp if x["REGIME"] == "RPPS"}  # 2.131 entes, 27 deles estados
for reg in ("MG", "BR"):
    fino = list(csv.DictReader(open(f"{D}/{reg}_fino_2026-10-24_cnpjs_classificados.csv", encoding="utf-8")))
    mun = {x["codigo_ibge"]: x for x in csv.DictReader(open(f"{D}/{reg}_fino_2026-10-24_por_municipio.csv", encoding="utf-8"))}
    pref_cnpj = {x["cnpj"]: x["codigo_ibge"] for x in fino if x["tipo"] == "prefeitura"}
    rpps_cid = {pref_cnpj[c] for c in vigente if c in pref_cnpj}
    sem_par = [c for c in vigente if c not in pref_cnpj]
    def faixa(s):
        k = C.Counter(mun[i]["faixa"] for i in s if i in mun)
        return {f: k.get(f, 0) for f in FAIXAS}
    hosp = {x["codigo_ibge"] for x in fino if x["tipo"] == "hospital_fundacao_saude" and hosp_ok(x)}
    hosp_todos = {x["codigo_ibge"] for x in fino if x["tipo"] == "hospital_fundacao_saude"}
    out[reg] = {"rpps_vigente_cidades": len(rpps_cid), "rpps_por_faixa": faixa(rpps_cid),
                "rpps_entes_sem_prefeitura_no_cadastro": len(sem_par),
                "hosp_estrito_cidades": len(hosp), "hosp_estrito_por_faixa": faixa(hosp),
                "hosp_todos_cidades": len(hosp_todos), "hosp_todos_por_faixa": faixa(hosp_todos)}
    if reg == "MG":
        # distribuição inteira: prefeitura, câmara, fundo de saúde, SAAE (121), RPPS oficial e hospital com orçamento próprio
        tem = C.defaultdict(set)
        for x in fino:
            if x["tipo"] in ("camara", "fundo_saude", "saae", "fundo_assistencia"):
                tem[x["tipo"]].add(x["codigo_ibge"])
        dist = C.Counter()
        dist_sem_saude = C.Counter()
        dist_com_fmas = C.Counter()
        for i in mun:
            base = 1 + (i in tem["camara"]) + (i in tem["saae"]) + (i in rpps_cid) + (i in hosp)
            dist_sem_saude[base] += 1
            dist[base + (i in tem["fundo_saude"])] += 1
            dist_com_fmas[base + (i in tem["fundo_saude"]) + (i in tem["fundo_assistencia"])] += 1
        out["MG"]["distribuicao_com_saude"] = dict(sorted(dist.items()))
        out["MG"]["distribuicao_sem_saude"] = dict(sorted(dist_sem_saude.items()))
        out["MG"]["distribuicao_com_saude_e_fmas"] = dict(sorted(dist_com_fmas.items()))
        n = len(mun)
        out["MG"]["media_com_saude"] = round(sum(k * v for k, v in dist.items()) / n, 3)
        out["MG"]["media_sem_saude"] = round(sum(k * v for k, v in dist_sem_saude.items()) / n, 3)
        # pares SAAE: quantas cidades têm SAAE e o tipo de natureza
        # consórcio: co-compra só com matrizes
        compras = json.load(open(f"{D}/pncp/compras_classificadas_mg.json", encoding="utf-8"))
        cn = {x["cnpj"]: x for x in fino}
        pref = {cn[c["cnpj"]]["codigo_ibge"] for c in compras if c["cnpj"] in cn and cn[c["cnpj"]]["tipo"] == "prefeitura"
                and any(not g.startswith("G9") for g in c["grupos"])}
        cons = {x["cnpj"] for x in fino if x["tipo"] == "consorcio" and x["matriz"] == "1" and x["codigo_ibge"] in pref}
        comp = {c["cnpj"] for c in compras if c["cnpj"] in cons and any(not g.startswith("G9") for g in c["grupos"])}
        cons_todos = {x["cnpj"] for x in fino if x["tipo"] == "consorcio" and x["matriz"] == "1"}
        comp_todos = {c["cnpj"] for c in compras if c["cnpj"] in cons_todos and any(not g.startswith("G9") for g in c["grupos"])}
        out["MG"]["consorcio_matrizes"] = len(cons_todos)
        out["MG"]["consorcio_compraram_matrizes"] = len(comp_todos)
        out["MG"]["consorcio_co_compra"] = {"base": len(cons), "compraram": len(comp), "taxa": round(len(comp) / len(cons), 4)}
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
