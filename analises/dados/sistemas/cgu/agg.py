import csv,collections,re,sys
D="zip/x/"
def num(s):
    s=s.strip().replace('.','').replace(',','.') 
    try: return float(s)
    except: return 0.0
rows=list(csv.DictReader(open(D+"EmendasParlamentares_PorFavorecido.csv",encoding='latin1'),delimiter=';'))
print("PorFavorecido linhas",len(rows))
print("Ano/Mês min-max",min(r['Ano/Mês'] for r in rows),max(r['Ano/Mês'] for r in rows))
print("amostra",rows[0])
mg=[r for r in rows if r['UF Favorecido']=='MG' and r['Ano/Mês'].startswith('2026')]
print("MG 2026 linhas",len(mg),"soma",sum(num(r['Valor Recebido']) for r in mg))
pub=[r for r in mg if r['Natureza Jurídica'].lower().startswith(('município','municipio')) or 'municip' in r['Favorecido'].lower() or 'fundo mun' in r['Favorecido'].lower()]
print("MG 2026 favorecido municipal",len(pub),"CNPJs",len(set(r['Código do Favorecido'] for r in pub)),"municipios",len(set(r['Município Favorecido'] for r in pub)))
print(collections.Counter(r['Natureza Jurídica'] for r in mg).most_common(8))
c=collections.Counter(); v=collections.Counter(); mset=collections.defaultdict(set)
for r in pub:
    n=r['Nome do Autor da Emenda']; c[n]+=1; v[n]+=num(r['Valor Recebido']); mset[n].add(r['Município Favorecido'])
for n,k in v.most_common(12): print(n,"R$",round(k),"linhas",c[n],"municipios",len(mset[n]))
w=csv.writer(open('mg2026_favorecido_municipal_por_autor.csv','w',newline='')); w.writerow(['autor','valor_recebido','linhas','municipios'])
for n,k in v.most_common(): w.writerow([n,round(k,2),c[n],len(mset[n])])
