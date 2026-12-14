"""O cadastro de teste: as cidades na tabela municipio e a prefeitura de cada uma em orgao.

Desde 14/12/2026 nenhum programa baixa o IBGE nem o Siconfi, e o banco de produção já tem as cidades e as prefeituras.
O teste que precisa delas grava por aqui, direto nas tabelas, o que a carga antiga do IBGE deixava."""
from __future__ import annotations

from contato import db

# ibge, nome, cnpj da prefeitura no cadastro, código de município da Receita
CIDADES = [
    ("3100104", "Abadia dos Dourados", "18000001000101", "0001"),
    ("3100203", "Abaeté", "18000002000102", "0002"),
    ("3106200", "Belo Horizonte", "18000003000103", "0003"),
    ("3122355", "Dona Euzébia", "18000004000104", "0004"),
]
PREFEITURAS = {ibge: cnpj for ibge, _, cnpj, _ in CIDADES}


def gravar_municipios(con) -> None:
    """As quatro cidades de teste em municipio, com a população e a região que a carga antiga do IBGE gravava."""
    agora = db.agora_iso()
    with db.escrever(con):
        for n, (ibge, nome, _, _) in enumerate(CIDADES):
            con.execute(
                "INSERT INTO municipio (ibge, nome, uf, populacao, regiao_imediata, atualizado_em) "
                "VALUES (%s, %s, 'MG', %s, 'Regiao Teste', %s) ON CONFLICT (ibge) DO NOTHING",
                (ibge, nome, 1000 + n, agora),
            )


def gravar_prefeituras(con) -> None:
    """A prefeitura de cada cidade de teste em orgao, como o cadastro de produção a tem. É dela que a carga da Receita lê o CNPJ."""
    agora = db.agora_iso()
    with db.escrever(con):
        for ibge, _, cnpj, _ in CIDADES:
            con.execute(
                "INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em) "
                "VALUES (%s, %s, 'prefeitura', 'MUNICIPIO (sem linha no CNAE alvo da Receita)', 'siconfi', %s) "
                "ON CONFLICT (cnpj) DO NOTHING",
                (cnpj, ibge, agora),
            )


def semear_banco(url, instancia: str = "venda", prefeituras: bool = True) -> None:
    """Abre o banco da URL, grava as cidades e, na venda, as prefeituras, e fecha. O partido não guarda órgão."""
    con = db.conectar(instancia, str(url))
    try:
        gravar_municipios(con)
        if prefeituras and instancia == "venda":
            gravar_prefeituras(con)
    finally:
        con.close()
