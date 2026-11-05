"""Banco de cada instância: Postgres, um escritor por vez (trava consultiva), migrações numeradas.

Uso nos jobs:
    from contato import config, db
    cfg = config.carregar("venda")
    con = db.conectar(cfg)               # abre pela URL do segredo banco_url, reivindica ou confere a instância, migra
    with db.escrever(con):               # BEGIN + pg_advisory_xact_lock ... COMMIT, ou ROLLBACK quando dá erro
        con.execute("INSERT ...")

Linha de comando:
    python -m contato.db migrar venda    aplica as migrações que faltam e imprime a versão
    python -m contato.db versao venda    só imprime a versão do esquema
    python -m contato.db pausar venda "viagem ate 30/10"    todo job da venda sai sem fazer nada
    python -m contato.db retomar venda   tira a pausa

Fase 1 do porte para Postgres (05/11/2026, desenho de 29/10 em sistemas_gatilho_nuvem_2026-10-29.md, IMPACTOS):
- O banco é um Postgres. A URL de conexão (postgresql://usuario@endereco:5432/venda, com a senha depois do usuário) é o segredo
  `banco_url` da instância: a variável CONTATO_VENDA_BANCO_URL ou o item venda.banco_url do Keychain
  (contato/segredos.py). A URL nunca entra em log nem em erro com a senha (guarda.sem_senha).
- O pg_advisory_xact_lock entra no lugar do BEGIN IMMEDIATE: toda escrita passa por db.escrever, que abre a
  transação e pede a trava, então dois jobs da mesma instância esperam em vez de se atropelar. O lock_timeout
  de 30 segundos faz o papel do busy_timeout. O SAVEPOINT aninhado continua igual.
- O esquema vive em contato/migrations/NNNN_nome.sql, no dialeto do Postgres, aplicado na ordem, sem salto, e
  o número fica em schema_version. Cada migração roda inteira numa transação, porque o DDL do Postgres é
  transacional: ou entra, ou não entra.
- Um banco com versão acima do número de migrações do código foi feito por outro esquema e é recusado.
- A tabela meta guarda a instância dona do banco. Abrir o banco de uma instância em nome da outra é recusado,
  e uma URL ou uma variável CONTATO_* que cite a outra instância também (contato/guarda.py).
- Os módulos escrevem SQL com o marcador ? do sqlite3, e a Conexao traduz o ? em %s (fora de aspas, e o %
  literal vira %%). SQL que já usa %s passa direto.

Fase 2 do porte (05/11/2026):
- O id de uma linha nova vem por RETURNING id, no próprio INSERT (envio.registrar, oportunidade.criar e
  instagram.registrar_interacao). O lastrowid do sqlite3 saiu do adaptador.
- Conta de dias entre datas é feita em Python (dias_entre), no lugar do julianday do SQLite.
- A pausa de uma instância mora em meta (chave pausado), e não mais num arquivo PAUSADO ao lado do banco:
  python -m contato.db pausar venda "viagem ate 30/10" e python -m contato.db retomar venda.
- conectar_leitura abre o banco só para leitura (o comando de quem pediu para sair).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import psycopg
from psycopg import errors as _erros
from psycopg.pq import TransactionStatus

from contato import __version__, config, guarda
from contato.config import INSTANCIAS, Config, carregar
from contato.guarda import BancoErrado, sem_senha

PASTA_MIGRACOES = Path(__file__).resolve().parent / "migrations"
PADRAO_MIGRACAO = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
SEGREDO_BANCO = "banco_url"
LOCK_TIMEOUT_MS = 30_000
# A trava de escrita é uma por esquema: hashtext do nome do esquema atual (public no banco real, um por teste nos testes).
SQL_TRAVA = "SELECT pg_advisory_xact_lock(hashtext('contato:' || current_schema()))"

# As classes de erro do banco, para os módulos e os testes não importarem o driver.
Error = psycopg.Error
IntegrityError = _erros.IntegrityError
OperationalError = _erros.OperationalError
ProgrammingError = _erros.ProgrammingError

BOOTSTRAP = """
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
"""


class MigracaoInvalida(RuntimeError):
    """Arquivo de migração fora do padrão, ou numeração com salto ou repetição."""


# A regra única de fuso (docs/banco_de_dados.md, seção 2): toda data e hora é gravada no fuso de Brasília,
# fixo em -03:00 (o Brasil não tem horário de verão desde 2019), qualquer que seja o fuso da máquina. Assim
# o dia é sempre substr(coluna, 1, 10). As datas continuam TEXT no Postgres (desenho de 29/10, Software, 2).
FUSO = dt.timezone(dt.timedelta(hours=-3), "BRT")


def agora_iso() -> str:
    return dt.datetime.now(FUSO).isoformat(timespec="seconds")


def dias_entre(fim: str, inicio: str) -> int | None:
    """Dias inteiros de `inicio` até `fim`, pelas datas em texto (os 10 primeiros caracteres, AAAA-MM-DD).

    É o que julianday(fim) - julianday(inicio) fazia no SQLite, agora em Python. Texto que não é data dá None."""
    try:
        return (dt.date.fromisoformat(str(fim)[:10]) - dt.date.fromisoformat(str(inicio)[:10])).days
    except ValueError:
        return None


# A guarda de instância mora em contato/guarda.py (desenho, seção 4). Estes nomes ficam aqui para
# quem já importava de db.
guarda_caminho = guarda.conferir_caminho
guarda_ambiente = guarda.conferir_ambiente
caminho_do_banco = guarda.caminho_de
instancia_do_banco = guarda.dona_do_banco


# ---------------------------------------------------------------------------------------------------------
# A linha, o cursor e a conexão: a cara do sqlite3 que os módulos usam, em cima do psycopg 3.


class Linha(tuple):
    """Uma linha com acesso por posição (linha[0]) e por nome (linha["estado"]), como o db.Linha."""

    def __new__(cls, valores: Sequence[Any], nomes: dict[str, int]):
        linha = super().__new__(cls, valores)
        linha._nomes = nomes
        return linha

    def __getitem__(self, chave):
        if isinstance(chave, str):
            try:
                return tuple.__getitem__(self, self._nomes[chave])
            except KeyError:
                raise IndexError(f"a linha nao tem a coluna {chave!r}") from None
        return tuple.__getitem__(self, chave)

    def keys(self) -> list[str]:
        return list(self._nomes)


def _fabrica_linha(cursor: psycopg.Cursor):
    descricao = cursor.description
    nomes = {} if descricao is None else {coluna.name: indice for indice, coluna in enumerate(descricao)}

    def montar(valores: Sequence[Any]) -> Linha:
        return Linha(valores, nomes)

    return montar


@functools.lru_cache(maxsize=4096)
def traduzir(sql: str) -> str:
    """O marcador ? do sqlite3 vira %s do psycopg, fora de aspas, e o % literal vira %%.

    SQL sem ? fora de aspas (já no dialeto do psycopg) volta como está."""
    aspas: str | None = None
    tem_marcador = False
    saida: list[str] = []
    for caractere in sql:
        if aspas is not None:
            saida.append("%%" if caractere == "%" else caractere)
            if caractere == aspas:
                aspas = None
        elif caractere in ("'", '"'):
            aspas = caractere
            saida.append(caractere)
        elif caractere == "?":
            tem_marcador = True
            saida.append("%s")
        elif caractere == "%":
            saida.append("%%")
        else:
            saida.append(caractere)
    return "".join(saida) if tem_marcador else sql


class Cursor:
    """O cursor do psycopg com a cara do sqlite3 (execute, fetchone, fetchall, rowcount). O id de uma linha nova
    vem por RETURNING id no próprio INSERT, e não por lastrowid."""

    def __init__(self, cursor: psycopg.Cursor, con: Conexao):
        self._cursor = cursor
        self._con = con

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Cursor:
        sql = traduzir(sql) if params else sql
        self._con._registrar(sql)
        self._cursor.execute(sql, params or None)
        self._con._somar(sql, self._cursor.rowcount)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def fetchmany(self, tamanho: int | None = None):
        return self._cursor.fetchmany(tamanho) if tamanho is not None else self._cursor.fetchmany()

    def __iter__(self):
        return iter(self._cursor)

    def close(self) -> None:
        self._cursor.close()

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def description(self):
        return self._cursor.description


class Conexao:
    """A conexão do psycopg em modo autocommit, com execute, executemany, executescript, in_transaction e close."""

    def __init__(self, bruta: psycopg.Connection, destino: str | None = None):
        self._bruta = bruta
        self.destino = destino if destino is not None else guarda.destino_de(bruta)
        self._rastro: Any = None
        self.total_changes = 0

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Cursor:
        sql = traduzir(sql) if params else sql
        self._registrar(sql)
        cursor = self._bruta.execute(sql, params or None)
        self._somar(sql, cursor.rowcount)
        return Cursor(cursor, self)

    def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> Cursor:
        sql = traduzir(sql)
        self._registrar(sql)
        cursor = self._bruta.cursor()
        cursor.executemany(sql, list(seq))
        self._somar(sql, cursor.rowcount)
        return Cursor(cursor, self)

    def executescript(self, sql: str) -> Conexao:
        """Roda um script inteiro (várias declarações) de uma vez, sem parâmetros."""
        self._registrar(sql)
        self._bruta.execute(sql)
        return self

    def set_trace_callback(self, callback) -> None:
        """Como no sqlite3: callback(sql) a cada comando enviado ao banco, ou None para desligar. Os testes usam
        para conferir o SQL que uma função manda (NULLS FIRST, IS NOT DISTINCT FROM)."""
        self._rastro = callback

    def _registrar(self, sql: str) -> None:
        if self._rastro is not None:
            self._rastro(sql)

    def _somar(self, sql: str, rowcount: int) -> None:
        """total_changes como no sqlite3: as linhas que INSERT, UPDATE e DELETE mudaram nesta conexão."""
        if rowcount > 0 and sql.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE"):
            self.total_changes += rowcount

    def cursor(self) -> Cursor:
        return Cursor(self._bruta.cursor(), self)

    @property
    def in_transaction(self) -> bool:
        return self._bruta.info.transaction_status in (TransactionStatus.INTRANS, TransactionStatus.INERROR)

    @property
    def closed(self) -> bool:
        return self._bruta.closed

    @property
    def bruta(self) -> psycopg.Connection:
        return self._bruta

    def close(self) -> None:
        self._bruta.close()

    def __enter__(self) -> Conexao:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


# ---------------------------------------------------------------------------------------------------------
# Abrir, reivindicar, escrever.


def url_da_config(cfg: Config) -> str:
    """A URL do banco da instância: o segredo banco_url (variável CONTATO_<INSTANCIA>_BANCO_URL ou Keychain)."""
    return config.segredo(cfg, SEGREDO_BANCO)


def conectar(
    cfg_ou_instancia: Config | str,
    url: str | None = None,
    *,
    caminho: str | Path | None = None,
    migrar_ao_abrir: bool = True,
    pasta_migracoes: Path = PASTA_MIGRACOES,
) -> Conexao:
    """Abre o banco da instância pela URL, confere a dona e aplica as migrações.

    `caminho` é o nome antigo do segundo argumento (o molde de job ainda chama conectar(cfg, caminho=args.banco))
    e vale como URL."""
    if url is None and caminho is not None:
        url = str(caminho)
    if isinstance(cfg_ou_instancia, Config):
        instancia = cfg_ou_instancia.instancia
        destino = url if url is not None else url_da_config(cfg_ou_instancia)
    else:
        instancia = str(cfg_ou_instancia)
        if url is None:
            raise BancoErrado("passe a Config da instancia, ou o nome dela mais a URL do banco")
        destino = str(url)
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r}")
    guarda_ambiente(instancia)
    guarda_caminho(instancia, destino)
    con = _abrir(destino)
    con.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
    _bootstrap(con)
    _reivindicar(con, instancia)
    if migrar_ao_abrir:
        migrar(con, pasta_migracoes)
    return con


def conectar_leitura(instancia: str, url: str) -> Conexao:
    """Abre o banco só para leitura: sem bootstrap, sem reivindicar e sem migrar, com a guarda e a dona conferidas.

    É o que o comando de quem pediu para sair usa (python -m contato.nao_contatar). Toda transação da conexão
    nasce read only, então um INSERT por engano é recusado pelo próprio Postgres."""
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r}")
    guarda_ambiente(instancia)
    destino = str(guarda_caminho(instancia, url))
    con = _abrir(destino)
    con.execute("SET default_transaction_read_only = on")
    guarda.conferir_banco(con, instancia)
    return con


def _abrir(destino: str) -> Conexao:
    """A conexão crua do psycopg (autocommit, linhas com nome) por trás de conectar e conectar_leitura."""
    if "://" not in destino and not destino.lstrip().startswith(("host=", "dbname=", "user=", "port=")):
        raise BancoErrado(
            f"o banco e Postgres desde 05/11/2026: passe uma URL postgresql://..., nao um caminho ({sem_senha(destino)})"
        )
    try:
        bruta = psycopg.connect(destino, autocommit=True, row_factory=_fabrica_linha, prepare_threshold=None)
    except psycopg.Error as erro:
        raise OperationalError(f"nao deu para abrir {sem_senha(destino)}: {erro}") from None
    return Conexao(bruta, sem_senha(destino))


# ---------------------------------------------------------------------------------------------------------
# A pausa da instância: a chave pausado em meta (antes do porte era o arquivo PAUSADO ao lado do banco).

CHAVE_PAUSA = "pausado"


def pausado(con: Conexao) -> str | None:
    """O motivo gravado em meta (chave pausado), ou None quando a instância está ativa."""
    linha = con.execute("SELECT valor FROM meta WHERE chave = %s", (CHAVE_PAUSA,)).fetchone()
    if linha is None:
        return None
    return str(linha[0]).strip() or "sem motivo escrito"


def pausar(con: Conexao, motivo: str) -> None:
    """Grava a pausa. Todo job da instância sai sem fazer nada, código 0, até retomar (contato/jobs/base.py)."""
    with escrever(con):
        con.execute(
            "INSERT INTO meta (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
            (CHAVE_PAUSA, motivo),
        )


def retomar(con: Conexao) -> None:
    """Tira a pausa."""
    with escrever(con):
        con.execute("DELETE FROM meta WHERE chave = %s", (CHAVE_PAUSA,))


def _bootstrap(con: Conexao) -> None:
    """schema_version e meta, criadas sob a trava para dois processos num banco novo não colidirem."""
    with escrever(con):
        con.executescript(BOOTSTRAP)


def _reivindicar(con: Conexao, instancia: str) -> None:
    """O primeiro a abrir um banco vazio o marca como seu. Depois disso, só a dona entra."""
    with escrever(con):
        dona = instancia_do_banco(con)
        if dona is None:
            con.execute("INSERT INTO meta (chave, valor) VALUES ('instancia', %s)", (instancia,))
            con.execute("INSERT INTO meta (chave, valor) VALUES ('criado_em', %s)", (agora_iso(),))
            con.execute("INSERT INTO meta (chave, valor) VALUES ('criado_por', %s)", (f"contato {__version__}",))
        elif dona != instancia:
            raise BancoErrado(f"o banco {caminho_do_banco(con)} pertence a {dona}, e foi aberto em nome de {instancia}")


@contextlib.contextmanager
def escrever(con: Conexao):
    """BEGIN e a trava consultiva no começo, COMMIT no fim, ROLLBACK quando o bloco levanta exceção.

    Aninha: dentro de outra transação aberta (um escrever chamando envio.registrar ou nao_contatar.gravar),
    o bloco de dentro vira um SAVEPOINT. Um erro nele desfaz só o que ele fez, e o COMMIT fica com o de fora."""
    if con.in_transaction:
        nome = f"sp_{_contador_savepoint()}"
        con.execute(f"SAVEPOINT {nome}")
        try:
            yield con
        except BaseException:
            con.execute(f"ROLLBACK TO SAVEPOINT {nome}")
            con.execute(f"RELEASE SAVEPOINT {nome}")
            raise
        con.execute(f"RELEASE SAVEPOINT {nome}")
        return
    con.execute("BEGIN")
    try:
        con.execute(SQL_TRAVA)
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


_savepoints = iter(range(1, 1 << 62))


def _contador_savepoint() -> int:
    return next(_savepoints)


# ---------------------------------------------------------------------------------------------------------
# Migrações.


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


def versao_atual(con: Conexao) -> int:
    return int(con.execute("SELECT COALESCE(MAX(versao), 0) FROM schema_version").fetchone()[0])


def _sem_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql).strip()


_PADRAO_DOLAR = re.compile(r"\$[A-Za-z_]*\$")


def declaracoes(sql: str) -> list[str]:
    """Separa o script nas declarações, pelo ponto e vírgula fora de aspas, de comentário e de $$ ... $$.

    O Postgres roda o script inteiro de uma vez (executescript), então isto serve para conferir que a última
    declaração termina em ponto e vírgula e para os testes que precisam de uma declaração por vez."""
    itens: list[str] = []
    atual: list[str] = []
    aspas: str | None = None
    dolar: str | None = None
    i, n = 0, len(sql)
    while i < n:
        caractere = sql[i]
        if dolar is not None:
            if sql.startswith(dolar, i):
                atual.append(dolar)
                i += len(dolar)
                dolar = None
            else:
                atual.append(caractere)
                i += 1
            continue
        if aspas is not None:
            atual.append(caractere)
            i += 1
            if caractere == aspas:
                aspas = None
            continue
        if sql.startswith("--", i):
            fim = sql.find("\n", i)
            fim = n if fim == -1 else fim
            atual.append(sql[i:fim])
            i = fim
            continue
        if caractere in ("'", '"'):
            aspas = caractere
            atual.append(caractere)
            i += 1
            continue
        if caractere == "$":
            casou = _PADRAO_DOLAR.match(sql, i)
            if casou:
                dolar = casou.group(0)
                atual.append(dolar)
                i += len(dolar)
                continue
        if caractere == ";":
            atual.append(caractere)
            itens.append("".join(atual).strip())
            atual = []
            i += 1
            continue
        atual.append(caractere)
        i += 1
    resto = "".join(atual)
    if _sem_comentarios(resto):
        raise MigracaoInvalida(f"declaracao sem ponto e virgula no fim do script: {resto.strip()[:80]!r}")
    return [item for item in itens if _sem_comentarios(item)]


def migrar(con: Conexao, pasta: Path = PASTA_MIGRACOES) -> list[int]:
    """Aplica, uma a uma e cada uma na própria transação, as migrações acima da versão atual.

    A versão é relida sob a trava: dois processos que abrem o mesmo banco novo ao mesmo tempo esperam a
    trava um do outro, e o segundo vê a migração já aplicada e segue (engenharia 3.2)."""
    _bootstrap(con)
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
        sql = arquivo.read_text(encoding="utf-8")
        declaracoes(sql)
        with escrever(con):
            if numero <= versao_atual(con):
                continue
            con.executescript(sql)
            con.execute(
                "INSERT INTO schema_version (versao, nome, aplicada_em, pacote) VALUES (%s, %s, %s, %s)",
                (numero, nome, agora_iso(), __version__),
            )
            aplicadas.append(numero)
    return aplicadas


def tabelas(con: Conexao) -> list[str]:
    linhas = con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE' ORDER BY table_name"
    ).fetchall()
    return [str(linha[0]) for linha in linhas]


def visoes(con: Conexao) -> list[str]:
    linhas = con.execute(
        "SELECT table_name FROM information_schema.views WHERE table_schema = current_schema() ORDER BY table_name"
    ).fetchall()
    return [str(linha[0]) for linha in linhas]


def colunas(con: Conexao, tabela: str) -> list[str]:
    """Os nomes das colunas de uma tabela ou visão do esquema atual, na ordem (o PRAGMA table_info de antes)."""
    linhas = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = %s ORDER BY ordinal_position",
        (tabela,),
    ).fetchall()
    return [str(linha[0]) for linha in linhas]


USO = "uso: python -m contato.db <migrar|versao|retomar> <venda|partido>, ou pausar <venda|partido> <motivo>"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    comandos = ("migrar", "versao", "pausar", "retomar")
    if len(args) < 2 or args[0] not in comandos or args[1] not in INSTANCIAS:
        print(USO, file=sys.stderr)
        return 2
    comando, instancia, motivo = args[0], args[1], " ".join(args[2:]).strip()
    if (comando == "pausar") != bool(motivo):
        print(USO, file=sys.stderr)
        return 2
    cfg = carregar(instancia)
    con = conectar(cfg, migrar_ao_abrir=(comando == "migrar"))
    try:
        if comando == "pausar":
            pausar(con, motivo)
            print(f"{instancia}: PAUSADO ({motivo})")
        elif comando == "retomar":
            retomar(con)
            print(f"{instancia}: ativa de novo")
        else:
            print(f"{instancia}: esquema na versao {versao_atual(con)}, banco {caminho_do_banco(con)}, {len(tabelas(con))} tabelas")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
