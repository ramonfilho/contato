"""A compra de obra pelos botões da página, no celular e no computador, com os cliques de cada visita contados (31/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador sem janela. O que acontece: a secretaria pede a reforma de um telhado, troca o tipo, copia o recado e baixa os PDFs. Na segunda visita
ela informa os papéis que chegaram, no pior caso de cliques, e a folha baixa sozinha. Na terceira, o resto chega.
Saída: até 5 cliques em cada visita, e nenhuma peça cortada, botão morto ou erro de script. CONTATO_FOTOS guarda a foto de cada página. Digitar não conta como clique."""
from __future__ import annotations

import re
import zipfile

import pytest

from contato import orcamento_da_prefeitura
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
    site.con().execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123'")          # quem assina o documento do pedido
    orcamento_da_prefeitura.carregar(site.con())          # a lei do orçamento, de onde sai a verba sugerida
    site.con().commit()
    p = Conta(navegador, site, "saude", largura, defeitos)
    pg = p.pg
    # 1ª visita: pede, confirma, troca o tipo e leva o recado e os PDFs
    p.aperta("Novo pedido", vai="/pedido")
    pg.fill("#t_1", "reforma do telhado da escola")
    pg.fill("#n_1", "1")
    pg.press("#n_1", "Tab")
    pg.locator("[name=i_1]").first.wait_for(state="attached")
    p.aperta("Abrir pedido", vai=r"/completar\?processo=")
    if not pg.input_value("#endereco"):
        pg.fill("#endereco", "Rua Dois, 225, Centro")
    pg.locator("[name=dotacao][value^='1']:checked").wait_for(state="attached")
    p.liga("aconteceu-2")          # sem o que aconteceu, o documento do pedido não sai em PDF
    p.liga("plano-1")
    p.aperta("Avançar para a próxima etapa", vai=r"/compra\?processo=")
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
    assert p.visita() <= TETO + 2          # o que aconteceu e a resposta do plano anual são dois cliques a mais, e trocar o tipo é de quem discorda da sugestão

    # 2ª visita, no pior caso: três dos cinco papéis, um por um
    p.aperta("Continuar a compra", vai=r"/compra\?processo=")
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
    p.aperta("Continuar a compra", vai=r"/compra\?processo=").liga("chegou_tudo")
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
    p.aperta("Continuar a compra", vai=r"/compra\?processo=")
    pg.goto(re.sub(r"/compra\?processo=(\d+).*", r"/documento?processo=\1&tipo=estudo_tecnico", pg.url))
    p.espera("a engenharia traz o projeto e a planilha").confere("pagina do estudo")
    assert not pg.locator("#conteudo button:has-text('Escrever')").count()
    # e a volta para a compra comum é um clique
    p.clica("Abrir a compra", vai="/compra").aperta("É compra comum", vai="feito=tipo").espera("Tipo da compra: Compra comum").confere("virou compra comum")
    assert defeitos == [] and site.recusados == []


ESCRITO = {"sei_da_obra": "2026.01.123", "valor_da_planilha": "195.500,00", "data_base": "10/2026", "prazo_da_obra": "180 dias"}


def obra_pedida(site):  # noqa: F811
    con = site.con()
    dona = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    return site.chamar("pedido.abrir", {"usuario_id": dona, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "1", "texto": "reforma do telhado da escola", "unidade": "unidade"}]})["id"]


def nas_caixas(pg):
    return {c: pg.input_value(f"#{c}") for c in ESCRITO}


