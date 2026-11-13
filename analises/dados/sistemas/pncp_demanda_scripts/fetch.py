import sys,json,time,os,urllib.request,urllib.parse
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from config import *
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
T0=time.time(); BUDGET=float(sys.argv[2]) if len(sys.argv)>2 else 420
fails=open(BASE+'/falhas.log','a')
def get(url):
    for k in range(4):
        try:
            r=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=60)
            return 200,json.loads(r.read())
        except urllib.error.HTTPError as e:
            fails.write(f"{time.strftime('%H:%M:%S')} HTTP {e.code} {url}\n");fails.flush()
            if e.code==429: time.sleep(25*(k+1)); continue
            if e.code>=500: time.sleep(3*(k+1)); continue
            return e.code,None
        except Exception as e:
            fails.write(f"{time.strftime('%H:%M:%S')} ERR {e!r} {url}\n");fails.flush(); time.sleep(3*(k+1))
    return 0,None
groups=sys.argv[1].split(',')
for g in groups:
  for label,q,_ in GROUPS[g]:
    for tipo in TIPOS:
        out=f"{BASE}/raw/{g}__{slug(label)}__{tipo}.json"
        if os.path.exists(out): continue
        if time.time()-T0>BUDGET: print('ORCAMENTO DE TEMPO ESGOTADO, rode de novo'); sys.exit(0)
        items=[];total=None;pag=1;ok=True
        while True:
            url="https://pncp.gov.br/api/search/?"+urllib.parse.urlencode({'q':q,'tipos_documento':tipo,'ufs':'MG','pagina':pag,'tam_pagina':50})
            code,d=get(url); time.sleep(0.3)
            if d is None: ok=False; print('FALHA',code,url); break
            total=d['total']; items+=d['items']
            if len(d['items'])<50 or len(items)>=total or pag*50>=10000: break
            pag+=1
            if time.time()-T0>BUDGET+150: ok=False;print('estourou no meio',label,tipo);break
        if ok:
            json.dump({'q':q,'tipo':tipo,'total':total,'n':len(items),'lido_em':'2026-10-17','items':items},open(out,'w'))
        print(g,label,tipo,'total',total,'baixados',len(items),flush=True)
