"""Quando os preços ficam prontos, a página da compra atualiza os quadros dela e deixa como está o quadro em que a pessoa mexe, num navegador de verdade e sem janela (31/12/2026).

O caso: a lista das três compras de modelo sumia, ou nunca aparecia, porque a página trocava o quadro em que ela ia entrar (trocaOQueMudou, em contato/tela_estatica/compra.js).
Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador do Playwright. O motor é escolhido por CONTATO_TESTE_NAVEGADOR.
O que acontece: o teste segura a lista e os preços, e solta cada um na ordem que quer provar. No Safari o botão e a opção clicados não ficam com o cursor, e por isso o cursor sai do campo antes dos preços.
Saída: o que a pessoa marcou ou escreveu continua lá, vale no envio, e os outros quadros são os novos.
Sem o Playwright ou sem o navegador instalado, o arquivo é pulado."""
from __future__ import annotations

import re
import threading

import pytest

from contato import modelo_em_tres, orcamento_da_prefeitura
from tests import test_compra_em_andamento as caminho
from tests.site_da_compra_apoio import CHAVE
from tests.test_cliques_da_compra_no_navegador import Quem
from tests.test_compra_no_navegador import _preenche_quem_pede, site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")
MARCADA, HISTORICO = "[name=modelo_da_compra]:checked", '[aria-labelledby="h-hist"]'
# os quadros que a página da compra troca sozinha. As etapas e os documentos foram para a lista Compras (Ramon, 02/01/2027, ponto 74.2), e antes do estudo a forma fica dentro do primeiro
QUADROS = ("#responder", "#forma", '[aria-labelledby="h-itens"]', HISTORICO, "nav.etapas", ".fita")


class Espera:
    """A lista e os preços, cada um preso até o teste soltar."""

    def __init__(self, site, monkeypatch):  # noqa: F811
        monkeypatch.setattr(caminho, "certo", lambda op, **campos: site.chamar(op, campos))
        self.site, self.lista, self.precos, self.pediu = site, threading.Event(), threading.Event(), threading.Event()
        self.ids = {n: site.chamar("acesso.entrar", {"email": f"{n}@teste.invalid", "chave": CHAVE})["usuario"]["id"] for n in ("saude", "central")}
        buscar = site.fonte.tres_compras

        def tres(*a, **q):
            self.pediu.set()
            self.lista.wait(40)
            return buscar(*a, **q)

        def preparar(*_):
            self.precos.wait(40)
            return {"prontos": 1, "faltam": 0}
        site.fonte.tres_compras, site.fonte.preparar_precos = tres, preparar

    def abre(self, navegador, quem, compra, largura):  # noqa: F811
        p = Quem(navegador, self.site, quem, largura, [])
        p.pg.goto(f"{self.site.raiz}/compra?processo={compra}")
        return p

    def confirma(self, compra):
        """A página do pedido já passou, com campo vazio e sem compra de modelo. Antes disso a página da compra só diz para completar o pedido."""
        assert self.site.chamar("complemento.confirmar", {"usuario_id": self.ids["saude"], "processo_id": compra, "motivo": {"motivo": "As cadeiras do posto quebraram.", "data": "2099-12-31"}, "entrega": {},
                                                          "variacoes": [], "plano": {}, "dotacao": {"codigos": []}, "seguir": True})["feito"] is True
        return compra

    def pedido(self):
        return self.site.chamar("pedido.abrir", {"usuario_id": self.ids["saude"], "secretaria": "saude", "itens": [
            {"tipo": None, "codigo": None, "quantidade": "20000", "texto": "papel sulfite a4 branco", "unidade": "resma"}]})["id"]

    def chegam_os_precos(self, p, ficam=("#responder",)):
        """Solta os preços e espera a página trocar os quadros. Os que estão em uso ficam, e todos os outros são trocados."""
        na_pagina = [q for q in QUADROS if p.pg.locator(q).count()]
        assert {*QUADROS} - {*na_pagina} <= {"#forma"}
        for quadro in na_pagina:
            p.pg.locator(quadro).evaluate("q => q.setAttribute('data-de-antes', '')")
        self.precos.set()
        p.pg.locator(f"{HISTORICO}:not([data-de-antes])").wait_for()
        assert [q for q in na_pagina if p.pg.locator(q).get_attribute("data-de-antes") is not None] == list(ficam)


