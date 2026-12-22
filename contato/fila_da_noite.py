"""A fila da noite: o pedido de compra parecida que não achou nada em nenhum dos dois bancos (item 0.1.13, 20/12/2026, migração 0037).

Para que serve: a tela de busca (contato/busca_nos_dois_bancos.py) pergunta ao banco do piloto e ao banco da captação ao mesmo tempo. Quando
os dois respondem e nenhum tem compra parecida, o pedido fica aqui para o leitor da noite (item 0.1.15) procurar o documento fora do horário
de uso. O pedido que acha compra parecida não entra: para ele o navegador do servidor baixa o arquivo da compra de fora mais parecida
direto do portal federal (Decisão 66, contato/texto_de_fora.py).
O que consome: a tabela pedido_sem_compra_parecida (migração 0037) e o cadastro de usuários (tabela usuario).
Quem usa: a tela, pela operação fila_da_noite.guardar da função do banco do piloto. O leitor da noite (0.1.15) lê as linhas com lido_em nulo.
Como se prova: tests/test_busca_nos_dois_bancos.py.

Entrada: o usuário, o tipo do documento e o objeto. Saída: {"id", "vezes", "nova"}. O mesmo objeto (sem diferença de maiúscula, acento e
espaço) e o mesmo tipo, pedidos de novo enquanto a linha está pendente, só somam em vezes.
"""
from __future__ import annotations

import unicodedata
from typing import Any

from contato import acesso_do_piloto, db

TIPOS = ("estudo_tecnico", "termo_de_referencia", "edital", "contrato")
TAMANHO_MINIMO, TAMANHO_MAXIMO = 3, 2000


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def chave_do_objeto(objeto: str) -> str:
    """O objeto sem acento, em minúscula e com um espaço só entre as palavras: "Café  TORRADO" e "cafe torrado" são o mesmo pedido."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", objeto) if unicodedata.category(c) != "Mn")
    return " ".join(sem_acento.lower().split())


def guardar(con: db.Conexao, *, usuario_id: int, tipo: str, objeto: str) -> dict[str, Any]:
    if isinstance(usuario_id, bool) or not isinstance(usuario_id, int) or acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise EntradaInvalida("usuario fora do cadastro")
    if tipo not in TIPOS:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS)}")
    if not isinstance(objeto, str) or not TAMANHO_MINIMO <= len(objeto.strip()) <= TAMANHO_MAXIMO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {TAMANHO_MINIMO} a {TAMANHO_MAXIMO} caracteres")
    objeto = " ".join(objeto.split())
    agora = db.agora_iso()
    with db.escrever(con):
        linha = con.execute(
            "INSERT INTO pedido_sem_compra_parecida (tipo, objeto, chave, usuario_id, pedido_em, ultimo_pedido_em) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tipo, chave) WHERE lido_em IS NULL DO UPDATE SET vezes = pedido_sem_compra_parecida.vezes + 1, "
            "ultimo_pedido_em = EXCLUDED.ultimo_pedido_em RETURNING id, vezes",
            (tipo, objeto, chave_do_objeto(objeto), usuario_id, agora, agora)).fetchone()
    return {"id": linha["id"], "vezes": linha["vezes"], "nova": linha["vezes"] == 1}
