# Conta, sem imprimir nenhum contato, quantos e-mails e telefones da base SAPL de 17/10/2026
# (vereadores da legislatura 2025-2028) ficam em canal institucional e quantos em canal pessoal.
# Uso: python3 -I sapl_canal_institucional.py <sapl_vereadores_legislatura_2025_2028.csv> <saida.csv>
import csv, re, sys
from collections import Counter, defaultdict

PESSOAL = ("gmail.com", "hotmail.com", "hotmail.com.br", "yahoo.com", "yahoo.com.br", "outlook.com",
           "outlook.com.br", "live.com", "msn.com", "bol.com.br", "uol.com.br", "icloud.com",
           "terra.com.br", "ig.com.br", "globo.com", "globomail.com", "zipmail.com.br", "me.com")

def dominio(e):
    e = (e or "").strip().lower()
    return e.split("@", 1)[1] if "@" in e else ""

def digitos(t):
    return re.sub(r"\D", "", t or "")

rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
c = Counter()
fones_por_camara = defaultdict(Counter)
for r in rows:
    c["vereadores"] += 1
    d = dominio(r.get("email"))
    if d:
        c["com_email"] += 1
        if d in PESSOAL:
            c["email_provedor_pessoal"] += 1
        elif d.endswith(".leg.br") or d.endswith(".gov.br"):
            c["email_dominio_leg_ou_gov"] += 1
        else:
            c["email_outro_dominio"] += 1
    tel = digitos(r.get("telefone"))
    cel = digitos(r.get("celular"))
    if tel:
        fones_por_camara[r["slug"]][tel] += 1
    if tel or cel:
        c["com_telefone_ou_celular"] += 1
    if tel and not cel:
        c["so_telefone"] += 1
    if cel and not tel:
        c["so_celular"] += 1
    if tel and cel:
        c["telefone_e_celular"] += 1
    if cel and len(cel) >= 10 and cel[-9] == "9":
        c["celular_com_nono_digito"] += 1

# Telefone repetido em 3 ou mais vereadores da mesma câmara tende a ser o número geral da casa.
for slug, cnt in fones_por_camara.items():
    for tel, n in cnt.items():
        if n >= 3:
            c["vereadores_com_telefone_repetido_3mais_na_camara"] += n
c["camaras"] = len({r["slug"] for r in rows})

w = csv.writer(open(sys.argv[2], "w", encoding="utf-8", newline=""))
w.writerow(["medida", "valor"])
for k in ["camaras", "vereadores", "com_email", "email_dominio_leg_ou_gov", "email_provedor_pessoal",
          "email_outro_dominio", "com_telefone_ou_celular", "so_telefone", "so_celular",
          "telefone_e_celular", "celular_com_nono_digito",
          "vereadores_com_telefone_repetido_3mais_na_camara"]:
    w.writerow([k, c[k]])
    print(k, c[k])
