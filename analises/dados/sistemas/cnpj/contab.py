import csv,glob,re,collections
csv.field_size_limit(10**7)
c=collections.defaultdict(lambda:[0,0,0,0])
for f in sorted(glob.glob('out/estab*_mg_alvo.csv')):
    for r in csv.DictReader(open(f,encoding='utf-8'),delimiter=';'):
        e=r['email'].strip().lower()
        if not e: continue
        k=r['cnae_principal']; c[k][0]+=1
        if re.search(r'contab|contador|contabil|escritorio|assessoria|contas',e): c[k][1]+=1
        dom=e.split('@')[-1]
        if dom in ('gmail.com','hotmail.com','yahoo.com.br','outlook.com','uol.com.br','bol.com.br','yahoo.com','ig.com.br','terra.com.br'): c[k][2]+=1
        if dom.endswith('.gov.br') or dom.endswith('.leg.br'): c[k][3]+=1
for k,v in sorted(c.items()): print(k,'emails',v[0],'com palavra contab/escritorio/assessoria',v[1],f'({100*v[1]/v[0]:.1f}%)','dominio gratis',v[2],f'({100*v[2]/v[0]:.1f}%)','gov.br/leg.br',v[3])
