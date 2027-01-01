"""O que a lei pede de cada objeto regulado, e o que ela não pede, com a norma, o artigo, o endereço e o dia da consulta.

Para que serve: o redator não tira de memória nem de compra antiga o registro, a licença e a autorização de um objeto. Ele lê esta tabela.
Entrada: a compra (título e itens) e contato/dados/objetos_regulados.json, escrita a partir de fonte oficial. Cada linha guarda um trecho literal da norma, e
scripts/redator/confere_objetos.py abre o endereço de novo e diz se o trecho continua lá.
O que acontece: as palavras do pedido dizem que objeto é. A exigência que só vale a partir de um dia, ou até um dia, é escolhida pelo dia provável da assinatura.
Saída: as linhas da ficha (`regras`), a ficha com os requisitos certos e sem os errados (`fechar`) e o que uma frase diz contra a norma (`erros`).
Quem usa: contato/redator.py, contato/pesquisa_do_objeto.py e a conferência dos documentos.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato.redator_conferencia import simples

TABELA = Path(__file__).with_name("dados") / "objetos_regulados.json"
ATE_ASSINAR = dt.timedelta(days=60)      # do pedido à assinatura: a regra que vale é a do dia do contrato
REQUISITOS = 18
_MESMO_ASSUNTO = {"registro", "autorizacao", "licenca", "acreditacao", "inspecao", "situacao", "seguro", "condutor", "vistoria", "inscricao", "certificado"}


@lru_cache(maxsize=1)
def tabela() -> dict[str, Any]:
    return json.loads(TABELA.read_text(encoding="utf-8"))


def _pedido(compra: Mapping[str, Any]) -> str:
    return simples(" . ".join([str(compra.get("titulo") or ""), *(f"{i.get('texto') or ''} {i.get('descricao') or ''}" for i in compra["itens"])]))


def do_objeto(compra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Os objetos da tabela que esta compra tem."""
    s = _pedido(compra)
    return [o for o in tabela()["objetos"] if re.search(o["quando"], s) and not (o["menos"] and re.search(o["menos"], s))]


def _vale(x: Mapping[str, Any], compra: Mapping[str, Any], hoje: dt.date | None) -> bool:
    dia = ((hoje or dt.date.today()) + ATE_ASSINAR).isoformat()
    return x.get("desde", "") <= dia <= x.get("ate", "9999") and (not x.get("se") or bool(re.search(x["se"], _pedido(compra))))


def _fonte(x: Mapping[str, Any]) -> dict[str, str]:
    n, quando = tabela()["normas"][x["norma"]], dt.date.fromisoformat(tabela()["conferida_em"])
    return {"norma": f"{n['nome']}, {x['artigo']}", "endereco": n["url"], "conferida_em": quando.strftime("%d/%m/%Y")}


def exigencias(compra: Mapping[str, Any], hoje: dt.date | None = None) -> list[dict[str, str]]:
    """O que a norma pede deste objeto. "de" diz de quem: empresa, produto, pessoal, uso ou municipio."""
    return [{**{k: x[k] for k in ("de", "exigencia", "medida", "confere")}, "regulador": o["regulador"], **_fonte(x)} for o in do_objeto(compra) for x in o["exige"] if _vale(x, compra, hoje)]


def sem_exigencia(compra: Mapping[str, Any]) -> str:
    """O que dizer do objeto comum, que a tabela conhece e de que nenhuma agência pede registro. Vazio quando algum objeto da compra tem exigência ou quando a tabela não o conhece."""
    dela = do_objeto(compra)
    return dela[0]["nenhuma"] if dela and all(o.get("nenhuma") for o in dela) else ""


def regras(compra: Mapping[str, Any], hoje: dt.date | None = None) -> dict[str, dict[str, str]]:
    """As linhas da ficha: todas as partes as leem, e a origem fica ao lado."""
    if nenhuma := sem_exigencia(compra):
        return {"objeto_1": {"texto": f"{nenhuma}.", "origem": f"tabela dos objetos, revista em {dt.date.fromisoformat(tabela()['conferida_em']).strftime('%d/%m/%Y')}"}}
    return {f"objeto_{n}": {"texto": f"{'Antes de contratar ou de usar, o Município providencia' if x['de'] == 'municipio' else 'Exigência deste objeto'}: {x['exigencia'][:1].lower() + x['exigencia'][1:]}, "
                                     f"{x['medida']} ({x['norma']}).", "origem": f"{x['norma']}, lida em {x['conferida_em']} no endereço {x['endereco']}"}
            for n, x in enumerate(exigencias(compra, hoje), start=1)}


def trocar_norma(texto: str) -> str:
    """A norma revogada dá lugar à que vale hoje."""
    for t in tabela()["trocadas"]:
        for _ in range(9):
            s = simples(texto)
            m = re.search(t["padrao"], s) if len(s) == len(texto) else None
            if not m:
                break
            texto = texto[:m.start()] + t["nova"] + texto[m.end():]
    return texto


def erros(frase: str, compra: Mapping[str, Any], hoje: dt.date | None = None) -> list[dict[str, str]]:
    """O que a frase diz contra a norma: exigência que a lei não faz, dispensa que ela não dá e norma revogada."""
    s, saem = simples(frase), []
    for o in do_objeto(compra):
        for x in o["nao_exige"]:
            if _vale(x, compra, hoje) and (m := re.search(x["padrao"], s)):
                saem.append({"trecho": m.group(0), "certo": x["por_que"], **_fonte(x)})
    for t in tabela()["trocadas"]:
        if m := re.search(t["padrao"], s):
            saem.append({"trecho": m.group(0), "certo": f"a {t['velha']} foi revogada, e vale a {t['nova']}", **_fonte({**t, "artigo": "texto em vigor"})})
    return saem


def fechar(decide: Mapping[str, Any], compra: Mapping[str, Any], hoje: dt.date | None = None) -> dict[str, Any]:
    """A decisão do modelo com os requisitos da norma na frente, sem o que ela contradiz e sem norma revogada."""
    def frase_boa(texto: str) -> str:
        return " ".join(f for f in re.split(r"(?<=[.;])\s+", trocar_norma(texto)) if not erros(f, compra, hoje))
    d: dict[str, Any] = {}
    for k, v in decide.items():
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            d[k] = [y for x in v if (y := frase_boa(x))]
        else:
            d[k] = frase_boa(v) if isinstance(v, str) else v
    da_norma = [{"exigencia": x["exigencia"], "medida": x["medida"], "confere": x["confere"], "origem": x["norma"]} for x in exigencias(compra, hoje) if x["de"] != "municipio"]
    ditas = {simples(x["exigencia"]).split()[0] for x in da_norma}.intersection(_MESMO_ASSUNTO)

    def repete(r: Mapping[str, Any]) -> bool:       # o modelo já escreveu a mesma exigência, sem a norma
        return simples(r["exigencia"]).split()[0] in ditas and not re.search(r"\d+ ?(?:mg|ml|kg|mm|%)", str(r["medida"]))
    dele = [{**r, **{c: trocar_norma(str(r.get(c) or "")) for c in ("exigencia", "medida", "confere")}} for r in d.get("requisitos") or []]
    d["requisitos"] = [*da_norma, *(r for r in dele if not repete(r) and not erros(f"{r['exigencia']} {r['medida']} {r['confere']}", compra, hoje))][:REQUISITOS]
    return d
