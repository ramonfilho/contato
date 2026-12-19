"""O banco já migrado de cada trabalhador do pytest, copiado para o esquema novo de cada teste.

Por que existe (19/12/2026): cada teste que abre um banco ganha um esquema vazio (fixture novo_banco_url, em
tests/conftest.py), e o db.conectar aplica nele as migrações de contato/migrations, uma por uma. Na suíte de 19/12/2026
isso aconteceu 1.030 vezes e somou 302 s dos trabalhadores, quase metade do tempo de todos os testes. Só a migração
0014 leva uns 200 ms, porque lê a visão information_schema.role_table_grants. A cópia do banco já migrado leva uns
30 ms.

Entrada: a conexão e a pasta que o db.migrar recebe.

O que acontece, nesta ordem:
  1. A cópia só vale para a pasta contato/migrations, numa conexão fora de transação, com o pg_dump instalado e sem a
     variável CONTATO_TESTE_MIGRA_SEMPRE. Fora disso o db.migrar de verdade roda, como antes.
  2. O esquema precisa estar como o db.conectar o deixa antes da primeira migração: versão 0, só as tabelas
     schema_version e meta (com as chaves e os índices delas), nenhuma função, e a dona do banco gravada na meta.
     Esquema em qualquer outro estado migra de verdade.
  3. Na primeira vez de cada instância (venda, partido) em cada trabalhador, as migrações rodam de verdade e o pg_dump
     fotografa o esquema logo depois, antes de o teste gravar qualquer coisa. A fotografia é guardada pela instância e
     pelo conteúdo dos arquivos de migração.
  4. Nas vezes seguintes, outra conexão pega a mesma trava do db.migrar (pg_advisory_xact_lock do esquema), confere de
     novo a versão 0, troca as duas tabelas do começo pela fotografia, com o nome do esquema trocado, e devolve à meta
     as linhas que o db.conectar tinha gravado (a dona, a data e o pacote). Tudo numa transação só: a falha desfaz a
     cópia, e o db.migrar de verdade roda.

Saída: o que o db.migrar devolveria, a lista dos números das migrações aplicadas.

O tests/test_banco_modelo.py confere que o esquema copiado é igual ao migrado de verdade: tabelas, colunas e a ordem
delas, chaves, índices, visões, funções, gatilhos, políticas, sequências, permissões, comentários e as linhas de cada
tabela. As migrações continuam rodando de verdade no primeiro banco de cada trabalhador e em todo teste que migra outra
pasta (os de tests/test_migracoes.py, com pastas de mentira). As de contato/migracoes_compras rodam sempre de verdade:
elas levam uns 50 ms, e a cópia não ganharia quase nada.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import psycopg

from contato import db, guarda

VARIAVEL_DESLIGA = "CONTATO_TESTE_MIGRA_SEMPRE"
# O que o db.conectar deixa no esquema novo antes da primeira migração: as duas tabelas do começo e as chaves delas.
RELACOES_DO_COMECO = {("meta", "r"), ("meta_pkey", "i"), ("schema_version", "r"), ("schema_version_pkey", "i")}
CHAVES_DO_COMECO = {"instancia", "criado_em", "criado_por"}
FORA_DO_COMECO = "o esquema já tinha migração quando a cópia pegou a trava"

_RELACOES = ("SELECT c.relname::text, c.relkind::text FROM pg_catalog.pg_class c "
             "WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind::text <> 't'")
_FUNCOES = "SELECT count(*) FROM pg_catalog.pg_proc WHERE pronamespace = current_schema()::regnamespace"


def assinatura(pasta: Path) -> str:
    """O nome e o conteúdo de cada arquivo de migração da pasta, resumidos num hash."""
    resumo = hashlib.sha256()
    for numero, nome, arquivo in db.listar_migracoes(pasta):
        resumo.update(f"{numero}:{nome}:".encode())
        resumo.update(arquivo.read_bytes())
    return resumo.hexdigest()


_SET = re.compile(r"SET (\w+) = .*;")


def sql_da_copia(texto_do_dump: str, esquema: str, configuracoes_do_servidor: set[str] | None = None) -> str:
    """O texto do pg_dump pronto para rodar em outro esquema: sem os comandos do psql (\\restrict e \\unrestrict), sem o
    CREATE SCHEMA, que já existe, e sem a troca do search_path para vazio. Com o search_path do esquema, as funções SQL
    que chamam outras sem o nome do esquema funcionam como na migração de verdade, que roda com esse search_path.

    Com a lista das configurações do servidor, sai também o SET de uma configuração que o servidor não conhece. O pg_dump
    17 da máquina da CI escreve SET transaction_timeout = 0, e o Postgres 16 da CI recusa essa linha."""
    fora = (f"CREATE SCHEMA {esquema};", "SELECT pg_catalog.set_config('search_path', '', false);")

    def fica(linha: str) -> bool:
        if linha.startswith(("\\restrict ", "\\unrestrict ")) or linha in fora:
            return False
        configuracao = _SET.fullmatch(linha)
        return not (configuracao and configuracoes_do_servidor is not None
                    and configuracao.group(1) not in configuracoes_do_servidor)

    # Só o \n separa as linhas: um \r dentro de um texto da migração (o btrim da forma_de_contato tem um) fica como está.
    return "\n".join(linha for linha in texto_do_dump.split("\n") if fica(linha))


class Modelos:
    """Guarda a fotografia do banco migrado de cada instância e copia para os esquemas novos."""

    def __init__(self, migrar_de_verdade, pg_dump: str | None = None):
        self.migrar_de_verdade = migrar_de_verdade
        self.pg_dump = pg_dump if pg_dump is not None else shutil.which("pg_dump")
        self.fotografias: dict[tuple[str, str], tuple[str, str]] = {}
        self.recusadas: dict[tuple[str, str], str] = {}  # a chave e o motivo: essa instância migra sempre de verdade
        self.copias = 0
        self._assinaturas: dict[Path, str] = {}

    def vale(self, con, pasta) -> bool:
        return (not os.environ.get(VARIAVEL_DESLIGA) and bool(self.pg_dump) and not con.in_transaction
                and Path(pasta).resolve() == db.PASTA_MIGRACOES.resolve())

    def migrar(self, con, pasta: Path = db.PASTA_MIGRACOES) -> list[int]:
        if not self.vale(con, pasta):
            return self.migrar_de_verdade(con, pasta)
        db._bootstrap(con)  # o db.migrar de verdade começa assim, e a chamada não muda o esquema que já tem as tabelas
        identidade = self.identidade_do_comeco(con)
        if identidade is None:
            return self.migrar_de_verdade(con, pasta)
        pasta = Path(pasta).resolve()
        if pasta not in self._assinaturas:
            self._assinaturas[pasta] = assinatura(pasta)
        chave = (self._assinaturas[pasta], identidade["instancia"])
        todas = [numero for numero, _, _ in db.listar_migracoes(pasta)]
        fotografia = self.fotografias.get(chave)
        if fotografia is None:
            aplicadas = self.migrar_de_verdade(con, pasta)
            if chave not in self.recusadas and aplicadas == todas:
                self.fotografar(con, chave)
            return aplicadas
        motivo = self.copiar(con, fotografia, identidade)
        if motivo is None:
            self.copias += 1
            return todas
        if motivo != FORA_DO_COMECO:
            # A cópia falhou: a instância migra de verdade daqui em diante, e o motivo fica para o teste mostrar.
            self.recusadas[chave] = motivo
            del self.fotografias[chave]
        return self.migrar_de_verdade(con, pasta)

    @staticmethod
    def identidade_do_comeco(con) -> dict[str, str] | None:
        """As linhas da meta quando o esquema está como o db.conectar o deixa antes da primeira migração, ou None."""
        if db.versao_atual(con) != 0:
            return None
        if {(nome, tipo) for nome, tipo in con.execute(_RELACOES).fetchall()} != RELACOES_DO_COMECO:
            return None
        if con.execute(_FUNCOES).fetchone()[0]:
            return None
        linhas = {chave: valor for chave, valor in con.execute("SELECT chave, valor FROM meta").fetchall()}
        if not linhas.get("instancia") or not set(linhas) <= CHAVES_DO_COMECO:
            return None
        return linhas

    def fotografar(self, con, chave) -> None:
        esquema = con.execute("SELECT current_schema()").fetchone()[0]
        try:
            # Sem text=True: o modo texto do subprocess troca o \r por \n e mudaria os textos gravados nas migrações.
            r = subprocess.run([self.pg_dump, "--schema", esquema, "--no-owner", "--inserts", con.info.dsn],
                               capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as erro:
            self.recusadas[chave] = f"o pg_dump não rodou: {erro}"
            return
        saida = r.stdout.decode("utf-8")
        if r.returncode != 0 or f"CREATE SCHEMA {esquema};" not in saida:
            erro = r.stderr.decode("utf-8", "replace").strip()[:300]
            self.recusadas[chave] = f"o pg_dump saiu com {r.returncode}: {erro}"
            return
        configuracoes = {nome for (nome,) in con.execute("SELECT name FROM pg_catalog.pg_settings").fetchall()}
        self.fotografias[chave] = (esquema, sql_da_copia(saida, esquema, configuracoes))

    @staticmethod
    def copiar(con, fotografia, identidade) -> str | None:
        """Troca as duas tabelas do começo pela fotografia, numa transação com a trava do db.migrar. Devolve None quando
        copiou. Sem mudar nada, devolve FORA_DO_COMECO quando outra conexão migrou o esquema antes, ou o erro da cópia."""
        origem, sql = fotografia
        with psycopg.connect(con.info.dsn, autocommit=True) as outra:
            esquema = outra.execute("SELECT current_schema()").fetchone()[0]
            outra.execute("BEGIN")
            try:
                outra.execute(db.SQL_TRAVA)
                if outra.execute("SELECT count(*) FROM schema_version").fetchone()[0] != 0:
                    outra.execute("ROLLBACK")
                    return FORA_DO_COMECO
                outra.execute("DROP TABLE schema_version, meta")
                outra.execute(sql.replace(origem, esquema))
                for chave_da_meta, valor in identidade.items():
                    outra.execute(f"INSERT INTO {guarda.TABELA_DA_IDENTIDADE} (chave, valor) VALUES (%s, %s) "
                                  "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor", (chave_da_meta, valor))
            except psycopg.Error as erro:
                outra.execute("ROLLBACK")
                return f"a cópia falhou: {str(erro).strip()[:300]}"
            outra.execute("COMMIT")
        return None
