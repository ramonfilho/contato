"""Lê os números em que as duas leituras da página escaneada discordam (Decisão 190 do Ramon, 23/12/2026, migração 0046).

Entrada: a conexão do banco do piloto e os arquivos (a compra e o sequencial). Quem grava é documentos_da_compra.gravar_texto, com o que a
leitura de imagem mandou. Quem lê é a base de leitura do redator (contato/base_de_leitura.py). A busca da tela lê a mesma coluna direto,
junto do trecho (contato/busca_do_piloto.py).
Saída: as duas leituras de cada número. Nada aqui escolhe uma delas, e a forma de mostrar isso ao servidor ainda não foi decidida.
"""
from __future__ import annotations

from contato import db


def numeros_em_duvida(con: db.Conexao, documentos: list[tuple[str, int]]) -> dict[tuple[str, int], dict]:
    """Só lê: a conferência dos números de cada arquivo pedido (migração 0046), pela compra e pelo sequencial. O arquivo que ninguém
    conferiu (texto digital ou de antes de 23/12/2026) não vem na resposta."""
    if not documentos:
        return {}
    linhas = con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, t.conferencia_dos_numeros AS conferencia FROM texto_do_documento_da_compra t "
        "JOIN unnest(%s::text[], %s::int[]) AS x(chave, seq) ON t.chave_compra = x.chave AND t.sequencial_documento = x.seq "
        "WHERE t.conferencia_dos_numeros IS NOT NULL", ([c for c, _ in documentos], [s for _, s in documentos])).fetchall()
    return {(l["chave_compra"], int(l["sequencial_documento"])): l["conferencia"] for l in linhas}


def numeros_da_pagina(conferencia: dict | None, pagina: int) -> list[dict] | None:
    """Os números em dúvida de uma página, com as duas leituras. Lista vazia quando as duas concordam em tudo, e None quando a página não
    foi conferida, porque página sem conferência não é página sem erro."""
    if conferencia is None or all(p["pagina"] != pagina for p in conferencia["paginas_conferidas"]):
        return None
    return [{"primeira": n["primeira"], "segunda": n["segunda"], "trecho": n["trecho"]} for n in conferencia["numeros"] if n["pagina"] == pagina]
