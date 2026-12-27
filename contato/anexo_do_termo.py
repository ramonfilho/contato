"""O termo de referência aprovado, inteiro, como Anexo I do edital, e a remissão de cada assunto ao item dele.

Para que serve: o edital e o contrato não reescrevem o que o termo já diz, porque a cópia perde dado no caminho (endereço, etapa, critério da amostra). Medido em 251 pregões publicados de
Contagem que trazem o termo no mesmo arquivo: 76% do corpo na Licitação e 89% na Saúde são texto padrão, só 9% e 2% são cópia do termo, e o corpo cita o termo de 20 a 26 vezes ("as especificações
do objeto encontram-se no item 1 do termo de referência, anexo a este Edital"). O contrato padrão da União faz o mesmo com a execução, a gestão e o pagamento.
Entrada: as partes do termo aprovado e a leitura dele. Saída: as partes do Anexo I, letra por letra, e a frase que aponta o item pelo número e pelo título.
Quem usa: contato/edital.py e contato/edital_conferencia.py. Como se prova: tests/test_anexo_do_termo.py.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from contato.etapas_da_compra import ANEXO_I as PREFIXO

_IMPRESSO = re.compile(r"(?m)^\s*(\d{1,2})\.\d{1,3}(?:\.\d{1,3})*[ .)–-]")
_CITADO = re.compile(r"(\d{1,2}) \(“([^”]+)”\)")


def e_do_anexo(chave: str) -> bool:
    """A parte é do Anexo I. Ninguém a corrige no edital: o que muda, muda no termo."""
    return chave.startswith(PREFIXO)


def numero(parte: Mapping[str, Any]) -> str:
    """O número que a seção mostra. O termo da prefeitura numera a cláusula ("5.1.1"), e o do sistema numera a seção pela ordem."""
    marcas = Counter(_IMPRESSO.findall(parte.get("texto") or ""))
    return marcas.most_common(1)[0][0] if marcas else str(parte.get("ordem") or "")


def titulo(parte: Mapping[str, Any]) -> str:
    t = " ".join(str(parte.get("titulo") or "").split()).strip(" .:")
    return t.capitalize() if t.isupper() else t


_RECADO = re.compile(r"O nome, o cargo e a matrícula de quem assina[^\n]*entram aqui no dia da assinatura\.")


def sem_recado(texto: str) -> str:
    """O recado que o sistema deixava no lugar da assinatura vira a linha em que se assina. O resto do termo não muda."""
    return _RECADO.sub("Nome, cargo e matrícula: ________________", texto)


def partes(termo: Sequence[Mapping[str, Any]]) -> list[tuple[str, str, str, list[dict[str, Any]]]]:
    """(chave, título, texto, quadros) de cada seção do termo. O texto e os quadros são os do termo aprovado, sem mudar uma letra."""
    return [(f"{PREFIXO}{n:02d}", f"Anexo I, item {numero(p)}: {titulo(p)}", sem_recado(p.get("texto") or ""), list(p.get("quadros") or [])) for n, p in enumerate((p for p in termo if p.get("texto") or p.get("quadros")), 1)]


def itens_do_bloco(termo: Sequence[Mapping[str, Any]], paragrafos: Sequence[Any], ns: Sequence[int]) -> list[tuple[str, str]]:
    """(número, título) das seções do termo que tratam do assunto. `ns` são os parágrafos que a leitura achou."""
    por = {(p["chave"], p.get("titulo") or ""): (numero(p), titulo(p)) for p in termo}
    return list(dict.fromkeys(por[k] for p in paragrafos if p.n in set(ns) and (k := (p.chave, p.titulo)) in por))


def nomear(itens: Sequence[tuple[str, str]]) -> str:
    """do item 5 (“Modelo de execução do objeto”) do Termo de Referência. Com a preposição, porque os itens podem ser dois."""
    ditos = [f"{n} (“{t}”)" for n, t in itens]
    return ("do item " + ditos[0] if len(ditos) == 1 else "dos itens " + ", ".join(ditos[:-1]) + " e " + ditos[-1]) + " do Termo de Referência"


def conferir(documento: Sequence[Mapping[str, Any]], termo: Sequence[Mapping[str, Any]], com_anexo: bool) -> list[dict[str, str]]:
    """O que está errado: a seção do termo que falta no anexo ou mudou, e a remissão a item que não existe. `com_anexo` é do edital, porque o contrato só cita o termo."""
    erros = []
    if com_anexo:
        tem = {p["chave"]: p for p in documento if str(p["chave"]).startswith(PREFIXO)}
        for chave, nome, texto, quadros in partes(termo):
            p = tem.get(chave)
            if p is None or p.get("texto") != texto or [q.get("linhas") for q in p.get("quadros") or []] != [q.get("linhas") for q in quadros]:
                erros.append({"o_que": f"o texto do {nome}", "entre": "termo e edital", "termo": texto[:120], "edital": (p or {}).get("texto", "")[:120] or "não traz"})
    existem = {(numero(p), titulo(p)) for p in termo}
    for p in documento:
        if not str(p["chave"]).startswith(PREFIXO):
            erros += [{"o_que": f"a remissão ao item {n} do termo", "entre": "termo e edital", "termo": "não tem esse item com esse título", "edital": f"item {n} (“{t}”)"}
                      for n, t in dict.fromkeys(_CITADO.findall(p.get("texto") or "")) if (n, t) not in existem]
    return erros
