"""O toque que mantém uma cópia da função acordada, e pronta para a primeira pessoa (24/12/2026).

Para que serve: cada cópia de uma função da nuvem atende um pedido por vez. Com uma só acordada, quem clicava ao mesmo tempo que outra pessoa esperava uma
cópia nascer. Na função do banco isso levava 0,9 s, mais a leitura das compras para a memória, e a lista das compras parecidas passava de 3 s.
O que consome: nada.
Quem usa: contato/lambdas/compras_banco.py, contato/tela_do_piloto.py e contato/entrega_do_edital_de_fora.py respondem ao toque por aqui. Quem manda os
toques é contato/copias_do_sentido.py.
Como se prova: tests/test_tela_toque.py.

Entrada: o evento do toque, com `segura_ms`, e `aprontar`, que faz agora o que a primeira pessoa pagaria nesta cópia. O da função do banco pode trazer
`abre`, a licença para abrir uma conexão.
O que acontece: a cópia se apronta e fica ocupada até completar `segura_ms`. A cópia ocupada não recebe outro toque, e a AWS manda o seguinte a outra.
Saída: {"toque": "ok", "copia": o nome desta cópia, "ms_para_aprontar", e o que `aprontar` devolveu}. O tempo diz se a cópia já estava pronta.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable

COPIA = uuid.uuid4().hex[:12]            # um por contêiner: é como quem toca sabe que acordou cópias diferentes
SEGURA_NO_MAXIMO_MS = 2000


def e_toque(evento: object, base: dict[str, str]) -> bool:
    """O evento é `base` e mais nada, salvo o que quem toca diz sobre o próprio toque."""
    return isinstance(evento, dict) and {chave: valor for chave, valor in evento.items() if chave not in ("segura_ms", "abre")} == base


def segurar(evento: dict, aprontar: Callable[[], dict]) -> dict:
    inicio = time.perf_counter()
    dela = aprontar()
    levou = time.perf_counter() - inicio
    segura = evento.get("segura_ms")
    if isinstance(segura, int) and 0 < segura <= SEGURA_NO_MAXIMO_MS:
        time.sleep(max(0.0, segura / 1000 - levou))
    return {"toque": "ok", "copia": COPIA, **dela, "ms_para_aprontar": round(levou * 1000, 1)}
