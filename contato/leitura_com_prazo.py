"""Uma leitura do banco com prazo: as consultas de um pedido dividem o mesmo tempo, e quem passa dele fica com o que já chegou (01/01/2027).

Para que serve: a pessoa espera o item da linha na tela, e a leitura do banco já levou 5,66 segundos num caso ruim. Com o prazo, a busca para e devolve os itens que achou até ali.
Entrada: a conexão, dentro de uma transação, o prazo inteiro e a parte dele que fica para as últimas consultas, as que põem a descrição e as contagens nos itens achados.
Processamento: cada consulta leva ao Postgres o tempo que resta. A que estoura é cancelada por ele, a transação volta ao ponto de partida e quem chamou recebe TempoAcabou.
Saída: o mesmo que a conexão devolve. `cortou` diz se alguma consulta ficou de fora.
Quem usa: contato/lambdas/compras_banco.py, na operação pedido.candidatos. Quem pensa os itens antes, no Mac, passa a conexão crua e não tem prazo."""
from __future__ import annotations

import functools
import math
import time
from collections.abc import Callable
from typing import Any, TypeVar

from psycopg.errors import QueryCanceled

from contato import db

T = TypeVar("T")
PASSO_S = 0.25      # o tempo que resta só é dito de novo ao Postgres quando caiu isto, para não dobrar as idas ao banco. Uma consulta passa do prazo no máximo por isto, e por isso ele sai do prazo


class TempoAcabou(RuntimeError):
    """O prazo da leitura acabou antes desta consulta, ou no meio dela."""


class ComPrazo:
    def __init__(self, con: db.Conexao, prazo_s: float, para_fechar_s: float):
        self._con, self._fim, self._dito, self.cortou = con, time.perf_counter() + prazo_s - PASSO_S, math.inf, False
        self._ate = self._fim - para_fechar_s
        con.execute("SAVEPOINT leitura_com_prazo")

    def execute(self, sql: str, parametros: Any = None) -> Any:
        falta = self._ate - time.perf_counter()
        if falta < 0.001:      # zero, para o Postgres, é sem limite nenhum
            self.cortou = True
            raise TempoAcabou
        try:
            if falta < self._dito - PASSO_S:
                self._con.execute(f"SET LOCAL statement_timeout = {int(falta * 1000)}")
                self._dito = falta
            return self._con.execute(sql, parametros)
        except QueryCanceled:
            self._con.execute("ROLLBACK TO SAVEPOINT leitura_com_prazo")
            self._dito, self.cortou = math.inf, True      # a volta desfaz também o limite dito depois do ponto
            raise TempoAcabou from None

    def fechar(self) -> None:
        self._ate = self._fim


def hora_de_fechar(con: db.Conexao | ComPrazo) -> None:
    """Daqui em diante vale o prazo inteiro: o que resta ler é o que os itens já achados precisam para aparecer."""
    if isinstance(con, ComPrazo):
        con.fechar()


def se_der(ler: Callable[[], T], senao: T) -> T:
    """O que ler() traz, ou senao quando o tempo acaba. Sem prazo na conexão, é a leitura e mais nada."""
    try:
        return ler()
    except TempoAcabou:
        return senao


def vazio_sem_tempo(vazio: Callable[[], T]) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """A função de leitura que devolve vazio() quando o tempo acaba."""
    def com(ler: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(ler)
        def na_hora(*args: Any, **nomes: Any) -> T:
            return se_der(lambda: ler(*args, **nomes), vazio())
        return na_hora
    return com
