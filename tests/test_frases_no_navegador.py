"""A caixa das frases, na página do documento, com cliques num navegador de verdade (27/12/2026).

Para que serve: o dado corrigido numa parte só muda no resto do texto quando a pessoa clica. Aqui o clique passa pela página, pelo script dela, pelo envio do formulário e pelo banco.
Entrada: o site de teste (tests/site_da_compra_apoio.py), com o banco aberto pelo usuário do ar em vez do dono, e o navegador do Playwright, no motor do Safari (WebKit) ou do Chrome
(Chromium), escolhido por CONTATO_TESTE_NAVEGADOR. As larguras são 390, a do celular, e 1280.
O que acontece: a pessoa troca as escolhidas, desfaz e diz "Está certo assim". Primeiro no termo de referência, depois no edital, com o termo já aprovado.
Saída: o texto que o banco guarda depois de cada clique, e a lista dos defeitos (botão morto, caminho que não abre, peça cortada), que tem de ser vazia. CONTATO_FOTOS guarda as fotos."""
from __future__ import annotations

import pytest

from contato import anexo_do_termo, db
from tests.site_da_compra_apoio import CHAVE, Site, cadastrar
from tests.test_compra_em_andamento import (  # noqa: F401 - as fixtures do banco
    abrir,
    andar,
    ate,
    banco,
    certo,
    escrever,
    papel,
    piloto,
    papel,
)
from tests.test_compra_no_navegador import Pessoa, _corrige
from tests.test_compras_piloto import _url_do_app
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_troca_do_dado import FICHA, escreve, parte

playwright = pytest.importorskip("playwright.sync_api")
TERMO, TROCAR, CERTO, DESFAZER = "termo_de_referencia", "Trocar as escolhidas", "Está certo assim", "Desfazer"
PAGA = "O pagamento sai em até 30 dias corridos, contados da nota fiscal."


class SiteDoAr(Site):
    """A ligação com o banco é a do ar: o usuário que lê e grava, mas não é o dono. A permissão que falta cai aqui."""

    def con(self):
        if not hasattr(self.local, "con"):
            self.local.con = db.conectar_restrito("compras", self.url)
        return self.local.con


@pytest.fixture
def site(banco, piloto, monkeypatch):  # noqa: F811
    cadastrar(banco)
    s = SiteDoAr(_url_do_app(*piloto), monkeypatch)
    s.ids = {nome: certo("acesso.entrar", email=f"{nome}@teste.invalid", chave=CHAVE)["usuario"]["id"] for nome in ("saude", "central")}
    yield s
    s.fecha()


class Caixa:
    """O que a pessoa vê e clica no alto do documento, onde ficam as frases com o dado de antes."""

    def __init__(self, pessoa, compra, tipo):
        self.pessoa, self.compra, self.pg = pessoa, compra, pessoa.pg
        self.pg.goto(f"{pessoa.site.raiz}/documento?processo={compra}&tipo={tipo}")
        self.lugar = self.pg.locator("#o-dado-mudou")

    def clica(self, botao, diz):
        """Clica no último botão com este nome, que é o da faixa mais nova, e espera a página dizer o que aconteceu."""
        self.lugar.get_by_role("button", name=botao, exact=True).last.click()
        playwright.expect(self.pg.locator("body")).to_contain_text(diz)
        self.pessoa.confere(f"{botao} {diz}")

    def frases(self):
        """O valor marcado em cada frase, e se ela já vem escolhida."""
        return self.lugar.locator(".br-checkbox").evaluate_all("l => l.map(f => [f.querySelector('mark').textContent, f.querySelector('input').checked])")

    def a_vista(self):
        """A página rolou até a caixa, e a primeira linha dela não ficou embaixo das barras do alto, que acompanham a rolagem."""
        self.pg.wait_for_function("() => { const e = document.getElementById('o-dado-mudou'), c = e.getBoundingClientRect(); return e.contains(document.elementFromPoint(c.left + c.width / 2, c.top + 12)); }")

    def textos(self, tipo):
        return [p["texto"] for p in certo("documento.ler", usuario_id=self.pessoa.site.ids["central"], processo_id=self.compra, tipo=tipo)["partes"]]


