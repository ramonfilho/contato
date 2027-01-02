"""O termo e o estudo da escrita nova na tela, num navegador de verdade e sem janela: as perguntas no alto, o campo no lugar que falta, a sugestão ao lado da frase e quantos cliques cada pessoa
gasta (contato/tela_das_respostas.py, 31/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py) e uma compra inventada, com o documento gravado pelo caminho de quem escreve. O motor é escolhido por CONTATO_TESTE_NAVEGADOR.
A regra da conta é a de tests/test_cliques_da_compra_no_navegador.py: escrever não conta, e cada clique conta. CONTATO_CONTA_DOS_CLIQUES guarda a conta num arquivo."""
from __future__ import annotations

import html
import json
import os
import re
import time

import pytest

from contato import baixar_documentos
from contato import escrita_da_compra as escrita
from contato.escrita_da_compra import ESTUDO, TERMO
from tests import test_compra_em_andamento as caminho
from tests import test_nascimento_do_documento as nascimento
from tests.test_cliques_da_compra_no_navegador import Quem, _gente
from tests.test_compra_no_navegador import site  # noqa: F401 - a fixture do site
from tests.test_documento_em_pdf import paginas
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_resposta_no_documento import CONTA, LISTA_DA_CONTA, gravar

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(params=escrita.VERSOES)
def versao(request, monkeypatch):
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, request.param)
    return request.param


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, "sem_ia")


def _compra(site, monkeypatch, tipo=ESTUDO):  # noqa: F811
    certo = lambda op, **campos: site.chamar(op, campos)  # noqa: E731
    monkeypatch.setattr(caminho, "certo", certo)
    ids, _ = _gente(site)
    compra = caminho.abrir(ids["saude"])
    caminho.escolher(ids["saude"], compra)
    caminho.com_precos(ids["saude"], compra)
    if tipo == TERMO:
        caminho.escrever(ids["saude"], compra, ESTUDO)
        for quem, etapa, acao, por in (("saude", "estudo-tecnico", "enviou", "secretaria"), ("ana", "estudo-tecnico", "aprovou", "aprovador"), ("saude", "pesquisa-de-precos", "enviou", "secretaria"),
                                       ("central", "pesquisa-de-precos", "aprovou", "compras")):
            assert caminho.andar(ids[quem], compra, etapa, acao, por)["feito"], etapa
    gravar(ids["saude"], compra, tipo, escrita.converter({tipo: CONTA}, LISTA_DA_CONTA)[tipo], certo=certo)
    return ids, compra


class Leitora(Quem):
    def ate(self, condicao, em_s=3.0):
        """A resposta aparece no texto em até 3 segundos, sem a página trocar."""
        comeco = time.monotonic()
        while not condicao():
            assert time.monotonic() - comeco < em_s, self.pg.inner_text("#conteudo")[:3000]
            self.pg.wait_for_timeout(30)
        return time.monotonic() - comeco

    def da_lista(self, nome):
        self.pg.goto(self.site.raiz + "/compras")
        self.pg.wait_for_load_state()
        return self.clica(nome)

    def responde(self, seletor, rotulo):
        self.pg.locator(seletor).click()
        self.cliques += 1
        self.passos.append(rotulo)

    def celula(self, parte, linha, coluna):
        return self.pg.locator(f"#parte-{parte} tbody tr").nth(linha).locator("td").nth(coluna).inner_text().strip()


