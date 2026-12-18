#!/usr/bin/env python3
"""A carga única da ligação do plano anual (item 9 do sistema 1, 18/12/2026), preparada no Mac e enviada em partes.

Comandos:
  preparar  --carga carga.json --id-pca ID [--extra extras.json] [--retirar retirar.json] --saida arquivo.json
            Converte a leitura ({item: [[[tipo, chave, fonte], grau, nota, origem], ...]}) no arquivo da carga, uma entrada por (linha, alvo),
            sem repetir. O arquivo fica FORA do repositório. extras.json traz as entradas que a leitura corrigida acrescenta, no mesmo formato da leitura,
            e retirar.json uma lista de [item, tipo, chave, fonte] que a conferência mostrou errada.
  aplicar   --arquivo arquivo.json --cnpj CNPJ (--local URL | --nuvem)
            Envia o arquivo em partes de 300 entradas. Cada parte é conferida de novo contra o banco (secretaria e valor), então "certa" só sai quando
            fecha. Depois da última parte, aposenta (vigente = falso) a ligação de carga que o arquivo não traz mais. Repetir muda 0 linhas.
  textos    --pasta DIR (--local URL | --nuvem)
            Envia os editais já lidos em texto (nome 18715508000131-1-000019_2026__1.txt), em partes pequenas, e só as citações ficam no banco. Repetir
            com a mesma pasta muda 0 linhas. Quando chegam textos novos, rode de novo e depois `ligar`.
  ligar     --cnpj CNPJ (--local URL | --nuvem)
            Roda a ligação pela prova escrita e a rotina da noite para o órgão (os alvos sem prova nem carga).
  contar    --cnpj CNPJ (--local URL | --nuvem)
O que muda no banco só passa pela função do banco do piloto: nada de usuário dono a partir do Mac, e nenhuma chamada paga."""
from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import config, db, nuvem, textos_de_editais
from contato.lambdas import compras_banco

PARTE = 300
BYTES_DA_PARTE_DE_TEXTO = 1_200_000
Pedir = Callable[[str, dict], Any]


def pedir_local(url: str) -> Pedir:
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)

    def pedir(op: str, argumentos: dict) -> Any:
        return compras_banco.executar(con, op, argumentos)
    return pedir


def pedir_nuvem() -> Pedir:
    cfg = config.carregar("compras")
    funcao = (cfg.dados.get("piloto") or {}).get("funcao_do_banco")
    if not funcao:
        raise SystemExit("a configuracao da instancia compras nao tem [piloto].funcao_do_banco")

    def pedir(op: str, argumentos: dict) -> Any:
        r = nuvem.invocar(funcao, {"op": op, **argumentos})
        if not isinstance(r, dict) or not r.get("ok"):
            raise SystemExit(f"o banco recusou {op}: {str((r or {}).get('erro') if isinstance(r, dict) else r)[:300]}")
        return r["resultado"]
    return pedir


def preparar(carga: dict, id_pca: str, extras: dict | None = None, retirar: list | None = None) -> list[dict]:
    retiradas = {(int(i), t, c, f) for i, t, c, f in (retirar or [])}
    entradas: OrderedDict[tuple, dict] = OrderedDict()
    for fonte_da_leitura in (carga, extras or {}):
        for item, lista in sorted(fonte_da_leitura.items(), key=lambda kv: int(kv[0])):
            for (tipo, chave, fonte), grau, nota, origem in lista:
                if (int(item), tipo, chave, fonte) in retiradas:
                    continue
                entradas.setdefault((int(item), tipo, fonte, chave), {
                    "id_pca": id_pca, "numero_item": int(item), "tipo": tipo, "fonte": fonte, "chave": chave,
                    "nota": f"[leitura {grau}] {nota}"[:600], "origem": origem})
    return list(entradas.values())


def aplicar(pedir: Pedir, entradas: list[dict], cnpj: str) -> dict:
    soma: dict[str, int] = {}
    for i in range(0, len(entradas), PARTE):
        r = pedir("ligacao_conferida.carregar", {"cnpj": cnpj, "entradas": entradas[i:i + PARTE]})
        for k, v in r.items():
            soma[k] = soma.get(k, 0) + v
    mantidas = [[e["id_pca"], e["numero_item"], e["tipo"], e["chave"], e["fonte"]] for e in entradas]
    soma["aposentadas"] = pedir("ligacao_conferida.aposentar", {"cnpj": cnpj, "mantidas": mantidas})["aposentadas"]
    return soma


def enviar_textos(pedir: Pedir, pasta: Path) -> dict:
    soma = {"gravado": 0, "igual": 0, "sem_compra": 0}
    parte: list[dict] = []
    tamanho = 0

    def descarregar() -> None:
        nonlocal parte, tamanho
        if parte:
            for k, v in pedir("textos_de_editais.gravar", {"textos": parte}).items():
                soma[k] += v
        parte, tamanho = [], 0
    for chave, seq, texto in textos_de_editais.ler_pasta(pasta):
        if parte and (len(parte) >= 20 or tamanho + len(texto) > BYTES_DA_PARTE_DE_TEXTO):
            descarregar()
        parte.append({"chave_compra": chave, "sequencial_documento": seq, "texto": texto})
        tamanho += len(texto)
    descarregar()
    return soma


def ligar(pedir: Pedir, cnpj: str) -> dict:
    return {"pela_prova": pedir("ligacao_pela_prova.ligar", {"cnpj": cnpj}), "da_noite": pedir("ligacao_conferida.ligar", {"cnpj": cnpj})}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    a = sub.add_parser("preparar")
    a.add_argument("--carga", required=True), a.add_argument("--id-pca", required=True), a.add_argument("--extra"), a.add_argument("--retirar")
    a.add_argument("--saida", required=True)
    for nome in ("aplicar", "textos", "ligar", "contar"):
        s = sub.add_parser(nome)
        if nome == "aplicar":
            s.add_argument("--arquivo", required=True)
        if nome == "textos":
            s.add_argument("--pasta", required=True)
        else:
            s.add_argument("--cnpj", required=True)
        g = s.add_mutually_exclusive_group(required=True)
        g.add_argument("--local"), g.add_argument("--nuvem", action="store_true")
    args = p.parse_args(argv)
    if args.comando == "preparar":
        carga = json.loads(Path(args.carga).read_text())
        extras = json.loads(Path(args.extra).read_text()) if args.extra else None
        retirar = json.loads(Path(args.retirar).read_text()) if args.retirar else None
        entradas = preparar(carga, args.id_pca, extras, retirar)
        Path(args.saida).write_text(json.dumps(entradas, ensure_ascii=False, indent=0))
        print(json.dumps({"entradas": len(entradas), "arquivo": args.saida}))
        return 0
    pedir = pedir_nuvem() if args.nuvem else pedir_local(args.local)
    if args.comando == "aplicar":
        r = aplicar(pedir, json.loads(Path(args.arquivo).read_text()), args.cnpj)
    elif args.comando == "textos":
        r = enviar_textos(pedir, Path(args.pasta))
    elif args.comando == "ligar":
        r = ligar(pedir, args.cnpj)
    else:
        r = pedir("ligacao_conferida.contar", {"cnpj": args.cnpj})
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
