"""O pedido às funções dos bancos com a nova tentativa do item 0.1.18 (23/12/2026). A regra mora em carga_mapa/rodada.py.

Entrada: `uma_vez`, que faz um pedido (operação e argumentos) e levanta o erro. Saída: a mesma função, que repete o erro passageiro.
Quando a função do banco responde com erro, a transação dela foi desfeita, e qualquer operação pode repetir. Quando ela não responde
(nuvem.NuvemErro, como o tempo esgotado do cliente), a gravação pode ter entrado. As operações dos programas gravam pela chave, e
repetir dá no mesmo, menos as de SEM_REPETICAO_NO_ESCURO, que então falham na primeira vez.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from carga_mapa import rodada
from contato import config, nuvem

Pedir = Callable[[str, dict], Any]
VARIAVEL_DO_CONTEINER = "ECS_CONTAINER_METADATA_URI_V4"  # o ECS define esta variável em todo contêiner dele
# A trava pegada no pedido sem resposta voltaria "ocupada" pelo próprio dono. As outras contam: concluir soma 1 nas tentativas do documento,
# completar_numeros soma 1 nas da página que falhou, e as duas anotar_recusa somam 1 nas recusas do portal, que com duas põem o item na lista (25/12/2026).
SEM_REPETICAO_NO_ESCURO = frozenset({"trava_do_leitor.pegar", "leitura_de_imagem.concluir", "leitura_de_imagem.completar_numeros",
                                     "leitura_de_imagem.anotar_recusa", "documentos_da_compra.anotar_recusa"})


def registro_na_captacao(instancia: str = "compras") -> Callable[[dict], Any] | None:
    """O caminho até a linha da rodada: a função do banco da captação, com o nome que está em [captacao] da configuração.
    Só na nuvem (função ou contêiner): a rodada chamada no Mac não deixa linha no banco do ar."""
    if not (nuvem.na_lambda() or os.environ.get(VARIAVEL_DO_CONTEINER)):
        return None
    funcao = (config.carregar(instancia).dados.get("captacao") or {}).get("funcao_do_banco")
    if not funcao:
        return None

    def pedir(pedido: dict) -> Any:
        resposta = nuvem.invocar(funcao, pedido)
        if not isinstance(resposta, dict) or not resposta.get("ok"):
            raise RuntimeError(str(resposta.get("erro") if isinstance(resposta, dict) else resposta)[:300])
        return resposta["resultado"]
    return pedir


def registro_pela_conexao(instancia: str = "venda") -> Callable[[dict], Any] | None:
    """O mesmo caminho para o contêiner das fontes, que entra no banco da captação pela URL dele e não pode chamar a função. Cada gravação abre e
    fecha a conexão dela, porque a varredura da Receita dura horas. No Mac não há registro, como no caminho de cima."""
    if not os.environ.get(VARIAVEL_DO_CONTEINER):
        return None
    from contato import registro
    from contato.jobs import base

    cfg = config.carregar(instancia)

    def pedir(pedido: dict) -> Any:
        gravar = registro.abrir_rodada if pedido["op"] == rodada.OP_ABRIR else registro.fechar_rodada
        con = base.abrir_banco(cfg, None)
        try:
            return gravar(con, **{campo: valor for campo, valor in pedido.items() if campo != "op"})
        finally:
            con.close()
    return pedir


def com_nova_tentativa(uma_vez: Pedir) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        return rodada.tentar(lambda: uma_vez(op, argumentos), op,
                             so_se=lambda erro: op not in SEM_REPETICAO_NO_ESCURO or not isinstance(erro, nuvem.NuvemErro))
    return pedir
