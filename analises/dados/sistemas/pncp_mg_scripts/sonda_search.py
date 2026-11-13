import urllib.request,urllib.error,time,json
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
O="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_pca/"
def g(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=60) as r:
            b=r.read(); return r.status,b
    except urllib.error.HTTPError as e:
        return e.code,e.read()[:300]
    except Exception as e: return 'EXC',str(e).encode()
B="https://pncp.gov.br/api/search/?tipos_documento=pca&ufs=MG&pagina=1&tam_pagina=50"
for st in ("","&status=todos","&status=vigente","&status=ativo","&status=recebendo_proposta"):
    c,b=g(B+st); print(st or '(sem status)',c,b[:260]); time.sleep(3)
    if c==200:
        open(O+"search_sonda.json","wb").write(b); break
