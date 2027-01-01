"""A data da disputa, a participação da micro empresa e o intervalo dos lances saem de regra."""
from __future__ import annotations

from datetime import date

import pytest

from contato import feriados_de_contagem as f
from contato import regras_do_edital as r

# os dias sem expediente que caem de segunda a sexta, copiados dos decretos publicados pela prefeitura (as fontes estão no alto de contato/feriados_de_contagem.py)
DOS_DECRETOS = {2023: "20/02 21/02 22/02 31/03 06/04 07/04 21/04 01/05 08/06 30/08 07/09 12/10 02/11 15/11 20/11 25/12",
                2024: "01/01 12/02 13/02 14/02 22/03 28/03 29/03 01/05 30/05 31/05 30/08 28/10 15/11 20/11 24/12 25/12 31/12",
                2025: "01/01 03/03 04/03 05/03 11/04 17/04 18/04 21/04 01/05 19/06 20/06 28/10 20/11 24/12 25/12 31/12",
                2026: "01/01 02/01 16/02 17/02 18/02 27/03 02/04 03/04 20/04 21/04 01/05 04/06 05/06 07/09 12/10 30/10 02/11 20/11 24/12 25/12 31/12"}


def dias(ano, escritos):
    return {date(ano, int(d[3:]), int(d[:2])) for d in escritos.split()}


def de_semana(dias_do_ano):
    return {d for d in dias_do_ano if d.weekday() < 5}


@pytest.mark.parametrize("ano", DOS_DECRETOS)
def test_a_regra_sem_o_decreto_do_ano_ja_cobria_todos_os_dias_dos_quatro_decretos(ano):
    """Em 2027 ainda não há decreto. O que a regra teria dito nos anos em que ele existe mostra que ela não deixa passar nenhum dia, e que nada do que ela dá como certo faltou neles."""
    certos, duvida = f.pela_regra(ano)
    assert dias(ano, DOS_DECRETOS[ano]) <= {*certos, *duvida} and de_semana(certos) <= dias(ano, DOS_DECRETOS[ano])


def test_2026_e_o_decreto_e_2027_e_a_lista_conferida():
    assert de_semana(f.sem_expediente(2026)[0]) == dias(2026, DOS_DECRETOS[2026]) and f.sem_expediente(2026)[1] == {}
    certos, duvida = f.sem_expediente(2027)
    assert de_semana(certos) == dias(2027, "01/01 08/02 09/02 10/02 19/03 25/03 26/03 21/04 27/05 30/08 07/09 12/10 02/11 15/11 24/12 31/12")
    assert certos[date(2027, 3, 19)] == "Jubileu de Nossa Senhora das Dores" and set(duvida) == dias(2027, "28/05 06/09 11/10 28/10 29/10 01/11")
    assert r.e_dia_util(date(2027, 12, 8)) and r.e_dia_util(date(2027, 1, 4)) and not r.e_dia_util(date(2027, 1, 9))          # 08/12 deixou de ser feriado em 2018


def test_o_dia_em_duvida_nunca_encurta_o_prazo_das_propostas_nem_o_da_impugnacao():
    # a emenda de 06/09/2027 só o decreto do ano decide. Ela não conta para a disputa, e conta para o limite da impugnação
    c = r.calendario(date(2027, 8, 23), r.BENS)
    assert (c.publicacao, c.disputa, c.limite_da_impugnacao) == (date(2027, 8, 24), date(2027, 9, 9), date(2027, 9, 3))
    # o feriado municipal da sexta antes da Paixão, 19/03/2027, não conta e não recebe disputa
    assert r.calendario(date(2027, 3, 8), r.BENS).disputa == date(2027, 3, 23)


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
    assert r.limite_da_micro_empresa(date(2026, 12, 31)) == (80_000, "art. 48, inciso I, da Lei Complementar nº 123/2006", True)      # a véspera
    for dia in (date(2027, 1, 1), date(2027, 1, 4), date(2027, 12, 31)):
        valor, fonte, do_ano = r.limite_da_micro_empresa(dia)
        assert valor == 137_634.36 and do_ano is True and "238/2026" in fonte and fonte.endswith("atualizado pela Portaria MGI nº 10.379/2026"), dia


