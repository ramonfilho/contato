"""A consulta livre de leitura: um SELECT escrito na hora, rodado com as travas abaixo (11/12/2026).

Por que existe: cada pergunta nova sobre a base (quantas publicações de um dia, quais órgãos de um tipo) pedia uma
operação nova na função do banco, com PR e publicação. Esta operação deixa um agente fazer a pergunta na hora, sem
abrir o banco pelo Mac e sem conseguir gravar.

Entrada: o texto de uma consulta, em {"op": "consulta.ler", "sql": "..."}.
O que acontece, nesta ordem:
  1. O texto é conferido antes de chegar ao banco (validar): um comando só, que começa por SELECT ou WITH, sem
     comentário, sem citar tabela bloqueada e sem chamar função que roda SQL montado, trava o banco ou mexe na sessão.
  2. A conexão abre uma transação só de leitura, com limite de LIMITE_MS por comando. O Postgres recusa nela qualquer
     gravação, e não deixa a transação voltar a aceitar escrita.
  3. O plano da consulta (EXPLAIN, que não executa) mostra as tabelas que ela leria de verdade. É assim que a visão
     que lê tabela bloqueada (a destino lê pessoa e porta) também é recusada, mesmo sem o nome no texto.
  4. A consulta roda dentro de um cursor do servidor (DECLARE CURSOR), que só aceita leitura, e a função busca no
     máximo LIMITE_LINHAS + 1 linhas. O resto do resultado não sai do banco.
  5. A transação termina sempre em ROLLBACK, então nada do que a consulta ajustou na sessão continua valendo.
Saída: {"colunas": [...], "linhas": [[...], ...], "total": n, "cortada": true ou false, "limite_linhas": 500,
"limite_segundos": 10, "tabelas_lidas": [...], "papel": "..."}. cortada vem true quando a consulta tinha mais de 500 linhas, e a
resposta traz só as 500 primeiras. A consulta recusada levanta ConsultaRecusada, com o motivo.

O que a conferência do texto não garante: ela é uma lista de proibições, e lista de proibições nunca é completa.
A barreira do próprio banco é o papel PAPEL_CONSULTA (contato_consulta), que só tem SELECT e não alcança pessoa nem
porta, nem a visão que lê uma das duas. Ele não tem login nem senha: o usuário restrito da função (contato_lambda) é
membro dele, e a transação da consulta troca para ele com SET LOCAL ROLE antes de rodar qualquer coisa. Quem cria o
papel é o dono do banco, pela operação papel_de_consulta da função da migração (carga_mapa/permissoes.py). Enquanto
o papel não existe no banco, a consulta roda com o usuário restrito e conta só com as travas daqui, e a resposta
diz em papel com qual dos dois ela rodou. A volta ao usuário restrito no meio da consulta pediria set_config, que
a conferência do texto recusa.
"""
from __future__ import annotations

import json
import re
import uuid

from psycopg import sql as _sql
from psycopg.rows import tuple_row

from contato import db
from contato.lambdas import EventoInvalido

# Dado pessoal: as duas tabelas ficam fora da consulta livre até decisão em contrário.
TABELAS_BLOQUEADAS = ("pessoa", "porta")
# O papel do banco só com SELECT, sem as tabelas bloqueadas. Nasce pela operação papel_de_consulta da função da migração.
PAPEL_CONSULTA = "contato_consulta"
LIMITE_LINHAS = 500
LIMITE_MS = 10_000
MAXIMO_DE_CARACTERES = 20_000

# As funções pg_* que só medem e podem ser chamadas. Toda outra função pg_* é recusada, porque a família tem trava
# consultiva (que sobrevive ao ROLLBACK e pararia os leitores), derrubada de conexão, leitura de arquivo e espera.
FUNCOES_PG_LIBERADAS = frozenset({
    "pg_relation_size", "pg_total_relation_size", "pg_table_size", "pg_indexes_size", "pg_size_pretty", "pg_typeof",
    "pg_get_viewdef", "pg_get_indexdef", "pg_get_constraintdef",
})
_COMECO = re.compile(r"^\s*(select|with)(?![a-z0-9_])", re.IGNORECASE)
_PALAVRA_BLOQUEADA = re.compile(
    r"(?<![a-z0-9_])(" + "|".join(TABELAS_BLOQUEADAS) + r")(?![a-z0-9_])", re.IGNORECASE)
_FUNCAO_PG = re.compile(r"(?<![a-z0-9_])(pg_[a-z0-9_]*)\s*\(", re.IGNORECASE)
# Funções que rodam um texto de SQL montado na hora (o nome da tabela chegaria escondido numa concatenação), que mudam
# a sessão ou que mexem em sequência e em objeto grande.
_FUNCAO_PROIBIDA = re.compile(
    r"(?<![a-z0-9_])([a-z0-9_]*_to_xml[a-z0-9_]*|ts_stat|ts_rewrite|dblink[a-z0-9_]*|crosstab[a-z0-9_]*|set_config"
    r"|lo_[a-z0-9_]*|nextval|setval|xpath_table)(?![a-z0-9_])", re.IGNORECASE)
_NOME_ESCAPADO = re.compile(r'u&\s*["\']', re.IGNORECASE)


class ConsultaRecusada(EventoInvalido):
    """A consulta livre que não passou numa das travas. A mensagem diz qual."""