def _id(site, ids, compra, tipo, n):  # noqa: F811
    return site.chamar("documento.ler", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": tipo})["documento"]["escrita"]["perguntas"][n]


def _lido(site, ids, compra, tipo):  # noqa: F811
    return site.chamar("documento.ler", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": tipo})


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("tipo", [ESTUDO, TERMO])
def test_a_secretaria_abre_da_lista_responde_e_envia_e_quem_aprova_gasta_tres(navegador, site, monkeypatch, versao, tipo, largura):  # noqa: F811
    defeitos: list[str] = []
    ids, compra = _compra(site, monkeypatch, tipo)
    quantidade, preco = (_id(site, ids, compra, tipo, n) for n in (0, 1))
    p = Leitora(navegador, site, "saude", largura, defeitos)
    p.da_lista("Conferir e enviar")
    assert f"tipo={tipo}" in p.pg.url and p.pg.locator("#perguntas h2").inner_text() == "Falta responder 2 perguntas"
    p.foto("o documento com as perguntas")
    p.responde(f"label[for={quantidade['id']}-1]", "Responder a pergunta 1")
    esperas = [p.ate(lambda: p.celula(2, 0, 1) == "1.200")]
    # a pergunta sem opções: um clique no campo, e o resto se escreve com o teclado
    um, dois = (f"#{preco['id']}_{c['id']}" for c in preco["campos"])
    p.responde(um, "Responder a pergunta 2")
    p.pg.keyboard.type("10,50")
    p.pg.keyboard.press("Tab")
    esperas.append(p.ate(lambda: p.celula(2, 0, 3) == "R$ 12.600,00"))
    assert p.pg.evaluate("document.activeElement.id") == dois[1:]          # a resposta que chegou não tirou o cursor do campo seguinte
    p.pg.keyboard.type("3")
    # ela aperta Enviar com o cursor ainda no campo: a resposta entra antes, e o clique é um só
    p.foto("o documento respondido")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert p.cliques == 2 + 2, p.passos
    lido = _lido(site, ids, compra, tipo)
    assert lido["partes"][1]["texto"] == "2.1. O valor estimado é de R$ 12.630,00." and lido["documento"]["escrita"]["perguntas"][1]["respondida"]
    ana = Leitora(navegador, site, "ana", largura, defeitos)
    ana.da_lista("Abrir a compra")
    ana.clica(f"Ler {'o estudo técnico' if tipo == ESTUDO else 'o termo de referência'}", espera="/documento")
    assert not ana.pg.locator("#perguntas, .lugar-que-falta, [data-muda]").count() and "Sugestão: é o prazo mais comum" in ana.pg.inner_text("#parte-1")
    ana.foto("quem aprova lê")
    ana.clica("Aprovar", dentro="#fim", espera=r"/compra\?processo=")
    assert ana.cliques == 3, ana.passos
    if arquivo := os.environ.get("CONTATO_CONTA_DOS_CLIQUES"):
        with open(arquivo, "a", encoding="utf-8") as f:
            f.write(json.dumps({"motor": os.environ.get("CONTATO_TESTE_NAVEGADOR", "chromium"), "versao": versao, "tipo": tipo, "largura": largura, "secretaria": p.passos, "aprovador": ana.passos, "esperas_s": [round(e, 2) for e in esperas]}, ensure_ascii=False) + "\n")
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
    assert not site.recusados


def test_o_lugar_da_tabela_e_a_sugestao_mudam_no_texto_e_o_pdf_sai_igual(navegador, site, monkeypatch, ligada):  # noqa: F811
    defeitos: list[str] = []
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, defeitos)
    p.da_lista("Conferir e enviar")
    p.pg.get_by_label("Nome (Gestão do contrato), Suplente").fill("Pessoa de Teste")
    p.pg.keyboard.press("Enter")
    p.ate(lambda: _lido(site, ids, compra, ESTUDO)["partes"][2]["quadros"][0]["linhas"][0][1] == "Pessoa de Teste")
    # o que ela escreveu continua num campo, e dá para apagar
    campo = p.pg.locator("#parte-3 tbody tr").nth(0).locator("input").first
    playwright.expect(campo).to_have_class(re.compile("escrito"))
    assert campo.input_value() == "Pessoa de Teste" and p.pg.locator("#parte-3 tbody tr").nth(1).locator("input").first.input_value() == ""
    # abrir a sugestão e sair sem mudar não grava nada
    p.pg.get_by_role("link", name="Mudar 5 (cinco) dias úteis").click()
    p.pg.keyboard.press("Escape")
    playwright.expect(p.pg.get_by_role("link", name="Mudar 5 (cinco) dias úteis")).to_be_visible()
    p.pg.get_by_role("link", name="Mudar 5 (cinco) dias úteis").click()
    p.pg.keyboard.type("10 (dez) dias úteis")
    p.foto("a sugestão aberta")
    p.pg.keyboard.press("Enter")
    p.ate(lambda: "em até 10 (dez) dias úteis" in p.pg.inner_text("#parte-1") and "tinha sugerido “5 (cinco) dias úteis”" in p.pg.inner_text("#parte-1"))
    p.foto("depois de mudar")
    p.pg.reload()
    assert "em até 10 (dez) dias úteis" in p.pg.inner_text("#parte-1")
    # o PDF diz o que a tela diz, na mesma ordem, e sem a origem da sugestão
    da_tela = p.pg.evaluate("""() => [...document.querySelectorAll('.folha .parte')].map((parte) => { const copia = parte.cloneNode(true);
        const campos = [...copia.querySelectorAll('input.lugar-que-falta')];
        parte.querySelectorAll('input.lugar-que-falta').forEach((c, n) => campos[n].replaceWith(c.value || 'Falta ' + c.title));
        copia.querySelectorAll('.sugestao,.ferramentas,.corrigir,.por-mim').forEach((e) => e.remove()); return copia.textContent; }).join(' ')""")
    papel = " ".join(paginas(baixar_documentos._um(site.fonte, ids["saude"], site.fonte.compra(ids["saude"], compra), {"prefeitura": {"nome": "Contagem"}}, ESTUDO)))
    junto = lambda t: re.sub(r"\s+", "", html.unescape(t))  # noqa: E731
    assert "Falta" in da_tela and junto(da_tela) in junto(papel) and "sugest" not in papel.lower() and "Quadro do item" not in papel
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))


