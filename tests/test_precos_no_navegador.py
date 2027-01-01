"""A pesquisa de preços inteira pelos botões da tela, num navegador de verdade e sem janela: os 16 itens do material esportivo, os que faltam resolvidos, e o envio (27/12/2026).

Entrada: o site de teste com a pesquisa, a conta e as travas de verdade. A base dos preços é pequena e sai daqui, ou é a base inteira quando CONTATO_BANCO_DOS_PRECOS traz o endereço de
um banco já migrado que a tenha (é assim que a prova roda no Mac, com 3,5 milhões de preços). O motor do navegador é escolhido por CONTATO_TESTE_NAVEGADOR.
O que acontece: a secretaria abre a etapa pela página da compra, filtra, abre cada item, justifica, pede o preço, anota a resposta com o arquivo e envia. O setor de compras devolve com o
motivo, a secretaria envia de novo, e o valor é fechado.
Saída: a lista de defeitos, que tem de ser vazia: erro de script, corte, botão que não faz nada e caminho que não responde.
Sem o Playwright ou sem o navegador instalado, o arquivo é pulado."""
from __future__ import annotations

import collections
import datetime as dt
import io
import json
import os
import re
import threading
import time
import zipfile

import pytest

from contato import acesso_do_piloto, db, juiz_da_base_de_leitura, juiz_dos_precos, pesquisa_de_precos, tela_do_piloto, tela_dos_precos, tela_visual
from contato.lambdas import compras_banco
from tests import test_compra_em_andamento as caminho
from tests.site_da_compra_apoio import CHAVE, Site
from tests.test_compra_no_navegador import Pessoa
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_pedido_pelo_catalogo import semear_catalogo
from tests.test_pesquisa_de_precos import carregar, preco
from tests.test_preparo_dos_precos import tudo_em_duvida  # noqa: F401
from tests.test_preparo_dos_precos import modelo as modelo_falso

playwright = pytest.importorskip("playwright.sync_api")
HOJE = pesquisa_de_precos._hoje()       # o dia de Brasília, como na tela: depois das 21:00 a máquina do GitHub já está no dia seguinte
# o item, a quantidade e o preço de 2024, do pregão do material esportivo de Contagem
ITENS = (("Bola de futsal oficial", 16, 113.33), ("Bola de basquete mirim", 16, 114.63), ("Bola de basquete adulto", 16, 138.96), ("Bola de futsal com guizo", 5, 154.66),
         ("Bola de futebol infantil", 16, 155.09), ("Bola de handebol feminina", 16, 178.33), ("Bola de handebol mirim", 16, 159.27), ("Bola de vôlei de quadra", 16, 158.99),
         ("Jogo de dama com tabuleiro", 16, 131.80), ("Jogo de xadrez com tabuleiro", 16, 186.21), ("Apito de árbitro com cordão", 5, 72.97), ("Bandeira do Brasil", 2, 192.73),
         ("Colchonete de ginástica", 40, 117.41), ("Tabela de basquete com suporte", 2, 2883.37), ("Trave de futsal com rede", 2, 2585.28), ("Rede de vôlei com os mastros", 1, 2020.33))
SEM_PRECO = "Xilofortex"       # nome inventado, que não existe nem na base inteira: é o caminho do pedido às empresas
PROPOSTA = b"%PDF-1.4\r\nproposta da empresa\r\n%%EOF\r\n"


def precos_de_exemplo() -> list:
    """Quatro preços de cada item, e só dois da trave, que assim pede a justificativa. A prova das telas (scripts/prova_das_telas/casa.py) usa os mesmos."""
    todos = [(nome, valor * vezes) for nome, _, valor in ITENS for vezes in (0.92, 1.0, 1.05, 1.1)[: 2 if nome.startswith("Trave") else 4]]
    return [preco(n, round(valor, 2), descricao=nome.upper(), dias=20 + n) for n, (nome, valor) in enumerate(todos, 1)]


@pytest.fixture
def site(novo_banco_url, monkeypatch):
    url = os.environ.get("CONTATO_BANCO_DOS_PRECOS") or novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    if not os.environ.get("CONTATO_BANCO_DOS_PRECOS"):
        db.migrar(con, compras_banco.PASTA)
        carregar(con, *precos_de_exemplo())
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


def _abre(p, nome):
    """Abre o item como a pessoa, e espera os preços dele, que só chegam no clique."""
    item = _dentro(p, nome)
    if not _aberto(item):
        item.locator("summary").first.click()
    item.locator(".parte-do-item").first.wait_for()
    return item


def _a_vista(p, item) -> bool:
    """A linha do item não ficou atrás da faixa fixa do alto."""
    p.pg.wait_for_timeout(300)       # a página ainda desliza até o item
    return item.evaluate("""d => { const fita = document.querySelector('.fita'), presa = fita && getComputedStyle(fita).position === 'sticky' ? fita.getBoundingClientRect().bottom : 0;
        const linha = d.querySelector('summary').getBoundingClientRect(); return linha.top >= presa - 1 && linha.top < innerHeight; }""")


def _total(p) -> str:
    return re.search(r"R\$ [\d.]+,\d\d", p.pg.locator(".valor-da-compra").inner_text())[0]


