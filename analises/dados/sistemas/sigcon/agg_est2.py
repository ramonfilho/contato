import csv,collections,datetime
csv.field_size_limit(10**8)
def num(s):
    s=s.strip()
    if not s: return 0.0
    if ',' in s and '.' in s: s=s.replace('.','')
    return float(s.replace(',','.'))
rows=[r for r in csv.DictReader(open('indicacoes.csv',encoding='utf-8-sig'),delimiter=';') if r['ano_exercicio']=='2026']
d=[datetime.datetime.strptime(r['data_publicacao'],'%d/%m/%Y') for r in rows if r['data_publicacao']]
print("2026 data_publicacao",len(d),min(d).date(),max(d).date())
print("status 2026",collections.Counter(r['status_indicacao'] for r in rows))
ind=[r for r in rows if not r['responsavel'].startswith(('BLOCO','BANCADA'))]
print("individuais",len(ind),"blocos",len(rows)-len(ind))
mun=[r for r in ind if r['municipio_ibge'].strip()]
print("individuais com municipio",len(mun),"deputados",len(set(r['responsavel'] for r in ind)))
c=collections.Counter(r['responsavel'] for r in ind); v=collections.Counter(); ms=collections.defaultdict(set); ap=collections.Counter()
for r in ind:
    v[r['responsavel']]+=num(r['valor_indicacao']); 
    if r['municipio_ibge'].strip(): ms[r['responsavel']].add(r['municipio_ibge'])
    if r['status_indicacao']=='APROVADO': ap[r['responsavel']]+=1
print("TOP10 deputados individuais por numero de indicacoes 2026 (todas, nao so municipais)")
for n,k in c.most_common(10): print(f"{n}\t{k}\taprovadas={ap[n]}\tR$ {round(v[n])}\tmunicipios={len(ms[n])}")
b=collections.Counter(r['responsavel'] for r in rows if r['responsavel'].startswith(('BLOCO','BANCADA')));print("blocos",b)
# beneficiario municipal 2026
tm=[r for r in rows if r['beneficiario_tipo'] in('MUNICÍPIO','FUNDO MUNICIPAL DE SAÚDE')]
print("municipio/fundo saude 2026:",len(tm),"municipios IBGE",len(set(r['municipio_ibge'] for r in tm)),"valor",round(sum(num(r['valor_indicacao']) for r in tm)))
# by top-by-municipal only
cm=collections.Counter(r['responsavel'] for r in tm if not r['responsavel'].startswith(('BLOCO','BANCADA')))
print("top municipal individuais",cm.most_common(10))
print("tipo_indicacao",collections.Counter(r['tipo_indicacao'] for r in rows).most_common(8))
print("impositiva",collections.Counter(r['indicador_impositividade'] for r in rows))
w=csv.writer(open('../top_deputados_estaduais_indicacoes_2026.csv','w',newline='')); w.writerow(['deputado','indicacoes_2026','aprovadas','valor_indicado_R$','municipios'])
for n,k in c.most_common(): w.writerow([n,k,ap[n],round(v[n],2),len(ms[n])])
