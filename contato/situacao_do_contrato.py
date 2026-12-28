"""A situação de um contrato em palavras, para as telas (26/12/2026).

Para que serve: dizer se o contrato vale hoje. Até 26/12/2026 a tela mostrava só o campo `situacao` da fonte, e ele está vazio em todos os contratos (2.338 de 2.338
naquele dia), porque nem o portal nacional nem o Tribunal de Contas publicam a situação de um contrato. O portal só publica a da compra. Todos saíam "sem situação".
O que consome: o que a fonte publica do contrato, que a cópia da noite já guarda: a data de fim, com os aditivos dentro, a rescisão e o cancelamento.
Quem usa: a aba de fornecedores, com os contratos daqui e os de outros órgãos (contato/fornecedores_na_tela.py), e a busca geral (contato/busca_na_tela.py).
Como se prova: tests/test_situacao_do_contrato.py.

Entrada: os campos do contrato. O que acontece, na ordem: a rescisão, o cancelamento, a situação que a fonte escreveu, se um dia ela escrever, e a data de fim
comparada com o dia de hoje em Brasília. Saída: a frase. Sem a data de fim, a frase diz que ela não foi publicada, e nada é deduzido.

A data que já passou vira "Fim previsto em", e a palavra encerrado não aparece (27/12/2026), porque nas duas fontes há contrato prorrogado sem a data nova. No portal nacional,
os termos de 474 dos 492 contratos de Contagem ainda não foram lidos, e 6 dos 143 conferidos estão vigentes. No Tribunal de Contas, o aditivo do contrato 102/2024 diz no texto que
ele vai até 15/04/2027 e deixa a data nova em branco, e o arquivo só conhece os aditivos até setembro. Refeita mês a mês com o arquivo do Tribunal, de 2024 a 2026, a frase
"encerrado" estaria errada em 3,5% das vezes. Desde 28/12/2026 a releitura do portal pega também os contratos dos órgãos do cliente (contato/prorrogacao.py). Nem o tempo resolve: em Minas, 5 em 10 mil contratos com o fim passado há 3 anos ainda ganharam aditivo.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

BRASILIA = dt.timezone(dt.timedelta(hours=-3))
SEM_DATA_DE_FIM = "Data de fim não publicada"
DE_ONDE_SAI = ("A situação sai da data de fim do contrato, dos aditivos e da rescisão que o portal nacional e o Tribunal de Contas publicam. “Fim previsto em” quer dizer que a "
               "última data que o sistema leu já passou. O contrato pode ter sido prorrogado: nem todo aditivo é publicado com a data nova, e os do portal nacional ainda não "
               "foram todos lidos.")


def _dia(texto: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(texto or "")[:10])
    except ValueError:
        return None


def em_palavras(c: Mapping[str, Any], fim: Any, hoje: dt.date | None = None) -> str:
    """`fim` é a data de fim que vale, já com os aditivos. `c` traz, quando a fonte os tem, rescindido, rescindido_em, cancelada, situacao e aditivos."""
    acaba, rescisao = _dia(fim), _dia(c.get("rescindido_em"))
    if c.get("rescindido"):
        frase = f"Rescindido em {rescisao:%d/%m/%Y}" if rescisao else "Rescindido"
    elif c.get("cancelada"):
        frase = "Cancelado"
    elif c.get("situacao"):
        frase = str(c["situacao"])
    elif acaba is None:
        frase = SEM_DATA_DE_FIM
    else:
        vale = acaba >= (hoje or dt.datetime.now(BRASILIA).date())
        frase = f"{'Vigente até' if vale else 'Fim previsto em'} {acaba:%d/%m/%Y}"
    n = c.get("aditivos") or 0
    return f"{frase}, {n} aditivo{'' if n == 1 else 's'}" if n else frase
