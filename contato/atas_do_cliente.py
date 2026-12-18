"""A gravação das atas de registro de preços do cliente no banco do piloto (item 9 do sistema 1, 18/12/2026).

Para que serve: a tabela ata_do_cliente (migração 0011) estava vazia, e por isso nenhuma linha do plano chegava ao estado "ata assinada".
Quem escreve é o leitor de atas (contato/fontes/atas_pncp.py, chamado por contato/compras_leitor.py na rodada da noite). Quem lê é
contato/ligacao_pela_prova.py, que liga a ata às linhas da compra pela chave da compra.
Entrada: o CNPJ do órgão e as linhas de ata que o leitor trouxe (fonte, chave_origem, cnpj_orgao, chave_da_compra, objeto, assinada_em, cancelada).
Processamento: confere cada linha (fonte em minúsculas, chave, o órgão da linha é o CNPJ pedido, cancelada 0 ou 1), compara com o que o banco
já tem e escreve só a que mudou, numa transação só. O papel da nuvem não tem DELETE: a ata que o portal deixa de trazer fica como estava.
Saída: as contagens (novas, mudadas, iguais). Repetir a mesma leitura muda 0 linhas.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import db

FONTE = re.compile(r"^[a-z0-9_]+$")
COLUNAS = ("cnpj_orgao", "chave_da_compra", "objeto", "assinada_em", "cancelada")
MAXIMO_DE_LINHAS_POR_PEDIDO = 500


class AtaInvalida(ValueError):
    pass


def _conferir(cnpj: str, linhas: Sequence[Mapping[str, Any]]) -> None:
    if not isinstance(cnpj, str) or not (cnpj.isdigit() and len(cnpj) == 14):
        raise AtaInvalida("cnpj tem de ter 14 digitos")
    if len(linhas) > MAXIMO_DE_LINHAS_POR_PEDIDO:
        raise AtaInvalida(f"um pedido leva no maximo {MAXIMO_DE_LINHAS_POR_PEDIDO} atas")
    for linha in linhas:
        if not isinstance(linha, Mapping) or set(linha) != {"fonte", "chave_origem", *COLUNAS}:
            raise AtaInvalida("toda ata tem de trazer fonte, chave_origem, " + ", ".join(COLUNAS))
        if not isinstance(linha["fonte"], str) or not FONTE.match(linha["fonte"]):
            raise AtaInvalida("fonte tem de ser texto em minusculas, numeros e sublinhado")
        if not isinstance(linha["chave_origem"], str) or not linha["chave_origem"]:
            raise AtaInvalida("chave_origem tem de ser um texto")
        if linha["cnpj_orgao"] != cnpj:
            raise AtaInvalida("a ata e de outro orgao: so entra a do cnpj pedido")
        if linha["cancelada"] not in (0, 1) or isinstance(linha["cancelada"], bool):
            raise AtaInvalida("cancelada tem de ser 0 ou 1")
        for campo in ("chave_da_compra", "objeto", "assinada_em"):
            if linha[campo] is not None and not isinstance(linha[campo], str):
                raise AtaInvalida(f"{campo} tem de ser texto ou nulo")


def gravar(con: db.Conexao, cnpj: str, linhas: Sequence[Mapping[str, Any]], agora: str | None = None) -> dict:
    """Grava as atas de um órgão, só as que mudaram, e devolve as contagens."""
    from contato.banco_do_piloto import agora_iso
    _conferir(cnpj, linhas)
    agora = agora or agora_iso()
    resultado = {"lidas": len(linhas), "novas": 0, "mudadas": 0, "iguais": 0}
    with db.escrever(con):
        antes = {(r[0], r[1]): tuple(r[2:]) for r in (tuple(x) for x in con.execute(
            f"SELECT fonte, chave_origem, {', '.join(COLUNAS)} FROM ata_do_cliente WHERE cnpj_orgao = %s", (cnpj,)).fetchall())}
        for linha in linhas:
            chave = (linha["fonte"], linha["chave_origem"])
            novo = tuple(linha[c] for c in COLUNAS)
            if chave in antes and antes[chave] == novo:
                resultado["iguais"] += 1
                continue
            resultado["mudadas" if chave in antes else "novas"] += 1
            con.execute(
                "INSERT INTO ata_do_cliente (fonte, chave_origem, cnpj_orgao, chave_da_compra, objeto, assinada_em, cancelada, copiado_em, "
                "atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (fonte, chave_origem) DO UPDATE SET "
                "cnpj_orgao = EXCLUDED.cnpj_orgao, chave_da_compra = EXCLUDED.chave_da_compra, objeto = EXCLUDED.objeto, "
                "assinada_em = EXCLUDED.assinada_em, cancelada = EXCLUDED.cancelada, atualizado_em = EXCLUDED.atualizado_em",
                (linha["fonte"], linha["chave_origem"], *novo, agora, agora))
    return resultado


def contar(con: db.Conexao) -> dict:
    """Só lê: quantas atas o banco tem, quantas canceladas, quantas trazem a chave da compra e de quantos órgãos."""
    total, canceladas, com_chave, orgaos = tuple(con.execute(
        "SELECT COUNT(*), COALESCE(SUM(cancelada), 0), COUNT(chave_da_compra), COUNT(DISTINCT cnpj_orgao) FROM ata_do_cliente").fetchone())
    return {"atas": int(total), "canceladas": int(canceladas), "com_chave_da_compra": int(com_chave),
            "sem_chave_da_compra": int(total) - int(com_chave), "orgaos": int(orgaos)}
