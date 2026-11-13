import json,time,urllib.request,urllib.error
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
out={}
for m in range(1,15):
    url=f"https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?dataInicial=20260101&dataFinal=20261017&codigoModalidadeContratacao={m}&uf=MG&pagina=1&tamanhoPagina=10"
    for a in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=60) as r:
                b=r.read()
                if r.status==204 or not b: out[m]=(r.status,0);break
                d=json.loads(b);out[m]=(r.status,d['totalRegistros'],d['data'][0]['modalidadeNome'] if d['data'] else '');break
        except urllib.error.HTTPError as e:
            if e.code==429: time.sleep(5);continue
            out[m]=('HTTP',e.code);break
        except Exception as e: out[m]=('EXC',str(e));break
    print(m,out.get(m),flush=True)
    time.sleep(1)
