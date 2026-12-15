"""O mesmo contrato lido em duas fontes: a ligação entre as duas linhas da publicacao (migração 0023, 15/12/2026).

Palavras do Ramon, 15/12/2026, "3.7.2- aprovado, pode construir.", sobre o texto: "contrato de qualquer fonte entra na
tabela comum, com a fonte escrita na linha. Quando duas fontes trazem o mesmo contrato, as duas linhas ficam e são
ligadas uma à outra."

Entrada: o resultado de comparar um contrato de uma fonte com os contratos de outra fonte. Cada linha traz a fonte e a
chave do contrato comparado, a outra fonte, o resultado (um de RESULTADOS), a chave do mesmo contrato na outra fonte
quando ela tem, a régua que casou (uma de REGRAS) e a hora da comparação.
O que acontece: gravar escreve ou troca a linha na tabela comparacao_do_contrato_com_outra_fonte, pela chave (fonte,
chave_origem, outra_fonte), dentro da transação de quem chama. Quem compara é o leitor de cada fonte, com as réguas
dele, e este módulo não sabe o nome de fonte nenhuma. contar só lê.
Saída: de gravar, quantas linhas foram escritas. De contar, as linhas da publicacao por fonte e por etapa (a prova de
que os contratos de uma fonte chegaram à tabela comum) e as comparações por par de fontes e por resultado.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from contato import db

TABELA = "comparacao_do_contrato_com_outra_fonte"
TEM = "tem"
NAO_TEM = "nao_tem"
ORGAO_SEM_CNPJ = "orgao_sem_cnpj"
RESULTADOS = (TEM, NAO_TEM, ORGAO_SEM_CNPJ)
REGRAS = ("mesmo_valor", "mesmo_objeto")
COLUNAS = ("fonte", "chave_origem", "outra_fonte", "resultado", "chave_origem_na_outra_fonte", "regra_que_casou",
           "comparado_em")
# O teto de cada contagem (a publicacao passa de 2 milhões de linhas), abaixo dos 15 segundos da função do banco.
TETO_DA_CONTAGEM_MS = 12_000

GRAVAR = (
    f"INSERT INTO {TABELA} ({', '.join(COLUNAS)}) VALUES ({', '.join(['%s'] * len(COLUNAS))}) "
    "ON CONFLICT (fonte, chave_origem, outra_fonte) DO UPDATE SET "
    + ", ".join(f"{coluna} = EXCLUDED.{coluna}" for coluna in COLUNAS[3:])
)
_PUBLICACOES_POR_FONTE = "SELECT fonte, etapa, COUNT(*) AS total FROM publicacao GROUP BY fonte, etapa ORDER BY fonte, etapa"
_COMPARACOES = (f"SELECT fonte, outra_fonte, resultado, COUNT(*) AS total FROM {TABELA} "
                "GROUP BY fonte, outra_fonte, resultado ORDER BY fonte, outra_fonte, resultado")


def gravar(cursor: Any, linhas: Sequence[Mapping[str, Any]]) -> int:
    """Grava ou troca o resultado da comparação de cada contrato, dentro da transação de quem chama."""
    if linhas:
        cursor.executemany(GRAVAR, [tuple(linha.get(coluna) for coluna in COLUNAS) for linha in linhas])
    return len(linhas)


def contar(con: db.Conexao) -> dict:
    """As linhas da publicacao por fonte e etapa, e as comparações por par de fontes e resultado. Só lê."""
    con.execute(f"SET statement_timeout = {int(TETO_DA_CONTAGEM_MS)}")
    try:
        publicacoes = [dict(zip(linha.keys(), linha)) for linha in con.execute(_PUBLICACOES_POR_FONTE).fetchall()]
        comparacoes = [dict(zip(linha.keys(), linha)) for linha in con.execute(_COMPARACOES).fetchall()]
    finally:
        if not con.closed:
            con.execute("RESET statement_timeout")
    return {"publicacoes_por_fonte": publicacoes, "comparacoes_entre_fontes": comparacoes}
