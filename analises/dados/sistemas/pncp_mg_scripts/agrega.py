import json,csv,collections as C
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg/"
rows=[json.loads(l) for l in open(D+'rawS.jsonl')]
ibge=json.load(open(D+'ibge_mg.json'))
nome={str(m['id']):m['nome'] for m in ibge}
MODN={1:'leilao_eletronico',3:'concurso',4:'concorrencia_eletronica',5:'concorrencia_presencial',6:'pregao_eletronico',7:'pregao_presencial',8:'dispensa',9:'inexigibilidade',10:'manifestacao_interesse',12:'credenciamento',13:'leilao_presencial',14:'inaplicabilidade'}
def is_pref(r):
    z=(r['razao'] or '').upper()
    return r['esfera']=='M' and (z.startswith('MUNICIPIO') or z.startswith('MUNICÍPIO') or z.startswith('PREFEITURA'))
cods=set(nome)
print('codigoIbge fora da lista de 853:',sorted({r['ibge'] for r in rows if str(r['ibge']) not in cods})[:10])
views={'todos_os_orgaos':lambda r:True,'esfera_municipal':lambda r:r['esfera']=='M','prefeitura_(razao MUNICIPIO/PREFEITURA)':is_pref,
       'prefeitura_so_pregao_eletronico':lambda r:is_pref(r) and r['mod']==6}
res={}
for v,f in views.items():
    sub=[r for r in rows if f(r)]
    mus={str(r['ibge']) for r in sub}&cods
    res[v]=(len(sub),len(mus),853-len(mus))
    print(f"{v}: registros={len(sub)} municipios_presentes={len(mus)} ausentes={853-len(mus)} cnpjs_distintos={len({r['cnpj'] for r in sub})}")
print('por modalidade (todos):',{MODN.get(k,k):v for k,v in sorted(C.Counter(r['mod'] for r in rows).items())})
print('por modalidade (prefeitura):',{MODN.get(k,k):v for k,v in sorted(C.Counter(r['mod'] for r in rows if is_pref(r)).items())})
# municipios com prefeitura por modalidade
for m in (6,8,9,4,12):
    s={str(r['ibge']) for r in rows if is_pref(r) and r['mod']==m}&cods
    print(f"prefeituras com >=1 registro em {MODN[m]}: {len(s)}")
# csv por municipio
byM=C.defaultdict(lambda:C.Counter()); cn=C.defaultdict(set); pref=C.Counter(); prefc=C.defaultdict(set)
for r in rows:
    k=str(r['ibge']); byM[k]['total']+=1; byM[k][MODN.get(r['mod'],r['mod'])]+=1; cn[k].add(r['cnpj'])
    if is_pref(r): pref[k]+=1; prefc[k].add(r['cnpj'])
cols=['total','pregao_eletronico','dispensa','inexigibilidade','concorrencia_eletronica','credenciamento','concorrencia_presencial','leilao_eletronico','pregao_presencial','concurso','manifestacao_interesse','leilao_presencial','inaplicabilidade']
with open(D+'cobertura_por_municipio_MG_2026-09-01_a_2026-10-17.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['codigo_ibge','municipio']+cols+['n_cnpjs_orgaos','registros_prefeitura','cnpj_prefeitura'])
    for k in sorted(nome,key=lambda x:(-byM[x]['total'],nome[x])):
        w.writerow([k,nome[k]]+[byM[k][c] for c in cols]+[len(cn[k]),pref[k],';'.join(sorted(prefc[k])).replace(';','|')])
# csv por cnpj
byC=C.defaultdict(lambda:{'n':0,'razao':None,'mun':None,'esfera':None,'mods':C.Counter()})
for r in rows:
    c=byC[r['cnpj']]; c['n']+=1; c['razao']=r['razao']; c['mun']=r['mun']; c['esfera']=r['esfera']; c['mods'][MODN.get(r['mod'],r['mod'])]+=1
with open(D+'cobertura_por_cnpj_MG_2026-09-01_a_2026-10-17.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['cnpj','razao_social','municipio_unidade','esfera','registros','por_modalidade'])
    for k,c in sorted(byC.items(),key=lambda kv:-kv[1]['n']): w.writerow([k,c['razao'],c['mun'],c['esfera'],c['n'],json.dumps(dict(c['mods']),ensure_ascii=False)])
print('cnpjs distintos total',len(byC))
print('TOP20 municipios (todos os orgaos) / (prefeitura):')
for k in sorted(nome,key=lambda x:-byM[x]['total'])[:20]: print(' ',nome[k],byM[k]['total'],pref[k],len(cn[k]))
print('TOP20 por registros de prefeitura:')
for k in sorted(nome,key=lambda x:-pref[x])[:20]: print(' ',nome[k],pref[k])
ausentes=[nome[k] for k in nome if pref[k]==0]
print('ausentes (sem prefeitura):',len(ausentes))
open(D+'municipios_sem_registro_prefeitura.txt','w').write('\n'.join(sorted(ausentes)))
print('sem nenhum orgao:',sorted(nome[k] for k in nome if byM[k]['total']==0))
vals=sorted(pref[k] for k in nome); import statistics
print('prefeitura: mediana',statistics.median(vals),'p25',vals[len(vals)//4],'p75',vals[3*len(vals)//4],'max',vals[-1], 'com 1-2:',sum(1 for v in vals if 1<=v<=2),'com >=10:',sum(1 for v in vals if v>=10))
