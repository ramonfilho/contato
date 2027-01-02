"""Nenhuma tela esconde coluna, campo ou texto pela largura, num navegador de verdade, sem janela (24/12/2026).

Entrada: as telas do piloto sobre o banco de teste, com os textos mais compridos que o ar tem (o item do catálogo federal chega a 1.048 letras, e uma
palavra dele a 57), nos dois perfis, e o Chromium do Playwright. Nada sai para a rede: cada pedido é respondido aqui, pela própria tela.
O que acontece: cada tela abre em quatro larguras, e a medida procura tabela que rola para o lado, tabela que some e peça que sai da página.
Saída: a lista do que está cortado, que tem de ser vazia. O pedido também é conferido campo a campo, em seis larguras, com a letra de cada peça e com as listas abertas.
Sem o Playwright ou sem o Chromium instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import base64
import json
from urllib.parse import urlencode, urlsplit

import pytest
import re

from contato import acesso_do_piloto as acesso
from contato import chamadas_de_ia, db, fornecedores_na_tela, nuvem, processo_da_compra
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from tests.test_compras_para_escolher import _compra
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do Chromium
from tests.test_fornecedores_do_piloto import ALFA, SAUDE, _contrato, _de_fora
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO

playwright = pytest.importorskip("playwright.sync_api")
RAIZ = "https://tela.invalid"
CHAVE = "senha-de-teste-0001"
LARGURAS = {"computador comum": (1366, 768), "tela grande": (1920, 1080), "janela estreita": (1024, 768), "celular": (390, 844)}
CURTA = "BOLA FUTSAL"
LONGA = ("FILTRO DESIDRATADOR - ABASTECIMENTO COMBUSTIVEL, MATERIAL: CHAPA FERRO , TIPO CONDUTOR: ENCANAMENTO GALVANIZADO 1 1/2 POLEGADA , " * 9)[:990] + " " + "X" * 57
OBJETO = "Registro de preços para futura e eventual contratação de empresa especializada na prestação de serviços de manutenção preventiva e corretiva " * 3
NOME = "Associação Comunitária dos Trabalhadores em Materiais Recicláveis do Município de Contagem e Região Metropolitana"
PESSOA = "Maria Aparecida de Oliveira Nascimento Albuquerque"

# O que a pessoa não consegue ver sem rolar para o lado, ou não consegue ver de jeito nenhum
CORTES = """() => {
  const visivel = e => { const c = e.getBoundingClientRect(); return c.width > 0 && c.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const nome = e => e.tagName.toLowerCase() + (e.className && e.className.baseVal === undefined ? '.' + e.className : '') + ' ' + (e.innerText || e.name || '').slice(0, 40);
  const achados = [];
  document.querySelectorAll('.responsive, .ui-rola').forEach(e => { if (visivel(e) && e.scrollWidth > e.clientWidth + 1)
    achados.push('tabela rola para o lado: ' + e.getAttribute('aria-label') + ' ' + e.scrollWidth + ' em ' + e.clientWidth); });
  document.querySelectorAll('table').forEach(e => { if (e.closest('details:not([open])') || visivel(e)) return;
    const cartoes = e.closest('.br-table').nextElementSibling;
    if (!(cartoes && cartoes.matches('.cartoes-celular') && visivel(cartoes))) achados.push('tabela some: ' + e.closest('.responsive').getAttribute('aria-label')); });
  document.querySelectorAll('form .responsive, .topo .nome').forEach(e => { if (visivel(e) && ((e.scrollHeight > e.clientHeight + 1 && getComputedStyle(e).overflowY !== 'visible') || e.getBoundingClientRect().top + scrollY < 0))
    achados.push('corta embaixo: ' + nome(e)); });
  if (document.documentElement.scrollWidth > innerWidth + 1) achados.push('a página rola para o lado: ' + document.documentElement.scrollWidth);
  document.querySelectorAll('main *').forEach(e => { if (e.closest('.sr-only, svg, .responsive, details:not([open]) > :not(summary)') || !visivel(e)) return;
    if (e.getBoundingClientRect().right > innerWidth + 1) achados.push('sai da página: ' + nome(e));
    if (getComputedStyle(e).clipPath === 'inset(50%)') return;      // texto só para quem ouve a tela, como o nome das etapas no celular
    if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible' && !e.matches('input, select, textarea')) achados.push('texto cortado: ' + nome(e)); });
  return achados;
}"""


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    for email, papel, secretaria, custo in (("central@teste.invalid", "central", None, True), ("saude@teste.invalid", "secretaria", "saude", False)):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=email, nome=PESSOA, papel=papel, secretaria=secretaria, senha_clara=CHAVE,
                             **({"ve_custo": True} if custo else {}))
    for codigo, descricao in ((1, CURTA), (2, "BOLA FUTSAL " + LONGA)):
        conexao.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                        "VALUES ('material', %s, %s, 1, 'GRUPO', 'ativo', '2026-12-20')", (codigo, descricao))
    with db.escrever(conexao):
        _contrato(conexao, "CT-1", SAUDE, NOME, ALFA, 47813022.22, objeto=OBJETO)
    chamadas_de_ia.gravar(conexao, dict(tarefa="ler_plano", modelo="claude-haiku-5-5", uso={"entrada": 100, "saida": 10, "cache_lidos": 0, "cache_escritos": 0},
                                        custo=0.0125, lote=False, itens=1, inicio=db.agora_iso(), passo="ler_plano", documento="termo de referência 2026",
                                        tipo="leitura"))
    for n in (1, 2, 3):
        _compra(conexao, n, OBJETO + str(n))
    yield conexao
    conexao.close()


class Telas:
    """O navegador numa largura e num perfil. Cada pedido é respondido pela tela, com o cookie da sessão."""

    def __init__(self, navegador, con, perfil, largura):  # noqa: F811
        self.fonte, self.email = tela.fonte_direta(con), f"{perfil}@teste.invalid"
        r = tela.tratar({"rawPath": f"{BASE}/entrar", "body": urlencode({"email": self.email, "senha": CHAVE}), "requestContext": {"http": {"method": "POST"}}},
                        self.fonte, SEGREDO, BASE)
        self.cookie = next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "=")).split(";")[0]
        self.pg = navegador.new_context(locale="pt-BR", viewport=dict(zip(("width", "height"), largura)), reduced_motion="reduce").new_page()
        self.pg.set_default_timeout(10_000)
        self.vai = ""
        self.pg.route("**/*", self._responder)

    def _responder(self, rota):
        pedido, partes = rota.request, urlsplit(rota.request.url)
        if pedido.url == self.vai:
            rota.fulfill(status=200, content_type="text/html", body=f"<p>vai para {self.vai.removeprefix(RAIZ)}</p>")
            return
        sem_sair = {k: v for k, v in pedido.headers.items() if k == "x-requested-with"}      # o formulário com senha envia sem sair da página, e ela mesma abre o endereço
        r = tela.tratar({"rawPath": partes.path, "rawQueryString": partes.query, "body": pedido.post_data or "", "headers": sem_sair,
                         "requestContext": {"http": {"method": pedido.method}}, "cookies": [self.cookie]}, self.fonte, SEGREDO, BASE)
        if r["statusCode"] == 303:      # o navegador seguiria o endereço pela rede, fora do teste
            rota.fulfill(status=200, content_type="text/html", body=f"<p>vai para {r['headers']['location']}</p>")
            return
        if sem_sair and pedido.method == "POST" and r["statusCode"] == 200 and r["body"].startswith('{"ir"'):
            self.vai = RAIZ + json.loads(r["body"])["ir"]
        dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
        rota.fulfill(status=r["statusCode"], headers=r["headers"], body=dados)

    def abrir(self, rota):
        self.pg.goto(f"{RAIZ}{BASE}{rota}")

    def continua_o_pedido(self):
        """O Novo pedido abre sempre vazio, e o que ficou pela metade volta pelo Continuar da lista Compras (02/01/2027)."""
        self.abrir("/compras")
        self.pg.locator("[data-pela-metade]").get_by_role("link", name=re.compile("Continuar o pedido")).first.click()
        self.pg.wait_for_url(re.compile(r"/pedido(\?|$)"))

    def cortes(self):
        return self.pg.evaluate(CORTES)


@pytest.fixture(params=list(LARGURAS))
def largura(request):
    return LARGURAS[request.param]


LARGURAS_DO_PEDIDO = {**LARGURAS, "1280": (1280, 800), "1440": (1440, 900)}
# Na tabela do pedido e nas listas que abrem: a letra menor que a do resto da página, e o texto que não cabe no lugar dele
LETRAS_E_CAMPOS = """() => {
  const achados = [], regua = document.createElement('canvas').getContext('2d');
  const nome = e => e.tagName.toLowerCase() + '#' + e.id + ' ' + (e.value || e.textContent).slice(0, 40);
  document.querySelectorAll('form[data-pedido] :is(.tabela-plano *, .lista-que-abre, .lista-que-abre *)').forEach(e => {
    const c = e.getBoundingClientRect(), campo = e.matches('input, select, textarea, button');
    const cabeca = e.closest('thead');      // na janela estreita ela só existe para quem ouve a tela
    if (!c.width || !c.height || e.closest('.sr-only, svg, .ui-fora') || (cabeca && getComputedStyle(cabeca).position === 'absolute') || !(campo || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))) return;
    const letra = getComputedStyle(e);
    if (parseFloat(letra.fontSize) < 16) achados.push('letra de ' + letra.fontSize + ': ' + nome(e));
    if (c.left < 0 || c.right > innerWidth + 1) achados.push('sai da janela: ' + nome(e));
    if (e.scrollWidth > e.clientWidth + 1 && !e.matches('summary, option, label')) achados.push('corta de lado: ' + nome(e));
    if (e.matches('textarea, button') && e.scrollHeight > e.clientHeight + 1) achados.push('corta embaixo: ' + nome(e));
    const lista = e.uiSelect || (e.matches('select:not(.ui-fora)') ? e : null);      // a unidade se escolhe escrevendo, num campo do pacote de interface
    if (lista) { regua.font = letra.font; const sobra = e.clientWidth - parseFloat(letra.paddingLeft) - parseFloat(letra.paddingRight);
      [...lista.options].forEach(o => { if (regua.measureText(o.text).width > sobra) achados.push('a unidade não cabe: ' + o.text); }); }
  });
  return achados;
}"""


@pytest.mark.parametrize("largura", list(LARGURAS_DO_PEDIDO))
@pytest.mark.parametrize("perfil", ["central", "saude"])
def test_no_pedido_a_letra_tem_16_pontos_e_nada_corta_nem_na_lista_que_abre(navegador, con, perfil, largura):  # noqa: F811
    """Ramon, 26/12/2026: "A fonte da coluna item do catálogo federal, especialmente do dropdown em si, [...] estão pequenas demais"."""
    t = Telas(navegador, con, perfil, LARGURAS_DO_PEDIDO[largura])
    t.abrir("/pedido")
    conferir = lambda: t.cortes() + t.pg.evaluate(LETRAS_E_CAMPOS)  # noqa: E731
    assert conferir() == []
    if perfil == "central":
        t.pg.click("#pd-secretaria-campo")
        assert t.pg.locator("#pd-secretaria-opcoes li:visible").count() == 31 and conferir() == []
        t.pg.keyboard.type("previdência")                                                # o nome mais comprido do cadastro
        t.pg.keyboard.press("Enter")
        assert [c for c in conferir() if t.pg.viewport_size["width"] >= 1280 or "#pd-secretaria-campo" not in c] == []      # na janela estreita as 83 letras dele rolam no campo
        t.pg.locator("#pd-secretaria-campo").fill("saúde")
    pedido = {1: ("bola futsal", CURTA), 2: ("filtro desidratador", LONGA), 3: ("cadeira giratória com braço e regulagem de altura para o atendimento", None), 4: ("9" * 40, None), 5: ("bola", CURTA)}
    for n, (texto, _) in pedido.items():
        t.pg.fill(f"#t_{n}", texto)
        t.pg.fill(f"#n_{n}", "1.000.000")
        t.pg.select_option(f"#u_{n}", "metro quadrado")
    for n, (_, item) in pedido.items():      # o item aparece na linha sem clique, inteiro, ou o aviso de que o catálogo não o tem
        if item:
            playwright.expect(t.pg.locator(f"#i_{n}-campo")).to_be_visible()
            assert " ".join(item.split()[-3:]) in " ".join(t.pg.locator(f"#i_{n}-campo").inner_text().split())
        else:
            playwright.expect(t.pg.locator(f"tr[data-linha='{n}'] [data-item] p").first).to_have_text(f"{visual.NAO_ACHAMOS} {visual.SEGUE_SOZINHO}")
    assert conferir() == []
    for n in (1, 5):
        t.pg.click(f"#i_{n}-campo")
        lista = t.pg.locator(f"#i_{n}-opcoes")
        playwright.expect(lista).to_be_visible()
        assert LONGA[-57:] in lista.inner_text() and conferir() == [] and lista.bounding_box()["width"] >= min(320, t.pg.viewport_size["width"] - 120)
        assert t.pg.viewport_size["height"] + 1 >= lista.bounding_box()["y"] + lista.bounding_box()["height"] and lista.bounding_box()["y"] >= 64      # inteira na janela, abaixo do alto
        t.pg.keyboard.press("Escape")
    t.pg.click("tr[data-linha='2'] summary")
    t.pg.fill("#p_2", "bola")
    t.pg.press("#p_2", "Enter")
    playwright.expect(t.pg.locator("tr[data-linha='2'] [data-trocou]")).to_be_visible()
    t.pg.click("tr[data-linha='3'] summary")
    t.pg.fill("#p_3", "z" * 60)
    t.pg.press("#p_3", "Enter")
    playwright.expect(t.pg.locator("tr[data-linha='3'] [data-recado]")).to_contain_text("Não achamos")
    assert t.cortes() == [] and [c for c in t.pg.evaluate(LETRAS_E_CAMPOS) if "#p_3" not in c] == []


def test_as_outras_telas_do_ar_nao_escondem_nada(navegador, con, largura, monkeypatch):  # noqa: F811
    monkeypatch.setenv(fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setenv(parecidas.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    de_fora = {"chave": "20669834000100-1-000041/2026", "objeto": OBJETO, "orgao": NOME, "municipio": "Ituiutaba", "uf": "MG", "forma": "dispensa"}
    respostas = {"contratos_de_fora.da_empresa": {**_de_fora(), "contratos": [{**_de_fora()["contratos"][0], "objeto": OBJETO, "orgao": NOME}]},
                 "edital_de_fora.sugerir": {"situacao": "encontradas", "compras": [{**de_fora, "relacao": "igual"}]},
                 "edital_de_fora.conferidas": {"tem": {de_fora["chave"]: True}, "falharam": []}}
    monkeypatch.setattr(nuvem, "invocar", lambda funcao, evento, **k: {"ok": True, "resultado": respostas[evento["op"]]})
    monkeypatch.setattr(nuvem, "disparar", lambda *a: None)
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: (None, {}))
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: {"escolha": None, "custo_usd": 0.0})
    central = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    processo = processo_da_compra.abrir(con, central, sistema="edital-com-ia", secretaria="saude", referencia="PROCESSO 0123/2026-PMC", titulo=OBJETO[:200])["id"]
    t, achados = Telas(navegador, con, "central", largura), {}
    for rota in ("/", "/processos", "/usuarios", "/fornecedores", f"/fornecedores?empresa={ALFA}", "/custo-ia", "/busca?q=manuten",
                 f"/compras-parecidas?processo={processo}&tipo=termo_de_referencia", "/nao-existe"):
        t.abrir(rota)
        for d in t.pg.locator("main details").all() if rota == "/fornecedores" else ():
            d.locator("summary").click()
            playwright.expect(t.pg.get_by_role("heading", name="Em outros órgãos")).to_be_visible()
        if rota.startswith("/compras-parecidas"):
            playwright.expect(t.pg.locator("#de-fora li.compra")).to_have_count(1)
            for resumo in t.pg.locator("main details summary").all()[::3]:
                resumo.click()
        # o cartão da compra corta o objeto em 2 linhas de propósito, e o texto inteiro está em Abrir esta compra
        achados[rota] = [c for c in t.cortes() if c]
    assert "\n".join(f"{r} {c}" for r, cs in achados.items() for c in cs) == ""


# a janela de 1366 com zoom de 125% tem 1093 pontos de largura, e a barra de rolagem do Windows toma 17
@pytest.mark.parametrize("pontos", [1024, 1093, 1076, 1366])
def test_o_botao_sair_cabe_na_janela_com_a_secretaria_de_nome_mais_comprido(navegador, con, pontos):  # noqa: F811
    comprida = max(acesso.carregar_cadastro()["secretarias"], key=lambda s: len(s["nome"]))
    acesso.criar_usuario(con, prefeitura="contagem", email="comprida@teste.invalid", nome=PESSOA, papel="secretaria", secretaria=comprida["slug"], senha_clara=CHAVE)
    t = Telas(navegador, con, "comprida", (pontos, 614))
    t.abrir("/pedido")
    sair = t.pg.locator(".sair").bounding_box()
    assert sair["x"] + sair["width"] <= pontos and t.cortes() == []


@pytest.mark.parametrize("perfil", ["central", "saude"])
@pytest.mark.parametrize("pontos", [1024, 1093])
def test_o_botao_de_abrir_a_compra_aparece_com_palavra_comprida_no_titulo(navegador, con, perfil, pontos):  # noqa: F811
    central = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    processo_da_compra.abrir(con, central, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="FILTRO " + "X" * 57)
    t = Telas(navegador, con, perfil, (pontos, 614))
    t.abrir("/processos")
    assert t.cortes() == []
    linha = t.pg.locator(".linha-compra")
    caixa, botoes = linha.bounding_box(), [linha.get_by_role("link", name=nome, exact=True) for nome in ("Continuar a compra", "Etapas, responsável e prazo", "Histórico", "Documentos")]
    for botao in botoes:      # o principal e os três painéis da lista (Ramon, 02/01/2027, pontos 74.2 a 74.4)
        link = botao.bounding_box()
        assert caixa["x"] <= link["x"] and link["x"] + link["width"] <= caixa["x"] + caixa["width"]
