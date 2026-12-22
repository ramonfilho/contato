"""As três leituras da cópia noturna que ainda andavam a chave com LIMIT passam ao molde da leitura dos contratos (Decisão 95, 22/12/2026).

Palavras do Ramon, 22/12/2026, 15:33:01: "95: prefiro resolver na raiz. Como podemos fazer isso?", e perto das 16:25: "95: SIM. E o
teste que não precisa esperar 23:50". As leituras são a parte "compras" e a parte "de_fora" de compras.ler_do_cliente
(contato/compras_do_cliente.py) e a parte das ligações de contratos.ler_do_cliente (contato/contratos_do_cliente.py).

Duas provas, no banco de teste que faz o papel da captação:
1. A leitura nova devolve as mesmas linhas, na mesma ordem, que a consulta antiga, andando em páginas pequenas.
2. Com o banco empurrado a evitar ordenação e leitura sequencial (o mesmo empurrão que a ordem com LIMIT dá numa tabela grande), a
   consulta antiga anda a chave primária inteira e filtra linha a linha, que foi o caminho das quedas de 19 a 21/12/2026, e a nova
   só abre a chave primária para buscar a linha pela chave inteira.
"""
from __future__ import annotations

import json

import pytest

from contato import compras_do_cliente, contrato_entre_fontes, contratos_do_cliente, db

IBGE = "3118601"
CNPJ = "18715508000131"
OUTRO_DA_LISTA = "18715508000212"
DE_FORA = "22222222000122"
LONGE = "33333333000133"
A, B = "fonte_a", "fonte_b"

# As consultas como estavam na linha principal antes da Decisão 95, só para a comparação.
_ANTIGA_COMPRAS = (
    "SELECT " + ", ".join(compras_do_cliente.COLUNAS_DA_COMPRA) + " FROM publicacao WHERE fonte = 'pncp' AND etapa = 'compra' "
    "AND cnpj_orgao = ANY(%(cnpjs)s::text[]) ORDER BY chave_origem LIMIT %(limite)s::integer")
_ANTIGA_DE_FORA = (
    "SELECT " + ", ".join(compras_do_cliente.COLUNAS_DE_FORA) + " FROM publicacao WHERE fonte = 'pncp' AND etapa = 'compra' "
    "AND ibge = %(ibge)s::text AND cnpj_orgao ~ '^[0-9]{14}$' AND NOT (cnpj_orgao = ANY(%(cnpjs)s::text[])) "
    "ORDER BY chave_origem LIMIT %(limite)s::integer")
_ANTIGA_LIGACOES = (
    "SELECT v.fonte, v.chave_origem, v.outra_fonte, v.chave_origem_na_outra_fonte, "
    "COALESCE(o.link_fonte, o.link_origem) AS link_da_outra_fonte "
    f"FROM {contrato_entre_fontes.TABELA} v JOIN publicacao p ON p.fonte = v.fonte AND p.chave_origem = v.chave_origem "
    "LEFT JOIN publicacao o ON o.fonte = v.outra_fonte AND o.chave_origem = v.chave_origem_na_outra_fonte "
    f"WHERE v.resultado = '{contrato_entre_fontes.TEM}' AND v.chave_origem_na_outra_fonte IS NOT NULL AND p.etapa = 'contrato' "
    "AND " + contratos_do_cliente.DO_CLIENTE + " ORDER BY v.fonte, v.chave_origem, v.outra_fonte LIMIT %(limite)s::integer")


@pytest.fixture()
def captacao(banco_url):
    con = db.conectar("venda", banco_url)
    yield con
    con.close()


def linha(con, fonte, chave, etapa, cnpj, ibge=IBGE, link=None):
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, ibge, objeto, link_fonte, publicada_em, lido_em, "
            "atualizado_em) VALUES (%s, %s, %s, %s, 'ORGAO', %s, 'OBJETO DE TESTE', %s, %s, %s, %s)",
            (fonte, chave, etapa, cnpj, ibge, link, agora, agora, agora))


def ligar(con, fonte, chave, outra, chave_outra, resultado="tem"):
    with db.escrever(con):
        con.execute(
            f"INSERT INTO {contrato_entre_fontes.TABELA} (fonte, chave_origem, outra_fonte, resultado, chave_origem_na_outra_fonte, "
            "regra_que_casou, comparado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (fonte, chave, outra, resultado, chave_outra if resultado == "tem" else None,
             "mesmo_valor" if resultado == "tem" else None, db.agora_iso()))


