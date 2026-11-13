import re, json, unicodedata
base='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
def norm(s):
    s=unicodedata.normalize('NFD',s); s=''.join(c for c in s if unicodedata.category(c)!='Mn'); return re.sub(r'\s+',' ',s).strip().upper()
muns=json.load(open(base+'ibge_mg.json')); names={norm(m['nome']):m['nome'] for m in muns}
alt='|'.join(re.escape(n) for n in sorted(names,key=len,reverse=True))
HEAD=re.compile(r'(?:PREFEITURA(?: MUNICIPAL)?|MUNICIPIO|CAMARA(?: MUNICIPAL)?|SAAE|GABINETE DO PREFEITO)\s+(?:DE |DO |DA )?('+alt+r')\b')
DATE=re.compile(r'\b('+alt+r')\s*[/\-]\s*MG\b')
txt=open(base+'dom_raw.txt',encoding='utf-8').read()
pubs=[p for p in re.split(r'Código Identificador:\s*[A-Z0-9]+',txt) if p.strip()]
pairs=json.load(open(base+'secretarios_pares.json'))['A']
W=r"(?:[A-ZÀ-Ú]{2,}|[A-ZÀ-Ú][a-zà-ú]+)"
rows=set()
good=['Adriana Aparecida Ferreira','Alda Ferreira Da Silva Fernandes']
for p in pubs:
    f=re.sub(r'\s+',' ',p); n=norm(f)
    m=HEAD.search(n[:900]) or DATE.search(n)
    mun=names[m.group(1)] if m else ''
    for mm in re.finditer(rf"({W}(?: (?:d[aeo]s?|e|{W})){{1,6}}) Secret[áa]ri[oa] (?:Municipal )?(?:de|da|do) ([A-ZÀ-Úa-zà-ú][A-Za-zÀ-úÇç ]{{2,45}}?)(?=[\.,;:]| [A-Z]{{3,}}| Publicado| Prefeit| Matr| Portaria| Decreto| \d|$)",f):
        nome=mm.group(1)
        if re.search(r'INFRA|PREFEITURA|REPRESENTANTE|SECRETARIA|DIRETORIA|NOTIFICA|PENALIDADE|CONDUTOR|Prefeito|Municipal|Representante|Gestor|Engenheiro|Arquiteto|Clinica|Centro|CCE|Manuten|PARECER|PRESERV',nome,re.I): continue
        rows.add((mun,nome.title() if nome.isupper() else nome,re.sub(r'\s+(Lagoa da Prata|Vig[eê]ncia|Abaet[eé]|Art|Autoria|Fundamenta.*|Link.*|www|Titular|Interino|Data da.*)$','',mm.group(2)).strip()))
rows=sorted(rows)
com=[r for r in rows if r[0]]
print('linhas nome+pasta (publicacao unica):',len(rows),' com municipio identificado:',len(com),' municipios distintos:',len({r[0] for r in com}))
json.dump(rows,open(base+'secretarios_municipio.json','w'),ensure_ascii=False)
import csv
with open(base+'secretarios_municipio_4382.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerow(['municipio','nome','pasta']); w.writerows(rows)
for r in com[:14]: print(' | '.join(r))
