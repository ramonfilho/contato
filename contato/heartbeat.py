"""Batimento por job (engenharia, seção 3.7): a tabela heartbeat guarda, por job e instância, a hora da
última rodada boa, a hora da última falha e quantas falhas seguidas.

Todo job grava uma linha ao terminar, pelo contato.jobs.base. O guarda das 07:00 (tarefa 4.5 do
roadmap) lê a tabela para avisar falha dupla (falhas_seguidas >= 2) e silêncio (job que deveria ter
rodado ontem e não tem ultima_ok de ontem).
"""
from __future__ import annotations

import sqlite3

from contato import db


def registrar(con: sqlite3.Connection, job: str, instancia: str, *, ok: bool, quando: str | None = None) -> None:
    """Rodada boa zera as falhas seguidas e grava ultima_ok. Falha grava ultima_falha e soma uma."""
    quando = quando or db.agora_iso()
    with db.escrever(con):
        if ok:
            con.execute(
                "INSERT INTO heartbeat (job, instancia, ultima_ok, falhas_seguidas) VALUES (?, ?, ?, 0) "
                "ON CONFLICT(job, instancia) DO UPDATE SET ultima_ok = excluded.ultima_ok, falhas_seguidas = 0",
                (job, instancia, quando),
            )
        else:
            con.execute(
                "INSERT INTO heartbeat (job, instancia, ultima_falha, falhas_seguidas) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(job, instancia) DO UPDATE SET ultima_falha = excluded.ultima_falha, "
                "falhas_seguidas = heartbeat.falhas_seguidas + 1",
                (job, instancia, quando),
            )


def ler(con: sqlite3.Connection, job: str, instancia: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM heartbeat WHERE job = ? AND instancia = ?", (job, instancia)).fetchone()


def do_dia(con: sqlite3.Connection, job: str, instancia: str, dia: str) -> bool:
    """True quando a última rodada boa do job foi no dia pedido (AAAA-MM-DD)."""
    linha = ler(con, job, instancia)
    return linha is not None and linha["ultima_ok"] is not None and str(linha["ultima_ok"]).startswith(dia)
