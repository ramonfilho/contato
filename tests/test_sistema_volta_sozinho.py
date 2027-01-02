"""Quando o sistema não responde, a tela mostra que está abrindo, pergunta sozinha e volta sem pedir nada à pessoa (Ramon, 23/12/2026: "Um aviso de
tente novamente é inaceitável"). O envio que cai fica guardado na página, que o manda de novo sozinha. O navegador (tela.js) está em tests/test_pacote_no_navegador.py,
nos motores do Safari e do Chrome, e a gravação que acontece uma vez só, em tests/test_envio_unico.py."""
from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest

from contato import nuvem
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests.test_tela_do_piloto import BASE, SEGREDO, pedido

PEDE = re.compile(r"tent(e|ar|em) (de novo|novamente|outra vez|mais tarde)|abra a página de novo|envie outra vez|recarregue|atualize a página|em alguns (minutos|instantes)", re.I)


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
def test_o_envio_sem_numero_nao_e_refeito_e_leva_ao_que_ficou_gravado(fora, monkeypatch, rota, campos, volta, verifica, envio):
    """Sem o número (a página sem JavaScript) o banco não reconheceria o envio repetido."""
    monkeypatch.setattr(tela, "_envio_do_proprio_site", lambda evento: True)
    r = tela.handler(pedido(rota, "POST", campos, fora))
    b = _bloco(r["body"])
    assert r["statusCode"] == 503 and (b["volta"], b["verifica"]) == (BASE + volta, BASE + verifica)
    assert (visual.ENVIO_SEM_CONFIRMACAO in r["body"]) is envio and not PEDE.search(r["body"])


NUMERO = "3f1c9a52-7b0e-4f6d-9c1a-aa0000000001"


def _guardados(corpo):
    return [(html.unescape(k), html.unescape(v)) for k, v in re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', corpo)]


@pytest.mark.parametrize(("rota", "campos"), [
    ("/compra", {"processo": "5", "acao": "devolveu", "motivo": 'linha 1\r\nlinha "2" <b>', "ui_envio": NUMERO}), ("/pedido", {"acao": "abrir", "t_1": "bola", "pagina": "p1"}),
    ("/documento", {"processo": "5", "acao": "corrigir", "texto_da_parte": "ç" * 60_000, "ui_envio": NUMERO}), ("/compras-parecidas", {"processo": "5", "acao": "escolher", "ui_envio": NUMERO})])
def test_o_envio_que_cai_fica_guardado_na_pagina_com_todos_os_campos(fora, rota, campos):
    r = tela.handler(pedido(rota, "POST", campos, fora))
    b = _bloco(r["body"])
    limpos = tela._campos(urlencode(campos))          # os mesmos campos que a tela leu, já limpos
    assert set(limpos) == set(campos) and r["statusCode"] == 503 and _guardados(r["body"]) == [*limpos.items(), ("reenvio", "1")] and f'<form id="reenvio" method="post" action="{BASE}{rota}"' in r["body"]
    assert b["verifica"] == f"{BASE}/no-ar" and b["fora"] == visual.ENVIO_COM_O_SISTEMA_FORA and visual.ENVIO_GUARDADO in r["body"] and not PEDE.search(r["body"])
    assert 'http-equiv="refresh"' not in r["body"] and '<noscript><button class="br-button primary" type="submit">Enviar</button></noscript>' in r["body"]      # sem JavaScript, a página não troca sozinha


def test_a_senha_e_o_arquivo_nao_voltam_em_pagina_nenhuma(fora):
    r = tela.handler(pedido("/usuarios", "POST", {"nome": "Ana", "senha": "senha-digitada", "ui_envio": NUMERO}, fora))
    assert r["statusCode"] == 503 and "senha-digitada" not in r["body"] and _guardados(r["body"]) == []
    com_arquivo = {**pedido("/precos", "POST", None, fora), "headers": {"content-type": "multipart/form-data; boundary=x"},
                   "body": f'--x\r\nContent-Disposition: form-data; name="ui_envio"\r\n\r\n{NUMERO}\r\n--x--\r\n'}
    r = tela.handler(com_arquivo)
    assert r["statusCode"] == 503 and _guardados(r["body"]) == [] and tela._numero_do_envio(com_arquivo) == NUMERO


def test_sem_vaga_a_pagina_espera_sem_contar_e_com_o_sistema_de_pe_ela_para_na_terceira(fora, monkeypatch):
    """Sem vaga nada rodou, e a página espera o tempo que for. O envio que cai com o sistema de pé pode cair sempre, e a página não insiste sem fim."""
    campos = {"processo": "5", "acao": "devolveu", "ui_envio": NUMERO}
    junto = {"headers": {"x-requested-with": "interface"}}
    for vezes, guarda in ((0, True), (2, True), (3, False)):
        r = tela.handler(pedido("/compra", "POST", {**campos, "reenvio": str(vezes)}, fora))
        assert dict(_guardados(r["body"])).get("reenvio") == (str(vezes + 1) if guarda else None)
        r = tela.handler({**pedido("/usuarios", "POST", {**campos, "reenvio": str(vezes)}, fora), **junto})
        assert r["statusCode"] == 503 and json.loads(r["body"]) == {"aviso": visual.SAI_SOZINHO if guarda else visual.NAO_CONFIRMOU} and not PEDE.search(r["body"])

    def cheio(op, argumentos, leitura_s=None):
        raise tela.SemVaga("HTTP 429: todas as copias ocupadas")
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: tela.Fonte(cheio))
    r = tela.handler(pedido("/compra", "POST", {**campos, "reenvio": "3"}, fora))
    assert dict(_guardados(r["body"]))["reenvio"] == "3"
    assert json.loads(tela.handler({**pedido("/usuarios", "POST", {**campos, "reenvio": "9"}, fora), **junto})["body"]) == {"aviso": visual.SAI_SOZINHO}


