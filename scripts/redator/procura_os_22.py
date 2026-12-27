"""Conta os problemas repetidos do estudo e do termo, um por um, nos documentos que o ensaio gravou.

Entrada: PASTA/pedidos.json e PASTA/estado/<id>_<tipo>.json (scripts/redator/ensaio_no_mac.py). O que acontece: cada documento passa por contato/redator_vicios.py, o termo com o
estudo dele ao lado, e o primeiro minuto da pessoa é conferido à parte (campo em aberto, estudo sem valor em reais, dotação dada como certa, linha do plano de outra secretaria e
fala do programa). Não chama modelo. Saída: uma linha por problema, com os documentos em que ele aparece, os avisos à pessoa por documento e o custo.
Uso: python -m scripts.redator.procura_os_22 PASTA [--so c1,v2] [--trechos]
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from contato import redator, redator_vicios

FALA = re.compile(r"\bSUGEST[ÃA]O\b|\bo (?:sistema|programa) (?:escrev|reescrev|tir|complet|preench|suger|copi|anot|avis|percebeu)\w*|Escreva (?:assim|sem)|ficha da compra|campo desta parte|entram aqui no dia", re.IGNORECASE)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("--so", default="")
    a.add_argument("--trechos", action="store_true")
    o = a.parse_args()
    achados: dict[str, dict[str, str]] = defaultdict(dict)
    avisos, custo, quantos, tempos = 0, 0.0, 0, []
    for p in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8")):
        if o.so and p["id"] not in o.so.split(","):
            continue
        estudo = None
        for tipo in ("estudo_tecnico", "termo_de_referencia"):
            arquivo = o.pasta / "estado" / f"{p['id']}_{tipo}.json"
            if not arquivo.exists():
                continue
            e = json.loads(arquivo.read_text(encoding="utf-8"))
            compra = {**p["compra"], **((p.get("no_termo") or {}) if tipo == "termo_de_referencia" else {})}
            partes = sorted(e["partes"].values(), key=lambda x: x["ordem"])
            doc, texto = f"{p['id']}_{tipo[:6]}", "\n".join(x["texto"] + "\n" + "\n".join(str(c) for q in x["quadros"] for linha in q["linhas"] for c in linha) for x in partes)
            quantos, custo = quantos + 1, custo + float(e.get("custo") or 0)
            tempos.append(int(e.get("segundos") or 0))
            avisos += sum(len(x["avisos"]) for x in partes)
            for v in redator_vicios.ler(partes, tipo=tipo, natureza=redator.natureza(compra), ficha=e.get("ficha") or {}, compra=compra, outro=estudo or []):
                achados[f"{v.numero:02d} {v.nome}"].setdefault(doc, v.trecho[:110])
            if m := re.search(r"\[FALTA:[^\]]*\]", texto):
                achados["A campo em aberto"][doc] = m.group(0)[:110]
            if tipo == "estudo_tecnico" and "R$" not in texto:          # sem compra pública parecida, o estudo diz como o valor sai, e a lei aceita a cotação em anexo
                achados["B estudo sem valor em reais" if "a três empresas" not in texto else "- estudo sem valor em reais que diz de onde o valor sai (não é problema)"][doc] = ""
            if m := re.search(r"despesa (?:corre|correrá) pela dotação[^.]{0,60}", texto):
                achados["C dotação dada como certa"][doc] = m.group(0)
            if m := FALA.search(texto):
                achados["E fala do programa"][doc] = texto[max(0, m.start() - 40):m.end() + 40].replace("\n", " ")
            estudo = partes
    print(f"{quantos} documentos, {avisos / max(1, quantos):.1f} avisos por documento, US$ {custo:.2f} no total, {sorted(tempos)[len(tempos) // 2] if tempos else 0} s no meio e {max(tempos, default=0)} s no pior")
    for nome in sorted(achados):
        print(f"{nome}: {len(achados[nome])} | {', '.join(achados[nome])}")
        if o.trechos:
            for doc, trecho in list(achados[nome].items())[:3]:
                print(f"    {doc}: {trecho}")


if __name__ == "__main__":
    main()
