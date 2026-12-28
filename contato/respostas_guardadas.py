"""As respostas do modelo da tela Compras parecidas que valem para as próximas vezes (26/12/2026, migração 0055).

Para que serve: o modelo muda de resposta de uma vez para a outra com a mesma pergunta. Guardada, a primeira vale para todos por VALE_POR_DIAS.
O que consome: a tabela resposta_guardada_do_modelo. Quem usa: compras_para_escolher.candidatas, que já devolve a resposta junto da lista, e a tela, pelas operações
respostas_guardadas.ler e respostas_guardadas.guardar. A cópia das 23:50 (contato/lambdas/compras_copia.py) usa a respostas_guardadas.guardar_os_nomes_prontos, que põe na tabela
os nomes que vêm no pacote (contato/nomes_da_coisa.py, respostas_prontas), e a primeira pessoa que digita a palavra não espera o modelo. Como se prova: tests/test_mesmas_palavras.py
e tests/test_nomes_da_coisa.py.

O nome de cada resposta (contato/mesmas_palavras.py, chave_da_resposta) junta o modelo, a pergunta, as palavras do pedido e as compras que o modelo leu. Por isso a compra que
entra ou sai da lista, ou a pergunta que muda numa versão nova, dá outra chave, e a resposta velha nunca serve para outra lista. A resposta tem só chaves de compra e a palavra que o
modelo disse, sem o texto do pedido. O usuário da função não apaga linha, e a resposta vencida é trocada quando a mesma pergunta volta.
"""
from __future__ import annotations

import json
import re
from typing import Any

from contato import db, nomes_da_coisa

VALE_POR_DIAS = 30
TROCA_ANTES = 2          # a rotina é uma por noite. A resposta do pacote é renovada dois dias antes de vencer, e a noite que falha não deixa ninguém esperando
MAXIMO_POR_VEZ = 20
TAMANHO_MAXIMO = 4000
CHAVE = re.compile(r"[0-9a-f]{64}")


class EntradaInvalida(ValueError):
    """As chaves ou as respostas não seguem o formato."""


def _chaves(chaves: Any) -> list[str]:
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_POR_VEZ or not all(isinstance(c, str) and CHAVE.fullmatch(c) for c in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_POR_VEZ} resumos")
    return chaves


def ler(con: db.Conexao, chaves: Any) -> dict[str, dict]:
    """{chave: resposta} das que estão guardadas e ainda valem. Entre a troca do código e a migração 0055 a tabela não existe, e nada está guardado."""
    _chaves(chaves)
    if con.execute("SELECT to_regclass('resposta_guardada_do_modelo') AS tabela").fetchone()["tabela"] is None:
        return {}
    return {l["chave"]: l["resposta"] for l in con.execute(
        "SELECT chave, resposta FROM resposta_guardada_do_modelo WHERE chave = ANY(%s) AND guardada_em > now() - make_interval(days => %s)",
        (chaves, VALE_POR_DIAS)).fetchall()}


def guardar(con: db.Conexao, respostas: Any) -> dict[str, int]:
    """Guarda as que ainda não existem. A que já está guardada e vale fica como está: quem chegou primeiro responde por todos."""
    if not isinstance(respostas, dict) or not all(isinstance(r, dict) and len(json.dumps(r)) <= TAMANHO_MAXIMO for r in respostas.values()):
        raise EntradaInvalida("respostas tem de ser {chave: resposta}")
    _chaves(list(respostas))
    guardadas = 0
    with con.transaction():
        for chave, resposta in sorted(respostas.items()):
            guardadas += con.execute(
                "INSERT INTO resposta_guardada_do_modelo (chave, resposta) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() "
                "WHERE resposta_guardada_do_modelo.guardada_em <= now() - make_interval(days => %s)", (chave, json.dumps(resposta), VALE_POR_DIAS)).rowcount
    return {"guardadas": guardadas}


def guardar_os_nomes_prontos(con: db.Conexao) -> dict[str, int]:
    """Põe na tabela os nomes que vêm no pacote. A resposta que já está nela e ainda vale fica como está, e a que está para vencer é renovada: {"no_pacote", "guardadas"}."""
    prontas = nomes_da_coisa.respostas_prontas()
    guardadas = con.execute(
        "INSERT INTO resposta_guardada_do_modelo (chave, resposta) SELECT key, value FROM jsonb_each(%s::jsonb) ORDER BY key ON CONFLICT (chave) DO UPDATE SET "
        "resposta = EXCLUDED.resposta, guardada_em = now() WHERE resposta_guardada_do_modelo.guardada_em <= now() - make_interval(days => %s)",
        (json.dumps(prontas), VALE_POR_DIAS - TROCA_ANTES)).rowcount
    return {"no_pacote": len(prontas), "guardadas": guardadas}


def primeiras(con: db.Conexao, respostas: dict[str, dict]) -> dict[str, dict]:
    """Guarda as respostas que ainda não existem e devolve a que vale para cada chave, que é sempre a primeira que chegou, sem prazo. É o que faz a pesquisa de preços dar o mesmo valor
    para a mesma compra com a mesma base (contato/pesquisa_de_precos.py)."""
    if respostas:
        con.execute("INSERT INTO resposta_guardada_do_modelo (chave, resposta) SELECT t.c, t.r::jsonb FROM unnest(%s::text[], %s::text[]) AS t(c, r) ON CONFLICT (chave) DO NOTHING",
                    (list(respostas), [json.dumps(r, ensure_ascii=False) for r in respostas.values()]))
    return as_que_ha(con, list(respostas))


def as_que_ha(con: db.Conexao, chaves: list[str]) -> dict[str, dict]:
    return {l["chave"]: l["resposta"] for l in con.execute("SELECT chave, resposta FROM resposta_guardada_do_modelo WHERE chave = ANY(%s)", (chaves,)).fetchall()} if chaves else {}


def pegar_a_vez(con: db.Conexao, chaves: list[str], quem: str, segundos: float) -> set[str]:
    """As perguntas que esta chamada pode fazer ao modelo. A que outra chamada já está fazendo não vem, até ela soltar ou o prazo dela acabar: a mesma pergunta não se paga duas vezes."""
    return {l["chave"] for l in con.execute(
        "INSERT INTO resposta_guardada_do_modelo (chave, resposta) SELECT c, jsonb_build_object('quem', %s::text, 'ate', extract(epoch FROM now()) + %s) FROM unnest(%s::text[]) AS c ORDER BY c "
        "ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() WHERE (resposta_guardada_do_modelo.resposta->>'ate')::float8 < extract(epoch FROM now()) "
        "RETURNING chave", (quem, segundos, chaves)).fetchall()} if chaves else set()


def soltar_a_vez(con: db.Conexao, quem: str, chaves: list[str]) -> int:
    return con.execute("UPDATE resposta_guardada_do_modelo SET resposta = jsonb_build_object('quem', '', 'ate', 0) WHERE chave = ANY(%s) AND resposta->>'quem' = %s", (_chaves_da_vez(chaves), quem)).rowcount


def _chaves_da_vez(chaves: Any) -> list[str]:
    if not isinstance(chaves, list) or not all(isinstance(c, str) and CHAVE.fullmatch(c) for c in chaves):
        raise EntradaInvalida("a vez se solta pela lista das chaves dela")
    return chaves