def test_a_falta_de_vaga_se_distingue_da_queda(monkeypatch):
    """O 429 da nuvem e a conexão recusada pelo teto do banco dizem que a operação não rodou."""
    for resposta, classe in ((nuvem.FuncaoCheia("429"), tela.SemVaga), (nuvem.NuvemErro("a conexão caiu"), tela.FonteIndisponivel),
                             ({"ok": False, "erro": "FATAL: too many connections for role"}, tela.SemVaga), ({"ok": False, "erro": "outra coisa"}, tela.FonteIndisponivel)):
        def invocar(funcao, evento, resposta=resposta, **_):
            if isinstance(resposta, Exception):
                raise resposta
            return resposta
        monkeypatch.setattr(nuvem, "invocar", invocar)
        nuvem.esperar_vaga_ate(time.monotonic())
        with pytest.raises(tela.FonteIndisponivel) as pego:
            tela.fonte_pela_lambda("f")._chamar("ping", {})
        assert type(pego.value) is classe
    nuvem.esperar_vaga_ate(None)


def test_o_numero_de_um_envio_nunca_vai_na_gravacao_do_seguinte(monkeypatch):
    """A mesma cópia atende uma pessoa depois da outra."""
    vistos = []
    fonte = tela.Fonte(lambda op, argumentos: vistos.append((op, argumentos.get("envio"))) or {"feito": True})
    for numero in (NUMERO, None):
        fonte.comecar(numero)
        fonte.andar(1, 5, "pedido", "enviou", "secretaria"), fonte.compra(1, 5)
    assert vistos == [("compra.andar", NUMERO), ("compra.ler", None), ("compra.andar", None), ("compra.ler", None)]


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
    """Todo texto entre aspas dos arquivos da tela, menos os comentários e as descrições que citam a regra.
    Um aviso só fica de fora, o da IA que não respondeu na escolha do item (tela_visual.aviso_sem_ia): o texto dele foi aprovado pelo Ramon em 01/01/2027 ("2.2, Aprovo.")."""
    pasta = Path(tela.__file__).parent
    achados = []
    for arquivo in [*sorted(pasta.glob("tela_*.py")), pasta / "tela_estatica" / "tela.js"]:
        texto = re.sub(r'""".*?"""', "", arquivo.read_text(encoding="utf-8"), flags=re.S)
        # o aviso da recusa da IA diz quando e como tentar de novo, por decisão do Ramon (01/01/2027, às 18:14:57, entrada 1409 do registro). Só ele fica de fora
        texto = re.sub(r"^def aviso_sem_ia\(.*?(?=^def )", "", texto, flags=re.S | re.M) if arquivo.name == "tela_do_complemento.py" else texto
        achados += [(arquivo.name, linha.strip()[:120]) for linha in texto.splitlines() if PEDE.search(re.sub(r"(#|//) .*$", "", linha))]
    assert [a for a in achados if a[0] != "tela_visual.py" or "ia_sem_resposta.porque(sem_ia)" not in a[1]] == []