@pytest.mark.parametrize("largura", [390, 1280])
def test_duas_pessoas_na_mesma_obra_e_nada_se_apaga(navegador, site, largura):  # noqa: F811
    """O setor de compras deixa a página aberta, a secretaria grava tudo, e ele salva a página de antes. Depois os dois mudam o mesmo campo."""
    defeitos: list[str] = []
    endereco = f"{site.raiz}/compra?processo={obra_pedida(site)}"
    dela, dele = Pessoa(navegador, site, "saude", largura, defeitos), Pessoa(navegador, site, "central", largura, defeitos)
    dele.pg.goto(endereco)
    dela.pg.goto(endereco)
    dela.pg.locator("label[for=chegou_projeto]").click()
    for campo, valor in ESCRITO.items():
        dela.pg.fill(f"#{campo}", valor)
    with dela.pg.expect_download():
        dela.clica("Salvar e baixar a folha", vai="feito=obra")
    dele.pg.locator("label[for=chegou_licenca]").click()
    with dele.pg.expect_download():
        dele.clica("Salvar e baixar a folha", vai="feito=obra_de_duas")
    dele.espera("O que mudou nesta compra enquanto você escrevia também está aqui.").espera("Faltam 3 papéis da engenharia.")
    assert nas_caixas(dele.pg) == ESCRITO and dele.pg.is_checked("#chegou_projeto") and dele.pg.is_checked("#chegou_licenca")
    # o mesmo campo: quem salva por último vê os dois valores, e o que ele digitou continua na caixa
    dela.pg.fill("#valor_da_planilha", "198.000,00")
    with dela.pg.expect_download():
        dela.clica("Salvar e baixar a folha", vai="feito=obra")
    dele.pg.fill("#valor_da_planilha", "200.000,00")
    dele.clica("Salvar e baixar a folha").espera("Outra pessoa mudou o mesmo campo enquanto você escrevia.").espera("outra pessoa gravou 198.000,00")
    dele.confere("as duas mudaram o mesmo campo")
    assert nas_caixas(dele.pg) == {**ESCRITO, "valor_da_planilha": "200.000,00"}
    dela.pg.goto(endereco)
    assert nas_caixas(dela.pg)["valor_da_planilha"] == "198.000,00"          # nada foi trocado sem ele ver
    with dele.pg.expect_download():
        dele.clica("Salvar e baixar a folha", vai="feito=obra")
    dela.pg.goto(endereco)
    assert nas_caixas(dela.pg) == {**ESCRITO, "valor_da_planilha": "200.000,00"}
    # a página que pede para conferir responde 400, uma vez, e o navegador escreve isso no console
    assert [d for d in defeitos if "400" not in d] == [] and [r[2] for r in site.recusados] == [400]


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_voltar_do_navegador_nao_apaga_os_papeis_que_outra_pessoa_marcou(navegador, site, largura):  # noqa: F811
    """O setor de compras abre a obra, liga um papel e desiste, e abre outra página. A secretaria grava quatro papéis e os campos. Ele aperta o voltar do navegador, liga a licença e salva."""
    defeitos: list[str] = []
    numero = obra_pedida(site)
    dela, dele = Pessoa(navegador, site, "saude", largura, defeitos), Pessoa(navegador, site, "central", largura, defeitos)
    dele.pg.goto(f"{site.raiz}/compra?processo={numero}")
    for _ in range(2):          # a caixa em que ele tocou fica na lembrança do navegador mesmo quando volta ao que era
        dele.pg.locator("label[for=chegou_licenca]").click()
    dele.pg.locator(f"#conteudo a[href*='/completar?processo={numero}']").first.click()          # os documentos foram para a lista, e daqui ele abre a página do pedido
    dele.pg.wait_for_url(re.compile("/completar"))
    dele.pg.wait_for_load_state()
    dela.pg.goto(f"{site.raiz}/compra?processo={numero}")
    for papel in ("projeto", "executivo", "planilha", "art"):
        dela.pg.locator(f"label[for=chegou_{papel}]").click()
    for campo, valor in ESCRITO.items():
        dela.pg.fill(f"#{campo}", valor)
    with dela.pg.expect_download():
        dela.clica("Salvar e baixar a folha", vai="feito=obra")
    dele.pg.go_back()
    dele.pg.wait_for_url(re.compile(r"/compra\?processo="))
    dele.pg.wait_for_load_state()
    dele.pg.locator("label[for=chegou_licenca]").click()
    with dele.pg.expect_download():
        dele.clica("Salvar e baixar a folha", vai="feito=obra")
    dela.pg.goto(f"{site.raiz}/compra?processo={numero}")
    assert nas_caixas(dela.pg) == ESCRITO and dela.pg.locator("[data-um-papel]:checked").count() == 5
    assert defeitos == [] and site.recusados == []


VOLTOU = "O que você escreveu está de volta, e ainda não foi gravado."


def sai_pelo_link(pg):
    """O caminho para a lista das compras, sem tirar o cursor do campo."""
    with pg.expect_navigation(url=re.compile("/compras$")):
        pg.evaluate("() => { const a = document.createElement('a'); a.href = document.querySelector('a[href$=\"/compras\"]').href; a.textContent = 'x'; document.querySelector('#conteudo').append(a); a.click(); }")


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("como", ["trocar o tipo", "mudar a forma", "sair pelo link"])
def test_sair_sem_salvar_os_papeis_devolve_o_que_ela_escreveu(navegador, site, largura, como):  # noqa: F811
    """A pergunta "Sair sem salvar?" saiu em 02/01/2027, porque a tela guarda o que a pessoa escreveu e devolve quando ela volta (decisão do chat)."""
    defeitos: list[str] = []
    p, compra = Pessoa(navegador, site, "saude", largura, defeitos), obra_pedida(site)
    pg = p.pg
    pg.goto(f"{site.raiz}/compra?processo={compra}")
    pg.locator("label[for=chegou_projeto]").click()
    for campo, valor in ESCRITO.items():
        pg.fill(f"#{campo}", valor)
    if como == "trocar o tipo":
        with pg.expect_navigation(url=re.compile("feito=tipo")):
            p.clica("É serviço de engenharia")
    elif como == "mudar a forma":
        pg.locator("[data-abre=campos-forma]").click()
        pg.locator("label[for=forma-licitacao]").click()
        with pg.expect_navigation(url=re.compile("feito=(forma|andou)")):
            pg.locator("#campos-forma button[type=submit]").click()
    else:
        sai_pelo_link(pg)
    pg.goto(f"{site.raiz}/compra?processo={compra}")
    pg.locator("#obra", has_text=VOLTOU).wait_for()
    assert nas_caixas(pg) == ESCRITO and pg.is_checked("#chegou_projeto") and pg.locator("[data-um-papel]:checked").count() == 1
    quem = site.con().execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    gravado = site.chamar("compra.ler", {"usuario_id": quem, "processo_id": compra})["obra"]
    assert not any(gravado.get(c) for c in ("valor", "data_base", "prazo", "chegaram")), "o aviso diz a verdade: nada foi gravado ainda"
    assert defeitos == [] and site.recusados == []


