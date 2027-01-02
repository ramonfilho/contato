"""A compra aberta fica salva, e a pessoa continua de onde parou, num navegador de verdade (contato/onde_parou.py). Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
import re
from urllib.parse import quote

import pytest

from tests.test_espera_no_navegador import navegador  # noqa: F401
from tests.test_pacote_no_navegador import Pessoa, _vence, casa, expect  # noqa: F401
from tests.test_telas_sem_corte_no_navegador import CHAVE, con  # noqa: F401


@pytest.mark.parametrize("largura", [1385, 390])
@pytest.mark.parametrize("quem", ["saude", "central"])
def test_abrir_sair_entrar_e_continuar_no_complete_o_pedido(casa, navegador, quem, largura):  # noqa: F811
    p = Pessoa(casa, navegador, quem, viewport={"width": largura, "height": 900})
    pg, continuar = p.pg, lambda: p.pg.locator(".linha-compra").first.get_by_role("link", name="Continuar a compra", exact=True)
    p.abrir("/pedido")
    if quem == "central":
        pg.evaluate("() => { const s = document.querySelector('select[name=secretaria]'); s.value = 'saude'; s.dispatchEvent(new Event('change', { bubbles: true })); }")
    p.escrever(1, "bola futsal", "100"), p.escrever(2, "propulsor da starship", "1")
    expect(pg.locator("#i_1-campo")).to_be_visible()
    pg.locator("tr[data-linha='2'] [data-outro-item]").click()
    pg.click("button[value=abrir]")
    pg.wait_for_url(re.compile("/completar"))
    numero, motivo = re.search(r"processo=(\d+)", pg.url)[1], "Para o campeonato das escolas."
    with pg.expect_response(lambda r: r.request.method == "POST" and "acao=rascunho" in (r.request.post_data or "") and "campeonato" in r.request.post_data):
        pg.locator("label[for=aconteceu-1]").click()                          # o clique escreve a frase pronta, e ela põe a dela no lugar
        pg.fill("textarea[name=motivo]", motivo)

    # quem sai e entra acha a compra na lista, com o que escreveu no nome, e volta à tela em que parou
    pg.click("form[data-ui-sair] button")
    pg.wait_for_url(re.compile("/entrar"))
    p.entrar(quem)
    linha = pg.locator(".linha-compra").first
    expect(linha.locator("strong").first).to_have_text("100 bola futsal e propulsor da starship")
    expect(linha).to_contain_text("Etapa 1 de 9"), expect(linha).to_contain_text("Falta completar o pedido.")
    continuar().click()
    pg.wait_for_url(re.compile(rf"/completar\?processo={numero}$"))
    expect(pg.locator("textarea[name=motivo]")).to_have_value(motivo)

    # pela página da compra, o mesmo botão leva ao mesmo lugar
    p.abrir(f"/compra?processo={numero}")
    expect(pg.locator("h1")).to_have_text("O que foi pedido (2)"), expect(pg.locator(".fita a.nome")).to_have_text("100 bola futsal e propulsor da starship")
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pg.locator("#responder").get_by_role("link", name="Continuar", exact=True).click()
    pg.wait_for_url(re.compile("/completar"))

    # a sessão que cai sozinha
    p.ctx.clear_cookies()
    pg.reload()
    pg.wait_for_url(re.compile("/entrar"))
    p.entrar(quem)
    expect(pg.locator("h1")).to_have_text("Compras")
    expect(pg.locator(".grupo-compras:not([hidden]) h2").first).to_have_text("Sua última compra")
    continuar().click()
    pg.wait_for_url(re.compile(rf"/completar\?processo={numero}$"))
    expect(pg.locator("textarea[name=motivo]")).to_have_value(motivo)
    assert len(casa.le("SELECT 1 FROM processo")) == 1 and p.erros == []


def _pedido_aberto(casa, quem, secretaria, texto):  # noqa: F811
    with casa.vez:
        dono = casa.fonte.entrar(f"{quem}@teste.invalid", CHAVE)["usuario"]["id"]
        item = {"tipo": "material", "codigo": 1, "quantidade": "2", "texto": texto, "unidade": "unidade", "escolha": {"por": "pessoa", "para": texto}}
        return casa.fonte.abrir_pedido(dono, secretaria, [item], texto)["id"]


@pytest.mark.parametrize("largura", [1385, 390])
def test_quem_abre_o_link_de_uma_compra_fora_do_sistema_cai_nela(casa, navegador, largura):  # noqa: F811
    da_saude, da_educacao = _pedido_aberto(casa, "central", "saude", "bola"), _pedido_aberto(casa, "central", "educacao", "mesa")
    p = Pessoa(casa, navegador, "saude", entra=False, viewport={"width": largura, "height": 900})
    pg, link = p.pg, f"/compra?processo={da_saude}"
    p.abrir(link)
    pg.wait_for_url(re.compile("/entrar"))
    expect(pg.locator(".ui-faixa")).to_have_count(0)                         # nenhum tempo acabou
    pg.fill("#email", "saude@teste.invalid"), pg.fill("#senha", "senha errada 1"), pg.click("form button[type=submit]")
    expect(pg.locator("[role=alert]").first).to_contain_text("incorretos")
    p.entrar("saude")
    assert pg.url.endswith(link) and "bola" in pg.inner_text(".fita a.nome")           # a senha errada no caminho não perde o link

    # depois de sair, na mesma aba, outro link também vale, e o de outra secretaria responde como a compra que não existe
    pg.click("form[data-ui-sair] button")
    pg.wait_for_url(re.compile("/entrar"))
    vistas = []
    for numero in (da_educacao, 999999):
        p.abrir(f"/compra?processo={numero}")
        pg.wait_for_url(re.compile("/entrar"))
        p.entrar("saude")
        expect(pg.locator("h1")).to_have_text("Página não encontrada")
        vistas.append(pg.inner_text("main"))
        pg.click("form[data-ui-sair] button")
        pg.wait_for_url(re.compile("/entrar"))
    assert vistas[0] == vistas[1] and p.erros == []

    # o endereço montado para levar a outro site cai em Compras
    for fora in ("https://outro.invalid/compra?processo=1", "//outro.invalid/compra?processo=1", f"{pg.url.split('/entrar')[0]}/compra?processo={da_saude}"):
        p.abrir("/entrar?volta=" + quote(fora, safe=""))
        p.entrar("saude")
        expect(pg.locator("h1")).to_have_text("Compras")
        p.ctx.clear_cookies()
        pg.evaluate("sessionStorage.clear()")


@pytest.mark.parametrize("largura", [1385, 390])
@pytest.mark.parametrize("como", ["recarregou", "clicou", "o tempo acabou"])
def test_a_sessao_que_cai_no_meio_de_uma_compra_volta_a_lista_com_ela_no_alto(casa, navegador, como, largura):  # noqa: F811
    """A compra em que a pessoa estava não é a última que ela abriu, e mesmo assim é a que vai ao alto. O que ela escreveu espera na página dessa compra, e não aparece na de outra."""
    velha, nova = _pedido_aberto(casa, "central", "saude", "bola"), _pedido_aberto(casa, "central", "saude", "mesa")
    p = Pessoa(casa, navegador, viewport={"width": largura, "height": 900})
    pg = p.pg
    expect(pg.locator(".linha-compra").first).to_contain_text("mesa")
    p.abrir(f"/compra?processo={velha}")
    motivo = "O hospital ficou sem bola."
    if como == "o tempo acabou":
        pg.locator("[data-abre=campos-forma]").click()
        pg.locator("label[for=forma-emergencia]").click()
        pg.fill("#motivo-da-forma", motivo)
    p.ctx.clear_cookies()
    if como == "recarregou":
        pg.reload()
    elif como == "clicou":
        pg.locator("#responder").get_by_role("link", name="Continuar").click()
    else:
        pg.click("#campos-forma button[type=submit]")
    pg.wait_for_url(re.compile("/entrar"))
    expect(pg.locator(".ui-faixa")).to_contain_text("O seu tempo de acesso acabou.")
    p.entrar()
    expect(pg.locator("h1")).to_have_text("Compras")
    expect(pg.locator(".grupo-compras:not([hidden]) h2").first).to_have_text("Sua última compra")
    expect(pg.locator(".linha-compra").first).to_contain_text("bola")
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if como == "o tempo acabou":
        p.abrir(f"/compra?processo={nova}")
        assert pg.input_value("#motivo-da-forma") == "" and not pg.locator("#forma-emergencia").is_checked()
        p.abrir(f"/compra?processo={velha}")
        expect(pg.locator("#motivo-da-forma")).to_have_value(motivo)
        assert pg.locator("#forma-emergencia").is_checked()
    assert p.erros == []


def test_o_link_aberto_em_outra_aba_com_a_sessao_vencida_leva_a_compra(casa, navegador):  # noqa: F811
    numero = _pedido_aberto(casa, "central", "saude", "bola")
    p = Pessoa(casa, navegador)
    _vence(p, 1)
    p.aba()
    p.abrir(f"/compra?processo={numero}")
    p.pg.wait_for_url(re.compile("/entrar"))
    p.entrar()
    assert p.pg.url.endswith(f"/compra?processo={numero}") and p.erros == []
