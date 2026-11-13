import json, random, sys
rows = json.load(open(sys.argv[1], encoding='utf-8'))[1:]
mun = [(r['D1N'].replace(' - MG', ''), r['D1C'], int(r['V'])) for r in rows]
print('municipios', len(mun), 'pop total', sum(m[2] for m in mun))
faixas = [('mais de 200 mil', 200001, 10**9), ('50 a 200 mil', 50001, 200000), ('20 a 50 mil', 20001, 50000), ('5 a 20 mil', 5001, 20000), ('ate 5 mil', 0, 5000)]
rnd = random.Random(20102026)
for nome, lo, hi in faixas:
    grupo = sorted([m for m in mun if lo <= m[2] <= hi], key=lambda x: x[1])
    pick = rnd.sample(grupo, 2)
    print(nome, 'municipios na faixa:', len(grupo), '-> sorteados:', pick)
