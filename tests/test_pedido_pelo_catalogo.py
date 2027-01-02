"""O pedido da secretaria em texto livre (item 2.1 do fluxo, migração 0035): a secretaria escreve o que precisa e a quantidade, o sistema
encaixa o texto num item do catálogo federal e mostra o código e a descrição, ela confere ou troca por outro item e abre o pedido, que vira
processo na etapa do pedido e aparece em /processos. O texto que ela escreveu fica gravado junto do item, mesmo depois da troca. Quem vê o quê é a regra de
acesso por linha do Postgres. Usuários, senhas e itens são fictícios (o catálogo de teste tem poucas linhas)."""
import base64
import html
import re
import threading
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import compras_para_escolher, db, encaixe_no_catalogo, item_ja_escolhido, processo_da_compra
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from tests.test_encaixe_gabarito import QUASE_IGUAIS

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVES = {"central": "central-teste-0001", "saude": "saude-teste-0002", "educacao": "educacao-teste-0003"}
ITENS = [("material", 1001, "PAPEL SULFITE A4 BRANCO 75 G"), ("material", 1002, "PAPEL TOALHA INTERFOLHA"),
         ("servico", 2001, "SERVICO DE LIMPEZA PREDIAL"), ("material", 1003, "CANETA ESFEROGRAFICA AZUL")]


def semear_catalogo(con, extra=0):
    for tipo, codigo, descricao in ITENS:
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "VALUES (%s, %s, %s, 1, 'GRUPO', 'ativo', '2026-12-20')", (tipo, codigo, descricao))
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "VALUES ('material', 1999, 'PAPEL CARBONO ANTIGO', 1, 'GRUPO', 'inativo', '2026-12-20')")
    if extra:   # linhas de enchimento, com palavras variadas, para medir o tempo da busca
        con.execute(
            "INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
            "SELECT 'material', 100000 + g, 'ITEM ' || (ARRAY['MESA','CADEIRA','ARMARIO','LUVA','TINTA','CABO','FILTRO','BOMBA'])[1 + g %% 8] || ' '"
            " || (ARRAY['ACO','PLASTICO','MADEIRA','VIDRO','BORRACHA'])[1 + g %% 5] || ' MODELO ' || g, 1, 'GRUPO', 'ativo', '2026-12-20' "
            "FROM generate_series(1, %s) AS g", (extra,))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara=CHAVES["central"])
    for sec in ("saude", "educacao"):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=f"{sec}@teste.invalid", nome=f"{sec} de teste", papel="secretaria",
                             secretaria=sec, senha_clara=CHAVES[sec])
    semear_catalogo(conexao)
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def pedido(rota, metodo="GET", corpo=None, sessao=None, consulta=None):
    evento = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": []}
    if consulta is not None:
        evento["rawQueryString"] = consulta
    if sessao:
        evento["cookies"].append(f"{tela.COOKIE}={sessao}")
    if corpo is not None:
        evento["body"] = base64.b64encode(urlencode(corpo).encode()).decode()
        evento["isBase64Encoded"] = True
    return evento


def tratar(fonte, *args, **kw):
    return tela.tratar(pedido(*args, **kw), fonte, SEGREDO, BASE)


def sessao_de(fonte, quem):
    r = tratar(fonte, "/entrar", "POST", {"email": f"{quem}@teste.invalid", "senha": CHAVES[quem]})
    cookie = next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "="))
    return cookie.split(";")[0].split("=", 1)[1]


def tok(sessao):
    return tela.token_do_formulario(SEGREDO, sessao)


def campos_de(corpo):
    """O que o navegador enviaria desta página, sem JavaScript: os campos do pedido com o valor de cada um."""
    form = re.search(r"<form\b[^>]*data-pedido.*?</form>", re.sub(r"<template.*?</template>", "", corpo, flags=re.DOTALL), re.DOTALL)[0]
    campos = {a["name"]: a.get("value", "") for a in (dict(re.findall(r'([\w-]+)="([^"]*)"', i)) for i in re.findall(r"<input\b[^>]*>", form)) if "name" in a}
    campos |= dict(re.findall(r'<textarea\b[^>]*\bname="([^"]+)"[^>]*>(.*?)</textarea>', form, re.DOTALL))
    for nome, opcoes in re.findall(r'<select\b[^>]*\bname="([^"]+)"[^>]*>(.*?)</select>', form, re.DOTALL):
        campos[nome] = (re.findall(r'value="([^"]*)" selected', opcoes) or re.findall(r'value="([^"]*)"', opcoes))[0]
    return {k: html.unescape(v) for k, v in campos.items()}


def envia(fonte, sessao, pagina, acao, **muda):
    """O clique num botão da página, com os campos dela e o que a pessoa mudou."""
    return tratar(fonte, "/pedido", "POST", {**campos_de(pagina["body"]), "acao": acao, **muda}, sessao=sessao)


def escolhido(pagina, n=1):
    return campos_de(pagina["body"])[f"i_{n}"]


def gravados(con):
    return [tuple(l.values()) if isinstance(l, dict) else tuple(l) for l in con.execute(
        "SELECT tipo, codigo, texto, quantidade::int AS quantidade, unidade FROM item_do_pedido ORDER BY id").fetchall()]


def encaixa(fonte, sessao, linhas, **extra):
    """O passo 1: o texto livre e a quantidade de cada linha. Devolve a página com o item encaixado."""
    campos = {"token": tok(sessao), "acao": "encaixar", **extra}
    for n, (texto, qtd) in enumerate(linhas, 1):
        campos[f"t_{n}"], campos[f"n_{n}"] = texto, qtd
    return tratar(fonte, "/pedido", "POST", campos, sessao=sessao)


def abre(fonte, sessao, linhas, escolhas=None, buscas=None, **extra):
    """O passo 2: o que ela escreveu, o item que ela deixou escolhido e a troca digitada, se houver."""
    campos = {"token": tok(sessao), "acao": "abrir", **extra}
    for n, (texto, qtd) in enumerate(linhas, 1):
        campos[f"t_{n}"], campos[f"n_{n}"] = texto, qtd
    for n, valor in (escolhas or {}).items():
        campos[f"i_{n}"], campos[f"c_{n}"] = valor, tela.DA_PESSOA + linhas[n - 1][0]      # a marca que a página põe quando ela escolhe
    for n, valor in (buscas or {}).items():
        campos[f"b_{n}"] = valor
    return tratar(fonte, "/pedido", "POST", campos, sessao=sessao)


LINHAS = [("preciso de papel sulfite a4 branco", "20"), ("papel toalha", "3,5")]


def test_o_encaixe_tira_palavra_vazia_acento_e_plural_e_so_traz_item_ativo(con):
    assert encaixe_no_catalogo.palavras_do_item("Preciso comprar 20 unidades de Papéis Sulfite") [:1] != ["preciso"]
    e = encaixe_no_catalogo.encaixar(con, "resma de papel sulfite a4 branco")
    assert (e["item"]["tipo"], e["item"]["codigo"]) == ("material", 1001)   # sobra palavra ("resma"): o encaixe larga uma e acha
    e = encaixe_no_catalogo.encaixar(con, "papel carbono")
    assert e["item"] is None or e["item"]["codigo"] != 1999   # o item inativo nunca é oferecido
    assert all(a["codigo"] != 1999 for a in e["alternativas"])
    assert encaixe_no_catalogo.encaixar(con, "zzzzqq xxwwyy")["item"] is None
    assert encaixe_no_catalogo.encaixar(con, "limpeza predial")["item"]["tipo"] == "servico"


