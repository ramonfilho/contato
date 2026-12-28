"""A situação do contrato em palavras (contato/situacao_do_contrato.py): sai das datas e da rescisão, e nada é inventado."""
import datetime as dt
import itertools

import pytest

from contato import busca_na_tela
from contato import fornecedores_na_tela as tela
from contato.situacao_do_contrato import DE_ONDE_SAI, SEM_DATA_DE_FIM, em_palavras

HOJE = dt.date(2026, 12, 26)


@pytest.mark.parametrize("contrato, fim, frase", [
    ({}, "2027-10-09", "Vigente até 09/10/2027"),
    ({}, "2026-12-26", "Vigente até 26/12/2026"),                                     # o último dia ainda vale
    ({}, "2026-12-25", "Fim previsto em 25/12/2026"),
    ({}, "2027-10-09T00:00:00", "Vigente até 09/10/2027"),
    ({"aditivos": 1}, "2027-10-09", "Vigente até 09/10/2027, 1 aditivo"),
    ({"aditivos": 3}, "2023-03-29", "Fim previsto em 29/03/2023, 3 aditivos"),
    ({"rescindido": True, "rescindido_em": "2026-04-08", "aditivos": 0}, "2026-04-08", "Rescindido em 08/04/2026"),
    ({"rescindido": 1}, "2027-04-10", "Rescindido"),                                  # sem a data da rescisão, ela não sai da data de fim
    ({"cancelada": 1}, "2027-04-10", "Cancelado"),
    ({"situacao": "Suspenso"}, "2027-04-10", "Suspenso"),                             # se a fonte passar a dizer, vale o que ela diz
    ({"situacao": None}, None, SEM_DATA_DE_FIM),
    ({}, "sem data", SEM_DATA_DE_FIM),
])
def test_a_frase_de_cada_contrato(contrato, fim, frase):
    assert em_palavras(contrato, fim, HOJE) == frase


# Contratos de Contagem que valiam em 26/12/2026 e que a tela mostrava como encerrados: o que o banco guarda de cada um, e até quando ele vale.
AINDA_VALIAM = {
    "o portal publicou o aditivo com a data nova, e os termos dele ainda não tinham sido lidos": ({"fonte": "pncp", "rescindido": None, "aditivos": None}, "2026-11-24", "2027-11-24"),
    "o Tribunal tem a data nova, e a linha do portal não": ({"fonte": "pncp", "rescindido": None, "aditivos": None}, "2025-11-14", "2027-11-14"),
    "o Tribunal só tem a data nova no texto do aditivo": ({"fonte": "tce_mg", "rescindido": 0, "aditivos": 2}, "2026-04-15", "2027-04-15"),
    "o portal tem a data nova, e o arquivo do Tribunal ainda não chegou nesse mês": ({"fonte": "tce_mg", "rescindido": None, "aditivos": None}, "2026-11-17", "2027-03-17"),
}


@pytest.mark.parametrize("caso", AINDA_VALIAM)
def test_o_contrato_que_ainda_vale_nunca_aparece_como_encerrado(caso):
    contrato, fim_que_o_banco_tem, _vale_ate = AINDA_VALIAM[caso]
    d = dt.date.fromisoformat(fim_que_o_banco_tem)
    assert em_palavras(contrato, fim_que_o_banco_tem, HOJE).split(",")[0] == f"Fim previsto em {d:%d/%m/%Y}"


def test_nenhuma_combinacao_do_que_a_fonte_publica_diz_que_o_contrato_acabou_so_pela_data():
    for fonte, rescindido, aditivos, fim in itertools.product(("pncp", "tce_mg", None), (None, 0, False), (None, 0, 1, 7), ("2000-01-01", "2023-03-29", "2026-12-25", "2026-12-26", "2099-01-01", None)):
        frase = em_palavras({"fonte": fonte, "rescindido": rescindido, "aditivos": aditivos, "cancelada": 0, "situacao": None}, fim, HOJE)
        assert "ncerrad" not in frase and frase.startswith(("Vigente até", "Fim previsto em", SEM_DATA_DE_FIM))
        assert frase.startswith("Vigente até") == (fim is not None and fim >= "2026-12-26")


def test_nenhum_contrato_da_aba_sai_sem_situacao():
    base = {"link": None, "objeto": "Papel", "numero": "1", "secretaria": None, "valor": 1.0, "situacao": None, "cancelada": False, "rescindido": False, "aditivos": None}
    daqui = tela._contrato({**base, "assinado_em": "2020-01-01", "vigencia_fim": "2021-01-01", "rescindido_em": None})
    de_fora = tela._contrato_de_fora({**base, "orgao": "X", "municipio": "Y", "uf": "MG", "valor_final": 1.0, "assinada_em": "2020-01-01", "fim": "2999-01-01"})
    na_busca = busca_na_tela._situacao({"tipo": "contrato", "vigencia_fim": "2021-01-01", "situacao": None})
    assert "Fim previsto em 01/01/2021" in daqui and "Vigente até 01/01/2999" in de_fora and na_busca == "Fim previsto em 01/01/2021"
    assert "sem situação" not in daqui + de_fora
    assert "“Fim previsto em” quer dizer que a última data que o sistema leu já passou." in DE_ONDE_SAI          # a aba explica a frase no alto
    assert "os do portal nacional ainda não foram todos lidos" in DE_ONDE_SAI and "última data publicada" not in DE_ONDE_SAI      # a data nova pode estar publicada sem ter sido lida
