"""Compara duas versões do mesmo documento, parte por parte e às cegas, para saber se uma troca de modelo piorou o texto.

Entrada: PASTA, a pasta da versão nova dentro dela e os documentos. O que acontece: para cada parte, um modelo grande recebe os fatos e os dois textos sem saber qual é
qual (a ordem troca de parte para parte) e diz qual serve melhor a quem vai assinar, ou se empatam. Saída: quantas partes cada versão ganhou, com o motivo de cada derrota.
Uso: python -m scripts.redator.compara_versoes PASTA custo/escreve_low --docs c2_estudo_tecnico,n1_estudo_tecnico
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from contato import redator, redator_ficha
from scripts.redator.pela_assinatura import PelaAssinatura

JUIZ = """Você avalia trechos de documentos de contratação pública. Para cada parte numerada há dois textos, X e Y, escritos para o mesmo pedido. Diga qual serve melhor ao servidor que vai assinar: responde ao que a parte pede, argumenta com o caso concreto, não inventa fato, não se contradiz e é claro. Texto maior não vale mais por ser maior.
Responda só com uma linha por parte: o número, X, Y ou empate, uma barra vertical e o motivo em até 20 palavras. Exemplo de forma: 4 X | motivo"""


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("nova")
    a.add_argument("--docs", required=True)
    a.add_argument("--antes", default=".", help="a pasta da versão que serve de comparação")
    o = a.parse_args()
    escritor = PelaAssinatura(time.monotonic() + 105, o.pasta / "respostas", trocado=(redator.MODELO, "medium"))
    pedidos = {p["id"]: p for p in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8"))}
    placar: dict[str, list[str]] = {"antes": [], "nova": [], "empate": []}

    def um(tarefa: tuple[str, list[int]]) -> None:
        doc, ordens = tarefa
        antes, nova = (json.loads((o.pasta / x / "estado" / f"{doc}.json").read_text(encoding="utf-8"))["partes"] for x in (o.antes, o.nova))

        def corpo(p: dict) -> str:
            return p["texto"] + "".join("\n" + q["titulo"] + "\n" + "\n".join(" | ".join(l) for l in [q["cabeca"], *q["linhas"]]) for q in p["quadros"])
        ficha, outra = (json.loads((o.pasta / x / "estado" / f"{doc.split('_')[0]}_estudo_tecnico.json").read_text(encoding="utf-8")).get("ficha") for x in (o.antes, o.nova))
        ficha = ficha if ficha == outra else None         # cada versão com a sua ficha: o juiz só recebe os fatos, para não dar razão à dona da ficha que ele leu
        linhas = ["FATOS", *redator.fatos_da_compra(pedidos[doc.split("_")[0]]["compra"]), *(["FICHA DA COMPRA (já decidida, e os dois textos podiam usar)", *redator_ficha.em_linhas(ficha)] if ficha else [])]
        for n in ordens:
            x, y = (antes, nova) if n % 2 else (nova, antes)
            linhas += ["", f"PARTE {n}: {antes[str(n)]['titulo']}", "TEXTO X", corpo(x[str(n)]), "TEXTO Y", corpo(y[str(n)])]
        for m in re.finditer(r"(?m)^\s*(\d+)\s+(X|Y|empate)\b\s*\|?\s*(.*)$", escritor.escrever(JUIZ, "\n".join(linhas), tarefa="julga_versoes").texto):
            n, voto = int(m.group(1)), m.group(2)
            placar["empate" if voto == "empate" else "antes" if (voto == "X") == bool(n % 2) else "nova"].append(f"{doc[:4]} {antes[str(n)]['chave']}: {m.group(3)[:160]}")
    tarefas = []
    for doc in o.docs.split(","):
        partes = json.loads((o.pasta / o.antes / "estado" / f"{doc}.json").read_text(encoding="utf-8"))["partes"]
        nova = json.loads((o.pasta / o.nova / "estado" / f"{doc}.json").read_text(encoding="utf-8"))["partes"]
        ordens = sorted(int(n) for n, p in partes.items() if p["chave"] not in redator.ASSINATURAS and p["texto"] != nova[n]["texto"])
        tarefas += [(doc, ordens[i:i + 6]) for i in range(0, len(ordens), 6)]
    with ThreadPoolExecutor(5) as quadra:
        list(quadra.map(um, tarefas))
    (o.pasta / o.nova / "comparacao.json").write_text(json.dumps(placar, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: len(v) for k, v in placar.items()})


if __name__ == "__main__":
    main()
