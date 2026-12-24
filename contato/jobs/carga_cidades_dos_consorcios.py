"""As cidades de cada consórcio pelo Portal Nacional, no fim da carga mensal (passo 4 do desenho de 11/12/2026).

    python -m contato.jobs.carga_cidades_dos_consorcios --instancia venda [--meses 12] [--dias-por-fatia 15] [--so-contar]

Entrada: a tabela publicacao, que o laço do Portal Nacional já enche de hora em hora, e a tabela orgao, que a carga
mensal da Receita acabou de regravar com os consórcios (a seleção pelo tipo jurídico, passo 3 do desenho). Por isso
este job é o último comando da varredura mensal da Receita em carga_mapa/fontes.py: o par só entra quando o consórcio
já está em orgao com tipo consorcio.

O que acontece: contato/cidades_do_consorcio.py lê os contratos e empenhos dos últimos meses em fatias de publicada_em
(a tabela inteira passa do teto de uma consulta), tira de cada fatia os pares cidade e consórcio (a cidade que publicou
contrato com o consórcio como fornecedor compõe o consórcio, e "rateio" no objeto é o sinal mais forte) e grava os
pares, fatia por fatia, cada uma numa transação.

Saída: a linha de JSON com a soma das fatias na tela, e o número de pares achados como itens da linha em
historico_de_execucao_dos_programas_com_custo_e_erro, pelo molde de contato/jobs/base.py. Com --so-contar nada é
gravado. orgao, municipio e publicacao não são tocadas.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime

from contato import cidades_do_consorcio, db
from contato.jobs import base

NOME = "carga_cidades_dos_consorcios"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--meses", type=int, default=cidades_do_consorcio.MESES_LIDOS,
                        help="quantos meses de publicacao entram, contados do dia --ate para tras")
    parser.add_argument("--dias-por-fatia", type=int, default=cidades_do_consorcio.DIAS_POR_FATIA,
                        help="o tamanho de cada fatia de publicada_em, em dias")
    parser.add_argument("--ate", type=date.fromisoformat, default=None,
                        help="o ultimo dia lido, AAAA-MM-DD (o padrao e hoje, em Brasilia)")
    parser.add_argument("--so-contar", action="store_true", help="le e conta, sem gravar nenhum par")
    proprios, resto = parser.parse_known_args(argv)
    if proprios.meses < 1 or proprios.dias_por_fatia < 1:
        parser.error("--meses e --dias-por-fatia tem de ser 1 ou mais")
    ate = proprios.ate or datetime.now(db.FUSO).date()

    def corpo(cfg, con) -> int:
        soma = cidades_do_consorcio.gravar_pelo_portal_em_fatias(con, ate, proprios.meses, proprios.dias_por_fatia,
                                                                 proprios.so_contar)
        print(f"[{NOME}] {cfg.instancia}: {json.dumps(soma, ensure_ascii=False, sort_keys=True)}")
        return base.Itens(soma["pares"], lidas=soma["contratos_lidos"], gravadas=soma["gravadas"] + soma["atualizadas"])

    return base.executar(
        NOME, corpo, resto,
        descricao="as cidades de cada consorcio pelos contratos do Portal Nacional (--meses, --dias-por-fatia, --ate, "
                  "--so-contar)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
