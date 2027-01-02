"""A tela do piloto (contato/tela_do_piloto.py) sobre um banco de teste: login, sessão, cascata e o que cada usuário vê.
Os usuários e as senhas são fictícios."""
import base64
import re
import time
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import tela_do_piloto as tela
from contato import tela_exemplo as exemplo
from contato.lambdas import compras_banco
from tests.vizinhos import TempoDoModulo

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"
CASCATA_TODAS = [{"slug": c["slug"], "nome": c["nome"]} for c in acesso.carregar_cadastro()["secretarias"]]

@pytest.fixture(autouse=True)
def plano_anual_na_navegacao(monkeypatch):
    """O Plano anual saiu da navegação em 20/12/2026 e o código dele continua: estes testes ligam a navegação de volta."""
    from contato import tela_visual
    monkeypatch.setattr(tela_visual, "SISTEMAS_NA_NAVEGACAO", {"plano-anual": "Plano anual"})



@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)  # a migração 0004 traz o cadastro
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste",
                         papel="central", senha_clara=CHAVE_CENTRAL, ve_custo=True)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste",
                         papel="secretaria", secretaria="saude", senha_clara=CHAVE_SAUDE)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="prefeitura@teste.invalid", nome="Central da prefeitura",
                         papel="central", senha_clara=CHAVE_CENTRAL)
    for secretaria in ("saude", "educacao"):
        acesso.registrar_processo(conexao, sistema="plano-anual", secretaria=secretaria, referencia=f"{secretaria}-1",
                                  titulo=f"Item da {secretaria}")
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def pedido(rota, metodo="GET", corpo=None, sessao=None, base64_=False):
    evento = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": []}
    if sessao:
        evento["cookies"].append(f"{tela.COOKIE}={sessao}")
    if corpo is not None:
        texto = urlencode(corpo)
        evento["body"] = base64.b64encode(texto.encode()).decode() if base64_ else texto
        evento["isBase64Encoded"] = base64_
    return evento


def tratar(fonte, *args, **kw):
    return tela.tratar(pedido(*args, **kw), fonte, SEGREDO, BASE)


def consultar(fonte, rota, consulta, sessao=None):
    return tela.tratar({**pedido(rota, sessao=sessao), "rawQueryString": consulta}, fonte, SEGREDO, BASE)


def entrar(fonte, email, chave):
    r = tratar(fonte, "/entrar", "POST", {"email": email, "senha": chave})
    cookie = next((c for c in r.get("cookies", []) if c.startswith(tela.COOKIE + "=")), "")
    return r, cookie.split(";")[0].split("=", 1)[1] if cookie else None


def test_sem_sessao_a_pagina_inicial_e_a_do_sistema_levam_ao_login(fonte):
    for rota, volta in (("/", ""), ("/plano-anual", "?volta=%2Fprefeituras%2Fcompras%2Fplano-anual")):      # depois de entrar, a pessoa cai na página que pediu
        r = tratar(fonte, rota)
        assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/entrar" + volta
    assert "type=\"password\"" in tratar(fonte, "/entrar")["body"]


def test_login_certo_abre_sessao_so_https_e_mostra_a_cascata(fonte):
    r, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/"
    atributos = r["cookies"][0]
    assert "HttpOnly" in atributos and "Secure" in atributos and "SameSite=Lax" in atributos and f"Path={BASE}" in atributos
    pagina = tratar(fonte, "/", sessao=sessao)
    assert pagina["statusCode"] == 200 and pagina["headers"]["cache-control"] == "no-store"
    corpo = pagina["body"]
    assert "Prefeitura de Contagem" in corpo and "Compras e licitações" in corpo and "Saude de teste" in corpo
    assert "Plano anual" in corpo  # só o sistema pronto entra no menu e na cascata
    for nome in ("Edital com IA", "Gestão de contratos", "Pesquisa de preços", "Em breve"):
        assert nome not in corpo
    assert "Secretaria Municipal de Saúde" in corpo and "Secretaria Municipal de Educação" not in corpo


