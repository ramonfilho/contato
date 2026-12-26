"""A situação do contrato em palavras (contato/situacao_do_contrato.py): sai das datas e da rescisão, e nada é inventado."""
import datetime as dt

import pytest

from contato import fornecedores_na_tela as tela
from contato.situacao_do_contrato import SEM_DATA_DE_FIM, em_palavras

HOJE = dt.date(2026, 12, 26)


@pytest.mark.parametrize("contrato, fim, frase", [
    ({}, "2027-10-09", "Vigente até 09/10/2027"),
    ({}, "2026-12-26", "Vigente até 26/12/2026"),                                     # o último dia ainda vale
    ({}, "2026-12-25", "Encerrado em 25/12/2026"),
    ({}, "2027-10-09T00:00:00", "Vigente até 09/10/2027"),
    ({"aditivos": 1}, "2027-10-09", "Vigente até 09/10/2027, 1 aditivo"),
    ({"aditivos": 3}, "2023-03-29", "Encerrado em 29/03/2023, 3 aditivos"),
    ({"rescindido": True, "rescindido_em": "2026-04-08", "aditivos": 0}, "2026-04-08", "Rescindido em 08/04/2026"),
    ({"rescindido": 1}, "2027-04-10", "Rescindido"),                                  # sem a data da rescisão, ela não sai da data de fim
    ({"cancelada": 1}, "2027-04-10", "Cancelado"),
    ({"situacao": "Suspenso"}, "2027-04-10", "Suspenso"),                             # se a fonte passar a dizer, vale o que ela diz
    ({"situacao": None}, None, SEM_DATA_DE_FIM),
    ({}, "sem data", SEM_DATA_DE_FIM),
])
def test_a_frase_de_cada_contrato(contrato, fim, frase):
    assert em_palavras(contrato, fim, HOJE) == frase


def test_nenhum_contrato_da_aba_sai_sem_situacao():
    base = {"link": None, "objeto": "Papel", "numero": "1", "secretaria": None, "valor": 1.0, "situacao": None, "cancelada": False, "rescindido": False, "aditivos": None}
    daqui = tela._contrato({**base, "assinado_em": "2020-01-01", "vigencia_fim": "2021-01-01", "rescindido_em": None})
    de_fora = tela._contrato_de_fora({**base, "orgao": "X", "municipio": "Y", "uf": "MG", "valor_final": 1.0, "assinada_em": "2020-01-01", "fim": "2999-01-01"})
    assert "Encerrado em 01/01/2021" in daqui and "Vigente até 01/01/2999" in de_fora
    assert "sem situação" not in daqui + de_fora
