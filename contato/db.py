"""Banco de cada instância: SQLite em WAL, um escritor por vez, migrações numeradas.

Uso nos jobs:
    from contato import config, db
    cfg = config.carregar("venda")
    con = db.conectar(cfg)               # abre, reivindica ou confere a instância, aplica o que falta
    with db.escrever(con):               # BEGIN IMMEDIATE ... COMMIT, ou ROLLBACK quando dá erro
        con.execute("INSERT ...")

Linha de comando:
    python -m contato.db migrar venda    aplica as migrações que faltam e imprime a versão
    python -m contato.db versao venda    só imprime a versão do esquema

Regras (engenharia, seção 3.2, e desenho, seção 4):
- journal_mode=WAL e busy_timeout de 30 segundos, para que dois jobs da mesma instância esperem
  em vez de falhar, e BEGIN IMMEDIATE em toda escrita, para que só um escreva por vez.
- O esquema vive em contato/migrations/NNNN_nome.sql, aplicado na ordem, sem salto, e o número
  fica em schema_version. Cada migração roda inteira numa transação: ou entra, ou não entra.
- A tabela meta guarda a instância dona do banco. Abrir o banco de uma instância em nome da
  outra é recusado, e um caminho ou uma variável CONTATO_* que cite a outra instância também.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import sqlite3
import sys
from pathlib import Path

from contato import __version__
from contato.config import INSTANCIAS, Config, carregar

PASTA_MIGRACOES = Path(__file__).resolve().parent / "migrations"
BUSY_TIMEOUT_MS = 30_000
PADRAO_MIGRACAO = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

BOOTSTRAP = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS schema_version (
  versao INTEGER PRIMARY KEY,
  nome TEXT NOT NULL,
  aplicada_em TEXT NOT NULL,
  pacote TEXT
);
CREATE TABLE IF NOT EXISTS meta (
  chave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);
COMMIT;
"""


class BancoErrado(RuntimeError):
    """O banco, o caminho ou o ambiente pertencem a outra instância."""


class MigracaoInvalida(RuntimeError):
    """Arquivo de migração fora do padrão, ou numeração com salto ou repetição."""


def agora_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _outras(instancia: str) -> list[str]:
    return [outra for outra in INSTANCIAS if outra != instancia]


def guarda_caminho(instancia: str, caminho: Path) -> None:
    """Recusa um caminho que cite outra instância (venda abrindo partido.db, por exemplo)."""
    texto = str(caminho).lower()
    for outra in _outras(instancia):
        if outra in texto:
            raise BancoErrado(f"a instancia {instancia} nao abre um caminho que cita {outra}: {caminho}")


def guarda_ambiente(instancia: str) -> None:
    """Recusa rodar quando uma variável CONTATO_* do ambiente cita outra instância."""
    for nome, valor in os.environ.items():
        if not nome.startswith("CONTATO_"):
            continue
        for outra in _outras(instancia):
            if outra in nome.lower() or outra in valor.lower():
                raise BancoErrado(f"a instancia {instancia} nao roda com {nome} no ambiente, que cita {outra}")