@pytest.mark.parametrize("largura", [390, 1280, 1800])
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
    fora_do_lugar = [] if largura < 1000 else pg.evaluate("""() => { const x = e => e.getBoundingClientRect(), topo = [...document.querySelectorAll('.cabeca-precos span')].map(x), ruins = [];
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
    # 2. cada um dos 16 itens abre no lugar, com os preços e o motivo dos que não valem. Os preços de cada um só chegam no clique
    assert pg.locator(".dentro-do-item[data-dentro]").count() == 16 and pg.locator(".tabela-dos-precos").count() <= 2
    for nome, _, _ in ITENS:
        item = _abre(dela, nome)
        assert _aberto(item) and item.locator(".tabela-dos-precos tbody tr").first.is_visible(), nome
        assert re.search(r"\d{2}/\d{2}/\d{4}", item.locator(".tabela-dos-precos tbody tr").first.inner_text()), nome
    dela.confere("todos os itens abertos")
    espremidas = pg.eval_on_selector_all("details[open] .tabela-dos-precos th", "l => [...new Set(l.filter(t => t.offsetWidth && t.offsetWidth < 84).map(t => t.textContent + ' com ' + t.offsetWidth))]")
    assert espremidas == [] and (largura < 1000 or pg.locator(".cabeca-precos span").first.bounding_box()["width"] > 200)
    # tira um preço com o motivo, e põe de volta
    bola, antes = _dentro(dela, ITENS[0][0]), _total(dela)
    bola.get_by_text("Tirar da conta").first.click()
    bola.locator("form:visible input[name=texto]").fill("O produto é de outro tamanho.")
    # A página chega com feito= no endereço, e o aviso dela o tira, para não voltar no recarregar. Quem só olha o endereço depois do clique pode chegar tarde, e esperava 12 segundos à toa
    # numa máquina lenta (28/12/2026). Por isso a espera começa antes do clique, em todo este arquivo
    with pg.expect_navigation(url=re.compile("feito=tirou")):
        bola.get_by_role("button", name="Tirar", exact=True).click()
    bola = _dentro(dela, ITENS[0][0])
    assert _aberto(bola) and _a_vista(dela, bola)
    if not bola.get_by_text("O produto é de outro tamanho.").is_visible():
        bola.locator(".mais-precos > summary", has_text="fora da conta").click()
    with pg.expect_navigation(url=re.compile("feito=pos")):
        bola.locator("tr", has_text="O produto é de outro tamanho.").get_by_role("button", name="Pôr na conta").click()
    assert _total(dela) == antes
    # 3. a justificativa já escrita resolve os que têm um ou dois preços
    while (sobra := pg.locator("details.item-preco[data-atencao]", has_text="Falta justificar")).count():
        numero = sobra.first.get_attribute("id")
        usar = _abre(dela, sobra.first.locator("span.nome").inner_text()).get_by_role("button", name="Usar esta justificativa")
        with pg.expect_navigation(url=re.compile(f"feito=justificou#{numero}")):
            usar.click()
        feito = pg.locator(f"#{numero}", has_text="Com justificativa")
        feito.wait_for()
        assert _a_vista(dela, feito)
    # gravar a mudança só acende com o texto mudado, e apaga quando ele volta a ser o que está gravado
    grava, campo = feito.get_by_role("button", name="Gravar a mudança"), feito.locator("textarea[name=texto]")
    gravado = campo.input_value()
    assert grava.is_disabled() and grava.get_attribute("title") == "Mude o texto para gravar."
    campo.fill(gravado + " Confirmado por telefone.")
    assert grava.is_enabled()
    campo.fill(gravado)
    assert grava.is_disabled()
    # 4. o item sem preço: copiar o pedido, anotar a empresa consultada e a resposta dela
    sem = _abre(dela, SEM_PRECO)
    # o que chegou no clique funciona como o resto da página: a escolha do arquivo avisa do tipo errado
    sem.locator("form[enctype] input[type=file]").set_input_files({"name": "proposta.docx", "mimeType": "application/octet-stream", "buffer": b"PK"})
    sem.locator("[data-nome]", has_text="Escolha um PDF ou uma foto em PNG ou JPG.").wait_for()
    sem.get_by_role("button", name="Copiar o pedido").click()
    sem.get_by_text("Pedido copiado.").wait_for()
    sem.get_by_text("Anotar outra empresa que recebeu o pedido").click()
    lista = sem.locator("form", has=pg.locator("input[name=acao][value=consultou]")).last
    lista.locator("input[name=empresa]").fill("Esportes Contagem Ltda")
    lista.locator("input[name=cnpj]").fill("11.222.333/0001-81")
    lista.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    with pg.expect_navigation(url=re.compile("feito=consultou")):
        lista.get_by_role("button", name="Pôr na lista").click()
    sem = _dentro(dela, SEM_PRECO)
    sem.get_by_text("Não respondeu").wait_for()
    sem.get_by_role("link", name="Anotar a resposta").click()
    forma = sem.locator("form[enctype]")
    # quem respondeu vem escolhido na lista, e o nome só se escreve quando é outra empresa
    quem, outra = forma.locator("select[name=da_lista]"), forma.locator("input[name=empresa]")
    assert quem.input_value() == "Esportes Contagem Ltda" and not outra.is_visible()
    quem.select_option(label="Outra empresa")
    assert outra.is_visible() and outra.evaluate("c => c.required")
    dela.confere("outra empresa respondeu")
    quem.select_option(label="Esportes Contagem Ltda")
    assert not outra.is_visible() and not outra.evaluate("c => c.required")
    # 5. o arquivo: sem ele não envia, a escolha abre, o nome aparece, dá para tirar
    forma.locator("input[name=valor]").fill("1.250,00")
    forma.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    forma.get_by_role("button", name="Anotar a resposta").click()
    sem.get_by_text("Anexe a proposta da empresa.").first.wait_for()
    for nome, dados, dito in (("proposta.docx", b"PK", "Escolha um PDF ou uma foto em PNG ou JPG."), ("grande.pdf", b"0" * 4_000_001, "O arquivo tem 4,1 MB, e o limite é de 4 MB. Escolha um menor."), ("proposta.pdf", PROPOSTA, "proposta.pdf (1 KB)")):
        with pg.expect_file_chooser() as escolha:
            forma.get_by_text("Escolher o arquivo").click()
        escolha.value.set_files({"name": nome, "mimeType": "application/octet-stream", "buffer": dados})
        forma.locator("[data-nome]", has_text=dito).wait_for()
    forma.get_by_role("button", name="Tirar o arquivo").click()
    forma.locator("[data-nome]", has_text="Nenhum arquivo escolhido.").wait_for()
    forma.locator("input[type=file]").set_input_files({"name": "proposta.pdf", "mimeType": "application/pdf", "buffer": PROPOSTA})
    dela.confere("resposta preenchida")
    # a recusa e a queda não tiram o arquivo nem o que a pessoa escreveu, e o envio repetido não entra duas vezes
    dia, certo_, aqui = forma.locator("input[name=dia]"), HOJE.strftime("%d/%m/%Y"), pg.url
    dia.fill((HOJE + dt.timedelta(days=40)).strftime("%d/%m/%Y"))
    forma.get_by_role("button", name="Anotar a resposta").click()
    forma.get_by_text("que não pode ser depois de hoje").wait_for()
    dela.confere("resposta recusada")
    assert pg.url == aqui and forma.locator("input[type=file]").evaluate("c => c.files.length") == 1 and "proposta.pdf" in forma.locator("[data-nome]").inner_text()
    assert forma.locator("input[name=valor]").input_value() == "1.250,00"
    dia.fill(certo_)
    site.perde = 1
    with pg.expect_navigation(url=re.compile("feito=cotou")):
        forma.get_by_role("button", name="Anotar a resposta").click()
    sem = _dentro(dela, SEM_PRECO)
    assert site.perdidos == [200] and sem.locator("[value=desfez_a_cotacao]").count() == 1
    avisados = [d for d in defeitos if "Failed to load resource" in d]      # o navegador escreve no console a recusa e a queda, que este teste provocou
    assert avisados and len(set(avisados)) <= 2      # o motor do Chrome não escreve a queda
    defeitos[:] = [d for d in defeitos if d not in avisados]
    assert "R$ 1.250,00" in sem.inner_text() and "Respondeu" in sem.inner_text()
    baixa = dela.ctx.request.get(sem.get_by_role("link", name="proposta.pdf").evaluate("a => a.href"))
    assert baixa.body() == PROPOSTA
    with pg.expect_navigation(url=re.compile("feito=justificou")):
        sem.get_by_role("button", name="Usar esta justificativa").click()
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


@pytest.mark.parametrize("largura", [390, 1280, 1800])
def test_a_espera_anda_sozinha_e_o_servico_de_um_contrato_so_vai_as_empresas(navegador, site, largura, monkeypatch):  # noqa: F811
    """O preparo com o modelo falso: duas chamadas caem e a página chama de novo sozinha. Depois o serviço mostra a frase, o prazo muda no texto e a resposta entra com o arquivo."""
    monkeypatch.setenv(juiz_da_base_de_leitura.VARIAVEL_DO_PARAMETRO, "/teste/chave")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz_dos_precos, "do_item", lambda pedido, chave, chamada=None: {
        "so_deste_contrato": "Manutenção" in pedido["texto"], "depende_de": "O número de elevadores", "nomes": [], "custo_usd": 0.0})
    monkeypatch.setattr(juiz_dos_precos, "conferir", lambda pedido, compras, chave, *_resto: {
        "respostas": [{"id": c["id"], "veredito": "outro" if "GUIZO" in c["descricao"] else "mesmo", "cabem": None, "porque": "bola com guizo, para cegos" if "GUIZO" in c["descricao"] else ""}
                      for c in compras], "do_modelo": {c["id"] for c in compras}, "custo_usd": 0.0})
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    itens = [{"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for t, q in (("Bola de futsal oficial", "16"), ("Manutenção dos elevadores", "12"))]
    compra, defeitos = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": itens})["id"], []
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    dela = Pessoa(navegador, site, "saude", largura, defeitos)
    pg, quedas = dela.pg, []

    def cai(rota):
        quedas.append(rota.request.url)
        rota.fulfill(status=503, body="") if len(quedas) < 3 else rota.continue_()
    pg.route(re.compile(r"/precos\?.*prepara=1"), cai)
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    pg.get_by_text("A pesquisa está demorando mais do que o comum. Os preços aparecem na lista sozinhos.").wait_for()
    assert not re.search("de novo|outra vez|novamente", pg.locator("main").inner_text()) and pg.locator("details.item-preco[data-procurando]").count() == 2
    pg.locator("[data-prepara]:not(:has([data-procurando]))").wait_for(timeout=20_000)                  # ninguém clicou em nada
    assert len(quedas) == 3 and pg.locator("details.item-preco").count() == 2
    defeitos[:] = [d for d in defeitos if "status of 503" not in d]                   # as duas quedas são deste teste
    bola, servico = _dentro(dela, "Bola de futsal oficial"), _dentro(dela, "Manutenção dos elevadores")
    _abre(dela, "Bola de futsal oficial")
    bola.locator(".mais-precos > summary", has_text="de fora da conta").click()
    bola.get_by_text("É outro item: bola com guizo, para cegos.").first.wait_for()
    assert _aberto(servico) and "Este serviço é feito para um contrato só" in servico.inner_text() and servico.locator("textarea.texto-do-pedido").is_visible()
    dela.confere("o serviço de um contrato só")
    # o último dia da resposta muda dentro do texto
    prazo, texto = servico.locator("[data-prazo-do-pedido]"), servico.locator("textarea.texto-do-pedido")
    antes = prazo.input_value()
    assert f"até {antes}." in texto.input_value()
    prazo.fill("")
    prazo.press_sequentially("29012027")
    servico.get_by_role("button", name="Copiar o pedido").click()
    assert prazo.input_value() == "29/01/2027" and "até 29/01/2027." in texto.input_value() and antes not in texto.input_value()
    # a resposta com o arquivo no limite, pelo mesmo botão
    forma = servico.locator("form[enctype]")
    forma.locator("input[name=empresa]").fill("Elevadores Contagem Ltda")
    forma.locator("input[name=valor]").fill("1.480,00")
    forma.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    forma.locator("input[type=file]").set_input_files({"name": "proposta.pdf", "mimeType": "application/pdf", "buffer": PROPOSTA + b"0" * (4_000_000 - len(PROPOSTA))})
    forma.locator("[data-nome]", has_text="proposta.pdf (4,0 MB)").wait_for()
    with pg.expect_navigation(url=re.compile("feito=cotou")):
        forma.get_by_role("button", name="Anotar a resposta").click()
    servico = _dentro(dela, "Manutenção dos elevadores")
    servico.get_by_text("1 resposta de empresa").wait_for()
    baixa = dela.ctx.request.get(servico.get_by_role("link", name="proposta.pdf").evaluate("a => a.href"))
    assert len(baixa.body()) == 4_000_000 and "R$ 1.480,00" in servico.inner_text()
    dela.confere("a resposta do serviço")
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
    if fotos := os.environ.get("CONTATO_FOTOS_DOS_PRECOS"):
        pg.screenshot(path=f"{fotos}/servico_{largura}.png", full_page=True)


@pytest.mark.parametrize("gravou", [False, True], ids=["caiu antes de gravar", "gravou e a resposta se perdeu"])
def test_a_proposta_que_cai_no_envio_espera_na_pagina_e_sai_de_novo_sozinha_com_o_arquivo(navegador, site, gravou):  # noqa: F811
    compra, defeitos, de_verdade, quedas = _na_etapa_dos_precos(site), [], site.fonte._chamar, []
    dela = Pessoa(navegador, site, "saude", 1280, defeitos)
    pg = dela.pg

    def chamar(op, argumentos, **mais):
        if op != "precos.anotar" or quedas:
            return de_verdade(op, argumentos, **mais)
        quedas.append(de_verdade(op, argumentos, **mais) if gravou else None)
        raise tela_do_piloto.FonteIndisponivel("a conexão caiu no meio")

    site.fonte._chamar = chamar
    pg.goto(f"{site.raiz}/precos?processo={compra}")
    sem = _abre(dela, SEM_PRECO)
    forma = sem.locator("form[enctype]")
    forma.locator("input[name=empresa]").fill("Esportes Contagem Ltda")
    forma.locator("input[name=valor]").fill("1.250,00")
    forma.locator("input[name=dia]").press_sequentially(HOJE.strftime("%d%m%Y"))
    forma.locator("input[type=file]").set_input_files({"name": "proposta.pdf", "mimeType": "application/pdf", "buffer": PROPOSTA})
    aqui = pg.url
    forma.get_by_role("button", name="Anotar a resposta").click()
    forma.get_by_text(tela_visual.SAI_SOZINHO).wait_for()
    assert pg.url == aqui and forma.locator("input[type=file]").evaluate("c => c.files.length") == 1 and forma.locator("input[name=valor]").input_value() == "1.250,00"
    pg.wait_for_url(re.compile("feito=cotou"))
    _abre(dela, SEM_PRECO).get_by_role("link", name="proposta.pdf").wait_for()
    con = site.con()
    assert con.execute("SELECT count(*) FROM acao_na_pesquisa_de_precos WHERE acao = 'cotou'").fetchone()[0] == 1 == con.execute("SELECT count(*) FROM anexo_da_cotacao").fetchone()[0]
    assert not [d for d in defeitos if "status of 503" not in d], defeitos


RITMO_S = 2.5       # quanto o modelo falso demora em cada item. São 10 de cada vez, e os 50 chegam em uns 13 segundos


def _modelo_que_demora(monkeypatch) -> None:
    def do_item(pedido, chave, chamada=None):
        time.sleep(RITMO_S)
        return {"so_deste_contrato": False, "depende_de": "", "nomes": [], "custo_usd": 0.0}
    monkeypatch.setenv(juiz_da_base_de_leitura.VARIAVEL_DO_PARAMETRO, "/teste/chave")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz_dos_precos, "do_item", do_item)
    monkeypatch.setattr(juiz_dos_precos, "conferir", lambda pedido, compras, chave, *_resto: {
        "respostas": [{"id": c["id"], "veredito": "mesmo", "cabem": None, "porque": ""} for c in compras], "do_modelo": {c["id"] for c in compras}, "custo_usd": 0.0})


def test_com_50_itens_a_lista_abre_na_hora_e_cada_preco_entra_sem_tirar_a_pessoa_do_lugar(navegador, site, monkeypatch):  # noqa: F811
    """A página trocava de endereço sozinha quando os preços ficavam prontos. Agora ela fica: a pessoa abre um item, escreve a justificativa, e os outros preços entram em volta."""
    _modelo_que_demora(monkeypatch)
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    itens = [{"tipo": None, "codigo": None, "quantidade": str(ITENS[n % 16][1]), "texto": f"{ITENS[n % 16][0]} {n + 1}", "unidade": "unidade"} for n in range(50)]
    compra, defeitos, trocas = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": itens})["id"], [], []
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    dela = Pessoa(navegador, site, "saude", 1280, defeitos)
    pg, procurando = dela.pg, dela.pg.locator("details.item-preco[data-procurando]")
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    pg.on("framenavigated", lambda f: trocas.append(f.url))
    # a lista inteira na hora, com o nome e a quantidade de cada item, e nenhum aberto
    assert pg.locator("details.item-preco").count() == 50 and pg.locator("details.item-preco[open]").count() == 0 and procurando.count() >= 46
    assert pg.get_by_role("button", name="Enviar ao setor de compras").is_disabled() and "procurando os preços" in pg.locator(".valor-da-compra").inner_text()
    dela.confere("50 itens, com os preços chegando")
    # ela abre a trave antes do preço, e o que há dentro chega sem outro clique
    trave = _dentro(dela, "Trave de futsal com rede 15")
    trave.locator("summary").first.click()
    campo = trave.locator("textarea[name=texto]")
    campo.wait_for()
    campo.fill("")
    escrito, onde, prontos = "", [], []
    while (faltam := procurando.count()) and len(onde) < 200:
        campo.press_sequentially(letra := "Só duas empresas vendem. "[len(escrito) % 25])
        escrito += letra
        ja, texto = pg.evaluate("() => [document.querySelectorAll('.item-preco:not([data-procurando])').length, document.querySelector('[data-muda=conta]')?.textContent || '']")
        if texto:
            prontos.append(ja)
            assert f"{ja} de 50 itens" in texto, (ja, texto)       # a contagem e a lista andam juntas
        onde.append(round(campo.bounding_box()["y"]))
        pg.wait_for_timeout(120)
    assert prontos == sorted(prontos) and len(set(prontos)) >= 3 and faltam == 0, prontos
    pg.get_by_text("Só o que pede atenção").first.wait_for()
    onde.append(round(campo.bounding_box()["y"]))
    assert not trocas and len(set(onde)) == 1 and campo.input_value() == escrito and campo.evaluate("c => c === document.activeElement") and _aberto(trave), (trocas, set(onde))
    assert re.fullmatch(r"R\$ [\d.]+,\d\d", _total(dela)) and "procurando" not in pg.locator("#conteudo").inner_text().lower()
    dela.confere("50 itens, com os preços prontos")
    # o que ela escreveu grava, e a página volta no mesmo item
    trave.get_by_role("button", name="Usar esta justificativa").click()
    pg.get_by_text("Justificativa gravada.").first.wait_for()
    assert _aberto(trave) and escrito.strip() in trave.locator("textarea[name=texto]").input_value() and _a_vista(dela, trave) and procurando.count() == 0
    assert defeitos == [], "\n".join(defeitos)


# de cada quadro, depois de pintado: o que está debaixo do mouse, a altura dele na janela, se o item aberto ficou vazio e onde começa a frase da contagem. O que a página deixou marcado
# para o próximo quadro ela ainda acerta antes de pintar, e essa hora, que ninguém vê, não conta: na nuvem a medida caiu nela em 27/12/2026
CADA_QUADRO = """([x, y]) => { window.vistos = []; const canal = new MessageChannel(), quadro = requestAnimationFrame.bind(window); let marcados = 0;
  window.requestAnimationFrame = f => { marcados += 1; return quadro(t => { marcados -= 1; f(t); }); };
  canal.port1.onmessage = () => {
  const e = document.elementFromPoint(x, y), dele = e && e.closest('.item-preco, button'), aberto = document.querySelector('.item-preco[open] .dentro-do-item'), conta = document.querySelector('[data-muda=conta]');
  if (!marcados) vistos.push([dele && (dele.id || dele.textContent.trim()), dele && dele.getBoundingClientRect().top, !!aberto && !aberto.textContent.trim(), conta && conta.getBoundingClientRect().left]);
  quadro(() => canal.port2.postMessage(0)); }; canal.port2.postMessage(0); }"""


@pytest.mark.parametrize("onde", ["outro item", "o botão de enviar"])
def test_nada_se_mexe_debaixo_do_mouse_quando_o_preco_chega(navegador, site, monkeypatch, onde):  # noqa: F811
    """Ela abre um item antes do preço dele e leva o mouse para outro lugar. O que há dentro do item chega, com mais de duas janelas de altura, e o que está debaixo do mouse não sai de lá."""
    _modelo_que_demora(monkeypatch)
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    itens = [{"tipo": None, "codigo": None, "quantidade": "4", "texto": f"Trave de futsal com rede {n}", "unidade": "unidade"} for n in range(21, 33)]
    compra, defeitos = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": itens})["id"], []
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    dela = Pessoa(navegador, site, "saude", 1280, defeitos)
    pg = dela.pg
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    primeiro, alvo = _dentro(dela, "Trave de futsal com rede 21"), pg.get_by_role("button", name="Enviar ao setor de compras") if onde != "outro item" else _dentro(dela, "Trave de futsal com rede 23").locator("summary")
    primeiro.locator("summary").first.click()
    primeiro.get_by_text("aparecem aqui quando ficarem prontos").wait_for()
    alvo.scroll_into_view_if_needed()
    pg.wait_for_timeout(400)                                            # a página acaba de entrar
    caixa = alvo.bounding_box()
    ponto = [caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2]
    pg.mouse.move(*ponto)
    pg.evaluate(CADA_QUADRO, ponto)
    primeiro.locator("textarea[name=texto]").wait_for(state="attached")
    pg.locator("details.item-preco[data-procurando]").first.wait_for(state="detached")
    pg.wait_for_timeout(400)
    vistos = pg.evaluate("() => vistos")
    alturas, frase = [v[1] for v in vistos], {round(v[3]) for v in vistos if v[3] is not None}
    assert len({v[0] for v in vistos}) == 1 and vistos[0][0] and max(alturas) - min(alturas) <= 1, ({v[0] for v in vistos}, min(alturas), max(alturas))
    assert primeiro.evaluate("e => e.offsetHeight") > 1600 and not any(v[2] for v in vistos)       # cresceu, e em nenhum quadro ficou vazio
    assert len(frase) == 1, frase                                                                  # a contagem anda, e a frase dela não anda para o lado
    assert defeitos == [], "\n".join(defeitos)


def _modelo_na_porta(monkeypatch, demora_s: float = 0.0, **como) -> dict:
    """O modelo falso na porta da Anthropic: do nosso lado tudo é de verdade, a pergunta, a leitura da resposta e o que fica guardado. Volta o que foi perguntado e se ele está no ar."""
    dele = {"no_ar": True, "perguntas": []}
    responde = modelo_falso(**como)

    def chamar(_chave, corpo, **_):
        time.sleep(demora_s)
        if not dele["no_ar"]:
            raise juiz_da_base_de_leitura.ErroDoJuiz("HTTP 529")
        dele["perguntas"].append(json.dumps(corpo, sort_keys=True))
        return responde("", corpo)
    monkeypatch.setenv(juiz_da_base_de_leitura.VARIAVEL_DO_PARAMETRO, "/teste/chave")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chamar", chamar)
    return dele


def _compra(site, itens) -> int:
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    compra = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": [
        {"tipo": None, "codigo": None, "quantidade": str(q), "texto": t, "unidade": "unidade"} for t, q in itens]})["id"]
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    return compra


@pytest.mark.parametrize("quantos", [10, 50])
def test_a_tela_abre_em_ate_3_segundos_completa_sozinha_e_duas_paginas_pagam_uma_vez(navegador, site, monkeypatch, quantos):  # noqa: F811
    """Duas pessoas da secretaria abrem a mesma compra ao mesmo tempo. Cada página mostra a lista em até 3 segundos e se completa sem clique, e cada pergunta ao modelo é feita uma vez só."""
    dele = _modelo_na_porta(monkeypatch, demora_s=0.4)
    compra, defeitos = _compra(site, [(f"{ITENS[n % 16][0]} {n + 1}", ITENS[n % 16][1]) for n in range(quantos)]), []
    paginas = [Pessoa(navegador, site, "saude", 1280, defeitos).pg for _ in range(2)]
    for pg in paginas:
        comeco = time.monotonic()
        pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras", wait_until="commit")
        pg.locator("details.item-preco").nth(quantos - 1).wait_for()
        assert time.monotonic() - comeco <= 3.0 and pg.locator("details.item-preco").count() == quantos
    pg = paginas[0]
    linha = pg.locator("details.item-preco summary").nth(4)
    for _ in range(10):         # os preços chegam enquanto ela leva o mouse, e a linha pode descer antes de ele parar nela
        linha.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        caixa = linha.bounding_box()
        ponto = [caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2]
        pg.mouse.move(*ponto)
        if pg.evaluate("([x, y]) => !!(document.elementFromPoint(x, y) || document.body).closest('.item-preco')", ponto):
            break
    pg.evaluate(CADA_QUADRO, ponto)
    for uma in paginas:
        uma.locator("[data-prepara]:not(:has([data-procurando]))").wait_for(timeout=90_000)
        uma.locator(".valor-da-compra", has_text="R$").wait_for()
    pg.wait_for_timeout(300)
    vistos = pg.evaluate("() => vistos")
    assert len({v[0] for v in vistos}) == 1 and vistos[0][0] and max(v[1] for v in vistos) - min(v[1] for v in vistos) <= 1, list(dict.fromkeys((v[0], v[1] and round(v[1])) for v in vistos))
    vezes = collections.Counter(dele["perguntas"])
    assert {n for p, n in vezes.items() if "Compras:" in p} == {1} and {n for p, n in vezes.items() if "Compras:" not in p} == {juiz_dos_precos.VOTOS_DO_ITEM}
    assert len({_total_da(uma) for uma in paginas}) == 1 and defeitos == [], "\n".join(defeitos)


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_primeiro_preco_aparece_em_ate_3_segundos_antes_de_o_modelo_responder(navegador, site, monkeypatch, largura):  # noqa: F811
    """O modelo fica preso até a página mostrar os dez preços do banco, escritos como provisórios. Quando ele responde, a conferência troca cada um, e nada conta a troca como mudança."""
    _modelo_na_porta(monkeypatch)
    solta, chamar = threading.Event(), juiz_da_base_de_leitura.chamar
    monkeypatch.setattr(juiz_da_base_de_leitura, "chamar", lambda *a, **k: solta.wait(30) and chamar(*a, **k))
    compra, defeitos = _compra(site, [(t, q) for t, q, _ in ITENS[:10]]), []
    dela = Pessoa(navegador, site, "saude", largura, defeitos)
    pg, comeco, buscas = dela.pg, time.monotonic(), []
    pg.on("request", lambda r: buscas.append(r.url.split("&mostra=")[1]) if "&mostra=" in r.url else None)
    try:
        pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras", wait_until="commit")
        pg.locator("details.item-preco[data-procurando] summary", has_text="provisório").nth(9).wait_for()
        assert time.monotonic() - comeco <= 3.0 and pg.locator(".por-chegar").count() == 0
        assert sorted(buscas) == sorted(i.removeprefix("item-") for i in pg.locator("details.item-preco").evaluate_all("l => l.map(d => d.id)"))       # um item por pedido, e cada um uma vez só
        dela.confere("dez itens, com o preço provisório")
        assert pg.get_by_role("button", name="Enviar ao setor de compras").is_disabled() and "procurando os preços" in pg.locator(".valor-da-compra").inner_text()
        pg.locator("details.item-preco summary").first.click()
        pg.locator("details.item-preco[open]").get_by_text("aparecem aqui quando ficarem prontos").wait_for()
    finally:
        solta.set()
    pg.locator("[data-prepara]:not(:has([data-procurando]))").wait_for()
    pg.locator(".valor-da-compra", has_text="R$").wait_for()
    escrito = pg.locator("#conteudo").inner_text()
    assert not any(x in escrito for x in ("provisório", "Provisório", "antes R$", "se completaram")) and defeitos == [], (defeitos, escrito[:600])


def _total_da(pg) -> str:
    return re.search(r"R\$ [\d.]+,\d\d", pg.locator(".valor-da-compra").inner_text())[0]


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_provisorio_se_completa_na_pagina_aberta_e_a_pesquisa_nova_mostra_o_que_mudou(navegador, site, monkeypatch, largura):  # noqa: F811
    """O modelo cai: o preço da busca aparece escrito como provisório. Ele volta, e a página aberta se completa sozinha, avisa e não mexe no que ela escreve. Depois ela pede uma pesquisa nova."""
    monkeypatch.setattr(tela_dos_precos, "COMPLETA_DEPOIS_MS", 1500)
    dele = _modelo_na_porta(monkeypatch, outro=("GUIZO",))
    dele["no_ar"] = False
    compra, defeitos, trocas = _compra(site, (("Bola de futsal oficial", 16), ("Bola de basquete adulto", 16), ("Trave de futsal com rede", 2))), [], []
    dela = Pessoa(navegador, site, "saude", largura, defeitos)
    pg = dela.pg
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    pg.on("framenavigated", lambda f: trocas.append(f.url) if f == pg.main_frame and "procura=1" not in f.url else None)
    chamadas, no_servidor = [], []                                      # as chamadas do preparo que a página fez, e as que o servidor ainda não respondeu
    pg.on("request", lambda r: (chamadas.append(r.url), no_servidor.append(r)) if "prepara=1" in r.url else None)
    for acabou in ("requestfinished", "requestfailed"):
        pg.on(acabou, lambda r: no_servidor.remove(r) if r in no_servidor else None)
    pg.get_by_text("3 itens estão com o preço provisório.").wait_for(timeout=30_000)
    assert pg.locator("details.item-preco[data-provisorio]").count() == 3 and "com 3 preços provisórios" in pg.locator(".valor-da-compra").inner_text()
    futsal, trave, provisorio = _dentro(dela, "Bola de futsal oficial"), _dentro(dela, "Trave de futsal com rede"), _total(dela)
    dela.confere("os preços provisórios")
    fotos = os.environ.get("CONTATO_FOTOS_DOS_PRECOS")
    if fotos:
        pg.screenshot(path=f"{fotos}/provisorio_{largura}.png", full_page=True)
    # enquanto ela escreve num item provisório, a página espera, e o texto dela fica. Ela começa logo depois da primeira das duas chamadas de uma tentativa, e a segunda não sai
    _abre(dela, "Trave de futsal com rede")
    campo = trave.locator("textarea[name=texto]")
    with pg.expect_response(lambda r: "prepara=1" in r.url, timeout=30_000):
        pass
    campo.fill("Só duas empresas fazem esta trave.")
    pg.wait_for_timeout(200)
    ate_aqui, limite = len(chamadas), time.monotonic() + 30
    while no_servidor and time.monotonic() < limite:                    # a chamada que já tinha saído termina com o modelo fora do ar, e só depois ele volta
        pg.wait_for_timeout(50)
    dele["no_ar"] = True
    pg.wait_for_timeout(4_000)
    assert campo.input_value() == "Só duas empresas fazem esta trave." and pg.locator("details.item-preco[data-provisorio]").count() == 3
    assert chamadas[ate_aqui:] == [] and dele["perguntas"] == []
    trave.get_by_role("button", name="Usar esta justificativa").click()
    pg.get_by_text("Justificativa gravada.").first.wait_for()
    assert trave.get_attribute("data-provisorio") is None and "provisório" in trave.locator("summary").first.inner_text()       # ela confirmou este preço, e ele não muda sozinho
    trocas.clear()
    pg.get_by_text("Os preços provisórios se completaram em").wait_for(timeout=30_000)                                       # ninguém clicou, e a página não abriu de novo
    assert trocas == [] and _total(dela) != provisorio and pg.locator("details.item-preco[data-provisorio]").count() == 0
    mudou = pg.locator("details.item-preco", has=pg.locator(".nota-do-preco", has_text="antes R$")).first
    mudou.locator("summary").first.click()
    mudou.get_by_text("O preço provisório se completou em").wait_for()
    dela.confere("os preços completos")
    # a pesquisa nova: entra na base uma bola mais cara, e só a pedido o preço muda
    antes = futsal.locator(".celula").nth(2).inner_text().split("\n")[0]       # sem a nota do preço provisório, que muda quando a pesquisa nova termina
    con = db.conectar("compras", site.url, pasta_migracoes=compras_banco.PASTA)
    carregar(con, preco(9001, 124.0, descricao="BOLA DE FUTSAL OFICIAL"), preco(9002, 124.5, descricao="BOLA DE FUTSAL OFICIAL"))
    con.close()
    pg.reload()
    assert futsal.locator(".celula").nth(2).inner_text().split("\n")[0] == antes and pg.locator("[data-procurando]").count() == 0
    pg.get_by_role("button", name="Pesquisar os preços de novo").click()
    pg.get_by_text("A pesquisa nova terminou em").wait_for(timeout=30_000)
    assert f"antes {antes}" in futsal.locator("summary").first.inner_text() and "O valor da compra foi de R$" in pg.locator(".noticia-dos-precos").inner_text()
    dentro = _abre(dela, "Bola de futsal oficial")
    dentro.get_by_text("O que mudou na pesquisa nova de").wait_for()
    assert "2 preços entraram na conta" in dentro.inner_text() and "R$ 124,50" in dentro.inner_text()
    dela.confere("a pesquisa nova")
    assert defeitos == [], "\n".join(dict.fromkeys(defeitos))
    if fotos:
        pg.screenshot(path=f"{fotos}/pesquisa_nova_{largura}.png", full_page=True)


@pytest.mark.parametrize("largura", (1280, 390))
def test_o_valor_absurdo_nao_aparece_e_a_medida_sugerida_segue_sem_clique(navegador, site, largura, monkeypatch):  # noqa: F811
    """O saco de ração e o contrato inteiro da lavanderia, que em 27/12/2026 viraram R$ 67,39 o quilo e R$ 703.453 a lavagem, e a limpeza paga por duas medidas."""
    con = db.conectar("compras", site.url, pasta_migracoes=compras_banco.PASTA)
    lavanderia, caixa = "PRESTACAO DE SERVICOS DE LAVANDERIA HOSPITALAR", "LIMPEZA DE CAIXA D'AGUA"
    carregar(con, *(preco(n, v, descricao="RACAO SECA PARA CAES ADULTOS", unidade="QUILOGRAMA") for n, v in ((901, 5.6), (902, 6.0), (903, 6.4))),
             preco(904, 116.08, descricao="RACAO SECA PARA CAES ADULTOS SACO DE 20KG", unidade="KG"),
             *(preco(n, v, descricao=lavanderia, unidade="SERVICO") for n, v in ((911, 448145.07), (912, 689760.0), (913, 745175.0))),
             *(preco(n, v, descricao=caixa, unidade=u) for n, v, u in ((921, 11.0, "M3"), (922, 12.0, "M3"), (923, 13.0, "M3"), (924, 90.0, "HORA"), (925, 95.0, "HORA"))))
    con.close()
    _modelo_na_porta(monkeypatch)
    quem = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
    itens = [{"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": u} for t, q, u in (
        ("Ração seca para cães adultos", "900", "quilo"), ("Prestação de serviços de lavanderia hospitalar", "22500", "serviço"), ("Limpeza de caixa d'água", "40", "serviço"))]
    compra = site.chamar("pedido.abrir", {"usuario_id": quem["saude"], "secretaria": "saude", "itens": itens})["id"]
    caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    defeitos: list[str] = []
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    pg, expect = p.pg, playwright.expect
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    expect(_dentro(p, "Ração seca")).to_contain_text("R$ 5,90", timeout=20000)
    lavagem, limpeza = _dentro(p, "lavanderia"), _dentro(p, "caixa d'água")
    expect(lavagem.locator("summary").first).to_contain_text("A cotar", timeout=20000)
    expect(limpeza.locator("summary").first).to_contain_text("R$ 12,00", timeout=20000)
    fotos = os.environ.get("CONTATO_FOTOS_DOS_PRECOS")
    for item, nome in ((lavagem, "a_cotar"), (limpeza, "medida")):
        if not _aberto(item):
            item.locator("summary").first.click()
        if fotos:
            item.scroll_into_view_if_needed()
            item.screenshot(path=f"{fotos}/{nome}_{largura}_{navegador.browser_type.name}.png")
    expect(lavagem).to_contain_text("nenhuma diz o preço de uma unidade")
    expect(lavagem).to_contain_text("Peça o preço a pelo menos três empresas.")
    assert "R$ 703" not in pg.locator("main").inner_text() and "bilh" not in pg.locator("main").inner_text()
    # a medida mais comprada já está marcada e no valor: quem não clica em nada segue com ela
    expect(limpeza.locator(".medida.escolhida")).to_contain_text("por metro cúbico")
    expect(limpeza.locator("button.medida")).to_have_count(1)
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth") and defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_duvida_entre_o_rolo_e_o_metro_se_resolve_com_um_clique(navegador, site, largura, monkeypatch):  # noqa: F811
    """A mangueira de LED de R$ 13 o metro, que saía pelo preço do rolo de 100 metros. O item espera a resposta, sem mandar pedir preço a empresa nenhuma, e o clique dá o valor."""
    con = db.conectar("compras", site.url, pasta_migracoes=compras_banco.PASTA)
    carregar(con, *(preco(n, 1360.0 + n, descricao="MANGUEIRA DE LED ROLO 100M") for n in range(931, 937)), *(preco(n, 13.0 + (n - 940) / 100, descricao="MANGUEIRA DE LED", unidade="METRO") for n in range(941, 947)))
    con.close()
    _modelo_na_porta(monkeypatch)
    compra = _compra(site, [("Mangueira de LED", 100)])
    defeitos: list[str] = []
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    pg, expect = p.pg, playwright.expect
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    item = _dentro(p, "Mangueira de LED")
    expect(item.locator("summary").first).to_contain_text("Escolha a medida", timeout=20000)
    if not _aberto(item):
        item.locator("summary").first.click()
    expect(item.locator("button.medida")).to_have_count(2)
    expect(item.locator("button.medida", has_text="Mais provável")).to_contain_text("por metro")
    expect(item).not_to_contain_text("Peça o preço a pelo menos três empresas.")
    expect(pg.locator("main")).to_contain_text("O item que tem duas medidas precisa da sua escolha.")
    expect(pg.locator("main")).to_contain_text("O item ainda não tem preço.")
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    item.locator("button.medida", has_text="por metro").click()
    expect(_dentro(p, "Mangueira de LED").locator("summary").first).to_contain_text("R$ 13,", timeout=20000)
    expect(pg.locator("main")).not_to_contain_text("O item ainda não tem preço.")
    assert defeitos == []


@pytest.mark.parametrize("resposta", ["chega", "cai"])
def test_quem_comeca_a_escrever_enquanto_o_item_chega_nao_perde_o_texto(navegador, site, monkeypatch, resposta):  # noqa: F811
    """O preço provisório se completa com o item aberto. Ela escreve antes de o conteúdo novo dele chegar: o texto e o cursor ficam, e o resto entra em volta. Se a resposta cai, nada some."""
    monkeypatch.setattr(tela_dos_precos, "COMPLETA_DEPOIS_MS", 1500)
    dele = _modelo_na_porta(monkeypatch)
    dele["no_ar"] = False
    # duas traves, porque o primeiro item que falta resolver já vem com o conteúdo na mesma resposta. O outro é que pede o conteúdo dele à parte
    compra, defeitos, presas = _compra(site, (("Trave de futsal com rede 21", 2), ("Trave de futsal com rede 22", 2))), [], []
    dela = Pessoa(navegador, site, "saude", 1280, defeitos)
    pg = dela.pg
    pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    pg.get_by_text("2 itens estão com o preço provisório.").wait_for(timeout=30_000)
    trave = _abre(dela, "Trave de futsal com rede 22")
    justifica, valor = trave.locator("textarea[name=texto]"), trave.locator("input[name=valor]")
    justifica.wait_for()
    do_item = re.compile(r"[?&]dentro=")
    pg.route(do_item, lambda rota: rota.continue_() if presas else presas.append(rota))    # a primeira resposta do item fica presa no caminho, e as outras passam
    dele["no_ar"] = True
    limite = time.monotonic() + 40
    while not presas and time.monotonic() < limite:
        pg.wait_for_timeout(50)
    assert len(presas) == 1 and trave.locator(".preco-provisorio").count() == 1
    justifica.fill("Só duas empresas fazem esta trave.")
    valor.fill("2.500,00")
    trave.locator("input[type=file]").set_input_files({"name": "proposta.pdf", "mimeType": "application/pdf", "buffer": PROPOSTA})
    valor.evaluate("c => { c.focus(); c.setSelectionRange(1, 1); }")
    presas[0].continue_() if resposta == "chega" else presas[0].abort()
    if resposta == "chega":
        trave.locator(".preco-provisorio").wait_for(state="detached")   # o conteúdo novo entrou
    pg.wait_for_timeout(500)
    pg.keyboard.type("9")                                               # ela continua a escrever de onde estava
    assert (justifica.input_value(), valor.input_value()) == ("Só duas empresas fazem esta trave.", "29.500,00")
    assert valor.evaluate("c => c === document.activeElement") and trave.locator("textarea[name=texto]").count() == 1
    trave.get_by_role("button", name="Tirar o arquivo").click()         # o arquivo também ficou, e o botão dele ainda responde
    trave.get_by_text("Nenhum arquivo escolhido.").wait_for()
    trave.get_by_role("button", name="Usar esta justificativa").click()
    pg.get_by_text("Justificativa gravada.").first.wait_for()
    assert "Só duas empresas fazem esta trave." in _abre(dela, "Trave de futsal com rede 22").locator("textarea[name=texto]").input_value()
    defeitos[:] = [d for d in defeitos if resposta == "chega" or "Failed to load" not in d and "access control" not in d]      # a queda é deste teste
    assert defeitos == [], "\n".join(defeitos)


def test_o_cursor_no_campo_vazio_fica_quando_o_conteudo_vem_na_mesma_resposta(navegador, site, monkeypatch):  # noqa: F811
    """O primeiro item que falta resolver já vem com o conteúdo dentro da resposta dos preços. Ela só pôs o cursor no preço da empresa, e o que escreve depois da troca entra nele."""
    monkeypatch.setattr(tela_dos_precos, "COMPLETA_DEPOIS_MS", 1500)
    dele = _modelo_na_porta(monkeypatch)
    dele["no_ar"] = False
    compra, defeitos = _compra(site, (("Trave de futsal com rede 21", 2), ("Trave de futsal com rede 22", 2))), []
    dela = Pessoa(navegador, site, "saude", 1280, defeitos)
    dela.pg.goto(f"{site.raiz}/precos?processo={compra}&de=compras")
    dela.pg.get_by_text("2 itens estão com o preço provisório.").wait_for(timeout=30_000)
    trave = _abre(dela, "Trave de futsal com rede 21")
    trave.locator("input[name=valor]").focus()
    dele["no_ar"] = True
    trave.locator(".preco-provisorio").wait_for(state="detached", timeout=40_000)
    dela.pg.keyboard.type("2.500,00")
    assert trave.locator("input[name=valor]").input_value() == "2.500,00" and defeitos == [], "\n".join(defeitos)
