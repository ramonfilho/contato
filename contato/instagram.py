"""O aquecimento do Instagram (tarefa 3.9 na venda, 8.1 no partido): o registro de cada interação.

Entra o que o job aquece fez ou leu numa conta nossa: seguiu, deixou de seguir, curtiu, comentou,
respondeu, ou um comentário que chegou num post nosso. Antes de gravar uma ação nossa sobre outra conta
(seguir, curtir, comentar, responder), o registro confere nao_contatar pela chave do perfil e, quando o
perfil é a porta de uma pessoa, por todas as chaves dela (o hash da pessoa e os outros endereços), nos dois
bancos, como o envio de mensagem faz. Sai a linha em interacao_instagram, ou o erro NaoContatar, ou o erro
InteracaoRecusada quando a regra do aquecimento (3.9) não deixa:
- a conta precisa ser de Instagram e não estar aposentada;
- seguir de novo um perfil que já seguimos (sem deixar de seguir antes) é recusado, e a contagem de
  seguidas fica sem repetição;
- deixar de seguir só depois de 30 dias do último seguiu, e nunca um perfil que não seguimos;
- a resposta aponta para um comentário recebido da mesma conta;
- a mesma curtida no mesmo post não entra duas vezes (índice único).

A curva de seguidores é uma linha por conta e por dia em seguidores_dia (gravar_seguidores).
"""
from __future__ import annotations

import sqlite3

from contato import db, nao_contatar
from contato.envio import NaoContatar

ACOES_NOSSAS = ("seguiu", "deixou_de_seguir", "curtiu", "comentou", "respondeu")
RECEBIDAS = ("comentario_recebido",)
CONFERE_NAO_CONTATAR = ("seguiu", "curtiu", "comentou", "respondeu")


class InteracaoRecusada(ValueError):
    """A regra do aquecimento (3.9) não deixa gravar esta interação."""


def perfil_barrado(con: sqlite3.Connection, perfil: str) -> bool:
    """O perfil, ou a pessoa dona de uma porta com esse perfil, está em nao_contatar."""
    normal = nao_contatar.normalizar_endereco(perfil, "instagram")
    chave = nao_contatar.chave_endereco(normal, "instagram")
    if con.execute("SELECT 1 FROM nao_contatar WHERE chave_hash = ?", (chave,)).fetchone():
        return True
    portas = con.execute("SELECT id FROM porta WHERE canal = 'instagram' AND endereco = ?", (normal,)).fetchall()
    return any(nao_contatar.barrada(con, int(porta["id"])) for porta in portas)


def _ultimo_seguir(con: sqlite3.Connection, conta_id: int, perfil: str) -> str | None:
    linha = con.execute(
        "SELECT tipo FROM interacao_instagram WHERE conta_id = ? AND perfil = ? AND tipo IN ('seguiu', 'deixou_de_seguir') "
        "ORDER BY em DESC, id DESC LIMIT 1",
        (conta_id, perfil),
    ).fetchone()
    return None if linha is None else str(linha["tipo"])


