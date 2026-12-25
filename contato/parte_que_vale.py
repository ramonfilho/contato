"""Qual parte vale quando o órgão publicou o mesmo documento da compra mais de uma vez (24/12/2026).

Para que serve: o órgão corrige o termo de referência e o publica de novo, e a compra fica com dois termos seguros. Na base de 24/12/2026 são 17 compras. O
redator precisa saber qual ler.
O que consome: as partes seguras que o banco guarda (contato/partes_no_banco.py) e a prova de que o texto está inteiro (contato/partes_do_documento_da_compra.py).
Quem usa: a busca das partes (contato/partes_no_banco.py) e a compra que o redator lê (contato/compras_para_escolher.py, modelo).
Como se prova: tests/test_partes_no_banco.py e tests/test_compras_para_escolher.py.
"""
from __future__ import annotations

from contato import db
from contato import partes_do_documento_da_compra as regra


def as_que_valem(con: db.Conexao, chave_compra: str) -> set[tuple[int, int]]:
    """O número do arquivo e a ordem da parte que vale para cada documento principal da compra (edital, termo e estudo): a do último arquivo publicado em que
    o documento está inteiro. Quando nenhum está, vale a última. O texto só é lido quando há mais de uma."""
    por_tipo: dict[str, list[tuple[int, int]]] = {}
    for l in con.execute("SELECT tipo, sequencial_documento, ordem FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente AND separacao = %s "
                         "AND tipo = ANY(%s) ORDER BY sequencial_documento, ordem", (chave_compra, regra.SEGURA, list(regra.PRINCIPAIS))).fetchall():
        por_tipo.setdefault(l["tipo"], []).append((int(l["sequencial_documento"]), int(l["ordem"])))
    valem = set()
    for tipo, lugares in por_tipo.items():
        if len(lugares) > 1:
            inteiras = [(int(l["sequencial_documento"]), int(l["ordem"])) for l in con.execute(
                "SELECT sequencial_documento, ordem, texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente AND separacao = %s "
                "AND tipo = %s ORDER BY sequencial_documento, ordem", (chave_compra, regra.SEGURA, tipo)).fetchall() if regra.esta_inteiro(tipo, l["texto"])]
            lugares = inteiras or lugares
        valem.add(lugares[-1])
    return valem
