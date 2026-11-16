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
from datetime import datetime

from carga_mapa import evento

LOTE = 100
FUSO = "-03:00"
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


class GravadorLambda:
    """Chama a operação compras.gravar da Lambda banco, um lote por chamada."""

    def __init__(self, cliente_lambda, funcao: str) -> None:
        self.cliente = cliente_lambda
        self.funcao = funcao

    def gravar(self, lista: list[dict]) -> int:
        gravadas = 0
        for inicio in range(0, len(lista), LOTE):
            pedido = {"op": "compras.gravar", "compras": lista[inicio:inicio + LOTE]}
            resposta = self.cliente.invoke(FunctionName=self.funcao, InvocationType="RequestResponse",
                                           Payload=json.dumps(pedido, ensure_ascii=False).encode("utf-8"))
            corpo = resposta["Payload"].read()
            try:
                dado = json.loads(corpo)
            except ValueError:
                dado = None
            if resposta.get("FunctionError") or not isinstance(dado, dict) or not dado.get("ok"):
                motivo = dado.get("erro") if isinstance(dado, dict) else corpo[:300]
                raise CompraNaoGravada(f"a Lambda {self.funcao} nao gravou o lote: {motivo}")
            gravadas += int(dado["resultado"]["gravadas"])
        return gravadas


class GravadorMemoria:
    """O gravador do teste e da rodada local: guarda as linhas numa lista."""

    def __init__(self) -> None:
        self.linhas: list[dict] = []

    def gravar(self, lista: list[dict]) -> int:
        self.linhas.extend(lista)
        return len(lista)
