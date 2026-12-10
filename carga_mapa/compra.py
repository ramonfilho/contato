"""A compra que o laço do PNCP leu, anotada no banco pela Lambda banco do contato (16/11/2026).

Entrada: os itens novos que o laço leu do PNCP, como vieram da API.
O que acontece: cada item vira uma linha com os mesmos campos do evento compra.aberta (evento.detalhe), sem a chave do
evento. As três horas do PNCP chegam sem fuso e passam a terminar em -03:00, a regra do banco do contato. Hora que não
é data e hora válida fica nula. As linhas vão em lotes de 100 para a operação compras.gravar da Lambda
contato-venda-banco, a única peça da nuvem que abre o RDS. O laço fica fora da VPC, e a chamada à Lambda passa pela
API da AWS, sem rede até o banco.
Saída: quantas compras a Lambda banco gravou. Resposta com erro vira CompraNaoGravada, e o laço termina com erro antes
de gravar o cursor, então a rodada seguinte lê de novo e grava de novo, como faz com o evento.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime

from carga_mapa import evento

LOTE = 100
FUSO = "-03:00"
# A Lambda banco tem 15 s por chamada, e toda escrita no banco espera a mesma trava (db.escrever, no contato). Quando
# outra carga segura a trava por mais de 15 s, a função morre sem responder. A chamada é repetida só nesse caso.
TENTATIVAS_BANCO = 3  # a chamada e mais duas
PAUSA_BANCO_S = 10
HORAS = ("publicada_em", "abre_em", "encerra_em")


class CompraNaoGravada(RuntimeError):
    """A Lambda banco não gravou o lote. O laço para sem mexer no cursor."""


def _hora(texto: object) -> str | None:
    if not isinstance(texto, str) or len(texto) < 19:
        return None
    try:
        return datetime.fromisoformat(texto[:19]).isoformat(timespec="seconds") + FUSO
    except ValueError:
        return None


def linha(item: dict, campo_hora: str) -> dict:
    """A linha da tabela compra para um item do PNCP."""
    detalhe = evento.detalhe(item, campo_hora)
    detalhe.pop("chave")
    for campo in HORAS:
        detalhe[campo] = _hora(detalhe[campo])
    modalidade = detalhe["modalidade"]
    detalhe["modalidade"] = modalidade if isinstance(modalidade, int) and not isinstance(modalidade, bool) else None
    valor = detalhe["valor_estimado"]
    detalhe["valor_estimado"] = valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else None
    for campo, valor in detalhe.items():
        if campo not in ("modalidade", "valor_estimado") and valor is not None and not isinstance(valor, str):
            detalhe[campo] = str(valor)
    return detalhe


def linhas(itens: list[dict], campo_hora: str) -> list[dict]:
    """Uma linha por item com número de controle. A última leitura de um número repetido na mesma lista vale."""
    por_numero: dict[str, dict] = {}
    for item in itens:
        if item.get("numeroControlePNCP"):
            nova = linha(item, campo_hora)
            por_numero[nova["numero_controle"]] = nova
    return list(por_numero.values())


def _estourou_o_tempo(resposta: dict, dado: object) -> bool:
    """A função morreu no limite de tempo dela: a AWS responde com FunctionError e o texto "Task timed out"."""
    if not resposta.get("FunctionError") or not isinstance(dado, dict):
        return False
    return ("timedout" in str(dado.get("errorType") or "").lower()
            or "task timed out" in str(dado.get("errorMessage") or "").lower())


def pedir(cliente_lambda, funcao: str, pedido: dict, dormir=None) -> tuple[bool, object]:
    """Uma operação da Lambda banco, com nova chamada quando a função estoura o limite de tempo (10/12/2026).

    Entra o pedido de uma operação que grava pela chave ou só lê (compras.gravar, publicacoes.gravar, leituras.gravar,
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


class GravadorLambda:
    """Chama a operação compras.gravar da Lambda banco, um lote por chamada."""

    def __init__(self, cliente_lambda, funcao: str, dormir=None) -> None:
        self.cliente = cliente_lambda
        self.funcao = funcao
        self.dormir = dormir  # a pausa antes de repetir a chamada, trocada pelo teste

    def gravar(self, lista: list[dict]) -> int:
        gravadas = 0
        for inicio in range(0, len(lista), LOTE):
            pedido = {"op": "compras.gravar", "compras": lista[inicio:inicio + LOTE]}
            gravou, resultado = pedir(self.cliente, self.funcao, pedido, self.dormir)
            if not gravou:
                raise CompraNaoGravada(f"a Lambda {self.funcao} nao gravou o lote: {resultado}")
            gravadas += int(resultado["gravadas"])
        return gravadas


class GravadorMemoria:
    """O gravador do teste e da rodada local: guarda as linhas numa lista."""

    def __init__(self) -> None:
        self.linhas: list[dict] = []

    def gravar(self, lista: list[dict]) -> int:
        self.linhas.extend(lista)
        return len(lista)
