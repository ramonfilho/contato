import sys,os,json,time,urllib.request
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from config import BASE
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
BUD=float(sys.argv[1]); T0=time.time()
reg=json.load(open(BASE+'/registros.json'))
fp=BASE+'/enriquecimento_valor.json'
cache=json.load(open(fp)) if os.path.exists(fp) else {}
fails=open(BASE+'/falhas.log','a')
import random
random.seed(7)
def prio(r): return {'transito':0,'atendimento':0,'satisfacao':0}.get(r['grupo'],1)
allr=[r for r in reg if r['tipo']=='edital' and r['item_url']]
small=sorted({r['item_url'] for r in allr if prio(r)==0})
big={}
for r in allr:
    if prio(r)==1: big.setdefault(r['grupo'],set()).add(r['item_url'])
samp=[]
for g,s_ in big.items():
    s_=sorted(s_); random.shuffle(s_); samp+=s_[:150]
todo=[u for u in small+samp if u not in cache]
print('a buscar',len(todo),'ja no cache',len(cache))
n=0
for u in todo:
    if time.time()-T0>BUD: break
    url='https://pncp.gov.br/api/consulta/v1/orgaos'+u.replace('/compras/','/',1).replace('/','/compras/',0)
    # u = /compras/CNPJ/ANO/SEQ  ->  /orgaos/CNPJ/compras/ANO/SEQ
    _,cnpj,ano,seq=u.strip('/').split('/')
    url=f'https://pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}'
    for k in range(3):
        try:
            d=json.loads(urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=40).read())
            cache[u]={'estimado':d.get('valorTotalEstimado'),'homologado':d.get('valorTotalHomologado'),'srp':d.get('srp')};break
        except urllib.error.HTTPError as e:
            fails.write(f'{time.strftime("%H:%M:%S")} HTTP {e.code} {url}\n');fails.flush()
            if e.code==429: time.sleep(60)
            elif e.code in(404,400): cache[u]={'erro':e.code};break
            else: time.sleep(3)
        except Exception as e:
            fails.write(f'{time.strftime("%H:%M:%S")} ERR {e!r} {url}\n');fails.flush();time.sleep(3)
    n+=1; time.sleep(0.3)
    if n%200==0: json.dump(cache,open(fp,'w'))
json.dump(cache,open(fp,'w'))
print('cache agora',len(cache),'restam',len(todo)-n)
