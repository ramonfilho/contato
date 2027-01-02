"""Quando os preços ficam prontos, a página da compra atualiza os quadros dela e deixa como está o quadro em que a pessoa mexe, num navegador de verdade e sem janela (31/12/2026).

O caso: a lista das três compras de modelo sumia, ou nunca aparecia, porque a página trocava o quadro em que ela ia entrar (trocaOQueMudou, em contato/tela_estatica/compra.js).
Entrada: o site de teste (tests/site_da_compra_apoio.py) e o navegador do Playwright. O motor é escolhido por CONTATO_TESTE_NAVEGADOR.
O que acontece: o teste segura a lista e os preços, e solta cada um na ordem que quer provar. No Safari o botão e a opção clicados não ficam com o cursor, e por isso o cursor sai do campo antes dos preços.
Saída: o que a pessoa marcou ou escreveu continua lá, vale no envio, e os outros quadros são os novos.
Sem o Playwright ou sem o navegador instalado, o arquivo é pulado."""
from __future__ import annotations

import threading

import pytest

from contato import modelo_em_tres, onde_parou
from tests import test_compra_em_andamento as caminho
from tests import test_forma_da_compra as confirmacao
from tests.site_da_compra_apoio import CHAVE
from tests.test_cliques_da_compra_no_navegador import Quem
from tests.test_compra_no_navegador import site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")
ETAPAS, MARCADA = '[aria-labelledby="h-etapas"]', "[name=modelo_da_compra]:checked"
QUADROS = ("#responder", "#forma", ETAPAS, '[aria-labelledby="h-docs"]', '[aria-labelledby="h-itens"]', '[aria-labelledby="h-hist"]')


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
        """O Complete o pedido confirmado, sem o qual a página da compra só diz para conferir o pedido."""
        confirmacao.CON["banco"] = self.site.con()
        confirmacao.confirma_o_motivo(self.ids["saude"], compra)
        self.site.con().commit()
        return compra

    def pedido(self):
        return self.site.chamar("pedido.abrir", {"usuario_id": self.ids["saude"], "secretaria": "saude", "itens": [
            {"tipo": None, "codigo": None, "quantidade": "20000", "texto": "papel sulfite a4 branco", "unidade": "resma"}]})["id"]

    def chegam_os_precos(self, p, ficam=("#responder",)):
        """Solta os preços e espera a página trocar os quadros. Os que estão em uso ficam, e todos os outros são trocados."""
        for quadro in QUADROS:
            p.pg.locator(quadro).evaluate("q => q.setAttribute('data-de-antes', '')")
        self.precos.set()
        p.pg.locator(f"{QUADROS[3]}:not([data-de-antes])").wait_for()
        assert [q for q in QUADROS if p.pg.locator(q).get_attribute("data-de-antes") is not None] == list(ficam)


@pytest.fixture
def espera(site, monkeypatch):  # noqa: F811
    e = Espera(site, monkeypatch)
    yield e
    e.lista.set()
    e.precos.set()


def _larga_o_campo(p):
    """O cursor sai do campo, como no Safari depois de um clique."""
    p.pg.evaluate("document.activeElement.blur()")


def _no_complete_o_pedido(e, navegador, largura, compra):  # noqa: F811
    p = Quem(navegador, e.site, "saude", largura, [])
    p.pg.goto(f"{e.site.raiz}/completar?processo={compra}")
    if not p.pg.input_value("#endereco"):
        p.pg.fill("#endereco", "Rua Dois, 225, Centro")
    if not p.pg.locator("[name=dotacao][value^='1']:checked").count():
        p.pg.check("[name=dotacao][value=registro]")          # sem a lei do orçamento neste banco, não há verba sugerida
    p.pg.check("[name=plano][value=sim]")
    return p


