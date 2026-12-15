"""A contagem que anda em fatias pela chave da tabela, para a conta de prova caber no tempo da função do banco.

Em 15/12/2026 a conta por fonte leu a publicacao inteira num pedido e foi cortada aos 12 segundos, depois que a tabela
recebeu 610.383 contratos de uma fonte nova. A mesma contagem feita em pedaços pela chave respondeu em até 1,94 segundo
por pedaço. Este módulo guarda o que as contas de prova têm em comum, e não sabe o nome de tabela nem de fonte nenhuma.

Entrada, na função do banco (Fatia): a conexão, o tamanho do lote pedido e a posição em que o pedido anterior parou.
O que acontece: cada lote lê até `limite` linhas depois da posição, na ordem da chave primária, e quem chama soma as
linhas dele. O pedido para de abrir lote depois de TETO_DO_PEDIDO_S, e cada leitura é cortada pelo banco em
TETO_DO_LOTE_MS. O primeiro lote de um pedido sempre roda, e por isso todo pedido anda.
Saída: a posição da última linha lida e se a tabela chegou ao fim. Quem chama devolve a posição em `proxima`.

Entrada, no programa que pede (somar_as_fatias): a função que faz um pedido, o nome da operação e os argumentos dela.
O que acontece: o programa repete o pedido com `depois_de` igual à `proxima` da resposta anterior, até ela voltar nula.
Saída: uma resposta só, com as contagens das fatias somadas, igual à de uma conta feita num pedido só.
"""
from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import db

LOTE = 5_000                # linhas por leitura
MAXIMO_DO_LOTE = 50_000
TETO_DO_PEDIDO_S = 4.0      # o pedido para de abrir lote depois disso
TETO_DO_LOTE_MS = 5_000     # o banco corta a leitura que passa disso, e o pedido fica abaixo dos 15 s da função


class PedidoInvalido(ValueError):
    """O pedido de contagem veio fora da regra."""


def tamanho_do_lote(limite: Any) -> int:
    if limite is None:
        return LOTE
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= MAXIMO_DO_LOTE:
        raise PedidoInvalido(f"limite tem de ser um inteiro de 1 a {MAXIMO_DO_LOTE}")
    return limite


def texto_ou_nulo(nome: str, valor: Any) -> str | None:
    if valor is not None and (not isinstance(valor, str) or not valor.strip()):
        raise PedidoInvalido(f"{nome} tem de ser texto, ou nulo")
    return valor


def posicao_do_pedido(depois_de: Any, chave: Sequence[str], a_mais: Sequence[str] = ()) -> tuple | None:
    """A posição que veio em depois_de, como a tupla dos campos da chave, ou None quando a leitura começa do início.

    depois_de é o objeto que a resposta anterior devolveu em `proxima`. Os campos de `a_mais` podem vir junto, e quem
    chama os confere."""
    if depois_de is None:
        return None
    if not isinstance(depois_de, Mapping) or not set(depois_de) <= {*chave, *a_mais}:
        raise PedidoInvalido("depois_de tem de ser o objeto que veio em proxima")
    presentes = [campo for campo in chave if campo in depois_de]
    if not presentes:
        return None
    if len(presentes) != len(chave) or not all(isinstance(depois_de[campo], str) for campo in chave):
        raise PedidoInvalido(f"depois_de tem de trazer os campos {list(chave)}, todos em texto")
    return tuple(depois_de[campo] for campo in chave)


def depois_da_posicao(chave: Sequence[str], apelido: str = "") -> str:
    """A condição que deixa só as linhas depois da posição, na ordem da chave primária."""
    colunas = ", ".join(f"{apelido}{coluna}" for coluna in chave)
    return f"({colunas}) > ({', '.join(f'%(depois_{numero})s' for numero in range(len(chave)))})"


def ate_a_posicao(chave: Sequence[str], apelido: str = "") -> str:
    """A condição que deixa só as linhas até a posição, com ela dentro."""
    colunas = ", ".join(f"{apelido}{coluna}" for coluna in chave)
    return f"({colunas}) <= ({', '.join(f'%(ate_{numero})s' for numero in range(len(chave)))})"


def valores_da_posicao(prefixo: str, posicao: tuple | None) -> dict:
    return {f"{prefixo}_{numero}": valor for numero, valor in enumerate(posicao or ())}


def consulta_do_lote(colunas: str, tabela: str, chave: Sequence[str], so_a_fonte: bool) -> Callable[[bool], str]:
    """A consulta de um lote: as colunas pedidas das linhas depois da posição, na ordem da chave primária, até
    %(limite)s linhas. Com so_a_fonte, só as linhas de %(fonte)s. A tabela tem de ter a coluna fonte na chave."""
    def consulta(tem_posicao: bool) -> str:
        condicoes = [*(["fonte = %(fonte)s"] if so_a_fonte else []),
                     *([depois_da_posicao(chave)] if tem_posicao else [])]
        return (f"SELECT {colunas} FROM {tabela}" + (" WHERE " + " AND ".join(condicoes) if condicoes else "")
                + f" ORDER BY {', '.join(chave)} LIMIT %(limite)s")
    return consulta


