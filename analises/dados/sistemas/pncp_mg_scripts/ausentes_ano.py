import json,csv,os,time,threading,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg/"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
t0=time.time(); BUD=480; lock=threading.Lock()
rows=[json.loads(l) for l in open(D+'rawS.jsonl')]
ibge=json.load(open(D+'ibge_mg.json')); nome={str(m['id']):m['nome'] for m in ibge}
def is_pref(r):
    z=(r['razao'] or '').upper(); return r['esfera']=='M' and (z.startswith('MUNICIPIO') or z.startswith('MUNICÍPIO') or z.startswith('PREFEITURA'))
have={str(r['ibge']) for r in rows if is_pref(r)}
miss=sorted(k for k in nome if k not in have)
SF=D+'ausentes_ano.json'; res=json.load(open(SF)) if os.path.exists(SF) else {}
def q(k,m):
    key=f"{k}_{m}"
    if key in res or time.time()-t0>BUD: return
    url=f"https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?dataInicial=20260101&dataFinal=20261017&codigoModalidadeContratacao={m}&codigoMunicipioIbge={k}&uf=MG&pagina=1&tamanhoPagina=10"
    for a in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=60) as r:
                b=r.read()
                if r.status==204 or not b: v=[0,0]
                else:
                    d=json.loads(b); v=[d['totalRegistros'], sum(1 for x in d['data'] if x['orgaoEntidade']['esferaId']=='M')]
                with lock: res[key]=v; json.dump(res,open(SF,'w'))
                break
        except urllib.error.HTTPError as e:
            if e.code==429: time.sleep(6+6*a); continue
            with lock: res[key]=['HTTP',e.code]
            break
        except Exception as e: time.sleep(3)
    time.sleep(0.4)
jobs=[(k,m) for m in (6,8,9) for k in miss]
with ThreadPoolExecutor(2) as ex: list(ex.map(lambda j:q(*j),jobs))
print(len(miss),'municipios sem prefeitura na janela; consultas feitas',len(res),'de',len(jobs),'elapsed',round(time.time()-t0))
