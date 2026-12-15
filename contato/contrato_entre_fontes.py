"""O mesmo contrato lido em duas fontes: a ligação entre as duas linhas da publicacao (migração 0023, 15/12/2026).

Palavras do Ramon, 15/12/2026, "3.7.2- aprovado, pode construir.", sobre o texto: "contrato de qualquer fonte entra na
tabela comum, com a fonte escrita na linha. Quando duas fontes trazem o mesmo contrato, as duas linhas ficam e são
ligadas uma à outra."

Entrada: o resultado de comparar um contrato de uma fonte com os contratos de outra fonte. Cada linha traz a fonte e a
chave do contrato comparado, a outra fonte, o resultado (um de RESULTADOS), a chave do mesmo contrato na outra fonte
quando ela tem, a régua que casou (uma de REGRAS) e a hora da comparação.
O que acontece: gravar escreve ou troca a linha na tabela comparacao_do_contrato_com_outra_fonte, pela chave (fonte,
chave_origem, outra_fonte), dentro da transação de quem chama. Quem compara é o leitor de cada fonte, com as réguas
dele, e este módulo não sabe o nome de fonte nenhuma. contar só lê, em fatias pela chave primária das duas tabelas
(contato/contagem_em_fatias.py), porque em 15/12/2026 a conta da publicacao inteira num pedido só foi cortada aos 12
segundos.
Saída: de gravar, quantas linhas foram escritas. De contar, as linhas da publicacao por fonte e por etapa (a prova de
que os contratos de uma fonte chegaram à tabela comum) e as comparações por par de fontes e por resultado, da fatia
lida, com `proxima` dizendo onde o pedido seguinte continua.
"""
from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import contagem_em_fatias, db

TABELA = "comparacao_do_contrato_com_outra_fonte"
TEM = "tem"
NAO_TEM = "nao_tem"
ORGAO_SEM_CNPJ = "orgao_sem_cnpj"
RESULTADOS = (TEM, NAO_TEM, ORGAO_SEM_CNPJ)
REGRAS = ("mesmo_valor", "mesmo_objeto")
COLUNAS = ("fonte", "chave_origem", "outra_fonte", "resultado", "chave_origem_na_outra_fonte", "regra_que_casou",
           "comparado_em")
# As duas partes da contagem, na ordem em que o pedido anda por elas, com a chave primária da tabela de cada uma.
PUBLICACOES = "publicacoes"
COMPARACOES = "comparacoes"
CHAVES = {PUBLICACOES: ("fonte", "chave_origem"), COMPARACOES: ("fonte", "chave_origem", "outra_fonte")}

GRAVAR = (
    f"INSERT INTO {TABELA} ({', '.join(COLUNAS)}) VALUES ({', '.join(['%s'] * len(COLUNAS))}) "
    "ON CONFLICT (fonte, chave_origem, outra_fonte) DO UPDATE SET "
    + ", ".join(f"{coluna} = EXCLUDED.{coluna}" for coluna in COLUNAS[3:])
)


def ligadas_a(linha: str) -> str:
    """O SQL das cópias de um contrato em outra fonte: a fonte e a chave de cada linha que a tabela liga à linha de
    apelido `linha` (que tem fonte e chave_origem), nos dois sentidos, porque quem compara grava a ligação só do lado
    dele. Cada sentido usa um índice da tabela: a chave primária e o índice pela outra fonte. Quem lê o vencimento
    (contato/situacao.py) e quem monta a fila do modelo (contato/classificacao_do_contrato.py) usam este mesmo texto."""
    return (f"SELECT v.outra_fonte AS fonte, v.chave_origem_na_outra_fonte AS chave_origem FROM {TABELA} v "
            f"WHERE v.fonte = {linha}.fonte AND v.chave_origem = {linha}.chave_origem "
            "AND v.chave_origem_na_outra_fonte IS NOT NULL "
            f"UNION SELECT v.fonte, v.chave_origem FROM {TABELA} v "
            f"WHERE v.outra_fonte = {linha}.fonte AND v.chave_origem_na_outra_fonte = {linha}.chave_origem")


