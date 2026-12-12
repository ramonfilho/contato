"""Batimento por job (engenharia, seção 3.7): por job, a hora da última rodada boa, a hora da última
falha e quantas falhas seguidas.

Desde a revisão do banco de 23/10/2026 o batimento não é mais uma tabela. É a visão heartbeat da
migração 0001, calculada das linhas de historico_de_execucao_dos_programas_com_custo_e_erro que o molde (contato/jobs/base.py) grava em toda rodada.
Uma fonte só: a rodada que ficou em historico_de_execucao_dos_programas_com_custo_e_erro é a rodada que o batimento enxerga. O guarda das 07:00
(tarefa 4.5 do roadmap) lê esta visão para avisar falha dupla (falhas_seguidas >= 2) e silêncio (job
que deveria ter rodado ontem e não tem ultima_ok de ontem).
"""
from __future__ import annotations

from contato import db


def ler(con: db.Conexao, job: str, instancia: str) -> db.Linha | None:
    return con.execute("SELECT * FROM heartbeat WHERE job = %s AND instancia = %s", (job, instancia)).fetchone()


def do_dia(con: db.Conexao, job: str, instancia: str, dia: str) -> bool:
    """True quando a última rodada boa do job foi no dia pedido (AAAA-MM-DD)."""
    linha = ler(con, job, instancia)
    return linha is not None and linha["ultima_ok"] is not None and str(linha["ultima_ok"]).startswith(dia)
