"""A leitura que espera um portal de fora voltar (scripts/pendencia_de_portal.py, Decisão 341 de 28/12/2026), com o registro da nuvem e o portal de mentira.

Entrada: a resposta que o portal deu antes da publicação, rodadas inventadas do leitor dos pagamentos e um curl falso. O que acontece: cada teste monta
uma noite (portal fora antes do lote, fora só depois, falha nossa) e pergunta se a espera vale. Os últimos amarram a regra ao texto que o leitor de verdade escreve quando o portal cai.
Saída: a mudança no texto do leitor, no endereço do portal ou no nome do programa reprova aqui, em vez de desligar a regra calada."""
import importlib.util
import inspect
import io
import re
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
PLANO = compras_leitor._programa({"op": "plano.rotina", "modo": "mensal"})      # outra operação da mesma função, que não lê o portal da prefeitura


def rodada(minutos, estado="falhou", erro=CAIU_500, programa=PORTAL.programa):
    return programa, TROCA + timedelta(minutes=minutos), estado, erro if estado == "falhou" else ""


def curl(codigo="500", saida=0):
    pedidos = []

    def roda(comando, **_):
        pedidos.append(comando)
        return SimpleNamespace(returncode=saida, stdout=codigo, stderr="")
    return roda, pedidos


FORA_ANTES = ("00:43:10", True, "resposta 500")


def decide(*rodadas, antes=FORA_ANTES, codigo="500", saida=0):
    roda, pedidos = curl(codigo, saida)
    vale, frase = espera.decide(PORTAL, antes, rodadas, TROCA, lambda: espera.pergunta(PORTAL, roda))
    return vale, frase, len(pedidos)


def test_portal_fora_na_pergunta_de_antes_vale_mesmo_com_a_ultima_rodada_do_relogio_certa():
    """A noite de 28/12/2026: a rodada das 22:58 deu certo, o portal caiu depois dela, e o lote 33 saiu às 00:43 com ele já fora."""
    vale, frase, pedidos = decide(rodada(-112, "ok"), rodada(11))
    assert vale and pedidos == 1
    assert "às 00:43:10, logo antes da publicação" in frase and frase.count("resposta 500") == 2 and PORTAL.a_mao in frase
    assert "a versão nova foi chamada às 01:01 e caiu com erro 500 e erro 503" in frase


def test_vale_mesmo_sem_ninguem_chamar_a_versao_nova():
    vale, frase, _ = decide(antes=("00:43:10", True, "tempo esgotado"), codigo="000", saida=28)
    assert vale and "a versão nova ainda não foi chamada" in frase and frase.count("tempo esgotado") == 2


@pytest.mark.parametrize("antes, motivo", [
    (("00:43:10", False, "resposta 200"), "não estava fora"),             # o portal só caiu depois do lote
    (("00:43:10", False, "o pedido não chegou ao portal, erro 6 do curl"), "não estava fora"),
    (None, "ninguém perguntou")])                                         # o lote que saiu pelo roteiro antigo
def test_sem_o_portal_fora_na_pergunta_de_antes_nao_vale_mesmo_com_a_rodada_de_antes_caida(antes, motivo):
    vale, frase, pedidos = decide(rodada(-60), rodada(11), antes=antes)
    assert not vale and motivo in frase and pedidos == 0


@pytest.mark.parametrize("rodadas, motivo", [
    ((rodada(11, erro=NOSSA),), "caiu por outro motivo"),                           # falha nossa na versão nova, com o portal fora
    ((rodada(11, erro=NOSSA), rodada(250)), "caiu por outro motivo"),               # a queda do portal que veio depois não esconde a nossa
    ((rodada(11, erro=CAIU_TEMPO), rodada(50, "rodando")), "ainda não terminou")])
def test_falha_nossa_ou_rodada_aberta_na_versao_nova_nao_vale(rodadas, motivo):
    vale, frase, pedidos = decide(*rodadas)
    assert not vale and motivo in frase and pedidos == 0


