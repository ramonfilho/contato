"""As quatro saídas da página do pedido, num navegador de verdade: o botão Sair, recarregar, sair pelo menu e a sessão que vence. Em todas a pessoa sai logo depois de
escrever, antes dos 2 segundos em que a página grava sozinha, e encontra o texto quando volta (28/12/2026)."""
from __future__ import annotations

import re
import time

import pytest

pytest.importorskip("playwright.sync_api")

from tests.site_da_compra_apoio import CHAVE  # noqa: E402
from tests.test_compra_no_navegador import Pessoa, _abre_o_pedido, site  # noqa: E402,F401 - a pessoa que usa o sistema e o site inteiro no computador
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

TEXTO = "O motivo que ela escreveu e não confirmou."


@pytest.fixture
def completando(navegador, site):  # noqa: F811
    defeitos: list[str] = []
    p = Pessoa(navegador, site, "saude", 1280, defeitos)
    _abre_o_pedido(p, central=False)
    p.pagina_dela = p.pg.url.split("&")[0]
    p.pg.locator("label[for=aconteceu-1]").click()          # o clique traz a frase pronta, e ela escreve por cima
    return p


def _entra_de_novo(p):
    p.pg.wait_for_url(re.compile("/entrar"))
    p.pg.fill("input[name=email]", "saude@teste.invalid")
    p.pg.fill("input[type=password]", CHAVE)
    p.pg.keyboard.press("Enter")
    p.pg.locator(".linha-compra").first.get_by_role("link", name="Continuar").click()      # ela cai em Compras, com essa compra no alto (Decisão 417)
    p.pg.wait_for_url(re.compile(r"/completar\?processo="))


def _sai(p, como):
    if como == "o botão Sair":          # o "Deixar para depois" saiu da página (02/01/2027), e quem para no meio clica em Sair
        p.pg.get_by_role("button", name="Sair").or_(p.pg.get_by_role("link", name="Sair")).first.click()
        _entra_de_novo(p)
        return
    elif como == "menu":
        p.pg.locator("nav a, aside a").filter(has_text="Fornecedores").first.click()
        p.pg.wait_for_url(re.compile("/fornecedores"))
    elif como == "a sessão vence enquanto ela escreve":
        p.ctx.clear_cookies()
        _entra_de_novo(p)              # a página percebe sozinha, na gravação do rascunho
        return
    p.pg.wait_for_timeout(500)
    p.pg.goto(p.pagina_dela) if como != "recarregar" else p.pg.reload()


@pytest.mark.parametrize("como", ["o botão Sair", "recarregar", "menu", "a sessão vence enquanto ela escreve"])
def test_quem_sai_sem_confirmar_encontra_o_que_escreveu(completando, como):
    p = completando
    p.pg.fill("#motivo", TEXTO)
    _sai(p, como)
    p.pg.wait_for_function("t => document.querySelector('#motivo') && document.querySelector('#motivo').value === t", arg=TEXTO)
    p.pg.wait_for_timeout(1500)                      # a resposta do modelo, que chega depois, não troca o que é dela
    assert p.pg.input_value("#motivo") == TEXTO


def test_o_rascunho_abre_em_outro_aparelho_so_para_ela(completando, navegador, site):  # noqa: F811
    p = completando
    p.pg.fill("#motivo", TEXTO)
    with p.pg.expect_response(lambda r: r.request.method == "POST" and "acao=rascunho" in (r.request.post_data or ""), timeout=15000) as gravou:
        pass
    assert gravou.value.status == 200
    outro, colega = Pessoa(navegador, site, "saude", 1280, []), Pessoa(navegador, site, "central", 1280, [])
    outro.pg.goto(p.pagina_dela)
    colega.pg.goto(p.pagina_dela)
    assert outro.pg.input_value("#motivo") == TEXTO and "ainda não foi confirmado" in outro.pg.inner_text("#conteudo")
    assert colega.pg.input_value("#motivo") != TEXTO and "ainda não foi confirmado" not in colega.pg.inner_text("#conteudo")


def test_quem_confirma_com_a_sessao_vencida_volta_a_compra_com_o_texto(completando):
    """O endereço do envio não tem o número da compra, e mesmo assim ela vai ao alto de Compras."""
    p = completando
    p.pg.fill("#motivo", TEXTO)
    p.ctx.clear_cookies()
    p.pg.get_by_role("button", name="Avançar para a próxima etapa").click()
    _entra_de_novo(p)
    assert p.pg.get_by_text("Página não encontrada").count() == 0
    p.pg.wait_for_function("t => document.querySelector('#motivo').value === t", arg=TEXTO)


def test_quem_digita_sem_pausa_tambem_tem_o_rascunho_gravado(completando):
    """A espera de 2 segundos recomeçava a cada tecla, e quem escrevia um motivo longo sem parar não tinha nada no banco. O limite de 6 gravações por minuto continua."""
    p, foram = completando.pg, []
    p.on("request", lambda r: foram.append(time.monotonic()) if "acao=rascunho" in (r.post_data or "") else None)
    p.focus("#motivo")
    comecou = time.monotonic()
    while time.monotonic() - comecou < 23:
        p.keyboard.type("a obra ", delay=120)
    assert len(foram) == 2, foram                                    # aos 10 e aos 20 segundos, com ela ainda escrevendo
    assert foram[0] - comecou < 12 and foram[1] - foram[0] >= 9.9, foram
