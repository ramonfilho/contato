"""As compras parecidas chegando na busca do alto, num navegador de verdade: enquanto espera, quando chega, quando não há nenhuma e quando o modelo está fora do ar.

Entrada: a página da busca aberta com um texto. O que acontece: o teste segura, solta ou derruba cada uma das duas partes (Contagem e outros órgãos) e adianta o relógio da página.
Saída: o que a pessoa lê em cada momento. O servidor destas listas tem o teste dele em tests/test_parecidas_na_busca.py. Sem o Playwright, tudo aqui é pulado."""
from __future__ import annotations

import pytest

from contato import nuvem
from contato import parecidas_na_busca as peca
from contato import tela_compras_parecidas as parecidas
from tests.test_compras_para_escolher import _de_fora, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures da página
from tests.test_espera_no_navegador import RAIZ, navegador, pagina  # noqa: F401 - o navegador e a página que segura e solta pedidos
from tests.test_tela_do_piloto import BASE

IGUAL, PARECIDA = peca.DA_RELACAO["igual"][2], peca.DA_RELACAO["parecida"][2]


class Busca:
    """A página da busca. `regras` diz o que fazer com cada parte: "responde", "segura" ou "cai"."""

    def __init__(self, pagina, site):  # noqa: F811
        self.p, self.pg, self.site, self.pedidas, self.regras = pagina, pagina.pg, site, [], {"contagem": "responde", "fora": "responde"}
        site.ligar_a_busca_de_fora()
        pagina.outras["na_busca"] = self._regra

    def _regra(self, campos):
        self.pedidas.append(campos["parte"])
        return self.regras[campos["parte"]]

    def abre(self, texto="café"):
        self.pg.goto(f"{RAIZ}{BASE}/busca?q={texto}")
        return self

    def parte(self, titulo):
        return self.pg.locator(".parecidas-da-busca", has=self.pg.get_by_role("heading", name=titulo, exact=True))

    def lida(self, titulo):
        """O que se lê na parte, sem o título dela."""
        return self.parte(titulo).inner_text().split("\n", 1)[1].strip()

    def solta(self):
        for rota in self.p.presas:
            self.p.entregar(rota)
        self.p.presas.clear()

    def etiquetas(self, titulo):
        return [c.locator(".br-tag").inner_text().strip() if c.locator(".br-tag").count() else "" for c in self.parte(titulo).locator("li.resultado").all()]


@pytest.fixture
def busca(pagina, site):  # noqa: F811
    return Busca(pagina, site)


def test_enquanto_espera_a_pagina_ja_se_le_e_cada_parte_diz_que_esta_procurando(busca):
    busca.regras = {"contagem": "segura", "fora": "segura"}
    busca.abre()
    assert busca.pg.get_by_role("heading", name="Compras publicadas").is_visible() and busca.pg.locator("main ul.resultados li").count() >= 1      # o resto não esperou por elas
    for titulo, frases in (("Em Contagem", parecidas.FRASES_DA_ESPERA), ("Em outros órgãos", parecidas.FRASES_DA_ESPERA_DE_FORA)):
        assert busca.lida(titulo) == frases[0][1] and busca.parte(titulo).get_attribute("aria-busy") == "true"      # só a frase da espera: nem botão, nem aviso
    busca.p.passar(6)
    assert busca.lida("Em Contagem") == parecidas.FRASES_DA_ESPERA[1][1] and busca.pedidas == ["contagem"]      # a frase muda, nada se pede duas vezes, e os outros órgãos esperam Contagem


def test_cada_parte_entra_quando_chega_e_diz_qual_e_a_mesma_coisa(busca, compras):  # noqa: F811
    busca.regras["fora"] = "segura"
    busca.site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": _de_fora((1, "igual", None, {"escolhida_pelo_juiz": True}), (2, "parecida", None, {}))}}
    busca.abre("leite")                          # só uma de Contagem tem a palavra, e os outros órgãos completam
    busca.parte("Em Contagem").locator("li.resultado").first.wait_for()
    assert "Aquisição de café com leite em pó" in busca.parte("Em Contagem").locator("li.resultado", has_text=IGUAL).inner_text()
    assert busca.etiquetas("Em Contagem").count(IGUAL) == 1 and busca.parte("Em outros órgãos").locator(".espera").is_visible()      # os outros órgãos seguem esperando
    busca.solta()
    busca.parte("Em outros órgãos").locator("li.resultado").first.wait_for()
    assert busca.etiquetas("Em outros órgãos") == [IGUAL, PARECIDA]
    assert busca.pg.locator("form[data-parecidas]").count() == 0 and busca.pg.locator("main .espera:visible").count() == 0 and busca.pg.locator("main button:visible", has_text="Procurar").count() == 0
    assert all(e.startswith("https://") for e in busca.parte("Em Contagem").locator("a.titulo").evaluate_all("l => l.map(a => a.href)"))


def test_quando_nao_ha_nenhuma_a_parte_diz_isso_e_a_espera_acaba(busca, compras):  # noqa: F811
    busca.site.resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": []}}
    busca.site.fonte.tres_compras = lambda *a, **k: {"compras": [], "sugerida": None, "modelo_disse": "nenhuma", "medida": {}}      # no banco com alguma compra, sempre vêm as mais próximas
    busca.abre("bicicleta")
    busca.parte("Em outros órgãos").locator("p", has_text=peca.NENHUMA["fora"]).wait_for()
    busca.parte("Em Contagem").locator("p", has_text=peca.NENHUMA["contagem"]).wait_for()
    assert busca.lida("Em outros órgãos") == peca.NENHUMA["fora"] and busca.lida("Em Contagem") == peca.NENHUMA["contagem"]


