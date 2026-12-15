#!/usr/bin/env python3
"""Comparação em ondas dos contratos do Tribunal de Contas de Minas com os do Portal, em faixas paralelas (12/12/2026).

Por que existe: o caminho do repositório (python -m contato.tce_mg comparar) anda numa fila só, de 500 em 500, e os
610.383 contratos da primeira carga pedem umas 1.221 chamadas em sequência. Este programa chama a mesma operação
(desde 15/12/2026 contratos.comparar_entre_fontes da função contato-venda-banco, com o perfil agentes) em várias faixas
da chave ao mesmo tempo, e cada onda fica abaixo de três minutos. A conta tem 10 execuções simultâneas de função para
tudo (o laço do Portal inclusive): com 16 chamadas ao mesmo tempo, 124 de 380 voltaram com TooManyRequests em
12/12, então --simultaneas segura quantas chamadas saem juntas.

Entrada: o arquivo de estado (JSON) com as faixas, criado na primeira onda a partir de --faixas "de:ate" (a chave é o
número sequencial do contrato no Tribunal, com 7 dígitos, então a ordem do texto é a ordem do número), o tempo da onda
e o tamanho da fatia.
O que acontece:
1- cada faixa guarda a chave em que parou (depois_de) e a última chave dela (ate).
2- um trabalhador por faixa chama a operação com depois_de e limite, e anda com a proxima que ela devolve. A faixa
   termina quando a proxima passa da última chave dela ou volta vazia (não há mais contrato sem comparação depois).
   A operação só pega contrato ainda não comparado, então a fatia que passa um pouco da faixa não refaz nada.
3- a chamada que estoura o limite de 15 s da função tenta de novo com metade do limite, até 100. A que volta com
   TooManyRequests espera 3 s e tenta de novo com o mesmo limite.
4- a onda para de abrir chamada nova em --para-em segundos e grava o estado. --limite, numa onda que já tem estado,
   devolve todas as faixas abertas a esse limite.
Saída: uma linha JSON com as contagens da onda (a contagem final sai do banco, pela consulta.ler).

Uso: python analises/tce_mg_comparacao_em_ondas.py estado.json [--faixas 2454265:2799693 ...] [--para-em 140]
     [--simultaneas 5] [--limite 300]

Um lote por vez (13/12/2026): a opção --simultaneas só aceita 1, e cada chamada espera a vez na trava de
contato/um_lote_por_vez.py, que vale também entre dois programas abertos no mesmo Mac. Em 12/12/2026 oito cadeias
ao mesmo tempo levaram o banco a 16 conexões e ao reinício das 14:56. O texto acima que fala de vários
trabalhadores, faixas paralelas ou pistas descreve a carga daquele dia, e hoje o programa anda uma chamada por vez.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tce_mg_carga_em_ondas import Funcao  # noqa: E402

from contato import contrato_entre_fontes, tce_mg, um_lote_por_vez  # noqa: E402

MENOR_LIMITE = 100


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("estado")
    p.add_argument("--faixas", nargs="*", default=None)
    p.add_argument("--limite", type=int, default=None)
    p.add_argument("--simultaneas", type=um_lote_por_vez.um_so, default=1)
    p.add_argument("--para-em", type=float, default=140)
    p.add_argument("--perfil", default=tce_mg.PERFIL)
    p.add_argument("--regiao", default=tce_mg.REGIAO)
    p.add_argument("--funcao", default=tce_mg.FUNCAO)
    args = p.parse_args(argv)
    inicio = time.monotonic()
    caminho = Path(args.estado)
    if caminho.exists():
        faixas = json.loads(caminho.read_text(encoding="utf-8"))
        for faixa in faixas:
            if args.limite and not faixa["fim"]:
                faixa["limite"] = args.limite
    else:
        faixas = []
        for texto in args.faixas or []:
            de, ate = texto.split(":")
            faixas.append({"depois_de": str(int(de) - 1).zfill(len(de)), "ate": ate, "fim": False,
                           "limite": args.limite or tce_mg.MAXIMO_DA_COMPARACAO})
    funcao = Funcao(args.perfil, args.regiao, args.funcao)
    trava = threading.Lock()
    vaga = threading.Semaphore(max(1, args.simultaneas))
    soma = {"chamadas": 0, "falhas": 0, "comparadas": 0, **{r: 0 for r in contrato_entre_fontes.RESULTADOS},
            **{r: 0 for r in contrato_entre_fontes.REGRAS}}
    erros: list[str] = []
    segundos: list[float] = []

    def andar(faixa: dict) -> None:
        while not faixa["fim"] and time.monotonic() - inicio < args.para_em:
            with vaga:
                if time.monotonic() - inicio >= args.para_em:
                    return
                antes = time.monotonic()
                try:
                    # Desde 15/12/2026 a operação é a da peça única (contato/comparacao_entre_fontes.py), chamada
                    # com o par do Tribunal e do Portal e com o resto do arquivo, pela posição de cada faixa.
                    r = funcao.pedir(tce_mg.OPERACAO_DA_COMPARACAO,
                                     {"fonte": tce_mg.FONTE, "outra_fonte": tce_mg.FONTE_DO_PORTAL,
                                      "so_suspeitos": False, "depois_de": faixa["depois_de"],
                                      "limite": faixa["limite"]})
                except Exception as erro:  # noqa: BLE001 - tenta de novo, com metade do limite se foi o tempo
                    with trava:
                        soma["chamadas"] += 1
                        soma["falhas"] += 1
                        if len(erros) < 10:
                            erros.append(str(erro)[:160])
                    if "TooManyRequests" not in str(erro) and "Rate Exceeded" not in str(erro):
                        faixa["limite"] = max(MENOR_LIMITE, faixa["limite"] // 2)
                    time.sleep(3)
                    continue
            time.sleep(0.3)  # dá a vez às faixas que esperam, para todas andarem por igual
            with trava:
                soma["chamadas"] += 1
                segundos.append(time.monotonic() - antes)
                for chave in ("comparadas", *contrato_entre_fontes.RESULTADOS, *contrato_entre_fontes.REGRAS):
                    soma[chave] += int(r.get(chave, 0))
            proxima = r.get("proxima")
            if not proxima or proxima >= faixa["ate"]:
                faixa["fim"] = True
            else:
                faixa["depois_de"] = proxima

    grupo = [threading.Thread(target=andar, args=(f,), daemon=True) for f in faixas if not f["fim"]]
    for t in grupo:
        t.start()
    for t in grupo:
        t.join(timeout=max(1.0, args.para_em + 30 - (time.monotonic() - inicio)))
    caminho.write_text(json.dumps(faixas, ensure_ascii=False, indent=1), encoding="utf-8")
    media = round(sum(segundos) / len(segundos), 2) if segundos else None
    print(json.dumps({"segundos": round(time.monotonic() - inicio, 1), **soma, "media_por_chamada_s": media,
                      "faixas_abertas": sum(1 for f in faixas if not f["fim"]),
                      "paradas_em": [f["depois_de"] for f in faixas if not f["fim"]], "erros": erros},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
