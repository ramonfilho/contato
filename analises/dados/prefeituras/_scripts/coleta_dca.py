import json, sys, time, urllib.request, urllib.parse, os

ano = int(sys.argv[1])
budget = float(sys.argv[2])
base = "/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_prefeituras/multas"
mg = json.load(open(base + "/entes_mg.json"))
out = f"{base}/dca_ic_{ano}_mg.ndjson"
done = set()
if os.path.exists(out):
    for l in open(out):
        try:
            done.add(json.loads(l)["cod_ibge"])
        except Exception:
            pass
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
t0 = time.time()
n = 0
errs = []
f = open(out, "a")
for e in mg:
    c = e["cod_ibge"]
    if c in done:
        continue
    if time.time() - t0 > budget:
        break
    q = urllib.parse.urlencode({"an_exercicio": ano, "no_anexo": "DCA-Anexo I-C", "id_ente": c})
    url = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca?" + q
    ts = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        rows = []
        for i in d["items"]:
            cc = i["cod_conta"]
            if ("1.9.1" in cc) or cc in ("ReceitasExcetoIntraOrcamentarias", "RO1.0.0.0.00.0.0"):
                rows.append({"coluna": i["coluna"], "cod_conta": cc, "conta": i["conta"], "valor": i["valor"]})
        inst = d["items"][0]["instituicao"] if d["items"] else None
        pop = d["items"][0]["populacao"] if d["items"] else None
        f.write(json.dumps({"cod_ibge": c, "ente": e["ente"], "instituicao": inst, "populacao": pop, "n_itens": len(d["items"]), "rows": rows}, ensure_ascii=False) + "\n")
        f.flush()
        n += 1
    except Exception as ex:
        errs.append((c, e["ente"], str(ex)[:100]))
    dt = time.time() - ts
    if dt < 1.05:
        time.sleep(1.05 - dt)
print("ano", ano, "novos", n, "total", len(done) + n, "de", len(mg), "erros", len(errs))
for x in errs[:20]:
    print(x)
