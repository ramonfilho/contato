import urllib.request,urllib.parse,json,time,collections,sys
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
cnae,uf=sys.argv[1],sys.argv[2]; MAXP=int(sys.argv[3])
cur=None; allr=[]; pages=0; t0=time.time(); lim=1000
while pages<MAXP:
    p={"cnae":cnae,"uf":uf,"limit":str(lim)}
    if cur: p["cursor"]=cur
    url="https://minhareceita.org/?"+urllib.parse.urlencode(p)
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=90) as r: d=json.loads(r.read())
    except Exception as e:
        print("erro",pages,repr(e)[:200]); break
    allr+=d['data']; pages+=1; cur=d.get('cursor')
    if not cur or not d['data']: print("fim da paginacao"); break
    time.sleep(0.3)
print("paginas",pages,"linhas",len(allr),"tempo",round(time.time()-t0,1),"ultimo cursor",cur)
json.dump(allr,open(f"mr_{cnae}_{uf}.json","w"),ensure_ascii=False)
prin=[r for r in allr if str(r['cnae_fiscal'])==cnae]
ativ=[r for r in prin if r.get('situacao_cadastral')==2]
print("CNAE principal igual:",len(prin),"ativos:",len(ativ),"com ddd_telefone_1:",sum(1 for r in ativ if r.get('ddd_telefone_1')),"com email:",sum(1 for r in allr if r.get('email')))
print("situacoes:",collections.Counter(r.get('situacao_cadastral') for r in allr))
print("chaves:",sorted(allr[0].keys()) if allr else None)