def test_a_secretaria_escreve_em_texto_livre_ve_o_item_encaixado_confirma_e_abre_o_pedido_que_vira_processo(fonte, con):
    saude = sessao_de(fonte, "saude")
    form = tratar(fonte, "/pedido", sessao=saude)
    assert form["statusCode"] == 200 and 'name="t_1"' in form["body"] and f'name="token" value="{tok(saude)}"' in form["body"]
    assert '<a href="/prefeituras/compras/compras" aria-current="page">' in form["body"]      # a compra nova começa em Compras (Decisão 291)
    passo2 = encaixa(fonte, saude, LINHAS)
    assert passo2["statusCode"] == 200
    for trecho in ("Material 1001 - PAPEL SULFITE A4 BRANCO 75 G", "Material 1002 - PAPEL TOALHA INTERFOLHA", "preciso de papel sulfite a4 branco",
                   visual.PROCURAR_OUTRO, visual.CONTINUAR_SEM_ESTE, "Escreva outro termo para procurar na lista oficial do governo. O texto do seu pedido não muda.", "Abrir pedido"):
        assert trecho in passo2["body"]
    assert "Trocar por outro item" not in passo2["body"]                              # a coluna saiu (26/12/2026)
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0   # ver o encaixe não abre nada
    r = abre(fonte, saude, LINHAS, escolhas={1: "material:1001", 2: "material:1002"})
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/completar?processo=1&feito=aberta"
    proc = con.execute("SELECT p.id, p.referencia, p.titulo, s.slug AS secretaria, si.slug AS sistema FROM processo p "
                       "JOIN secretaria s ON s.id = p.secretaria_id JOIN sistema si ON si.id = p.sistema_id").fetchone()
    assert (proc["secretaria"], proc["sistema"]) == ("saude", "edital-com-ia") and proc["referencia"].startswith("PED-")
    assert proc["titulo"].startswith("Pedido de 20 x PAPEL") and proc["titulo"].endswith("e mais 1")
    itens = con.execute("SELECT tipo, codigo, texto, quantidade FROM item_do_pedido ORDER BY codigo").fetchall()
    assert [(i["tipo"], i["codigo"], i["texto"], float(i["quantidade"])) for i in itens] == [
        ("material", 1001, "preciso de papel sulfite a4 branco", 20.0), ("material", 1002, "papel toalha", 3.5)]
    lista = tratar(fonte, "/processos", sessao=saude)["body"]
    assert proc["referencia"] in lista and "20 preciso de papel sulfite a4 branco e 3,5 papel toalha" in lista
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    assert [i["texto"] for i in processo_da_compra.itens_do_pedido(con, quem, proc["id"])] == ["preciso de papel sulfite a4 branco", "papel toalha"]


@pytest.mark.parametrize("texto, codigo", [("MACA FUJI", 332551), ("maca de resgate", 607935)])
def test_a_maca_fuji_abre_o_pedido_da_maca_que_ela_quis(fonte, con, texto, codigo):
    """Ela escreve sem o acento, vê o item já escolhido e abre o pedido: o que fica gravado é o item da fruta. A maca de resgate continua a maca."""
    for codigo_do_item, descricao, nome in QUASE_IGUAIS:
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "VALUES ('material', %s, %s, %s, 1, 'GRUPO', 'ativo', '2026-12-27')", (codigo_do_item, descricao, nome))
    s = sessao_de(fonte, "educacao")
    r = envia(fonte, s, encaixa(fonte, s, [(texto, "50")]), "abrir")
    assert r["statusCode"] == 303 and gravados(con)[0][1] == codigo


def test_a_troca_pela_lista_e_por_procurar_outro_guarda_o_texto_dela_e_o_item_novo(fonte, con):
    saude = sessao_de(fonte, "saude")
    # troca pela lista: o encaixe de "papel" oferece o outro papel como alternativa
    passo2 = encaixa(fonte, saude, [("papel", "5")])
    assert "Material 1001" in passo2["body"] and "Material 1002" in passo2["body"] and " hidden>" in re.search(r"<p[^>]*data-trocou[^>]*>", passo2["body"])[0]
    assert envia(fonte, saude, passo2, "abrir", i_1="material:1002")["statusCode"] == 303
    # Procurar outro: ela escreve outro nome, a página diz que trocou e mostra o item antes de abrir
    nova = envia(fonte, saude, passo2, "encaixar", p_1="caneta azul")
    assert escolhido(nova) == "material:1003" and " hidden>" not in re.search(r"<p[^>]*data-trocou[^>]*>", nova["body"])[0] and visual.ITEM_TROCADO in nova["body"]
    campos = campos_de(nova["body"])
    assert (campos["t_1"], campos["b_1"], campos["a_1"], campos["p_1"]) == ("papel", "caneta azul", "caneta azul", "")
    assert envia(fonte, saude, nova, "abrir")["statusCode"] == 303
    assert gravados(con) == [("material", 1002, "papel", 5, "unidade"), ("material", 1003, "papel", 5, "unidade")]      # item trocado, texto dela guardado


def test_a_procura_que_traz_o_mesmo_item_e_a_que_nao_acha_nada_dizem_isso_e_o_item_continua(fonte, con):
    saude = sessao_de(fonte, "saude")
    caneta = envia(fonte, saude, encaixa(fonte, saude, [("papel", "5")]), "encaixar", p_1="caneta azul")
    mesma = envia(fonte, saude, caneta, "encaixar", p_1="caneta esferográfica")
    assert escolhido(mesma) == "material:1003" and visual.MESMO_ITEM in mesma["body"] and visual.ITEM_TROCADO not in re.sub(r'data-trocado="[^"]*"', "", mesma["body"])
    nada = envia(fonte, saude, caneta, "encaixar", p_1="zzzzqq xxwwyy")
    assert escolhido(nada) == "material:1003" and "Não achamos “zzzzqq xxwwyy” na lista oficial do governo. O item de antes continua." in nada["body"]
    assert '<details class="outro-item" open>' in nada["body"] and campos_de(nada["body"])["b_1"] == "caneta azul"
    # sem mexer mais em nada, o pedido abre com o item que ela viu
    assert envia(fonte, saude, nada, "abrir", p_1="")["statusCode"] == 303 and gravados(con) == [("material", 1003, "papel", 5, "unidade")]


def test_o_nome_digitado_em_procurar_outro_e_nao_procurado_volta_para_ela_conferir_e_nada_e_gravado(fonte, con):
    saude = sessao_de(fonte, "saude")
    passo2 = encaixa(fonte, saude, [("papel", "2")])
    r = envia(fonte, saude, passo2, "abrir", p_1="caneta azul")
    assert r["statusCode"] == 200 and "Confira a linha 1 e clique em Abrir pedido. Nada foi gravado ainda." in r["body"] and escolhido(r) == "material:1003"
    assert gravados(con) == []
    # a troca de antes, com outro item na lista: o nome que trocou não é o que gerou a lista na tela
    r = envia(fonte, saude, r, "abrir", b_1="papel")
    assert r["statusCode"] == 200 and campos_de(r["body"])["a_1"] == "papel" and gravados(con) == []
    # na página que voltou sem achar nada, o clique repetido não fica preso
    nada = envia(fonte, saude, passo2, "abrir", p_1="zzzzqq")
    assert nada["statusCode"] == 200 and campos_de(nada["body"])["p_1"] == "zzzzqq" and gravados(con) == []


