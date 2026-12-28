"""A função do banco roda nos testes com o usuário do ar (27/12/2026).

Para que serve: no ar a função do banco do piloto entra como compras_app, que lê, grava e troca, mas não apaga linha, e que obedece à regra de acesso por linha. Nos testes a conexão é
do dono do banco, que pode tudo. A contagem das palavras dos preços apagava a tabela, passou na suíte inteira e foi recusada no ar.
Entrada: a conexão que o teste dá à operação (compras_banco.executar, a única entrada, na nuvem e na tela).
O que acontece: quando a conexão é da dona do esquema, ela vira, só durante a operação, um usuário com as permissões do ar, dadas pelo mesmo código que as dá lá
(compras_migracao.conceder). A conexão que já é de outro usuário fica como está.
Saída: o que a operação devolve, ou a recusa que ela teria no ar. As operações chamadas ficam em `chamadas`.
"""
from __future__ import annotations

import functools
import uuid

import psycopg
from psycopg.pq import TransactionStatus

DONO = "SELECT nspowner = current_user::regrole AS dona, nspname AS esquema FROM pg_namespace WHERE nspname = current_schema()"


class UsuarioDoAr:
    """Um usuário por trabalhador do pytest. Ele nasce na primeira operação e some no fim."""

    def __init__(self, url_do_esquema) -> None:
        self.url_do_esquema = url_do_esquema          # esquema -> a URL do dono naquele esquema
        self.papel = f"compras_app_{uuid.uuid4().hex[:10]}"
        self.prontos: set[str] = set()
        self.chamadas: dict[str, int] = {}

    def conceder(self, esquema: str) -> None:
        if esquema not in self.prontos:
            from contato.lambdas import compras_migracao

            with psycopg.connect(self.url_do_esquema(esquema), autocommit=True) as dono:
                compras_migracao.conceder(dono, "senha-so-do-teste", self.papel)
            self.prontos.add(esquema)

    def nas_operacoes(self, executar):
        from contato import db

        @functools.wraps(executar)
        def como_no_ar(con, op, argumentos):
            onde = con.execute(DONO).fetchone() if isinstance(con, db.Conexao) else None
            if not onde or not onde["dona"]:
                return executar(con, op, argumentos)
            self.conceder(onde["esquema"])
            self.chamadas[op] = self.chamadas.get(op, 0) + 1
            con.execute(f'SET SESSION AUTHORIZATION "{self.papel}"')
            try:
                return executar(con, op, argumentos)
            finally:
                # na transação que caiu, a troca de usuário se desfaz com ela
                if not con.closed and con.info.transaction_status != TransactionStatus.INERROR:
                    con.execute("RESET SESSION AUTHORIZATION")
        return como_no_ar

    def sumir(self) -> None:
        if self.prontos:
            with psycopg.connect(self.url_do_esquema("public"), autocommit=True) as dono:
                dono.execute(f'DROP OWNED BY "{self.papel}"')
                dono.execute(f'DROP ROLE "{self.papel}"')
