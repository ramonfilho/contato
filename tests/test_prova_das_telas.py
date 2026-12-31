"""A prova das telas (scripts/prova_das_telas) sem navegador: a lista de telas se lê, e o pedido que vem na mensagem do commit escolhe as certas.

Entrada: o telas.txt e mensagens de commit. O que acontece: o teste lê a lista e escolhe telas pelo nome. Saída: linha torta no telas.txt ou nome que não existe param aqui, e não no GitHub."""
from __future__ import annotations

import importlib.util
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prova_das_telas", RAIZ / "scripts/prova_das_telas/__main__.py")
prova = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prova)
NUMEROS = {"processo": 1, "outro_processo": 2, "da_saude": 3, "compra_requisicao": 4, "compra_ccoaf": 5, "compra_parecer": 6, "compra_voltou": 7, "compra_numeros": 8, "compra_pronta": 9,
           "uniforme": 10, "servico": 11, "nos_precos": 12, **{f"na_etapa_{n}": n + 11 for n in range(2, 10)}, "compra_devolvida": 21, "compra_com_papeis": 22}


def test_cada_linha_do_telas_txt_se_le_e_so_usa_passo_que_existe():
    todas = prova.telas(NUMEROS)
    assert len(todas) >= 33 and len({t["nome"] for t in todas}) == len(todas)
    for t in todas:
        assert not re.search(r"[,;\]]", t["nome"]), t["nome"]                                     # a vírgula separa os nomes na mensagem do commit
        assert t["perfil"] in ("central", "saude", "educacao", "ninguem") and t["endereco"].startswith("/") and "{" not in t["endereco"], t
        for passo in t["passos"]:
            verbo, _, resto = passo.removeprefix("no celular ").partition(" ")
            assert verbo in ("clica", "escreve", "tecla", "espera", "pausa") and resto and (verbo != "escreve" or " = " in resto), (t["nome"], passo)
    casa = (RAIZ / "scripts/prova_das_telas/casa.py").read_text(encoding="utf-8")
    assert all(f'"{chave}"' in casa for chave in NUMEROS)                                       # os números entre chaves são os que o banco inventado devolve


def test_a_receita_dos_precos_so_procura_dentro_do_item_depois_de_abrir():
    """O que há dentro do item só chega quando ele abre (27/12/2026). A receita que clicava no item que já tinha a linha .sem-comparacao nunca abria a tela, e a tela estava certa."""
    for t in prova.telas(NUMEROS):
        abre = next((p for p in t["passos"] if p.startswith("clica details.item-preco")), "")
        assert ":has(." not in abre, (t["nome"], abre)


@pytest.mark.parametrize("mensagem, quantas, primeira", [
    ("Conserta a busca [telas]", None, "entrar"),
    ("[telas: usuarios]", 6, "usuários"),
    ("Troca o botão\n\n[telas: Novo Pedido com, BUSCA vazia]", 3, "novo pedido com itens"),
])
def test_a_mensagem_do_commit_escolhe_as_telas_pelo_comeco_do_nome(mensagem, quantas, primeira):
    todas = prova.telas(NUMEROS)
    escolhidas = prova.escolhidas(todas, None, mensagem)
    assert len(escolhidas) == (quantas or len(todas)) and escolhidas[0]["nome"] == primeira


def test_a_receita_dos_precos_so_procura_dentro_do_item_depois_de_abrir():
    """O que há dentro do item só chega quando ele abre (27/12/2026). A receita que clicava no item que já tinha a linha .sem-comparacao nunca abria a tela, e a tela estava certa."""
    for t in prova.telas(NUMEROS):
        abre = next((p for p in t["passos"] if p.startswith("clica details.item-preco")), "")
        assert ":has(." not in abre, (t["nome"], abre)


