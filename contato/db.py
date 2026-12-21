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

Como o banco funciona (desenho de 29/10 em sistemas_gatilho_nuvem_2026-10-29.md, IMPACTOS, e o porte de 05/11/2026):
- O banco é um Postgres, e o código fala só com ele, pelo psycopg 3. A URL de conexão
  (postgresql://usuario@endereco:5432/venda, com a senha depois do usuário) é o segredo `banco_url` da instância: a
  variável CONTATO_VENDA_BANCO_URL ou o item venda.banco_url do Keychain (contato/segredos.py). A URL nunca entra em
  log nem em erro com a senha (guarda.sem_senha).
- A Conexao é a psycopg.Connection da instância, em autocommit, com as linhas respondendo por posição e por nome
  (Linha). Todo SQL usa o marcador %s, o id de uma linha nova vem por RETURNING id no próprio INSERT, e o que uma
  escrita mudou é o rowcount do cursor.
- Toda escrita passa por db.escrever, que abre a transação e pede o pg_advisory_xact_lock do esquema: dois jobs da
  mesma instância esperam em vez de se atropelar, por até 30 segundos (lock_timeout). Dentro de outra transação o
  escrever vira SAVEPOINT.
- O esquema vive em contato/migrations/NNNN_nome.sql, aplicado na ordem, sem salto, e o número fica em
  schema_version. Cada migração roda inteira numa transação, porque o DDL do Postgres é transacional: ou entra, ou
  não entra. Um banco com versão acima do número de migrações do código foi feito por outro esquema e é recusado.
- A tabela identidade_do_banco_e_ponto_de_parada_de_cada_fonte guarda a instância dona do banco e a pausa (chave pausado). Abrir o banco de uma instância em nome
  da outra é recusado, e uma URL ou uma variável CONTATO_* que cite a outra instância também (contato/guarda.py).
- Conta de dias entre datas é feita em Python (dias_entre), e conectar_leitura abre o banco só para leitura (o
  comando de quem pediu para sair).
- Histórico: até a v0.2.1 o banco era um arquivo SQLite por instância. O porte foi em três fases em 05/11/2026, e
  desde a fase 3 não há camada de compatibilidade nenhuma (decisão dele: "único código voltado para a arquitetura
  Postgres").
"""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import sys
import time
from collections.abc import Sequence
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
"""
# A tabela da identidade nasce com o nome antigo (meta), porque as migrações 0001 a 0013 a usam por esse nome, e a 0014
# troca o nome dela. Ela só é criada no banco que não tem a tabela com nenhum dos dois nomes (_bootstrap).
BOOTSTRAP_DA_IDENTIDADE = """
CREATE TABLE meta (
  chave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);
"""


class MigracaoInvalida(RuntimeError):
    """Arquivo de migração fora do padrão, ou numeração com salto ou repetição."""


# A regra única de fuso (docs/banco_de_dados.md, seção 2): toda data e hora é gravada no fuso de Brasília,
# fixo em -03:00 (o Brasil não tem horário de verão desde 2019), qualquer que seja o fuso da máquina. Assim
# o dia é sempre substr(coluna, 1, 10). As datas são TEXT no Postgres (desenho de 29/10, Software, 2).
FUSO = dt.timezone(dt.timedelta(hours=-3), "BRT")


def agora_iso() -> str:
    return dt.datetime.now(FUSO).isoformat(timespec="seconds")


def dias_entre(fim: str, inicio: str) -> int | None:
    """Dias inteiros de `inicio` até `fim`, pelas datas em texto (os 10 primeiros caracteres, AAAA-MM-DD).

    Texto que não é data dá None."""
    try:
        return (dt.date.fromisoformat(str(fim)[:10]) - dt.date.fromisoformat(str(inicio)[:10])).days
    except ValueError:
        return None


# O dia numa coluna de hora (15/12/2026). A coluna de hora só aceita AAAA-MM-DDTHH:MM:SS-03:00 (contato_hora_valida,
# migração 0001), e há fonte que só diz o dia, como o arquivo de tribunal com a data de publicação no diário do órgão.
# O dia dela entra com a hora 00:00 de Brasília, que é só o que o formato pede a mais: o dia continua sendo
# substr(coluna, 1, 10), e a hora 00:00:00 não é hora que a fonte disse.
HORA_DE_QUEM_SO_DIZ_O_DIA = "T00:00:00-03:00"


def dia_em_coluna_de_hora(coluna: str) -> str:
    """O trecho de SQL que põe o dia AAAA-MM-DD de `coluna` no formato de uma coluna de hora, para qualquer fonte que só
    diz o dia. O dia vazio continua vazio, e o dia não é mudado nem conferido aqui."""
    return f"{coluna} || '{HORA_DE_QUEM_SO_DIZ_O_DIA}'"


# A guarda de instância mora em contato/guarda.py (desenho, seção 4). Estes nomes ficam aqui para
# quem já importava de db.
guarda_destino = guarda.conferir_destino
guarda_ambiente = guarda.conferir_ambiente
destino_do_banco = guarda.destino_de
instancia_do_banco = guarda.dona_do_banco


# ---------------------------------------------------------------------------------------------------------
# A linha e a conexão.


class Linha(tuple):
    """Uma linha com acesso por posição (linha[0]) e por nome (linha["estado"]). É o row_factory da Conexao."""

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
    """O row_factory do psycopg: cada linha do cursor vira uma Linha com os nomes das colunas."""
    descricao = cursor.description
    nomes = {} if descricao is None else {coluna.name: indice for indice, coluna in enumerate(descricao)}

    def montar(valores: Sequence[Any]) -> Linha:
        return Linha(valores, nomes)

    return montar


class Conexao(psycopg.Connection):
    """A conexão do psycopg com o banco da instância: autocommit, linhas como Linha, e o destino sem senha.

    execute(sql, params), cursor(), close() e closed são os do psycopg. Toda escrita passa por db.escrever."""

    destino: str = ""

    @property
    def in_transaction(self) -> bool:
        return self.info.transaction_status in (TransactionStatus.INTRANS, TransactionStatus.INERROR)


# ---------------------------------------------------------------------------------------------------------
# Abrir, reivindicar, escrever.


def url_da_config(cfg: Config) -> str:
    """A URL do banco da instância: o segredo banco_url (variável CONTATO_<INSTANCIA>_BANCO_URL ou Keychain)."""
    return config.segredo(cfg, SEGREDO_BANCO)


def conectar(
    cfg_ou_instancia: Config | str,
    url: str | None = None,
    *,
    migrar_ao_abrir: bool = True,
    pasta_migracoes: Path = PASTA_MIGRACOES,
) -> Conexao:
    """Abre o banco da instância pela URL, confere a dona e aplica as migrações.

    Com a Config, a URL vem do segredo banco_url quando não é dada (o --banco dos jobs, só para teste). Com o nome
    da instância, a URL é obrigatória."""
    if isinstance(cfg_ou_instancia, Config):
        instancia = cfg_ou_instancia.instancia
        destino = str(url) if url is not None else url_da_config(cfg_ou_instancia)
    else:
        instancia = str(cfg_ou_instancia)
        if url is None:
            raise BancoErrado("passe a Config da instancia, ou o nome dela mais a URL do banco")
        destino = str(url)
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r}")
    guarda_ambiente(instancia)
    guarda_destino(instancia, destino)
    con = abrir(destino)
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
    destino = guarda_destino(instancia, url)
    con = abrir(destino)
    con.execute("SET default_transaction_read_only = on")
    guarda.conferir_banco(con, instancia)
    return con


def conectar_restrito(instancia: str, url: str) -> Conexao:
    """Abre o banco para o usuário restrito da Lambda banco (contato_lambda, tarefa 3): sem bootstrap, sem reivindicar e
    sem migrar, com escrita permitida e a trava de espera de sempre.

    O usuário restrito não cria tabela, então o banco precisa já ter dona e ela precisa ser a instância pedida. As
    migrações continuam com o usuário dono, pelo Mac (python -m contato.db migrar venda)."""
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r}")
    guarda_ambiente(instancia)
    destino = guarda_destino(instancia, url)
    con = abrir(destino)
    try:
        con.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
        if guarda.conferir_banco(con, instancia) is None:
            raise BancoErrado(f"o banco {con.destino} ainda nao tem dona: rode as migracoes com o usuario dono antes")
    except BaseException:
        con.close()
        raise
    return con


