"""A conexão que cada cópia da função do banco do piloto guarda, com o teto de conexões do usuário restrito em conta (23/12/2026).

Para que serve: o usuário compras_app tem teto de conexões, porque a máquina do banco tem 1 GB. Cada cópia da função guardava a dela aberta enquanto a
AWS não descartava a cópia, uns 7 minutos, mesmo parada. Às 18:44 de 23/12/2026 um agente fez 10 consultas juntas, o teto encheu e a chamada seguinte
voltou com "too many connections for role". Com a página aberta em 20 computadores, isso apareceria para o servidor.
Quem usa: contato/lambdas/compras_banco.py. Como se prova: tests/test_conexao_da_funcao.py, no Postgres de teste.

O que acontece:
1- Com o teto cheio, a abertura espera e tenta sozinha por até ESPERA_S. Nada rodou ainda, então a gravação também pode esperar.
2- Depois de cada operação a função conta as conexões do usuário. Com mais de PODEM_FICAR abertas, ela fecha a sua, e quem está na espera entra. Com
   poucas, ela fica aberta, e a próxima operação da mesma página não paga a abertura. São as das 5 cópias acordadas (contato/copias_do_sentido.py).
3- A conexão parada há mais de PARADA_NO_MAXIMO_S é trocada antes do uso, e a que está parada há mais de CONFERE_DEPOIS_DE_S só é usada depois de o banco
   responder por ela. O banco derruba a que passa de OCIOSA_NO_BANCO_S, que o papel traz (contato/lambdas/compras_migracao.py): a cópia congelada pela
   AWS não consegue fechar a dela sozinha. Os dois tempos passam dos 5 minutos entre um toque e outro, para a conexão atravessar o intervalo aberta.
4- O toque usa as 5 conexões ao mesmo tempo. Logo depois dele, a que está parada há mais de ORFA_DEPOIS_DE_S é de uma cópia que a AWS já descartou, ou que
   sobrou de um pico, e `recolher` a fecha no banco. Sem isso, as 5 das cópias que a publicação trocou seguravam metade do teto por mais uns 7 minutos.
"""
from __future__ import annotations

import random
import sys
import time
from collections.abc import Callable
from typing import Any

from contato import db

ESPERA_S = 6.0                # a página espera a lista por até 20 s, e a função do banco tem 30 s
PAUSA_INICIAL_S, PAUSA_MAXIMA_S = 0.05, 0.4
PODEM_FICAR = 5
PARADA_NO_MAXIMO_S = 390
OCIOSA_NO_BANCO_S = 420
CONFERE_DEPOIS_DE_S = 30
ORFA_DEPOIS_DE_S = 60         # nenhuma operação para de falar com o banco por mais de 30 s, que é o tempo máximo da função
CHEIO = ("too many connections", "remaining connection slots", "too many clients")


def teto_cheio(erro: BaseException) -> bool:
    return any(frase in str(erro) for frase in CHEIO)


class ConexaoDaFuncao:
    def __init__(self, conectar: Callable[[], db.Conexao], agora: Callable[[], float] = time.time, dormir: Callable[[float], None] = time.sleep):
        self._conectar, self._agora, self._dormir = conectar, agora, dormir
        self._con: Any = None
        self._usada_em = 0.0

    def abrir(self) -> db.Conexao:
        """A conexão guardada, ou uma nova. Com o teto cheio, tenta de novo por até ESPERA_S, com pausas que crescem e não batem juntas."""
        parada = self._agora() - self._usada_em
        if self._con is not None and (self._con.closed or self._con.broken or parada > PARADA_NO_MAXIMO_S
                                      or parada > CONFERE_DEPOIS_DE_S and not self._responde()):
            self.fechar()
        if self._con is None:
            inicio, pausa, esperas = self._agora(), PAUSA_INICIAL_S, 0
            while True:
                try:
                    self._con = self._conectar()
                    break
                except db.OperationalError as erro:
                    if not teto_cheio(erro) or self._agora() - inicio + pausa > ESPERA_S:
                        raise
                self._dormir(pausa * random.uniform(0.5, 1.0))
                pausa, esperas = min(PAUSA_MAXIMA_S, pausa * 2), esperas + 1
            if esperas:
                print(f"[conexao] o teto estava cheio: esperou {self._agora() - inicio:.2f} s", file=sys.stderr, flush=True)
        self._usada_em = self._agora()
        return self._con

    def _responde(self) -> bool:
        try:
            self._con.execute("SELECT 1")
            return True
        except db.Error:
            return False

    def recolher(self) -> int:
        """Fecha no banco as conexões órfãs do mesmo usuário e diz quantas eram. A cópia que ainda vive confere a dela antes de usar."""
        try:
            return self._con.execute("SELECT count(pg_terminate_backend(pid)) AS n FROM pg_stat_activity WHERE usename = session_user AND state = 'idle' "
                                     "AND state_change < clock_timestamp() - make_interval(secs => %s)", (ORFA_DEPOIS_DE_S,)).fetchone()["n"]
        except db.Error:            # elas caem sozinhas em OCIOSA_NO_BANCO_S
            return 0

    def soltar(self) -> None:
        """Depois da operação: fecha a conexão quebrada, e também a boa quando há mais de PODEM_FICAR do mesmo usuário abertas."""
        if self._con is None:
            return
        try:
            if self._con.closed or self._con.broken:
                self.fechar()
                return
            abertas = self._con.execute("SELECT count(*) AS n FROM pg_stat_activity WHERE usename = session_user").fetchone()["n"]
        except db.Error:            # a conta é só para decidir se fecha, e a resposta da operação já está pronta
            abertas = PODEM_FICAR + 1
        self._usada_em = self._agora()
        if abertas > PODEM_FICAR:
            self.fechar()

    def fechar(self) -> None:
        con, self._con = self._con, None
        if con is not None:
            con.close()
