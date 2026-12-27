"""O que o programa sabe sozinho sobre as perguntas de uma compra: a conta da quantidade, o número de entregas, o que cada tipo de compra tem de dizer e a lista que serve à próxima compra igual.

Para que serve: o sistema pergunta à secretaria só o que ninguém mais sabe. Quantos cães comem a ração, quantos dias dura a medição em cada escola e o que acontece com o posto no recesso são fatos
dela, e sem eles a empresa não dá preço (as causas da leitura de 27/12/2026).
Entrada: a compra e a lista que o modelo devolveu uma vez para este tipo de compra (contato/medidas_do_preco.py).
O que acontece:
1- `do_programa` faz a conta da quantidade ao contrário (2.400 kg por ano, a 300 g por dia, são 22 cães), divide a entrega quando o produto vence antes de acabar e põe o assunto obrigatório que o
   modelo esqueceu;
2- `preencher` responde sozinho o que o pedido, o Catálogo ou a linha do plano já dizem, com a origem;
3- `para_guardar` e `reaproveitar` levam a lista de uma compra para a seguinte do mesmo tipo, sem chamar o modelo (Decisão 327). Vão as perguntas e o que outros órgãos publicaram. A resposta da
   secretaria, a conta e as entregas ficam na compra delas. A lista vence em VALE_DIAS ou quando a instrução do modelo muda.
Saída: as medidas prontas para a página "Complete o pedido", e `na_compra` e `contas`, que levam a resposta ao documento.
Quem usa: contato/medidas_do_preco.py, contato/pesquisa_do_objeto.py, contato/complemento_do_pedido.py e contato/redator.py.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import valor_preliminar
from contato.redator_conferencia import simples

VALE_DIAS = 90                # a lista guardada de um tipo de compra vale por este tempo, porque entram compras novas no portal todo dia
MESMO_TIPO = 0.66             # quanto das palavras das duas compras é igual, para a lista de uma servir à outra
ENTREGAS = (1, 2, 4, 6, 12)
_A_CADA = {2: "uma a cada 6 meses", 4: "uma a cada 3 meses", 6: "uma a cada 2 meses", 12: "uma por mês"}
CONTA, NUMERO_DE_ENTREGAS = "conta_da_quantidade", "numero_de_entregas"
FORA_DO_QUADRO = (CONTA, NUMERO_DE_ENTREGAS)          # são fatos da compra, e a tabela das exigências ao fornecedor não os repete
_VAZIAS = frozenset(["para", "com", "por", "dos", "das", "uma", "sem", "nas", "nos", "aos", "pelo", "pela", "servico", "servicos", "aquisicao", "compra", "fornecimento", "contratacao", "empresa", "especializada",
                     "municipal", "municipais", "preventiva", "corretiva", "troca", "pecas", "tipo", "tamanho", "unidade", "cada", "horas", "semanais", "mensal", "anual"])
_LUGARES = {"escola": "escola", "unidade de saude": "unidade", "predio": "prédio", "praca": "praça", "sala": "sala", "creche": "creche"}
# (o que o pedido tem de dizer, sem acento, o assunto, o nome, a pergunta, por que muda o preço, a sugestão). Entra quando a lista do modelo não tem nada daquele assunto
_OBRIGATORIAS = (
    (r"\binscrit|corrida de rua|caminhada|maratona", "conteudo", "kit de cada inscrito", "O que vem no kit de cada inscrito?", "Cada peça do kit entra no preço por pessoa.",
     "camiseta, número de peito com chip, medalha e água na chegada"),
    (r"\bpostos?\b.*\b(?:escola|creche|cemei)|\b(?:escola|creche|cemei).*\bpostos?\b", "parada", "posto no recesso escolar", "O que acontece com os postos no recesso e nas férias das escolas?",
     "O posto parado ou mantido muda o custo de dois meses do ano.", "o posto continua, com a limpeza pesada da escola, e as férias do pessoal são marcadas nesse período"),
)


def _raiz(p: str) -> str:
    return re.sub(r"(?:oes|ais|eis|s)$", "", p)[:6]


def raizes(texto: str) -> set[str]:
    return {_raiz(p) for p in re.findall(r"[a-z]{3,}", simples(texto)) if p not in _VAZIAS}


def do_tipo(compra: Mapping[str, Any]) -> set[str]:
    """As palavras que dizem o que se compra, sem número, tamanho nem lugar."""
    return set().union(*(raizes(re.split(r",| com | para ", str(i["texto"]))[0]) for i in compra["itens"][:3]))


def _iguais(a: set[str], b: set[str]) -> float:
    return len(a.intersection(b)) / len(a.union(b)) if a and b else 0.0


def numero(v: float) -> str:
    return f"{v:,.{0 if v == int(v) else 2}f}".replace(",", "x").replace(".", ",").replace("x", ".")


def _nova(chave: str, nome: str, pergunta: str, por_que: str, sugestao: str, origem: str, *, assunto: str, peso: int = 3, fonte: str = "conta") -> dict[str, Any]:
    return {"chave": chave, "item": 1, "nome": nome, "assunto": assunto, "peso": peso, "pergunta": pergunta, "por_que": por_que, "sugestao": sugestao, "origem": origem, "fonte": fonte, "resposta": "",
            "so_dela": True, "procura": nome, "unidade": [], "opcoes": []}


def _juntos(partes: Sequence[str]) -> str:
    return " e ".join(p for p in (", ".join(partes[:-1]), partes[-1]) if p) if partes else ""


def _no_pedido(c: Mapping[str, Any], compra: Mapping[str, Any]) -> float | None:
    """Quantos deste mesmo o pedido já compra em outro item: 800 porta-iscas. O que está no pedido sempre vence a conta, e ela passa a dizer quanto cabe a cada um."""
    de = raizes(c["quem"])
    return next((float(i["quantidade"]) for n, i in enumerate(compra["itens"], start=1) if n != c["item"] and de and de <= raizes(i["texto"]) and float(i["quantidade"]) > 0), None)


def _feminino(quem: str) -> bool:
    """Quantas piscinas, quantas unidades, quantas embarcações. Na dúvida, o masculino."""
    p = (simples(quem).split() or [""])[0]
    return bool(re.search(r"(?:a|as|dades?|gens?|gem|cao|coes|sao|soes)$", p)) and not re.search(r"^(?:porta|guarda|para|lanca|salva|quebra)-|(?:istas?|[eo]mas?|mapas?|dias?)$", p)


def _quantos(c: Mapping[str, Any], compra: Mapping[str, Any]) -> float:
    if (no_pedido := _no_pedido(c, compra)) is not None:
        return no_pedido
    return float(compra["itens"][c["item"] - 1]["quantidade"]) / (c["cada_um"] * c["vezes_no_ano"])


def _boas(consumo: Sequence[Mapping[str, Any]], compra: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [c for c in consumo if 1 <= c["item"] <= len(compra["itens"]) and _quantos(c, compra) >= 1.5]


def da_quantidade(consumo: Sequence[Mapping[str, Any]], compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A conta da quantidade ao contrário: do que se pediu e do que cada um gasta sai quantos a compra atende. É uma pergunta só, com todos os itens."""
    boas = _boas(consumo, compra)
    if not boas:
        return None
    iguais = len({c["quem"] for c in boas}) < len(boas)
    def do_item(c: Mapping[str, Any], cada: float = 1) -> str:
        i = compra["itens"][c["item"] - 1]
        return valor_preliminar.com_unidade(round(float(i["quantidade"]) / cada, 2), str(i.get("unidade") or "unidade"))
    cada_um = {n: "cada uma" if _feminino(c["quem"]) else "cada um" for n, c in enumerate(boas)}
    ditos = [f"{numero(round(_quantos(c, compra)))} {c['quem']}{' no item ' + str(c['item']) if iguais else ''} "
             + (f"({c['como']} {cada_um[n]})" if (ha := _no_pedido(c, compra)) is None else f"(como está no pedido, com {do_item(c, ha)} para {cada_um[n]} no ano)") for n, c in enumerate(boas)]
    pedidos = [f"{do_item(c)} no ano" for c in boas]
    return _nova(CONTA, "conta da quantidade", f"{'Quantas' if _feminino(boas[0]['quem']) else 'Quantos'} {_juntos(list(dict.fromkeys(c['quem'] for c in boas)))} esta compra atende, e quanto {'cada uma' if set(cada_um.values()) == {'cada uma'} else 'cada um'} usa?",
                 "A quantidade pedida precisa fechar com quem usa.", _juntos(ditos), f"conta do sistema, a partir de {_juntos(pedidos)}", assunto="uso")


