"""O anexo da cotação no banco do piloto: quem vê o processo pode anexar a ele e ler o que está anexado (item 4.4, pacote anexo-da-cotacao).

Entrada: o usuário que age (o id que o login devolveu), o processo e os dados do arquivo que a tela já mandou ao S3 (chave, nome, tipo,
tamanho, SHA-256 e data da cotação). O arquivo em si nunca passa por aqui.
Processamento: toda operação roda em nome do usuário (acesso_do_piloto.py), e a regra de acesso por linha da migração 0037 faz o resto: o
processo de outra secretaria responde igual ao processo que não existe, e o anexo dele também. Quem fala com esta função é a tela, que
primeiro pergunta `autorizar`, só então manda o arquivo ao S3 e por fim `registrar`.
Saída: dicionários simples (a recusa de regra volta como resposta, e não como erro da operação, para a tela mostrar o texto).

Fica separado de contato/anexo_da_cotacao.py porque a tela não carrega o psycopg na partida a frio, e este módulo carrega.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

import psycopg

from contato import acesso_do_piloto, db
from contato.lambdas import EventoInvalido

PASTA_NO_S3 = "anexos-da-cotacao"
TIPOS = ("pdf", "png", "jpg", "docx", "xlsx")
TAMANHO_MAXIMO = 4_000_000  # bytes: o endereço da função aceita corpo de até 6 MB, e o formulário em base64 cresce um terço
OPERACOES = ("anexo_da_cotacao.autorizar", "anexo_da_cotacao.registrar", "anexo_da_cotacao.listar", "anexo_da_cotacao.ler")
FORA_DO_ALCANCE = "processo fora do alcance do usuario"
PADRAO_SHA = re.compile(r"^[0-9a-f]{64}$")
COLUNAS = ("a.id, a.processo_id, a.nome_do_arquivo, a.tipo, a.tamanho_em_bytes, a.sha256, a.data_da_cotacao::text AS data_da_cotacao, "
           "a.chave_do_arquivo, a.enviado_em")


def _inteiro(argumentos: dict, campo: str) -> int:
    valor = argumentos.get(campo)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise EventoInvalido(f"{campo} tem de ser um inteiro a partir de 1")
    return valor


def _so(op: str, argumentos: dict, esperados: tuple[str, ...]) -> None:
    if set(argumentos) != set(esperados):
        raise EventoInvalido(f"{op} recebe so {', '.join(esperados)}")


def _processo_visivel(v: Any, processo_id: int) -> dict | None:
    return v.execute("SELECT id, referencia, titulo FROM processo WHERE id = %s", (processo_id,)).fetchone()


def autorizar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Diz se o usuário vê o processo. É a pergunta que a tela faz antes de mandar qualquer byte ao S3."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        achou = _processo_visivel(v, processo_id)
    return {"pode": achou is not None, "processo": dict(achou) if achou else None}


def registrar(con: db.Conexao, usuario_id: int, processo_id: int, dados: dict[str, Any]) -> dict[str, Any]:
    """Grava o anexo no processo, em nome do usuário. Volta registrado=True com o id, ou registrado=False com o texto da regra."""
    try:
        data = dt.date.fromisoformat(str(dados["data_da_cotacao"]))
    except (KeyError, ValueError):
        return {"registrado": False, "texto": "data da cotacao fora do formato AAAA-MM-DD"}
    if data > dt.datetime.now(db.FUSO).date():
        return {"registrado": False, "texto": "a data da cotacao esta no futuro"}
    if dados.get("tipo") not in TIPOS or not isinstance(dados.get("tamanho_em_bytes"), int) or not 1 <= dados["tamanho_em_bytes"] <= TAMANHO_MAXIMO:
        return {"registrado": False, "texto": "tipo ou tamanho do arquivo fora do limite"}
    if not PADRAO_SHA.match(str(dados.get("sha256"))) or not str(dados.get("chave_do_arquivo", "")).startswith(f"{PASTA_NO_S3}/{processo_id}/"):
        return {"registrado": False, "texto": "chave ou impressao digital do arquivo fora do formato"}
    try:
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if _processo_visivel(a, processo_id) is None:
                return {"registrado": False, "texto": FORA_DO_ALCANCE}
            novo = a.execute(
                "INSERT INTO anexo_da_cotacao (processo_id, chave_do_arquivo, nome_do_arquivo, tipo, tamanho_em_bytes, sha256, "
                "data_da_cotacao, usuario_id, enviado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (processo_id, dados["chave_do_arquivo"], dados["nome_do_arquivo"], dados["tipo"], dados["tamanho_em_bytes"],
                 dados["sha256"], data, usuario_id, db.agora_iso())).fetchone()
    except psycopg.errors.CheckViolation:
        return {"registrado": False, "texto": "dados do anexo fora da regra do banco"}
    return {"registrado": True, "id": novo["id"]}


def listar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Os anexos do processo, do mais novo ao mais antigo. Processo que o usuário não vê volta visivel=False, sem anexo nenhum."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        achou = _processo_visivel(v, processo_id)
        if achou is None:
            return {"visivel": False, "processo": None, "anexos": []}
        linhas = v.execute(f"SELECT {COLUNAS} FROM anexo_da_cotacao a WHERE a.processo_id = %s "
                           "ORDER BY a.id DESC", (processo_id,)).fetchall()
    return {"visivel": True, "processo": dict(achou), "anexos": [dict(l) for l in linhas]}


def ler(con: db.Conexao, usuario_id: int, anexo_id: int) -> dict[str, Any]:
    """Os dados de um anexo (e a chave dele no S3), só se o usuário vê o processo. Quem não vê recebe achou=False, igual ao anexo que não existe."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        linha = v.execute(f"SELECT {COLUNAS} FROM anexo_da_cotacao a WHERE a.id = %s", (anexo_id,)).fetchone()
    return {"achou": linha is not None, "anexo": dict(linha) if linha else None}


def executar(con: db.Conexao, op: str, argumentos: dict) -> dict[str, Any]:
    """As operações anexo_da_cotacao.* da função do banco do piloto."""
    if op == "anexo_da_cotacao.autorizar":
        _so(op, argumentos, ("usuario_id", "processo_id"))
        return autorizar(con, _inteiro(argumentos, "usuario_id"), _inteiro(argumentos, "processo_id"))
    if op == "anexo_da_cotacao.listar":
        _so(op, argumentos, ("usuario_id", "processo_id"))
        return listar(con, _inteiro(argumentos, "usuario_id"), _inteiro(argumentos, "processo_id"))
    if op == "anexo_da_cotacao.ler":
        _so(op, argumentos, ("usuario_id", "anexo_id"))
        return ler(con, _inteiro(argumentos, "usuario_id"), _inteiro(argumentos, "anexo_id"))
    if op == "anexo_da_cotacao.registrar":
        _so(op, argumentos, ("usuario_id", "processo_id", "dados"))
        dados = argumentos["dados"]
        campos = {"chave_do_arquivo", "nome_do_arquivo", "tipo", "tamanho_em_bytes", "sha256", "data_da_cotacao"}
        if not isinstance(dados, dict) or set(dados) != campos:
            raise EventoInvalido("dados recebe so " + ", ".join(sorted(campos)))
        return registrar(con, _inteiro(argumentos, "usuario_id"), _inteiro(argumentos, "processo_id"), dados)
    raise EventoInvalido(f"operacao desconhecida: {op}")