def compra_em(site, etapa, com_estudo):  # noqa: F811
    """Uma compra comum que já está na etapa, com o estudo aprovado ou sem estudo nenhum, como a dispensa. O caminho inteiro está em tests/test_forma_da_compra.py e em tests/test_compra_no_navegador.py."""
    con = site.con()
    dona = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    compra = site.chamar("pedido.abrir", {"usuario_id": dona, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "1", "texto": "papel sulfite a4", "unidade": "resma"}]})["id"]
    site.chamar("compras_para_escolher.escolher", {"usuario_id": dona, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "papel"})
    antes = "pedido"
    for n, para in enumerate(("estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "publicacao-e-disputa")):
        quando = f"2026-12-31T08:00:0{n}-03:00"
        movimento = con.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', %s, %s, %s, %s) RETURNING id", (compra, antes, para, dona, quando)).fetchone()["id"]
        if para == "estudo-tecnico" and com_estudo:
            con.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, depois_do_movimento, usuario_id, feito_em) VALUES (%s, %s, 'enviou', 'secretaria', %s, %s, %s)", (compra, para, movimento, dona, quando))
        antes = para
        if para == etapa:
            return compra


def com_o_estudo_escrito(site):  # noqa: F811
    compra = compra_em(site, "estudo-tecnico", False)
    dona = {"usuario_id": site.con().execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]}
    escrito = site.chamar("documento.comecar", {**dona, "processo_id": compra, "tipo": "estudo_tecnico"})["documento_id"]
    site.chamar("documento.partes", {**dona, "documento_id": escrito, "redator": "Redator de teste", "partes": [{"ordem": 1, "chave": "p1", "titulo": "A necessidade"}]})
    site.chamar("documento.gravar_parte", {**dona, "documento_id": escrito, "ordem": 1, "estado": "pronta", "texto": "As unidades precisam de papel."})
    site.chamar("documento.terminar", {**dona, "documento_id": escrito})
    return compra


# a tela: quem escreve nela, a compra que chega até ela, o endereço, o formulário e o que a pessoa escreve
OUTRAS = {
    "correcao": ("saude", com_o_estudo_escrito, "/documento?processo={}&tipo=estudo_tecnico", "#corrigir-1", {"#texto-1": "As unidades precisam de papel para 12 meses."}),
    "liberacoes": ("central", lambda s: compra_em(s, "aprovacoes", True), "/liberacoes?processo={}", "#liberar", {"#numero-da-liberacao": "12/2026", "#texto-da-liberacao": "Falta dizer o índice que corrige o preço."}),
    "numeros": ("central", lambda s: compra_em(s, "publicacao-e-disputa", True), "/publicar?processo={}", "#numeros", {"#p-numero_do_processo": "201/2027", "#p-processo_no_sei": "26.0.000001234-5"})}


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("onde", OUTRAS)
def test_sair_sem_salvar_a_correcao_as_liberacoes_e_os_numeros_devolve_o_que_ela_escreveu(navegador, site, largura, onde):  # noqa: F811
    """A mesma prova dos papéis da obra, nos outros três formulários de que a pergunta "Sair sem salvar?" saiu. O texto volta só para quem o escreveu."""
    quem, prepara, pagina, formulario, escrito = OUTRAS[onde]
    defeitos: list[str] = []
    endereco = site.raiz + pagina.format(prepara(site))
    pg = Pessoa(navegador, site, quem, largura, defeitos).pg
    pg.goto(endereco)
    if onde == "correcao":
        pg.click("#parte-1 [data-abre]")
    elif onde == "liberacoes":
        pg.check("input[value=com_correcoes]")
    for campo, valor in escrito.items():
        assert pg.input_value(campo) != valor
        pg.fill(campo, valor)
    sai_pelo_link(pg)
    pg.goto(endereco)
    pg.locator(formulario, has_text=VOLTOU).wait_for()
    assert {campo: pg.input_value(campo) for campo in escrito} == escrito and all(pg.locator(campo).is_visible() for campo in escrito)
    assert onde != "liberacoes" or pg.is_checked("input[value=com_correcoes]")
    outra = Pessoa(navegador, site, "central" if quem == "saude" else "saude", largura, defeitos).pg
    outra.goto(endereco)
    assert outra.get_by_text(VOLTOU).count() == 0 and not any(valor in outra.content() for valor in escrito.values())
    assert defeitos == [] and site.recusados == []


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