@pytest.mark.parametrize("publicacao, limite", [(date(2026, 12, 31), 80_000.00), (date(2027, 1, 1), 137_634.36)])
def test_os_dois_lados_do_limite_da_micro_empresa(publicacao, limite):
    """A lei diz "igual ou menor": o item no valor do limite ainda é só da micro e pequena empresa, e um centavo acima já não é."""
    itens = [{"quantidade": 1, "total": round(limite + centavo, 2)} for centavo in (-0.01, 0, 0.01)]
    assert [p.regime for p in r.participacao(itens, r.SERVICO, publicacao)] == ["exclusivo", "exclusivo", "ampla"]
    assert [p.regime for p in r.participacao([{**i, "quantidade": 8} for i in itens], r.BENS, publicacao)] == ["exclusivo", "exclusivo", "cota"]


def test_os_dois_valores_do_art_75_em_cada_ano():
    assert r.valor_do_art_75_i(2026) == (130_984.20, "Decreto nº 12.807/2025", True) and r.valor_do_art_75_ii(2026) == (65_492.11, "Decreto nº 12.807/2025", True)
    assert r.valor_do_art_75_i(2027) == (137_634.36, "Portaria MGI nº 10.379/2026", True) and r.valor_do_art_75_ii(2027) == (68_817.19, "Portaria MGI nº 10.379/2026", True)
    assert set(r.DO_ART_75_I) == set(r.DO_ART_75_II), "o ato de cada ano traz os dois valores"


def test_o_ano_sem_ato_fica_com_o_ultimo_valor_e_diz_que_o_ato_nao_saiu(monkeypatch):
    seguinte = max(r.DO_ART_75_I) + 1
    assert r.valor_do_art_75_i(seguinte) == (r.DO_ART_75_I[seguinte - 1][0], "", False)
    valor, fonte, do_ano = r.limite_da_micro_empresa(date(seguinte, 1, 4))
    assert do_ano is False and f"atualizado para {seguinte} na forma do art. 182" in fonte
    assert "de valor até o limite da lei, somente" in r.linhas_da_participacao(r.participacao([{"total": 10.0, "quantidade": 1}], r.BENS, date(seguinte, 1, 4)), date(seguinte, 1, 4))[0][1]
    monkeypatch.setitem(r.CORRECAO, seguinte, 0.05)
    assert r.valor_do_art_75_i(seguinte)[0] == round(valor * 1.05, 2)
    monkeypatch.setitem(r.DO_ART_75_I, seguinte, (150_000.0, "Decreto nº 1/2027"))
    assert r.limite_da_micro_empresa(date(seguinte, 1, 4))[1].endswith("atualizado pelo Decreto nº 1/2027")


def test_a_participacao_sai_do_valor_de_cada_item():
    itens = [{"quantidade": 744, "total": 92_404.80}, {"quantidade": 1000, "total": 200_000}, {"quantidade": 1, "total": 500_000}, {"quantidade": 3, "total": None}]
    assert [p.regime for p in r.participacao(itens, r.BENS, date(2026, 12, 21))] == ["cota", "cota", "ampla", "sem_valor"]
    de_2027 = r.participacao(itens, r.BENS, date(2027, 1, 5))
    assert [p.regime for p in de_2027] == ["exclusivo", "cota", "ampla", "sem_valor"] and de_2027[1].reservada == 250
    assert [p.regime for p in r.participacao(itens[:3], r.SERVICO, date(2027, 1, 5))] == ["exclusivo", "ampla", "ampla"]
    linhas = [t for _, t in r.linhas_da_participacao(de_2027, date(2027, 1, 5))]
    assert linhas[0].startswith("Para o item 1, de valor até R$ 137.634,36, somente") and "atualizado pela Portaria MGI nº 10.379/2026." in linhas[0] and "[FALTA: o preço estimado de cada item]" in linhas[-1]


def test_o_intervalo_dos_lances():
    assert r.intervalo_entre_lances([{"total": 92_404.80}], "global") == "R$ 200,00"
    assert r.intervalo_entre_lances([{"total": 100}, {"total": 90_000}], "item") == "R$ 0,50"
    assert r.intervalo_entre_lances([{"total": None}], "item") == ""