def cenario(con) -> None:
    """Compras do cliente, de outro órgão da cidade, de órgão de longe, de outra fonte e de outra etapa, e contratos ligados ou não."""
    for n in range(7):
        linha(con, "pncp", f"{CNPJ}-1-{n:06d}/2026", "compra", CNPJ)
    for n in range(3):
        linha(con, "pncp", f"{OUTRO_DA_LISTA}-1-{n:06d}/2026", "compra", OUTRO_DA_LISTA)
    for n in range(5):
        linha(con, "pncp", f"{DE_FORA}-1-{n:06d}/2026", "compra", DE_FORA)
    linha(con, "pncp", "SEMCNPJ-1-000001/2026", "compra", "1234")  # CNPJ fora do formato de 14 dígitos: fica fora do de_fora
    linha(con, "pncp", f"{LONGE}-1-000001/2026", "compra", LONGE, ibge="3550308")
    linha(con, "outra", f"{CNPJ}-9-000001/2026", "compra", CNPJ)  # outra fonte
    linha(con, "pncp", f"{CNPJ}-2-000001/2026", "contrato", CNPJ)  # outra etapa
    for n in range(6):
        linha(con, A, f"a{n}", "contrato", CNPJ)
        linha(con, B, f"b{n}", "contrato", CNPJ, link=f"https://b/{n}")
    linha(con, A, "sem_cnpj", "contrato", None)
    linha(con, B, "b_sem_cnpj", "contrato", None, link="https://b/sem")
    linha(con, A, "de_outro", "contrato", LONGE, ibge="3550308")
    for n in range(5):
        ligar(con, A, f"a{n}", B, f"b{n}")
    ligar(con, A, "a5", B, None, resultado="nao_tem")
    ligar(con, A, "sem_cnpj", B, "b_sem_cnpj")
    ligar(con, A, "de_outro", B, "b0")
    ligar(con, B, "b1", A, "a1")


def _todas_as_compras(con, parte, cnpjs, ibge=None) -> list[dict]:
    achadas, depois = [], None
    while True:
        r = compras_do_cliente.ler(con, parte, cnpjs, ibge, depois_de=depois, limite=2)
        achadas += r["compras"]
        depois = r["proxima"]
        if depois is None:
            return achadas


def _todas_as_ligacoes(con, cnpjs, ibge) -> list[dict]:
    achadas, depois = [], None
    while True:
        r = contratos_do_cliente.ler(con, cnpjs, ibge, depois_de=depois, limite=2)
        achadas += r["ligacoes"]
        depois = r["proxima"]
        if depois is None:
            return achadas


def _antiga(con, sql, **parametros) -> list[dict]:
    return [dict(l) for l in con.execute(sql, {"limite": 1000, "ibge": None, **parametros}).fetchall()]


def test_a_parte_das_compras_devolve_o_mesmo_que_a_consulta_antiga_em_paginas_de_2(captacao):
    cenario(captacao)
    for cnpjs in ([CNPJ], [OUTRO_DA_LISTA], [CNPJ, OUTRO_DA_LISTA]):
        nova = _todas_as_compras(captacao, compras_do_cliente.COMPRAS, cnpjs)
        assert nova == _antiga(captacao, _ANTIGA_COMPRAS, cnpjs=cnpjs)
    assert len(_todas_as_compras(captacao, compras_do_cliente.COMPRAS, [CNPJ])) == 7


def test_a_parte_de_fora_devolve_o_mesmo_que_a_consulta_antiga_em_paginas_de_2(captacao):
    cenario(captacao)
    nova = _todas_as_compras(captacao, compras_do_cliente.DE_FORA, [CNPJ, OUTRO_DA_LISTA], IBGE)
    assert nova == _antiga(captacao, _ANTIGA_DE_FORA, cnpjs=[CNPJ, OUTRO_DA_LISTA], ibge=IBGE)
    assert {c["cnpj_orgao"] for c in nova} == {DE_FORA} and len(nova) == 5


def test_a_parte_das_ligacoes_devolve_o_mesmo_que_a_consulta_antiga_em_paginas_de_2(captacao):
    cenario(captacao)
    for ibge in (IBGE, None):
        nova = _todas_as_ligacoes(captacao, [CNPJ], ibge)
        assert nova == _antiga(captacao, _ANTIGA_LIGACOES, cnpjs=[CNPJ], ibge=ibge)
    chaves = [(l["fonte"], l["chave_origem"]) for l in _todas_as_ligacoes(captacao, [CNPJ], IBGE)]
    assert (A, "sem_cnpj") in chaves and (A, "de_outro") not in chaves and (A, "a5") not in chaves and len(chaves) == 7


