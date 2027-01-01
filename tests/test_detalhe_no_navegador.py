"""A pergunta do detalhe que muda o preço, no Novo pedido, num navegador de verdade e sem janela. Sem o Playwright ou sem o Chromium instalado, o arquivo é pulado."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from contato import detalhe_do_preco as detalhe
from contato import tela_visual as visual
from tests.test_detalhe_do_preco import PILHA, SACO
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do Chromium
from tests.test_pedido_no_navegador import _abriu, _gravados, tela_do_pedido  # noqa: F401 - a fixture da página
from tests.test_telas_sem_corte_no_navegador import con  # noqa: F401 - a fixture do banco

playwright = pytest.importorskip("playwright.sync_api")
DO_ARQUIVO = detalhe._itens
ITENS = [(21, "PILHA, NOME: PILHA"), (22, "PILHA, MATERIAL: ALCALINA"), (23, "PILHA, TAMANHO: PALITO , MODELO: AAA"), (24, "SACO PLÁSTICO LIXO, COR: PRETA"),
         # três itens de verdade, com o código e a descrição do Catálogo
         (455224, "SACO PLÁSTICO LIXO, COR: VERMELHA , LARGURA: 96,50 CM, ALTURA: 122 CM, CARACTERÍSTICAS ADICIONAIS: AUTOCLAVÁVEL , ESPESSURA: 70 MICRA, APLICAÇÃO: COLETA DE RESÍDUOS INFECTANTES , MATERIAL: POLIETILENO ALTA DENSIDADE"),
         (251427, "CAMISETA, TIPO: UNISSEX , TIPO MANGA: CURTA , TIPO GOLA: CARECA , TAMANHO: MÉDIO , CARACTERÍSTICAS ADICIONAIS: IMPRESSÃO EM SILK-SCREEN 6 CORES FRENTE / 2 CORES , MATERIAL: MALHA PV"), (296444, "LIXEIRA, CAPACIDADE: 100 L"), (150374, "CESTO LIXO, NOME: CESTO LIXO"), (287945, "CADEIRA, MATERIAL: PLÁSTICO , COR: BRANCA , CARACTERÍSTICAS ADICIONAIS: EMPILHAVÉL , TIPO: SEM BRAÇO")]


@pytest.fixture(autouse=True)
def ligada(monkeypatch, con):  # noqa: F811
    monkeypatch.setattr(detalhe, "_itens", lambda: {tuple(detalhe.palavras(i["nome"])): i for i in (PILHA, SACO)})
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT i.tipo, x.codigo, x.descricao, i.grupo_codigo, i.grupo_nome, i.situacao, i.incluido_em FROM item_do_catalogo_federal i, unnest(%s::int[], %s::text[]) x(codigo, descricao) "
                "WHERE i.tipo = 'material' AND i.codigo = 1", ([c for c, _ in ITENS], [d for _, d in ITENS]))


def _escolher(t, n, codigo):
    """O item da linha pela lista, ou pela opção à vista quando há."""
    a_vista = t.linha(n, f"[data-a-vista] input[value='material:{codigo}']")
    if a_vista.count():
        a_vista.click()
    else:
        t.na_tela(n).click()
        t.pg.locator(f"#i_{n}-opcoes li").filter(has_text=f"Material {codigo} ").click()


def _a_pergunta(t, n=1):
    return t.linha(n, "[data-detalhe]:visible")


def _pilha(t, codigo=21):
    t.escrever(1, "pilha")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[name='i_1']")).to_have_count(1)
    _escolher(t, 1, codigo)


def test_a_pergunta_aparece_com_o_item_e_a_resposta_entra_no_texto(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    _pilha(t)
    playwright.expect(_a_pergunta(t)).to_have_count(1)
    assert _a_pergunta(t).locator("legend").inner_text() == "Qual o tamanho?" and not t.linha(1, "[data-detalhe] input:checked").count()
    consultas = len(t.consultas)
    _a_pergunta(t).get_by_text("palito").click()
    playwright.expect(t.pg.locator("#t_1")).to_have_value("pilha, tamanho palito")
    _a_pergunta(t).get_by_text("grande").click()                                          # a resposta nova toma o lugar da outra
    playwright.expect(t.pg.locator("#t_1")).to_have_value("pilha, tamanho grande")
    t.pg.wait_for_timeout(300)
    assert len(t.consultas) == consultas and t.item(1).input_value() == "material:21"     # o item fica, e nada é consultado de novo
    t.falta()
    t.pg.click("button[value=abrir]")
    _abriu(t)
    assert _gravados(con) == [(21, "pilha, tamanho grande")]


def test_a_resposta_que_nao_esta_na_lista_nao_abre_o_pedido(tela_do_pedido, con):  # noqa: F811
    """A conferência de 01/01/2027 trocou o valor da resposta na página, e o servidor gravou o que veio."""
    t = tela_do_pedido
    _pilha(t)
    playwright.expect(_a_pergunta(t)).to_have_count(1)
    t.pg.evaluate("() => { const r = document.querySelector('[data-detalhe] input'); r.type = 'hidden'; r.value = 'RESPOSTA QUE NAO EXISTE'; }")
    t.falta()
    t.pg.click("button[value=abrir]")
    playwright.expect(t.pg.get_by_text("Escolha de novo a resposta da linha 1, ou siga sem responder.").first).to_be_visible()
    assert _gravados(con) == [] and "RESPOSTA" not in t.pg.locator("#t_1").input_value()


def test_a_pessoa_segue_sem_responder(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    _pilha(t)
    playwright.expect(_a_pergunta(t)).to_have_count(1)
    t.falta()
    t.pg.click("button[value=abrir]")
    _abriu(t)
    assert _gravados(con) == [(21, "pilha")]


def test_o_item_que_ja_diz_o_tamanho_nao_pergunta_e_a_resposta_sai_com_ele(tela_do_pedido):  # noqa: F811
    t = tela_do_pedido
    _pilha(t)
    _a_pergunta(t).get_by_text("palito").click()
    _escolher(t, 1, 22)                                                                   # a mesma pergunta: a resposta continua valendo
    playwright.expect(t.pg.locator("#t_1")).to_have_value("pilha, tamanho palito")
    _escolher(t, 1, 23)
    playwright.expect(t.pg.locator("#t_1")).to_have_value("pilha")
    playwright.expect(_a_pergunta(t)).to_have_count(0)
    t.falta()


def test_quem_ja_disse_no_texto_nao_ve_a_pergunta(tela_do_pedido):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "pilha palito")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[name='i_1']")).to_have_count(1)
    assert not t.linha(1, "[data-detalhe]").count()


def test_a_pergunta_que_saiu_na_limpeza_nao_aparece_e_o_pedido_abre(tela_do_pedido, con, monkeypatch):  # noqa: F811
    """Com o arquivo de verdade: a capacidade do saco de lixo saiu na leitura das perguntas, e a pessoa segue sem ela."""
    monkeypatch.setattr(detalhe, "_itens", DO_ARQUIVO)
    detalhe._palavras_de.cache_clear()
    t = tela_do_pedido
    t.escrever(1, "saco de lixo")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[name='i_1']")).to_have_count(1)
    _escolher(t, 1, 455224)
    assert not _a_pergunta(t).count()
    t.falta()
    t.pg.click("button[value=abrir]")
    _abriu(t)
    assert _gravados(con) == [(455224, "saco de lixo")]


@pytest.mark.parametrize("largura", [1385, 390])
@pytest.mark.parametrize("texto,codigo,pergunta,resposta", [("cadeira", 287945, "Qual o tipo de espaldar?", "médio"), ("cesto de lixo", 150374, "Qual a capacidade?", "100 L"), ("camiseta", 251427, "Qual a cor?", "azul marinho"), ("lixeira", 296444, "Qual o material?", "aço inoxidável")])
def test_os_itens_de_verdade_perguntam_com_um_clique_e_cabem_na_tela(tela_do_pedido, monkeypatch, texto, codigo, pergunta, resposta, largura):  # noqa: F811
    """Com o arquivo de verdade e três itens do Catálogo Federal: uma medida, uma cor e um material, com oito respostas, ou menos quando as iguais foram juntadas. A cadeira já diz o material, e pergunta o segundo detalhe."""
    monkeypatch.setattr(detalhe, "_itens", DO_ARQUIVO)
    detalhe._palavras_de.cache_clear()
    t = tela_do_pedido
    t.pg.set_viewport_size({"width": largura, "height": 900})
    t.escrever(1, texto)
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[name='i_1']")).to_have_count(1)
    _escolher(t, 1, codigo)
    playwright.expect(_a_pergunta(t)).to_contain_text(visual.DETALHE_DO_PRECO)
    assert _a_pergunta(t).count() == 1 and _a_pergunta(t).locator("legend").inner_text() == pergunta and _a_pergunta(t).locator("input").count() == {"cadeira": 3, "lixeira": 6}.get(texto, 8) and not _a_pergunta(t).locator("input:checked").count()
    fotos = os.environ.get("FOTOS_DO_DETALHE")
    for nome in ("pergunta", "respondida"):
        if nome == "respondida":
            _a_pergunta(t).get_by_text(resposta, exact=True).click()                      # um clique, e mais nenhum
            playwright.expect(t.pg.locator("#t_1")).to_have_value(f"{texto}, {pergunta.split(' ', 2)[2][:-1]} {resposta}")
        caixa = _a_pergunta(t).bounding_box()
        assert caixa["x"] >= 0 and caixa["x"] + caixa["width"] <= largura and t.pg.evaluate("document.documentElement.scrollWidth") <= largura
        if fotos:
            t.pg.evaluate("scrollTo(0, 0)")
            t.pg.wait_for_timeout(400)
            t.pg.screenshot(path=str(Path(fotos) / f"{texto.replace(' ', '_')}_{nome}_{largura}.png"), full_page=True)
