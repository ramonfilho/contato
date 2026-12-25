"""A fila de quem relê publicações no Portal, com os itens que ele recusou no fim (migração 0036, 25/12/2026).

Para que serve: a conferência diária (carga_mapa/prorrogacao.py) parava todo dia no mesmo item recusado, e os de trás não eram lidos.
Quem usa: contato/prorrogacao.py (os contratos perto do fim) e contato/compra_aberta.py (as compras abertas). A operação
publicacoes.anotar_recusa da função do banco chama anotar_recusa.
Entrada: a consulta de quem pode entrar na fila, a ordem dela e o limite.
O que acontece, pela regra comum de carga_mapa/recusa_do_portal.py:
1- o item sem recusa vem na ordem de sempre.
2- o recusado uma vez volta no dia seguinte, e o da lista dos recusados volta a cada 7 dias, os dois no fim da fila. Com a fila cheia, um lugar em
   cada seis é deles.
3- o que ainda descansa não entra.
Saída: a fila da rodada e a lista dos recusados, cada um com a marca.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from carga_mapa import recusa_do_portal
from contato import db
from contato.publicacao import PedidoInvalido


def fila(con: db.Conexao, candidatos: str, ordem: str, valores: Mapping, limite: int, agora: str) -> tuple[list, list[dict]]:
    """candidatos é a consulta com as colunas chave_origem e recusa_do_portal, sem ordem nem limite. ordem é a dos itens sem recusa."""
    linhas = con.execute(
        f"""WITH candidatos AS ({candidatos}),
             em_partes AS (SELECT c.*, CASE WHEN c.recusa_do_portal IS NULL THEN 'novo'
                                            WHEN {recusa_do_portal.descansa_no_banco('c.recusa_do_portal', agora)} THEN 'descansa'
                                            ELSE 'volta' END AS parte FROM candidatos c),
             em_ordem AS (SELECT e.*, ROW_NUMBER() OVER (PARTITION BY e.parte ORDER BY {recusa_do_portal.quando_no_banco('e.recusa_do_portal')},
                                                         {ordem}) AS posicao FROM em_partes e)
             SELECT * FROM em_ordem WHERE posicao <= %(limite)s ORDER BY parte, posicao""", {**valores, "limite": limite}).fetchall()
    partes: dict[str, list] = {"novo": [], "volta": [], "descansa": []}
    for linha in linhas:
        partes[linha["parte"]].append(linha)
    na_lista = [{"chave_origem": linha["chave_origem"], "recusa": linha["recusa_do_portal"]} for linha in (*partes["volta"], *partes["descansa"])
                if recusa_do_portal.na_lista(linha["recusa_do_portal"])]
    return recusa_do_portal.com_os_que_voltam(partes["novo"], partes["volta"], limite), na_lista[:recusa_do_portal.LIMITE_DA_LISTA]


def anotar_recusa(con: db.Conexao, fonte: Any, chave_origem: Any, motivo: Any, seguida: Any = False) -> dict:
    """Marca mais uma recusa do Portal na linha da publicação e devolve a marca que ela tinha e a nova. Repetir a chamada não conta de novo."""
    for nome, valor in (("fonte", fonte), ("chave_origem", chave_origem), ("motivo", motivo)):
        if not isinstance(valor, str) or not valor.strip():
            raise PedidoInvalido(f"{nome} tem de ser um texto nao vazio")
    if not isinstance(seguida, bool):
        raise PedidoInvalido("seguida tem de ser verdadeiro ou falso")
    with db.escrever(con):
        linha = con.execute("SELECT recusa_do_portal FROM publicacao WHERE fonte = %s AND chave_origem = %s FOR UPDATE", (fonte, chave_origem)).fetchone()
        if linha is None:
            raise PedidoInvalido("a publicacao nao esta na base")
        antes = linha["recusa_do_portal"]
        marca = recusa_do_portal.marcar(antes, motivo, db.agora_iso(), seguida)
        con.execute("UPDATE publicacao SET recusa_do_portal = %s WHERE fonte = %s AND chave_origem = %s", (marca, fonte, chave_origem))
    return {"antes": antes, "recusa": marca}
