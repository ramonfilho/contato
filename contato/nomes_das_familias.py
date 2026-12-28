"""Os nomes do dia a dia de cada família do Catálogo Federal (item 2.1, 27/12/2026).

Para que serve: a pessoa escreve "pasta de dente" e o Catálogo escreve DENTIFRÍCIO. Pelas palavras, a busca trazia DENTE ARTIFICIAL, e o item certo nem chegava à lista que o modelo lê.
O que consome: contato/dados/nomes_das_familias.txt, uma família por linha (M ou S, o nome do Catálogo e os outros nomes), perguntados antes ao modelo médio, no Mac, para as 12 mil famílias que
algum órgão do país já comprou (scripts/nomes_das_familias.py). Aqui nenhuma pergunta é feita ao modelo, e por isso a resposta sai na hora.
Quem usa: contato/compras_por_item.py (candidatos). Como se prova: tests/test_nomes_das_familias.py."""
from __future__ import annotations

import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).parent / "dados" / "nomes_das_familias.txt"
Familia = tuple[bool, str]          # (é serviço, o nome no Catálogo)


@lru_cache(maxsize=1)
def _indice() -> tuple[list[Familia], list[tuple[int, float]], dict[str, list[int]], dict[str, float]]:
    """(as famílias, de cada nome a família e o peso das palavras dele, os nomes que têm cada palavra, o peso de cada palavra). A palavra que está em poucas famílias pesa mais."""
    familias: list[Familia] = []
    nomes: list[tuple[int, tuple[str, ...]]] = []
    onde: dict[str, set[int]] = defaultdict(set)
    for linha in ARQUIVO.read_text(encoding="utf-8").splitlines():
        jeito, familia, *ditos = linha.split("|")
        familias.append((jeito == "S", familia))
        for dito in ditos:
            palavras = tuple(dict.fromkeys(dito.split()))
            nomes.append((len(familias) - 1, palavras))
            for palavra in palavras:
                onde[palavra].add(len(familias) - 1)
    peso = {palavra: math.log(1 + len(familias) / len(tem)) for palavra, tem in onde.items()}
    com: dict[str, list[int]] = defaultdict(list)
    for n, (_, palavras) in enumerate(nomes):
        for palavra in palavras:
            com[palavra].append(n)
    return familias, [(familia, sum(peso[p] for p in palavras)) for familia, palavras in nomes], dict(com), peso


def familias_ditas(ditas: list[str], quantas: int = 8) -> list[tuple[Familia, float]]:
    """[(a família, de 0 a 1 o quanto um dos nomes dela está no texto)], da que mais parece para a que menos. ditas são as palavras do texto, sem acento e no singular (compras_por_item.palavras).
    O nome inteiro no texto vale mais do que um pedaço dele: em "pasta de dente infantil", "pasta de dente" está inteiro e "dente de resina" está pela metade."""
    familias, nomes, com, peso = _indice()
    achado: dict[int, float] = defaultdict(float)
    for palavra in dict.fromkeys(ditas):
        for n in com.get(palavra, ()):
            achado[n] += peso[palavra]
    notas: dict[int, float] = defaultdict(float)
    for n, valor in achado.items():
        familia, inteiro = nomes[n]
        notas[familia] = max(notas[familia], valor * (valor / inteiro) ** 2)
    ordem = sorted(notas.items(), key=lambda x: (-x[1], x[0]))[:quantas]
    return [(familias[f], nota / ordem[0][1]) for f, nota in ordem]
