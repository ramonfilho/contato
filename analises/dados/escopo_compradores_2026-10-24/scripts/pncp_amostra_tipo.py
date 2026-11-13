#!/usr/bin/env python3
"""Sinal de compra em nome proprio, por tipo: sorteia N CNPJs matriz ativos de Minas de cada tipo
(semente fixa) e pergunta a API de consulta do PNCP quantos contratos cada CNPJ publicou como orgao
contratante nos ultimos 365 dias. Nao olha o objeto do contrato (outro agente mede as compras).

Uso: python3 -I pncp_amostra_tipo.py <MG_fino_cnpjs_classificados.csv> <saida.json> [N] [workers]
Escrito em 24/10/2026.
"""
import csv, json, random, sys, time, urllib.request, collections
from concurrent.futures import ThreadPoolExecutor

URL = "https://pncp.gov.br/api/consulta/v1/contratos?dataInicial={ini}&dataFinal={fim}&cnpjOrgao={cnpj}&pagina=1&tamanhoPagina=10"
INI, FIM = "20251024", "20261023"


def consulta(cnpj):
    for i in range(3):
        try:
            req = urllib.request.Request(URL.format(ini=INI, fim=FIM, cnpj=cnpj), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                if r.status == 204:
                    return 0
                corpo = r.read()
                if not corpo:
                    return 0
                return json.loads(corpo).get("totalRegistros", 0)
        except urllib.error.HTTPError as e:
            if e.code in (204, 404):
                return 0
            time.sleep(10 if e.code == 429 else 3)
        except Exception:
            time.sleep(3)
    return None


def main():
    fcsv, saida = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    w = int(sys.argv[4]) if len(sys.argv) > 4 else 8
    por_tipo = collections.defaultdict(list)
    for r in csv.DictReader(open(fcsv, encoding="utf-8")):
        if r["matriz"] == "1":
            por_tipo[r["tipo"]].append(r)
    rnd = random.Random(42)
    amostra = []
    for t in sorted(por_tipo):
        L = sorted(por_tipo[t], key=lambda x: x["cnpj"])
        for r in rnd.sample(L, min(n, len(L))):
            amostra.append(r)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=w) as ex:
        res = list(ex.map(lambda r: consulta(r["cnpj"]), amostra))
    out = []
    for r, k in zip(amostra, res):
        out.append({"tipo": r["tipo"], "cnpj": r["cnpj"], "razao_social": r["razao_social"], "municipio": r["municipio"],
                    "natureza": r["natureza"], "contratos_365d": k})
    resumo = collections.defaultdict(lambda: {"amostra": 0, "com_contrato": 0, "sem_contrato": 0, "falhou": 0})
    for o in out:
        s = resumo[o["tipo"]]
        s["amostra"] += 1
        if o["contratos_365d"] is None:
            s["falhou"] += 1
        elif o["contratos_365d"] > 0:
            s["com_contrato"] += 1
        else:
            s["sem_contrato"] += 1
    json.dump({"lido_em": time.strftime("%Y-%m-%d %H:%M"), "janela": [INI, FIM], "fonte": URL, "n_por_tipo": n,
               "resumo": resumo, "linhas": out}, open(saida, "w"), ensure_ascii=False, indent=1)
    print(f"{len(amostra)} consultas em {time.time() - t0:.0f}s")
    for t, s in sorted(resumo.items()):
        print(t, dict(s))


if __name__ == "__main__":
    main()
