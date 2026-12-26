"""Nenhuma tela esconde coluna, campo ou texto pela largura, num navegador de verdade, sem janela (24/12/2026).

Entrada: as telas do piloto sobre o banco de teste, com os textos mais compridos que o ar tem (o item do catálogo federal chega a 1.048 letras, e uma
palavra dele a 57), nos dois perfis, e o Chromium do Playwright. Nada sai para a rede: cada pedido é respondido aqui, pela própria tela.
O que acontece: cada tela abre em quatro larguras, e a medida procura tabela que rola para o lado, tabela que some e peça que sai da página.
Saída: a lista do que está cortado, que tem de ser vazia. O pedido também é conferido campo a campo, com 1 e com 5 linhas.
Sem o Playwright ou sem o Chromium instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import base64
from urllib.parse import urlencode, urlsplit

import pytest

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
  document.querySelectorAll('.responsive').forEach(e => { if (visivel(e) && e.scrollWidth > e.clientWidth + 1)
    achados.push('tabela rola para o lado: ' + e.getAttribute('aria-label') + ' ' + e.scrollWidth + ' em ' + e.clientWidth); });
  document.querySelectorAll('table').forEach(e => { if (e.closest('details:not([open])') || visivel(e)) return;
    const cartoes = e.closest('.br-table').nextElementSibling;
    if (!(cartoes && cartoes.matches('.cartoes-celular') && visivel(cartoes))) achados.push('tabela some: ' + e.closest('.responsive').getAttribute('aria-label')); });
  document.querySelectorAll('form .responsive, .topo .nome').forEach(e => { if (visivel(e) && (e.scrollHeight > e.clientHeight + 1 || e.getBoundingClientRect().top + scrollY < 0))
    achados.push('corta embaixo: ' + nome(e)); });
  if (document.documentElement.scrollWidth > innerWidth + 1) achados.push('a página rola para o lado: ' + document.documentElement.scrollWidth);
  document.querySelectorAll('main *').forEach(e => { if (e.closest('.sr-only, svg, .responsive') || !visivel(e)) return;
    if (e.getBoundingClientRect().right > innerWidth + 1) achados.push('sai da página: ' + nome(e));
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
        self.pg.route("**/*", self._responder)

    def _responder(self, rota):
        pedido, partes = rota.request, urlsplit(rota.request.url)
        r = tela.tratar({"rawPath": partes.path, "rawQueryString": partes.query, "body": pedido.post_data or "",
                         "requestContext": {"http": {"method": pedido.method}}, "cookies": [self.cookie]}, self.fonte, SEGREDO, BASE)
        if r["statusCode"] == 303:      # o navegador seguiria o endereço pela rede, fora do teste
            rota.fulfill(status=200, content_type="text/html", body=f"<p>vai para {r['headers']['location']}</p>")
            return
        dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
        rota.fulfill(status=r["statusCode"], headers=r["headers"], body=dados)

    def abrir(self, rota):
        self.pg.goto(f"{RAIZ}{BASE}{rota}")

    def cortes(self):
        return self.pg.evaluate(CORTES)


@pytest.fixture(params=list(LARGURAS))
def largura(request):
    return LARGURAS[request.param]


@pytest.mark.parametrize("linhas", [1, 5])
@pytest.mark.parametrize("texto", ["bola futsal", "filtro desidratador"])
@pytest.mark.parametrize("perfil", ["central", "saude"])
def test_no_pedido_o_item_do_catalogo_e_a_troca_aparecem_inteiros(navegador, con, perfil, largura, texto, linhas):  # noqa: F811
    t = Telas(navegador, con, perfil, largura)
    t.abrir("/pedido")
    assert t.cortes() == []
    if perfil == "central":
        t.pg.select_option("#pd-secretaria", "saude")
    for n in range(1, linhas + 1):
        t.pg.fill(f"#t_{n}", texto)
        t.pg.fill(f"#n_{n}", "16")
    playwright.expect(t.pg.get_by_text("Escreva o que você precisa e a quantidade.")).to_be_visible()
    for n in range(1, linhas + 1):      # o item aparece na linha sem clique
        playwright.expect(t.pg.locator(f"select#i_{n}")).to_be_visible()
    assert t.cortes() == []
    for n in range(1, linhas + 1):
        item, troca = t.pg.locator(f"#i_{n}"), t.pg.locator(f"#b_{n}")
        inteiro = " ".join(item.locator("option:checked").inner_text().split())
        assert item.bounding_box()["width"] >= 200 and troca.bounding_box()["width"] >= 120
        embaixo = t.pg.locator(f"[data-item-de='i_{n}']")
        if texto == "bola futsal":
            assert not embaixo.is_visible() and len(inteiro) * 9 < item.bounding_box()["width"]      # cabe na lista fechada
        else:      # a lista fechada mostra só o começo: o texto inteiro fica embaixo dela
            assert LONGA[-57:] in inteiro and " ".join(embaixo.inner_text().split()) == inteiro
    if texto == "bola futsal":      # trocar na lista troca o texto de baixo
        t.pg.select_option("#i_1", "material:2")
        assert LONGA[-57:] in t.pg.locator("[data-item-de='i_1']").inner_text() and t.cortes() == []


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
def test_o_link_das_compras_parecidas_aparece_com_palavra_comprida_no_titulo(navegador, con, perfil, pontos):  # noqa: F811
    central = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    processo_da_compra.abrir(con, central, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="FILTRO " + "X" * 57)
    t = Telas(navegador, con, perfil, (pontos, 614))
    t.abrir("/processos")
    assert t.cortes() == []
    link, caixa = t.pg.locator("td a", has_text="Compras parecidas").bounding_box(), t.pg.locator(".responsive").bounding_box()
    assert link["x"] + link["width"] <= caixa["x"] + caixa["width"]