@pytest.mark.parametrize("largura", [390, 1280])
def test_no_termo_a_pessoa_troca_as_escolhidas_desfaz_e_diz_que_esta_certo(navegador, site, largura):  # noqa: F811
    saude, central = site.ids["saude"], site.ids["central"]
    compra, defeitos = abrir(saude), []
    ate(saude, central, compra, "termo-de-referencia")
    obrigacoes, amostra = "A entrega sai em até 15 dias. A entrega da amostra é feita em até 15 dias.", "A amostra é entregue em até 15 dias."
    escreve(saude, compra, TERMO, [parte(1, "Entrega", "A entrega será feita em até 15 dias.", [["Prazo de entrega", "15 dias"]]), parte(2, "Obrigações", obrigacoes), parte(3, "Amostra", amostra)], FICHA)
    sara = Pessoa(navegador, site, "saude", largura, defeitos)
    caixa, pergunta = Caixa(sara, compra, TERMO), [["15 dias", True], ["15 dias", True], ["15 dias", False], ["15 dias", False]]
    assert caixa.lugar.count() == 0, "sem dado corrigido a página não pergunta nada"

    def na_celula(valor):
        playwright.expect(caixa.pg.locator("#parte-1 td").nth(1)).to_have_text(valor)

    # a correção leva a pessoa até a caixa: a célula do prazo e a frase da entrega vêm escolhidas, e as de outro assunto não. Nada mudou ainda
    _corrige(sara, 1, "A entrega será feita em até 20 dias.")
    playwright.expect(caixa.lugar).to_contain_text("Prazo da entrega: agora vale “20 dias, contados da ordem de fornecimento”, mudado por Sara Almeida no termo de referência")
    caixa.a_vista()
    sara.confere("a caixa das frases")
    na_celula("15 dias")
    assert caixa.frases() == pergunta and caixa.textos(TERMO)[1:] == [obrigacoes, amostra]

    # um clique troca as escolhidas, e a outra fica gravada como certa com o nome de quem clicou
    caixa.clica(TROCAR, "Pronto. As frases que você escolheu já dizem o valor de agora.")
    playwright.expect(caixa.lugar).to_contain_text("Prazo da entrega: “15 dias” virou “20 dias” nas partes 1 e 2. Sara Almeida deixou como estava nas partes 2 e 3.")
    na_celula("20 dias")
    playwright.expect(caixa.pg.locator("#parte-2")).to_contain_text("A entrega sai em até 20 dias. A entrega da amostra é feita em até 15 dias.")
    assert caixa.frases() == [] and caixa.textos(TERMO)[1:] == [obrigacoes.replace("15", "20", 1), amostra]

    # desfazer devolve o texto e a pergunta
    caixa.clica(DESFAZER, "O texto de antes voltou.")
    na_celula("15 dias")
    assert caixa.frases() == pergunta and caixa.textos(TERMO)[1:] == [obrigacoes, amostra]

    # sem nenhuma escolhida, o botão de trocar diz o que falta, e nada muda
    for n in (0, 1):
        caixa.lugar.locator(f"label[for=frase-{n}]").click()
    assert caixa.frases()[:2] == [["15 dias", False]] * 2
    caixa.clica(TROCAR, "Nenhuma frase está escolhida, e nada mudou.")
    defeitos[:] = [d for d in defeitos if "400 (Bad Request)" not in d]          # a recusa responde 400, e o navegador anota isso no console
    assert caixa.frases() == pergunta and caixa.textos(TERMO)[1:] == [obrigacoes, amostra]

    # "Está certo assim": o texto fica, a pergunta some com o nome de quem clicou, e desfazer a traz de volta
    caixa.clica(CERTO, "Ficou gravado que está certo assim.")
    playwright.expect(caixa.lugar).to_contain_text("Sara Almeida disse que está certo assim nas partes 1, 2 e 3.")
    assert caixa.frases() == [] and caixa.textos(TERMO)[1:] == [obrigacoes, amostra]
    caixa.clica(DESFAZER, "O texto de antes voltou.")
    assert caixa.frases() == pergunta

    # a pessoa pode escolher também a que veio sem escolha
    caixa.lugar.locator("label[for=frase-3]").click()
    caixa.clica(TROCAR, "Pronto. As frases que você escolheu já dizem o valor de agora.")
    assert caixa.textos(TERMO)[1:] == [obrigacoes.replace("15", "20", 1), amostra.replace("15", "20")] and defeitos == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_no_edital_o_termo_aprovado_fica_como_esta_ou_volta_para_a_secretaria(navegador, site, largura):  # noqa: F811
    saude, central = site.ids["saude"], site.ids["central"]
    compra, defeitos = abrir(saude), []
    ate(saude, central, compra, "termo-de-referencia")
    escreve(saude, compra, TERMO, [parte(1, "Entrega", "A entrega será feita em até 15 dias."), parte(2, "Pagamento", PAGA)], FICHA)
    for etapa, passos in (("termo-de-referencia", ((saude, "enviou", "secretaria"), (central, "aprovou", "compras"))),
                          ("requisicao", ((saude, "enviou", "secretaria"), (central, "aprovou", "compras"), (central, "aprovou", "orcamento")))):
        if etapa == "requisicao":
            escrever(saude, compra, "requisicao")
        for usuario, acao, por in passos:
            assert andar(usuario, compra, etapa, acao, por, **({"liberacao": papel("ha_dinheiro")} if por == "orcamento" else {}))["feito"] is True
    do_termo = certo("documento.ler", usuario_id=central, processo_id=compra, tipo=TERMO)["partes"]
    anexo = [{"ordem": n, "chave": chave, "titulo": titulo, "texto": texto, "quadros": quadros} for n, (chave, titulo, texto, quadros) in enumerate(anexo_do_termo.partes(do_termo), 3)]
    escreve(central, compra, "edital", [parte(1, "Entrega", "A entrega será feita em até 15 dias."), parte(2, "Pagamento", PAGA), *anexo])
    escreve(central, compra, "minuta_do_contrato", [parte(1, "Pagamento", PAGA)])
    carlos = Pessoa(navegador, site, "central", largura, defeitos)
    caixa, uteis = Caixa(carlos, compra, "edital"), PAGA.replace("30 dias corridos", "20 dias úteis")

    # a correção no edital pergunta duas coisas: o que fazer com o termo aprovado, e se a frase da minuta, que vai no mesmo envio, muda também
    _corrige(carlos, 2, uteis)
    playwright.expect(caixa.lugar).to_contain_text("O termo de referência aprovado diz outra coisa.")
    carlos.confere("o termo aprovado diz outra coisa")
    assert caixa.frases() == [["30 dias corridos", True]] and caixa.lugar.locator("p.trecho mark").all_inner_texts() == ["30 dias corridos"]

    # "Está certo assim", no termo: fica o nome, nada muda no termo nem na minuta, e desfazer traz o aviso de volta
    caixa.clica(f"{CERTO}, no termo de referência", "Ficou gravado que está certo assim.")
    playwright.expect(caixa.lugar).to_contain_text("O termo de referência aprovado fica como está")
    playwright.expect(caixa.lugar).to_contain_text("Carlos Moura disse que está certo assim na parte 2 do termo de referência.")
    assert caixa.lugar.get_by_text("diz outra coisa").count() == 0 and caixa.frases() == [["30 dias corridos", True]]
    assert caixa.textos(TERMO)[1] == PAGA == caixa.textos("minuta_do_contrato")[0]
    caixa.clica(f"{DESFAZER}, no termo de referência", "O termo de referência aprovado diz outra coisa.")

    # a frase da minuta muda com o clique dado na página do edital, e o termo aprovado continua igual
    caixa.clica(TROCAR, "Pronto. As frases que você escolheu já dizem o valor de agora.")
    assert caixa.frases() == [] and (caixa.textos("minuta_do_contrato"), caixa.textos(TERMO)[1]) == ([uteis], PAGA)

    # devolvido, o termo chega à secretaria com a pergunta pronta
    caixa.lugar.get_by_role("button", name="Devolver o termo de referência", exact=True).click()
    carlos.pg.wait_for_url("**/compra?processo=*")
    playwright.expect(carlos.pg.locator("body")).to_contain_text("Devolvido, com o motivo.")
    assert certo("compra.ler", usuario_id=central, processo_id=compra)["processo"]["etapa"] == "termo-de-referencia"
    dela = Caixa(Pessoa(navegador, site, "saude", largura, defeitos), compra, TERMO)
    assert dela.frases() == [["30 dias corridos", True]]
    dela.clica(TROCAR, "Pronto. As frases que você escolheu já dizem o valor de agora.")
    assert dela.textos(TERMO)[1] == uteis and defeitos == []
