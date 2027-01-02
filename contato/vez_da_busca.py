"""As vagas das buscas pesadas: um limite só para todas as pessoas juntas (02/01/2027).

Para que serve: a busca do item e a busca de preços são as duas consultas que mais pesam no banco, e ele é pequeno: com 8 delas ao mesmo tempo, cada uma levou 7,8 segundos no lugar de 1,7.
A função do banco tem 15 cópias, e as buscas lentas ocupavam todas. Aí nenhuma tela de ninguém abria.
Entrada: a conexão, dentro da transação em que a busca vai rodar, e de quem é a busca (ITEM ou PRECOS).
Processamento: cada vaga é uma trava do Postgres que nasce e acaba com a transação. Quem não acha vaga não espera aqui dentro, porque a espera ocuparia a cópia: volta na hora, e a tela
pergunta de novo daqui a pouco. Os preços só usam a vaga DOS_PRECOS. As outras ficam para a linha do pedido, em que a pessoa está parada esperando.
Saída: True com a vaga pega, e False sem vaga. As cópias que sobram são das telas.
Falha: se a cópia cai no meio, o Postgres fecha sozinho a transação parada há PARADA_S, e a vaga volta.
Quem usa: contato/lambdas/compras_banco.py (pedido.candidatos) e contato/pesquisa_de_precos.py (precos.candidatos). Quem espera é contato/tela_do_piloto.py."""
from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:       # a função da tela usa este arquivo e não leva o cliente do banco
    from contato import db

DOS_PRECOS, DO_ITEM = (1, 2), (3, 2, 1)      # a ordem em que cada uma tenta. A vaga 3 é só do item. Com uma vaga só para os preços, 10 pessoas esperaram 66 s por todos eles, e com duas, 50
SEM_VEZ = {"sem_vez": True}                # a resposta de quem não achou vaga. Ela não traz lista nenhuma, para ninguém ler "nada encontrado"
PARADA_S = 15
PERGUNTA_DE_NOVO_S = (0.3, 0.7)            # a busca de preços de outra pessoa leva perto de 1 s no ar. A pergunta passa pelo banco, e por isso não sai toda hora
_TENTA = "SELECT n FROM unnest(%s::int[]) AS n WHERE pg_try_advisory_xact_lock(hashtext('busca pesada'), n) LIMIT 1"


def ha_vaga(con: db.Conexao, quais: tuple[int, ...]) -> bool:
    """Se há vaga agora, sem ficar com ela. Serve para desistir antes de qualquer outro trabalho. Fora de transação, a trava acaba junto com a pergunta."""
    return con.execute(_TENTA, (list(quais),)).fetchone() is not None


def pegar(con: db.Conexao, quais: tuple[int, ...]) -> bool:
    """Fica com uma vaga até o fim da transação aberta."""
    if not con.in_transaction:
        raise RuntimeError("a vaga da busca vale dentro de uma transacao")
    if not ha_vaga(con, quais):
        return False
    con.execute(f"SET LOCAL idle_in_transaction_session_timeout = {PARADA_S * 1000}")
    return True


def esperando_a_vez(chamar: Callable[[str, dict[str, Any]], Any], ate_s: float, desiste: Callable[[], Exception]) -> Callable[[str, dict[str, Any]], Any]:
    """O mesmo `chamar`, em que a busca de preços espera a vaga, e as outras operações passam direto. Dentro de uma compra as buscas vão uma por vez, e por isso só uma pergunta se há vaga.
    Sem vaga em `ate_s`, sai a exceção de `desiste`, e o item volta na chamada seguinte. O tipo que o modelo já disse fica guardado antes disso, para não ser pago de novo."""
    uma, fim = threading.Lock(), time.monotonic() + ate_s

    def chama(op: str, argumentos: dict[str, Any]) -> Any:
        if op != "precos.candidatos":
            return chamar(op, argumentos)
        with uma:
            while time.monotonic() <= fim:
                if not (r := chamar(op, argumentos)).get("sem_vez"):
                    return r
                time.sleep(random.uniform(*PERGUNTA_DE_NOVO_S))
        if argumentos.get("tipo"):
            chamar("precos.guardar", {**{k: argumentos[k] for k in ("usuario_id", "processo_id", "item_id", "tipo")}, "so_as_respostas": True})
        raise desiste()
    return chama
