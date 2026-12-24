"""O Novo pedido num navegador de verdade, sem janela: cada linha é consultada sozinha enquanto a pessoa escreve a seguinte (24/12/2026).

Entrada: a tela sobre o banco de teste e o Chromium do Playwright. Nada sai para a rede: cada pedido do navegador é respondido aqui, pela própria tela.
O que acontece: o teste segura ou derruba a consulta de uma linha, e lê o que a página mostra e o que ficou gravado.
Saída: a linha lenta não segura as outras, no máximo CONSULTAS_JUNTAS_DO_PEDIDO saem juntas, e nenhum pedido abre com item que a pessoa não viu.
Sem o Playwright ou sem o Chromium instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

from urllib.parse import parse_qs

import pytest

from contato import tela_visual as visual
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do Chromium
from tests.test_telas_sem_corte_no_navegador import Telas, con  # noqa: F401 - as fixtures das telas

playwright = pytest.importorskip("playwright.sync_api")


class Pedido(Telas):
    """`regra(q)` diz o que fazer com a consulta de cada linha: "responde", "segura" (fica em `presas`) ou "cai" (503)."""

    def __init__(self, navegador, con):  # noqa: F811
        super().__init__(navegador, con, "saude", (1366, 768))
        self.regra, self.presas, self.consultas, self.juntas, self.mais_juntas, self.erros = lambda q: "responde", [], [], 0, 0, []
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)))
        self.abrir("/pedido")

    def _responder(self, rota):
        campos = {k: v[0] for k, v in parse_qs(rota.request.post_data or "").items()}
        if campos.get("acao") != "linha":
            if campos and rota.request.method == "POST":
                self.enviado = campos
            return super()._responder(rota)
        self.consultas.append(campos["q"])
        self.juntas += 1
        self.mais_juntas = max(self.mais_juntas, self.juntas)
        destino = self.regra(campos["q"])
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

    def escrever(self, n, texto, quantidade="2"):
        self.pg.fill(f"#t_{n}", texto)
        self.pg.fill(f"#n_{n}", quantidade)

    def item(self, n):
        return self.pg.locator(f"select#i_{n}")


@pytest.fixture
def tela_do_pedido(navegador, con):  # noqa: F811
    t = Pedido(navegador, con)
    yield t
    assert t.erros == []


def _gravados(con):  # noqa: F811
    return [(l["codigo"], l["texto"]) for l in con.execute("SELECT codigo, texto FROM item_do_pedido ORDER BY id").fetchall()]


def test_a_linha_lenta_nao_segura_as_outras_e_cada_uma_e_consultada_uma_vez(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.regra = lambda q: "segura" if "lenta" in q else "responde"
    for n, texto in enumerate(("bola lenta", "bola futsal", "bola de futsal azul", "bola 4"), 1):
        t.escrever(n, texto)
    for n in (2, 3, 4):
        playwright.expect(t.item(n)).to_have_value("material:1")
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_have_text(visual.ESPERA_DA_LINHA)
    t.soltar()
    playwright.expect(t.item(1)).to_have_value("material:1")
    assert sorted(t.consultas) == ["bola 4", "bola de futsal azul", "bola futsal", "bola lenta"]
    t.pg.click("button.primary[value=abrir]")                                                  # quatro linhas com o mesmo código
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [c for c, _ in _gravados(con)] == [1] * 4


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
        playwright.expect(t.item(n)).to_be_visible()
    assert t.mais_juntas == 2


def test_abrir_antes_de_a_ultima_linha_responder_espera_mostra_o_item_e_nao_grava(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.escrever(1, "bola futsal")
    t.regra = lambda q: "segura"
    t.pg.fill("#n_2", "3")
    t.pg.fill("#t_2", "filtro desidratador")
    t.pg.click("button.primary[value=abrir]")                                                  # o clique tira o foco do campo, e a consulta acabou de sair
    estado = t.pg.locator("[data-estado]")
    playwright.expect(estado).to_have_text(visual.ESPERA_DO_PEDIDO)
    t.soltar()
    playwright.expect(t.item(2)).to_have_value("material:2")
    playwright.expect(estado).to_have_text(visual.CONFIRA_O_PEDIDO)
    assert _gravados(con) == []
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(1, "bola futsal"), (2, "filtro desidratador")]


def test_a_linha_que_falha_e_refeita_e_o_servidor_mostra_o_item_dela_antes_de_gravar(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.regra = lambda q: "cai" if "filtro" in q else "responde"
    t.escrever(1, "filtro desidratador")
    t.escrever(2, "bola futsal")
    playwright.expect(t.item(2)).to_be_visible()
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_have_text(visual.LINHA_SEM_RESPOSTA, timeout=8000)
    assert t.consultas.count("filtro desidratador") == 3
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.get_by_text("Uma das linhas mudou de item, e nada foi gravado ainda.")).to_be_visible()
    playwright.expect(t.item(1)).to_have_value("material:2")
    assert _gravados(con) == [] and t.pg.locator(".br-message.danger").count() == 0
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert _gravados(con) == [(2, "filtro desidratador"), (1, "bola futsal")]


def test_o_texto_mudado_no_meio_da_consulta_vale_o_ultimo_e_a_troca_consulta_so_a_linha(tela_do_pedido):
    t = tela_do_pedido
    t.regra = lambda q: "segura" if q == "bola futsal" else "responde"
    t.escrever(1, "bola futsal")
    t.pg.fill("#t_1", "filtro desidratador")
    t.pg.press("#t_1", "Tab")
    t.soltar()
    playwright.expect(t.item(1)).to_have_value("material:2")
    t.pg.fill("#b_1", "bola 4")
    t.pg.press("#b_1", "Tab")
    playwright.expect(t.item(1)).to_have_value("material:1")
    assert t.consultas == ["bola futsal", "filtro desidratador", "bola 4"]
    t.pg.fill("#b_1", "")
    t.pg.fill("#t_1", "")
    t.pg.press("#t_1", "Tab")
    playwright.expect(t.pg.locator("tr[data-linha='1'] [data-item]")).to_have_text("")


def test_enter_passa_ao_campo_seguinte_e_nunca_abre_o_pedido(tela_do_pedido, con):  # noqa: F811
    t = tela_do_pedido
    t.pg.fill("#t_1", "bola futsal")
    t.pg.press("#t_1", "Enter")
    assert t.pg.evaluate("document.activeElement.id") == "n_1"
    t.pg.fill("#n_1", "2")
    playwright.expect(t.item(1)).to_be_visible()
    t.pg.press("#n_1", "Enter")
    t.pg.press("#b_1", "Enter")
    assert t.pg.evaluate("document.activeElement.id") == "t_2" and _gravados(con) == [] and not hasattr(t, "enviado")


@pytest.mark.parametrize("quantas", [16, 50])
def test_com_o_teto_maior_todas_as_linhas_sao_consultadas_e_gravadas(navegador, con, monkeypatch, quantas):  # noqa: F811
    monkeypatch.setattr(visual, "LINHAS_DO_PEDIDO", quantas)
    t = Pedido(navegador, con)
    for n in range(1, quantas + 1):
        t.escrever(n, f"bola futsal {n}")
    for n in range(1, quantas + 1):
        playwright.expect(t.item(n)).to_be_visible()
    assert (len(t.consultas), t.cortes()) == (quantas, []) and t.mais_juntas <= 2
    t.pg.click("button.primary[value=abrir]")
    playwright.expect(t.pg.locator("text=vai para")).to_be_visible()
    assert [texto for _, texto in _gravados(con)] == [f"bola futsal {n}" for n in range(1, quantas + 1)] and t.erros == []