def conectar(
    cfg_ou_instancia: Config | str,
    caminho: Path | str | None = None,
    *,
    migrar_ao_abrir: bool = True,
    pasta_migracoes: Path = PASTA_MIGRACOES,
) -> sqlite3.Connection:
    """Abre o banco da instância com WAL e busy_timeout, confere a dona e aplica as migrações."""
    if isinstance(cfg_ou_instancia, Config):
        instancia = cfg_ou_instancia.instancia
        destino = cfg_ou_instancia.banco if caminho is None else Path(caminho)
    else:
        instancia = str(cfg_ou_instancia)
        if caminho is None:
            raise BancoErrado("passe a Config da instancia, ou o nome dela mais o caminho do banco")
        destino = Path(caminho)
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r}")
    destino = destino.expanduser()
    guarda_ambiente(instancia)
    guarda_caminho(instancia, destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(destino, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(BOOTSTRAP)
    _reivindicar(con, instancia)
    if migrar_ao_abrir:
        migrar(con, pasta_migracoes)
    return con


def caminho_do_banco(con: sqlite3.Connection) -> str:
    return str(con.execute("PRAGMA database_list").fetchone()[2])


def instancia_do_banco(con: sqlite3.Connection) -> str | None:
    linha = con.execute("SELECT valor FROM meta WHERE chave = 'instancia'").fetchone()
    return None if linha is None else str(linha[0])


def _reivindicar(con: sqlite3.Connection, instancia: str) -> None:
    """O primeiro a abrir um banco vazio o marca como seu. Depois disso, só a dona entra."""
    with escrever(con):
        dona = instancia_do_banco(con)
        if dona is None:
            con.execute("INSERT INTO meta (chave, valor) VALUES ('instancia', ?)", (instancia,))
            con.execute("INSERT INTO meta (chave, valor) VALUES ('criado_em', ?)", (agora_iso(),))
            con.execute("INSERT INTO meta (chave, valor) VALUES ('criado_por', ?)", (f"contato {__version__}",))
        elif dona != instancia:
            raise BancoErrado(f"o banco {caminho_do_banco(con)} pertence a {dona}, e foi aberto em nome de {instancia}")


@contextlib.contextmanager
def escrever(con: sqlite3.Connection):
    """BEGIN IMMEDIATE no começo, COMMIT no fim, ROLLBACK quando o bloco levanta exceção."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def listar_migracoes(pasta: Path = PASTA_MIGRACOES) -> list[tuple[int, str, Path]]:
    """Os arquivos NNNN_nome.sql da pasta, em ordem, com a numeração conferida (1, 2, 3, sem salto)."""
    itens = []
    for arquivo in sorted(Path(pasta).glob("*.sql")):
        casou = PADRAO_MIGRACAO.match(arquivo.name)
        if not casou:
            raise MigracaoInvalida(f"nome fora do padrao NNNN_nome.sql: {arquivo.name}")
        itens.append((int(casou.group(1)), casou.group(2), arquivo))
    numeros = [numero for numero, _, _ in itens]
    if numeros != list(range(1, len(numeros) + 1)):
        raise MigracaoInvalida(f"numeracao com salto ou repeticao em {pasta}: {numeros}")
    return itens


def versao_atual(con: sqlite3.Connection) -> int:
    return int(con.execute("SELECT COALESCE(MAX(versao), 0) FROM schema_version").fetchone()[0])


def migrar(con: sqlite3.Connection, pasta: Path = PASTA_MIGRACOES) -> list[int]:
    """Aplica, uma a uma e cada uma na própria transação, as migrações acima da versão atual."""
    con.executescript(BOOTSTRAP)
    aplicadas: list[int] = []
    atual = versao_atual(con)
    for numero, nome, arquivo in listar_migracoes(pasta):
        if numero <= atual:
            continue
        script = "\n".join(
            [
                "BEGIN IMMEDIATE;",
                arquivo.read_text(encoding="utf-8"),
                "INSERT INTO schema_version (versao, nome, aplicada_em, pacote) "
                f"VALUES ({numero}, '{nome}', '{agora_iso()}', '{__version__}');",
                "COMMIT;",
            ]
        )
        try:
            con.executescript(script)
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        aplicadas.append(numero)
    return aplicadas


def tabelas(con: sqlite3.Connection) -> list[str]:
    linhas = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [str(linha[0]) for linha in linhas]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2 or args[0] not in ("migrar", "versao") or args[1] not in INSTANCIAS:
        print("uso: python -m contato.db <migrar|versao> <venda|partido>", file=sys.stderr)
        return 2
    comando, instancia = args
    cfg = carregar(instancia)
    con = conectar(cfg, migrar_ao_abrir=(comando == "migrar"))
    try:
        print(f"{instancia}: esquema na versao {versao_atual(con)}, banco {cfg.banco}, {len(tabelas(con))} tabelas")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
