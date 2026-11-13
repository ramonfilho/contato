import sys, time, csv, re, collections
sys.path.insert(0,'/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios_scripts')
from busca_amm import busca, parse, base
rows=[]
for verbo in ['nomeia','exonera','designa']:
    pag=1
    while pag<=12:
        h=busca('',verbo,'2026-07-17','2026-10-16',pag)
        tot,c=parse(h)
        if pag==1: print(verbo,'total titulo 90 dias:',tot)
        for x in c: x['verbo']=verbo; rows.append(x)
        if not c or len(c)<25: break
        pag+=1; time.sleep(0.3)
u={x['codigo']:x for x in rows}
print('atos unicos coletados:',len(u))
sec=[x for x in u.values() if re.search(r'secret[áa]ri',x['titulo'],re.I)]
print('com Secretari no titulo:',len(sec))
mun=collections.Counter(x['entidade'] for x in u.values())
print('entidades distintas:',len(mun))
for x in sec[:8]: print(x['circulacao'],'|',x['entidade'],'|',x['titulo'][:110])
with open(base+'atos_nomeia_exonera_designa_90d.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.DictWriter(fh,fieldnames=['verbo','circulacao','edicao','codigo','entidade','orgao','titulo','trecho']); w.writeheader(); w.writerows(u.values())
