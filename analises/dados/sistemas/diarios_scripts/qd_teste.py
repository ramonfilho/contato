import urllib.request, urllib.parse, json, time
base='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/qd/'
UA='Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36'
def get(path,**q):
    u='https://queridodiario.ok.org.br/api/'+path+'?'+urllib.parse.urlencode(q,doseq=True)
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=90)
        return u,json.loads(r.read())
    except Exception as e:
        return u,{'erro':repr(e)}
cities=json.load(open(base+'c_ec03f0.json'))['cities']
cov=[c for c in cities if c['state_code']=='MG' and c['availability_date']]
res=[]
for c in cov:
    u,d=get('gazettes',territory_ids=c['territory_id'],published_since='2026-01-01',sort_by='descending_date',size=1)
    tot=d.get('total_gazettes'); g=(d.get('gazettes') or [{}])[0]
    res.append((c['territory_name'],tot,g.get('date'),g.get('edition_number')))
    time.sleep(1.1)
print('municipio | edicoes desde 2026-01-01 | data da mais recente | numero')
for r in res: print(' | '.join(str(x) for x in r))
json.dump(res,open(base+'qd_mg_frescor.json','w'),ensure_ascii=False)
