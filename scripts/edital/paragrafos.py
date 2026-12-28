"""Quebra o texto lido de um PDF de Contagem em parágrafos: tira o cabeçalho e o rodapé que se repetem e junta as linhas do mesmo item.

`pedacos` corta pela marca do começo da linha, e o número do pedaço é o endereço que scripts/edital/roteiros.py usa. `junta` devolve ao parágrafo de cima o pedaço que é o resto dele,
como a linha que começa por "14.133, de 2021" (a regra está em contato/quebras_do_texto.py), e deixa vazio o lugar dele, para os endereços não andarem.
"""
from __future__ import annotations

import collections
import re

from contato import quebras_do_texto as quebras
from contato.redator_conferencia import simples

CORTE = re.compile(r"^\s*(?:(\d{1,2}(?:\s*\.\s*\d{1,3})+)\s*\.?\s*[-–)]?|(\d{1,2})\s*[.)–-]+\s*(?=[A-ZÀ-Ý])|([a-z]{1,2}(?:\.?\d{0,2})?)\s*\)|([IVXL]{1,6})\s*[-–.)]+\s|(•|●|▪|❖|-|–)\s)")      # onde `pedacos` corta. Não mude: os endereços do roteiro contam com ela
MARCA = re.compile(r"^\s*(?:(\d{1,2}(?:\s*\.\s*\d{1,3}(?!\d|\s*(?:%|\([a-zà-ÿ ]+\)|(?:dias?|horas?|m[eê]s|meses|anos?)\b)))+)\s*\.?\s*[-–)]?|(\d{1,2})\s*[.)–-]+\s*(?=[A-ZÀ-Ý])|([a-z]{1,2}(?:\.?\d{0,2})?)\s*\)|([IVXL]{1,6})\s*[-–.)]+\s|(•|●|▪|❖|-|–)\s)")
CAIXA = re.compile(r"^\s*(?:ANEXO\b|CAP[ÍI]TULO|CL[ÁA]USULA|SE[ÇC][ÃA]O|PREG[ÃA]O|PROCESSO|EDITAL)")
CARIMBO = re.compile(r"(?i:assinado (?:digitalmente )?por \d+ pessoas?:)\s*(?:(?:[A-ZÀ-Ý][A-ZÀ-Ý'’.]+|e|,)(?=\s|$|,)[\s,]*)+"               # só os nomes, em maiúsculas: a frase segue depois deles
                     r"|(?i:para verificar a validade das assinaturas,? acesse\s+\S+(?:\s+e informe o c[oó]digo\s+[0-9A-F-]{8,})?)")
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
        cheias = [x for x in p.split("\n") if x.strip()]
        borda = {id(x) for x in cheias[:3] + cheias[-3:]}
        for x in p.split("\n"):
            if not x.strip():
                sai.append("")
            elif _molde(x) not in repetidas and (not re.fullmatch(r"\s*\d{1,3}\s*(?:/\s*\d+|de \d+)?\s*", x) or id(x) not in borda and sai and quebras.corta(sai[-1])):
                sai.append(x.rstrip())                   # o número sozinho é o da página, salvo no meio dela e depois de "conforme o item"
    return sai


def junta(cortados: list[str]) -> list[str]:
    """Os mesmos lugares, sem o carimbo de quem assinou, com o resto da frase no parágrafo de cima e o lugar do resto vazio."""
    sai: list[str] = []
    dono = -1
    for bruto in cortados:
        p = re.sub(r"\s+", " ", CARIMBO.sub(" ", bruto)).strip()
        if not p:
            sai.append("")
            continue
        if dono >= 0 and quebras.continua(sai[dono], p):
            sai[dono] += " " + p
            sai.append("")
        else:
            sai.append(p)
            dono = len(sai) - 1
    return sai


def paragrafos(texto: str) -> list[str]:
    return [p for p in junta(pedacos(texto)) if p]


def pedacos(texto: str) -> list[str]:
    sai: list[str] = []
    vazio = False
    for linha in linhas(texto):
        if not linha.strip():
            vazio = True
            continue
        s = re.sub(r"\s+", " ", linha).strip()
        maiuscula = s.upper() == s and len(s) > 6 and any(c.isalpha() for c in s)
        antes = sai[-1] if sai else ""
        novo = bool(CORTE.match(s)) or not sai or bool(CAIXA.match(s) and maiuscula)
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
