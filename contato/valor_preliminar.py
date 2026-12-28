"""O valor estimado preliminar e a conta das quantidades, que o estudo técnico tem de trazer (Lei 14.133/2021, art. 18, § 1º, IV e VI, e § 2º).

Entrada: a compra e o banco dos preços pagos (contato/busca_de_precos.py), ou a pesquisa de preços já fechada (compra["precos"]).
O que acontece: cada item vai à busca de preços, e o valor dele é o preço do meio dos que valem. A conta das quantidades sai do que o pedido já diz: por mês, por dia e por local.
Saída: `estimar` devolve o que se guarda em compra["preliminar"] num ensaio no Mac. Na nuvem quem o entrega é pesquisa_de_precos.preliminar, com a mesma conta da página dos preços.
`texto`, `quadro` e `origem` escrevem a parte do valor sem passar pelo modelo, e `contas` traz a conta de cada item.
Quem usa: contato/redator.py, e contato/documentos_do_processo.py quando o preço chega depois de o estudo pronto. O item sem três preços que valem sai sem valor, com o motivo ou com a faixa das
compras parecidas (`perto`), e o total só aparece quando todos os itens têm preço. Sem o total entra o previsto na linha do plano anual, dito como previsão, e sem o plano a parte só diz de onde o valor virá.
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
TRES_EMPRESAS = "dos orçamentos pedidos a pelo menos três empresas, na pesquisa de preços do art. 23 da Lei 14.133/2021 e do Decreto municipal 826/2023"
_OUTRA_UNIDADE = "A unidade é outra"             # o começo do motivo com que a busca de preços separa a compra parecida que mede de outro jeito


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")


def numero(v: float, casas: int = 1) -> str:
    return f"{v:,.{0 if v == int(v) else casas}f}".replace(",", "x").replace(".", ",").replace("x", ".")


def _so_a_grandeza(item: Mapping[str, Any], compra: Mapping[str, Any]) -> bool:
    """O preço de outro órgão não serve de conta quando ele depende do tamanho do serviço: o mês de manutenção de 95 cadeiras não é o de 3, e o posto pode ser por mês ou por ano."""
    un, dito = simples(str(item.get("unidade") or "")), simples(f"{item['texto']} {(compra.get('entrega') or {}).get('motivo') or ''} {compra.get('titulo') or ''}")
    return un.startswith("posto") or (un.startswith("mes") and any(int(n) >= 2 for n in re.findall(r"\b(?:as|os) (\d{1,4}) [a-z]{4,}", dito)))


def perto(achados: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """{"perto": a faixa das compras parecidas do item que ficou sem preço}: as do mesmo item, que não chegam a três, e as que medem de outro jeito. Vazio sem nenhuma."""
    sao = [p for p in achados if p["usa"] or str(p.get("motivo") or "").startswith(_OUTRA_UNIDADE)]
    if not sao:
        return {}
    dias, precos = sorted(str(p["dia"])[:10] for p in sao), sorted(float(p["preco"]) for p in sao)
    return {"perto": {"compras": len({str(p.get("compra") or n) for n, p in enumerate(sao)}), "menor": precos[0], "maior": precos[-1], "de": dias[0], "ate": dias[-1]}}


def estimar(con: Any, compra: Mapping[str, Any], hoje: dt.date) -> dict[str, Any]:
    """O preço de cada item pelas compras públicas concluídas, com a lista de onde ele saiu. Sem três preços que valem, `perto` traz a faixa das compras parecidas."""
    itens = []
    for i in compra["itens"]:
        quantos = float(i["quantidade"])
        achados = busca.achar(con, i.get("descricao") or i["texto"], i.get("unidade"), hoje, quantos)
        valem = [p for p in achados if p["usa"]]
        meio = busca.meio([p["vale"] for p in valem]) if len(valem) >= busca.MINIMO and not _so_a_grandeza(i, compra) else None
        itens.append({"unitario": round(meio, 2) if meio else None, "total": round(round(meio, 2) * quantos, 2) if meio else None, "precos": len(valem), "menor": min((p["vale"] for p in valem), default=None),
                      "maior": max((p["vale"] for p in valem), default=None), "de": min((p["dia"] for p in valem), default=hoje).isoformat(), "ate": max((p["dia"] for p in valem), default=hoje).isoformat(),
                      "compras": [str(p.get("compra") or "") for p in valem][:11],
                      **({} if meio else perto(achados))})
    return {"feita_em": hoje.isoformat(), "itens": itens, "total": round(sum(i["total"] for i in itens), 2) if all(i["total"] for i in itens) else None}


def _dia(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def _quando(de: str, ate: str) -> str:
    return f"em {_dia(ate)}" if de == ate else f"entre {_dia(de)} e {_dia(ate)}"


def com_unidade(q: float, unidade: str) -> str:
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


def _juntos(partes: Sequence[str]) -> str:
    return " e ".join(p for p in (", ".join(partes[:-1]), partes[-1]) if p)


def _do_item(n: int, i: Mapping[str, Any], x: Mapping[str, Any]) -> str:
    """A conta de um item, com a origem do preço. O que ainda não tem preço diz por quê."""
    if not x["unitario"]:
        motivo, achou = str(x.get("motivo") or "").strip().rstrip("."), x["precos"]
        if faixa := _parecidas(x):
            um = x["perto"]["compras"] == 1
            if achou:
                return (f"Item {n}, {i['texto']}: a consulta achou {faixa}. Só {achou} {'é' if achou == 1 else 'são'} do mesmo item na mesma unidade, e o valor pede três. A faixa serve de ordem de grandeza, "
                        "e não de preço deste item.")
            return (f"Item {n}, {i['texto']}: a consulta achou {faixa}. {'Ela tem' if um else 'Elas têm'} outra unidade ou outro tamanho, e por isso {'serve' if um else 'servem'} "
                    f"de ordem de grandeza, e não de preço deste item.{f' {motivo}.' if motivo and 'preço comparável' not in motivo else ''}")
        if motivo:
            return f"Item {n}, {i['texto']}: {'' if 'preço comparável' in motivo else 'não há preço público que sirva de comparação. '}{motivo}."
        return f"Item {n}, {i['texto']}: a busca nas compras públicas " + (f"achou só {achou} {'preço' if achou == 1 else 'preços'} do mesmo item, e o valor pede três." if achou else
                                                                          "não achou compra pública concluída deste objeto na mesma unidade.")
    publicos, respostas, um = x.get("publicos", x["precos"]), x.get("respostas", 0), regras_do_edital.preco(x["unitario"])
    vieram = [*([f"{publicos} {'preço' if publicos == 1 else 'preços'} de compras públicas concluídas"] if publicos else []),
              *([f"{respostas} {'resposta' if respostas == 1 else 'respostas'} de empresas"] if respostas else [])]
    return (f"Item {n}, {i['texto']}: {_juntos(vieram)}, entre {_dia(x['de'])} e {_dia(x['ate'])}, de {regras_do_edital.preco(x['menor'])} a {regras_do_edital.preco(x['maior'])}. O preço do meio é "
            f"{um}. A conta é {numero(float(i['quantidade']), 2)} vezes {um}, igual a {reais(x['total'])}.")


def texto(compra: Mapping[str, Any]) -> str:
    """A parte do valor no estudo. Com o preço de todos os itens, ela traz o total. Sem ele, traz o previsto no plano anual, dito como previsão, e diz que o valor sai dos orçamentos de três empresas.
    Sem plano também, ela só diz de onde o valor virá: nenhum número é inventado. É sempre o programa que escreve esta parte, também quando ninguém pesquisou os preços."""
    p = compra.get("preliminar") or {"total": None, "itens": []}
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
    saem += [_do_item(n, i, x) for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True) if p["itens"] else (), start=1)]
    if len(tem) < len(p["itens"]) or not tem:
        saem.append(f"O valor {'dos itens sem preço' if tem else 'desta contratação'} sai {TRES_EMPRESAS}. Os orçamentos e o valor fechado ficam nessa pesquisa, que entra no processo antes do termo de referência.")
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


def quadro(compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A tabela do valor. Sem preço nenhum não há tabela."""
    p = compra.get("preliminar") or {}
    if not any(x["unitario"] for x in p.get("itens") or []):
        return None
    linhas = [[str(n), numero(float(i["quantidade"]), 2), regras_do_edital.preco(x["unitario"]) if x["unitario"] else A_COTAR, reais(x["total"]) if x["total"] else A_COTAR, str(x["precos"])]
              for n, (i, x) in enumerate(zip(compra["itens"], p["itens"], strict=True), start=1)]
    if len(linhas) > 1:
        linhas.append(["Total", "", "", reais(p["total"]) if p["total"] else A_COTAR, ""])
    return {"titulo": QUADRO, "cabeca": ["Item", "Quantidade", "Preço unitário", "Total", "Preços comparados"], "linhas": linhas}


