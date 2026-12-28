"""A conferência entre os documentos da mesma compra (o estudo, o termo e o edital), feita pelo programa e não pelo modelo: valor, quantidade, prazo, local, quem pode disputar e subcontratação.

Entrada: a compra (contato/compra_em_andamento.py), com o valor preliminar do estudo (compra["preliminar"]) e a pesquisa de preços do termo (compra["precos"]), e as partes escritas.
Processamento: cada assunto tem um certo só, que sai do pedido, da pesquisa ou da lei, e cada frase que fala dele é comparada com esse certo.
Saída: uma lista de Divergencia. A que tem `certo` o programa troca na hora (consertar). A que não tem segura o documento, com o aviso, até alguém acertar.
Quem usa: contato/redator_fim.py, no estudo e no termo, e contato/edital.py, no edital. Como se prova: tests/test_entre_documentos.py.
O caso: em 27/12/2026 as 16 compras da prova saíram com um valor no estudo e outro no termo (fraldas, R$ 114.720,00 e R$ 251.400,00), e o edital das fraldas dava cota de 25% num item que o termo
deixava só para microempresa."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from contato import regras_do_edital, regras_por_tipo
from contato.redator_conferencia import simples
from contato.redator_leitura import _em_frases

UM_CENTAVO = 0.0051
_VALOR = re.compile(r"\bvalor (?:total |global |estimado |preliminar |previsto )*(?:da contratacao |da compra |desta contratacao )?(?:estimad\w+ |e |de |sera |fica |em )*r\$ ?(\d[\d.]*,\d\d)")
_PRAZO = re.compile(r"\b(?:entreg\w+|fornec\w+)\b[^.;|]{0,70}?\b(\d{1,3}) (?:\([^)]*\) )?(dias corridos|dias uteis|dias)\b[^.;|]{0,40}\bordem de (?:fornecimento|servico)")
_OUTRO_PRAZO = re.compile(r"\b(?:troca|troc\w+|substitu\w+|amostra|recus\w+|recebimento|garantia|repar\w+|pagamento|nota fiscal|laudo|vistoria|antecedencia|inici\w+)\b")
_REGIMES = (("cota", re.compile(r"\bcota (?:reservada )?de 25|\b25 ?%[^.;]{0,60}\breservad|\breservad\w+[^.;]{0,120}\b25 ?%")),
            ("exclusivo", re.compile(r"\b(?:e|sao|sera|serao|participacao) (?:so|somente|exclusiv\w+)\b[^.;]{0,60}\b(?:microempresa|micro)|\bsomente poderao participar\b[^.;]{0,60}\bmicroempresa|\bparticipacao (?:e |sera )?exclusiva")),
            ("ampla", re.compile(r"\bampla participacao\b|\bparticipacao (?:e|sera|fica) (?:ampla|aberta)")))
_ITENS = re.compile(r"\bite(?:m|ns) (\d+(?:(?:, | e )\d+)*)")
_NOMES = {"cota": "com cota de 25% para microempresa", "exclusivo": "só para microempresa", "ampla": "de ampla participação"}


@dataclass(frozen=True)
class Divergencia:
    assunto: str            # valor, quantidade, prazo, local, quem disputa ou subcontratação
    parte: str              # o título da parte
    trecho: str             # a frase, como está. Vazia quando o que falta é a frase
    porque: str
    certo: str = ""         # a frase que entra no lugar. Vazia quando só uma pessoa resolve


def _reais(v: Any) -> str:
    return regras_do_edital.preco(float(v))


def _dia(iso: str) -> str:
    return date.fromisoformat(str(iso)[:10]).strftime("%d/%m/%Y")


def _dos_itens(compra: Mapping[str, Any], de: str) -> list[Mapping[str, Any]]:
    """Os itens do valor preliminar ("preliminar") ou da pesquisa ("precos"), na ordem do pedido. Vazio quando não há um para cada item."""
    itens = (compra.get(de) or {}).get("itens") or []
    return list(itens) if len(itens) == len(compra.get("itens") or []) else []


def teto(compra: Mapping[str, Any], n: int) -> float | None:
    """O maior preço que a pesquisa achou para o item (o primeiro é 0). A pesquisa do termo vale antes, e a consulta do estudo vale quando ela não guardou a faixa."""
    for de in ("precos", "preliminar"):
        itens = _dos_itens(compra, de)
        if itens and itens[n].get("maior"):
            return float(itens[n]["maior"])
    return None


def acima_da_pesquisa(compra: Mapping[str, Any]) -> list[tuple[int, float, float]]:
    """(item, preço, o maior que a pesquisa achou), de cada item que passa dele. Nenhum documento sustenta esse preço."""
    saem = []
    for n, p in enumerate(_dos_itens(compra, "precos")):
        maior = teto(compra, n)
        if maior is not None and p.get("unitario") and float(p["unitario"]) > maior + UM_CENTAVO:
            saem.append((n + 1, float(p["unitario"]), maior))
    return saem


def com_o_teto(compra: Mapping[str, Any]) -> Mapping[str, Any]:
    """A compra com o preço que a pesquisa sustenta: o que passa do maior preço achado baixa até ele, e as contas do item e do total acompanham."""
    passam = {n - 1: maior for n, _, maior in acima_da_pesquisa(compra)}
    if not passam:
        return compra
    itens = [{**p, "unitario": round(passam[n], 2), "total": round(round(passam[n], 2) * float(i["quantidade"]), 2)} if n in passam else dict(p)
             for n, (i, p) in enumerate(zip(compra["itens"], _dos_itens(compra, "precos"), strict=True))]
    return {**compra, "precos": {**compra["precos"], "itens": itens, "total": round(sum(float(i["total"] or 0) for i in itens), 2)}}


def _origem(x: Mapping[str, Any]) -> str:
    """De onde o preço saiu: quantos preços, a faixa e as datas. Vazia quando a pesquisa não guardou."""
    if x.get("do_estudo"):          # o valor lido da tabela do estudo aprovado: ela diz quantos preços, e não a faixa
        return f"o meio de {x['precos']} preços" if x.get("precos") else "sem preço público na consulta"
    if not x.get("precos") or not x.get("maior"):
        return ""
    datas = f", de {_dia(x['de'])} a {_dia(x['ate'])}" if x.get("de") and x.get("ate") else ""
    return f"o meio de {x['precos']} preços, de {_reais(x['menor'])} a {_reais(x['maior'])}{datas}"


def frase_do_valor(compra: Mapping[str, Any]) -> str:
    """A frase que o termo traz quando o valor dele não é o do estudo: a diferença e a origem de cada um, item por item. Vazia quando os dois são iguais, ou quando o estudo não consultou preço."""
    antes, agora = compra.get("preliminar") or {}, compra.get("precos") or {}
    if not antes or not agora.get("total"):
        return ""
    a, b = _dos_itens(compra, "preliminar"), _dos_itens(compra, "precos")
    if antes.get("total") and abs(float(antes["total"]) - float(agora["total"])) < UM_CENTAVO:
        return ""
    if not antes.get("total"):
        saem = [f"O estudo técnico saiu sem o valor total, porque a consulta de {_dia(antes['feita_em'])} não achou três preços públicos que servissem para todos os itens. O valor deste termo é o primeiro da contratação."]
    else:
        de, para = float(antes["total"]), float(agora["total"])
        saem = [f"O estudo técnico trouxe o valor preliminar de {regras_do_edital.reais(de)}, e a pesquisa de preços fechou em {regras_do_edital.reais(para)}, {abs(para - de) / de * 100:.0f}% {'a mais' if para > de else 'a menos'}."]
    for n, (x, y) in enumerate(zip(a, b, strict=True), start=1):
        if y.get("unitario") and (not x.get("unitario") or abs(float(x["unitario"]) - float(y["unitario"])) >= UM_CENTAVO):
            veio = f"de {_reais(x['unitario'])} no estudo ({_origem(x)}) " if x.get("unitario") else ""
            fim = _origem(y) or "sem a origem registrada na pesquisa"
            saem.append(f"No item {n}, o preço {'passou ' + veio + 'para' if veio else 'é de'} {_reais(y['unitario'])} na pesquisa ({fim}).")
    return " ".join(saem)


def sem_origem(compra: Mapping[str, Any]) -> list[int]:
    """Os itens em que o termo muda o preço do estudo e a pesquisa não guardou de onde o novo saiu."""
    pares = zip(_dos_itens(compra, "preliminar"), _dos_itens(compra, "precos"), strict=False)
    return [n for n, (x, y) in enumerate(pares, start=1) if y.get("unitario") and not _origem(y) and abs(float(x.get("unitario") or 0) - float(y["unitario"])) >= UM_CENTAVO]


def regimes(compra: Mapping[str, Any], natureza: str) -> dict[str, str]:
    """{item: exclusivo, cota ou ampla}, pelo valor da pesquisa, ou pelo do estudo enquanto ela não existe. O item sem valor não entra."""
    precos = _dos_itens(compra, "precos") or _dos_itens(compra, "preliminar")
    if not precos:
        return {}
    tipo = regras_por_tipo.MATERIAL if regras_por_tipo.tipo_da_compra(compra, natureza) == regras_por_tipo.MATERIAL else regras_por_tipo.SERVICO
    conta = regras_do_edital.participacao([{"total": p.get("total"), "quantidade": i["quantidade"]} for i, p in zip(compra["itens"], precos, strict=True)], tipo, regras_por_tipo.data_do_documento(compra))
    return {p.numero: p.regime for p in conta if p.regime != "sem_valor"}


def regimes_ditos(frase: str, todos: Sequence[str]) -> dict[str, str]:
    """O que a frase diz de quem pode disputar, por item. A que não diz o item vale para todos."""
    s = simples(frase)
    if re.search(r"^o restante\b|\bsai do valor\b|\bconforme o valor\b|\bquando\b|\bse (?:o valor|a pesquisa)\b", s):
        return {}
    qual = next((nome for nome, padrao in _REGIMES if padrao.search(s)), "")
    if not qual:
        return {}
    itens = [n for m in _ITENS.finditer(s) for n in re.findall(r"\d+", m.group(1)) if n in todos]
    return dict.fromkeys(itens or todos, qual)


def _frases(partes: Sequence[Any]) -> list[tuple[Any, str]]:
    return [(p, linha[a:b].strip()) for p in partes for linha in p.texto.split("\n") if linha.strip() for a, b in _em_frases(linha, 0)]


def conferir(tipo: str, compra: Mapping[str, Any], partes: Sequence[Any], natureza: str, participacao: str = "") -> list[Divergencia]:
    """O estudo ou o termo contra o pedido, a pesquisa e a lei. Como os dois passam pela mesma conta, um não diz o contrário do outro. `participacao` é a frase da regra, já escrita."""
    termo, saem = tipo == "termo_de_referencia", []
    do_valor = next((p.titulo for p in partes if p.chave == "valor_estimado"), partes[-1].titulo if partes else "")
    if termo:
        saem += [Divergencia("valor", do_valor, "", f"o preço do item {n} é {_reais(v)}, e o maior que a pesquisa achou é {_reais(m)}") for n, v, m in acima_da_pesquisa(compra)]
        saem += [Divergencia("valor", do_valor, "", f"o preço do item {n} não é o do estudo, e a pesquisa não guardou de onde ele saiu") for n in sem_origem(compra)]
    de = compra.get("precos" if termo else "preliminar") or {}
    valem = {f"{float(v):.2f}" for v in ((compra.get("preliminar") or {}).get("total"), (compra.get("precos") or {}).get("total"), *(i.get("total") for i in de.get("itens") or [])) if v}
    pedido = re.search(r"\b(\d{1,3}) (?:\([^)]*\) )?(dias corridos|dias uteis|dias)\b", simples(str((compra.get("entrega") or {}).get("prazo") or "")))
    certos, unidades = regimes(compra, natureza), {simples(str(i.get("unidade") or "unidade")).rstrip("s") for i in compra["itens"]}
    quantos = {float(i["quantidade"]) for i in compra["itens"]}
    for p, f in _frases(partes):
        s = simples(f)
        if de.get("total") and (m := _VALOR.search(s)) and f"{float(m.group(1).replace('.', '').replace(',', '.')):.2f}" not in valem:
            saem.append(Divergencia("valor", p.titulo, f, f"o valor da contratação é {regras_do_edital.reais(float(de['total']))}", f.replace(re.search(r"R\$\s?" + re.escape(m.group(1)), f).group(0), regras_do_edital.reais(float(de["total"])))))  # type: ignore[union-attr]
        if pedido and (m := _PRAZO.search(s)) and not _OUTRO_PRAZO.search(s) and (m.group(1) != pedido.group(1) or (m.group(2) != pedido.group(2) and "dias" not in (m.group(2), pedido.group(2)))):
            novo = re.sub(rf"\b{m.group(1)}\b(\s*\([^)]*\))?\s+dias(?: corridos| úteis)?", f"{pedido.group(1)} {pedido.group(2).replace('uteis', 'úteis')}", f, count=1)
            saem.append(Divergencia("prazo", p.titulo, f, f"o pedido diz {pedido.group(1)} {pedido.group(2).replace('uteis', 'úteis')}", novo if novo != f else ""))
        if len(quantos) == 1 and (m := re.search(r"\bquantidade (?:total|solicitada|pedida|estimada|contratada)[^.;|]{0,30}?\b(\d[\d.]*) (\w+)", s)) and m.group(2).rstrip("s") in unidades and float(m.group(1).replace(".", "")) not in quantos:
            q = next(iter(quantos))
            saem.append(Divergencia("quantidade", p.titulo, f, f"o pedido é de {q:g}", f.replace(m.group(1), f"{q:,.0f}".replace(",", "."), 1)))
        ditos = regimes_ditos(f, list(certos)) if certos else {}
        if errados := {n: r for n, r in ditos.items() if certos[n] != r}:
            n = next(iter(errados))
            saem.append(Divergencia("quem disputa", p.titulo, f, f"o item {n} é {_NOMES[certos[n]]}, pelo valor dele, e a frase diz que é {_NOMES[errados[n]]}", participacao))
    local = str((compra.get("entrega") or {}).get("local") or "").strip(" .")
    corrido, nomes = simples(" ".join(p.texto for p in partes)), [x for x in re.findall(r"[a-z]{5,}", simples(local))]
    if partes and nomes and sum(x in corrido for x in nomes) < len(nomes) * 0.6:
        onde = next((p for c in ("local_e_condicoes_de_entrega", "execucao", "requisitos", "solucao", "objeto") for p in partes if p.chave == c), partes[0])
        saem.append(Divergencia("local", onde.titulo, "", f"o pedido manda entregar em {local}, e o documento não diz", f"O local da entrega é este: {local}."))
    return saem


def consertar(partes: Sequence[Any], achadas: Sequence[Divergencia]) -> list[Divergencia]:
    """Põe o certo no lugar, com o registro ao lado, e devolve o que só uma pessoa resolve. A frase da regra entra uma vez na parte, mesmo quando duas frases erravam."""
    sobra, por_titulo = [], {p.titulo: p for p in reversed(partes)}
    for d in achadas:
        p = por_titulo.get(d.parte)
        if p is None or not d.certo or (d.trecho and d.trecho not in p.texto):
            sobra.append(d)
            continue
        novo = "" if d.certo in p.texto and d.trecho else d.certo
        p.texto = re.sub(r"[ \t]{2,}", " ", p.texto.replace(d.trecho, novo)) if d.trecho else f"{p.texto}\n\n{d.certo}"
        p.avisos.append({"trecho": d.trecho or d.certo, "porque": f"O sistema acertou {d.assunto} entre os documentos da compra: {d.porque}."})
    return sobra


def no_edital(acima: Sequence[tuple[int, float, float]], conta: Sequence[Any], termo: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """O edital contra o termo, no que a conferência dos três textos (contato/edital_conferencia.py) não olha: o preço que a pesquisa sustenta e quem disputa cada item."""
    sai = [{"o_que": f"o preço do item {n}", "termo": f"{_reais(v)}", "pedido": f"{_reais(m)} é o maior preço que a pesquisa achou, e o edital não aceita mais do que isso"} for n, v, m in acima]
    certos = {p.numero: p.regime for p in conta if p.regime != "sem_valor"}
    ditos: dict[str, str] = {}
    for p in termo:
        for linha in str(p.get("texto") or "").split("\n"):
            for a, b in _em_frases(linha, 0) if linha.strip() else []:
                ditos = {**regimes_ditos(linha[a:b], list(certos)), **ditos}
    return sai + [{"o_que": f"quem disputa o item {n}", "termo": _NOMES[ditos[n]], "edital": _NOMES[r]} for n, r in certos.items() if n in ditos and ditos[n] != r]


def segurar(partes: Sequence[Any], sobra: Sequence[Divergencia]) -> None:
    """O que o programa não resolve vira um campo no fim da parte, como no edital. O campo segura o envio até alguém acertar, e o aviso diz o quê."""
    por_titulo = {p.titulo: p for p in reversed(partes)}
    for d in sobra:
        p, porque = por_titulo.get(d.parte, partes[-1]), re.sub(r"[][]", "", d.porque)
        p.texto += f"\n\n[FALTA: acertar {d.assunto}, porque {porque}]"
        p.avisos.append({"trecho": d.trecho or f"acertar {d.assunto}", "porque": f"Confira: junte ao processo o acerto. {porque[:1].upper()}{porque[1:]}."})
