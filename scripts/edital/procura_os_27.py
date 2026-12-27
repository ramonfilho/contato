"""Procura os 27 problemas da terceira leitura em editais prontos (contato/problemas_do_edital.py) e mostra a tabela, com um edital por linha.

Entrada: pastas com <nome>_edital.txt e <nome>_minuta.txt, ou o texto de um edital publicado. Saída: os números achados em cada um e, com --trechos, o trecho de cada achado.
Uso: python -m scripts.edital.procura_os_27 PASTA_OU_ARQUIVO... [--so cafe,c1] [--trechos] [--numero 14]
"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

from contato import problemas_do_edital as os_27


def ler(edital: Path) -> os_27.Documento:
    minuta = edital.with_name(edital.name.replace("_edital", "_minuta"))
    return os_27.do_texto(edital.read_text(encoding="utf-8"), minuta.read_text(encoding="utf-8") if minuta != edital and minuta.exists() else "")


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("onde", type=Path, nargs="+")
    a.add_argument("--so")
    a.add_argument("--trechos", action="store_true")
    a.add_argument("--numero", type=int)
    o = a.parse_args()
    soma: Counter[int] = Counter()
    for arquivo in [f for p in o.onde for f in (sorted(p.glob("*_edital.txt")) if p.is_dir() else [p])]:
        nome = re.sub(r"^pedido_|_edital$", "", arquivo.stem)
        if o.so and nome not in o.so.split(","):
            continue
        achados = [x for x in os_27.procurar(ler(arquivo)) if o.numero in (None, x.numero)]
        soma.update({x.numero for x in achados})
        print(f"{nome}: " + ", ".join(f"{n}{'' if len(q) == 1 else f' ({len(q)})'} {'/'.join(sorted({x.onde[0] for x in q}))}" for n in sorted({x.numero for x in achados}) if (q := [x for x in achados if x.numero == n])))
        if o.trechos:
            print("\n".join(f"   {x.numero} [{x.onde}] {x.porque}: {x.trecho[:150]}" for x in achados))
    print("Em quantos editais cada um aparece:", dict(sorted(soma.items())))


if __name__ == "__main__":
    main()
