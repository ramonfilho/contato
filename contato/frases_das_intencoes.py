"""O que se escreve da consulta às intenções de registro de preços: na página, no quadro do estudo técnico e na justificativa da compra que segue sem ele (Decisão 424, 02/01/2027).

Entrada: compra["intencoes"], que contato/intencoes_de_registro.py monta. Saída: frases e o quadro. Nada daqui passa pelo modelo de IA.
Este arquivo não abre banco nem lê a configuração, porque a tela e contato/estudo_dispensado.py o usam.
Como se prova: tests/test_intencoes_de_registro.py.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

ENTRAR, NAO = "entrar", "nao"
NORMA = "Decreto 846/2023, artigo 12"
ONDE_SE_ENTRA = "Compras.gov.br"
PARTE_DO_ESTUDO = "contratacoes_correlatas"
TITULO_DO_QUADRO = "Consulta às intenções de registro de preços"
SEM_A_CONSULTA = "A consulta a outros órgãos que estão comprando o mesmo item ainda não foi feita."          # antes da migração 0081, e depois dela até a primeira cópia


def dia(iso: str) -> str:
    return dt.date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")


def _numero(valor: Any) -> str:
    inteiro, _, resto = f"{Decimal(str(valor)).normalize():f}".partition(".")
    return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")


def _reais(valor: Any) -> str:
    return "R$ " + f"{Decimal(str(valor)):,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")


def _em_lista(partes: Sequence[str]) -> str:
    return " e ".join([", ".join(partes[:-1]), partes[-1]]) if len(partes) > 1 else "".join(partes)


def _quanto(i: Mapping[str, Any]) -> str:
    unidade, quanto = str(i.get("unidade") or "unidade").strip().lower(), _numero(i["quantidade"])
    return f'{quanto} {"unidade" if quanto == "1" else "unidades"}' if unidade == "unidade" else f"{quanto} (a unidade é {unidade})"


def o_que_compra(a: Mapping[str, Any]) -> str:
    """Caneta Esferográfica, 8.000 unidades, a R$ 1,62 cada, na estimativa deles. Do quarto item em diante com os mesmos códigos, só quantos são."""
    ditos = []
    for i in a["itens"][:3]:
        preco = f'a {_reais(i["valor"])} cada, na estimativa deles' if i.get("valor") else "com o preço em sigilo" if i.get("sigilo") else "sem o preço informado"
        ditos.append(f'{i["nome"]}, {_quanto(i)}, {preco}')
    if (mais := len(a["itens"]) - 3) > 0:
        ditos.append("E mais 1 linha de item igual" if mais == 1 else f"E mais {mais} linhas de itens iguais")
    return ". ".join(ditos)


def onde_entrega(a: Mapping[str, Any]) -> str:
    """Os lugares, sem repetir, com os do estado da prefeitura primeiro, que é como a procura os manda. De quatro em diante, os três primeiros e quantos faltam."""
    lugares = list(dict.fromkeys(f'{x["municipio"]} ({x["uf"]})' for i in a["itens"] for x in i["lugares"] if x.get("municipio")))
    if not lugares:
        return "Lugar da entrega não informado"
    return "Entrega em " + (_em_lista(lugares) if len(lugares) <= 3 else f"{', '.join(lugares[:3])} e mais {len(lugares) - 3} lugares")


def quando_consultou(n: Mapping[str, Any]) -> str:
    if n["copiada_em"] is None:
        return SEM_A_CONSULTA
    em = dia(n["copiada_em"])
    return f"Consulta feita em {em}." if n["em_dia"] else f"A consulta mais nova não funcionou. Esta é a de {em}, a última que deu certo."


def ninguem(n: Mapping[str, Any]) -> str:
    """A frase de quando não há ninguém. O item fora do Catálogo Federal não tem código para procurar, e isso se diz."""
    if n["copiada_em"] is None:
        return quando_consultou(n)
    sem = f'{"O item" if len(n["sem_codigo"]) == 1 else "Os itens"} {_em_lista(n["sem_codigo"])} {"não tem" if len(n["sem_codigo"]) == 1 else "não têm"} código no Catálogo Federal, e por isso o sistema não consegue procurar.' if n["sem_codigo"] else ""
    if not n["codigos"]:
        return sem
    deste = "deste item" if len(n["codigos"]) == 1 and not sem else "destes itens" if not sem else "dos itens com código"
    return f"Nenhum outro órgão está abrindo registro de preços {deste} no Compras.gov.br. {quando_consultou(n)}" + (f" {sem}" if sem else "")


def a_escolhida(n: Mapping[str, Any]) -> Mapping[str, Any] | None:
    return next((a for a in n["achadas"] if a["qual"] == n["qual"]), None)


def venceu(a: Mapping[str, Any], hoje: dt.date) -> bool:
    return dt.date.fromisoformat(a["fim_em"]) < hoje


def o_prazo_terminou(a: Mapping[str, Any]) -> str:
    return f'O prazo para entrar terminou em {dia(a["fim_em"])}.'


def como_entrar(a: Mapping[str, Any]) -> str:
    """O que a pessoa faz, e até que dia. O que vai no pedido é o do artigo 8º, I, do mesmo decreto."""
    return (f'Peça para entrar até {dia(a["fim_em"])}, no {ONDE_SE_ENTRA}, na intenção de registro de preços {a["numero"]} da unidade {a["unidade"]}. Leve a quantidade, o lugar da entrega, o cronograma, '
            "o motivo e o nome do fiscal da ata (Decreto 846/2023, artigo 8º). O sistema não envia nada sozinho.")


def a_decisao(n: Mapping[str, Any]) -> str:
    fica = a_escolhida(n)
    return f'Entrar na intenção {fica["numero"]}, de {fica["orgao"]}' if fica else "Não entrar"


def _quem_havia(a: Mapping[str, Any], hoje: dt.date | None = None) -> str:
    prazo = o_prazo_terminou(a) if hoje and venceu(a, hoje) else f'Aceita pedido para entrar até {dia(a["fim_em"])}.'
    return f"{o_que_compra(a)}. {onde_entrega(a)}. {prazo}"


def quadro(n: Mapping[str, Any] | None, hoje: dt.date | None = None) -> dict[str, Any] | None:
    """O que o estudo técnico leva: a data da consulta, quem estava comprando e a resposta. Nada enquanto nenhuma consulta foi gravada. `hoje` é o dia em que o prazo se confere."""
    if not n or not n["gravada"]:
        return None
    linhas = [["Data da consulta", f'{dia(n["copiada_em"])}, nos dados abertos do Compras.gov.br, pelo código do item no Catálogo Federal']]
    if not n["achadas"]:
        linhas.append(["Resultado", "Nenhum outro órgão estava abrindo registro de preços dos itens desta compra." if n["codigos"] else "Os itens desta compra não têm código no Catálogo Federal para procurar."])
    for a in n["achadas"]:
        linhas.append([f'{a["orgao"]}, intenção {a["numero"]}', _quem_havia(a, hoje)])
    if n["sem_codigo"] and n["codigos"]:
        linhas.append(["Sem código para procurar", _em_lista(n["sem_codigo"])])
    if n["resposta"]:
        linhas.append(["Decisão da secretaria", f'{a_decisao(n)}, em {dia(n["gravada_em"])}.'])
    return {"titulo": f"{TITULO_DO_QUADRO} ({NORMA})", "cabeca": ["O que foi visto", "Registro"], "linhas": linhas}


def no_estudo(partes: list[dict[str, Any]], n: Mapping[str, Any] | None, hoje: dt.date | None = None) -> list[dict[str, Any]]:
    """As partes do estudo com o quadro na das contratações parecidas, ou na última quando o estudo não tem essa. A parte no banco não muda: o quadro é posto a cada leitura."""
    q, prontas = quadro(n, hoje), [p for p in partes if p["estado"] == "pronta"]
    if q is None or not prontas:
        return partes
    onde = next((p for p in prontas if p["chave"] == PARTE_DO_ESTUDO), None) or max(prontas, key=lambda p: p["ordem"])
    return [{**p, "quadros": [*p["quadros"], q]} if p is onde else p for p in partes]


def na_justificativa(n: Mapping[str, Any] | None) -> str:
    """O mesmo registro, num parágrafo, para a compra que segue sem estudo técnico. Vazio enquanto nenhuma consulta foi gravada, e também na que espera a resposta."""
    if not n or not n["gravada"]:
        return ""
    consulta = f'A secretaria consultou as intenções de registro de preços em {dia(n["copiada_em"])}, nos dados abertos do Compras.gov.br ({NORMA}).'
    if not n["achadas"]:
        return f'{consulta} {"Nenhum outro órgão estava abrindo registro de preços dos itens desta compra." if n["codigos"] else "Os itens desta compra não têm código no Catálogo Federal para procurar."}'
    havia = " ".join(f'{a["orgao"]}, intenção {a["numero"]}: {_quem_havia(a)}' for a in n["achadas"])
    return f'{consulta} {havia} Decisão da secretaria: {a_decisao(n).lower() if n["resposta"] == NAO else a_decisao(n)}, em {dia(n["gravada_em"])}.'
