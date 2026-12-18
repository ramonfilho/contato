"""A trava que faz a função dos leitores recusar uma segunda rodada enquanto a primeira está viva (18/12/2026).

Entrada: o nome da trava, quem a pede (o id da invocação) e por quantos segundos ela vale (o tempo que resta à função).
Processamento: uma linha por nome em trava_do_leitor. Pegar é um INSERT que, se a linha existe, só a toma quando a dona anterior
já venceu (`ate` no passado). Soltar põe `ate` no passado, só se quem solta é a dona. Tudo numa instrução só, então duas
chamadas ao mesmo tempo não pegam as duas.
Saída: pegar devolve {"pegou": bool, "dono": quem segura}, soltar devolve {"soltou": bool}.
"""
from __future__ import annotations

from typing import Any

from contato import db

SEGUNDOS_MINIMOS = 10
SEGUNDOS_MAXIMOS = 1200


def pegar(con: db.Conexao, nome: str, dono: str, segundos: int) -> dict[str, Any]:
    if not isinstance(segundos, int) or isinstance(segundos, bool) or not SEGUNDOS_MINIMOS <= segundos <= SEGUNDOS_MAXIMOS:
        raise ValueError(f"segundos entre {SEGUNDOS_MINIMOS} e {SEGUNDOS_MAXIMOS}")
    if not isinstance(dono, str) or not 1 <= len(dono) <= 120 or not isinstance(nome, str):
        raise ValueError("dono de 1 a 120 caracteres e nome em texto")
    linha = con.execute(
        "INSERT INTO trava_do_leitor (nome, dono, desde, ate) VALUES (%s, %s, now(), now() + make_interval(secs => %s)) "
        "ON CONFLICT (nome) DO UPDATE SET dono = EXCLUDED.dono, desde = now(), ate = EXCLUDED.ate "
        "WHERE trava_do_leitor.ate < now() RETURNING dono", (nome, dono, segundos)).fetchone()
    if linha is not None:
        return {"pegou": True, "dono": dono}
    atual = con.execute("SELECT dono FROM trava_do_leitor WHERE nome = %s", (nome,)).fetchone()
    return {"pegou": False, "dono": atual["dono"] if atual else None}


def soltar(con: db.Conexao, nome: str, dono: str) -> dict[str, Any]:
    linha = con.execute("UPDATE trava_do_leitor SET ate = now() - interval '1 second' WHERE nome = %s AND dono = %s AND ate >= now() "
                        "RETURNING nome", (nome, dono)).fetchone()
    return {"soltou": linha is not None}
