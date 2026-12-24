"""A chamada à Lambda banco do contato e a hora do PNCP, usadas pelos leitores (publicacao.py e prorrogacao.py).

Entrada: o pedido de uma operação da Lambda contato-venda-banco, a única peça da nuvem que abre o RDS. Os leitores
ficam fora da VPC, e a chamada à Lambda passa pela API da AWS, sem rede até o banco.
O que acontece: pedir faz a chamada e repete só o erro passageiro (carga_mapa/rodada.py). _hora põe o -03:00 na
hora que o PNCP manda sem fuso, a regra do banco do contato, e a hora que não é data e hora válida fica nula.
Saída: a resposta da operação. A resposta com erro vira CompraNaoGravada em quem chamou, e o leitor termina com erro
antes de gravar o cursor, então a rodada seguinte lê de novo e grava de novo.
De 16/11 a 10/12/2026 este módulo também montava e mandava a linha da tabela antiga compra (operação compras.gravar),
que a tabela publicacao substituiu. O nome do arquivo e o da exceção ficaram.
"""
from __future__ import annotations

import json
from datetime import datetime

from carga_mapa import rodada

FUSO = "-03:00"
# A Lambda banco tem 15 s por chamada, e toda escrita no banco espera a mesma trava (db.escrever, no contato). Quando
# outra carga segura a trava por mais de 15 s, a função morre sem responder. As quatro chamadas de 15 s e as pausas de
# 2, 4 e 8 s somam 74 s no pior caso.


class CompraNaoGravada(RuntimeError):
    """A Lambda banco não gravou o lote. O laço para sem mexer no cursor."""


class _Recusa(RuntimeError):
    """A resposta com erro da Lambda banco, só dentro de pedir. O tipo do erro da AWS entra no texto, para a regra da repetição ler."""

    def __init__(self, motivo: object, tipo: object) -> None:
        super().__init__(f"{tipo}: {motivo}" if tipo else str(motivo))
        self.motivo = motivo


def _hora(texto: object) -> str | None:
    if not isinstance(texto, str) or len(texto) < 19:
        return None
    try:
        return datetime.fromisoformat(texto[:19]).isoformat(timespec="seconds") + FUSO
    except ValueError:
        return None


def pedir(cliente_lambda, funcao: str, pedido: dict, dormir=None) -> tuple[bool, object]:
    """Uma operação da Lambda banco, com nova chamada quando o erro é passageiro (10/12/2026, e a regra única desde 23/12/2026).

    Entra o pedido de uma operação que grava pela chave ou só lê (publicacoes.gravar, leituras.gravar,
    leituras.ler), então repetir a chamada não duplica linha. Quando a função morre no limite de tempo, quando o banco
    cancela a consulta por tempo ou quando a conexão é recusada, a transação é desfeita pelo banco, e a chamada é
    repetida até 3 vezes, com pausa de 2, 4 e 8 s (carga_mapa/rodada.py). Cada repetição vira uma linha no log. A
    recusa por outro motivo (pedido malformado, regra do banco) não é repetida.
    Sai (True, resultado) quando a função gravou, ou (False, motivo), com o texto do erro que ela ou a AWS escreveu."""
    carga = json.dumps(pedido, ensure_ascii=False).encode("utf-8")

    def uma_vez() -> object:
        resposta = cliente_lambda.invoke(FunctionName=funcao, InvocationType="RequestResponse", Payload=carga)
        corpo = resposta["Payload"].read()
        try:
            dado = json.loads(corpo)
        except ValueError:
            dado = None
        if not resposta.get("FunctionError") and isinstance(dado, dict) and dado.get("ok"):
            return dado["resultado"]
        motivo = (dado.get("erro") or dado.get("errorMessage")) if isinstance(dado, dict) else corpo[:300]
        raise _Recusa(motivo, dado.get("errorType") if isinstance(dado, dict) else None)

    try:
        return True, rodada.tentar(uma_vez, str(pedido.get("op")), dormir=dormir)
    except _Recusa as recusa:
        return False, recusa.motivo
