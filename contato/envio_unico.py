"""O envio que a pessoa faz na tela grava uma vez só, mesmo quando chega duas vezes ao banco (28/12/2026).

Para que serve: quando o sistema não responde, a página guarda o que a pessoa escreveu e manda de novo sozinha. A primeira vez pode ter sido gravada, com a resposta perdida no
caminho. A segunda não grava outra linha, e recebe a resposta da primeira.
Entrada: o número que a página dá ao envio (o campo ui_envio do pacote de interface), a operação e os argumentos dela.
O que acontece: o resumo dos três entra na tabela envio_da_tela na mesma transação do que a pessoa gravou, aberta por acesso_do_piloto.acao_do_usuario. Ficam os dois, ou nenhum.
Saída: a resposta da operação. Quem usa: contato/lambdas/compras_banco.py (executar) e contato/tela_do_piloto.py (Fonte). Como se prova: tests/test_envio_unico.py.

A tela importa este arquivo, e o pacote dela não leva o psycopg: ele só é importado onde o banco é usado."""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from collections.abc import Callable
from typing import Any

# O que a pessoa grava pela tela. O pedido.abrir fica de fora: ele já reconhece o envio repetido pelo número da página (processo_da_compra.abrir_pedido).
GRAVACOES = frozenset({
    "acesso.apagar_conta", "acesso.criar_usuario", "acesso.identificar_usuario", "acesso.mudar_usuario", "acesso.nomear_aprovador", "complemento.confirmar", "complemento.confirmar_linha",
    "complemento.responder_medidas", "compra.andar", "compra.anotar", "compra.anotar_a_obra", "compra.deixar_pronta", "compra.justificar", "compra.mudar_a_forma", "compra.mudar_o_tipo", "compras_para_escolher.escolher", "consultadas.anotar", "documento.comecar", "documento.corrigir_parte",
    "documento.desfazer_troca", "documento.devolver_o_termo", "documento.escrever_parte_de_novo", "documento.responder", "documento.trocar_dado", "precos.anotar", "precos.justificar_todas", "precos.pedir_de_novo"})
NUMERO = re.compile(r"[A-Za-z0-9-]{16,64}")
ESPERA_DA_PRIMEIRA_S = 1.0      # a primeira vez acabou de gravar, e a resposta dela entra em seguida


class JaGravado(Exception):
    """Este envio já está no banco. A transação que se abriu é desfeita, e nada é gravado outra vez."""


def chave(numero: str, op: str, argumentos: dict) -> str:
    return hashlib.sha256(json.dumps([numero, op, argumentos], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _a_resposta(con: Any, qual: str) -> Any:
    linha = con.execute("SELECT resposta FROM envio_da_tela WHERE chave = %s", (qual,)).fetchone()
    return linha["resposta"] if linha else None


def uma_vez(con: Any, numero: str, op: str, argumentos: dict, gravar: Callable[[], Any]) -> Any:
    """Roda a gravação, ou devolve o que ela respondeu da primeira vez. Sem a resposta guardada (a função morreu entre gravar e responder), volta {"repetido": True},
    e a tela abre a página que mostra o que ficou gravado."""
    import psycopg
    from psycopg.types.json import Jsonb

    qual = chave(numero, op, argumentos)
    try:
        resposta = _a_resposta(con, qual)
    except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege):      # nos minutos entre o código novo e a migração 0071
        return gravar()
    if resposta is not None:
        return resposta
    con.envio = qual
    try:
        resposta = gravar()
    except JaGravado:
        fim = time.monotonic() + ESPERA_DA_PRIMEIRA_S
        while (resposta := _a_resposta(con, qual)) is None and time.monotonic() < fim:
            time.sleep(0.05)
        return {"repetido": True} if resposta is None else resposta
    finally:
        con.envio = None
    # o redator já foi chamado na primeira vez, e o envio repetido não o chama outra. A escrita que parou é retomada pela página do documento (documentos_do_processo.retomar)
    guardada = {**resposta, "chamar": False} if isinstance(resposta, dict) and resposta.get("chamar") else resposta
    if isinstance(guardada, dict):      # complemento.confirmar devolve o pedido inteiro, com o endereço e o motivo. A tela não lê isso, e o que a pessoa escreveu não fica guardado aqui
        guardada = {k: v for k, v in guardada.items() if k not in ("pedido", "escrever")}          # o documento que nasceu já foi mandado escrever na primeira vez
    with contextlib.suppress(psycopg.Error):       # a gravação já está feita, e a falha aqui não vira erro para a pessoa
        con.execute("UPDATE envio_da_tela SET resposta = %s WHERE chave = %s", (Jsonb(guardada, dumps=lambda r: json.dumps(r, ensure_ascii=False, default=str)), qual))
    return resposta


def marcar(con: Any) -> None:
    """No começo da transação da pessoa. Só a primeira transação da operação leva a marca. O envio repetido que chega junto espera a primeira vez terminar."""
    qual, con.envio = getattr(con, "envio", None), None
    if qual and con.execute("INSERT INTO envio_da_tela (chave) VALUES (%s) ON CONFLICT DO NOTHING RETURNING chave", (qual,)).fetchone() is None:
        raise JaGravado