def test_login_enviado_por_um_site_de_fora_e_recusado_sem_cookie(fonte):
    credenciais = {"email": "saude@teste.invalid", "senha": CHAVE_SAUDE}
    for cabecalhos in ({"Sec-Fetch-Site": "cross-site", "Origin": "https://outro.example"}, {"sec-fetch-site": "same-site"}, {"Origin": "null"}):
        r = tela.tratar({**pedido("/entrar", "POST", credenciais), "headers": cabecalhos}, fonte, SEGREDO, BASE)
        assert r["statusCode"] == 403 and not r.get("cookies") and "Envio recusado" in r["body"], cabecalhos
    for cabecalhos in ({"sec-fetch-site": "same-origin", "origin": "https://site.example"}, {"sec-fetch-site": "none"}, {}):
        r = tela.tratar({**pedido("/entrar", "POST", credenciais), "headers": cabecalhos}, fonte, SEGREDO, BASE)
        assert r["statusCode"] == 303 and r["cookies"], cabecalhos


def test_central_ve_todas_as_secretarias_e_a_secretaria_ve_so_a_dela_no_painel(fonte, monkeypatch):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    do_central = tratar(fonte, "/plano-anual", sessao=central)["body"]
    assert "580</p>" in do_central and "Secretaria Municipal de Educação" in do_central and "Transcon" in do_central
    assert "Secretaria Municipal de Educação" in tratar(fonte, "/", sessao=central)["body"]
    da_saude = tratar(fonte, "/plano-anual", sessao=saude)["body"]
    assert "160</p>" in da_saude and "Educação" not in da_saude and "Transcon" not in da_saude
    assert "<select id=\"f-sec\" name=\"secretaria\" disabled>" in da_saude  # filtro travado
    # nenhum parametro da URL escolhe a secretaria de quem é de secretaria
    r = tela.tratar({**pedido("/plano-anual", sessao=saude), "rawQueryString": "secretaria=educacao"}, fonte, SEGREDO, BASE)
    assert "Educação" not in r["body"] and "160</p>" in r["body"]
    # o item de outra secretaria dá o mesmo 404 do item que não existe, no detalhe, na busca e na exportação
    do_educacao = next(i for i in exemplo.itens_de_exemplo(CASCATA_TODAS) if i.secretaria_slug == "educacao")
    with monkeypatch.context() as parado:      # a página diz quantos segundos faltam da sessão: as duas abrem no mesmo instante, e a comparação continua letra por letra
        instante = time.time()
        parado.setattr(tela, "time", TempoDoModulo(time=lambda: instante))
        r404 = tratar(fonte, f"/plano-anual/{do_educacao.id}", sessao=saude)
        inexistente = tratar(fonte, "/plano-anual/99999", sessao=saude)
    assert r404["statusCode"] == inexistente["statusCode"] == 404 and r404["body"] == inexistente["body"]
    assert "Educação" not in consultar(fonte, "/busca", "q=" + do_educacao.objeto.split(",")[0].replace(" ", "+"), saude)["body"]
    assert "Educação" not in tratar(fonte, "/plano-anual/exportar", sessao=saude)["body"]