@pytest.mark.parametrize("do_plano, dito", [
    (rodada(5, erro=NOSSA, programa=PLANO), "caiu por outro motivo"),
    (rodada(30, erro=NOSSA, programa=PLANO), "caiu por outro motivo"),              # a ordem das duas quedas não muda nada
    (rodada(5, erro=CAIU_500, programa=PLANO), "caiu por outro motivo"),            # nem o texto do portal vale, porque o plano não lê o portal da prefeitura
    (rodada(5, "rodando", programa=PLANO), "ainda não terminou")])
def test_falha_da_rotina_do_plano_na_versao_nova_segura_mesmo_com_o_portal_fora(do_plano, dito):
    vale, frase, pedidos = decide(rodada(11), do_plano)
    assert not vale and pedidos == 0 and "em plano.rotina mensal" in frase and dito in frase


@pytest.mark.parametrize("do_plano", [(), (rodada(-5, erro=NOSSA, programa=PLANO),), (rodada(5, "ok", programa=PLANO),)])
def test_so_com_o_portal_fora_a_publicacao_segue(do_plano):
    """Sem rodada da rotina do plano, com a falha dela na versão velha ou com ela certa, só falta o portal."""
    vale, frase, pedidos = decide(rodada(11), *do_plano)
    assert vale and pedidos == 1 and "caiu com erro 500" in frase


def test_a_pergunta_de_antes_sai_numa_linha_com_a_hora_e_a_conferencia_le_a_mesma_linha(capsys):
    for codigo, saida, lida in (("500", 0, (True, "resposta 500")), ("000", 28, (True, "tempo esgotado")), ("200", 0, (False, "resposta 200"))):
        roda, pedidos = curl(codigo, saida)
        espera.pergunta_antes_de_publicar(roda)
        linha = capsys.readouterr().out
        assert len(pedidos) == 1 and linha.count("\n") == 1 and re.match(r"\d\d:\d\d:\d\d ", linha)
        assert espera.de_antes([linha + "00:43:12 Começa a publicação do lote 33, pacote 475.\n"], "33", LEITOR) == (linha[:8], *lida)


def test_vale_a_pergunta_da_ultima_publicacao_do_lote():
    fora, no_ar = (espera.linha_da_pergunta(LEITOR, h, f, r) for h, f, r in (("00:40:00", True, "resposta 500"), ("06:10:00", False, "resposta 200")))
    comeco = "00:43:12 Começa a publicação do lote 33, pacote 475."
    assert espera.de_antes([f"{fora}\n{comeco}", f"{no_ar}\n{comeco}"], "33", LEITOR)[0] == "06:10:00"
    assert espera.de_antes([f"{fora}\nPAREI: os testes não estão verdes.", comeco], "33", LEITOR) is None      # a da rodada que parou não passa para a outra
    assert espera.de_antes([f"{comeco}\n{fora}"], "33", LEITOR) is None                                       # a feita depois do começo não é de antes
    assert espera.de_antes([f"{fora}\n{comeco}"], "3", LEITOR) is None and espera.de_antes([], "33", LEITOR) is None


@pytest.mark.parametrize("codigo, saida", [("200", 0), ("302", 0), ("403", 0), ("429", 0), ("000", 6), ("000", 7)])
def test_portal_que_responde_ou_pedido_que_nem_chega_nao_vale(codigo, saida):
    vale, frase, pedidos = decide(rodada(11), codigo=codigo, saida=saida)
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
    assert f"split_part(job, ' ', 1) = '{LEITOR}'" in espera.consulta(PORTAL, "t") and PLANO.split()[0] == LEITOR      # todas as operações da função
    relogio = (Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform" / "compras_leitor.tf").read_text(encoding="utf-8")
    assert [f"{int(h):02d}:00" for h in re.search(r'"cron\(0 ([\d,]+) \* \* \? \*\)"', relogio)[1].split(",")] == re.findall(r"\d\d:00", PORTAL.agenda)
