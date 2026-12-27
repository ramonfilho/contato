"""O valor estimado preliminar e a conta das quantidades, que o estudo técnico tem de trazer (Lei 14.133/2021, art. 18, § 1º, IV e VI, e § 2º).

Entrada: a compra e o banco dos preços pagos (contato/busca_de_precos.py), ou a pesquisa de preços já fechada (compra["precos"]).
O que acontece: cada item vai à busca de preços, e o valor dele é o preço do meio dos que valem. A conta das quantidades sai do que o pedido já diz: por mês, por dia e por local.
Saída: `estimar` devolve o que se guarda em compra["preliminar"], `texto` e `quadro` escrevem a parte do valor sem passar pelo modelo, e `contas` traz a conta de cada item.
Quem usa: contato/redator.py. O item sem três preços que valem mostra a faixa das compras parecidas, com a origem, e diz que o valor sai do pedido de preço a três empresas. O total só aparece
quando todos os itens têm preço. `mercado` diz o que a consulta achou, e é a única frase do documento sobre como é o mercado.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

from contato import busca_de_precos as busca
from contato.redator_conferencia import simples

_POR_DIA = re.compile(r"\b(?:plantao|plantoes|diarias?)\b")
_OUTRA_UNIDADE = "A unidade é outra"             # o começo do motivo com que a busca de preços separa a compra parecida que mede de outro jeito
TRES_EMPRESAS = "do pedido de preço a três empresas do ramo (art. 23, § 1º, inciso IV, da Lei 14.133/2021)"
_CONSUMO = re.compile(r"quilo|litro|\bkg\b|\bl\b|pacote|fardo|caixa|frasco|galao|saco|resma|botij|carga")


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")


def numero(v: float, casas: int = 1) -> str:
    return f"{v:,.{0 if v == int(v) else casas}f}".replace(",", "x").replace(".", ",").replace("x", ".")


def _so_a_grandeza(item: Mapping[str, Any], compra: Mapping[str, Any]) -> bool:
    """O preço de outro órgão não serve de conta quando ele depende do tamanho do serviço: o mês de manutenção de 95 cadeiras não é o de 3, e o posto pode ser por mês ou por ano."""
    un, dito = simples(str(item.get("unidade") or "")), simples(f"{item['texto']} {(compra.get('entrega') or {}).get('motivo') or ''} {compra.get('titulo') or ''}")
    return un.startswith("posto") or (un.startswith("mes") and any(int(n) >= 2 for n in re.findall(r"\b(?:as|os) (\d{1,4}) [a-z]{4,}", dito)))


def estimar(con: Any, compra: Mapping[str, Any], hoje: dt.date) -> dict[str, Any]:
    """O preço de cada item pelas compras públicas concluídas, com a lista de onde ele saiu. Sem três preços que valem, `perto` traz a faixa das compras parecidas."""
    itens = []
    for i in compra["itens"]:
        quantos = float(i["quantidade"])
        achados = busca.achar(con, i.get("descricao") or i["texto"], i.get("unidade"), hoje, quantos)
        valem = [p for p in achados if p["usa"]]
        meio = busca.meio([p["vale"] for p in valem]) if len(valem) >= busca.MINIMO and not _so_a_grandeza(i, compra) else None
        perto = [p for p in achados if p["usa"] or str(p.get("motivo") or "").startswith(_OUTRA_UNIDADE)] if meio is None else []
        itens.append({"unitario": round(meio, 2) if meio else None, "total": round(round(meio, 2) * quantos, 2) if meio else None, "precos": len(valem), "menor": min((p["vale"] for p in valem), default=None),
                      "maior": max((p["vale"] for p in valem), default=None), "de": min((p["dia"] for p in valem), default=hoje).isoformat(), "ate": max((p["dia"] for p in valem), default=hoje).isoformat(),
                      "compras": [str(p.get("compra") or "") for p in valem][:11],
                      **({"perto": {"compras": len({str(p.get("compra") or n) for n, p in enumerate(perto)}), "menor": float(min(p["preco"] for p in perto)), "maior": float(max(p["preco"] for p in perto)),
                                    "de": min(p["dia"] for p in perto).isoformat(), "ate": max(p["dia"] for p in perto).isoformat()}} if perto else {})})
    return {"feita_em": hoje.isoformat(), "itens": itens, "total": round(sum(i["total"] for i in itens), 2) if all(i["total"] for i in itens) else None}


def _dia(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def _quando(de: str, ate: str) -> str:
    return f"em {_dia(ate)}" if de == ate else f"entre {_dia(de)} e {_dia(ate)}"


def _com_unidade(q: float, unidade: str) -> str:
    """60 unidades, 1.200 sessões, 1 evento."""
    u = unidade.strip().lower()
    if q != 1 and " " not in u and not u.endswith("s"):
        u = u[:-2] + "ões" if u.endswith("ão") else u[:-1] + "ns" if u.endswith("m") else u + ("es" if u[-1:] in "rz" else "s")
    return f"{numero(q)} {'meses' if u in ('mêss', 'mess', 'mês') and q != 1 else u}"


def _parecidas(x: Mapping[str, Any]) -> str:
    """A faixa das compras parecidas, numa frase. Vazio quando a consulta não achou nenhuma."""
    p = x.get("perto")
    if not p:
        return ""
    quantas, quando = ("uma compra pública de objeto parecido", f"de {_dia(p['ate'])}") if p["compras"] == 1 else (f"{p['compras']} compras públicas de objeto parecido", _quando(p['de'], p['ate']))
    return f"{quantas}, {quando}, " + (f"por {reais(p['menor'])}" if p["menor"] == p["maior"] else f"de {reais(p['menor'])} a {reais(p['maior'])}")


def texto(compra: Mapping[str, Any]) -> str:
    """A parte do valor no estudo, escrita sem o modelo. Com preço, a conta. Sem preço que baste, a faixa que a consulta achou, de onde ela veio e como o valor sai."""
    p = compra.get("preliminar") or {}
    itens = list(zip(compra["itens"], p["itens"], strict=True)) if p else []
    com_preco = sum(bool(x["unitario"]) for _, x in itens)
    if itens and com_preco == len(itens):
        saem = [f"O valor estimado preliminar desta contratação é de {reais(p['total'])}, como pede o art. 18, § 1º, VI, da Lei 14.133/2021."]
    elif com_preco:
        saem = ["Este estudo traz o valor estimado preliminar dos itens que têm preço público para comparar, como pede o art. 18, § 1º, VI, da Lei 14.133/2021. O dos outros sai " + TRES_EMPRESAS + "."]
    else:
        saem = [f"O valor estimado desta contratação sai {TRES_EMPRESAS}. A cotação, com os preços unitários e a conta, entra no processo como anexo deste estudo, como permite o art. 18, § 1º, VI, da mesma lei, "
                "e a contratação só segue com ela."]
    for n, (i, x) in enumerate(itens, start=1):
        if x["unitario"]:
            saem.append(f"Item {n}, {i['texto']}: {x['precos']} preços de compras públicas concluídas {_quando(x['de'], x['ate'])}, de {reais(x['menor'])} a {reais(x['maior'])}. O preço do meio é "
                        f"{reais(x['unitario'])}. A conta é {numero(float(i['quantidade']), 2)} vezes {reais(x['unitario'])}, igual a {reais(x['total'])}.")
        elif faixa := _parecidas(x):
            saem.append(f"Item {n}, {i['texto']}: a consulta achou {faixa}. {'Ela tem' if x['perto']['compras'] == 1 else 'Elas têm'} outra unidade ou outro tamanho, e por isso {'serve' if x['perto']['compras'] == 1 else 'servem'} "
                        "de ordem de grandeza, e não de preço deste item.")
        else:
            saem.append(f"Item {n}, {i['texto']}: a consulta não achou compra pública concluída deste objeto.")
    if itens:
        saem.append(f"Os preços vêm do portal nacional de contratações públicas, consultado em {_dia(p['feita_em'])}" + (", e o preço com mais de um ano foi corrigido pelo IPCA" if com_preco else "") + "." + (
            " O valor definitivo é o da pesquisa de preços do art. 23 da Lei 14.133/2021 e do Decreto municipal 826/2023, que entra no processo antes do termo de referência." if com_preco else ""))
    return "\n\n".join(saem)


def quadro(compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A tabela do valor. Sem preço nenhum não há tabela."""
    p = compra.get("preliminar") or {}
    if not any(x["unitario"] for x in p.get("itens") or []):
        return None
    linhas = [[str(n), numero(float(i["quantidade"]), 2), reais(x["unitario"]) if x["unitario"] else "três empresas", reais(x["total"]) if x["total"] else "três empresas", str(x["precos"])]
              for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1)]
    return {"titulo": "Valor estimado por item, preliminar", "cabeca": ["Item", "Quantidade", "Preço unitário", "Total", "Preços comparados"], "linhas": linhas}