def test_painel_filtra_ordena_pagina_e_exporta(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    pagina2 = tela.tratar({**pedido("/plano-anual", sessao=central), "rawQueryString": "pagina=2&ordem=valor&dir=desc"}, fonte, SEGREDO, BASE)["body"]
    assert "26 a 50 de 580" in pagina2 and 'aria-sort="descending"' in pagina2
    atrasadas = tela.tratar({**pedido("/plano-anual", sessao=central), "rawQueryString": "situacao=atrasada&vmin=1.000,00"}, fonte, SEGREDO, BASE)["body"]
    assert "Atrasada" in atrasadas and "Concluída</span></span></td>" not in atrasadas
    vazio = tela.tratar({**pedido("/plano-anual", sessao=central), "rawQueryString": "q=zzzz"}, fonte, SEGREDO, BASE)["body"]
    assert "Nada encontrado com esses filtros." in vazio and "Limpar filtros" in vazio
    sem_ano = tela.tratar({**pedido("/plano-anual", sessao=central), "rawQueryString": "ano=2027"}, fonte, SEGREDO, BASE)["body"]
    assert "Nenhum item neste ano ainda." in sem_ano
    lixo = tela.tratar({**pedido("/plano-anual", sessao=central), "rawQueryString": "pagina=abc&ano=x&vmin=%3Cb%3E&ordem=drop"}, fonte, SEGREDO, BASE)
    assert lixo["statusCode"] == 200 and "1 a 25 de 580" in lixo["body"]
    csv_r = tela.tratar({**pedido("/plano-anual/exportar", sessao=central), "rawQueryString": "situacao=atrasada"}, fonte, SEGREDO, BASE)
    assert csv_r["headers"]["content-type"].startswith("text/csv") and "attachment" in csv_r["headers"]["content-disposition"]
    assert len(csv_r["body"].strip().split("\r\n")) == 1 + exemplo.resumo(exemplo.filtrar(exemplo.itens_de_exemplo(CASCATA_TODAS), ano=2026, situacao="atrasada"))["itens"]


def test_detalhe_traz_a_fonte_e_a_busca_acha_pelo_objeto(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    d = tratar(fonte, "/plano-anual/1", sessao=central)["body"]
    assert "Resumo" in d and "Origem" in d and "Histórico" in d and 'rel="noopener"' in d and "Voltar ao painel" in d
    # a busca lê o banco do piloto (tests/test_busca_e_custo_do_piloto.py cobre o conteúdo): num banco sem dados não acha nada
    assert "Nada encontrado." in consultar(fonte, "/busca", "q=medicamentos", central)["body"]
    assert "Nada encontrado." in consultar(fonte, "/busca", "q=zzzz", central)["body"]
    assert tratar(fonte, "/plano-anual/abc-1", sessao=central)["statusCode"] == 404


def test_estaticos_saem_sem_login_e_so_os_da_lista(fonte):
    css = tratar(fonte, "/static/tela.css")
    assert css["statusCode"] == 200 and css["headers"]["content-type"].startswith("text/css")
    fonte_sora = tratar(fonte, "/static/sora-400-latin.woff2")
    assert fonte_sora["isBase64Encoded"] is True
    assert tratar(fonte, "/static/../tela_do_piloto.py")["statusCode"] == 404
    assert tratar(fonte, "/static/nao-existe.css")["statusCode"] == 404
    assert "@govbr-ds/core 3.7.0" in tratar(fonte, "/static/govbr.css")["body"]


def test_fonte_do_plano_fora_do_ar_mostra_que_esta_abrindo_e_volta_sozinha(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)

    class Quebrada:
        def itens(self, _):
            raise RuntimeError("segredo-no-erro")

    r = tela.tratar(pedido("/plano-anual", sessao=central), fonte, SEGREDO, BASE, plano=Quebrada())
    assert r["statusCode"] == 503 and f'data-volta="{BASE}/plano-anual' in r["body"] and "de novo" not in r["body"] and "segredo-no-erro" not in r["body"]


def test_custo_de_ia_so_para_o_central_e_sem_chamadas_diz_que_nao_ha_registro(fonte):
    # o relatório lê chamada_de_ia: o conteúdo, o total e a planilha estão em tests/test_busca_e_custo_do_piloto.py
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tratar(fonte, "/custo-ia", sessao=central)
    assert r["statusCode"] == 200 and "Ainda não há chamadas de IA registradas." in r["body"] and "graficos" not in r["body"]
    assert 'href="/prefeituras/compras/custo-ia"' in r["body"]
    for rota in ("/custo-ia", "/custo-ia/exportar"):
        assert tratar(fonte, rota, sessao=saude)["statusCode"] == 404
    assert 'href="/prefeituras/compras/custo-ia"' not in tratar(fonte, "/plano-anual", sessao=saude)["body"]


def test_celula_de_planilha_nao_vira_formula():
    assert tela._csv_seguro("=1+1") == "'=1+1" and tela._csv_seguro("Medicamentos") == "Medicamentos"


def test_senha_errada_e_email_desconhecido_recebem_a_mesma_resposta_sem_sessao(fonte):
    r1, s1 = entrar(fonte, "saude@teste.invalid", "errada-teste-999")
    r2, s2 = entrar(fonte, "ninguem@teste.invalid", "errada-teste-999")
    assert (r1["statusCode"], r2["statusCode"]) == (401, 401) and s1 is None and s2 is None
    # cada um recebe de volta o e-mail que escreveu, e mais nada muda
    assert r1["body"].replace("saude@", "ninguem@") == r2["body"] and "E-mail ou senha incorretos." in r1["body"]
    assert "cookies" not in r1


def test_cinco_erros_travam_a_conta_inclusive_para_a_senha_certa(fonte):
    for _ in range(5):
        entrar(fonte, "saude@teste.invalid", "errada-teste-999")
    r, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert r["statusCode"] == 429 and sessao is None and "bloqueado" in r["body"]


def test_o_botao_sair_leva_o_token_da_sessao_e_sair_sem_ele_e_recusado_sem_derrubar_a_sessao(fonte):
    """Um site de fora não derruba a sessão de ninguém: o formulário do botão Sair, na casca de toda página, leva o token da sessão."""
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    inicio = tratar(fonte, "/", sessao=sessao)["body"]
    assert f'action="{BASE}/sair" data-ui-sair><input type="hidden" name="token" value="{tela.token_do_formulario(SEGREDO, sessao)}">' in inicio
    for corpo in (None, {"token": "0" * 64}, {"token": tela.token_do_formulario(SEGREDO, "outra-sessao")}):
        r = tratar(fonte, "/sair", "POST", corpo, sessao=sessao)
        assert r["statusCode"] == 403 and "Envio recusado" in r["body"] and not r.get("cookies")
    assert tratar(fonte, "/", sessao=sessao)["statusCode"] == 200   # a sessão continua valendo
    assert tratar(fonte, "/sair", "POST")["statusCode"] == 303   # sem cookie não há sessão para derrubar: só leva ao login


def test_sair_apaga_o_cookie_e_a_sessao_velha_nao_vale_para_outra_assinatura(fonte):
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tratar(fonte, "/sair", "POST", {"token": tela.token_do_formulario(SEGREDO, sessao)}, sessao=sessao)
    assert r["statusCode"] == 303 and "Max-Age=0" in r["cookies"][0] and f"{tela.COOKIE}=;" in r["cookies"][0]
    assert tratar(fonte, "/sair", "GET", sessao=sessao)["statusCode"] == 405
    corpo, assinatura = sessao.split(".")
    adulterado = base64.urlsafe_b64encode(base64.urlsafe_b64decode(corpo).replace(b'"u":2', b'"u":1')).decode()
    for ruim in (f"{adulterado}.{assinatura}", f"{corpo}.{'0' * 64}", "lixo", f"{corpo}.", ""):
        assert tratar(fonte, "/", sessao=ruim or None)["statusCode"] == 303


def test_sessao_vencida_ou_de_outro_segredo_e_recusada():
    valor = tela.abrir_sessao(SEGREDO, 7, agora=1_000)
    assert tela.usuario_da_sessao(SEGREDO, valor, agora=1_000 + 60) == 7
    assert tela.usuario_da_sessao(SEGREDO, valor, agora=1_000 + tela.VALIDADE_SEGUNDOS + 1) is None
    assert tela.usuario_da_sessao("y" * 40, valor, agora=1_000 + 60) is None


def test_corpo_em_base64_e_metodo_nao_aceito(fonte):
    r = tratar(fonte, "/entrar", "POST", {"email": "saude@teste.invalid", "senha": CHAVE_SAUDE}, base64_=True)
    assert r["statusCode"] == 303
    assert tratar(fonte, "/entrar", "PUT")["statusCode"] == 405
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert tratar(fonte, "/plano-anual", "POST", sessao=sessao)["statusCode"] == 405


def test_texto_da_tela_escapa_html_e_nao_traz_palavra_proibida(fonte, con):
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    item = exemplo.itens_de_exemplo(CASCATA_TODAS)[0]

    class Hostil:
        def itens(self, secretarias):
            return [exemplo.Item(**{**item.__dict__, "objeto": "<script>alert(1)</script>", "secretaria": secretarias[0]["nome"],
                                    "secretaria_slug": secretarias[0]["slug"]})]

    corpo = tela.tratar(pedido("/plano-anual", sessao=sessao), fonte, SEGREDO, BASE, plano=Hostil())["body"]
    assert "<script>" not in corpo and "&lt;script&gt;" in corpo
    paginas = [tratar(fonte, "/entrar")["body"], tratar(fonte, "/", sessao=sessao)["body"], corpo,
               tratar(fonte, "/nada", sessao=sessao)["body"], tratar(fonte, "/plano-anual/1", sessao=sessao)["body"]]
    for texto in paginas:
        baixo = texto.lower()
        for proibida in ("chatbot", "ainda não", "ainda nao", "não existe", "não garant", "em breve"):
            assert proibida not in baixo
        assert not re.search(r"<style|<script>|style=|onclick=", baixo)  # a politica de conteudo so aceita arquivos do proprio site
        assert "/static/tela.js" in baixo or "<h1>entrar</h1>" in baixo or "não encontrada" in baixo
    assert "script-src 'self'" in tratar(fonte, "/entrar")["headers"]["content-security-policy"]


def test_sem_segredo_ou_funcao_a_tela_responde_503_sem_abrir_nada(monkeypatch):
    monkeypatch.delenv(tela.VARIAVEL_SEGREDO, raising=False)
    monkeypatch.delenv(tela.VARIAVEL_FUNCAO, raising=False)
    assert tela.handler(pedido("/"), None)["statusCode"] == 503
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, "curto")
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "funcao")
    assert tela.handler(pedido("/"), None)["statusCode"] == 503


