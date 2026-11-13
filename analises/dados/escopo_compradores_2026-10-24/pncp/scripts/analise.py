#!/usr/bin/env python3
"""Analise da tarefa 03 (quem compra no PNCP), 24/10/2026. Junta a busca de hoje (busca_mg_A/B), os
brutos de 18/10 (q1_contratos_mg.jsonl, outros_sistemas_ia_keep.json, pncp_fundos_mg_contratos.json) e o
censo de contratacoes de 2025 (censo_mg_2025_*), classifica produto pelo objeto e comprador pelo CNPJ,
e grava resultado.json. Uso: python3 -I analise.py (de dentro da pasta pncp/)."""
import json, re, sys, collections, statistics, os
sys.path.insert(0, "scripts")
import classifica as C

D = "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados"
rec = {}
for r in json.load(open(D + "/sistemas/cnpj/mr_orgaos_municipais_MG_2026-10-22.json"))["linhas"]:
    rec[str(r["cnpj"]).zfill(14)] = r
ativos = {k: v for k, v in rec.items() if v.get("situacao_cadastral") == 2 and v.get("identificador_matriz_filial") == 1}
existe = collections.Counter(C.municipal_fino(v) for v in ativos.values())
cidades_existe = collections.defaultdict(set)
for v in ativos.values():
    cidades_existe[C.municipal_fino(v)].add(v.get("codigo_municipio_ibge"))


def carrega_jsonl(p):
    out = []
    for l in open(p):
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return out


docs = {}
for f in ["busca_mg_A.jsonl", "busca_mg_B.jsonl"]:
    for it in carrega_jsonl(f):
        it["_fonte"] = f
        docs.setdefault(it["numero_controle_pncp"], it)
n_busca = len(docs)
extra = 0
for it in carrega_jsonl(D + "/portfolio/q1_contratos_mg.jsonl"):
    if it["numero_controle_pncp"] not in docs:
        it["_fonte"] = "q1_contratos_mg.jsonl"; it["document_type"] = "contrato"; it["data_publicacao_pncp"] = it.get("data_assinatura")
        docs[it["numero_controle_pncp"]] = it; extra += 1
for f in ["outros_sistemas_ia_keep.json", "pncp_fundos_mg_contratos.json"]:
    for it in json.load(open(D + "/portfolio/" + f)):
        if it.get("uf") == "MG" and it.get("numero_controle_pncp") not in docs:
            it["_fonte"] = f; docs[it["numero_controle_pncp"]] = it; extra += 1


def modal(it, t):
    m = C.nz(it.get("modalidade_licitacao_nome") or "")
    if re.search(r"adesao|carona|\bata de registro de precos\b.{0,80}(gerenciad|oriund|orgao gerenciador)", t):
        return "adesao"
    if "dispensa" in m:
        return "dispensa"
    if "inexig" in m:
        return "inexigibilidade"
    if "pregao" in m:
        return "pregao"
    if "concorr" in m:
        return "concorrencia"
    return "outra_ou_sem" if m else "sem_modalidade"


def valor(it):
    if it.get("document_type") == "contrato":
        return it.get("valor_global")
    vh = it.get("valor_total_homologado")
    return vh if vh else it.get("valor_total_estimado")


linhas = []
for k, it in docs.items():
    dt = (it.get("data_publicacao_pncp") or it.get("data_assinatura") or "")[:10]
    if not ("2024-01-01" <= dt <= "2026-10-23"):
        continue
    if it.get("cancelado") or C.nz(it.get("situacao_nome") or "") in ("revogada", "anulada"):
        continue
    gs, t = C.produto((it.get("description") or "") + " " + (it.get("title") or "" if it.get("document_type") != "ata" else ""))
    if not gs:
        continue
    grupo, tipo = C.comprador(it, rec)
    cnpj = (it.get("orgao_cnpj") or "").zfill(14)
    r = rec.get(cnpj)
    ibge = str(r.get("codigo_municipio_ibge")) if r else str(it.get("codigo_ibge") or "")
    linhas.append({"ctrl": k, "doc": it.get("document_type"), "grupos": gs, "comprador_grupo": grupo, "tipo": tipo, "cnpj": cnpj,
                   "orgao": C.conserta(it.get("orgao_nome")), "unidade": C.conserta(it.get("unidade_nome")), "ibge": ibge,
                   "mun": it.get("municipio_nome"), "esfera": it.get("esfera_id"), "poder": it.get("poder_id"),
                   "modal": modal(it, t), "valor": valor(it), "data": dt, "objeto": C.conserta(it.get("description"))[:300],
                   "url": "https://pncp.gov.br/app" + (it.get("item_url") or ""), "fonte": it.get("_fonte")})
