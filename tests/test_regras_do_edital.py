"""A data da disputa, a participação da micro empresa e o intervalo dos lances saem de regra."""
from __future__ import annotations

from datetime import date

import pytest

from contato import regras_do_edital as r


@pytest.mark.parametrize("dia, util", [(date(2027, 1, 1), False), (date(2026, 12, 24), False), (date(2026, 12, 28), True), (date(2027, 2, 9), False), (date(2027, 3, 26), False),
                                       (date(2027, 5, 27), False), (date(2027, 4, 21), False), (date(2027, 8, 30), False), (date(2027, 1, 4), True), (date(2027, 1, 9), False)])
def test_dia_util(dia, util):
    assert r.e_dia_util(dia) is util


def test_a_data_do_edital_da_racao_sai_igual_a_da_prefeitura():
    # Pregão 028/2026: liberado em 18/12/2026, no PNCP em 21/12, propostas de 22/12 em diante, disputa em 07/01/2027 e impugnação até 04/01/2027.
    c = r.calendario(date(2026, 12, 18), r.BENS)
    assert (c.publicacao, c.inicio_do_acolhimento, c.disputa, c.limite_da_impugnacao) == (date(2026, 12, 21), date(2026, 12, 22), date(2027, 1, 7), date(2027, 1, 4))


@pytest.mark.parametrize("natureza, dias", [(r.BENS, 8), (r.SERVICO, 10), (r.OBRA, 10), (r.SERVICO_ESPECIAL, 25), ("integrada", 60), ("semi_integrada", 35)])
def test_o_prazo_inteiro_cabe_antes_da_disputa(natureza, dias):
    c = r.calendario(date(2027, 1, 29), natureza)
    inteiros = [d for n in range(1, 200) if (d := c.publicacao + n * (date(2027, 1, 2) - date(2027, 1, 1))) < c.disputa and r.e_dia_util(d)]
    assert len(inteiros) == dias and r.e_dia_util(c.disputa)


def test_o_limite_da_micro_empresa_muda_em_2027():
    assert r.limite_da_micro_empresa(date(2026, 12, 30))[0] == 80_000
    valor, fonte, do_ano = r.limite_da_micro_empresa(date(2027, 1, 4))
    assert valor == 137_638.20 and "238/2026" in fonte and "art. 182" in fonte and do_ano is False      # o ato de 2027 ainda não entrou na lista, e vale o valor corrigido pelo índice da lei


def test_a_participacao_sai_do_valor_de_cada_item():
    itens = [{"quantidade": 744, "total": 92_404.80}, {"quantidade": 1000, "total": 200_000}, {"quantidade": 1, "total": 500_000}, {"quantidade": 3, "total": None}]
    assert [p.regime for p in r.participacao(itens, r.BENS, date(2026, 12, 21))] == ["cota", "cota", "ampla", "sem_valor"]
    de_2027 = r.participacao(itens, r.BENS, date(2027, 1, 5))
    assert [p.regime for p in de_2027] == ["exclusivo", "cota", "ampla", "sem_valor"] and de_2027[1].reservada == 250
    assert [p.regime for p in r.participacao(itens[:3], r.SERVICO, date(2027, 1, 5))] == ["exclusivo", "ampla", "ampla"]
    linhas = [t for _, t in r.linhas_da_participacao(de_2027, date(2027, 1, 5))]
    assert linhas[0].startswith("Para o item 1, de valor até o limite da lei, somente") and "[FALTA: o preço estimado de cada item]" in linhas[-1]


def test_o_intervalo_dos_lances():
    assert r.intervalo_entre_lances([{"total": 92_404.80}], "global") == "R$ 200,00"
    assert r.intervalo_entre_lances([{"total": 100}, {"total": 90_000}], "item") == "R$ 0,50"
    assert r.intervalo_entre_lances([{"total": None}], "item") == ""
