"""A leitura das compras de um cliente na lista da captação, para a cópia noturna do piloto de compras (item 0.1.14, 20/12/2026).

Palavras do Ramon, 20/12/2026, 14:54:13: "Mas pq precisamos de algo separado por contagem? Se leu Brasil, contagem tá ali no
meio e é só uma query diferente, não?" Este módulo é a query diferente: ele lê da tabela comum publicacao, a mesma que o leitor
do Brasil inteiro preenche, as compras do portal federal dos órgãos que o cliente pediu. Ele só lê, e quem copia para o banco do
piloto é contato/compras_da_copia.py. Nenhum nome de cidade ou de órgão está aqui: o cliente chega como lista de CNPJs e, para
achar o órgão que faltava na lista, como o código IBGE da cidade.

Entrada: parte ("compras" ou "de_fora"), cnpjs (lista de 1 a 200 CNPJs de 14 dígitos), ibge (7 dígitos, obrigatório só na parte
"de_fora"), depois_de (o objeto que o pedido anterior devolveu em `proxima`) e limite (as linhas de cada página, de 1 a 2.000).
O que acontece: na parte "compras" o pedido lê as compras da fonte pncp (etapa compra) cujo órgão está na lista de CNPJs, com os
campos que a tabela de compras do piloto guarda. Na parte "de_fora" lê as compras da mesma fonte que a cidade do ibge publicou
por órgão que NÃO está na lista, com o órgão, a esfera, o poder, a unidade e o texto da compra: é o que a rotina da noite usa
para achar o órgão que faltava (contato/orgaos_do_cliente.py). As duas juntam primeiro as chaves pelo índice do órgão ou da cidade,
andam a página pela posição nessa lista e só leem: nenhuma linha é gravada ou apagada.
Saída: {"parte": ..., "compras": [...], "proxima": ...}, com proxima nula quando a parte chegou ao fim. Quem pede repete com
depois_de igual à proxima até ela voltar nula.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from contato import contagem_em_fatias, db

COMPRAS = "compras"
DE_FORA = "de_fora"
PARTES = (COMPRAS, DE_FORA)
FONTE = "pncp"
ETAPA = "compra"
LIMITE_PADRAO = 500
LIMITE_MAXIMO = 2_000
MAXIMO_DE_CNPJS = 200
CHAVE = ("chave_origem",)
COLUNAS_DA_COMPRA = (
    "chave_origem", "cnpj_orgao", "orgao", "unidade_codigo", "unidade", "processo", "modalidade", "modalidade_nome",
    "modo_disputa", "amparo_legal", "registro_preco", "objeto", "valor_estimado", "valor_final", "situacao", "cancelada",
    "publicada_em", "numero_da_compra", "atualizada_no_portal_em", "link_origem",
)
COLUNAS_DE_FORA = ("chave_origem", "cnpj_orgao", "orgao", "esfera", "poder", "unidade", "objeto", "modalidade_nome", "publicada_em")
_SO_A_PNCP = f"fonte = '{FONTE}' AND etapa = '{ETAPA}'"
# Desde 22/12/2026 (Decisão 95) as duas partes seguem o molde da leitura dos contratos (contato/contratos_do_cliente.py): primeiro a
# lista das chaves, pelo índice do órgão (idx_publicacao_orgao) na parte "compras" e pelo índice da cidade (idx_publicacao_ibge) na
# parte "de_fora", que o banco monta uma vez, depois a página pela posição nessa lista, e só então as colunas pela chave primária.
# Antes era a ordem de chave_origem com LIMIT direto na publicacao, com a fonte fixa: é a mesma ordem da chave primária
# (fonte, chave_origem), e o banco podia andar todas as compras do portal pela chave e filtrar o órgão linha a linha, o formato que fez
# a página dos contratos passar dos 5 s do banco nas noites de 19 a 21/12/2026.
_PAGINA_PELA_LISTA = (
    " FROM (SELECT chave_origem FROM chaves k WHERE TRUE {depois} ORDER BY chave_origem LIMIT %(limite)s::integer) pagina "
    "JOIN publicacao p ON p.fonte = '" + FONTE + "' AND p.chave_origem = pagina.chave_origem ORDER BY p.chave_origem"
)
_CONSULTAS = {
    COMPRAS: ("WITH chaves AS MATERIALIZED (SELECT chave_origem FROM publicacao WHERE cnpj_orgao = ANY(%(cnpjs)s::text[]) "
              "AND " + _SO_A_PNCP + ") "
              "SELECT " + ", ".join(f"p.{c}" for c in COLUNAS_DA_COMPRA) + _PAGINA_PELA_LISTA),
    # o CNPJ de 14 dígitos só, porque é o que a tabela de órgãos fora da lista do piloto aceita
    DE_FORA: ("WITH chaves AS MATERIALIZED (SELECT chave_origem FROM publicacao WHERE ibge = %(ibge)s::text AND " + _SO_A_PNCP + " "
              "AND cnpj_orgao ~ '^[0-9]{{14}}$' AND NOT (cnpj_orgao = ANY(%(cnpjs)s::text[]))) "
              "SELECT " + ", ".join(f"p.{c}" for c in COLUNAS_DE_FORA) + _PAGINA_PELA_LISTA),
}


class PedidoInvalido(contagem_em_fatias.PedidoInvalido):
    """O pedido de leitura veio fora da regra."""


def conferir(parte: Any, cnpjs: Any, ibge: Any, limite: Any) -> tuple[str, list[str], str | None, int]:
    if parte not in PARTES:
        raise PedidoInvalido(f"parte tem de ser uma de {list(PARTES)}")
    if (not isinstance(cnpjs, list) or not 1 <= len(cnpjs) <= MAXIMO_DE_CNPJS
            or not all(isinstance(c, str) and c.isdigit() and len(c) == 14 for c in cnpjs)):
        raise PedidoInvalido(f"cnpjs tem de ser uma lista de 1 a {MAXIMO_DE_CNPJS} CNPJs de 14 dígitos")
    if ibge is not None and (not isinstance(ibge, str) or not ibge.isdigit() or len(ibge) != 7):
        raise PedidoInvalido("ibge tem de ser o código da cidade, 7 dígitos em texto, ou nulo")
    if parte == DE_FORA and ibge is None:
        raise PedidoInvalido("a parte de_fora precisa do ibge da cidade")
    if limite is None:
        limite = LIMITE_PADRAO
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    return parte, cnpjs, ibge, limite


def ler(con: db.Conexao, parte: Any, cnpjs: Any, ibge: Any = None, depois_de: Any = None, limite: Any = None,
        relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma página das compras do cliente (parte "compras") ou das compras da cidade que são de órgão fora da lista (parte
    "de_fora"). Só lê."""
    parte, cnpjs, ibge, limite = conferir(parte, cnpjs, ibge, limite)
    posicao = contagem_em_fatias.posicao_do_pedido(depois_de, CHAVE)
    parametros = {"cnpjs": cnpjs, "ibge": ibge, "limite": limite, **contagem_em_fatias.valores_da_posicao("depois", posicao)}
    depois = ("AND " + contagem_em_fatias.depois_da_posicao(CHAVE, "k.")) if posicao is not None else ""
    linhas = contagem_em_fatias.Fatia(con, limite, relogio).ler(_CONSULTAS[parte].format(depois=depois), parametros)
    proxima = None if len(linhas) < limite else {"chave_origem": linhas[-1]["chave_origem"]}
    return {"parte": parte, "compras": [dict(linha) for linha in linhas], "proxima": proxima}
