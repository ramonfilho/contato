"""Uma compra inteira, do pedido até o edital pronto para publicar, clicando nos botões da página, com o sistema rodando no computador (27/12/2026).

Entrada: o site de teste (tests/site_da_compra_apoio.py), o banco de teste e o navegador do Playwright, no motor do Safari (WebKit) ou do Chrome (Chromium), escolhido por
CONTATO_TESTE_NAVEGADOR. As larguras são 1280 e 1800.
O que acontece: a secretaria e o setor de compras, cada um na sua sessão, levam a compra pelas 9 etapas. Em cada página o teste procura botão morto (caminho que não abre), volta
errada (o Voltar que não leva à página de onde a pessoa veio) e peça cortada (a página que passa da janela, ou o texto que não cabe na caixa dele).
Saída: a compra na etapa 9, e a lista dos defeitos, que tem de ser vazia. CONTATO_FOTOS guarda uma foto de cada página na pasta que ela disser.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado."""
from __future__ import annotations

import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import db, fonte_do_dinheiro, orcamento_da_prefeitura, regras_do_edital, tela_da_compra, verba_da_compra
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from tests import medidas_de_mentira
from tests.site_da_compra_apoio import CHAVE, Site, cadastrar
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_fonte_do_dinheiro import PARECIDOS, SO_NUMEROS
from tests.test_pedido_pelo_catalogo import semear_catalogo

playwright = pytest.importorskip("playwright.sync_api")

# o que passa da janela, ou não cabe na própria caixa. A tabela e o quadro podem rolar dentro deles, e quem rola não conta
CORTES = """() => {
  const saida = [], largura = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > largura + 1) saida.push('a pagina passa da janela em ' + (document.documentElement.scrollWidth - largura) + ' pontos');
  const rola = (e) => { for (let p = e.parentElement; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowX)) return true; return false; };
  // o que só quem ouve a tela recebe: no celular, o cabeçalho das tabelas e o nome das etapas ficam numa caixa de um ponto
  const soParaOuvir = (e) => { for (let p = e; p && p.id !== 'conteudo'; p = p.parentElement) { const q = p.getBoundingClientRect(); if (q.width <= 1 && q.height <= 1) return true; } return false; };
  document.querySelectorAll('#conteudo *').forEach((e) => {
    const c = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (!c.width || !c.height || s.visibility === 'hidden' || e.closest('svg') || e.closest('.sr-only') || e.closest('[hidden]') || soParaOuvir(e) || rola(e)) return;
    if (c.right > largura + 1 || c.left < -1) saida.push(e.tagName + '.' + e.className + ' sai da janela');
    const caixa = e.parentElement.closest('.bloco,.proximo,.aprovar,.texto,.linha-compra,.fim-do-documento,.barra-da-leitura,.etapas,.fita,.area-tabela');
    if (caixa && c.right > caixa.getBoundingClientRect().right + 1) saida.push(e.tagName + ' passa da caixa: ' + e.textContent.trim().slice(0, 40));
    if (/BUTTON|A|TH|TD|H1|H2|LABEL/.test(e.tagName) && s.overflow === 'hidden' && s.textOverflow !== 'ellipsis' && e.scrollWidth > e.clientWidth + 1) saida.push(e.tagName + ' corta: ' + e.textContent.trim().slice(0, 40));
  });
  return [...new Set(saida)].slice(0, 6);
}"""


# O motor do Safari escreve isto como erro quando a pessoa sai da página com um pedido dela ainda no meio. Em 28/12/2026 aconteceu em 1 de 5 rodadas, no /completar, sem defeito na página.
PEDIDO_CORTADO = "due to access control checks"


