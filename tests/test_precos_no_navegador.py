"""A pesquisa de preços inteira pelos botões da tela, num navegador de verdade e sem janela: os 16 itens do material esportivo, os que faltam resolvidos, e o envio (27/12/2026).

Entrada: o site de teste com a pesquisa, a conta e as travas de verdade. A base dos preços é pequena e sai daqui, ou é a base inteira quando CONTATO_BANCO_DOS_PRECOS traz o endereço de
um banco já migrado que a tenha (é assim que a prova roda no Mac, com 3,5 milhões de preços). O motor do navegador é escolhido por CONTATO_TESTE_NAVEGADOR.
O que acontece: a secretaria abre a etapa pela página da compra, filtra, abre cada item, justifica, pede o preço, anota a resposta com o arquivo e envia. O setor de compras devolve com o
motivo, a secretaria envia de novo, e o valor é fechado.
Saída: a lista de defeitos, que tem de ser vazia: erro de script, corte, botão que não faz nada e caminho que não responde.
Sem o Playwright ou sem o navegador instalado, o arquivo é pulado."""
from __future__ import annotations

import datetime as dt
import io
import os
import re
import zipfile

import pytest

from contato import acesso_do_piloto, db, pesquisa_de_precos
from contato.lambdas import compras_banco
from tests import test_compra_em_andamento as caminho
from tests.site_da_compra_apoio import CHAVE, Site
from tests.test_compra_no_navegador import Pessoa
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_pedido_pelo_catalogo import semear_catalogo
from tests.test_pesquisa_de_precos import carregar, preco

playwright = pytest.importorskip("playwright.sync_api")
HOJE = dt.date.today()
# o item, a quantidade e o preço de 2024, do pregão do material esportivo de Contagem
ITENS = (("Bola de futsal oficial", 16, 113.33), ("Bola de basquete mirim", 16, 114.63), ("Bola de basquete adulto", 16, 138.96), ("Bola de futsal com guizo", 5, 154.66),
         ("Bola de futebol infantil", 16, 155.09), ("Bola de handebol feminina", 16, 178.33), ("Bola de handebol mirim", 16, 159.27), ("Bola de vôlei de quadra", 16, 158.99),
         ("Jogo de dama com tabuleiro", 16, 131.80), ("Jogo de xadrez com tabuleiro", 16, 186.21), ("Apito de árbitro com cordão", 5, 72.97), ("Bandeira do Brasil", 2, 192.73),
         ("Colchonete de ginástica", 40, 117.41), ("Tabela de basquete com suporte", 2, 2883.37), ("Trave de futsal com rede", 2, 2585.28), ("Rede de vôlei com os mastros", 1, 2020.33))
SEM_PRECO = "Xilofortex"       # nome inventado, que não existe nem na base inteira: é o caminho do pedido às empresas
PROPOSTA = b"%PDF-1.4\r\nproposta da empresa\r\n%%EOF\r\n"


@pytest.fixture
def site(novo_banco_url, monkeypatch):
    url = os.environ.get("CONTATO_BANCO_DOS_PRECOS") or novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    if not os.environ.get("CONTATO_BANCO_DOS_PRECOS"):
        db.migrar(con, compras_banco.PASTA)
        n = 0
        precos = []
        for nome, _, valor in ITENS:
            for vezes in (0.92, 1.0, 1.05, 1.1)[: 2 if nome.startswith("Trave") else 4]:
                n += 1
                precos.append(preco(n, round(valor * vezes, 2), descricao=nome.upper(), dias=20 + n))
        carregar(con, *precos)
    if not con.execute("SELECT 1 FROM usuario LIMIT 1").fetchone():
        acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
        semear_catalogo(con)
        for quem, papel, secretaria, nome in (("saude", "secretaria", "saude", "Sara Almeida"), ("central", "central", None, "Carlos Moura")):
            acesso_do_piloto.criar_usuario(con, prefeitura="contagem", email=f"{quem}@teste.invalid", nome=nome, papel=papel, senha_clara=CHAVE, **({"secretaria": secretaria} if secretaria else {}))
    con.close()
    de_verdade = pesquisa_de_precos.pesquisar
    s = Site(url, monkeypatch)
    monkeypatch.setattr(pesquisa_de_precos, "pesquisar", de_verdade)       # o site de teste inventa os preços, e aqui a busca é a de verdade
    monkeypatch.setattr(caminho, "certo", lambda op, **campos: s.chamar(op, campos))
    yield s
    s.fecha()


def _na_etapa_dos_precos(site) -> int:
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    itens = [{"tipo": None, "codigo": None, "quantidade": str(q), "texto": t, "unidade": "unidade"} for t, q, _ in (*ITENS, (SEM_PRECO, 3, 0))]
    compra = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": itens})["id"]
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    return compra


