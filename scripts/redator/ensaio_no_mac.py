"""O ensaio do redator no Mac, pela assinatura, sem gastar a chave paga: escreve o estudo e o termo de cada pedido e guarda tudo em arquivo.

Entrada: PASTA/pedidos.json, uma lista de {"id", "grupo", "compra", "no_termo", "antigo": {"estudo_tecnico": caminho ou null, "termo_de_referencia": ...}}. O caminho é
de um texto dentro da PASTA, e "no_termo" é o que a compra ganha entre um documento e outro (os preços). O que acontece: cada documento corre com o mesmo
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
import json
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from contato import modelo, redator
from scripts.redator.pela_assinatura import Pausa, PelaAssinatura

TIPOS = ("estudo_tecnico", "termo_de_referencia")
ACELERA = 12.0


def custo_na_chave(chamadas: list[dict]) -> float:
    """O custo na chave paga: a parte comum das chamadas (o sistema) entra uma vez como gravação de cache de 5 minutos e depois como leitura, e a pergunta entra cheia."""
    total, grupos = 0.0, defaultdict(list)
    for c in chamadas:
        grupos[c["modelo"], c["sistema"]].append(c)
    for (qual, _), delas in grupos.items():
        comum = max(max(c["uso"]["cache_lidos"] for c in delas), min(sum(v for k, v in c["uso"].items() if k != "saida") for c in delas) - 400)
        for n, c in enumerate(delas):
            entrou = sum(v for k, v in c["uso"].items() if k != "saida")
            uso = modelo.Uso(entrada=max(0, entrou - comum), saida=c["uso"]["saida"], cache_lidos=comum if n else 0, cache_escritos_5m=0 if n else comum, cache_escritos_1h=0)
            total += modelo.custo_usd(qual, uso)
    return total


def redacao(pasta: Path, pedido: dict, tipo: str, escritor: PelaAssinatura, ate: float, juntas: int, em: Path) -> tuple[redator.Redacao, dict, list]:
    """(a redação pronta para correr, o estado que ela vai enchendo, as chamadas)."""
    estado: dict = {"partes": {}}
    chamadas: list[dict] = []
    trava = threading.Lock()
    antigo = (pedido.get("antigo") or {}).get(tipo)
    estudo = (em / f"{pedido['id']}_estudo_tecnico.txt").read_text(encoding="utf-8") if tipo == "termo_de_referencia" else None
    compra = {**pedido["compra"], **(pedido.get("no_termo") or {})} if tipo == "termo_de_referencia" else pedido["compra"]

    def gravar(parte: redator.Parte, exigencias: list) -> None:
        with trava:
            estado["partes"][str(parte.ordem)] = {"ordem": parte.ordem, "chave": parte.chave, "titulo": parte.titulo, "estado": parte.estado, "texto": parte.texto,
                                                  "quadros": parte.quadros, "avisos": parte.avisos, "exigencias": exigencias}

    class Anotado:
        def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
            r = escritor.escrever(sistema, entrada, tarefa=tarefa)
            with trava:
                chamadas.append({"tarefa": tarefa, "modelo": (escritor.trocado or redator.modelo_da(tarefa))[0], "sistema": hash(sistema), "segundos": r.segundos,
                                 "uso": {c: getattr(r.uso, c) for c in ("entrada", "saida", "cache_lidos", "cache_escritos_5m", "cache_escritos_1h")}})
            return r
    r = redator.Redacao(tipo, compra, Anotado(), gravar, antigo=(pasta / antigo).read_text(encoding="utf-8") if antigo else "", estudo=estudo, ao_mesmo_tempo=juntas,
                        resta=lambda: ate - time.monotonic())
    return r, estado, chamadas


def em_texto(estado: dict) -> str:
    blocos = []
    for p in sorted(estado["partes"].values(), key=lambda p: p["ordem"]):
        blocos.append(f"{p['ordem']}. {p['titulo']}\n\n{p['texto']}")
        for q in p["quadros"]:
            blocos.append(f"{q['titulo']}\n" + "\n".join(" | ".join(l) for l in [q["cabeca"], *q["linhas"]]))
    return "\n\n".join(blocos) + "\n"


def documento(pasta: Path, pedido: dict, tipo: str, ate: float, em: Path) -> str:
    r, estado, chamadas = redacao(pasta, pedido, tipo, PelaAssinatura(ate, pasta / "respostas"), ate, 5, em)
    try:
        estado["resumo"] = r.escrever()
    except (Pausa, redator.ServicoForaDoAr) as erro:
        return f"parou ({type(erro).__name__} {str(erro)[:80]}), {sum(p['estado'] == 'pronta' for p in estado['partes'].values())} de {len(r.partes)} partes, {len(chamadas)} respostas"
    estado |= {"chamadas": chamadas, "custo": round(custo_na_chave(chamadas), 3), "decisoes": r.decisoes}
    (em / "estado").mkdir(exist_ok=True)
    (em / f"{pedido['id']}_{tipo}.txt").write_text(em_texto(estado), encoding="utf-8")
    inicio = time.monotonic()
    redacao(pasta, pedido, tipo, PelaAssinatura(ate, pasta / "respostas", acelera=ACELERA), ate, 8, em)[0].escrever()
    estado["segundos"] = round((time.monotonic() - inicio) * ACELERA)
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
                  f"exigências {len(r['cumpridas'])} e sem lugar {[f['id'][-30:] for f in r['sem_lugar']]}, campos {r['faltas']}, reescritas {sum(a.startswith('O sistema reescreveu') for a in avisos)}, "
                  f"completadas {sum(a.startswith('O sistema completou') for a in avisos)}, tiradas {sum(a.startswith('O sistema tirou') for a in avisos)}, praxe {sum(a.startswith('Ninguém') for a in avisos)}")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("--segundos", type=int, default=105)
    a.add_argument("--so")
    a.add_argument("--resumo", action="store_true")
    a.add_argument("--troca", default="", help="tarefa=modelo:esforço, separadas por vírgula")
    a.add_argument("--em", default=".", help="pasta da saída, dentro da PASTA")
    o = a.parse_args()
    pedidos = [p for p in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8")) if not o.so or p["id"] in o.so.split(",")]
    ate = time.monotonic() + o.segundos
    for troca in filter(None, o.troca.split(",")):
        tarefa, _, qual = troca.partition("=")
        redator.DAS_TAREFAS[tarefa] = tuple(qual.split(":"))  # type: ignore[assignment]
    saida_em = o.pasta / o.em
    saida_em.mkdir(parents=True, exist_ok=True)

    def um(p: dict) -> None:
        for tipo in TIPOS:
            if not (saida_em / "estado" / f"{p['id']}_{tipo}.json").exists():
                saida = documento(o.pasta, p, tipo, ate, saida_em)
                print(p["id"], tipo, saida, flush=True)
                if saida != "pronto":
                    return
    if not o.resumo:
        with ThreadPoolExecutor(2) as quadra:
            list(quadra.map(um, pedidos))
    resumo(saida_em, pedidos)


if __name__ == "__main__":
    main()