def test_quando_o_modelo_nao_acha_igual_nem_parecida_as_mais_proximas_vem_com_o_aviso(busca, compras):  # noqa: F811
    busca.site.resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": _de_fora((1, "outra", None, {}))}}
    busca.site.juiz(None)
    busca.abre()
    for titulo in ("Em Contagem", "Em outros órgãos"):
        busca.parte(titulo).locator("li.resultado").first.wait_for()
        assert busca.lida(titulo).startswith(peca.SO_PROXIMAS) and set(busca.etiquetas(titulo)) == {""}


def test_com_o_modelo_fora_do_ar_as_compras_chegam_sem_etiqueta(busca, compras):  # noqa: F811
    busca.site.resposta = {"ok": True, "resultado": {"situacao": "juiz_falhou", "motivo": "fora do ar", "compras": [], "primeiras_da_busca": _de_fora((1, None, None, {}), (2, None, None, {}))}}
    busca.abre("leite")
    busca.parte("Em outros órgãos").locator("li.resultado").first.wait_for()
    assert busca.etiquetas("Em outros órgãos") == [""] * 2
    busca.site.juiz("falha")                     # em Contagem saem as 3 mais perto (31/12/2026), e com 3 a página não procura em outros órgãos
    busca.pedidas.clear()
    busca.abre("leite em pó")
    busca.parte("Em Contagem").locator("li.resultado").first.wait_for()
    assert busca.etiquetas("Em Contagem") == [""] * 3 and "fora" not in busca.pedidas


def test_com_a_busca_fora_do_ar_ela_e_refeita_por_20_segundos_e_o_botao_procura_de_novo(busca, compras):  # noqa: F811
    certa, busca.site.resposta = busca.site.resposta, nuvem.NuvemErro("fora do ar")
    busca.regras["contagem"] = "cai"
    busca.abre("leite")
    busca.p.passar(8)
    assert busca.pedidas.count("contagem") >= 3 and "fora" not in busca.pedidas and busca.parte("Em Contagem").locator(".espera").is_visible()      # refeita sem a pessoa pedir
    busca.p.passar(14)
    assert busca.lida("Em Contagem").split("\n")[0] == peca.AINDA_NAO
    busca.p.passar(22)                           # sem Contagem, os outros órgãos procuram assim mesmo, com os 20 segundos deles
    for titulo in ("Em Contagem", "Em outros órgãos"):
        assert busca.lida(titulo).split("\n")[0] == peca.AINDA_NAO and not busca.parte(titulo).locator(".espera").is_visible()
        assert busca.parte(titulo).get_attribute("aria-busy") is None and busca.parte(titulo).get_by_role("button", name="Procurar de novo").is_visible()
    paradas = len(busca.pedidas)
    busca.p.passar(6)
    assert len(busca.pedidas) == paradas                                                                     # depois do aviso, só o botão procura
    busca.site.resposta, busca.regras["contagem"] = certa, "responde"
    busca.parte("Em Contagem").get_by_role("button", name="Procurar de novo").click()      # e os outros órgãos vêm atrás dela
    for titulo in ("Em Contagem", "Em outros órgãos"):
        busca.parte(titulo).locator("li.resultado").first.wait_for()
    assert busca.pg.locator("form[data-parecidas]").count() == 0


@pytest.mark.parametrize("resto", ["traz", "nenhuma", "cai"])
def test_a_primeira_parte_sem_compra_nao_diz_que_nao_ha_e_o_resto_entra_inteiro(busca, compras, resto):  # noqa: F811
    """Até 31/12/2026 a página dizia que não havia nenhuma enquanto ainda procurava, e jogava fora as compras que chegavam depois."""
    fonte, busca.site.resposta = busca.site.fonte, {"ok": True, "resultado": {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": []}}
    de_verdade, pedidos = fonte.tres_compras, []

    def tres_compras(*a, **k):
        pedidos.append(k)
        vazia = {"compras": [], "relacoes": {}, "sugerida": None, "modelo_disse": "nenhuma", "medida": {}}
        if k.get("em_partes"):
            return {**vazia, "falta_completar": True}
        return de_verdade(*a, **k) if resto == "traz" else vazia
    fonte.tres_compras = tres_compras
    regra = busca.p.outras["na_busca"]
    busca.p.outras["na_busca"] = lambda campos: "segura" if campos.get("resto") == "1" and campos["parte"] == "contagem" else regra(campos)
    busca.abre("leite")
    parte = busca.parte("Em Contagem")
    parte.locator("p", has_text=parecidas.PROCURANDO_OUTRO_NOME).wait_for()
    assert busca.lida("Em Contagem") == parecidas.PROCURANDO_OUTRO_NOME                       # nem "nenhuma", nem duas frases
    if resto == "cai":
        busca.p.outras["na_busca"] = lambda campos: "cai" if campos.get("resto") == "1" else regra(campos)
        for rota in busca.p.presas:
            rota.abort()
        busca.p.presas.clear()
        for _ in range(12):
            busca.p.passar(4)
        parte.locator("p", has_text=peca.AINDA_NAO).wait_for()
        assert busca.lida("Em Contagem") == peca.AINDA_NAO
        return
    busca.solta()
    if resto == "traz":
        parte.locator("li.resultado").first.wait_for()
        assert "Aquisição de café com leite em pó" in parte.inner_text()
    else:
        parte.locator("p", has_text=peca.NENHUMA["contagem"]).wait_for()
    assert parte.count() == 1 and parte.locator(".espera").count() == 0 and [bool(k.get("em_partes")) for k in pedidos] == [True, False]
