import json,csv,collections as C,statistics
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_pca/"
r=json.load(open(D+'pca_12m.json')); ent={x['cnpj']:x for x in json.load(open(D+'mg_entes.json'))}
print('CNPJs',len(r),C.Counter(v['http'] for v in r.values()))
ano=C.defaultdict(set)
for c,v in r.items():
    for p in v['planos'].values(): ano[p['ano']].add(c)
for a in sorted(ano): print('ano PCA',a,'orgaos (CNPJ de prefeitura)',len(ano[a]))
com=[c for c,v in r.items() if v['planos']]
print('orgaos com algum PCA atualizado na janela 18/10/2025-17/10/2026:',len(com),'truncados:',sum(1 for c in com if r[c]['truncado']))
print('com 2026 e 2027:',len(ano[2026]&ano[2027]),'so 2027:',len(ano[2027]-ano[2026]))
print('itens totais (api):',sum(v['total_itens_api'] or 0 for v in r.values()))
print('mediana itens por org com PCA',statistics.median([r[c]['total_itens_api'] for c in com]))
pop=lambda c:ent[c]['pop']
def faixa(p): return '<5k' if p<5000 else '5-10k' if p<10000 else '10-20k' if p<20000 else '20-50k' if p<50000 else '>=50k'
tot=C.Counter(faixa(pop(c)) for c in r); c26=C.Counter(faixa(pop(c)) for c in ano[2026]); c27=C.Counter(faixa(pop(c)) for c in ano[2027])
for f in ('<5k','5-10k','10-20k','20-50k','>=50k'): print(f,tot[f],c26[f],c27[f])
valor=C.defaultdict(float)
for c in com:
    for a,v in r[c]['valor'].items(): valor[a]+=v
print({a:round(v) for a,v in valor.items()})
with open(D+'pca_12m_por_municipio.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['cod_ibge','municipio','populacao','cnpj','http','itens_api','truncado','anos_pca','valor_2026','valor_2027'])
    for c,x in ent.items():
        v=r[c]; w.writerow([x['cod_ibge'],x['ente'],x['pop'],c,v['http'],v['total_itens_api'] or 0,v['truncado'],'|'.join(str(a) for a in sorted({p['ano'] for p in v['planos'].values()})),round(v['valor'].get('2026',0),2),round(v['valor'].get('2027',0),2)])
small=sorted([c for c in ano[2026] if not r[c]['truncado'] and pop(c)<10000],key=lambda c:r[c]['total_itens_api'])
for c in small[:12]: print(ent[c]['ente'],pop(c),c,r[c]['total_itens_api'],r[c]['valor'].get('2026'),list(r[c]['planos'].values())[0])
