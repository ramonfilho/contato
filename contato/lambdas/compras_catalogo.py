"""A Lambda carga-mapa-compras-catalogo: a carga semanal do catálogo federal de itens, FORA da rede privada (19/12/2026).

Entrada: o relógio de sábado e domingo chama com {"op": "catalogo.carregar"} (o disparo simulado é o mesmo evento, mandado com `aws lambda invoke`).
O que acontece: esta função não tem rede privada, banco nem segredo. Ela baixa o catmat.csv e o catser.csv da fonte oficial em fluxo, converte,
e grava pela carga-mapa-compras-banco, nas operações catalogo.abrir, catalogo.gravar e catalogo.fechar (contato/catalogo_federal_nuvem.py). O papel dela
só pode chamar essa função. Versão da fonte que já foi carregada termina sem baixar nada, e carga que o tempo cortou continua na passada seguinte.
Saída: {"ok": true, "op": "catalogo.carregar", "resultado": {"servico": {...}, "material": {...}}}. Quando falha, levanta o erro (a invocação fica
marcada como falha no CloudWatch), com o motivo sem segredo.
"""
from __future__ import annotations

import os
import sys

from contato import catalogo_federal_nuvem
from contato.lambdas import falha, ok, operacao

INSTANCIA = "compras"
OPERACOES = ("catalogo.carregar",)


def handler(evento: object = None, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        op, _ = operacao(evento, OPERACOES)
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        resultado = catalogo_federal_nuvem.rotina(restante_s=(lambda: restante() / 1000) if callable(restante) else None, instancia=INSTANCIA,
                                                  origem="relogio" if isinstance(evento, dict) and evento.get("origem") == "relogio" else "manual")
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
        resposta = falha(op, erro)
        print(f"[compras-catalogo] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        raise RuntimeError(resposta["erro"]) from None
