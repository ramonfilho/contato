"""Guarda de instância (desenho, seção 4): código igual, dado separado, e nenhum job toca o banco da outra.

A guarda roda na primeira linha de todo job, antes de o banco abrir, e recusa três coisas:
1- o caminho do banco que cita a outra instância (a venda abrindo ~/sistemas/partido/partido.db);
2- uma variável CONTATO_* do ambiente que cite a outra instância, no nome ou no valor
   (CONTATO_BANCO=~/sistemas/venda/venda.db com --instancia partido);
3- um banco cuja tabela meta diz que a dona é a outra instância.

O motivo é lei federal (Lei 9.504, art. 57-E, e Res. TSE 23.610, art. 31): o contato que a Bring Data
juntou nunca chega ao partido, e a lista do partido nunca serve à venda.

Linha de comando (sai 0 quando passa, 3 quando recusa):
    python -m contato.guarda venda ~/sistemas/venda/venda.db
"""
from __future__ import annotations

import os
import sqlite3
import sys
from collections.abc import Mapping
from pathlib import Path

from contato.config import INSTANCIAS

PREFIXO_AMBIENTE = "CONTATO_"


class BancoErrado(RuntimeError):
    """O banco, o caminho ou o ambiente pertencem a outra instância."""


def outras(instancia: str) -> list[str]:
    """As instâncias que não são a pedida. Instância desconhecida é recusada aqui mesmo."""
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r} (conhecidas: {', '.join(INSTANCIAS)})")
    return [outra for outra in INSTANCIAS if outra != instancia]


def conferir_caminho(instancia: str, caminho: Path | str) -> Path:
    """Recusa um caminho que cite outra instância. Devolve o caminho com o ~ expandido."""
    destino = Path(caminho).expanduser()
    texto = str(destino).lower()
    for outra in outras(instancia):
        if outra in texto:
            raise BancoErrado(f"a instancia {instancia} nao abre um caminho que cita {outra}: {destino}")
    return destino


def conferir_ambiente(instancia: str, ambiente: Mapping[str, str] | None = None) -> None:
    """Recusa rodar quando uma variável CONTATO_* cita outra instância, no nome ou no valor."""
    ambiente = os.environ if ambiente is None else ambiente
    for nome, valor in ambiente.items():
        if not nome.startswith(PREFIXO_AMBIENTE):
            continue
        for outra in outras(instancia):
            if outra in nome.lower() or outra in str(valor).lower():
                raise BancoErrado(f"a instancia {instancia} nao roda com {nome} no ambiente, que cita {outra}")


def caminho_de(con: sqlite3.Connection) -> str:
    return str(con.execute("PRAGMA database_list").fetchone()[2])


def dona_do_banco(con: sqlite3.Connection) -> str | None:
    """A instância gravada em meta, ou None num banco que ninguém reivindicou ainda."""
    try:
        linha = con.execute("SELECT valor FROM meta WHERE chave = 'instancia'").fetchone()
    except sqlite3.OperationalError:
        return None
    return None if linha is None else str(linha[0])


def conferir_banco(con: sqlite3.Connection, instancia: str) -> str | None:
    """Recusa um banco já reivindicado por outra instância. Devolve a dona atual (None quando vazio)."""
    dona = dona_do_banco(con)
    if dona is not None and dona != instancia:
        raise BancoErrado(f"o banco {caminho_de(con)} pertence a {dona}, e foi aberto em nome de {instancia}")
    return dona


def conferir(instancia: str, caminho: Path | str, ambiente: Mapping[str, str] | None = None) -> Path:
    """As três conferências de uma vez, sem abrir o banco para escrita. Devolve o caminho conferido."""
    conferir_ambiente(instancia, ambiente)
    destino = conferir_caminho(instancia, caminho)
    if destino.exists():
        con = sqlite3.connect(destino)
        try:
            conferir_banco(con, instancia)
        finally:
            con.close()
    return destino


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        print("uso: python -m contato.guarda <venda|partido> <caminho do banco>", file=sys.stderr)
        return 2
    instancia, caminho = args
    try:
        destino = conferir(instancia, caminho)
    except BancoErrado as erro:
        print(f"RECUSADO: {erro}", file=sys.stderr)
        return 3
    print(f"ok: a instancia {instancia} pode abrir {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
