import openpyxl,csv,re
wb=openpyxl.load_workbook('Base_MUNIC_2024.xlsx',read_only=True,data_only=True)
# dicionario -> CSV
ws=wb['Dicionário']
rows=[list(r) for r in ws.iter_rows(values_only=True)]
with open('dicionario_munic2024.csv','w',newline='',encoding='utf-8') as f: csv.writer(f).writerows(rows)
print('dic linhas',len(rows)); 
for r in rows[:6]: print(r)
# cabecalhos e primeiras linhas das abas
for name in ['Recursos humanos','Governanca']:
    ws=wb[name]
    it=ws.iter_rows(values_only=True)
    h=next(it); r1=next(it); r2=next(it)
    print('\n==',name,'colunas',len(h)); print(h[:12]); print(r1[:12]); print(r2[:12])
    with open(f'aba_{name.replace(" ","_")}.csv','w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(h); w.writerow(r1); w.writerow(r2)
        for r in it: w.writerow(r)
