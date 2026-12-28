"""Os nomes do dia a dia de cada família do Catálogo Federal (item 2.1, 27/12/2026).

Para que serve: a pessoa escreve "pasta de dente" e o Catálogo escreve DENTIFRÍCIO. Pelas palavras, a busca trazia DENTE ARTIFICIAL, e o item certo nem chegava à lista que o modelo lê.
O que consome: contato/dados/nomes_das_familias.txt, uma família por linha (M ou S, o nome do Catálogo e os outros nomes), perguntados antes ao modelo médio, no Mac, para as 12 mil famílias que
algum órgão do país já comprou (scripts/nomes_das_familias.py). Na hora do pedido nenhuma pergunta é feita ao modelo.
O que sai: as linhas que contato/compras_por_item.py (gravar_os_nomes) põe nas tabelas das compras por item, na carga semanal do Catálogo. Quem usa: a mesma peça, em familias_dos_textos.
Como se prova: tests/test_nomes_das_familias.py."""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

ARQUIVO = Path(__file__).parent / "dados" / "nomes_das_familias.txt"


def do_arquivo() -> list[tuple[bool, int, str, dict[str, int]]]:
    """[(é serviço, a ordem da família, o nome dela no Catálogo, {cada palavra do nome do dia a dia: o peso dela, em milésimos})], uma linha por nome. A palavra que está em poucas famílias pesa mais."""
    familias = [linha.split("|") for linha in ARQUIVO.read_text(encoding="utf-8").splitlines()]
    onde: dict[str, set[int]] = defaultdict(set)
    for n, (_, _, *ditos) in enumerate(familias):
        for palavra in " ".join(ditos).split():
            onde[palavra].add(n)
    peso = {palavra: round(1000 * math.log(1 + len(familias) / len(tem))) for palavra, tem in onde.items()}
    return [(jeito == "S", n, familia, {p: peso[p] for p in dito.split()}) for n, (jeito, familia, *ditos) in enumerate(familias) for dito in ditos]
