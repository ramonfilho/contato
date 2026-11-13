import openpyxl,collections,csv,re,json
wb=openpyxl.load_workbook('Base_MUNIC_2024.xlsx',read_only=True,data_only=True)
res={}
for ws in wb.worksheets[1:]:
    it=ws.iter_rows(values_only=True)
    h=list(next(it)); n=0
    longstr=collections.Counter(); ex={}
    mg=0; mgrows=[]
    for r in it:
        n+=1
        uf=r[1]
        if uf=='MG': mg+=1
        for i,v in enumerate(r):
            if isinstance(v,str) and len(v)>=12 and ' ' in v and i>6:
                longstr[h[i]]+=1; ex.setdefault(h[i],v)
    res[ws.title]={'linhas':n,'mg':mg,'colunas':len(h),'colunas_com_texto_longo':dict(longstr),'ex':ex}
    print(ws.title,n,'MG',mg,'colunas',len(h),'texto longo:',dict(longstr),ex)
json.dump(res,open('scan_textos.json','w'),ensure_ascii=False,indent=1)
d=list(csv.reader(open('dicionario_munic2024.csv',encoding='utf-8')))
for r in d:
    t=' '.join(c for c in r if c)
    if re.search(r'\b(sexo|idade|escolaridade|gestor|prefeit[oa]\b|secret[aá]ri[oa]|dirigente|nome d[oa])\b',t,re.I): print('DIC:',t[:200])