def ligadas_a(linha: str) -> str:
    """O SQL das cópias de um contrato em outra fonte: a fonte e a chave de cada linha que a tabela liga à linha de
    apelido `linha` (que tem fonte e chave_origem), nos dois sentidos, porque quem compara grava a ligação só do lado
    dele. Cada sentido usa um índice da tabela: a chave primária e o índice pela outra fonte. Quem lê o vencimento
    (contato/situacao.py) e quem monta a fila do modelo (contato/classificacao_do_contrato.py) usam este mesmo texto."""
    return (f"SELECT v.outra_fonte AS fonte, v.chave_origem_na_outra_fonte AS chave_origem FROM {TABELA} v "
            f"WHERE v.fonte = {linha}.fonte AND v.chave_origem = {linha}.chave_origem "
            "AND v.chave_origem_na_outra_fonte IS NOT NULL "
            f"UNION SELECT v.fonte, v.chave_origem FROM {TABELA} v "
            f"WHERE v.outra_fonte = {linha}.fonte AND v.chave_origem_na_outra_fonte = {linha}.chave_origem")


def gravar(cursor: Any, linhas: Sequence[Mapping[str, Any]]) -> int:
    """Grava ou troca o resultado da comparação de cada contrato, dentro da transação de quem chama."""
    if linhas:
        cursor.executemany(GRAVAR, [tuple(linha.get(coluna) for coluna in COLUNAS) for linha in linhas])
    return len(linhas)


def _em_ordem(contagem: Counter, campos: Sequence[str]) -> list[dict]:
    return [{**dict(zip(campos, quem)), "total": total}
            for quem, total in sorted(contagem.items(), key=lambda item: ["" if v is None else v for v in item[0]])]


def contar(con: db.Conexao, fonte: Any = None, depois_de: Any = None, limite: Any = None,
           relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma fatia da contagem: as linhas da publicacao por fonte e etapa, e as comparações por par de fontes e
    resultado. Só lê.

    Entrada: fonte (com ela, só as linhas dessa fonte), depois_de (o objeto que o pedido anterior devolveu em
    `proxima`) e limite (as linhas de cada lote). Os três são opcionais, e sem depois_de a leitura começa do início.
    O que acontece: o pedido anda pela chave primária da publicacao, da menor para a maior, e depois pela chave da
    tabela das comparações, em lotes, e para de abrir lote quando o tempo do pedido passa.
    Saída: as contagens das linhas lidas neste pedido e `proxima`, que é nula quando as duas tabelas chegaram ao fim.
    Quem pede soma as fatias (contagem_em_fatias.somar_as_fatias)."""
    fonte = contagem_em_fatias.texto_ou_nulo("fonte", fonte)
    parte = PUBLICACOES
    if depois_de is not None:
        if not isinstance(depois_de, Mapping) or depois_de.get("parte") not in CHAVES:
            raise contagem_em_fatias.PedidoInvalido("depois_de tem de ser o objeto que veio em proxima")
        parte = depois_de["parte"]
    posicao = contagem_em_fatias.posicao_do_pedido(depois_de, CHAVES[parte], ("parte",))
    fatia = contagem_em_fatias.Fatia(con, limite, relogio)
    publicacoes: Counter = Counter()
    comparacoes: Counter = Counter()
    fim = False
    if parte == PUBLICACOES:
        posicao, acabou = fatia.andar(
            contagem_em_fatias.consulta_do_lote("fonte, chave_origem, etapa", "publicacao", CHAVES[PUBLICACOES],
                                                fonte is not None),
            {"fonte": fonte}, CHAVES[PUBLICACOES], posicao,
            lambda linhas, _antes, _depois: publicacoes.update((linha["fonte"], linha["etapa"]) for linha in linhas))
        if acabou:
            parte, posicao = COMPARACOES, None
    if parte == COMPARACOES:
        posicao, fim = fatia.andar(
            contagem_em_fatias.consulta_do_lote("fonte, chave_origem, outra_fonte, resultado", TABELA,
                                                CHAVES[COMPARACOES], fonte is not None),
            {"fonte": fonte}, CHAVES[COMPARACOES], posicao,
            lambda linhas, _antes, _depois: comparacoes.update(
                (linha["fonte"], linha["outra_fonte"], linha["resultado"]) for linha in linhas))
    return {"publicacoes_por_fonte": _em_ordem(publicacoes, ("fonte", "etapa")),
            "comparacoes_entre_fontes": _em_ordem(comparacoes, ("fonte", "outra_fonte", "resultado")),
            "proxima": None if fim else {"parte": parte, **dict(zip(CHAVES[parte], posicao or ()))}}