def test_as_leituras_juntas_do_botao_de_baixar_entram_em_fila_na_ligacao_unica_da_prova():
    """Na nuvem cada leitura abre a sua ligação com o banco. A prova tem uma só, e sem a fila a página quebrava no servidor com a tela certa (27/12/2026)."""
    from scripts.prova_das_telas.casa import _uma_por_vez
    dentro, juntas = [], []

    def le(n):
        dentro.append(n)
        juntas.append(len(dentro))
        time.sleep(0.02)
        dentro.remove(n)
        return n
    with ThreadPoolExecutor(3) as tres:
        assert list(tres.map(_uma_por_vez(le), range(3))) == [0, 1, 2] and juntas == [1, 1, 1]


def test_a_pagina_da_compra_esta_na_lista_em_cada_etapa_e_nos_dois_perfis():
    das_etapas = {(t["perfil"], t["endereco"]) for t in prova.escolhidas(prova.telas(NUMEROS), "página da compra", "")}
    assert das_etapas == {(perfil, f"/compra?processo={NUMEROS[f'na_etapa_{n}']}") for n in range(2, 10) for perfil in ("central", "saude")}


def test_nome_que_nao_existe_para_com_a_lista_dos_que_existem():
    with pytest.raises(SystemExit, match="não há tela com o nome pagina inventada. As que há: entrar, "):
        prova.escolhidas(prova.telas(NUMEROS), None, "[telas: página inventada]")


def test_o_github_so_roda_a_prova_quando_a_mensagem_pede_e_nas_tres_larguras_dos_dois_motores():
    fluxo = (RAIZ / ".github/workflows/telas.yml").read_text(encoding="utf-8")
    assert "contains(github.event.head_commit.message, '[telas')" in fluxo and "motor: [webkit, chromium]" in fluxo and "largura: [390, 1280, 1800]" in fluxo
    comandos = re.findall(r"^\s+(?:- )?run: (.+)$", fluxo, re.M)
    assert not any("github.event" in c for c in comandos)                                        # a mensagem é texto livre, e só entra pela variável


# ---------------------------------------------------------------------------------------------------------
# A prova enxerga: uma página de propósito errada, num navegador de verdade. Sem o Playwright (é o caso da CI), estes são pulados.

@pytest.fixture
def pagina():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        try:
            navegador = getattr(p, __import__("os").environ.get("CONTATO_TESTE_NAVEGADOR", "chromium")).launch()
        except playwright.Error as erro:
            pytest.skip(f"sem o navegador do Playwright: {str(erro)[:80]}")
        yield navegador.new_context(viewport={"width": 390, "height": 600}).new_page()


CERTA = """<style>button, input {font: inherit}</style><main style="font:16px sans-serif"><h1>Compras</h1><p>Um texto que cabe na tela.</p><button onclick="this.textContent = 'Aberto'">Abrir</button><p><a href="#fim">Ir ao fim</a></p>
<label>Nome <input name="nome"></label><details><summary>Ver mais</summary><p>O resto</p></details><p id="fim">Fim</p></main>"""


def _clica_tudo(pagina, html):
    prova_ = prova.Prova(None, None, "chromium", 390, Path("."))
    achados = []
    pagina.set_content(html)
    for n, rotulo, _desligado in pagina.evaluate(prova.MARCA, "main"):
        pagina.set_content(html)
        pagina.evaluate(prova.MARCA, "main")
        achados.append(prova_.clica(pagina, n, rotulo))
    return [a for a in achados if a], len(achados)