def lido_do_estudo(partes: Sequence[Mapping[str, Any]], itens: Sequence[Any]) -> dict[str, Any] | None:
    """O valor que o estudo já escrito traz na tabela dele, no formato do preliminar. O termo usa este, e não o de hoje: a pesquisa de preços andou depois do estudo, e a frase que explica a diferença
    (contato/entre_documentos.frase_do_valor) compara o que o estudo disse com o que ela fechou. Nada, quando o estudo não tem tabela ou o pedido mudou de itens."""
    parte: Mapping[str, Any] = next((p for p in partes if p.get("chave") == "valor_estimado"), {})
    tabela = next((q for q in parte.get("quadros") or [] if q.get("titulo") == QUADRO), None)
    linhas = [x for x in tabela["linhas"] if str(x[0]).isdigit()] if tabela else []
    if not linhas or len(linhas) != len(itens):
        return None
    em_reais = lambda t: float(re.sub(r"[^\d,]", "", str(t)).replace(",", ".")) if re.search(r"\d", str(t)) else None  # noqa: E731
    lidos = [{"unitario": em_reais(x[2]), "total": em_reais(x[3]), "precos": int(x[4]) if str(x[4]).isdigit() else 0, "do_estudo": True} for x in linhas]
    return {"total": round(sum(x["total"] for x in lidos), 2) if all(x["total"] for x in lidos) else None, "itens": lidos, "feita_em": str(parte.get("gravada_em") or dt.date.today().isoformat())}


