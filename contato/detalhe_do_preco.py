"""A pergunta do detalhe que muda o preço, no Novo pedido (01/01/2027).

Para que serve: a pessoa escolhe um item genérico do Catálogo Federal, como "pilha", e as compras publicadas dele mostram preços diferentes conforme um detalhe que ninguém disse. A linha pergunta só esse
detalhe, com as respostas para clicar. Nenhuma vem escolhida, e a pessoa pode seguir sem responder. A resposta entra no texto da linha. Nenhum modelo de IA entra.
O que consome: contato/dados/detalhes_do_preco.json, que scripts/detalhes_do_preco.py grava com a conta de contato/conta_dos_detalhes.py. Nenhuma consulta ao banco sai daqui.
Quem usa: a linha do pedido (contato/tela_visual.py) e o envio sem JavaScript (contato/tela_do_piloto.py).
Como se prova: tests/test_detalhe_do_preco.py e tests/test_detalhe_no_navegador.py.

A pergunta é a do detalhe que mais separa o preço do item. Quando o item escolhido já o diz na descrição, ela é a do segundo. Uma só por linha. Ela não aparece quando o texto da pessoa já diz o detalhe,
ou quando a diferença é menor que MUDA_O_PRECO."""
from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path
from typing import Any

from contato.compras_por_item import SEM_ACENTO, palavras
from contato.medida_que_falta import ARTIGO, _escrita, _primeira, partes

ARQUIVO = Path(__file__).parent / "dados" / "detalhes_do_preco.json"
# A partir de que diferença o detalhe "muda o preço": .15 é 15%. É o único lugar deste número, e o dono do sistema o decidiu em 01/01/2027. Com None, a pergunta não aparece
MUDA_O_PRECO: float | None = .15
CHAVE = "PEDIDO_DETALHE_DO_PRECO"      # a pergunta está ligada. Com o valor "nao" na função da tela, ela some, sem publicar de novo
_MASCULINOS = frozenset(["tipo", "material", "modelo", "formato", "numero", *(r for r, artigo in ARTIGO.items() if artigo == "o")])
_ADJETIVOS = re.compile(r"(?i)^(?:intern|extern|tota|nomina|m[áa]xim|m[íi]nim|aproximad|volum[ée]tric|[úu]ti|fina|maior|menor|ac$|dc$|de$|do$|da$|dos$|das$|\()")
_LADOS, _DE_UMA_VEZ = frozenset(["largura", "altura", "comprimento", "profundidade"]), frozenset(["dimensoes", "dimensao", "tamanho", "formato"])
_POR = re.compile(r"(?i)\d\s*(?:mm|cm|m|pol)?\s*x\s*\d")
_SOBRAM = frozenset(["i", "ii", "iii", "nominal", "total", "aproximado", "aproximada", "de", "do", "da"])
EM_PALAVRA = frozenset(["cor", "material"])      # os detalhes em que o valor é sempre palavra: 100% ALGODÃO não é a medida 100
_DA_PECA = EM_PALAVRA | {"largura", "altura", "comprimento", "diametro", "diâmetro", "espessura", "profundidade", "peso"}      # a largura DO tampo, e o tipo DE gola
_DE_DUAS_LETRAS = "branc|pret|amarel|vermelh|rox|pard|dourad|pratead|colorid|clar|escur|fosc|leitos|castanh|estampad|cromad"
# a mesma cor e o mesmo material escritos de dois jeitos: BRANCO e BRANCA, INOX e AÇO INOXIDÁVEL, PVC - CLORETO DE POLIVINILA e PVC
_O_MESMO = tuple((re.compile(a), b) for a, b in (
    (rf"\b({_DE_DUAS_LETRAS})o(s?)\b", r"\1a\2"), (r"\bcyan\b", "ciano"), (r"\byellow\b", "amarela"), (r"\bblack\b", "preta"), (r"\bmulticolor(?:id[oa])?\b|\bcolorid[oa]\b|\btricolor\b", "colorida"), (r"\bpvc\W+cloreto de (?:poli)?vinila\b|\bcloreto (?:de )?polivinila\b", "pvc"), (r"\bna?[yi]lon\b|\bnaylon\b", "nailon"),
    (r"(?:\baco )?\binox(?:idavel)?\b", "aco inoxidavel"), (r"\bmadeira (md[fp])\b", r"\1"), (r"\bpu\b", "poliuretano"), (r"\bacrilonitrila\W+butadieno\W+estireno\b(?:\W+abs\b\W*)?", "abs"), (r"\bmetalic[oa]\b", "metal"), (r"\bd[eo]\b", " ")))