class Pessoa:
    """Uma pessoa com a sessão dela. Toda página que ela abre passa pela conferência."""

    def __init__(self, navegador, site, quem, largura, defeitos):  # noqa: F811
        self.site, self.quem, self.defeitos, self.vistos, self.largura = site, quem, defeitos, set(), largura
        self.ctx = navegador.new_context(viewport={"width": largura, "height": 800})
        self.pg = self.ctx.new_page()
        self.pg.set_default_timeout(12_000)
        # a troca de página com movimento que a página seguinte corta não é defeito: o motor do Chrome avisa, e nada se perde (tests/test_espera_no_navegador.py)
        self.pg.on("pageerror", lambda e: defeitos.append(f"{quem}: erro de script: {e}") if not any(m in str(e) for m in ("Transition was skipped", PEDIDO_CORTADO)) else None)
        # a foto do Playwright põe uma folha de estilo na página, e a política do site a recusa: esse aviso só existe quando há foto
        da_foto = lambda m: bool(os.environ.get("CONTATO_FOTOS")) and "apply a stylesheet" in m.text  # noqa: E731
        self.pg.on("console", lambda m: defeitos.append(f"{quem}: console: {m.text[:160]}") if m.type == "error" and not da_foto(m) else None)
        self.pg.goto(site.raiz + "/entrar")
        self.pg.fill("#email", f"{quem}@teste.invalid")
        self.pg.fill("#senha", CHAVE)
        self.pg.click("form button[type=submit]")
        self.pg.wait_for_url(re.compile(r"/compras/?$"))

    def clica(self, nome, dentro="#conteudo", exato=True, vai=""):
        alvo = self.pg.locator(dentro).get_by_role("link", name=nome, exact=exato).or_(self.pg.locator(dentro).get_by_role("button", name=nome, exact=exato)).locator("visible=true").first
        assert alvo.is_enabled(), f"{self.quem}: o botão {nome} está apagado"
        alvo.click()
        if vai:
            self.pg.wait_for_url(re.compile(vai))
        return self

    def espera(self, texto):
        self.pg.locator("#conteudo", has_text=texto).first.wait_for()
        return self

    def confere(self, onde):
        """Botão morto, volta errada e corte, em toda página nova."""
        self.pg.wait_for_load_state()
        cortes = self.pg.evaluate(CORTES)
        self.defeitos.extend(f"{self.quem}, {self.largura}, {onde}: {c}" for c in cortes)
        for href in self.pg.eval_on_selector_all("#conteudo a[href]", "l => l.map(a => a.href)"):
            caminho = href.split("#")[0]
            # o teste não sai para a internet: o portal nacional não atende a máquina do GitHub, e o link para ele esperava 30 segundos até cair
            if caminho in self.vistos or caminho == self.pg.url.split("#")[0] or urlsplit(caminho).netloc != urlsplit(self.pg.url).netloc:
                continue
            self.vistos.add(caminho)
            r = self.ctx.request.get(caminho, max_redirects=0)
            if r.status != 200:
                self.defeitos.append(f"{self.quem}, {onde}: o caminho {href} respondeu {r.status}")
        soltos = self.pg.eval_on_selector_all("#conteudo button:not([disabled])", "l => l.filter(b => !b.form && !b.hasAttribute('data-fecha') && !b.hasAttribute('data-copia') && !b.hasAttribute('data-copia-a-tabela') && !b.closest('[class*=ui-]')).map(b => b.textContent.trim())")
        self.defeitos.extend(f"{self.quem}, {onde}: o botão {s} não faz nada" for s in soltos)
        if pasta := os.environ.get("CONTATO_FOTOS"):
            Path(pasta).mkdir(parents=True, exist_ok=True)
            self.pg.wait_for_timeout(700)                                # a página termina de aparecer
            n = len(list(Path(pasta).glob("*.png"))) + 1
            self.pg.screenshot(path=f"{pasta}/{n:03d}_{self.largura}_{self.quem}_{re.sub(r'[^a-z0-9]+', '-', onde.lower())}.png", full_page=True)
        return self

    def volta_para(self, texto, endereco):
        """O Voltar leva à página de onde a pessoa veio."""
        self.pg.locator("a[data-de-volta]").first.wait_for(state="attached")
        dito = self.pg.locator("a[data-de-volta]").first.inner_text().strip()
        if dito != texto:
            self.defeitos.append(f"{self.quem}: o botão diz {dito} em vez de {texto}")
        self.pg.locator("#fim a[data-de-volta], .rodape-da-escolha a[data-de-volta]").first.click()
        self.pg.wait_for_url(re.compile(endereco))
        return self


@pytest.fixture
def site(novo_banco_url, monkeypatch):
    url = novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    db.migrar(con, compras_banco.PASTA)
    from contato import acesso_do_piloto
    acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
    semear_catalogo(con)
    cadastrar(con)
    con.close()
    s = Site(url, monkeypatch)
    yield s
    s.fecha()


def _cadastra_quem_aprova(navegador, site, central, largura, defeitos):  # noqa: F811
    """Criar o acesso e dizer o que a pessoa aprova são um formulário só."""
    central.pg.goto(site.raiz + "/usuarios")
    central.pg.fill("#u-nome", "Ana Lima")
    central.pg.fill("#u-email", "ana@teste.invalid")
    if central.pg.locator("select[name=secretaria]").first.is_visible():
        central.pg.locator("select[name=secretaria]").first.select_option("saude")
    else:
        central.pg.get_by_role("combobox").first.fill("Municipal de Saúde")
        central.pg.get_by_role("option", name=re.compile("Municipal de Saúde")).first.click()
    central.pg.fill("#u-senha", CHAVE)
    central.pg.fill("#u-senha2", CHAVE)
    for caixa in ("#u-aprova_estudo", "#u-aprova_termo"):
        central.pg.locator(f"label[for={caixa[1:]}]").click()
    central.confere("usuarios com quem aprova").clica("Cadastrar usuário")
    central.pg.locator("tr", has_text="ana@teste.invalid").get_by_text("Aprova: Estudo técnico e termo de referência").first.wait_for()
    central.confere("usuario cadastrado")
    return Pessoa(navegador, site, "ana", largura, defeitos)


def _diz_quem_pede(p, nome):
    """Na compra que o setor de compras abre, quem pede é uma pessoa da secretaria."""
    campo = p.pg.locator("[data-assunto=quem-pede]").get_by_role("combobox").first
    campo.fill(nome)
    p.pg.get_by_role("option", name=re.compile(nome)).first.click()


def _preenche_quem_pede(p, central):
    """O cargo e a matrícula que faltam no cadastro se escrevem na própria página."""
    if central:
        _diz_quem_pede(p, "Sara")
    for campo, valor in (("cargo", "Assistente"), ("matricula", "123")):
        if p.pg.locator(f"#quem_pede_{campo}").is_visible():
            p.pg.fill(f"#quem_pede_{campo}", valor)


