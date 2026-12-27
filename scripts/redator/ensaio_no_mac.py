"""O ensaio do redator no Mac, pela assinatura, sem gastar a chave paga: escreve o estudo e o termo de cada pedido e guarda tudo em arquivo.

Entrada: PASTA/pedidos.json, uma lista de {"id", "grupo", "compra", "antigo": {"estudo_tecnico": caminho ou null, "termo_de_referencia": ...}}. O caminho é de um texto dentro
da PASTA. O preço do termo vem do caminho de verdade: --banco aponta a cópia do banco, e com_a_pesquisa faz a mesma busca e a mesma conta da pesquisa de preços. O preço
digitado no pedido ("no_termo") não vale mais: em 27/12/2026 ele pôs um valor no termo que o estudo não tinha. O que acontece: cada documento corre com o mesmo
contato/redator.py da nuvem, e só a chamada do modelo muda (scripts/redator/pela_assinatura.py). As respostas ficam em PASTA/respostas: a rodada cortada no meio
recomeça e só chama o que falta. Os pedidos correm ao mesmo tempo, e o termo espera o estudo dele.
Saída: PASTA/<id>_<tipo>.txt (o documento), PASTA/estado/<id>_<tipo>.json (partes, exigências, campos, o que foi corrigido, chamadas e custo) e a tabela do --resumo.
O tempo é o do botão: a reprise das respostas guardadas com 8 chamadas juntas, como na nuvem. O custo é o da chave paga, com o cache de 5 minutos.
Para medir uma troca de modelo com os mesmos pedidos: --troca redacao_escreve=claude-opus-5-5:low --em custo/escreve_low. Os documentos saem em PASTA/custo/escreve_low, e
scripts/redator/compara_versoes.py compara as duas versões às cegas.
Uso: python -m scripts.redator.ensaio_no_mac PASTA --so c1,c2 [--segundos 105] [--resumo]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from contato import busca_de_precos, modelo, pesquisa_de_precos, redator, valor_preliminar
from scripts.redator.pela_assinatura import Pausa, PelaAssinatura

TIPOS = ("estudo_tecnico", "termo_de_referencia")
ACELERA = 12.0


def custo_na_chave(chamadas: list[dict]) -> float:
    """O custo na chave paga, pela hora em que cada chamada saiu na reprise. A parte comum (o sistema) se grava uma vez no cache de 5 minutos, e só lê dele quem sai depois
    que a primeira chamada igual acabou. Quando todas saem juntas ninguém lê, e a parte comum entra cheia em cada uma, sem gravar."""
    total, grupos = 0.0, defaultdict(list)
    for c in sorted(chamadas, key=lambda c: c["de"]):
        grupos[c["modelo"], c["sistema"]].append(c)
    for (qual, _), delas in grupos.items():
        entrou = [sum(v for k, v in c["uso"].items() if k != "saida") for c in delas]
        comum = max(c["uso"]["cache_lidos"] for c in delas) or min([n for n in entrou if n] or [400]) - 400
        le = [any(o is not c and o["ate"] <= c["de"] for o in delas) for c in delas]
        for c, todos, leu in zip(delas, entrou, le):
            guarda = any(le) and not leu
            uso = modelo.Uso(entrada=todos if not any(le) else max(0, todos - comum), saida=c["uso"]["saida"], cache_lidos=comum if leu else 0,
                             cache_escritos_5m=comum if guarda else 0, cache_escritos_1h=0)
            c["custo"] = round(modelo.custo_usd(qual, uso), 5)
            total += c["custo"]
    return total


def com_a_pesquisa(con: Any, compra: dict, hoje: dt.date) -> dict:
    """A compra com o que a pesquisa de preços grava entre o estudo e o termo: a mesma busca e a mesma conta (contato/pesquisa_de_precos.py), sem ação nenhuma da pessoa."""
    itens = []
    for n, i in enumerate(compra["itens"], start=1):
        achados = busca_de_precos.achar(con, i.get("descricao") or i["texto"], i.get("unidade"), hoje, float(i["quantidade"]))
        item = {"id": n, "texto": i["texto"], "descricao": i.get("descricao"), "quantidade": Decimal(str(i["quantidade"])), "unidade": i.get("unidade")}
        x = pesquisa_de_precos._do_item(item, {"precos": pesquisa_de_precos._com_nomes(con, achados)}, [], hoje)
        itens.append({"item_id": None, "unitario": float(x["unitario"]) if x["unitario"] else None, "total": float(x["total"]) if x["total"] else None, "precos": x["valem"], "falta": x["falta"], "pesquisado_em": hoje.isoformat(), **x["faixa"]})
    return {**compra, "precos": {"total": round(sum(i["total"] for i in itens), 2) if all(i["total"] for i in itens) else None, "itens": itens}}


def redacao(pasta: Path, pedido: dict, tipo: str, escritor: PelaAssinatura, ate: float, juntas: int, em: Path, base: dict | None = None) -> tuple[redator.Redacao, dict, list]:
    """(a redação pronta para correr, o estado que ela vai enchendo, as chamadas). Com `base`, as partes dela que não se refazem já entram no estado."""
    estado: dict = {"partes": dict(base["partes"]) if base else {}}
    comeco = time.monotonic()
    chamadas: list[dict] = []
    trava = threading.Lock()
    antigo = (pedido.get("antigo") or {}).get(tipo)
    estudo = ((pasta if base else em) / f"{pedido['id']}_estudo_tecnico.txt").read_text(encoding="utf-8") if tipo == "termo_de_referencia" else None
    do_estudo = json.loads(((pasta if base else em) / "estado" / f"{pedido['id']}_estudo_tecnico.json").read_text(encoding="utf-8")) if estudo else {}
    outros = [(pasta / a).read_text(encoding="utf-8") for t, a in (pedido.get("antigo") or {}).items() if a and t != tipo]
    compra = {**pedido["compra"], **({"precos": pedido["precos"]} if pedido.get("precos") else {})} if tipo == "termo_de_referencia" else pedido["compra"]

    def gravar(parte: redator.Parte, exigencias: list) -> None:
        with trava:
            estado["partes"][str(parte.ordem)] = {"ordem": parte.ordem, "chave": parte.chave, "titulo": parte.titulo, "estado": parte.estado, "texto": parte.texto,
                                                  "quadros": parte.quadros, "avisos": parte.avisos, "exigencias": exigencias}

    class Anotado:
        def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
            de = time.monotonic() - comeco
            r = escritor.escrever(sistema, entrada, tarefa=tarefa)
            with trava:
                chamadas.append({"tarefa": tarefa, "modelo": (escritor.trocado or redator.modelo_da(tarefa))[0], "sistema": hash(sistema), "segundos": r.segundos, "de": de, "ate": time.monotonic() - comeco,
                                 "uso": {c: getattr(r.uso, c) for c in ("entrada", "saida", "cache_lidos", "cache_escritos_5m", "cache_escritos_1h")}})
            return r

        def aquecer(self, sistema: str, *, tarefa: str) -> None:       # na chave paga é um pedido sem resposta (max_tokens 0), que só grava o sistema no cache
            agora = time.monotonic() - comeco
            chamadas.append({"tarefa": "aquece", "modelo": redator.modelo_da(tarefa)[0], "sistema": hash(sistema), "segundos": 0.0, "de": agora, "ate": agora,
                             "uso": dict.fromkeys(("entrada", "saida", "cache_lidos", "cache_escritos_5m", "cache_escritos_1h"), 0)})
    r = redator.Redacao(tipo, compra, Anotado(), gravar, antigo=(pasta / antigo).read_text(encoding="utf-8") if antigo else "", estudo=estudo, ficha=do_estudo.get("ficha") or {}, antigos=outros, ao_mesmo_tempo=juntas,
                        resta=lambda: 600.0)          # a nuvem tem 15 minutos: quem corta a volta é a Pausa, e a leitura do fim nunca é pulada por falta de tempo
    return r, estado, chamadas


def em_texto(estado: dict) -> str:
    blocos = []
    for p in sorted(estado["partes"].values(), key=lambda p: p["ordem"]):
        blocos.append(f"{p['ordem']}. {p['titulo']}\n\n{p['texto']}")
        for q in p["quadros"]:
            blocos.append(f"{q['titulo']}\n" + "\n".join(" | ".join(l) for l in [q["cabeca"], *q["linhas"]]))
        if de := [f"  {a['trecho']}. {a['porque'].removeprefix('Ninguém informou: ')}" for a in p["avisos"] if a["porque"].startswith("Ninguém informou")]:       # a tela mostra ao lado do texto
            blocos.append("[Ao lado do texto, na tela: o valor que ninguém informou e de onde ele veio]\n" + "\n".join(de))
    return "\n\n".join(blocos) + "\n"


def documento(pasta: Path, pedido: dict, tipo: str, ate: float, em: Path, refaz: tuple[str, ...] = ()) -> str:
    base, prontas = None, None
    if refaz:         # só estas partes se escrevem de novo, e o resto vem da versão que está na PASTA
        base = json.loads((pasta / "estado" / f"{pedido['id']}_{tipo}.json").read_text(encoding="utf-8"))
        prontas = {int(o): p for o, p in base["partes"].items() if p["chave"] not in (redator.LEVES[tipo] if refaz == ("leves",) else refaz)}
    r, estado, chamadas = redacao(pasta, pedido, tipo, PelaAssinatura(ate, pasta / "respostas"), ate, 5, em, base)
    try:
        estado["resumo"] = r.escrever(prontas)
    except (Pausa, redator.ServicoForaDoAr) as erro:
        return f"parou ({type(erro).__name__} {str(erro)[:80]}), {sum(p['estado'] == 'pronta' for p in estado['partes'].values())} de {len(r.partes)} partes, {len(chamadas)} respostas"
    (em / "estado").mkdir(exist_ok=True)
    (em / f"{pedido['id']}_{tipo}.txt").write_text(em_texto(estado), encoding="utf-8")
    inicio = time.monotonic()
    de_novo, _, chamadas = redacao(pasta, pedido, tipo, PelaAssinatura(ate, pasta / "respostas", acelera=ACELERA), ate, 8, em, base)
    de_novo.escrever(prontas)
    estado["segundos"] = round((time.monotonic() - inicio) * ACELERA)
    estado |= {"custo": round(custo_na_chave(chamadas), 3), "chamadas": chamadas, "ficha": {k: v for k, v in r.ficha.items() if k != "em_aberto"}}
    (em / "estado" / f"{pedido['id']}_{tipo}.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    return "pronto"


def resumo(pasta: Path, pedidos: list[dict]) -> None:
    for p in pedidos:
        for tipo in TIPOS:
            c = pasta / "estado" / f"{p['id']}_{tipo}.json"
            if not c.exists():
                continue
            e = json.loads(c.read_text(encoding="utf-8"))
            r, avisos = e["resumo"], [a["porque"] for x in e["partes"].values() for a in x["avisos"]]
            print(f"{p['id']} {p['grupo'][:9]} {tipo[:6]}: {e['segundos']} s, US$ {e['custo']:.2f}, {len(e['chamadas'])} chamadas, {sum(len(x['texto'].split()) for x in e['partes'].values())} palavras, "
                  f"exigências {len(r['cumpridas'])} e sem lugar {[f['id'][-30:] for f in r['sem_lugar']]}, campos {r['faltas']}, fora da ficha {len(r.get('contradicoes') or [])}, reescritas {sum(a.startswith('O sistema reescreveu') for a in avisos)}, "
                  f"completadas {sum(a.startswith('O sistema completou') for a in avisos)}, tiradas {sum(a.startswith('O sistema tirou') for a in avisos)}, praxe {sum(a.startswith('Ninguém') for a in avisos)}")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("--segundos", type=int, default=105)
    a.add_argument("--so")
    a.add_argument("--resumo", action="store_true")
    a.add_argument("--troca", default="", help="tarefa=modelo:esforço, separadas por vírgula")
    a.add_argument("--em", default=".", help="pasta da saída, dentro da PASTA")
    a.add_argument("--refaz", default="", help="escreve de novo só estas partes (pela chave, ou leves), e o resto vem da versão da PASTA")
    a.add_argument("--tipos", default=",".join(TIPOS))
    a.add_argument("--banco", default="", help="a cópia do banco dos preços. Faz a pesquisa de verdade de cada pedido, grava em pedidos.json e acaba")
    a.add_argument("--hoje", type=dt.date.fromisoformat, default=dt.date.today(), help="o dia da pesquisa de preços")
    o = a.parse_args()
    pedidos = [p for p in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8")) if not o.so or p["id"] in o.so.split(",")]
    if o.banco:
        todos = json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8"))
        with psycopg.connect(o.banco, row_factory=dict_row) as con:
            con.read_only = True
            for p in (p for p in todos if p["id"] in {x["id"] for x in pedidos}):
                p["compra"]["preliminar"] = valor_preliminar.estimar(con, p["compra"], o.hoje)
                p["precos"] = com_a_pesquisa(con, p["compra"], o.hoje)["precos"]
                p.pop("no_termo", None)
                print(p["id"], "estudo", p["compra"]["preliminar"]["total"], "termo", p["precos"]["total"], [(i["unitario"], i["precos"], i.get("menor"), i.get("maior")) for i in p["precos"]["itens"]])
        (o.pasta / "pedidos.json").write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    ate = time.monotonic() + o.segundos
    for troca in filter(None, o.troca.split(",")):
        tarefa, _, qual = troca.partition("=")
        redator.DAS_TAREFAS[tarefa] = tuple(qual.split(":"))  # type: ignore[assignment]
    saida_em = o.pasta / o.em
    saida_em.mkdir(parents=True, exist_ok=True)

    def um(p: dict) -> None:
        for tipo in o.tipos.split(","):
            if not (saida_em / "estado" / f"{p['id']}_{tipo}.json").exists():
                saida = documento(o.pasta, p, tipo, ate, saida_em, tuple(filter(None, o.refaz.split(","))))
                print(p["id"], tipo, saida, flush=True)
                if saida != "pronto":
                    return
    if not o.resumo:
        with ThreadPoolExecutor(3) as quadra:
            list(quadra.map(um, pedidos))
    resumo(saida_em, pedidos)


if __name__ == "__main__":
    main()
