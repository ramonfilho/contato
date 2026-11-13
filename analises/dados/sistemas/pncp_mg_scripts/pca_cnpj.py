import json,os,sys,time,threading,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_pca/"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
BUD=float(sys.argv[1]); W=int(sys.argv[2]); MAXP=int(sys.argv[3]) if len(sys.argv)>3 else 8
DI,DF=sys.argv[4],sys.argv[5]; TAG=sys.argv[6]
t0=time.time(); lock=threading.Lock()
SF=D+'pca_por_cnpj_'+TAG+'.json'; res=json.load(open(SF)) if os.path.exists(SF) else {}
ent=json.load(open(D+'mg_entes.json'))
if len(sys.argv)>7:
    prev=json.load(open(D+sys.argv[7])); ent=[x for x in ent if prev.get(x['cnpj'],{}).get('http')==204]
def get(url):
    for a in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=90) as r:
                b=r.read(); return (204,None) if (r.status==204 or not b) else (r.status,json.loads(b))
        except urllib.error.HTTPError as e:
            open(D+'pca_erros.log','a').write(f"{time.strftime('%H:%M:%S')} HTTP {e.code} {url}\n")
            if e.code==429: time.sleep(6+6*a); continue
            if e.code>=500: time.sleep(3); continue
            return e.code,None
        except Exception as ex:
            open(D+'pca_erros.log','a').write(f"{time.strftime('%H:%M:%S')} EXC {ex} {url}\n"); time.sleep(3)
    return -1,None
def work(x):
    c=x['cnpj']
    if c in res or time.time()-t0>BUD: return
    out={'planos':{},'itens':0,'valor':{},'paginas':0,'total_itens_api':None,'truncado':False,'http':200}
    p=1
    while True:
        code,d=get(f"https://pncp.gov.br/api/consulta/v1/pca/atualizacao?dataInicio={DI}&dataFim={DF}&cnpj={c}&pagina={p}&tamanhoPagina=500")
        if code==204: out['http']=204 if p==1 else 200; break
        if code!=200: out['http']=code; break
        out['total_itens_api']=d['totalRegistros']; out['paginas']=d['totalPaginas']
        for pl in d['data']:
            k=pl['idPcaPncp']; out['planos'][k]={'ano':pl['anoPca'],'unidade':pl['nomeUnidade'],'pub':pl['dataPublicacaoPNCP'][:10]}
            for it in pl.get('itens',[]):
                out['itens']+=1; out['valor'][str(pl['anoPca'])]=out['valor'].get(str(pl['anoPca']),0)+(it.get('valorTotal') or 0)
        if d['paginasRestantes']<=0: break
        if p>=MAXP: out['truncado']=True; break
        p+=1; time.sleep(0.3)
    if out['http'] in (-1,429) or (out['http']>=500): return
    with lock: res[c]=out; json.dump(res,open(SF,'w'))
    time.sleep(0.3)
with ThreadPoolExecutor(W) as ex: list(ex.map(work,ent))
print('feitos',len(res),'de',len(ent),'elapsed',round(time.time()-t0))
