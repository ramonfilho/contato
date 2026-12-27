"""O valor estimado preliminar e a conta das quantidades, que o estudo técnico tem de trazer (Lei 14.133/2021, art. 18, § 1º, IV e VI, e § 2º).

Entrada: a compra e o banco dos preços pagos (contato/busca_de_precos.py), ou a pesquisa de preços já fechada (compra["precos"]).
O que acontece: cada item vai à busca de preços, e o valor dele é o preço do meio dos que valem. A conta das quantidades sai do que o pedido já diz: por mês, por dia e por local.
Saída: `estimar` devolve o que se guarda em compra["preliminar"] num ensaio no Mac. Na nuvem quem o entrega é pesquisa_de_precos.preliminar, com a mesma conta da página dos preços.
`texto`, `quadro` e `origem` escrevem a parte do valor sem passar pelo modelo, e `contas` traz a conta de cada item.
Quem usa: contato/redator.py, e contato/documentos_do_processo.py quando o preço chega depois de o estudo pronto. O item sem três preços que valem sai sem valor e com o motivo, e o total só
aparece quando todos os itens têm preço. Sem o total entra o previsto na linha do plano anual, dito como previsão, e sem o plano a parte só diz de onde o valor virá.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import busca_de_precos as busca
from contato import regras_do_edital, regras_por_tipo
from contato.redator_conferencia import simples

A_COTAR, QUADRO = "a cotar", "Valor estimado por item, preliminar"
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


def _juntos(partes: Sequence[str]) -> str:
    return " e ".join(p for p in (", ".join(partes[:-1]), partes[-1]) if p)


def _do_item(n: int, i: Mapping[str, Any], x: Mapping[str, Any]) -> str:
    """A conta de um item, com a origem do preço. O que ainda não tem preço diz por quê."""
    if not x["unitario"]:
        motivo, achou = str(x.get("motivo") or "").strip().rstrip("."), x["precos"]
        if motivo:
            return f"Item {n}, {i['texto']}: {'' if 'preço comparável' in motivo else 'não há preço público que sirva de comparação. '}{motivo}."
        return f"Item {n}, {i['texto']}: a busca nas compras públicas " + (f"achou só {achou} {'preço' if achou == 1 else 'preços'} do mesmo item, e o valor pede três." if achou else
                                                                          "não achou preço do mesmo item na mesma unidade.")
    publicos, respostas, um = x.get("publicos", x["precos"]), x.get("respostas", 0), regras_do_edital.preco(x["unitario"])
    vieram = [*([f"{publicos} {'preço' if publicos == 1 else 'preços'} de compras públicas concluídas"] if publicos else []),
              *([f"{respostas} {'resposta' if respostas == 1 else 'respostas'} de empresas"] if respostas else [])]
    return (f"Item {n}, {i['texto']}: {_juntos(vieram)}, entre {_dia(x['de'])} e {_dia(x['ate'])}, de {regras_do_edital.preco(x['menor'])} a {regras_do_edital.preco(x['maior'])}. O preço do meio é "
            f"{um}. A conta é {numero(float(i['quantidade']), 2)} vezes {um}, igual a {reais(x['total'])}.")


def texto(compra: Mapping[str, Any]) -> str | None:
    """A parte do valor no estudo. Com o preço de todos os itens, ela traz o total. Sem ele, traz o previsto no plano anual, dito como previsão, e diz que o valor sai dos orçamentos de três empresas.
    Sem plano também, ela só diz de onde o valor virá: nenhum número é inventado. None quando ninguém pesquisou os preços: aí o modelo escreve, como antes."""
    p = compra.get("preliminar")
    if not p:
        return None
    previsto, tem = None if p["total"] else regras_por_tipo.previsto_no_plano(compra), [x for x in p["itens"] if x["unitario"]]
    if p["total"]:
        saem = [f"O valor estimado preliminar desta contratação é de {reais(p['total'])}, como pede o art. 18, § 1º, VI, da Lei 14.133/2021."]
    elif previsto:
        saem = [f"O valor previsto para esta contratação é de {reais(float(previsto['valor']))}, como pede o art. 18, § 1º, VI, da Lei 14.133/2021. Este valor é uma previsão, e não um preço pesquisado. Ele vem da linha "
                f"{previsto['numero']} do plano de contratações anual de {previsto['ano']}, {str(previsto.get('classe') or '').capitalize()}, da {previsto.get('secretaria') or 'prefeitura'}."]
    elif tem:
        saem = ["Este estudo traz o valor estimado preliminar dos itens que têm preço público para comparar, como pede o art. 18, § 1º, VI, da Lei 14.133/2021. O total ainda não está fechado."]
    else:
        saem = ["O valor desta contratação ainda não está estimado. Não há preço público que sirva de comparação, e o plano de contratações anual não traz um valor para ela."]
    saem += [_do_item(n, i, x) for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1)]
    if len(tem) < len(p["itens"]):
        saem.append(f"O valor {'dos itens sem preço' if tem else 'desta contratação'} sai dos orçamentos pedidos a pelo menos três empresas, na pesquisa de preços do art. 23 da Lei 14.133/2021 e do Decreto municipal "
                    "826/2023. Os orçamentos e o valor fechado ficam nessa pesquisa, que entra no processo antes do termo de referência.")
    if tem:
        fontes, frases = list(dict.fromkeys(f for x in tem for f in x.get("fontes") or ())), []
        if fontes:
            frases.append(f"Os preços públicos vêm {_juntos(fontes)}, em consulta de {_dia(p['feita_em'])}.")
        if any(x.get("antigos") for x in tem):
            frases.append("O preço com mais de um ano foi corrigido pelo IPCA.")
        if len(tem) == len(p["itens"]):
            frases.append("O valor definitivo é o da pesquisa de preços do art. 23 da Lei 14.133/2021 e do Decreto municipal 826/2023, que entra no processo antes do termo de referência.")
        saem.append(" ".join(frases))
    return "\n\n".join(s for s in saem if s)


def quadro(compra: Mapping[str, Any]) -> dict[str, Any]:
    p = compra["preliminar"]
    linhas = [[str(n), numero(float(i["quantidade"]), 2), regras_do_edital.preco(x["unitario"]) if x["unitario"] else A_COTAR, reais(x["total"]) if x["total"] else A_COTAR, str(x["precos"])]
              for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1)]
    if len(linhas) > 1:
        linhas.append(["Total", "", "", reais(p["total"]) if p["total"] else A_COTAR, ""])
    return {"titulo": QUADRO, "cabeca": ["Item", "Quantidade", "Preço unitário", "Total", "Preços comparados"], "linhas": linhas}


def origem(compra: Mapping[str, Any]) -> list[dict[str, str]]:
    """De onde veio o valor, em palavras de servidor, para a página. A linha do plano que ninguém confirmou é aviso de quem elabora, e o resto vai para o bloco fechado."""
    p, previsto = compra["preliminar"], regras_por_tipo.previsto_no_plano(compra)
    if p["total"]:
        n = sum(x["precos"] for x in p["itens"])
        return [{"trecho": reais(p["total"]), "porque": f"De onde veio: a soma dos itens, cada um pelo preço do meio de compras do mesmo produto. Foram {n} preços comparados, e a lista está na pesquisa de preços."}]
    if not previsto:
        return []
    valor = reais(float(previsto["valor"]))
    if previsto.get("confirmado"):
        return [{"trecho": valor, "porque": f"De onde veio: a linha {previsto['numero']} do plano anual de {previsto['ano']}, que a secretaria confirmou."}]
    return [{"trecho": valor, "porque": f"Ninguém confirmou esta linha do plano. De onde veio: {previsto.get('origem') or 'sugestão do sistema'}"}]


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
