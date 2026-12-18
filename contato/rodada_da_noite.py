"""O registro da rodada da noite do piloto de compras (item 9 do sistema 1, pacote 5, 18/12/2026).

Para que serve: a cadeia noturna liga a linha do plano à compra e ao contrato só depois de a cópia dos contratos, a leitura das compras e a
leitura dos documentos terem rodado no dia. Este registro é onde cada passo diz que rodou, e é de onde o painel do item 10 lê "a data da
rodada". Uma linha por dia e passo, regravada no mesmo dia por ON CONFLICT (o papel da nuvem não tem DELETE).
Entrada: o dia (AAAA-MM-DD, de Brasília), o passo, o estado ("completo", "parcial" ou "parou") e o detalhe (as contagens do passo).
Saída: marcar grava e devolve a linha. estado devolve os passos do dia na ordem da cadeia, e os que ainda não rodaram aparecem como null.
"""
from __future__ import annotations

import json
import re
from typing import Any

from contato import db

PASSOS = ("copia", "compras", "atas", "documentos", "ligacao_pela_prova", "candidatos")
ESTADOS = ("completo", "parcial", "parou")
DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAXIMO_DO_DETALHE_BYTES = 8000


def _conferir(dia: Any, passo: Any = None) -> None:
    if not isinstance(dia, str) or not DIA.match(dia):
        raise ValueError("dia tem de ser uma data AAAA-MM-DD")
    if passo is not None and passo not in PASSOS:
        raise ValueError(f"passo tem de ser um de {list(PASSOS)}")


def marcar(con: db.Conexao, dia: str, passo: str, estado: str, detalhe: dict | None = None, agora: str | None = None) -> dict:
    from contato.banco_do_piloto import agora_iso
    _conferir(dia, passo)
    if estado not in ESTADOS:
        raise ValueError(f"estado tem de ser um de {list(ESTADOS)}")
    texto = json.dumps(detalhe or {}, ensure_ascii=False, sort_keys=True)
    if len(texto.encode("utf-8")) > MAXIMO_DO_DETALHE_BYTES:
        raise ValueError(f"detalhe passa de {MAXIMO_DO_DETALHE_BYTES} bytes")
    agora = agora or agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO rodada_da_noite (dia, passo, estado, detalhe, atualizada_em) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (dia, passo) DO UPDATE SET estado = EXCLUDED.estado, detalhe = EXCLUDED.detalhe, atualizada_em = EXCLUDED.atualizada_em",
            (dia, passo, estado, texto, agora))
    return {"dia": dia, "passo": passo, "estado": estado, "atualizada_em": agora}


def estado(con: db.Conexao, dia: str) -> dict:
    _conferir(dia)
    achados = {r[0]: {"estado": r[1], "detalhe": json.loads(r[2]), "atualizada_em": r[3]} for r in (tuple(x) for x in con.execute(
        "SELECT passo, estado, detalhe, atualizada_em FROM rodada_da_noite WHERE dia = %s", (dia,)).fetchall())}
    return {"dia": dia, "passos": {p: achados.get(p) for p in PASSOS}}
