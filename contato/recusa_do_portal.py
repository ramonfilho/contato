"""O que a rodada faz quando o portal recusa um item da fila dela (25/12/2026).

Para que serve: a recusa para a rodada, porque o robô é honesto. Sem memória dela, a rodada seguinte começava pelo mesmo item, parava nele outra vez, e os
de trás nunca eram lidos.
Quem usa: as filas lidas noite após noite. São as compras (contato/leitor_da_noite.py), os arquivos escaneados e a segunda leitura dos números deles
(contato/leitura_de_imagem.py), as edições do diário do TCE-MG (contato/decisoes_doc_tce_mg.py) e a releitura das normas (contato/normas_atualizacao.py).
Entrada: quantas vezes o portal já recusou o item, contando a de agora, e se a recusa fala do robô (HTTP 429 ou página de verificação).
O que acontece: a primeira recusa para a rodada, e o item vai para o fim da fila. A segunda, noutra rodada, põe o item na lista que a fila mostra, e a rodada
segue no próximo. Dois itens recusados um depois do outro param a rodada, porque aí o bloqueio é do portal. A recusa que fala do robô para sempre.
Saída: seguir ou parar. A conta fica com a fila. Nas filas do banco ela mora no próprio motivo ("o portal recusou 2 vezes: HTTP 500 ao pedir o arquivo 3 da compra"), e nas
fontes ela vai no estado que a noite guarda no S3, item por item.
"""
from __future__ import annotations

import re

PARA_A_LISTA = 2
MAXIMO_DO_MOTIVO = 200
LIMITE_DA_LISTA = 50
_COMECO = "o portal recusou"
_CONTA = re.compile(rf"{_COMECO} (\d+) vez")


def quantas(guardado: str | None) -> int:
    """Quantas recusas o motivo guardado conta. É 0 quando ele fala de outra coisa."""
    achou = _CONTA.match(guardado or "")
    return int(achou.group(1)) if achou else 0


def com_a_conta(vezes: int, motivo: object) -> str:
    return f"{_COMECO} {vezes} {'vez' if vezes == 1 else 'vezes'}: {motivo}"


def recusado(coluna: str) -> str:
    """A condição do banco: o motivo que está na coluna é uma recusa contada."""
    return f"COALESCE(starts_with({coluna}, '{_COMECO} '), FALSE)"


def recusado_uma_vez(coluna: str) -> str:
    return f"COALESCE(starts_with({coluna}, '{_COMECO} 1 vez:'), FALSE)"


class Bloqueio(Exception):
    """O portal recusou o pedido, e o leitor não tenta de novo. `do_robo` diz que a recusa fala do robô, e não do endereço pedido."""

    def __init__(self, motivo: str, do_robo: bool = False) -> None:
        super().__init__(motivo)
        self.do_robo = do_robo


class Recusas:
    """As recusas de um portal dentro de uma rodada. `recusou_o_anterior` vem da etapa de antes, quando ela falou com o mesmo portal."""

    def __init__(self, recusou_o_anterior: bool = False) -> None:
        self.recusou_o_anterior = recusou_o_anterior

    def leu(self) -> None:
        self.recusou_o_anterior = False

    def segue(self, na_lista: bool, do_robo: bool) -> bool:
        """True quando a rodada segue no próximo item. `na_lista` diz que este já chegou às duas recusas, e a recusa que não foi anotada fica fora dela."""
        segue = na_lista and not do_robo and not self.recusou_o_anterior
        self.recusou_o_anterior = True
        return segue

    def segue_contando(self, conta: dict, item: object, do_robo: bool) -> bool:
        """O mesmo, para a fila que guarda a conta num dicionário {item: vezes}."""
        conta[item] = conta.get(item, 0) + 1
        return self.segue(conta[item] >= PARA_A_LISTA, do_robo)
