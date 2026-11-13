import json, os, time, urllib.request, urllib.error
D = "/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
t0 = time.time(); BUD = 520
a = json.load(open(D + "ausentes_ano.json"))
tot = {}
for k, v in a.items():
    m = k.split("_")[0]; tot[m] = tot.get(m, 0) + v[0]
zero = sorted(m for m, t in tot.items() if t == 0)
SF = D + "ausentes_ano2.json"
res = json.load(open(SF)) if os.path.exists(SF) else {}
for mod in (4, 12, 7):
    for k in zero:
        key = f"{k}_{mod}"
        if key in res: continue
        if time.time() - t0 > BUD: break
        url = f"https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?dataInicial=20260101&dataFinal=20261017&codigoModalidadeContratacao={mod}&codigoMunicipioIbge={k}&uf=MG&pagina=1&tamanhoPagina=10"
        for att in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                    b = r.read()
                    if r.status == 204 or not b: res[key] = [0, 0]
                    else:
                        d = json.loads(b)
                        res[key] = [d["totalRegistros"], sum(1 for x in d["data"] if x["orgaoEntidade"]["esferaId"] == "M")]
                    break
            except urllib.error.HTTPError as e:
                if e.code == 429: time.sleep(6 + 6 * att); continue
                res[key] = ["HTTP", e.code]; print("erro", key, e.code); break
            except Exception as e:
                time.sleep(3)
        json.dump(res, open(SF, "w"))
        time.sleep(3)
print("municipios sem registro 6/8/9 no ano:", len(zero), "consultas feitas", len(res), "de", len(zero) * 3, "elapsed", round(time.time() - t0))
pos = sorted({k.split("_")[0] for k, v in res.items() if v[0] != "HTTP" and v[0] > 0})
print("desses, com registro em 4/12/7 (2026):", len(pos), pos)
