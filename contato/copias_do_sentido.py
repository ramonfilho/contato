"""As 5 cópias acordadas de cada função que o servidor espera (Decisões 202, "202, sim.", de 23/12/2026, e 266, de 24/12/2026).

Para que serve: cada cópia de uma função da nuvem atende um pedido por vez. Com uma só acordada, a segunda pessoa que clicava ao mesmo tempo esperava outra
nascer. Na função do vetor isso levava uns 10 s (2 de 9 páginas na prova de 23/12/2026). Na do banco levava de 1,4 a 2,2 s, e todo pedido de compras
parecidas acima de 3 s na prova de 24/12/2026, com 3 e com 5 páginas juntas, esperou uma cópia dela.
O que consome: a função do banco do piloto, a da página, a da busca em outros órgãos e a do modelo (carga_mapa/sentido/sentido.py).
Quem usa: a função carga-mapa-compras-copia (contato/lambdas/compras_copia.py), que não tem ninguém esperando por ela, chamada pelo agendador de 5
em 5 minutos (carga_mapa/terraform/compras_toque.tf) e pela publicação, assim que ela troca as funções (.github/workflows/publica.yml).
Como se prova: tests/test_copias_do_sentido.py, e a linha "[copias-acordadas]" no registro da função.
O nome deste arquivo e o da operação são de quando só a função do vetor tinha 5 cópias. O da operação não muda: o relógio e a função são trocados em
momentos diferentes da publicação, e a operação que a função não conhece roda a cópia noturna inteira.

Entrada: nada.
O que acontece, uma função depois da outra: COPIAS toques saem juntos. Cada um segura a cópia que o atendeu por alguns milésimos de segundo (`segura_ms`), e
uma cópia ocupada não recebe o toque seguinte, então a AWS manda cada toque para uma cópia diferente e sobe a que falta. Cada resposta traz o nome da cópia,
e é a contagem dos nomes que diz quantas são. Se dois toques caíram na mesma, eles saem outra vez, segurando pelo dobro do tempo. A cópia aproveita o
toque para fazer o que a primeira pessoa pagaria: a do banco abre a conexão e lê as compras, a da página lê os módulos e a chave do modelo, a dos outros
órgãos abre o índice e a do vetor lê os pesos.
Saída, para cada função: {"acordadas": quantas cópias diferentes responderam, "subindo": os toques sem resposta em ESPERA_S, que são cópias subindo,
"rodadas"}. Quando a AWS recusa os 5 toques de uma função, ou ela termina os 5 com erro, as outras são tocadas e no fim sobe CopiasRecusadas: a chamada
termina com erro e acende o alarme que a função já tem (carga_mapa/terraform/alerta.tf).

O custo por mês está em custo_por_mes, com a memória de cada função e o preço da Lambda Arm.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, NamedTuple

from contato import nuvem, vetor_de_sentido
from contato.porta_do_cpf import para_o_log

COPIAS = 5
ESPERA_S = 3.0            # a cópia que sobe do zero leva mais que isso e continua subindo sozinha
RODADAS = 2


class Funcao(NamedTuple):
    nome: str
    evento: dict[str, str]
    segura_ms: int
    memoria_gb: float               # a memory_size do Terraform
    subida_s: float                 # quanto a cópia nova cobra até ficar pronta, para o custo


# De 24/12/2026, em 61 toques: os 5 chegam às cópias dentro de 17 ms em 9 de cada 10, e o pior levou 336 ms. O toque segura pouco porque a pessoa que clica
# com as 5 ocupadas espera uma cópia nascer. O do vetor segura mais: o cálculo dele já leva de 130 a 230 ms.
FUNCOES = {
    "banco": Funcao("carga-mapa-compras-banco", {"op": "toque"}, 150, 1769 / 1024, 2.4),
    "tela": Funcao("carga-mapa-compras-tela", {"toque": "compras"}, 150, 1.0, 0.8),
    "outros_orgaos": Funcao("carga-mapa-compras-edital-de-fora", {"toque": "edital_de_fora"}, 150, 1769 / 1024, 2.5),
    # a cópia nova cobrou de 10 a 22 s até responder o primeiro cálculo, e o primeiro toque dela espera a leitura dos pesos por até 30 s
    "sentido": Funcao(vetor_de_sentido.funcao_do_modelo(), {"toque": "sentido"}, 400, vetor_de_sentido.MEMORIA_DA_FUNCAO_GB, 60.0),
}


class CopiasRecusadas(RuntimeError):
    """Os 5 toques de uma função foram recusados: a permissão, o nome ou o código dela está errado, e as cópias vão dormir."""


def _copia(resposta: Any) -> str | None:
    dados = resposta.get("resultado") or resposta if isinstance(resposta, dict) else {}
    return dados.get("copia")


def _acordar(funcao: Funcao, chamar: Callable[..., list[Any]]) -> dict[str, Any]:
    for rodada in range(1, RODADAS + 1):
        respostas = chamar(funcao.nome, {**funcao.evento, "segura_ms": funcao.segura_ms * rodada}, COPIAS, leitura_s=ESPERA_S)
        nomes = [_copia(r) for r in respostas if _copia(r)]
        recusadas = [r for r in respostas if isinstance(r, nuvem.ChamadaRecusada)]
        if len(set(nomes)) == len(nomes):
            break
    return {"acordadas": len(set(nomes)), "subindo": len(respostas) - len(nomes) - len(recusadas), "rodadas": rodada,
            **({"recusadas": len(recusadas), "erro": para_o_log(recusadas[0])[:200]} if recusadas else {})}


def acordar(chamar: Callable[..., list[Any]] | None = None) -> dict[str, dict[str, Any]]:
    resultado: dict[str, dict[str, Any]] = {}
    for nome, funcao in FUNCOES.items():
        try:
            resultado[nome] = _acordar(funcao, chamar or nuvem.invocar_juntas)
        except nuvem.NuvemErro as erro:              # a rede caiu nesta. O toque seguinte vem em 5 minutos
            resultado[nome] = {"acordadas": 0, "subindo": 0, "rodadas": 0, "erro": para_o_log(erro)[:200]}
    print(para_o_log(f"[copias-acordadas] {json.dumps(resultado)}"), flush=True)
    recusaram = [nome for nome, r in resultado.items() if r.get("recusadas") == COPIAS]
    if recusaram:
        raise CopiasRecusadas("; ".join(f"{nome}: {resultado[nome]['erro']}" for nome in recusaram))
    return resultado


def custo_por_mes(copias: int = COPIAS, *, sobra_s: float = 0.05, trocas_por_dia: float = 12.0) -> dict[str, float]:
    """Em dólar, por mês de 30 dias, para cada função e para quem toca. O toque: 288 por dia, com cada cópia presa pelo tempo dela, e quem toca esperando
    por todas. A subida: a AWS troca a cópia perto de cada 2 horas (medido em 23/12/2026), e a cópia nova cobra o tempo dela até ficar pronta."""
    preco, toques, subidas = vetor_de_sentido.PRECO_GB_SEGUNDO, 288 * 30, 30 * trocas_por_dia
    conta = {nome: copias * (f.memoria_gb * preco * (toques * (f.segura_ms / 1000 + sobra_s) + subidas * f.subida_s) + toques * vetor_de_sentido.PRECO_POR_CHAMADA)
             for nome, f in FUNCOES.items()}
    espera = sum(toques * (f.segura_ms / 1000 + sobra_s + 0.3) + subidas * copias * min(f.subida_s, ESPERA_S) for f in FUNCOES.values())
    return {**conta, "quem_toca": 0.25 * preco * espera + toques * vetor_de_sentido.PRECO_POR_CHAMADA}
