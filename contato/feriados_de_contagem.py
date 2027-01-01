"""Os dias sem expediente na Prefeitura de Contagem: feriado nacional, estadual e municipal, e ponto facultativo (27/12/2026).

Para que serve: o prazo do edital é em dias úteis (Decreto Municipal 973/2023, artigos 17 e 18), e só conta o dia com expediente no órgão (Lei 14.133/2021, art. 183, inciso III).
Por isso o ponto facultativo também não conta. Quem usa: contato/regras_do_edital.py, na data da disputa e no limite da impugnação.
Entrada: o ano. Saída: (os dias sem expediente, com o nome de cada um, e os dias em dúvida, que só o decreto do ano decide).
Regra: o feriado de lei vale todo ano. O ponto facultativo sai num decreto que a prefeitura publica no começo do ano. Enquanto o do ano não sai, valem os que todo decreto desde 2023
repete, e ficam em dúvida a emenda (a segunda antes de um feriado na terça, a sexta depois de um na quinta) e o Dia do Servidor, que muda de data.
Decreto novo publicado: uma linha em DECRETOS, com o que ele tem além de TODO_ANO, e a dúvida daquele ano acaba.
Como se prova: tests/test_regras_do_edital.py confere a regra com os quatro decretos.

Fontes, abertas direto em 27/12/2026:
- nacionais: Lei 662/1949, com a redação da Lei 10.607/2002, Lei 6.802/1980 (12/10) e Lei 14.759/2023 (20/11), em planalto.gov.br/ccivil_03/leis;
- estadual: Constituição do Estado de Minas Gerais, art. 256, inciso I, em almg.gov.br. A data magna é 21/04, a mesma de Tiradentes, e não há outro feriado estadual;
- municipais: Lei 3.484/2001, em legislacao.contagem.mg.gov.br/legislacao/view/207319. O dia 08/12 estava nela e foi revogado pela Lei 4.930/2018. O dia 30/08 é da Lei 1.981/1989;
- pontos facultativos: Decreto 1.829/2026, em legislacao.contagem.mg.gov.br/legislacao/view/29675, e os de 2025 (1.471), 2024 e 2023 (807), no Diário Oficial de Contagem, edições 5983, 5721 e 5482.
O decreto de 2027 ainda não existia: a busca do Diário Oficial de Contagem, até a edição 6438, de 23/12/2026, não acha nenhum. O de 2026 saiu em 15/01/2026.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

DE_LEI = {(1, 1): "Confraternização Universal", (4, 21): "Tiradentes e data magna de Minas Gerais", (5, 1): "Dia do Trabalho", (8, 30): "Dia do Município de Contagem",
          (9, 7): "Independência do Brasil", (10, 12): "Nossa Senhora Aparecida", (11, 2): "Finados", (11, 15): "Proclamação da República", (11, 20): "Dia da Consciência Negra", (12, 25): "Natal"}
# quantos dias antes ou depois da Páscoa
DE_LEI_PELA_PASCOA = {-9: "Jubileu de Nossa Senhora das Dores", -2: "Sexta-feira da Paixão", 60: "Corpus Christi"}
TODO_ANO = {(12, 24): "Véspera do Natal", (12, 31): "Véspera do Ano Novo"}
TODO_ANO_PELA_PASCOA = {-48: "Carnaval", -47: "Carnaval", -46: "Quarta-feira de Cinzas", -3: "Quinta-feira Santa"}
DIA_DO_SERVIDOR = (10, 28)
# {ano: o que o decreto dele tem além de TODO_ANO}
DECRETOS = {2026: {date(2026, 1, 2): "Emenda do Ano Novo", date(2026, 4, 20): "Emenda de Tiradentes", date(2026, 6, 5): "Emenda de Corpus Christi", date(2026, 10, 30): "Dia do Servidor Público"}}


def pascoa(ano: int) -> date:
    a, b, c = ano % 19, ano // 100, ano % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    i = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * i) // 451
    return date(ano, (h + i - 7 * m + 114) // 31, (h + i - 7 * m + 114) % 31 + 1)


def pela_regra(ano: int) -> tuple[dict[date, str], dict[date, str]]:
    """O que se sabe do ano sem o decreto dele."""
    domingo = pascoa(ano)
    de_lei = {**{date(ano, *dia): nome for dia, nome in DE_LEI.items()}, **{domingo + timedelta(n): nome for n, nome in DE_LEI_PELA_PASCOA.items()}}
    certos = {**{date(ano, *dia): nome for dia, nome in TODO_ANO.items()}, **{domingo + timedelta(n): nome for n, nome in TODO_ANO_PELA_PASCOA.items()}, **de_lei}
    servidor = date(ano, *DIA_DO_SERVIDOR)
    duvida = {d + timedelta(1 if d.weekday() == 3 else -1): f"Emenda: {nome}" for d, nome in de_lei.items() if d.weekday() in (1, 3)}
    duvida |= {d: "Dia do Servidor Público" for d in (servidor, servidor + timedelta(4 - servidor.weekday())) if servidor.weekday() < 5}
    return certos, {d: nome for d, nome in duvida.items() if d not in certos}


@lru_cache(maxsize=16)
def sem_expediente(ano: int) -> tuple[dict[date, str], dict[date, str]]:
    """(os dias sem expediente, os dias em dúvida). Com o decreto do ano, não há dúvida."""
    certos, duvida = pela_regra(ano)
    return ({**certos, **DECRETOS[ano]}, {}) if ano in DECRETOS else (certos, duvida)
