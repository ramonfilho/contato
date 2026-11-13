import urllib.request,urllib.error,time
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
def g(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=90) as r: return r.status,r.read()[:200]
    except urllib.error.HTTPError as e: return e.code,e.read()[:200]
    except Exception as e: return 'EXC',str(e).encode()
for u in ("https://pncp.gov.br/api/consulta/v1/pca/atualizacao?dataInicio=20261010&dataFim=20261017&pagina=1&tamanhoPagina=10",
 "https://pncp.gov.br/api/consulta/v1/pca/atualizacao?dataInicio=20261010&dataFim=20261017&uf=MG&pagina=1&tamanhoPagina=10",
 "https://pncp.gov.br/api/consulta/v1/pca/?anoPca=2027&pagina=1&tamanhoPagina=10",
 "https://pncp.gov.br/api/consulta/v1/pca/?anoPca=2027&codigoClassificacaoSuperior=7&pagina=1&tamanhoPagina=10"):
    print(g(u)); time.sleep(3)
