"""As compras do Portal gravadas em tests/fixtures/portal_orgao/, no formato do banco do piloto, para os testes.

Entrada: um item da lista do Portal, como ele responde.
O que acontece: linha_do_item põe cada campo do item na coluna de compra_publicada_do_orgao, sem passar pela captação nem pela cópia.
Saída: a linha. Ela é a régua da cópia noturna: o que a cópia grava tem de ser igual a ela, coluna por coluna."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

from carga_mapa import pncp
from carga_mapa import publicacao as publicacao_pncp

PASTA = Path(__file__).resolve().parent / "fixtures" / "portal_orgao"
PELO_NOME = ("chave_origem", "cnpj_orgao", "orgao", "unidade_codigo", "unidade", "numero_da_compra", "processo", "modalidade",
             "modalidade_nome", "modo_disputa", "amparo_legal", "registro_preco", "objeto", "valor_estimado", "valor_final", "situacao",
             "cancelada", "publicada_em", "atualizada_no_portal_em")


def itens_do_portal() -> list[dict]:
    """As 50 compras de pregão eletrônico de Contagem, gravadas de verdade em 18/12/2026."""
    return json.loads(gzip.open(PASTA / "compras_pregao_eletronico_pagina1.json.gz").read())["data"]


def linha_do_item(item: dict) -> dict:
    lida = publicacao_pncp.linha(item, pncp.CAMPO_HORA["publicacao"])
    cnpj, _, sequencial = item["numeroControlePNCP"].split("/")[0].split("-")
    return {**{c: lida[c] for c in PELO_NOME}, "ano_da_compra": item["anoCompra"], "link_do_sistema_de_origem": lida["link_origem"],
            "link_do_portal": f"https://pncp.gov.br/app/editais/{cnpj}/{item['anoCompra']}/{int(sequencial)}"}