def validar(sql: object) -> str:
    """Confere o texto antes de ele chegar ao banco e devolve a consulta sem o ponto e vírgula do fim."""
    if not isinstance(sql, str) or not sql.strip():
        raise ConsultaRecusada("consulta.ler recebe o campo sql, com o texto de uma consulta")
    if len(sql) > MAXIMO_DE_CARACTERES:
        raise ConsultaRecusada(f"a consulta tem {len(sql)} caracteres, e o limite e {MAXIMO_DE_CARACTERES}")
    texto = sql.strip()
    if texto.endswith(";"):
        texto = texto[:-1].rstrip()
    if ";" in texto:
        raise ConsultaRecusada("a consulta tem de ser um comando so: ponto e virgula no meio do texto e recusado, "
                               "mesmo dentro de aspas")
    if "--" in texto or "/*" in texto:
        raise ConsultaRecusada("comentario de SQL nao entra na consulta livre")
    if not _COMECO.match(texto):
        raise ConsultaRecusada("a consulta tem de comecar por SELECT ou WITH")
    if _NOME_ESCAPADO.search(texto):
        raise ConsultaRecusada("nome ou texto com escape Unicode (U&) nao entra na consulta livre")
    sem_aspas = texto.replace('"', "")
    bloqueada = _PALAVRA_BLOQUEADA.search(sem_aspas)
    if bloqueada:
        raise ConsultaRecusada(f"a tabela {bloqueada.group(1).lower()} guarda dado pessoal e esta bloqueada na "
                               "consulta livre, e a palavra nao pode aparecer no texto")
    proibida = _FUNCAO_PROIBIDA.search(sem_aspas)
    if proibida:
        raise ConsultaRecusada(f"a funcao {proibida.group(1).lower()} nao entra na consulta livre")
    for achado in _FUNCAO_PG.finditer(sem_aspas):
        nome = achado.group(1).lower()
        if nome not in FUNCOES_PG_LIBERADAS:
            raise ConsultaRecusada(f"a funcao {nome} nao entra na consulta livre (so as de medida: "
                                   f"{', '.join(sorted(FUNCOES_PG_LIBERADAS))})")
    return texto


def _tabelas_do_plano(no: object, achadas: set[str]) -> set[str]:
    """Os nomes das tabelas que o plano lê, em qualquer profundidade (a visão já vem aberta nas tabelas dela)."""
    if isinstance(no, dict):
        nome = no.get("Relation Name")
        if isinstance(nome, str):
            achadas.add(nome)
        for valor in no.values():
            _tabelas_do_plano(valor, achadas)
    elif isinstance(no, list):
        for item in no:
            _tabelas_do_plano(item, achadas)
    return achadas


def _valor(valor: object) -> object:
    """O valor como o JSON da resposta aceita: data, hora, decimal e bytes viram texto."""
    if valor is None or isinstance(valor, (str, int, float, bool)):
        return valor
    return json.loads(json.dumps(valor, default=str))


def _troca_de_papel(con: db.Conexao) -> str:
    """Dentro da transação, passa a rodar como PAPEL_CONSULTA quando ele existe e o usuário da conexão é membro dele.
    Devolve o nome do papel com que a consulta vai rodar. O SET LOCAL acaba no ROLLBACK da transação."""
    membro = con.execute(
        "SELECT pg_has_role(current_user, oid, 'MEMBER') FROM pg_roles WHERE rolname = %s", (PAPEL_CONSULTA,)).fetchone()
    if membro is None or not membro[0]:
        return str(con.execute("SELECT current_user").fetchone()[0])
    con.execute(_sql.SQL("SET LOCAL ROLE {}").format(_sql.Identifier(PAPEL_CONSULTA)))
    return PAPEL_CONSULTA


def ler(con: db.Conexao, sql: object) -> dict:
    """Roda a consulta com as travas do cabeçalho e devolve as linhas, no máximo LIMITE_LINHAS."""
    texto = validar(sql)
    if con.in_transaction:
        raise ConsultaRecusada("a conexao ja esta numa transacao, e a consulta livre so roda fora de uma")
    con.execute("BEGIN TRANSACTION READ ONLY")
    try:
        con.execute(f"SET LOCAL statement_timeout = {int(LIMITE_MS)}")
        papel = _troca_de_papel(con)
        plano = con.execute("EXPLAIN (FORMAT JSON) " + texto).fetchone()[0]
        if isinstance(plano, str):
            plano = json.loads(plano)
        lidas = sorted(_tabelas_do_plano(plano, set()))
        bloqueadas = [nome for nome in lidas if nome.lower() in TABELAS_BLOQUEADAS]
        if bloqueadas:
            raise ConsultaRecusada(f"a consulta leria {', '.join(bloqueadas)} (por uma visao ou por nome escrito de "
                                   "outro jeito), que guarda dado pessoal e esta bloqueada")
        with con.cursor(name=f"consulta_{uuid.uuid4().hex[:12]}", row_factory=tuple_row) as cursor:
            cursor.execute(texto)
            linhas = cursor.fetchmany(LIMITE_LINHAS + 1)
            colunas = [coluna.name for coluna in cursor.description or []]
    finally:
        try:
            con.execute("ROLLBACK")
        except Exception:  # noqa: BLE001 - a conexão quebrada é descartada pela função do banco
            pass
    cortada = len(linhas) > LIMITE_LINHAS
    linhas = linhas[:LIMITE_LINHAS]
    return {
        "colunas": colunas,
        "linhas": [[_valor(valor) for valor in linha] for linha in linhas],
        "total": len(linhas),
        "cortada": cortada,
        "limite_linhas": LIMITE_LINHAS,
        "limite_segundos": LIMITE_MS // 1000,
        "tabelas_lidas": lidas,
        "papel": papel,
    }