def mercado(compra: Mapping[str, Any]) -> str:
    """O que a consulta de preços mostrou sobre quem compra e a que preço. É a única frase sobre o mercado, com a data. Vazio quando não houve consulta."""
    p = compra.get("preliminar") or {}
    if not p:
        return ""
    achou, nada = [], []
    for n, x in enumerate(p["itens"], start=1):
        item = f" para o item {n}" if len(p["itens"]) > 1 else ""
        if x["unitario"]:
            achou.append(f"{x['precos']} preços de compras públicas{item}, {_quando(x['de'], x['ate'])}, de {reais(x['menor'])} a {reais(x['maior'])}")
        elif faixa := _parecidas(x):
            achou.append(faixa.replace("de objeto parecido", "de objeto parecido com o do" + item[7:] if item else "de objeto parecido", 1))
        else:
            nada.append(str(n))
    dita = f"A consulta de {_dia(p['feita_em'])} ao portal nacional de contratações públicas " + ("achou " + ", e ".join(achou) if achou else "não achou compra pública concluída deste objeto") + "."
    return dita + (f" Para o item {' e o item '.join(nada)}, ela não achou compra pública concluída." if nada and achou else "")


def _meses(compra: Mapping[str, Any]) -> int:
    m = re.search(r"\b(\d{1,2}) (?:\([^)]*\) )?mes(?:es)?\b", simples(str((compra.get("entrega") or {}).get("prazo") or "")))
    return int(m.group(1)) if m else 12