def test_o_que_o_catalogo_nao_tem_avisa_e_o_pedido_segue_com_o_texto_dela(fonte, con):
    """Decisão 69. O item sem código aparece em quem lê o pedido: a lista de itens, a de processos, e o texto da busca das compras parecidas não muda."""
    saude, quem = sessao_de(fonte, "saude"), acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    passo2 = encaixa(fonte, saude, [("zzzzqq xxwwyy", "3"), ("papel", "1")], u_1="caixa")
    assert passo2["statusCode"] == 200 and passo2["body"].count(visual.NAO_ACHAMOS) == 1
    assert [re.sub(r"<template.*?</template>", "", passo2["body"], flags=re.S).count(f">{x}<") for x in (visual.PROCURAR_OUTRO, visual.CONTINUAR_MESMO_ASSIM, visual.CONTINUAR_SEM_ESTE)] == [2, 1, 2]      # as duas saídas nas duas linhas, e a opção da lista, que só serve sem JavaScript
    assert escolhido(passo2) == visual.SEM_ITEM and "Falta o item" not in passo2["body"]
    assert envia(fonte, saude, passo2, "abrir")["statusCode"] == 303
    assert gravados(con) == [(None, None, "zzzzqq xxwwyy", 3, "caixa"), ("material", 1002, "papel", 1, "unidade")]
    processo = con.execute("SELECT id, titulo FROM processo").fetchone()
    assert processo["titulo"] == "Pedido de 3 x zzzzqq xxwwyy e mais 1" and "Zzzzqq xxwwyy (3 caixas) e papel" in tratar(fonte, "/processos", sessao=saude)["body"]
    [sem, _] = processo_da_compra.itens_do_pedido(con, quem, processo["id"])
    assert (sem["tipo"], sem["codigo"], sem["descricao"], sem["texto"], sem["unidade"]) == (None, None, None, "zzzzqq xxwwyy", "caixa")
    assert compras_para_escolher.pedido(con, quem, processo["id"])["texto"] == "zzzzqq xxwwyy; papel"


def test_continuar_sem_este_item_segue_com_o_texto_dela_e_a_escolha_fica_quando_a_pagina_volta(fonte, con):
    """O catálogo tem roteador e não tem o que ela pediu: só ela sabe disso, e diz no botão Continuar sem este item, ou na última opção da lista, sem JavaScript."""
    saude = sessao_de(fonte, "saude")
    passo2 = encaixa(fonte, saude, [("papel de um tipo que o governo não tem", "2")])
    assert f'<option value="{visual.SEM_ITEM}" data-ja-a-vista>{visual.CONTINUAR_SEM_ESTE}</option></select>' in passo2["body"]
    volta = envia(fonte, saude, passo2, "encaixar", i_1=visual.SEM_ITEM)
    assert escolhido(volta) == visual.SEM_ITEM and " hidden>" not in re.search(r"<p[^>]*data-segue-com-o-texto[^>]*>", volta["body"])[0]
    assert envia(fonte, saude, volta, "abrir")["statusCode"] == 303
    assert gravados(con) == [(None, None, "papel de um tipo que o governo não tem", 2, "unidade")]


def test_a_linha_que_ninguem_viu_sem_item_nao_grava_antes_de_ela_ver(fonte, con):
    saude = sessao_de(fonte, "saude")
    r = abre(fonte, saude, [("zzzzqq xxwwyy", "1")])                                    # a consulta da linha não voltou, e ela clicou em Abrir pedido
    assert r["statusCode"] == 200 and visual.NAO_ACHAMOS in r["body"] and "Confira a linha 1" in r["body"] and gravados(con) == []
    assert envia(fonte, saude, r, "abrir")["statusCode"] == 303 and gravados(con) == [(None, None, "zzzzqq xxwwyy", 1, "unidade")]


