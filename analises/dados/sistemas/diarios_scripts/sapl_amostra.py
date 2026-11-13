import json, re, unicodedata, urllib.request, time, random
base = '/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36'
def slug(s):
    s = unicodedata.normalize('NFD', s)
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]', '', s.lower())
pop = {}
for s in json.load(open(base + 'camaras/pop2022.json'))[0]['resultados'][0]['series']:
    nome = s['localidade']['nome'].replace(' - MG', '')
    pop[slug(nome)] = (nome, int(s['serie']['2022']))
ok = [l.split()[0] for l in open(base + 'camaras/probe_out.txt') if l.split()[1] == '200']
def get(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=40).read())
res = []
for s in ok:
    try:
        d = get(f'https://sapl.{s}.mg.leg.br/api/parlamentares/parlamentar/?page_size=1')
        tot = d['pagination']['total_entries']
        res.append((s, pop.get(s, ('?', 0)), tot))
    except Exception as e:
        res.append((s, pop.get(s, ('?', 0)), 'erro ' + repr(e)[:60]))
    time.sleep(0.3)
valid = [r for r in res if isinstance(r[2], int)]
print('hosts com 200:', len(ok), ' API JSON valida:', len(valid))
json.dump(res, open(base + 'camaras/sapl_validos.json', 'w'), ensure_ascii=False)
pequenas = sorted([r for r in valid if r[1][1] and r[1][1] < 8000], key=lambda r: r[1][1])
print('SAPL validos em municipios com menos de 8 mil habitantes (Censo 2022):', len(pequenas))
for r in pequenas[:40]:
    print(r[0], r[1], r[2])
print('populacao mediana dos SAPL validos:', sorted(r[1][1] for r in valid)[len(valid) // 2])
