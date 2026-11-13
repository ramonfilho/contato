import urllib.request,urllib.error,time,json
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
def g(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=60) as r:
            return r.status,r.read()
    except urllib.error.HTTPError as e: return e.code,e.read()[:200]
    except Exception as e: return 'EXC',str(e).encode()
B="https://pncp.gov.br/api/search/?ufs=MG&status=todos&pagina=1&tam_pagina=5"
for t in ("pca","plano_contratacao","plano_de_contratacoes_anual","plano","edital","contrato","ata","contratacao"):
    c,b=g(B+"&tipos_documento="+t); print(t,c,b[:200]); time.sleep(3)
c,b=g("https://pncp.gov.br/api/search/?tipos_documento=pca&q=plano&ufs=MG&status=todos&pagina=1&tam_pagina=5"); print('q=plano',c,b[:200])
