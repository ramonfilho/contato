"""O aviso de lentidão (contato/aviso_de_lentidao.py): a tela anota a página lenta, e o toque de 5 em 5 minutos manda um e-mail só.

Entrada: linhas de registro de mentira, um relógio parado e a tela com uma resposta que demora. Nada fala com a nuvem.
O que acontece: cada teste confere quando o e-mail sai, o que ele diz e o que a tela escreve.
Saída: o aviso que se repete, que cala a primeira lentidão, que leva o texto da busca ao registro ou que derruba o toque das cópias reprova."""
import re
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import aviso_de_lentidao as aviso, copias_do_sentido, tela_do_piloto as tela
from contato.lambdas import compras_copia

RAIZ = Path(__file__).resolve().parents[1]
DEZ_E_CINCO = datetime(2027, 1, 4, 10, 5, tzinfo=aviso.BRASILIA).timestamp()
BUSCA = '[pagina-lenta] {"tela": "Busca geral", "s": 6.83}'
PEDIDO = '[pagina-lenta] {"tela": "Novo pedido", "s": 3.1}'
ESPERA = "[conexao] o teto estava cheio: esperou 4.07 s"


def roda(linhas, agora=DEZ_E_CINCO + 335, falha=None):
    enviados, lidos = [], []

    def ler(inicio, fim):
        lidos.append((inicio, fim))
        if falha:
            raise falha
        return [(t, x) for t, x in linhas if inicio <= t < fim]

    r = aviso.conferir(agora=lambda: agora, ler=ler, mandar=lambda *m: enviados.append(m))
    return r, enviados, lidos


@pytest.fixture(autouse=True)
def topico(monkeypatch):
    monkeypatch.setenv(aviso.VARIAVEL_DO_TOPICO, "arn:de:mentira")


def test_a_primeira_lentidao_manda_um_email_com_os_numeros():
    r, enviados, lidos = roda([(DEZ_E_CINCO + 1, BUSCA), (DEZ_E_CINCO + 2, BUSCA), (DEZ_E_CINCO + 299, PEDIDO), (DEZ_E_CINCO + 3, ESPERA)])
    assert r == {"nos_5_minutos": 4, "nos_30_antes": 0, "mandou": True} and lidos == [(DEZ_E_CINCO - 1800, DEZ_E_CINCO + 300)]
    [(assunto, corpo)] = enviados
    assert assunto == "Sistema de compras de Contagem lento agora"
    assert "ficou lento entre 10:05 e 10:10 de 04/01/2027" in corpo
    assert "3 páginas passaram de 3 segundos, e a mais demorada levou 6,8. As telas: Busca geral (2), Novo pedido (1)." in corpo
    assert "1 consulta esperou uma vaga no banco de dados" in corpo and "4,1 segundos" in corpo and "mais gente usando" in corpo


def test_so_a_espera_por_vaga_avisa_que_o_uso_chegou_perto_do_limite():
    _, [(assunto, corpo)], _ = roda([(DEZ_E_CINCO + 3, ESPERA)])
    assert assunto == "Sistema de compras de Contagem perto do limite de uso" and "chegou perto do limite de uso" in corpo and "páginas" not in corpo


@pytest.mark.parametrize("linhas", [
    [],
    [(DEZ_E_CINCO - 1, BUSCA), (DEZ_E_CINCO + 1, BUSCA)],            # a lentidão que continua
    [(DEZ_E_CINCO - 1799, ESPERA), (DEZ_E_CINCO + 1, BUSCA)],        # faz menos de 30 minutos
    [(DEZ_E_CINCO - 10, BUSCA)],                                      # já passou
])
def test_nao_manda_quando_nao_ha_nada_novo(linhas):
    r, enviados, _ = roda(linhas)
    assert r["mandou"] is False and enviados == []


def test_a_mesma_pagina_lenta_entra_em_um_toque_so():
    linhas = [(DEZ_E_CINCO + 299.9, BUSCA)]
    assert [roda(linhas, agora=DEZ_E_CINCO + s)[0]["mandou"] for s in (35, 335, 635)] == [False, True, False]