def _dentro(p, nome):
    return p.pg.locator("details.item-preco", has=p.pg.locator("span.nome", has_text=nome))


def _aberto(item) -> bool:
    return item.evaluate("d => d.open")


def _total(p) -> str:
    return re.search(r"R\$ [\d.]+,\d\d", p.pg.locator(".valor-da-compra").inner_text())[0]


@pytest.mark.parametrize("largura", [1280, 1800])
def test_os_16_itens_do_material_esportivo_do_preco_achado_ao_valor_fechado(navegador, site, largura):  # noqa: F811
    compra, defeitos = _na_etapa_dos_precos(site), []
    dela, central = Pessoa(navegador, site, "saude", largura, defeitos), Pessoa(navegador, site, "central", largura, defeitos)
    pg = dela.pg
    # 1. a lista, a partir da página da compra
    pg.goto(f"{site.raiz}/compra?processo={compra}&de=compras")
    dela.clica("Conferir os preços", vai="/precos")
    pg.locator("details.item-preco").first.wait_for()
    dela.confere("lista dos preços")
    linhas = pg.locator("details.item-preco")
    assert linhas.count() == 17 and pg.get_by_role("button", name="Enviar ao setor de compras").is_disabled()
    fora_do_lugar = pg.evaluate("""() => { const x = e => e.getBoundingClientRect(), topo = [...document.querySelectorAll('.cabeca-precos span')].map(x), ruins = [];
        for (const s of document.querySelectorAll('.item-preco > summary')) {
            if (x(s.querySelector('.seta')).right > x(s.querySelector('.nome')).left) ruins.push('seta em cima do nome');
            [...s.querySelectorAll('.nome, .celula')].forEach((c, n) => { if (Math.abs(x(c).left - topo[n].left) > 2 || Math.abs(x(c).right - topo[n].right) > 2) ruins.push('coluna ' + n); });
        } return [...new Set(ruins)]; }""")
    assert fora_do_lugar == []
    faltam = pg.locator("details.item-preco[data-atencao]").count()
    pg.locator("[data-so-atencao]").click()
    assert pg.locator("details.item-preco:visible").count() == faltam < 17
    pg.locator("[data-so-atencao]").click()
    assert pg.locator("details.item-preco:visible").count() == 17
    # 2. cada um dos 16 itens abre no lugar, com os preços e o motivo dos que não valem
    for nome, _, _ in ITENS:
        item = _dentro(dela, nome)
        if not _aberto(item):
            item.locator("summary").first.click()
        assert _aberto(item) and item.locator(".tabela-dos-precos tbody tr").first.is_visible(), nome
        assert re.search(r"\d{2}/\d{2}/\d{4}", item.locator(".tabela-dos-precos tbody tr").first.inner_text()), nome
    dela.confere("todos os itens abertos")
    espremidas = pg.eval_on_selector_all("details[open] .tabela-dos-precos th", "l => [...new Set(l.filter(t => t.offsetWidth && t.offsetWidth < 84).map(t => t.textContent + ' com ' + t.offsetWidth))]")
    assert espremidas == [] and pg.locator(".cabeca-precos span").first.bounding_box()["width"] > 200
    # tira um preço com o motivo, e põe de volta
    bola, antes = _dentro(dela, ITENS[0][0]), _total(dela)
    bola.get_by_text("Tirar da conta").first.click()
    bola.locator("form:visible input[name=texto]").fill("O produto é de outro tamanho.")
    bola.get_by_role("button", name="Tirar", exact=True).click()
    pg.wait_for_url(re.compile("feito=tirou"))
    bola = _dentro(dela, ITENS[0][0])
    assert _aberto(bola) and bola.locator("summary").first.is_visible()
    if not bola.get_by_text("O produto é de outro tamanho.").is_visible():
        bola.locator(".mais-precos > summary", has_text="fora da conta").click()
    bola.locator("tr", has_text="O produto é de outro tamanho.").get_by_role("button", name="Pôr na conta").click()
    pg.wait_for_url(re.compile("feito=pos"))
    assert _total(dela) == antes
    # 3. a justificativa já escrita resolve os que têm um ou dois preços
    while (sobra := pg.locator("details.item-preco[data-atencao]", has=pg.locator("button", has_text="Usar esta justificativa"))).count():      # pelo texto, porque no item fechado o botão não está visível
        if not _aberto(sobra.first):
            sobra.first.locator("summary").first.click()
        numero = sobra.first.get_attribute("id")
        sobra.first.get_by_role("button", name="Usar esta justificativa").click()
        pg.wait_for_url(re.compile(f"feito=justificou#{numero}"))
        pg.locator(f"#{numero}", has_text="Com justificativa").wait_for()
    # 4. o item sem preço: copiar o pedido, anotar a empresa consultada e a resposta dela
    sem = _dentro(dela, SEM_PRECO)
    if not _aberto(sem):
        sem.locator("summary").first.click()
    sem.get_by_role("button", name="Copiar o pedido").click()
    sem.get_by_text("Pedido copiado.").wait_for()
    sem.get_by_text("Anotar outra empresa que recebeu o pedido").click()
    lista = sem.locator("form", has=pg.locator("input[name=acao][value=consultou]")).last
    lista.locator("input[name=empresa]").fill("Esportes Contagem Ltda")
    lista.locator("input[name=cnpj]").fill("11.222.333/0001-81")
    lista.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    lista.get_by_role("button", name="Pôr na lista").click()
    pg.wait_for_url(re.compile("feito=consultou"))
    sem = _dentro(dela, SEM_PRECO)
    sem.get_by_text("Não respondeu").wait_for()
    sem.get_by_role("link", name="Anotar a resposta").click()
    forma = sem.locator("form[enctype]")
    assert forma.locator("input[name=empresa]").input_value() == "Esportes Contagem Ltda"
    # 5. o arquivo: sem ele não envia, a escolha abre, o nome aparece, dá para tirar
    forma.locator("input[name=valor]").fill("1.250,00")
    forma.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    forma.get_by_role("button", name="Anotar a resposta").click()
    sem.get_by_text("Anexe a proposta da empresa.").first.wait_for()
    for nome, dados, dito in (("proposta.docx", b"PK", "Escolha um PDF ou uma foto em PNG ou JPG."), ("grande.pdf", b"0" * 4_000_001, "O arquivo passa de 4 MB. Escolha um menor."), ("proposta.pdf", PROPOSTA, "proposta.pdf (1 KB)")):
        with pg.expect_file_chooser() as escolha:
            forma.get_by_text("Escolher o arquivo").click()
        escolha.value.set_files({"name": nome, "mimeType": "application/octet-stream", "buffer": dados})
        forma.locator("[data-nome]", has_text=dito).wait_for()
    forma.get_by_role("button", name="Tirar o arquivo").click()
    forma.locator("[data-nome]", has_text="Nenhum arquivo escolhido.").wait_for()
    forma.locator("input[type=file]").set_input_files({"name": "proposta.pdf", "mimeType": "application/pdf", "buffer": PROPOSTA})
    dela.confere("resposta preenchida")
    forma.get_by_role("button", name="Anotar a resposta").click()
    pg.wait_for_url(re.compile("feito=cotou"))
    sem = _dentro(dela, SEM_PRECO)
    assert "R$ 1.250,00" in sem.inner_text() and "Respondeu" in sem.inner_text()
    baixa = dela.ctx.request.get(sem.get_by_role("link", name="proposta.pdf").evaluate("a => a.href"))
    assert baixa.body() == PROPOSTA
    sem.get_by_role("button", name="Usar esta justificativa").click()
    pg.wait_for_url(re.compile("feito=justificou"))
    # 7. a tabela para o processo, copiada e em planilha
    dela.clica("Tabela para o processo", vai="tabela=1")
    dela.confere("tabela para o processo")
    dela.clica("Copiar a tabela").espera("Tabela copiada. Cole no processo.")
    planilha = dela.ctx.request.get(pg.get_by_role("link", name="Baixar a planilha").evaluate("a => a.href"))
    assert len(zipfile.ZipFile(io.BytesIO(planilha.body())).namelist()) == 13
    dela.clica("Voltar para os preços", vai=r"/precos\?processo=\d+")
    # 6. enviar, devolver, enviar de novo e fechar, com o total e a situação na página da compra
    total, enviar = _total(dela), pg.get_by_role("button", name="Enviar ao setor de compras")
    assert enviar.is_enabled(), f'{enviar.get_attribute("title")} {[x.inner_text() for x in pg.locator("details.item-preco[data-atencao] > summary").all()]}'
    dela.confere("tudo resolvido").clica("Enviar ao setor de compras", vai=r"/compra\?")
    dela.espera(total).espera("Está com o setor de compras")
    for acao in ("devolve", "fecha"):
        central.pg.goto(f"{site.raiz}/compra?processo={compra}")
        central.clica("Conferir e fechar o valor", vai="/precos")
        assert _total(central) == total
        central.confere(f"o setor de compras {acao}")
        if acao == "fecha":
            break
        central.clica("Devolver com o motivo")
        central.pg.locator("#motivo").fill("Falta o frete da trave.")
        central.clica("Devolver à secretaria", vai=r"/compra\?")
        pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
        dela.espera("Falta o frete da trave.").confere("devolvida").clica("Enviar ao setor de compras", vai=r"/compra\?")
    central.clica("Fechar o valor", vai=r"/compra\?").espera(total)
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    dela.espera("A pesquisa de preços está fechada.").confere("fechada").volta_para("Voltar para Compras", "/compras$")
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
