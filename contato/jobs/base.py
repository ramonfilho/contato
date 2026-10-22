"""O molde de todo job (engenharia 3.1, 3.5, 3.7 e 3.8): python -m contato.jobs.<nome> --instancia venda.

A ordem é fixa, a mesma do sistema/run.py do empregabilidade:
1- guarda: config.carregar e db.conectar recusam a instância errada (contato/guarda.py), código 3;
2- PAUSADO: com o arquivo na pasta da instância o job sai sem fazer nada, código 0;
3- runs: uma linha com run_id, versão do pacote e estado rodando, antes do corpo;
4- corpo: a função do job, que recebe (cfg, con) e devolve o número de itens tratados;
5- runs e heartbeat: ok ou falhou (código 1), com o traceback inteiro em runs.erro.

Nenhum job chama modelo por aqui. O que precisar passa antes por contato.limite.pode_chamar_modelo.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

from contato import __version__, config, db, guarda, heartbeat

Corpo = Callable[[config.Config, Any], int | None]
CODIGO_OK = 0
CODIGO_FALHOU = 1
CODIGO_RECUSADO = 3


def versao_instalada() -> str:
    """O que vai em runs.versao e no log: a tag do pacote (v mais contato.__version__)."""
    return f"v{__version__}"


def argumentos(nome: str, argv: list[str] | None, descricao: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"python -m contato.jobs.{nome}", description=descricao)
    parser.add_argument("--instancia", required=True, choices=config.INSTANCIAS, help="venda ou partido")
    parser.add_argument(
        "--banco",
        default=None,
        help="caminho do banco, so para teste (o padrao e o do TOML da instancia, e a guarda confere os dois)",
    )
    return parser.parse_args(argv)


def executar(nome: str, corpo: Corpo, argv: list[str] | None = None, *, descricao: str = "") -> int:
    """Roda o corpo dentro do molde e devolve o código de saída do processo."""
    args = argumentos(nome, argv, descricao)
    try:
        cfg = config.carregar(args.instancia)
        motivo = cfg.pausado
        if motivo is not None:
            print(f"[{nome}] {cfg.instancia} PAUSADO ({motivo}): nada feito")
            return CODIGO_OK
        con = db.conectar(cfg, caminho=args.banco)
    except (config.ConfigError, guarda.BancoErrado) as erro:
        print(f"[{nome}] RECUSADO: {erro}", file=sys.stderr)
        return CODIGO_RECUSADO
    run_id = uuid.uuid4().hex
    inicio, t0 = db.agora_iso(), time.monotonic()
    versao = versao_instalada()
    try:
        with db.escrever(con):
            con.execute(
                "INSERT INTO runs (instancia, job, run_id, versao, inicio, estado) VALUES (?, ?, ?, ?, ?, 'rodando')",
                (cfg.instancia, nome, run_id, versao, inicio),
            )
        try:
            itens = int(corpo(cfg, con) or 0)
        except Exception:  # noqa: BLE001  (o traceback inteiro vai para runs.erro, engenharia 3.5)
            erro = traceback.format_exc()
            with db.escrever(con):
                con.execute(
                    "UPDATE runs SET fim = ?, estado = 'falhou', erro = ? WHERE run_id = ?",
                    (db.agora_iso(), erro, run_id),
                )
            heartbeat.registrar(con, nome, cfg.instancia, ok=False)
            print(f"[{nome}] ERRO em {time.monotonic() - t0:.1f}s, run {run_id[:8]}:\n{erro}", file=sys.stderr)
            return CODIGO_FALHOU
        with db.escrever(con):
            con.execute(
                "UPDATE runs SET fim = ?, estado = 'ok', itens = ? WHERE run_id = ?",
                (db.agora_iso(), itens, run_id),
            )
        heartbeat.registrar(con, nome, cfg.instancia, ok=True)
        print(
            f"[{nome}] ok em {time.monotonic() - t0:.1f}s, {itens} itens, {versao}, run {run_id[:8]}, "
            f"banco {guarda.caminho_de(con)}"
        )
        return CODIGO_OK
    finally:
        con.close()
