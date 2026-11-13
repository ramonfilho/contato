import json, csv, time, urllib.request, re
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36'
val = json.load(open(base + 'camaras/sapl_validos.json'))
val = [r for r in val if isinstance(r[2], int)]
def get(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=40).read())
rows = []
falhas = []
for s, (nome, pop), tot in val:
    page = 1
    try:
        while True:
            d = get(f'https://sapl.{s}.mg.leg.br/api/parlamentares/parlamentar/?page_size=100&page={page}')
            for r in d['results']:
                rows.append({'slug': s, 'municipio': nome, 'pop2022': pop, 'nome_parlamentar': r.get('nome_parlamentar'), 'nome_completo': r.get('nome_completo'),
                             'ativo': r.get('ativo'), 'telefone': (r.get('telefone') or '').strip(), 'celular': (r.get('telefone_celular') or '').strip(),
                             'email': (r.get('email') or '').strip()})
            if not d['pagination'].get('next_page'): break
            page += 1; time.sleep(0.3)
    except Exception as e:
        falhas.append((s, repr(e)[:80]))
    time.sleep(0.3)
with open(base + 'camaras/sapl_parlamentares_mg.csv', 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print('instancias consultadas:', len(val), ' falhas:', len(falhas), falhas[:5])
print('parlamentares totais (ativos e historicos):', len(rows))
at = [r for r in rows if r['ativo']]
print('ativos:', len(at))
def has(r, k): return bool(r[k])
tel = [r for r in at if r['telefone'] or r['celular']]
em = [r for r in at if '@' in r['email']]
print('ativos com telefone ou celular:', len(tel))
print('ativos com e-mail:', len(em))
print('ativos com os dois:', len([r for r in at if (r['telefone'] or r['celular']) and '@' in r['email']]))
# por instancia: quantas tem pelo menos um ativo
por = {}
for r in at: por.setdefault(r['slug'], []).append(r)
print('instancias com >=1 ativo:', len(por))
print('instancias em que todos os ativos tem e-mail:', sum(1 for s, l in por.items() if all('@' in x['email'] for x in l)))
print('instancias em que todos os ativos tem telefone/celular:', sum(1 for s, l in por.items() if all(x['telefone'] or x['celular'] for x in l)))