def test_o_banco_so_guarda_o_item_do_catalogo_inteiro_ou_nenhum(con):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    processo = processo_da_compra.abrir_pedido(con, quem, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": 1, "texto": "x"}])["id"]
    for tipo, codigo, descricao in (("material", None, None), (None, 1001, "PAPEL"), ("material", 1001, None)):
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute("INSERT INTO item_do_pedido (processo_id, tipo, codigo, descricao, texto, quantidade) VALUES (%s, %s, %s, %s, 'x', 1)", (processo, tipo, codigo, descricao))


def test_a_unidade_vem_escolhida_e_vai_com_o_item(fonte, con):
    """Decisão 258. A lista já vem em unidade, a escolha dela é gravada, e a página aberta antes, que não tinha o campo, continua abrindo o pedido."""
    saude = sessao_de(fonte, "saude")
    form = tratar(fonte, "/pedido", sessao=saude)["body"]
    assert '<th scope="col">Unidade</th>' in form and '<select id="u_1" name="u_1"><option value="unidade" selected>unidade</option>' in form
    assert set(visual.UNIDADES_DO_PEDIDO) >= {"unidade", "par", "caixa", "pacote", "conjunto", "quilo", "litro", "metro"} and len(set(visual.UNIDADES_DO_PEDIDO)) == 29
    assert set(visual.UNIDADES_DO_PEDIDO) >= {"kit", "cápsula", "bisnaga", "peça", "envelope", "bloco"}
    assert all(1 <= len(u) <= processo_da_compra.TAMANHO_DA_UNIDADE for u in visual.UNIDADES_DO_PEDIDO)
    passo2 = encaixa(fonte, saude, LINHAS[:1], u_1="pacote")
    assert '<option value="pacote" selected>' in passo2["body"]
    ruim = envia(fonte, saude, passo2, "abrir", u_1="fardo")
    assert ruim["statusCode"] == 400 and "Escolha na lista a unidade de cada linha." in ruim["body"] and gravados(con) == []
    assert envia(fonte, saude, passo2, "abrir")["statusCode"] == 303
    assert abre(fonte, saude, [("papel", "2")], {1: "material:1001"})["statusCode"] == 303
    assert [g[4] for g in gravados(con)] == ["pacote", None]


@pytest.mark.parametrize("digitada,vale,no_titulo", [
    ("1.000", 1000, "1000"), ("1000", 1000, "1000"), ("1,5", 1.5, "1,5"), ("1.000,50", 1000.5, "1000,5"), ("2.500", 2500, "2500"), ("10.000", 10000, "10000"), ("1.234.567", 1234567, "1234567"),
    ("1 000", 1000, "1000"), ("1.5", 1.5, "1,5"), ("0.250", 0.25, "0,25"), ("0,250", 0.25, "0,25"), ("1234.5", 1234.5, "1234,5"), ("1,125", 1.125, "1,125")])
def test_a_quantidade_gravada_e_a_que_a_pessoa_escreveu(fonte, con, digitada, vale, no_titulo):
    """O ponto do milhar era lido como vírgula: 1.000 papéis viravam 1, e nada avisava."""
    saude = sessao_de(fonte, "saude")
    passo2 = encaixa(fonte, saude, [("papel", digitada)])
    assert campos_de(passo2["body"])["n_1"] == digitada and envia(fonte, saude, passo2, "abrir")["statusCode"] == 303
    assert float(con.execute("SELECT quantidade FROM item_do_pedido").fetchone()["quantidade"]) == vale
    assert con.execute("SELECT titulo FROM processo").fetchone()["titulo"].startswith(f"Pedido de {no_titulo} x PAPEL")


def test_a_quantidade_que_falta_diz_qual_e_a_linha(fonte, con):
    saude = sessao_de(fonte, "saude")
    for ruim in ("", "dez", "0", "-1", "1.00.0", "1.000.00"):
        r = abre(fonte, saude, [("papel", "1.000"), ("caneta azul", ruim), ("papel toalha", ruim)], {1: "material:1001", 2: "material:1003", 3: "material:1002"})
        assert r["statusCode"] == 400 and "de uma quantidade maior que zero. Confira a linha 2." in r["body"], ruim
    assert gravados(con) == []


def test_todo_campo_de_numero_das_telas_le_o_ponto_do_milhar(monkeypatch):
    """Decisão 236. São três campos: a quantidade do pedido e os dois valores do filtro do plano anual, e os três passam por _valor."""
    fontes = "".join((tela.PASTA_ESTATICA.parent / nome).read_text(encoding="utf-8") for nome in ("tela_visual.py", "tela_compras_parecidas.py", "fornecedores_na_tela.py"))
    # {nome} é o dia de _campo_data, que quem lê é tela_do_piloto._data
    assert re.findall(r'<input\b[^>]*?name="([^"]+)"[^>]*?inputmode="(?:decimal|numeric)"', fontes) == ["n_{n}", "{nome}", "vmin", "vmax"]
    vistos = {}
    monkeypatch.setattr(tela.exemplo, "filtrar", lambda itens, **filtros: vistos.update(filtros) or [])
    monkeypatch.setattr(tela.exemplo, "ordenar", lambda itens, *a, **k: itens, raising=False)
    tela._filtrar_do_painel([], {"ano": 2026, "secretaria": "", "situacao": "", "vmin": "1.000", "vmax": "R$ 1.234.567,89", "q": "", "ordem": "", "dir": ""})
    assert (float(vistos["vmin"]), float(vistos["vmax"])) == (1000.0, 1234567.89)


def test_o_pedido_com_cpf_avisa_e_abre_mesmo_assim(fonte, con):
    """Decisão 264. A regra do que é CPF é a do sistema, com e sem JavaScript, e nada do que sai do sistema mostra o número."""
    saude, numero = sessao_de(fonte, "saude"), "529.982.247" + "-25"
    ligado = lambda corpo: " hidden" not in re.search(r"<div[^>]*data-aviso-do-cpf[^>]*>", corpo)[0]
    sem = encaixa(fonte, saude, [("papel", "1")])
    assert not ligado(sem["body"]) and visual.LINHA_COM_CPF not in sem["body"] and not ligado(tratar(fonte, "/pedido", sessao=saude)["body"])
    com = encaixa(fonte, saude, [("papel", "1"), (f"papel para {numero}", "1")])
    assert ligado(com["body"]) and "Este pedido tem um CPF. Tire o número antes de continuar." in com["body"] and com["body"].count(visual.LINHA_COM_CPF) == 1
    linha = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "linha", "n": "2", "t": f"papel para {numero}"}, sessao=saude)["body"]
    assert "data-tem-cpf" in linha and visual.LINHA_COM_CPF in linha
    assert envia(fonte, saude, com, "abrir", i_1=visual.SEM_ITEM, t_1=f"visita de {numero}", a_1=f"visita de {numero}", c_1=f"{tela.DA_PESSOA}visita de {numero}")["statusCode"] == 303
    assert con.execute("SELECT count(*) AS n FROM processo WHERE titulo LIKE '%%982%%'").fetchone()["n"] == 0      # o título não leva o número
    assert numero not in tratar(fonte, "/processos", sessao=saude)["body"]


def test_mais_uma_linha_sem_javascript_e_o_teto_de_50(fonte):
    """Decisão 267. A página abre com 5 linhas, cada clique põe mais uma, e o que já estava escrito continua."""
    saude = sessao_de(fonte, "saude")
    linhas = lambda corpo: len(re.findall(r'<tr data-linha="\d', corpo))
    pagina = tratar(fonte, "/pedido", sessao=saude)
    assert linhas(pagina["body"]) == visual.LINHAS_QUE_ABREM == 5 and "Cabem até 50 itens num pedido." in pagina["body"]
    pagina = envia(fonte, saude, pagina, "mais", t_1="papel", n_1="")                    # sem a quantidade, a linha nova não vira recusa
    assert pagina["statusCode"] == 200 and linhas(pagina["body"]) == 6 and "br-message danger" not in pagina["body"] and escolhido(pagina) == "material:1002"
    pagina = envia(fonte, saude, pagina, "mais", linhas="49")
    assert linhas(pagina["body"]) == 50 and "data-mais-uma hidden" in pagina["body"]      # o botão vem escondido, e o tela.js o mostra quando a pessoa elimina uma linha
    assert linhas(envia(fonte, saude, pagina, "mais", linhas="999")["body"]) == 50 and campos_de(pagina["body"])["t_1"] == "papel"


def test_a_secretaria_so_abre_e_so_ve_o_pedido_da_propria_secretaria_e_o_central_ve_todos_e_abre_por_ela(fonte, con):
    saude, educacao, central = (sessao_de(fonte, q) for q in ("saude", "educacao", "central"))
    esc = {1: "material:1001", 2: "material:1002"}
    assert abre(fonte, saude, LINHAS, esc, secretaria="educacao")["statusCode"] == 303   # o campo de secretaria forjado é ignorado
    assert con.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id").fetchone()["slug"] == "saude"
    assert "papel sulfite" not in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert "20 preciso de papel sulfite a4 branco" in tratar(fonte, "/processos", sessao=central)["body"]
    assert abre(fonte, central, LINHAS[:1], {1: "material:1001"}, secretaria="educacao")["statusCode"] == 303   # o central abre por outra secretaria
    assert "20 preciso de papel sulfite a4 branco" in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert abre(fonte, central, LINHAS[:1], {1: "material:1001"})["statusCode"] == 400   # o central sem secretaria
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 2


def test_o_postgres_e_quem_separa_os_itens_do_pedido_e_recusa_a_gravacao_em_secretaria_alheia(con):
    saude = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"])
    educacao = acesso.autenticar(con, "educacao@teste.invalid", CHAVES["educacao"])
    item = {"tipo": "servico", "codigo": 2001, "quantidade": 12, "texto": "limpeza", "escolha": {"por": "pessoa", "para": "limpeza"}}
    novo = processo_da_compra.abrir_pedido(con, saude.id, secretaria="saude", itens=[item])
    assert processo_da_compra.itens_do_pedido(con, educacao.id, novo["id"]) == []
    with acesso.visao_do_usuario(con, educacao.id) as v:
        assert v.execute("SELECT count(*) AS n FROM item_do_pedido").fetchone()["n"] == 0
    with pytest.raises(processo_da_compra.ProcessoInvalido):
        processo_da_compra.abrir_pedido(con, educacao.id, secretaria="saude", itens=[item])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with acesso.acao_do_usuario(con, educacao.id) as a:
            a.execute("INSERT INTO item_do_pedido (processo_id, tipo, codigo, texto, descricao, quantidade) VALUES (%s, 'servico', 2001, 'x', 'x', 1)",
                      (novo["id"],))
    assert con.execute("SELECT count(*) AS n FROM item_do_pedido").fetchone()["n"] == 1
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1


