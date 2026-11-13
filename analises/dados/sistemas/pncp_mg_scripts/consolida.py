import json,csv,collections as C
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_mg/"
mun=list(csv.DictReader(open(D+'cobertura_por_municipio_MG_2026-09-01_a_2026-10-17.csv')))
a=json.load(open(D+'ausentes_ano.json')); b=json.load(open(D+'ausentes_ano2.json'))
ano=C.defaultdict(int); anoM=C.defaultdict(int)
for k,v in a.items(): m=k.split('_')[0]; ano[m]+=v[0]; anoM[m]+=v[1]
ano2=C.defaultdict(int)
for k,v in b.items():
    ano2[k.split('_')[0]]+=v[0]
rows=[]
cnt=C.Counter()
for r in mun:
    k=r['codigo_ibge']; tj=int(r['total']); pj=int(r['registros_prefeitura'])
    if pj>0: st='A_prefeitura_na_janela'
    elif tj>0: st='B_so_outro_orgao_na_janela'
    elif ano[k]>0: st='C_sem_registro_na_janela_mas_tem_no_ano_(6/8/9)'
    elif ano2[k]>0: st='D_so_em_4/12/7_no_ano'
    else: st='E_nenhum_registro_2026_(4/6/7/8/9/12)'
    if pj==0 and ano[k]>0 and anoM[k]==0 and tj==0: st='C_sem_registro_na_janela_mas_tem_no_ano_(6/8/9)'
    cnt[st]+=1
    rows.append([k,r['municipio'],tj,pj,ano[k] if k in ano else '',ano2[k] if k in ano2 else '',st])
with open(D+'cobertura_final_853_municipios.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['codigo_ibge','municipio','registros_janela_01set_17out_todos_orgaos','registros_janela_prefeitura','registros_2026_modalidades_6_8_9_so_p_ausentes','registros_2026_modalidades_4_12_7_so_p_zerados','status'])
    w.writerows(rows)
print(cnt)
print('com algum registro em 2026 (janela ou ano):',sum(v for k,v in cnt.items() if not k.startswith('E')))
zer=[r[1] for r in rows if r[6].startswith('E')]; print(len(zer),zer)
print([r[1] for r in rows if r[6].startswith('D')])