def test_o_navegador_que_trava_cai_no_prazo_e_a_tela_roda_de_novo(monkeypatch):
    """27/12/2026: o Chrome parou de responder em duas das seis partes da prova, e cada uma esperou 40 minutos sem dizer nada."""
    playwright = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(prova, "LIMITE_DA_TELA", 3)

    class Trava(prova.Prova):
        vezes = 0

        def prova(self, tela):
            self.vezes += 1
            try:
                self.navegador.new_page().evaluate("vez => { while (vez === 1); }", self.vezes)
            except playwright.Error:
                self.defeitos.append(f"{tela['nome']} | quebrou")
    with playwright.sync_playwright() as p:
        marca = f"--prova-das-telas=teste{os.getpid()}"
        try:
            primeiro = prova.abre_navegador(p, "chromium", marca)
        except playwright.Error as erro:
            pytest.skip(f"sem o motor do Chrome: {str(erro)[:80]}")
        presa = Trava(None, primeiro, "chromium", 390, Path("."))
        prova.prova_a_tela(presa, {"nome": "presa"}, prova.Relogio(marca), lambda: prova.abre_navegador(p, "chromium", marca))
        assert presa.vezes == 2 and presa.defeitos == [] and presa.navegador is not primeiro and presa.navegador.is_connected()
        presa.navegador.close()


def test_a_pagina_certa_nao_tem_defeito(pagina):
    pagina.set_content(CERTA)
    assert pagina.evaluate(prova.OLHA, "main") == [] and _clica_tudo(pagina, CERTA) == ([], 4)


@pytest.mark.parametrize("estrago, frase", [
    ('<button>Morto</button>', 'não responde: button "Morto"'),
    ('<div style="position:relative"><button onclick="this.textContent=1">Tapado</button><div style="position:absolute;inset:0"></div></div>', 'coberto por DIV.: button "Tapado"'),
])
def test_o_botao_que_nao_faz_nada_e_o_que_esta_tapado_entram_na_lista(pagina, estrago, frase):
    achados, _ = _clica_tudo(pagina, CERTA.replace("<h1>", estrago + "<h1>"))
    assert achados == [frase]


def test_o_elemento_que_a_rolagem_da_pagina_levou_volta_para_a_janela(pagina):
    """27/12/2026: a tela que abre um formulário rola até ele, e na máquina lenta isso levava embora o link que ia ser clicado. Quatro links entraram na lista como cobertos, e a tela estava certa."""
    rola = "<div style='height:3000px'></div><script>setTimeout(() => scrollTo({ top: 2000, behavior: 'smooth' }), 30)</script>"
    assert _clica_tudo(pagina, CERTA.replace("</main>", rola + "</main>"))[0] == []


@pytest.mark.parametrize("estrago, comeco", [
    ('<p style="width:700px">Largo demais</p>', "a página rola de lado: "),
    ('<button style="width:40px;overflow:hidden;white-space:nowrap">Um texto comprido</button>', 'texto cortado de lado: button "Um texto comprido"'),
    ('<p style="font-size:11px">Miúdo</p>', 'letra de 11px: p "Miúdo"'),
    ('<button hidden style="display:inline-flex">Procurar de novo</button>', 'devia estar escondido: button "Procurar de novo"'),
    ('<select style="width:90px"><option>Mudou por último</option></select>', 'texto cortado na lista de escolha: "Mudou por último"'),
    ('<div style="position:relative;height:30px"><span>Um</span><span style="position:absolute;left:0">Por cima</span></div>', 'um por cima do outro: span "Um" e span "Por cima"'),
])
def test_o_que_corta_sai_da_janela_ou_fica_por_cima_entra_na_lista(pagina, estrago, comeco):
    pagina.set_content(CERTA.replace("<h1>", estrago + "<h1>"))
    assert any(a.startswith(comeco) for a in pagina.evaluate(prova.OLHA, "main"))


# a entrada de página do sistema (tela.css): o miolo aparece aos poucos. A página comprida é a que saía vazia na foto do motor do Safari
ENTRADA = "<style>main{animation:pagina .35s cubic-bezier(.2,.7,.2,1) both}@keyframes pagina{from{opacity:0;transform:translateY(8px)}}</style>"
COMPRIDA = CERTA.replace('<p id="fim">', "<p>Papel sulfite A4</p>" * 120 + '<p id="fim">')


def _foto(pagina, tmp_path, html):
    pagina.set_content(html)
    return prova.Prova(None, None, "chromium", 390, tmp_path).fotografa(pagina, "main", tmp_path / "foto.png")