def _abre_o_pedido(p, central, servico=False):
    """Novo pedido, e a página dele com tudo preenchido. A verba vem da lei do orçamento, e a compra que serve de modelo, das três que a página acha."""
    orcamento_da_prefeitura.carregar(p.site.con())
    p.site.con().commit()
    p.confere("lista vazia").clica("Novo pedido")
    p.pg.wait_for_url(re.compile("/pedido"))
    if central:
        p.pg.select_option("select[name=secretaria]", "saude") if p.pg.locator("select[name=secretaria]").is_visible() else _escolhe_a_secretaria(p)
    itens = (("limpeza predial", "12"),) if servico else (("papel sulfite a4 branco", "1.000"), ("papel toalha", "40"))
    for n, (texto, quantidade) in enumerate(itens, 1):
        p.pg.fill(f"#t_{n}", texto)
        p.pg.fill(f"#n_{n}", quantidade)
    p.pg.press(f"#n_{len(itens)}", "Tab")
    for n in range(1, len(itens) + 1):
        p.pg.locator(f"[name=i_{n}]").first.wait_for(state="attached")
    p.clica("Abrir pedido")
    p.pg.wait_for_url(re.compile(r"/completar\?processo="))
    p.confere("complete o pedido")
    if not p.pg.input_value("#endereco"):
        p.pg.fill("#endereco", "Rua Dois, 225, Centro")
    p.pg.locator("label[for=aconteceu-1]").click()
    _preenche_quem_pede(p, central)
    p.pg.locator("[name=dotacao][value^='1']:checked").wait_for(state="attached")
    p.pg.locator("[name=plano][value=sim]").check()
    p.pg.locator("[name=modelo_da_compra]:checked").wait_for(state="attached")          # as três compras de modelo chegam sozinhas, com a melhor já escolhida (contato/modelo_em_tres.py)
    p.confere("as tres de modelo")


def sem_estudo_na_base(site):  # noqa: F811
    """A compra antiga com o estudo serviria no lugar de um estudo novo (tests/test_estudo_da_compra_repetida.py), e aqui a etapa do estudo é percorrida."""
    site.con().execute("DELETE FROM parte_do_documento_da_compra WHERE tipo = 'estudo_tecnico'")
    site.con().commit()


def _abre_a_compra(p, central, site, servico=False):
    sem_estudo_na_base(site)
    _abre_o_pedido(p, central, servico)
    compra = int(re.search(r"processo=(\d+)", p.pg.url)[1])          # o valor é pequeno, e a licitação é que passa por todas as etapas
    site.chamar("compra.mudar_a_forma", {"usuario_id": site.con().execute("SELECT aberto_por FROM processo WHERE id = %s", (compra,)).fetchone()["aberto_por"], "processo_id": compra, "forma": "licitacao"})
    if central:      # a compra simples, sem pergunta do preço
        quem = site.con().execute("SELECT id FROM usuario ORDER BY id LIMIT 1").fetchone()["id"]
        site.con().execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) VALUES (%s, 'objeto', %s, '[]', 'O pedido já diz tudo.', "
                         "true, false, %s, %s)", (parse_qs(urlsplit(p.pg.url).query)["processo"][0], json.dumps(medidas_de_mentira.SIMPLES), quem, db.agora_iso()))
        site.con().commit()
    # a pesquisa do que muda o preço pode não ter terminado, e ninguém espera por ela. O mesmo clique confirma a compra que serve de modelo (31/12/2026)
    # a forma já está escolhida, e o clique leva direto à página do estudo. O nome da compra, no alto dela, leva à página da compra
    p.clica("Avançar para a próxima etapa", vai=r"/documento\?processo=\d+&tipo=estudo_tecnico").confere("o estudo por escrever")
    p.pg.locator(".fita a.nome").click()
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    p.espera("Antes de escrever o estudo técnico, confirme").confere("compra aberta")
    assert "Ainda não foi escolhido" not in p.pg.inner_text("#conteudo")
    assert "Etapa 3 de 9" in p.pg.inner_text(".fita") and p.pg.locator(".historico-da-compra li", has_text="Modelo escolhido").count()


