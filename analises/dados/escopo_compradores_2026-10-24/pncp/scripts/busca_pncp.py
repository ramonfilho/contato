#!/usr/bin/env python3
"""Busca no PNCP (https://pncp.gov.br/api/search/) por frase exata (entre aspas), por tipo de documento
(contrato e edital, que no PNCP e a contratacao publicada), numa UF ou no Brasil, ordenado por data
decrescente, ate passar de 01/01/2024. Grava cada item inteiro em JSONL, com o termo e o tipo.

Uso: python3 -I busca_pncp.py <saida.jsonl> <uf ou BR> <termo1|termo2|...> [paginas_max]
Escrito em 24/10/2026 para a pesquisa escopo_compradores (tarefa 03, quem compra no PNCP).
"""
import json, sys, time, urllib.request, urllib.parse, concurrent.futures as cf

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
INICIO = "2024-01-01"
FIM = "2026-10-23T23:59:59"


def get(url, tent=5):
    for a in range(tent):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            time.sleep(30 if e.code == 429 else 3 + 3 * a)
        except Exception:
            time.sleep(3 + 3 * a)
    return None


def um_termo(termo, tipo, uf, pmax):
    itens, total = [], None
    for pg in range(1, pmax + 1):
        p = {"q": '"%s"' % termo, "tipos_documento": tipo, "ordenacao": "-data", "status": "todos",
             "pagina": pg, "tam_pagina": 100}
        if uf != "BR":
            p["ufs"] = uf
        d = get("https://pncp.gov.br/api/search/?" + urllib.parse.urlencode(p))
        if d is None:
            return termo, tipo, total, itens, "falhou na pagina %d" % pg
        total = d.get("total")
        its = d.get("items") or []
        if not its:
            break
        novos = 0
        for it in its:
            dt = it.get("data_publicacao_pncp") or it.get("data_assinatura") or ""
            if dt[:10] < INICIO:
                continue
            novos += 1
            if dt > FIM:
                continue
            it["_termo"], it["_tipo"] = termo, tipo
            itens.append(it)
        if novos == 0 or len(its) < 100:
            break
        time.sleep(0.4)
    return termo, tipo, total, itens, "ok"


def main():
    saida, uf, termos = sys.argv[1], sys.argv[2], sys.argv[3].split("|")
    pmax = int(sys.argv[4]) if len(sys.argv) > 4 else 15
    t0 = time.time()
    jobs = [(t, tp) for t in termos for tp in ("contrato", "edital")]
    log = []
    with open(saida, "a") as fo, cf.ThreadPoolExecutor(4) as ex:
        futs = [ex.submit(um_termo, t, tp, uf, pmax) for t, tp in jobs]
        for f in cf.as_completed(futs):
            termo, tipo, total, itens, st = f.result()
            for it in itens:
                fo.write(json.dumps(it, ensure_ascii=False) + "\n")
            log.append({"termo": termo, "tipo": tipo, "uf": uf, "total_busca": total, "gravados_2024_2026": len(itens), "status": st})
            print(f"{termo!r} {tipo}: total {total}, gravados {len(itens)}, {st}, {time.time() - t0:.0f}s", flush=True)
    json.dump({"lido_em": time.strftime("%Y-%m-%d %H:%M:%S"), "uf": uf, "log": log}, open(saida + ".log.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
