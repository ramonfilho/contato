"""O que a página da compra pergunta à pesquisa de preços (27/12/2026). Este arquivo é do pacote da pesquisa de preços: aqui está só o encaixe, para a página da
compra e o redator já chamarem a função certa. Enquanto ele não chega, nenhuma compra tem preço, e a página diz isso.

`resumo(v, processo_id)`: {total, itens: [{item_id, unitario, total, precos}]} da pesquisa da compra, ou None quando ela ainda não tem preço. `v` é a conexão que já
diz ao banco quem é o usuário (acesso_do_piloto.visao_do_usuario), e item_id é o id de item_do_pedido.
`o_que_impede(v, processo_id, acao)`: a frase que explica por que a pesquisa ainda não pode ser enviada ou fechada, ou None quando pode.
"""
from __future__ import annotations

from typing import Any

from contato import db


def resumo(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    return None


def o_que_impede(v: db.Conexao, processo_id: int, acao: str) -> str | None:
    return "a pesquisa de preços ainda não trouxe os preços desta compra" if resumo(v, processo_id) is None else None