REPASSE = "r" * 40


def com_repasse(evento, valor=REPASSE, nome=tela.CABECALHO_DO_REPASSE):
    return {**evento, "headers": {nome: valor}}


@pytest.fixture
def nuvem_configurada(monkeypatch):
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, SEGREDO)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "funcao")
    monkeypatch.setenv(tela.VARIAVEL_REPASSE, REPASSE)
    monkeypatch.setattr(tela.nuvem, "invocar", lambda *a, **k: pytest.fail("o pedido recusado nao pode chamar a funcao do banco"))


@pytest.mark.parametrize("evento", [
    pedido("/"),
    pedido("/entrar", "POST", {"email": "a@b.invalid", "senha": "x"}),
    pedido("/static/tela.css"),
    {**pedido("/"), "headers": {}},
    com_repasse(pedido("/"), "errado" * 8),
    com_repasse(pedido("/"), ""),
    com_repasse(pedido("/"), nome="x-outro-cabecalho"),
    {**pedido("/"), "headers": None},
])
def test_pedido_sem_o_cabecalho_do_repasse_leva_403_e_nao_chama_o_banco(nuvem_configurada, evento):
    r = tela.handler(evento, None)
    assert r["statusCode"] == 403 and "Set-Cookie" not in r["headers"] and "cookies" not in r
    assert REPASSE not in r["body"]