@pytest.fixture
def espera(site, monkeypatch):  # noqa: F811
    e = Espera(site, monkeypatch)
    yield e
    e.lista.set()
    e.precos.set()


def _larga_o_campo(p):
    """O cursor sai do campo, como no Safari depois de um clique."""
    p.pg.evaluate("document.activeElement.blur()")


def _na_pagina_do_pedido(e, navegador, largura, compra):  # noqa: F811
    """A página do pedido com tudo preenchido, menos a compra que serve de modelo, que a lista das três ainda não trouxe."""
    orcamento_da_prefeitura.carregar(e.site.con())
    e.site.con().commit()
    p = Quem(navegador, e.site, "saude", largura, [])
    p.pg.goto(f"{e.site.raiz}/completar?processo={compra}")
    p.pg.locator("label[for=aconteceu-1]").click()
    p.pg.fill("#endereco", "Rua Dois, 225, Centro")
    _preenche_quem_pede(p, central=False)
    p.pg.locator("[name=dotacao][value^='1']:checked").wait_for(state="attached")
    p.pg.check("[name=plano][value=sim]")
    return p


def _o_modelo_gravado(e, compra):
    return e.site.chamar("compra.ler", {"usuario_id": e.ids["saude"], "processo_id": compra})["modelo"]["origem"]


@pytest.mark.parametrize("largura", [390, 1280])
def test_na_pagina_do_pedido_a_lista_das_tres_aparece_para_quem_sai_e_volta(navegador, site, espera, largura):  # noqa: F811
    """A lista mora no último campo da página do pedido (Ramon, 02/01/2027, ponto 71.8). Quem sai antes de ela chegar lê na página da compra que falta completar o pedido, e a encontra na volta."""
    compra = espera.pedido()
    p = _na_pagina_do_pedido(espera, navegador, largura, compra)
    lugar = p.pg.locator("form[data-completar] [data-as-tres]")
    lugar.get_by_text(modelo_em_tres.PROCURANDO).wait_for()
    p.pg.locator(".fita a.nome").click()
    p.pg.wait_for_url(re.compile(rf"/compra\?processo={compra}"))
    assert "Falta completar o pedido." in p.pg.inner_text("#responder") and not p.pg.locator("[data-as-tres]").count()
    espera.chegam_os_precos(p, ficam=())
    p.clica("Continuar", dentro="#responder", espera=rf"/completar\?processo={compra}")
    lugar.get_by_text(modelo_em_tres.PROCURANDO).wait_for()
    espera.lista.set()
    p.pg.locator(MARCADA).wait_for(state="attached")
    assert p.pg.locator(MARCADA).get_attribute("value") != modelo_em_tres.SEM
    p.clica("Avançar para a próxima etapa", espera=rf"/compra\?processo={compra}")          # o que ela tinha preenchido voltou, e nenhum campo é perguntado
    assert _o_modelo_gravado(espera, compra) == "contagem" and p.defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_quem_avanca_antes_da_lista_segue_sem_modelo_e_ainda_escolhe_quando_ela_chega(navegador, site, espera, largura):  # noqa: F811
    """A tela pergunta uma vez se a pessoa segue sem modelo. Com o sim, as três ficam na página da compra, e os preços que chegam não tiram a lista de lá."""
    compra = espera.pedido()
    p = _na_pagina_do_pedido(espera, navegador, largura, compra)
    p.pg.get_by_role("button", name="Avançar para a próxima etapa").click()
    p.pg.get_by_text("Nenhuma compra foi escolhida como modelo. Deseja seguir sem modelo?").wait_for()
    p.pg.get_by_role("button", name="Sim, seguir").click()
    p.pg.wait_for_url(re.compile(rf"/compra\?processo={compra}"))
    assert _o_modelo_gravado(espera, compra) == modelo_em_tres.SEM
    lugar = p.pg.locator("#modelo-da-compra [data-as-tres]")
    lugar.get_by_text(modelo_em_tres.PROCURANDO).wait_for()
    espera.chegam_os_precos(p, ficam=())
    espera.lista.set()
    p.pg.locator(f"#modelo-da-compra {MARCADA}").wait_for(state="attached")
    assert p.pg.locator(MARCADA).get_attribute("value") == modelo_em_tres.SEM
    lugar.locator("label[for=modelo-1]").click()
    p.clica("Usar a compra marcada como modelo", espera=rf"/compra\?processo={compra}")
    assert _o_modelo_gravado(espera, compra) == "contagem" and p.defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("caso", ["a_lista_por_ultimo", "ia_atrasada", "escolha_ja_feita", "precos_no_meio"])