@pytest.mark.parametrize("itens,trecho", [
    ([], "de 1 a 50 itens"),
    ([{"tipo": "material", "codigo": 9999, "quantidade": 1, "texto": "x"}], "nao esta no catalogo"),
    ([{"tipo": "material", "codigo": 1999, "quantidade": 1, "texto": "x"}], "nao esta ativo"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": 0, "texto": "x"}], "maior que zero"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": -2, "texto": "x"}], "maior que zero"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": "abc", "texto": "x"}], "tem de ser um numero"),
    ([{"tipo": "outro", "codigo": 1001, "quantidade": 1, "texto": "x"}], "fora do catalogo"),
])
def test_pedido_fora_da_regra_e_recusado_sem_abrir_processo_nenhum(con, itens, trecho):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    retorno = compras_banco.executar(con, "pedido.abrir", {"usuario_id": quem, "secretaria": "saude", "itens": itens})
    assert retorno["aberto"] is False and trecho in retorno["texto"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0 and not con.in_transaction


@pytest.mark.parametrize("linhas,itens,frase", [
    ([("papel para a recepção", "2"), ("papel da impressora", "5")], {1: "material:1001", 2: "material:1001"}, "O item da linha 2 já está na linha 1."),
    ([("papel para a recepção", "2"), ("papel da impressora", "5")], {1: "material:1001", 2: "material:0001001"}, "O item da linha 2 já está na linha 1."),
    ([("propulsor", "1"), ("papel", "2"), ("Propulsor ", "3")], {1: "nenhum", 2: "material:1001", 3: "nenhum"}, "O texto da linha 3 já está na linha 1.")])
def test_cada_item_entra_uma_vez_so_no_pedido_tambem_no_servidor(fonte, con, linhas, itens, frase):
    """Ramon, 01/01/2027, às 12:40:51: "Itens absolutamente iguais não devem aparecer." Na linha sem número, vale o texto igual."""
    saude = sessao_de(fonte, "saude")
    r = abre(fonte, saude, linhas, itens)
    assert r["statusCode"] == 400 and frase in r["body"] and con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    itens[max(itens)] = "material:1002"
    assert abre(fonte, saude, linhas, itens)["statusCode"] == 303


def test_quem_le_os_itens_ve_as_duas_linhas(fonte, con):
    """Os leitores do item do pedido: a lista de itens, a de processos, o texto da busca das compras parecidas e o apagador de dado de teste."""
    saude = sessao_de(fonte, "saude")
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    r = abre(fonte, saude, [("papel para a recepção", "2"), ("papel da impressora", "5")], {1: "material:1001", 2: "material:1002"})
    assert r["statusCode"] == 303
    processo = con.execute("SELECT id FROM processo").fetchone()["id"]
    itens = processo_da_compra.itens_do_pedido(con, quem, processo)
    assert [(i["codigo"], i["texto"], float(i["quantidade"])) for i in itens] == [(1001, "papel para a recepção", 2.0), (1002, "papel da impressora", 5.0)]
    assert compras_para_escolher.pedido(con, quem, processo)["texto"] == "papel para a recepção; papel da impressora"
    assert "2 papel para a recepção e 5 papel da impressora" in tratar(fonte, "/processos", sessao=saude)["body"]
    con.execute("UPDATE processo SET referencia = 'TESTE-1'")
    assert con.execute("SELECT apagar_dado_de_teste() AS n").fetchone()["n"]["item_do_pedido"] == 2


def test_nenhuma_regra_do_banco_exige_codigo_sem_repeticao_no_pedido(con):
    # pg_index pela tabela deste teste. O filtro por indexdef na visão pg_indexes lê o índice de todos os esquemas, e falha quando outro teste apaga o dele
    unicas = con.execute("SELECT pg_get_indexdef(indexrelid) AS indexdef FROM pg_index WHERE indrelid = 'item_do_pedido'::regclass AND indisunique").fetchall()
    assert [u["indexdef"] for u in unicas if "codigo" in u["indexdef"]] == [] and len(unicas) == 1      # só a chave da linha


def test_a_consulta_de_uma_linha_devolve_so_a_coluna_dela_e_nao_grava(fonte, con):
    saude = sessao_de(fonte, "saude")
    linha = lambda **c: tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "linha", "n": "3", **c}, sessao=saude)
    r = linha(t="papel")
    assert r["statusCode"] == 200 and "<html" not in r["body"] and '<select id="i_3" name="i_3"' in r["body"] and 'name="a_3" value="papel"' in r["body"]
    outro = "material:1002" if '<option value="material:1001" selected>' in r["body"] else "material:1001"
    assert f'<option value="{outro}" selected>' in linha(t="papel", item=outro)["body"]          # o item que ela já tinha escolhido continua
    assert f'<option value="{visual.SEM_ITEM}" selected data-ja-a-vista>' in linha(t="papel", item=visual.SEM_ITEM, a="papel")["body"]
    assert visual.NAO_ACHAMOS in linha(t="zzzzqq")["body"] and 'name="a_3" value="zzzzqq"' in linha(t="zzzzqq")["body"]
    trocada = linha(t="papel", p="caneta azul", item=outro)["body"]
    assert '<option value="material:1003" selected>' in trocada and 'name="a_3" value="caneta azul"' in trocada and visual.ITEM_TROCADO in trocada
    assert '<option value="material:1003" selected>' in linha(t="papel", b="caneta azul", item="material:1003")["body"]
    assert [linha(t="papel", n=n)["statusCode"] for n in ("0", "51", "x", "")] == [400] * 4 and linha(t=" ")["statusCode"] == linha(p="papel")["statusCode"] == 400
    assert linha(t="papel", token="0" * 64)["statusCode"] == 403 and tratar(fonte, "/pedido", "POST", {"acao": "linha", "n": "1", "t": "papel"})["statusCode"] == 303
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0


