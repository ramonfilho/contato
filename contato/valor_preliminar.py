"""O valor estimado preliminar e a conta das quantidades, que o estudo técnico tem de trazer (Lei 14.133/2021, art. 18, § 1º, IV e VI, e § 2º).

Entrada: a compra e o banco dos preços pagos (contato/busca_de_precos.py), ou a pesquisa de preços já fechada (compra["precos"]).
O que acontece: cada item vai à busca de preços, e o valor dele é o preço do meio dos que valem. A conta das quantidades sai do que o pedido já diz: por mês, por dia e por local.
Saída: `estimar` devolve o que se guarda em compra["preliminar"], `texto` e `quadro` escrevem a parte do valor sem passar pelo modelo, e `contas` traz a conta de cada item.
Quem usa: contato/redator.py. O item sem três preços que valem sai sem valor e com o motivo, e o total só aparece quando todos os itens têm preço.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

from contato import busca_de_precos as busca
from contato.redator_conferencia import simples

_POR_DIA = re.compile(r"\b(?:plantao|plantoes|diarias?)\b")
_CONSUMO = re.compile(r"quilo|litro|\bkg\b|\bl\b|pacote|fardo|caixa|frasco|galao|saco|resma|botij|carga")


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")


def numero(v: float, casas: int = 1) -> str:
    return f"{v:,.{0 if v == int(v) else casas}f}".replace(",", "x").replace(".", ",").replace("x", ".")


def estimar(con: Any, compra: Mapping[str, Any], hoje: dt.date) -> dict[str, Any]:
    """O preço de cada item pelas compras públicas concluídas, com a lista de onde ele saiu."""
    itens = []
    for i in compra["itens"]:
        quantos = float(i["quantidade"])
        valem = [p for p in busca.achar(con, i.get("descricao") or i["texto"], i.get("unidade"), hoje, quantos) if p["usa"]]
        meio = busca.meio([p["vale"] for p in valem]) if len(valem) >= busca.MINIMO else None
        itens.append({"unitario": round(meio, 2) if meio else None, "total": round(round(meio, 2) * quantos, 2) if meio else None, "precos": len(valem), "menor": min((p["vale"] for p in valem), default=None),
                      "maior": max((p["vale"] for p in valem), default=None), "de": min((p["dia"] for p in valem), default=hoje).isoformat(), "ate": max((p["dia"] for p in valem), default=hoje).isoformat(),
                      "compras": [str(p.get("compra") or "") for p in valem][:11]})
    return {"feita_em": hoje.isoformat(), "itens": itens, "total": round(sum(i["total"] for i in itens), 2) if all(i["total"] for i in itens) else None}


def _dia(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def texto(compra: Mapping[str, Any]) -> str | None:
    """A parte do valor no estudo. None quando não há preço nenhum: aí o modelo escreve, como antes."""
    p = compra.get("preliminar")
    if not p or not any(i["unitario"] for i in p["itens"]):
        return None
    saem = [f"O valor estimado preliminar desta contratação é de {reais(p['total'])}, como pede o art. 18, § 1º, VI, da Lei 14.133/2021." if p["total"]
            else "Este estudo traz o valor estimado preliminar dos itens que têm preço público para comparar, como pede o art. 18, § 1º, VI, da Lei 14.133/2021."]
    for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1):
        if x["unitario"]:
            saem.append(f"Item {n}, {i['texto']}: {x['precos']} preços de compras públicas concluídas entre {_dia(x['de'])} e {_dia(x['ate'])}, de {reais(x['menor'])} a {reais(x['maior'])}. O preço do meio é "
                        f"{reais(x['unitario'])}. A conta é {numero(float(i['quantidade']), 2)} vezes {reais(x['unitario'])}, igual a {reais(x['total'])}.")
        else:
            saem.append(f"Item {n}, {i['texto']}: a busca não achou três preços públicos que sirvam de comparação. O valor deste item vem da cotação com empresas, na pesquisa de preços.")
    saem.append(f"Os preços vêm do portal nacional de contratações públicas, consultado em {_dia(p['feita_em'])}, e o preço com mais de um ano foi corrigido pelo IPCA. O valor definitivo é o da pesquisa de "
                "preços do art. 23 da Lei 14.133/2021 e do Decreto municipal 826/2023, que entra no processo antes do termo de referência.")
    return "\n\n".join(saem)


def quadro(compra: Mapping[str, Any]) -> dict[str, Any]:
    p = compra["preliminar"]
    linhas = [[str(n), numero(float(i["quantidade"]), 2), reais(x["unitario"]) if x["unitario"] else "a cotar", reais(x["total"]) if x["total"] else "a cotar", str(x["precos"])]
              for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1)]
    return {"titulo": "Valor estimado por item, preliminar", "cabeca": ["Item", "Quantidade", "Preço unitário", "Total", "Preços comparados"], "linhas": linhas}


def contas(compra: Mapping[str, Any]) -> list[str]:
    """A conta de cada quantidade com o que o pedido já diz. Item sem conta possível não entra, e a parte das quantidades pergunta por ele."""
    saem = []
    for n, i in enumerate(compra["itens"], start=1):
        q, u, t = float(i["quantidade"]), str(i.get("unidade") or "unidade"), simples(f"{i['texto']} {i.get('unidade') or ''}")
        if _POR_DIA.search(t) and q >= 365 and q % 365 == 0:
            horas = re.search(r"(\d{1,2}) horas", t)
            ao_mesmo_tempo = q / 365 * int(horas.group(1)) / 24 if horas else 0
            saem.append(f"Conta do item {n}: {numero(q)} em 365 dias são {numero(q / 365)} por dia" + (f", o que mantém {numero(ao_mesmo_tempo)} {'profissional' if ao_mesmo_tempo == 1 else 'profissionais'} ao mesmo tempo nas 24 horas" if ao_mesmo_tempo and ao_mesmo_tempo == int(ao_mesmo_tempo) else "") + ".")
        elif u.lower().startswith(("mês", "mes")) and q <= 60:
            saem.append(f"Conta do item {n}: {numero(q)} meses de serviço, com um pagamento por mês.")
        elif _CONSUMO.search(simples(u)) and q > 12:
            saem.append(f"Conta do item {n}: {numero(q)} para 12 meses são {numero(q / 12)} por mês e {numero(q / 365)} por dia, na unidade {u}. O consumo do ano fecha com a quantidade pedida quando o uso diário é esse.")
    return saem
