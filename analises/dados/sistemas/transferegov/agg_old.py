import json,urllib.request,time,csv,collections,sys
O="https://api.transferegov.gestao.gov.br/transferenciasespeciais/"
def get(path):
    r=urllib.request.Request(O+path,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
    return json.load(urllib.request.urlopen(r,timeout=90))
def pull(table,flt,lim=1000):
    out=[];off=0
    while True:
        d=get(f"{table}?{flt}&limit={lim}&offset={off}")
        out+=d; print(table,off,len(d),flush=True)
        if len(d)<lim: break
        off+=lim; time.sleep(0.3)
    return out
pa=pull("plano_acao_especial","ano_plano_acao=eq.2026&uf_beneficiario_plano_acao=eq.MG")
json.dump(pa,open("pa_mg_2026.json","w"),ensure_ascii=False)
print("planos MG 2026:",len(pa))
mun=set(p['cnpj_beneficiario_plano_acao'] for p in pa)
print("beneficiarios distintos:",len(mun))
c=collections.Counter(); v=collections.Counter()
for p in pa:
    n=p['nome_parlamentar_emenda_plano_acao']; c[n]+=1; v[n]+=(p['valor_custeio_plano_acao'] or 0)+(p['valor_investimento_plano_acao'] or 0)
print("total R$:",sum(v.values()))
print("autores distintos:",len(c))
for n,k in c.most_common(15): print(n,k,round(v[n]))
print("situacoes:",collections.Counter(p['situacao_plano_acao'] for p in pa))
# empenhos MG (all years) filtro uf
em=pull("empenho_especial","uf_beneficiario_empenho=eq.MG&data_emissao_empenho=gte.2026-01-01")
json.dump(em,open("emp_mg_2026.json","w"),ensure_ascii=False)
print("empenhos MG 2026:",len(em),"soma",sum(e['valor_empenho'] for e in em))
