"""O caminho inteiro de quem esqueceu a senha, no navegador (27/12/2026): entrar, esqueci a senha, código, senha nova e dentro do sistema. O banco é aberto com o usuário do ar,
e o e-mail é de mentira. As imagens vão para a pasta de CONTATO_TESTE_IMAGENS, quando ela existe."""
import importlib.util
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from contato import tela_da_senha_esquecida as paginas  # noqa: E402
from contato import tela_do_piloto as tela  # noqa: E402
from contato import tela_visual as visual  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402, F401
from tests.test_registro_de_acesso import CHAVE, con  # noqa: E402, F401
from tests.test_senha_esquecida import NOVA, _codigo, _errado, _passam, caixa, do_dono, equipe  # noqa: E402, F401

spec = importlib.util.spec_from_file_location("casa_da_senha", Path(__file__).resolve().parents[1] / "scripts/prova_das_telas/casa.py")
casa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(casa)


@pytest.fixture
def site(equipe, caixa):  # noqa: F811
    """O servidor da prova das telas, com o navegador seguindo os endereços e os cookies de verdade."""
    s = casa.Casa.__new__(casa.Casa)
    s.vez, s.gravou, s.pedidos, s.fonte = threading.RLock(), False, [], tela.fonte_direta(equipe)
    atende = lambda h: s._atende(h)  # noqa: E731
    porta = ThreadingHTTPServer(("127.0.0.1", 0), type("Porta", (BaseHTTPRequestHandler,), {"do_GET": atende, "do_POST": atende, "do_HEAD": atende, "log_message": lambda *_a: None}))
    threading.Thread(target=porta.serve_forever, daemon=True).start()
    s.raiz = f"http://127.0.0.1:{porta.server_port}{casa.BASE}"
    yield s
    porta.shutdown()
    porta.server_close()
    assert s.pedidos == []


@pytest.fixture(params=[390, 1385])
def pg(request, navegador, site):  # noqa: F811
    pagina = navegador.new_context(locale="pt-BR", viewport={"width": request.param, "height": 844}, reduced_motion="reduce", extra_http_headers={"x-visitante-bring": "200.1.2.3"}).new_page()
    pagina.set_default_timeout(10_000)
    return pagina


def _olha(pg, nome):
    """O texto da página, que tem de caber na largura e não pode mandar tentar de novo."""
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), nome
    texto = pg.locator("main").inner_text()
    assert not re.search(r"tent(e|ar) (de novo|novamente|outra vez)", texto, re.I), nome
    if pasta := os.environ.get("CONTATO_TESTE_IMAGENS"):
        pg.screenshot(path=f"{pasta}/{os.environ.get('CONTATO_TESTE_NAVEGADOR', 'chromium')}_{pg.viewport_size['width']}_{nome}.png", full_page=True)
    return texto


def _entra(pg, site, email, senha):
    pg.goto(f"{site.raiz}/entrar")
    pg.fill("#email", email)
    pg.fill("#senha", senha)
    with pg.expect_navigation():
        pg.click("form button[type=submit]")


def _pede(pg, site, email):
    pg.goto(f"{site.raiz}/entrar")
    pg.click("text=Esqueci a senha")
    pg.wait_for_url("**/esqueci-a-senha")
    pg.fill("#email", email)
    with pg.expect_navigation():
        pg.click("form button[type=submit]")
    pg.wait_for_selector("#codigo")


def _troca(pg, codigo, nova=NOVA):
    pg.fill("#codigo", codigo)
    pg.fill("input[name=senha]", nova)
    pg.fill("input[name=senha2]", nova)
    with pg.expect_navigation():
        pg.click("form button[type=submit]")


def test_do_esqueci_a_senha_ate_dentro_do_sistema(pg, site, caixa):  # noqa: F811
    pg.goto(f"{site.raiz}/entrar")
    _olha(pg, "1_entrar")
    pg.click("text=Esqueci a senha")
    pg.wait_for_url("**/esqueci-a-senha")
    _olha(pg, "2_pedir")
    _pede(pg, site, "comum@teste.invalid")
    assert "em até 2 minutos" in _olha(pg, "3_codigo") and caixa[0][0] == "comum@teste.invalid"
    _troca(pg, _errado(_codigo(caixa)))
    assert paginas.CODIGO_ERRADO in _olha(pg, "4_codigo_errado")
    _troca(pg, _codigo(caixa))
    _olha(pg, "5_trocada")
    assert visual.SENHA_TROCADA in pg.locator("body").inner_text()       # o aviso fica fora do conteúdo, no lugar dos avisos do sistema
    _entra(pg, site, "comum@teste.invalid", NOVA)
    assert not pg.url.endswith("/entrar") and pg.locator("form[action$='/sair']").count() and _olha(pg, "6_dentro")


def test_o_codigo_incompleto_e_dito_na_pagina_e_a_troca_fecha_o_outro_computador(pg, site, navegador, caixa):  # noqa: F811
    outro = navegador.new_context(locale="pt-BR", extra_http_headers={"x-visitante-bring": "200.1.2.4"}).new_page()
    _entra(outro, site, "comum@teste.invalid", CHAVE)
    assert outro.locator("form[action$='/sair']").count()
    _pede(pg, site, "comum@teste.invalid")
    certo = _codigo(caixa)
    pg.fill("#codigo", certo[:2])
    pg.fill("input[name=senha]", NOVA)
    pg.fill("input[name=senha2]", NOVA)
    pg.click("form button[type=submit]")
    pg.wait_for_selector(f"text={paginas.SEIS_NUMEROS}")
    assert pg.input_value("input[name=senha]") == NOVA       # nada foi enviado, e a senha escrita continua no campo
    _olha(pg, "10_codigo_incompleto")
    _troca(pg, f"{certo[:3]} {certo[3:]}")                   # o espaço de quem copia não atrapalha
    assert pg.url.endswith("/entrar?feito=senha") or visual.SENHA_TROCADA in pg.locator("body").inner_text()
    outro.goto(f"{site.raiz}/compras")
    assert "/entrar" in outro.url


def test_codigo_vencido_e_email_sem_cadastro(pg, site, equipe, caixa):  # noqa: F811
    lidos = []
    for nome in ("comum", "ninguem"):
        _pede(pg, site, f"{nome}@teste.invalid")
        lidos.append(_olha(pg, f"7_pediu_{nome}").replace(nome, "x"))
        _passam(equipe, 16)
        _troca(pg, _codigo(caixa))
        lidos.append(_olha(pg, f"8_vencido_{nome}").replace(nome, "x"))
    assert lidos[:2] == lidos[2:] and paginas.CODIGO_ERRADO in lidos[1] and [c[0] for c in caixa] == ["comum@teste.invalid", paginas.CAIXA_DE_TESTE]


def test_conta_bloqueada_le_o_mesmo_que_o_email_sem_cadastro_e_sai_pela_senha_nova(pg, site, caixa):  # noqa: F811
    lidos = {}
    for nome in ("comum", "ninguem"):
        for _ in range(6):
            _entra(pg, site, f"{nome}@teste.invalid", "errada-teste-999")
        _entra(pg, site, f"{nome}@teste.invalid", CHAVE)
        lidos[nome] = _olha(pg, f"9_bloqueada_{nome}")
    assert lidos["comum"] == lidos["ninguem"] and tela.NAO_ENTROU in lidos["comum"]
    _pede(pg, site, "comum@teste.invalid")
    _troca(pg, _codigo(caixa))
    _entra(pg, site, "comum@teste.invalid", NOVA)
    assert pg.locator("form[action$='/sair']").count()