def test_a_foto_espera_a_pagina_acabar_de_entrar_e_tem_todos_os_textos(pagina, tmp_path):
    assert _foto(pagina, tmp_path, ENTRADA + COMPRIDA) == [] and (tmp_path / "foto.png").stat().st_size > 5000
    assert pagina.evaluate("() => document.getAnimations().every(a => a.playState === 'finished')")


@pytest.mark.parametrize("estrago, quantos, primeiro", [
    ("<style>main{opacity:0}</style>", 127, 'h1 "Compras"'),                                                                       # o miolo inteiro que nunca aparece
    ("<style>main{animation:nunca 1s step-start infinite}@keyframes nunca{0%,100%{opacity:0}}</style>", 127, 'h1 "Compras"'),      # o que fica preso no começo da entrada
    ("<style>#fim{color:#fff}</style>", 1, 'p "Fim"'),                                                                              # um texto só, da cor do fundo
])
def test_o_texto_que_existe_e_nao_aparece_na_foto_entra_na_lista(pagina, tmp_path, estrago, quantos, primeiro):
    achados = _foto(pagina, tmp_path, estrago + COMPRIDA)
    assert len(achados) == 1 and re.fullmatch(rf"a foto não mostra {quantos} de 127 textos da página, a começar por: {re.escape(primeiro)}", achados[0]), achados


def test_a_barra_presa_no_pe_que_some_no_fim_da_pagina_nao_vira_defeito(pagina):
    barra = """<div id="pe" style="position:sticky;bottom:0;background:#fff"><button onclick="this.textContent = 'Foi'">Voltar</button></div><p id="ultimo">Último</p></main>
<style>html{scroll-padding-bottom:172px} .fora{visibility:hidden}</style><script>new IntersectionObserver(v => pe.classList.toggle('fora', v[0].isIntersecting)).observe(ultimo)</script>"""
    pagina.set_content(COMPRIDA.replace("</main>", barra))
    n, rotulo = next((n, r) for n, r, _desligado in pagina.evaluate(prova.MARCA, "main") if "Voltar" in r)
    assert prova.Prova(None, None, "chromium", 390, Path(".")).clica(pagina, n, rotulo) == "" and pagina.evaluate("() => scrollY") == 0


FORMULARIO = """<main style="font:16px sans-serif"><form action="/x"><p id="diz"></p><label>Número <input name="numero"></label><button>Registrar</button></form></main>
<script>document.querySelector('form').addEventListener('change', () => { %s });</script>"""


@pytest.mark.parametrize("na_saida_do_campo, onde_se_perde", [
    ("", ()),
    ("document.querySelector('#diz').innerHTML = 'Confira o número.<br><br><br>'", ("webkit", "chromium")),       # o botão foge do mouse
    ("document.querySelector('button').textContent = 'Registrar'", ("webkit",)),                                 # o Safari perde o clique quando o texto apertado é trocado
])
def test_o_clique_que_se_perde_depois_de_escrever_entra_na_lista(pagina, na_saida_do_campo, onde_se_perde):
    pagina.set_content(FORMULARIO % na_saida_do_campo)
    motor = pagina.context.browser.browser_type.name
    achados = prova.Prova(None, None, motor, 390, Path(".")).escreve_e_clica(pagina, "main")
    assert achados == (['o primeiro clique depois de escrever se perde: button "Registrar"'] if motor in onde_se_perde else [])


def test_a_faixa_que_acompanha_a_leitura_nao_conta_como_texto_por_cima(pagina):
    """A barra do pé da janela fica parada enquanto o documento corre por trás dela, com fundo próprio (27/12/2026)."""
    faixa = "<p style='height:900px'>Um documento comprido.</p><div style='position:sticky;bottom:0;background:#fff'><strong>Documento do pedido</strong></div>"
    pagina.set_content(CERTA.replace("<h1>", faixa + "<h1>"))
    assert pagina.evaluate(prova.OLHA, "main") == []