def test_abrir_com_uma_linha_sem_item_ou_com_o_texto_mudado_mostra_o_item_e_nao_grava(fonte, con):
    saude = sessao_de(fonte, "saude")
    r = abre(fonte, saude, LINHAS, {1: "material:1001"}, a_1="preciso de papel sulfite a4 branco")      # a segunda não teve resposta
    assert r["statusCode"] == 200 and "Material 1002 - PAPEL TOALHA" in r["body"] and "Nada foi gravado ainda" in r["body"] and "br-message danger" not in r["body"]
    r = abre(fonte, saude, [("caneta azul", "2")], {1: "material:1001"}, a_1="papel sulfite")            # o texto mudou depois da consulta
    assert r["statusCode"] == 200 and '<option value="material:1003" selected>' in r["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    assert abre(fonte, saude, [("caneta azul", "2")], {1: "material:1003"}, a_1="caneta azul")["statusCode"] == 303


@pytest.mark.parametrize("quantas", [16, 50])
def test_o_teto_de_linhas_mora_num_lugar_so(fonte, con, monkeypatch, quantas):
    """Trocar LINHAS_DO_PEDIDO basta: a página, o tamanho do envio, a consulta de todas e a gravação acompanham."""
    monkeypatch.setattr(visual, "LINHAS_DO_PEDIDO", quantas)
    assert quantas <= processo_da_compra.MAXIMO_DE_ITENS_DO_PEDIDO
    saude = sessao_de(fonte, "saude")
    linhas = [((f"papel sulfite para a seção {n} " + "ã" * 500)[:500], str(n)) for n in range(1, quantas + 1)]
    assert f'data-teto="{quantas}"' in tratar(fonte, "/pedido", sessao=saude)["body"]
    pagina = encaixa(fonte, saude, linhas)
    assert pagina["statusCode"] == 200 and pagina["body"].count("<select id=\"i_") == quantas
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT tipo, 5000 + n, 'PAPEL SULFITE ' || n, grupo_codigo, grupo_nome, situacao, incluido_em FROM item_do_catalogo_federal, generate_series(1, %s) n WHERE tipo = 'material' AND codigo = 1001", (quantas,))
    r = abre(fonte, saude, linhas, {n: f"material:{5000 + n}" for n in range(1, quantas + 1)}, {n: linhas[n - 1][0] for n in range(1, quantas + 1)},
             **{f"a_{n}": linhas[n - 1][0] for n in range(1, quantas + 1)})
    assert r["statusCode"] == 303
    assert [int(l["quantidade"]) for l in con.execute("SELECT quantidade FROM item_do_pedido ORDER BY id").fetchall()] == list(range(1, quantas + 1))


ESPACOS_EM_QUE_DISCORDAM = "\x00\x1c\x1d\x1e\x1f\x85\ufeff"      # o espaço do navegador e o do Python, e o U+0000, que o banco não guarda


@pytest.mark.parametrize("marca", ESPACOS_EM_QUE_DISCORDAM + "\u00a0\u2028\u3000", ids=lambda c: f"U+{ord(c):04X}")
def test_o_caractere_invisivel_colado_no_texto_nao_impede_o_pedido(fonte, con, marca):
    """A página manda o texto já limpo, e o envio traz o texto como foi colado: os dois têm de dar o mesmo, no começo, no meio e no fim, nos dois campos."""
    saude = sessao_de(fonte, "saude")
    for texto in (f"{marca}caneta azul", f"caneta{marca}azul", f"caneta azul{marca}"):
        volta = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "encaixar", "n_1": "1", "t_1": "papel", "p_1": texto}, sessao=saude)
        assert campos_de(volta["body"])["b_1"] == "caneta azul"                          # o nome procurado também chega limpo
        for campos in ({"t_1": texto}, {"t_1": "papel", "b_1": texto}):
            r = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "abrir", "n_1": "1", "i_1": "material:1003", "a_1": "caneta azul", "c_1": tela.DA_PESSOA + campos["t_1"], **campos}, sessao=saude)
            assert r["statusCode"] == 303, (texto, campos)
    assert {l["texto"] for l in con.execute("SELECT texto FROM item_do_pedido").fetchall()} == {"caneta azul", "papel"}


def _pagina(fonte, sessao):
    return re.search(r'name="pagina" value="([^"]+)"', tratar(fonte, "/pedido", sessao=sessao)["body"])[1]


def test_o_segundo_clique_da_mesma_pagina_abre_o_processo_que_o_primeiro_gravou(fonte, con):
    saude, central = sessao_de(fonte, "saude"), sessao_de(fonte, "central")
    quantos = lambda: con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"]
    esc, pagina = {1: "material:1001", 2: "material:1002"}, _pagina(fonte, saude)
    for _ in range(3):
        assert abre(fonte, saude, LINHAS, esc, pagina=pagina)["statusCode"] == 303
    assert quantos() == 1 and con.execute("SELECT count(*) AS n FROM item_do_pedido").fetchone()["n"] == 2
    assert abre(fonte, saude, LINHAS[:1], {1: "material:1001"}, pagina=pagina)["statusCode"] == 303 and quantos() == 2      # o pedido mudou na mesma página
    assert abre(fonte, saude, LINHAS, esc, pagina=_pagina(fonte, saude))["statusCode"] == 303 and quantos() == 3           # a página aberta de novo
    assert abre(fonte, central, LINHAS, esc, pagina=pagina, secretaria="saude")["statusCode"] == 303 and quantos() == 4    # outra pessoa
    assert len({l["referencia"] for l in con.execute("SELECT referencia FROM processo").fetchall()}) == 4


def test_dois_envios_ao_mesmo_tempo_gravam_um_processo_so(novo_banco_url):
    """O segundo clique chega com o primeiro ainda gravando: ele espera a trava da escrita e encontra o processo."""
    url = novo_banco_url()
    um = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(um, acesso.carregar_cadastro())
    acesso.criar_usuario(um, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude", senha_clara=CHAVES["saude"])
    semear_catalogo(um)
    quem = acesso.autenticar(um, "saude@teste.invalid", CHAVES["saude"]).id
    conexoes, voltaram, largada = [um] + [db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA) for _ in range(3)], [], threading.Barrier(4)

    def envia(con):
        largada.wait()
        voltaram.append(processo_da_compra.abrir_pedido(con, quem, secretaria="saude", pagina="a1", itens=[
            {"tipo": "material", "codigo": 1001, "quantidade": "2.0", "texto": "papel", "escolha": {"por": "pessoa", "para": "papel"}}]))
    fios = [threading.Thread(target=envia, args=(c,)) for c in conexoes]
    [f.start() for f in fios], [f.join() for f in fios]
    assert len(voltaram) == 4 and len({v["id"] for v in voltaram}) == 1 and um.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    [c.close() for c in conexoes]


def test_a_referencia_que_coincide_com_a_de_outro_pedido_vira_outra(fonte, con):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    abrir = lambda texto: processo_da_compra.abrir_pedido(con, quem, secretaria="saude", pagina="a1", itens=[
        {"tipo": "material", "codigo": 1001, "quantidade": 1, "texto": texto, "escolha": {"por": "pessoa", "para": texto}}])
    primeiro = abrir("papel")
    con.execute("UPDATE item_do_pedido SET texto = 'outro pedido'")                   # como se os seis caracteres fossem os de outro
    segundo = abrir("papel")
    assert segundo["id"] != primeiro["id"] and segundo["referencia"] != primeiro["referencia"]


def test_a_linha_que_ficou_so_com_a_troca_nao_some_do_pedido(fonte, con):
    saude = sessao_de(fonte, "saude")
    r = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "abrir", "t_1": "papel", "n_1": "1", "i_1": "material:1001", "b_2": "caneta azul",
                                          "i_2": "material:1003", "a_2": "caneta azul"}, sessao=saude)
    assert r["statusCode"] == 400 and "Cada linha precisa do texto" in r["body"] and campos_de(r["body"])["b_2"] == "caneta azul"


