import json, csv, time, urllib.request, collections
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36'
def get(u): return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=40).read())
rows = list(csv.DictReader(open(base + 'camaras/sapl_parlamentares_mg.csv', encoding='utf-8')))
# precisamos do id: refaz leitura com id
slugs = sorted({r['slug'] for r in rows})
out = []; sem_mandato = []; sem_leg = []
for s in slugs:
    try:
        legs = get(f'https://sapl.{s}.mg.leg.br/api/parlamentares/legislatura/?page_size=50')['results']
        atual = [l for l in legs if l['data_inicio'] <= '2026-10-17' <= l['data_fim']]
        if not atual: sem_leg.append(s); continue
        lid = atual[0]['id']
        ids = set(); page = 1
        while True:
            d = get(f'https://sapl.{s}.mg.leg.br/api/parlamentares/mandato/?page_size=100&page={page}&legislatura={lid}')
            for m in d['results']: ids.add(m['parlamentar'])
            if not d['pagination'].get('next_page'): break
            page += 1; time.sleep(0.3)
        if not ids: sem_mandato.append(s); continue
        page = 1
        while True:
            d = get(f'https://sapl.{s}.mg.leg.br/api/parlamentares/parlamentar/?page_size=100&page={page}')
            for r in d['results']:
                if r['id'] in ids:
                    out.append({'slug': s, 'id': r['id'], 'nome_parlamentar': r['nome_parlamentar'], 'telefone': (r.get('telefone') or '').strip(), 'celular': (r.get('telefone_celular') or '').strip(), 'email': (r.get('email') or '').strip()})
            if not d['pagination'].get('next_page'): break
            page += 1; time.sleep(0.3)
    except Exception as e:
        sem_leg.append(s + ' ERRO ' + repr(e)[:50])
    time.sleep(0.3)
json.dump({'out': out, 'sem_mandato': sem_mandato, 'sem_leg': sem_leg}, open(base + 'camaras/sapl_mandato_atual.json', 'w'), ensure_ascii=False)
with open(base + 'camaras/sapl_vereadores_legislatura_2025_2028.csv', 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
por = collections.defaultdict(list)
for r in out: por[r['slug']].append(r)
print('instancias SAPL:', len(slugs), ' com mandatos da legislatura atual cadastrados:', len(por), ' sem legislatura atual:', len(sem_leg), ' legislatura sem mandato:', len(sem_mandato))
print('vereadores em mandato (2025-2028):', len(out), ' media por camara:', round(len(out) / len(por), 1))
tel = [r for r in out if r['telefone'] or r['celular']]
em = [r for r in out if '@' in r['email']]
print('com telefone ou celular:', len(tel), round(100 * len(tel) / len(out), 1), '%')
print('com e-mail:', len(em), round(100 * len(em) / len(out), 1), '%')
print('com os dois:', len([r for r in out if (r['telefone'] or r['celular']) and '@' in r['email']]))
print('camaras em que algum vereador tem telefone:', sum(1 for l in por.values() if any(x['telefone'] or x['celular'] for x in l)))
print('camaras em que algum vereador tem e-mail:', sum(1 for l in por.values() if any('@' in x['email'] for x in l)))
