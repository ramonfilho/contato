"""O ensaio do redator no Mac, pela assinatura, sem gastar a chave paga: escreve o estudo e o termo de cada pedido e guarda tudo em arquivo.

Entrada: PASTA/pedidos.json, uma lista de {"id", "grupo", "compra", "antigo": {"estudo_tecnico": caminho ou null, "termo_de_referencia": ...}}. O caminho é de um
texto dentro da PASTA. O que acontece: cada documento corre com o mesmo contato/redator.py da nuvem, e só a chamada do modelo muda (o programa claude, sem
ferramenta, sem ajuste da pessoa e numa pasta vazia). As partes prontas ficam em PASTA/estado, e a rodada seguinte continua de onde a anterior parou.
Saída: PASTA/<id>_<tipo>.txt (o documento), PASTA/estado/<id>_<tipo>.json e, com --resumo, a tabela de tempo, custo e exigências.
Uso: python -m scripts.redator.ensaio_no_mac PASTA --segundos 165 [--so ID] [--resumo]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from contato import modelo, redator

TIPOS = ("estudo_tecnico", "termo_de_referencia")
VAGAS = threading.Semaphore(5)


class Pausa(Exception):
    """Acabou o tempo desta rodada. As partes prontas estão no disco."""


class PelaAssinatura:
    def __init__(self, ate: float):
        self.ate, self.vazia = ate, tempfile.mkdtemp()

    def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
        with VAGAS:
            resta = self.ate - time.monotonic()
            if resta < 40:
                raise Pausa
            inicio = time.monotonic()
            ambiente = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "ANTHROPIC_API_KEY"))}
            try:
                r = subprocess.run(["claude", "-p", "--model", redator.MODELO, "--effort", redator.ESFORCO, "--system-prompt", sistema, "--tools", "", "--setting-sources", "",
                                    "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json"],
                                   input=entrada, capture_output=True, text=True, timeout=resta, cwd=self.vazia, env=ambiente)
            except subprocess.TimeoutExpired:
                raise Pausa from None
        try:
            dados = json.loads(r.stdout)
        except ValueError:
            raise redator.ServicoForaDoAr(f"claude saiu com {r.returncode}: {(r.stderr or r.stdout)[-200:]}") from None
        if dados.get("is_error") or not dados.get("result"):
            raise redator.ServicoForaDoAr(str(dados.get("result"))[:200])
        u = dados.get("usage") or {}
        c = u.get("cache_creation") or {}
        uso = modelo.Uso(entrada=u.get("input_tokens", 0), saida=u.get("output_tokens", 0), cache_lidos=u.get("cache_read_input_tokens", 0),
                         cache_escritos_5m=c.get("ephemeral_5m_input_tokens", 0), cache_escritos_1h=c.get("ephemeral_1h_input_tokens", 0))
        return redator.Resposta(dados["result"], uso, time.monotonic() - inicio)


def documento(pasta: Path, pedido: dict, tipo: str, ate: float) -> str:
    caminho = pasta / "estado" / f"{pedido['id']}_{tipo}.json"
    caminho.parent.mkdir(exist_ok=True)
    estado = json.loads(caminho.read_text()) if caminho.exists() else {"partes": {}, "chamadas": [], "segundos": 0.0, "decisoes": {}, "resumo": None}
    if estado["resumo"]:
        return "pronto"
    ler = lambda c: (pasta / c).read_text(encoding="utf-8") if c else ""  # noqa: E731
    estudo = None
    if tipo == "termo_de_referencia":
        feito = pasta / f"{pedido['id']}_estudo_tecnico.txt"
        if not feito.exists():
            return "espera o estudo"
        estudo = feito.read_text(encoding="utf-8")
    inicio, trava = time.monotonic(), threading.Lock()

    def gravar(parte: redator.Parte, exigencias: list) -> None:
        with trava:
            estado["partes"][str(parte.ordem)] = {"ordem": parte.ordem, "chave": parte.chave, "titulo": parte.titulo, "estado": parte.estado, "texto": parte.texto,
                                                  "quadros": parte.quadros, "avisos": parte.avisos, "exigencias": exigencias}

    def anotar(tarefa: str, resposta: redator.Resposta | None, erro: str | None) -> None:
        estado["chamadas"].append({"tarefa": tarefa, "erro": erro, **({} if resposta is None else {
            "segundos": round(resposta.segundos, 1), "uso": vars(resposta.uso) if hasattr(resposta.uso, "__dict__") else {c: getattr(resposta.uso, c) for c in resposta.uso.__slots__},
            "custo": modelo.custo_usd(redator.MODELO, resposta.uso)})})
    r = redator.Redacao(tipo, pedido["compra"], PelaAssinatura(ate), gravar, antigo=ler((pedido.get("antigo") or {}).get(tipo)), estudo=estudo, ao_mesmo_tempo=5,
                        resta=lambda: ate - time.monotonic(), anotar=anotar)
    r.decisoes = estado["decisoes"]
    try:
        estado["resumo"] = r.escrever({int(o): p for o, p in estado["partes"].items()})
        saida = "pronto agora"
    except (Pausa, redator.ServicoForaDoAr) as erro:
        saida = f"parou ({type(erro).__name__}), {sum(p['estado'] == 'pronta' for p in estado['partes'].values())} de {len(r.partes)} partes"
    estado["decisoes"], estado["segundos"] = r.decisoes, estado["segundos"] + time.monotonic() - inicio
    caminho.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    if estado["resumo"]:
        blocos = []
        for p in sorted(estado["partes"].values(), key=lambda p: p["ordem"]):
            blocos.append(f"{p['ordem']}. {p['titulo']}\n\n{p['texto']}")
            for q in p["quadros"]:
                blocos.append(f"{q['titulo']}\n" + "\n".join(" | ".join(l) for l in [q["cabeca"], *q["linhas"]]))
        (pasta / f"{pedido['id']}_{tipo}.txt").write_text("\n\n".join(blocos) + "\n", encoding="utf-8")
    return saida


def resumo(pasta: Path, pedidos: list[dict]) -> None:
    for p in pedidos:
        for tipo in TIPOS:
            c = pasta / "estado" / f"{p['id']}_{tipo}.json"
            if not c.exists():
                continue
            e = json.loads(c.read_text())
            feitas = [x for x in e["chamadas"] if "custo" in x]
            r = e["resumo"]
            print(f"{p['id']} {p['grupo'][:9]} {tipo[:6]}: {'INTEIRO' if r else 'falta'} {e['segundos']:.0f}s custo US$ {sum(x['custo'] for x in feitas):.2f} chamadas {len(feitas)}"
                  + (f" palavras {sum(len(x['texto'].split()) for x in e['partes'].values())} exig {len(r['cumpridas'])} sem lugar {[f['id'][-32:] for f in r['sem_lugar']]} avisos {r['corrigidos']} faltas {r['faltas']}" if r else ""))


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("--segundos", type=int, default=165)
    a.add_argument("--so")
    a.add_argument("--resumo", action="store_true")
    o = a.parse_args()
    pedidos = [p for p in json.loads((o.pasta / "pedidos.json").read_text(encoding="utf-8")) if o.so in (None, p["id"])]
    ate = time.monotonic() + o.segundos
    for p in [] if o.resumo else pedidos:
        for tipo in TIPOS:
            if ate - time.monotonic() > 60:
                saida = documento(o.pasta, p, tipo, ate)
                if saida != "pronto":
                    print(p["id"], tipo, saida, flush=True)
    resumo(o.pasta, pedidos)


if __name__ == "__main__":
    main()