def test_envio_do_pedido_sem_o_token_da_sessao_e_recusado_e_nada_e_aberto(fonte, con):
    saude = sessao_de(fonte, "saude")
    for campos in ({"acao": "abrir", "t_1": "papel", "n_1": "1", "i_1": "material:1001"},
                   {"acao": "abrir", "t_1": "papel", "n_1": "1", "i_1": "material:1001", "token": "0" * 64},
                   {"acao": "encaixar", "t_1": "papel", "n_1": "1"}):
        r = tratar(fonte, "/pedido", "POST", campos, sessao=saude)
        assert r["statusCode"] == 403 and "Envio recusado" in r["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0


def test_a_tela_recusa_quantidade_ruim_e_sem_sessao_leva_ao_login(fonte, con):
    saude = sessao_de(fonte, "saude")
    for qtd, trecho in (("", "quantidade"), ("zero", "maior que zero"), ("-1", "maior que zero")):
        r = abre(fonte, saude, [("papel sulfite", qtd)], {1: "material:1001"})
        assert r["statusCode"] == 400 and trecho in r["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    assert tratar(fonte, "/pedido")["statusCode"] == 303


def test_o_encaixe_em_texto_livre_responde_em_menos_de_1_segundo_com_50_mil_itens(novo_banco_url):
    """Com 50 mil itens de enchimento no banco de teste. A medida com os 350 mil itens está na PR."""
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude",
                         senha_clara=CHAVES["saude"])
    semear_catalogo(conexao, extra=50_000)
    fonte = tela.fonte_direta(conexao)
    saude = sessao_de(fonte, "saude")
    for texto in ("preciso de papel sulfite", "cadeira de madeira para a sala", "luva de borracha modelo 7", "1001", "tinta de aco inexistente"):
        t0 = time.perf_counter()
        pagina = encaixa(fonte, saude, [(texto, "1")])
        assert pagina["statusCode"] == 200 and time.perf_counter() - t0 < 1.0, texto
    conexao.close()


# ---------- o item escolhido pelo modelo (acao=escolher, 27/12/2026)

def _pedir_ao_modelo(fonte, monkeypatch, escolher, chave="parametro", **campos):
    from contato import escolha_do_item
    from contato import juiz_da_base_de_leitura as juiz
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, chave)
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", escolher)
    saude = sessao_de(fonte, "saude")
    return tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "escolher", "n": "2", "t": "papel", **campos}, sessao=saude)


def _da_caneta(texto, buscar, chave, prazo_s):
    return {"itens": [i for i in buscar(["caneta"]) if i["codigo"] == 1003]}


def test_sem_o_modelo_ou_sem_a_chave_a_resposta_e_vazia_e_a_linha_fica_como_esta(fonte, monkeypatch):
    from contato import escolha_do_item

    def fora_do_ar(*_, **__):
        raise escolha_do_item.EscolhaIndisponivel("o prazo acabou")
    for r in (_pedir_ao_modelo(fonte, monkeypatch, fora_do_ar), _pedir_ao_modelo(fonte, monkeypatch, _da_caneta, chave=""), _pedir_ao_modelo(fonte, monkeypatch, _da_caneta, t="1001")):
        assert (r["statusCode"], r["body"]) == (204, "")
    assert _pedir_ao_modelo(fonte, monkeypatch, _da_caneta, t="")["statusCode"] == 400


def test_a_pagina_que_volta_com_erro_mantem_o_item_que_so_o_modelo_achou(fonte):
    saude = sessao_de(fonte, "saude")
    enviar = lambda aplicada: tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "mais", "linhas": "1", "t_1": "papel", "n_1": "2", "i_1": "material:1003", "a_1": aplicada, "c_1": "pessoa:papel"}, sessao=saude)["body"]
    assert '<option value="material:1003" selected>' in enviar("papel")
    assert '<option value="material:1003"' not in enviar("lápis")      # o texto mudou, e o item era do texto velho


def test_a_linha_consultada_de_novo_mantem_a_escolha_dela_que_a_busca_nao_traz(fonte):
    """27/12/2026: o item que só o modelo achou se perdia quando a linha era consultada de novo. a é o texto de que saiu o item."""
    saude = sessao_de(fonte, "saude")
    linha = lambda **c: tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "linha", "n": "3", "t": "papel", **c}, sessao=saude)["body"]
    dela = '<option value="material:1003" selected>'
    assert "material:1003" not in linha() and dela in linha(item="material:1003", a="papel")
    assert dela in linha(item="material:1003", b="papel toalha", a="papel toalha")
    nada = linha(item="material:1003", a="papel", p="zzzzqq")            # procurou outro nome e não achou: "O item de antes continua"
    assert dela in nada and visual.TROCA_SEM_ITEM.format("zzzzqq") in nada
    for do_texto_velho in ({"a": "lápis"}, {}):                          # o item do texto velho não segue para o novo, nem na página aberta antes desta versão, que não manda a
        assert "material:1003" not in linha(item="material:1003", **do_texto_velho)


@pytest.mark.parametrize("n_papel, n_caneta", [(1, 2), (2, 1), (9, 4)])
def test_a_escolha_dela_fica_na_linha_dela_em_qualquer_ordem(fonte, con, n_papel, n_caneta):
    """As duas linhas com item que a busca daquele texto não traz. Uma terceira, sem resposta, faz a página voltar, e o Abrir pedido grava o que ela escolheu."""
    saude = sessao_de(fonte, "saude")
    campos = {"token": tok(saude), "linhas": "10", f"t_{n_papel}": "papel", f"n_{n_papel}": "2", f"i_{n_papel}": "material:1003", f"a_{n_papel}": "papel",
              f"t_{n_caneta}": "caneta azul", f"n_{n_caneta}": "1", f"i_{n_caneta}": "material:1001", f"a_{n_caneta}": "caneta azul"}
    campos |= {f"c_{n_papel}": tela.DA_PESSOA + "papel", f"c_{n_caneta}": tela.DA_PESSOA + "caneta azul"}
    volta = tratar(fonte, "/pedido", "POST", {**campos, "acao": "abrir", "t_10": "papel toalha", "n_10": "1"}, sessao=saude)["body"]
    assert "Confira a linha 10 e clique" in volta
    for n, item in ((n_papel, "material:1003"), (n_caneta, "material:1001")):
        assert f'<option value="{item}" selected>' in volta.split(f'<select id="i_{n}"')[1].split("</select>")[0]
    assert tratar(fonte, "/pedido", "POST", {**campos, "acao": "abrir"}, sessao=saude)["statusCode"] == 303
    assert {l["texto"]: l["codigo"] for l in con.execute("SELECT texto, codigo FROM item_do_pedido").fetchall()} == {"papel": 1003, "caneta azul": 1001}