def das_entregas(validade: Sequence[Mapping[str, Any]], compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """O produto que vence e se gasta no ano inteiro chega em partes. Cada entrega dura até um terço da validade, para o produto ser usado longe do vencimento."""
    e = compra.get("entrega") or {}
    partes = int(((compra.get("pedido") or {}).get("entrega") or {}).get("partes") or 1)
    meses = min((v["meses"] for v in validade if v["meses"] > 0 and 1 <= v["item"] <= len(compra["itens"])), default=0)
    n = next((n for n in ENTREGAS if 12 / n <= meses / 3), 12) if meses else 1
    if n == 1 or partes > 1 or e.get("entregas"):
        return None
    return _nova(NUMERO_DE_ENTREGAS, "número de entregas", "Em quantas entregas a compra chega durante o ano?", "O frete muda com o número de entregas, e o que chega de uma vez pode vencer no depósito.",
                 f"{n} entregas, {_A_CADA[n]}", f"conta do sistema: o produto vence em uns {meses} meses, e a quantidade é para o ano inteiro", assunto="prazo", peso=2)


def do_programa(lida: Mapping[str, Any], compra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """As medidas do modelo com as que o programa faz: a conta, as entregas e o assunto obrigatório do tipo de compra."""
    todas = [dict(m) for m in lida.get("medidas") or []]
    texto = simples(" ".join([str(compra.get("titulo") or ""), *(f"{i['texto']} {i.get('unidade') or ''}" for i in compra["itens"]), str((compra.get("entrega") or {}).get("local") or "")]))
    for padrao, assunto, nome, pergunta, por_que, sugestao in _OBRIGATORIAS:
        if re.search(padrao, texto) and not any(m.get("assunto") == assunto for m in todas):
            todas.append(_nova("tipo_" + "_".join(re.findall(r"[a-z]+", simples(nome))), nome, pergunta, por_que, sugestao, "estimativa do sistema, pelo mais comum neste tipo de compra, sem documento que confirme", assunto=assunto, fonte="estimativa"))
    un = simples(str(compra["itens"][0].get("unidade") or ""))
    lugar = next((v for k, v in _LUGARES.items() if un.startswith(k)), "")
    if lugar and not any(m.get("assunto") == "medicao" and re.search(r"\bdias?\b|\bsemanas?\b|\bvisitas?\b", simples(m["pergunta"])) for m in todas):
        todas.append(_nova("tipo_dias_em_cada_lugar", f"dias de serviço em cada {lugar}", f"Quantos dias de serviço são feitos em cada {lugar}?", "A equipe e o equipamento ficam no lugar por esses dias.",
                           "5 dias úteis", "estimativa do sistema, sem compra parecida que diga", assunto="medicao", fonte="estimativa"))
    proprias = [m for m in (da_quantidade(lida.get("consumo") or [], compra), das_entregas(lida.get("validade") or [], compra)) if m]
    return [*proprias, *todas]


def preencher(medidas: Sequence[Mapping[str, Any]], compra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A medida que o pedido, o Catálogo ou o plano já dizem sai respondida, com a origem. O texto precisa ter o número com a unidade e o nome da medida por perto."""
    fontes = [(str(i.get(k) or ""), n, de) for n, i in enumerate(compra["itens"], start=1) for k, de in (("texto", "o pedido"), ("descricao", "a descrição do item no Catálogo"))]
    plano = str(((compra.get("pedido") or {}).get("linha_do_plano") or {}).get("descricao") or "")
    fontes += [(plano, n, "a linha do plano anual") for n in range(1, len(compra["itens"]) + 1)]
    saem = []
    for m in medidas:
        achado, unidades = {}, "|".join(re.escape(simples(u)) for u in m.get("unidade") or [] if len(u) > 1)
        for texto, n, de in fontes if unidades and not m["resposta"] else []:
            limpo = simples(texto)
            t = re.search(rf"\d[\d.,]*(?:\s*\([^)]*\))?\s*(?:{unidades})\w*(?:\s+(?:semanais|mensais|por \w+))?", limpo)
            if t and n == m["item"] and raizes(m["nome"]).intersection(raizes(limpo[max(0, t.start() - 60):t.end() + 40])):
                achado = {"resposta": t.group(0).strip(" ,."), "origem": de, "fonte": "pedido"}
                break
        saem.append({**m, **achado})
    return saem


def para_guardar(pesquisa: Mapping[str, Any], compra: Mapping[str, Any], versao: str, hoje: dt.date) -> dict[str, Any]:
    """A lista deste tipo de compra, sem nada que seja desta compra: a resposta, a conta com o número do pedido e as entregas ficam de fora."""
    itens = [sorted(raizes(str(i["texto"]))) for i in compra["itens"]]

    def dos(chave: str) -> list[dict[str, Any]]:
        return [{**x, "do_item": itens[x["item"] - 1]} for x in pesquisa.get(chave) or [] if 1 <= x["item"] <= len(itens)]
    fica = [{k: v for k, v in m.items() if k != "resposta"} for m in dos("medidas") if m["chave"] not in FORA_DO_QUADRO and not str(m["chave"]).startswith("tipo_") and m.get("fonte") != "pedido"]
    return {"versao": versao, "feita_em": hoje.isoformat(), "tipo": sorted(do_tipo(compra)), "simples": bool(pesquisa.get("simples")), "medidas": fica, "consumo": dos("consumo"), "validade": dos("validade")}


def reaproveitar(lista: Mapping[str, Any] | None, compra: Mapping[str, Any], versao: str, hoje: dt.date) -> dict[str, Any] | None:
    """A lista guardada, posta nos itens desta compra. None quando ela é de outro tipo, venceu ou foi feita com outra instrução."""
    if not lista or lista.get("versao") != versao or (hoje - dt.date.fromisoformat(lista["feita_em"])).days > VALE_DIAS or _iguais(set(lista["tipo"]), do_tipo(compra)) < MESMO_TIPO:
        return None
    itens = [raizes(str(i["texto"])) for i in compra["itens"]]

    def no_item(x: Mapping[str, Any]) -> int:
        notas = [_iguais(set(x["do_item"]), i) for i in itens]
        return notas.index(max(notas)) + 1 if max(notas) >= 0.5 else 0
    saem: dict[str, Any] = {"simples": lista["simples"]}
    for chave in ("medidas", "consumo", "validade"):
        saem[chave] = [{**{k: v for k, v in x.items() if k != "do_item"}, "item": n, **({"resposta": ""} if chave == "medidas" else {})} for x in lista[chave] if (n := no_item(x))]
    return saem


def _resposta(compra: Mapping[str, Any], chave: str) -> str:
    return next((m["resposta"] for m in (compra.get("objeto") or {}).get("medidas") or [] if m.get("chave") == chave), "")


def na_compra(compra: Mapping[str, Any]) -> dict[str, Any]:
    """A compra que o redator recebe, com as entregas que a secretaria confirmou no lugar da entrega única."""
    entregas, e = _resposta(compra, NUMERO_DE_ENTREGAS), compra.get("entrega") or {}
    return {**compra, "entrega": {**e, "entregas": entregas}} if entregas and not e.get("entregas") else dict(compra)


def contas(compra: Mapping[str, Any], do_pedido: Sequence[str]) -> list[str]:
    """As linhas da conta, com a da secretaria no lugar da média por mês. O número que ela mudou entra na multiplicação, e a conta que não fecha diz de quanto é a diferença."""
    dita, saem = _resposta(compra, CONTA), {}
    if not dita:
        return list(do_pedido)

    def valor(texto: str) -> float:
        achado = re.search(r"\d+(?:,\d+)?", texto)
        return float(achado.group(0).replace(",", ".")) if achado else 0.0
    boas, ditas = _boas(compra["objeto"].get("consumo") or [], compra), re.findall(r"(\d[\d.]*)\s+[^()\d]+(?:\d[^()]*)?\(([^)]*)\)", dita)
    for c, (quantos, gasto) in zip(boas, ditas, strict=False) if len(boas) == len(ditas) else ():
        if not valor(c["como"]) or not valor(gasto):
            continue
        i, n = compra["itens"][c["item"] - 1], float(quantos.replace(".", ""))
        total, q = n * c["cada_um"] * valor(gasto) / valor(c["como"]) * c["vezes_no_ano"], float(i["quantidade"])
        vezes = "nos 365 dias do ano" if c["vezes_no_ano"] == 365 else f"{numero(c['vezes_no_ano'])} vezes no ano"
        fecho = f"O pedido é de {numero(q)}" + ("" if abs(total - q) <= 0.2 * q else f", e a diferença de {numero(abs(round(total - q)))} precisa ser explicada")
        saem[c["item"]] = f"Conta do item {c['item']}, dita pela secretaria: {numero(n)} {c['quem']}, {c['como'] if valor(gasto) == valor(c['como']) else gasto.strip()}, {vezes}, são {numero(round(total))} {i.get('unidade') or 'unidades'}. {fecho}."
    if not saem:
        return [f"Conta da quantidade, dita pela secretaria: {dita.rstrip('.')}.", *do_pedido]
    return [next((saem.pop(n) for n in list(saem) if linha.startswith(f"Conta do item {n}:")), linha) for linha in do_pedido] + list(saem.values())
