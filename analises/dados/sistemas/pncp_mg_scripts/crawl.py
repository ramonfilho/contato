import json, os, sys, time, urllib.request, urllib.error

OUT = "/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
BUDGET = float(sys.argv[2]) if len(sys.argv) > 2 else 450.0
MODS = [int(x) for x in sys.argv[1].split(",")]
DI, DF = "20260101", "20261017"
STATE = os.path.join(OUT, "state.json")
RAW = os.path.join(OUT, "raw.jsonl")
LOG = os.path.join(OUT, "errors.log")
t0 = time.time()

state = json.load(open(STATE)) if os.path.exists(STATE) else {}

def get(url):
    for attempt in range(6):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.status == 204 or not body:
                    return 204, None
                return r.status, json.loads(body)
        except urllib.error.HTTPError as e:
            open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} HTTP {e.code} {url}\n")
            if e.code == 429:
                time.sleep(5 + 5 * attempt)
                continue
            if e.code >= 500:
                time.sleep(3)
                continue
            return e.code, None
        except Exception as e:
            open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} EXC {e} {url}\n")
            time.sleep(3)
    return -1, None

def slim(r):
    o = r.get("orgaoEntidade") or {}
    u = r.get("unidadeOrgao") or {}
    return {
        "cnpj": o.get("cnpj"), "razao": o.get("razaoSocial"), "esfera": o.get("esferaId"), "poder": o.get("poderId"),
        "mun": u.get("municipioNome"), "ibge": u.get("codigoIbge"), "uf": u.get("ufSigla"), "unidade": u.get("nomeUnidade"),
        "mod": r.get("modalidadeId"), "ano": r.get("anoCompra"), "seq": r.get("sequencialCompra"),
        "pub": r.get("dataPublicacaoPncp"), "val": r.get("valorTotalEstimado"), "ctrl": r.get("numeroControlePNCP"),
        "obj": (r.get("objetoCompra") or "")[:160],
    }

done_all = True
for m in MODS:
    st = state.setdefault(str(m), {"next": 1, "total_pages": None, "total_reg": None, "done": False})
    while not st["done"]:
        if time.time() - t0 > BUDGET:
            done_all = False
            break
        p = st["next"]
        url = f"https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?dataInicial={DI}&dataFinal={DF}&codigoModalidadeContratacao={m}&uf=MG&pagina={p}&tamanhoPagina=50"
        code, d = get(url)
        if code == 204 or (code == 200 and d and not d.get("data")):
            st["done"] = True
            if st["total_reg"] is None:
                st["total_reg"] = 0
            break
        if code != 200:
            print("erro", m, p, code)
            done_all = False
            break
        st["total_pages"] = d["totalPaginas"]
        st["total_reg"] = d["totalRegistros"]
        with open(RAW, "a") as f:
            for r in d["data"]:
                f.write(json.dumps(slim(r), ensure_ascii=False) + "\n")
        st["next"] = p + 1
        if p >= d["totalPaginas"]:
            st["done"] = True
        json.dump(state, open(STATE, "w"))
        time.sleep(0.4)
    json.dump(state, open(STATE, "w"))
    if not st["done"]:
        break
print(json.dumps(state))
print("elapsed", round(time.time() - t0, 1), "all_done", done_all)
