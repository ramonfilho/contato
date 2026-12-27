"""A pesquisa do objeto rodada de verdade no Mac: portal nacional, um pedido por vez, e o modelo pela assinatura.

Entrada: PASTA/pedidos.json (o formato de scripts/redator/ensaio_no_mac.py) e --so com os ids. O que acontece: cada compra ganha PASTA/<--em>/<id>.json, com a pesquisa, o tempo do
portal e do modelo e os tokens. Compra já feita não roda de novo. Saída: uma linha por compra. --resumo soma o custo na chave paga e lista as perguntas.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

import psycopg

from contato import entrega_do_edital_de_fora as entrega
from contato import medidas_do_preco, modelo, objeto_regulado
from contato import pesquisa_do_objeto as pesquisa
from contato.redator import _de_contagem
from scripts.redator.pela_assinatura import PelaAssinatura


def baixar(url: str) -> bytes:
    """O portal derruba a conexão de vez em quando. Até cinco tentativas, com pausa entre elas."""
    for vez in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:      # noqa: S310  só o portal nacional
                return r.read(8_000_000)
        except (ConnectionError, TimeoutError):
            if vez == 4:
                raise
            time.sleep(3)
    return b""


def termo(chave: str, objeto: str) -> str | None:
    time.sleep(3)
    try:
        r = entrega.texto(chave, "termo_de_referencia", objeto or None)
    except Exception:                    # noqa: BLE001  o termo que não abre fica de fora
        return None
    return r.get("texto") if len(r.get("texto") or "") > 3_000 else None


def uma(pasta: Path, pedido: dict, em: Path, ate: float) -> dict:
    velhos = [(pasta / a).read_text(encoding="utf-8") for a in dict.fromkeys((pedido.get("antigo") or {}).values()) if a]
    inteiro = "\n".join(velhos)
    dela = [pesquisa.Termo("Município de Contagem" if _de_contagem(inteiro) else "órgão da compra que serviu de modelo", inteiro, contagem=_de_contagem(inteiro))] if velhos else []
    if banco := os.environ.get("BANCO_DAS_COMPRAS"):
        with psycopg.connect(banco) as con:
            dela += pesquisa.do_banco(con, pedido["compra"])
    tempos, uso = {}, {}
    escritor = PelaAssinatura(ate, em / "respostas")

    def de_fora() -> list[pesquisa.Termo]:
        guardados, inicio = em / "termos" / f"{pedido['id']}.json", time.monotonic()
        if not guardados.exists() and os.environ.get("SEM_PORTAL"):
            return []
        if not guardados.exists():
            lidos = pesquisa.do_portal(pedido["compra"], baixar=baixar, texto=termo, ate=80)
            guardados.parent.mkdir(exist_ok=True)
            guardados.write_text(json.dumps({"segundos": round(time.monotonic() - inicio, 1), "termos": [vars(t) for t in lidos]}, ensure_ascii=False), encoding="utf-8")
        d = json.loads(guardados.read_text(encoding="utf-8"))
        tempos["portal"] = d["segundos"]
        return [pesquisa.Termo(**t) for t in d["termos"]]

    def perguntar(sistema: str, entrada: str) -> str:
        r = escritor.escrever(sistema, entrada, tarefa="redacao_pesquisa")
        tempos["modelo"] = r.segundos
        uso.update(vars(r.uso) if hasattr(r.uso, "__dict__") else {c: getattr(r.uso, c) for c in r.uso.__dataclass_fields__})
        return r.texto
    p = pesquisa.pesquisar(pedido["compra"], de_contagem=dela, de_fora=de_fora, perguntar=perguntar)
    return {"id": pedido["id"], "titulo": pedido["compra"]["titulo"], "pesquisa": p, "tempos": tempos, "uso": uso, "da_norma": objeto_regulado.exigencias(pedido["compra"])}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("--so", default="")
    a.add_argument("--em", type=Path, required=True)
    a.add_argument("--resumo", action="store_true")
    o = a.parse_args()
    o.em.mkdir(parents=True, exist_ok=True)
    ate = time.monotonic() + 112
    for pedido in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8")):
        arquivo = o.em / f"{pedido['id']}.json"
        if o.so and pedido["id"] not in o.so.split(","):
            continue
        if not arquivo.exists() and not o.resumo:
            feita = uma(o.pasta, pedido, o.em, ate)
            if not any("Pausa" in x for x in feita["pesquisa"]["faltou"]):       # sem tempo para o modelo nesta rodada: a seguinte usa os termos guardados
                arquivo.write_text(json.dumps(feita, ensure_ascii=False, indent=1), encoding="utf-8")
        if arquivo.exists():
            d = json.loads(arquivo.read_text(encoding="utf-8"))
            q = medidas_do_preco.perguntas(d["pesquisa"])
            print(d["id"], f"{len(d['pesquisa']['termos'])} termos, {d['tempos']}", d["pesquisa"]["faltou"] or "", "simples" if d["pesquisa"]["simples"] else "", "|", " / ".join(f"{x['pergunta']} [{x['sugestao'] or '-'}]" for x in q))
    if o.resumo:
        usos = [json.loads(f.read_text(encoding="utf-8"))["uso"] for f in sorted(o.em.glob("*.json"))]
        print({k: sum(u.get(k, 0) for u in usos) for k in ("entrada", "saida", "cache_lidos", "cache_escritos_5m")}, len(usos), modelo.HAIKU)


if __name__ == "__main__":
    main()