json.dump(linhas, open("compras_classificadas_mg.json", "w"), ensure_ascii=False, indent=0)

GR = list(C.G.keys()) + ["G9_qualquer_software_com_ia"]


def agrega(ls):
    res = {}
    for g in GR + ["NUCLEO_G1_a_G8"]:
        sel = [l for l in ls if (g in l["grupos"]) or (g == "NUCLEO_G1_a_G8" and any(x != "G9_qualquer_software_com_ia" for x in l["grupos"]))]
        por = collections.defaultdict(list)
        for l in sel:
            por[l["tipo"]].append(l)
        res[g] = {}
        for tp, xs in sorted(por.items(), key=lambda x: -len({l["cnpj"] for l in x[1]})):
            vs = [l["valor"] for l in xs if l["valor"] and l["valor"] > 0 and l["doc"] == "contrato"]
            ve = [l["valor"] for l in xs if l["valor"] and l["valor"] > 0 and l["doc"] != "contrato"]
            mo = collections.Counter(l["modal"] for l in xs)
            top = sorted(xs, key=lambda l: -(l["valor"] or 0))[:3]
            res[g][tp] = {"compradores": len({l["cnpj"] for l in xs}), "cidades": len({l["ibge"] for l in xs if l["comprador_grupo"] == "municipal"}),
                          "docs": len(xs), "contratos": sum(1 for l in xs if l["doc"] == "contrato"), "contratacoes": sum(1 for l in xs if l["doc"] == "edital"),
                          "atas": sum(1 for l in xs if l["doc"] == "ata"),
                          "contrato_mediana": statistics.median(vs) if vs else None, "contrato_min": min(vs) if vs else None, "contrato_max": max(vs) if vs else None,
                          "contratacao_mediana": statistics.median(ve) if ve else None, "contratacao_min": min(ve) if ve else None, "contratacao_max": max(ve) if ve else None,
                          "modalidade": dict(mo),
                          "top3": [{k: l[k] for k in ("orgao", "unidade", "mun", "valor", "data", "modal", "objeto", "url")} for l in top]}
    return res


res = {"fonte_busca": n_busca, "fonte_extra_18_10": extra, "docs_classificados": len(linhas), "mg": agrega(linhas), "existe_receita": dict(existe),
       "cidades_existe": {k: len(v) for k, v in cidades_existe.items()}}

# carteira por cidade: orgaos municipais distintos (sem consorcio) da mesma cidade comprando G1 a G8
for nome, filtro in [("nucleo_G1_G8", lambda l: any(x != "G9_qualquer_software_com_ia" for x in l["grupos"])), ("G1_a_G5", lambda l: any(x[:2] in ("G1", "G2", "G3", "G4", "G5") for x in l["grupos"]))]:
    cid = collections.defaultdict(dict)
    for l in linhas:
        if l["comprador_grupo"] == "municipal" and filtro(l) and l["ibge"]:
            cid[l["ibge"]][l["cnpj"]] = l["tipo"]
    multi = {c: v for c, v in cid.items() if len(v) >= 2}
    combos = collections.Counter(" + ".join(sorted(set(v.values()))) for v in multi.values())
    tipos_juntos = collections.Counter(t for v in multi.values() for t in set(v.values()))
    exemplos = []
    for c, v in sorted(multi.items(), key=lambda x: -len(x[1]))[:12]:
        mun = next((l["mun"] for l in linhas if l["ibge"] == c), c)
        exemplos.append({"ibge": c, "mun": mun, "orgaos": len(v), "tipos": sorted(v.values())})
    res["carteira_" + nome] = {"cidades_com_compra": len(cid), "cidades_com_2_ou_mais_orgaos": len(multi),
                               "cidades_com_3_ou_mais": sum(1 for v in multi.values() if len(v) >= 3),
                               "combos": combos.most_common(15), "tipos_em_cidades_multi": dict(tipos_juntos), "exemplos": exemplos}

# censo 2025: compra em nome proprio
DISP_ATE = sys.argv[1] if len(sys.argv) > 1 else "2025-06"   # ultimo mes completo das dispensas
PREG_ATE = sys.argv[2] if len(sys.argv) > 2 else "2025-04"   # ultimo mes completo dos pregoes
cen_d = [r for r in carrega_jsonl("censo_mg_2025_dispensa.jsonl") if "2025-01" <= r["pub"][:7] <= DISP_ATE]
cen_p = [r for r in carrega_jsonl("censo_mg_2025_pregao_inex.jsonl") if "2025-01" <= r["pub"][:7] <= PREG_ATE and str(r["mod"]) == "6"]
cen_d4 = [r for r in cen_d if r["pub"][:7] <= PREG_ATE]