def test_a_lista_das_tres_aparece_e_fica_quando_os_precos_chegam(navegador, site, espera, monkeypatch, caso, largura):  # noqa: F811
    """A página da compra pergunta pelo modelo quando o pedido passou sem nenhum gravado."""
    compra = espera.confirma(espera.pedido())
    if caso == "ia_atrasada":          # a primeira busca passa do prazo, e a página pede de novo
        monkeypatch.setattr(modelo_em_tres, "PRAZO_S", 1.5)
    p = espera.abre(navegador, "saude", compra, largura)
    lugar, marcada = p.pg.locator("#responder [data-as-tres]"), p.pg.locator(MARCADA)
    lugar.get_by_text(modelo_em_tres.PROCURANDO).wait_for()
    if caso == "ia_atrasada":
        with p.pg.expect_response(lambda r: r.request.method == "POST" and "as_tres" in (r.request.post_data or "") and r.status != 200):
            pass
    if caso in ("escolha_ja_feita", "precos_no_meio"):          # a lista chega antes dos preços
        espera.lista.set()
        marcada.wait_for(state="attached")
        if caso == "escolha_ja_feita":
            p.pg.locator("#responder label", has_text="Seguir sem modelo").click()
            _larga_o_campo(p)
        antes = marcada.get_attribute("value")
        assert (antes == modelo_em_tres.SEM) is (caso == "escolha_ja_feita")
        espera.chegam_os_precos(p)
        assert marcada.get_attribute("value") == antes
    else:
        espera.chegam_os_precos(p)
        espera.lista.set()
        marcada.wait_for(state="attached")
    valor = marcada.get_attribute("value")
    p.clica("Continuar", dentro="#responder", espera=rf"/compra\?processo={compra}")          # Continuar grava a marcada, e a página pede a forma da compra antes do estudo
    p.pg.locator("#responder", has_text="Antes de escrever o estudo técnico, confirme").wait_for()
    assert _o_modelo_gravado(espera, compra) == ("sem_modelo" if valor == modelo_em_tres.SEM else "contagem") and p.defeitos == []


