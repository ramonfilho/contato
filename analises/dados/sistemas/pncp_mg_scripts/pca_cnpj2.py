import json, os, sys, time, urllib.request, urllib.error
# PCA por CNPJ, janela de atualizacao 18/10/2025 a 17/10/2026, 1 pedido a cada 3 s, retoma de onde parou.
D = "/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_pca/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
BUD = float(sys.argv[1]); MAXP = int(sys.argv[2])
DI, DF = "20251018", "20261017"
t0 = time.time()
SF = D + "pca_12m.json"
res = json.load(open(SF)) if os.path.exists(SF) else {}
for f in ("pca_por_cnpj.json", "pca_por_cnpj_w1.json"):
    for c, v in json.load(open(D + f)).items():
        if c not in res and v["http"] in (200, 204): res[c] = v
ent = json.load(open(D + "mg_entes.json"))
LOG = D + "pca_erros2.log"
def get(url):
    for a in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90) as r:
                b = r.read()
                return (204, None) if (r.status == 204 or not b) else (r.status, json.loads(b))
        except urllib.error.HTTPError as e:
            open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} HTTP {e.code} {url}\n")
            if e.code == 429: time.sleep(8 + 8 * a); continue
            if e.code >= 500: time.sleep(4); continue
            return e.code, None
        except Exception as ex:
            open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} EXC {ex} {url}\n"); time.sleep(4)
    return -1, None
feitos = 0
for x in ent:
    c = x["cnpj"]
    if c in res: continue
    if time.time() - t0 > BUD: break
    out = {"planos": {}, "itens": 0, "valor": {}, "paginas": 0, "total_itens_api": None, "truncado": False, "http": 200}
    p = 1
    while True:
        code, d = get(f"https://pncp.gov.br/api/consulta/v1/pca/atualizacao?dataInicio={DI}&dataFim={DF}&cnpj={c}&pagina={p}&tamanhoPagina=500")
        time.sleep(3)
        if code == 204: out["http"] = 204 if p == 1 else 200; break
        if code != 200: out["http"] = code; break
        out["total_itens_api"] = d["totalRegistros"]; out["paginas"] = d["totalPaginas"]
        for pl in d["data"]:
            k = pl["idPcaPncp"]; out["planos"][k] = {"ano": pl["anoPca"], "unidade": pl["nomeUnidade"], "pub": pl["dataPublicacaoPNCP"][:10]}
            for it in pl.get("itens", []):
                out["itens"] += 1
                a = str(pl["anoPca"]); out["valor"][a] = out["valor"].get(a, 0) + (it.get("valorTotal") or 0)
        if d["paginasRestantes"] <= 0: break
        if p >= MAXP: out["truncado"] = True; break
        p += 1
    if out["http"] in (-1, 429) or out["http"] >= 500: continue
    res[c] = out; feitos += 1
    json.dump(res, open(SF, "w"))
print("CNPJs com resultado:", len(res), "de", len(ent), "feitos nesta execucao:", feitos, "elapsed", round(time.time() - t0))