@pytest.mark.parametrize("largura", [390, 1280])
def test_a_verba_escrita_no_texto_leva_ao_campo_e_todos_os_documentos_mudam(navegador, site, largura):  # noqa: F811
    """Quem escreve o código no documento cai no campo da verba com ele já marcado. Um clique guarda, e o documento inteiro diz a nova."""
    con, faz = site.con(), lambda op, **dados: site.chamar(op, dados)          # noqa: E731
    orcamento_da_prefeitura.carregar(con)
    velha, nova = [orcamento_da_prefeitura.codigo(dict(l)) + "." + l["fonte"] for l in con.execute("SELECT * FROM dotacao_do_orcamento WHERE unidade = '1131' AND natureza = '33903000' ORDER BY ordem LIMIT 2").fetchall()]
    da_pessoa = {"usuario_id": con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]}
    compra = faz("pedido.abrir", **da_pessoa, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])["id"]
    faz("complemento.ler", **da_pessoa, processo_id=compra)          # a pessoa passa pela página do pedido antes de escolher a verba, e é aí que as sugestões nascem
    assert faz("complemento.trocar_verba", **da_pessoa, processo_id=compra, dotacao={"codigos": [velha]})["feito"]
    faz("compras_para_escolher.escolher", **da_pessoa, processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[], texto_buscado="cadeira de rodas")
    escrito = faz("documento.comecar", **da_pessoa, processo_id=compra, tipo="estudo_tecnico")["documento_id"]
    faz("documento.partes", **da_pessoa, documento_id=escrito, redator="Redator de teste", partes=[{"ordem": n, "chave": f"p{n}", "titulo": t} for n, t in ((1, "A despesa"), (2, "O orçamento"))])
    for n in (1, 2):
        faz("documento.gravar_parte", **da_pessoa, documento_id=escrito, ordem=n, estado="pronta", texto=f"A despesa corre pela dotação {velha}, do orçamento do município.")
    faz("documento.terminar", **da_pessoa, documento_id=escrito)
    defeitos = []
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    p.pg.goto(f"{site.raiz}/documento?processo={compra}&tipo=estudo_tecnico&corrigir=1")
    caixa = p.pg.locator("#texto-1")
    assert velha in caixa.input_value()
    caixa.fill(caixa.input_value().replace(velha, nova))
    p.pg.locator("#corrigir-1").get_by_role("button", name="Salvar").click()
    p.pg.wait_for_url(re.compile("so=verba"))
    p.pg.get_by_text("Seu texto foi gravado.").first.wait_for()
    assert p.pg.locator(f'[data-lista-das-verbas] [data-verba="{nova}"]').is_visible()
    p.confere("o campo da verba")
    p.clica("Guardar a verba", vai=r"/documento\?processo=")
    p.pg.get_by_text("Verba guardada. Todos os documentos já saem com ela.").first.wait_for()
    texto = p.pg.inner_text("article.texto")
    assert texto.count(nova) == 2 and velha not in texto
    p.confere("o documento com a verba nova")
    assert [d for d in defeitos if not re.search(r": TH\b|: THEAD\b", d)] == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_o_ano_escrito_na_busca_nao_vira_fonte_e_a_pessoa_escolhe_na_lista(navegador, site, largura):  # noqa: F811
    """O código da lei com o ano do lado mostra as linhas que a lei tem para ele. O que não está na lei, e a outra fonte do mesmo código, pedem a fonte na lista oficial (31/12/2026)."""
    con, defeitos, codigo = site.con(), [], "1131.10.301.0016.2110.33903000"
    orcamento_da_prefeitura.carregar(con)
    con.commit()
    p = Pessoa(navegador, site, "saude", largura, defeitos)
    _abre_o_pedido(p, False)
    mais, achadas = p.pg.locator("[name=dotacao_mais]"), p.pg.locator("[data-achadas] [data-verba]")

    def procura(texto):
        if not p.pg.locator("#procura-a-verba").is_visible():
            p.pg.get_by_role("button", name="Acrescentar outra verba").click()
        p.pg.fill("#procura-a-verba", texto)
        return [x.split("~")[0] + ("~" if "~" in x else "") for x in achadas.evaluate_all("l => l.map(x => x.dataset.verba)")]
    p.pg.locator("[name=dotacao][value=outra]").check()
    da_lei = [f"{codigo}.{f}" for f in ("01500702", "21600000", "21621000")]
    for escrita in (codigo, f"{codigo}/2027", f"{codigo} - 2027", f"{codigo} 2027", f"{codigo} 31/12/2026", "1.13.1 10.301.0016.2110 339030 / 2027"):
        assert procura(escrita) == [*da_lei, f"{codigo}~"], escrita
    achadas.nth(1).get_by_role("button").click()          # a fonte da lei é um clique, e nada mais é perguntado
    assert mais.input_value() == da_lei[1] and not p.pg.locator("[data-lista-das-verbas] [data-fonte]").count()
    # o número parecido com fonte, como o do processo e o CEP, aparece na lista e nunca já escolhido (01/01/2027)
    fontes = p.pg.locator("[data-lista-das-verbas] [data-fonte]")
    for n, escrito in zip(SO_NUMEROS, PARECIDOS, strict=True):
        for do_codigo in (codigo, "1131.10.301.0016.2999.33903000"):
            procura(f"{do_codigo} - {escrito}")
            achadas.last.get_by_role("button").click()
            assert fontes.last.input_value() == "" and mais.input_value().endswith("~") and n not in mais.input_value().split("~")[-1], (do_codigo, escrito)
            assert fontes.last.locator(f"option[value='{n}']").count() == bool(fonte_do_dinheiro.oficial(n)), (do_codigo, escrito)
            p.pg.locator("[data-lista-das-verbas] [data-tira-a-verba]").last.click()
    assert mais.input_value() == da_lei[1]
    procura(f"{codigo} 1600")          # a da lei, escrita com quatro algarismos, vem marcada
    achadas.last.get_by_role("button").click()
    assert fontes.last.input_value() == da_lei[1].split(".")[-1]
    p.pg.locator("[data-lista-das-verbas] [data-tira-a-verba]").last.click()
    # a outra fonte do mesmo código: o número inteiro que ela escreveu está no alto da lista, e ela o escolhe
    procura(f"{codigo}.22600000")
    achadas.last.get_by_role("button").click()
    assert fontes.first.input_value() == "" and fontes.first.locator("optgroup").first.get_attribute("label") == "A que você escreveu"
    fontes.first.select_option("22600000")
    assert mais.input_value() == f"{da_lei[1]}|{codigo}~22600000"
    fora = "1131.10.301.0016.2999.33903000"
    assert procura(f"{fora}/2027") == [f"{fora}/2027~"] and "não está na lei do orçamento" in p.pg.inner_text("[data-achadas]")
    achadas.first.get_by_role("button").click()
    assert fontes.last.input_value() == "" and "Este código não está na lei" in p.pg.inner_text("[data-lista-das-verbas]")
    p.confere("a fonte na lista")
    fontes.last.select_option("1600")
    assert mais.input_value().endswith("~1600")
    p.clica("Avançar para a próxima etapa", vai="^(?!.*completar)")
    valor = con.execute("SELECT valor FROM complemento_do_pedido WHERE assunto = 'dotacao' AND confirmado ORDER BY id DESC LIMIT 1").fetchone()["valor"]
    assert verba_da_compra.codigos(valor) == [da_lei[1], f"{codigo}.22600000", f"{fora}.1600"]
    assert not defeitos, "\n".join(defeitos)