def igualado(texto: str) -> str:
    """O texto sem acento e com um jeito só de escrever cada cor e cada material."""
    limpo = texto.lower().translate(SEM_ACENTO)
    for escrito, mesmo in _O_MESMO:
        limpo = escrito.sub(mesmo, limpo)
    return limpo


def ligada() -> bool:
    return MUDA_O_PRECO is not None and os.environ.get(CHAVE) != "nao"


@functools.lru_cache(maxsize=1)
def _itens() -> dict[tuple[str, ...], dict[str, Any]]:
    return {tuple(palavras(i["nome"])): i for i in json.loads(ARQUIVO.read_text(encoding="utf-8"))}


def dois(item: dict[str, Any]) -> list[dict[str, Any]]:
    """O detalhe que mais separa o preço do item e o segundo, quando há."""
    return [item, *([{"nome": item["nome"], **item["segundo"]}] if item.get("segundo") else [])]


def _valores(detalhe: dict[str, Any]) -> list[str]:
    """As respostas e as que foram juntadas a elas: quem escreveu "bipolar" já disse o detalhe, mesmo que a página só mostre "bifásico"."""
    return [*(v for v, *_ in detalhe["respostas"]), *detalhe.get("tambem", [])]


@functools.lru_cache(maxsize=2)
def _palavras_de(qual: str) -> frozenset[str]:
    """As cores, ou os materiais, de uma palavra só que aparecem nas respostas de qualquer item."""
    ditos = [palavras(igualado(v)) for i in _itens().values() for d in dois(i) if _primeira(d["rotulo"]) == qual for v in _valores(d)]
    return frozenset(d[0] for d in ditos if len(d) == 1)


def _em_gente(rotulo: str) -> str:
    """TIPO GOLA vira "tipo de gola", MATERIAL CABO, "material do cabo", e DIMENSÕES 1, "dimensões"."""
    primeira, *resto = [p for p in rotulo.lower().split() if not p.isdigit()]
    de = [] if not resto or _ADJETIVOS.match(resto[0]) else [_da_peca(resto[0]) if primeira in _DA_PECA else "de"]
    return " ".join([primeira, *de, *resto])


def _da_peca(peca: str) -> str:
    """O material DA base, DO cabo, DOS filtros."""
    artigo = "a" if re.search(r"(?:a|[çs]ão|base|haste|parte|superfície|sede)s?$", peca) else "o"
    return f"d{artigo}{'s' if peca.endswith('s') else ''}"


def _frase(rotulo: str) -> str:
    nome = _em_gente(rotulo)
    primeira = nome.split()[0].translate(SEM_ACENTO)
    if primeira.endswith("oes"):
        return f"Quais as {nome}?"
    return f"Qual {'o' if primeira in _MASCULINOS else 'a'} {nome}?"


def _no_texto(rotulo: str, valor: str) -> str:
    """O que entra no texto da linha: "capacidade 100 L", "tipo de gola polo", "8 portas"."""
    nome = _em_gente(rotulo)
    return f"{valor} {nome.split(' de ', 1)[1]}" if nome.startswith("quantidade de ") and valor.isdigit() else f"{nome} {valor}"


def _nu(rotulo: str, do_nome: frozenset[str] = frozenset()) -> tuple[str, ...]:
    """O rótulo sem o que não muda o que ele é: BITOLA I, COMPRIMENTO NOMINAL e, num sensor, TIPO SENSOR."""
    primeira, *resto = re.sub(r"[^a-z0-9 ]", " ", rotulo.lower().translate(SEM_ACENTO)).split() or [""]
    return primeira, *(p for p in resto if p not in _SOBRAM and not p.isdigit() and not do_nome.intersection(palavras(p)))


