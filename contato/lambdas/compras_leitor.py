"""A Lambda carga-mapa-compras-leitor: os leitores do portal federal de compras, FORA da rede privada (18/12/2026).

Entrada: um evento {"op": ..., ...}. O relógio da nuvem manda {"op": "compras.noite"} todo dia às 03:30 (a cadeia da noite: lê as compras, lê as atas de registro de preços, lê os
documentos e liga o plano à compra e ao contrato, depois da cópia das 03:00; {"op": "compras.ler"} segue valendo à mão para ler só as compras), {"op": "plano.rotina", "modo":
"mensal"} no dia 1 de cada mês e {"op": "plano.rotina", "modo": "anual"} em 2 de janeiro. O disparo simulado é o mesmo evento
mandado à mão (`aws lambda invoke`), e ele aceita "hoje" (AAAA-MM-DD) para simular outro dia. A rotina do plano (`plano.rotina`)
lê, depois do portal federal, o PDF do plano no site da prefeitura e grava a secretaria de cada linha. A mesma leitura sozinha é
{"op": "plano.secretarias", "hoje": "AAAA-MM-DD"}. A leitura dos documentos das compras (pacote 1 do item 9) é {"op": "compras.documentos"}.
O que acontece: esta função não tem rede privada, banco nem segredo. Lê o portal (contato/compras_leitor.py) e grava
chamando a carga-mapa-compras-banco, a única que abre o banco do piloto. O papel dela só pode chamar essa função.
Saída: {"ok": true, "op": ..., "resultado": {..., "completo": true|false, "pendentes": [...]}}. Quando falha, levanta o erro (a
invocação fica marcada como falha no CloudWatch), com o motivo sem segredo.
"""
from __future__ import annotations

import os
import sys

from contato import compras_leitor, config
from contato.lambdas import EventoInvalido, falha, ok, operacao

INSTANCIA = "compras"


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        op, argumentos = operacao(evento, compras_leitor.OPERACOES)
        cliente = compras_leitor.cliente_da_config(config.carregar(INSTANCIA))
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        prazo = compras_leitor.Prazo(restante() / 1000 if callable(restante) else compras_leitor.TEMPO_PADRAO_S)
        pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
        try:
            resultado = compras_leitor.rodar(op, argumentos, cliente, pedir, prazo=prazo)
        except ValueError as erro:
            raise EventoInvalido(str(erro)) from None
        if not resultado["completo"]:
            print(f"[compras-leitor] {op} ficou pela metade, faltam {len(resultado['pendentes'])}: a proxima chamada continua", file=sys.stderr, flush=True)
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
        resposta = falha(op, erro)
        print(f"[compras-leitor] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        raise RuntimeError(resposta["erro"]) from None
