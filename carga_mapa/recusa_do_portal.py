"""O item que o Portal recusa, numa regra só para as filas da captação e do sistema de compras (25/12/2026).

Para que serve: a recusa para a rodada, porque o robô é honesto. Sem memória dela, a rodada seguinte começava pelo mesmo item, parava nele outra
vez, e os de trás nunca eram lidos.
Quem usa: carga_mapa/prorrogacao.py (os contratos perto do fim e as compras abertas) e carga_mapa/leitor_lento.py (os dias dos contratos antigos).
Só a biblioteca padrão: o arquivo vai na imagem dos leitores do Portal, na das fontes e nos zips das funções.

Entrada: o item, o motivo da recusa e se ela fala do robô (HTTP 429 ou página de verificação).
O que acontece, tudo em Recusas.recusou:
1- a primeira recusa para a rodada. O item ganha uma marca, vai para o fim da fila e volta no dia seguinte.
2- a segunda, noutro dia, põe o item na lista dos recusados. A rodada segue no próximo, e o programa avisa alguém (aviso).
3- o item da lista volta sozinho a cada 7 dias, e a leitura boa apaga a marca. Nenhum item sai da fila para sempre.
4- duas recusas uma depois da outra param a rodada. Aí o problema é do Portal, e a segunda não conta contra o item dela.
5- a recusa que fala do robô para a rodada sempre.
A recusa que vem menos de 20 horas depois da última é da mesma queda e não conta de novo. Repetir a gravação também não conta.
Saída: seguir ou parar, a marca nova do item e os itens que entraram na lista nesta rodada.

A marca é um texto, guardado ao lado do item: "o portal recusou 2 vezes, a última em 2026-12-25T08:45:10-03:00: HTTP 403 ao pedir a compra".
A fila do banco a guarda numa coluna, e a fila que mora num arquivo de estado a guarda num dicionário (em_dicionario).
Como se prova: tests/test_recusa_do_portal.py, e cada fila tem o teste do primeiro item recusado em três rodadas.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta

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


def na_lista(marca: str | None) -> bool:
    return quantas(marca) >= PARA_A_LISTA


def _espera(da_lista: bool) -> timedelta:
    return timedelta(days=DIAS_NA_LISTA) if da_lista else timedelta(hours=HORAS_ATE_VOLTAR)


def _idade(marca: str, agora: str) -> timedelta:
    return datetime.fromisoformat(agora) - datetime.fromisoformat(_MARCA.match(marca).group(2))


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


def em_dicionario(marcas: dict[str, str], agora: str) -> Callable[[str, str, bool], str]:
    """O anotar da fila que guarda as marcas num dicionário {item: marca}. O último recusado fica no fim dele."""
    def anotar(item: str, motivo: str, seguida: bool) -> str:
        marcas[item] = marcar(marcas.pop(item, None), motivo, agora, seguida)
        return marcas[item]
    return anotar


class Recusas:
    """As recusas de uma rodada. anotar(item, motivo, seguida) guarda a recusa ao lado do item, com marcar, e devolve a marca nova.
    recusou_o_anterior vem da etapa de antes, quando ela falou com o mesmo Portal."""

    def __init__(self, anotar: Callable[[str, str, bool], str], recusou_o_anterior: bool = False) -> None:
        self._anotar = anotar
        self.recusou_o_anterior = recusou_o_anterior
        self.entraram_na_lista: dict[str, str] = {}

    def leu(self) -> None:
        """O Portal entregou um item."""
        self.recusou_o_anterior = False

    def recusou(self, item: str, motivo: str, do_robo: bool = False) -> bool:
        """Guarda a recusa do item e diz se a rodada segue no próximo."""
        seguida, self.recusou_o_anterior = self.recusou_o_anterior, True
        marca = self._anotar(item, motivo, seguida)
        if seguida or not na_lista(marca):
            return False
        self.entraram_na_lista[item] = marca
        return not do_robo


def aviso(entraram: Mapping[str, str]) -> str:
    """O texto para quem é avisado: os itens que entraram na lista nesta rodada, cada um com a marca."""
    itens = [f"{item} ({marca})" for item, marca in list(entraram.items())[:LIMITE_DA_LISTA]]
    return (f"foram para a lista dos recusados {len(entraram)} itens da fila, e o resto dela seguiu: {', '.join(itens)}. "
            f"Cada um volta sozinho em {DIAS_NA_LISTA} dias")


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
