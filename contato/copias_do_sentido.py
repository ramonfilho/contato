"""As cópias acordadas da função do vetor de sentido (Decisão 202, Ramon, 23/12/2026: "202, sim.").

Para que serve: cada cópia da função carga-mapa-compras-sentido atende um pedido por vez. Com uma só acordada, o segundo servidor que procurava ao
mesmo tempo esperava outra subir do zero, uns 10 s (2 de 9 páginas na prova de 23/12/2026).
O que consome: a função do modelo (carga_mapa/sentido/sentido.py).
Quem usa: a função carga-mapa-compras-copia (contato/lambdas/compras_copia.py), que não tem ninguém esperando por ela, chamada pelo agendador de 5
em 5 minutos (carga_mapa/terraform/compras_toque.tf).
Como se prova: tests/test_copias_do_sentido.py, e a linha "[copias-do-sentido]" no registro da função.

Entrada: nada.
O que acontece: COPIAS toques saem juntos. Cada um segura a cópia que o atendeu por SEGURA_MS, e uma cópia ocupada não recebe o toque seguinte, então
a AWS manda cada toque para uma cópia diferente e sobe a que falta. Cada resposta traz o nome da cópia, e é a contagem dos nomes que diz quantas são.
Se dois toques caíram na mesma, eles saem outra vez, segurando pelo dobro do tempo.
Saída: {"acordadas": quantas cópias diferentes responderam, "subindo": os toques sem resposta em ESPERA_S, que são cópias subindo, "rodadas"}.

O custo por mês está em custo_por_mes, com a memória de cada função e o preço da Lambda Arm.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from contato import nuvem, vetor_de_sentido
from contato.porta_do_cpf import para_o_log

COPIAS = 5
SEGURA_MS = 400           # o vetor do toque leva de 130 a 230 ms na cópia acordada, e os 5 pedidos saem em poucos milésimos de segundo
ESPERA_S = 3.0            # a cópia que sobe do zero leva mais que isso e continua subindo sozinha
RODADAS = 2


def acordar(chamar: Callable[..., list[Any]] | None = None) -> dict[str, int]:
    for rodada in range(1, RODADAS + 1):
        respostas = (chamar or nuvem.invocar_juntas)(vetor_de_sentido.funcao_do_modelo(), {"toque": "sentido", "segura_ms": SEGURA_MS * rodada},
                                                     COPIAS, leitura_s=ESPERA_S)
        nomes = [r["copia"] for r in respostas if isinstance(r, dict) and r.get("copia")]
        resultado = {"acordadas": len(set(nomes)), "subindo": len(respostas) - len(nomes), "rodadas": rodada}
        if len(set(nomes)) == len(nomes):
            break
    print(para_o_log(f"[copias-do-sentido] {resultado}"), flush=True)
    return resultado


def custo_por_mes(copias: int = COPIAS, *, segundos_do_toque: float = SEGURA_MS / 1000 + 0.05, segundos_da_subida: float = 60.0,
                  trocas_por_dia: float = 12.0) -> float:
    """Em dólar, por mês de 30 dias. O toque: 288 por dia, com cada cópia presa pelo tempo dela e quem toca esperando por todas. A subida: a AWS trocou
    a cópia perto de cada 2 horas em 23/12/2026, e a cópia nova cobrou de 10 a 22 s até responder o primeiro cálculo. Desde 24/12/2026 o primeiro toque dela também espera a leitura dos pesos, por
    até 30 s. A conta usa 60 s, que é o pior caso."""
    preco = vetor_de_sentido.PRECO_GB_SEGUNDO
    toques = 288 * 30
    modelo = copias * vetor_de_sentido.MEMORIA_DA_FUNCAO_GB * preco * (toques * segundos_do_toque + 30 * trocas_por_dia * segundos_da_subida)
    quem_toca = 0.25 * preco * (toques * (segundos_do_toque + 0.3) + 30 * trocas_por_dia * copias * ESPERA_S)
    return modelo + quem_toca + toques * (copias + 1) * vetor_de_sentido.PRECO_POR_CHAMADA