def _escolhe_a_secretaria(p):
    campo = p.pg.get_by_role("combobox").first
    campo.fill("Saúde")
    p.pg.get_by_role("option", name=re.compile("Saúde")).first.click()


def _troca_o_modelo(p):
    """Quem quer outra compra de modelo a troca na etapa Modelo."""
    p.clica("Modelo", dentro=".etapas", exato=False)
    p.pg.wait_for_url(re.compile("/compras-parecidas"))
    p.confere("o modelo escolhido").clica("Trocar")


def _o_servico_segue_sem_modelo(p):
    """As compras de Contagem no banco de teste são de papel, e o juiz de teste fica sempre com a primeira. A pessoa troca, e segue sem modelo na limpeza predial."""
    _troca_o_modelo(p)
    p.pg.get_by_role("button", name="Escrever sem modelo").first.wait_for()
    p.confere("modelo do serviço").clica("Escrever sem modelo", vai=r"/compra\?processo=")
    p.espera("Antes de escrever o estudo técnico, confirme").confere("modelo escolhido")


def _segue_sem_modelo(p):
    _troca_o_modelo(p)
    # escrever sem modelo vem depois das compras que existem, e no computador está na janela sem a pessoa rolar a página. No celular as compras sozinhas já passam da janela
    p.pg.locator(".compras-parecidas .compra").first.wait_for()
    sem_modelo = p.pg.get_by_role("button", name="Escrever sem modelo").first.bounding_box()
    assert p.pg.evaluate("window.scrollY") == 0 and (p.largura < 1280 or sem_modelo["y"] + sem_modelo["height"] <= 800), sem_modelo
    ordem = p.pg.eval_on_selector_all(".compras-parecidas .compra, .rodape-da-escolha", "l => l.map(e => e.className)")
    assert len(ordem) >= 2 and "rodape-da-escolha" in ordem[-1] and not any("rodape-da-escolha" in o for o in ordem[:-1]), ordem
    p.confere("modelo").volta_para("Voltar para a compra", r"/compra\?processo=")
    _troca_o_modelo(p)
    p.clica("Escrever sem modelo")
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    p.espera("Antes de escrever o estudo técnico, confirme").confere("modelo escolhido")


def _escolhe_a_parecida(p):
    _troca_o_modelo(p)
    p.pg.locator(".compras-parecidas .compra").first.wait_for()
    p.confere("compras parecidas").clica("Continuar com esta", vai=r"/compra\?processo=")
    p.espera("Antes de escrever o estudo técnico, confirme").confere("modelo escolhido")
    p.pg.locator("#modelo-da-compra", has_text=re.compile("papel", re.I)).wait_for()


def _escreve(p, botao):
    """Manda escrever e confere que o tempo dito é o que passou no relógio."""
    if "Confirmar" not in botao:          # no estudo, a forma e o tipo se confirmam na página da compra, e o mesmo clique manda escrever (ponto 73.7)
        p.clica("Continuar")
        p.pg.wait_for_url(re.compile("/documento"))
        p.confere("antes de escrever")
    antes = time.monotonic()
    p.clica(botao, exato=False, vai="/documento")
    p.espera("O sistema está escrevendo.").confere("escrevendo")
    p.pg.locator("text=/Escrito em/").first.wait_for(timeout=60_000)
    passou = time.monotonic() - antes
    dito = p.pg.locator(".br-message .message-title").first.inner_text()
    segundos = sum(int(n) * (60 if u.startswith("min") else 1) for n, u in re.findall(r"(\d+) (minuto|segundo)", dito))
    if abs(segundos - passou) > 4:
        p.defeitos.append(f"a tela diz {dito}, e no relógio passaram {passou:.0f} segundos")
    p.confere("documento escrito")


def _corrige(p, ordem, texto):
    p.pg.click(f"#parte-{ordem} [data-abre]")
    p.pg.fill(f"#texto-{ordem}", texto)
    with p.pg.expect_navigation(url=re.compile("feito=corrigiu")):       # o endereço de antes também é o do documento: sem esperar a página nova, o clique seguinte caía na velha e se perdia
        p.pg.click(f"#corrigir-{ordem} button[type=submit]")
    p.pg.locator(f"#parte-{ordem}", has_text=texto[:30]).wait_for()


def _envia(p):
    p.clica(p.pg.locator("#fim form button.primary").first.inner_text().strip(), dentro="#fim")
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))


def _painel(p, numero, nome):
    """Um dos três botões que abrem embaixo da compra, na própria lista (02/01/2027)."""
    p.pg.goto(p.site.raiz + "/compras")
    p.pg.locator(f"#compra-{numero}").get_by_role("link", name=nome, exact=True).click()
    p.pg.locator(f"#compra-{numero} .painel").wait_for()


