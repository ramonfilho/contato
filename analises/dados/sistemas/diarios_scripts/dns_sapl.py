import json, re, socket, unicodedata, concurrent.futures as cf
base='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/'
m=json.load(open(base+'diarios/ibge_mg.json'))
def slug(s):
    s=unicodedata.normalize('NFD',s); s=''.join(c for c in s if unicodedata.category(c)!='Mn')
    return re.sub(r'[^a-z0-9]','',s.lower())
def chk(x):
    h=f"sapl.{slug(x['nome'])}.mg.leg.br"
    try: return x['nome'],h,socket.gethostbyname(h)
    except Exception: return None
socket.setdefaulttimeout(4)
with cf.ThreadPoolExecutor(20) as ex: r=[y for y in ex.map(chk,m) if y]
print('hosts sapl.<cidade>.mg.leg.br que resolvem DNS:',len(r),'de',len(m))
json.dump(r,open(base+'camaras/sapl_dns.json','w'),ensure_ascii=False)
for x in r[:60]: print(x)
