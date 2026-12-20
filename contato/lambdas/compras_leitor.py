"""A Lambda carga-mapa-compras-leitor: os leitores do portal federal de compras, FORA da rede privada (18/12/2026).

Entrada: um evento {"op": ..., ...}. O relógio da nuvem manda {"op": "compras.ler"} todo dia, {"op": "plano.rotina", "modo":
"mensal"} no dia 1 de cada mês e {"op": "plano.rotina", "modo": "anual"} em 2 de janeiro. O disparo simulado é o mesmo evento
mandado à mão (`aws lambda invoke`), e ele aceita "hoje" (AAAA-MM-DD) para simular outro dia. A rotina do plano (`plano.rotina`)
lê, depois do portal federal, o PDF do plano no site da prefeitura e grava a secretaria de cada linha. A mesma leitura sozinha é
{"op": "plano.secretarias", "hoje": "AAAA-MM-DD"}. A leitura dos documentos das compras (pacote 1 do item 9) é {"op": "compras.documentos"}.
A baixa na hora (item 0.1.13, 20/12/2026) é {"op": "compras.baixar_na_hora", "tipo": ..., "compras": [...]}, que a tela dispara sem esperar
(InvocationType Event) quando a compra de fora mais parecida não tem arquivo lido. Ela usa a trava "na_hora" em vez da trava do leitor (a
rodada da noite não a segura) e nunca levanta erro, para a AWS não repetir a chamada sozinha: o resultado e o motivo da parada vão ao log.
O que acontece: esta função não tem rede privada, banco nem segredo. Pede ao banco do piloto a lista de órgãos do cliente (tabela
orgao_do_cliente) no começo de cada chamada, e na leitura do município grava também as compras de órgão fora da lista e, no
fim, pede a classificação (inclui sozinha o órgão municipal do Poder Executivo, manda o resto à lista de dúvida). Lê o portal (contato/compras_leitor.py) e grava
chamando a carga-mapa-compras-banco, a única que abre o banco do piloto. O papel dela só pode chamar essa função.
Saída: {"ok": true, "op": ..., "resultado": {..., "completo": true|false, "pendentes": [...]}}. Quando falha, levanta o erro (a
invocação fica marcada como falha no CloudWatch), com o motivo sem segredo.
"""
from __future__ import annotations

import os
import sys
import time

from contato import baixa_na_hora, compras_leitor, config
from contato.lambdas import EventoInvalido, falha, ok, operacao

INSTANCIA = "compras"
NOME_DA_TRAVA = "leitor"


def baixar_na_hora(evento: dict, contexto: object = None) -> dict:
    """A baixa das 3 compras de fora (contato/baixa_na_hora.py). Toda falha volta como resposta e vai ao log, sem levantar: a chamada
    assíncrona que levanta erro a AWS repete duas vezes, e repetir depois de uma recusa do portal seria pedir de novo depois do 429."""
    op = baixa_na_hora.OP
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        _, argumentos = operacao(evento, (op,))
        cliente = compras_leitor.cliente_da_config(config.carregar(INSTANCIA))
        pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
        dono = str(getattr(contexto, "aws_request_id", None) or f"local-{os.getpid()}-{time.time_ns()}")
        resultado = baixa_na_hora.rodar(argumentos, pedir, dono=dono)
        print(f"[compras-leitor] {op}: baixadas {resultado['baixadas']}, ja tinha {resultado['ja_tinha']}, parou: {resultado['parou']}, "
              f"{resultado['pedidos_ao_portal']} pedidos em {resultado['segundos']} s", file=sys.stderr, flush=True)
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo e sem nova tentativa da AWS
        resposta = falha(op, erro)
        print(f"[compras-leitor] {op}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    if op == baixa_na_hora.OP:
        return baixar_na_hora(evento, contexto)
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        op, argumentos = operacao(evento, compras_leitor.OPERACOES)
        cliente = compras_leitor.cliente_da_config(config.carregar(INSTANCIA))
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        vale_s = restante() / 1000 if callable(restante) else compras_leitor.TEMPO_PADRAO_S
        prazo = compras_leitor.Prazo(vale_s)
        pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
        dono = str(getattr(contexto, "aws_request_id", None) or f"local-{os.getpid()}-{time.time_ns()}")
        # Uma rodada por vez (18/12/2026): o aws cli repetiu uma chamada longa e a leitura rodou três vezes juntas.
        trava = pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": dono,
                                                 "segundos": max(30, min(1200, int(vale_s) + 15))})
        if not trava["pegou"]:
            raise RuntimeError(f"ja ha uma rodada do leitor em andamento ({trava['dono']}): esta foi recusada e nada foi lido")
        try:
            cliente = compras_leitor.com_orgaos_do_banco(cliente, pedir)  # a lista de órgãos mora no banco do piloto
            try:
                resultado = compras_leitor.rodar(op, argumentos, cliente, pedir, prazo=prazo)
            except ValueError as erro:
                raise EventoInvalido(str(erro)) from None
        finally:
            try:
                pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": dono})
            except Exception as erro:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
                print(f"[compras-leitor] a trava nao foi solta ({type(erro).__name__}): vence sozinha", file=sys.stderr, flush=True)
        if not resultado["completo"]:
            print(f"[compras-leitor] {op} ficou pela metade, faltam {len(resultado['pendentes'])}: a proxima chamada continua", file=sys.stderr, flush=True)
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
        resposta = falha(op, erro)
        print(f"[compras-leitor] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        raise RuntimeError(resposta["erro"]) from None
