"""O que completa o pedido para os documentos saírem prontos: a entrega, os tamanhos, a linha do plano anual e a dotação (27/12/2026).

Entrada: o pedido já aberto (a secretaria e os itens), as compras antigas de Contagem (passado_da_compra), o plano anual de contratações e a lei do orçamento.
Processamento: cada assunto já nasce com a melhor sugestão e com a frase que diz de onde ela saiu. A entrega e a dotação saem das compras antigas da mesma secretaria, e pesa
mais a que compra coisa parecida e a mais nova. A linha do plano sai primeiro da classe do item no Catálogo Federal, e depois o modelo lê o plano inteiro e a corrige, porque
em 6 de 15 compras medidas a linha era de outra secretaria. O modelo também escolhe entre as dotações. Ele responde só com número de linha e código que estão na lista.
Saída: uma linha por assunto em complemento_do_pedido (migração 0065), com o que foi sugerido e o que a pessoa confirmou. compra.ler a devolve em "pedido" (`do_banco`).

As operações pedido.complemento, pedido.o_modelo_disse e pedido.confirmar ficam na função do banco (contato/lambdas/compras_banco.py). Quem chama o modelo é a tela.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from contato import acesso_do_piloto, db, orcamento_da_prefeitura, plano_pdf, secretaria_do_plano
from contato.passado_das_compras import chave_da_via, mapa_dos_acentos
from contato.processo_da_compra import FORA_DO_ALCANCE

QUANTAS_OPCOES = 3
CADA_DIAS = {7: 52, 15: 24, 30: 12, 60: 6, 90: 4, 180: 2}      # em um ano, quantas entregas dá cada intervalo
MAXIMO_DE_PARTES_DA_ENTREGA, MAXIMO_DE_TAMANHOS = 60, 14
NOMES_DA_VARIACAO = ("tamanho", "cor", "modelo")
_LETRAS, _PES = {"P": 15, "M": 35, "G": 35, "GG": 15}, {"36": 5, "37": 8, "38": 12, "39": 15, "40": 18, "41": 17, "42": 13, "43": 8, "44": 4}
# o item que costuma variar: (o que varia, o nome no texto, a divisão que a tela traz para a pessoa acertar)
VARIAM = (("tamanho", re.compile(r"\b(camis|calca|colete|jaqueta|uniforme|blusa|bermuda|jaleco|agasalho|moletom|macaca|avental|vestuario|farda|capa de chuva|fralda|maio|meiao|short)"), _LETRAS),
          ("tamanho", re.compile(r"\b(bota|botina|sapato|tenis|calcado|sandalia|chinelo|coturno)"), _PES),
          ("tamanho", re.compile(r"\bluva"), {"P": 25, "M": 50, "G": 25}),
          ("cor", re.compile(r"\b(caneta|pincel atomico|marcador|tinta para|toner|cartucho)"), {"Preta": 50, "Azul": 40, "Vermelha": 10}))
JA_DIZ_O_TAMANHO = re.compile(r"\btam(anho)?\.?\s*:?\s*(pp|p|m|g|gg|xg|unico|\d{2})\b|\bn(umero|º|o)?\.?\s*(3\d|4\d)\b|\bcor\s+\w+|\b(preta|azul|branca|vermelha)\b")
SEM_PESO = frozenset("para com dos das uma por que sem sob aos nas nos registro precos futura eventual contratacao empresa especializada aquisicao fornecimento prestacao servicos "
                     "servico atender necessidades secretaria municipal contagem municipio prefeitura demanda conforme".split())
FORA_DO_PLANO = ("Esta compra não está no plano anual de contratações, e por isso precisa antes da aprovação do secretário de Planejamento (Decreto Municipal 1.316/2024, "
                 "artigos 13 e 14).")
NO_REGISTRO_DE_PRECOS = "A dotação orçamentária será indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18)."
CONFIRMAR = {"entrega": "confirmar a entrega", "variacao": "confirmar os tamanhos", "plano": "confirmar a linha do plano anual", "dotacao": "confirmar a dotação"}
NO_CONTRATO = {"entrega": "entrega", "plano": "linha_do_plano", "dotacao": "dotacao"}


class ComplementoInvalido(ValueError):
    """O que a pessoa enviou não cabe: a soma dos tamanhos não fecha, o endereço está vazio, a linha não é do plano."""


# ---------------------------------------------------------------------------------------------------------
# O que se parece com o pedido.

def palavras(texto: str) -> set[str]:
    limpas = re.findall(r"[a-z0-9]{3,}", mapa_dos_acentos(texto).lower())
    return {p[:7] for p in limpas if p not in SEM_PESO}


def semelhancas(pedido: str, textos: list[str]) -> list[float]:
    """De 0 a 1 para cada texto: quanto do pedido está nele, e a palavra rara pesa mais."""
    sacos, dele = [palavras(t) for t in textos], palavras(pedido)
    em_quantos = Counter(p for s in sacos for p in s)
    peso = {p: math.log(1 + len(sacos) / (1 + em_quantos[p])) for p in dele.union(*sacos)}
    norma = lambda s: math.sqrt(sum(peso[p] ** 2 for p in s)) or 1.0  # noqa: E731
    return [sum(peso[p] ** 2 for p in s.intersection(dele)) / (norma(s) * norma(dele)) for s in sacos]


def _anos_atras(dia: str | None, hoje: date) -> float:
    try:
        return max(0.0, (hoje - date.fromisoformat(str(dia)[:10])).days / 365)
    except ValueError:
        return 3.0


def com_peso(pedido: str, antigas: list[dict[str, Any]], hoje: date) -> list[dict[str, Any]]:
    """As compras antigas, da que mais serve à que menos serve. A parecida pesa mais, e cada ano de idade tira um quinto do peso."""
    for a, igual in zip(antigas, semelhancas(pedido, [a["objeto"] or "" for a in antigas]), strict=True):
        a["semelhanca"], a["peso"] = igual, (0.05 + igual) * 0.8 ** _anos_atras(a["publicada_em"], hoje)
    return sorted(antigas, key=lambda a: -a["peso"])


# ---------------------------------------------------------------------------------------------------------
# A sugestão de cada assunto: (valor, outras opções, origem).

def _numero(chave: str) -> str:
    """18715508000131-1-000208/2026 é a compra 208/2026."""
    achado = re.search(r"-0*(\d+)/(\d{4})$", chave)
    return f"{achado.group(1)}/{achado.group(2)}" if achado else chave


def texto_do_endereco(e: dict[str, Any]) -> str:
    cep = str(e.get("cep") or "")
    return ", ".join(p for p in (e["via"], e["numero"], f"Bairro {e['bairro']}" if e.get("bairro") else "", f"CEP {cep[:5]}-{cep[5:]}" if len(cep) == 8 else "") if p)


def sugerir_entrega(antigas: list[dict[str, Any]], todas: list[dict[str, Any]]) -> tuple[dict[str, Any], list[Any], str]:
    ruas: dict[tuple[str, str], dict[str, Any]] = {}
    for a in antigas:
        for lugar, e in enumerate(a["enderecos"]):
            r = ruas.setdefault(chave_da_via(e["via"], e["numero"]), {"nota": 0.0, "jeitos": Counter(), "compra": a["chave"], "vezes": 0})
            r["nota"] += a["peso"] / (1 + lugar)
            r["vezes"] += 1
            r["jeitos"][texto_do_endereco(e)] += 1 + bool(e.get("cep")) + bool(e.get("bairro"))
    melhores = sorted(ruas.values(), key=lambda r: -r["nota"])[:QUANTAS_OPCOES]
    ditos = [r["jeitos"].most_common(1)[0][0] for r in melhores]
    prazos, periodos = Counter(), Counter()
    da_casa = Counter((a["prazo"]["dias"], a["prazo"]["uteis"]) for a in todas if a["prazo"])
    for a in antigas:
        if a["prazo"]:
            prazos[(a["prazo"]["dias"], a["prazo"]["uteis"])] += a["peso"]
        if a["semelhanca"] >= 0.12 and a["forma"] and a["forma"]["partes"] and a["forma"]["cada_dias"]:
            periodos[a["forma"]["cada_dias"]] += a["peso"]
    dias, uteis = (prazos or da_casa or Counter({(15, True): 1})).most_common(1)[0][0]
    cada = periodos.most_common(1)[0][0] if periodos else None
    valor = {"endereco": ditos[0] if ditos else "", "partes": CADA_DIAS.get(cada, 1) if cada else 1, "cada_dias": cada, "prazo_dias": dias, "prazo_uteis": uteis}
    if not ditos:
        return valor, [], "Nenhuma compra antiga desta secretaria diz onde entregar. O prazo é o mais comum nas compras de Contagem. Escreva o endereço."
    n = melhores[0]["vezes"]
    origem = (f"O endereço veio de {n} compra{'s' if n > 1 else ''} desta secretaria, e a mais parecida com o pedido é a {_numero(melhores[0]['compra'])}. "
              + ("O número de entregas também veio delas." if cada else "Elas não dizem quantas entregas foram, e por isso a sugestão é uma só."))
    return valor, ditos[1:], origem


def dividir(quantidade: Decimal, partes: dict[str, int]) -> list[dict[str, str]]:
    """A quantidade dividida pela proporção, em números inteiros que somam a quantidade."""
    total, inteiro = sum(partes.values()), int(quantidade)
    contas = {n: inteiro * p / total for n, p in partes.items()}
    saida = {n: int(c) for n, c in contas.items()}
    for n in sorted(contas, key=lambda n: saida[n] - contas[n])[:inteiro - sum(saida.values())]:
        saida[n] += 1
    return [{"nome": n, "quantidade": str(q)} for n, q in saida.items() if q]


def sugerir_variacao(item: dict[str, Any]) -> tuple[dict[str, Any], list[Any], str] | None:
    """O item que costuma ter tamanho ou cor, com a quantidade de cada um. O que já diz o tamanho no texto não é dividido."""
    texto = mapa_dos_acentos(f"{item['texto']} {item['descricao'] or ''}").lower()
    if item["tipo"] == "servico" or item["quantidade"] != int(item["quantidade"]) or item["quantidade"] < 2 or JA_DIZ_O_TAMANHO.search(mapa_dos_acentos(item["texto"]).lower()):
        return None
    for nome, jeito, partes in VARIAM:
        if jeito.search(texto):
            return ({"nome": nome, "partes": dividir(item["quantidade"], partes)}, [],
                    f"Este tipo de item costuma ter {nome}. As compras antigas não dizem quantos de cada, e esta divisão é só um começo. Acerte pela lista de quem vai usar.")
    return None


def _nome_igual(texto: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", mapa_dos_acentos(texto or "").lower())


def _linha(l: dict[str, Any]) -> dict[str, Any]:
    return {k: l[k] for k in ("ano", "numero", "classe_codigo", "classe", "secretaria", "valor")}


def sugerir_plano(itens: list[dict[str, Any]], linhas: list[dict[str, Any]], secretaria: str) -> tuple[dict[str, Any], list[Any], str]:
    """Pela classe do item no Catálogo Federal, que é a mesma do plano, e pelas palavras. A linha da secretaria que pede vem na frente. É a resposta na hora: o modelo a corrige."""
    classes = {_nome_igual(i.get(c)) for i in itens for c in ("classe_nome", "grupo_nome")} - {""}
    notas = [(igual + (2 if _nome_igual(l["classe"]) in classes else 0) + (0.5 if l["secretaria_slug"] == secretaria else 0), igual, l)
             for l, igual in zip(linhas, semelhancas(texto_do_pedido(itens), [l["classe"] or "" for l in linhas]), strict=True)]
    melhores = [l for nota, igual, l in sorted(notas, key=lambda n: (-n[0], -(n[2]["valor"] or 0))) if igual > 0 or nota >= 2][:QUANTAS_OPCOES]
    if not melhores:
        return {"fora_do_plano": True}, [], "Nenhuma linha do plano anual tem este assunto."
    return _linha(melhores[0]), [_linha(l) for l in melhores[1:]], "A linha foi achada pelo nome do item no Catálogo Federal."


def texto_do_pedido(itens: list[dict[str, Any]]) -> str:
    return ". ".join(" ".join(p for p in (i["texto"], i["descricao"], i.get("classe_nome")) if p) for i in itens)


def sugerir_dotacao(pedido: str, antigas: list[dict[str, Any]], orcamento: list[dict[str, Any]], quantas: int = QUANTAS_OPCOES) -> tuple[list[dict[str, Any]], str]:
    """As dotações, da mais provável à menos: a das compras antigas parecidas da secretaria e, depois delas, as da lei do orçamento cuja ação fala do mesmo assunto."""
    da_lei = {(d["unidade"][:3], d["acao"], d["natureza"][:6]): d for d in reversed(orcamento)}
    notas: dict[tuple[str, str, str], float] = defaultdict(float)
    de_onde: dict[tuple[str, str, str], str] = {}
    escrito: dict[tuple[str, str, str], str] = {}
    for a in antigas:
        for lugar, bruto in enumerate(a["dotacoes"][:12]):
            unidade, _, _, _, acao, natureza = bruto.split(".")
            chave = (unidade[:3], acao, natureza[:6])
            notas[chave] += a["peso"] / (1 + 0.25 * lugar)
            de_onde.setdefault(chave, a["chave"])
            escrito.setdefault(chave, bruto)
    for d, igual in zip(orcamento, semelhancas(pedido, [d["nome_da_acao"] for d in orcamento]), strict=True):
        if d["natureza"][:6] in orcamento_da_prefeitura.NATUREZAS:
            notas[(d["unidade"][:3], d["acao"], d["natureza"][:6])] += 0.03 * igual + 1e-15 * d["valor"]
    saida = []
    for chave in sorted(notas, key=lambda c: -notas[c] * (1 if c in da_lei or not da_lei else 0.5))[:quantas]:
        d = da_lei.get(chave)
        saida.append({"codigo": orcamento_da_prefeitura.codigo(d) if d else escrito[chave], "acao": chave[1], "nome_da_acao": d["nome_da_acao"] if d else "",
                      "natureza": orcamento_da_prefeitura.NATUREZAS.get(chave[2], chave[2]), "fonte": d["fonte"] if d else "", "unidade": d["nome_da_unidade"] if d else "",
                      "ano": d["ano"] if d else None, "compra": de_onde.get(chave)})
    return saida, origem_da_dotacao(saida[0]) if saida else ""


def origem_da_dotacao(d: dict[str, Any]) -> str:
    return f"A compra {_numero(d['compra'])}, da mesma secretaria, usou esta dotação." if d.get("compra") else "A ação da lei do orçamento fala do mesmo assunto do pedido."


# ---------------------------------------------------------------------------------------------------------
# As duas perguntas ao modelo. Ele devolve números que estão na lista, e o resto é descartado.

SISTEMA_DO_PLANO = """Você trabalha no setor de compras da Prefeitura de Contagem. Recebe um pedido de compra e o plano anual de contratações inteiro, em que cada assunto vem seguido dos \
números das linhas e da secretaria de cada uma. Diga em qual linha do plano o pedido se encaixa.
Escolha primeiro o assunto que compra a mesma coisa que o pedido, mesmo escrito com outras palavras, pelo que a coisa é e não pelo lugar onde será usada. Dentro do assunto, prefira a \
linha da secretaria que pede. Se ela não tiver linha daquele assunto, use a de outra secretaria, porque isso acontece com frequência.
Quando a prefeitura já pôs num assunto uma compra igual à do pedido, siga o que ela fez, mesmo que outro nome pareça melhor.
Responda numa linha só, com até 3 números de linhas de assuntos diferentes, do mais provável ao menos provável, assim: LINHAS: 12, 340, 7
Se nenhum assunto do plano serve, responda: LINHAS: nenhuma"""
SISTEMA_DA_DOTACAO = """Você trabalha no planejamento da Prefeitura de Contagem. Recebe um pedido de compra, as dotações possíveis da secretaria que pede, numeradas, e compras antigas \
dela com as dotações que usaram. Diga de quais dotações o dinheiro deve sair.
Olhe a ação (para que serve o gasto) e a natureza (material de consumo, equipamento permanente, serviço de empresa, obra). A compra antiga do mesmo assunto é a melhor pista.
Responda numa linha só, com os números de 3 dotações da lista, da mais provável à menos provável, assim: DOTACOES: 4, 1, 9"""


def pergunta_do_plano(itens: list[dict[str, Any]], linhas: list[dict[str, Any]], secretaria: str, citadas: list[dict[str, Any]] | None = None) -> str:
    """`citadas` são as compras antigas que escreveram a linha do plano no edital: {objeto, classe}. As 12 mais parecidas com o pedido entram como exemplo."""
    por_assunto: dict[str, list[str]] = defaultdict(list)
    for l in linhas:
        por_assunto[l["classe"] or ""].append(f"{l['numero']} {l['secretaria'] or 'sem secretaria'}")
    plano = "\n".join(f"{classe}: {'. '.join(onde)}" for classe, onde in por_assunto.items())
    assuntos, vale = {_nome_igual(a) for a in por_assunto}, []
    for igual, k in sorted(((s, k) for k, s in enumerate(semelhancas(texto_do_pedido(itens), [x["objeto"] or "" for x in citadas or []]))), reverse=True):
        if igual > 0.05 and _nome_igual(citadas[k]["classe"]) in assuntos:
            vale.append(f"- {' '.join((citadas[k]['objeto'] or '').split())[:200]} => {citadas[k]['classe']}")
    exemplos = "\n\nCOMO A PREFEITURA JÁ CLASSIFICOU\n" + "\n".join(vale[:12]) if vale else ""
    return f"O PLANO\n{plano}{exemplos}\n\nO PEDIDO\nSecretaria que pede: {secretaria}\n{texto_do_pedido(itens)}"


def pergunta_da_dotacao(pedido: str, opcoes: list[dict[str, Any]], antigas: list[dict[str, Any]], secretaria: str) -> str:
    lista = "\n".join(f"{n}. {o['codigo']} | ação: {o['nome_da_acao'] or o['acao']} | {o['natureza']}" for n, o in enumerate(opcoes, 1))
    passado = "\n".join(f"- {(a['objeto'] or '')[:220]} | {', '.join(a['dotacoes'][:4])}" for a in [a for a in antigas if a["dotacoes"]][:8])
    return f"AS DOTAÇÕES\n{lista}\n\nCOMPRAS ANTIGAS DA SECRETARIA\n{passado or '- nenhuma'}\n\nO PEDIDO\nSecretaria que pede: {secretaria}\n{pedido}"


def numeros_da_resposta(resposta: str, marca: str) -> list[int]:
    achados = re.findall(rf"{marca}\s*:([^\n]*)", resposta or "", re.IGNORECASE)
    return list(dict.fromkeys(int(n) for n in re.findall(r"\d+", achados[-1])))[:QUANTAS_OPCOES] if achados else []


def linhas_do_modelo(resposta: str, linhas: list[dict[str, Any]], secretaria: str) -> list[dict[str, Any]] | None:
    """As linhas que o modelo escolheu, com a da secretaria que pede na frente das outras do mesmo assunto. None quando a resposta não veio no formato."""
    por_numero = {l["numero"]: l for l in linhas}
    escolhidas = [por_numero[n] for n in numeros_da_resposta(resposta, "LINHAS") if n in por_numero]
    if not escolhidas:
        return [] if re.search(r"LINHAS\s*:\s*nenhuma", resposta or "", re.IGNORECASE) else None
    saida = []
    for l in escolhidas:
        dela = [x for x in linhas if x["classe"] == l["classe"] and x["secretaria_slug"] == secretaria]
        saida.append(l if l["secretaria_slug"] == secretaria or not dela else max(dela, key=lambda x: x["valor"] or 0))
    return list({l["numero"]: l for l in saida}.values())
