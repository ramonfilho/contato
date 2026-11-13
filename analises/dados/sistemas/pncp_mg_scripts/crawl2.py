import json, os, sys, time, threading, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OUT = "/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
MODS = [int(x) for x in sys.argv[1].split(",")]
BUDGET = float(sys.argv[2]); WORKERS = int(sys.argv[3])
DI, DF = "20260101", "20261017"
STATE = OUT + "/state2.json"; RAW = OUT + "/raw2.jsonl"; LOG = OUT + "/errors2.log"
t0 = time.time(); lock = threading.Lock()
state = json.load(open(STATE)) if os.path.exists(STATE) else {}
# migrar o que o crawl.py ja fez: mod 6 paginas 1..112
if not state and os.path.exists(OUT + "/state.json"):
    old = json.load(open(OUT + "/state.json"))
    for m, s in old.items():
        state[m] = {"total_pages": s["total_pages"], "total_reg": s["total_reg"], "done_pages": list(range(1, s["next"])) if s["total_pages"] else []}
    os.system(f"cp {OUT}/raw.jsonl {RAW}")
def slim(r):
    o = r.get("orgaoEntidade") or {}; u = r.get("unidadeOrgao") or {}
    return {"cnpj": o.get("cnpj"), "razao": o.get("razaoSocial"), "esfera": o.get("esferaId"), "poder": o.get("poderId"),
        "mun": u.get("municipioNome"), "ibge": u.get("codigoIbge"), "uf": u.get("ufSigla"), "unidade": u.get("nomeUnidade"),
        "mod": r.get("modalidadeId"), "ano": r.get("anoCompra"), "seq": r.get("sequencialCompra"),
        "pub": r.get("dataPublicacaoPncp"), "val": r.get("valorTotalEstimado"), "ctrl": r.get("numeroControlePNCP"),
        "obj": (r.get("objetoCompra") or "")[:160]}
def get(url):
    for a in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                b = r.read()
                return (204, None) if (r.status == 204 or not b) else (r.status, json.loads(b))
        except urllib.error.HTTPError as e:
            with lock: open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} HTTP {e.code} {url}\n")
            if e.code == 429: time.sleep(6 + 6 * a); continue
            if e.code >= 500: time.sleep(3); continue
            return e.code, None
        except Exception as e:
            with lock: open(LOG, "a").write(f"{time.strftime('%H:%M:%S')} EXC {e} {url}\n")
            time.sleep(3)
    return -1, None
def page(m, p):
    if time.time() - t0 > BUDGET: return
    url = f"https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?dataInicial={DI}&dataFinal={DF}&codigoModalidadeContratacao={m}&uf=MG&pagina={p}&tamanhoPagina=50"
    code, d = get(url)
    if code == 200 and d:
        with lock:
            with open(RAW, "a") as f:
                for r in d["data"]: f.write(json.dumps(slim(r), ensure_ascii=False) + "\n")
            st = state[str(m)]; st["total_pages"] = d["totalPaginas"]; st["total_reg"] = d["totalRegistros"]
            st["done_pages"].append(p)
            json.dump(state, open(STATE, "w"))
    elif code == 204:
        with lock: state[str(m)]["total_reg"] = 0; state[str(m)]["total_pages"] = 0
    else:
        print("erro", m, p, code)
    time.sleep(0.4)
for m in MODS:
    st = state.setdefault(str(m), {"total_pages": None, "total_reg": None, "done_pages": []})
    if st["total_pages"] is None:
        page(m, 1)
    n = st["total_pages"] or 0
    todo = [p for p in range(1, n + 1) if p not in set(st["done_pages"])]
    with ThreadPoolExecutor(WORKERS) as ex: list(ex.map(lambda p: page(m, p), todo))
    print("mod", m, "paginas", len(set(state[str(m)]["done_pages"])), "de", n, flush=True)
    if time.time() - t0 > BUDGET: break
json.dump(state, open(STATE, "w"))
print("elapsed", round(time.time() - t0, 1))
