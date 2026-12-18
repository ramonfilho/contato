"""A Lambda carga-mapa-compras-banco: a única peça da nuvem que abre o banco do piloto de compras de Contagem
(passo 2 do piloto, 18/12/2026). É o mesmo desenho da contato-venda-banco (contato/lambdas/banco.py): dentro da rede
privada, no grupo de segurança que o grupo do RDS já aceita na porta 5432, com uma lista fechada de operações.

Entrada: um evento {"op": ..., ...}, da prova (`aws lambda invoke`), das peças do piloto ou do relógio do piloto.
O que acontece: a operação precisa estar na lista fechada abaixo. A conexão abre pelo db.conectar_restrito, com a URL do
usuário restrito compras_app (a variável cifrada CONTATO_COMPRAS_BANCO_URL, que o Terraform monta), e a dona do banco
é conferida: um banco que não seja da instância compras é recusado. Ela fica aberta entre execuções da mesma função.
Saída: {"ok": true, "op": ..., "resultado": ...}, ou {"ok": false, ...} com o tipo do erro e a mensagem sem senha.

As operações (as peças seguintes do piloto entram por OPERACOES e por executar, uma PR por peça):
1- catalogo: as tabelas e visões do banco, quantas migrações de contato/migracoes_compras/ já estão aplicadas, a versão
   do esquema e o inet_client_addr() (172.31 é a rede privada).
2- ping: SELECT 1.
3- prova.gravar: {"texto": "..."}, uma linha em registro_de_prova_da_ligacao. O resultado é o id e a hora gravada.
4- prova.ler: {"limite": n}, as últimas linhas da mesma tabela, de 1 a 20 (o padrão é 5).
5- rotinas: o que o relógio do piloto chama (carga_mapa/terraform/compras_funcoes.tf). Roda cada rotina de ROTINAS, na
   ordem, e devolve o resultado de cada uma. Uma rotina que falha não impede as outras: ao fim, se alguma falhou, a
   operação responde com erro dizendo quais (e o log da função guarda o motivo de cada uma). Hoje ROTINAS tem a cópia
   noturna dos contratos do cliente (contato/compras_contratos.py, passo 8). O leitor do plano anual e o das compras
   entram nela quando suas PRs chegarem.
"""
from __future__ import annotations

import sys
from collections.abc import Callable

from contato import compras_contratos, config, db
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

INSTANCIA = "compras"
OPERACOES = ("catalogo", "ping", "prova.gravar", "prova.ler", "rotinas")
PASTA = db.PASTA_MIGRACOES.parent / "migracoes_compras"
TAMANHO_MAXIMO_DA_PROVA = 200
LIMITE_PADRAO_DA_PROVA = 5
LIMITE_MAXIMO_DA_PROVA = 20

# nome da rotina: função que recebe a conexão e devolve um dicionário. Uma PR por rotina acrescenta a dela aqui.
ROTINAS: dict[str, Callable[[db.Conexao], dict]] = {"contratos_do_cliente": compras_contratos.rotina}

_conexao: db.Conexao | None = None


def catalogo(con: db.Conexao) -> dict:
    migracoes = db.listar_migracoes(PASTA)
    endereco = con.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    return {
        "tabelas": db.tabelas(con),
        "visoes": db.visoes(con),
        "migracoes_do_pacote": len(migracoes),
        "versao_esquema": db.versao_atual(con),
        "endereco_cliente": None if endereco is None else str(endereco),
    }


def _sem_argumentos(op: str, argumentos: dict) -> None:
    if argumentos:
        raise EventoInvalido(f"a operacao {op} nao aceita {sorted(argumentos)}")


def prova_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"texto"}:
        raise EventoInvalido("prova.gravar pede so o campo texto")
    texto = argumentos["texto"]
    if not isinstance(texto, str) or not 1 <= len(texto) <= TAMANHO_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"texto tem de ser um texto de 1 a {TAMANHO_MAXIMO_DA_PROVA} caracteres")
    gravado_em = db.agora_iso()
    with db.escrever(con):
        linha = con.execute(
            "INSERT INTO registro_de_prova_da_ligacao (texto, gravado_em) VALUES (%s, %s) RETURNING id",
            (texto, gravado_em),
        ).fetchone()
    return {"id": int(linha["id"]), "gravado_em": gravado_em}


def prova_ler(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) - {"limite"}:
        raise EventoInvalido("prova.ler aceita so o campo limite")
    limite = argumentos.get("limite", LIMITE_PADRAO_DA_PROVA)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_DA_PROVA}")
    linhas = con.execute(
        "SELECT id, texto, gravado_em FROM registro_de_prova_da_ligacao ORDER BY id DESC LIMIT %s", (limite,)
    ).fetchall()
    return {"linhas": [{"id": int(l["id"]), "texto": l["texto"], "gravado_em": l["gravado_em"]} for l in linhas]}


def rotinas(con: db.Conexao) -> dict:
    resultados: dict[str, dict] = {}
    falhas: list[str] = []
    for nome, funcao in ROTINAS.items():
        try:
            resultados[nome] = funcao(con)
        except Exception as erro:  # noqa: BLE001 - uma rotina que falha não para as outras
            falhas.append(nome)
            print(f"[compras-banco] rotina {nome} falhou: {falha(None, erro)['erro']}", file=sys.stderr, flush=True)
    if falhas:
        raise RuntimeError(f"rotinas que falharam: {', '.join(falhas)} (o motivo de cada uma esta no log da funcao)")
    return {"rotinas": resultados}


def executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    if op == "catalogo":
        _sem_argumentos(op, argumentos)
        return catalogo(con)
    if op == "ping":
        _sem_argumentos(op, argumentos)
        return {"ping": int(con.execute("SELECT 1 AS um").fetchone()["um"])}
    if op == "prova.gravar":
        return prova_gravar(con, argumentos)
    if op == "prova.ler":
        return prova_ler(con, argumentos)
    if op == "rotinas":
        _sem_argumentos(op, argumentos)
        return rotinas(con)
    raise EventoInvalido(f"operacao sem executor: {op}")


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
        if instancia != INSTANCIA:
            raise EventoInvalido(f"esta funcao e so da instancia {INSTANCIA}, e o ambiente diz {instancia!r}")
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, executar(_abrir(instancia), op, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        _descartar_se_quebrada()
        resposta = falha(op, erro)
        print(f"[compras-banco] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
