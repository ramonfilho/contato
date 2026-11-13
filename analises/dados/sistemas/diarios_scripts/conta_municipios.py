import re, json, unicodedata, collections, sys
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
fn = sys.argv[1] if len(sys.argv) > 1 else base + 'dom_raw.txt'
def norm(s):
    s = unicodedata.normalize('NFD', s)
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', s).strip().upper()
muns = json.load(open(base + 'ibge_mg.json'))
names = {norm(m['nome']): m['nome'] for m in muns}
txt = open(fn, encoding='utf-8').read()
parts = [p for p in re.split(r'Código Identificador:\s*[A-Z0-9]+', txt) if p.strip()]
# ordena nomes por tamanho (maior primeiro) para casar "SANTA RITA DO SAPUCAI" antes de "SANTA RITA"
ordered = sorted(names, key=len, reverse=True)
alt = '|'.join(re.escape(n) for n in ordered)
HEAD = re.compile(r'(?:PREFEITURA(?: MUNICIPAL)?|MUNICIPIO|CAMARA(?: MUNICIPAL)?|SAAE|SERVICO AUTONOMO DE AGUA E ESGOTO|FUNDO MUNICIPAL DE [A-Z ]+|SECRETARIA MUNICIPAL DE [A-Z ]+|GABINETE DO PREFEITO)\s+(?:DE |DO |DA |DOS |DAS )?(' + alt + r')\b')
DATE = re.compile(r'\b(' + alt + r')\s*[/\-]\s*MG\b')
cab = collections.Counter(); dl = collections.Counter(); both = set()
for p in parts:
    h = norm(p[:900])
    m = HEAD.search(h)
    if m:
        cab[m.group(1)] += 1
    for m in DATE.finditer(norm(p)):
        dl[m.group(1)] += 1
print('arquivo:', fn)
print('publicacoes:', len(parts))
print('municipios do IBGE (853) citados no cabecalho da publicacao:', len(cab))
print('municipios do IBGE citados em linha de data "Cidade/MG":', len(dl))
u = set(cab) | set(dl)
print('uniao (cabecalho ou data):', len(u), 'de 853 =', round(100 * len(u) / 853, 1), '%')
print('publicacoes com municipio no cabecalho:', sum(cab.values()), 'de', len(parts))
json.dump(sorted(names[n] for n in u), open(fn + '.municipios.json', 'w'), ensure_ascii=False)
