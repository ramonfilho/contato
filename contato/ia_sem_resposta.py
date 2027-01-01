"""O que a tela diz quando a IA não responde na escolha do item do pedido (Decisão 1409, 01/01/2027).

Para que serve: a pessoa fica sabendo que a IA não respondeu, em quanto tempo vale tentar de novo e como. O item mais parecido que o programa achou já vem marcado.
Entrada: o erro da chamada (contato/juiz_da_base_de_leitura.py). Processamento: o erro vira um de três motivos, e o tempo é o que a resposta da IA pediu ou, sem ele, TEMPO_FIXO_S.
Saída: {"motivo", "volte_em"}, que contato/tela_visual.py mostra na linha. O motivo fica gravado no item do pedido (coluna sem_ia, migração 0077). Como se prova: tests/test_ia_sem_resposta.py."""
from __future__ import annotations

import math
from typing import Any

TEMPO_FIXO_S = 30                                        # quando a resposta da IA não diz quanto esperar
MOTIVOS = ("cheia", "sem_resposta", "erro")              # ela recusou por excesso de perguntas, não respondeu a tempo ou respondeu com erro
TITULO = "A IA não respondeu."
MARCADO = "O item marcado é o mais parecido que o sistema achou. Confira, ou tente de novo"


def falha(erro: BaseException | None) -> dict[str, Any]:
    pedido, dito = getattr(erro, "volte_em", None), str(erro or "")
    motivo = "cheia" if pedido or dito.startswith(("HTTP 429", "HTTP 503", "HTTP 529")) else "sem_resposta" if isinstance(erro, TimeoutError) or "Timeout" in dito else "erro"
    return {"motivo": motivo, "volte_em": math.ceil(pedido) if pedido else TEMPO_FIXO_S}


def pedido_em_segundos(cabecalhos: Any) -> float | None:
    """O que o cabeçalho retry-after da resposta pede, em segundos. Nada quando ele falta ou não é um número maior que zero."""
    try:
        segundos = float((cabecalhos or {}).get("retry-after") or "")
    except ValueError:
        return None
    return segundos if 0 < segundos < float("inf") else None


def por_extenso(segundos: int) -> str:
    """em 30 segundos, em 2 minutos, em 3 horas. Nunca menos do que o pedido."""
    for tamanho, nome in ((3600, "hora"), (60, "minuto")):
        if segundos > 2 * tamanho or segundos == tamanho:
            return f"em {math.ceil(segundos / tamanho)} {nome}{'' if segundos == tamanho else 's'}"
    return f"em {segundos} segundo{'' if segundos == 1 else 's'}" if segundos > 0 else "agora"