def _para_aprovar(e):
    """O estudo enviado, à espera da resposta do setor de compras."""
    compra = caminho.abrir(e.ids["saude"])
    caminho.escolher(e.ids["saude"], compra)
    caminho.escrever(e.ids["saude"], compra, "estudo_tecnico")
    assert caminho.andar(e.ids["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    return compra


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_motivo_da_devolucao_fica_quando_os_precos_chegam(navegador, site, espera, largura):  # noqa: F811
    compra, motivo = _para_aprovar(espera), "Falta dizer quantas cadeiras cada unidade recebe."
    p = espera.abre(navegador, "central", compra, largura)
    p.pg.locator("#responder [data-abre=devolver]").click()
    p.pg.fill("#motivo", motivo)
    _larga_o_campo(p)
    espera.chegam_os_precos(p)
    assert p.pg.input_value("#motivo") == motivo and p.pg.locator("#devolver").is_visible()
    p.clica("Devolver à secretaria", dentro="#devolver", espera=r"/compra\?processo=")
    assert motivo in p.pg.inner_text(HISTORICO) and p.defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_responsavel_da_etapa_fica_quando_os_precos_chegam(navegador, site, espera, largura):  # noqa: F811
    """O painel das etapas mora na lista Compras. O nome que a pessoa escreve nele continua lá com a compra aberta em outra página e os preços chegando, e Salvar grava sem sair da lista."""
    compra = espera.confirma(espera.pedido())
    p = Quem(navegador, site, "saude", largura, [])
    p.pg.goto(site.raiz + "/compras")
    p.pg.locator(f"#compra-{compra}").get_by_role("link", name="Etapas, responsável e prazo", exact=True).click()
    etapa, campo = p.pg.locator(f"#etapa-{compra}-estudo-tecnico"), f"#resp-{compra}-estudo-tecnico"
    etapa.locator("[data-abre]").click()
    p.pg.fill(campo, "Rui Prado")
    _larga_o_campo(p)
    espera.chegam_os_precos(espera.abre(navegador, "saude", compra, largura))
    assert p.pg.input_value(campo) == "Rui Prado" and p.pg.locator(f"#campos-{compra}-estudo-tecnico").is_visible()
    etapa.get_by_role("button", name="Salvar", exact=True).click()
    etapa.locator(".resp", has_text="Rui Prado").wait_for()
    assert "/compras" in p.pg.url and not p.pg.locator(f"#campos-{compra}-estudo-tecnico").is_visible() and p.defeitos == []


def test_o_porque_de_seguir_sem_estudo_fica_quando_os_precos_chegam(navegador, site, espera):  # noqa: F811
    """A justificativa que a secretaria escreve não tem botão de abrir: o que conta é o texto diferente do que veio do servidor."""
    compra = caminho.abrir(espera.ids["saude"], forma="dispensa_por_valor")
    caminho.escolher(espera.ids["saude"], espera.confirma(compra))
    p = espera.abre(navegador, "saude", compra, 390)
    p.pg.fill("#porque", "É a mesma cadeira que a unidade já usa.")
    _larga_o_campo(p)
    espera.chegam_os_precos(p)
    assert p.pg.input_value("#porque") == "É a mesma cadeira que a unidade já usa." and p.defeitos == []


def test_o_formulario_aberto_e_ainda_vazio_nao_fecha_quando_os_precos_chegam(navegador, site, espera):  # noqa: F811
    p = espera.abre(navegador, "central", _para_aprovar(espera), 390)
    abertos = ("devolver", "campos-forma")
    for abre in abertos:
        p.pg.locator(f"[data-abre={abre}]").click()
    _larga_o_campo(p)
    espera.chegam_os_precos(p, ficam=("#responder", "#forma"))
    assert all(p.pg.locator(f"#{abre}").is_visible() for abre in abertos) and p.defeitos == []


def test_o_clique_em_aprovar_nao_se_perde_quando_os_precos_chegam(navegador, site, espera):  # noqa: F811
    """O quadro trocado entre apertar e soltar o botão perdia o clique."""
    p = espera.abre(navegador, "central", _para_aprovar(espera), 1280)
    p.pg.locator("#responder").get_by_role("button", name="Aprovar", exact=True).hover()
    p.pg.mouse.down()
    espera.chegam_os_precos(p)
    with p.pg.expect_navigation():
        p.pg.mouse.up()
    p.pg.get_by_text("Aprovado.").first.wait_for()
    assert p.defeitos == []


def test_o_quadro_que_ninguem_usa_e_trocado_mesmo_com_formulario_fechado(navegador, site, espera):  # noqa: F811
    """Quem abriu e cancelou não está mexendo em nada, e o quadro volta a ser atualizado."""
    p = espera.abre(navegador, "central", _para_aprovar(espera), 1280)
    for abre, campo, fecha in (("devolver", "#motivo", "#devolver [data-fecha]"), ("campos-forma", "#motivo-da-forma", "#campos-forma [data-fecha]")):
        p.pg.locator(f"[data-abre={abre}]").click()
        if abre == "campos-forma":
            p.pg.locator("label[for=forma-fornecedor_unico]").click()          # o motivo só aparece nas formas que o pedem
        p.pg.fill(campo, "Texto que a pessoa desistiu de mandar.")
        p.pg.locator(fecha).click()
    _larga_o_campo(p)
    espera.chegam_os_precos(p, ficam=())
    assert p.defeitos == []
