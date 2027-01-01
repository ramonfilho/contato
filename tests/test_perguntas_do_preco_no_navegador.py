"""As três perguntas do preço na página Complete o pedido de verdade: sem nenhuma, com uma e com três, com e sem sugestão, prontas ao abrir ou chegando depois sem empurrar nada (27/12/2026).

Roda no motor do Safari e no do Chrome, no celular e no computador, com o HTML, o CSS e o JavaScript da página. O modelo do plano e da dotação também responde depois, e não mexe no botão."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from contato import medidas_do_preco, tela_do_complemento  # noqa: E402
from tests import medidas_de_mentira  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

ESTATICA = Path(tela_do_complemento.__file__).parent / "tela_estatica"
TIPOS = {".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
TODAS = medidas_do_preco.perguntas(medidas_de_mentira.PESQUISA)
QUAIS = {"nenhuma": [], "uma com sugestão": TODAS[:1], "uma sem sugestão": TODAS[2:], "três": TODAS}
LINHAS = [{"numero": n, "classe": c, "secretaria": s} for n, c, s in ((491, "SERVIÇOS DE MANUTENÇÃO DE AR CONDICIONADO", "Secretaria Municipal de Saúde"), (12, "MANUTENÇÃO PREDIAL", "Secretaria Municipal de Educação"))]
DOTACOES = [{"codigo": f"1131.10.301.0043.2164.3390390{n}.150000", "nome_da_acao": nome, "natureza": "serviço de empresa"} for n, nome in enumerate(("manutenção das unidades básicas de saúde", "atividades administrativas da saúde"))]



class _Tudo(dict):
    """O campo que a moldura lê e este teste não usa sai vazio."""
    def __missing__(self, nome):
        return _Tudo()

    def __str__(self):
        return ""


def _completo(prontas: bool, perguntas: list, extra: str = "") -> dict:
    return {"itens": [], "secretaria": "Secretaria Municipal de Saúde", "outros_pedidos": [], "perguntas": {}, "opcoes": {"plano": LINHAS[1:], "dotacao": DOTACOES[1:], "entrega": ["Rua Um, 10, Centro"]},
            "preco": {"prontas": prontas, "perguntas": perguntas}, "pedido": {
                "motivo": {"motivo": "A secretaria precisa da manutenção para manter o atendimento." + extra, "data": "2027-03-27", "prioridade": "média", "vinculo": "", "origem": "A data é uma sugestão."},
                "entrega": {"endereco": "Avenida João César de Oliveira, 2.415, Eldorado", "partes": 12, "cada_dias": 30, "prazo_dias": 5, "servico": True, "origem": "O endereço das últimas compras."},
                "variacoes": [], "linha_do_plano": {**LINHAS[0], "origem": "A linha é da secretaria que pede e do mesmo assunto." + extra}, "dotacao": {**DOTACOES[0], "origem": "A mesma das compras antigas." + extra}}}


AS_TRES = "<legend>Compra que serve de modelo</legend>" + "".join(
    f'<div class="br-radio"><input id="modelo-{n}" type="radio" name="modelo_da_compra" value="{n}"{" checked" if n == 1 else ""}><label for="modelo-{n}"><strong>Aquisição de limpeza predial {n}</strong><small>Saúde. {n}/2026.</small></label></div>' for n in (1, 2, 3, 4))


def _abre(navegador, largura, c, medidas, modelo="", espera=False, aviso=""):  # noqa: F811
    """A página, com a casa de mentira que responde às duas perguntas tardias. `espera` segura a resposta até o teste soltar."""
    p = navegador.new_page(viewport={"width": largura, "height": 844 if largura < 700 else 800}, reduced_motion="reduce")
    solto = {"sim": not espera, "pedidos": []}
    html = tela_do_complemento.pagina(base="", cascata=_Tudo(token="t", setor={"nome": "Setor de compras"}, prefeitura={"nome": "Prefeitura de Contagem"}, usuario=_Tudo(id=1, email="a@prova.invalid", nome="Ana", papel="pedidos", secretaria="saude")), compra=_Tudo(processo=_Tudo(id=1, referencia="1/2026", etapa="pedido", secretaria="saude"), itens=[], andamentos=[], campos={}, campos_gravados={}, documentos={}, modelo=None, pessoas={}, precos={}), c=c, aviso=aviso)

    def responde(rota):
        r, arquivo = rota.request, ESTATICA / rota.request.url.split("?")[0].rsplit("/", 1)[-1]
        if r.method == "POST":
            if "acao=as_tres" in r.post_data:          # as três compras de modelo chegam por outro pedido, e também não mexem no que a pessoa usa
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body=AS_TRES)
            quer = next(q for q in ("medidas", "modelo", "confirmar") if f"acao={q}" in r.post_data)
            solto["pedidos"].append("cedo demais" if quer == "medidas" and not solto["sim"] else quer)
            if quer == "confirmar":
                solto["enviado"] = r.post_data
                return rota.fulfill(status=200, content_type="text/html; charset=utf-8", body="<h1>Seguiu</h1>")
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
    respostas = tela_do_complemento.bloco_do_motivo(novo) + tela_do_complemento.bloco_do_plano(novo) + tela_do_complemento.bloco_da_dotacao(novo)
    c["perguntas"] = {"plano": {}}
    p, solto = _abre(navegador, largura, c, "", espera=True)
    p.evaluate("document.querySelector('.acoes').scrollIntoView({ block: 'center' })")
    p.hover("[data-completar] .acoes button")

    def onde():
        return round(p.locator("[data-completar] .acoes").bounding_box()["y"])              # a linha dos botões: o botão com o mouse em cima sobe 3 pontos sozinho
    antes = onde()
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=respostas)
    p.locator("[data-estado]", has_text="estão prontos").wait_for()
    p.evaluate("() => new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f)))")      # o acerto do lugar termina no quadro seguinte à troca, antes de a pessoa ver
    assert onde() == antes and "três compras parecidas" in p.inner_text("[data-assunto=plano]")


@pytest.mark.parametrize("escolheu", [False, True])
def test_quem_confirma_segue_na_hora_mesmo_quando_o_modelo_nao_responde(navegador, escolheu):  # noqa: F811
    """A linha que não chegou vai marcada para a página da compra. A que a pessoa escolheu vale, e não espera nada."""
    c = _completo(False, [])
    c["perguntas"] = {"plano": {}}
    p, solto = _abre(navegador, 1280, c, "", espera=True)
    if escolheu:
        p.locator("[name=plano][value=fora]").check(force=True)
    p.click("[data-completar] .acoes button")
    p.locator("h1", has_text="Seguiu").wait_for(timeout=3000)
    assert solto["pedidos"].count("confirmar") == 1 and ("plano_depois=1" in solto["enviado"]) is not escolheu


def test_escrever_em_outra_ja_marca_a_opcao_e_os_campos_ficam_da_mesma_altura(navegador):  # noqa: F811
    p, _ = _abre(navegador, 1280, _completo(True, QUAIS[next(iter(QUAIS))]), "")
    for nome in ("plano", "dotacao"):
        p.fill(f"#{nome}_outra", "5555")
        assert p.locator(f"input[name={nome}][value=outra]").is_checked()                # sem isto o número escrito se perdia, e valia a sugestão
    assert all(p.locator(f"#{campo}").bounding_box()["height"] >= 40 for campo in ("data", "prioridade", "vinculo", "cada_dias"))      # no Safari do Mac o de escolher tinha 25 pontos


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
    """O que o modelo devolve tarde: outro motivo, outra linha e outra dotação, cada um no seu bloco."""
    novo = _completo(True, [], " Texto do modelo.")
    novo["pedido"]["linha_do_plano"], novo["pedido"]["dotacao"] = {**LINHAS[1], "origem": "Do modelo."}, {**DOTACOES[1], "origem": "Do modelo."}
    novo["opcoes"] = {"plano": [], "dotacao": []}
    return tela_do_complemento.bloco_do_motivo(novo) + tela_do_complemento.bloco_do_plano(novo) + tela_do_complemento.bloco_da_dotacao(novo)


TELA = """() => Object.fromEntries([...document.querySelectorAll('[data-completar] :is(input:not([type=hidden]),select,textarea)')]
  .filter(c => c.type !== 'radio' || c.checked).map(c => [c.name, c.type === 'checkbox' ? c.checked : c.value]))"""


@pytest.mark.parametrize("plano_depois", [False, True])
def test_a_pagina_recusada_fica_como_a_pessoa_enviou_mesmo_quando_o_modelo_responde_tarde(navegador, plano_depois):  # noqa: F811
    """O caso da conferência de 27/12/2026: a data no passado volta a página, e a resposta que chega depois apagava o motivo, a outra linha e a outra dotação."""
    escrito = {"motivo": "O motivo que a pessoa escreveu.", "data": "2020-01-01", "prioridade": "alta", "vinculo": "", "endereco": "Rua da Pessoa, 77", "partes": "3", "cada_dias": "15", "prazo_dias": "9", "plano": "outra", "plano_outra": "8",
               "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"} | ({"plano": "491", "plano_outra": "", "plano_depois": "1"} if plano_depois else {})
    c = _completo(True, [])
    c["perguntas"] = {"plano": {}, "dotacao": {}, "motivo": {}}
    c = tela_do_complemento.recusado(c, escrito)
    p, solto = _abre(navegador, 1280, c, "", espera=True)
    antes = p.evaluate(TELA)
    assert antes["motivo"] == escrito["motivo"] and antes["dotacao_outra"] == escrito["dotacao_outra"] and antes["dotacao"] == "outra" and antes["endereco"] == "Rua da Pessoa, 77"
    if plano_depois:                                                                         # só a linha que a pessoa nunca viu continua chegando
        solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=_do_modelo())
        p.locator("[data-estado]", has_text="Pronto para você conferir: a linha do plano.").wait_for()
        assert p.evaluate(TELA) == antes | {"plano": "12"}
    else:
        p.wait_for_timeout(500)
        assert antes["plano"] == "outra" and antes["plano_outra"] == "8" and solto["pedidos"] == [] and p.evaluate(TELA) == antes


@pytest.mark.parametrize("fez", ["clicou na que já estava marcada", "está no campo e ainda não escreveu", "escreveu"])
def test_o_que_a_pessoa_mexeu_ou_esta_mexendo_a_resposta_do_modelo_nao_troca(navegador, fez):  # noqa: F811
    c = _completo(True, [])
    c["perguntas"] = {"plano": {}, "dotacao": {}, "motivo": {}}
    p, solto = _abre(navegador, 1280, c, "", espera=True)
    if fez.startswith("clicou"):
        p.locator("label", has_text="Linha 491").click()                                     # o navegador não avisa de mudança nenhuma, e a escolha é dela
        p.evaluate("document.activeElement.blur()")
    elif fez.startswith("está"):
        p.focus("#motivo")
    else:
        p.fill("#dotacao_outra", "5555")
    antes = p.evaluate(TELA)
    solto["rota"].fulfill(status=200, content_type="text/html; charset=utf-8", body=_do_modelo())
    p.locator("[data-estado]", has_text="Pronto para você conferir").wait_for()
    depois = p.evaluate(TELA)
    fica = {"clicou": ["plano"], "está": ["motivo"], "escreveu": ["dotacao", "dotacao_outra"]}[fez.split()[0]]
    assert {n: depois[n] for n in fica} == {n: antes[n] for n in fica} and depois != antes
    if fez.startswith("está"):
        p.keyboard.type("Oi ")
        assert "Oi " in p.input_value("#motivo")                                             # o cursor continua no campo, e a letra não se perde
