import json,urllib.request,time,collections,csv
H="https://api-publica.transferegov.gestao.gov.br/"
def get(u):
    r=urllib.request.Request(H+u,headers={"User-Agent":"Mozilla/5.0"})
    return json.load(urllib.request.urlopen(r,timeout=90))
rows=[];p=1
while True:
    d=get(f"parcerias/beneficiario_emenda_parlamentar?sg_uf_beneficiario_emenda=MG&aa_emenda=2026&tamanho_da_pagina=200&pagina={p}")
    rows+=d['data']; print(p,len(d['data']),d['total_items'],flush=True)
    if p>=d['total_pages']: break
    p+=1; time.sleep(0.3)
json.dump(rows,open('parc_mg_2026.json','w'),ensure_ascii=False)
print(len(rows)); print(list(rows[0].keys()))
c=collections.Counter(r['nm_parlamentar'] for r in rows); v=collections.Counter()
for r in rows: v[r['nm_parlamentar']]+=r.get('vl_total_emenda') or 0
print("autores",len(c),"municipios",len(set(r['nr_cnpj_beneficiario_emenda'] for r in rows)))
for n,k in c.most_common(12): print(n,k)
print(collections.Counter((r.get('nm_municipio_beneficiario_emenda'))for r in rows).most_common(3))
