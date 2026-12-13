#!/usr/bin/env python3
"""Carga em ondas dos contratos do Tribunal de Contas de Minas, com vários trabalhadores e nova tentativa (12/12/2026).

Por que existe: a primeira carga de 12/12/2026 (2.910 das 4.265 cidades-ano) rodou por um programa que ficou só no
scratchpad, e o caminho do repositório (python -m contato.tce_mg carregar) manda uma chamada por vez, perto de uma
hora para as 1.355 cidades-ano que faltavam. Este programa faz a mesma gravação, pelas mesmas funções de
contato/tce_mg.py, com vários trabalhadores em paralelo e um tempo de onda que fica abaixo de três minutos.

Entrada: a pasta do download (dt=AAAA-MM-DD, com o manifesto.json), os anos, o número de trabalhadores e o tempo da
onda. Chama a função contato-venda-banco com o perfil agentes da AWS, que só chama a função.
O que acontece:
1- lê, pela operação consulta.ler da função do banco, as cidades-ano já fechadas na tabela
   progresso_da_leitura_por_data_e_fonte (fonte tce_mg, lista contrato/<ano>, pedaço = IBGE), e tira essas da fila.
2- monta as linhas de cada cidade-ano pendente com ler_orgaos e ler_contratos de contato/tce_mg.py, em fatias de LOTE.
3- cada trabalhador pega uma cidade-ano e manda as fatias em ordem pela operação contratos_do_tribunal.gravar, com a
   cidade fechada na última fatia, como o carregar do repositório. A fatia que falha (o limite de 15 s da função, por
   exemplo) tenta de novo depois de uma espera, e na segunda falha é dividida ao meio, até 25 linhas.
4- a onda para de pegar cidade nova em --novas-ate segundos e interrompe a cidade em andamento em --para-em segundos.
   A cidade interrompida não é fechada e volta na onda seguinte, e a gravação de novo não duplica (a chave é o número
   sequencial do contrato no Tribunal).
Saída: uma linha JSON com o que a onda fez e quantas cidades-ano ainda faltam.

Uso: python analises/tce_mg_carga_em_ondas.py ~/sistemas/venda/tce_mg/dt=2026-12-11 --anos 2023 2022
         [--trabalhadores 1] [--novas-ate 115] [--para-em 140] [--perfil agentes] [--so-contar]

Um lote por vez (13/12/2026): a opção --trabalhadores só aceita 1, e cada chamada espera a vez na trava de
contato/um_lote_por_vez.py, que vale também entre dois programas abertos no mesmo Mac. Em 12/12/2026 oito cadeias
ao mesmo tempo levaram o banco a 16 conexões e ao reinício das 14:56. O texto acima que fala de vários
trabalhadores, faixas paralelas ou pistas descreve a carga daquele dia, e hoje o programa anda uma chamada por vez.
"""
from __future__ import annotations

import argparse
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contato import tce_mg, um_lote_por_vez  # noqa: E402

MENOR_FATIA = 25


class Funcao:
    """Chama a função do banco pelo aws lambda invoke, com arquivos próprios para cada trabalhador."""

    def __init__(self, perfil: str, regiao: str, funcao: str):
        self.perfil, self.regiao, self.funcao = perfil, regiao, funcao
        self.pasta = Path(tempfile.mkdtemp(prefix="tce_mg_ondas_"))
        self.local = threading.local()

    def pedir(self, op: str, argumentos: dict) -> dict:
        if not hasattr(self.local, "n"):
            self.local.n = threading.get_ident()
        carga = self.pasta / f"pedido_{self.local.n}.json"
        resposta = self.pasta / f"resposta_{self.local.n}.json"
        carga.write_text(json.dumps({"op": op, **argumentos}, ensure_ascii=False), encoding="utf-8")
        with um_lote_por_vez.a_vez():  # um lote por vez no banco, neste programa e nos outros do mesmo Mac
            r = subprocess.run(["aws", "lambda", "invoke", "--profile", self.perfil, "--region", self.regiao,
                                "--function-name", self.funcao, "--cli-binary-format", "raw-in-base64-out",
                                "--cli-read-timeout", "40", "--payload", f"file://{carga}", str(resposta)],
                               capture_output=True, text=True, timeout=60, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"invoke: {r.stderr.strip()[:200]}")
        dados = json.loads(resposta.read_text(encoding="utf-8"))
        if not dados.get("ok"):
            raise RuntimeError(f"{dados.get('tipo') or dados.get('errorType')}: "
                               f"{str(dados.get('erro') or dados.get('errorMessage'))[:200]}")
        return dados["resultado"]


