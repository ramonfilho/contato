import sys,os,json,glob,collections,re
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from config import *
rx={}
for g,ts in GROUPS.items():
    for l,q,r in ts: rx[(g,slug(l))]=re.compile(r)
cnt=collections.Counter();ex=collections.defaultdict(collections.Counter)
for f in glob.glob(BASE+'/raw/*.json'):
    g,l,t=os.path.basename(f)[:-5].split('__');d=json.load(open(f))
    for it in d['items']:
        txt=norm((it.get('title') or '')+' '+(it.get('description') or ''))
        m=bool(rx[(g,l)].search(txt)); cnt[(g,l,t,m)]+=1
        if m: ex[it['esfera_id']][it['orgao_nome']]+=1
for k in sorted(cnt): print(k,cnt[k])
for e in ex: print(e,len(ex[e]),ex[e].most_common(12))
