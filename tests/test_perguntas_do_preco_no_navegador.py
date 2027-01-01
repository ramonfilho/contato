"""As três perguntas do preço na página Complete o pedido de verdade: sem nenhuma, com uma e com três, com e sem sugestão, prontas ao abrir ou chegando depois sem empurrar nada (27/12/2026).

Roda no motor do Safari e no do Chrome, no celular e no computador, com o HTML, o CSS e o JavaScript da página. O modelo que ordena as opções da verba também responde depois, e não mexe no botão."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from contato import demanda_no_plano, medidas_do_preco, tela_do_complemento  # noqa: E402
from tests import medidas_de_mentira  # noqa: E402
from tests.test_demanda_no_plano import ESCRITAS  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

ESTATICA = Path(tela_do_complemento.__file__).parent / "tela_estatica"
TIPOS = {".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
TODAS = medidas_do_preco.perguntas(medidas_de_mentira.PESQUISA)
QUAIS = {"nenhuma": [], "uma com sugestão": TODAS[:1], "uma sem sugestão": TODAS[2:], "três": TODAS}
DOTACOES = [{"codigo": f"1131.10.301.0043.2164.3390390{n}.01500000", "nome_da_acao": nome, "natureza": "serviço de empresa"} for n, nome in enumerate(("manutenção das unidades básicas de saúde", "atividades administrativas da saúde"))]
LEI = [[d["codigo"], d["nome_da_acao"], d["natureza"], "Fundo Municipal de Saúde"] for d in DOTACOES] + [
    ["1131.10.302.0017.2151.33903000.01500000", "Urgência do SAMU 192", "material de consumo", "Fundo Municipal de Saúde"], ["1131.10.302.0017.2151.33903000.01600000", "Urgência do SAMU 192", "material de consumo", "Fundo Municipal de Saúde"],
    ["1131.10.305.0020.2090.33903000.01600000", "Vigilância em Saúde", "material de consumo", "Fundo Municipal de Saúde"]]


class _Tudo(dict):
    """O campo que a moldura lê e este teste não usa sai vazio."""
    def __missing__(self, nome):
        return _Tudo()

    def __str__(self):
        return ""


def _completo(prontas: bool, perguntas: list, extra: str = "") -> dict:
    return {"itens": [], "secretaria": "Secretaria Municipal de Saúde", "outros_pedidos": [], "perguntas": {}, "lei": LEI, "ano_da_lei": 2026, "ano_da_compra": 2027, "opcoes": {"dotacao": DOTACOES[1:], "entrega": ["Rua Um, 10, Centro"]},
            "preco": {"prontas": prontas, "perguntas": perguntas}, "pedido": {
                "motivo": {"motivo": "A secretaria precisa da manutenção para manter o atendimento." + extra, "data": "2027-03-27", "prioridade": "média", "vinculo": "", "origem": "A data é uma sugestão."},
                "entrega": {"endereco": "Avenida João César de Oliveira, 2.415, Eldorado", "partes": 12, "cada_dias": 30, "prazo_dias": 5, "servico": True, "origem": "O endereço das últimas compras."},
                "variacoes": [], "linha_do_plano": {"no_plano": True, "confirmado": True}, "dotacao": {**DOTACOES[0], "verbas": DOTACOES[:1], "origem": "A mesma das compras antigas." + extra}}}


def _abre(navegador, largura, c, medidas, modelo="", espera=False, aviso=""):  # noqa: F811
    """A página, com a casa de mentira que responde às duas perguntas tardias. `espera` segura a resposta até o teste soltar."""
    p = navegador.new_page(viewport={"width": largura, "height": 844 if largura < 700 else 800}, reduced_motion="reduce")
    solto = {"sim": not espera, "pedidos": []}
    html = tela_do_complemento.pagina(base="", cascata=_Tudo(token="t", setor={"nome": "Setor de compras"}, prefeitura={"nome": "Prefeitura de Contagem"}, usuario=_Tudo(id=1, email="a@prova.invalid", nome="Ana", papel="pedidos", secretaria="saude")), compra=_Tudo(processo=_Tudo(id=1, referencia="1/2026", etapa="pedido", secretaria="saude"), itens=[], andamentos=[], campos={}, campos_gravados={}, documentos={}, modelo=None, pessoas={}, precos={}), c=c, aviso=aviso)

    def responde(rota):
        r, arquivo = rota.request, ESTATICA / rota.request.url.split("?")[0].rsplit("/", 1)[-1]
        if r.method == "POST":
            quer = next(q for q in ("medidas", "modelo", "confirmar", "plano", "rascunho") if f"acao={q}" in r.post_data)
            solto["pedidos"].append("cedo demais" if quer == "medidas" and not solto["sim"] else quer)
            if quer == "confirmar":
                solto["enviado"] = r.post_data
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body="<h1>Seguiu</h1>")
            if quer == "rascunho":
                return rota.fulfill(status=200, body="")
            if quer == "medidas":
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body=medidas) if solto["sim"] else rota.fulfill(status=202, body="")
            if espera:
                solto["rota"] = rota                                    # quem solta é o teste, com o mouse já no botão
                return None
            return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body=modelo)
        if arquivo.suffix in TIPOS and arquivo.is_file():
            return rota.fulfill(content_type=TIPOS[arquivo.suffix], body=arquivo.read_bytes())
        return rota.fulfill(content_type="text/html; charset=utf-8", body=html) if r.resource_type == "document" else rota.fulfill(status=404, body="")
    p.route("**/*", responde)
    p.goto("http://prova.invalid/completar?processo=1")
    p.wait_for_selector("[data-completar]")
    return p, solto


ONDE = """() => [...document.querySelectorAll('[data-completar]>[data-assunto]:not([data-assunto=preco]),[data-completar] .acoes button,[data-completar] .acoes a')]
  .map(e => [e.dataset.assunto || e.textContent, e.getBoundingClientRect()]).filter(([, r]) => r.bottom > 0 && r.top < innerHeight).map(([n, r]) => [n, Math.round(r.left), Math.round(r.top)])"""


@pytest.mark.parametrize("quais", QUAIS)
def test_prontas_ao_abrir_a_pagina_ja_traz_as_perguntas(navegador, quais):  # noqa: F811
    p, solto = _abre(navegador, 1280, _completo(True, QUAIS[quais]), "")
    campos = p.locator("[data-assunto=preco] input")
    assert [campos.nth(n).input_value() for n in range(campos.count())] == [q["sugestao"] for q in QUAIS[quais]]
    assert p.locator("[data-assunto=preco]").count() == (1 if QUAIS[quais] else 0)
    p.wait_for_timeout(1300)
    assert "medidas" not in solto["pedidos"]


@pytest.mark.parametrize("largura", [390, 1280, 1800])
@pytest.mark.parametrize("quais", QUAIS)
def test_as_perguntas_que_chegam_depois_nao_empurram_nada(navegador, largura, quais):  # noqa: F811
    bloco = tela_do_complemento.bloco_do_preco({"prontas": True, "perguntas": QUAIS[quais]})
    p, solto = _abre(navegador, largura, _completo(False, []), bloco, espera=True)
    p.evaluate("document.querySelector('.acoes').scrollIntoView({ block: 'center' })")      # o pior lugar: a pessoa já está no botão
    p.hover("[data-completar] .acoes button")
    antes = p.evaluate(ONDE)
    solto["sim"] = True
    for _ in range(60):
        if "medidas" in solto["pedidos"]:
            break
        p.wait_for_timeout(100)
    p.wait_for_timeout(300)
    assert p.evaluate(ONDE) == antes and p.locator("[data-assunto=preco]").count() == 0
    if not QUAIS[quais]:
        assert p.locator(".abre").count() == 0
        return
    p.click(".abre")                                                                         # quem quer responder abre pela frase do pé, e o cursor já vai ao primeiro campo
    campos = p.locator("[data-assunto=preco] input")
    assert campos.count() == len(QUAIS[quais]) and p.evaluate("document.activeElement.name").startswith("medida_") and p.locator(".abre").count() == 0
    assert [campos.nth(n).input_value() for n in range(campos.count())] == [q["sugestao"] for q in QUAIS[quais]]


@pytest.mark.parametrize("largura", [390, 1280])
def test_com_o_pe_fora_da_janela_as_perguntas_entram_sozinhas_e_nada_a_vista_muda(navegador, largura):  # noqa: F811
    p, solto = _abre(navegador, largura, _completo(False, []), tela_do_complemento.bloco_do_preco({"prontas": True, "perguntas": TODAS}), espera=True)
    antes = p.evaluate(ONDE)
    for _ in range(40):
        if solto["pedidos"]:
            break
        p.wait_for_timeout(100)
    assert solto["pedidos"] == ["cedo demais"]                                               # a pesquisa ainda não terminou, e a página pergunta de novo 3 segundos depois
    solto["sim"] = True
    p.wait_for_selector("[data-assunto=preco]", state="attached", timeout=6000)
    assert p.evaluate(ONDE) == antes and p.locator("[data-assunto=preco] input").count() == 3


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_resposta_do_modelo_nao_tira_o_botao_de_debaixo_do_mouse(navegador, largura):  # noqa: F811
    c = _completo(True, [])
    novo = _completo(True, [], " O sistema comparou com as compras de 2026 e achou a mesma escolha em três compras parecidas desta secretaria, que foram publicadas no portal nacional.")
    respostas = tela_do_complemento.bloco_da_dotacao(novo)
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, largura, c, "", espera=True)
    p.evaluate("document.querySelector('.acoes').scrollIntoView({ block: 'center' })")
    p.hover("[data-completar] .acoes button")

    def onde():
        return round(p.locator("[data-completar] .acoes").bounding_box()["y"])              # a linha dos botões: o botão com o mouse em cima sobe 3 pontos sozinho
    antes = onde()
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=respostas)
    p.locator("[data-estado]", has_text="A verba está pronta para você conferir.").wait_for()
    p.evaluate("() => new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f)))")      # o acerto do lugar termina no quadro seguinte à troca, antes de a pessoa ver
    assert onde() == antes and "três compras parecidas" in p.inner_text("[data-assunto=dotacao]")


def test_quem_confirma_segue_na_hora_mesmo_quando_o_modelo_nao_responde(navegador):  # noqa: F811
    """A verba sugerida na hora já está marcada, e ninguém espera a do modelo."""
    c = _completo(False, [])
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, c, "", espera=True)
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert solto["pedidos"].count("confirmar") == 1 and f"dotacao={DOTACOES[0]['codigo']}" in solto["enviado"] and "dotacao_mais=&" in solto["enviado"]


def _com_o_plano(**mais) -> dict:
    """A secretaria com três demandas: a 630 de 2026 e a de 2027, e a 9, de dois itens."""
    c = _completo(True, [])
    c["pedido"]["linha_do_plano"] = {"texto": "", "origem": "", "confirmado": False}
    linha = lambda ano, numero, classe, valor: {"ano": ano, "numero": numero, "classe": classe, "valor": valor}          # noqa: E731
    c["plano"] = {"ano": 2027, "demandas": {"630/2026": [linha(2026, 458, "CARIMBOS E MOLDES", 2500.0)], "630/2027": [linha(2027, 12, "TECIDOS", 900.0)], "9/2026": [linha(2026, 7, "CAFÉ", 100.0), linha(2026, 8, "CHÁ", 50.0)]},
                  "sugerida": None, "em_duvida": False, "pergunta": {"sistema": "s", "texto": "t"}, **mais}
    return c


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_numero_da_demanda_responde_a_pergunta_na_hora_e_sem_ir_ao_servidor(navegador, largura):  # noqa: F811
    p, solto = _abre(navegador, largura, _com_o_plano(), "")
    pergunta, trecho, sim = p.locator("[data-pergunta-do-plano]"), p.locator("[data-trecho-do-plano]"), p.locator("[name=plano][value=sim]")
    for escrito, dita, texto in (("630/2026", "Está no plano anual de 2026, no item 458?", "“CARIMBOS E MOLDES”. Valor previsto: R$ 2.500,00."), ("DFD 0630/26", "de 2026, no item 458?", "CARIMBOS"),
                                 ("630", "de 2027, no item 12?", "TECIDOS"), ("9", "de 2026, nos itens 7 e 8?", "“CHÁ”. Valor previsto: R$ 50,00.")):
        p.fill("#demanda", "")
        p.locator("#demanda").press_sequentially(escrito)
        pergunta.filter(has_text=dita).wait_for(timeout=2000)
        assert texto in trecho.inner_text() and sim.is_checked()
    p.fill("#demanda", "777/2026")
    p.locator("[data-recado-do-plano]", has_text="Não achei a demanda 777/2026 entre as da sua secretaria").wait_for(timeout=2000)
    assert pergunta.inner_text() == "A compra está no plano anual de contratações?" and not trecho.inner_text() and not sim.is_checked()
    p.fill("#demanda", "630/2026")
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth") and "plano" not in solto["pedidos"]
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "plano=sim" in solto["enviado"] and "demanda=630%2F2026" in solto["enviado"]


def test_a_pagina_le_o_numero_da_demanda_como_o_servidor(navegador):  # noqa: F811
    linha = lambda d: [{"ano": int(d[-4:]), "numero": int(d[:-5]), "classe": "CLASSE", "valor": 10.0}]          # noqa: E731
    c = _com_o_plano()
    c["plano"]["demandas"] = {d: linha(d) for d in ("517/2027", "630/2026", "630/2027", "1541/2026")}
    p, _ = _abre(navegador, 1280, c, "")
    for escrito, achada in ESCRITAS:
        p.fill("#demanda", "")
        p.fill("#demanda", escrito)
        p.locator("#demanda").dispatch_event("change")
        dita = p.locator("[data-pergunta-do-plano]").inner_text()
        assert dita == (demanda_no_plano.pergunta_da_tela(linha(achada)) if achada else "A compra está no plano anual de contratações?"), escrito
        assert p.locator("[name=plano][value=sim]").is_checked() is bool(achada), escrito
        assert p.locator("[data-recado-do-plano]").inner_text().startswith("Não achei a demanda") is (achada is None), escrito


def test_o_nao_mostra_o_aviso_do_planejamento_e_o_sim_o_esconde(navegador):  # noqa: F811
    p, _ = _abre(navegador, 1280, _com_o_plano(), "")
    aviso, resposta = p.locator("[data-fora-do-plano]"), p.locator("[data-assunto=plano] label")
    assert not aviso.is_visible()
    resposta.filter(has_text=re.compile("^Não$")).click()
    assert aviso.is_visible() and "aprovação do secretário de Planejamento" in aviso.inner_text()
    resposta.filter(has_text=re.compile("^Sim$")).click()
    assert not aviso.is_visible()


@pytest.mark.parametrize("certa", [True, False])
def test_sem_o_numero_a_pessoa_segue_preenchendo_e_a_resposta_entra_depois(navegador, certa):  # noqa: F811
    achada = {"no_plano": True, "linhas": [{"ano": 2026, "numero": 458, "classe": "CARIMBOS E MOLDES", "valor": 2500.0}]}
    depois = tela_do_complemento.bloco_do_plano(_com_o_plano(pergunta=None, **({"sugerida": achada} if certa else {"em_duvida": True})))
    p, solto = _abre(navegador, 1280, _com_o_plano(), "", modelo=depois, espera=True)
    assert "plano" not in solto["pedidos"]
    p.click("[data-sem-demanda]")
    p.locator("[data-recado-do-plano]", has_text="Siga preenchendo").wait_for(timeout=2000)
    p.fill("#motivo", "A secretaria precisa disto porque o contrato acabou.")
    p.wait_for_timeout(200)
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=depois)
    p.locator("[data-recado-do-plano]", has_text="achou este" if certa else "não teve certeza").wait_for(timeout=3000)
    assert p.input_value("#motivo").endswith("o contrato acabou.") and solto["pedidos"].count("plano") == 1
    assert p.locator("[name=plano]:checked").count() == (1 if certa else 0) and ("CARIMBOS" in p.locator("[data-assunto=plano]").inner_text()) is certa
    if certa:
        p.click("[data-completar] .acoes button")
        p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
        assert "plano=sim" in solto["enviado"] and "plano_item=2026%2F458" in solto["enviado"]


def test_quem_digita_o_numero_enquanto_o_sistema_le_fica_com_o_numero(navegador):  # noqa: F811
    depois = tela_do_complemento.bloco_do_plano(_com_o_plano(pergunta=None, em_duvida=True))
    p, solto = _abre(navegador, 1280, _com_o_plano(), "", modelo=depois, espera=True)
    p.click("[data-sem-demanda]")
    p.fill("#demanda", "630/2026")
    p.wait_for_timeout(200)
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=depois)
    p.wait_for_timeout(400)
    assert p.input_value("#demanda") == "630/2026" and p.locator("[name=plano][value=sim]").is_checked() and "item 458" in p.locator("[data-pergunta-do-plano]").inner_text()


def test_a_pergunta_do_plano_sem_resposta_segura_o_envio_e_diz_o_que_falta(navegador):  # noqa: F811
    c = _completo(True, [])
    c["pedido"]["linha_do_plano"] = {"texto": "", "origem": "", "confirmado": False}
    p, solto = _abre(navegador, 1280, c, "")
    p.click("[data-completar] .acoes button")
    p.get_by_text("Diga se a compra está no plano anual.").first.wait_for()
    assert "confirmar" not in solto["pedidos"]
    p.locator("label", has_text=re.compile("^Sim$")).click()
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "plano=sim" in solto["enviado"]


@pytest.mark.parametrize("largura", [390, 1280])
def test_acrescentar_e_tirar_uma_verba_pela_palavra_e_pelo_codigo(navegador, largura):  # noqa: F811
    p, solto = _abre(navegador, largura, _completo(True, []), "")
    mais, campo = lambda: p.input_value("[name=dotacao_mais]"), p.locator("#procura-a-verba")          # noqa: E731
    assert not campo.is_visible() and mais() == ""
    p.get_by_role("button", name="Acrescentar outra verba").click()
    campo.press_sequentially("urgencia")          # sem acento, e na hora: a lista está na página, e nada é pedido ao servidor
    assert p.locator("[data-achadas] [data-poe-a-verba]").count() == 2
    p.get_by_role("button", name="Usar a verba 1131.10.302.0017.2151.33903000.01600000").click()
    assert mais() == "1131.10.302.0017.2151.33903000.01600000" and not campo.is_visible()
    p.get_by_role("button", name="Acrescentar outra verba").click()
    campo.press_sequentially("10.305.0020")
    campo.press("Enter")          # um resultado só: Enter escolhe, e não envia o pedido
    assert mais().split("|") == ["1131.10.302.0017.2151.33903000.01600000", "1131.10.305.0020.2090.33903000.01600000"] and solto["pedidos"] == []
    p.get_by_role("button", name="Tirar a verba 1131.10.302.0017.2151.33903000.01600000").click()
    assert mais() == "1131.10.305.0020.2090.33903000.01600000" and p.locator("[data-lista-das-verbas] li").count() == 1
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), "o código comprido não estoura a tela do celular"
    # o que já está na compra não aparece de novo, e o que não existe diz o que fazer
    p.get_by_role("button", name="Acrescentar outra verba").click()
    campo.fill("vigilancia")
    p.locator("[data-achadas]", has_text="Nenhuma verba desta secretaria tem isso.").wait_for()
    campo.fill("1131.10.305.0020")
    p.locator("[data-achadas]", has_text="Esta verba já está na compra.").wait_for()
    campo.fill("1131.10.301.0043.2999.33903000.01500000")
    p.locator("[data-achadas]", has_text="não está na lei do orçamento").wait_for()
    p.get_by_role("button", name="Usar a verba 1131.10.301.0043.2999.33903000.01500000").click()
    p.locator("label", has_text="É registro de preços").click()
    assert not p.locator("[data-mais-verbas]").is_visible()
    p.locator("label", has_text="Nenhuma destas").click()
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "dotacao=outra&dotacao_mais=1131.10.305.0020.2090.33903000.01600000%7C1131.10.301.0043.2999.33903000.01500000" in solto["enviado"]


def test_os_campos_ficam_da_mesma_altura(navegador):  # noqa: F811
    p, _ = _abre(navegador, 1280, _completo(True, QUAIS[next(iter(QUAIS))]), "")
    p.locator("label", has_text="Nenhuma destas").click()          # um clique abre a busca, já com o cursor nela
    p.wait_for_function("document.activeElement.id === 'procura-a-verba'")
    assert all(p.locator(f"#{campo}").bounding_box()["height"] >= 40 for campo in ("data", "prioridade", "vinculo", "cada_dias", "procura-a-verba"))      # no Safari do Mac o de escolher tinha 25 pontos


@pytest.mark.parametrize("largura", [390, 1280, 1800])
def test_a_data_o_aviso_e_as_caixas_no_lugar_certo(navegador, largura):  # noqa: F811
    """As três coisas que a conferência viu nas imagens de 27/12/2026: a data 03/27/2027, o aviso em cima de um campo e o vão acima do quadro dos tamanhos."""
    c = _completo(True, [])
    c["itens"] = [{"id": 1, "texto": "camiseta", "quantidade": 40}]
    c["pedido"]["variacoes"] = [{"item_id": 1, "nome": "tamanho", "partes": [{"nome": n, "quantidade": "10"} for n in "PMGX"], "origem": "Das compras públicas."}]
    p, _ = _abre(navegador, largura, c, "", aviso="Pedido PED-2026-ABCDEF aberto.")
    assert p.input_value("#data") == "27/03/2027"
    p.fill("#data", "")
    p.locator("#data").press_sequentially("05042027")
    assert p.input_value("#data") == "05/04/2027"
    aviso = p.locator(".ui-aviso", has_text="Pedido PED-2026-ABCDEF aberto.")
    embaixo = p.evaluate("""() => { const a = document.querySelector('.ui-aviso').getBoundingClientRect();
      return [...document.querySelectorAll('main :is(input,select,textarea,button,a,h1)')].filter(c => !c.closest('.ui-aviso')).map(c => [c, c.getBoundingClientRect()])
        .filter(([, r]) => r.width && r.top < a.bottom && r.bottom > a.top && r.left < a.right && r.right > a.left).map(([c]) => c.id || c.textContent); }""")
    assert aviso.is_visible() and embaixo == []
    vaos = p.evaluate("""() => { const c = [...document.querySelectorAll('[data-completar]>fieldset')].map(e => e.getBoundingClientRect());
      return c.map(b => c.filter(a => Math.abs(a.left - b.left) < 2 && a.bottom <= b.top).map(a => Math.round(b.top - a.bottom))).filter(v => v.length).map(v => Math.min(...v)); }""")
    assert len(vaos) >= 2 and max(vaos) - min(vaos) <= 1 and max(vaos) <= 32, vaos


def _do_modelo() -> str:
    """O que o modelo devolve tarde: a outra verba em primeiro."""
    novo = _completo(True, [], " Texto do modelo.")
    novo["pedido"]["dotacao"], novo["opcoes"] = {**DOTACOES[1], "verbas": DOTACOES[1:], "origem": "Do modelo."}, {"dotacao": DOTACOES[:1]}
    return tela_do_complemento.bloco_da_dotacao(novo)


TELA = """() => Object.fromEntries([...document.querySelectorAll('[data-completar] :is(input:not([type=hidden]),select,textarea)')]
  .filter(c => c.type !== 'radio' || c.checked).map(c => [c.name, c.type === 'checkbox' ? c.checked : c.value]))"""


def test_a_pagina_recusada_fica_como_a_pessoa_enviou(navegador):  # noqa: F811
    """O caso da conferência de 27/12/2026: a data no passado volta a página, e a resposta que chegava depois apagava o motivo e a outra dotação."""
    fora = "1131.10.301.0016.2110.33903000~2600"          # o código que não está na lei desta página, com a fonte que a pessoa escolheu na lista
    escrito = {"motivo": "O motivo que a pessoa escreveu.", "data": "2020-01-01", "prioridade": "alta", "vinculo": "", "endereco": "Rua da Pessoa, 77", "partes": "3", "cada_dias": "15", "prazo_dias": "9", "plano": "fora",
               "dotacao": DOTACOES[1]["codigo"], "dotacao_mais": fora}
    c = _completo(True, [])
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, tela_do_complemento.recusado(c, escrito), "", espera=True)
    antes = p.evaluate(TELA)
    assert {k: antes[k] for k in ("motivo", "dotacao", "dotacao_mais", "endereco", "plano")} == {k: escrito[k] for k in ("motivo", "dotacao", "dotacao_mais", "endereco", "plano")}
    p.wait_for_timeout(500)
    assert solto["pedidos"] == [] and p.evaluate(TELA) == antes and p.locator(f'[data-lista-das-verbas] [data-verba="{fora}"]').is_visible()


@pytest.mark.parametrize("fez", ["clicou na que já estava marcada", "está no campo e ainda não escreveu", "acrescentou"])
def test_o_que_a_pessoa_mexeu_ou_esta_mexendo_a_resposta_do_modelo_nao_troca(navegador, fez):  # noqa: F811
    c = _completo(True, [])
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, c, "", espera=True)
    if fez.startswith("clicou"):
        p.locator("label", has_text="unidades básicas").click()                                     # o navegador não avisa de mudança nenhuma, e a escolha é dela
        p.evaluate("document.activeElement.blur()")
    elif fez.startswith("está"):
        p.focus("#motivo")
    else:
        p.get_by_role("button", name="Acrescentar outra verba").click()
        p.fill("#procura-a-verba", "vigilancia")
        p.get_by_role("button", name="Usar a verba").click()
        p.evaluate("document.activeElement.blur()")
    antes = p.evaluate(TELA)
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=_do_modelo())
    if not fez.startswith("está"):
        p.wait_for_timeout(500)
        assert p.evaluate(TELA) == antes
        return
    p.locator("[data-estado]", has_text="A verba está pronta para você conferir.").wait_for()
    assert p.evaluate(TELA) == antes | {"dotacao": DOTACOES[1]["codigo"]}
    if fez.startswith("está"):
        p.keyboard.type("Oi ")
        assert "Oi " in p.input_value("#motivo")                                             # o cursor continua no campo, e a letra não se perde
