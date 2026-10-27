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
- Um banco com versão acima do número de migrações do código foi feito por outro esquema (o de 37
  tabelas, antes da revisão de 23/10/2026, tinha versão 2) e é recusado, em vez de rodar o código novo
  sobre as tabelas velhas. O runbook diz como guardar o banco antigo e recriar.
- A tabela meta guarda a instância dona do banco. Abrir o banco de uma instância em nome da
  outra é recusado, e um caminho ou uma variável CONTATO_* que cite a outra instância também.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
import sys
import time
from pathlib import Path

from contato import __version__, guarda
from contato.config import INSTANCIAS, Config, carregar
from contato.guarda import BancoErrado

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


class MigracaoInvalida(RuntimeError):
    """Arquivo de migração fora do padrão, ou numeração com salto ou repetição."""


# A regra única de fuso (docs/banco_de_dados.md, seção 2): toda data e hora é gravada no fuso de Brasília,
# fixo em -03:00 (o Brasil não tem horário de verão desde 2019), qualquer que seja o fuso da máquina. Assim
# o dia é sempre substr(coluna, 1, 10), e o "hoje" do SQL é date('now', '-3 hours') no Mac e no servidor.
FUSO = dt.timezone(dt.timedelta(hours=-3), "BRT")


def agora_iso() -> str:
    return dt.datetime.now(FUSO).isoformat(timespec="seconds")


# A guarda de instância mora em contato/guarda.py (desenho, seção 4). Estes nomes ficam aqui para
# quem já importava de db.
guarda_caminho = guarda.conferir_caminho
guarda_ambiente = guarda.conferir_ambiente
caminho_do_banco = guarda.caminho_de
instancia_do_banco = guarda.dona_do_banco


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
    con.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    _ligar_wal(con)
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(BOOTSTRAP)
    _reivindicar(con, instancia)
    if migrar_ao_abrir:
        migrar(con, pasta_migracoes)
    return con


def _ligar_wal(con: sqlite3.Connection, espera_max_s: float = BUSY_TIMEOUT_MS / 1000) -> None:
    """PRAGMA journal_mode=WAL precisa de um instante sem outra conexão no arquivo, e o busy handler não
    cobre esse passo. Dois jobs abrindo o mesmo banco novo ao mesmo tempo colidem aqui: tenta de novo."""
    prazo = time.monotonic() + espera_max_s
    while True:
        try:
            modo = str(con.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
        except sqlite3.OperationalError as erro:
            if time.monotonic() > prazo or not any(p in str(erro).lower() for p in ("locked", "busy")):
                raise
            modo = "erro"
        if modo == "wal":
            return
        if time.monotonic() > prazo:
            raise sqlite3.OperationalError(f"nao deu para ligar o WAL em {espera_max_s:.0f}s: journal_mode={modo}")
        time.sleep(0.05)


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
    """BEGIN IMMEDIATE no começo, COMMIT no fim, ROLLBACK quando o bloco levanta exceção.

    Aninha: dentro de outra transação aberta (um escrever chamando envio.registrar ou nao_contatar.gravar),
    o bloco de dentro vira um SAVEPOINT. Um erro nele desfaz só o que ele fez, e o COMMIT fica com o de fora."""
    if con.in_transaction:
        nome = f"sp_{id(con)}_{_contador_savepoint()}"
        con.execute(f"SAVEPOINT {nome}")
        try:
            yield con
        except BaseException:
            con.execute(f"ROLLBACK TO {nome}")
            con.execute(f"RELEASE {nome}")
            raise
        con.execute(f"RELEASE {nome}")
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


_savepoints = iter(range(1, 1 << 62))


def _contador_savepoint() -> int:
    return next(_savepoints)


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


def _sem_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql).strip()


def declaracoes(sql: str) -> list[str]:
    """Separa o script nas declarações completas (sqlite3.complete_statement, que entende trigger e texto
    com ponto e vírgula dentro), para que cada uma rode por con.execute dentro da transação aberta.
    O executescript não serve aqui: ele fecha a transação pendente antes de rodar, e a migração
    perderia a trava do BEGIN IMMEDIATE."""
    itens: list[str] = []
    atual: list[str] = []
    for linha in sql.splitlines():
        atual.append(linha)
        if sqlite3.complete_statement("\n".join(atual)):
            itens.append("\n".join(atual).strip())
            atual = []
    resto = "\n".join(atual)
    if _sem_comentarios(resto):
        raise MigracaoInvalida(f"declaracao sem ponto e virgula no fim do script: {resto.strip()[:80]!r}")
    return [item for item in itens if _sem_comentarios(item)]


def migrar(con: sqlite3.Connection, pasta: Path = PASTA_MIGRACOES) -> list[int]:
    """Aplica, uma a uma e cada uma na própria transação, as migrações acima da versão atual.

    A versão é relida dentro do BEGIN IMMEDIATE: dois processos que abrem o mesmo banco novo ao mesmo
    tempo esperam a trava um do outro, e o segundo vê a migração já aplicada e segue (engenharia 3.2)."""
    con.executescript(BOOTSTRAP)
    aplicadas: list[int] = []
    migracoes = listar_migracoes(pasta)
    if versao_atual(con) > len(migracoes):
        raise MigracaoInvalida(
            f"o banco {caminho_do_banco(con)} esta na versao {versao_atual(con)} e o codigo so tem "
            f"{len(migracoes)} migracoes: e um banco do esquema antigo (veja docs/runbook.md, banco do esquema antigo)"
        )
    for numero, nome, arquivo in migracoes:
        if numero <= versao_atual(con):
            continue
        itens = declaracoes(arquivo.read_text(encoding="utf-8"))
        con.execute("BEGIN IMMEDIATE")
        try:
            if numero <= versao_atual(con):
                con.execute("ROLLBACK")
                continue
            for item in itens:
                con.execute(item)
            con.execute(
                "INSERT INTO schema_version (versao, nome, aplicada_em, pacote) VALUES (?, ?, ?, ?)",
                (numero, nome, agora_iso(), __version__),
            )
            con.execute("COMMIT")
        except BaseException:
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
