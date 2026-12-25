"""O que um leitor faz quando o portal recusa um item da fila dele (25/12/2026). Todo leitor de portal que lê uma fila em mais de uma rodada passa por aqui.

Para que serve: a recusa para a rodada, porque o robô é honesto. Sem memória dela, a rodada seguinte começa pelo mesmo item, para nele outra vez, e os de trás
nunca são lidos.
Entrada: a fila da rodada e `guardadas`, o que ficou das recusas das outras rodadas: {item: {"vezes", "motivo", "em", "volta_em"}}. Pode ser um dicionário que o
leitor guarda num arquivo de estado, ou qualquer objeto que se comporte como um (contato/recusas_no_banco.py guarda numa tabela).
O que acontece:
1- na_ordem põe no fim da fila o item que já foi recusado, e deixa de fora o que ainda está na espera.
2- a primeira recusa de um item para a rodada. A segunda, noutra rodada, põe o item na lista visível, e a rodada segue no próximo. Quem lê avisa alguém no fim da
   rodada, com o que está em `avisos`.
3- a espera do item da lista começa em 1 dia e dobra até 7. Ele sempre volta à fila, e uma queda curta do portal não tira item bom para sempre.
4- dois itens recusados um depois do outro param a rodada, porque aí o bloqueio é do portal. A recusa que fala do robô (HTTP 429 ou página de verificação) para sempre.
   Mesmo quando a rodada para, a conta do item anda, e na rodada seguinte ele fica atrás dos outros.
5- leu apaga a conta do item que o portal entregou.
Saída: `segue` diz se a rodada continua, `guardadas` sai com a conta nova, e lista mostra os itens recusados duas vezes ou mais.
Como se prova: tests/test_recusa.py, e em cada fila um teste com o primeiro item recusado em três rodadas.

O arquivo só usa a biblioteca padrão, porque vai na imagem dos leitores da captação, que não leva o pacote contato."""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, MutableMapping
from typing import Any

PARA_A_LISTA = 2
ESPERAS_DIAS = (1, 2, 4, 7)      # a partir da segunda recusa. Da quinta em diante é sempre a última
FOLGA = dt.timedelta(hours=6)    # a rodada de toda noite não começa sempre no mesmo minuto: sem a folga, a espera de 1 dia viraria 2


def _espera(vezes: int) -> dt.timedelta:
    if vezes < PARA_A_LISTA:
        return dt.timedelta(0)
    return dt.timedelta(days=ESPERAS_DIAS[min(vezes - PARA_A_LISTA, len(ESPERAS_DIAS) - 1)]) - FOLGA


def na_lista(registro: Mapping[str, Any] | None) -> bool:
    return registro is not None and registro["vezes"] >= PARA_A_LISTA


def na_espera(registro: Mapping[str, Any] | None, agora: dt.datetime) -> bool:
    return registro is not None and dt.datetime.fromisoformat(registro["volta_em"]) > agora


def lista(guardadas: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """A lista visível: os itens recusados duas vezes ou mais, do mais novo para o mais velho."""
    return sorted(({"item": item, **registro} for item, registro in guardadas.items() if na_lista(registro)), key=lambda r: r["em"], reverse=True)


class Recusas:
    """As recusas de uma fila numa rodada. `recusou_o_anterior` vem da etapa de antes, quando ela pediu ao mesmo portal."""

    def __init__(self, guardadas: MutableMapping[str, dict[str, Any]], agora: dt.datetime, *, recusou_o_anterior: bool = False) -> None:
        self.guardadas, self.agora, self.recusou_o_anterior = guardadas, agora, recusou_o_anterior
        self.avisos: list[dict[str, Any]] = []

    def na_ordem(self, fila: Iterable[Any], chave: Callable[[Any], str] = str) -> list[Any]:
        """A fila com os já recusados no fim, do que foi recusado há mais tempo para o mais novo, e sem os que estão na espera."""
        itens = [i for i in fila if not na_espera(self.guardadas.get(chave(i)), self.agora)]
        return sorted(itens, key=lambda i: (self.guardadas.get(chave(i)) or {"em": ""})["em"])

    def leu(self, item: str) -> None:
        """O portal entregou o item. A resposta que não é recusa nem entrega (como o 404) também passa por aqui, porque o portal respondeu."""
        self.recusou_o_anterior = False
        self.guardadas.pop(item, None)

    def segue(self, item: str, motivo: str, *, do_robo: bool = False) -> bool:
        """Conta a recusa do item. True quando a rodada segue no próximo, e False quando ela para."""
        antes = self.guardadas.get(item)
        vezes = 1 + (antes["vezes"] if antes else 0)
        registro = {"vezes": vezes, "motivo": motivo, "em": self.agora.isoformat(timespec="seconds"),
                    "volta_em": (self.agora + _espera(vezes)).isoformat(timespec="seconds")}
        self.guardadas[item] = registro
        if na_lista(registro):
            self.avisos.append({"item": item, **registro})
        segue = na_lista(registro) and not do_robo and not self.recusou_o_anterior
        self.recusou_o_anterior = True
        return segue