def nome_proprio(rows):
    tipos = collections.defaultdict(set)
    fora = collections.Counter()
    for r in rows:
        c = (r["cnpj"] or "").zfill(14)
        v = rec.get(c)
        if v is not None:
            tipos[C.municipal_fino(v)].add(c)
        else:
            fora[(r["esfera"], r["poder"])] += 1
    return {t: {"cnpjs_que_publicaram": len(s), "cnpjs_ativos_na_receita": existe.get(t, 0),
                "fracao": round(len(s) / existe[t], 3) if existe.get(t) else None} for t, s in sorted(tipos.items(), key=lambda x: -len(x[1]))}, dict(fora)


a, fa = nome_proprio(cen_d)
b, fb = nome_proprio(cen_d4 + cen_p)
# unidades de saude, assistencia e educacao dentro do CNPJ da prefeitura
uni = collections.defaultdict(set)
for r in cen_d + cen_p:
    c = (r["cnpj"] or "").zfill(14)
    v = rec.get(c)
    if v is None or C.municipal_fino(v) != "prefeitura":
        continue
    un = C.oc.norm(r.get("uni_nome") or "")
    for k, rx in [("unidade_saude", r"SAUDE"), ("unidade_assistencia", r"ASSISTENCIA|SOCIAL"), ("unidade_educacao", r"EDUCA|FUNDEB|ESCOLA")]:
        if re.search(rx, un):
            uni[k].add(c)
pref_pub = {(r["cnpj"] or "").zfill(14) for r in cen_d + cen_p if rec.get((r["cnpj"] or "").zfill(14)) is not None and C.municipal_fino(rec[(r["cnpj"] or "").zfill(14)]) == "prefeitura"}
res["janelas"] = {"dispensa": "2025-01 a " + DISP_ATE, "pregao_eletronico": "2025-01 a " + PREG_ATE}
res["nome_proprio_dispensa_2025_S1"] = {"contratacoes": len(cen_d), "por_tipo": a, "fora_do_cadastro_municipal_por_esfera_poder": {str(k): v for k, v in fa.items()}}
res["nome_proprio_dispensa_pregao_inex_2025_jan_abr"] = {"contratacoes": len(cen_d4 + cen_p), "por_tipo": b}
res["prefeituras_com_unidade_publicando"] = {"prefeituras_que_publicaram": len(pref_pub), **{k: len(v) for k, v in uni.items()}}

# censo: produto pelo objeto em todas as contratacoes do periodo (sem depender da busca)
cens = []
for r in cen_d + cen_p:
    gs, t = C.produto(r["objeto"])
    if not gs:
        continue
    it = {"orgao_cnpj": r["cnpj"], "orgao_nome": r["orgao"], "esfera_id": r["esfera"], "poder_id": r["poder"]}
    grupo, tipo = C.comprador(it, rec)
    cens.append({"grupos": gs, "tipo": tipo, "grupo": grupo, "cnpj": (r["cnpj"] or "").zfill(14), "mod": r["mod"], "v": r["v_hom"] or r["v_est"],
                 "objeto": r["objeto"][:200], "orgao": r["orgao"], "uni": r["uni_nome"], "ctrl": r["ctrl"]})
json.dump(cens, open("censo_2025_classificado.json", "w"), ensure_ascii=False, indent=0)
cc = {}
for g in GR:
    por = collections.defaultdict(set)
    for x in cens:
        if g in x["grupos"]:
            por[x["tipo"]].add(x["cnpj"])
    cc[g] = {t: len(s) for t, s in sorted(por.items(), key=lambda y: -len(y[1]))}
res["censo_produto_por_tipo"] = {"janela": "dispensas de 2025-01 a " + DISP_ATE + ", pregoes eletronicos de 2025-01 a " + PREG_ATE, "contratacoes_lidas": len(cen_d) + len(cen_p), "por_grupo": cc}
json.dump(res, open("resultado.json", "w"), ensure_ascii=False, indent=1, default=str)
print("busca", n_busca, "extra", extra, "classificados", len(linhas))
for g in GR + ["NUCLEO_G1_a_G8"]:
    print(g, {t: (v["compradores"], v["docs"]) for t, v in res["mg"][g].items()})
for k in ["carteira_nucleo_G1_G8", "carteira_G1_a_G5"]:
    print(k, {kk: vv for kk, vv in res[k].items() if kk not in ("exemplos",)})
print("nome proprio S1", json.dumps(a, ensure_ascii=False))
print("nome proprio jan-abr", json.dumps(b, ensure_ascii=False))
print("fora", fa)
print(res["prefeituras_com_unidade_publicando"])
print("censo", json.dumps(cc, ensure_ascii=False))