def contas(compra: Mapping[str, Any]) -> list[str]:
    """A conta de cada quantidade com o que o pedido já diz, uma linha por item: por dia, por mês, por semana, ou o uso que a secretaria escreveu. Nenhum item fica sem a dele."""
    saem, motivo, meses = [], str((compra.get("entrega") or {}).get("motivo") or "").strip(" ."), _meses(compra)
    for n, i in enumerate(compra["itens"], start=1):
        q, u, t = float(i["quantidade"]), str(i.get("unidade") or "unidade"), simples(f"{i['texto']} {i.get('unidade') or ''}")
        un, servico = simples(u), str(i.get("tipo") or "").lower().startswith("serv")
        semanais = re.search(r"(\d{2}) horas semanais", t)
        if _POR_DIA.search(t) and q >= 365 and q % 365 == 0:
            horas = re.search(r"(\d{1,2}) horas", t)
            ao_mesmo_tempo = q / 365 * int(horas.group(1)) / 24 if horas else 0
            conta = f"{numero(q)} em 365 dias são {numero(q / 365)} por dia" + (f", o que mantém {numero(ao_mesmo_tempo)} {'profissional' if ao_mesmo_tempo == 1 else 'profissionais'} ao mesmo tempo nas 24 horas" if ao_mesmo_tempo and ao_mesmo_tempo == int(ao_mesmo_tempo) else "")
        elif u.lower().startswith(("mês", "mes")) and q <= 60:
            conta = f"{numero(q)} meses de serviço, com um pagamento por mês"
        elif semanais and un.startswith("posto"):
            conta = f"{numero(q)} postos de {semanais.group(1)} horas semanais são {numero(q * int(semanais.group(1)))} horas de serviço por semana"
        elif _CONSUMO.search(un) and q > 12:
            conta = f"{_com_unidade(q, u)} para 12 meses são {numero(q / 12)} por mês e {numero(q / 365)} por dia. O consumo do ano fecha com a quantidade pedida quando o uso diário é esse"
        elif not servico and un.startswith("unid") and q >= 2000:         # fralda, caneta, luva: o que se gasta. O que dura (colete, porta-isca) não se divide por mês
            conta = f"{_com_unidade(q, u)} para 12 meses são {numero(q / 12, 0)} por mês e {numero(q / 365, 0)} por dia. O consumo do ano fecha com a quantidade pedida quando o uso diário é esse"
        elif servico and q > meses and not un.startswith(("serv", "evento")):
            conta = f"{_com_unidade(q, u)} em {meses} meses são {numero(q / meses)} por mês em média"
        elif q == 1:
            conta = f"{_com_unidade(q, u)}, contratado de uma vez só"
        else:
            conta = f"{_com_unidade(q, u)}, a quantidade que a secretaria informou no pedido" + (f", para {motivo}" if motivo else "")
        saem.append(f"Conta do item {n}: {conta}.")
    return saem
