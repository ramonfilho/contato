"""O nome curto da compra, tirado do que a pessoa escreveu no pedido (27/12/2026).

Para que serve: a compra se chamava "Pedido de 10 x POSTE CONCRETO, NOME: POSTE DE CONCRETO...", que é o texto do catálogo. Agora ela se chama "Postes de concreto".
O que consome: os itens do pedido e o nome que a pessoa deu na página da compra (campo_da_compra, campo "nome"). Saída: um nome de até CABE letras.
O nome é calculado na leitura, e por isso a compra antiga também ganha o nome bom, sem mudar nada do que está gravado no pedido.
Quem usa: contato/processo_da_compra.py e contato/compra_em_andamento.py, de onde ele chega à faixa, à lista Compras, à página da compra, à busca e aos documentos.
Como se prova: tests/test_nome_da_compra.py.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from contato import db
from contato.cpf_no_texto import sem_cpf
from contato.palavra_inteira import PEQUENAS

CABE = 70                               # o nome inteiro, com os vários itens
CABE_UM_ITEM, CABE_ENTRE_VARIOS = 60, 34
CONTADAS = ("unidade", "peça")          # só o que se conta uma a uma vai para o plural: "Postes de concreto", mas "Cimento" em sacos fica como está
_SIGLAS = frozenset("a3 a4 a5 abnt aids bdi cbuq cftv cnpj cpf dvd epi epis glp gps hd hdmi ibge inss led mdf nbr pead pet ph pvc rh sus ti tv uht ubs upa usb uti uv xps".split())
_PEDE = re.compile(r"^(?:(?:(?:a|o|as|os|um|uma)\s+)?(?:solicit\w*|preciso|precisamos|pedido|pedimos|aquisi[cç][aã]o|compra|comprar|fornecimento)\s+(?:de\s+|da\s+|do\s+)?)+", re.IGNORECASE)
_QUANTOS = re.compile(r"^\d[\d.,]*\s*(?:x\s+|(?:un|und|unid|unidades?|pe[cç]as?|p[cç]s?)\b\.?\s*)?(?:de\s+)?(?=[^\W\d_]{2})", re.IGNORECASE)
_FIM_DO_PEDACO = re.compile(r"[\n;:(\[,]|\s[-/|]\s|\.\s|\.$")


def _na_caixa_certa(texto: str) -> str:
    """Frase comum, com a primeira letra maiúscula. "POSTE DE CONCRETO" vira "Poste de concreto", e a sigla e o código com número ficam como estão."""
    letras = [c for c in texto if c.isalpha()]
    grita = len(letras) > 3 and sum(c.isupper() for c in letras) >= 0.7 * len(letras)
    saida = []
    for palavra in texto.split():
        chao = palavra.lower()
        if chao.strip("().,:-/") in _SIGLAS:
            palavra = palavra.upper()
        elif chao in PEQUENAS or (grita and not any(c.isdigit() for c in palavra)):
            palavra = chao
        saida.append(palavra)
    junto = " ".join(saida)
    return junto[:1].upper() + junto[1:]


_NOMES_PROPRIOS = {"contagem": "Contagem", "mg": "MG", "minas": "Minas", "gerais": "Gerais", "belo": "Belo", "brasil": "Brasil", "pncp": "PNCP"}
_DE_ONDE_VEIO = re.compile(r"^\s*\[[^\]]{3,60}\]\s*[-:]?\s*")


def titulo_limpo(texto: str | None) -> str:
    """O título de uma publicação para a lista: sem o nome do portal entre colchetes e sem tudo em maiúscula. O texto inteiro continua dentro da compra."""
    limpo = _na_caixa_certa(_DE_ONDE_VEIO.sub("", " ".join((texto or "").split())))
    return re.sub(r"[^\W\d_]+", lambda m: _NOMES_PROPRIOS.get(m.group(0), m.group(0)), limpo) or (texto or "")


def curto(texto: str | None, cabem: int = CABE_UM_ITEM) -> str:
    """O começo do que a pessoa escreveu, sem a quantidade, até a primeira vírgula e até a última palavra que cabe."""
    limpo = " ".join(sem_cpf(texto or "").split())
    limpo = _QUANTOS.sub("", _PEDE.sub("", limpo))
    fim = _FIM_DO_PEDACO.search(limpo, 3)
    limpo = (limpo[:fim.start()] if fim else limpo).strip(" .,-")
    if len(limpo) > cabem:
        limpo = limpo[:cabem + 1].rsplit(" ", 1)[0]
        while " " in limpo and limpo.rsplit(" ", 1)[1].lower() in PEQUENAS:
            limpo = limpo.rsplit(" ", 1)[0]
    return _na_caixa_certa(limpo) if any(c.isalpha() for c in limpo) else ""


def _no_plural(nome: str, quantidade: Any, unidade: str | None) -> str:
    """"Poste de concreto", com 10 unidades, vira "Postes de concreto". Só quando a palavra é regular e o que vem depois dela não precisa concordar."""
    primeira, _, resto = nome.partition(" ")
    sozinha = not resto or resto.split()[0].lower() in PEQUENAS
    if unidade not in CONTADAS or Decimal(str(quantidade or 1)) <= 1 or not sozinha or primeira.isupper() or not re.search(r"[bcdfghjklmnpqrstvxz][aeo]$", primeira):
        return nome
    return f"{primeira}s{' ' + resto if resto else ''}"


def do_item(item: dict[str, Any], cabem: int = CABE_UM_ITEM) -> str:
    """O nome de um item: o que a pessoa escreveu ou, quando ela só escreveu um código, o começo do nome do catálogo."""
    return _no_plural(curto(item.get("texto"), cabem) or curto(item.get("descricao"), cabem), item.get("quantidade"), item.get("unidade"))


def _no_meio(nome: str) -> str:
    return nome if len(nome) > 1 and (nome[1].isupper() or nome[1].isdigit()) else nome[:1].lower() + nome[1:]


def da_compra(itens: Iterable[dict[str, Any]], dado: str | None = None, gravado: str = "") -> str:
    """O nome que a pessoa deu. Sem ele, um item dá o nome dele, e vários dão os dois ou três primeiros mais "e outros 5 itens". Sem item, vale o que está gravado."""
    if dado:
        return dado
    todos = list(itens)
    if len(todos) == 1:
        return do_item(todos[0]) or gravado
    quantos: dict[str, int] = {}                 # o mesmo nome em duas linhas do pedido aparece uma vez, e as duas contam
    for item in todos:
        if nome := do_item(item, CABE_ENTRE_VARIOS):
            quantos[nome] = quantos.get(nome, 0) + 1
    nomes = list(quantos)
    if not nomes:
        return gravado
    if len(nomes) == 1:
        return nomes[0]
    for n in (3, 2, 1):
        ditos = [nomes[0], *(_no_meio(x) for x in nomes[1:n])]
        faltam = len(todos) - sum(quantos[x] for x in nomes[:n])
        if faltam:
            texto = ", ".join(ditos) + (" e outro item" if faltam == 1 else f" e outros {faltam} itens")
        else:
            texto = " e ".join([", ".join(ditos[:-1]), ditos[-1]]) if len(ditos) > 1 else ditos[0]
        if len(texto) <= CABE or n == 1:
            return texto
    return gravado


def nas_linhas(v: db.Conexao, processos: Iterable[dict[str, Any]]) -> None:
    """Troca o titulo de cada processo lido pelo nome curto da compra. Duas leituras no banco, com a mesma permissão de quem leu os processos."""
    por_id = {p["id"]: p for p in processos}
    if not por_id:
        return
    itens: dict[int, list[dict[str, Any]]] = {}
    for l in v.execute("SELECT processo_id, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = ANY(%s) ORDER BY id", (list(por_id),)).fetchall():
        itens.setdefault(l["processo_id"], []).append(dict(l))
    dados = {l["processo_id"]: l["valor"] for l in v.execute(
        "SELECT DISTINCT ON (processo_id) processo_id, valor FROM campo_da_compra WHERE processo_id = ANY(%s) AND campo = 'nome' ORDER BY processo_id, id DESC", (list(por_id),)).fetchall()}
    for numero, processo in por_id.items():
        processo["titulo"] = da_compra(itens.get(numero, []), dados.get(numero), processo["titulo"])
