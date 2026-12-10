"""A chamada à Lambda banco do contato e a hora do PNCP, usadas pelos leitores (publicacao.py e prorrogacao.py).

Entrada: o pedido de uma operação da Lambda contato-venda-banco, a única peça da nuvem que abre o RDS. Os leitores
ficam fora da VPC, e a chamada à Lambda passa pela API da AWS, sem rede até o banco.
O que acontece: pedir faz a chamada e repete só quando a função morre no limite de tempo dela. _hora põe o -03:00 na
hora que o PNCP manda sem fuso, a regra do banco do contato, e a hora que não é data e hora válida fica nula.
Saída: a resposta da operação. A resposta com erro vira CompraNaoGravada em quem chamou, e o leitor termina com erro
antes de gravar o cursor, então a rodada seguinte lê de novo e grava de novo.
De 16/11 a 10/12/2026 este módulo também montava e mandava a linha da tabela antiga compra (operação compras.gravar),
que a tabela publicacao substituiu. O nome do arquivo e o da exceção ficaram.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime

FUSO = "-03:00"
# A Lambda banco tem 15 s por chamada, e toda escrita no banco espera a mesma trava (db.escrever, no contato). Quando
# outra carga segura a trava por mais de 15 s, a função morre sem responder. A chamada é repetida só nesse caso.
TENTATIVAS_BANCO = 3  # a chamada e mais duas
PAUSA_BANCO_S = 10


class CompraNaoGravada(RuntimeError):
    """A Lambda banco não gravou o lote. O laço para sem mexer no cursor."""


def _hora(texto: object) -> str | None:
    if not isinstance(texto, str) or len(texto) < 19:
        return None
    try:
        return datetime.fromisoformat(texto[:19]).isoformat(timespec="seconds") + FUSO
    except ValueError:
        return None


def _estourou_o_tempo(resposta: dict, dado: object) -> bool:
    """A função morreu no limite de tempo dela: a AWS responde com FunctionError e o texto "Task timed out"."""
    if not resposta.get("FunctionError") or not isinstance(dado, dict):
        return False
    return ("timedout" in str(dado.get("errorType") or "").lower()
            or "task timed out" in str(dado.get("errorMessage") or "").lower())


def pedir(cliente_lambda, funcao: str, pedido: dict, dormir=None) -> tuple[bool, object]:
    """Uma operação da Lambda banco, com nova chamada quando a função estoura o limite de tempo (10/12/2026).

    Entra o pedido de uma operação que grava pela chave ou só lê (publicacoes.gravar, leituras.gravar,
    leituras.ler), então repetir a chamada não duplica linha. Quando a função morre no limite de tempo, a transação
    dela é desfeita pelo banco, a chamada espera PAUSA_BANCO_S e é repetida, até TENTATIVAS_BANCO chamadas ao todo, e
    cada repetição vira uma linha no log. A recusa com resposta (pedido malformado, erro do banco) não é repetida.
    Sai (True, resultado) quando a função gravou, ou (False, motivo), com o texto do erro que ela ou a AWS escreveu."""
    carga = json.dumps(pedido, ensure_ascii=False).encode("utf-8")
    motivo: object = None
    for tentativa in range(1, TENTATIVAS_BANCO + 1):
        resposta = cliente_lambda.invoke(FunctionName=funcao, InvocationType="RequestResponse", Payload=carga)
        corpo = resposta["Payload"].read()
        try:
            dado = json.loads(corpo)
        except ValueError:
            dado = None
        if not resposta.get("FunctionError") and isinstance(dado, dict) and dado.get("ok"):
            return True, dado["resultado"]
        motivo = (dado.get("erro") or dado.get("errorMessage")) if isinstance(dado, dict) else corpo[:300]
        if tentativa == TENTATIVAS_BANCO or not _estourou_o_tempo(resposta, dado):
            break
        print(json.dumps({"banco": "tentou_de_novo", "op": pedido.get("op"), "tentativa": tentativa,
                          "motivo": str(motivo)[:200]}, ensure_ascii=False), file=sys.stderr, flush=True)
        (dormir or time.sleep)(PAUSA_BANCO_S)
    return False, motivo
