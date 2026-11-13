import json,urllib.request,collections as C
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_pca/"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
u="https://pncp.gov.br/api/consulta/v1/pca/atualizacao?dataInicio=20251018&dataFim=20261017&cnpj=17935388000115&pagina=1&tamanhoPagina=500"
b=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=90).read()
open(D+"pca_Careacu_17935388000115.json","wb").write(b)
d=json.loads(b)
print({k:v for k,v in d.items() if k!='data'}, 'planos na pagina',len(d['data']))
for pl in d['data']:
    its=pl['itens']
    print({k:v for k,v in pl.items() if k!='itens'}, 'itens',len(its), 'soma', round(sum(i['valorTotal'] or 0 for i in its),2))
    cat=C.Counter(); val=C.defaultdict(float)
    for i in its: cat[i['categoriaItemPcaNome']]+=1; val[i['categoriaItemPcaNome']]+=i['valorTotal'] or 0
    print(dict(cat),{k:round(v) for k,v in val.items()})
    sup=C.defaultdict(float)
    for i in its: sup[i['classificacaoSuperiorNome']]+=i['valorTotal'] or 0
    print('top classes',sorted(((round(v),k) for k,v in sup.items()),reverse=True)[:5])
    for i in sorted(its,key=lambda i:-(i['valorTotal'] or 0))[:6]:
        print(' ',i['numeroItem'],i['descricaoItem'][:90],'| qtd',i['quantidadeEstimada'],i['unidadeFornecimento'],'| unit',i['valorUnitario'],'| total',i['valorTotal'],'| data desejada',i['dataDesejada'],'| unid req',i['unidadeRequisitante'])
    print('datas desejadas', C.Counter((i['dataDesejada'] or '')[:7] for i in its).most_common(6))
