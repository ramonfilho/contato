"""Os quatro acertos de tela de 28/12/2026, com os arquivos do ar num navegador de verdade, sem janela.

Entrada: uma página pequena com o interface.js, o tela.css e o compra.css do sistema. Nada sai para a rede: cada pedido é respondido aqui.
O que acontece: um arquivo cai, um nome comprido aparece em duas larguras, e um campo fica vazio logo antes de a pessoa clicar num botão que está embaixo dele.
Saída: o arquivo chega sozinho e a equipe é avisada, nenhum nome sai cortado, e o botão não sai do lugar nem perde o clique."""
from __future__ import annotations

import json

import pytest

from contato import aviso_de_lentidao as aviso
from contato import tela_do_piloto as tela
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador, no motor da variável de ambiente
from tests.test_tela_do_piloto import BASE, SEGREDO, pedido

playwright = pytest.importorskip("playwright.sync_api")
RAIZ = "https://tela.invalid"
NOME = "Manutenção preventiva dos elevadores do hospital, com as peças trocadas e a visita de cada mês"
TITULO = "Aquisição de oxigênio medicinal em cilindros para a atenção básica, item 14"


@pytest.fixture
def abre(navegador):  # noqa: F811
    abertas = []

    def _abre(corpo, largura=1280, body="", **respostas):
        pg = navegador.new_context(viewport={"width": largura, "height": 844}, accept_downloads=True, reduced_motion="reduce").new_page()
        abertas.append(pg)
        estilos = "".join(f'<link rel="stylesheet" href="/{n}">' for n in ("govbr.css", "tema-bring.css", "interface.css", "tela.css", "compra.css"))
        pagina = (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Prova</title>{estilos}<script src="/interface-ajustes.js"></script><script src="/interface.js"></script></head>'
                  f'<body class="app" {body}><main id="conteudo">{corpo}</main></body></html>')

        def responde(rota):
            nome = rota.request.url.removeprefix(RAIZ + "/")
            if nome in respostas:
                return rota.fulfill(**respostas[nome]())
            arquivo = tela.PASTA_ESTATICA / nome
            return rota.fulfill(path=arquivo) if nome and arquivo.is_file() else rota.fulfill(body=pagina if not nome else "", content_type="text/html")
        pg.route("**/*", responde)
        pg.goto(RAIZ + "/")
        return pg
    yield _abre
    for pg in abertas:
        pg.context.close()


def _arquivo(pedidos, faltas, codigo=503):
    def responde():
        pedidos.append(1)
        return {"status": codigo, "body": ""} if len(pedidos) <= faltas else {"body": "x", "headers": {"content-type": "text/csv", "content-disposition": 'attachment; filename="precos.csv"'}}
    return responde


BOTAO = '<p><a class="br-button" href="/planilha" data-ui-baixa>Baixar a planilha</a></p>'


def test_o_arquivo_que_nao_vem_e_pedido_de_novo_sozinho_a_equipe_e_avisada_e_ele_chega(abre):
    pedidos, avisos = [], []
    pg = abre(BOTAO, body='data-ui-falha="/avisa"', planilha=_arquivo(pedidos, 3), avisa=lambda: avisos.append(1) or {"body": "{}", "content_type": "application/json"})
    with pg.expect_download(timeout=20_000) as chegou:
        pg.click("a[data-ui-baixa]")
        playwright.expect(pg.locator(".ui-faixa")).to_contain_text("O sistema está pedindo de novo sozinho.")
        playwright.expect(pg.locator(".ui-faixa")).to_contain_text("ele baixa sozinho nesta página quando ficar pronto. A equipe já foi avisada.")
    assert chegou.value.suggested_filename == "precos.csv" and (len(pedidos), len(avisos)) == (4, 1)
    playwright.expect(pg.locator(".ui-faixa")).to_have_count(0)


