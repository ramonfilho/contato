import json,glob,collections,csv
nome={"8411600":"Administracao publica em geral","9411100":"Org. associativas patronais e empresariais","9412099":"Outras assoc. profissionais","9420100":"Sindicatos","9430800":"Assoc. defesa de direitos sociais","9491000":"Org. religiosas ou filosoficas (igrejas)","9492800":"Org. politicas","9493600":"Assoc. cultura e arte","9499500":"Atividades associativas n.e.a."}
tot=collections.defaultdict(lambda:collections.Counter()); g=collections.Counter()
for f in sorted(glob.glob('out/estab*_agg.json')):
    d=json.load(open(f)); g['linhas']+=d['total_linhas']; g['mg']+=d['mg']; g['mg_ativa']+=d['mg_ativa']
    for c,a in d['agg'].items(): tot[c].update(a)
print(dict(g))
rows=[]
for c,a in sorted(tot.items()):
    n=a['n']; rows.append([c,nome.get(c,''),n,a['tel'],a['email'],a['tel_ou_email'],a['ambos'],round(100*a['tel']/n,1),round(100*a['email']/n,1)])
    print(c,nome.get(c,''),dict(a),f"tel {100*a['tel']/n:.1f}% email {100*a['email']/n:.1f}%")
with open('resumo_mg_ativas_por_cnae.csv','w',newline='') as fo:
    w=csv.writer(fo); w.writerow(['cnae','descricao','estab_ativos_MG','com_ddd_tel1','com_email','tel_ou_email','ambos','pct_tel','pct_email']); w.writerows(rows)
