"""O texto padrão do edital e da minuta do contrato de Contagem: lê o arquivo de cada família, escolhe o que vale para a compra, preenche os campos e numera.

Para que serve: o edital de Contagem é quase todo texto padrão. O programa copia esse texto e só troca o que muda, sem passar pelo modelo.
Entrada: contato/textos_do_edital/<família>.txt, os fatos (sim ou não) da compra, os campos e os blocos que vêm do termo aprovado.
Formato do arquivo: "== chave | Título | condição" abre a seção, e cada linha é "nível#nome?condição|texto". Nível 1 a 4 é o item numerado, "a" é a alínea, "." é o parágrafo
sem número e ">" é o lugar de um bloco. A linha "~|o que a prefeitura escrevia|a razão" vale para a de cima, que o sistema corrigiu, e a pessoa a lê na lista do que foi corrigido. {campo} é trocado pelo valor e {item:nome} e {secao:chave} pelo número que o item ou a seção ganhou. A condição junta fatos com "+", e "!" nega.
Saída: as seções prontas, cada uma com o texto em parágrafos. Campo sem valor vira [FALTA: o que é]. Como se prova: tests/test_texto_do_edital.py.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

PASTA = Path(__file__).with_name("textos_do_edital")
_LINHA = re.compile(r"^([1-4a.>])(?:#([\w-]+))?(?:\?([\w.!+-]+))?\|(.*)$")
_CAMPO = re.compile(r"\{(\w+)\}")
_ITEM = re.compile(r"\{(?:item|secao):([\w-]+)\}")


class TextoInvalido(ValueError):
    """O arquivo do texto padrão está fora do formato, ou cita um item ou um campo que não existe."""


@dataclass
class Linha:
    nivel: str
    texto: str
    cond: str = ""
    id: str | None = None
    era: str = ""                 # o que a prefeitura escrevia, quando o sistema corrigiu a frase
    porque: str = ""


@dataclass
class Secao:
    chave: str
    titulo: str
    cond: str = ""
    linhas: list[Linha] = field(default_factory=list)


def ler_linha(bruta: str) -> Linha:
    m = _LINHA.match(bruta)
    if not m:
        raise TextoInvalido(f"linha fora do formato: {bruta[:80]}")
    return Linha(m.group(1), m.group(4).strip(), m.group(3) or "", m.group(2))


def escrever_arquivo(fonte: str, secoes: Sequence[Secao]) -> str:
    sai = [f"# {x}" for x in fonte.split("\n")]
    for s in secoes:
        sai += ["", f"== {s.chave} | {s.titulo}" + (f" | {s.cond}" if s.cond else "")]
        sai += [f"{x.nivel}{'#' + x.id if x.id else ''}{'?' + x.cond if x.cond else ''}|{x.texto}" + (f"\n~|{x.era}|{x.porque}" if x.era else "") for x in s.linhas]
    return "\n".join(sai) + "\n"


@cache
def familia(nome: str) -> tuple[Secao, ...]:
    secoes: list[Secao] = []
    for n, bruta in enumerate((PASTA / f"{nome}.txt").read_text(encoding="utf-8").splitlines(), 1):
        if not bruta.strip() or bruta.startswith("#"):
            continue
        if bruta.startswith("== "):
            partes = [x.strip() for x in bruta[3:].split("|")]
            if len(partes) not in (2, 3):
                raise TextoInvalido(f"{nome}, linha {n}: título fora do formato")
            secoes.append(Secao(partes[0], partes[1], partes[2] if len(partes) == 3 else ""))
        elif not secoes:
            raise TextoInvalido(f"{nome}, linha {n}: parágrafo antes da primeira seção")
        elif bruta.startswith("~|"):
            _, secoes[-1].linhas[-1].era, secoes[-1].linhas[-1].porque = bruta.split("|")
        else:
            secoes[-1].linhas.append(ler_linha(bruta))
    return tuple(secoes)


def vale(cond: str, fatos: Mapping[str, bool]) -> bool:
    return all(bool(fatos.get(c.lstrip("!"))) != c.startswith("!") for c in cond.split("+") if c)


def campos_citados(nome: str) -> set[str]:
    return {c for s in familia(nome) for x in s.linhas for c in _CAMPO.findall(x.texto)}


@dataclass
class Pronta:
    chave: str
    titulo: str
    texto: str
    linhas: list[tuple[str, bool]]                    # (parágrafo já numerado, se veio do texto padrão)
    corrigidas: list[dict[str, str]] = field(default_factory=list)         # a frase da prefeitura que o sistema trocou, a nova e a razão


def _letra(n: int) -> str:
    return chr(96 + n) if n <= 26 else _letra((n - 1) // 26) + _letra((n - 1) % 26 + 1)


def numerar(ordem: int, niveis: Sequence[str]) -> list[str]:
    """A marca de cada parágrafo da seção `ordem`: "4.1.2. ", "b) " ou nada. O nível não pula: o item 2 sem item 1 vira item 1."""
    conta, letra, sai = [0, 0, 0, 0], 0, []
    for nivel in niveis:
        if nivel in "1234":
            n = min(int(nivel), next((k + 1 for k, v in enumerate(conta) if v == 0), 4))
            conta = [*conta[:n - 1], conta[n - 1] + 1, *[0] * (4 - n)]
            letra = 0
            sai.append(".".join(str(v) for v in (ordem, *conta[:n])) + ". ")
        elif nivel == "a":
            letra += 1
            sai.append(f"{_letra(letra)}) ")
        else:
            sai.append("")
    return sai


def montar(nome: str, fatos: Mapping[str, bool], campos: Mapping[str, str], blocos: Mapping[str, Sequence[tuple[str, str]]], *, faltas: Mapping[str, str],
           primeira: int = 1) -> list[Pronta]:
    """As seções que valem para a compra, numeradas a partir de `primeira`. `blocos` traz as linhas (nível, texto) que vêm do termo ou de uma regra."""
    fatos = {**fatos, **{f"tem.{b}": bool(v) for b, v in blocos.items()}}
    escolhidas: list[tuple[Secao, list[tuple[Linha, bool]]]] = []
    for s in familia(nome):
        if not vale(s.cond, fatos):
            continue
        linhas: list[tuple[Linha, bool]] = []
        for x in s.linhas:
            if not vale(x.cond, fatos):
                continue
            if x.nivel == ">":
                if x.texto not in blocos:
                    raise TextoInvalido(f"{nome}: o bloco {x.texto} não existe")
                linhas += [(Linha(n, t), False) for n, t in blocos[x.texto]]
            else:
                linhas.append((x, True))
        if linhas:
            escolhidas.append((s, linhas))
    numeros: dict[str, str] = {}
    marcas: list[list[str]] = []
    for ordem, (s, linhas) in enumerate(escolhidas, primeira):
        numeros[s.chave] = str(ordem)
        daqui = numerar(ordem, [x.nivel for x, _ in linhas])
        numeros.update({x.id: m.strip(". ") for (x, _), m in zip(linhas, daqui, strict=True) if x.id and x.nivel in "1234"})
        marcas.append(daqui)

    def campo(m: re.Match) -> str:
        valor = campos.get(m.group(1))
        if valor:
            return str(valor)
        if m.group(1) not in faltas:
            raise TextoInvalido(f"{nome}: o campo {m.group(1)} não tem valor nem nome")
        return f"[FALTA: {faltas[m.group(1)]}]"

    def item(m: re.Match) -> str:
        if m.group(1) not in numeros:
            raise TextoInvalido(f"{nome}: o item {m.group(1)} é citado num edital que não o tem")
        return numeros[m.group(1)]

    sai = []
    for (s, linhas), daqui in zip(escolhidas, marcas, strict=True):
        prontas = [(marca + _CAMPO.sub(campo, _ITEM.sub(item, x.texto)), padrao) for (x, padrao), marca in zip(linhas, daqui, strict=True)]
        sai.append(Pronta(s.chave, s.titulo, "\n\n".join(t for t, _ in prontas), prontas,
                          [{"trecho": f"A prefeitura escrevia: “{x.era}” O edital diz: “{t}”"[:1900], "porque": x.porque} for (x, _), (t, _) in zip(linhas, prontas, strict=True) if x.era]))
    return sai
