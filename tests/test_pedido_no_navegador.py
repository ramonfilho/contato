"""O Novo pedido num navegador de verdade, sem janela: cada linha é consultada sozinha enquanto a pessoa escreve a seguinte (24/12/2026).

Entrada: a tela sobre o banco de teste e o Chromium do Playwright. Nada sai para a rede: cada pedido do navegador é respondido aqui, pela própria tela.
O que acontece: o teste segura ou derruba a consulta de uma linha, e lê o que a página mostra e o que ficou gravado.
Saída: a linha lenta não segura as outras, no máximo CONSULTAS_JUNTAS_DO_PEDIDO saem juntas, e nenhum pedido abre com item que ninguém escolheu para o texto da linha.
Sem o Playwright ou sem o Chromium instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import re
import sys
import unicodedata
from urllib.parse import parse_qs

import pytest

from contato import escolha_do_item, etapas_da_compra, ia_sem_resposta
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests.test_espera_no_navegador import navegador, pedido_cortado  # noqa: F401 - a fixture do Chromium
from tests.test_telas_sem_corte_no_navegador import (  # noqa: F401 - as fixtures das telas
    CHAVE,
    CURTA,
    LETRAS_E_CAMPOS,
    LONGA,
    Telas,
    con,
)

playwright = pytest.importorskip("playwright.sync_api")


ABRIR = "button.primary[value=abrir]"


class Pedido(Telas):
    """`regra(q)` diz o que fazer com a consulta de cada linha: "responde", "segura" (fica em `presas`) ou "cai" (503). A escolha do modelo, que a página pede junto, fica em `escolhas`
    pelo texto, e com `segura_a_escolha` ela só chega em soltar_as_escolhas. `falha_da_escolha` diz como ela falta: "vazia" (o modelo não respondeu), "cai" ou "demora"."""

    def __init__(self, navegador, con, perfil="saude", janela=(1366, 768)):  # noqa: F811
        super().__init__(navegador, con, perfil, janela)
        self.regra, self.presas, self.consultas, self.juntas, self.mais_juntas, self.erros = lambda q: "responde", [], [], 0, 0, []
        self.escolhas, self.segura_a_escolha, self.escolhas_presas, self.falha_da_escolha = [], False, [], ""
        # o motor do Chrome avisa quando a página seguinte corta a troca com movimento, e nada se perde (tests/test_espera_no_navegador.py)
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)) if "Transition was skipped" not in str(e) and not pedido_cortado(e) else None)
        self.abrir("/pedido")

    def _responder(self, rota):
        campos = {k: v[0] for k, v in parse_qs(rota.request.post_data or "").items()}
        if campos.get("acao") == "escolher":
            self.escolhas.append(campos["t"])
            if self.falha_da_escolha:
                return {"vazia": lambda: rota.fulfill(status=204, body=""), "cai": rota.abort, "demora": lambda: None}[self.falha_da_escolha]()
            return self.escolhas_presas.append(rota) if self.segura_a_escolha else super()._responder(rota)
        if campos.get("acao") != "linha":
            if campos and rota.request.method == "POST":
                self.enviado = campos
            return super()._responder(rota)
        q = campos.get("p") or campos.get("b") or campos["t"]
        self.consultas.append(q)
        self.juntas += 1
        self.mais_juntas = max(self.mais_juntas, self.juntas)
        destino = self.regra(q)
        if destino == "segura":
            self.presas.append(rota)
            return
        self.juntas -= 1
        if destino == "cai":
            rota.fulfill(status=503, body="")
        else:
            super()._responder(rota)

    def soltar(self):
        self.juntas -= 1
        super()._responder(self.presas.pop(0))

    def soltar_as_escolhas(self):
        while self.escolhas_presas:
            super()._responder(self.escolhas_presas.pop(0))

    def escolher_na_lista(self, n, qual):
        self.na_tela(n).click()
        self.pg.locator(f"#i_{n}-opcoes li").nth(qual).click()

    def escrever(self, n, texto, quantidade="2"):
        self.pg.fill(f"#t_{n}", texto)
        self.pg.fill(f"#n_{n}", quantidade)

    def falta(self, frase=""):
        """O que o botão Abrir pedido diz que falta. Ele não aceita o clique enquanto diz, e sem nada a dizer ele volta a ser o Abrir pedido."""
        botao = self.pg.locator("button.primary[value=abrir]")
        playwright.expect(botao).to_have_text(frase or "Abrir pedido", timeout=8000)
        assert (botao.get_attribute("aria-disabled") == "true") == bool(frase)
        if frase:
            botao.click(force=True)
            self.pg.wait_for_timeout(150)
            assert not hasattr(self, "enviado") or self.enviado.get("acao") != "abrir" or self.pg.locator("form[data-pedido]").count()

    def marcar(self, n, codigo):
        """A escolha entre as opções à vista."""
        self.linha(n, f"[data-a-vista] input[value='material:{codigo}']").click()

    def item(self, n):
        """O valor que vai no envio. Quem aparece na tela é o campo da lista que abre."""
        return self.pg.locator(f"select#i_{n}")

    def na_tela(self, n):
        return self.pg.locator(f"#i_{n}-campo")

    def linha(self, n, qual=""):
        return self.pg.locator(f"tr[data-linha='{n}'] {qual}")

    def procurar(self, n, nome):
        if not self.linha(n, "details[open]").count():
            self.linha(n, "summary").click()
        self.pg.fill(f"#p_{n}", nome)
        self.linha(n, "[data-procurar]").click()


@pytest.fixture
def tela_do_pedido(navegador, con):  # noqa: F811
    t = Pedido(navegador, con)
    yield t
    assert t.erros == []


def _nome(n):
    """Uma palavra que só um item do catálogo de mentira tem."""
    return f"mola{'bcdfghjklm'[n // 10]}{'bcdfghjklm'[n % 10]}x"


@pytest.fixture
def cada_linha_um_item(con):  # noqa: F811
    """O item 100 + n do catálogo responde por _nome(n). Cada item entra uma vez só no pedido, e o pedido de muitas linhas precisa de muitos itens."""
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT i.tipo, 100 + x.n, x.nome, i.grupo_codigo, i.grupo_nome, i.situacao, i.incluido_em FROM item_do_catalogo_federal i, unnest(%s::text[]) WITH ORDINALITY x(nome, n) "
                "WHERE i.tipo = 'material' AND i.codigo = 1", ([_nome(n).upper() for n in range(1, 51)],))


PROCURANDO, ESCOLHA, TERMO = (lambda n, q=q: visual.NO_BOTAO[q].format(n=n) for q in ("procura", "escolha", "termo"))


def _cabe_nas_duas_larguras(t):
    """O aviso inteiro, sem corte, no celular e no computador."""
    for largura in (390, 1385):
        t.pg.set_viewport_size({"width": largura, "height": 844})
        assert t.cortes() == [], largura


def _gravados(con):  # noqa: F811
    return [(l["codigo"], l["texto"]) for l in con.execute("SELECT codigo, texto FROM item_do_pedido ORDER BY id").fetchall()]


def test_a_linha_lenta_nao_segura_as_outras_e_cada_uma_e_consultada_uma_vez(tela_do_pedido, con, cada_linha_um_item):  # noqa: F811
    t = tela_do_pedido
    t.regra = lambda q: "segura" if q == _nome(1) else "responde"
    for n in range(1, 5):
        t.escrever(n, _nome(n))
    for n in (2, 3, 4):
        playwright.expect(t.item(n)).to_have_value(f"material:{100 + n}")
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_have_text(f"Linha 1: {visual.ESPERA_DA_LINHA}")
    t.soltar()
    playwright.expect(t.item(1)).to_have_value("material:101")
    assert sorted(t.consultas) == sorted(_nome(n) for n in range(1, 5))
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [c for c, _ in _gravados(con)] == [101, 102, 103, 104]


def test_saem_no_maximo_duas_consultas_ao_mesmo_tempo(tela_do_pedido):
    t = tela_do_pedido
    t.regra = lambda q: "segura"
    for n in range(1, 6):
        t.escrever(n, f"bola {n}")
    t.pg.wait_for_timeout(200)
    assert len(t.presas) == visual.CONSULTAS_JUNTAS_DO_PEDIDO == 2
    t.regra = lambda q: "responde"
    t.soltar(), t.soltar()
    for n in range(1, 6):
        playwright.expect(t.na_tela(n)).to_be_visible()
    assert t.mais_juntas == 2


def test_o_botao_diz_qual_linha_procura_nao_aceita_o_clique_e_depois_abre_no_primeiro(tela_do_pedido, con):  # noqa: F811
    """Ramon, 01/01/2027, às 14:36:22: "Abrir pedido deve ser one shot"."""
    t = tela_do_pedido
    t.falta()                                                                                  # a página vazia abre com o botão de sempre, e quem diz o que falta é a frase do campo
    t.escrever(1, "bola futsal")
    playwright.expect(t.na_tela(1)).to_be_visible()
    t.regra = lambda q: "segura"
    t.pg.fill("#n_2", "3")
    t.pg.fill("#t_2", "filtro desidratador")
    playwright.expect(t.pg.locator(ABRIR)).to_have_text(visual.NO_BOTAO["texto"].format(n=2))      # escreveu, e a procura sai quando ela deixa o campo
    t.pg.locator(ABRIR).click(force=True)
    t.falta(PROCURANDO(2))
    assert _gravados(con) == []
    t.soltar()
    t.falta()
    t.pg.wait_for_timeout(300)
    assert _gravados(con) == [], "abriu sem o clique dela"
    t.pg.locator(ABRIR).click(force=True)
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola futsal"), (2, "filtro desidratador")]


@pytest.mark.parametrize("sai", ["procura de novo", "outro item"])
def test_a_linha_que_falha_e_refeita_e_a_pessoa_procura_de_novo_ou_segue_com_o_texto(tela_do_pedido, con, sai):  # noqa: F811
    t = tela_do_pedido
    t.regra = lambda q: "cai" if "filtro" in q else "responde"
    t.escrever(1, "filtro desidratador")
    t.escrever(2, "bola futsal")
    playwright.expect(t.na_tela(2)).to_be_visible()
    playwright.expect(t.linha(1, "[data-item]")).to_contain_text(f"Linha 1: {visual.LINHA_SEM_RESPOSTA}", timeout=8000)
    assert t.consultas.count("filtro desidratador") == 3 and t.linha(1, "[data-outro-item]").is_visible()
    t.falta(ESCOLHA(1))
    if sai == "outro item":
        t.linha(1, "[data-outro-item]").click()
    else:
        t.regra = lambda q: "responde"
        assert t.pg.input_value("#p_1") == "filtro desidratador"                               # procurar o mesmo texto de novo é um clique
        t.linha(1, "[data-procurar]").click()
        playwright.expect(t.item(1)).to_have_value("material:2")
    t.falta()
    t.pg.click(ABRIR)
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(None if sai == "outro item" else 2, "filtro desidratador"), (1, "bola futsal")]


def test_o_texto_mudado_no_meio_da_consulta_vale_o_ultimo_e_a_troca_consulta_so_a_linha(tela_do_pedido):
    t = tela_do_pedido
    t.regra = lambda q: "segura" if q == "bola futsal" else "responde"
    t.escrever(1, "bola futsal")
    t.pg.fill("#t_1", "filtro desidratador")
    t.pg.press("#t_1", "Tab")
    t.soltar()
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.procurar(1, "bola 4")
    playwright.expect(t.item(1)).to_have_value("material:1")
    assert t.consultas == ["bola futsal", "filtro desidratador", "bola 4"]
    t.pg.fill("#t_1", "")
    t.pg.press("#t_1", "Tab")
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_have_text("")


def test_enter_passa_ao_campo_seguinte_e_nunca_abre_o_pedido(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.pg.fill("#t_1", "bola futsal")
    t.pg.press("#t_1", "Enter")
    onde = lambda: t.pg.evaluate("document.activeElement.id || document.activeElement.textContent")  # noqa: E731
    assert onde() == "n_1"
    t.pg.fill("#n_1", "2")
    playwright.expect(t.na_tela(1)).to_be_visible()
    t.pg.press("#n_1", "Enter")
    assert onde() == "u_1-ui"                                                            # a unidade se escolhe escrevendo, na lista do pacote de interface
    t.pg.press("#u_1-ui", "Enter")
    assert onde() == "t_2" and _gravados(con) == [] and not hasattr(t, "enviado")
    t.pg.press("#u_5-ui", "Enter")
    assert onde() == "Mais uma linha"
    t.pg.keyboard.press("Enter")
    assert onde() == "t_6" and not hasattr(t, "enviado")


def test_a_regra_de_espaco_da_pagina_e_a_do_servidor_concordam_em_todos_os_caracteres(tela_do_pedido, con, cada_linha_um_item):  # noqa: F811
    """Todos os códigos do Unicode, pelas duas expressões que o tela.js monta com as listas da página e pelas do servidor. Depois, a marca colada, com clique de verdade."""
    t = tela_do_pedido
    codigo = (tela.PASTA_ESTATICA / "tela.js").read_text(encoding="utf-8")
    monta = re.search(r"var expressao = (function .+?\n  \});", codigo, re.S)[1]
    for atributo, do_servidor in (("data-somem", tela.INVISIVEIS), ("data-viram-espaco", tela.ESPACOS)):
        da_pagina = set(t.pg.evaluate(f"""() => {{ const lista = document.querySelector('script[src*="tela.js"]').getAttribute('{atributo}');
            const r = ({monta})(lista, ''), a = []; for (let i = 0; i < 0x110000; i++) {{ r.lastIndex = 0;
            if ((i < 0xD800 || i > 0xDFFF) && r.test(String.fromCodePoint(i))) a.push(i); }} return a; }}"""))
        assert da_pagina == {i for i in range(0x110000) if do_servidor.fullmatch(chr(i))} and da_pagina
    con.execute("UPDATE item_do_catalogo_federal SET descricao = 'PARAFUSO ' || descricao WHERE codigo > 100")
    a, b, c, d = (f"parafuso {_nome(n)}" for n in range(1, 5))
    for n, (letra, texto) in enumerate([("t", "\ufeff" + a), ("t", b.replace(" ", "\ufeff")), ("p", c + "\ufeff"), ("p", d.replace(" ", "\x85"))], 1):
        if letra == "p":
            t.escrever(n, f"bola {n}")
            t.linha(n, "summary").click()
        t.pg.evaluate("([id, texto]) => { const c = document.getElementById(id); c.focus(); c.value = texto; c.dispatchEvent(new Event('change', {bubbles: true})); }",
                      [f"{letra}_{n}", texto])
        if letra == "p":
            t.linha(n, "[data-procurar]").click()
            playwright.expect(t.linha(n, "[data-trocou]")).to_be_visible()
        t.pg.evaluate("([id, texto]) => { document.getElementById(id).value = texto; }", [f"n_{n}", ("\ufeff16", "16\u200b", "1\u00a0000", "\u202a16\u200e")[n - 1]])
        playwright.expect(t.na_tela(n)).to_be_visible()
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [int(l["quantidade"]) for l in con.execute("SELECT quantidade FROM item_do_pedido ORDER BY id").fetchall()] == [16, 16, 1000, 16]
    assert [i for i, _ in _gravados(con)] == [101, 102, 103, 104] and set(t.consultas) == {a, b, c, d, "bola 3", "bola 4"}


def test_a_linha_que_espera_para_refazer_solta_a_vaga_e_volta_quando_a_internet_volta(tela_do_pedido):
    t = tela_do_pedido
    t.regra = lambda q: "cai" if "ruim" in q else "responde"
    t.escrever(1, "bola ruim 1")
    t.escrever(2, "bola ruim 2")
    t.escrever(3, "bola futsal")
    playwright.expect(t.na_tela(3)).to_be_visible(timeout=900)                           # as duas ruins ainda estão no intervalo de 1 s
    for n in (1, 2):
        playwright.expect(t.pg.locator(f"tr[data-linha='{n}'] [data-item]")).to_contain_text(f"Linha {n}: {visual.LINHA_SEM_RESPOSTA}", timeout=8000)
    t.regra = lambda q: "responde"
    t.pg.evaluate("window.dispatchEvent(new Event('online'))")
    for n in (1, 2):
        playwright.expect(t.na_tela(n)).to_be_visible()


@pytest.fixture
def modelo_de_mentira(monkeypatch):
    """O modelo escolhe a BOLA FUTSAL (material:1) para "bola 4" e o filtro (material:2) para os outros textos, com as duas opções à vista. O resto do caminho é o do ar."""
    itens = [{"tipo": "material", "codigo": 1, "descricao": CURTA}, {"tipo": "material", "codigo": 2, "descricao": "BOLA FUTSAL " + LONGA}]

    def escolher(texto, *_, **__):
        em_ordem = itens if "4" in texto else itens[::-1]
        return {"itens": em_ordem, "a_vista": em_ordem, "por": "escolha", "custo": 0.005}
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", escolher)


def test_a_escolha_do_modelo_chega_depois_da_sugestao_e_a_troca_da_pessoa_fica(tela_do_pedido, con, modelo_de_mentira, cada_linha_um_item):  # noqa: F811
    """A linha que recebe a escolha (27/12/2026): a sugestão da busca fica na tela enquanto o modelo pensa, e nada troca o que a pessoa escolheu. Na dúvida do modelo, as opções chegam sem
    nenhuma marcada, e quem escolhe é ela (Ramon, 01/01/2027: "Escolhe")."""
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.escrever(1, "bola futsal")
    t.escrever(2, "bola 4")
    t.pg.click("h1")
    for n in (1, 2):
        playwright.expect(t.item(n)).to_have_value("material:1")                         # a sugestão já está na linha, e o modelo ainda pensa
    assert sorted(t.escolhas) == ["bola 4", "bola futsal"]
    t.falta(PROCURANDO(1))
    t.escolher_na_lista(2, 1)                                                            # na linha 2 a pessoa troca antes de o modelo responder
    t.pg.click("h1")
    t.soltar_as_escolhas()
    playwright.expect(t.linha(1, "[data-a-vista] input")).to_have_count(2)               # na linha 1 ninguém mexeu, e a dúvida do modelo entra, sem nada escolhido
    assert t.item(1).input_value() == "" and not t.linha(1, "input:checked").count() and not t.na_tela(1).is_visible()
    assert t.item(2).input_value() == "material:2" and not t.linha(2, "[data-a-vista]").count()      # para "bola 4" o modelo disse material:1
    t.falta(ESCOLHA(1))
    t.linha(1, "[data-a-vista] label").nth(1).click()
    playwright.expect(t.item(1)).to_have_value("material:1")
    assert not t.linha(1, "[data-trocou]").is_visible()                                  # a primeira escolha não é troca
    t.falta()
    t.segura_a_escolha = True
    t.pg.fill("#n_1", "7")
    t.escrever(3, "Bolas  FUTSAL")                                                       # o mesmo texto da linha 1 já abre com as opções, sem esperar o modelo
    t.pg.click("h1")
    playwright.expect(t.linha(3, "[data-a-vista] input")).to_have_count(2)
    t.falta(ESCOLHA(3))
    t.soltar_as_escolhas()
    assert t.escolhas.count("bola futsal") == t.escolhas.count("bola 4") == 1            # a linha trocada não pergunta de novo
    t.linha(3, "[data-outro-item]").click()
    t.pg.click("button[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola futsal"), (2, "bola 4"), (None, "Bolas FUTSAL")]


@pytest.fixture
def modelo_que_acha_outro(monkeypatch, con):  # noqa: F811
    """O modelo põe a BOLA FUTSAL na frente e, em segundo, um item que a busca não traz (material:3). A resposta dele não fica guardada, e a consulta seguinte volta sem esse item."""
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT tipo, 3, 'GRAMPEADOR DE MESA', grupo_codigo, grupo_nome, situacao, incluido_em FROM item_do_catalogo_federal WHERE tipo = 'material' AND codigo = 1")
    itens = [{"tipo": "material", "codigo": 1, "descricao": CURTA}, {"tipo": "material", "codigo": 3, "descricao": "GRAMPEADOR DE MESA"}]
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: {"itens": itens, "a_vista": itens, "por": "direto", "custo": 0.005})


def _escolhe_o_que_so_o_modelo_achou(t):
    t.escrever(1, "bola 4")
    t.pg.click("h1")
    t.linha(1, "[data-a-vista] label").nth(1).click()
    playwright.expect(t.item(1)).to_have_value("material:3")


def test_a_escolha_dela_vence_quando_a_linha_e_consultada_de_novo(tela_do_pedido, con, modelo_que_acha_outro):  # noqa: F811
    """27/12/2026: a troca se perdia quando a linha era consultada de novo, se o item tinha vindo só do modelo."""
    t = tela_do_pedido
    _escolhe_o_que_so_o_modelo_achou(t)
    t.escrever(2, "filtro desidratador")                                                 # outra linha é consultada, e o modelo responde a ela
    t.pg.click("h1")
    playwright.expect(t.linha(2, "[data-a-vista]")).to_be_visible()
    t.marcar(2, 1)
    assert t.item(1).input_value() == "material:3"
    t.procurar(1, "zzzqqq")                                                              # procurou outro nome e não achou: o item de antes continua
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_ITEM.format("zzzqqq"))
    assert t.item(1).input_value() == "material:3"
    for texto, valor in (("bola 5", "material:3"), ("bola 4", "material:3")):            # o que ela escolheu fica no texto novo e no de antes, e só o clique dela troca
        t.pg.fill("#t_1", texto)
        t.pg.click("h1")
        playwright.expect(t.pg.locator("[name=a_1]")).to_have_value(texto)
        playwright.expect(t.item(1)).to_have_value(valor)
    perguntas = t.escolhas.count("bola 4")
    for volta in (t.continua_o_pedido, t.pg.reload):                                       # ela sai, volta ao pedido pela lista, e recarrega
        volta()
        playwright.expect(t.item(1)).to_have_value("material:3")
        playwright.expect(t.item(2)).to_have_value("material:1")
        assert t.pg.input_value("#t_1") == "bola 4"
    assert t.escolhas.count("bola 4") == perguntas                                       # a linha com o item que ela escolheu não paga o modelo de novo
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con)[0] == (3, "bola 4")


def test_a_pagina_que_volta_com_erro_e_a_linha_sem_resposta_mostram_a_escolha_dela(tela_do_pedido, con, modelo_que_acha_outro):  # noqa: F811
    t = tela_do_pedido
    _escolhe_o_que_so_o_modelo_achou(t)
    t.pg.fill("#n_1", "1,2,3")                                                           # passa na página, o servidor recusa, e ela volta com erro
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.get_by_text("quantidade maior que zero. Confira a linha 1.")).to_be_visible()
    playwright.expect(t.item(1)).to_have_value("material:3")
    t.pg.fill("#n_1", "2")
    t.regra = lambda q: "cai"                                                            # ela volta ao pedido e a consulta da linha não responde
    t.continua_o_pedido()
    playwright.expect(t.linha(1, "[data-item]")).to_contain_text(f"Linha 1: {visual.LINHA_SEM_RESPOSTA}", timeout=8000)
    playwright.expect(t.linha(1, "[data-item-continua]")).to_have_text(visual.ITEM_CONTINUA.format(item="Material 3"))      # o item dela não se perde, e o pedido não espera por ela de novo
    t.falta()
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(3, "bola 4")]


def test_a_resposta_que_chega_depois_nao_troca_o_que_ela_escolheu(tela_do_pedido, con, modelo_de_mentira):  # noqa: F811
    """O modelo prefere o filtro (material:2) para estes textos. Em cada linha ela faz uma coisa antes de ele responder."""
    t = tela_do_pedido
    t.segura_a_escolha = True
    for n, texto in enumerate(("bola a", "bola b", "bola c", "bola d"), 1):
        t.escrever(n, texto)
    t.pg.click("h1")
    for n in range(1, 5):
        playwright.expect(t.item(n)).to_have_value("material:1")
    t.escolher_na_lista(1, 0)                                                            # confirma o item que já estava
    t.linha(2, "summary").click()
    t.pg.fill("#p_2", "filtro desidratador")                                             # escreve outro nome e ainda não procura
    t.procurar(3, "zzzqqq")                                                              # procura e não acha
    playwright.expect(t.linha(3, "[data-recado]")).to_have_text(visual.TROCA_SEM_ITEM.format("zzzqqq"))
    t.pg.click("h1")
    t.soltar_as_escolhas()
    playwright.expect(t.linha(4, "[data-a-vista]")).to_be_visible()                      # na linha 4 ela não mexeu, e a dúvida do modelo entra
    assert [t.item(n).input_value() for n in (1, 2, 3, 4)] == ["material:1"] * 3 + [""] and t.pg.input_value("#p_2") == "filtro desidratador"


@pytest.mark.parametrize("volta", ["responde", "cai"])
def test_quem_escolhe_na_lista_enquanto_a_procura_corre_fica_com_o_que_escolheu(tela_do_pedido, con, volta):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "filtro desidratador")
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.regra = lambda q: "segura" if volta == "responde" else "cai"
    t.procurar(1, "bola futsal")
    if volta == "cai":
        playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_RESPOSTA, timeout=8000)
    t.escolher_na_lista(1, 0)                                                            # o item que já estava, de novo: é a última coisa que ela pediu
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text("")
    t.regra = lambda q: "responde"
    if volta == "responde":
        t.soltar()
    t.pg.evaluate("window.dispatchEvent(new Event('online'))")
    t.pg.click("h1")
    t.pg.wait_for_timeout(300)
    assert t.item(1).input_value() == "material:2" and t.consultas.count("bola futsal") == (1 if volta == "responde" else 3)
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(2, "filtro desidratador")]


def test_o_escolhido_aparece_uma_vez_so(tela_do_pedido, con, monkeypatch, modelo_que_acha_outro):  # noqa: F811
    """Ramon, 01/01/2027: o item escolhido aparecia nas opções e de novo na caixa de baixo. A caixa só tem os outros, e mostra o nome só quando o escolhido é um deles."""
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT tipo, 9, 'BOLA 4 DE COURO', grupo_codigo, grupo_nome, situacao, incluido_em FROM item_do_catalogo_federal WHERE tipo = 'material' AND codigo = 1")
    itens = [{"tipo": "material", "codigo": c, "descricao": d} for c, d in ((1, CURTA), (3, "GRAMPEADOR DE MESA"), (9, "BOLA 4 DE COURO"))]
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: {"itens": itens, "a_vista": itens[:2], "por": "direto", "custo": 0.005})
    t = tela_do_pedido
    t.escrever(1, "bola 4")
    t.pg.click("h1")
    marcada, celula = t.linha(1, "[data-a-vista] input:checked"), t.linha(1, "[data-item]")
    playwright.expect(t.linha(1, "[data-a-vista] input")).to_have_count(2)
    playwright.expect(t.na_tela(1)).to_have_text(visual.VER_OUTROS)
    assert marcada.count() == 0 and t.linha(1, "[data-a-vista] input").first.bounding_box()["width"] == t.linha(1, "[data-a-vista] input").first.bounding_box()["height"] == 20
    t.na_tela(1).click()
    da_lista = t.pg.locator("#i_1-opcoes li:visible").all_inner_texts()
    assert da_lista and not [x for x in da_lista if "GRAMPEADOR" in x or "Material 1 " in x or visual.CONTINUAR_SEM_ESTE in x]
    t.pg.keyboard.press("Escape")
    t.marcar(1, 3)
    assert t.item(1).input_value() == "material:3" and celula.inner_text().count("GRAMPEADOR") == 1 and t.na_tela(1).inner_text() == visual.VER_OUTROS
    t.na_tela(1).click()
    t.pg.locator("#i_1-opcoes li:visible", has_text="COURO").click()
    assert t.item(1).input_value() == "material:9" and marcada.count() == 0 and celula.inner_text().count("COURO") == 1
    playwright.expect(t.linha(1, "[data-trocou]")).to_have_text(visual.ITEM_TROCADO)
    t.marcar(1, 1)
    assert t.item(1).input_value() == "material:1" and t.na_tela(1).inner_text() == visual.VER_OUTROS
    t.linha(1, "[data-outro-item]").click()                                              # nenhuma das opções serve
    assert marcada.count() == 0 and t.item(1).input_value() == visual.SEM_ITEM and t.linha(1, "[data-outro-item]").inner_text() == visual.VOLTAR_ATRAS
    t.pg.click(ABRIR)
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(None, "bola 4")]


@pytest.fixture
def modelo_sem_a_voltagem(monkeypatch, con):  # noqa: F811
    """O modelo escolhe o forno de 110 V e diz que falta a voltagem. O de 220 V e o bivolt só vieram do Catálogo, e a busca não os traz."""
    fornos = [{"tipo": "material", "codigo": c, "descricao": f"FORNO MICROONDAS, CAPACIDADE: 32 L, VOLTAGEM: {v}"} for c, v in ((11, "110 V"), (13, "110 / 220 V"), (12, "220 V"))]
    for f in fornos:
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "SELECT tipo, %s, %s, grupo_codigo, grupo_nome, situacao, incluido_em FROM item_do_catalogo_federal WHERE tipo = 'material' AND codigo = 1", (f["codigo"], f["descricao"]))
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda *_, **__: {"itens": fornos[:1], "a_vista": [], "medida": {"rotulo": "VOLTAGEM", "itens": fornos}, "por": "escolha", "custo": 0.005})


def test_a_medida_que_falta_vira_pergunta_e_a_pessoa_responde(tela_do_pedido, con, modelo_sem_a_voltagem):  # noqa: F811
    """28/12/2026: o modelo estava na dúvida entre 110 V e 220 V, e a linha não dizia nada. Desde 01/01/2027 nenhuma opção à vista vem escolhida."""
    t = tela_do_pedido
    t.escrever(1, "bola 4")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[data-a-vista] input")).to_have_count(3)
    assert not t.linha(1, "[data-a-vista] input:checked").count() and t.linha(1, "[data-a-vista] legend").inner_text() == "Qual a voltagem?"
    assert [x.strip() for x in t.linha(1, "[data-a-vista] label").all_inner_texts()] == ["110 V", "bivolt", "220 V"]
    caixa = lambda onde: t.linha(1, onde).bounding_box()  # noqa: E731
    assert [t.linha(1, "[data-a-vista] input").nth(n).bounding_box()["width"] for n in range(3)] == [20, 20, 20]      # a marca herdava a largura dos campos da tabela, e sumia
    pergunta, celula = caixa("[data-a-vista]"), t.pg.locator("tr[data-linha='1'] [data-item]").bounding_box()
    assert pergunta["x"] >= celula["x"] - 1 and pergunta["x"] + pergunta["width"] <= celula["x"] + celula["width"] + 1      # cabe na coluna
    t.escrever(2, "Bolas 4")                                                             # o mesmo texto já abre com a pergunta, da resposta guardada
    t.pg.click("h1")
    playwright.expect(t.linha(2, "[data-a-vista] input")).to_have_count(3)
    t.falta(ESCOLHA(1))
    t.linha(1, "[data-a-vista] label").nth(0).click()
    t.falta(ESCOLHA(2))
    t.linha(2, "[data-a-vista] label").nth(2).click()
    t.pg.click("button[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(11, "bola 4"), (12, "Bolas 4")]


def test_a_troca_so_acontece_no_procurar_e_o_texto_novo_fica_com_a_troca_dela(tela_do_pedido, con):  # noqa: F811
    """Ramon, 26/12/2026: "eu tive que digitar o texto dentro da barra de trocar por outro item e clicar fora dela para [...] o valor ser atualizado"."""
    t = tela_do_pedido
    t.escrever(1, "filtro desidratador")
    playwright.expect(t.na_tela(1)).to_be_visible()
    assert not t.linha(1, "[data-trocou]").is_visible() and not t.pg.locator("#p_1").is_visible()
    t.linha(1, "summary").click()
    playwright.expect(t.pg.locator("#p_1")).to_be_focused()                              # o campo já abre pronto para escrever
    assert t.linha(1, "details label").inner_text() == visual.COMO_PROCURAR
    t.pg.keyboard.type("bola 4")
    t.pg.click("h1")
    t.pg.wait_for_timeout(150)
    assert t.consultas == ["filtro desidratador"]                                        # sair do campo não troca nada
    t.regra = lambda q: "segura"
    t.linha(1, "[data-procurar]").click()
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.ESPERA_DA_LINHA)
    playwright.expect(t.na_tela(1)).to_contain_text("BOLA FUTSAL FILTRO")                # o item de antes fica na tela enquanto a procura corre
    t.soltar()
    playwright.expect(t.linha(1, "[data-trocou]")).to_have_text(visual.ITEM_TROCADO)
    playwright.expect(t.na_tela(1)).to_be_focused()
    assert t.pg.input_value("#i_1") == "material:1" and t.pg.input_value("#t_1") == "filtro desidratador" and not t.pg.locator("#p_1").is_visible()
    t.regra = lambda q: "responde"
    t.linha(1, "summary").click()
    playwright.expect(t.pg.locator("#p_1")).to_be_focused()
    t.pg.keyboard.type("filtro desidratador")
    t.pg.keyboard.press("Enter")                                                         # Enter também procura
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.procurar(1, "bola 4")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.pg.fill("#t_1", "filtro novo")
    t.pg.press("#t_1", "Tab")
    playwright.expect(t.pg.locator("[name=a_1]")).to_have_value("bola 4")
    playwright.expect(t.item(1)).to_have_value("material:1")                             # a troca que ela pediu continua no texto novo, e só o clique dela troca
    playwright.expect(t.linha(1, "[data-sugestao-do-sistema]")).to_contain_text(f"Linha 1: {visual.TEXTO_MUDOU}")


def test_a_procura_que_nao_acha_e_a_que_nao_volta_dizem_isso_e_o_item_de_antes_continua(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "filtro desidratador")
    playwright.expect(t.na_tela(1)).to_be_visible()
    t.procurar(1, "zzzqqq")
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_ITEM.format("zzzqqq"))
    playwright.expect(t.pg.locator("#p_1")).to_be_focused()
    assert t.pg.input_value("#i_1") == "material:2" and t.pg.input_value("#p_1") == "zzzqqq"
    t.regra = lambda q: "cai"
    t.procurar(1, "bola 4")
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_RESPOSTA, timeout=8000)
    assert t.pg.input_value("#i_1") == "material:2" and t.consultas.count("bola 4") == 3
    t.falta()
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(2, "filtro desidratador")]


def test_com_o_termo_escrito_e_nao_procurado_o_botao_diz_o_que_falta(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "filtro desidratador")
    playwright.expect(t.na_tela(1)).to_be_visible()
    t.linha(1, "summary").click()
    t.pg.fill("#p_1", "bola 4")
    t.falta(TERMO(1))
    assert _gravados(con) == [] and t.consultas == ["filtro desidratador"]
    t.linha(1, "summary").click()                                                        # fechou o painel: ela desistiu do termo
    t.falta()
    t.linha(1, "summary").click()
    t.linha(1, "[data-procurar]").click()
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "filtro desidratador")]


def test_a_lista_do_item_abre_no_clique_e_no_teclado_e_o_outro_item_segue_com_o_texto_dela(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "bola futsal")
    t.escrever(2, "zzzqqq")
    playwright.expect(t.linha(2, "[data-item] p").first).to_have_text(f"{visual.NAO_ACHAMOS} {visual.SEGUE_SOZINHO}")
    assert all(t.linha(n, x).is_visible() for n in (1, 2) for x in ("summary", "[data-outro-item]"))      # as duas saídas, sempre à vista
    lista, sem_item = t.pg.locator("#i_1-opcoes"), t.linha(1, "[data-segue-com-o-texto]")
    t.na_tela(1).click()
    playwright.expect(lista).to_be_visible()
    assert t.pg.evaluate("document.activeElement.id") == "i_1-campo" and t.na_tela(1).get_attribute("aria-expanded") == "true"
    assert lista.locator("li:visible").count() == 2 and visual.CONTINUAR_SEM_ESTE not in lista.inner_text()
    # a lista passa por cima da linha de baixo, também com o movimento da página ligado
    por_cima = "() => { const c = document.querySelector('#i_1-opcoes').getBoundingClientRect(); return !!document.elementFromPoint(c.left + 20, c.bottom - 12).closest('#i_1-opcoes'); }"
    assert t.pg.evaluate(por_cima)
    lista.locator("li").nth(1).click()
    playwright.expect(lista).to_be_hidden()
    assert t.pg.input_value("#i_1") == "material:2" and t.linha(1, "[data-trocou]").inner_text() == visual.ITEM_TROCADO and not sem_item.is_visible()
    t.na_tela(1).click()
    t.pg.click("h1")
    playwright.expect(lista).to_be_hidden()
    t.na_tela(1).focus()
    for tecla in ("ArrowDown", "ArrowDown", "ArrowUp", " "):                             # abre na escolhida, para no fim, sobe uma, e a barra de espaço escolhe
        t.pg.keyboard.press(tecla)
    playwright.expect(lista).to_be_hidden()
    assert t.pg.input_value("#i_1") == "material:1"
    t.linha(1, "[data-outro-item]").focus()
    t.pg.keyboard.press("Enter")
    assert t.pg.input_value("#i_1") == visual.SEM_ITEM and sem_item.is_visible() and not t.linha(1, "[data-trocou]").is_visible() and t.na_tela(1).inner_text() == visual.VER_OUTROS
    t.na_tela(1).focus()
    t.pg.keyboard.press("Enter")
    playwright.expect(lista).to_be_visible()
    t.pg.keyboard.press("ArrowUp")
    t.pg.keyboard.press("Escape")
    playwright.expect(lista).to_be_hidden()
    assert t.pg.input_value("#i_1") == visual.SEM_ITEM and not hasattr(t, "enviado")
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(None, "bola futsal"), (None, "zzzqqq")]


def test_o_pedido_com_cpf_avisa_na_hora_e_nao_segura(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    aviso, numero = t.pg.locator("[data-aviso-do-cpf]"), "529.982.247" + "-25"
    t.escrever(1, "bola futsal")
    t.escrever(2, f"bola para {numero}")
    playwright.expect(aviso).to_be_visible()
    assert aviso.inner_text().split("\n") == list(visual.PEDIDO_COM_CPF) and t.linha(2, "[data-tem-cpf]").is_visible() and not t.linha(1, "[data-tem-cpf]").count()
    t.pg.fill("#t_2", "bola 4")
    t.pg.press("#t_2", "Tab")
    playwright.expect(aviso).to_be_hidden()
    t.escrever(2, f"bola para {numero}")
    playwright.expect(aviso).to_be_visible()
    playwright.expect(t.na_tela(2)).to_be_visible()
    t.linha(2, "[data-outro-item]").click()
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola futsal"), (None, f"bola para {numero}")]


SECRETARIAS = {"Educação": "educacao", "educacao": "educacao", "educ": "educacao", "SAÚDE": "saude", "obra": "obras", "secretaria de meio ambiente": "meio-ambiente-e-desenvolvimento-sustentavel",
               "licitação": "licitacao-e-contratos", "transcon": "transcon", "desenvolvimento urbano": "desenvolvimento-urbano", "previdência": "iprevicon", "mulheres": "mulher-e-da-juventude",
               "secretaria geral": "geral"}


@pytest.fixture
def do_central(navegador, con):  # noqa: F811
    t = Telas(navegador, con, "central", (1366, 768))
    t.abrir("/pedido")
    return t


def test_quem_digita_o_nome_ou_um_pedaco_dele_ja_tem_a_secretaria_escolhida(do_central):
    """Ramon, 26/12/2026: "Quando eu escrevi Educação no drop down da secretaria que pede, não foi parar no Educação"."""
    pg, nomes = do_central.pg, {}
    for o in pg.locator("#pd-secretaria option").all():
        nomes[o.get_attribute("value")] = o.text_content()
    assert len(nomes) == 32 and pg.locator("#pd-secretaria").is_hidden()
    campo = pg.get_by_role("combobox", name="Secretaria que pede")
    for digitado, slug in SECRETARIAS.items():
        campo.click()
        pg.keyboard.type(digitado)
        playwright.expect(pg.locator("#pd-secretaria")).to_have_value(slug)              # escolhida enquanto ela digita, sem clique
        assert pg.locator("#pd-secretaria-opcoes li:visible").all_inner_texts() == [nomes[slug]]
        pg.keyboard.press("Tab")
        assert campo.input_value() == nomes[slug] and pg.locator("#pd-secretaria-opcoes").is_hidden(), digitado


def test_com_mais_de_uma_secretaria_a_pessoa_escolhe_e_sem_nenhuma_o_pedido_nao_sai(do_central, con):  # noqa: F811
    pg, campo, recado = do_central.pg, do_central.pg.get_by_role("combobox", name="Secretaria que pede"), do_central.pg.locator(".campo-select .lista-que-abre [role=status]")
    campo.click()
    assert pg.locator("#pd-secretaria-opcoes li:visible").count() == 31                  # o clique mostra todas, como a lista de sempre
    pg.keyboard.type("desenvolvimento")
    assert pg.locator("#pd-secretaria-opcoes li:visible").count() == 4 and pg.input_value("#pd-secretaria") == ""
    pg.keyboard.press("Tab")
    erro = pg.locator(".campo-select .ui-erro")                                          # embaixo do campo, quando a pessoa sai dele
    assert (erro.inner_text(), campo.input_value()) == (visual.VARIAS_SECRETARIAS, "desenvolvimento")
    pg.fill("#t_1", "bola futsal"), pg.fill("#n_1", "2")
    playwright.expect(pg.locator("#i_1-campo")).to_be_visible()
    pg.click("button.primary[value=abrir]", force=True)                                  # sem a secretaria o botão fica apagado, e o clique da pessoa leva ao campo dela
    assert campo.evaluate("c => [c.validationMessage, c === document.activeElement]") == [visual.VARIAS_SECRETARIAS, True] and _gravados(con) == []
    campo.fill("prefeitura de betim")
    assert recado.inner_text() == visual.NENHUMA_SECRETARIA and pg.locator("#pd-secretaria-opcoes").is_hidden()
    pg.mouse.move(2, 2)      # o rato parado em Abrir pedido ficava em cima da lista que abre, e no Safari ele marca a linha debaixo dele. A conta aqui é só do teclado
    campo.fill("desenvolvimento")
    pg.keyboard.press("ArrowDown")
    pg.keyboard.press("Enter")                                                           # a segunda da lista, pelo teclado. O Enter escolhe e não sai do campo
    assert pg.input_value("#pd-secretaria") == "desenvolvimento-social-e-seguranca-alimentar" and recado.inner_text() == "" and erro.count() == 0
    assert campo.evaluate("c => c === document.activeElement && c.checkValidity()")
    pg.keyboard.press("Enter")
    assert pg.evaluate("document.activeElement.id") == "t_1"
    pg.click("button.primary[value=abrir]")
    playwright.expect(pg.locator("text=vai para")).to_be_visible()
    assert con.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id").fetchone()["slug"] == "desenvolvimento-social-e-seguranca-alimentar"


SEM_TINTA = """(codigos) => {
  const lado = 40, colunas = 100, c = document.createElement('canvas');
  c.width = lado * colunas; c.height = lado * Math.ceil(codigos.length / colunas);
  const x = c.getContext('2d', { willReadFrequently: true });
  x.font = '20px sans-serif'; x.textBaseline = 'middle';
  codigos.forEach((k, i) => { const a = (i % colunas) * lado, b = Math.floor(i / colunas) * lado;
    x.save(); x.beginPath(); x.rect(a, b, lado, lado); x.clip(); x.fillText(String.fromCodePoint(k), a + 12, b + lado / 2); x.restore(); });
  const pontos = x.getImageData(0, 0, c.width, c.height).data, tinta = new Uint8Array(codigos.length);
  for (let p = 3; p < pontos.length; p += 4) if (pontos[p]) { const q = (p - 3) / 4;
    tinta[Math.floor(Math.floor(q / c.width) / lado) * colunas + Math.floor((q % c.width) / lado)] = 1; }
  return codigos.filter((_, i) => !tinta[i]); }"""


@pytest.mark.skipif(sys.platform != "darwin", reason="a tinta de cada caractere depende das letras do computador, e a lista foi medida no Mac")
def test_todo_caractere_que_nao_deixa_tinta_na_tela_e_limpo(tela_do_pedido, con):  # noqa: F811
    """O navegador desenha cada caractere que existe, um por um. O que não pinta nenhum ponto tem de sair na limpeza, sem lista escrita à mão."""
    t = tela_do_pedido
    codigos = [i for i in range(0x110000) if unicodedata.category(chr(i)) not in ("Cs", "Co", "Cn")]
    sem_tinta = [k for i in range(0, len(codigos), 5000) for k in t.pg.evaluate(SEM_TINTA, codigos[i:i + 5000])]
    assert len(sem_tinta) > 300 and {0x2800, 0xFFFC, 0x200B, 0xFEFF, 0xA0} <= set(sem_tinta) and ord("1") not in sem_tinta
    assert [hex(k) for k in sem_tinta if tela.limpo(f"16{chr(k)}") != "16"] == []
    for n, marca in enumerate("\u2800\ufffc", 1):
        t.escrever(n, ("bola futsal", "filtro desidratador")[n - 1], f"16{marca}")
        playwright.expect(t.na_tela(n)).to_be_visible()
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [int(l["quantidade"]) for l in con.execute("SELECT quantidade FROM item_do_pedido").fetchall()] == [16, 16]


def test_o_email_com_marca_invisivel_passa_do_navegador_na_entrada_e_no_cadastro(navegador, con):  # noqa: F811
    t = Telas(navegador, con, "central", (1366, 768))
    cookie, t.cookie = t.cookie, ""
    for marca in "\ufeff\u200b\u00a0\u202a\u2800\ufffc":
        t.abrir("/entrar")
        t.pg.fill("#email", f"{marca}central@teste.invalid{marca}")
        t.pg.fill("#senha", CHAVE)
        t.pg.click("button[type=submit]")
        playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    t.cookie = cookie
    t.abrir("/usuarios")
    for campo, valor in (("u-nome", "Novo"), ("u-email", "\ufeffnovo@teste.invalid\ufffc"), ("u-senha", CHAVE), ("u-senha2", CHAVE)):
        t.pg.fill(f"#{campo}", valor)
    t.pg.select_option("#u-secretaria", "saude")
    t.pg.click("text=Cadastrar usuário")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert con.execute("SELECT count(*) AS n FROM usuario WHERE email = 'novo@teste.invalid'").fetchone()["n"] == 1


def test_o_email_sem_arroba_nao_sai_da_pagina_e_a_senha_continua_no_campo(navegador, con):  # noqa: F811
    t = Telas(navegador, con, "central", (1366, 768))
    cookie, t.cookie = t.cookie, ""
    enviados = []
    t.pg.on("request", lambda r: enviados.append(r.url) if r.method == "POST" else None)
    for rota, campo, botao, senhas in (("/entrar", "#email", "button[type=submit]", ["#senha"]), ("/usuarios", "#u-email", "text=Cadastrar usuário", ["#u-senha", "#u-senha2"])):
        t.abrir(rota)
        if rota == "/usuarios":
            t.pg.fill("#u-nome", "Novo")
            t.pg.select_option("#u-secretaria", "saude")
        for senha in senhas:
            t.pg.fill(senha, CHAVE)
        for errado in ("central.teste.invalid", "central@", "@teste.invalid", "central@teste", "central @teste.invalid", "cen@tral@teste.invalid"):
            t.pg.fill(campo, errado)
            t.pg.click(botao)
            assert t.pg.evaluate("s => document.querySelector(s).validationMessage", campo) == visual.AVISO_DO_EMAIL, errado
            assert t.pg.evaluate("s => document.activeElement === document.querySelector(s)", campo)
            assert [t.pg.input_value(s) for s in senhas] == [CHAVE] * len(senhas) and enviados == []
        t.pg.fill(campo, " Central@Teste.invalid " if rota == "/entrar" else "Outro.Novo+1@teste.invalid")     # corrigido, sai no primeiro clique
        t.pg.click(botao)
        playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
        assert len(enviados) == 1
        enviados.clear()
        t.cookie = cookie
    assert con.execute("SELECT count(*) AS n FROM usuario WHERE email = 'outro.novo+1@teste.invalid'").fetchone()["n"] == 1


def test_o_cadastro_com_campo_faltando_nao_sai_da_pagina_e_as_senhas_continuam(navegador, con):  # noqa: F811
    """Os outros motivos de recusa que a página pode ver: sem secretaria, senhas diferentes, e-mail que já está na lista e nome só com espaço."""
    t = Telas(navegador, con, "central", (1366, 768))
    enviados = []
    t.pg.on("request", lambda r: enviados.append(r.url) if r.method == "POST" else None)
    t.abrir("/usuarios")
    for campo, valor in (("nome", " \u200b "), ("email", "outro@teste.invalid"), ("senha", CHAVE), ("senha2", CHAVE + "x")):
        t.pg.fill(f"#u-{campo}", valor)

    def recusa(campo, aviso, repetida):
        t.pg.click("text=Cadastrar usuário")
        # a frase fica embaixo do campo. Com um erro só, o cursor vai para ele, e com vários a caixa do alto lista todos, com o caminho para cada campo
        frases = t.pg.locator("form[aria-label='Novo usuário'] .ui-erro").all_inner_texts()
        assert aviso in frases and t.pg.locator(".ui-resumo li:not(.ui-corrigido)").count() == (len(frases) if len(frases) > 1 else 0), frases
        if len(frases) > 1:
            t.pg.click(f".ui-resumo a:has-text('{aviso}')")
        assert t.pg.evaluate("document.activeElement.id") in (campo, campo + "-ui")
        assert (t.pg.input_value("#u-senha"), t.pg.input_value("#u-senha2"), enviados) == (CHAVE, repetida, [])
    recusa("u-nome", "Preencha o campo Nome.", CHAVE + "x")
    t.pg.fill("#u-nome", "Novo")
    recusa("u-secretaria", visual.FALTA_A_SECRETARIA, CHAVE + "x")
    t.pg.select_option("#u-secretaria", "saude")
    recusa("u-senha2", visual.CORRIJA_A_SENHA, CHAVE + "x")
    t.pg.fill("#u-senha2", CHAVE)
    t.pg.select_option("#u-secretaria", "")
    recusa("u-secretaria", visual.FALTA_A_SECRETARIA, CHAVE)
    for repetido in ("saude@teste.invalid", " Central@Teste.invalid\u200b"):             # estão na lista da própria página
        t.pg.fill("#u-email", repetido)
        recusa("u-email", visual.EMAIL_REPETIDO, CHAVE)
    t.pg.fill("#u-email", "outro@teste.invalid")
    t.pg.select_option("#u-papel", "central")                                          # o perfil Central não pede secretaria, e sai no primeiro clique
    t.pg.click("text=Cadastrar usuário")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert len(enviados) == 1 and con.execute("SELECT papel FROM usuario WHERE email = 'outro@teste.invalid'").fetchone()["papel"] == "central"


def test_clicar_num_campo_nao_mostra_aviso_nenhum_e_o_exportar_mostra_o_dele(navegador, con):  # noqa: F811
    con.execute("UPDATE usuario SET ve_custo = true WHERE email = 'central@teste.invalid'")
    t = Telas(navegador, con, "central", (1366, 768))
    cookie, vistos = t.cookie, set()
    for rota in ("/entrar", "/usuarios", "/pedido", "/processos", "/custo-ia"):
        t.cookie = "" if rota == "/entrar" else cookie
        t.abrir(rota)
        for campo in t.pg.locator("form input:visible, form select:not(.ui-fora):visible, form textarea:visible").all():
            campo.click()
            if campo.get_attribute("aria-expanded") == "true":      # a lista que abriu passa por cima do campo seguinte
                t.pg.keyboard.press("Escape")
            vistos.add(campo.get_attribute("id"))
            assert t.pg.locator(".ui-aviso").count() == 0, (rota, campo.get_attribute("id"))
    assert vistos >= {"email", "senha", "u-nome", "u-email", "u-secretaria-ui", "u-senha", "u-senha2"}
    t.pg.click("a.exportar")
    playwright.expect(t.pg.locator(".ui-aviso")).to_have_count(1)                      # o aviso entra quando a planilha chega
    [recado] = t.pg.locator(".ui-aviso").all_inner_texts()
    assert recado.startswith("Planilha gerada com ")


def test_cada_atributo_da_pagina_tem_um_uso_so_no_tela_js():
    """O data-aviso já era o recado do Exportar quando o cadastro o usou para a frase de recusa, e clicar no campo mostrava erro. O atributo procurado em
    mais de um lugar do tela.js precisa ser o mesmo uso nos dois, e entra nesta lista com o motivo."""
    codigo = re.sub(r"(?m)//.*$", "", (tela.PASTA_ESTATICA / "tela.js").read_text(encoding="utf-8"))
    procuras = [a for texto in re.findall(r"(?:\$|todos|matches)\('([^']*)'", codigo) for a in re.findall(r"\[(data-[a-z-]+)", texto)]
    assert len(set(procuras)) > 10
    assert {a for a in procuras if procuras.count(a) > 1} == {
        "data-procurar",     # o botão Procurar da linha, no clique e na espera dele
        "data-a-vista",      # as opções à vista, no clique em uma delas e na marca que acompanha a lista
        "data-outro-item",   # o botão Continuar mesmo assim, que aparece com este arquivo e muda de nome depois do clique
        "data-em-lista",     # a lista que abre, na secretaria e no item da linha, que chega depois
        "data-frases",       # as frases da espera, na busca de outros órgãos e na das compras
        "data-lista",        # o formulário da lista que ainda não veio, na página aberta e na resposta
        "data-conferir",     # a pergunta pelo documento das compras de fora, na página que abre e no pedaço que chega depois
        "data-documento",    # a etiqueta do documento, na lista inteira e em cada cartão
        "data-relacoes",     # a pergunta pela etiqueta das compras de Contagem, em quem a faz e em quem espera por ela para escolher a frase
        "data-dia",          # o campo do dia, que ganha as barras sozinho: na página aberta e no pedaço que chega depois
        "data-quando",       # qual das frases empilhadas aparece, na etiqueta do cartão e no alto da lista de fora
        "data-aviso",        # a frase de quando o arquivo chega, no botão de baixar da página aberta e no do painel que chega depois
        "data-volta"}        # a página do sistema fora do ar, em quem espera ele voltar e em quem pergunta se é ela que está aberta


@pytest.mark.parametrize("largura", [390, 320])
def test_no_celular_a_frase_da_linha_nao_cobre_o_campo_seguinte(tela_do_pedido, largura):
    t = tela_do_pedido
    t.pg.set_viewport_size({"width": largura, "height": 844})
    sobra = """() => { const c = document.querySelector("tr[data-linha='1'] [data-item]"), p = c.querySelector('p'), d = document.createRange();
        d.selectNodeContents(p); return d.getBoundingClientRect().bottom - c.getBoundingClientRect().bottom; }"""
    botao = "() => document.querySelector('button.primary[value=abrir]').getBoundingClientRect().top + scrollY"
    t.regra = lambda q: "segura"
    t.escrever(1, "filtro desidratador")
    assert t.pg.evaluate(sobra) <= 0
    t.soltar()
    playwright.expect(t.na_tela(1)).to_be_visible()
    antes = t.pg.evaluate(botao)
    t.regra = lambda q: "cai"
    t.pg.fill("#t_1", "bola 4")
    t.pg.press("#t_1", "Tab")
    # o tela.js segura a altura da linha em pontos inteiros, e com a borda do Procurar outro termo (Decisão 422) ela tem fração. O que não pode é andar 1 ponto
    assert abs(t.pg.evaluate(botao) - antes) < 1 and t.pg.evaluate(sobra) <= 0
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_contain_text(f"Linha 1: {visual.LINHA_SEM_RESPOSTA}", timeout=8000)
    assert t.pg.evaluate(sobra) <= 0


A_VISTA = """c => { const r = c.getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === c && r.top >= 64 && r.bottom <= innerHeight; }"""


def test_a_quantidade_vazia_no_meio_de_50_linhas_para_na_linha_dela_e_o_clique_seguinte_abre(tela_do_pedido, con, cada_linha_um_item):  # noqa: F811
    """A página ia ao servidor e voltava sem dizer a linha, procurando de novo o item das 50: 9 segundos e três cliques."""
    t, abrir = tela_do_pedido, "button.primary[value=abrir]"
    for n in range(1, 51):
        if n > visual.LINHAS_QUE_ABREM:
            t.pg.click("[data-mais-uma]")
        t.escrever(n, _nome(n), "" if n == 25 else "1.000")
    for n in range(1, 51):
        playwright.expect(t.na_tela(n)).to_be_visible()
    t.pg.click(abrir)
    falta = t.pg.locator("#n_25")
    playwright.expect(falta).to_be_focused()
    assert falta.evaluate("c => c.validationMessage") == visual.FALTA_A_QUANTIDADE.format(n=25) and falta.evaluate(A_VISTA)      # embaixo da barra do alto e da linha dos títulos
    assert not hasattr(t, "enviado") and len(t.consultas) == 50 and all(t.na_tela(n).is_visible() for n in (1, 25, 50))
    for ruim in ("dez", "0", "0,0", "-3"):
        falta.fill(ruim)
        t.pg.click(abrir)
        assert falta.evaluate("c => [c.validationMessage, c === document.activeElement]") == [visual.FALTA_A_QUANTIDADE.format(n=25), True], ruim
    t.pg.fill("#t_50", "")
    falta.fill("1,5")
    assert falta.evaluate("c => c.validity.valid")
    t.pg.click(abrir)
    assert t.pg.locator("#t_50").evaluate("c => [c.validationMessage, c === document.activeElement]") == [visual.FALTA_O_TEXTO.format(n=50), True] and _gravados(con) == []
    t.pg.fill("#n_50", "")
    t.pg.click(abrir)
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [float(l["quantidade"]) for l in con.execute("SELECT quantidade FROM item_do_pedido ORDER BY id").fetchall()] == [1000.0] * 24 + [1.5] + [1000.0] * 24


@pytest.mark.parametrize("janela", [(1366, 768), (390, 844)], ids=["computador", "celular"])
def test_a_secretaria_em_branco_aparece_embaixo_da_barra_do_alto(navegador, con, janela):  # noqa: F811
    t = Telas(navegador, con, "central", janela)
    t.abrir("/pedido")
    for n in range(1, 6):
        t.pg.fill(f"#t_{n}", f"zzzqqq {n}"), t.pg.fill(f"#n_{n}", "2")
        playwright.expect(t.pg.locator(f"tr[data-linha='{n}'] [data-outro-item]")).to_be_visible()
    t.pg.evaluate("scrollTo(0, document.body.scrollHeight)")
    t.pg.click("button.primary[value=abrir]", force=True)      # sem a secretaria o botão fica apagado, e o clique da pessoa leva ao campo dela
    campo = t.pg.locator("#pd-secretaria-campo")
    playwright.expect(campo).to_be_focused()
    assert campo.evaluate("c => c.validationMessage") == visual.FALTA_ESCOLHER_A_SECRETARIA and campo.evaluate(A_VISTA)
    assert t.pg.evaluate("() => document.querySelector('#pd-secretaria-rotulo').getBoundingClientRect().top >= 64")      # com o nome dele à vista


@pytest.mark.parametrize("quantas", [16, 50])
def test_com_mais_uma_linha_todas_sao_consultadas_e_gravadas(tela_do_pedido, con, quantas, cada_linha_um_item):  # noqa: F811
    t = tela_do_pedido
    mais = t.pg.get_by_role("button", name="Mais uma linha")
    for n in range(1, quantas + 1):
        if n > visual.LINHAS_QUE_ABREM:
            mais.click()
            playwright.expect(t.pg.locator(f"#t_{n}")).to_be_focused()
        t.escrever(n, _nome(n))
        t.pg.select_option(f"#u_{n}", "caixa")
    for n in range(1, quantas + 1):
        playwright.expect(t.na_tela(n)).to_be_visible()
    assert mais.count() == (0 if quantas == visual.LINHAS_DO_PEDIDO else 1) and t.pg.locator("tr[data-linha]").count() == quantas
    assert (len(t.consultas), t.cortes()) == (quantas, []) and t.mais_juntas <= 2
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [tuple(l.values()) if isinstance(l, dict) else tuple(l) for l in con.execute("SELECT texto, unidade FROM item_do_pedido ORDER BY id").fetchall()] == [
        (_nome(n), "caixa") for n in range(1, quantas + 1)]


@pytest.mark.parametrize("como", ["a opção que não vinha", "o texto ganha um detalhe", "o texto muda e volta"])
def test_o_item_que_ela_escolheu_so_troca_com_o_clique_dela(tela_do_pedido, con, modelo_de_mentira, como):  # noqa: F811
    """A resposta que chega depois de a pessoa ter escolhido vira uma sugestão embaixo do item, com um botão. O item da linha só muda quando ela clica (Decisões 328 e 331)."""
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.escrever(1, "bola a")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.escolher_na_lista(1, 0)
    if como != "a opção que não vinha":
        t.escrever(1, "bola a azul")
        t.pg.click("h1")
        t.pg.wait_for_function("() => !document.querySelector('[data-pedido]').querySelector('[aria-busy=true]')")
    if como == "o texto muda e volta":
        t.escrever(1, "bola a")
        t.pg.click("h1")
    t.pg.wait_for_timeout(600)
    t.soltar_as_escolhas()
    sugestao = t.linha(1, "[data-sugestao-do-sistema]")
    t.pg.wait_for_timeout(400)
    assert t.item(1).input_value() == "material:1", "o item que ela escolheu foi trocado sem o clique dela"
    if como == "o texto muda e volta":          # para este texto ela já tinha escolhido, e não há o que sugerir
        return playwright.expect(sugestao).to_have_count(0)
    playwright.expect(sugestao).to_be_visible()
    if como == "o texto ganha um detalhe":
        t.falta(ESCOLHA(1))
        assert sugestao.locator("button").all_inner_texts() == ["Trocar por este item", "Ficar com o item da linha"]
    sugestao.locator("button").first.click()
    playwright.expect(t.item(1)).to_have_value("material:2")
    playwright.expect(sugestao).to_have_count(0)


@pytest.mark.parametrize("consulta", ["responde", "segura", "cai"])
@pytest.mark.parametrize("ja_marcou", [True, False])
def test_o_item_marcado_logo_depois_de_mudar_o_texto_e_o_que_fica(tela_do_pedido, con, modelo_de_mentira, ja_marcou, consulta):  # noqa: F811
    """O clique na opção é também o que tira o foco do texto: a consulta sai com o item de antes, e a resposta dela passava por cima do que a pessoa acabou de marcar (31/12/2026)."""
    t = tela_do_pedido
    t.escrever(1, "bola 4")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[data-a-vista]")).to_be_visible()
    if ja_marcou:
        t.linha(1, "[data-a-vista] input[value='material:2']").click()
        t.linha(1, "[data-a-vista] input[value='material:1']").click()
    t.regra = lambda q: consulta
    t.pg.fill("#t_1", "bola 4 azul")
    t.linha(1, "[data-a-vista] input[value='material:2']").click()
    if consulta == "segura":
        t.pg.wait_for_timeout(300)
        t.regra = lambda q: "responde"
        t.soltar()
    if consulta == "cai":          # as três tentativas falham, e o item dela continua na linha
        playwright.expect(t.linha(1, "[data-item-continua]")).to_have_text(visual.ITEM_CONTINUA.format(item="Material 2"), timeout=8000)
    t.pg.wait_for_timeout(900)
    playwright.expect(t.linha(1, "[name=i_1]")).to_have_value("material:2")
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(2, "bola 4 azul")]


def _confirma_e_muda_o_texto(t, novo, n=1, antes="bola a"):
    """Ela fica com o item que a busca sugeriu (material:1), com um clique na lista, e depois muda o texto da linha."""
    t.escrever(n, antes)
    t.pg.click("h1")
    playwright.expect(t.linha(n, "[data-outro-item]")).to_be_visible()
    t.pg.wait_for_timeout(400)
    if t.linha(n, "[data-a-vista]").count():
        t.marcar(n, 1)
    else:
        t.escolher_na_lista(n, 0)
    playwright.expect(t.item(n)).to_have_value("material:1")
    t.escrever(n, novo)
    t.pg.click("h1")


@pytest.mark.parametrize("falha", ["vazia", "cai", "demora"])
def test_sem_resposta_do_modelo_a_linha_diz_que_o_texto_mudou_e_pede_para_conferir(tela_do_pedido, con, modelo_sem_duvida, falha):  # noqa: F811
    """28/12/2026: ela escolhia o item, mudava o texto, o modelo não respondia, e o item de antes seguia no pedido sem aviso nenhum."""
    t, pedido_de_conferir = tela_do_pedido, f"Linha 1: {visual.TEXTO_MUDOU}"
    aviso = t.linha(1, "[data-sugestao-do-sistema]")
    t.falha_da_escolha = falha
    _confirma_e_muda_o_texto(t, "bola azul")
    t.escrever(2, "bola b")                                                              # nesta ela não mexe
    t.pg.click("h1")
    playwright.expect(aviso).to_contain_text(pedido_de_conferir, timeout=7000)
    assert t.item(1).input_value() == "material:1" and aviso.locator("button").all_inner_texts() == ["Ficar com o item da linha"] and not t.linha(2, "[data-sugestao-do-sistema]").count()
    if falha == "vazia":
        t.pg.reload()                                                                    # ela sai e volta sem ter conferido, e a linha continua pedindo
        playwright.expect(aviso).to_contain_text(pedido_de_conferir)
    t.falta(ESCOLHA(1))
    aviso.locator("button").click()                                                      # ela confere e fica com o mesmo item
    playwright.expect(aviso).to_have_count(0)
    playwright.expect(t.linha(2, "[data-a-vista]")).to_be_visible(timeout=7000)          # na linha 2, as opções da busca. Só com a IA fora do ar a primeira vem marcada, com o aviso
    playwright.expect(t.linha(2, ".sem-ia")).to_have_count(0 if falha == "vazia" else 1)
    t.falta(ESCOLHA(2))                                                                  # e a marcada é a da linha 1, que não entra duas vezes
    t.marcar(2, 2)
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola azul"), (2, "bola b")]


def test_o_texto_que_ja_tem_resposta_guardada_tambem_vira_sugestao_e_a_que_e_igual_nao_diz_nada(tela_do_pedido, con, modelo_de_mentira):  # noqa: F811
    """O modelo não é chamado de novo para o texto que já respondeu, e a página não pode tomar isso por falta de resposta."""
    t = tela_do_pedido
    aviso = t.linha(1, "[data-sugestao-do-sistema]")
    t.escrever(2, "bola azul")
    t.pg.click("h1")
    playwright.expect(t.linha(2, "[data-a-vista]")).to_be_visible()                      # o modelo respondeu, e a resposta ficou guardada
    _confirma_e_muda_o_texto(t, "bola azul", antes="bola 4")
    playwright.expect(aviso).to_contain_text("Para este texto, o sistema sugere")
    t.procurar(1, "zzzqqq")                                                              # a procura que não acha nada não leva a sugestão embora
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_ITEM.format("zzzqqq"))
    playwright.expect(aviso).to_contain_text("Para este texto, o sistema sugere")
    t.escrever(1, "bola 4 azul")                                                         # para este o modelo diz o mesmo item que ela escolheu
    t.pg.click("h1")
    playwright.expect(t.pg.locator("[name=a_1]")).to_have_value("bola 4 azul")
    t.pg.wait_for_timeout(500)
    assert t.escolhas[-1] == "bola 4 azul" and t.item(1).input_value() == "material:1" and not aviso.count()
    t.escrever(1, "bola azul")                                                           # de volta ao texto em que ela não escolheu, a sugestão volta
    t.pg.click("h1")
    aviso.locator("button").first.click()
    playwright.expect(t.item(1)).to_have_value("material:2")
    playwright.expect(aviso).to_have_count(0)


def test_a_troca_pelo_nome_tambem_recebe_a_sugestao_do_texto_novo(tela_do_pedido, con, modelo_de_mentira):  # noqa: F811
    """O item que veio de Procurar outro não é consultado de novo quando o texto muda, e a linha ficava muda."""
    t = tela_do_pedido
    t.escrever(1, "filtro desidratador")
    playwright.expect(t.linha(1, "[data-a-vista]")).to_be_visible()
    t.procurar(1, "bola 4")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.escrever(1, "filtro novo")
    t.pg.click("h1")
    aviso = t.linha(1, "[data-sugestao-do-sistema]")
    playwright.expect(aviso).to_contain_text("Para este texto, o sistema sugere")
    assert t.item(1).input_value() == "material:1" and t.pg.input_value("[name=b_1]") == "bola 4"
    aviso.locator("button").first.click()
    playwright.expect(t.item(1)).to_have_value("material:2")
    assert t.pg.input_value("[name=b_1]") == ""


def test_o_item_que_ela_nao_escolheu_nao_passa_para_o_texto_novo(tela_do_pedido, con):  # noqa: F811
    """Na linha 1 ela só procurou outro nome e não achou. Na linha 2 ela escolheu e depois apagou o texto inteiro, e o item saiu da tela junto."""
    t = tela_do_pedido
    t.escrever(1, "bola a")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.procurar(1, "zzzqqq")
    playwright.expect(t.linha(1, "[data-recado]")).to_have_text(visual.TROCA_SEM_ITEM.format("zzzqqq"))
    _confirma_e_muda_o_texto(t, "", n=2, antes="bola b")
    playwright.expect(t.linha(2, "[data-item]")).to_have_text("")
    for n in (1, 2):
        t.escrever(n, "filtro desidratador")
        t.pg.click("h1")
        playwright.expect(t.item(n)).to_have_value("material:2")
        assert not t.linha(n, "[data-sugestao-do-sistema]").count()
    t.escrever(2, "bola b")                                                              # o texto de antes traz de volta o que ela escolheu para ele
    t.pg.click("h1")
    playwright.expect(t.item(2)).to_have_value("material:1")


def test_o_que_ela_escolheu_antes_de_a_pagina_voltar_com_erro_continua_dela(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "bola a", quantidade="1,2,3")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.escolher_na_lista(1, 0)
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.get_by_text("quantidade maior que zero. Confira a linha 1.")).to_be_visible()
    t.escrever(1, "filtro desidratador")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[data-sugestao-do-sistema]")).to_contain_text(f"Linha 1: {visual.TEXTO_MUDOU}")
    assert t.item(1).input_value() == "material:1"


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------
# O toque que vem antes de a escolha terminar (28/12/2026). Na prova no ar, em 2 de 3 textos novos o pedido abriu com a sugestão da busca: a cadeira de banho virou cadeira de locomoção.
# Aqui a busca sugere a bola (material:1) para "bola futsal", e o modelo escolhe o filtro (material:2).

@pytest.fixture
def modelo_sem_duvida(monkeypatch):
    """Escolhe com certeza: o filtro (material:2) para todo texto, e a bola (material:1) para o que tem 4. Sem dúvida, não há opções à vista."""
    itens = [{"tipo": "material", "codigo": 1, "descricao": CURTA}, {"tipo": "material", "codigo": 2, "descricao": "BOLA FUTSAL " + LONGA}]
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: {"itens": itens if "4" in texto else itens[::-1], "a_vista": [], "por": "escolha", "custo": 0.005})


def _abriu(t):
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()


GESTOS = {
    "clique": lambda pg: pg.click(ABRIR, force=True),
    "enter": lambda pg: (pg.focus(ABRIR), pg.keyboard.press("Enter")),
    "enter segurado": lambda pg: (pg.focus(ABRIR), [pg.keyboard.down("Enter") for _ in range(6)], pg.keyboard.up("Enter")),
    "dois cliques": lambda pg: pg.dblclick(ABRIR, force=True),
    "quatro cliques": lambda pg: pg.click(ABRIR, click_count=4, force=True),
}


@pytest.mark.parametrize("gesto", GESTOS)
def test_o_toque_antes_da_escolha_nao_abre_e_o_seguinte_abre_com_o_item_certo(tela_do_pedido, con, modelo_sem_duvida, gesto):  # noqa: F811
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.escrever(1, "bola futsal")
    playwright.expect(t.item(1)).to_have_value("material:1")      # a sugestão da busca já está na linha
    GESTOS[gesto](t.pg)
    t.falta(PROCURANDO(1))
    t.soltar_as_escolhas()
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.falta()
    t.pg.wait_for_timeout(300)
    assert _gravados(con) == [], "abriu sem o clique dela"
    GESTOS[gesto](t.pg)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")]


@pytest.mark.parametrize("antes,depois,certo", [("bola 4", "bola futsal", 2), ("bola futsal", "bola 4", 1)])
def test_o_texto_trocado_depois_da_escolha_espera_a_escolha_do_texto_novo(tela_do_pedido, con, modelo_sem_duvida, antes, depois, certo):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, antes)
    playwright.expect(t.item(1)).to_have_value(f"material:{3 - certo}")
    t.segura_a_escolha = True
    t.pg.fill("#t_1", depois)
    t.pg.click("h1")
    t.falta(PROCURANDO(1))
    assert _gravados(con) == []
    t.soltar_as_escolhas()
    playwright.expect(t.item(1)).to_have_value(f"material:{certo}")
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(certo, depois)]


def test_sem_o_modelo_ligado_as_opcoes_aparecem_sem_aviso_e_nenhuma_vem_marcada(tela_do_pedido, con, modelo_sem_duvida):  # noqa: F811
    t = tela_do_pedido
    t.falha_da_escolha = "vazia"
    t.escrever(1, "bola futsal")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "fieldset label")).to_have_count(2, timeout=6000)
    assert not t.linha(1, "fieldset input:checked").count() and t.item(1).input_value() == "" and not t.linha(1, ".sem-ia").count()
    t.falta(ESCOLHA(1))
    assert _gravados(con) == []
    t.marcar(1, 2)
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")]


SEM_A_IA = {"demora": ("a IA passou de 5 segundos sem responder", "sem_resposta"), "cai": ("o serviço de IA está fora do ar", "erro")}


@pytest.mark.parametrize("muda", [False, True], ids=["fica com o marcado", "escolhe outro"])
@pytest.mark.parametrize("falha", SEM_A_IA)
def test_sem_resposta_da_ia_a_linha_avisa_e_o_primeiro_item_vem_marcado(tela_do_pedido, con, modelo_sem_duvida, falha, muda):  # noqa: F811
    """Decisão 1409: "mostra aviso em destaque, a escolha do programa fica pré-selecionada, e ela vê em quanto tempo deve tentar de novo e como fazer isso"."""
    t, aviso = tela_do_pedido, tela_do_pedido.linha(1, ".sem-ia")
    t.falha_da_escolha = falha
    t.escrever(1, "bola futsal")
    t.pg.click("h1")
    playwright.expect(aviso).to_be_visible(timeout=7000)
    motivo, gravado = SEM_A_IA[falha]
    playwright.expect(aviso).to_contain_text(f"A IA não respondeu agora. Motivo: {motivo}.")
    playwright.expect(aviso).to_contain_text(re.compile(r"O programa escolheu o item que já está selecionado\. Confira se é ele e siga, ou tente de novo em (30|2\d) segundos\."))
    assert aviso.locator("button").inner_text() == "Tentar de novo" and aviso.locator("button").is_disabled()
    assert t.linha(1, "fieldset input:checked").input_value() == t.item(1).input_value() == "material:1"
    _cabe_nas_duas_larguras(t)
    t.falta()
    if muda:
        t.marcar(1, 1)                                                                   # o clique no que já estava marcado também é a escolha dela
        playwright.expect(aviso).to_have_count(0)
        assert t.pg.locator("[name=c_1]").input_value() == "pessoa:bola futsal"
        t.marcar(1, 2)
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2 if muda else 1, "bola futsal")]
    assert con.execute("SELECT sem_ia FROM item_do_pedido").fetchone()["sem_ia"] == gravado


@pytest.mark.parametrize("de_onde", ["a IA recusou e disse o tempo", "a rede caiu"])
def test_o_tentar_de_novo_espera_o_tempo_e_traz_a_escolha_da_ia(tela_do_pedido, con, modelo_sem_duvida, monkeypatch, de_onde):  # noqa: F811
    t, aviso = tela_do_pedido, tela_do_pedido.linha(1, ".sem-ia")
    com_ela, cheia = escolha_do_item.escolher, []
    itens = [{"tipo": "material", "codigo": 1, "descricao": CURTA}, {"tipo": "material", "codigo": 2, "descricao": "BOLA FUTSAL " + LONGA}]
    if de_onde == "a rede caiu":
        monkeypatch.setattr(ia_sem_resposta, "TEMPO_FIXO_S", 2)
        t.abrir("/pedido")
        t.falha_da_escolha = "cai"
    else:
        cheia.append(1)
        monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *a, **k: {
            "itens": itens, "a_vista": itens, "por": "conta", "custo": 0, "sem_ia": {"motivo": "cheia", "volte_em": 2, "passou_de": 2.8}} if cheia else com_ela(texto, *a, **k))
    t.escrever(1, "bola futsal")
    t.pg.click("h1")
    playwright.expect(aviso).to_contain_text("muitas pessoas usaram o sistema no mesmo minuto" if cheia else "o serviço de IA está fora do ar", timeout=7000)
    _cabe_nas_duas_larguras(t)
    botao = aviso.locator("button")
    playwright.expect(aviso).to_contain_text("tente de novo agora.", timeout=5000)
    playwright.expect(botao).to_be_enabled()
    assert len(t.escolhas) == 1 and t.item(1).input_value() == "material:1"              # ninguém pergunta sozinho
    botao.click()                                                                        # e ainda não respondeu: o aviso volta, e o relógio recomeça
    playwright.expect(aviso.locator("button")).to_be_disabled()
    playwright.expect(aviso.locator("button")).to_be_enabled(timeout=6000)
    playwright.expect(aviso).to_have_count(1)
    assert len(t.escolhas) == 2 and t.item(1).input_value() == "material:1"
    cheia.clear()
    t.falha_da_escolha = ""
    aviso.locator("button").click()
    playwright.expect(aviso).to_have_count(0)
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")] and con.execute("SELECT sem_ia FROM item_do_pedido").fetchone()["sem_ia"] is None


def test_sem_o_modelo_o_item_unico_da_busca_segue_no_primeiro_clique(tela_do_pedido, con, modelo_sem_duvida, cada_linha_um_item):  # noqa: F811
    """"Quando mostra uma só, fica como hoje": o item está à vista, e o clique dela em Abrir pedido é a escolha."""
    t = tela_do_pedido
    t.falha_da_escolha = "vazia"
    t.escrever(1, _nome(7))
    t.escrever(2, "zzzqqq")                                                              # e a linha em que nada foi achado segue com o texto dela, também sem outro clique
    t.pg.click("h1")
    playwright.expect(t.item(1)).to_have_value("material:107")
    assert not t.linha(1, "[data-a-vista]").count()
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(107, _nome(7)), (None, "zzzqqq")]


def test_com_a_internet_lenta_o_pedido_espera_a_busca_e_a_escolha(tela_do_pedido, con, modelo_sem_duvida):  # noqa: F811
    """A busca demora mais que o prazo da escolha. Sem nada para mostrar, a página continua dizendo que procura, e o item do modelo entra quando chega."""
    t = tela_do_pedido
    t.regra, t.segura_a_escolha = lambda q: "segura", True
    t.escrever(1, "bola futsal")
    t.pg.click("h1")
    t.pg.wait_for_timeout(3400)
    t.falta(PROCURANDO(1))
    assert _gravados(con) == []
    t.soltar()
    t.soltar_as_escolhas()
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")]


def test_em_duas_abas_cada_pedido_leva_o_item_do_texto_dele(tela_do_pedido, con, modelo_sem_duvida):  # noqa: F811
    t = tela_do_pedido
    t.segura_a_escolha = True
    outra = t.pg.context.new_page()
    outra.route("**/*", t._responder)
    outra.goto(t.pg.url)
    for pg, texto in ((t.pg, "bola futsal"), (outra, "bola 4")):
        pg.fill("#t_1", texto)
        pg.fill("#n_1", "2")
        pg.click(ABRIR, force=True)
    t.pg.wait_for_timeout(500)
    assert _gravados(con) == []
    t.soltar_as_escolhas()
    for pg in (t.pg, outra):
        pg.click(ABRIR)
        playwright.expect(pg.locator("text=vai para")).to_be_visible()
    assert sorted(_gravados(con)) == [(1, "bola 4"), (2, "bola futsal")]


def test_a_pagina_recarregada_com_a_sugestao_na_linha_pergunta_de_novo_ao_modelo(tela_do_pedido, con, modelo_sem_duvida):  # noqa: F811
    """O rascunho guardava a sugestão da busca como se fosse o item da linha, e a página recarregada abria o pedido com ela."""
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.escrever(1, "bola futsal")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.pg.wait_for_timeout(700)      # o rascunho se guarda
    t.escolhas_presas.clear()
    t.pg.reload()
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.falta(PROCURANDO(1))
    assert _gravados(con) == []
    t.soltar_as_escolhas()
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")]


def test_as_opcoes_que_chegam_depois_do_toque_esperam_a_escolha_dela(tela_do_pedido, con, modelo_de_mentira):  # noqa: F811
    """O modelo escolheu com dúvida: as opções ficam à vista (Decisão 319), e o pedido não abre por cima da pergunta que a pessoa não viu."""
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.escrever(1, "bola futsal")
    t.pg.click(ABRIR, force=True)
    t.soltar_as_escolhas()
    playwright.expect(t.linha(1, "[data-a-vista]")).to_be_visible()
    t.falta(ESCOLHA(1))
    assert _gravados(con) == [] and not t.linha(1, "[data-a-vista] input:checked").count()
    t.marcar(1, 2)
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(2, "bola futsal")]


@pytest.mark.parametrize("fica", ["com o dela", "com a sugestão"])
def test_o_item_que_ela_escolheu_e_o_texto_mudado_esperam_a_sugestao_e_ela_confirma(tela_do_pedido, con, modelo_sem_duvida, fica):  # noqa: F811
    """O item é dela, e foi escolhido para o texto de antes (Decisões 328 e 331). O pedido espera a escolha do texto novo, e ela diz qual dos dois fica."""
    t = tela_do_pedido
    t.escrever(1, "bola 4")
    playwright.expect(t.item(1)).to_have_value("material:1")
    t.escolher_na_lista(1, 0)                                                            # ela confirma na lista o item que já estava
    t.segura_a_escolha = True
    t.pg.fill("#t_1", "bola futsal")
    t.pg.click("h1")
    t.falta(PROCURANDO(1))
    t.soltar_as_escolhas()
    playwright.expect(t.linha(1, "[data-sugestao-do-sistema=\"material:2\"]")).to_be_visible()
    t.falta(ESCOLHA(1))
    assert _gravados(con) == []
    t.linha(1, "[data-sugestao-do-sistema] button").nth(1 if fica == "com o dela" else 0).click()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(1 if fica == "com o dela" else 2, "bola futsal")]


# ---------------------------------------------------------------------------------------------------------
# O botão Eliminar de cada linha (01/01/2027).

PEDIDO_DE_QUATRO = {1: ("bola futsal", "2", "caixa"), 2: ("filtro desidratador", "3", "pacote"), 3: (_nome(3), "4", "litro"), 4: (_nome(4), "5", "metro")}


def _eliminar(t, n):
    t.pg.get_by_role("button", name=f"Eliminar a linha {n}", exact=True).click()


def _escreve_as_quatro(t):
    for n, (texto, quantidade, unidade) in PEDIDO_DE_QUATRO.items():
        t.escrever(n, texto, quantidade)
        t.pg.select_option(f"#u_{n}", unidade)
    t.pg.click("h1")
    for n in PEDIDO_DE_QUATRO:
        playwright.expect(t.na_tela(n)).to_be_visible()


def _na_pagina(t):
    """O que cada linha leva no envio, na ordem da tela, sem o número da linha no nome do campo."""
    return t.pg.evaluate("""() => [...document.querySelectorAll('tr[data-linha]')].map(tr => Object.fromEntries(
        [...new FormData(tr.closest('form'))].filter(([nome]) => tr.querySelector(`[name="${nome}"]`)).map(([nome, valor]) => [nome.replace(/_\\d+$/, ''), valor])))""")


def _numeros_certos(t):
    """Cada campo, rótulo e ligação da linha leva o número dela, e nenhum id se repete."""
    assert t.pg.evaluate("""() => { const erros = [], ids = [...document.querySelectorAll('[id]')].map(e => e.id);
        if (new Set(ids).size !== ids.length) erros.push('id repetido');
        document.querySelectorAll('tr[data-linha]').forEach((tr, k) => { if (tr.dataset.linha !== String(k + 1)) erros.push('linha ' + tr.dataset.linha);
          tr.querySelectorAll('*').forEach(e => { for (const a of e.attributes) if (!['value', 'class', 'data-procurado'].includes(a.name)) for (const m of a.value.matchAll(/(?:^| )[a-z]_(\\d+)/g)) if (m[1] !== String(k + 1)) erros.push(a.name + '=' + a.value);
            if (e.matches('.sr-only')) { const n = /linha (\\d+)/i.exec(e.textContent); if (n && n[1] !== String(k + 1)) erros.push(e.textContent); }
            if (e.matches('label[for]') && !document.getElementById(e.htmlFor)) erros.push('rótulo solto: ' + e.htmlFor); }); });
        return erros; }""") == []


@pytest.mark.parametrize("qual", [1, 2, 4], ids=["a primeira", "a do meio", "a última"])
def test_eliminar_tira_so_aquela_linha_e_o_pedido_abre_com_as_outras(tela_do_pedido, con, qual, cada_linha_um_item):  # noqa: F811
    t = tela_do_pedido
    _escreve_as_quatro(t)
    t.escolher_na_lista(3, 0)                                                            # o item que a pessoa escolheu acompanha a linha dela
    antes, consultas = _na_pagina(t), len(t.consultas)
    assert len(antes) == visual.LINHAS_QUE_ABREM and antes[2]["c"].startswith("pessoa:")
    _eliminar(t, qual)
    del antes[qual - 1]
    assert _na_pagina(t) == antes and t.pg.input_value("[name=linhas]") == "4"
    _numeros_certos(t)
    for n in range(1, 5):
        t.linha(n, "textarea").focus()                                                   # a linha que subiu não é consultada de novo
    assert len(t.consultas) == consultas
    t.escolher_na_lista(1, 0)                                                            # e a lista dela continua a abrir e a escolher
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    ficam = [PEDIDO_DE_QUATRO[n] for n in PEDIDO_DE_QUATRO if n != qual]
    gravados = con.execute("SELECT texto, quantidade, unidade FROM item_do_pedido ORDER BY id").fetchall()
    assert [(l["texto"], str(int(l["quantidade"])), l["unidade"]) for l in gravados] == ficam
    assert PEDIDO_DE_QUATRO[qual][0] not in t.enviado.values()


def test_a_unica_linha_fica_vazia_e_a_linha_vazia_nao_tem_botao(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    botoes = t.pg.get_by_role("button", name="Eliminar")
    assert botoes.count() == 0
    t.pg.fill("#n_2", "7")                                                               # a linha só com a quantidade também se elimina
    assert botoes.count() == 1
    t.pg.fill("#n_2", "")
    assert botoes.count() == 0
    for sobram in (4, 3, 2, 1, 1):                                                       # a página nunca fica sem uma linha para escrever
        t.escrever(1, "bola futsal")
        t.pg.select_option("#u_1", "caixa")
        playwright.expect(t.na_tela(1)).to_be_visible()
        assert botoes.count() == 1
        _eliminar(t, 1)
        assert t.pg.locator("tr[data-linha]").count() == sobram and botoes.count() == 0
    assert _na_pagina(t) == [{"t": "", "b": "", "n": "", "u": visual.UNIDADES_DO_PEDIDO[0]}] and t.linha(1, "[data-item]").inner_text() == ""
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.linha(1, ".ui-erro")).to_have_text(visual.FALTA_TUDO)
    t.escrever(1, "filtro desidratador")
    t.pg.click("[data-mais-uma]")
    t.escrever(2, "bola 4")
    _numeros_certos(t)
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(2, "filtro desidratador"), (1, "bola 4")]


def test_eliminar_enquanto_carrega_nada_volta_e_a_resposta_das_outras_cai_na_linha_certa(tela_do_pedido, con, modelo_de_mentira):  # noqa: F811
    t = tela_do_pedido
    t.segura_a_escolha = True
    t.regra = lambda q: "segura"
    t.escrever(1, "bola futsal")
    t.escrever(2, "bola 4")
    t.escrever(3, "filtro desidratador")                                                 # esta espera a vaga das duas de cima
    t.pg.click("h1")
    playwright.expect(t.linha(3, "[data-item]")).to_have_text(f"Linha 3: {visual.ESPERA_DA_LINHA}")
    assert t.consultas == ["bola futsal", "bola 4"]
    _eliminar(t, 1)
    playwright.expect(t.linha(2, "[data-item]")).to_have_text(f"Linha 2: {visual.ESPERA_DA_LINHA}")
    t.pg.wait_for_timeout(200)
    assert t.consultas == ["bola futsal", "bola 4", "filtro desidratador"]               # a vaga da eliminada passou para a que esperava
    while t.presas:
        t.soltar()                                                                       # a resposta da eliminada chega tarde, e as outras saíram com o número de antes
    for n in (1, 2):
        playwright.expect(t.na_tela(n)).to_be_visible()
    t.soltar_as_escolhas()                                                               # e a escolha do modelo para as três também
    for n in (1, 2):
        playwright.expect(t.linha(n, "[data-a-vista]")).to_be_visible()
        t.marcar(n, n)
    t.pg.wait_for_timeout(200)
    assert [l["t"] for l in _na_pagina(t)] == ["bola 4", "filtro desidratador", "", ""] and t.linha(3, "[data-item]").inner_text() == ""
    _numeros_certos(t)
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola 4"), (2, "filtro desidratador")]


@pytest.mark.parametrize("como", ["segura", "cai"])
def test_o_pedido_nao_espera_pela_linha_eliminada(tela_do_pedido, con, como):  # noqa: F811
    t = tela_do_pedido
    t.regra = lambda q: como if "4" in q else "responde"
    t.escrever(1, "bola futsal")
    t.escrever(2, "bola 4")
    t.pg.click("h1")
    t.falta(PROCURANDO(2))
    _eliminar(t, 2)
    t.falta()
    t.pg.click(ABRIR)
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola futsal")]


def test_a_linha_eliminada_nao_volta_no_rascunho(tela_do_pedido, cada_linha_um_item):
    t = tela_do_pedido
    _escreve_as_quatro(t)
    t.pg.wait_for_timeout(700)      # o rascunho se guarda com as quatro
    guardado = lambda: t.pg.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")  # noqa: E731
    assert "filtro desidratador" in guardado()
    _eliminar(t, 2)
    t.pg.wait_for_timeout(700)
    assert "filtro desidratador" not in guardado() and _nome(4) in guardado()
    _eliminar(t, 1)
    t.pg.reload()                   # sem esperar o rascunho se guardar: ele se guarda na saída da página
    for n, texto in enumerate((_nome(3), _nome(4), "", "", ""), 1):
        playwright.expect(t.pg.locator(f"#t_{n}")).to_have_value(texto)
    assert t.pg.input_value("#u_1") == "litro" and t.pg.input_value("#n_2") == "5"
    assert "bola futsal" not in guardado()


def test_eliminar_pelo_teclado_e_o_clique_duplo_tira_uma_so(tela_do_pedido, cada_linha_um_item):
    t = tela_do_pedido
    _escreve_as_quatro(t)
    botao = t.linha(2, "[data-eliminar]")
    botao.focus()
    t.pg.keyboard.press("Enter")
    assert t.pg.evaluate("document.activeElement.id") == "t_2" and t.pg.input_value("#t_2") == _nome(3)
    assert [l["t"] for l in _na_pagina(t)] == ["bola futsal", _nome(3), _nome(4), ""]
    playwright.expect(t.pg.locator(".ui-ouvinte[aria-live=polite]")).to_have_text(visual.LINHA_ELIMINADA.format(n=2))
    t.linha(3, "[data-eliminar]").focus()
    t.pg.keyboard.press("Space")
    assert [l["t"] for l in _na_pagina(t)] == ["bola futsal", _nome(3), ""]
    t.linha(1, "[data-eliminar]").dblclick()
    assert [l["t"] for l in _na_pagina(t)] == [_nome(3), ""]


def test_o_que_falta_nas_outras_linhas_acompanha_o_numero_novo(tela_do_pedido):
    t = tela_do_pedido
    for n in (1, 2, 3):
        t.pg.fill(f"#t_{n}", _nome(n))
    t.pg.click("h1")
    t.falta()
    t.pg.click("button.primary[value=abrir]")
    resumo = t.pg.locator(".ui-resumo li")
    assert resumo.all_inner_texts() == [visual.FALTA_A_QUANTIDADE.format(n=n) for n in (1, 2, 3)]
    _eliminar(t, 2)
    assert t.linha(2, ".ui-erro").inner_text() == visual.FALTA_A_QUANTIDADE.format(n=2) and t.pg.input_value("#t_2") == _nome(3)
    assert resumo.nth(2).inner_text() == visual.FALTA_A_QUANTIDADE.format(n=2) and "corrigido" in resumo.nth(1).inner_text().lower()


def test_no_teto_de_linhas_quem_elimina_uma_pode_por_outra(tela_do_pedido):
    """A página que volta do servidor com 50 linhas traz o molde, e o botão Mais uma linha aparece quando sobra lugar."""
    t = tela_do_pedido
    for _ in range(visual.LINHAS_DO_PEDIDO - visual.LINHAS_QUE_ABREM):
        t.pg.click("[data-mais-uma]")
    t.pg.fill("#t_1", "bola futsal")
    t.pg.evaluate("() => { const f = document.querySelector('form[data-pedido]'); HTMLFormElement.prototype.submit.call(f); }")      # sem a quantidade e sem a conferência da página
    playwright.expect(t.pg.locator(".br-message.danger")).to_be_visible()
    assert t.pg.locator("tr[data-linha]").count() == 50
    mais = t.pg.get_by_role("button", name="Mais uma linha")
    assert mais.count() == 0
    _eliminar(t, 1)
    assert mais.count() == 1 and t.pg.locator("tr[data-linha]").count() == 49
    mais.click()
    assert mais.count() == 0 and t.pg.evaluate("document.activeElement.id") == "t_50"


@pytest.mark.parametrize("largura", [1385, 1180, 768, 390, 320])
def test_o_botao_de_eliminar_cabe_na_tela(tela_do_pedido, largura, cada_linha_um_item):
    t = tela_do_pedido
    t.pg.set_viewport_size({"width": largura, "height": 844})
    _escreve_as_quatro(t)
    assert t.cortes() == [] and t.pg.evaluate(LETRAS_E_CAMPOS) == [] and t.pg.evaluate("document.documentElement.scrollWidth") <= largura
    for n in PEDIDO_DE_QUATRO:
        linha, botao = t.linha(n).bounding_box(), t.linha(n, "[data-eliminar]").bounding_box()
        assert linha["x"] <= botao["x"] and botao["x"] + botao["width"] <= linha["x"] + linha["width"] and botao["y"] + botao["height"] <= linha["y"] + linha["height"]
        assert botao["height"] >= (44 if largura <= 1180 else 32)
    vazia = t.linha(5).bounding_box()
    _eliminar(t, 1)
    assert t.cortes() == [] and t.linha(4).bounding_box()["height"] == vazia["height"]


# ---------------------------------------------------------------------------------------------------------
# O desenho da página que o Ramon fechou em 01/01/2027, às 14:36.

def test_as_nove_etapas_aparecem_no_alto_e_nenhuma_tem_clique(tela_do_pedido):
    t = tela_do_pedido
    etapas = t.pg.locator(".etapas li")
    assert [e.strip().split("\n")[-1] for e in etapas.all_inner_texts()] == [nome for _, nome in etapas_da_compra.ETAPAS] and len(etapas_da_compra.ETAPAS) == 9
    assert t.pg.locator(".etapas a").count() == 0 and t.pg.locator(".etapas [aria-current=step]").inner_text().endswith("Pedido") and t.pg.locator(".fita").inner_text() == "Etapa 1 de 9: Pedido"
    assert t.pg.locator("h1").inner_text() == t.pg.title().split(" - ")[0].split(" | ")[0] == "Novo pedido"
    t.pg.set_viewport_size({"width": 390, "height": 844})
    assert t.cortes() == [] and etapas.nth(8).bounding_box()["x"] + etapas.nth(8).bounding_box()["width"] <= 390


@pytest.mark.parametrize("onde", ["opções à vista", "lista", "busca", "sem número"])
def test_cada_item_entra_uma_vez_so_e_a_pagina_diz_em_qual_linha_ele_esta(tela_do_pedido, con, modelo_de_mentira, cada_linha_um_item, onde):  # noqa: F811
    t = tela_do_pedido
    repetido = t.linha(2, "[data-repetido]")
    if onde == "sem número":                                                             # o texto igual, com outra caixa de letra
        for n, texto in ((1, "propulsor zzz"), (2, "Propulsor  ZZZ")):
            t.escrever(n, texto)
            t.pg.click("h1")
            playwright.expect(t.linha(n, "[data-outro-item]")).to_be_visible()
            t.linha(n, "[data-outro-item]").click()
        playwright.expect(repetido).to_have_text(visual.TEXTO_REPETIDO.format(n=1))
        t.falta(ESCOLHA(2)) if t.linha(2, "[data-a-vista]").count() else None
        return
    t.escrever(1, "bola futsal")
    t.escrever(2, "bola 4")
    t.pg.click("h1")
    playwright.expect(t.linha(2, "[data-a-vista]")).to_be_visible()
    t.marcar(1, 1)
    if onde == "opções à vista":
        t.marcar(2, 1)
        assert t.item(2).input_value() == "" and not t.linha(2, "input:checked").count()
        t.falta(ESCOLHA(2))
        t.marcar(2, 2)                                                                   # o que não se repete entra, e o aviso sai
        playwright.expect(repetido).to_have_count(0)                                     # o aviso sai 30 milésimos depois de ela soltar o botão do mouse
        assert t.item(2).input_value() == "material:2"
        t.marcar(2, 1)                                                                   # a recusa deixa a linha com o que ela tinha
        assert t.linha(2, "input:checked").input_value() == t.item(2).input_value() == "material:2"
        playwright.expect(repetido).to_have_text(visual.ITEM_REPETIDO.format(n=1))
        t.falta()
        t.pg.click(ABRIR)
        _abriu(t)
        assert _gravados(con) == [(1, "bola futsal"), (2, "bola 4")]
        return
    t.procurar(2, "bola futsal")                                                         # a procura traz opções, e nenhuma vem marcada
    playwright.expect(t.linha(2, "[name=b_2]")).to_have_value("bola futsal")
    t.marcar(2, 1)
    playwright.expect(repetido).to_have_text(visual.ITEM_REPETIDO.format(n=1))
    if onde == "lista":
        t.marcar(1, 2)                                                                   # a linha 1 troca, e o item fica livre
        playwright.expect(repetido).to_have_count(0)
        t.marcar(2, 1)
        assert t.item(2).input_value() == "material:1"
    else:
        _eliminar(t, 1)
        playwright.expect(t.linha(1, "[data-repetido]")).to_have_count(0)
        t.marcar(1, 1)
    t.falta()


def test_o_item_que_o_sistema_acha_sozinho_tambem_nao_se_repete(tela_do_pedido, con, cada_linha_um_item):  # noqa: F811
    t = tela_do_pedido
    for n, texto in enumerate((_nome(1), _nome(2), f"{_nome(1)} azul"), 1):
        t.escrever(n, texto)
    t.pg.click("h1")
    aviso = t.linha(3, "[data-repetido]")
    playwright.expect(aviso).to_have_text(visual.ITEM_REPETIDO.format(n=1))
    t.falta(ESCOLHA(3))
    _eliminar(t, 2)                                                                      # a linha 3 vira a 2, e o aviso continua a falar da 1
    playwright.expect(t.linha(2, "[data-repetido]")).to_have_text(visual.ITEM_REPETIDO.format(n=1))
    t.falta(ESCOLHA(2))
    _eliminar(t, 1)
    playwright.expect(t.linha(1, "[data-repetido]")).to_have_count(0)                    # sem a outra, o item vale
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(101, f"{_nome(1)} azul")]


@pytest.mark.parametrize("janela", [(390, 3600), (1366, 2400)])      # a página inteira à vista: rolada até o fim, ela esconde que o botão subiu
def test_o_aviso_que_sai_com_o_texto_novo_nao_tira_o_botao_do_clique(tela_do_pedido, modelo_sem_duvida, janela):
    """01/01/2027: quem muda o texto e vai direto a Abrir pedido perdia o clique no motor do Safari, porque a página trocava a frase do botão e tirava o aviso da linha com ele apertado."""
    t = tela_do_pedido
    t.pg.set_viewport_size({"width": janela[0], "height": janela[1]})
    t.falha_da_escolha, aviso = "vazia", t.linha(2, "[data-sugestao-do-sistema]")
    _confirma_e_muda_o_texto(t, "bola azul", n=2)
    playwright.expect(aviso).to_be_visible(timeout=7000)
    t.regra = lambda q: "segura"
    t.pg.focus("#t_2"), t.pg.keyboard.press("End"), t.pg.keyboard.type(" 9")
    botao = t.pg.locator(ABRIR)
    t.pg.wait_for_timeout(300)
    c, frase = botao.bounding_box(), botao.inner_text()
    t.pg.evaluate("document.addEventListener('click', e => { window.__clicou = !!e.target.closest('button[value=abrir]'); }, true)")
    t.pg.mouse.move(c["x"] + c["width"] / 2, c["y"] + c["height"] / 2)
    t.pg.mouse.down()
    t.pg.wait_for_timeout(120)
    agora = botao.bounding_box()
    assert abs(agora["y"] + agora["height"] / 2 - c["y"] - c["height"] / 2) <= 1 and botao.inner_text() == frase
    t.pg.mouse.up()
    playwright.expect(botao).to_have_text(PROCURANDO(2))                                 # o clique chegou, a linha ainda procura, e o pedido não abre
    playwright.expect(aviso).to_have_count(0)
    assert t.pg.evaluate("window.__clicou") is True and not hasattr(t, "enviado")


def test_o_servidor_recusa_o_item_repetido_e_a_pagina_volta_com_tudo(tela_do_pedido, con, cada_linha_um_item):  # noqa: F811
    t = tela_do_pedido
    for n in (1, 2, 3):
        t.escrever(n, _nome(n))
    t.pg.click("h1")
    playwright.expect(t.item(3)).to_have_value("material:103")
    t.falta()
    t.pg.evaluate("""() => { const f = document.querySelector('form[data-pedido]'), i = f.i_3, a = document.createElement('input');
        i.append(new Option('x', 'material:102')); i.value = 'material:102'; f.c_3.value = 'pessoa:' + f.t_3.value; a.type = 'hidden'; a.name = 'acao'; a.value = 'abrir'; f.append(a);
        HTMLFormElement.prototype.submit.call(f); }""")                                  # por fora da conferência da página
    playwright.expect(t.pg.locator(".br-message.danger")).to_contain_text("O item da linha 3 já está na linha 2.")
    assert _gravados(con) == [] and [t.pg.input_value(f"#t_{n}") for n in (1, 2, 3)] == [_nome(n) for n in (1, 2, 3)]
    playwright.expect(t.linha(3, "[data-repetido]")).to_have_text(visual.ITEM_REPETIDO.format(n=2))
    _eliminar(t, 1)                                                                      # o aviso do alto acompanha o número
    playwright.expect(t.pg.locator(".br-message.danger")).to_contain_text("O item da linha 2 já está na linha 1.")
    _eliminar(t, 1)
    playwright.expect(t.pg.locator(".br-message.danger")).to_have_count(0)               # ele falava da linha que saiu


@pytest.mark.parametrize("frase,elimina,fica", [
    ("Confira a linha 3 e clique em Abrir pedido. Nada foi gravado ainda.", 1, "Confira a linha 2 e clique em Abrir pedido. Nada foi gravado ainda."),
    ("Confira a linha 2.", 3, "Confira a linha 2."), ("Confira a linha 2.", 2, None),
    ("Confira as linhas 1, 3 e 4 e clique em Abrir pedido.", 2, "Confira as linhas 1, 2 e 3 e clique em Abrir pedido."),
    ("Confira as linhas 2 e 4 e clique em Abrir pedido.", 2, "Confira a linha 3 e clique em Abrir pedido.")])
def test_o_aviso_do_alto_acompanha_o_numero_da_linha(tela_do_pedido, cada_linha_um_item, frase, elimina, fica):
    t = tela_do_pedido
    _escreve_as_quatro(t)
    t.pg.evaluate("""frase => document.querySelector('.area-tabela').insertAdjacentHTML('beforebegin',
        `<div class="br-message info" role="status" data-ui-erro><div class="content"><span class="message-title">${frase}</span></div></div>`)""", frase)
    _eliminar(t, elimina)
    titulo = t.pg.locator("main [data-ui-erro] .message-title")
    assert titulo.all_inner_texts() == ([fica] if fica else [])


@pytest.mark.parametrize("largura", [1385, 390])
@pytest.mark.parametrize("caso,cliques", [("uma linha certa", 1), ("uma linha em dúvida", 2)])
def test_quantos_cliques_do_pedido_vazio_ate_ele_aberto(tela_do_pedido, con, request, caso, cliques, largura):  # noqa: F811
    """O cursor já abre no texto, e Enter passa ao campo seguinte. Contam os cliques na tela, e não as teclas."""
    request.getfixturevalue("modelo_sem_duvida" if cliques == 1 else "modelo_de_mentira")
    t, dados = tela_do_pedido, [0]
    t.pg.set_viewport_size({"width": largura, "height": 844})

    def clica(onde):
        onde.click()
        dados[0] += 1
    playwright.expect(t.pg.locator("#t_1")).to_be_focused()
    t.pg.keyboard.type("bola futsal")
    t.pg.keyboard.press("Enter")
    t.pg.keyboard.type("2")
    if cliques == 2:
        playwright.expect(t.linha(1, "[data-a-vista]")).to_be_visible()
        clica(t.linha(1, "[data-a-vista] label").first)
    t.falta()
    assert t.cortes() == [] and t.pg.evaluate(LETRAS_E_CAMPOS) == []
    clica(t.pg.locator(ABRIR))
    _abriu(t)
    assert dados[0] == cliques and _gravados(con) == [(2, "bola futsal")]


# ---------------------------------------------------------------------------------------------------------
# Continuar mesmo assim (Ramon, 02/01/2027): o botão da linha sem item no catálogo nascia apertado, e o clique nele não mudava nada na tela.

OUTSOURCING = "PAPEL OUTSOURCING DE IMPRESSAO - LOCACAO PAGINAS IMPRESSAS A4 SEMPAPEL"


@pytest.fixture(params=[1385, 390])
def do_setor_de_compras(request, navegador, con, modelo_de_mentira):  # noqa: F811
    """A tela como ele a usou: o setor de compras, com a secretaria escolhida, o modelo do item ligado e sem resposta dele para o que o catálogo não tem."""
    for codigo, descricao in ((26816, OUTSOURCING), (26817, "PAPEL SULFITE A4")):
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "VALUES ('servico', %s, %s, 1, 'GRUPO', 'ativo', '2026-12-20')", (codigo, descricao))
    t = Pedido(navegador, con, "central", (request.param, 900))
    t.falha_da_escolha = "vazia"
    t.pg.locator("#pd-secretaria-campo").fill("controladoria")
    t.pg.keyboard.press("Tab")
    yield t
    assert t.erros == []


def _nao_achada(t, n):
    """A linha que o catálogo não achou, antes do clique: o botão diz o que faz e não parece apertado."""
    botao = t.linha(n, "[data-outro-item]")
    playwright.expect(botao).to_have_text(visual.CONTINUAR_MESMO_ASSIM)
    assert t.linha(n, "[data-item] p").first.inner_text() == f"{visual.NAO_ACHAMOS} {visual.SEGUE_SOZINHO}" and not t.linha(n, "[data-segue-com-o-texto]").is_visible()
    t.pg.mouse.move(0, 0)
    fundo = "b => getComputedStyle(b).backgroundColor"
    assert botao.evaluate(fundo) == t.linha(n, "[data-eliminar]").evaluate(fundo)
    return botao


def _aceita(t, n):
    playwright.expect(t.linha(n, "[data-segue-com-o-texto]")).to_be_visible()
    assert t.linha(n, "[data-segue-com-o-texto]").inner_text() == visual.SEGUE_COM_O_TEXTO and t.linha(n, "[data-outro-item]").inner_text() == visual.VOLTAR_ATRAS
    assert t.item(n).input_value() == visual.SEM_ITEM if t.item(n).count() else t.pg.input_value(f"[name=i_{n}]") == visual.SEM_ITEM
    # no celular o nome da secretaria rola no campo e aparece inteiro embaixo dele
    assert t.cortes() == [] and [c for c in t.pg.evaluate(LETRAS_E_CAMPOS) if "#pd-secretaria-campo" not in c] == []


@pytest.mark.parametrize("quantas", ["as três linhas dele", "uma linha só"])
def test_continuar_mesmo_assim_mostra_que_valeu_volta_atras_e_o_pedido_abre(do_setor_de_compras, con, quantas):  # noqa: F811
    t, n = do_setor_de_compras, 1 if quantas == "uma linha só" else 2
    if n == 2:
        t.escrever(1, "papel", "500")
        t.pg.select_option("#u_1", "pacote")
        t.pg.click("h1")
        t.linha(1, "[data-a-vista] label").filter(has_text="OUTSOURCING").click()
        assert t.linha(1, "[data-outro-item]").inner_text() == visual.CONTINUAR_SEM_ESTE
    t.escrever(n, "starship", "10")
    t.pg.click("h1")
    botao = _nao_achada(t, n)
    botao.dblclick()                                                                     # o segundo clique de um clique duplo não desfaz o primeiro
    _aceita(t, n)
    assert t.linha(n, "[data-item] p").first.inner_text() == visual.NAO_ACHAMOS          # a frase de que o pedido segue com o texto aparece uma vez só
    t.falta()
    botao.click()
    _nao_achada(t, n)
    t.falta()
    botao.click()
    _aceita(t, n)
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [*([(26816, "papel")] if n == 2 else []), (None, "starship")]


def test_o_clique_enquanto_o_sistema_ainda_procura_ja_libera_o_pedido(do_setor_de_compras, con):  # noqa: F811
    t = do_setor_de_compras
    t.falha_da_escolha = "demora"
    t.escrever(1, "starship", "10")
    t.pg.click("h1")
    _nao_achada(t, 1)
    t.falta(PROCURANDO(1))
    t.linha(1, "[data-outro-item]").click()
    _aceita(t, 1)
    t.falta()
    t.linha(1, "[data-outro-item]").click()                                              # voltou atrás, e a linha espera de novo o que ainda não chegou
    t.falta(PROCURANDO(1))
    t.falta()                                                                            # o prazo do modelo passa, e a linha segue como as outras
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(None, "starship")]


@pytest.mark.parametrize("antes", ["escolhido", "em dúvida"])
def test_continuar_sem_este_item_volta_ao_que_a_linha_tinha(do_setor_de_compras, con, antes):  # noqa: F811
    t = do_setor_de_compras
    t.escrever(1, "papel", "500")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[data-a-vista]")).to_be_visible()
    if antes == "escolhido":
        t.linha(1, "[data-a-vista] label").filter(has_text="OUTSOURCING").click()
    botao = t.linha(1, "[data-outro-item]")
    assert botao.inner_text() == visual.CONTINUAR_SEM_ESTE
    botao.click()
    _aceita(t, 1)
    assert not t.linha(1, "input:checked").count()
    t.falta()
    botao.click()
    assert botao.inner_text() == visual.CONTINUAR_SEM_ESTE and not t.linha(1, "[data-segue-com-o-texto]").is_visible()
    if antes == "em dúvida":
        assert t.item(1).input_value() == ""
        t.falta(ESCOLHA(1))
        return
    assert t.item(1).input_value() == t.linha(1, "input:checked").input_value() == "servico:26816"
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(26816, "papel")]


def test_a_escolha_de_continuar_fica_quando_a_pagina_abre_de_novo_e_ainda_volta_atras(do_setor_de_compras):
    t = do_setor_de_compras
    for n, texto in ((1, "papel"), (2, "starship")):
        t.escrever(n, texto)
        t.pg.click("h1")
        t.linha(n, "[data-outro-item]").click()
        _aceita(t, n)
    playwright.expect(t.pg.locator(".ui-rascunho")).to_contain_text("O rascunho foi salvo às")
    t.pg.wait_for_timeout(900)
    t.continua_o_pedido()
    playwright.expect(t.linha(1, "[data-segue-com-o-texto]")).to_be_visible()
    playwright.expect(t.linha(2, "[data-segue-com-o-texto]")).to_be_visible()
    _aceita(t, 1), _aceita(t, 2)
    t.falta()
    t.linha(2, "[data-outro-item]").click()
    _nao_achada(t, 2)
    t.falta()
    t.linha(1, "[data-outro-item]").click()
    assert t.item(1).input_value() == "" and t.linha(1, "[data-outro-item]").inner_text() == visual.CONTINUAR_SEM_ESTE
    t.falta(ESCOLHA(1))


def test_voltar_atras_nao_traz_o_item_do_texto_de_antes(do_setor_de_compras, con):  # noqa: F811
    """Ela escolhia a caneta, mudava o texto para starship, continuava sem o item e voltava atrás, e o pedido abria com o número da caneta."""
    t = do_setor_de_compras
    con.execute("UPDATE item_do_catalogo_federal SET descricao = 'CANETA ESFEROGRAFICA' WHERE codigo = 26817")
    t.escrever(1, "caneta")
    t.pg.click("h1")
    playwright.expect(t.item(1)).to_have_value("servico:26817")
    t.escolher_na_lista(1, 0)
    t.escrever(1, "starship")
    t.pg.click("h1")
    playwright.expect(t.linha(1, "[data-sugestao-do-sistema]")).to_contain_text(visual.TEXTO_MUDOU)
    t.linha(1, "[data-outro-item]").click()
    _aceita(t, 1)
    t.linha(1, "[data-outro-item]").click()
    assert t.item(1).input_value() == ""
    t.falta(ESCOLHA(1))
    t.linha(1, "[data-outro-item]").click()
    t.falta()
    t.pg.click(ABRIR)
    _abriu(t)
    assert _gravados(con) == [(None, "starship")]
