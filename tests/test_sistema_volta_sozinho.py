"""Quando o sistema não responde, a tela mostra que está abrindo, pergunta sozinha e volta sem pedir nada à pessoa (Ramon, 23/12/2026: "Um aviso de
tente novamente é inaceitável"). O navegador (tela.js) foi conferido à parte, no Chromium sem janela."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests.test_tela_do_piloto import BASE, SEGREDO, pedido

PEDE = re.compile(r"tent(e|ar|em) (de novo|novamente|outra vez|mais tarde)|abra a página de novo|envie outra vez|recarregue|atualize a página|em alguns (minutos|instantes)", re.IGNORECASE)


@pytest.fixture
def fora(monkeypatch):
    """A tela configurada, com a função do banco que não responde."""
    def chamar(op, argumentos):
        raise tela.FonteIndisponivel(f"{op}: tempo esgotado")
    for nome, valor in ((tela.VARIAVEL_SEGREDO, SEGREDO), (tela.VARIAVEL_FUNCAO, "banco"), (tela.VARIAVEL_BASE, BASE)):
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(tela, "repasse_confere", lambda evento, segredo: True)
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: tela.Fonte(chamar))
    return tela.abrir_sessao(SEGREDO, 7, None)


def _bloco(corpo):
    return dict(re.findall(r'data-(volta|verifica|fora)="([^"]*)"', corpo))


def test_a_leitura_que_cai_volta_sozinha_para_o_mesmo_endereco(fora):
    r = tela.handler({**pedido("/busca", sessao=fora), "rawQueryString": "q=caf%C3%A9&x=1"})
    b = _bloco(r["body"])
    assert r["statusCode"] == 503 and b["volta"] == b["verifica"] == f"{BASE}/busca?q=caf%C3%A9&amp;x=1" and b["fora"] == visual.FORA_DO_AR
    assert visual.ABRINDO in r["body"] and visual.ENVIO_SEM_CONFIRMACAO not in r["body"] and not PEDE.search(r["body"])
    assert '<noscript><meta http-equiv="refresh"' in r["body"]


def test_a_pagina_que_volta_nao_pergunta_pela_busca_inteira(fora):
    """O clique em Compras parecidas pede lista=1. A pergunta de 3 em 3 segundos vai ao endereço comum, que não busca nada."""
    r = tela.handler({**pedido("/compras-parecidas", sessao=fora), "rawQueryString": "processo=5&lista=1"})
    b = _bloco(r["body"])
    assert r["statusCode"] == 503 and b["volta"] == b["verifica"] == f"{BASE}/compras-parecidas?processo=5"


@pytest.mark.parametrize(("rota", "campos", "volta", "verifica", "envio"), [
    ("/pedido", {}, "/compras", "/compras", True), ("/usuarios", {}, "/usuarios", "/usuarios", True),
    ("/compras-parecidas", {"processo": "5", "tipo": "edital", "forma": "<x>", "acao": "escolher"}, "/compras-parecidas?processo=5&amp;tipo=edital",
     "/compras-parecidas?processo=5&amp;tipo=edital", True),
    ("/entrar", {"email": "a@b.invalid", "senha": "x"}, "/entrar", "/no-ar", False)])
def test_o_envio_que_cai_nao_e_refeito_e_leva_ao_que_ficou_gravado(fora, monkeypatch, rota, campos, volta, verifica, envio):
    monkeypatch.setattr(tela, "_envio_do_proprio_site", lambda evento: True)
    r = tela.handler(pedido(rota, "POST", campos, fora))
    b = _bloco(r["body"])
    assert r["statusCode"] == 503 and (b["volta"], b["verifica"]) == (BASE + volta, BASE + verifica)
    assert (visual.ENVIO_SEM_CONFIRMACAO in r["body"]) is envio and not PEDE.search(r["body"])


def test_no_ar_responde_so_quando_o_banco_responde(fora, monkeypatch):
    assert tela.handler(pedido("/no-ar"))["statusCode"] == 503
    pedidos = []
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: tela.Fonte(lambda op, a: pedidos.append((op, a)) or {"ping": 1}))
    r = tela.handler(pedido("/no-ar"))
    assert r["statusCode"] == 200 and r["body"] == "ok" and pedidos == [("ping", {})] and r["headers"]["cache-control"] == "no-store"


def test_nenhuma_resposta_da_tela_sai_com_502_nem_504():
    """A Cloudflare pode trocar a resposta 502 ou 504 pela página de erro dela, em inglês. O 503 passa como a tela o escreveu."""
    fontes = {a.name: re.sub(r"#.*", "", a.read_text(encoding="utf-8")) for a in Path(tela.__file__).parent.glob("*tela*.py")}
    assert "tela_do_piloto.py" in fontes and "tela_compras_parecidas.py" in fontes
    assert [nome for nome, texto in fontes.items() if re.search(r"\b50[24]\b", texto)] == []


def test_sem_configuracao_o_proprio_navegador_recarrega(monkeypatch):
    monkeypatch.delenv(tela.VARIAVEL_FUNCAO, raising=False)
    r = tela.handler(pedido("/processos"))
    assert r["statusCode"] == 503 and visual.FORA_DO_AR in r["body"] and not PEDE.search(r["body"])
    assert re.fullmatch(r"10;url=\S+/processos", r["headers"]["refresh"])


def test_nenhuma_tela_pede_para_tentar_de_novo():
    """Todo texto entre aspas dos arquivos da tela, menos os comentários e as descrições que citam a regra."""
    pasta = Path(tela.__file__).parent
    achados = []
    for arquivo in [*sorted(pasta.glob("tela_*.py")), pasta / "tela_estatica" / "tela.js"]:
        texto = re.sub(r'""".*?"""', "", arquivo.read_text(encoding="utf-8"), flags=re.DOTALL)
        achados += [(arquivo.name, linha.strip()[:120]) for linha in texto.splitlines() if PEDE.search(re.sub(r"(#|//) .*$", "", linha))]
    assert achados == []
