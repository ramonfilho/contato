"""Os vetores de sentido, calculados no Mac com o código da função da nuvem (carga_mapa/sentido/sentido.py) e os mesmos pesos, na revisão fixa dela.

É um processo à parte porque o torch está no Python do pyenv, e não no da nuvem. versoes.py e copia.py é que o chamam.
Entrada, em JSON pela entrada padrão: "codigo" (a pasta do commit) e um destes modos:
- "eventos": {resumo: o pedido que a versão faria à função do vetor}. Cada um é respondido sozinho, como no ar, e o tempo dele é medido.
- "compras": o endereço da cópia. Calcula o vetor das compras que a versão diz que faltam, pelo caminho da cópia noturna (vetor_de_sentido.preencher), até
  "segundos". O que faltar fica para a chamada seguinte. No fim, tira o vetor das compras de "menos", as que no ar ainda não têm.
Saída: uma linha de JSON por vetor de pedido, ou uma com a contagem das compras.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

AQUECIMENTOS = 3


def abrir(codigo: str) -> Any:
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    sys.path[:0] = [codigo, str(Path(codigo) / "carga_mapa" / "sentido")]
    import sentido
    pesos = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{sentido.MODELO.replace('/', '--')}" / "snapshots" / sentido.REVISAO
    if not pesos.is_dir():
        raise SystemExit(f"PAREI: o Mac não tem os pesos do {sentido.MODELO} na revisão {sentido.REVISAO[:12]}")
    sentido.PASTA_DO_MODELO = str(pesos)
    return sentido


def dos_eventos(sentido: Any, eventos: dict[str, dict[str, Any]]) -> None:
    for _ in range(AQUECIMENTOS):
        sentido.vetores([sentido.TEXTO_DO_TOQUE], "query")
    for resumo, evento in eventos.items():
        inicio = time.perf_counter()
        resposta = sentido.handler(evento)
        print(json.dumps({"resumo": resumo, "resposta": resposta, "ms": round((time.perf_counter() - inicio) * 1000, 1)}), flush=True)


def das_compras(sentido: Any, banco: str, segundos: float, menos: list[str]) -> None:
    from contato import db, vetor_de_sentido
    from contato.lambdas import compras_banco
    con = db.conectar("compras", banco, migrar_ao_abrir=False)
    feito = vetor_de_sentido.preencher(lambda op, argumentos: compras_banco.executar(con, op, argumentos), lambda _funcao, evento: sentido.handler(evento), tempo_maximo_s=segundos)
    tirados = con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = ANY(%s)", (menos,)).rowcount
    con.close()
    print(json.dumps({**{k: feito[k] for k in ("falhas", "faltam")}, "gravados": feito["gravados"] - tirados}), flush=True)


def main() -> None:
    tarefa = json.load(sys.stdin)
    sentido = abrir(tarefa["codigo"])
    if "eventos" in tarefa:
        dos_eventos(sentido, tarefa["eventos"])
    else:
        das_compras(sentido, tarefa["compras"], tarefa["segundos"], tarefa.get("menos") or [])


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:  # noqa: BLE001 - a mensagem de um erro qualquer pode trazer o pedido, e por isso só sai o lugar dele
        sys.exit(f"PAREI: {type(erro).__name__} em vetores.py:{erro.__traceback__.tb_next.tb_lineno if erro.__traceback__ and erro.__traceback__.tb_next else 0}")
