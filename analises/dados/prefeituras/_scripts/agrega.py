import json,csv
base="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_prefeituras/multas/"
D={}
for a in (2024,2025):
    for l in open(base+f'dca_ic_{a}_mg.ndjson'):
        d=json.loads(l); c=d['cod_ibge']
        e=D.setdefault(c,{'cod_ibge':c,'municipio':d['ente'],'populacao':d['populacao']})
        g=lambda cod:sum(r['valor'] or 0 for r in d['rows'] if r['coluna']=='Receitas Brutas Realizadas' and r['cod_conta']==cod)
        e[f'multas_leg_especifica_{a}']=g('RO1.9.1.1.01.0.0')
        e[f'multas_total_{a}']=g('RO1.9.1.1.00.0.0')
        e[f'receitas_correntes_{a}']=g('RO1.0.0.0.00.0.0')
rows=sorted(D.values(),key=lambda x:-x['multas_leg_especifica_2025'])
cols=['cod_ibge','municipio','populacao','multas_leg_especifica_2024','multas_leg_especifica_2025','multas_total_2024','multas_total_2025','receitas_correntes_2024','receitas_correntes_2025']
w=csv.DictWriter(open(base+'mg_multas_1.9.1.1.01_2024_2025.csv','w',newline=''),fieldnames=cols+['pct_rc_2025'])
w.writeheader()
for r in rows:
    r['pct_rc_2025']=round(100*r['multas_leg_especifica_2025']/r['receitas_correntes_2025'],2) if r['receitas_correntes_2025'] else ''
    w.writerow({k:r.get(k,'') for k in cols+['pct_rc_2025']})
for a in (2024,2025):
    k=f'multas_leg_especifica_{a}'
    s=sorted(D.values(),key=lambda x:-x[k])
    tot=sum(x[k] for x in s); n=sum(1 for x in s if x[k]>0)
    print(a,'SOMA',round(tot,2),'municipios com >0:',n, 'soma total 1.9.1.1.00:',round(sum(x[f'multas_total_{a}'] for x in s),2))
    print('>=140k:',sum(1 for x in s if x[k]>=140000),'>=1M:',sum(1 for x in s if x[k]>=1e6),'>=500k:',sum(1 for x in s if x[k]>=5e5), '>=1.4M', sum(1 for x in s if x[k]>=1.4e6))
    if a==2025:
        for i,x in enumerate(s[:40],1): print(i,x['municipio'],x['populacao'],round(x[k]),round(x['multas_leg_especifica_2024']),round(100*x[k]/x['receitas_correntes_2025'],1) if x['receitas_correntes_2025'] else '')
