"""Acha a citação de lei numa frase ("art. 48, inciso III, da Lei Complementar nº 123/2006") e diz quais frases do redator citam um artigo (27/12/2026).

Para que serve: quando um artigo muda, a conferência da semana (contato/leis_conferencia.py) diz à equipe quais frases dependem dele.
Entrada: os textos fixos do redator, que moram no código (TEXTOS), e o que mudou na lei. O arquivo que ainda não está na linha principal não conta.
O que acontece: cada artigo citado é ligado à norma que vem logo depois ("art. 5º da Lei X") ou à última antes dele ("Lei X, art. 5º"). O artigo sem norma nenhuma na
frase é da Lei 14.133, que é como o redator escreve. "arts. 42 a 45" são os quatro.
Saída: Frase, com o arquivo, a linha, o texto e as citações.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

TEXTOS = ("redator*.py", "redator*.json", "redator_instrucoes/*.md", "regras_d*.py", "regras_por_tipo.py", "edital*.py", "texto_do_edital.py", "textos_do_edital/*.txt",
          "problemas_do_edital.py", "valor_preliminar.py", "modelo_de_documento*.py", "dados/texto_por_tipo_de_compra.json", "dados/exigencias_no_edital.json")
_TIPOS = {"lei complementar": "lei_complementar", "lc": "lei_complementar", "decreto lei": "decreto_lei", "decreto": "decreto", "lei": "lei", "rdc": "resolucao_anvisa",
          "nr": "norma_regulamentadora", "norma regulamentadora": "norma_regulamentadora", "sumula": "sumula_tst", "instrucao tecnica": "instrucao_tecnica", "it": "instrucao_tecnica"}
APELIDOS = {"clt": ("decreto_lei", 5452, 1943), "codigo de defesa do consumidor": ("lei", 8078, 1990), "cdc": ("lei", 8078, 1990), "lgpd": ("lei", 13709, 2018),
            "lei de licitacoes": ("lei", 14133, 2021), "estatuto da pessoa com deficiencia": ("lei", 13146, 2015), "estatuto da microempresa": ("lei_complementar", 123, 2006)}
LEI_DE_LICITACOES = APELIDOS["lei de licitacoes"]
_NORMA = re.compile(r"\b(lei complementar|lc|decreto[- ]lei|decreto|lei|rdc|norma regulamentadora|nr|sumula|instrucao tecnica|it)\b((?: +(?:federal|estadual|municipal|do tst|dos bombeiros de minas))*)"
                    r"[ -]*(?:n[.ºo°]* ?)?0?(\d{1,3}(?:\.\d{3})+|\d+)(?: ?/ ?(\d{4}|\d\d)\b|,? de [^,;.()]{0,28}?(\d{4})\b)?")
_CHAVE = re.compile(r"\b(lei|lei-complementar|decreto)-(\d+)-(\d{4})-art-(\d+(?:-[a-z](?=-|\b))?)")
_ARTIGOS = re.compile(r"\barts?\. *(?=\d)")
_NUMERO = re.compile(r"(\d+)[ºo°]?(-[a-z]\b)?")
_ONDE = re.compile(r"[ ,]*(?:(§+) *(\d+)[ºo°]?(-[a-z]\b)?|(paragrafo unico)|(?:incisos? |inc\. )?\b([ivxl]+)\b(?![.\w])|alineas? [\"']?([a-z])\b[\"']?|[\"']([a-z])[\"'])")


@dataclass(frozen=True)
class Citacao:
    norma: tuple[str, int, int | None]       # tipo, número e ano, que pode faltar
    artigo: str
    dispositivo: str                         # vazio quando a frase cita o artigo inteiro


@dataclass(frozen=True)
class Frase:
    arquivo: str
    linha: int
    texto: str
    citacoes: tuple[Citacao, ...]


def _simples(texto: str) -> str:
    return re.sub(r"\s", " ", texto.lower()).translate(str.maketrans("áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc"))


def _lida(m: re.Match) -> tuple[str, int, int | None]:
    ano = m.group(4) or m.group(5)
    return (_TIPOS[re.sub(r"[- ]+", " ", m.group(1))], int(m.group(3).replace(".", "")), (int(ano) if len(ano) == 4 else 2000 + int(ano) if int(ano) < 50 else 1900 + int(ano)) if ano else None)


def norma_do_nome(nome: str) -> tuple[str, int, int | None] | None:
    simples = _simples(nome).strip()
    m = _NORMA.search(simples)
    return APELIDOS.get(simples) or (_lida(m) if m else None)


def _dispositivo(resto: str) -> tuple[str, int]:
    """O parágrafo, o inciso e a alínea que vêm logo depois do número do artigo, como o banco escreve, e quantas letras eles ocupam."""
    partes, i = [], 0
    while (m := _ONDE.match(resto, i)) and len(partes) < 4:
        if m.group(1):
            partes.append(f"§ {m.group(2)}" + ("º" if int(m.group(2)) < 10 else "") + (m.group(3) or "").upper())
        elif m.group(4):
            partes.append("parágrafo único")
        else:
            partes.append(m.group(5).upper() if m.group(5) else m.group(6) or m.group(7))
        i = m.end()
    return ", ".join(partes), i


def citacoes(frase: str) -> tuple[Citacao, ...]:
    simples = _simples(frase)
    normas = [(m.start(), m.end(), _lida(m)) for m in _NORMA.finditer(simples)]
    saida = [Citacao((_TIPOS[m.group(1).replace("-", " ")], int(m.group(2)), int(m.group(3))), m.group(4).upper(), "") for m in _CHAVE.finditer(simples)]
    for a in _ARTIGOS.finditer(simples):
        artigos: list[tuple[str, str]] = []
        i, ate = a.end(), False
        while m := _NUMERO.match(simples, i):
            numero = m.group(1) + (m.group(2) or "").upper()
            onde, letras = _dispositivo(simples[m.end():m.end() + 90])
            if ate and artigos and numero.isdigit() and artigos[-1][0].isdigit() and 0 < int(numero) - int(artigos[-1][0]) <= 60:
                artigos += [(str(n), "") for n in range(int(artigos[-1][0]) + 1, int(numero))]
            artigos.append((numero, onde))
            i = m.end() + letras
            liga = re.compile(r" *(, *| e (?:art\. *)?| ou (?:art\. *)?| a (?:art\. *)?)(?=\d)").match(simples, i)
            if not liga:
                break
            ate, i = liga.group(1).strip().startswith("a"), liga.end()
        depois = next((n for n in normas if n[0] >= i and re.fullmatch(r"[^.;:]{0,60}?\bd[aeo]s? (?:mesm[ao] )?|[, ]*", simples[i:n[0]])), None)
        antes = [n for n in normas if n[1] <= a.start()]
        norma = depois[2] if depois else antes[-1][2] if antes else LEI_DE_LICITACOES
        saida += [Citacao(norma, artigo, onde) for artigo, onde in artigos]
    return tuple(dict.fromkeys(saida))


def depende(citado: str, mudou: str) -> bool:
    """A frase cita `citado`, e mudou o dispositivo `mudou` do mesmo artigo. O inciso depende do que o abre, e o parágrafo depende dos incisos dele."""
    citado, mudou = citado.strip(), re.sub(r" \(\d+\)$", "", mudou.strip())
    if citado in ("", mudou):
        return True
    if mudou == "caput":
        return not citado.startswith(("§", "parágrafo"))       # o inciso solto é do caput
    if citado == "caput":
        return not mudou.startswith(("§", "parágrafo"))
    return mudou.startswith(citado + ", ") or citado.startswith(mudou + ", ")


@lru_cache(maxsize=2)
def frases_do_redator(pasta: Path = Path(__file__).parent) -> tuple[Frase, ...]:
    """As linhas dos textos fixos do redator que citam artigo de lei."""
    saida = []
    for arquivo in sorted({a for padrao in TEXTOS for a in pasta.glob(padrao)}):
        for n, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1):
            if ("art" in linha or "Art" in linha) and (achadas := citacoes(linha)):
                saida.append(Frase(f"contato/{arquivo.relative_to(pasta)}", n, linha.strip(" \"',"), achadas))
    return tuple(saida)


def que_dependem(norma: tuple[str, int, int], mudou: Sequence[dict], frases: Iterable[Frase]) -> list[Frase]:
    """As frases que citam o que mudou na norma (tipo, número, ano). Cada item de `mudou` tem artigo e dispositivo."""
    def cita(c: Citacao) -> bool:
        return c.norma[:2] == norma[:2] and c.norma[2] in (None, norma[2]) and any(c.artigo == m["artigo"] and depende(c.dispositivo, m["dispositivo"]) for m in mudou)
    return [f for f in frases if any(cita(c) for c in f.citacoes)]
