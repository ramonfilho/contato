"""A leitura que espera um portal de fora voltar (scripts/pendencia_de_portal.py, Decisão 341 de 28/12/2026), com o registro da nuvem e o portal de mentira.

Entrada: rodadas inventadas do leitor dos pagamentos e um curl falso. O que acontece: cada teste monta uma noite (portal fora antes do lote, fora só
depois, falha nossa) e pergunta se a espera vale. Os últimos amarram a regra ao texto que o leitor de verdade escreve quando o portal cai.
Saída: a mudança no texto do leitor, no endereço do portal ou no nome do programa reprova aqui, em vez de desligar a regra calada."""
import importlib.util
import inspect
import io
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import pagamentos_do_municipio as pagamentos
from contato.lambdas import compras_leitor

_spec = importlib.util.spec_from_file_location("pendencia_de_portal", Path(__file__).resolve().parents[1] / "scripts" / "pendencia_de_portal.py")
espera = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(espera)

LEITOR = "carga-mapa-compras-leitor"
PORTAL = espera.PORTAIS[LEITOR]
TROCA = datetime(2026, 12, 28, 0, 50, tzinfo=timezone(timedelta(hours=-3)))
COMECO = "RuntimeError: RuntimeError: " + PORTAL.comeco
CAIU_500 = COMECO + "2026-11: o portal respondeu 500 a pagamentosDespesas, em 3 tentativa(s) | 2026-12: o portal respondeu 503 a update, em 2 tentativa(s)"
CAIU_TEMPO = "TentaMaisTarde: " + PORTAL.comeco + "2026-12: o portal nao respondeu (TimeoutError), em 3 tentativa(s)"
NOSSA = "NameError: name 'campo' is not defined"


def rodada(minutos, estado="falhou", erro=CAIU_500):
    return TROCA + timedelta(minutes=minutos), estado, erro if estado == "falhou" else ""


def curl(codigo="500", saida=0):
    pedidos = []

    def roda(comando, **_):
        pedidos.append(comando)
        return SimpleNamespace(returncode=saida, stdout=codigo, stderr="")
    return roda, pedidos


def decide(*rodadas, codigo="500", saida=0):
    roda, pedidos = curl(codigo, saida)
    vale, frase = espera.decide(PORTAL, rodadas, TROCA, lambda: espera.pergunta(PORTAL, roda))
    return vale, frase, len(pedidos)


def test_portal_fora_antes_do_lote_vale_e_diz_a_hora_e_a_resposta():
    vale, frase, pedidos = decide(rodada(-900, "ok"), rodada(-60), rodada(11))
    assert vale and pedidos == 1
    assert "23:50 de 27/12" in frase and "erro 500 e erro 503" in frase and "resposta 500" in frase and PORTAL.a_mao in frase


def test_vale_mesmo_sem_ninguem_chamar_a_versao_nova():
    assert decide(rodada(-60, erro=CAIU_TEMPO), codigo="000", saida=28)[0]


@pytest.mark.parametrize("rodadas, motivo", [
    ((rodada(-112, "ok"), rodada(11)), "deu certo"),                      # o portal só caiu depois do lote: o caso do lote 33
    ((rodada(-60, erro=NOSSA), rodada(11)), "caiu por outro motivo"),     # antes do lote a falha já era nossa
    ((rodada(-5, "rodando"),), "ainda não terminou"),
    ((rodada(11),), "não há rodada"),
    ((rodada(-60), rodada(11, erro=NOSSA)), "caiu por outro motivo"),     # falha nossa na versão nova, com o portal fora
    ((rodada(-60), rodada(11, erro=NOSSA), rodada(250)), "caiu por outro motivo"),      # a queda do portal que veio depois não esconde a nossa
    ((rodada(-60), rodada(11, "rodando")), "ainda não terminou")])
def test_sem_a_prova_do_registro_nao_vale_e_o_portal_nem_e_perguntado(rodadas, motivo):
    vale, frase, pedidos = decide(*rodadas)
    assert not vale and motivo in frase and pedidos == 0


@pytest.mark.parametrize("codigo, saida", [("200", 0), ("302", 0), ("403", 0), ("429", 0), ("000", 6), ("000", 7)])
def test_portal_que_responde_ou_pedido_que_nem_chega_nao_vale(codigo, saida):
    vale, frase, pedidos = decide(rodada(-60), rodada(11), codigo=codigo, saida=saida)
    assert not vale and pedidos == 1 and "refaça a leitura" in frase


@pytest.mark.parametrize("motivo", [
    "2026-11: o portal respondeu 500 a pagamentosDespesas, em 3 tentativa(s) | 2026-12: gravado sem 1 linha(s) sem data de liberacao, NAP 9",
    "2026-12: o portal respondeu 403 a pagamentosDespesas, e os meses seguintes nao foram pedidos",
    "2026-12: o portal nao respondeu (URLError), em 3 tentativa(s)", "2026-12: a pagina do relatorio mudou: sem token ou sem o formulario de pagamentos", ""])
def test_so_a_queda_inteira_do_portal_conta(motivo):
    assert espera.do_portal(PORTAL, COMECO + motivo) is None


def test_a_pergunta_e_um_pedido_so_na_pagina_que_o_leitor_abre():
    roda, pedidos = curl("200")
    assert espera.pergunta(PORTAL, roda) == (False, "resposta 200")
    assert pedidos[0][0] == "curl" and pedidos[0][-1] == pagamentos.PORTAL + pagamentos.RELATORIO
    assert (espera.AGENTE, espera.ESPERA_S) == (pagamentos.AGENTE, pagamentos.TEMPO_DO_PEDIDO_S)


@pytest.mark.parametrize("falha, dito", [(urllib.error.HTTPError("https://p/relatorio/pagamentosDespesas", 500, "", None, io.BytesIO()), "erro 500"),
                                         (TimeoutError(), "tempo esgotado")])
def test_o_texto_e_o_que_o_leitor_de_verdade_escreve(falha, dito):
    def cai(*_, **__):
        raise falha
    portal = pagamentos.Portal(pagamentos.PORTAL, "1", dormir=lambda _: None)
    portal._opener = SimpleNamespace(open=cai)
    with pytest.raises(pagamentos.PortalForaDoAr) as erro:
        pagamentos._ler_mes_com_repeticao(portal, 2026, 12, None)
    assert espera.do_portal(PORTAL, f"{COMECO}2026-12: {erro.value}") == dito
    assert f'f"{PORTAL.comeco}{{motivo}}"' in inspect.getsource(compras_leitor)


def test_a_lista_e_curta_e_o_programa_e_o_do_relogio():
    assert list(espera.PORTAIS) == [LEITOR] and PORTAL.programa == compras_leitor.PAGAMENTOS_DO_DIA
    assert f"job = '{PORTAL.programa}'" in espera.consulta(PORTAL, "t")