def _abre_da_lista(p):
    p.pg.goto(p.site.raiz + "/compras")
    p.confere("lista").pg.locator(".linha-compra a.br-button").first.click()          # Continuar já abre a etapa, e o nome da compra, no alto dela, leva à página da compra
    p.pg.wait_for_url(re.compile(r"processo="))
    if "/compra?" not in p.pg.url:
        p.pg.locator(".fita a.nome").click()
        p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    return p.confere("compra")


def _valor_da_compra(p):
    """O valor da compra aberta na página, lido no banco e escrito como a página o escreve."""
    quem = p.site.con().execute("SELECT id FROM usuario WHERE email = %s", (f"{p.quem}@teste.invalid",)).fetchone()["id"]
    return visual.reais(Decimal(p.site.chamar("precos.ler", {"usuario_id": quem, "processo_id": int(re.search(r"processo=(\d+)", p.pg.url)[1])})["total"]))


@pytest.mark.parametrize("quem_abre, servico, largura", [
    ("saude", False, 390), ("saude", False, 1280), ("saude", False, 1800), ("central", False, 390), ("central", False, 1280), ("central", False, 1800),
    ("saude", True, 1800), ("central", True, 1280)], ids=lambda v: {False: "material", True: "servico"}.get(v, str(v)) if isinstance(v, bool) else str(v))
