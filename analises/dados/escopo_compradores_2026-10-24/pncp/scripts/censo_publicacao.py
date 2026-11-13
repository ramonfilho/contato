#!/usr/bin/env python3
"""Censo das contratacoes publicadas no PNCP numa UF, por mes e modalidade, pela API de consulta
(https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao). Grava uma linha enxuta por contratacao:
CNPJ e nome do orgao, esfera, poder, unidade (codigo, nome, IBGE), modalidade, valores, situacao e o
objeto (ate 600 caracteres).

Uso: python3 -I censo_publicacao.py <saida.jsonl> <UF> <AAAA> <modalidades separadas por virgula> [meses 1-12]
Modalidades do PNCP: 6 pregao eletronico, 8 dispensa, 9 inexigibilidade, 4 concorrencia eletronica.
Escrito em 24/10/2026 para a tarefa 03 do escopo de compradores.
"""
import json, sys, time, calendar, urllib.request, urllib.parse, concurrent.futures as cf

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
BASE = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?"


def get(url, tent=6):
    for a in range(tent):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                if r.status == 204:
                    return {"data": [], "totalPaginas": 0}
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            time.sleep(30 if e.code == 429 else 3 + 3 * a)
        except Exception:
            time.sleep(3 + 3 * a)
    return None


def enxuga(r):
    o, u = r.get("orgaoEntidade") or {}, r.get("unidadeOrgao") or {}
    return {"ctrl": r.get("numeroControlePNCP"), "cnpj": o.get("cnpj"), "orgao": o.get("razaoSocial"), "esfera": o.get("esferaId"),
            "poder": o.get("poderId"), "uni_cod": u.get("codigoUnidade"), "uni_nome": u.get("nomeUnidade"), "ibge": u.get("codigoIbge"),
            "mun": u.get("municipioNome"), "mod": r.get("modalidadeId"), "mod_nome": r.get("modalidadeNome"),
            "v_est": r.get("valorTotalEstimado"), "v_hom": r.get("valorTotalHomologado"), "sit": r.get("situacaoCompraNome"),
            "pub": (r.get("dataPublicacaoPncp") or "")[:10], "srp": r.get("srp"), "objeto": (r.get("objetoCompra") or "")[:600]}


def pagina(uf, ini, fim, mod, pg):
    p = {"dataInicial": ini, "dataFinal": fim, "codigoModalidadeContratacao": mod, "uf": uf, "pagina": pg, "tamanhoPagina": 50}
    return get(BASE + urllib.parse.urlencode(p))


def main():
    saida, uf, ano, mods = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4].split(",")
    meses = [int(m) for m in sys.argv[5].split(",")] if len(sys.argv) > 5 else list(range(1, 13))
    t0 = time.time()
    log, falhas = [], []
    with open(saida, "a") as fo, cf.ThreadPoolExecutor(6) as ex:
        for mod in mods:
            for m in meses:
                ini = "%d%02d01" % (ano, m)
                fim = "%d%02d%02d" % (ano, m, calendar.monthrange(ano, m)[1])
                d = pagina(uf, ini, fim, mod, 1)
                if d is None:
                    falhas.append((mod, m, 1))
                    continue
                tp = d.get("totalPaginas") or 0
                n = 0
                for r in d.get("data") or []:
                    fo.write(json.dumps(enxuga(r), ensure_ascii=False) + "\n"); n += 1
                futs = {ex.submit(pagina, uf, ini, fim, mod, pg): pg for pg in range(2, tp + 1)}
                for f in cf.as_completed(futs):
                    dd = f.result()
                    if dd is None:
                        falhas.append((mod, m, futs[f]))
                        continue
                    for r in dd.get("data") or []:
                        fo.write(json.dumps(enxuga(r), ensure_ascii=False) + "\n"); n += 1
                log.append({"mod": mod, "mes": m, "total": d.get("totalRegistros"), "paginas": tp, "gravados": n})
                print(f"mod {mod} mes {m}: total {d.get('totalRegistros')}, gravados {n}, {time.time() - t0:.0f}s", flush=True)
    json.dump({"lido_em": time.strftime("%Y-%m-%d %H:%M:%S"), "uf": uf, "ano": ano, "log": log, "falhas": falhas},
              open(saida + ".log.%s.json" % "_".join(mods), "w"), ensure_ascii=False, indent=1)
    print("falhas", len(falhas), falhas[:20])


if __name__ == "__main__":
    main()
