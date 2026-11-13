import urllib.request,urllib.parse,json,time,collections
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
def get(params):
    url="https://minhareceita.org/?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"User-Agent":UA})
    t=time.time()
    try:
        with urllib.request.urlopen(req,timeout=90) as r: return r.status,json.loads(r.read()),time.time()-t
    except urllib.error.HTTPError as e: return e.code,e.read().decode()[:300],time.time()-t
    except Exception as e: return 0,repr(e),time.time()-t
def resumo(d):
    rows=d['data']
    return {"n":len(rows),"ufs":dict(collections.Counter(r['uf'] for r in rows)),"cnaes":dict(collections.Counter(r['cnae_fiscal'] for r in rows)),"cursor":d.get('cursor'),
            "com_tel":sum(1 for r in rows if r.get('ddd_telefone_1')),"com_email":sum(1 for r in rows if r.get('email')),"municipios":len({r['codigo_municipio_ibge'] for r in rows})}
tests=[
 {"cnae":"9491000","uf":"MG"},
 {"cnae_fiscal":"9491000","uf":"MG"},
 {"uf":"MG","municipio":"3106200"},
 {"codigo_municipio_ibge":"3106200","cnae_fiscal":"9491000"},
 {"cnae":"9411100","uf":"MG"},
 {"cnae":"9491000"},
 {"cnae":"9491000","uf":"MG","limit":"1000"},
]
for p in tests:
    st,d,t=get(p)
    print(p,st,f"{t:.1f}s",resumo(d) if st==200 else d)
    time.sleep(0.5)
