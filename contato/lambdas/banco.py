"""A Lambda contato-venda-banco: a única peça da nuvem que abre o RDS (tarefa 3, item 10 do plano de 06/11/2026).

Entrada: um evento {"op": ..., ...} invocado pela Lambda porta, ou pelo `aws lambda invoke` da prova.
O que acontece: a operação precisa estar na lista fechada abaixo, e não existe operação de SQL livre. A conexão abre
pelo db.conectar_restrito (dona conferida, sem bootstrap e sem migração), com a URL do segredo banco_url, que na Lambda
é a variável cifrada CONTATO_VENDA_BANCO_URL. A conexão fica aberta entre execuções da mesma Lambda quente.
Saída: {"ok": true, "op": ..., "resultado": ...}, ou {"ok": false, ...} com o tipo do erro e a mensagem sem senha.

As cinco operações:
1- catalogo: as tabelas e visões do banco, quantas das migrações estão lá, a versão do esquema e o inet_client_addr(),
   que mostra de que endereço a conexão saiu (172.31 é a VPC padrão).
2- ping: SELECT 1.
3- runs.gasto_hoje: o gasto do dia em runs, em dólares.
4- runs.gravar: os campos de registro.validar_gravacao, e o resultado é o run_id.
5- runs.ler: {"run_id": ...}, e o resultado é a linha ou null.
"""
from __future__ import annotations

import re
import sys

from contato import config, db, registro
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

OPERACOES = ("catalogo", "ping", "runs.gasto_hoje", "runs.gravar", "runs.ler")
_PADRAO_TABELA = re.compile(r"^\s*CREATE TABLE (?:IF NOT EXISTS )?([a-z_][a-z0-9_]*)", re.MULTILINE | re.IGNORECASE)
_PADRAO_VISAO = re.compile(r"^\s*CREATE (?:OR REPLACE )?VIEW ([a-z_][a-z0-9_]*)", re.MULTILINE | re.IGNORECASE)

_conexao: db.Conexao | None = None


def esperado() -> tuple[list[str], list[str]]:
    """As tabelas e as visões que as migrações do pacote criam, na ordem dos arquivos."""
    tabelas: list[str] = []
    visoes: list[str] = []
    for _, _, arquivo in db.listar_migracoes():
        sql = arquivo.read_text(encoding="utf-8")
        tabelas += _PADRAO_TABELA.findall(sql)
        visoes += _PADRAO_VISAO.findall(sql)
    return tabelas, visoes


def catalogo(con: db.Conexao) -> dict:
    tabelas_esperadas, visoes_esperadas = esperado()
    tabelas = db.tabelas(con)
    visoes = db.visoes(con)
    endereco = con.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    achadas_t = [nome for nome in tabelas_esperadas if nome in tabelas]
    achadas_v = [nome for nome in visoes_esperadas if nome in visoes]
    return {
        "tabelas": tabelas,
        "visoes": visoes,
        "tabelas_das_migracoes": f"{len(achadas_t)} de {len(tabelas_esperadas)}",
        "visoes_das_migracoes": f"{len(achadas_v)} de {len(visoes_esperadas)}",
        "faltam": sorted(set(tabelas_esperadas + visoes_esperadas) - set(achadas_t + achadas_v)),
        "versao_esquema": db.versao_atual(con),
        "endereco_cliente": None if endereco is None else str(endereco),
    }


def _sem_argumentos(op: str, argumentos: dict) -> None:
    if argumentos:
        raise EventoInvalido(f"{op} nao recebe campos, e vieram {sorted(argumentos)}")


def executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    if op == "runs.gravar":
        return registro.gravar(con, argumentos)
    if op == "runs.ler":
        if set(argumentos) != {"run_id"}:
            raise EventoInvalido("runs.ler recebe so o campo run_id")
        return registro.ler(con, argumentos["run_id"])
    _sem_argumentos(op, argumentos)
    if op == "ping":
        registro.ping(con)
        return "pong"
    if op == "runs.gasto_hoje":
        return registro.gasto_hoje(con)
    return catalogo(con)


def _abrir(instancia: str) -> db.Conexao:
    global _conexao
    if _conexao is None or _conexao.closed or _conexao.broken:
        cfg = config.carregar(instancia)
        _conexao = db.conectar_restrito(instancia, db.url_da_config(cfg))
    return _conexao


def _descartar_se_quebrada() -> None:
    global _conexao
    if _conexao is not None and (_conexao.closed or _conexao.broken):
        _conexao = None


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, executar(_abrir(instancia), op, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        _descartar_se_quebrada()
        resposta = falha(op, erro)
        print(f"[contato-banco] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
