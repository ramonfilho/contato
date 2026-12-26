"""Refaz contato/acentos_da_base.json: a forma com acento das palavras que os documentos e os objetos das compras de Contagem mais escrevem com ele (26/12/2026).

Para que serve: contato/mesmas_palavras.py devolve o acento ao pedido antes de ele ir aos modelos. O arquivo não precisa acompanhar a base: palavra que falta vai sem o acento.
Entrada: a URL de uma cópia local da base (scripts/bancada_da_busca copiar). O que acontece: conta cada forma de cada palavra de 3 letras ou mais, fora das escritas todas em
maiúscula, onde o acento some. Fica a que tem acento, é a mais comum e aparece MINIMO vezes. Saída: o arquivo refeito.
Uso: python3 scripts/acentos_da_base.py postgresql://127.0.0.1:5499/<cópia>"""
from __future__ import annotations

import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contato import db  # noqa: E402
from contato.mesmas_palavras import ACENTOS, mesmas_palavras  # noqa: E402

MINIMO = 5
FONTES = ("SELECT texto AS t FROM texto_do_documento_da_compra", "SELECT objeto AS t FROM compra_publicada_do_orgao")


def acentos(textos) -> dict[str, str]:
    formas: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for texto in textos:
        for palavra in re.findall(r"[^\W\d_]{3,}", unicodedata.normalize("NFC", texto or "")):
            if not palavra.isupper():
                formas[mesmas_palavras(palavra)][palavra.lower()] += 1
    mais = {chave: max(c, key=lambda f: (c[f], f)) for chave, c in formas.items()}
    return {chave: forma for chave, forma in sorted(mais.items()) if forma != chave and formas[chave][forma] >= MINIMO}


if __name__ == "__main__":
    con = db.abrir(sys.argv[1])
    achados = acentos(l["t"] for sql in FONTES for l in con.execute(sql).fetchall())
    ACENTOS.write_text(json.dumps(achados, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(achados), "palavras em", ACENTOS)
