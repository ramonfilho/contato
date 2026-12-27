"""O credor que sumiu do mês no portal da prefeitura fica zerado naquele mês, sem a linha ser apagada (Decisão 148, 23/12/2026)."""
from __future__ import annotations

import datetime as dt

from test_pagamentos_do_municipio import CSV, con, pedir  # noqa: F401 - fixtures

from contato import pagamentos_do_municipio as pm

PMMG = "POLÍCIA MILITAR DE MINAS GERAIS"
D1, D2, D3 = dt.date(2026, 12, 18), dt.date(2026, 12, 23), dt.date(2026, 12, 24)
SEM_PMMG = "\n".join(l for l in CSV.splitlines() if not l.startswith(f'"{PMMG}"')) + "\n"


class Fixo:
    """O portal que devolve sempre a mesma resposta, ou levanta o erro dado."""

    def __init__(self, resposta) -> None:
        self.resposta = resposta

    def dormir(self, segundos: float) -> None:
        pass

    def ler_mes(self, ano: int, mes: int) -> str:
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


def ler(resposta, pedir, dia, mes=1):  # noqa: F811
    return pm.ler_e_gravar(Fixo(resposta), pedir, dia, meses=[(2025, mes)])


def guardado(pedir):  # noqa: F811
    return {(l["mes"], l["credor"]): l for l in pedir("leitura.pagina", {"conjunto": "pagamentos_a_credor"})["linhas"]}


def test_o_que_sumiu_e_zerado_com_a_data_e_quem_continua_nao_muda(pedir):  # noqa: F811
    ler(CSV, pedir, D1)
    antes = guardado(pedir)
    r = ler(SEM_PMMG, pedir, D2)
    depois = guardado(pedir)
    assert r["meses"][0]["zerados"] == 1 and set(depois) == set(antes)  # nenhuma linha apagada
    linha, velha = depois[(1, PMMG)], antes[(1, PMMG)]
    assert (linha["pagamentos"], linha["valor_centavos"], linha["lido_em"]) == (0, 0, "2026-12-23")
    assert linha["naps"] == f"zerado em 2026-12-23, antes 3 pagamento(s), {velha['valor_centavos']} centavos, NAP {velha['naps']}"
    assert {k: v for k, v in depois.items() if k[1] != PMMG} == {k: v for k, v in antes.items() if k[1] != PMMG}


def test_reler_nao_troca_a_data_e_o_credor_que_volta_recupera_os_numeros(pedir):  # noqa: F811
    ler(CSV, pedir, D1)
    antes = guardado(pedir)[(1, PMMG)]
    ler(SEM_PMMG, pedir, D2)
    zerado = guardado(pedir)
    assert ler(SEM_PMMG, pedir, D3)["meses"][0]["zerados"] == 0 and guardado(pedir) == zerado
    r = ler(CSV, pedir, D3)
    volta = guardado(pedir)[(1, PMMG)]
    assert r["meses"][0]["mudados"] == 1 and {**volta, "lido_em": None} == {**antes, "lido_em": None}


def test_falha_de_leitura_e_mes_vazio_nao_zeram_ninguem(pedir):  # noqa: F811
    ler(CSV, pedir, D1)
    antes = guardado(pedir)
    for falha in (pm.PortalForaDoAr("o portal respondeu 504 a update"), pm.PortalRecusou("o portal respondeu 403 a update")):
        r = ler(falha, pedir, D2)
        assert not r["completo"] and r["meses"] == [] and guardado(pedir) == antes
    r = ler(CSV.replace("/01/2025\"\n", "/01/2024\"\n"), pedir, D2)  # só linha de outro mês: o mês é recusado
    assert r["com_alarme"] == ["2025-01"] and r["meses"] == [] and guardado(pedir) == antes
    for vazio in ("", CSV.splitlines()[0] + "\n"):  # sem linha
        assert ler(vazio, pedir, D2)["meses"][0]["zerados"] == 0 and guardado(pedir) == antes


def test_so_o_mes_relido_e_zerado(pedir):  # noqa: F811
    ler(CSV, pedir, D1)
    ler(CSV.replace("/01/2025\"\n", "/02/2025\"\n"), pedir, D1, mes=2)
    ler(SEM_PMMG, pedir, D2)
    depois = guardado(pedir)
    assert depois[(1, PMMG)]["pagamentos"] == 0 and depois[(2, PMMG)]["pagamentos"] == 3


def test_o_zerado_sai_das_somas_e_nao_prova_orgao(pedir):  # noqa: F811
    ler(CSV, pedir, D1)
    sem = "SECRETARIA DE ESTADO DA SAUDE"
    assert sem in {c["credor"] for c in pedir("pagamentos_do_municipio.sem_cnpj", {})["credores"]}
    r = ler("\n".join(l for l in CSV.splitlines() if not l.startswith(f'"{sem}"')) + "\n", pedir, D2)
    assert sem not in {c["credor"] for c in r["ligacao"]["sem_cnpj"] + r["ligacao"]["ligados"]}
    linha = {c["credor"]: c for c in pedir("pagamentos_do_municipio.sem_cnpj", {})["credores"]}[sem]
    assert (linha["pagamentos"], linha["valor_centavos"]) == (0, 0)
