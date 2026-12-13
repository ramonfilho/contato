"""A classificação do contrato potencial: o que a leitura do objeto achou (migração 0021, 12/12/2026).

Entrada: uma lista de até 500 classificações, cada uma com fonte, chave_origem, produto, termo, classificacao,
em_duvida, classificada_por e, se houver, motivo. Na nuvem ela chega pela operação classificacoes.gravar da função do
banco (contato/lambdas/banco.py).
O que acontece:
1- a lista inteira é conferida antes da primeira gravação, e um item fora da regra recusa o pedido sem gravar nada.
2- cada item entra na tabela classificacao_do_contrato_potencial, numa transação só, com teto de 10 segundos por
   comando. O item que já existe (mesma publicação, mesmo produto e mesmo termo) é regravado, e é assim que a
   classificação final troca a anotação de dúvida (decisão 973 do registro do Escritório).
3- o item cuja publicação não está na tabela publicacao fica de fora e é contado em sem_publicacao.
A gravação não apaga linha e não toca em outra tabela. Enquanto em_duvida for 1, o órgão continua na lista alvo.
Saída: {"gravadas": n, "sem_publicacao": n}.
"""
from __future__ import annotations

import re
from typing import Any

from contato import config, db
from contato.publicacao import PedidoInvalido

LIMITE_MAXIMO = 500
TETO_POR_COMANDO_MS = 10_000
MOTIVO_MAXIMO = 500
CLASSIFICACOES = ("produto_nosso", "modulo", "servico_de_pessoas", "fora")
OBRIGATORIOS = frozenset({"fonte", "chave_origem", "produto", "termo", "classificacao", "em_duvida",
                          "classificada_por"})
CAMPOS = OBRIGATORIOS | {"motivo"}
_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")
_QUEM = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")

_GRAVAR = (
    "INSERT INTO classificacao_do_contrato_potencial (fonte, chave_origem, produto, termo, classificacao, em_duvida, "
    "motivo, classificada_por, classificada_em) "
    "SELECT v.fonte, v.chave_origem, v.produto, v.termo, v.classificacao, v.em_duvida, v.motivo, v.classificada_por, "
    "v.classificada_em FROM (VALUES (%(fonte)s::text, %(chave_origem)s::text, %(produto)s::text, %(termo)s::text, "
    "%(classificacao)s::text, %(em_duvida)s::integer, %(motivo)s::text, %(classificada_por)s::text, %(agora)s::text)) "
    "AS v (fonte, chave_origem, produto, termo, classificacao, em_duvida, motivo, classificada_por, classificada_em) "
    "WHERE EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = v.fonte AND p.chave_origem = v.chave_origem) "
    "ON CONFLICT (fonte, chave_origem, produto, termo) DO UPDATE SET classificacao = EXCLUDED.classificacao, "
    "em_duvida = EXCLUDED.em_duvida, motivo = EXCLUDED.motivo, classificada_por = EXCLUDED.classificada_por, "
    "classificada_em = EXCLUDED.classificada_em"
)


def _texto(item: dict, campo: str) -> str:
    valor = item.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise PedidoInvalido(f"{campo} tem de ser um texto nao vazio")
    return valor


def _conferida(item: Any) -> dict:
    """O item no formato da tabela, ou PedidoInvalido com o motivo."""
    if not isinstance(item, dict):
        raise PedidoInvalido("cada classificacao tem de ser um objeto com os campos da tabela")
    faltam, sobram = OBRIGATORIOS - set(item), set(item) - CAMPOS
    if faltam or sobram:
        raise PedidoInvalido(f"campos que faltam: {sorted(faltam)}, campos que sobram: {sorted(sobram)}")
    fonte = _texto(item, "fonte")
    if not _FONTE.match(fonte):
        raise PedidoInvalido("fonte tem de ser como pncp: letras minusculas, numeros e sublinhado")
    produto = _texto(item, "produto")
    if not config.PADRAO_PRODUTO.match(produto):
        raise PedidoInvalido("produto tem de ser o identificador do catalogo, como ouvidoria")
    if item["classificacao"] not in CLASSIFICACOES:
        raise PedidoInvalido(f"classificacao tem de ser uma de {list(CLASSIFICACOES)}")
    if not isinstance(item["em_duvida"], bool):
        raise PedidoInvalido("em_duvida tem de ser true ou false")
    motivo = item.get("motivo")
    if motivo is not None and (not isinstance(motivo, str) or len(motivo) > MOTIVO_MAXIMO):
        raise PedidoInvalido(f"motivo tem de ser um texto de ate {MOTIVO_MAXIMO} caracteres, ou nulo")
    quem = _texto(item, "classificada_por")
    if not _QUEM.match(quem):
        raise PedidoInvalido("classificada_por tem de ser como agente-haiku: letras minusculas, numeros, - e _")
    return {"fonte": fonte, "chave_origem": _texto(item, "chave_origem"), "produto": produto,
            "termo": _texto(item, "termo"), "classificacao": item["classificacao"], "em_duvida": int(item["em_duvida"]),
            "motivo": motivo or None, "classificada_por": quem}


def gravar(con: db.Conexao, classificacoes: Any, *, agora: str | None = None) -> dict:
    """Grava as classificações numa transação, e a segunda classificação do mesmo item troca a primeira."""
    if not isinstance(classificacoes, list) or not 1 <= len(classificacoes) <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"classificacoes tem de ser uma lista de 1 a {LIMITE_MAXIMO} itens")
    conferidas = [_conferida(item) for item in classificacoes]
    agora = agora or db.agora_iso()
    gravadas = 0
    with db.escrever(con):
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        for item in conferidas:
            gravadas += con.execute(_GRAVAR, {**item, "agora": agora}).rowcount
    return {"gravadas": gravadas, "sem_publicacao": len(conferidas) - gravadas}
