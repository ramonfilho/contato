"""As duas Lambdas da venda (tarefa 3 da captação, plano de 06/11/2026), num zip só, montado por
scripts/aws/montar_pacote_lambda.sh para Linux arm64 e python3.13.

1- contato.lambdas.banco.handler: a contato-venda-banco, dentro da VPC, com a lista fechada de operações no RDS.
2- contato.lambdas.porta.handler: a contato-venda-porta, fora da VPC, que neste ponto só tem a operação provar.

As duas leem a instância em CONTATO_INSTANCIA e respondem sempre {"ok": true, "op": ..., "resultado": ...} ou
{"ok": false, "op": ..., "erro": "Tipo: mensagem"}, sem senha, URL com senha ou chave na mensagem.
"""
from __future__ import annotations

import os

from contato.config import INSTANCIAS
from contato.guarda import sem_senha
from contato.porta_do_cpf import para_o_log

VARIAVEL_INSTANCIA = "CONTATO_INSTANCIA"
TAMANHO_MAXIMO_ERRO = 500


class EventoInvalido(ValueError):
    """Evento fora da lista fechada de operações ou com campo a mais."""


def instancia_do_ambiente() -> str:
    instancia = os.environ.get(VARIAVEL_INSTANCIA, "")
    if instancia not in INSTANCIAS:
        raise EventoInvalido(f"{VARIAVEL_INSTANCIA} ausente ou desconhecida: {instancia!r}")
    return instancia


def operacao(evento: object, permitidas: tuple[str, ...]) -> tuple[str, dict]:
    """A operação pedida e o resto do evento. Evento que não é objeto, ou operação fora da lista, é recusado."""
    if not isinstance(evento, dict):
        raise EventoInvalido("o evento tem de ser um objeto JSON com o campo op")
    op = evento.get("op")
    if op not in permitidas:
        raise EventoInvalido(f"operacao {op!r} fora de {list(permitidas)}")
    return str(op), {chave: valor for chave, valor in evento.items() if chave != "op"}


def ok(op: str, resultado: object) -> dict:
    return {"ok": True, "op": op, "resultado": resultado}


def falha(op: object, erro: BaseException) -> dict:
    texto = para_o_log(sem_senha(f"{type(erro).__name__}: {erro}"))[:TAMANHO_MAXIMO_ERRO]
    return {"ok": False, "op": op if isinstance(op, str) else None, "erro": texto}
