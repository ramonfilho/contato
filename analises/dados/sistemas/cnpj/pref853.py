import csv,glob,json,collections
csv.field_size_limit(10**7)
ent={e['cnpj'].zfill(14):e for e in json.load(open('siconfi_entes_mg.json'))}
print('prefeituras Siconfi MG',len(ent))
found={}
other=collections.Counter()
for f in sorted(glob.glob('out/estab*_mg_alvo.csv')):
    for r in csv.DictReader(open(f,encoding='utf-8'),delimiter=';'):
        c=r['cnpj_basico']+r['ordem']+r['dv']
        if c in ent: found[c]=r
print('achadas no arquivo (MG, ativa, CNAE alvo):',len(found))
cnae=collections.Counter(r['cnae_principal'] for r in found.values()); print(cnae)
tel=sum(1 for r in found.values() if r['ddd1'] and r['tel1']); em=sum(1 for r in found.values() if r['email'].strip())
gov=sum(1 for r in found.values() if r['email'].strip().lower().endswith(('.gov.br','.leg.br')))
free=sum(1 for r in found.values() if r['email'].strip().lower().split('@')[-1] in ('gmail.com','hotmail.com','yahoo.com.br','outlook.com','uol.com.br','bol.com.br','yahoo.com','ig.com.br','terra.com.br'))
print('com DDD+tel1:',tel,'com email:',em,'email gov.br:',gov,'email dominio gratis:',free)
with open('prefeituras_mg_receita.csv','w',newline='',encoding='utf-8') as fo:
    w=csv.writer(fo,delimiter=';'); w.writerow(['cod_ibge','ente','cnpj','ddd1','tel1','email'])
    for c,e in ent.items():
        r=found.get(c)
        w.writerow([e['cod_ibge'],e['ente'],c,r['ddd1'] if r else '',r['tel1'] if r else '',r['email'] if r else ''])
miss=[ent[c]['ente'] for c in ent if c not in found]; print('nao achadas',len(miss),miss[:15])