def test_o_arquivo_que_nao_existe_mais_nao_se_repete_e_sem_confirmacao_a_pagina_nao_diz_que_avisou(abre):
    pedidos = []
    pg = abre(BOTAO, body='data-ui-falha="/avisa"', planilha=_arquivo(pedidos, 9, 404), avisa=lambda: {"status": 503, "body": ""})
    pg.click("a[data-ui-baixa]")
    playwright.expect(pg.locator(".ui-faixa")).to_contain_text("O sistema não encontrou este arquivo: Baixar a planilha.")
    assert "avisada" not in pg.inner_text(".ui-faixa") and len(pedidos) == 1


CORTADO = "e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1"


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_nome_do_item_e_o_titulo_da_compra_aparecem_inteiros(abre, largura):
    cartao = '<ul class="compras"><li class="compra"><input type="radio" id="{0}"><label for="{0}"><strong>{1}</strong></label></li></ul>'
    pg = abre(f'<div class="lista-precos"><details class="item-preco"><summary><span class="nome">{NOME * 2}</span></summary></details></div>'
              + cartao.format("a", TITULO * 3) + f'<div class="de-fora">{cartao.format("b", TITULO)}</div>', largura)
    assert [pg.eval_on_selector(s, CORTADO) for s in (".nome", ".compra strong", ".de-fora strong")] == [False] * 3


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_frase_do_campo_vazio_nao_mexe_o_botao_e_o_clique_seguinte_chega(abre, largura):
    pg = abre('<form method="post" action="/"><div class="br-input"><label for="n">Nome</label><input id="n" name="nome" required></div><button class="br-button primary">Salvar</button></form>'
              '<p>Outra parte da página</p><button id="b" type="button">Bloquear o acesso</button>', largura)
    pg.evaluate("() => { window.cliques = 0; document.getElementById('b').addEventListener('click', () => { window.cliques += 1; }); }")
    pg.fill("#n", "a"), pg.fill("#n", "")
    pg.evaluate("() => document.fonts.ready.then(() => new Promise((ok) => setTimeout(ok, 300)))")      # a letra que chega depois muda a altura das linhas
    antes = pg.locator("#b").bounding_box()
    x, y = antes["x"] + 20, antes["y"] + antes["height"] - 4
    pg.locator("p", has_text="Outra parte").click()      # o clique que tira a pessoa do campo
    pg.mouse.move(x, y), pg.mouse.down()
    pg.wait_for_timeout(100)
    pg.mouse.up()
    playwright.expect(pg.locator(".ui-erro")).to_have_text("Preencha o campo Nome.")
    assert pg.locator("#b").bounding_box() == antes and pg.evaluate("() => window.cliques") == 1


def test_o_aviso_do_arquivo_vai_ao_registro_e_vira_email_mesmo_com_a_lentidao_calada(monkeypatch, capsys):
    monkeypatch.setenv(aviso.VARIAVEL_DO_TOPICO, "topico")
    banco: list[str] = []
    fonte = tela.Fonte(lambda op, a, **k: banco.append(op), disparar=lambda op, a: banco.append(op))
    evento = {**pedido("/arquivo-que-nao-veio", "POST", {"pagina": f"{BASE}/precos"}), "headers": {"sec-fetch-site": "same-origin"}}
    assert tela.tratar(evento, fonte, SEGREDO, BASE)["statusCode"] == 403 and aviso.ARQUIVO not in capsys.readouterr().out      # sem sessão, nada se anota
    evento["cookies"] = [f"{tela.COOKIE}={tela.abrir_sessao(SEGREDO, 7)}"]
    assert tela.tratar(evento, fonte, SEGREDO, BASE)["statusCode"] == 200 and banco == []      # a página manda o aviso sozinha: ele não depende do banco nem vira linha no registro de acesso
    linha, mandados = capsys.readouterr().out.strip(), []
    calado = f"{aviso.MINHA} {json.dumps({'lido_ate': 9_700.0, 'cala_ate': 99_999.0, 'cala_a_crise_ate': 99_999.0})}"
    aviso.conferir(lambda: 10_000.0, lambda grupos, frases, inicio, fim: [(9_700.0, calado)] if frases == (aviso.MINHA,) else [(9_800.0, linha)], lambda *x: mandados.append(x))
    assert [m[0] for m in mandados] == [aviso.ASSUNTO_ARQUIVO] and "Pesquisa de preços (1)" in mandados[0][1]
