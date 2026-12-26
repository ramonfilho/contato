"""O item que o Portal recusa, numa regra só para as filas da captação e do sistema de compras (25/12/2026).

Para que serve: a recusa para a rodada, porque o robô é honesto. Sem memória dela, a rodada seguinte começava pelo mesmo item, parava nele outra
vez, e os de trás nunca eram lidos.
Quem usa: toda fila de leitor de portal, na captação e no sistema de compras. A lista delas está em LUGARES, em tests/test_toda_fila_segue_na_recusa.py.
Só a biblioteca padrão: o arquivo vai na imagem dos leitores do Portal, na das fontes e nos zips das funções.

Entrada: o item, o motivo da recusa e se ela fala do robô (HTTP 429 ou página de verificação).
O que acontece, tudo em Recusas.recusou:
1- a primeira recusa do item para a rodada. Ele ganha uma marca e vai para o fim da fila.
2- o item já marcado e recusado de novo, noutra rodada, não para mais a fila: a rodada segue no próximo.
3- a segunda recusa que conta põe o item na lista dos recusados, e o programa avisa alguém (aviso). A que vem menos de 20 horas depois da última é
   da mesma queda e não conta. Repetir a gravação também não conta.
4- o item da lista volta sozinho a cada 7 dias, e a leitura boa apaga a marca. Nenhum item sai da fila para sempre.
5- duas recusas uma depois da outra param a rodada. Aí o problema é do Portal, e a segunda não conta contra o item dela.
6- a recusa que fala do robô para a rodada sempre.
Saída: seguir ou parar, a marca nova do item e os itens que entraram na lista nesta rodada.

A marca é um texto, guardado ao lado do item: "o portal recusou 2 vezes, a última em 2026-12-25T08:45:10-03:00: HTTP 403 ao pedir a compra".
A fila do banco a guarda numa coluna, e a fila que mora num arquivo de estado a guarda num dicionário (em_dicionario).
Como se prova: tests/test_recusa_do_portal.py, e tests/test_toda_fila_segue_na_recusa.py passa por todas as filas com o primeiro item recusado em três rodadas.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

PARA_A_LISTA = 2
HORAS_ATE_VOLTAR = 20
DIAS_NA_LISTA = 7
MAXIMO_DO_MOTIVO = 200
LIMITE_DA_LISTA = 50
UM_LUGAR_EM_CADA = 6  # com a fila cheia, a parte da rodada que fica para os recusados que voltam

_COMECO = "o portal recusou"
_MARCA = re.compile(rf"{_COMECO} (\d+) vez(?:es)?, a última em (\S+): ")


def quantas(marca: str | None) -> int:
    """Quantas recusas a marca conta. É 0 no texto que não é marca."""
    achou = _MARCA.match(marca or "")
    return int(achou.group(1)) if achou else 0


def quando(marca: str | None) -> str:
    """A hora da última recusa, sempre no fuso de Brasília. É vazia no texto que não é marca, e por isso quem nunca foi recusado vem antes."""
    achou = _MARCA.match(marca or "")
    return achou.group(2) if achou else ""


def na_lista(marca: str | None) -> bool:
    return quantas(marca) >= PARA_A_LISTA


def _espera(da_lista: bool) -> timedelta:
    return timedelta(days=DIAS_NA_LISTA) if da_lista else timedelta(hours=HORAS_ATE_VOLTAR)


def _idade(marca: str, agora: str) -> timedelta:
    return datetime.fromisoformat(agora) - datetime.fromisoformat(quando(marca))


def descansa(marca: str | None, agora: str) -> bool:
    """O item recusado ainda não volta à fila: ele espera o dia seguinte depois da primeira recusa, e 7 dias quando está na lista."""
    return quantas(marca) > 0 and _idade(marca, agora) < _espera(na_lista(marca))


def marcar(marca: str | None, motivo: str, agora: str, seguida: bool = False) -> str:
    """A marca do item depois de mais uma recusa. agora é a hora com o fuso de Brasília. seguida diz que o item de antes também foi recusado."""
    vezes = quantas(marca)
    if vezes and _idade(marca, agora) < _espera(False):
        return marca
    vezes = max(1, vezes + (not seguida))
    return f"{_COMECO} {vezes} {'vez' if vezes == 1 else 'vezes'}, a última em {agora}: {motivo[:MAXIMO_DO_MOTIVO]}"


Anotar = Callable[[Any, str, bool], tuple["str | None", str]]


def em_dicionario(marcas: dict[str, str], agora: str) -> Anotar:
    """O anotar da fila que guarda as marcas num dicionário {item: marca}."""
    def anotar(item: str, motivo: str, seguida: bool) -> tuple[str | None, str]:
        antes = marcas.get(item)
        marcas[item] = marcar(antes, motivo, agora, seguida)
        return antes, marcas[item]
    return anotar


class Recusas:
    """As recusas de uma rodada. anotar(item, motivo, seguida) guarda a recusa ao lado do item, com marcar, e devolve a marca que ele tinha e a nova.
    recusou_o_anterior vem da etapa de antes, quando ela falou com o mesmo Portal."""

    def __init__(self, anotar: Anotar, recusou_o_anterior: bool = False) -> None:
        self._anotar = anotar
        self.recusou_o_anterior = recusou_o_anterior
        self.entraram_na_lista: dict[Any, str] = {}

    def leu(self) -> None:
        """O Portal entregou um item."""
        self.recusou_o_anterior = False

    def recusou(self, item: Any, motivo: str, do_robo: bool = False) -> bool:
        """Guarda a recusa do item e diz se a rodada segue no próximo."""
        seguida, self.recusou_o_anterior = self.recusou_o_anterior, True
        antes, marca = self._anotar(item, motivo, seguida)
        if na_lista(marca) and quantas(marca) > quantas(antes):
            self.entraram_na_lista[item] = marca
        return quantas(antes) > 0 and not seguida and not do_robo


def aviso(entraram: Mapping[Any, str]) -> str:
    """O texto para quem é avisado: os itens que entraram na lista nesta rodada, cada um com a marca."""
    itens = ", ".join(f"{item} ({marca})" for item, marca in list(entraram.items())[:LIMITE_DA_LISTA])
    quantos = "1 item da fila foi" if len(entraram) == 1 else f"{len(entraram)} itens da fila foram"
    return f"{quantos} para a lista dos recusados, e a fila seguiu nos outros: {itens}. O item da lista volta sozinho em {DIAS_NA_LISTA} dias"


def com_os_que_voltam(novos: list, voltam: list, limite: int) -> list:
    """A fila da rodada: os recusados que voltam ficam no fim. Com a fila cheia, um lugar em cada seis é deles, para nenhum esperar para sempre."""
    lugares = min(len(voltam), max(1, limite // UM_LUGAR_EM_CADA, limite - len(novos)))
    return novos[:limite - lugares] + voltam[:lugares]


def quando_no_banco(coluna: str) -> str:
    """A hora da última recusa, tirada da marca na consulta do banco. É nula sem marca."""
    return f"substring({coluna} from '^{_COMECO} [0-9]+ vez(?:es)?, a última em ([^ ]+): ')"


def descansa_no_banco(coluna: str, agora: str) -> str:
    """A mesma conta de descansa, na consulta do banco. As horas estão todas no fuso de Brasília, e a comparação é de texto."""
    uma, lista = ((datetime.fromisoformat(agora) - _espera(da_lista)).isoformat(timespec="seconds") for da_lista in (False, True))
    return (f"COALESCE({quando_no_banco(coluna)} > CASE WHEN starts_with({coluna}, '{_COMECO} 1 vez,') THEN '{uma}' ELSE '{lista}' END, FALSE)")
