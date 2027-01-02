"""A abertura da tela feita à mão (scripts/prova_da_tela.py, Decisão 419 de 02/01/2027), com a nuvem e o site de mentira.

Entrada: a hora do passo da publicação, a hora da troca, a versão no ar e aberturas inventadas. O que acontece: cada teste monta uma manhã e pergunta se o lote pode fechar.
Saída: aceitar sem ninguém ter aberto a tela, ou com a abertura de outra versão, reprova aqui."""
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import tela_da_senha_esquecida as pagina

_spec = importlib.util.spec_from_file_location("prova_da_tela", Path(__file__).resolve().parents[1] / "scripts" / "prova_da_tela.py")
prova = importlib.util.module_from_spec(_spec)
sys.modules["prova_da_tela"] = prova      # o dataclass procura o módulo pelo nome
_spec.loader.exec_module(prova)

BR = timezone(timedelta(hours=-3))
PASSO = datetime(2027, 1, 2, 9, 51, 0, tzinfo=BR)
TROCA = datetime(2027, 1, 2, 10, 31, 16, tzinfo=BR)
VERSAO, OUTRA = "gMxCICB94I4LJvqnmQImVIZxaC+J+wiuLQuNDMiNvqQ=", "/vK9u1E0+j3ch1nZm8d7WEal9/A/FBLDPbTl21zQkh0="
HTML = "HTTP/2 200 \r\ncache-control: no-store\r\n\r\n<html><h1>Esqueci a senha</h1></html>"


def abertura(segundos=60, certa=True, versao=VERSAO, resposta="resposta 200"):
    return prova.Abertura(TROCA + timedelta(seconds=segundos), certa, resposta, versao)


def nuvem(site=HTML, versoes=(VERSAO, VERSAO), estado="Successful", saida=0):
    """O aws responde uma versão por chamada, e o curl responde o site."""
    fila, pedidos = list(versoes), []

    def roda(comando, **_):
        pedidos.append(comando[0])
        if comando[0] == "aws":
            return SimpleNamespace(returncode=0, stdout=json.dumps([fila.pop(0), estado]), stderr="")
        return SimpleNamespace(returncode=saida, stdout=site, stderr="")
    return roda, pedidos


def test_a_abertura_certa_depois_da_rodada_rapida_vale_com_a_hora_e_a_versao():
    """A manhã de 02/01/2027: a publicação provou a entrada às 09:51, a rodada rápida trocou a tela às 10:31:16, e a tela foi aberta à mão depois."""
    hora, frase = prova.decide(PASSO, TROCA, VERSAO, [abertura()])
    assert hora == TROCA + timedelta(seconds=60)
    assert "10:32:16" in frase and VERSAO[:12] in frase and "10:31:16" in frase


@pytest.mark.parametrize("aberturas", [[], [abertura(-60)], [abertura(5)], [abertura(versao=OUTRA)]], ids=["ninguem", "antes-da-troca", "junto-da-troca", "outra-versao"])
def test_sem_abertura_da_versao_no_ar_o_lote_continua_sem_conferir(aberturas):
    hora, frase = prova.decide(PASSO, TROCA, VERSAO, aberturas)
    assert hora is None and "ninguém abriu a tela nessa versão" in frase and "prova_da_tela.py" in frase


def test_a_ultima_abertura_e_a_que_manda():
    errada = abertura(120, certa=False, resposta="resposta 502")
    assert prova.decide(PASSO, TROCA, VERSAO, [abertura(60), errada])[0] is None
    assert prova.decide(PASSO, TROCA, VERSAO, [errada, abertura(180)])[0] == TROCA + timedelta(seconds=180)


def test_certa_e_errada_no_mesmo_segundo_nao_valem_em_nenhuma_ordem():
    certa, errada = abertura(60), abertura(60, certa=False, resposta="resposta 502")
    for ordem in ([certa, errada], [errada, certa]):
        assert prova.decide(PASSO, TROCA, VERSAO, ordem)[0] is None


def test_a_publicacao_que_nao_provou_a_tela_nao_se_salva_pela_abertura_a_mao():
    hora, frase = prova.decide(None, TROCA, VERSAO, [abertura()])
    assert hora is None and "não passou" in frase


