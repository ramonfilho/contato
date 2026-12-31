"""A compra de obra pelos botões da página, no celular e no computador, com os cliques de cada visita contados (31/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador sem janela. O que acontece: a secretaria pede a reforma de um telhado, troca o tipo, copia o recado e baixa os PDFs. Na segunda visita
ela informa os papéis que chegaram, no pior caso de cliques, e a folha baixa sozinha. Na terceira, o resto chega.
Saída: até 5 cliques em cada visita, e nenhuma peça cortada, botão morto ou erro de script. CONTATO_FOTOS guarda a foto de cada página. Digitar não conta como clique."""
from __future__ import annotations

import re

import pytest

from tests.test_compra_no_navegador import Pessoa, site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

pytest.importorskip("playwright.sync_api")
TETO = 5


class Conta(Pessoa):
    cliques = 0

    def aperta(self, nome, vai=""):
        self.cliques += 1
        return self.clica(nome, vai=vai)

    def liga(self, campo):
        self.cliques += 1
        self.pg.locator(f"label[for={campo}]").click()
        return self

    def visita(self):
        """Fecha a conta de uma visita, e começa a seguinte pela lista das compras."""
        feitos, self.cliques = self.cliques, 0
        self.pg.goto(self.site.raiz + "/compras")
        self.pg.wait_for_load_state()
        return feitos


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_obra_cabe_em_cinco_cliques_por_visita(navegador, site, largura):  # noqa: F811
    defeitos: list[str] = []
    p = Conta(navegador, site, "saude", largura, defeitos)
    pg = p.pg
    # 1ª visita: pede, confirma, troca o tipo e leva o recado e os PDFs
    p.aperta("Nova compra", vai="/pedido")
    pg.fill("#t_1", "reforma do telhado da escola")
    pg.fill("#n_1", "1")
    pg.press("#n_1", "Tab")
    pg.locator("[name=i_1]").first.wait_for(state="attached")
    p.aperta("Abrir pedido", vai=r"/completar\?processo=")
    if not pg.input_value("#endereco"):
        pg.fill("#endereco", "Rua Dois, 225, Centro")
    if not pg.locator("[name=dotacao][value^='1']:checked").count():
        pg.get_by_label("É registro de preços", exact=False).check()
    p.aperta("Confirmar e seguir", vai=r"/compra\?processo=")
    p.espera("Nesta compra, a engenharia traz o projeto e a planilha.").confere("obra pedida")
    p.aperta("É serviço de engenharia", vai="feito=tipo").espera("Tipo da compra: Serviço de engenharia").confere("tipo trocado")
    with pg.expect_download() as baixado:
        p.aperta("Copiar o recado e baixar os PDFs")
    assert baixado.value.suggested_filename.endswith(".zip")
    p.espera("Recado copiado.")
    assert "Projeto básico completo" in pg.input_value("#recado-da-obra") and "Rua Dois, 225" in pg.input_value("#recado-da-obra")
    assert p.visita() <= TETO

    # 2ª visita, no pior caso: três dos cinco papéis, um por um
    p.aperta("Abrir a compra", vai=r"/compra\?processo=")
    for papel in ("projeto", "planilha", "art"):
        p.liga(f"chegou_{papel}")
    assert not pg.is_checked("#chegou_tudo")
    for campo, valor in (("sei_da_obra", "2026.01.123"), ("valor_da_planilha", "195.500,00"), ("data_base", "10/2026"), ("prazo_da_obra", "180 dias")):
        pg.fill(f"#{campo}", valor)
    with pg.expect_download() as baixado:
        p.aperta("Salvar e baixar a folha", vai="feito=obra")
    assert baixado.value.suggested_filename.startswith("Folha dos Pap")          # o WebKit separa o acento da letra
    p.espera("Faltam 2 papéis da engenharia.").confere("papeis que chegaram")
    assert "baixar=1" not in pg.url and pg.input_value("#valor_da_planilha") == "195.500,00" and pg.is_checked("#chegou_art")
    assert p.visita() <= TETO

    # 3ª visita: chegou o resto, com um clique que liga os cinco. Tirar um desliga o Chegou tudo
    p.aperta("Abrir a compra", vai=r"/compra\?processo=").liga("chegou_tudo")
    assert pg.locator("[data-um-papel]:checked").count() == 5
    pg.uncheck("#chegou_art")
    assert not pg.is_checked("#chegou_tudo")
    pg.check("#chegou_art")
    assert pg.is_checked("#chegou_tudo")
    with pg.expect_download():
        p.aperta("Salvar e baixar a folha", vai="feito=obra")
    p.espera("Os papéis da engenharia chegaram.").confere("todos chegaram")
    assert p.visita() <= 3
    p.confere("lista das compras")

    # a página do estudo não tem botão de escrever
    p.aperta("Abrir a compra", vai=r"/compra\?processo=")
    pg.goto(re.sub(r"/compra\?processo=(\d+).*", r"/documento?processo=\1&tipo=estudo_tecnico", pg.url))
    p.espera("a engenharia traz o projeto e a planilha").confere("pagina do estudo")
    assert not pg.locator("#conteudo button:has-text('Escrever')").count()
    # e a volta para a compra comum é um clique
    p.clica("Abrir a compra", vai="/compra").aperta("É compra comum", vai="feito=tipo").espera("Tipo da compra: Compra comum").confere("virou compra comum")
    assert defeitos == [] and site.recusados == []