def test_com_o_cabecalho_certo_a_tela_atende_mesmo_com_o_nome_em_maiusculas(nuvem_configurada):
    assert tela.handler(com_repasse(pedido("/entrar")), None)["statusCode"] == 200
    assert tela.handler(com_repasse(pedido("/static/tela.css"), nome="X-Repasse-Bring"), None)["statusCode"] == 200


def test_sem_o_segredo_do_repasse_na_funcao_nem_o_cabecalho_certo_abre(nuvem_configurada, monkeypatch):
    monkeypatch.delenv(tela.VARIAVEL_REPASSE)
    assert tela.handler(com_repasse(pedido("/entrar"), ""), None)["statusCode"] == 403
    monkeypatch.setenv(tela.VARIAVEL_REPASSE, "curto")
    assert tela.handler(com_repasse(pedido("/entrar"), "curto"), None)["statusCode"] == 403


def test_funcao_do_banco_fora_do_ar_vira_503_generico(monkeypatch):
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, SEGREDO)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "funcao")
    monkeypatch.setenv(tela.VARIAVEL_REPASSE, REPASSE)
    monkeypatch.setattr(tela.nuvem, "invocar", lambda *a, **k: (_ for _ in ()).throw(tela.nuvem.NuvemErro("segredo-no-erro")))
    r = tela.handler(com_repasse(pedido("/entrar", "POST", {"email": "a@b.invalid", "senha": "x"})), None)
    assert r["statusCode"] == 503 and "segredo-no-erro" not in r["body"]


def test_a_fonte_pela_lambda_entrega_a_operacao_e_o_resultado(monkeypatch):
    vistos = []

    def invocar(funcao, evento, api=None):
        vistos.append((funcao, evento))
        return {"ok": True, "op": evento["op"], "resultado": {"entrou": False, "motivo": "recusada"}}

    monkeypatch.setattr(tela.nuvem, "invocar", invocar)
    assert tela.fonte_pela_lambda("f").entrar("a@b.invalid", "x") == {"entrou": False, "motivo": "recusada"}
    assert vistos == [("f", {"op": "acesso.entrar", "email": "a@b.invalid", "chave": "x", "com_cascata": True})]
