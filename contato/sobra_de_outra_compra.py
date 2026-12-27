"""Nada da compra que serviu de modelo passa para a compra nova: nome, prova, cidade, número de processo ou "a compra anterior".

Entrada: a frase ou a ficha recém-decidida, os textos das outras compras e o que o pedido diz.
O que acontece: o nome próprio que está no texto antigo e não está no pedido denuncia a frase, e também a que conta um fato de "a compra anterior" quando o pedido não fala de nenhuma.
Saída: `sobras` devolve os trechos, e `limpar` devolve a ficha sem as frases que os têm. Quem usa: contato/redator.py e a conferência dos documentos.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

from contato.redator_conferencia import Antigo, simples

_EM_CAIXA = re.compile(r"\b[A-ZÀ-Ý][A-ZÀ-Ý0-9]{2,}(?: (?:D[AEO]S? |E )?[A-ZÀ-Ý0-9]{2,}){1,5}\b")
_LUGAR = re.compile(r"\b(?:munic[ií]pio|prefeitura(?: municipal)?|c[aâ]mara(?: municipal)?|cidade) de ((?-i:[A-ZÀ-Ý])[\wÀ-ÿ]+(?: (?:d[aeo]s? )?(?-i:[A-ZÀ-Ý])[\wÀ-ÿ]+){0,3})", re.IGNORECASE)
_NUMERO = re.compile(r"\b(?:processo|preg[aã]o|contrato|edital|ata|dispensa|inexigibilidade)[^.;,]{0,25}?(\d{1,6}/\d{4})", re.IGNORECASE)
_DE_ANTES = re.compile(r"\b(?:a|na|da|pela) (?:compra|contratacao|licitacao|aquisicao) (?:anterior|passada|antiga)\b|\b(?:compra|contratacao) (?:feita|realizada) (?:antes|anteriormente)\b|\bo (?:contrato|edital) anterior\b")
_DAQUI = {"contagem", "contagem mg", "minas gerais"}


@lru_cache(maxsize=16)
def _dela(textos: tuple[str, ...]) -> frozenset[str]:
    saem: set[str] = set()
    for t in textos:
        saem.update(simples(m.group(0)) for m in _EM_CAIXA.finditer(t))
        saem.update(simples(m.group(1)) for m in _LUGAR.finditer(t))
        saem.update(m.group(1) for m in _NUMERO.finditer(t))
        saem.update(n for n in Antigo(t).nomes if " " in n)
    return frozenset(n for n in saem if n not in _DAQUI and len(n) > 3)


def sobras(frase: str, textos: Sequence[str], do_pedido: str) -> list[str]:
    """Os trechos da frase que são de outra compra."""
    s, pedido, saem = simples(frase), simples(do_pedido), []
    if (m := _DE_ANTES.search(s)) and not _DE_ANTES.search(pedido):
        saem.append(m.group(0))
    ditos = {simples(m.group(0)) for m in _EM_CAIXA.finditer(frase)} | {simples(m.group(1)) for m in _LUGAR.finditer(frase)} | {m.group(1) for m in _NUMERO.finditer(frase)}
    dela = _dela(tuple(textos))
    saem += [n for n in sorted(ditos) if n in dela and n not in pedido]
    saem += [n for n in dela if " " in n and n not in saem and n not in pedido and len(n.split()) <= 4 and re.search(rf"\b{re.escape(n)}\b", s) and re.search(r"\d{4}|[A-ZÀ-Ý]{3,}", frase)]
    return saem


def limpar(decide: Mapping[str, Any], textos: Sequence[str], do_pedido: str) -> dict[str, Any]:
    """A ficha sem frase que fale de outra compra. A medida que veio dela fica, porque a origem está escrita ao lado."""
    textos = [t for t in textos if t]

    def boa(v: str) -> str:
        return " ".join(f for f in re.split(r"(?<=[.;])\s+", v) if not sobras(f, textos, do_pedido))
    d: dict[str, Any] = {}
    for k, v in decide.items():
        if isinstance(v, str):
            d[k] = boa(v)
        elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            d[k] = [y for x in v if (y := boa(x))]
        else:
            d[k] = v
    d["requisitos"] = [r for r in d.get("requisitos") or [] if not sobras(f"{r['exigencia']} {r['medida']} {r['confere']}", textos, do_pedido)]
    return d
