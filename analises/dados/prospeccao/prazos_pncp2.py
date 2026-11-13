#!/usr/bin/env python3
"""Versao curta de prazos_pncp.py (21/10/2026): usa os contratos ja baixados na pasta 1,
busca a compra pelo endpoint api/consulta/v1 com timeout curto e teto de tempo total,
e procura o prazo de implantacao nos arquivos das compras de MG e de dispensas pequenas.
Uso: python3 -I prazos_pncp2.py <raw1> <raw2 vazia> <csv_saida> <txt_saida>"""
import csv, glob, json, os, re, statistics, subprocess, sys, time, urllib.request
from datetime import date
RAW1, RAW2, CSV_OUT, TXT_OUT = sys.argv[1:5]
os.makedirs(RAW2, exist_ok=True)
T0 = time.time(); TETO = 170
def get(url, dest, binario=False, timeout=8):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return open(dest, "rb").read()
    for t in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            open(dest, "wb").write(b); return b
        except Exception as e:
            if "404" in str(e) or "410" in str(e): return None
            time.sleep(1)
    return None
def jget(url, nome):
    b = get(url, os.path.join(RAW2, nome))
    if not b: return None
    try: return json.loads(b.decode("utf-8", "replace"))
    except Exception: return None
def pc(ctrl):
    m = re.match(r"(\d{14})-(\d)-(\d+)/(\d{4})", ctrl or ""); return (m.group(1), int(m.group(3)), int(m.group(4))) if m else None
def d(s):
    try: return date.fromisoformat(str(s)[:10])
    except Exception: return None
