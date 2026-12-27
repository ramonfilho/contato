"""O pedaço de um texto longo que fala de uma parte do documento, para o modelo não receber 45 mil letras em cada chamada.

Entrada: o texto (o da compra antiga ou o estudo desta compra), as palavras de cada parte e quantas letras cabem por parte. O que acontece: o texto se divide em
pedaços de meia página, cada pedaço ganha nota pelas palavras da parte que ele tem (a palavra rara no texto vale mais, e o vizinho empresta metade da nota dele), e os
melhores entram na ordem em que estavam. Saída: o trecho, com (...) onde houve corte. Quem usa: contato/redator.py.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

from contato.redator_conferencia import simples

PEDACO = 500                    # letras, no mínimo, de cada pedaço
COMUNS = {"escrev", "parte", "quando", "sobre", "contra", "objeto", "compra", "texto", "deste", "desta", "fatos", "titulo", "ainda", "porque", "tambem", "outra", "outro",
          "dizer", "motivo"}


def raizes(texto: str) -> set[str]:
    """As palavras do texto pelo começo delas: fiscalização e fiscal contam como a mesma."""
    return {p[:6] for p in re.findall(r"[a-z]{5,}", simples(texto))} - COMUNS


def _pedacos(texto: str) -> list[str]:
    saem, atual = [], ""
    for linha in texto.splitlines():
        atual += linha + "\n"
        if (len(atual) >= PEDACO and re.search(r"[.;:]\s*$", linha)) or len(atual) >= 3 * PEDACO:
            saem.append(atual)
            atual = ""
    return [*saem, atual] if atual.strip() else saem


def trecho(texto: str, partes: Sequence[set[str]], letras: int) -> str:
    """Os pedaços que servem a cada parte (as palavras dela, em raízes), até `letras` por parte. O texto que já cabe volta inteiro."""
    if len(texto) <= letras * len(partes):
        return texto.strip()
    pedacos = _pedacos(texto)
    tem = [raizes(p) for p in pedacos]
    em_quantos = Counter(r for t in tem for r in t)
    ficam: set[int] = set()
    for palavras in partes:
        so = [sum(math.log(1 + len(pedacos) / em_quantos[r]) for r in t.intersection(palavras)) for t in tem]
        nota = [n + 0.5 * max(so[i - 1] if i else 0.0, so[i + 1] if i + 1 < len(so) else 0.0) for i, n in enumerate(so)]
        cabe = letras
        for i in sorted(range(len(pedacos)), key=lambda i: -nota[i]):
            if nota[i] <= 0 or len(pedacos[i]) > cabe:
                break
            cabe -= len(pedacos[i])
            ficam.add(i)
    saida, antes = [], -1
    for i in sorted(ficam):
        saida.append(("" if i == antes + 1 else "(...)\n") + pedacos[i].strip())
        antes = i
    return "\n".join(saida)