def _cita(texto: str, item: dict[str, Any]) -> bool:
    """Se o texto cita uma cor, ou um material. "Camiseta roxa" já diz a cor, mesmo sem a roxa entre as respostas da camiseta."""
    conhecidas = _palavras_de(_primeira(item["rotulo"])) | {p for v in _valores(item) for p in palavras(igualado(v))}
    return not (conhecidas - set(palavras(igualado(item["nome"])))).isdisjoint(palavras(igualado(texto)))


def ja_diz(descricao: str, item: dict[str, Any]) -> bool:
    """Se o item do Catálogo já diz o detalhe, no rótulo dele ou noutro que diz o mesmo: BITOLA I é BITOLA, TAMANHO: 20 X 30 CM diz a largura, e PORTA, TIPO: ALUMÍNIO diz o material.
    O material do cabo não é o da peça."""
    ditos, rotulo = partes(descricao)[1], item["rotulo"]
    nu, do_nome = _nu(rotulo), frozenset(palavras(item["nome"]))
    if any(nu in (_nu(r), _nu(r, do_nome)) for r in ditos if r):
        return True
    dos_lados = {_primeira(r) for r in ditos if r and _primeira(r) in _LADOS}
    if _primeira(rotulo) in _LADOS and any(_primeira(r) in _DE_UMA_VEZ and _POR.search(v) for r, v in ditos.items() if r) or _primeira(rotulo).startswith("dimens") and len(dos_lados) > 1:
        return True
    if rotulo.lower() not in EM_PALAVRA:
        return False
    return _cita(" ".join(f"{r} {v}" for r, v in ditos.items() if r and _primeira(r) != rotulo.lower()), item)


def que_falta(descricao: str, item: dict[str, Any]) -> dict[str, Any] | None:
    """O detalhe que se pergunta do item do Catálogo: o primeiro, ou o segundo, quando a descrição já diz o primeiro. Os dois têm de chegar a MUDA_O_PRECO.
    O que saiu na limpeza (contato/dados/limpeza_das_perguntas.json) não se pergunta, e o segundo não toma o lugar dele: a linha segue sem pergunta."""
    for detalhe in dois(item):
        if detalhe["diferenca"] < (MUDA_O_PRECO or 0):
            return None
        if not ja_diz(descricao, detalhe):
            return None if detalhe.get("sai") else detalhe
    return None


@functools.lru_cache(maxsize=1)
def _respostas() -> frozenset[str]:
    return frozenset(_no_texto(d["rotulo"], v) for i in _itens().values() for d in dois(i) if not d.get("sai") for v, *_ in d["respostas"])


def na_lista(resposta: str) -> bool:
    """Se o que o formulário mandou em d_n é uma resposta de alguma pergunta. O servidor recusa o resto (contato/tela_do_piloto.py)."""
    return resposta in _respostas()


def _dito(texto: str, rotulo: str, item: dict[str, Any]) -> bool:
    """Se a pessoa já disse este detalhe. Na dúvida, conta como dito, e a linha não pergunta."""
    valores = _valores(item)
    if _primeira(rotulo) in EM_PALAVRA:
        return _cita(texto, item)
    do_valor = {p for v in valores for p in palavras(v) if not p[0].isdigit()} - set(palavras(item["nome"]))
    return not do_valor.isdisjoint(palavras(texto)) or _escrita(texto, rotulo, valores, [])


def pergunta(texto: str, descricao: str) -> dict[str, Any] | None:
    """{"pergunta", "respostas": [(o que a pessoa lê, o que entra no texto)]} do item escolhido, ou None."""
    if not ligada():
        return None
    item = _itens().get(tuple(palavras(partes(descricao)[0])))
    falta = que_falta(descricao, item) if item else None
    if not falta or _dito(texto, falta["rotulo"], falta):
        return None
    return {"pergunta": _frase(falta["rotulo"]), "respostas": [(v, _no_texto(falta["rotulo"], v)) for v, *_ in falta["respostas"]]}