def test_a_escolha_guardada_da_linha_que_nao_respondeu_aparece_antes_de_gravar(fonte, con):
    """g_n é a escolha dela que a página guardou e não conseguiu mostrar, porque a consulta da linha não voltou."""
    saude = sessao_de(fonte, "saude")
    r = abre(fonte, saude, [("papel", "2")], g_1="material:1003")
    assert "Confira a linha 1 e clique" in r["body"] and '<option value="material:1003" selected>' in r["body"]
    r = abre(fonte, saude, [("papel", "")], g_1="material:1003")         # falta a quantidade: a página volta com a escolha, que a consulta seguinte mantém
    assert r["statusCode"] == 400 and 'name="i_1" value="material:1003"' in r["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0


def test_a_palavra_inteira_vem_antes_da_que_so_tem_a_mesma_raiz():
    """Caso do Ramon, 27/12/2026: "poste" trazia posto de serviço, e "bota" trazia bote, porque a raiz do Postgres junta as duas."""
    from contato import encaixe_no_catalogo as encaixe
    linha = lambda *nomes: [{"descricao": n} for n in nomes]
    pares = [("poste", "POSTO DE SERVICO (VEICULO)", "POSTE CONCRETO"), ("bota", "BOTE INFLÁVEL", "BOTAS DE SEGURANÇA"), ("carta", "CARTÃO", "CARTA NÁUTICA"),
             ("cabo", "CABELO SINTÉTICO", "CABO ELÉTRICO"), ("pena", "CÓDIGO PENAL", "PENA CANETA")]
    for digitado, engana, certa in pares:
        lidas = []
        achadas = encaixe._so_a_palavra_inteira(digitado, linha(engana), lambda quantas: lidas.append(quantas) or linha(engana, certa))
        assert [l["descricao"] for l in achadas] == [certa] and lidas == [encaixe.LINHAS_ATE_A_PALAVRA_INTEIRA]
    # quando todas já têm a palavra inteira, a busca não lê de novo, e quando nenhuma tem, a lista fica como veio
    assert encaixe._so_a_palavra_inteira("poste", linha("POSTES DE MADEIRA"), lambda quantas: 1 / 0) == linha("POSTES DE MADEIRA")
    assert encaixe._so_a_palavra_inteira("pintar", linha("PINTURA PREDIAL"), lambda quantas: linha("PINTURA PREDIAL")) == linha("PINTURA PREDIAL")


def test_vinte_linhas_vao_ao_banco_em_chamadas_ao_mesmo_tempo_e_cada_uma_volta_na_sua_linha():
    import threading
    import time

    from contato import tela_do_piloto as tela

    class Banco:
        agora = maximo = 0
        trava = threading.Lock()

        def encaixar(self, usuario_id, textos):
            with self.trava:
                Banco.agora += 1
                Banco.maximo = max(Banco.maximo, Banco.agora)
            time.sleep(0.05)
            with self.trava:
                Banco.agora -= 1
            return [{"item": None, "alternativas": [], "texto": t} for t in textos]

    textos = [f"item numero {n}" for n in range(20)]
    achados = tela._procurar(Banco(), 1, [*textos, textos[0]])
    assert list(achados) == textos and all(e["texto"] == t for t, e in achados.items())
    assert Banco.maximo == tela.CONSULTAS_AO_MESMO_TEMPO and tela.TEXTOS_POR_CONSULTA <= 10


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------
# O item que ninguém escolheu para o texto da linha (28/12/2026). A sugestão da busca chega antes da escolha do modelo, e o pedido abria com ela.

def _guarda(con, texto, *codigos):
    """A resposta que o modelo já deu para este texto, com estes itens em ordem."""
    itens = [{"tipo": "material", "codigo": c} for c in codigos]
    item_ja_escolhido.guardar(con, item_ja_escolhido.resposta(texto, {"itens": itens, "a_vista": [], "por": "escolha"}), con.execute("SELECT id FROM prefeitura").fetchone()["id"])


@pytest.mark.parametrize("escolha,recusa", [
    (None, True),                                                # a tela não disse quem escolheu
    ({"por": "sistema", "para": "caneta azul"}, True),           # escolhido para outro texto
    ({"por": "pessoa", "para": "caneta azul"}, True),
    ({"por": "busca", "para": "papel toalha"}, True),            # a busca só sugere
    ({"por": "sistema", "para": "papel toalha"}, True),          # a resposta guardada deste texto tem outro item na frente
    ({"por": "pessoa", "para": "papel toalha"}, False)])         # ela pode ficar com o que quiser
def test_a_funcao_que_abre_o_pedido_recusa_o_item_que_ninguem_escolheu_para_o_texto(fonte, con, escolha, recusa):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    _guarda(con, "papel toalha", 1002, 1001)
    item = {"tipo": "material", "codigo": 1001, "quantidade": 1, "texto": "papel toalha", **({"escolha": escolha} if escolha else {})}
    volta = fonte.abrir_pedido(quem, "saude", [{**item, "texto": "caneta", "codigo": 1003, "escolha": {"por": "pessoa", "para": "caneta"}}, item])
    assert volta["aberto"] is not recusa and (volta.get("conferir") == [1]) is recusa
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == (not recusa)


def test_o_item_do_sistema_abre_com_a_resposta_guardada_e_antes_de_ela_chegar_a_tabela(fonte, con):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    item = {"tipo": "material", "codigo": 1002, "quantidade": 1, "texto": "papel toalha", "escolha": {"por": "sistema", "para": "papel toalha"}}
    assert fonte.abrir_pedido(quem, "saude", [item])["aberto"]      # a guarda não faz a página esperar, e pode chegar depois
    _guarda(con, "papel toalha", 1002, 1001)
    assert fonte.abrir_pedido(quem, "saude", [item] * 50)["aberto"]
    assert not fonte.abrir_pedido(quem, "saude", [item] * 49 + [{**item, "codigo": 1001}])["aberto"]


def test_a_tela_so_aceita_o_selo_do_texto_e_do_item_e_mostra_a_linha_para_conferir(fonte, con, monkeypatch):
    """Com o modelo ligado, a sugestão da busca vai sem selo, e o pedido que chega com ela volta com as opções à vista. O selo de uma linha não serve para outra."""
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    saude = sessao_de(fonte, "saude")
    linha = lambda texto: tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "linha", "n": "1", "t": texto}, sessao=saude)["body"]
    selo = lambda corpo: re.search(r'name="c_1" value="([^"]*)"', corpo)[1]
    assert selo(linha("papel toalha")) == "" and "<template data-por-confirmar>" in linha("papel toalha")
    _guarda(con, "papel toalha", 1001, 1002)
    com_selo = linha("papel toalha")
    assert selo(com_selo).startswith(tela.DO_SISTEMA) and 'value="material:1001" selected' in com_selo and "<template" not in com_selo
    assert selo(linha("1003")).startswith(tela.DO_SISTEMA)                               # quem digita o código escolheu o item
    campos = {"token": tok(saude), "acao": "abrir", "t_1": "papel toalha", "n_1": "1", "a_1": "papel toalha", "i_1": "material:1001", "c_1": selo(com_selo)}
    for muda in ({"c_1": ""}, {"i_1": "material:1002"}, {"t_1": "caneta", "a_1": "caneta"}, {"c_1": tela.DA_PESSOA + "caneta"}, {"c_1": "sistema:" + "0" * 32}):
        volta = tratar(fonte, "/pedido", "POST", {**campos, **muda}, sessao=saude)
        assert volta["statusCode"] == 200 and "Confira a linha 1 e clique em Abrir pedido. Nada foi gravado ainda." in volta["body"], muda
    assert gravados(con) == []
    assert tratar(fonte, "/pedido", "POST", campos, sessao=saude)["statusCode"] == 303


def test_o_envio_que_a_funcao_recusa_volta_com_o_item_da_resposta_guardada(fonte, con, monkeypatch):
    """A página ficou aberta, e a resposta guardada do texto trocou o item: o pedido não abre com o antigo, e a linha volta com o novo."""
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    saude = sessao_de(fonte, "saude")
    _guarda(con, "papel toalha", 1002, 1001)
    velho = {"token": tok(saude), "acao": "abrir", "t_1": "papel toalha", "n_1": "1", "a_1": "papel toalha", "i_1": "material:1001", "c_1": tela._selo(SEGREDO, "papel toalha", "material:1001")}
    volta = tratar(fonte, "/pedido", "POST", velho, sessao=saude)
    assert "Confira a linha 1 e clique em Abrir pedido." in volta["body"] and escolhido(volta) == "material:1002" and gravados(con) == []
    assert envia(fonte, saude, volta, "abrir")["statusCode"] == 303 and gravados(con)[0][1] == 1002