def origem(compra: Mapping[str, Any]) -> list[dict[str, str]]:
    """De onde veio o valor, em palavras de servidor, para a página. A linha do plano que ninguém confirmou é aviso de quem elabora, e o resto vai para o bloco fechado."""
    p, previsto = compra.get("preliminar") or {}, regras_por_tipo.previsto_no_plano(compra)
    if p.get("total"):
        n = sum(x["precos"] for x in p["itens"])
        return [{"trecho": reais(p["total"]), "porque": f"De onde veio: a soma dos itens, cada um pelo preço do meio de compras do mesmo produto. Foram {n} preços comparados, e a lista está na pesquisa de preços."}]
    if not previsto:
        return []
    valor = reais(float(previsto["valor"]))
    if previsto.get("confirmado"):
        return [{"trecho": valor, "porque": f"De onde veio: a linha {previsto['numero']} do plano anual de {previsto['ano']}, que a secretaria confirmou."}]
    return [{"trecho": valor, "porque": f"Ninguém confirmou esta linha do plano. De onde veio: {previsto.get('origem') or 'sugestão do sistema'}"}]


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
            conta = f"{com_unidade(q, u)} para 12 meses são {numero(q / 12)} por mês e {numero(q / 365)} por dia. O consumo do ano fecha com a quantidade pedida quando o uso diário é esse"
        elif not servico and un.startswith("unid") and q >= 2000:         # fralda, caneta, luva: o que se gasta. O que dura (colete, porta-isca) não se divide por mês
            conta = f"{com_unidade(q, u)} para 12 meses são {numero(q / 12, 0)} por mês e {numero(q / 365, 0)} por dia. O consumo do ano fecha com a quantidade pedida quando o uso diário é esse"
        elif servico and q > meses and not un.startswith(("serv", "evento")):
            conta = f"{com_unidade(q, u)} em {meses} meses são {numero(q / meses)} por mês em média"
        elif q == 1:
            conta = f"{com_unidade(q, u)}, contratado de uma vez só"
        else:
            conta = f"{com_unidade(q, u)}, a quantidade que a secretaria informou no pedido" + (f", para {motivo}" if motivo else "")
        saem.append(f"Conta do item {n}: {conta}.")
    return saem
