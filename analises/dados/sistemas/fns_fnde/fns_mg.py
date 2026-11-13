import json,urllib.request,time,os,csv
B="https://consultafns.saude.gov.br/recursos/consulta-consolidada/repasse-bloco?page=1&count=10&ano=2026&sgUf=MG&coMunicipioIbge="
muns=json.load(open('mg_mun.json'))['resultado']
out='fns_mg_2026.json'
res=json.load(open(out)) if os.path.exists(out) else {}
t0=time.time(); ok=err=0
for m in muns:
    c=m['coMunicipioIbge']
    if c in res: continue
    if time.time()-t0>420: break
    try:
        r=urllib.request.Request(B+c,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
        res[c]=json.load(urllib.request.urlopen(r,timeout=60))['resultado']; ok+=1
    except Exception as e:
        err+=1; print(c,e)
    time.sleep(0.3)
json.dump(res,open(out,'w'),ensure_ascii=False)
print("feitos agora",ok,"erros",err,"total salvo",len(res),"de",len(muns),"seg",round(time.time()-t0))