def fechadas(funcao: Funcao, anos: list[int]) -> dict[int, set[str]]:
    """As cidades-ano já fechadas, por ano, numa linha por ano (o limite da consulta livre é 500 linhas)."""
    listas = ", ".join(f"'contrato/{ano}'" for ano in anos)
    sql = ("SELECT lista, string_agg(pedaco, ',') AS ibges FROM progresso_da_leitura_por_data_e_fonte "
           f"WHERE fonte = 'tce_mg' AND lista IN ({listas}) GROUP BY lista")
    resultado = funcao.pedir("consulta.ler", {"sql": sql})
    saida: dict[int, set[str]] = {ano: set() for ano in anos}
    for lista, ibges in resultado["linhas"]:
        saida[int(lista.split("/")[1])] = set((ibges or "").split(",")) - {""}
    return saida


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("origem")
    p.add_argument("--anos", type=int, nargs="+", required=True)
    p.add_argument("--trabalhadores", type=um_lote_por_vez.um_so, default=1)
    p.add_argument("--novas-ate", type=float, default=115)
    p.add_argument("--para-em", type=float, default=140)
    p.add_argument("--perfil", default=tce_mg.PERFIL)
    p.add_argument("--regiao", default=tce_mg.REGIAO)
    p.add_argument("--funcao", default=tce_mg.FUNCAO)
    p.add_argument("--so-contar", action="store_true", help="só diz quantas cidades-ano faltam, sem gravar")
    args = p.parse_args(argv)
    inicio = time.monotonic()
    funcao = Funcao(args.perfil, args.regiao, args.funcao)

    manifesto = tce_mg.ler_manifesto(args.origem)
    dia = tce_mg.data_do_arquivo(args.origem)
    pacotes = {(a["categoria"], int(a["ano"])): a["nome"] for a in manifesto.get("arquivos", [])
               if a.get("categoria") in ("contrato", "orgao")}
    origem = Path(args.origem).expanduser()
    ja = fechadas(funcao, args.anos)
    pendentes: dict[int, list[str]] = {}
    for ano in args.anos:
        todas = [ibge for a, ibge, _ in tce_mg.membros(origem / pacotes[("contrato", ano)]) if a == ano]
        pendentes[ano] = [ibge for ibge in todas if ibge not in ja[ano]]
    falta_antes = {ano: len(v) for ano, v in pendentes.items()}
    if args.so_contar:
        print(json.dumps({"faltam": falta_antes, "fechadas": {a: len(v) for a, v in ja.items()}}))
        return 0

    anos_orgao = sorted(a for c, a in pacotes if c == "orgao")
    orgaos_por_ano = {a: tce_mg.ler_orgaos(origem / pacotes[("orgao", a)]) for a in anos_orgao}
    fila: queue.Queue = queue.Queue(maxsize=args.trabalhadores * 2)
    trava = threading.Lock()
    conta = {"cidades_fechadas": 0, "linhas": 0, "chamadas": 0, "falhas": 0, "divisoes": 0, "interrompidas": 0,
             "com_cnpj_do_orgao": 0}
    erros: list[str] = []
    cidades_com_falha: list[str] = []

    def passou(limite: float) -> bool:
        return time.monotonic() - inicio > limite

    def enviar(fatia: list, fechar: dict | None) -> None:
        for tentativa in (1, 2):
            if passou(args.para_em):
                raise TimeoutError("fim da onda")
            argumentos = {"contratos": fatia}
            if fechar:
                argumentos["cidades_fechadas"] = [fechar]
            try:
                r = funcao.pedir("contratos_do_tribunal.gravar", argumentos)
                with trava:
                    conta["chamadas"] += 1
                    conta["linhas"] += int(r.get("gravadas", 0))
                    conta["com_cnpj_do_orgao"] += int(r.get("com_cnpj_do_orgao", 0))
                return
            except TimeoutError:
                raise
            except Exception as erro:  # noqa: BLE001 - a fatia tenta de novo ou se divide
                with trava:
                    conta["chamadas"] += 1
                    conta["falhas"] += 1
                    if len(erros) < 12:
                        erros.append(str(erro)[:160])
                time.sleep(1.5 * tentativa)
        if len(fatia) <= MENOR_FATIA:
            raise RuntimeError("fatia pequena falhou duas vezes")
        meio = len(fatia) // 2
        with trava:
            conta["divisoes"] += 1
        enviar(fatia[:meio], None)
        enviar(fatia[meio:], fechar)

    def trabalhador() -> None:
        while True:
            try:
                item = fila.get(timeout=1)
            except queue.Empty:
                if passou(args.novas_ate) or alimentado.is_set():
                    return
                continue
            if item is None:
                return
            if passou(args.novas_ate):
                continue
            ibge, ano, linhas, no_csv = item
            fechar = {"codigo_ibge_da_cidade": ibge, "ano_do_exercicio": ano, "data_do_arquivo": dia,
                      "total_fonte": no_csv}
            fatias = [linhas[i:i + tce_mg.LOTE] for i in range(0, len(linhas), tce_mg.LOTE)] or [[]]
            try:
                for numero, fatia in enumerate(fatias, start=1):
                    enviar(fatia, fechar if numero == len(fatias) else None)
                with trava:
                    conta["cidades_fechadas"] += 1
            except TimeoutError:
                with trava:
                    conta["interrompidas"] += 1
            except Exception:  # noqa: BLE001 - a cidade volta na onda seguinte
                with trava:
                    cidades_com_falha.append(f"{ano}/{ibge}")

    alimentado = threading.Event()
    grupo = [threading.Thread(target=trabalhador, daemon=True) for _ in range(args.trabalhadores)]
    for t in grupo:
        t.start()
    for ano in args.anos:
        if passou(args.novas_ate) or not pendentes[ano]:
            continue
        orgaos = orgaos_por_ano.get(ano) or (orgaos_por_ano[max(orgaos_por_ano)] if orgaos_por_ano else {})
        for ibge, ano_do_membro, linhas, no_csv in tce_mg.ler_contratos(origem / pacotes[("contrato", ano)], dia,
                                                                          orgaos, pendentes[ano]):
            colocado = False
            while not colocado and not passou(args.novas_ate):
                try:
                    fila.put((ibge, ano_do_membro, linhas, no_csv), timeout=1)
                    colocado = True
                except queue.Full:
                    pass
            if passou(args.novas_ate):
                break
    alimentado.set()
    for _ in grupo:
        try:
            fila.put_nowait(None)
        except queue.Full:
            pass
    for t in grupo:
        t.join(timeout=max(1.0, args.para_em + 25 - (time.monotonic() - inicio)))
    gasto = time.monotonic() - inicio
    depois = fechadas(funcao, args.anos)
    falta = {ano: len([i for i in pendentes[ano] if i not in depois[ano]]) for ano in args.anos}
    print(json.dumps({"segundos": round(gasto, 1), "trabalhadores": args.trabalhadores, **conta,
                      "linhas_por_segundo": round(conta["linhas"] / gasto, 1) if gasto else 0,
                      "faltavam": falta_antes, "faltam": falta, "cidades_com_falha": cidades_com_falha[:20],
                      "erros": erros}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
