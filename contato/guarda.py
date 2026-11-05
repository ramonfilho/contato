"""Guarda de instância (desenho, seção 4): código igual, dado separado, e nenhum job toca o banco da outra.

A guarda roda na primeira linha de todo job, antes de o banco abrir, e recusa três coisas:
1- o destino do banco que cita a outra instância (a venda abrindo postgresql://.../partido, ou, antes do
   porte, ~/sistemas/partido/partido.db);
2- uma variável CONTATO_* do ambiente que cite a outra instância, no nome ou no valor
   (CONTATO_BANCO=postgresql://.../venda com --instancia partido);
3- um banco cuja tabela meta diz que a dona é a outra instância.

O motivo é lei federal (Lei 9.504, art. 57-E, e Res. TSE 23.610, art. 31): o contato que a Bring Data
juntou nunca chega ao partido, e a lista do partido nunca serve à venda.

Desde a fase 1 do porte para Postgres (05/11/2026) o destino é a URL de conexão. A senha que vai dentro dela
nunca entra em mensagem de erro, log ou saída: sem_senha() a troca por *** antes de qualquer texto.

Linha de comando (sai 0 quando passa, 3 quando recusa):
    python -m contato.guarda venda postgresql://usuario@endereco:5432/venda
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

import psycopg

from contato.config import INSTANCIAS

PREFIXO_AMBIENTE = "CONTATO_"
_SENHA_NA_URL = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")
_SENHA_EM_CHAVE = re.compile(r"(password\s*=\s*)\S+")


class BancoErrado(RuntimeError):
    """O banco, o destino ou o ambiente pertencem a outra instância."""


def sem_senha(destino: str | Path) -> str:
    """A URL (ou a conninfo chave=valor) com a senha trocada por ***. Caminho de arquivo volta como está."""
    texto = str(destino)
    texto = _SENHA_NA_URL.sub(r"\1***@", texto)
    return _SENHA_EM_CHAVE.sub(r"\1***", texto)


def outras(instancia: str) -> list[str]:
    """As instâncias que não são a pedida. Instância desconhecida é recusada aqui mesmo."""
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r} (conhecidas: {', '.join(INSTANCIAS)})")
    return [outra for outra in INSTANCIAS if outra != instancia]


def conferir_caminho(instancia: str, caminho: Path | str) -> Path | str:
    """Recusa um destino (URL do Postgres ou caminho) que cite outra instância.

    Devolve a URL como texto, ou o caminho com o ~ expandido quando não é URL."""
    texto = str(caminho)
    destino: Path | str = texto if "://" in texto or "=" in texto else Path(texto).expanduser()
    minusculo = str(destino).lower()
    for outra in outras(instancia):
        if outra in minusculo:
            raise BancoErrado(f"a instancia {instancia} nao abre um destino que cita {outra}: {sem_senha(destino)}")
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


def destino_de(bruta: psycopg.Connection) -> str:
    """O endereço do banco de uma conexão do psycopg, sem senha: postgresql://usuario@host:porta/banco."""
    info = bruta.info
    usuario = f"{info.user}@" if info.user else ""
    return f"postgresql://{usuario}{info.host}:{info.port}/{info.dbname}"


def caminho_de(con) -> str:
    """O destino do banco aberto, sem senha (o que vai em log e em erro)."""
    destino = getattr(con, "destino", None)
    if destino:
        return str(destino)
    bruta = getattr(con, "bruta", con)
    return destino_de(bruta)


def dona_do_banco(con) -> str | None:
    """A instância gravada em meta, ou None num banco que ninguém reivindicou ainda (ou sem a tabela meta)."""
    if con.execute("SELECT to_regclass('meta')").fetchone()[0] is None:
        return None
    linha = con.execute("SELECT valor FROM meta WHERE chave = 'instancia'").fetchone()
    return None if linha is None else str(linha[0])


def conferir_banco(con, instancia: str) -> str | None:
    """Recusa um banco já reivindicado por outra instância. Devolve a dona atual (None quando vazio)."""
    dona = dona_do_banco(con)
    if dona is not None and dona != instancia:
        raise BancoErrado(f"o banco {caminho_de(con)} pertence a {dona}, e foi aberto em nome de {instancia}")
    return dona


def conferir(instancia: str, caminho: Path | str, ambiente: Mapping[str, str] | None = None) -> Path | str:
    """As três conferências de uma vez, sem escrever no banco. Devolve o destino conferido."""
    conferir_ambiente(instancia, ambiente)
    destino = conferir_caminho(instancia, caminho)
    if isinstance(destino, str):
        from contato.db import Conexao  # aqui dentro: db importa guarda

        try:
            bruta = psycopg.connect(destino, autocommit=True)
        except psycopg.Error as erro:
            raise BancoErrado(f"nao deu para abrir {sem_senha(destino)}: {erro}") from None
        try:
            conferir_banco(Conexao(bruta, sem_senha(destino)), instancia)
        finally:
            bruta.close()
    return destino


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        print("uso: python -m contato.guarda <venda|partido> <URL do banco>", file=sys.stderr)
        return 2
    instancia, caminho = args
    try:
        destino = conferir(instancia, caminho)
    except BancoErrado as erro:
        print(f"RECUSADO: {erro}", file=sys.stderr)
        return 3
    print(f"ok: a instancia {instancia} pode abrir {sem_senha(destino)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
