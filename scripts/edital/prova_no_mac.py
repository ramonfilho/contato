"""A prova do edital no Mac: monta o edital e a minuta a partir do termo que a prefeitura publicou, e compara com o edital publicado, parte por parte.

Entrada: PASTA/compras.json, uma lista de {"id", "chave", "edital": [sequencial, ordem], "termo": [sequencial, ordem], "secretaria", "tipo", "itens"} e o banco (só leitura).
O que acontece: cada parágrafo do edital publicado é procurado no edital montado. Igual ou parecido (75% das letras) conta como coberto. Saída, por compra: PASTA/<id>_edital.txt,
PASTA/<id>_minuta.txt e PASTA/<id>_comparacao.txt (o que falta, o que sobra e o que diverge), e a tabela no terminal.
Uso: python -m scripts.edital.prova_no_mac PASTA --banco URL [--so cafe] [--sem-modelo] [--hoje 2026-12-28]
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import psycopg

from contato import edital, modelo
from contato.redator_conferencia import simples
from scripts.edital.paragrafos import LETRA, MARCA, paragrafos
from scripts.edital.termo_real import partes_do_termo
from scripts.redator.ensaio_no_mac import custo_na_chave
from scripts.redator.pela_assinatura import PelaAssinatura

COLCHETE = re.compile(r"^\[[^\]]*\]\s*-\s*")


def _chave(p: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", simples(LETRA.sub("", MARCA.sub("", p, count=1)))).strip()


def comparar(publicado: list[str], partes: list) -> dict:
    meus = [(p, t, _chave(t)) for p in partes for t in [*p.texto.split("\n\n"), *(" ".join(str(c) for c in linha) for q in p.quadros for linha in q["linhas"])] if _chave(t)]
    tudo, usados = " " + " ".join(k for _, _, k in meus) + " ", set()
    exatos = {k: n for n, (_, _, k) in enumerate(meus)}
    palavras_dos_meus = [set(k.split()) for _, _, k in meus]
    iguais, parecidos, faltam = [], [], []
    for p in publicado:
        k = _chave(p)
        if len(k) < 12 or re.search(r"(?i)verificacao/[0-9A-F]{4}-", p):
            continue
        if k in exatos or f" {k} " in tudo:
            iguais.append(p)
            if k in exatos:
                usados.add(exatos[k])
            continue
        palavras, melhor = set(k.split()), (0.0, -1)
        for n, (_, _, m) in enumerate(meus):
            q = palavras_dos_meus[n]
            if len(palavras.intersection(q)) >= 0.6 * min(len(palavras), len(q)) and 0.35 < len(m) / len(k) < 2.8:
                r = SequenceMatcher(None, k[:1200], m[:1200], autojunk=False).ratio()
                if r > melhor[0]:
                    melhor = (r, n)
        if melhor[0] >= 0.75:
            usados.add(melhor[1])
            parecidos.append((p, meus[melhor[1]][1], round(melhor[0], 2)))
        else:
            faltam.append(p)
    return {"iguais": iguais, "parecidos": parecidos, "faltam": faltam, "sobram": [(p.titulo, t) for n, (p, t, _) in enumerate(meus) if n not in usados]}


def numeros(t: str) -> set[str]:
    t = re.sub(r"(?i)\b(?:sub)?ite(?:m|ns)\s+[\d., e]+|assinado por .*?[0-9A-F]{4}(?:-[0-9A-F]{4}){3}|para verificar a validade .*?[0-9A-F]{4}(?:-[0-9A-F]{4}){3}|\([^)]*\)", " ", LETRA.sub("", MARCA.sub("", t, count=1)))
    return {re.sub(r"^0+(?=\d)", "", n).replace(".", "") for n in re.findall(r"\d[\d.,/]*\d|\d", t)}


class Anotado:
    """O modelo pela assinatura, com a conta de cada chamada."""

    def __init__(self, pasta: Path, chamadas: list[dict]):
        self.de, self.chamadas = PelaAssinatura(time.monotonic() + 110, pasta / "respostas"), chamadas

    def escrever(self, sistema: str, entrada: str, *, tarefa: str):
        de = time.monotonic()
        r = self.de.escrever(sistema, entrada, tarefa=tarefa)
        self.chamadas.append({"de": de, "ate": time.monotonic(), "modelo": modelo.HAIKU, "sistema": 1, "segundos": r.segundos,
                              "uso": {k: getattr(r.uso, k) for k in ("entrada", "saida", "cache_lidos", "cache_escritos_5m", "cache_escritos_1h")}})
        return r


def em_texto(partes: list) -> str:
    def quadro(q: dict) -> str:
        return f"\n\n[{q['titulo']}]\n" + "\n".join(" | ".join(str(x) for x in linha) for linha in [q["cabeca"], *q["linhas"]])
    return "\n\n".join(f"{p.ordem}. {p.titulo.upper()}\n\n{p.texto}" + "".join(quadro(q) for q in p.quadros) for p in partes)


def rodar(pasta: Path, nome: str, compra: dict, termo: list[dict], hoje: date, com_modelo: bool, ficha: dict | None = None) -> tuple[dict, dict, list[dict], float]:
    """(as partes por tipo, os resumos por tipo, as chamadas, os segundos do programa)."""
    docs, resumos, chamadas, gasto = {}, {}, [], 0.0
    for tipo in (edital.EDITAL, edital.MINUTA):
        inicio = time.perf_counter()
        r = edital.RedacaoDoEdital(tipo, {"setor_de_compras": ["Servidora Teste Um"], **compra}, Anotado(pasta, chamadas) if com_modelo else None, lambda p, e: None, termo=termo, hoje=hoje, guardada=ficha or {},
                                   outro=[p.dados() | {"quadros": p.quadros} for p in docs.get(edital.EDITAL, [])])
        resumos[tipo] = r.escrever()
        gasto += time.perf_counter() - inicio
        docs[tipo] = r.partes
        (pasta / f"{nome}_{'edital' if tipo == edital.EDITAL else 'minuta'}.txt").write_text(em_texto(r.partes), encoding="utf-8")
    return docs, resumos, chamadas, gasto


def resumo_em_linhas(resumos: dict, chamadas: list[dict], gasto: float) -> list[str]:
    e, m = resumos[edital.EDITAL], resumos[edital.MINUTA]
    return [f"Do texto padrão: {e['padrao']:.0%} do edital montado e {m['padrao']:.0%} da minuta. Exigências cumpridas: {len(e['cumpridas'])} no edital e {len(m['cumpridas'])} na minuta.",
            f"Chamadas ao modelo: {len(chamadas)}, com {sum(i['segundos'] for i in chamadas):.0f} segundos e US$ {custo_na_chave(chamadas) if chamadas else 0:.3f}. O programa levou {gasto:.1f} segundos com a leitura guardada.",
            f"Campos a preencher: {sorted(set(e['campos'] + m['campos']))}", f"Trocado por campo na conferência: {e['corrigidos'] + m['corrigidos']}", f"Termo, edital e minuta divergem em: {m['divergem'] or e['divergem']}",
            f"Exigência sem lugar: {[i['id'] for i in e['sem_lugar'] + m['sem_lugar']]}",
            *(f"REPROVADO: {q['titulo']}, parágrafo {q['paragrafo']}, {q['porque']}: {q['trecho'][:120]}" for q in e["quebras"] + m["quebras"])]


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("pasta", type=Path)
    a.add_argument("--banco", required=True)
    a.add_argument("--so")
    a.add_argument("--sem-modelo", action="store_true")
    a.add_argument("--hoje", default="2026-12-28")
    o = a.parse_args()
    with psycopg.connect(o.banco, options="-c default_transaction_read_only=on") as con:
        for c in json.loads((o.pasta / "compras.json").read_text(encoding="utf-8")):
            if o.so and c["id"] not in o.so.split(","):
                continue

            def parte(sequencial: int, ordem: int, chave: str = c["chave"]) -> str:
                return con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = %s AND sequencial_documento = %s AND ordem = %s", (chave, sequencial, ordem)).fetchone()[0]
            objeto, valor = con.execute("SELECT objeto, valor_estimado FROM compra_publicada_do_orgao WHERE chave_origem = %s", (c["chave"],)).fetchone()
            titulo = c.get("titulo") or COLCHETE.sub("", objeto)
            itens = c.get("itens") or [{"texto": titulo[:200], "quantidade": 1, "unidade": "unidade", "total": c.get("valor") or valor or None}]
            compra = {"titulo": titulo, "secretaria_nome": c["secretaria"], "itens": [{**i, "id": n, "tipo": c.get("tipo")} for n, i in enumerate(itens, 1)],
                      "precos": {"total": c.get("valor") or sum(i.get("total") or 0 for i in itens) or None, "itens": [{"item_id": n, "unitario": i.get("unitario"), "total": i.get("total")} for n, i in enumerate(itens, 1)]}}
            docs, resumos, chamadas, gasto = rodar(o.pasta, c["id"], compra, partes_do_termo(parte(*c["termo"])), date.fromisoformat(o.hoje), not o.sem_modelo)
            x = comparar(paragrafos(parte(*c["edital"])), docs[edital.EDITAL])
            letras = {k: sum(len(i if isinstance(i, str) else i[0]) for i in v) for k, v in x.items() if k != "sobram"}
            total = sum(letras.values())
            diferentes = [(p, m) for p, m, _ in x["parecidos"] if numeros(p) - numeros(m)]
            linhas = [f"{c['id']}: {titulo[:150]}", f"Letras do edital publicado: {total}. Iguais {letras['iguais'] / total:.0%}, parecidas {letras['parecidos'] / total:.0%}, sem par {letras['faltam'] / total:.0%}.",
                      *resumo_em_linhas(resumos, chamadas, gasto), f"Parágrafos com número diferente: {len(diferentes)}. Sem par no montado: {len(x['faltam'])}. A mais no montado: {len(x['sobram'])}."]
            (o.pasta / f"{c['id']}_comparacao.txt").write_text(
                "\n".join(linhas) + "\n\nNÚMERO DIFERENTE (o publicado, e embaixo o montado)\n" + "\n".join(f"- {p[:400]}\n  {q[:400]}" for p, q in diferentes)
                + "\n\nFALTA NO MONTADO\n" + "\n".join(f"- {t[:500]}" for t in x["faltam"]) + "\n\nSOBRA NO MONTADO\n" + "\n".join(f"- [{s}] {t[:300]}" for s, t in x["sobram"]), encoding="utf-8")
            print("\n".join(linhas), "\n")


if __name__ == "__main__":
    main()
