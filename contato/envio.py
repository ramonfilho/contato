"""Envio idempotente (engenharia, seção 3.3): a chave única nasce antes de a mensagem sair.

A chave é sha256(instancia, pessoa_id, canal, passo), gravada em mensagem.chave_envio e em
fila_envio.chave_envio, as duas UNIQUE. Registrar a mesma mensagem duas vezes falha na restrição
antes de chegar a qualquer remetente. Os estados de mensagem.estado são fila, enviando, enviada e
falhou. O remetente (a escrever) marca enviando antes de enviar e enviada depois, com a
referência da plataforma, e um enviando com mais de 10 minutos é conferido na plataforma antes
de qualquer repetição.
"""
from __future__ import annotations

import hashlib
import sqlite3

from contato import db

ESTADOS = ("fila", "enviando", "enviada", "falhou")
SEPARADOR = "\x1f"


class EnvioDuplicado(RuntimeError):
    """A mesma pessoa, canal e passo já têm mensagem registrada nesta instância."""


def chave_envio(instancia: str, pessoa_id: int, canal: str, passo: str) -> str:
    partes = {"instancia": instancia, "canal": canal, "passo": passo}
    for nome, valor in partes.items():
        if not isinstance(valor, str) or not valor.strip():
            raise ValueError(f"{nome} vazio na chave de envio")
    bruto = SEPARADOR.join([instancia, str(int(pessoa_id)), canal, passo])
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def registrar(
    con: sqlite3.Connection,
    *,
    pessoa_id: int,
    canal: str,
    passo: str,
    texto: str,
    conta_id: int | None = None,
    oportunidade_id: int | None = None,
    canal_pessoa_id: int | None = None,
    gerado_por: str = "molde",
    agendada_para: str | None = None,
) -> int:
    """Grava a mensagem no estado fila e a põe em fila_envio. Devolve o id da mensagem."""
    instancia = db.instancia_do_banco(con)
    if instancia is None:
        raise db.BancoErrado("banco sem instancia em meta: abra pelo db.conectar")
    chave = chave_envio(instancia, pessoa_id, canal, passo)
    agora = db.agora_iso()
    try:
        with db.escrever(con):
            cursor = con.execute(
                "INSERT INTO mensagem (chave_envio, oportunidade_id, pessoa_id, canal_pessoa_id, conta_id, "
                "canal, passo, texto, gerado_por, estado, agendada_para, criada_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'fila', ?, ?)",
                (
                    chave,
                    oportunidade_id,
                    pessoa_id,
                    canal_pessoa_id,
                    conta_id,
                    canal,
                    passo,
                    texto,
                    gerado_por,
                    agendada_para,
                    agora,
                ),
            )
            mensagem_id = int(cursor.lastrowid)
            con.execute(
                "INSERT INTO fila_envio (chave_envio, mensagem_id, canal, proxima_em, criada_em) "
                "VALUES (?, ?, ?, ?, ?)",
                (chave, mensagem_id, canal, agendada_para or agora, agora),
            )
    except sqlite3.IntegrityError as erro:
        raise EnvioDuplicado(
            f"ja existe mensagem para pessoa {pessoa_id}, canal {canal}, passo {passo} (chave {chave[:12]})"
        ) from erro
    return mensagem_id
