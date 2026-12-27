"""O que só é obrigatório no Pronto para publicar: os números, o nome do pregoeiro, e a data da disputa contada de novo (27/12/2026).

Para que serve: os números do edital, do processo e do pregão só existem depois do parecer. Eles não seguram nenhuma etapa antes, e no fim entram no texto do edital e da minuta de uma vez.
Entrada: as partes do edital e da minuta, e o que o setor de compras digitou. Processamento: cada lugar marcado como [FALTA: o que é] recebe o valor dele, e as datas da capa são contadas
de hoje pelos dias úteis do decreto municipal 973/2023, artigo 18 (contato/regras_do_edital.py). Saída: o texto preenchido, e o que ainda falta.
Este arquivo não abre banco nem monta tela, para os dois lados poderem usá-lo. Quem grava é contato/publicacao_da_compra.py.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from typing import Any

from contato import regras_do_edital as regras

# o campo: (o rótulo na tela, como se fala dele, a palavra que está na linha do documento em que ele aparece)
CAMPOS = {"numero_do_edital": ("Número do edital", "o número do edital", r"edital"),
          "numero_do_processo": ("Número do processo licitatório", "o número do processo", r"processo"),
          "numero_do_pregao": ("Número do pregão eletrônico", "o número do pregão", r"preg[aã]o|concorr[eê]ncia"),
          "processo_no_sei": ("Número do processo no SEI", "o número do processo no SEI", r"\bsei\b"),
          "pregoeiro": ("Nome do pregoeiro", "o nome do pregoeiro", r"pregoeir|agente de contrata")}
OBRIGATORIOS = ("numero_do_edital", "numero_do_processo", "numero_do_pregao", "processo_no_sei")
FALTA = re.compile(r"\[FALTA:\s*([^\]]+?)\s*\]")
PRAZO_CONTADO = "Prazo contado"


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def campo_da_falta(nome: str) -> str | None:
    """O campo que preenche um [FALTA: ...]. A data da sessão é o sistema que conta. None: é um dado que só aparece neste edital, e a tela pergunta com o nome dele."""
    n = _sem_acento(nome)
    if "pregoeir" in n or "agente de contratacao" in n:
        return "pregoeiro"
    if re.search(r"\b(data|dia)\b", n) and re.search(r"sessao|disputa|abertura", n):
        return "dia_da_disputa"
    if "numero" not in n:
        return None
    return ("processo_no_sei" if re.search(r"\bsei\b", n) else "numero_do_processo" if "processo" in n else "numero_do_pregao" if re.search(r"pregao|concorrencia|disputa", n)
            else "numero_do_edital" if "edital" in n else None)


def faltas(partes: Iterable[Mapping[str, Any]]) -> list[str]:
    """O que ainda falta no edital e na minuta, uma vez cada, na ordem em que aparece."""
    return list(dict.fromkeys(m.group(1) for p in partes for m in FALTA.finditer(p["texto"] or "")))


def ja_digitados(partes: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Os números que a pessoa já tinha escrito na capa, para a tela não perguntar de novo."""
    achados: dict[str, str] = {}
    for linha in (l for p in partes if p["chave"] == "capa" for l in (p["texto"] or "").split("\n")):
        for campo, padrao in (("numero_do_edital", r"edital de licita\S+ n\S*\s+(.+)"), ("numero_do_processo", r"processo licitat\S+ n\S*\s+(.+)"),
                              ("numero_do_pregao", r"(?:preg\S+|concorr\S+) eletr\S+ n\S*\s+(.+)"), ("pregoeiro", r"(?:pregoeiro\S*|agente de contrata\S+):\s*(.+)")):
            m = re.fullmatch(padrao, linha.strip(), re.IGNORECASE)
            if m and "[" not in m[1] and len(m[1]) <= 120:
                achados.setdefault(campo, m[1].strip().rstrip("."))
    return achados


def natureza(itens: Iterable[Mapping[str, Any]]) -> str:
    return regras.SERVICO if any(i["tipo"] == "servico" for i in itens) else regras.BENS


def dias_da_capa(partes: Iterable[Mapping[str, Any]]) -> int | None:
    """O prazo em dias úteis que o edital já diz, quando diz: ele conhece casos que o tipo do item não mostra, como a obra."""
    return next((int(m[1]) for p in partes for q in p["quadros"] for l in q["linhas"] if l and l[0] == PRAZO_CONTADO and (m := re.match(r"(\d+) dias úteis", str(l[1])))), None)


def calendario(itens: Iterable[Mapping[str, Any]], partes: Iterable[Mapping[str, Any]], de: date, disputa: date | None = None) -> regras.Calendario:
    """As datas contadas de `de`. Quem escolhe outro dia para a disputa muda também o último dia para impugnar."""
    c = regras.calendario(de, natureza(itens), refeito=True, dias=dias_da_capa(partes))
    return replace(c, disputa=disputa, limite_da_impugnacao=regras.somar_dias_uteis(disputa, -3)) if disputa and disputa != c.disputa else c


def _trocar_o_velho(texto: str, campo: str, velho: str, novo: str) -> str:
    """A pessoa mudou um número que já estava no texto: só as linhas que falam dele mudam."""
    palavra = re.compile(CAMPOS[campo][2], re.IGNORECASE)
    return "\n".join(l.replace(velho, novo) if palavra.search(l) else l for l in texto.split("\n"))


def preencher(parte: Mapping[str, Any], valores: Mapping[str, str], antes: Mapping[str, str], outros: Mapping[str, str], c: regras.Calendario) -> dict[str, Any]:
    """A parte com cada falta trocada pelo valor dela, e, na capa, com as datas de agora."""
    dia = regras.por_extenso(c.disputa)

    def valor(m: re.Match[str]) -> str:
        campo = campo_da_falta(m.group(1))
        return dia if campo == "dia_da_disputa" else (valores.get(campo) if campo else outros.get(m.group(1))) or m.group(0)

    texto = FALTA.sub(valor, parte["texto"] or "")
    for campo, velho in antes.items():
        if campo in CAMPOS and velho != (novo := valores.get(campo) or velho):
            texto = _trocar_o_velho(texto, campo, velho, novo)
    if dia_velho := antes.get("dia_da_disputa"):
        texto = texto.replace(regras.por_extenso(date.fromisoformat(dia_velho)), dia)
    texto = re.sub(r"(torna pública a abertura, no dia )\d\d/\d\d/\d{4}", rf"\g<1>{dia}", texto)
    novas = {l[0]: l for l in regras.linhas_do_calendario(c)}
    quadros = [{**q, "linhas": [novas.get(l[0], l) if len(l) == 2 else l for l in q["linhas"]]} for q in parte["quadros"]] if parte["chave"] == "capa" else parte["quadros"]
    return {**parte, "texto": texto or None, "quadros": quadros}