def test_a_resposta_que_nao_chegou_vai_de_novo_sozinha_e_o_envio_espera_por_ela(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    quedas = []

    def cai(rota):
        if rota.request.method == "POST" and "acao=responder" in (rota.request.post_data or "") and len(quedas) < 2:
            quedas.append(1)
            return rota.fulfill(status=503, body="") if len(quedas) == 1 else rota.abort()
        return rota.continue_()
    p.pg.route("**/documento*", cai)
    p.pg.locator(f"label[for={_id(site, ids, compra, ESTUDO, 0)['id']}-1]").click()
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert len(quedas) == 2 and _lido(site, ids, compra, ESTUDO)["partes"][1]["quadros"][0]["linhas"][0][1] == "1.200"


def test_duas_pessoas_no_mesmo_documento(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    q = _id(site, ids, compra, ESTUDO, 0)
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": q["id"], "opcao": 0, "valores": {}, "visto": ""}]})
    p.pg.locator(f"label[for={q['id']}-1]").click()
    p.ate(lambda: "Outra pessoa mudou este documento" in p.pg.inner_text("#perguntas"))
    assert p.pg.locator(f"#{q['id']}-0").is_checked() and p.celula(2, 0, 1) == "40"
    # e o envio de quem estava com a página velha não leva um texto que ela não viu
    lugar = _lido(site, ids, compra, ESTUDO)["documento"]["escrita"]["lugares"]["cargo (Gestão do contrato), Fiscal"]
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": lugar["id"], "opcao": None, "valores": {"texto": "Outro cargo"}, "visto": ""}]})
    p.clica("Enviar para aprovação", dentro="#fim")
    assert "Outra pessoa mudou este documento depois que você abriu a página" in p.pg.inner_text("#conteudo") and "Outro cargo" in p.pg.locator("#parte-3").inner_html()
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")


def _espera_o_post(p):
    """A resposta demora, como na internet da secretaria: o clique em Enviar chega antes da volta dela."""
    def demora(rota):
        if rota.request.method == "POST" and "acao=responder" in (rota.request.post_data or ""):
            time.sleep(0.4)
        rota.continue_()
    p.pg.route("**/documento*", demora)


def _nao_enviou(site, ids, compra):  # noqa: F811
    return not [a for a in site.chamar("compra.ler", {"usuario_id": ids["saude"], "processo_id": compra})["andamentos"] if (a["etapa"], a["acao"]) == ("estudo-tecnico", "enviou")]


def test_o_envio_nao_sai_quando_a_resposta_nao_entrou(navegador, site, monkeypatch, versao):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    _espera_o_post(p)
    # outra pessoa já tinha respondido 40, e ela marca 1.200 e aperta Enviar
    q = _id(site, ids, compra, ESTUDO, 0)
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": q["id"], "opcao": 0, "valores": {}, "visto": ""}]})
    enviar, estado = p.pg.locator("#fim [data-envia]"), p.pg.locator("[data-estado-da-resposta]")
    p.pg.locator(f"label[for={q['id']}-1]").click()
    enviar.click()
    playwright.expect(estado).to_contain_text("Outra pessoa mudou este documento enquanto você respondia. A página já mostra o que vale agora. O documento ainda não foi enviado.")
    playwright.expect(estado).to_be_in_viewport()
    assert p.celula(2, 0, 1) == "40" and p.pg.locator(f"#{q['id']}-0").is_checked() and _nao_enviou(site, ids, compra)
    # o sistema recusa o colchete: o texto fica no campo, e o segundo Enviar também não sai sem ele
    campo = p.pg.get_by_label("Nome (Gestão do contrato), Suplente")
    campo.click()
    p.pg.keyboard.type("Fulano [substituto: Beltrano]")
    for _ in range(2):
        enviar.click()
        playwright.expect(estado).to_contain_text("a resposta não pode ter colchetes. O documento ainda não foi enviado.")
        playwright.expect(estado).to_be_in_viewport()
        assert campo.input_value() == "Fulano [substituto: Beltrano]" and _nao_enviou(site, ids, compra)
        p.pg.evaluate("document.querySelector('[data-estado-da-resposta]').textContent = ''")
    campo.fill("Fulano, substituto Beltrano")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert _lido(site, ids, compra, ESTUDO)["partes"][2]["quadros"][0]["linhas"][0][1] == "Fulano, substituto Beltrano" and not _nao_enviou(site, ids, compra)


def test_o_envio_nao_leva_o_que_a_pessoa_nao_leu(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    _espera_o_post(p)
    fiscal = _lido(site, ids, compra, ESTUDO)["documento"]["escrita"]["lugares"]["cargo (Gestão do contrato), Fiscal"]
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": fiscal["id"], "opcao": None, "valores": {"texto": "Outro cargo"}, "visto": ""}]})
    # a resposta dela entra, mas outra parte mudou: ela vê antes de enviar
    p.pg.locator(f"label[for={_id(site, ids, compra, ESTUDO, 0)['id']}-1]").click()
    p.pg.locator("#fim [data-envia]").click()
    playwright.expect(p.pg.locator("[data-estado-da-resposta]")).to_contain_text("A sua resposta está guardada. Outra pessoa também mudou este documento")
    assert p.celula(2, 0, 1) == "1.200" and "Outro cargo" in p.pg.locator("#parte-3").inner_html() and _nao_enviou(site, ids, compra)
    # o sistema escreve o documento de novo com a página aberta: a resposta entra no texto novo, e o envio volta com a página dele
    novo = escrita.converter({ESTUDO: CONTA.replace("Compra de vaso de barro.", "Compra de vaso de barro, com entrega em março.")}, LISTA_DA_CONTA)[ESTUDO]
    gravar(ids["saude"], compra, ESTUDO, novo, de_novo=True, certo=lambda op, **campos: site.chamar(op, campos))
    p.pg.get_by_label("Cargo (Gestão do contrato), Suplente").click()
    p.pg.keyboard.type("Chefe de teste")
    p.clica("Enviar para aprovação", dentro="#fim")
    playwright.expect(p.pg.locator("#conteudo")).to_contain_text("Outra pessoa mudou este documento depois que você abriu a página. Confira o texto de agora e envie.")
    assert "com entrega em março" in p.pg.inner_text("#parte-1") and p.pg.get_by_label("Cargo (Gestão do contrato), Suplente").input_value() == "Chefe de teste" and _nao_enviou(site, ids, compra)
    # sem envio no meio, a página abre sozinha com o texto novo
    gravar(ids["saude"], compra, ESTUDO, escrita.converter({ESTUDO: CONTA}, LISTA_DA_CONTA)[ESTUDO], de_novo=True, certo=lambda op, **campos: site.chamar(op, campos))
    p.pg.goto(f"{site.raiz}/documento?processo={compra}&tipo={ESTUDO}&de=compras")
    gravar(ids["saude"], compra, ESTUDO, novo, de_novo=True, certo=lambda op, **campos: site.chamar(op, campos))
    p.pg.locator(".respondidas summary").click()
    p.pg.locator(f"label[for={_id(site, ids, compra, ESTUDO, 0)['id']}-0]").click()
    playwright.expect(p.pg.locator("#parte-1")).to_contain_text("com entrega em março")
    assert p.celula(2, 0, 1) == "40"          # depois de escrito de novo, a resposta dada ainda muda na tabela
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")


def test_a_resposta_que_muda_segura_o_envio_quando_a_parte_corrigida_a_mao_diz_a_de_antes(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    q = _id(site, ids, compra, ESTUDO, 0)
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": q["id"], "opcao": 1, "valores": {}, "visto": ""}]})
    primeira = _lido(site, ids, compra, ESTUDO)["partes"][0]
    site.chamar("documento.corrigir_parte", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "ordem": 1, "sobre": primeira["id"], "texto": "1.1. Compra de 1.200 vasos pequenos."})
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    p.pg.locator(".respondidas summary").click()
    p.pg.locator(f"label[for={q['id']}-0]").click()
    enviar = p.pg.locator("#fim [data-envia]")
    playwright.expect(enviar).to_be_disabled()
    p.foto("o aviso da parte corrigida à mão")
    p.pg.locator("#o-dado-mudou").get_by_role("button", name="Trocar as escolhidas").click()
    playwright.expect(p.pg.locator("#parte-1")).to_contain_text("Compra de 40 vasos pequenos.")
    playwright.expect(p.pg.locator("#fim [data-envia]")).to_be_enabled()


def _comeca_de_novo(site, ids, compra, texto=CONTA, lista=LISTA_DA_CONTA, tipo=ESTUDO):  # noqa: F811
    """O sistema abre outra versão e fica escrevendo. Volta quem a termina."""
    comum = {"usuario_id": ids["saude"], "documento_id": site.chamar("documento.comecar", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": tipo, "de_novo": True})["documento_id"]}
    ficha = site.chamar("documento.ler_ficha", {"usuario_id": ids["saude"], "processo_id": compra})["ficha"]
    e = escrita.com_respostas(escrita.converter({tipo: texto}, lista)[tipo], ficha["respostas"])
    site.chamar("documento.partes", {**comum, "redator": "Versão de teste", "partes": escrita.lista_das_partes(e)})

    def termina():
        for p in escrita.partes_prontas(e):
            site.chamar("documento.gravar_parte", {**comum, "ordem": p["ordem"], "estado": "escrevendo"})
            site.chamar("documento.gravar_parte", {**comum, **p})
        site.chamar("documento.guardar_ficha", {**comum, "ficha": escrita.na_ficha(ficha, tipo, e)})
        assert site.chamar("documento.terminar", comum)["terminou"] is True
    return termina


def test_o_numero_da_tabela_muda_depois_de_a_pessoa_corrigir_a_frase(navegador, site, monkeypatch, versao):  # noqa: F811
    defeitos: list[str] = []
    ids, compra = _compra(site, monkeypatch)
    q, preco = (_id(site, ids, compra, ESTUDO, n) for n in (0, 1))
    campo = f"#{q['id']}_{q['campos'][0]['id']}"
    p = Leitora(navegador, site, "saude", 390, defeitos)
    p.da_lista("Conferir e enviar")
    for c in preco["campos"]:
        p.pg.locator(f"#{preco['id']}_{c['id']}").fill("2")
        p.pg.keyboard.press("Enter")
    p.pg.locator(f"label[for={q['id']}-2]").click()
    p.pg.locator(campo).fill("4000")
    p.pg.keyboard.press("Enter")
    p.ate(lambda: p.celula(2, 2, 3) == "R$ 8.020,00")
    p.pg.get_by_role("link", name="Corrigir a parte 2").click()
    p.pg.locator("#texto-2").fill("2.1. A conta foi feita pela secretaria.")
    p.pg.locator("#corrigir-2").get_by_role("button", name="Salvar").click()
    p.pg.wait_for_url(re.compile("feito=corrigiu"))
    p.pg.locator(".respondidas summary").click()
    p.pg.locator(campo).fill("40")
    p.pg.keyboard.press("Enter")
    p.ate(lambda: p.celula(2, 0, 1) == "40" and p.celula(2, 2, 3) == "R$ 100,00")
    assert "2.1. A conta foi feita pela secretaria." in p.pg.inner_text("#parte-2")
    p.foto("o número mudado depois de corrigir a frase")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert _lido(site, ids, compra, ESTUDO)["partes"][1]["quadros"][0]["linhas"][0][1] == "40"
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))


def test_a_resposta_dada_durante_a_escrita_aparece_guardada_e_entra_sozinha(navegador, site, monkeypatch, versao):  # noqa: F811
    defeitos: list[str] = []
    ids, compra = _compra(site, monkeypatch)
    q = _id(site, ids, compra, ESTUDO, 0)
    p = Leitora(navegador, site, "saude", 1280, defeitos)
    p.da_lista("Conferir e enviar")
    termina = _comeca_de_novo(site, ids, compra)
    p.pg.locator(f"label[for={q['id']}-2]").click()
    p.pg.locator(f"#{q['id']}_{q['campos'][0]['id']}").fill("4000")
    p.pg.keyboard.press("Enter")
    guardadas = p.pg.locator("[data-guardadas]")
    playwright.expect(guardadas).to_contain_text("outra quantidade: 4000")
    playwright.expect(guardadas).to_contain_text("O sistema põe no texto novo assim que terminar de escrever.")
    assert not guardadas.locator("button,a").count()
    p.foto("a resposta guardada durante a escrita")
    termina()
    p.ate(lambda: p.pg.locator("[data-escrita]").count() == 0 and p.pg.locator("#parte-2 tbody tr").count() and p.celula(2, 0, 1) == "4000", 12)
    assert not p.pg.locator("[data-guardadas]").count() and _nao_enviou(site, ids, compra)
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))


def test_o_envio_durante_a_escrita_espera_e_a_pergunta_que_saiu_mostra_o_que_ela_escreveu(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    q = _id(site, ids, compra, ESTUDO, 0)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    termina = _comeca_de_novo(site, ids, compra, CONTA.replace("[ABERTO 1: quantidade do item 1]", "12"), LISTA_DA_CONTA.replace("1. Quantos vasos pequenos?", "1. Quantos vasos ao todo?"))
    _espera_o_post(p)
    p.pg.locator(f"label[for={q['id']}-1]").click()
    p.clica("Enviar para aprovação", dentro="#fim")
    playwright.expect(p.pg.locator("#conteudo")).to_contain_text("O documento ainda não foi enviado, porque o sistema está escrevendo o texto de novo.")
    playwright.expect(p.pg.locator("[data-guardadas]")).to_contain_text("1.200")
    termina()
    playwright.expect(p.pg.locator("#conteudo")).to_contain_text("Uma resposta não entrou no texto novo.", timeout=12000)
    assert "“Quantos vasos pequenos?”. Você tinha respondido “1.200”." in p.pg.inner_text("#conteudo") and p.celula(2, 0, 1) == "12"
    p.foto("a resposta que ficou de fora")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert not _nao_enviou(site, ids, compra)


def test_o_lugar_que_sumiu_com_a_pagina_aberta_nao_prende_o_envio(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Conferir e enviar")
    # outra aba corrige as frases do texto e a pergunta do preço continua, porque está na tabela. A sugestão da parte 1 sai
    (s,) = _lido(site, ids, compra, ESTUDO)["documento"]["escrita"]["sugestoes"]
    primeira = _lido(site, ids, compra, ESTUDO)["partes"][0]
    site.chamar("documento.corrigir_parte", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "ordem": 1, "sobre": primeira["id"], "texto": "1.1. Compra de vaso de barro."})
    p.pg.get_by_role("link", name="Mudar 5 (cinco) dias úteis").click()
    p.pg.locator(f"#{s['id']}").fill("15 dias úteis")
    p.pg.keyboard.press("Enter")
    estado = p.pg.locator("[data-estado-da-resposta]")
    playwright.expect(estado).to_contain_text("O texto não tem mais o lugar desta resposta, e ela não entrou: “a sugestão “5 (cinco) dias úteis””. Você tinha respondido “15 dias úteis”.")
    assert p.pg.inner_text("#parte-1").endswith("1.1. Compra de vaso de barro.")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert not _nao_enviou(site, ids, compra)


def test_o_termo_diz_na_hora_que_ficou_diferente_do_estudo(navegador, site, monkeypatch, ligada):  # noqa: F811
    certo = lambda op, **campos: site.chamar(op, campos)  # noqa: E731
    monkeypatch.setattr(caminho, "certo", certo)
    ids, _ = _gente(site)
    compra = caminho.abrir(ids["saude"])
    caminho.escolher(ids["saude"], compra)
    caminho.com_precos(ids["saude"], compra)
    gravar(ids["saude"], compra, ESTUDO, escrita.converter({ESTUDO: CONTA}, LISTA_DA_CONTA)[ESTUDO], certo=certo)
    q = _id(site, ids, compra, ESTUDO, 0)
    site.chamar("documento.responder", {"usuario_id": ids["saude"], "processo_id": compra, "tipo": ESTUDO, "respostas": [{"qual": q["id"], "opcao": 1, "valores": {}, "visto": ""}]})
    for quem, etapa, acao, por in (("saude", "estudo-tecnico", "enviou", "secretaria"), ("ana", "estudo-tecnico", "aprovou", "aprovador"), ("saude", "pesquisa-de-precos", "enviou", "secretaria"),
                                   ("central", "pesquisa-de-precos", "aprovou", "compras")):
        assert caminho.andar(ids[quem], compra, etapa, acao, por)["feito"], etapa
    gravar(ids["saude"], compra, TERMO, escrita.converter({TERMO: CONTA}, LISTA_DA_CONTA)[TERMO], certo=certo)
    p = Leitora(navegador, site, "saude", 390, [])
    p.da_lista("Conferir e enviar")
    frase = "O termo ficou diferente do estudo técnico aprovado: Quantidade do item 1 é “1.200” no estudo e “40” no termo."
    assert "diferente do estudo" not in p.pg.inner_text("#conteudo")
    p.pg.locator(".respondidas summary").click()
    p.pg.locator(f"label[for={q['id']}-0]").click()
    playwright.expect(p.pg.locator("#o-dado-mudou")).to_contain_text(frase)
    p.foto("o termo diferente do estudo")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")          # nenhum clique a mais
    ana = Leitora(navegador, site, "ana", 1280, [])
    ana.da_lista("Abrir a compra")
    ana.clica("Ler o termo de referência", espera="/documento")
    assert frase in ana.pg.inner_text("#conteudo")


def test_a_pagina_do_estudo_abre_sozinha_quando_os_precos_acabam(navegador, site, monkeypatch, ligada):  # noqa: F811
    for modulo in (caminho, nascimento):
        monkeypatch.setattr(modulo, "certo", lambda op, **campos: site.chamar(op, campos))
    ids, _ = _gente(site)
    compra = caminho.abrir(ids["saude"])
    caminho.escolher(ids["saude"], compra)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.pg.goto(f"{site.raiz}/documento?processo={compra}&tipo={ESTUDO}&de=compras")
    assert p.pg.locator("[data-espera-o-texto]").count() == 1
    nascimento.conferir_precos(ids["saude"], compra)
    playwright.expect(p.pg.locator("[data-escrita]")).to_be_visible(timeout=15000)
    assert not p.pg.locator("[data-espera-o-texto]").count()


DO_FABRICANTE = """1. OBJETO

1.1. Compra de vaso de barro. Item 1, motivo do fabricante: [ABERTO 1: motivo do fabricante].

2. MODELO DE GESTÃO DO CONTRATO

2.1. Gestor do contrato: [ABERTO: nome, cargo e matrícula do gestor, campo fixo].
"""


def test_o_envio_espera_o_motivo_do_fabricante_e_o_gestor_e_um_campo_fixo(navegador, site, monkeypatch, versao):  # noqa: F811
    defeitos: list[str] = []
    ids, compra = _compra(site, monkeypatch, TERMO)
    gravar(ids["saude"], compra, TERMO, escrita.converter({TERMO: DO_FABRICANTE}, "1. [objeto] Por que o vaso precisa ser deste fabricante?")[TERMO], certo=lambda op, **campos: site.chamar(op, campos), de_novo=True)
    p = Leitora(navegador, site, "saude", 390, defeitos)
    p.da_lista("Conferir e enviar")
    envia = p.pg.locator("#fim [data-envia]")
    assert envia.is_disabled() and "falta escrever na parte 1 o motivo de escolher o fabricante" in p.pg.inner_text("#fim")
    # o gestor não é pergunta nem dado que falta, e o campo dele está sempre no mesmo lugar
    assert p.pg.locator("#perguntas h2").inner_text() == "Falta responder 1 pergunta" and p.pg.locator("#parte-2 .falta-dado, #parte-2 .miolo input").count() == 0
    p.pg.get_by_label("Gestor do contrato").fill("Pessoa de Teste, gerente")
    p.pg.keyboard.press("Tab")
    p.ate(lambda: "Gestor do contrato: Pessoa de Teste, gerente." in p.pg.inner_text("#parte-2"))
    assert envia.is_disabled() and p.pg.get_by_label("Gestor do contrato").input_value() == "Pessoa de Teste, gerente"
    p.pg.get_by_label("Motivo do fabricante").fill("É o único que encaixa no suporte que já existe")
    p.pg.keyboard.press("Tab")
    p.ate(lambda: not envia.is_disabled())
    assert "Depois de enviar, o texto não muda" in p.pg.inner_text("#fim")
    p.clica("Enviar para aprovação", dentro="#fim", espera=r"/compra\?processo=")
    assert not defeitos


def test_sem_javascript_um_botao_guarda_tudo(navegador, site, monkeypatch, ligada):  # noqa: F811
    ids, compra = _compra(site, monkeypatch)
    q = _id(site, ids, compra, ESTUDO, 0)
    com = Leitora(navegador, site, "saude", 1280, [])
    pg = navegador.new_context(java_script_enabled=False, storage_state=com.pg.context.storage_state()).new_page()
    pg.goto(f"{site.raiz}/documento?processo={compra}&tipo={ESTUDO}&de=compras")
    pg.check(f"#{q['id']}-1", force=True)          # sem JavaScript o motor do Safari nunca diz que a página parou de se mexer
    pg.get_by_label("Nome (Gestão do contrato), Fiscal").fill("Outra Pessoa")
    pg.get_by_role("button", name="Guardar o que escrevi").press("Enter")
    pg.wait_for_url(re.compile("#perguntas"))
    partes = _lido(site, ids, compra, ESTUDO)["partes"]
    assert partes[1]["quadros"][0]["linhas"][0][1] == "1.200" and partes[2]["quadros"][0]["linhas"][1][1] == "Outra Pessoa"
    pg.get_by_role("link", name="Mudar 5 (cinco) dias úteis").press("Enter")
    pg.wait_for_url(re.compile("mudar="))
    pg.get_by_label("O que entra no lugar de 5 (cinco) dias úteis").fill("7 dias úteis")
    pg.get_by_role("button", name="Guardar o que escrevi").press("Enter")
    pg.wait_for_url(re.compile("#perguntas"))
    assert "em até 7 dias úteis" in _lido(site, ids, compra, ESTUDO)["partes"][0]["texto"]


def test_com_a_chave_desligada_a_lista_e_a_pagina_sao_as_de_hoje(navegador, site, monkeypatch):  # noqa: F811
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, "sem_ia")
    ids, compra = _compra(site, monkeypatch)
    monkeypatch.delenv(escrita.VARIAVEL_DA_VERSAO)
    p = Leitora(navegador, site, "saude", 1280, [])
    p.da_lista("Abrir a compra")
    p.clica("Conferir e enviar", espera="/documento")
    pagina = p.pg.inner_html("#conteudo")
    assert not re.search(r"perguntas|lugar-que-falta|sugestao|data-envia|respostas", pagina) and 'class="falta-dado"' in pagina and "Escrever tudo de novo" in pagina
    r = site.fonte.responder(ids["saude"], compra, ESTUDO, [{"qual": "p-0000000000", "opcao": 0, "valores": {}, "visto": ""}])
    assert "recusado" in r
