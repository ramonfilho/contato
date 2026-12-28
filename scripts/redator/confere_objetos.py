"""Abre de novo o endereço oficial de cada norma da tabela dos objetos regulados e diz se o trecho guardado continua lá.

Entrada: contato/dados/objetos_regulados.json. O que acontece: cada endereço é aberto uma vez, com 3 segundos entre um e outro, e o texto da página é comparado com o trecho.
Saída: a lista do que mudou. Sem nada mudado, --grava põe o dia de hoje na tabela. --pasta lê o texto já baixado (chave da norma + .txt) em vez de abrir o endereço.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from contato.objeto_regulado import TABELA


def texto_de(url: str) -> str:
    corpo = subprocess.run(["curl", "-sL", "--max-time", "60", "-A", "Mozilla/5.0", url], capture_output=True, check=False).stdout
    if corpo[:4] == b"%PDF":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(corpo)
            f.flush()
            return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True, check=False).stdout
    try:
        s = corpo.decode("utf-8")
    except UnicodeDecodeError:
        s = corpo.decode("cp1252", "ignore")
    s = re.sub(r"(?is)<(script|style|strike|s|del)\b.*?</\1>", " ", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--pasta", type=Path)
    a.add_argument("--grava", action="store_true")
    o = a.parse_args()
    d = json.loads(TABELA.read_text(encoding="utf-8"))
    pares = [(x["norma"], x["trecho"]) for ob in d["objetos"] for x in [*ob["exige"], *ob["nao_exige"]]] + [(t["norma"], t["trecho"]) for t in d["trocadas"]]
    falta = []
    for chave in sorted({n for n, _ in pares}):
        if o.pasta:
            texto = (o.pasta / f"{chave}.txt").read_text(encoding="utf-8")
        else:
            texto = texto_de(d["normas"][chave]["url"])
            time.sleep(3)
        texto = re.sub(r"\s+", " ", texto.replace("\xad", ""))
        falta += [(d["normas"][chave]["nome"], t) for n, t in pares if n == chave and t not in texto]
    for nome, trecho in falta:
        print(f"MUDOU {nome}: {trecho}")
    print(f"{len(pares) - len(falta)} de {len(pares)} trechos estão na norma")
    if o.grava and not falta:
        d["conferida_em"] = dt.date.today().isoformat()
        TABELA.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
