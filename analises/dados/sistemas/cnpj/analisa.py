import csv,glob,collections,re,unicodedata
csv.field_size_limit(10**7)
rows=[]
for f in sorted(glob.glob('out/estab*_mg_alvo.csv')):
    with open(f,encoding='utf-8') as fi:
        rows+=list(csv.DictReader(fi,delimiter=';'))
print(len(rows))
# municipios
mun={}
for l in open('ref/F.K03200$Z.D61010.MUNICCSV',encoding='latin-1'):
    p=l.strip().replace('"','').split(';'); 
    if len(p)==2: mun[p[0]]=p[1]
by=collections.defaultdict(set)
for r in rows: by[r['cnae_principal']].add(r['municipio'])
for c,s in sorted(by.items()): print('CNAE',c,'municipios RFB distintos em MG:',len(s))
def norm(s): return unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().upper()
ac=[r for r in rows if r['cnae_principal']=='9411100' and re.search(r'ASSOC\w*\s+COMERCIAL|CDL|CAMARA DE DIRIGENTES|ACE\b|ASSOCIACAO EMPRESARIAL',norm(r['fantasia']))]
print('9411100 com fantasia tipo associacao comercial/CDL/ACE:',len(ac), 'em',len({r['municipio'] for r in ac}),'municipios; com tel',sum(1 for r in ac if r['ddd1'] and r['tel1']),'email',sum(1 for r in ac if r['email'].strip()))
print('9411100 com fantasia vazia:',sum(1 for r in rows if r['cnae_principal']=='9411100' and not r['fantasia'].strip()))
dc=[r for r in rows if r['cnae_principal']=='9492800' and re.search(r'DEMOCRACIA CRIST|\bDC\b|PARTIDO DEMOCRACIA',norm(r['fantasia']))]
print('9492800 com fantasia DC:',len(dc),'municipios',len({r['municipio'] for r in dc}))
print('9492800 fantasia vazia:',sum(1 for r in rows if r['cnae_principal']=='9492800' and not r['fantasia'].strip()))
for r in dc[:5]: print({k:r[k] for k in ['cnpj_basico','ordem','dv','fantasia','municipio','ddd1','tel1','email']})
# exemplos por tipo
import random
random.seed(7)
for c in ['9491000','9411100','9420100','9499500','9430800','8411600']:
    ss=[r for r in rows if r['cnae_principal']==c and r['ddd1'] and r['tel1'] and r['email'].strip() and r['municipio'] in mun]
    print(c,len(ss))
    for r in random.sample(ss,3):
        print('  ',r['cnpj_basico']+r['ordem']+r['dv'],'|',r['fantasia'],'|',mun[r['municipio']],'|',r['ddd1'],r['tel1'],'|',r['email'])
