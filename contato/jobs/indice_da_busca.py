"""A rodada do índice próprio da busca de compra parecida (contato/indice_da_busca.py, migração 0033).

    python -m contato.jobs.indice_da_busca --instancia venda              a rodada da carga diária
    python -m contato.jobs.indice_da_busca --instancia venda --montar     monta a base inteira de novo

Entrada: a fila das publicações que mudaram (os gatilhos da migração 0033 anotam cada uma) e, na montagem, a publicacao inteira.
O que acontece: com a base montada, a rodada junta as novidades. Sem a base, com mais de 150 mil mudanças na fila ou com mais de 400 mil novidades
juntas, ela monta a base
inteira. As duas andam com freio de disco (--mb-por-segundo), porque o banco de 1 GB sustenta 10,88 MB por segundo sem gastar o saldo do disco.
Saída: o índice novo no lugar do antigo, trocado numa transação só no fim, e o resumo em JSON no log. A rodada que passa de --minutos para com
erro sem trocar nada, e a busca segue com o índice anterior.
"""
from __future__ import annotations

import argparse
import json

from contato import indice_da_busca
from contato.jobs import base

NOME = "indice_da_busca"
MINUTOS = 50.0     # o fluxo diário dá 1 hora por tarefa


def rodar(con, *, montar: bool = False, mb_por_segundo: float = indice_da_busca.MB_POR_SEGUNDO, minutos: float = MINUTOS) -> dict:
    if not montar:
        try:
            feito = indice_da_busca.novidades(con, mb_por_segundo=mb_por_segundo, minutos=minutos)
            if feito["base"] is not None:
                return {"rodada": "novidades", **feito}
        except indice_da_busca.PrecisaMontarDeNovo as motivo:
            print(f"[{NOME}] {motivo}")
    return {"rodada": "montagem", **indice_da_busca.montar(con, mb_por_segundo=mb_por_segundo, minutos=minutos)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--montar", action="store_true", help="monta a base inteira de novo, mesmo com o índice em dia")
    parser.add_argument("--mb-por-segundo", type=float, default=indice_da_busca.MB_POR_SEGUNDO, help="o teto médio de disco da rodada")
    parser.add_argument("--minutos", type=float, default=MINUTOS, help="a rodada para com erro depois de N minutos, sem trocar o índice")
    proprios, resto = parser.parse_known_args(argv)
    if proprios.mb_por_segundo <= 0 or proprios.minutos <= 0:
        parser.error("--mb-por-segundo e --minutos tem de ser maiores que zero")

    def corpo(cfg, con) -> int:
        feito = rodar(con, montar=proprios.montar, mb_por_segundo=proprios.mb_por_segundo, minutos=proprios.minutos)
        print(f"[{NOME}] {cfg.instancia}: {json.dumps(feito, ensure_ascii=False, sort_keys=True)}")
        return int(feito.get("mudaram", feito.get("publicacoes", 0)))

    return base.executar(NOME, corpo, resto, descricao="o indice proprio da busca de compra parecida (--montar, --mb-por-segundo, --minutos)")


if __name__ == "__main__":
    raise SystemExit(main())