def abrir(destino: str) -> Conexao:
    """A conexão crua: sem guarda, sem bootstrap e sem migração. É o que conectar e conectar_leitura usam por baixo,
    e o que um teste usa para olhar um esquema ainda vazio."""
    try:
        con = Conexao.connect(destino, autocommit=True, row_factory=_fabrica_linha, prepare_threshold=None)
    except psycopg.Error as erro:
        raise OperationalError(f"nao deu para abrir {sem_senha(destino)}: {erro}") from None
    con.destino = sem_senha(destino)
    return con


# ---------------------------------------------------------------------------------------------------------
# A pausa da instância: a chave pausado em identidade_do_banco_e_ponto_de_parada_de_cada_fonte.

CHAVE_PAUSA = "pausado"


def pausado(con: Conexao) -> str | None:
    """O motivo gravado em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave pausado), ou None quando a instância está ativa."""
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (CHAVE_PAUSA,)).fetchone()
    if linha is None:
        return None
    return str(linha[0]).strip() or "sem motivo escrito"


def pausar(con: Conexao, motivo: str) -> None:
    """Grava a pausa. Todo job da instância sai sem fazer nada, código 0, até retomar (contato/jobs/base.py)."""
    with escrever(con):
        con.execute(
            "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
            (CHAVE_PAUSA, motivo),
        )


