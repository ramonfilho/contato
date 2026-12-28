"""O edital e a minuta dos pedidos novos, a partir do termo que o redator escreveu no ensaio (scripts/redator/ensaio_no_mac.py).

Uso: python -m scripts.edital.prova_dos_pedidos PASTA_DO_REDATOR PASTA --so c1,n1 [--hoje 2026-12-28]
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from scripts.edital.prova_no_mac import resumo_em_linhas, rodar


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("do_redator", type=Path)
    a.add_argument("pasta", type=Path)
    a.add_argument("--so", required=True)
    a.add_argument("--hoje", default="2026-12-28")
    a.add_argument("--pesquisa", default="2026-12-27", help="o dia da pesquisa de preços")
    o = a.parse_args()
    for p in json.loads((o.do_redator / "pedidos.json").read_text(encoding="utf-8")):
        if p["id"] not in o.so.split(","):
            continue
        estado = json.loads((o.do_redator / "estado" / f"{p['id']}_termo_de_referencia.json").read_text(encoding="utf-8"))
        partes, ficha = estado["partes"], estado.get("ficha")          # a ficha que o estudo decidiu, como o banco a guarda
        termo = sorted(partes.values(), key=lambda x: x["ordem"])
        compra = {**p["compra"], **({"precos": p["precos"]} if p.get("precos") else p.get("no_termo") or {})}          # o preço é o da pesquisa (ensaio_no_mac --banco)
        for i in (compra.get("precos") or {}).get("itens") or []:
            i.setdefault("pesquisado_em", o.pesquisa)          # no sistema, a pesquisa de preços grava o dia em que cada preço foi achado
        _docs, resumos, chamadas, gasto = rodar(o.pasta, f"pedido_{p['id']}", compra, termo, date.fromisoformat(o.hoje), True, ficha)
        print(f"{p['id']}: {str(p['compra'].get('titulo'))[:120]} ({len(termo)} partes no termo)")
        print("\n".join(resumo_em_linhas(resumos, chamadas, gasto)), "\n")


if __name__ == "__main__":
    main()