def test_o_erro_vai_ao_registro_e_nao_sobe(capsys):
    r, enviados, _ = roda([], falha=RuntimeError("AccessDenied"))
    assert r == {"erro": "RuntimeError: AccessDenied"} and enviados == [] and "[aviso-de-lentidao]" in capsys.readouterr().out


def test_o_email_segue_a_escrita_do_ramon_e_o_assunto_cabe_no_sns():
    for assunto, corpo in (aviso.email([BUSCA, ESPERA], DEZ_E_CINCO), aviso.email([PEDIDO], DEZ_E_CINCO), aviso.email([ESPERA], DEZ_E_CINCO)):
        assert assunto.isascii() and len(assunto) < 100 and "\n" not in assunto
        assert not re.search("[;\u2013\u2014]", corpo)


@pytest.mark.parametrize("rota, acao, segundos, anota", [
    ("/busca", "", 2.71, True), ("/busca", "", 2.7, False), ("/compras-parecidas", "buscar", 5.0, True), ("/compras-parecidas", "de_fora", 9.0, False),
    ("/compras-parecidas", "conferir", 9.0, False), ("/fornecedores", "outros_orgaos", 9.0, False), ("/no-ar", "", 9.0, False)])
def test_so_conta_o_pedido_em_que_a_pessoa_espera(rota, acao, segundos, anota, capsys):
    aviso.anotar(rota, acao, segundos)
    assert ("[pagina-lenta]" in capsys.readouterr().out) is anota


@pytest.mark.parametrize("cai", [False, True])
def test_a_tela_anota_a_pagina_lenta_sem_o_texto_da_pessoa(cai, monkeypatch, capsys):
    comeco = [100.0]                                  # a primeira leitura do relógio é a da chegada do pedido
    monkeypatch.setattr(tela, "time", SimpleNamespace(monotonic=lambda: comeco.pop() if comeco else 106.83, time=time.time))      # só o relógio da tela
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, "s" * 32)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "banco")
    monkeypatch.setattr(tela, "repasse_confere", lambda *a: True)
    monkeypatch.setattr(tela, "_fonte_do_container", lambda f: None)

    def tratar(*a, **k):
        if cai:
            raise tela.FonteIndisponivel("o teto estava cheio")
        return {"statusCode": 200}

    monkeypatch.setattr(tela, "tratar", tratar)
    r = tela.handler({"rawPath": f"{tela.BASE_PADRAO}/busca", "rawQueryString": "q=segredo", "requestContext": {"http": {"method": "GET"}}})
    dito = capsys.readouterr().out
    assert r["statusCode"] == (503 if cai else 200) and BUSCA in dito and "segredo" not in dito


def test_o_toque_confere_a_lentidao_mesmo_quando_as_copias_sao_recusadas(monkeypatch):
    ordem = []
    monkeypatch.setattr(aviso, "conferir", lambda: ordem.append("aviso"))

    def recusa():
        ordem.append("copias")
        raise copias_do_sentido.CopiasRecusadas("banco: 403")

    monkeypatch.setattr(copias_do_sentido, "acordar", recusa)
    with pytest.raises(copias_do_sentido.CopiasRecusadas):
        compras_copia.handler({"op": "copias_do_sentido.acordar"})
    assert ordem == ["aviso", "copias"]


def test_a_nuvem_deixa_ler_os_dois_registros_e_mandar_no_topico_que_ja_existe():
    tf = (RAIZ / "carga_mapa/terraform/compras_copia.tf").read_text(encoding="utf-8")
    le = tf[tf.index('"LeOQueFicouLento"'):tf.index('"MandaOAvisoDeLentidao"')]
    assert 'actions   = ["logs:FilterLogEvents"]' in le and "log_group.compras_tela.arn" in le and "log_group.compras_banco.arn" in le and '"*"' not in le
    assert "CONTATO_TOPICO_DO_ALERTA  = aws_sns_topic.alerta.arn" in tf
    from contato import conexao_da_funcao
    fonte = Path(conexao_da_funcao.__file__).read_text(encoding="utf-8")
    assert f"{aviso.ESPERA} " in fonte                # a frase que ele procura é a que a função do banco escreve
    copias = {f.nome for f in copias_do_sentido.FUNCOES.values()}
    assert {r.removeprefix("/aws/lambda/") for r in aviso.REGISTROS} <= copias