def retomar(con: Conexao) -> None:
    """Tira a pausa."""
    with escrever(con):
        con.execute("DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (CHAVE_PAUSA,))


def _bootstrap(con: Conexao) -> None:
    """schema_version e identidade_do_banco_e_ponto_de_parada_de_cada_fonte, criadas sob a trava para dois processos num banco novo não colidirem."""
    with escrever(con):
        con.execute(BOOTSTRAP)
        if guarda.tabela_da_identidade(con) is None:
            con.execute(BOOTSTRAP_DA_IDENTIDADE)


def _reivindicar(con: Conexao, instancia: str) -> None:
    """O primeiro a abrir um banco vazio o marca como seu. Depois disso, só a dona entra."""
    with escrever(con):
        dona = instancia_do_banco(con)
        if dona is None:
            # Antes da migração 0014 a tabela ainda se chama meta, e é nesse ponto que o banco novo é reivindicado.
            grava = f"INSERT INTO {guarda.tabela_da_identidade(con)} (chave, valor) VALUES (%s, %s)"
            con.execute(grava, ("instancia", instancia))
            con.execute(grava, ("criado_em", agora_iso()))
            con.execute(grava, ("criado_por", f"contato {__version__}"))
        elif dona != instancia:
            raise BancoErrado(f"o banco {destino_do_banco(con)} pertence a {dona}, e foi aberto em nome de {instancia}")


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

    O Postgres roda o script inteiro de uma vez (con.execute sem parâmetros), então isto serve para conferir que a
    última declaração termina em ponto e vírgula e para os testes que precisam de uma declaração por vez."""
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
            f"o banco {destino_do_banco(con)} esta na versao {versao_atual(con)} e o codigo so tem "
            f"{len(migracoes)} migracoes: e um banco do esquema antigo (veja docs/runbook.md, banco do esquema antigo)"
        )
    for numero, nome, arquivo in migracoes:
        if numero <= versao_atual(con):
            continue
        sql = arquivo.read_text(encoding="utf-8")
        passos = declaracoes(sql)
        if sql.startswith(MARCA_SEM_TRANSACAO):
            if _aplicar_sem_transacao(con, numero, nome, passos):
                aplicadas.append(numero)
            continue
        with escrever(con):
            if numero <= versao_atual(con):
                continue
            con.execute(sql)
            con.execute(
                "INSERT INTO schema_version (versao, nome, aplicada_em, pacote) VALUES (%s, %s, %s, %s)",
                (numero, nome, agora_iso(), __version__),
            )
            aplicadas.append(numero)
    return aplicadas


# A migração que cria índice sem travar a escrita (CREATE INDEX CONCURRENTLY) não pode rodar dentro de uma transação. Ela começa pela
# linha "-- sem_transacao", e cada declaração roda sozinha, em autocommit, sob uma trava consultiva própria (a trava da escrita não serve: quem
# espera por ela já abriu uma transação, e o índice concorrente espera as transações abertas terminarem, o que dava impasse), com a espera de
# lock desligada (o índice concorrente espera as transações abertas terminarem, e isso passa dos 30 s). Cada declaração tem de poder
# rodar de novo (IF NOT EXISTS, OR REPLACE), porque, se a rodada cair no meio, a versão não é gravada e a próxima rodada refaz tudo.
MARCA_SEM_TRANSACAO = "-- sem_transacao"


def _aplicar_sem_transacao(con: Conexao, numero: int, nome: str, passos: list[str]) -> bool:
    # A espera é feita de tentativa em tentativa: um pg_advisory_lock bloqueado é uma consulta em andamento, e o índice concorrente espera
    # as consultas em andamento terminarem (impasse medido com três processos abrindo o mesmo banco novo).
    while not con.execute("SELECT pg_try_advisory_lock(hashtext('contato-sem-transacao:' || current_schema()))").fetchone()[0]:
        time.sleep(0.2)
    try:
        if numero <= versao_atual(con):
            return False
        con.execute("SET lock_timeout = 0")
        try:
            for passo in passos:
                con.execute(passo)
        finally:
            con.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
        con.execute(
            "INSERT INTO schema_version (versao, nome, aplicada_em, pacote) VALUES (%s, %s, %s, %s)",
            (numero, nome, agora_iso(), __version__),
        )
        return True
    finally:
        con.execute("SELECT pg_advisory_unlock(hashtext('contato-sem-transacao:' || current_schema()))")


# As listas de tabelas e de visões leem o pg_catalog, e não o information_schema (tarefa 3, 10/11/2026). O
# information_schema só mostra a um usuário as tabelas em que ele tem algum privilégio, e o contato_lambda da Lambda
# banco, que só tem privilégio em identidade_do_banco_e_ponto_de_parada_de_cada_fonte, historico_de_execucao_dos_programas_com_custo_e_erro e schema_version, via "1 de 15" tabelas no catálogo. O pg_class mostra o
# nome de toda tabela do esquema a qualquer usuário, sem dar leitura de nenhuma linha. relkind r é a tabela comum e
# p a particionada (as duas são a BASE TABLE do information_schema), e v é a visão.
_SQL_OBJETOS = (
    "SELECT c.relname FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = current_schema() AND c.relkind::text = ANY(%s) ORDER BY c.relname"
)


def tabelas(con: Conexao) -> list[str]:
    linhas = con.execute(_SQL_OBJETOS, (["r", "p"],)).fetchall()
    return [str(linha[0]) for linha in linhas]


def visoes(con: Conexao) -> list[str]:
    linhas = con.execute(_SQL_OBJETOS, (["v"],)).fetchall()
    return [str(linha[0]) for linha in linhas]


def colunas(con: Conexao, tabela: str) -> list[str]:
    """Os nomes das colunas de uma tabela ou visão do esquema atual, na ordem."""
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
            print(f"{instancia}: esquema na versao {versao_atual(con)}, banco {destino_do_banco(con)}, {len(tabelas(con))} tabelas")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
