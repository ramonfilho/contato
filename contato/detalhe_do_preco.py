"""A pergunta do detalhe que muda o preço, no Novo pedido (01/01/2027).

Para que serve: a pessoa escolhe um item genérico do Catálogo Federal, como "pilha", e as compras publicadas dele mostram preços diferentes conforme um detalhe que ninguém disse. A linha pergunta só esse
detalhe, com as respostas para clicar. Nenhuma vem escolhida, e a pessoa pode seguir sem responder. A resposta entra no texto da linha. Nenhum modelo de IA entra.
O que consome: contato/dados/detalhes_do_preco.json, que scripts/detalhes_do_preco.py grava com a conta de contato/conta_dos_detalhes.py. Nenhuma consulta ao banco sai daqui.
Quem usa: a linha do pedido (contato/tela_visual.py) e o envio sem JavaScript (contato/tela_do_piloto.py).
Como se prova: tests/test_detalhe_do_preco.py e tests/test_detalhe_no_navegador.py.

A pergunta é a do detalhe que mais separa o preço do item. Ela não aparece quando o texto da pessoa já o diz, quando o item escolhido já o diz na descrição, ou quando a diferença é menor que MUDA_O_PRECO."""
from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path
from typing import Any

from contato.compras_por_item import SEM_ACENTO, palavras
from contato.medida_que_falta import ARTIGO, _escrita, partes

ARQUIVO = Path(__file__).parent / "dados" / "detalhes_do_preco.json"
# A partir de que diferença o detalhe "muda o preço": .2 é 20%. É o único lugar deste número, e quem o decide é o dono do sistema. Enquanto é None, a pergunta não aparece, mesmo com a chave ligada
MUDA_O_PRECO: float | None = None
CHAVE = "PEDIDO_DETALHE_DO_PRECO"      # a pergunta só aparece com o valor "sim". Sem a variável, ela está desligada
_MASCULINOS = frozenset(["tipo", "modelo", "formato", "numero", *(r for r, artigo in ARTIGO.items() if artigo == "o")])
_ADJETIVOS = re.compile(r"(?i)^(?:intern|extern|tota|nomina|m[áa]xim|m[íi]nim|aproximad|volum[ée]tric|[úu]ti|fina|de$|do$|da$|dos$|das$|\()")


def ligada() -> bool:
    return MUDA_O_PRECO is not None and os.environ.get(CHAVE) == "sim"


@functools.lru_cache(maxsize=1)
def _itens() -> dict[tuple[str, ...], dict[str, Any]]:
    return {tuple(palavras(i["nome"])): i for i in json.loads(ARQUIVO.read_text(encoding="utf-8"))}


def _em_gente(rotulo: str) -> str:
    """TIPO GOLA vira "tipo de gola", e DIMENSÕES 1 vira "dimensões"."""
    primeira, *resto = [p for p in rotulo.lower().split() if not p.isdigit()]
    return " ".join([primeira, *(["de"] if resto and not _ADJETIVOS.match(resto[0]) else []), *resto])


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


def _dito(texto: str, rotulo: str, item: dict[str, Any]) -> bool:
    """Se a pessoa já disse este detalhe. Na dúvida, conta como dito, e a linha não pergunta."""
    valores = [v for v, *_ in item["respostas"]]
    do_valor = {p for v in valores for p in palavras(v) if not p[0].isdigit()} - set(palavras(item["nome"]))
    return not do_valor.isdisjoint(palavras(texto)) or _escrita(texto, rotulo, valores, [])


def pergunta(texto: str, descricao: str) -> dict[str, Any] | None:
    """{"pergunta", "respostas": [(o que a pessoa lê, o que entra no texto)]} do item escolhido, ou None."""
    if not ligada():
        return None
    nome, ditos = partes(descricao)
    item = _itens().get(tuple(palavras(nome)))
    if not item or item["diferenca"] < (MUDA_O_PRECO or 0) or item["rotulo"] in ditos or _dito(texto, item["rotulo"], item):
        return None
    return {"pergunta": _frase(item["rotulo"]), "respostas": [(v, _no_texto(item["rotulo"], v)) for v, *_ in item["respostas"]]}
