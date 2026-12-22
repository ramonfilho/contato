"""A leitura dos contratos de um cliente, para a cópia noturna do piloto de compras (passo 8, 18/12/2026).

Palavras do Ramon, 18/12/2026, 10:09:57: "A deduplicação de contratos já existe na base de dados do sistema de captação.
Vamos trazer para cá." Este módulo é o lado da captação: ele só lê, e quem copia e junta as cópias é o piloto
(contato/compras_contratos.py). Nenhum nome de cidade ou de fonte está aqui: o cliente chega como lista de CNPJs de
órgãos e, para o contrato que veio sem CNPJ de órgão, como o código IBGE da cidade.

Entrada: cnpjs (lista de 1 a 200 CNPJs de 14 dígitos), ibge (7 dígitos, opcional), depois_de (o objeto que o pedido
anterior devolveu em `proxima`) e limite (as linhas de cada página, de 1 a 2.000).
O que acontece: o pedido anda em duas partes pela chave primária. Na primeira lê os contratos (etapa contrato) da tabela
comum publicacao, de qualquer fonte, com a secretaria (unidade), o fim da vigência corrigido pelos aditivos e o link da
fonte. Na segunda lê as ligações de comparacao_do_contrato_com_outra_fonte (resultado tem) dos contratos do cliente,
com o link da cópia na outra fonte. Só lê: nenhuma linha é gravada ou apagada.
Saída: {"contratos": [...], "ligacoes": [...], "proxima": ...}, com proxima nula quando as duas partes chegaram ao fim.
Quem pede repete com depois_de igual à proxima até ela voltar nula.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import contagem_em_fatias, contrato_entre_fontes, db

CONTRATOS = "contratos"
LIGACOES = "ligacoes"
CHAVES = {CONTRATOS: ("fonte", "chave_origem"), LIGACOES: ("fonte", "chave_origem", "outra_fonte")}
LIMITE_PADRAO = 500
LIMITE_MAXIMO = 2_000
MAXIMO_DE_CNPJS = 200
COLUNAS_DO_CONTRATO = (
    "fonte", "chave_origem", "cnpj_orgao", "orgao", "unidade_codigo", "unidade", "objeto", "valor_final",
    "fornecedor_cnpj", "fornecedor", "assinada_em", "vigencia_inicio", "vigencia_fim", "conferida_em",
    "fim_da_vigencia_no_contrato", "fim_da_vigencia_nos_aditivos", "aditivos", "rescindido", "rescindido_em", "tipo",
    "situacao", "cancelada", "link_fonte", "link_origem", "atualizado_em", "chave_compra",
)
# O contrato é do cliente quando o órgão está na lista de CNPJs, ou quando veio sem CNPJ de órgão e a cidade é a dele.
DO_CLIENTE = "(p.cnpj_orgao = ANY(%(cnpjs)s::text[]) OR (p.cnpj_orgao IS NULL AND p.ibge = %(ibge)s::text))"
# A página dos contratos primeiro junta as chaves dos contratos do cliente (uma leitura pelo índice do órgão, idx_publicacao_orgao, e
# outra pelo índice da cidade, idx_publicacao_ibge) numa lista que o banco monta uma vez, e só então corta a página pela posição e traz
# as colunas pela chave primária. Antes era um OR com a ordem da chave primária e LIMIT: o banco preferia andar a tabela inteira pela
# chave primária e filtrar, e a página que caía no fim da ordem (fonte tce_mg) passava dos 10 s e a de 4,4 a 6,2 s dos contratos do
# Município de Contagem passava dos 5 s do banco, e a cópia noturna caía todo dia desde 19/12/2026. As duas partes da lista não se
# cruzam (uma tem cnpj_orgao, a outra não), então a união dá as mesmas linhas do OR, na mesma ordem.
_CHAVES_DO_CLIENTE = (
    "do_cliente AS MATERIALIZED ("
    "SELECT fonte, chave_origem FROM publicacao WHERE etapa = 'contrato' AND cnpj_orgao = ANY(%(cnpjs)s::text[]) "
    "UNION ALL "
    "SELECT fonte, chave_origem FROM publicacao WHERE etapa = 'contrato' AND cnpj_orgao IS NULL AND ibge = %(ibge)s::text)"
)
_CONTRATOS = (
    "WITH " + _CHAVES_DO_CLIENTE + " "
    "SELECT " + ", ".join(f"p.{c}" for c in COLUNAS_DO_CONTRATO) + " FROM ("
    "SELECT fonte, chave_origem FROM do_cliente k WHERE TRUE {depois} ORDER BY fonte, chave_origem LIMIT %(limite)s::integer) pagina "
    "JOIN publicacao p ON p.fonte = pagina.fonte AND p.chave_origem = pagina.chave_origem ORDER BY p.fonte, p.chave_origem"
)
# As ligações seguem o mesmo molde desde 22/12/2026 (Decisão 95): primeiro a mesma lista das chaves dos contratos do cliente, depois as
# ligações dela pela chave primária da comparação (fonte, chave_origem, outra_fonte), e só então a página e as colunas. Antes a página
# andava a comparação inteira (266.740 linhas em 22/12/2026) na ordem da chave com LIMIT e filtrava o cliente pelo OR na publicacao, o
# mesmo formato que fez a página dos contratos passar dos 5 s do banco nas noites de 19 a 21/12/2026.
_LIGACOES = (
    "WITH " + _CHAVES_DO_CLIENTE + ", "
    "ligadas AS MATERIALIZED ("
    f"SELECT v.fonte, v.chave_origem, v.outra_fonte FROM do_cliente d JOIN {contrato_entre_fontes.TABELA} v "
    "ON v.fonte = d.fonte AND v.chave_origem = d.chave_origem "
    f"WHERE v.resultado = '{contrato_entre_fontes.TEM}' AND v.chave_origem_na_outra_fonte IS NOT NULL) "
    "SELECT v.fonte, v.chave_origem, v.outra_fonte, v.chave_origem_na_outra_fonte, "
    "COALESCE(o.link_fonte, o.link_origem) AS link_da_outra_fonte FROM ("
    "SELECT fonte, chave_origem, outra_fonte FROM ligadas k WHERE TRUE {depois} "
    "ORDER BY fonte, chave_origem, outra_fonte LIMIT %(limite)s::integer) pagina "
    f"JOIN {contrato_entre_fontes.TABELA} v "
    "ON v.fonte = pagina.fonte AND v.chave_origem = pagina.chave_origem AND v.outra_fonte = pagina.outra_fonte "
    "LEFT JOIN publicacao o ON o.fonte = v.outra_fonte AND o.chave_origem = v.chave_origem_na_outra_fonte "
    "ORDER BY v.fonte, v.chave_origem, v.outra_fonte"
)


class PedidoInvalido(contagem_em_fatias.PedidoInvalido):
    """O pedido de leitura veio fora da regra."""


def conferir(cnpjs: Any, ibge: Any, limite: Any) -> tuple[list[str], str | None, int]:
    if (not isinstance(cnpjs, list) or not 1 <= len(cnpjs) <= MAXIMO_DE_CNPJS
            or not all(isinstance(c, str) and c.isdigit() and len(c) == 14 for c in cnpjs)):
        raise PedidoInvalido(f"cnpjs tem de ser uma lista de 1 a {MAXIMO_DE_CNPJS} CNPJs de 14 dígitos")
    if ibge is not None and (not isinstance(ibge, str) or not ibge.isdigit() or len(ibge) != 7):
        raise PedidoInvalido("ibge tem de ser o código da cidade, 7 dígitos em texto, ou nulo")
    if limite is None:
        limite = LIMITE_PADRAO
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    return cnpjs, ibge, limite


def _depois(chave: Sequence[str], tem_posicao: bool, apelido: str) -> str:
    return "AND " + contagem_em_fatias.depois_da_posicao(chave, apelido) if tem_posicao else ""


def ler(con: db.Conexao, cnpjs: Any, ibge: Any = None, depois_de: Any = None, limite: Any = None,
        relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma página dos contratos do cliente e das ligações entre cópias. Só lê."""
    cnpjs, ibge, limite = conferir(cnpjs, ibge, limite)
    parte = CONTRATOS
    if depois_de is not None:
        if not isinstance(depois_de, Mapping) or depois_de.get("parte") not in CHAVES:
            raise PedidoInvalido("depois_de tem de ser o objeto que veio em proxima")
        parte = depois_de["parte"]
    posicao = contagem_em_fatias.posicao_do_pedido(depois_de, CHAVES[parte], ("parte",))
    base = {"cnpjs": cnpjs, "ibge": ibge, "limite": limite,
            **contagem_em_fatias.valores_da_posicao("depois", posicao)}
    fatia = contagem_em_fatias.Fatia(con, limite, relogio)
    linhas = fatia.ler((_CONTRATOS if parte == CONTRATOS else _LIGACOES).format(
        depois=_depois(CHAVES[parte], posicao is not None, "k.")), base)
    contratos = [dict(linha) for linha in linhas] if parte == CONTRATOS else []
    ligacoes = [dict(linha) for linha in linhas] if parte == LIGACOES else []
    chegou_ao_fim = len(linhas) < limite
    if linhas:
        ultima = linhas[-1]
        proxima: dict | None = {"parte": parte, **{c: ultima[c] for c in CHAVES[parte]}}
    else:
        proxima = {"parte": parte}
    if chegou_ao_fim:
        proxima = {"parte": LIGACOES} if parte == CONTRATOS else None
    return {"contratos": contratos, "ligacoes": ligacoes, "proxima": proxima}
