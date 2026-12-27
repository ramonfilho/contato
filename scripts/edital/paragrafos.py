"""Quebra o texto lido de um PDF de Contagem em parágrafos: tira o cabeçalho e o rodapé que se repetem e junta as linhas do mesmo item."""
from __future__ import annotations

import collections
import re

from contato.redator_conferencia import simples

MARCA = re.compile(r"^\s*(?:(\d{1,2}(?:\s*\.\s*\d{1,3})+)\s*\.?\s*[-–)]?|(\d{1,2})\s*[.)–-]+\s*(?=[A-ZÀ-Ý])|([a-z]{1,2}(?:\.?\d{0,2})?)\s*\)|([IVXL]{1,6})\s*[-–.)]+\s|(•|●|▪|❖|-|–)\s)")
CAIXA = re.compile(r"^\s*(?:ANEXO\b|CAP[ÍI]TULO|CL[ÁA]USULA|SE[ÇC][ÃA]O|PREG[ÃA]O|PROCESSO|EDITAL)")
LETRA = re.compile(r"^([a-z])\.\s+(?=\S)")


def _molde(linha: str) -> str:
    return re.sub(r"\d+", "#", simples(linha))


def linhas(texto: str) -> list[str]:
    paginas, vistas = texto.split("\f"), collections.Counter()
    for p in paginas:
        cheias = [x for x in p.split("\n") if x.strip()]
        vistas.update({_molde(x) for x in cheias[:7] + cheias[-7:]})
    repetidas = {m for m, n in vistas.items() if n >= max(3, len(paginas) * 0.4) and len(m) < 220}
    sai = []
    for p in paginas:
        for x in p.split("\n"):
            if not x.strip():
                sai.append("")
            elif _molde(x) not in repetidas and not re.fullmatch(r"\s*\d{1,3}\s*(?:/\s*\d+|de \d+)?\s*", x):
                sai.append(x.rstrip())
    return sai


def paragrafos(texto: str) -> list[str]:
    sai: list[str] = []
    vazio = False
    for linha in linhas(texto):
        if not linha.strip():
            vazio = True
            continue
        s = re.sub(r"\s+", " ", linha).strip()
        maiuscula = s.upper() == s and len(s) > 6 and any(c.isalpha() for c in s)
        antes = sai[-1] if sai else ""
        novo = bool(MARCA.match(s)) or not sai or bool(CAIXA.match(s) and maiuscula)
        if not novo and maiuscula != (antes.upper() == antes):
            novo = vazio or maiuscula
        if not novo and vazio and re.search(r"[.;:!?]$", antes):
            novo = True
        if novo:
            sai.append(s)
        else:
            sai[-1] = antes + " " + s
        vazio = False
    return sai
