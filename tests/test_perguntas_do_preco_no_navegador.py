"""A página Complete o pedido com as respostas que chegam depois. Ela não pergunta nem procura o que muda o preço (01/01/2027), e a ordem das verbas, que o modelo devolve tarde, não empurra nada nem troca o que a pessoa mexeu (27/12/2026).

Roda no motor do Safari e no do Chrome, no celular e no computador, com o HTML, o CSS e o JavaScript da página."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from contato import tela_do_complemento  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

ESTATICA = Path(tela_do_complemento.__file__).parent / "tela_estatica"
TIPOS = {".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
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


def _completo(extra: str = "") -> dict:
    return {"itens": [], "secretaria": "Secretaria Municipal de Saúde", "outros_pedidos": [], "perguntas": {}, "lei": LEI, "ano_da_lei": 2026, "ano_da_compra": 2027, "opcoes": {"dotacao": DOTACOES[1:], "entrega": ["Rua Um, 10, Centro"]},
            "pedido": {
                "motivo": {"motivo": "A secretaria precisa da manutenção para não parar o atendimento.", "aconteceu": "acabou", "outro": "", "data": "2027-03-27", "origem": "A data é uma sugestão."},
                "entrega": {"endereco": "Avenida João César de Oliveira, 2.415, Eldorado", "partes": 12, "cada_dias": 30, "prazo_dias": 5, "servico": True, "origem": "O endereço das últimas compras."},
                "variacoes": [], "linha_do_plano": {"no_plano": True, "confirmado": True}, "dotacao": {**DOTACOES[0], "verbas": DOTACOES[:1], "origem": "A mesma das compras antigas." + extra}}}


AS_TRES = "<legend>Compra que serve de modelo</legend>" + "".join(
    f'<div class="br-radio"><input id="modelo-{n}" type="radio" name="modelo_da_compra" value="{n}"{" checked" if n == 1 else ""}><label for="modelo-{n}"><strong>Aquisição de limpeza predial {n}</strong><small>Saúde. {n}/2026.</small></label></div>' for n in (1, 2, 3, 4))


def _abre(navegador, largura, c, modelo="", espera=False):  # noqa: F811
    """A página, com a casa de mentira que responde à pergunta tardia da verba. `espera` segura a resposta até o teste soltar."""
    p = navegador.new_page(viewport={"width": largura, "height": 844 if largura < 700 else 800}, reduced_motion="reduce")
    solto = {"pedidos": []}
    html = tela_do_complemento.pagina(base="", cascata=_Tudo(token="t", setor={"nome": "Setor de compras"}, prefeitura={"nome": "Prefeitura de Contagem"}, usuario=_Tudo(id=1, email="a@prova.invalid", nome="Ana", papel="pedidos", secretaria="saude")), compra=_Tudo(processo=_Tudo(id=1, referencia="1/2026", etapa="pedido", secretaria="saude"), itens=[], andamentos=[], campos={}, campos_gravados={}, documentos={}, modelo=None, pessoas={}, precos={}), c=c)

    def responde(rota):
        r, arquivo = rota.request, ESTATICA / rota.request.url.split("?")[0].rsplit("/", 1)[-1]
        if r.method == "POST":
            if "acao=as_tres" in r.post_data:          # as três compras de modelo chegam por outro pedido, e também não mexem no que a pessoa usa
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body=AS_TRES)
            quer = next(q for q in ("medidas", "modelo", "confirmar") if f"acao={q}" in r.post_data)
            solto["pedidos"].append(quer)
            if quer == "confirmar":
                solto["enviado"] = r.post_data
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body="<h1>Seguiu</h1>")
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


def test_a_pagina_nao_pergunta_nem_procura_o_que_muda_o_preco(navegador):  # noqa: F811
    p, solto = _abre(navegador, 1280, _completo())
    p.wait_for_timeout(3500)          # a procura de antes ia a cada 3 segundos
    assert solto["pedidos"] == [] and p.locator("[data-assunto=preco], [name^=medida_]").count() == 0 and "preço." not in p.inner_text("[data-estado]")


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_resposta_do_modelo_nao_tira_o_botao_de_debaixo_do_mouse(navegador, largura):  # noqa: F811
    c = _completo()
    novo = _completo(" O sistema comparou com as compras de 2026 e achou a mesma escolha em três compras parecidas desta secretaria, que foram publicadas no portal nacional.")
    respostas = tela_do_complemento.bloco_da_dotacao(novo)
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, largura, c, espera=True)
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
    c = _completo()
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, c, espera=True)
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert solto["pedidos"].count("confirmar") == 1 and f"dotacao={DOTACOES[0]['codigo']}" in solto["enviado"] and "dotacao_mais=&" in solto["enviado"]


def test_a_pergunta_do_plano_sem_resposta_segura_o_envio_e_diz_o_que_falta(navegador):  # noqa: F811
    c = _completo()
    c["pedido"]["linha_do_plano"] = {"texto": "", "origem": "", "confirmado": False}
    p, solto = _abre(navegador, 1280, c)
    p.click("[data-completar] .acoes button")
    pergunta = p.locator("dialog", has_text="Campo Plano anual não preenchido, deseja seguir sem preencher?")
    pergunta.wait_for()
    assert "confirmar" not in solto["pedidos"] and not p.locator(".sem-preencher").count()
    pergunta.get_by_role("button", name="Não, preencher").click()
    p.locator(".sem-preencher").first.wait_for()
    assert p.eval_on_selector_all(".sem-preencher", "l => l.map(e => e.dataset.obrigatorio)") == ["plano"] and p.get_by_text("Preencha este campo.").locator("visible=true").count() == 1 and "confirmar" not in solto["pedidos"]
    p.locator("label", has_text=re.compile("^Sim$")).click()
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "plano=sim" in solto["enviado"]


@pytest.mark.parametrize("largura", [390, 1280])
def test_acrescentar_e_tirar_uma_verba_pela_palavra_e_pelo_codigo(navegador, largura):  # noqa: F811
    p, solto = _abre(navegador, largura, _completo())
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
    assert p.locator("label", has_text="É registro de preços").count() == 0          # a opção saiu da página (Decisão 415)
    p.locator("label", has_text="Nenhuma destas").click()
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "dotacao=outra&dotacao_mais=1131.10.305.0020.2090.33903000.01600000%7C1131.10.301.0043.2999.33903000.01500000" in solto["enviado"]


def test_a_compra_que_ja_era_registro_de_precos_continua_com_a_opcao_e_esconde_as_outras_verbas(navegador):  # noqa: F811
    c = _completo()
    c["pedido"]["dotacao"] = {"registro_de_precos": True, "verbas": [], "origem": ""}
    c["opcoes"]["dotacao"] = DOTACOES
    p, solto = _abre(navegador, 1280, c)
    assert p.locator("[name=dotacao]:checked").get_attribute("value") == "registro" and not p.locator("[data-mais-verbas]").is_visible()
    p.locator("label", has_text="Nenhuma destas").click()
    assert p.locator("[data-mais-verbas]").is_visible()
    p.locator("label", has_text="É registro de preços").click()
    assert not p.locator("[data-mais-verbas]").is_visible()
    p.click("[data-completar] .acoes button.primary")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert "dotacao=registro" in solto["enviado"]


def test_os_campos_ficam_da_mesma_altura(navegador):  # noqa: F811
    p, _ = _abre(navegador, 1280, _completo())
    p.locator("label", has_text="Nenhuma destas").click()          # um clique abre a busca, já com o cursor nela
    p.wait_for_function("document.activeElement.id === 'procura-a-verba'")
    assert all(p.locator(f"#{campo}").bounding_box()["height"] >= 40 for campo in ("data", "cada_dias", "prazo_dias", "prazo_uteis", "procura-a-verba"))      # no Safari do Mac o de escolher tinha 25 pontos


@pytest.mark.parametrize("largura", [390, 1280, 1800])
def test_a_data_o_aviso_e_as_caixas_no_lugar_certo(navegador, largura):  # noqa: F811
    """As três coisas que a conferência viu nas imagens de 27/12/2026: a data 03/27/2027, o aviso em cima de um campo e o vão acima do quadro dos tamanhos.
    O aviso "Pedido aberto" saiu desta página em 02/01/2027, e o número fica na linha de baixo do título."""
    c = _completo()
    c["itens"] = [{"id": 1, "texto": "camiseta", "quantidade": 40}]
    c["pedido"]["variacoes"] = [{"item_id": 1, "nome": "tamanho", "partes": [{"nome": n, "quantidade": "10"} for n in "PMGX"], "origem": "Das compras públicas.", "confirmado": False}]
    p, _ = _abre(navegador, largura, c)
    assert p.input_value("#data") == "27/03/2027"
    p.fill("#data", "")
    p.locator("#data").press_sequentially("05042027")
    assert p.input_value("#data") == "05/04/2027"
    assert p.locator(".ui-aviso").count() == 0 and "1/2026, aberto" in p.inner_text(".sub")
    vaos = p.evaluate("""() => { const c = [...document.querySelectorAll('[data-completar]>fieldset')].map(e => e.getBoundingClientRect());
      return c.map(b => c.filter(a => a.left < b.right && a.right > b.left && a.bottom <= b.top).map(a => Math.round(b.top - a.bottom))).filter(v => v.length).map(v => Math.min(...v)); }""")
    assert len(vaos) >= 2 and max(vaos) - min(vaos) <= 1 and max(vaos) <= 32, vaos


def _do_modelo() -> str:
    """O que o modelo devolve tarde: a outra verba em primeiro."""
    novo = _completo(" Texto do modelo.")
    novo["pedido"]["dotacao"], novo["opcoes"] = {**DOTACOES[1], "verbas": DOTACOES[1:], "origem": "Do modelo."}, {"dotacao": DOTACOES[:1]}
    return tela_do_complemento.bloco_da_dotacao(novo)


TELA = """() => Object.fromEntries([...document.querySelectorAll('[data-completar] :is(input:not([type=hidden]),select,textarea)')]
  .filter(c => c.type !== 'radio' || c.checked).map(c => [c.name, c.type === 'checkbox' ? c.checked : c.value]))"""


def test_a_pagina_recusada_fica_como_a_pessoa_enviou(navegador):  # noqa: F811
    """O caso da conferência de 27/12/2026: a data no passado volta a página, e a resposta que chegava depois apagava o motivo e a outra dotação."""
    fora = "1131.10.301.0016.2110.33903000~2600"          # o código que não está na lei desta página, com a fonte que a pessoa escolheu na lista
    escrito = {"aconteceu": "quebrou", "motivo": "O motivo que a pessoa escreveu.", "data": "2020-01-01", "endereco": "Rua da Pessoa, 77", "partes": "3", "cada_dias": "15", "prazo_dias": "9", "plano": "fora",
               "dotacao": DOTACOES[1]["codigo"], "dotacao_mais": fora}
    c = _completo()
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, tela_do_complemento.recusado(c, escrito), espera=True)
    antes = p.evaluate(TELA)
    assert {k: antes[k] for k in ("aconteceu", "motivo", "dotacao", "dotacao_mais", "endereco", "plano")} == {k: escrito[k] for k in ("aconteceu", "motivo", "dotacao", "dotacao_mais", "endereco", "plano")}
    p.wait_for_timeout(500)
    assert solto["pedidos"] == [] and p.evaluate(TELA) == antes and p.locator(f'[data-lista-das-verbas] [data-verba="{fora}"]').is_visible()


@pytest.mark.parametrize("fez", ["clicou na que já estava marcada", "está no campo e ainda não escreveu", "acrescentou"])
def test_o_que_a_pessoa_mexeu_ou_esta_mexendo_a_resposta_do_modelo_nao_troca(navegador, fez):  # noqa: F811
    c = _completo()
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1280, c, espera=True)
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


@pytest.mark.parametrize("largura", [390, 1385])
@pytest.mark.parametrize("queda", ["a IA pediu um tempo", "o servidor caiu"])
def test_sem_a_ia_o_aviso_toma_o_lugar_da_frase_e_o_botao_tenta_de_novo(navegador, largura, queda):  # noqa: F811
    """Entrada 1409 do registro de decisões, de 01/01/2027."""
    c = _completo()
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, largura, c, espera=True)
    p.evaluate("document.querySelector('.acoes').scrollIntoView({ block: 'center' })")
    p.hover("[data-completar] .acoes button")
    antes = p.locator("[data-completar] .acoes").bounding_box()["y"]
    if queda == "o servidor caiu":
        solto["rota"].fulfill(status=503, body="")
    else:
        solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=tela_do_complemento.bloco_da_dotacao({**c, "sem_ia": True}) + tela_do_complemento.aviso_sem_ia(tela_do_complemento.MUITA_GENTE, 2))
    aviso, tenta = p.locator("[data-completar]>[data-sem-ia]"), p.locator("[data-completar]>[data-sem-ia] [data-tenta-de-novo]")
    aviso.wait_for()
    p.evaluate("() => new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f)))")
    assert p.locator("[data-completar] .acoes").bounding_box()["y"] == pytest.approx(antes, abs=1) and not p.locator("[data-estado]").is_visible() and "pronta para você conferir" not in p.inner_text("[data-completar]")
    assert p.locator("[name=dotacao]:checked").get_attribute("value") == DOTACOES[0]["codigo"] and "O programa escolheu a verba que já está selecionada. Confira se é ela e siga, ou tente de novo em " in aviso.inner_text() and tenta.is_disabled()
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if queda == "o servidor caiu":
        assert re.search(r"Motivo: o serviço de IA está fora do ar\.\s+O programa .* em (30|2\d) segundos\.", aviso.inner_text()) and tenta.inner_text() == "Tentar de novo"
        p.click("[data-completar] .acoes button")          # ninguém espera pela IA para confirmar
        p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
        return
    assert "Motivo: muitas pessoas usaram o sistema no mesmo minuto." in aviso.inner_text()
    p.wait_for_function("() => !document.querySelector('[data-completar]>[data-sem-ia] [data-tenta-de-novo]').disabled", timeout=5000)
    assert tenta.inner_text() == "Tentar de novo" and "ou tente de novo agora." in aviso.inner_text()
    primeira = solto.pop("rota")
    tenta.click()
    p.locator("[data-estado]", has_text="está comparando de novo").wait_for()
    p.wait_for_timeout(200)
    assert aviso.count() == 0 and solto["rota"] is not primeira and solto["pedidos"].count("modelo") == 2
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=_do_modelo())
    p.locator("[data-estado]", has_text="A verba está pronta para você conferir.").wait_for()
    assert p.locator("[name=dotacao]:checked").get_attribute("value") == DOTACOES[1]["codigo"]


def test_a_falha_da_ia_nao_troca_a_verba_que_a_pessoa_escolheu(navegador):  # noqa: F811
    c = _completo()
    c["perguntas"] = {"dotacao": {}}
    p, solto = _abre(navegador, 1385, c, espera=True)
    p.locator("label", has_text="atividades administrativas").click()
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=tela_do_complemento.bloco_da_dotacao({**c, "sem_ia": True}) + tela_do_complemento.aviso_sem_ia(tela_do_complemento.DEMOROU, 1))
    aviso = p.locator("[data-completar]>[data-sem-ia]")
    aviso.wait_for()
    assert p.locator("[name=dotacao]:checked").get_attribute("value") == DOTACOES[1]["codigo"] and "A verba que você escolheu continua selecionada. Siga, ou tente de novo" in aviso.inner_text() and "O programa escolheu" not in aviso.inner_text()
    p.wait_for_timeout(1300)
    solto.pop("rota")
    aviso.locator("button").click()
    p.wait_for_timeout(200)
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=tela_do_complemento.bloco_da_dotacao(_completo(" Texto do modelo.")))          # o modelo diz a outra
    p.locator("[data-estado]", has_text="a verba que você escolheu ficou como estava").wait_for()
    assert p.locator("[name=dotacao]:checked").get_attribute("value") == DOTACOES[1]["codigo"]
