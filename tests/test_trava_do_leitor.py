"""A função dos leitores recusa uma segunda rodada enquanto a primeira está viva (18/12/2026).

Caso de origem: o aws cli repetiu uma chamada que passou do tempo de leitura dele, e a leitura dos documentos rodou três vezes
ao mesmo tempo. A trava é a tabela trava_do_leitor, na função do banco do piloto de verdade sobre o Postgres de teste."""
from __future__ import annotations

import pytest

from carga_mapa import pncp
from contato import compras_leitor, trava_do_leitor
from contato.lambdas import EventoInvalido, compras_banco, compras_leitor as lambda_leitor
from test_compras_leitor import Portal, cliente, con, pedir, prefeitura_sem_pdf_dos_anos_lidos  # noqa: F401 - fixtures


def test_a_trava_so_tem_uma_dona_ate_soltar_e_vence_sozinha(con):
    assert trava_do_leitor.pegar(con, "leitor", "a", 60) == {"pegou": True, "dono": "a"}
    assert trava_do_leitor.pegar(con, "leitor", "b", 60) == {"pegou": False, "dono": "a"}
    assert trava_do_leitor.soltar(con, "leitor", "b") == {"soltou": False}  # só a dona solta
    assert trava_do_leitor.soltar(con, "leitor", "a") == {"soltou": True}
    assert trava_do_leitor.pegar(con, "leitor", "b", 60)["pegou"] is True
    con.execute("UPDATE trava_do_leitor SET ate = now() - interval '1 second' WHERE nome = 'leitor'")  # a dona caiu sem soltar
    assert trava_do_leitor.pegar(con, "leitor", "c", 60) == {"pegou": True, "dono": "c"}


@pytest.mark.parametrize("argumentos", [{"nome": "leitor", "dono": "a", "segundos": 5}, {"nome": "leitor", "dono": "a", "segundos": True},
                                        {"nome": "leitor", "dono": "", "segundos": 60}, {"nome": "leitor", "dono": "a"}])
def test_a_operacao_da_trava_recusa_pedido_fora_do_formato(con, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "trava_do_leitor.pegar", argumentos)


def _prepara(monkeypatch, pedir, portal):
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "cliente_contratos", lambda: cliente(portal))
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", prefeitura_sem_pdf_dos_anos_lidos)


def test_segunda_rodada_com_a_primeira_viva_e_recusada_sem_ler_nada_e_a_trava_solta_no_fim(con, pedir, monkeypatch):
    portal = Portal()
    _prepara(monkeypatch, pedir, portal)
    evento = {"op": "compras.ler", "hoje": "2026-12-18", "modalidades": [6]}

    assert trava_do_leitor.pegar(con, "leitor", "rodada-viva", 600)["pegou"]  # a primeira rodada, ainda no ar
    with pytest.raises(RuntimeError, match="rodada do leitor em andamento"):
        lambda_leitor.handler(evento)
    assert portal.urls == []  # a recusada não pediu nada ao portal

    trava_do_leitor.soltar(con, "leitor", "rodada-viva")
    assert lambda_leitor.handler(evento)["resultado"]["compras_novas"] == 50
    assert con.execute("SELECT ate < now() AS solta FROM trava_do_leitor WHERE nome = 'leitor'").fetchone()["solta"] is True
    assert lambda_leitor.handler(evento)["ok"] is True  # a rodada seguinte, já com a trava solta, roda


def test_rodada_que_falha_solta_a_trava(con, pedir, monkeypatch):
    _prepara(monkeypatch, pedir, Portal())
    with pytest.raises(RuntimeError):
        lambda_leitor.handler({"op": "compras.ler", "sql": "x"})
    assert trava_do_leitor.pegar(con, "leitor", "outra", 60)["pegou"] is True
