"""Le o CSV de Estabelecimentos (latin-1, ;) pelo stdin e filtra UF=MG.
Uso: funzip arquivo.zip | python3 -I filtra_estab.py <saida_dir> <rotulo>
Grava: <rotulo>_mg_alvo.csv (MG, ativa, CNAE alvo) e <rotulo>_agg.json (contagens).
"""
import sys, csv, json, io, collections

csv.field_size_limit(10**7)
saida, rotulo = sys.argv[1], sys.argv[2]
ALVO = {"8411600", "9491000", "9430800", "9499500", "9420100", "9411100", "9412000", "9412099", "9492800", "9493600"}
cols = ["cnpj_basico","ordem","dv","matriz","fantasia","situacao","data_sit","motivo","cidade_ext","pais","data_inicio",
        "cnae_principal","cnae_sec","tipo_logr","logr","numero","compl","bairro","cep","uf","municipio",
        "ddd1","tel1","ddd2","tel2","ddd_fax","fax","email","sit_esp","data_sit_esp"]
inp = io.TextIOWrapper(sys.stdin.buffer, encoding="latin-1", newline="")
rd = csv.reader(inp, delimiter=";", quotechar='"')
tot = 0; mg = 0; mg_ativa = 0
agg = collections.defaultdict(lambda: {"n": 0, "tel": 0, "email": 0, "tel_ou_email": 0, "ambos": 0})
nlinhas_erro = 0
with open(f"{saida}/{rotulo}_mg_alvo.csv", "w", newline="", encoding="utf-8") as fo:
    w = csv.writer(fo, delimiter=";")
    w.writerow(cols)
    for r in rd:
        tot += 1
        if len(r) != 30:
            nlinhas_erro += 1
            continue
        if r[19] != "MG":
            continue
        mg += 1
        if r[5] not in ("02", "2"):
            continue
        mg_ativa += 1
        c = r[11]
        if c not in ALVO:
            continue
        tel = bool(r[21].strip() and r[22].strip())
        em = bool(r[27].strip())
        a = agg[c]
        a["n"] += 1; a["tel"] += tel; a["email"] += em; a["tel_ou_email"] += (tel or em); a["ambos"] += (tel and em)
        w.writerow(r)
json.dump({"total_linhas": tot, "mg": mg, "mg_ativa": mg_ativa, "linhas_erro": nlinhas_erro, "agg": agg},
          open(f"{saida}/{rotulo}_agg.json", "w"), ensure_ascii=False, indent=1)
print(rotulo, "total", tot, "mg", mg, "mg_ativa", mg_ativa, "erro", nlinhas_erro)
for c, a in sorted(agg.items()):
    print(c, a)
