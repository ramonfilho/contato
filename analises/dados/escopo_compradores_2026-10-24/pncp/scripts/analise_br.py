#!/usr/bin/env python3
"""Brasil, so as palavras principais (G1 atendimento por chatbot ou WhatsApp e G2 URA), 24/10/2026.
Fora de MG nao ha cadastro da Receita baixado, entao o tipo municipal vem do nome do orgao (regras de
orgaos_contagem.py aplicadas a razao social que o PNCP devolve) e da esfera. Uso: python3 -I analise_br.py"""
import json, sys, collections, statistics, re
sys.path.insert(0, "scripts")
import classifica as C

docs = {}
for l in open("busca_br_core.jsonl"):
    it = json.loads(l); docs.setdefault(it["numero_controle_pncp"], it)
out = collections.defaultdict(lambda: collections.defaultdict(list))
for k, it in docs.items():
    dt = (it.get("data_publicacao_pncp") or "")[:10]
    if not ("2024-01-01" <= dt <= "2026-10-23") or it.get("cancelado") or C.nz(it.get("situacao_nome") or "") in ("revogada", "anulada"):
        continue
    gs, t = C.produto(it.get("description") or "")
    gs = [g for g in gs if g[:2] in ("G1", "G2")]
    if not gs:
        continue
    nome = C.oc.norm(C.conserta(it.get("orgao_nome")))
    esf = it.get("esfera_id")
    if esf == "M" or (esf == "N" and C.RX_CONS.search(nome)):
        fake = {"razao_social": nome, "codigo_natureza_juridica": "1066" if re.search(r"CAMARA", nome) else ("1244" if re.search(r"PREFEITURA|^MUNICIPIO", nome) else ""), "cnae_fiscal": None}
        tipo = C.municipal_fino(fake)
        if tipo == "exec_outro" and C.RX_EMP.search(nome):
            tipo = "empresa_publica_municipal"
        if C.RX_CONS.search(nome):
            tipo = "consorcio"
    else:
        tipo = C.comprador(it, {})[1]
    for g in gs:
        out[g][tipo].append({"cnpj": it.get("orgao_cnpj"), "uf": it.get("uf"), "v": it.get("valor_global") if it.get("document_type") == "contrato" else (it.get("valor_total_homologado") or it.get("valor_total_estimado")),
                             "doc": it.get("document_type"), "orgao": C.conserta(it.get("orgao_nome")), "mun": it.get("municipio_nome"), "objeto": C.conserta(it.get("description"))[:200],
                             "url": "https://pncp.gov.br/app" + (it.get("item_url") or ""), "mod": it.get("modalidade_licitacao_nome")})
res = {}
for g, por in out.items():
    res[g] = {}
    for tp, xs in sorted(por.items(), key=lambda x: -len({y["cnpj"] for y in x[1]})):
        vs = [x["v"] for x in xs if x["v"] and x["v"] > 0 and x["doc"] == "contrato"]
        res[g][tp] = {"compradores": len({x["cnpj"] for x in xs}), "ufs": len({x["uf"] for x in xs}), "docs": len(xs),
                      "contratos": sum(1 for x in xs if x["doc"] == "contrato"),
                      "contrato_mediana": statistics.median(vs) if vs else None, "contrato_min": min(vs) if vs else None, "contrato_max": max(vs) if vs else None,
                      "top3": sorted(xs, key=lambda x: -(x["v"] or 0))[:3]}
json.dump(res, open("resultado_br_core.json", "w"), ensure_ascii=False, indent=1)
for g in res:
    print(g, {t: (v["compradores"], v["docs"], v["contrato_mediana"]) for t, v in res[g].items()})
