"""A situação de um contrato em palavras, para as telas (26/12/2026).

Para que serve: dizer se o contrato vale hoje. Até 26/12/2026 a tela mostrava só o campo `situacao` da fonte, e ele está vazio em todos os contratos (2.338 de 2.338
naquele dia), porque nem o portal nacional nem o Tribunal de Contas publicam a situação de um contrato. O portal só publica a da compra. Todos saíam "sem situação".
O que consome: o que a fonte publica do contrato, que a cópia da noite já guarda: a data de fim, com os aditivos dentro, a rescisão e o cancelamento.
Quem usa: a aba de fornecedores, com os contratos daqui e os de outros órgãos (contato/fornecedores_na_tela.py), e a busca geral (contato/busca_na_tela.py).
Como se prova: tests/test_situacao_do_contrato.py.

Entrada: os campos do contrato. O que acontece, na ordem: a rescisão, o cancelamento, a situação que a fonte escreveu, se um dia ela escrever, e a data de fim
comparada com o dia de hoje em Brasília. Saída: a frase. Sem a data de fim, a frase diz que ela não foi publicada, e nada é deduzido.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

BRASILIA = dt.timezone(dt.timedelta(hours=-3))
SEM_DATA_DE_FIM = "Data de fim não publicada"
DE_ONDE_SAI = "A situação sai da data de fim do contrato, dos aditivos e da rescisão que o portal nacional e o Tribunal de Contas publicam."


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
        frase = f"{'Vigente até' if vale else 'Encerrado em'} {acaba:%d/%m/%Y}"
    n = c.get("aditivos") or 0
    return f"{frase}, {n} aditivo{'' if n == 1 else 's'}" if n else frase
