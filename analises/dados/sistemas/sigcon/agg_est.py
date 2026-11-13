import csv,collections,sys
csv.field_size_limit(10**8)
def num(s):
    try: return float(s.replace('.','').replace(',','.')) if ',' in s and '.' in s else float(s.replace(',','.'))
    except: return 0.0
rows=list(csv.DictReader(open('indicacoes.csv',encoding='utf-8-sig'),delimiter=';'))
print("linhas",len(rows))
print("ano_exercicio",sorted(collections.Counter(r['ano_exercicio'] for r in rows).items()))
print("status",collections.Counter(r['status_indicacao'] for r in rows).most_common(8))
print("tipo_inciso",collections.Counter(r['tipo_inciso'] for r in rows))
print("beneficiario_tipo",collections.Counter(r['beneficiario_tipo'] for r in rows).most_common(8))
print("data_publicacao min/max",min(r['data_publicacao'] for r in rows if r['data_publicacao']),max(r['data_publicacao'] for r in rows if r['data_publicacao']))
for ano in ['2026']:
    a=[r for r in rows if r['ano_exercicio']==ano]
    print("== ano",ano,"indicacoes",len(a),"valor",sum(num(r['valor_indicacao']) for r in a))
    m=[r for r in a if r['municipio_ibge'].strip()]
    print("com municipio_ibge",len(m),"municipios distintos",len(set(r['municipio_ibge'] for r in m)))
    print("sem municipio",len(a)-len(m))
    c=collections.Counter(r['responsavel'] for r in m); v=collections.Counter(); ms=collections.defaultdict(set)
    for r in m: v[r['responsavel']]+=num(r['valor_indicacao']); ms[r['responsavel']].add(r['municipio_ibge'])
    print("deputados com indicacao municipal",len(c))
    for n,k in c.most_common(10): print(n,k,"R$",round(v[n]),"municipios",len(ms[n]))
    c2=collections.Counter(r['responsavel'] for r in a); print("TOP10 todas as indicacoes 2026",c2.most_common(10), "total responsaveis",len(c2))
    w=csv.writer(open('../indicacoes_2026_por_deputado.csv','w',newline='')); w.writerow(['responsavel','indicacoes_2026','indicacoes_com_municipio','valor_indicado_municipal','municipios'])
    for n,k in c2.most_common(): w.writerow([n,k,c.get(n,0),round(v.get(n,0),2),len(ms.get(n,()))])
    # sample
    print({k:m[0][k] for k in ['numero_indicacao','responsavel','municipio','municipio_ibge','beneficiario_nome','beneficiario_cnpj','tipo_indicacao','status_indicacao','valor_indicacao','valor_pago','data_publicacao','descricao_indicacao']})
