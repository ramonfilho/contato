"""O molde de todo job (engenharia 3.1, 3.5, 3.7 e 3.8): python -m contato.jobs.<nome> --instancia venda.

A ordem é fixa, a mesma do sistema/run.py do empregabilidade:
1- guarda: config.carregar e db.conectar recusam a instância errada (contato/guarda.py), código 3;
2- pausa: com a chave pausado em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (python -m contato.db pausar) o job sai sem fazer nada, código 0;
3- historico_de_execucao_dos_programas_com_custo_e_erro: uma linha com run_id, versão do pacote e estado rodando, antes do corpo;
4- corpo: a função do job, que recebe (cfg, con) e devolve o número de itens tratados;
5- historico_de_execucao_dos_programas_com_custo_e_erro: ok ou falhou (código 1), com o traceback inteiro em historico_de_execucao_dos_programas_com_custo_e_erro.erro. O batimento é a visão
   heartbeat, calculada dessas linhas (contato/heartbeat.py), e por isso não há segunda gravação. O corpo que devolve Itens
   preenche também as colunas lidas e gravadas, e tentativas conta as repetições do erro passageiro (carga_mapa/rodada.py), que aqui
   vale para a conexão que o banco recusou.

O job de captura (roadmap 3.6: a carga das fontes, os leitores, a busca_individual e a varredura) ganha um passo
entre 4 e 5: o levantamento.ordenar_pendentes põe em ordem as portas que a rodada gravou, dentro da mesma linha de
historico_de_execucao_dos_programas_com_custo_e_erro. Captura é o job com nome em levantamento.JOBS_DE_CAPTURA ou o que passa captura=True. Esse passo roda fora
do try do corpo: quando ele cai (o banco travado, por exemplo), a captura já está gravada, a linha de historico_de_execucao_dos_programas_com_custo_e_erro fica ok
com os itens dela, o traceback vai para o log, e a rodada das 08:00 ordena a porta que ficou com ordem nula.

O contêiner da carga do mapa na AWS (carga_mapa/, tarefa 4) entra no banco com o usuário restrito do Parameter Store,
que não cria tabela. Com a variável CONTATO_BANCO_RESTRITO=1 o job abre pelo db.conectar_restrito, sem bootstrap e sem
migração, e as migrações continuam com o usuário dono, pelo Mac.

Nenhum job chama modelo por aqui. O que precisar passa antes por contato.limite.pode_chamar_modelo.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

from carga_mapa import rodada
from contato import __version__, config, db, guarda

Corpo = Callable[[config.Config, Any], int | None]
CODIGO_OK = 0
CODIGO_FALHOU = 1
CODIGO_RECUSADO = 3
VARIAVEL_RESTRITO = "CONTATO_BANCO_RESTRITO"


class Itens(int):
    """O número de itens que o corpo devolve, com as linhas lidas e gravadas da rodada para as colunas do histórico."""

    lidas: int | None
    gravadas: int | None

    def __new__(cls, itens: int, *, lidas: int | None = None, gravadas: int | None = None) -> Itens:
        novo = super().__new__(cls, itens)
        novo.lidas, novo.gravadas = lidas, gravadas
        return novo


def versao_instalada() -> str:
    """O que vai em historico_de_execucao_dos_programas_com_custo_e_erro.versao e no log: a tag do pacote (v mais contato.__version__)."""
    return f"v{__version__}"


def argumentos(nome: str, argv: list[str] | None, descricao: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"python -m contato.jobs.{nome}", description=descricao)
    parser.add_argument("--instancia", required=True, choices=config.INSTANCIAS, help="venda ou partido")
    parser.add_argument(
        "--banco",
        default=None,
        help="URL do banco (postgresql://...), so para teste (o padrao e o segredo banco_url da instancia)",
    )
    return parser.parse_args(argv)


def abrir_banco(cfg: config.Config, url: str | None) -> Any:
    """O usuário dono abre com bootstrap e migração. Com CONTATO_BANCO_RESTRITO=1, o usuário restrito abre sem os dois."""
    if os.environ.get(VARIAVEL_RESTRITO) == "1":
        return db.conectar_restrito(cfg.instancia, url if url is not None else db.url_da_config(cfg))
    return db.conectar(cfg, url)


def _ordenar_portas(nome: str, instancia: str, con: Any, captura: bool | None) -> None:
    """O passo entre 4 e 5 do job de captura. captura=None decide pelo nome. Nada daqui derruba a rodada."""
    try:
        from contato.jobs import levantamento  # aqui dentro, porque o levantamento usa este molde

        if not (captura if captura is not None else nome in levantamento.JOBS_DE_CAPTURA):
            return
        ordenadas = levantamento.ordenar_pendentes(con)
    except Exception:  # noqa: BLE001  (a captura já está gravada, e a rodada das 08:00 ordena o que ficou)
        print(
            f"[levantamento] {instancia} depois de {nome}: a ordem das portas ficou para a rodada das 08:00\n"
            f"{traceback.format_exc()}",
            file=sys.stderr,
        )
        return
    print(f"[levantamento] {instancia} depois de {nome}: {ordenadas} portas novas em ordem")


def executar(
    nome: str, corpo: Corpo, argv: list[str] | None = None, *, descricao: str = "", captura: bool | None = None
) -> int:
    """Roda o corpo dentro do molde e devolve o código de saída do processo. captura=None decide pelo nome."""
    args = argumentos(nome, argv, descricao)
    rodada.anotar_do_comeco()
    try:
        cfg = config.carregar(args.instancia)
        con = rodada.tentar(lambda: abrir_banco(cfg, args.banco), f"{nome}: abrir o banco",
                            so_se=lambda erro: isinstance(erro, db.OperationalError))
    except (config.ConfigError, guarda.BancoErrado, db.MigracaoInvalida, db.OperationalError) as erro:
        print(f"[{nome}] RECUSADO: {erro}", file=sys.stderr)
        return CODIGO_RECUSADO
    motivo = db.pausado(con)
    if motivo is not None:
        con.close()
        print(f"[{nome}] {cfg.instancia} PAUSADO ({motivo}): nada feito")
        return CODIGO_OK
    run_id = uuid.uuid4().hex
    inicio, t0 = db.agora_iso(), time.monotonic()
    versao = versao_instalada()
    try:
        with db.escrever(con):
            con.execute(
                "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, versao, inicio, estado) VALUES (%s, %s, %s, %s, 'rodando')",
                (nome, run_id, versao, inicio),
            )
        try:
            feito = corpo(cfg, con)
            itens = int(feito or 0)  # Itens(0) é falso, e a noite que leu e não gravou também leva as contagens
        except Exception:  # noqa: BLE001  (o traceback inteiro vai para historico_de_execucao_dos_programas_com_custo_e_erro.erro, engenharia 3.5)
            erro = traceback.format_exc()
            with db.escrever(con):
                con.execute(
                    "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET fim = %s, estado = 'falhou', erro = %s, tentativas = %s "
                    "WHERE run_id = %s",
                    (db.agora_iso(), erro, rodada.tentativas(), run_id),
                )
            print(f"[{nome}] ERRO em {time.monotonic() - t0:.1f}s, run {run_id[:8]}:\n{erro}", file=sys.stderr)
            return CODIGO_FALHOU
        _ordenar_portas(nome, cfg.instancia, con, captura)
        with db.escrever(con):
            con.execute(
                "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET fim = %s, estado = 'ok', itens = %s, lidas = %s, "
                "gravadas = %s, tentativas = %s WHERE run_id = %s",
                (db.agora_iso(), itens, getattr(feito, "lidas", None), getattr(feito, "gravadas", None), rodada.tentativas(), run_id),
            )
        print(
            f"[{nome}] ok em {time.monotonic() - t0:.1f}s, {itens} itens, {versao}, run {run_id[:8]}, "
            f"banco {guarda.destino_de(con)}"
        )
        return CODIGO_OK
    finally:
        con.close()
