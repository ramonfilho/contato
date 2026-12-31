"""A previsão de recursos orçamentários, que acompanha a requisição até a CCOAF (decreto municipal 361/2021, artigos 1º, IV, e 2º), nos formulários dos anexos III e IV dele (27/12/2026).

Entrada: a compra completa (compra_em_andamento.completar), as partes do termo de referência aprovado, a dotação que a requisição achou, o responsável e o dia de hoje.
Processamento, por regra e sem modelo de linguagem: 1- o prazo do contrato sai do termo de referência. 2- a despesa que acaba no mesmo ano usa o anexo III, e a que passa de 31 de dezembro usa o
anexo IV, como manda o informativo do próprio decreto. 3- no anexo IV, o valor se divide por igual entre os meses do contrato, e cada ano recebe os meses dele, com a conta escrita.
Saída: (o texto, os quadros) da parte da requisição que a pessoa imprime ou copia para o SEI e assina. O dado que a compra não tem sai marcado.
As declarações são as do formulário, só com a Lei 14.133/2021, porque o artigo 3º proíbe misturar com a lei antiga. O formulário cita o art. 6º, XXXIII, j, que não existe na lei: a adequação
orçamentária está no XXIII, j, e é esse que sai aqui.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from contato import codigo_da_dotacao, regras_do_edital

TITULO = "Previsão de recursos, para assinar"
CONTAGEM = ZoneInfo("America/Sao_Paulo")
VIGENCIA = re.compile(r"(?:vig[eê]ncia|prazo\s+(?:do|de\s+vig[eê]ncia\s+do)\s+contrato)[^.\n]{0,160}?\b(\d{1,3})\s*(?:\([^)]{1,40}\)\s*)?(dias|m[eê]s(?:es)?|anos?)\b", re.IGNORECASE)
NATUREZA = re.compile(r"[34]\.\d\.\d{2}\.\d{2}(?:\.\d{2})?|[34]\d{5}(?:\d{2})?")
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
QUADRO_DA_DOTACAO = "Dotação orçamentária"
DOTACAO_EM_BRANCO = "Dotação orçamentária: [FALTA: a dotação orçamentária]."
DA_LEI = "nos termos do art. 6º, XXIII, j, e XXV, f, do art. 11, parágrafo único, e do art. 18 da Lei 14.133/2021, e da Lei Complementar 101/2000"


def meses_do_contrato(termo: Sequence[Mapping[str, Any]]) -> int | None:
    """O prazo que o termo de referência dá ao contrato, em meses inteiros, ou None quando ele não diz."""
    achado = next((m for p in termo for m in VIGENCIA.finditer(p["texto"] or "")), None)
    if achado is None or int(achado.group(1)) == 0:
        return None
    n, medida = int(achado.group(1)), achado.group(2).lower()
    return n * 12 if medida.startswith("ano") else n if medida.startswith("m") else -(-n // 30)


def por_ano(total: Decimal, meses: int, hoje: date) -> list[tuple[int, int, Decimal]]:
    """[(ano, meses do contrato nele, valor)], com o contrato começando no mês seguinte. A soma dos anos é o total, até o centavo."""
    primeiro, contagem = hoje.year * 12 + hoje.month, {}
    for m in range(primeiro, primeiro + meses):
        contagem[m // 12] = contagem.get(m // 12, 0) + 1
    saida = [(ano, n, (total * n / meses).quantize(Decimal("0.01"), ROUND_HALF_UP)) for ano, n in contagem.items()]
    ano, n, _ = saida[-1]
    return [*saida[:-1], (ano, n, total - sum((v for _, _, v in saida[:-1]), Decimal(0)))]


def _da_dotacao(dotacao: Any) -> list[str] | None:
    """As quatro colunas do formulário: a unidade, o projeto ou atividade, o elemento e a fonte. A dotação do pedido já vem separada. A do termo, e a que a pessoa digitou no Complete o
    pedido, é um código só."""
    if isinstance(dotacao, Mapping) and not any(dotacao.get(k) for k in ("unidade", "acao", "natureza", "fonte")):
        dotacao = dotacao.get("codigo") or ""
    if isinstance(dotacao, Mapping):
        acao = " ".join(str(dotacao[k]) for k in ("acao", "nome_da_acao") if dotacao.get(k))
        return [str(dotacao.get("unidade") or ""), acao, str(dotacao.get("natureza") or ""), str(dotacao.get("fonte") or "")]
    if (lido := codigo_da_dotacao.ler(str(dotacao))) and lido.unidade:          # o pedaço que a pessoa não escreveu fica em branco
        return [lido.unidade, lido.acao, lido.natureza, lido.fonte] if lido.acao else None
    achada = NATUREZA.search(str(dotacao))
    if achada is None:
        return None
    antes, depois = [x for x in str(dotacao)[:achada.start()].split(".") if x], re.search(r"\d[\d.]*", str(dotacao)[achada.end():])
    return [antes[0] if antes else "", antes[-1] if len(antes) > 1 else "", achada.group(0), depois.group(0) if depois else ""]


def quadro_da_dotacao(dotacao: Any) -> list[dict[str, Any]]:
    """A tabela da dotação, numa lista. Vazia no registro de preços e quando não há código que se leia."""
    so_no_contrato = isinstance(dotacao, Mapping) and dotacao.get("registro_de_precos")
    colunas = None if so_no_contrato or not dotacao else _da_dotacao(dotacao)
    return [{"titulo": QUADRO_DA_DOTACAO, "cabeca": ["Unidade orçamentária", "Projeto ou atividade", "Elemento da despesa", "Fonte"], "linhas": [colunas]}] if colunas else []


def montar(compra: Mapping[str, Any], termo: Sequence[Mapping[str, Any]], dotacao: Any, responsavel: str, hoje: date | None = None) -> tuple[str, list[dict[str, Any]]]:
    hoje, p, total = hoje or datetime.now(CONTAGEM).date(), compra["processo"], (compra["precos"] or {}).get("total")
    meses = meses_do_contrato(termo)
    anos = por_ano(Decimal(str(total or 0)), meses, hoje) if meses else []
    varios = len({hoje.year, *(a for a, _, _ in anos)}) > 1
    objeto = re.sub(r"^Pedido de ", "", p["titulo"])
    cabeca = [f'Formulário do anexo {"IV" if varios else "III"} do decreto 361/2021: despesa realizada {"em mais de um exercício financeiro" if varios else "toda neste exercício financeiro"}.',
              f'Órgão responsável pela despesa: {p["secretaria"]}.', f"Objeto da despesa: {objeto}.",
              f'Valor estimado da despesa: {regras_do_edital.reais_por_extenso(float(total)) if total is not None else "[FALTA: o valor estimado da compra]"}.']
    if meses is None:
        cabeca.append("Prazo do contrato: [FALTA: o prazo do contrato, que diz se a despesa passa deste ano]. Enquanto ele falta, o formulário é o da despesa de um ano só.")
    so_no_contrato = isinstance(dotacao, Mapping) and dotacao.get("registro_de_precos")
    codigo = dotacao.get("codigo") if isinstance(dotacao, Mapping) else dotacao
    da_dotacao = ("Dotação orçamentária: a compra é por registro de preços, e a dotação fica para o contrato (decreto 846/2023, artigo 18)." if so_no_contrato
                  else f"Dotação orçamentária: {codigo}." if codigo else DOTACAO_EM_BRANCO)
    este_ano = "" if varios else ", que será realizada por inteiro neste exercício financeiro, sem impacto nos exercícios seguintes"
    corpo = [f'Declaro, {DA_LEI}, que há recursos orçamentários e financeiros para a despesa estimada na solicitação de compras {p["referencia"]}{este_ano}.', da_dotacao]
    quadros = quadro_da_dotacao(dotacao)
    if varios:
        ditos = " e ".join(f'{n} {"mês" if n == 1 else "meses"} em {ano}' for ano, n, _ in anos)
        inicio = hoje.year * 12 + hoje.month
        corpo += ["As despesas dos anos seguintes correm por conta da dotação correspondente à deste exercício."]
        if total is not None:
            corpo += [f"Como a conta foi feita: o valor estimado se divide por igual entre os {meses} meses do contrato, que começa em {MESES[inicio % 12]} de {inicio // 12}, o mês seguinte ao desta "
                      f"requisição. São {ditos}, sem reajuste."]
            quadros.append({"titulo": "Impacto orçamentário e financeiro", "cabeca": ["Exercício", "Ano", "Valor"], "linhas": [
                ["Exercício corrente" if ano == hoje.year else f"{ano - hoje.year}º exercício seguinte", str(ano), regras_do_edital.reais(float(v))] for ano, _, v in anos]})
        corpo += ["Declaro, nos termos dos artigos 16 e 17 da Lei Complementar 101/2000, que o objeto desta compra tem adequação orçamentária e financeira com a LOA e é compatível com o PPA e com a LDO."]
    else:
        corpo += ["Declaro, nos termos do art. 18 da Lei 14.133/2021, que o objeto desta compra está nas metas do PPA e da LDO e está previsto na LOA."]
    assina = [f'Responsável pela elaboração: {responsavel or "[FALTA: o responsável na secretaria]"}. Data, matrícula e assinatura no SEI.', "De acordo do ordenador de despesa: assinatura no SEI."]
    return "\n\n".join([*cabeca, *corpo, *assina]), quadros