def test_a_compra_inteira_pelos_botoes_da_pagina(navegador, site, quem_abre, servico, largura):  # noqa: F811
    defeitos: list[str] = []
    central = Pessoa(navegador, site, "central", largura, defeitos)
    dela = Pessoa(navegador, site, "saude", largura, defeitos) if quem_abre == "saude" else central
    # na compra que a secretaria abre, quem aprova o estudo e o termo é uma pessoa nomeada na tela Usuários. Na outra, ninguém foi nomeado, e aprova o setor de compras
    aprova = _cadastra_quem_aprova(navegador, site, central, largura, defeitos) if quem_abre == "saude" else central
    central.pg.goto(site.raiz + "/compras")
    _abre_a_compra(dela, quem_abre == "central", site, servico)
    (_o_servico_segue_sem_modelo if servico else _segue_sem_modelo if quem_abre == "saude" else _escolhe_a_parecida)(dela)

    # o responsável e o prazo, no painel da lista
    numero, da_compra = re.search(r"processo=(\d+)", dela.pg.url)[1], dela.pg.url
    _painel(dela, numero, "Etapas, responsável e prazo")
    dela.pg.click(f"#etapa-{numero}-estudo-tecnico [data-abre]")
    dela.pg.fill(f"#resp-{numero}-estudo-tecnico", "Sara Almeida")
    dela.pg.fill(f"#prazo-{numero}-estudo-tecnico", "30/12/2026")
    dela.pg.click(f"#campos-{numero}-estudo-tecnico button[type=submit]")
    dela.pg.locator(f"#etapa-{numero}-estudo-tecnico .resp", has_text="Sara Almeida").wait_for()
    dela.confere("responsavel e prazo").pg.goto(da_compra)

    # o estudo técnico: escreve, corrige, escreve uma parte de novo, envia, volta com o motivo e é aprovado
    _escreve(dela, "Confirmar e escrever o estudo técnico")
    _corrige(dela, 4, "A despesa corre por conta do orçamento da saúde.")          # o código da verba não se escreve aqui: ele tem o campo dele
    with dela.pg.expect_navigation(url=re.compile("#parte-2$")):         # a página de antes também diz "Escrito em", e o Enviar clicado nela se perdia quando a nova chegava
        dela.pg.click("#parte-2 .ferramentas button")
    dela.pg.locator("[data-escrita]").wait_for(state="detached", timeout=30_000)
    dela.pg.locator("text=/Escrito em/").first.wait_for(timeout=30_000)
    if "orçamento da saúde" not in dela.pg.inner_text("#parte-4"):
        defeitos.append("escrever a parte 2 de novo apagou a correção da parte 4")
    _envia(dela)
    dela.espera("A compra está com Ana Lima." if aprova is not central else "espera a sua resposta").confere("estudo enviado")
    if aprova is not central:                                            # o setor de compras vê com quem está, e não tem o botão
        assert _abre_da_lista(central).espera("A compra está com Ana Lima.").pg.locator("#conteudo").get_by_role("button", name="Aprovar").count() == 0
    _abre_da_lista(aprova).clica("Ler o estudo técnico", vai="/documento")
    aprova.confere("estudo para aprovar").volta_para("Voltar para a compra", r"/compra\?processo=")
    aprova.clica("Ler o estudo técnico", vai="/documento")
    for botao in ("Aprovar", "Devolver com o motivo"):                   # no fim do documento e na barra que acompanha a leitura
        assert aprova.pg.locator("#fim").get_by_text(botao, exact=True).count() == 1 and aprova.pg.locator("[data-barra]").get_by_text(botao, exact=True).count() == 1
    aprova.clica("Devolver com o motivo", dentro="[data-barra]")
    aprova.pg.fill("#motivo", "Falta dizer para quantos meses é a compra.")
    aprova.confere("devolvendo").clica("Devolver à secretaria")
    aprova.pg.wait_for_url(re.compile(r"/compra\?processo="))
    _abre_da_lista(dela).espera("Falta dizer para quantos meses é a compra.").clica("Continuar", vai="/documento")
    dela.confere("estudo devolvido")
    _corrige(dela, 1, "A compra atende a 12 meses de uso.")
    _envia(dela)
    _abre_da_lista(aprova).clica("Aprovar")
    aprova.espera("Falta conferir os preços e enviar.")

    # os preços
    # o preço de cada item chega na página aberta, e o total vem com o último. As duas páginas mostram o valor que o banco calculou
    valor = _valor_da_compra(_abre_da_lista(dela).clica("Continuar", vai="/precos").espera("Valor da compra: R$"))
    dela.espera(valor)
    dela.confere("precos").clica("Enviar ao setor de compras")
    dela.pg.wait_for_url(re.compile(r"/compra\?processo="))
    _abre_da_lista(central).clica("Conferir e fechar o valor", vai="/precos").espera(valor)
    central.confere("precos para fechar").clica("Fechar o valor")
    central.pg.wait_for_url(re.compile(r"/compra\?processo="))

    # o termo, escrito e aprovado. A requisição já nasce pronta, e a pessoa só confere e envia
    _abre_da_lista(dela)
    _escreve(dela, "Escrever o termo de referência")
    _envia(dela)
    for nome, quem in (("Ler o termo de referência", aprova), ("Ler a requisição", central)):
        if nome == "Ler a requisição":
            _abre_da_lista(dela).clica("Continuar", vai="tipo=requisicao")
            _envia(dela.espera("Copie este texto e cole lá.").confere("requisicao").clica("Copiar o texto").espera("Texto copiado.").clica("Copiar a previsão de recursos").espera("Previsão copiada."))
        _abre_da_lista(quem).clica(nome, vai="/documento")
        quem.confere(nome).clica("Aprovar", dentro="#fim")
        quem.pg.wait_for_url(re.compile(r"/compra\?processo="))

    # há dinheiro: o botão só acende com o número da resposta
    central.espera("Falta a CCOAF dizer se há dinheiro para a compra.").confere("ccoaf").clica("Continuar", vai="/liberacoes")
    assert central.pg.locator("#liberar button[type=submit]").is_disabled()
    central.pg.fill("#numero-da-liberacao", "77/2026")
    central.confere("liberacoes com a ccoaf").clica("Registrar que há dinheiro")
    central.espera("O próximo passo é o edital e a minuta.")

    # o edital com a minuta: o dado que falta segura o envio
    _escreve(central, "Escrever o edital e a minuta")
    assert central.pg.locator("#fim").get_by_role("button", name="Mandar para o parecer").is_disabled()
    _corrige(central, 3, "A sessão pública será pela plataforma da prefeitura.")
    central.clica("Minuta do contrato", dentro=".abas-do-edital", vai="tipo=minuta_do_contrato")
    central.pg.locator("text=/Escrito em/").first.wait_for(timeout=30_000)
    central.confere("minuta").clica("Mandar para o parecer", dentro="#fim")
    central.espera("Falta o parecer do jurídico.").confere("juridico").clica("Continuar", vai="/liberacoes")

    # das liberações a pessoa abre cada documento, e o Voltar traz de volta para elas
    for n in range(central.pg.locator(".para-abrir a").count()):
        central.pg.locator(".para-abrir a").nth(n).click()
        central.pg.wait_for_url(re.compile("/documento|/precos"))
        central.confere(f"documento {n} pelas liberações").volta_para("Voltar para as liberações", r"/liberacoes\?processo=\d+").espera("O parecer do jurídico")

    # o parecer com correções traz a compra de volta ao edital, com o motivo à vista, e o edital corrigido vai de novo
    central.pg.check("input[value=com_correcoes]")
    assert central.pg.locator("#liberar button[type=submit]").is_disabled()
    central.pg.fill("#texto-da-liberacao", "Falta dizer o índice que corrige o preço.")
    central.pg.set_input_files("#arquivo-da-liberacao", {"name": "parecer.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%%EOF"})
    central.espera("parecer.pdf").confere("parecer com correcoes").clica("Registrar e voltar ao edital")
    central.espera("O jurídico pediu correções.").espera("Falta dizer o índice que corrige o preço.").confere("compra que voltou").clica("Continuar", vai="tipo=edital")
    _corrige(central.espera("O jurídico pediu correções.").confere("edital que voltou"), 2, "O preço é corrigido pelo IPCA depois de 12 meses.")
    # corrigido, o edital não volta ao jurídico: o setor de compras confere, o ordenador de despesas atesta, e depois a autoridade autoriza
    central.clica("Mandar para a conferência das correções", dentro="#fim").espera("Falta conferir se as correções atendem ao parecer.").confere("conferencia").clica("Continuar", vai="/liberacoes")
    central.confere("conferir as correcoes").clica("Registrar que atendem", vai="feito=atendidas").espera("Atesto que foram seguidas as recomendações jurídicas")
    assert central.pg.locator("#liberar button[type=submit]").is_disabled()          # quem atesta é o ordenador, e o registro diz quem assinou
    central.pg.fill("#texto-da-liberacao", "Secretária da pasta")
    central.confere("atestado").clica("Registrar o atestado", vai="feito=atestado").clica("Registrar a autorização", vai="/publicar")

    # só agora os números são obrigatórios, e a data da disputa já vem contada
    central.espera("Faltam os números").confere("numeros")
    # o prazo é o do art. 18 do Decreto Municipal 973/2023, e o do serviço é maior que o do material
    assert central.pg.input_value("[name=dia_da_disputa]") == f'{regras_do_edital.calendario(tela_da_compra.agora().date(), "servico" if servico else "material").disputa:%d/%m/%Y}'
    assert central.pg.locator("#numeros button[type=submit]").is_disabled()
    for campo, valor in (("numero_do_edital", "15/2027"), ("numero_do_processo", "201/2027"), ("numero_do_pregao", "9/2027"), ("processo_no_sei", "26.0.000001234-5"), ("pregoeiro", "Pregoeira de Teste")):
        central.pg.fill(f"#p-{campo}", valor)
    central.clica("Gravar e deixar pronto para publicar")
    central.espera("O edital está pronto para publicar.").espera("26.0.000001234-5").confere("pronto")
    _abre_da_lista(dela).espera("O edital está pronto para publicar.").confere("pronto para a secretaria")
    _painel(dela, numero, "Etapas, responsável e prazo")
    assert "Feito hoje" in dela.pg.inner_text(f"#etapa-{numero}-pronto")            # a última etapa diz a hora, como as outras
    _abre_da_lista(dela)
    # o aviso de cada documento segue a etapa da compra: ninguém lê "falta enviar" num documento que já passou
    dela.clica("Pedido", dentro=".etapas", exato=False, vai=r"/completar\?processo=")
    dela.espera("Os dados deste pedido não mudam mais.").confere("pedido no fim")
    assert "Etapa 9 de 9" in dela.pg.inner_text(".fita")
    assert dela.pg.locator("#conteudo", has_text="Falta enviar").count() == 0
    assert not site.recusados, site.recusados
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))


