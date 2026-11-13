import openpyxl,collections,csv
wb=openpyxl.load_workbook('Base_MUNIC_2024.xlsx',read_only=True,data_only=True)
def col(sheet,names):
    ws=wb[sheet]; it=ws.iter_rows(values_only=True); h=list(next(it)); idx={n:h.index(n) for n in names}
    c={n:collections.Counter() for n in names}; ex={n:[] for n in names}
    for r in it:
        if r[1]!='MG': continue
        for n,i in idx.items():
            c[n][r[i]]+=1
    return c
for sh,names in [('Informática e comunicação',['Mtic15','Mtic16','Mtic04']),('Governanca',['Mgov33','Mgov03','Mgov09'])]:
    try:
        c=col(sh,names)
    except ValueError as e:
        print(sh,'erro',e); continue
    for n,v in c.items(): print(sh,n,v.most_common(6))
# habitacao / agropecuaria perfil gestor em MG
for sh,names in [('Habitacao',['Mhab01','Mhab03','Mhab04','Mhab051','Mhab06']),('Agropecuária',['Magr01','Magr03','Magr04','Magr051','Magr06']),('Transporte e mobilidade urbana',['Mtra01','Mtra03','Mtra04','Mtra051','Mtra06'])]:
    c=col(sh,names)
    for n,v in c.items(): print(sh,n,v.most_common(7))