def dias(a, b): return (b - a).days if a and b else ""
linhas = []; mg = []
for f in sorted(glob.glob(os.path.join(RAW1, "contrato_*.json"))):
    if time.time() - T0 > TETO: break
    try: c = json.load(open(f))
    except Exception: continue
    p = pc(c.get("numeroControlePncpCompra"))
    if not p: continue
    cnpj, seq, ano = p
    compra = jget(f"https://pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}", f"compra_{cnpj}_{ano}_{seq}.json")
    pub = d(compra.get("dataPublicacaoPncp")) if compra else None
    fecha = d(compra.get("dataEncerramentoProposta")) if compra else None
    ass = d(c.get("dataAssinatura")); ini = d(c.get("dataVigenciaInicio"))
    uf = (c.get("unidadeOrgao") or {}).get("ufSigla"); mun = (c.get("unidadeOrgao") or {}).get("municipioNome")
    linhas.append({"tipo": "contrato", "orgao": (c.get("orgaoEntidade") or {}).get("razaoSocial"), "uf": uf, "municipio": mun,
        "modalidade": compra.get("modalidadeNome") if compra else "", "srp": compra.get("srp") if compra else "",
        "valor_global": c.get("valorGlobal"), "compra_publicada": pub, "propostas_fecham": fecha, "assinado": ass, "vigencia_inicio": ini,
        "dias_publicacao_ate_assinatura": dias(pub, ass), "dias_fim_propostas_ate_assinatura": dias(fecha, ass),
        "url_compra": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}", "objeto": (c.get("objetoContrato") or "")[:120]})
    if compra and (uf == "MG" or (compra.get("modalidadeNome") or "").startswith("Dispensa")):
        mg.append((cnpj, ano, seq, uf, mun, linhas[-1]["url_compra"]))
atas = os.path.join(os.path.dirname(os.path.abspath(__file__)), "precos_atendimento_pncp_atas_2026-10-20.csv")
for r in csv.DictReader(open(atas, encoding="utf-8")):
    if time.time() - T0 > TETO: break
    m = re.match(r"(\d{14}-1-\d+/\d{4})-(\d+)", r["numero_controle_pncp"]); p = pc(m.group(1)) if m else None
    if not p: continue
    cnpj, seq, ano = p
    compra = jget(f"https://pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}", f"compra_{cnpj}_{ano}_{seq}.json")
    pub = d(compra.get("dataPublicacaoPncp")) if compra else None; fecha = d(compra.get("dataEncerramentoProposta")) if compra else None
    ini = d(r["inicio_vigencia"])
    linhas.append({"tipo": "ata", "orgao": r["orgao_nome"], "uf": r["uf"], "municipio": r["municipio"], "modalidade": r["modalidade"], "srp": True,
        "valor_global": r["valor_total_homologado_compra"], "compra_publicada": pub, "propostas_fecham": fecha, "assinado": "", "vigencia_inicio": ini,
        "dias_publicacao_ate_assinatura": dias(pub, ini), "dias_fim_propostas_ate_assinatura": dias(fecha, ini),
        "url_compra": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}", "objeto": (r["descricao"] or "")[:120]})
with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(linhas[0].keys())); w.writeheader(); w.writerows(linhas)
def resumo(nome, vals):
    vals = sorted(v for v in vals if v != "" and v is not None and v >= 0)
    if not vals: print(nome, "n=0"); return
    q = statistics.quantiles(vals, n=4) if len(vals) >= 4 else [vals[0], statistics.median(vals), vals[-1]]
    print(f"{nome}: n={len(vals)} min={vals[0]} p25={q[0]:.0f} mediana={statistics.median(vals):.0f} p75={q[2]:.0f} max={vals[-1]}")
ct = [l for l in linhas if l["tipo"] == "contrato"]
resumo("contratos todos, publicacao->assinatura", [l["dias_publicacao_ate_assinatura"] for l in ct])
resumo("contratos dispensa, publicacao->assinatura", [l["dias_publicacao_ate_assinatura"] for l in ct if str(l["modalidade"]).startswith("Dispensa")])
resumo("contratos pregao, publicacao->assinatura", [l["dias_publicacao_ate_assinatura"] for l in ct if str(l["modalidade"]).startswith("Preg")])
resumo("contratos dispensa, fim propostas->assinatura", [l["dias_fim_propostas_ate_assinatura"] for l in ct if str(l["modalidade"]).startswith("Dispensa")])
resumo("contratos pregao, fim propostas->assinatura", [l["dias_fim_propostas_ate_assinatura"] for l in ct if str(l["modalidade"]).startswith("Preg")])
resumo("atas SRP, publicacao->inicio ata", [l["dias_publicacao_ate_assinatura"] for l in linhas if l["tipo"] == "ata"])
print("MG:", [(l["municipio"], l["modalidade"], l["dias_publicacao_ate_assinatura"]) for l in ct if l["uf"] == "MG"])
# arquivos: prazo de implantacao
pad = re.compile(r"(implanta\w*|instala\w*|configura\w*|ativa\w*)[^.;\n]{0,200}?(\d{1,3})\s*\(?[a-zç]*\)?\s*dias", re.I)
pad2 = re.compile(r"(\d{1,3})\s*\(?[a-zç]*\)?\s*dias[^.;\n]{0,160}?(implanta\w*)", re.I)
out = []; T1 = time.time()
for (cnpj, ano, seq, uf, mun, url) in mg[:14]:
    if time.time() - T1 > 90: break
    arqs = jget(f"https://pncp.gov.br/pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos", f"arquivos_{cnpj}_{ano}_{seq}.json")
    if not arqs: continue
    for a in arqs[:2]:
        u = a.get("url") or a.get("uri")
        if not u: continue
        dest = os.path.join(RAW2, f"doc_{cnpj}_{ano}_{seq}_{a.get('sequencialDocumento',0)}.bin")
        b = get(u, dest, binario=True, timeout=15)
        if not b or len(b) > 10_000_000: continue
        txt = ""
        if b[:4] == b"%PDF":
            try:
                subprocess.run(["pdftotext", "-layout", dest, dest + ".txt"], timeout=40, capture_output=True)
                txt = open(dest + ".txt", encoding="utf-8", errors="replace").read()
            except Exception: txt = ""
        else: txt = b.decode("utf-8", "replace")
        ach = set()
        for m in list(pad.finditer(txt)) + list(pad2.finditer(txt)): ach.add(re.sub(r"\s+", " ", m.group(0))[:300])
        if ach:
            out.append(f"## {mun}/{uf} {url} | {a.get('titulo','')}")
            out += ["- " + s for s in sorted(ach)[:6]] + [""]
open(TXT_OUT, "w", encoding="utf-8").write("\n".join(out))
print("\n".join(out)[:6000])
print("tempo total s:", round(time.time() - T0))