@pytest.mark.parametrize("largura", [390, 1280])
def test_duas_pessoas_na_mesma_etapa_e_nada_se_apaga(navegador, site, largura):  # noqa: F811
    """O setor de compras deixa a página aberta com a etapa do edital, a secretaria grava o nome e o prazo, e ele salva a página de antes. Depois os dois mudam o mesmo prazo, e no fim ele usa o voltar do
    navegador."""
    defeitos: list[str] = []
    dela, dele = Pessoa(navegador, site, "saude", largura, defeitos), Pessoa(navegador, site, "central", largura, defeitos)
    con = site.con()
    dona = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    numero = site.chamar("pedido.abrir", {"usuario_id": dona, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "10", "texto": "cadeira de escritório", "unidade": "unidade"}]})["id"]
    endereco = f"{site.raiz}/compras?processo={numero}&painel=etapas"          # o painel das etapas mora na lista desde 02/01/2027
    da_etapa = f"{numero}-edital"

    def escreve(p, nome=None, prazo=None, diz=""):
        """O painel grava sem trocar de página. `diz` é o aviso que a pessoa lê, e sem ele o envio não gravou."""
        if not p.pg.locator(f"#campos-{da_etapa}").is_visible():
            p.pg.click(f"#etapa-{da_etapa} [data-abre]")
        if nome is not None:
            p.pg.fill(f"#resp-{da_etapa}", nome)
        if prazo is not None:
            p.pg.fill(f"#prazo-{da_etapa}", prazo)
        with p.pg.expect_response(lambda r: r.request.method == "POST" and "acao=anotar" in (r.request.post_data or "")) as chegou:
            p.pg.click(f"#campos-{da_etapa} button[type=submit]")
        assert chegou.value.status == 200 and chegou.value.json().get("aviso", "") == diz
        if diz:
            p.pg.locator(".ui-aviso").get_by_text(diz, exact=True).last.wait_for()
            p.pg.locator(f"#campos-{da_etapa}").wait_for(state="hidden")          # a etapa foi trocada pela gravada, com o formulário fechado

    def nas_caixas(p):
        return p.pg.input_value(f"#resp-{da_etapa}"), p.pg.input_value(f"#prazo-{da_etapa}")
    for p in (dele, dela):
        p.pg.goto(endereco)
    gravado, de_duas = tela_da_compra.AVISOS["anotou"], tela_da_compra.AVISOS["anotou_de_duas"]
    escreve(dela, "Otto", "30/12/2027", diz=gravado)
    escreve(dele, diz=de_duas)
    assert nas_caixas(dele) == ("Otto", "30/12/2027")
    # o mesmo campo: ele vê os dois valores, e o que ele escreveu continua na caixa
    escreve(dela, prazo="10/01/2028", diz=gravado)
    escreve(dele, prazo="20/01/2028")
    dele.espera("Outra pessoa mudou o mesmo campo enquanto você escrevia.").espera("outra pessoa gravou 10/01/2028").confere("as duas mudaram o prazo")
    assert nas_caixas(dele) == ("Otto", "20/01/2028")
    escreve(dele, diz=gravado)
    # ele escreve um nome, desiste e sai. A secretaria troca o nome, e o voltar do navegador mostra o nome de agora
    dele.pg.goto(endereco)
    dele.pg.click(f"#etapa-{da_etapa} [data-abre]")
    dele.pg.fill(f"#prazo-{da_etapa}", "25/01/2028")
    dele.pg.goto(f"{site.raiz}/compras")
    dela.pg.goto(endereco)
    escreve(dela, "Olga", "30/01/2028", diz=gravado)
    dele.pg.go_back()
    dele.pg.wait_for_url(re.compile(r"/compras\?processo=.*painel=etapas"))
    dele.pg.wait_for_load_state()
    escreve(dele, diz=gravado)
    dela.pg.goto(endereco)
    assert nas_caixas(dela) == ("Olga", "30/01/2028")
    assert defeitos == [] and site.recusados == []          # o conflito volta na própria etapa, e não é mais uma recusa do servidor