def test_sem_rodada_rapida_a_abertura_a_mao_nao_entra():
    assert prova.decide(TROCA + timedelta(minutes=2), TROCA, VERSAO, [abertura()])[0] is None


def test_a_linha_escrita_e_a_linha_lida():
    casos = [abertura(), abertura(90, certa=False, resposta="resposta 200 sem o título da página")]
    assert prova.le("\n".join(["qualquer coisa", *map(prova.linha, casos), ""])) == casos


def test_abrir_certo_escreve_a_linha_e_sai_com_zero(tmp_path):
    roda, pedidos = nuvem()
    arquivo = tmp_path / "aberturas.txt"
    assert prova.principal(arquivo, roda) == 0
    assert pedidos == ["aws", "curl", "aws"]
    (lida,) = prova.le(arquivo.read_text(encoding="utf-8"))
    assert lida.certa and lida.versao == VERSAO


@pytest.mark.parametrize("caso, frase", [
    ({"site": HTML.replace("200", "502", 1)}, "resposta 502"),
    ({"site": HTML.replace("<h1>Esqueci a senha</h1>", "")}, "sem o título"),
    ({"site": HTML.replace("cache-control: no-store", "age: 60")}, "guardada pelo site"),
    ({"site": "", "saida": 28}, "erro 28 do curl"),
    ({"versoes": (VERSAO, OUTRA)}, "sendo trocada"),
    ({"estado": "InProgress"}, "sendo trocada"),
])
def test_o_que_nao_conta_como_tela_aberta(tmp_path, caso, frase):
    roda, _ = nuvem(**caso)
    arquivo = tmp_path / "aberturas.txt"
    assert prova.principal(arquivo, roda) == 1
    (lida,) = prova.le(arquivo.read_text(encoding="utf-8"))
    assert not lida.certa and frase in lida.resposta


def test_procura_le_o_arquivo_e_a_versao_que_esta_no_ar(tmp_path):
    arquivo = tmp_path / "aberturas.txt"
    assert prova.procura(PASSO, TROCA, arquivo, nuvem()[0])[0] is None      # ninguém abriu, e o arquivo nem existe
    arquivo.write_text(prova.linha(abertura()) + "\n", encoding="utf-8")
    assert prova.procura(PASSO, TROCA, arquivo, nuvem()[0])[0] == TROCA + timedelta(seconds=60)
    assert prova.procura(PASSO, TROCA, arquivo, nuvem(versoes=(OUTRA,))[0])[0] is None      # veio outra rodada rápida depois
    assert prova.procura(PASSO, TROCA, arquivo, nuvem(estado="InProgress")[0])[0] is None


@pytest.mark.parametrize("codigo, resposta", [(255, ""), (0, ""), (0, "null"), (0, "[null, null]"), (0, "{}")], ids=["erro", "vazia", "nula", "sem-versao", "outro-formato"])
def test_com_a_nuvem_fora_do_ar_nada_e_aceito_nem_anotado(tmp_path, codigo, resposta):
    """A abertura certa já está no arquivo, e mesmo assim não vale, porque ninguém sabe que versão está no ar. A recusa é uma frase, para as outras funções seguirem na lista."""
    arquivo = tmp_path / "aberturas.txt"
    arquivo.write_text(prova.linha(abertura()) + "\n", encoding="utf-8")
    antes = arquivo.read_text(encoding="utf-8")

    def fora(comando, **_):
        assert comando[0] == "aws", "sem a versão, o site nem é aberto"
        return SimpleNamespace(returncode=codigo, stdout=resposta, stderr="Could not connect to the endpoint URL" if codigo else "")
    hora, frase = prova.procura(PASSO, TROCA, arquivo, fora)
    assert hora is None and "a nuvem não disse que versão da tela está no ar" in frase
    assert prova.principal(arquivo, fora) == 1 and arquivo.read_text(encoding="utf-8") == antes


def test_a_pagina_aberta_e_a_de_verdade():
    """O título e o endereço amarrados à tela: mudar um dos dois reprova aqui, em vez de recusar toda abertura no ar."""
    assert prova.TITULO in pagina.pagina_do_pedido("")
    assert prova.PAGINA.endswith(pagina.ROTA)
