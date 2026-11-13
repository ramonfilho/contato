import re, sys, json, collections
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
fn = sys.argv[1] if len(sys.argv) > 1 else base + 'dom_raw.txt'
txt = open(fn, encoding='utf-8').read()
flat = re.sub(r'\s+', ' ', txt)
W = r"(?:[A-ZÀ-Ú]{2,}|[A-ZÀ-Ú][a-zà-ú]+)"
PART = r"(?:d[aeo]s?|e)"
NAME = rf"{W}(?: (?:{PART}|{W})){{1,6}}"
PASTA = r"([A-ZÀ-Úa-zà-ú][A-Za-zÀ-úÇç ]{2,45}?)(?=[\.,;:]| [A-Z]{3,}| Publicado| Prefeit| Matr| Portaria| Decreto| \d|$)"
# padrao A: assinatura "NOME Secretário(a) Municipal de PASTA"
RA = re.compile(rf"({NAME}) Secret[áa]ri[oa] (?:Municipal )?(?:de|da|do) {PASTA}")
# padrao B: ato "Fica nomeado(a) ... NOME para ocupar o cargo de Secretário(a) Municipal"
RB = re.compile(rf"(?:nomead[oa]|designad[oa]|exonerad[oa]|nomear|exonerar|nomeia|exonera)[^.]{{0,80}}?(?:servidor[a]?|senhor[a]?|Sr[a]?\.?) ({NAME}),? (?:para|do|da|no|ao)[^.]{{0,40}}?cargo de Secret[áa]ri[oa] Municipal(?: de| da| do)? ?{PASTA}?", re.I)
ra = [(m.group(1), m.group(2).strip()) for m in RA.finditer(flat)]
rb = [(m.group(1), (m.group(2) or '').strip()) for m in RB.finditer(flat)]
print('padrao A (assinatura NOME + Secretario(a) Municipal de PASTA): ocorrencias', len(ra), ', pares distintos', len(set(ra)))
print('padrao B (ato nomeia/exonera NOME para o cargo de Secretario Municipal ...): ocorrencias', len(rb), ', pares distintos', len(set(rb)))
dist = sorted(set(ra))
json.dump({'A': dist, 'B': sorted(set(rb))}, open(base + 'secretarios_pares.json', 'w'), ensure_ascii=False, indent=0)
print('--- 10 linhas literais do padrao A (nome | pasta)')
import random
random.seed(7)
for a, b in random.sample(dist, min(10, len(dist))):
    print(f'{a} | {b}')
print('--- padrao B')
for a, b in sorted(set(rb))[:10]:
    print(f'{a} | {b}')
