"""O encaixe de um arquivo de pedidos no Catálogo Federal, para quem mede o encaixe com pedidos que o ajuste nunca viu (21/12/2026).

Para que serve: o teste final do encaixe é de outro agente, que monta os pedidos e sabe o item certo de cada um. Este comando não
conhece o item certo: ele só devolve, para cada pedido, o que o sistema faria, e quem mede compara.

Entrada: um arquivo com um pedido por linha, em texto puro ou em JSON com o campo "texto" (e, opcional, "id", que volta igual), e a
URL de um banco do piloto com o catálogo inteiro e a migração 0036 aplicada.
Processamento: roda contato.encaixe_no_catalogo.encaixar em cada pedido, com a escolha pelo modelo sempre DESLIGADA (o comando tira a
chave ENCAIXE_ESCOLHA_PELO_MODELO do ambiente, porque a chamada é paga), e mede o tempo de cada um.
Saída: uma linha JSON por pedido, em stdout ou no --saida: id, texto, escolhido (o item que o sistema escolhe), tela (o escolhido e as
alternativas, na ordem da tela), candidatos (os 10 primeiros da busca, os que o modelo receberia, para simular a escolha dele) e ms.
No fim, uma linha no stderr com o total, a mediana e o máximo do tempo.

Uso:
    python analises/medir_pedidos_no_catalogo.py --banco postgresql://127.0.0.1:5499/encaixe_catalogo_2026_12_20 pedidos.jsonl
    python analises/medir_pedidos_no_catalogo.py --banco URL pedidos.txt --saida resultado.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contato import catalogo_federal, encaixe_no_catalogo as encaixe  # noqa: E402


def ler_pedidos(caminho: Path) -> list[dict]:
    """Cada linha não vazia vira {"id", "texto"}: o JSON com "texto", ou a própria linha como texto. Sem id, o id é o número da linha."""
    pedidos = []
    for numero, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), start=1):
        if not linha.strip():
            continue
        try:
            dado = json.loads(linha)
        except json.JSONDecodeError:
            dado = None
        if isinstance(dado, dict) and isinstance(dado.get("texto"), str):
            pedidos.append({"id": dado.get("id", numero), "texto": dado["texto"]})
        else:
            pedidos.append({"id": numero, "texto": linha.strip()})
    return pedidos


def medir(con, pedidos: list[dict]) -> list[dict]:
    os.environ.pop(encaixe.CHAVE_DO_MODELO, None)
    saida = []
    for pedido in pedidos:
        texto = pedido["texto"].strip()[:500]
        inicio = time.perf_counter()
        resultado = encaixe.encaixar(con, texto)
        ms = (time.perf_counter() - inicio) * 1000
        tela = [resultado["item"], *resultado["alternativas"]] if resultado["item"] else []
        saida.append({"id": pedido["id"], "texto": texto, "escolhido": resultado["item"], "tela": tela,
                      "candidatos": encaixe.candidatos(con, texto), "ms": round(ms, 1)})
    return saida


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python analises/medir_pedidos_no_catalogo.py")
    pai.add_argument("--banco", required=True, help="banco do piloto com o catálogo inteiro e a migração 0036")
    pai.add_argument("--saida", help="arquivo JSONL de saída (sem ele, stdout)")
    pai.add_argument("pedidos", type=Path)
    args = pai.parse_args(argv)
    con = catalogo_federal._abrir(args.banco)
    try:
        resultados = medir(con, ler_pedidos(args.pedidos))
    finally:
        con.close()
    linhas = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in resultados)
    if args.saida:
        Path(args.saida).write_text(linhas, encoding="utf-8")
    else:
        sys.stdout.write(linhas)
    tempos = [r["ms"] for r in resultados] or [0.0]
    print(f"pedidos={len(resultados)} mediana_ms={statistics.median(tempos):.1f} maximo_ms={max(tempos):.1f}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
