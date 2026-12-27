"""O que fazer com a frase que, depois das correções, ainda traz um dado sem fonte. Nenhuma frase some sem ficar registrada, e na dúvida ela fica.

Entrada: a frase, os problemas que contato/redator_conferencia.py achou nela e a frase seguinte do mesmo parágrafo. Processamento, nesta ordem: 1) a fala do programa é trocada pela
palavra do documento; 2) o pedaço entre vírgulas ou parênteses que traz o dado inventado sai sozinho, se o resto da frase se sustenta; 3) a frase sai inteira só quando o dado é
inventado com certeza (nome, contato ou endereço de outra compra, ou número com unidade que não está em fonte nenhuma); 4) em todo outro caso ela fica, e vira aviso.
Saída: um Corte, com a frase nova, a seguinte arrumada e o motivo. contato/redator.py guarda todos em Redacao.cortes, e o resumo os devolve.
O caso: em 27/12/2026 o filtro apagou 13 frases em 8 documentos, e as 13 estavam certas (11 pela "ficha técnica" e 2 pela dotação lida como data). Como se prova: tests/test_redator_corte.py."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from contato import redator_fala
from contato.redator_conferencia import _COM_UNIDADE, Problema

DE_OUTRA_COMPRA = ("nome", "contato", "lugar")
# a frase seguinte que só se entende com a anterior: a que começa por uma ligação se solta dela, e a que começa por um pronome não
_LIGACAO = re.compile(r"^(?:Por isso|Assim|Com isso|Dessa forma|Desse modo|Portanto|Logo|Da mesma forma|Também|Nesse caso),?\s+(?:é que\s+)?", re.IGNORECASE)
_PRONOME = re.compile(r"^(?:Far[áa] o mesmo|O mesmo|Ess[ea]s?\b|Isso\b|El[ea]s?\b|Tal\b|Tais\b|Nela\b|Nele\b|Dela\b|Dele\b)", re.IGNORECASE)
_VERBO = re.compile(r"\b(?:\w{2,}(?:r[áã]o?|am|em|ou|iu|eu|ndo|sse)|é|são|foi|será|tem|têm|há|deve|pode|cabe|fica|exige|atende|vale|consta|está|estão)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Corte:
    onde: str               # o título da parte
    frase: str              # como estava, inteira
    ficou: str              # vazia quando a frase saiu
    porque: str
    seguinte: str | None = None      # a frase de depois, quando ela mudou por causa do corte

    @property
    def saiu(self) -> bool:
        return not self.ficou


def com_certeza(p: Problema) -> bool:
    """O dado é inventado sem dúvida: é de outra compra, ou é um número com unidade ou em reais que não está em fonte nenhuma."""
    return p.tipo in DE_OUTRA_COMPRA or (p.tipo == "numero" and bool(_COM_UNIDADE.match(p.trecho) or p.trecho.startswith("R$")))


def sem_o_pedaco(frase: str, trecho: str) -> str | None:
    """A frase sem o parênteses ou o pedaço entre vírgulas que traz o trecho. None quando o resto não se sustenta."""
    onde = re.search(r"\s+".join(map(re.escape, trecho.split())), frase, re.IGNORECASE)
    if onde is None:
        return None
    for m in re.finditer(r"\s*\([^()]*\)", frase):
        if m.start() <= onde.start() < m.end():
            return frase[:m.start()] + frase[m.end():]
    fim = len(frase.rstrip(" .;:"))
    cortes = [0, *(m.start() for m in re.finditer(r",(?=\s)", frase)), fim]
    for a, b in pairwise(cortes):
        if a <= onde.start() < b and a > 0:
            resto = frase[:a] + (frase[b:] if b < fim else frase[fim:])
            if len(resto.split()) >= 6 and _VERBO.search(frase[:a]):
                return resto
    return None


def decidir(onde: str, frase: str, achados: Sequence[Problema], seguinte: str = "", responde: bool = False) -> Corte:
    """O que fica no lugar da frase. `responde`: é a que responde a uma exigência da lei, e essa nunca sai inteira."""
    porque = "; ".join(f'"{p.trecho}": {p.porque}' for p in achados)
    nova = redator_fala.em_portugues(frase)
    restam = [p for p in achados if p.tipo != "forma" or p.trecho.lower() in nova.lower()]
    if not restam:
        return Corte(onde, frase, nova, porque)
    certos = [p for p in restam if com_certeza(p)]
    if not certos:
        return Corte(onde, frase, nova, porque)
    menor: str | None = nova
    for p in certos:
        menor = sem_o_pedaco(menor, p.trecho) if menor and p.trecho.lower() in menor.lower() else menor
        if menor is None:
            break
    if menor is not None:
        return Corte(onde, frase, " ".join(menor.split()), porque)
    if responde:
        return Corte(onde, frase, nova, porque)
    if solta := _LIGACAO.match(seguinte):
        depois = seguinte[solta.end():]
        return Corte(onde, frase, "", porque, depois[:1].upper() + depois[1:])
    if _PRONOME.match(seguinte):      # a de depois não se entende sem esta: saem as duas, e as duas ficam registradas
        return Corte(onde, frase, "", porque, "")
    return Corte(onde, frase, "", porque)


def depende(seguinte: str) -> bool:
    """A frase só se entende com a de antes."""
    return bool(_LIGACAO.match(seguinte) or _PRONOME.match(seguinte))


def aviso(c: Corte) -> dict[str, str]:
    """O aviso ao lado do texto, com a frase inteira e o motivo."""
    if c.saiu:
        depois = f' A frase seguinte ficou assim: "{c.seguinte}"' if c.seguinte else " A frase seguinte dependia dela e saiu junto." if c.seguinte == "" else ""
        return {"trecho": c.frase, "porque": f"O sistema tirou esta frase, porque traz dado que não está no pedido nem em outra fonte ({c.porque}).{depois}"}
    if c.ficou != c.frase:
        return {"trecho": c.frase, "porque": f'O sistema trocou esta frase por: "{c.ficou}" Motivo: {c.porque}.'}
    return {"trecho": c.frase, "porque": f"O sistema deixou esta frase e não achou a fonte do dado ({c.porque})."}
