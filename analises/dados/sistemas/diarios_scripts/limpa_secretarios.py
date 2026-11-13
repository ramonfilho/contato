import json, re
base='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
d=json.load(open(base+'secretarios_pares.json'))['A']
BAD=re.compile(r'INFRA|PREFEITURA|REPRESENTANTE|SECRETARIA|DIRETORIA|GESTOR|NOTIFICA|PENALIDADE|CONDUTOR|Engenheiro|Arquiteto|Clinica|Centro|CCE|Manuten|Registro|PARECER|PRESERV|LIMITA|Municipal|MG |Representante|Obras e|Município|Administra[cç]ão e Gest',re.I)
out=set()
for nome,pasta in d:
    nome=re.sub(r'^.*\b(?:Prefeito(?: de)? Municipal(?: de)?|Municipal|JUNIOR|FERRAZ|GOMES|Registro|PARECER|LIMITAÇÕES|EDC|Município)\s+(?=[A-ZÀ-Ú])','',nome) if re.search(r'Prefeito|Municipal|JUNIOR|PARECER|LIMITA|EDC|Município',nome) else nome
    if BAD.search(nome): continue
    if len(nome.split())<2: continue
    pasta=re.sub(r'\s+(Lagoa da Prata|Vig[eê]ncia|Abaet[eé]|Art|Autoria|Fundamenta.*|Link.*|www|Titular|Interino|Data da.*|ao servidor|MÉDICO|Leia se)$','',pasta).strip()
    out.add((nome.title() if nome.isupper() else nome, pasta))
pessoas=sorted(out)
print('pares nome+pasta limpos:',len(pessoas),' pessoas distintas:',len({a for a,b in pessoas}))
for a,b in pessoas: print(a,'|',b)
