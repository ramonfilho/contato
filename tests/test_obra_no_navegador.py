"""A compra de obra pelos botões da página, no celular e no computador, com os cliques de cada visita contados (31/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador sem janela. O que acontece: a secretaria pede a reforma de um telhado, troca o tipo, copia o recado e baixa os PDFs. Na segunda visita
ela informa os papéis que chegaram, no pior caso de cliques, e a folha baixa sozinha. Na terceira, o resto chega.
Saída: até 5 cliques em cada visita, e nenhuma peça cortada, botão morto ou erro de script. CONTATO_FOTOS guarda a foto de cada página. Digitar não conta como clique."""
from __future__ import annotations

import re
import zipfile

import pytest

from tests.test_compra_no_navegador import Pessoa, site  # noqa: F401 - a fixture do site
from tests.test_documento_em_pdf import paginas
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
    with zipfile.ZipFile(baixado.value.path()) as z:          # o documento do pedido diz o lugar, e o prazo é o da planilha, e não os dias de entrega que o Complete o pedido já traz
        do_pedido = " ".join(paginas(z.read(z.namelist()[0])))
    assert "O prazo vem da planilha da engenharia." in do_pedido and "ordem de fornecimento" not in do_pedido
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


def compra_em(site, etapa, com_estudo):  # noqa: F811
    """Uma compra comum que já está na etapa, com o estudo aprovado ou sem estudo nenhum, como a dispensa. O caminho inteiro está em tests/test_forma_da_compra.py e em tests/test_compra_no_navegador.py."""
    con = site.con()
    dona = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    compra = site.chamar("pedido.abrir", {"usuario_id": dona, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "1", "texto": "papel sulfite a4", "unidade": "resma"}]})["id"]
    site.chamar("compras_para_escolher.escolher", {"usuario_id": dona, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "papel"})
    antes = "pedido"
    for n, para in enumerate(("estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital")):
        quando = f"2026-12-31T08:00:0{n}-03:00"
        movimento = con.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', %s, %s, %s, %s) RETURNING id", (compra, antes, para, dona, quando)).fetchone()["id"]
        if para == "estudo-tecnico" and com_estudo:
            con.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, depois_do_movimento, usuario_id, feito_em) VALUES (%s, %s, 'enviou', 'secretaria', %s, %s, %s)", (compra, para, movimento, dona, quando))
        antes = para
        if para == etapa:
            return compra


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_troca_que_faz_a_compra_voltar_pergunta_antes(navegador, site, largura):  # noqa: F811
    defeitos: list[str] = []
    compra = compra_em(site, "edital", False)
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    pg = p.pg
    pg.goto(f"{site.raiz}/compra?processo={compra}")
    p.clica("É obra")
    janela = pg.locator("dialog.ui-pergunta")
    janela.wait_for()
    p.confere("pergunta antes de voltar")
    assert "A compra volta para o estudo técnico. Mudar mesmo assim?" in janela.inner_text() and "Ela está em Edital e minuta" in janela.inner_text()
    janela.get_by_role("button", name="Manter como está").click()
    janela.wait_for(state="detached")
    pg.reload()
    p.espera("Tipo da compra: Compra comum")          # nada foi gravado
    p.clica("É obra")
    janela.get_by_role("button", name="Mudar o tipo").click()
    pg.wait_for_url(re.compile("feito=tipo"))
    p.espera("Nesta compra, a engenharia traz o projeto e a planilha.")
    assert defeitos == [] and site.recusados == []


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("etapa, quem, frase, volta", [
    ("termo-de-referencia", "saude", "O termo de referência desta obra é feito fora do sistema.", "Escrever o termo de referência"),
    ("edital", "central", "O edital e a minuta desta obra são feitos fora do sistema.", "Escrever o edital e a minuta")])
def test_a_obra_com_estudo_nao_cai_num_botao_que_nao_leva_a_nada(navegador, site, largura, etapa, quem, frase, volta):  # noqa: F811
    defeitos: list[str] = []
    compra = compra_em(site, etapa, True)
    p = Pessoa(navegador, site, quem, largura, defeitos)
    pg = p.pg
    pg.goto(f"{site.raiz}/compra?processo={compra}")
    p.clica("É obra", vai="feito=tipo").espera(frase).confere(f"obra com estudo, {etapa}")          # ela não sai do lugar, e por isso não há pergunta
    assert not pg.locator("#conteudo").get_by_text(re.compile("Escrever o (termo|edital)")).count()
    with pg.expect_download() as baixado:
        p.clica("Copiar o recado e baixar os PDFs")
    assert baixado.value.suggested_filename.endswith(".zip")
    p.clica("É compra comum", vai="feito=tipo").espera(volta)
    assert defeitos == [] and site.recusados == []
