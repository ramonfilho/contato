import re, sys, unicodedata, collections, json
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
txt = open(base + 'dom_raw.txt', encoding='utf-8').read()

def norm(s):
    s = unicodedata.normalize('NFD', s)
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', s).strip().upper()

# publicacoes: terminam em "Código Identificador:XXXX"
parts = re.split(r'Código Identificador:\s*[A-Z0-9]+', txt)
pubs = [p for p in parts if p.strip()]
print('publicacoes (Codigo Identificador):', len(re.findall(r'Código Identificador:', txt)))

ENT = re.compile(r'\b(PREFEITURA MUNICIPAL DE|PREFEITURA DE|MUNICÍPIO DE|MUNICIPIO DE|CÂMARA MUNICIPAL DE|CAMARA MUNICIPAL DE|SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE|SAAE DE|FUNDO MUNICIPAL DE [A-ZÇÃÕÁÉÍÓÚ ]+ DE)\s+([A-ZÀ-Ú][A-ZÀ-Ú\' ]{2,40}?)(?=\s*(?:-|–|/|\n|,|\.|\(|ESTADO|CNPJ|SETOR|GABINETE|DECRETO|PORTARIA|EXTRATO|AVISO|LEI|$))', re.I)
tipos = collections.Counter()
mun_header = collections.Counter()
mun_any = collections.Counter()
for p in pubs:
    head = p[-3000:] if False else p[:700]
    m = ENT.search(head)
    if m:
        tipos[norm(m.group(1))] += 1
        mun_header[norm(m.group(2))] += 1
for p in pubs:
    for m in re.finditer(r'(PREFEITURA MUNICIPAL DE|PREFEITURA DE|MUNICÍPIO DE|MUNICIPIO DE)\s+([A-ZÀ-Ú][A-ZÀ-Ú\' ]{2,40}?)(?=\s*(?:-|–|/|\n|,|\.|\(|$))', p):
        if m.group(1).isupper():
            mun_any[norm(m.group(2))] += 1
print('publicacoes com entidade identificada no cabecalho (700 primeiros caracteres):', sum(mun_header.values()), 'de', len(pubs))
print('municipios distintos pelo cabecalho:', len(mun_header))
print('tipos:', dict(tipos))
print('municipios distintos em qualquer lugar em CAIXA ALTA (PREFEITURA/MUNICIPIO DE X):', len(mun_any))
json.dump({'header': mun_header, 'any': mun_any}, open(base + 'municipios_dom_4382.json', 'w'), ensure_ascii=False, indent=0)

# atos
def cnt(rx, flags=re.I):
    return len(re.findall(rx, txt, flags))
print('NOMEIA (palavra, caixa ignorada):', cnt(r'\bnomeia\b'))
print('NOMEIA caixa alta:', cnt(r'\bNOMEIA\b', 0))
print('EXONERA:', cnt(r'\bexonera\b'))
print('DESIGNA:', cnt(r'\bdesigna\b'))
print('Secretari(o/a):', cnt(r'secret[áa]ri[oa]'))
print('Secretari (substring, ignora caixa):', cnt(r'secretari'))
# publicacoes com ato de pessoal
n_pes = sum(1 for p in pubs if re.search(r'\b(nomeia|exonera|designa)\b', p, re.I))
n_pes_sec = sum(1 for p in pubs if re.search(r'\b(nomeia|exonera|designa)\b', p, re.I) and re.search(r'secretari', p, re.I))
print('publicacoes com NOMEIA/EXONERA/DESIGNA:', n_pes)
print('publicacoes com NOMEIA/EXONERA/DESIGNA e Secretari:', n_pes_sec)
print('publicacoes com Secretari:', sum(1 for p in pubs if re.search(r'secretari', p, re.I)))
# titulo do ato: linha que comeca com o verbo
tit = collections.Counter()
for m in re.finditer(r'^\s*(NOMEIA|EXONERA|DESIGNA)\b', txt, re.M):
    tit[m.group(1)] += 1
print('linhas iniciadas por verbo de ato (titulo de ementa):', dict(tit))

# nomes de secretario com pasta
pasta = re.compile(r'(?:para o cargo de |ao cargo de |no cargo de |cargo de |como |para exercer o cargo de |fun[çc][ãa]o de )?Secret[áa]ri[oa] Municipal de ([A-ZÀ-Úa-zà-ú ,]{3,60}?)(?=[\.,;\n]|\s+(?:a|à|no|na|do|da|com|desta|deste|a partir|e\b))', re.I)
# padrao 1: "<NOME>, Secretário(a) Municipal de <Pasta>" e padrao 2: "nomeia <NOME> para o cargo de Secretário Municipal de <pasta>"
P1 = re.compile(r'((?:[A-ZÀ-Ú][a-zà-ú]+|[A-ZÀ-Ú]{2,})(?: (?:d[aeo]s?|e|[A-ZÀ-Ú][a-zà-ú]+|[A-ZÀ-Ú]{2,})){1,6})\s*[,\-–]\s*Secret[áa]ri[oa] Municipal de ([A-Za-zÀ-úÇç ]{3,50}?)(?=[\.,;\n])')
P2 = re.compile(r'(?:nomeia|nomear|designa|exonera|nomear)\s+(?:a senhora |o senhor |a Sra\.? |o Sr\.? |a servidora |o servidor |a pessoa )?([A-ZÀ-Ú][A-Za-zÀ-úÇç ]{5,70}?),?\s+(?:para|do|da|ao|no)\s+(?:o\s+)?(?:cargo|exerc[ií]cio)[^.\n]{0,60}?Secret[áa]ri[oa]\s+(?:Municipal\s+)?(?:de|da|do)\s+([A-Za-zÀ-úÇç ]{3,50}?)(?=[\.,;\n])', re.I)
flat = re.sub(r'\s+', ' ', txt)
r1 = [(m.group(1), m.group(2)) for m in P1.finditer(flat)]
r2 = [(m.group(1), m.group(2)) for m in P2.finditer(flat)]
print('regex 1 (NOME, Secretario Municipal de PASTA):', len(r1), 'distintos', len(set(r1)))
print('regex 2 (nomeia/exonera NOME para o cargo de Secretario ... PASTA):', len(r2), 'distintos', len(set(r2)))
json.dump({'r1': r1, 'r2': r2}, open(base + 'secretarios_regex_4382.json', 'w'), ensure_ascii=False, indent=0)
for a, b in r1[:6]:
    print('R1 |', a, '|', b)
for a, b in r2[:8]:
    print('R2 |', a, '|', b)
