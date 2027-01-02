"""A compra aberta fica salva, e a pessoa continua de onde parou, num navegador de verdade (contato/onde_parou.py). Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
import re

import pytest

from contato import onde_parou
from tests.test_espera_no_navegador import navegador  # noqa: F401
from tests.test_pacote_no_navegador import Pessoa, casa, expect  # noqa: F401
from tests.test_telas_sem_corte_no_navegador import con  # noqa: F401


@pytest.mark.parametrize("largura", [1385, 390])
@pytest.mark.parametrize("quem", ["saude", "central"])
def test_abrir_sair_entrar_e_continuar_no_complete_o_pedido(casa, navegador, quem, largura):  # noqa: F811
    p = Pessoa(casa, navegador, quem, viewport={"width": largura, "height": 900})
    pg, continuar = p.pg, lambda: p.pg.locator(".linha-compra").first.get_by_role("link", name="Continuar")
    p.abrir("/pedido")
    if quem == "central":
        pg.evaluate("() => { const s = document.querySelector('select[name=secretaria]'); s.value = 'saude'; s.dispatchEvent(new Event('change', { bubbles: true })); }")
    p.escrever(1, "bola futsal", "100"), p.escrever(2, "propulsor da starship", "1")
    expect(pg.locator("#i_1-campo")).to_be_visible()
    pg.locator("tr[data-linha='2'] [data-outro-item]").click()
    pg.click("button[value=abrir]")
    pg.wait_for_url(re.compile("/completar"))
    numero, motivo = re.search(r"processo=(\d+)", pg.url)[1], "Para o campeonato das escolas."
    with pg.expect_response(lambda r: r.request.method == "POST" and "acao=rascunho" in (r.request.post_data or "")):
        pg.fill("textarea[name=motivo]", motivo)

    # quem sai e entra acha a compra na lista, com o que escreveu no nome, e volta à tela em que parou
    pg.click("form[data-ui-sair] button")
    pg.wait_for_url(re.compile("/entrar"))
    p.entrar(quem)
    linha = pg.locator(".linha-compra").first
    expect(linha.locator("strong").first).to_have_text("100 bola futsal e propulsor da starship")
    expect(linha).to_contain_text("Etapa 2 de 9"), expect(linha).to_contain_text(onde_parou.CONFERIR)
    continuar().click()
    pg.wait_for_url(re.compile(rf"/completar\?processo={numero}$"))
    expect(pg.locator("textarea[name=motivo]")).to_have_value(motivo)

    # pela página da compra, o mesmo botão leva ao mesmo lugar
    p.abrir(f"/compra?processo={numero}")
    expect(pg.locator("h1")).to_have_text("100 bola futsal e propulsor da starship")
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pg.locator("#responder").get_by_role("link", name="Continuar").click()
    pg.wait_for_url(re.compile("/completar"))

    # a sessão que cai sozinha
    p.ctx.clear_cookies()
    pg.reload()
    pg.wait_for_url(re.compile("/entrar"))
    p.entrar(quem)
    expect(pg.locator("h1")).to_have_text("Compras")
    expect(pg.locator(".grupo-compras h2").first).to_have_text("Sua última compra")
    continuar().click()
    pg.wait_for_url(re.compile(rf"/completar\?processo={numero}$"))
    expect(pg.locator("textarea[name=motivo]")).to_have_value(motivo)
    assert len(casa.le("SELECT 1 FROM processo")) == 1 and p.erros == []
