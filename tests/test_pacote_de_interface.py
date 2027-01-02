"""O pacote de interface nas telas do piloto, pelo lado do servidor (27/12/2026). O lado do navegador está em tests/test_pacote_no_navegador.py.

Entrada: a tela sobre o banco de teste. O que acontece: cada teste pede uma página, um envio ou a renovação da sessão, e lê o que volta.
Saída: toda tela nasce com o pacote, a sessão se renova sem invalidar formulário aberto, quem entra de novo cai em Compras, quem abre o link de uma compra cai nela, e o aviso diz o que foi gravado."""
from __future__ import annotations

import ast
import base64
import json
import re
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests.test_tela_do_piloto import BASE, SEGREDO, consultar, entrar, pedido
from tests.test_telas_sem_corte_no_navegador import CHAVE, con  # noqa: F401 - o banco com as pessoas, o catálogo e as compras

PROIBIDO = re.compile(r"—|;|\bmarca\b|tente (de novo|novamente)|tentar (de novo|novamente)", re.I)


@pytest.fixture
def fonte(con):  # noqa: F811
    return tela.fonte_direta(con)


def abrir(fonte, rota, sessao, consulta="", metodo="GET", corpo=None, **mais):
    return tela.tratar({**pedido(rota, metodo, corpo, sessao=sessao), "rawQueryString": consulta, **mais}, fonte, SEGREDO, BASE)


def da_sessao(cookie):
    return json.loads(base64.urlsafe_b64decode(cookie.split(".")[0]))


# ---------------------------------------------------------------------------------------------------------
# A base comum.

def test_toda_pagina_leva_o_pacote_antes_do_tela_js_e_sem_defer(fonte):
    """Sem defer, a página só aparece com o pacote ligado, e nenhum clique passa antes dele."""
    _, sessao = entrar(fonte, "central@teste.invalid", CHAVE)
    for rota in ("/entrar", "/minha-senha", "/", "/pedido", "/processos", "/usuarios", "/custo-ia", "/fornecedores", "/busca", "/nao-existe"):
        cabeca, corpo = abrir(fonte, rota, "" if rota == "/entrar" else sessao)["body"].split("</head>")
        # quem já entrou leva também o script das páginas da compra, por último
        da_compra = ["compra.js"] if '<body class="app"' in corpo else []
        assert bool(da_compra) == (rota != "/entrar"), rota
        scripts = re.findall(r'<script src="[^"]*/static/([a-z.-]+)\?v=[0-9a-f]{8}"([^>]*)>', cabeca)
        assert [s[0] for s in scripts] == ["interface-ajustes.js", "interface.js", "tela.js", *da_compra], rota
        assert [("defer" in s[1], "async" in s[1]) for s in scripts] == [(False, False), (False, False), (True, False), *[(True, False) for _ in da_compra]], rota
        assert cabeca.index("interface.css") < cabeca.index("tela.css"), rota
    for nome in ("interface.css", "interface.js", "interface-ajustes.js"):
        r = abrir(fonte, f"/static/{nome}", "", "v=1")
        assert r["statusCode"] == 200 and "immutable" in r["headers"]["cache-control"] and r["body"] == (tela.PASTA_ESTATICA / nome).read_text(encoding="utf-8")


def test_nada_do_pacote_vem_de_fora_e_as_frases_seguem_a_regra_das_telas():
    pasta = tela.PASTA_ESTATICA
    for nome in ("interface.css", "interface.js", "interface-ajustes.js", "tela.js", "tela.css"):
        enderecos = set(re.findall(r"https?://[a-z0-9.]+", (pasta / nome).read_text(encoding="utf-8")))
        assert enderecos <= {"http://www.w3.org", "https://."}, (nome, enderecos)      # o nome do formato do desenho, que o navegador não abre, e o fim da frase "começando com https://."
    frases = lambda texto: dict(re.findall(r"(\w+): '([^']+)'", texto))  # noqa: E731
    pacote = (pasta / "interface.js").read_text(encoding="utf-8")
    todas = {**frases(pacote[pacote.index("const textos = {"):pacote.index("const tempos = {")]), **frases((pasta / "interface-ajustes.js").read_text(encoding="utf-8"))}
    assert len(todas) > 80 and {k: v for k, v in todas.items() if PROIBIDO.search(v)} == {}