def _segue_com(e, p, compra, valor):
    """Continuar leva ao passo seguinte, e o banco guarda a compra marcada."""
    p.clica("Continuar", dentro="#responder", espera=r"/documento\?processo=")
    assert e.site.chamar("compra.ler", {"usuario_id": e.ids["saude"], "processo_id": compra})["modelo"]["origem"] == ("sem_modelo" if valor == modelo_em_tres.SEM else "contagem")
    assert p.defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("caso", ["deixa_para_depois", "confirma_antes_da_lista", "ia_atrasada", "escolha_ja_feita", "precos_no_meio"])
def test_a_lista_das_tres_aparece_e_fica_quando_os_precos_chegam(navegador, site, espera, monkeypatch, caso, largura):  # noqa: F811
    compra = espera.pedido()
    if caso in ("deixa_para_depois", "confirma_antes_da_lista"):
        p = _no_complete_o_pedido(espera, navegador, largura, compra)
        if caso == "deixa_para_depois":          # a compra espera a conferência do pedido, e é a ele que Continuar leva. A lista aparece depois de confirmado
            p.clica("Deixar para depois", espera=rf"/compra\?processo={compra}")
            assert onde_parou.CONFERIR in p.pg.inner_text("#responder") and not p.pg.locator("#responder [data-as-tres]").count()
            p.clica("Continuar", dentro="#responder", espera=rf"/completar\?processo={compra}")
            p = _no_complete_o_pedido(espera, navegador, largura, compra)
        p.clica("Confirmar e seguir", espera=rf"/compra\?processo={compra}")
    else:
        espera.confirma(compra)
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
    _segue_com(espera, p, compra, marcada.get_attribute("value"))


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
    assert motivo in p.pg.inner_text(QUADROS[5]) and p.defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_responsavel_da_etapa_fica_quando_os_precos_chegam(navegador, site, espera, largura):  # noqa: F811
    """O mesmo risco no quadro das etapas: o formulário aberto fechava, e o nome escrito sumia."""
    p = espera.abre(navegador, "saude", compra := espera.confirma(espera.pedido()), largura)
    espera.lista.set()
    p.pg.locator(MARCADA).wait_for(state="attached")
    p.pg.locator("[data-abre=campos-estudo-tecnico]").click()
    p.pg.fill("#resp-estudo-tecnico", "Rui Prado")
    _larga_o_campo(p)
    espera.chegam_os_precos(p, ficam=("#responder", ETAPAS))
    assert p.pg.input_value("#resp-estudo-tecnico") == "Rui Prado" and p.pg.locator("#campos-estudo-tecnico").is_visible()
    p.clica("Salvar", dentro="#campos-estudo-tecnico", espera=rf"/compra\?processo={compra}")
    assert "Rui Prado" in p.pg.inner_text("#etapa-estudo-tecnico") and p.defeitos == []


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
    abertos = ("devolver", "campos-forma", "campos-estudo-tecnico")
    for abre in abertos:
        p.pg.locator(f"[data-abre={abre}]").click()
    _larga_o_campo(p)
    espera.chegam_os_precos(p, ficam=("#responder", "#forma", ETAPAS))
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
    compra = _para_aprovar(espera)
    caminho.certo("compra.anotar", usuario_id=espera.ids["central"], processo_id=compra, etapa="termo-de-referencia", campos={"responsavel": "Rui Prado", "prazo": "2027-03-01"})
    p = espera.abre(navegador, "central", compra, 1280)
    for abre, campo, fecha in (("devolver", "#motivo", "#devolver [data-fecha]"), ("campos-estudo-tecnico", "#resp-estudo-tecnico", "#campos-estudo-tecnico [data-fecha]"), ("campos-forma", "#motivo-da-forma", "#campos-forma [data-fecha]")):
        p.pg.locator(f"[data-abre={abre}]").click()
        if abre == "campos-forma":
            p.pg.locator("label[for=forma-fornecedor_unico]").click()          # o motivo só aparece nas formas que o pedem
        p.pg.fill(campo, "Texto que a pessoa desistiu de mandar.")
        p.pg.locator(fecha).click()
    _larga_o_campo(p)
    espera.chegam_os_precos(p, ficam=())
    assert p.defeitos == []
