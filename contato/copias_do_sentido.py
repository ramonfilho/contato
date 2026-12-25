"""As 5 cópias acordadas de cada função que o servidor espera (Decisões 202, "202, sim.", de 23/12/2026, e 266, de 24/12/2026).

Para que serve: cada cópia de uma função da nuvem atende um pedido por vez. Com uma só acordada, a segunda pessoa que clicava ao mesmo tempo esperava outra
nascer. Na função do vetor isso levava uns 10 s (2 de 9 páginas na prova de 23/12/2026). Na do banco levava de 1,4 a 2,2 s, e todo pedido de compras
parecidas acima de 3 s na prova de 24/12/2026, com 3 e com 5 páginas juntas, esperou uma cópia dela. Na do banco da captação, que a aba Fornecedores espera
para mostrar os contratos em outros órgãos, os 2 cliques com cópia nova levaram 2,2 e 2,4 s só na página, contra 0,1 a 0,2 s.
O que consome: a função do banco do piloto, a da página, a da busca em outros órgãos, a do banco da captação e a do modelo (carga_mapa/sentido/sentido.py).
Quem usa: a função carga-mapa-compras-copia (contato/lambdas/compras_copia.py), que não tem ninguém esperando por ela, chamada pelo agendador de 5
em 5 minutos (carga_mapa/terraform/compras_toque.tf) e pela publicação, assim que ela troca as funções (.github/workflows/publica.yml).
Como se prova: tests/test_copias_do_sentido.py, e a linha "[copias-acordadas]" no registro da função.
O nome deste arquivo e o da operação são de quando só a função do vetor tinha 5 cópias. O da operação não muda: o relógio e a função são trocados em
momentos diferentes da publicação, e a operação que a função não conhece roda a cópia noturna inteira.

Entrada: nada.
O que acontece, uma função depois da outra: os toques saem juntos, um por cópia, numa leva. Cada um segura a cópia que o atendeu por alguns milésimos de segundo
(`segura_ms`), e uma cópia ocupada não recebe o toque seguinte, então a AWS manda cada toque para uma cópia diferente e sobe a que falta. Cada resposta traz
o nome da cópia, e é a contagem dos nomes que diz quantas são. Se dois toques caíram na mesma, sai outra leva, segurando pelo dobro do tempo. A cópia
aproveita o toque para fazer o que a primeira pessoa pagaria: a do banco lê as compras pela conexão que deixou aberta, a da página lê os módulos e a chave
do modelo, a dos outros órgãos abre o índice e a do vetor lê os pesos. A do banco da captação só fica acordada, e devolve a conexão que está parada.
A conexão do banco: o usuário dele tem teto de 10, e as páginas usam até 6 ao mesmo tempo (3 pessoas no Novo pedido, 2 consultas cada). Por isso a primeira
leva não abre conexão nenhuma: cada cópia usa a que já tem, e conta quantas o banco tem abertas. A leva seguinte abre as que faltam, e só quando não há
conexão de mais ninguém: com gente usando, a própria consulta da pessoa abre a da cópia que a atende. Quando nenhuma das tocadas tem conexão para contar, uma
só abre e conta. Assim o toque nunca passa de 5 abertas, ou de uma a mais que as das pessoas.
Saída, para cada função: {"acordadas": quantas cópias diferentes responderam, "subindo": os toques sem resposta em ESPERA_S, que são cópias subindo,
"levas"}, e na do banco "conexoes", as abertas no fim. Quando a AWS recusa todos os toques de uma função, ou ela termina todos com erro, as outras são tocadas e
no fim sobe CopiasRecusadas: a chamada termina com erro e acende o alarme que a função já tem (carga_mapa/terraform/alerta.tf).

O custo por mês está em custo_por_mes, com a memória de cada função e o preço da Lambda Arm.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, NamedTuple

from contato import nuvem, vetor_de_sentido
from contato.porta_do_cpf import para_o_log
from contato.toque import SEGURA_NO_MAXIMO_MS

COPIAS = 5
ESPERA_S = 3.0            # a cópia que sobe do zero pode levar mais que isso, e continua subindo sozinha
LEVAS = 4                 # depois de uma publicação são 3: ninguém tem conexão, uma abre e conta, e as outras 4 abrem


class Funcao(NamedTuple):
    nome: str
    evento: dict[str, str]
    segura_ms: int
    memoria_gb: float               # a memory_size do Terraform
    subida_s: float                 # quanto a cópia nova cobra até ficar pronta, para o custo
    copias: int = COPIAS


# Medido em 61 toques de 24/12/2026: os 5 chegam às cópias com até 23 ms entre o primeiro e o último em 60 deles, e 336 ms no outro, que a segunda leva
# conserta. O toque segura pouco porque a pessoa que clica com as 5 ocupadas espera uma cópia nascer: com estes tempos, perto de uma página em cada 450. O do vetor
# segura mais, porque o cálculo dele já leva de 130 a 230 ms.
FUNCOES = {
    "banco": Funcao("carga-mapa-compras-banco", {"op": "toque"}, 80, 1769 / 1024, 2.4),
    "tela": Funcao("carga-mapa-compras-tela", {"toque": "compras"}, 80, 1.0, 0.8),
    "outros_orgaos": Funcao("carga-mapa-compras-edital-de-fora", {"toque": "edital_de_fora"}, 80, 1769 / 1024, 2.5),
    # 3 pessoas abrindo uma empresa usam 3 cópias, e a quarta é a folga dos leitores da captação: das 8 às 18 eles ocupam uma em 4% do tempo e mais de uma em
    # 3%. A função nasceu fora do Terraform, com 256 MB (lido na nuvem em 24/12/2026)
    "captacao": Funcao("contato-venda-banco", {"op": "toque"}, 80, 0.25, 0.9, 4),
    # a cópia nova cobrou de 10 a 22 s até responder o primeiro cálculo, e o primeiro toque dela espera a leitura dos pesos por até 30 s
    "sentido": Funcao(vetor_de_sentido.funcao_do_modelo(), {"toque": "sentido"}, 200, vetor_de_sentido.MEMORIA_DA_FUNCAO_GB, 60.0),
}


class CopiasRecusadas(RuntimeError):
    """Todos os toques de uma função foram recusados: a permissão, o nome ou o código dela está errado, e as cópias vão dormir."""


def _dito(resposta: Any) -> dict[str, Any]:
    """O que a cópia disse, ou vazio quando ela não respondeu. A função do banco põe a resposta em "resultado"."""
    dito = resposta.get("resultado") or resposta if isinstance(resposta, dict) else {}
    return dito if dito.get("copia") else {}


def _quantas_abrem(ditos: list[dict[str, Any]]) -> int:
    """Quantos toques da leva seguinte têm licença para abrir conexão com o banco."""
    if not any(d.get("conexao") is False and "sem_banco" not in d for d in ditos):
        return 0                                     # todas têm a sua, a função não fala com o banco, ou ele está fora do ar
    vivas = [d["abertas"] for d in ditos if d.get("conexao")]
    if not vivas:
        return 1
    return COPIAS if max(vivas) == len(vivas) else 0


def _acordar(funcao: Funcao, chamar: Callable[..., list[Any]]) -> dict[str, Any]:
    segura, abrem = funcao.segura_ms, 0
    for leva in range(1, LEVAS + 1):
        respostas = chamar(funcao.nome, [{**funcao.evento, "segura_ms": segura, **({"abre": True} if n < abrem else {})} for n in range(funcao.copias)],
                           leitura_s=ESPERA_S)
        ditos, recusadas = [d for d in map(_dito, respostas) if d], [r for r in respostas if isinstance(r, nuvem.ChamadaRecusada)]
        nomes, abrem = {d["copia"] for d in ditos}, _quantas_abrem(ditos)
        if len(nomes) < len(ditos):
            segura = min(2 * segura, SEGURA_NO_MAXIMO_MS)
        elif not abrem:
            break
    abertas = [d["abertas"] for d in ditos if "abertas" in d]
    return {"acordadas": len(nomes), "subindo": len(respostas) - len(ditos) - len(recusadas), "levas": leva, **({"conexoes": max(abertas)} if abertas else {}),
            **({"recusadas": len(recusadas), "erro": para_o_log(recusadas[0])[:200]} if recusadas else {})}


def acordar(chamar: Callable[..., list[Any]] | None = None) -> dict[str, dict[str, Any]]:
    resultado: dict[str, dict[str, Any]] = {}
    for nome, funcao in FUNCOES.items():
        try:
            resultado[nome] = _acordar(funcao, chamar or nuvem.invocar_juntas)
        except nuvem.NuvemErro as erro:              # a rede caiu nesta. O toque seguinte vem em 5 minutos
            resultado[nome] = {"acordadas": 0, "subindo": 0, "levas": 0, "erro": para_o_log(erro)[:200]}
    print(para_o_log(f"[copias-acordadas] {json.dumps(resultado)}"), flush=True)
    recusaram = [nome for nome, r in resultado.items() if r.get("recusadas") == FUNCOES[nome].copias]
    if recusaram:
        raise CopiasRecusadas("; ".join(f"{nome}: {resultado[nome]['erro']}" for nome in recusaram))
    return resultado


def custo_por_mes(*, sobra_s: float = 0.05, trocas_por_dia: float = 12.0) -> dict[str, float]:
    """Em dólar, por mês de 30 dias, para cada função e para quem toca. O toque: 288 por dia, com cada cópia presa pelo tempo dela, e quem toca esperando
    por todas. A subida: a AWS troca a cópia perto de cada 2 horas (medido em 23/12/2026), e a cópia nova cobra o tempo dela até ficar pronta."""
    preco, toques, subidas = vetor_de_sentido.PRECO_GB_SEGUNDO, 288 * 30, 30 * trocas_por_dia
    conta = {nome: f.copias * (f.memoria_gb * preco * (toques * (f.segura_ms / 1000 + sobra_s) + subidas * f.subida_s) + toques * vetor_de_sentido.PRECO_POR_CHAMADA)
             for nome, f in FUNCOES.items()}
    espera = sum(toques * (f.segura_ms / 1000 + sobra_s + 0.3) + subidas * f.copias * min(f.subida_s, ESPERA_S) for f in FUNCOES.values())
    return {**conta, "quem_toca": 0.25 * preco * espera + toques * vetor_de_sentido.PRECO_POR_CHAMADA}
