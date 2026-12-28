"""A pesquisa do objeto rodada de verdade no Mac: o índice do dia numa pasta, os bancos do Mac e o modelo pela assinatura.

Entrada: PASTA/pedidos.json (o formato de scripts/redator/ensaio_no_mac.py) e --so com os ids. INDICE_DE_FORA é a pasta do índice (contato/indice_de_fora.py), BANCO_DOS_PRECOS e
BANCO_DAS_COMPRAS são os endereços dos bancos. Com COM_PORTAL=1, a compra que ficou com pergunta sem sugestão abre até cinco termos no portal, um pedido por vez.
O que acontece: cada compra ganha PASTA/<--em>/<id>.json, com a pesquisa, o tempo de cada passo e os tokens. Compra já feita não roda de novo.
Saída: uma linha por compra. --resumo soma o custo na chave paga e lista as perguntas.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from contato import entrega_do_edital_de_fora as entrega
from contato import indice_de_fora, medidas_do_preco, modelo, objeto_regulado
from contato import pesquisa_do_objeto as pesquisa
from contato import valores_do_objeto as valores
from contato.redator import _de_contagem
from scripts.redator.pela_assinatura import PelaAssinatura


@lru_cache(maxsize=1)
def indice() -> indice_de_fora.Indice:
    return indice_de_fora.Aberto(indice_de_fora.FonteEmPasta(Path(os.environ["INDICE_DE_FORA"]))).indice()


def do_indice(texto: str) -> list[dict]:
    return indice_de_fora.buscar(indice(), objeto=texto[:400], limite=valores.POR_GRUPO, registro="compra", compra_pelo_contrato=True)["compras"]


def termo(chave: str, objeto: str) -> str | None:
    r = entrega.texto(chave, "termo_de_referencia", objeto or None)
    if r["situacao"] in entrega.PASSAGEIRAS:
        raise ConnectionError(r["situacao"])
    return r.get("texto") if len(r.get("texto") or "") > 3_000 else None


def uma(pasta: Path, pedido: dict, em: Path, ate: float) -> dict:
    velhos = [(pasta / a).read_text(encoding="utf-8") for a in dict.fromkeys((pedido.get("antigo") or {}).values()) if a]
    compra, inteiro = pedido["compra"], "\n".join(velhos)
    dela = [pesquisa.Termo("Município de Contagem" if _de_contagem(inteiro) else "órgão da compra que serviu de modelo", inteiro, contagem=_de_contagem(inteiro))] if velhos else []
    tempos: dict[str, list[float]] = {"fontes": [], "modelo": []}
    usos: list[dict] = []
    escritor = PelaAssinatura(ate, em / "respostas")
    if banco := os.environ.get("BANCO_DAS_COMPRAS"):
        inicio = time.monotonic()
        with psycopg.connect(banco) as con:
            dela += pesquisa.do_banco(con, compra)
        tempos["contagem"] = [round(time.monotonic() - inicio, 2)]

    def do_que_temos(textos: Sequence[str]) -> list[valores.Linha]:
        inicio, saem = time.monotonic(), valores.do_indice(do_indice, textos)
        with psycopg.connect(os.environ["BANCO_DOS_PRECOS"], row_factory=dict_row) as con:
            saem += valores.dos_precos(con, textos, dt.date.today())
        tempos["fontes"].append(round(time.monotonic() - inicio, 2))
        return saem

    def perguntar(sistema: str, entrada: str) -> str:
        r = escritor.escrever(sistema, entrada, tarefa="redacao_pesquisa")
        tempos["modelo"].append(r.segundos)
        usos.append({c: getattr(r.uso, c) for c in r.uso.__dataclass_fields__})
        return r.texto
    p = pesquisa.pesquisar(compra, de_contagem=dela, do_que_temos=do_que_temos, perguntar=perguntar)
    na_tela = {k: list(v) for k, v in tempos.items()}
    if os.environ.get("COM_PORTAL") and pesquisa.falta_sugestao(p):
        inicio = time.monotonic()
        p = pesquisa.completar(p, compra, compras=[{**c, "chave": (c.get("baixar") or {}).get("compra", {}).get("chave")} for c in do_indice(pesquisa.textos_da_busca(compra)[0])],
                               texto=termo, perguntar=perguntar, do_que_temos=do_que_temos)
        na_tela["portal"] = [round(time.monotonic() - inicio, 1)]
    return {"id": pedido["id"], "titulo": compra["titulo"], "pesquisa": p, "tempos": na_tela, "uso": {k: sum(u[k] or 0 for u in usos) for k in (usos[0] if usos else {})}, "da_norma": objeto_regulado.exigencias(compra)}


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
