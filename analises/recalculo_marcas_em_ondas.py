#!/usr/bin/env python3
"""Recálculo das marcas de produto em cadeias paralelas, pela operação recalcular_marcas da função de migração (12/12/2026).

Por que existe: a PR 97 pôs 15 termos novos no catálogo (instancias/produtos.toml), e eles só valem nas publicações já
gravadas depois do recálculo (contato.marca.recalcular), que anda pela chave (fonte, chave_origem) de 2.000 em 2.000.
Uma cadeia só leva umas duas horas (2,22 milhões de publicações a uns 300 por segundo), e cada chamada da função tem
300 s. Este programa abre várias cadeias da chave ao mesmo tempo, e cada onda fica abaixo de três minutos. A conta tem
10 execuções simultâneas de função para tudo (o laço do Portal inclusive), então --pistas fica baixo.

Entrada: o arquivo de estado (JSON) com as cadeias. As fronteiras são os prefixos da chave_origem do Portal (o CNPJ do
órgão vem na frente): 004 a 009, depois 01 a 99, e uma cadeia para cada fonte que vem depois de pncp na ordem do banco
(lida pela consulta.ler da função contato-venda-banco). A contagem por OFFSET passou dos 10 s da consulta.ler em 12/12,
por isso a fronteira é um prefixo e não uma posição.
O que acontece:
1- cada cadeia guarda a chave em que parou (depois_de) e o começo da cadeia seguinte (ate). A cadeia termina quando a
   proxima que a função devolve chega ao começo da seguinte, comparando a fonte pela ordem do banco e os primeiros
   dígitos da chave (dígito tem a mesma ordem no Python e no banco). A última chamada passa um pouco da fronteira, e o
   recálculo repetido não duplica marca nenhuma. A última cadeia anda até a função dizer fim.
2- cada pista pega a próxima cadeia aberta (primeiro as já começadas) e chama a função carga-mapa-migracao com
   {"op": "recalcular_marcas", "depois_de": ..., "maximo": ...}, andando com a proxima.
3- a chamada que falha (TooManyRequests, por exemplo) espera 3 s e tenta de novo.
4- a onda para de abrir chamada nova em --para-em segundos e grava o estado.
Saída: uma linha JSON com publicações lidas, marcas gravadas e as cadeias abertas.

Uso: python analises/recalculo_marcas_em_ondas.py estado.json [--pistas 3] [--maximo 2000] [--para-em 120]

Um lote por vez (13/12/2026): a opção --pistas só aceita 1, e cada chamada espera a vez na trava de
contato/um_lote_por_vez.py, que vale também entre dois programas abertos no mesmo Mac. Em 12/12/2026 oito cadeias
ao mesmo tempo levaram o banco a 16 conexões e ao reinício das 14:56. O texto acima que fala de vários
trabalhadores, faixas paralelas ou pistas descreve a carga daquele dia, e hoje o programa anda uma chamada por vez.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contato import um_lote_por_vez  # noqa: E402

MIGRACAO = "carga-mapa-migracao"
BANCO = "contato-venda-banco"
PREFIXOS = [f"00{d}" for d in range(4, 10)] + [f"{n:02d}" for n in range(1, 100)]
FONTES = ("WITH RECURSIVE f AS (SELECT min(fonte) AS fonte FROM publicacao UNION ALL "
          "SELECT (SELECT min(p.fonte) FROM publicacao p WHERE p.fonte > f.fonte) FROM f WHERE f.fonte IS NOT NULL) "
          "SELECT fonte FROM f WHERE fonte IS NOT NULL")


def invocar(pasta: Path, perfil: str, funcao: str, evento: dict, tempo: int) -> dict:
    nome = threading.get_ident()
    carga, resposta = pasta / f"p_{nome}.json", pasta / f"r_{nome}.json"
    carga.write_text(json.dumps(evento), encoding="utf-8")
    with um_lote_por_vez.a_vez():  # um lote por vez no banco, neste programa e nos outros do mesmo Mac
        r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1",
                            "--function-name", funcao, "--cli-binary-format", "raw-in-base64-out",
                            "--cli-read-timeout", str(tempo), "--payload", f"file://{carga}", str(resposta)],
                           capture_output=True, text=True, timeout=tempo + 20, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"invoke: {r.stderr.strip()[:200]}")
    dados = json.loads(resposta.read_text(encoding="utf-8"))
    if dados.get("errorMessage") or dados.get("ok") is False:
        raise RuntimeError(f"{dados.get('erro') or dados.get('errorMessage')}"[:200])
    return dados["resultado"] if isinstance(dados.get("resultado"), dict) else dados


def montar(depois_de_inicial: list[str] | None, fontes: list[str]) -> list[dict]:
    """Cadeias na ordem do banco: a que já andou, os prefixos do Portal e uma por fonte depois de pncp."""
    inicios: list[list[str]] = [["pncp", p] for p in PREFIXOS]
    if "pncp" in fontes:
        inicios += [[f, ""] for f in fontes[fontes.index("pncp") + 1:]]
    cadeias = [{"inicio": None, "depois_de": depois_de_inicial, "ate": inicios[0], "fim": False, "publicacoes": 0}]
    for i, inicio in enumerate(inicios):
        cadeias.append({"inicio": inicio, "depois_de": inicio, "ate": inicios[i + 1] if i + 1 < len(inicios) else None,
                        "fim": False, "publicacoes": 0})
    return cadeias


def chegou(chave: list[str], ate: list[str] | None, fontes: list[str]) -> bool:
    """A chave já está no começo da cadeia seguinte ou depois dele, na ordem do banco?"""
    if ate is None:
        return False
    ordem = {f: i for i, f in enumerate(fontes)}
    fc, fa = ordem.get(chave[0], len(fontes)), ordem.get(ate[0], len(fontes))
    if chave[0] != ate[0]:
        return fc > fa
    if not ate[1]:
        return True
    cabeca = chave[1][:len(ate[1])]
    return cabeca.isdigit() and cabeca >= ate[1]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("estado")
    p.add_argument("--pistas", type=um_lote_por_vez.um_so, default=1)
    p.add_argument("--maximo", type=int, default=2000)
    p.add_argument("--para-em", type=float, default=120)
    p.add_argument("--perfil", default="agentes")
    args = p.parse_args(argv)
    inicio = time.monotonic()
    caminho = Path(args.estado)
    pasta = Path(tempfile.mkdtemp(prefix="recalculo_"))
    avisos: list[str] = []
    dados = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else None
    if isinstance(dados, dict):
        fontes, cadeias = dados["fontes"], dados["cadeias"]
    else:
        try:
            fontes = [str(linha[0]) for linha in invocar(pasta, args.perfil, BANCO,
                                                         {"op": "consulta.ler", "sql": FONTES}, 40)["linhas"]]
        except Exception as erro:  # noqa: BLE001 - sem a lista, a última cadeia anda até o fim da tabela
            avisos.append(f"fontes: {erro}"[:160])
            fontes = ["pncp"]
        anterior = dados[0]["depois_de"] if isinstance(dados, list) and dados else None
        cadeias = montar(anterior, fontes)
        avisos.append(f"fontes {fontes}, {len(cadeias)} cadeias")
    trava = threading.Lock()
    soma = {"chamadas": 0, "falhas": 0, "publicacoes": 0, "marcas": 0}
    erros: list[str] = []
    segundos: list[float] = []
    tomadas: set[int] = set()

    def proxima_cadeia() -> int | None:
        with trava:
            abertas = [i for i, c in enumerate(cadeias) if not c["fim"] and i not in tomadas]
            if not abertas:
                return None
            abertas.sort(key=lambda i: (cadeias[i]["publicacoes"] == 0, i))
            tomadas.add(abertas[0])
            return abertas[0]

    def pista() -> None:
        while time.monotonic() - inicio < args.para_em:
            i = proxima_cadeia()
            if i is None:
                return
            c = cadeias[i]
            while not c["fim"] and time.monotonic() - inicio < args.para_em:
                antes = time.monotonic()
                try:
                    r = invocar(pasta, args.perfil, MIGRACAO,
                                {"op": "recalcular_marcas", "depois_de": c["depois_de"], "maximo": args.maximo}, 300)
                except Exception as erro:  # noqa: BLE001 - espera e tenta de novo
                    with trava:
                        soma["chamadas"] += 1
                        soma["falhas"] += 1
                        if len(erros) < 8:
                            erros.append(str(erro)[:160])
                    time.sleep(3)
                    continue
                lidas = int(r.get("publicacoes", 0))
                with trava:
                    soma["chamadas"] += 1
                    soma["publicacoes"] += lidas
                    soma["marcas"] += int(r.get("marcas", 0))
                    segundos.append(time.monotonic() - antes)
                c["publicacoes"] += lidas
                proxima = r.get("proxima")
                if r.get("fim") or not proxima or chegou(proxima, c["ate"], fontes):
                    c["fim"] = True
                else:
                    c["depois_de"] = proxima
            with trava:
                tomadas.discard(i)

    grupo = [threading.Thread(target=pista, daemon=True) for _ in range(max(1, args.pistas))]
    for t in grupo:
        t.start()
    for t in grupo:
        t.join(timeout=max(1.0, args.para_em + 40 - (time.monotonic() - inicio)))
    caminho.write_text(json.dumps({"fontes": fontes, "cadeias": cadeias}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    gasto = time.monotonic() - inicio
    print(json.dumps({"segundos": round(gasto, 1), **soma,
                      "publicacoes_por_segundo": round(soma["publicacoes"] / gasto, 1) if gasto else 0,
                      "media_por_chamada_s": round(sum(segundos) / len(segundos), 1) if segundos else None,
                      "cadeias_fechadas": sum(1 for c in cadeias if c["fim"]), "cadeias": len(cadeias),
                      "publicacoes_no_estado": sum(c["publicacoes"] for c in cadeias),
                      "em_andamento": [c["depois_de"] for c in cadeias if not c["fim"] and c["publicacoes"]][:6],
                      "avisos": avisos, "erros": erros}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