def _nomes_de_fora(texto):
    """Os nomes declarados na função que abraça o script inteiro (dois espaços de recuo), com as linhas de cada um."""
    linhas_do_nome = {}
    for n, linha in enumerate(texto.split("\n"), 1):
        achou = re.match(r"  (?:function (?P<funcao>\w+)|(?:var|let|const) (?P<resto>.+))", linha)
        if not achou:
            continue
        if achou["funcao"]:
            linhas_do_nome.setdefault(achou["funcao"], []).append(n)
            continue
        fundo, espera = 0, True                    # "var a = f(x, y), b = 2;" declara a e b, e a vírgula de dentro dos parênteses não conta
        for pedaco in re.findall(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[\w$]+|[()\[\]{},;]""", achou["resto"]):
            if pedaco in "([{":
                fundo += 1
            elif pedaco in ")]}":
                fundo -= 1
            elif fundo <= 0 and pedaco == ";":
                break
            elif fundo == 0 and pedaco == ",":
                espera = True
            elif espera:
                linhas_do_nome.setdefault(pedaco, []).append(n)
                espera = False
    return linhas_do_nome


def test_nenhum_script_das_telas_declara_o_mesmo_nome_duas_vezes_na_funcao_de_fora():
    """Dois pacotes puseram um "lugar" cada um no compra.js (28/12/2026). O segundo apagou o primeiro, e o aviso de pedido aberto ficou em cima dos campos."""
    assert _nomes_de_fora("  var a = f(b, c), d = [e, g];\n    var a = 1;\n  function a(h) {") == {"a": [1, 3], "d": [1]}
    scripts = sorted((Path(tela.__file__).parent / "tela_estatica").glob("*.js"))
    assert "compra.js" in [s.name for s in scripts]
    for script in scripts:
        nomes = _nomes_de_fora(script.read_text(encoding="utf-8"))
        assert {nome: linhas for nome, linhas in nomes.items() if len(linhas) > 1} == {}, script.name


def test_o_guia_de_como_uma_tela_nova_usa_o_pacote_cabe_em_15_linhas_e_so_cita_o_que_existe():
    guia = ast.get_docstring(ast.parse((tela.PASTA_ESTATICA.parent / "tela_visual.py").read_text(encoding="utf-8")))
    guia = guia[guia.index("COMO UMA TELA NOVA"):]
    pacote = "".join((tela.PASTA_ESTATICA / n).read_text(encoding="utf-8") for n in ("interface.js", "tela.js"))
    assert len(guia.splitlines()) <= 15
    citados = set(re.findall(r"data-[a-z-]+", guia))
    assert len(citados) > 10 and [c for c in citados if c not in pacote] == []
    assert all(hasattr(visual, nome) for nome in ("aviso_certo", "faixa_de_erro", "_campo_data", "pagina_com_casca")) and hasattr(tela, "_data")


def test_nenhuma_letra_das_telas_fica_abaixo_de_14_pontos_e_todas_seguem_o_tamanho_do_navegador():
    for nome in ("tela.css", "tema-bring.css"):
        # a única letra zero é a da lista escondida atrás do campo de escrever, que ninguém vê
        tamanhos = re.findall(r"font-size:([^;}]+)", (tela.PASTA_ESTATICA / nome).read_text(encoding="utf-8").replace("select.ui-fora{font-size:0!important}", ""))
        assert tamanhos and all(re.fullmatch(r"[\d.]+rem", t) and float(t[:-3]) >= .875 for t in tamanhos), (nome, tamanhos)


# ---------------------------------------------------------------------------------------------------------
# A sessão.

def renovar(fonte, sessao, **cabecalhos):
    return abrir(fonte, "/renovar", sessao, metodo="POST", headers=cabecalhos)


def test_continuar_trabalhando_da_mais_8_horas_e_o_formulario_aberto_antes_segue_valendo(fonte):
    _, velha = entrar(fonte, "central@teste.invalid", CHAVE)
    corpo = abrir(fonte, "/pedido", velha)["body"]
    resta = int(re.search(r'data-ui-sessao="(\d+)" data-renova="' + BASE + '/renovar"', corpo)[1])
    assert tela.VALIDADE_SEGUNDOS - 5 <= resta <= tela.VALIDADE_SEGUNDOS
    quase_no_fim = tela.abrir_sessao(SEGREDO, da_sessao(velha)["u"], agora=__import__("time").time() - tela.VALIDADE_SEGUNDOS + 30, marca=da_sessao(velha)["s"])
    token = tela.token_do_formulario(SEGREDO, quase_no_fim)
    r = renovar(fonte, quase_no_fim)
    nova = r["cookies"][0].split(";")[0].split("=", 1)[1]
    assert (r["statusCode"], json.loads(r["body"])) == (200, {"segundos": tela.VALIDADE_SEGUNDOS}) and "HttpOnly; Secure; SameSite=Lax" in r["cookies"][0]
    assert da_sessao(nova)["ate"] - da_sessao(quase_no_fim)["ate"] > tela.VALIDADE_SEGUNDOS - 60
    assert tela.token_do_formulario(SEGREDO, nova) == token == tela.token_do_formulario(SEGREDO, velha)
    assert abrir(fonte, "/sair", nova, metodo="POST", corpo={"token": token})["statusCode"] == 303
    _, outra = entrar(fonte, "central@teste.invalid", CHAVE)
    assert tela.token_do_formulario(SEGREDO, outra) != token                                    # cada entrada é outra sessão, com outro token


def test_a_sessao_de_antes_desta_versao_continua_valendo_e_se_renova(fonte, con):  # noqa: F811
    """O cookie que já estava no navegador no dia da publicação não tem o nome da sessão."""
    corpo = base64.urlsafe_b64encode(json.dumps({"u": 1, "ate": int(__import__("time").time()) + 600}, separators=(",", ":")).encode()).decode()
    velho = f"{corpo}.{tela._assinar(SEGREDO, corpo)}"
    pagina = abrir(fonte, "/pedido", velho)
    token = tela._assinar(SEGREDO, "formulario|" + velho)                                        # o token como a versão anterior o fazia
    assert pagina["statusCode"] == 200 and f'name="token" value="{token}"' in pagina["body"]
    novo = renovar(fonte, velho)["cookies"][0].split(";")[0].split("=", 1)[1]
    assert tela.token_do_formulario(SEGREDO, novo) == token


def test_quem_perdeu_o_acesso_nao_renova(fonte, con):  # noqa: F811
    _, sessao = entrar(fonte, "saude@teste.invalid", CHAVE)
    assert renovar(fonte, sessao, **{"sec-fetch-site": "cross-site"})["statusCode"] == 401 and renovar(fonte, None)["statusCode"] == 401
    assert renovar(fonte, sessao[:-1] + ("0" if sessao[-1] != "0" else "1"))["statusCode"] == 401
    abrir(fonte, "/", sessao)                                                                    # a cópia do acesso fica 60 segundos na memória, e a renovação não a usa
    con.execute("UPDATE usuario SET acesso_bloqueado_em = '2026-12-27T10:00:00-03:00' WHERE email = 'saude@teste.invalid'")
    r = renovar(fonte, sessao)
    assert r["statusCode"] == 401 and "Max-Age=0" in r["cookies"][0]
    con.execute("UPDATE usuario SET acesso_bloqueado_em = NULL, sessoes_valem_desde = %s WHERE email = 'saude@teste.invalid'", (int(__import__("time").time()) + 5,))
    assert renovar(fonte, sessao)["statusCode"] == 401                                          # a senha foi trocada depois que esta sessão abriu


@pytest.mark.parametrize("consulta", ["", "q=papel%20a4&tipo=compra&pagina=3"])
def test_quem_entra_de_novo_cai_em_compras_de_qualquer_pagina(fonte, consulta):
    r = abrir(fonte, "/busca", None, consulta)
    destino = r["headers"]["location"].partition("?")[2]
    pagina = abrir(fonte, "/entrar", None, destino)["body"]
    volta = re.search(r'name="volta" value="([^"]+)"', pagina)[1].replace("&amp;", "&")
    assert volta == f"{BASE}/busca" + (f"?{consulta}" if consulta else "")
    errou = abrir(fonte, "/entrar", None, metodo="POST", corpo={"email": "central@teste.invalid", "senha": "errada-errada", "volta": volta})
    assert errou["statusCode"] == 401 and f'name="volta" value="{volta.replace("&", "&amp;")}"' in errou["body"] and 'value="central@teste.invalid"' in errou["body"]
    assert "errada-errada" not in errou["body"]
    assert abrir(fonte, "/entrar", None, metodo="POST", corpo={"email": "central@teste.invalid", "senha": CHAVE, "volta": volta})["headers"]["location"] == f"{BASE}/"


def _entra(fonte, volta, caiu="", quem="central"):
    r = abrir(fonte, "/entrar", None, metodo="POST", corpo={"email": f"{quem}@teste.invalid", "senha": CHAVE, "volta": volta, "caiu": caiu})
    assert r["statusCode"] == 303
    return r["headers"]["location"].removeprefix(BASE), r["cookies"][0].split(";")[0].split("=", 1)[1]


def test_quem_abre_o_link_de_uma_compra_entra_e_cai_nela(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    numero = re.search(r"processo=(\d+)", _pede(fonte, central, secretaria="educacao")["headers"]["location"])[1]
    link = f"/documento?processo={numero}&tipo=estudo_tecnico"
    pagina = abrir(fonte, "/entrar", None, abrir(fonte, "/documento", None, link.partition("?")[2])["headers"]["location"].partition("?")[2])["body"]
    assert f'name="volta" value="{BASE}{link.replace("&", "&amp;")}"' in pagina and 'name="caiu" value=""' in pagina
    errou = abrir(fonte, "/entrar", None, metodo="POST", corpo={"email": "central@teste.invalid", "senha": "errada-errada", "volta": BASE + link, "caiu": "1"})["body"]
    assert 'name="caiu" value="1"' in errou                                                          # a senha errada não muda para onde a pessoa vai
    assert _entra(fonte, BASE + link)[0] == link and abrir(fonte, "/compra", _entra(fonte, f"{BASE}/compra?processo={numero}")[1], f"processo={numero}")["statusCode"] == 200
    # a compra de outra secretaria responde como a que não existe
    destino, saude = _entra(fonte, f"{BASE}/compra?processo={numero}", quem="saude")
    de_outra, nenhuma = (abrir(fonte, "/compra", saude, f"processo={n}") for n in (numero, "999999"))
    sem_token = lambda r: re.sub(r'name="token" value="[^"]*"|data-ui-sessao="[0-9]+"', "", r["body"])  # noqa: E731
    assert destino == f"/compra?processo={numero}" and de_outra["statusCode"] == nenhuma["statusCode"] == 404 and sem_token(de_outra) == sem_token(nenhuma)


def test_a_sessao_que_caiu_no_meio_de_uma_compra_volta_a_lista_com_ela_no_alto(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    velha, nova = (re.search(r"processo=(\d+)", _pede(fonte, central, secretaria="educacao", pagina=p)["headers"]["location"])[1] for p in ("p1", "p2"))
    vencida = tela.abrir_sessao(SEGREDO, 1, agora=1_000_000)
    assert 'name="caiu" value="1"' in abrir(fonte, "/entrar", None, abrir(fonte, "/compra", vencida, f"processo={velha}")["headers"]["location"].partition("?")[2])["body"]
    primeira = lambda consulta, sessao=central: re.search(r'class="linha-compra.*?processo=(\d+)', abrir(fonte, "/compras", sessao, consulta)["body"], re.DOTALL)  # noqa: E731
    assert _entra(fonte, f"{BASE}/completar?processo={velha}#motivo", "1")[0] == f"/compras?alto={velha}"
    assert primeira(f"alto={velha}")[1] == velha and primeira("")[1] == nova
    assert primeira("alto=999999")[1] == primeira("alto=abc")[1] == nova                              # a que não existe não muda a lista
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE)
    assert primeira(f"alto={velha}", saude) is None                                                 # nem mostra a de outra secretaria


def test_a_funcao_do_banco_de_antes_abre_a_lista_sem_a_compra_no_alto(fonte, monkeypatch):
    chamar, pedidos = fonte._pedir, []

    def antiga(op, argumentos):
        pedidos.append(argumentos)
        if "alto" in argumentos:
            raise tela.FonteIndisponivel("compra.listar recebe ['usuario_id']")
        return chamar(op, argumentos)
    monkeypatch.setattr(fonte, "_pedir", antiga)
    assert fonte.compras(1, alto=7) == fonte.compras(1) and len(pedidos) == 3


def test_quem_entra_pelo_link_com_o_sistema_fora_do_ar_nao_perde_o_link():
    evento = lambda volta: {"rawPath": f"{BASE}/entrar", "requestContext": {"http": {"method": "POST"}}, "body": urlencode({"volta": volta})}  # noqa: E731
    assert tela._para_onde_volta(evento(f"{BASE}/compra?processo=5"), BASE)[0] == f"{BASE}/entrar?volta=" + quote(f"{BASE}/compra?processo=5", safe="")
    assert tela._para_onde_volta(evento("https://outro.invalid/compra?processo=5"), BASE)[0] == f"{BASE}/entrar"


@pytest.mark.parametrize("volta", ["https://outro.invalid/", "//outro.invalid/", f"{BASE}//outro.invalid", f"{BASE}/../fora", "/outra/pagina", f"{BASE}/sair", f"{BASE}/entrar?volta=x",
                                   f"{BASE}/static/tela.js", f"{BASE}/busca?q=a\\b", f"{BASE}/busca\r\nx: y", "javascript:alert(1)", BASE, f"{BASE}/" + "a" * 700, "https://outro.invalid/compra?processo=1", f"//outro.invalid{BASE}/compra?processo=1",
                                   f"https://outro.invalid{BASE}/compra?processo=1", f"{BASE}.outro.invalid/compra?processo=1", f"{BASE}/compra?processo=https://outro.invalid", f"{BASE}/compra?processo=0",
                                   f"{BASE}/compra", f"{BASE}/compra?processo=1&de=//outro.invalid", f"{BASE}/usuarios"])
def test_a_volta_nunca_leva_para_fora_das_telas(fonte, volta):
    r = abrir(fonte, "/entrar", None, metodo="POST", corpo={"email": "central@teste.invalid", "senha": CHAVE, "volta": volta})
    assert (r["statusCode"], r["headers"]["location"]) == (303, f"{BASE}/")


def test_a_sessao_vencida_diz_que_o_tempo_acabou_e_o_envio_nao_vira_pagina_de_volta(fonte):
    vencida = tela.abrir_sessao(SEGREDO, 1, agora=1_000_000)
    assert abrir(fonte, "/processos", vencida)["headers"]["location"] == f"{BASE}/entrar?motivo=tempo&volta=%2Fprefeituras%2Fcompras%2Fprocessos"
    assert abrir(fonte, "/pedido", vencida, metodo="POST", corpo={"acao": "abrir"})["headers"]["location"] == f"{BASE}/entrar?motivo=tempo"
    assert abrir(fonte, "/compras-parecidas", None, "processo=1&lista=1")["headers"]["location"].endswith("compras-parecidas%3Fprocesso%3D1")      # sem refazer a busca do clique


# ---------------------------------------------------------------------------------------------------------
# O que foi gravado, e o erro que só o servidor acha.

def _pede(fonte, sessao, **campos):
    return abrir(fonte, "/pedido", sessao, metodo="POST", corpo={"token": tela.token_do_formulario(SEGREDO, sessao), "acao": "abrir", "pagina": "p1", "linhas": "5", "t_1": "bola", "n_1": "2",
                                                               "a_1": "bola", "i_1": "material:1", "c_1": "pessoa:bola", **campos})


def test_o_pedido_aberto_diz_o_numero_e_leva_a_ele_so_para_quem_o_ve(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE)
    destino = _pede(fonte, central, secretaria="educacao")["headers"]["location"]
    numero = int(re.fullmatch(BASE + r"/completar\?processo=(\d+)&feito=aberta", destino)[1])       # antes da compra, os dados que completam o pedido
    aberta = abrir(fonte, "/completar", central, f"processo={numero}&feito=aberta")["body"]
    assert "<h1>Documento do pedido</h1>" in aberta and "Atenção, preencha as partes abaixo para completar o pedido." in aberta and "data-ui-aviso" not in aberta          # o aviso de pedido pronto saiu (Ramon, 02/01/2027)
    corpo = abrir(fonte, "/compra", central, f"processo={numero}&feito=aberta")["body"]
    referencia = re.search(r"PED-\d{4}-[0-9A-F]{6}", corpo)[0]
    assert f'data-ui-aviso="certo" role="status" data-tira="feito"><span>Pedido {referencia} aberto.</span>' in corpo
    assert f'href="{BASE}/completar?processo={numero}">Continuar</a>' in corpo            # o próximo passo é completar o pedido, que é a etapa 1
    assert _pede(fonte, central, secretaria="educacao")["headers"]["location"] == destino       # o mesmo envio, com o mesmo número, devolve o mesmo pedido
    for quem, consulta, codigo in ((saude, f"processo={numero}&feito=aberta", 404), (central, "processo=999999&feito=aberta", 404), (central, "processo=abc&feito=aberta", 404),
                                   (central, f"processo={numero}", 200), (central, f"processo={numero}&feito=outra", 200)):
        r = abrir(fonte, "/compra", quem, consulta)
        assert r["statusCode"] == codigo and "data-ui-aviso" not in r["body"]


def test_a_mudanca_no_usuario_diz_o_nome_e_traz_o_desfazer(fonte, con):  # noqa: F811
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    con.execute("UPDATE usuario SET nome = 'Rosa <b>Lima</b>' WHERE email = 'saude@teste.invalid'")
    alvo = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    token = tela.token_do_formulario(SEGREDO, central)
    destino = abrir(fonte, "/usuarios", central, metodo="POST", corpo={"token": token, "acao": "mudar", "alvo": str(alvo), "muda": "bloquear"})["headers"]["location"]
    assert destino == f"{BASE}/usuarios?feito=bloquear&quem={alvo}"
    aviso = re.search(r'<div data-ui-aviso="certo".*?</form></div>', abrir(fonte, "/usuarios", central, f"feito=bloquear&quem={alvo}")["body"], re.S)[0]
    assert "O acesso de Rosa &lt;b&gt;Lima&lt;/b&gt; foi bloqueado." in aviso and 'name="muda" value="desbloquear">Desfazer</button>' in aviso and f'value="{token}"' in aviso
    senha = abrir(fonte, "/usuarios", central, f"feito=senha&quem={alvo}")["body"]
    assert "A senha de Rosa" in senha and ">Desfazer<" not in senha                              # a senha antiga não volta
    for consulta in ("feito=bloquear&quem=999", "feito=bloquear", "feito=inventado&quem=1", f"quem={alvo}"):
        assert "data-ui-aviso" not in abrir(fonte, "/usuarios", central, consulta)["body"]


def test_o_erro_que_so_o_servidor_acha_sai_no_campo_dele(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    base = {"token": tela.token_do_formulario(SEGREDO, central), "nome": "Ana", "email": "ana@teste.invalid", "papel": "secretaria", "secretaria": "saude", "senha": CHAVE, "senha2": CHAVE}
    for muda, campo, frase in (({"senha2": CHAVE + "x"}, "u-senha2", visual.SENHAS_DIFERENTES), ({"papel": "x"}, "u-papel", "Escolha o perfil do usuário."),
                               ({"secretaria": ""}, "u-secretaria", visual.FALTA_A_SECRETARIA), ({"email": "saude@teste.invalid"}, "u-email", visual.EMAIL_REPETIDO)):
        corpo = abrir(fonte, "/usuarios", central, metodo="POST", corpo={**base, **muda})["body"]
        com_erro = re.findall(r'<(?:input|select) id="([^"]+)"[^>]*data-ui-erro="([^"]+)"', corpo)
        assert com_erro == [(campo, frase)] and corpo.count("data-so-sem-js") == 1 and 'value="Ana"' in corpo, campo


# ---------------------------------------------------------------------------------------------------------
# O dia escrito como se escreve aqui.

def test_o_dia_vai_e_volta_como_31_12_2026_e_nenhuma_tela_usa_o_campo_do_navegador(fonte, con):  # noqa: F811
    assert [str(tela._data(t)) for t in ("31/12/2026", "1/2/2026", "2026-12-31", "31/02/2026", "12/31/2026", "", "ontem")] == ["2026-12-31", "2026-02-01", "2026-12-31", "None", "None", "None", "None"]
    _, central = entrar(fonte, "central@teste.invalid", CHAVE)
    corpo = consultar(fonte, "/custo-ia", "de=01%2F12%2F2020&ate=2099-12-31", central)["body"]
    assert re.findall(r'name="(de|ate)" type="text"[^>]*value="([^"]*)"', corpo) == [("de", "01/12/2020"), ("ate", "31/12/2099")]
    fontes = "".join(p.read_text(encoding="utf-8") for p in tela.PASTA_ESTATICA.parent.glob("*na_tela.py")) + "".join(
        (tela.PASTA_ESTATICA.parent / n).read_text(encoding="utf-8") for n in ("tela_visual.py", "tela_compras_parecidas.py"))
    assert not re.search(r'type="(date|datetime-local|month|week|time)"', fontes)


# ---------------------------------------------------------------------------------------------------------
# O pedido de vários itens em Compras parecidas.

def test_os_itens_do_pedido_se_leem_com_virgula_e_a_busca_recebe_o_texto_de_sempre(fonte):
    """No ar, em 27/12/2026, a caixa do pedido mostrava os itens separados por ponto e vírgula. Só o que se lê muda: o texto que vai à busca e ao modelo é o mesmo."""
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE)
    destino = _pede(fonte, saude, t_2="bola de borracha", n_2="3", a_2="bola de borracha", i_2="material:1", c_2="pessoa:bola de borracha", i_1="nenhum")["headers"]["location"]
    corpo = abrir(fonte, "/compras-parecidas", saude, "processo=" + destino.partition("=")[2])["body"]
    assert re.search(r'<textarea id="cp-texto"[^>]*>([^<]*)</textarea>', corpo)[1] == "bola, bola de borracha"
    assert set(re.findall(r'name="texto" value="([^"]*)"', corpo)) == {"bola; bola de borracha"}