def _enche(con) -> None:
    """Muitas linhas de outros órgãos, para a chave primária inteira ficar cara de andar, como na captação de verdade."""
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, ibge, objeto, lido_em, atualizado_em) "
            "SELECT 'pncp', 'Z' || lpad(g::text, 6, '0'), 'compra', lpad(mod(g, 500)::text, 14, '4'), 'OUTRO', "
            "lpad(mod(g, 300)::text, 7, '5'), 'OBJETO', %s, %s FROM generate_series(1, 6000) g", (agora, agora))
        con.execute(
            "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, ibge, objeto, lido_em, atualizado_em) "
            "SELECT 'fonte_a', 'Z' || lpad(g::text, 6, '0'), 'contrato', lpad(mod(g, 500)::text, 14, '4'), 'OUTRO', "
            "lpad(mod(g, 300)::text, 7, '5'), 'OBJETO', %s, %s FROM generate_series(1, 6000) g", (agora, agora))
        con.execute(
            f"INSERT INTO {contrato_entre_fontes.TABELA} (fonte, chave_origem, outra_fonte, resultado, chave_origem_na_outra_fonte, "
            "regra_que_casou, comparado_em) SELECT 'fonte_a', 'Z' || lpad(g::text, 6, '0'), 'fonte_b', 'tem', 'Y' || g, "
            "'mesmo_valor', %s FROM generate_series(1, 6000) g", (agora,))
    con.execute("ANALYZE publicacao")
    con.execute(f"ANALYZE {contrato_entre_fontes.TABELA}")


_EMPURRAO = ("enable_sort", "enable_incremental_sort", "enable_seqscan")


def _plano(con, sql, parametros) -> dict:
    """O plano da consulta com o banco proibido de ordenar e de ler a tabela de ponta a ponta: sobra o caminho que já sai na ordem."""
    for chave in _EMPURRAO:
        con.execute(f"SET {chave} = off")
    try:
        resposta = con.execute("EXPLAIN (FORMAT JSON) " + sql, parametros).fetchone()[0]
    finally:
        for chave in _EMPURRAO:
            con.execute(f"RESET {chave}")
    return (json.loads(resposta) if isinstance(resposta, str) else resposta)[0]["Plan"]


def _andadas_inteiras(no: dict) -> list[str]:
    """Os índices que o plano anda inteiros e filtra linha a linha: leitura de índice sem condição nenhuma, ou pela chave primária
    sem a chave inteira (só a fonte, por exemplo). É o caminho que passou dos 5 s do banco nas noites de 19 a 21/12/2026."""
    achadas = []
    indice = no.get("Index Name") or ""
    condicao = no.get("Index Cond") or ""
    if no.get("Node Type") in ("Index Scan", "Index Only Scan") and (
            not condicao or (indice.endswith("_pkey") and "chave_origem" not in condicao)):
        achadas.append(f"{no.get('Relation Name')}.{indice}")
    for filho in no.get("Plans", []):
        achadas += _andadas_inteiras(filho)
    return achadas


@pytest.mark.parametrize("nome, antiga, nova, parametros", [
    ("compras", _ANTIGA_COMPRAS, compras_do_cliente._CONSULTAS[compras_do_cliente.COMPRAS].format(depois=""),
     {"cnpjs": [CNPJ], "ibge": None, "limite": 200}),
    ("de_fora", _ANTIGA_DE_FORA, compras_do_cliente._CONSULTAS[compras_do_cliente.DE_FORA].format(depois=""),
     {"cnpjs": [CNPJ, OUTRO_DA_LISTA], "ibge": IBGE, "limite": 200}),
    ("ligacoes", _ANTIGA_LIGACOES, contratos_do_cliente._LIGACOES.format(depois=""),
     {"cnpjs": [CNPJ], "ibge": IBGE, "limite": 50}),
], ids=["compras", "de_fora", "ligacoes"])
def test_empurrado_a_nao_ordenar_o_banco_anda_um_indice_inteiro_so_na_consulta_antiga(captacao, nome, antiga, nova, parametros):
    cenario(captacao)
    _enche(captacao)
    assert _andadas_inteiras(_plano(captacao, antiga, parametros)), f"a consulta antiga de {nome} devia andar um índice inteiro"
    assert _andadas_inteiras(_plano(captacao, nova, parametros)) == [], f"a consulta nova de {nome} não pode andar um índice inteiro"