class Fatia:
    """Um pedido de contagem: lê lotes pela chave até a tabela acabar ou o tempo do pedido passar."""

    def __init__(self, con: db.Conexao, limite: Any = None, relogio: Callable[[], float] = time.monotonic):
        self.con, self.tamanho, self.relogio = con, tamanho_do_lote(limite), relogio
        self.comeco, self.lotes = relogio(), 0

    def tem_tempo(self) -> bool:
        return self.lotes == 0 or self.relogio() - self.comeco <= TETO_DO_PEDIDO_S

    def ler(self, sql: str, parametros: Mapping[str, Any]) -> list:
        """Uma leitura com o teto do lote. O teto volta ao padrão da sessão mesmo quando a leitura é cortada."""
        self.con.execute(f"SET statement_timeout = {int(TETO_DO_LOTE_MS)}")
        try:
            return self.con.execute(sql, parametros).fetchall()
        finally:
            if not self.con.closed:
                self.con.execute("RESET statement_timeout")

    def andar(self, ler_lote: Callable[[bool], str], parametros: Mapping[str, Any], chave: Sequence[str],
              posicao: tuple | None, conta: Callable[[list, tuple | None, tuple], None]) -> tuple[tuple | None, bool]:
        """Lê lotes depois de `posicao` e entrega cada um a `conta`, com a posição de antes e a de depois dele.

        ler_lote(tem_posicao) devolve a consulta do lote, que traz as colunas da chave e termina na ordem da chave com
        LIMIT %(limite)s. Devolve a posição da última linha lida e se a tabela chegou ao fim."""
        while self.tem_tempo():
            linhas = self.ler(ler_lote(posicao is not None),
                              {**parametros, **valores_da_posicao("depois", posicao), "limite": self.tamanho})
            self.lotes += 1
            antes = posicao
            if linhas:
                posicao = tuple(linhas[-1][coluna] for coluna in chave)
                conta(linhas, antes, posicao)
            if len(linhas) < self.tamanho:
                return posicao, True
        return posicao, False


def _e_numero(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _de_quem(linha: Mapping[str, Any]) -> tuple:
    return tuple((campo, valor) for campo, valor in linha.items() if not _e_numero(valor))


def _juntar(total: dict, listas: dict, parte: Mapping[str, Any]) -> None:
    """Soma uma fatia no total: número soma, lista soma linha a linha pela parte que não é número, o resto fica."""
    for campo, valor in parte.items():
        if campo == "proxima":
            continue
        if isinstance(valor, list):
            linhas = listas.setdefault(campo, {})
            total.setdefault(campo, None)
            for linha in valor:
                soma = linhas.setdefault(_de_quem(linha), {nome: 0 if _e_numero(quanto) else quanto
                                                           for nome, quanto in linha.items()})
                for nome, quanto in linha.items():
                    if _e_numero(quanto):
                        soma[nome] += quanto
        elif _e_numero(valor):
            total[campo] = total.get(campo, 0) + valor
        else:
            total.setdefault(campo, valor)


def andamento_na_saida_de_erro(texto: str) -> None:
    """O andamento das fatias vai para a saída de erro, e a saída padrão do comando fica só com a resposta."""
    print(f"[contagem] {texto}", file=sys.stderr, flush=True)


def somar_as_fatias(pedir: Callable[[str, dict], dict], op: str, argumentos: Mapping[str, Any] | None = None,
                    diz: Callable[[str], None] = lambda _texto: None,
                    relogio: Callable[[], float] = time.monotonic) -> dict:
    """Pede a contagem fatia por fatia, até `proxima` voltar nula, e devolve as fatias somadas numa resposta só.

    Em cada linha de uma lista, o campo que não é número diz de quem é a linha e o campo que é número soma. A resposta
    completa não traz `proxima`. Quando uma fatia volta com erro, a soma para ali e a resposta traz `parou_por` e a
    `proxima` em que parou, com o que já tinha sido somado."""
    total: dict = {}
    listas: dict = {}
    depois_de, chamadas, parou_por = None, 0, None
    while True:
        pedido = {**(argumentos or {}), **({} if depois_de is None else {"depois_de": depois_de})}
        inicio = relogio()
        try:
            parte = pedir(op, pedido)
        except (RuntimeError, subprocess.TimeoutExpired) as erro:
            parou_por = f"erro na fatia depois de {depois_de}: {str(erro)[:300]}"
            break
        chamadas += 1
        _juntar(total, listas, parte)
        proxima = parte.get("proxima")
        diz(f"fatia {chamadas} de {op}: {relogio() - inicio:.1f} s, proxima {proxima}")
        if proxima is None:
            break
        if proxima == depois_de:
            parou_por = f"a fatia depois de {depois_de} nao andou"
            break
        depois_de = proxima
    for campo, linhas in listas.items():
        total[campo] = sorted(linhas.values(),
                              key=lambda linha: ["" if valor is None else str(valor) for _, valor in _de_quem(linha)])
    if parou_por:
        total.update({"proxima": depois_de, "parou_por": parou_por})
    return total
