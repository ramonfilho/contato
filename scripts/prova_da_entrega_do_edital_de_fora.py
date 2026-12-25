#!/usr/bin/env python3
"""O modo de prova da entrega do edital de outro órgão (contato/entrega_do_edital_de_fora.py): grava, para outro modelo julgar.

Entrada: um arquivo JSONL com um pedido por linha: {"id", "objeto"} e, se quiser, "forma", "documento" e "nome" (o da coisa,
que na página sai da busca de Contagem).
O que acontece: cada pedido vai à função carga-mapa-compras-edital-de-fora no ar (edital_de_fora.sugerir, com "prova": true), e depois sai o
texto do edital da primeira das 3 compras (edital_de_fora.texto), ou das --textos primeiras. Um pedido por vez e com pausa, porque cada
texto faz dois pedidos ao portal nacional. Nada é julgado aqui. O portal que recusa para a rodada inteira.
Saída: uma linha por pedido em --saida: {"id", "pedido", "forma", "documento", "resposta", "textos", "segundos_vistos_daqui"}. Em resposta.resultado vão
as que o modelo leu (prova.primeiras, até 20), as 3 na ordem, cada uma com a forma que o portal informa (compras), a frase do juiz, os tempos e o custo do modelo. Em textos, a resposta de cada
texto pedido, com o documento e o texto devolvido. Rodar de novo
continua de onde parou: o pedido que já tem resposta boa não é refeito.

Uso: python3 scripts/prova_da_entrega_do_edital_de_fora.py --pedidos P.jsonl --saida S.jsonl [--textos 1] [--perfil agentes] [--segundos 110] [--pausa 3]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FUNCAO = "carga-mapa-compras-edital-de-fora"


def chamar(pedido: dict, perfil: str) -> dict:
    with tempfile.TemporaryDirectory() as pasta:
        entrada, saida = Path(pasta) / "pedido.json", Path(pasta) / "resposta.json"
        entrada.write_text(json.dumps(pedido, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1", "--function-name", FUNCAO,
                            "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "100", "--payload", f"file://{entrada}", str(saida)],
                           capture_output=True, text=True, check=False)
        if r.returncode:
            return {"ok": False, "erro": "aws: " + " ".join(r.stderr.split())[:300]}
        return json.loads(saida.read_text(encoding="utf-8"))


def _boa(linha: dict) -> bool:
    return linha["resposta"].get("ok") is True and linha["resposta"]["resultado"]["situacao"] != "busca_falhou"


def main(argv: list[str] | None = None, chamada=chamar, dormir=time.sleep) -> int:
    ap = argparse.ArgumentParser(description="grava a entrega do edital de fora de cada pedido, sem julgar")
    ap.add_argument("--pedidos", type=Path, required=True)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--perfil", default="agentes")
    ap.add_argument("--segundos", type=float, default=110, help="para de começar pedido novo depois disso, e a rodada seguinte continua")
    ap.add_argument("--pausa", type=float, default=3)
    ap.add_argument("--textos", type=int, default=1, choices=range(4), help="de quantas das 3 compras baixar o edital")
    a = ap.parse_args(argv)
    pedidos = [json.loads(x) for x in a.pedidos.read_text(encoding="utf-8").splitlines() if x.strip()]
    antes = [json.loads(x) for x in a.saida.read_text(encoding="utf-8").splitlines() if x.strip()] if a.saida.exists() else []
    boas = [x for x in antes if _boa(x)]
    a.saida.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in boas), encoding="utf-8")
    feitos = {x["id"] for x in boas}
    inicio, primeiro = time.monotonic(), True
    for p in pedidos:
        if p["id"] in feitos:
            continue
        if time.monotonic() - inicio > a.segundos:
            break
        if not primeiro:
            dormir(a.pausa)
        primeiro = False
        t = time.monotonic()
        pedido = {"op": "edital_de_fora.sugerir", "objeto": p["objeto"], "prova": True, **{k: p[k] for k in ("forma", "documento", "nome") if p.get(k)}}
        linha = {"id": p["id"], "pedido": p["objeto"], "forma": p.get("forma"), "documento": p.get("documento", "edital"), "resposta": chamada(pedido, a.perfil)}
        linha["textos"] = []
        for c in ((linha["resposta"].get("resultado") or {}).get("compras") or [])[:a.textos]:
            if linha["textos"]:
                dormir(a.pausa)
            linha["textos"].append(chamada({"op": "edital_de_fora.texto", "chave": c["chave"], **({"objeto": c["objeto"]} if c.get("objeto") else {}),
                                           **({"documento": p["documento"]} if p.get("documento") else {})}, a.perfil))
        linha["segundos_vistos_daqui"] = round(time.monotonic() - t, 2)
        with a.saida.open("a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
        r = linha["resposta"].get("resultado") or {}
        print(p["id"], r.get("situacao") or linha["resposta"].get("erro"), r.get("motivo") or "", linha["segundos_vistos_daqui"],
              r.get("tempos_ms") or "", [((x.get("resultado") or {}).get("situacao") or x.get("erro"), (x.get("resultado") or {}).get("tempos_ms"))
                                         for x in linha["textos"]], flush=True)
        if _boa(linha):
            feitos.add(p["id"])
        if any((x.get("resultado") or {}).get("situacao") == "portal_recusou" for x in linha["textos"]):
            print("o portal recusou o robo: a rodada para aqui", file=sys.stderr)
            return 1
    print(f"{sum(p['id'] in feitos for p in pedidos)} de {len(pedidos)} pedidos com resposta em {a.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
