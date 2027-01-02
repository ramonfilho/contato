"""O que a tela diz quando a IA não responde na escolha do item do pedido (Decisão 1409, 01/01/2027).

Para que serve: a pessoa fica sabendo que a IA não respondeu, por quê, em quanto tempo vale tentar de novo e como. O item mais parecido que o programa achou já vem marcado.
Entrada: o erro da chamada (contato/juiz_da_base_de_leitura.py). Processamento: o erro vira um de três motivos, e o tempo é o que a resposta da IA pediu ou, sem ele, TEMPO_FIXO_S.
Saída: {"motivo", "volte_em", "passou_de"}, que contato/tela_visual.py mostra na linha. O motivo fica gravado no item do pedido (coluna sem_ia, migração 0077). Como se prova: tests/test_ia_sem_resposta.py."""
from __future__ import annotations

import math
from typing import Any

TEMPO_FIXO_S = 30                                        # quando a resposta da IA não diz quanto esperar
CORTE_DA_TELA_S = 5                                      # quanto o tela.js espera pela escolha do item antes de seguir sem ela: escolha_do_item.PRAZO_S mais o caminho da internet
MOTIVOS = ("cheia", "sem_resposta", "erro")              # ela recusou por excesso de perguntas, não respondeu a tempo, ou o serviço dela falhou (também sem crédito na conta)
TITULO, TENTAR = "A IA não respondeu agora.", "Tentar de novo"


def falha(erro: BaseException | None, passou_de: float = CORTE_DA_TELA_S) -> dict[str, Any]:
    """`passou_de` é o limite, em segundos, de quem estava esperando."""
    pedido, dito = getattr(erro, "volte_em", None), str(erro or "")
    motivo = "cheia" if dito.startswith("HTTP 429") else "sem_resposta" if isinstance(erro, TimeoutError) or "timeout" in dito.lower() else "erro"
    return {"motivo": motivo, "volte_em": math.ceil(pedido) if pedido else TEMPO_FIXO_S, "passou_de": passou_de}


def pedido_em_segundos(cabecalhos: Any) -> float | None:
    """O que o cabeçalho retry-after da resposta pede, em segundos. Nada quando ele falta ou não é um número maior que zero."""
    try:
        segundos = float((cabecalhos or {}).get("retry-after") or "")
    except ValueError:
        return None
    return segundos if 0 < segundos < float("inf") else None


def porque(sem_ia: dict[str, Any]) -> str:
    return {"cheia": "muitas pessoas usaram o sistema no mesmo minuto", "erro": "o serviço de IA está fora do ar",
            "sem_resposta": f"a IA passou de {sem_ia['passou_de']:g} segundos sem responder".replace(".", ",")}[sem_ia["motivo"]]


def em_quanto(segundos: int) -> str:
    """em 30 segundos, em 1 segundo, em 3 minutos, agora. A mesma conta está no tela.js, que a refaz a cada segundo."""
    if segundos > 120:
        return f"em {math.ceil(segundos / 60)} minutos"
    return f"em {segundos} segundo{'' if segundos == 1 else 's'}" if segundos > 0 else "agora"
