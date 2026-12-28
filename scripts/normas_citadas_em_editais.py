"""Conta em quantos editais, de qualquer objeto, cada norma aparece, e grava contato/dados/leis/citadas_em_editais.json (28/12/2026).

Para que serve: a norma que quase todo edital cita (Lei 14.133, LGPD) não diz nada de uma compra, e a que só os editais de botina citam diz. A conta separa as duas sem ninguém escrever lista.
Entrada: o texto dos documentos do banco do piloto (texto_do_documento_da_compra) e, se houver, uma pasta de arquivos json com [{orgao, compra, texto}] de outros órgãos.
Saída: {normas: {norma: parte dos editais}}, com a maior das duas partes, só do que passa de MINIMO. Uso, no Mac:
    python scripts/normas_citadas_em_editais.py --banco URL [--pasta PASTA]
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psycopg

from contato import leis_procura

MINIMO = 0.02


def partes(textos) -> tuple[dict[str, float], int]:
    conta, n = Counter(), 0
    for t in textos:
        conta.update({*leis_procura.normas_citadas(t), *leis_procura.registros_pedidos(t)})
        n += 1
    return {k: v / n for k, v in conta.items()} if n else {}, n


def main() -> None:
    pai = argparse.ArgumentParser()
    pai.add_argument("--banco", required=True)
    pai.add_argument("--pasta", type=Path)
    a = pai.parse_args()
    with psycopg.connect(a.banco) as con, con.cursor("textos") as cur:
        cur.itersize = 20
        cur.execute("SELECT string_agg(texto, E'\\n') FROM texto_do_documento_da_compra GROUP BY chave_compra")
        daqui, n = partes(x[0] for x in cur)
    fora, m = partes({x["compra"]: x["texto"] for f in sorted(a.pasta.glob("*.json")) for x in json.loads(f.read_text(encoding="utf-8"))}.values()) if a.pasta else ({}, 0)
    normas = {k: round(max(daqui.get(k, 0), fora.get(k, 0)), 3) for k in sorted({*daqui, *fora}) if max(daqui.get(k, 0), fora.get(k, 0)) >= MINIMO}
    leis_procura.CITADAS.write_text(json.dumps({"editais_do_piloto": n, "editais_de_outros_orgaos": m, "normas": normas}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(n, m, len(normas), sorted(normas.items(), key=lambda x: -x[1])[:14])


if __name__ == "__main__":
    main()