def registrar_interacao(
    con: sqlite3.Connection,
    *,
    conta_id: int,
    tipo: str,
    perfil: str,
    post_id: int | None = None,
    post_url: str | None = None,
    texto: str | None = None,
    pai_id: int | None = None,
    referencia: str | None = None,
    run_id: str | None = None,
    em: str | None = None,
) -> int:
    """Grava uma interação e devolve o id. O perfil entra normalizado (minúsculas, sem @)."""
    if tipo not in ACOES_NOSSAS + RECEBIDAS:
        raise ValueError(f"tipo de interacao desconhecido: {tipo!r}")
    normal = nao_contatar.normalizar_endereco(perfil, "instagram")
    if not normal:
        raise ValueError("perfil vazio")
    conta = con.execute("SELECT canal, estado FROM conta_envio WHERE id = ?", (conta_id,)).fetchone()
    if conta is None:
        raise LookupError(f"conta {conta_id} nao existe")
    if conta["canal"] != "instagram" or conta["estado"] == "aposentada":
        raise InteracaoRecusada(f"conta {conta_id} e {conta['canal']} {conta['estado']}: o aquecimento e so de conta de Instagram viva")
    if tipo in CONFERE_NAO_CONTATAR and perfil_barrado(con, normal):
        raise NaoContatar(f"o perfil {normal} pediu para nao ser contatado")
    if tipo == "seguiu" and _ultimo_seguir(con, conta_id, normal) == "seguiu":
        raise InteracaoRecusada(f"a conta {conta_id} ja segue {normal}")
    if tipo == "deixou_de_seguir":
        dia = (em or db.agora_iso())[:10]
        if _ultimo_seguir(con, conta_id, normal) != "seguiu" or not pode_deixar_de_seguir(con, conta_id, normal, dia):
            raise InteracaoRecusada(f"a conta {conta_id} nao deixa de seguir {normal}: nao segue, ou seguiu ha menos de 30 dias")
    if tipo == "respondeu":
        pai = con.execute("SELECT tipo, conta_id FROM interacao_instagram WHERE id = ?", (pai_id,)).fetchone()
        if pai is None or pai["tipo"] != "comentario_recebido" or pai["conta_id"] != conta_id:
            raise InteracaoRecusada(f"a resposta precisa apontar para um comentario recebido da conta {conta_id}")
    with db.escrever(con):
        cursor = con.execute(
            "INSERT INTO interacao_instagram (conta_id, tipo, perfil, post_id, post_url, texto, pai_id, referencia, "
            "run_id, em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (conta_id, tipo, normal, post_id, post_url, texto, pai_id, referencia, run_id, em or db.agora_iso()),
        )
    return int(cursor.lastrowid)


def gravar_seguidores(
    con: sqlite3.Connection, *, conta_id: int, seguidores: int, seguindo: int | None = None, posts: int | None = None
) -> str:
    """Grava a leitura de hoje da conta. Ler de novo no mesmo dia troca a linha do dia. Devolve o dia."""
    agora = db.agora_iso()
    dia = agora[:10]
    with db.escrever(con):
        con.execute(
            "INSERT INTO seguidores_dia (conta_id, dia, seguidores, seguindo, posts, lido_em) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(conta_id, dia) DO UPDATE SET seguidores = excluded.seguidores, seguindo = excluded.seguindo, "
            "posts = excluded.posts, lido_em = excluded.lido_em",
            (conta_id, dia, seguidores, seguindo, posts, agora),
        )
    return dia


def pode_deixar_de_seguir(con: sqlite3.Connection, conta_id: int, perfil: str, hoje: str | None = None) -> bool:
    """A regra da 3.9: nunca deixa de seguir antes de 30 dias desde que seguiu."""
    normal = nao_contatar.normalizar_endereco(perfil, "instagram")
    linha = con.execute(
        "SELECT MAX(substr(em, 1, 10)) FROM interacao_instagram WHERE conta_id = ? AND perfil = ? AND tipo = 'seguiu'",
        (conta_id, normal),
    ).fetchone()
    if linha is None or linha[0] is None:
        return False
    dia = hoje or db.agora_iso()[:10]
    dias = con.execute("SELECT julianday(?) - julianday(?)", (dia, linha[0])).fetchone()[0]
    return dias >= 30


def comentarios_pendentes(con: sqlite3.Connection, horas: float = 24) -> list[sqlite3.Row]:
    """A consulta 17 com nao_contatar: comentários recebidos sem resposta há mais de `horas`, sem os
    perfis que pediram para sair. O SQL da consulta 17 sozinho não enxerga nao_contatar (o SQLite não
    calcula sha256), e por isso o modo responde do aquece lê esta função."""
    linhas = con.execute(
        "SELECT r.id, r.conta_id, r.perfil, r.texto, r.em FROM interacao_instagram r "
        "WHERE r.tipo = 'comentario_recebido' AND NOT EXISTS (SELECT 1 FROM interacao_instagram x WHERE x.pai_id = r.id) "
        "AND (julianday('now', '-3 hours') - julianday(substr(r.em, 1, 19))) * 24 > ? ORDER BY r.em",
        (horas,),
    ).fetchall()
    return [linha for linha in linhas if not perfil_barrado(con, linha["perfil"])]
