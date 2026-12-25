"""O pedido da secretaria em texto livre (item 2.1 do fluxo, migração 0035): a secretaria escreve o que precisa e a quantidade, o sistema
encaixa o texto num item do catálogo federal e mostra o código e a descrição, ela confere ou troca por outro item e abre o pedido, que vira
processo na etapa do pedido e aparece em /processos. O texto que ela escreveu fica gravado junto do item, mesmo depois da troca. Quem vê o quê é a regra de
acesso por linha do Postgres. Usuários, senhas e itens são fictícios (o catálogo de teste tem poucas linhas)."""
import base64
import re
import threading
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import compras_para_escolher, db, encaixe_no_catalogo, processo_da_compra
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco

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
        campos[f"i_{n}"] = valor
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
    assert 'href="/prefeituras/compras/pedido"' in form["body"]
    passo2 = encaixa(fonte, saude, LINHAS)
    assert passo2["statusCode"] == 200
    for trecho in ("Material 1001 - PAPEL SULFITE A4 BRANCO 75 G", "Material 1002 - PAPEL TOALHA INTERFOLHA", "preciso de papel sulfite a4 branco",
                   "Trocar por outro item", "Abrir pedido"):
        assert trecho in passo2["body"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0   # ver o encaixe não abre nada
    r = abre(fonte, saude, LINHAS, escolhas={1: "material:1001", 2: "material:1002"})
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/processos?aberto=1"
    proc = con.execute("SELECT p.id, p.referencia, p.titulo, s.slug AS secretaria, si.slug AS sistema FROM processo p "
                       "JOIN secretaria s ON s.id = p.secretaria_id JOIN sistema si ON si.id = p.sistema_id").fetchone()
    assert (proc["secretaria"], proc["sistema"]) == ("saude", "edital-com-ia") and proc["referencia"].startswith("PED-")
    assert proc["titulo"].startswith("Pedido de 20 x PAPEL") and proc["titulo"].endswith("e mais 1")
    itens = con.execute("SELECT tipo, codigo, texto, quantidade FROM item_do_pedido ORDER BY codigo").fetchall()
    assert [(i["tipo"], i["codigo"], i["texto"], float(i["quantidade"])) for i in itens] == [
        ("material", 1001, "preciso de papel sulfite a4 branco", 20.0), ("material", 1002, "papel toalha", 3.5)]
    lista = tratar(fonte, "/processos", sessao=saude)["body"]
    assert proc["referencia"] in lista and "Pedido de 20 x PAPEL" in lista
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    assert [i["texto"] for i in processo_da_compra.itens_do_pedido(con, quem, proc["id"])] == ["preciso de papel sulfite a4 branco", "papel toalha"]


def test_a_troca_do_item_pela_lista_e_pelo_campo_de_busca_guarda_o_texto_dela_e_o_item_novo(fonte, con):
    saude = sessao_de(fonte, "saude")
    # troca pela lista: o encaixe de "papel" oferece o outro papel como alternativa
    passo2 = encaixa(fonte, saude, [("papel", "5")])
    assert "Material 1001" in passo2["body"] and "Material 1002" in passo2["body"]
    assert abre(fonte, saude, [("papel", "5")], escolhas={1: "material:1002"})["statusCode"] == 303
    # troca pelo campo "outro item": ela escreve o que quer no lugar e a página mostra o novo encaixe antes de abrir
    nova = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "encaixar", "t_1": "papel", "n_1": "2", "b_1": "caneta azul"}, sessao=saude)
    assert "Material 1003 - CANETA ESFEROGRAFICA AZUL" in nova["body"] and 'name="t_1" type="text" maxlength="500" value="papel"' in nova["body"]
    assert 'name="a_1" value="caneta azul"' in nova["body"]   # a página guarda a busca que gerou a lista
    assert abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1003"}, buscas={1: "caneta azul"}, a_1="caneta azul")["statusCode"] == 303
    linhas = con.execute("SELECT codigo, texto FROM item_do_pedido ORDER BY id").fetchall()
    assert [(l["codigo"], l["texto"]) for l in linhas] == [(1002, "papel"), (1003, "papel")]   # item trocado, texto original guardado


def test_a_busca_digitada_sem_atualizar_itens_volta_na_pagina_com_o_item_dela_e_nada_e_gravado(fonte, con):
    saude = sessao_de(fonte, "saude")
    # ela escreve "caneta azul" em Trocar por outro item e clica direto em Abrir pedido, com o papel ainda escolhido na lista
    r = abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1001"}, buscas={1: "caneta azul"})
    assert r["statusCode"] == 200 and "A linha 1 mudou de item, e nada foi gravado ainda." in r["body"]
    assert '<option value="material:1003" selected>' in r["body"] and 'name="b_1" type="text" maxlength="500" value="caneta azul"' in r["body"]
    assert 'name="a_1" value="caneta azul"' in r["body"] and con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    # o item escolhido também aparece entre os resultados da busca nova: mesmo assim a página volta, porque a busca não foi aplicada
    r = abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1001"}, buscas={1: "papel"}, a_1="caneta azul")
    assert r["statusCode"] == 200 and "A linha 1 mudou de item" in r["body"] and 'name="a_1" value="papel"' in r["body"]
    # confirmado o item da busca, o pedido abre com ele e com o texto dela
    assert abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1003"}, buscas={1: "caneta azul"}, a_1="caneta azul")["statusCode"] == 303
    assert [(l["codigo"], l["texto"]) for l in con.execute("SELECT codigo, texto FROM item_do_pedido").fetchall()] == [(1003, "papel")]


def test_texto_sem_item_no_catalogo_nao_abre_pedido(fonte, con):
    saude = sessao_de(fonte, "saude")
    passo2 = encaixa(fonte, saude, [("zzzzqq xxwwyy", "1")])
    assert passo2["statusCode"] == 200 and "Nenhum item do catálogo se encaixou" in passo2["body"]
    r = abre(fonte, saude, [("zzzzqq xxwwyy", "1")])
    assert r["statusCode"] == 400 and con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0


def test_a_secretaria_so_abre_e_so_ve_o_pedido_da_propria_secretaria_e_o_central_ve_todos_e_abre_por_ela(fonte, con):
    saude, educacao, central = (sessao_de(fonte, q) for q in ("saude", "educacao", "central"))
    esc = {1: "material:1001", 2: "material:1002"}
    assert abre(fonte, saude, LINHAS, esc, secretaria="educacao")["statusCode"] == 303   # o campo de secretaria forjado é ignorado
    assert con.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id").fetchone()["slug"] == "saude"
    assert "PAPEL SULFITE" not in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert "Pedido de 20 x PAPEL" in tratar(fonte, "/processos", sessao=central)["body"]
    assert abre(fonte, central, LINHAS[:1], {1: "material:1001"}, secretaria="educacao")["statusCode"] == 303   # o central abre por outra secretaria
    assert "Pedido de 20 x PAPEL" in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert abre(fonte, central, LINHAS[:1], {1: "material:1001"})["statusCode"] == 400   # o central sem secretaria
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 2


def test_o_postgres_e_quem_separa_os_itens_do_pedido_e_recusa_a_gravacao_em_secretaria_alheia(con):
    saude = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"])
    educacao = acesso.autenticar(con, "educacao@teste.invalid", CHAVES["educacao"])
    item = {"tipo": "servico", "codigo": 2001, "quantidade": 12, "texto": "limpeza"}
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


def test_o_mesmo_codigo_em_duas_linhas_abre_o_pedido_e_quem_le_os_itens_ve_as_duas(fonte, con):
    """Os leitores do item do pedido: a lista de itens, a de processos, o texto da busca das compras parecidas e o apagador de dado de teste."""
    saude = sessao_de(fonte, "saude")
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    r = abre(fonte, saude, [("papel para a recepção", "2"), ("papel da impressora", "5")], {1: "material:1001", 2: "material:1001"})
    assert r["statusCode"] == 303
    processo = con.execute("SELECT id FROM processo").fetchone()["id"]
    itens = processo_da_compra.itens_do_pedido(con, quem, processo)
    assert [(i["codigo"], i["texto"], float(i["quantidade"])) for i in itens] == [(1001, "papel para a recepção", 2.0), (1001, "papel da impressora", 5.0)]
    assert compras_para_escolher.pedido(con, quem, processo)["texto"] == "papel para a recepção; papel da impressora"
    assert "e mais 1" in tratar(fonte, "/processos", sessao=saude)["body"]
    con.execute("UPDATE processo SET referencia = 'TESTE-1'")
    assert con.execute("SELECT apagar_dado_de_teste() AS n").fetchone()["n"]["item_do_pedido"] == 2


def test_nenhuma_regra_do_banco_exige_codigo_sem_repeticao_no_pedido(con):
    # pg_index pela tabela deste teste. O filtro por indexdef na visão pg_indexes lê o índice de todos os esquemas, e falha quando outro teste apaga o dele
    unicas = con.execute("SELECT pg_get_indexdef(indexrelid) AS indexdef FROM pg_index WHERE indrelid = 'item_do_pedido'::regclass AND indisunique").fetchall()
    assert [u["indexdef"] for u in unicas if "codigo" in u["indexdef"]] == [] and len(unicas) == 1      # só a chave da linha


def test_a_consulta_de_uma_linha_devolve_so_a_coluna_dela_e_nao_grava(fonte, con):
    saude = sessao_de(fonte, "saude")
    linha = lambda **c: tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "linha", "n": "3", **c}, sessao=saude)  # noqa: E731
    r = linha(q="papel")
    assert r["statusCode"] == 200 and "<html" not in r["body"] and '<select id="i_3" name="i_3"' in r["body"] and 'name="a_3" value="papel"' in r["body"]
    outro = "material:1002" if '<option value="material:1001" selected>' in r["body"] else "material:1001"
    assert f'<option value="{outro}" selected>' in linha(q="papel", item=outro)["body"]          # o item que ela já tinha escolhido continua
    assert "Nenhum item do catálogo" in linha(q="zzzzqq")["body"] and 'name="a_3" value="zzzzqq"' in linha(q="zzzzqq")["body"]
    assert [linha(q="papel", n=n)["statusCode"] for n in ("0", "6", "x", "")] == [400] * 4 and linha(q=" ")["statusCode"] == 400
    assert linha(q="papel", token="0" * 64)["statusCode"] == 403 and tratar(fonte, "/pedido", "POST", {"acao": "linha", "n": "1", "q": "papel"})["statusCode"] == 303
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0


def test_abrir_com_uma_linha_sem_item_ou_com_o_texto_mudado_mostra_o_item_e_nao_grava(fonte, con):
    saude = sessao_de(fonte, "saude")
    r = abre(fonte, saude, LINHAS, {1: "material:1001"}, a_1="preciso de papel sulfite a4 branco")      # a segunda não teve resposta
    assert r["statusCode"] == 200 and "Material 1002 - PAPEL TOALHA" in r["body"] and "nada foi gravado ainda" in r["body"] and "br-message danger" not in r["body"]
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
    assert f'name="t_{quantas}"' in tratar(fonte, "/pedido", sessao=saude)["body"]
    pagina = encaixa(fonte, saude, linhas)
    assert pagina["statusCode"] == 200 and pagina["body"].count("<select id=\"i_") == quantas
    r = abre(fonte, saude, linhas, {n: "material:1001" for n in range(1, quantas + 1)}, {n: linhas[n - 1][0] for n in range(1, quantas + 1)},
             **{f"a_{n}": linhas[n - 1][0] for n in range(1, quantas + 1)})
    assert r["statusCode"] == 303
    assert [int(l["quantidade"]) for l in con.execute("SELECT quantidade FROM item_do_pedido ORDER BY id").fetchall()] == list(range(1, quantas + 1))


ESPACOS_EM_QUE_DISCORDAM = "\x00\x1c\x1d\x1e\x1f\x85\ufeff"      # o espaço do navegador e o do Python, e o U+0000, que o banco não guarda


@pytest.mark.parametrize("marca", ESPACOS_EM_QUE_DISCORDAM + "\u00a0\u2028\u3000", ids=lambda c: f"U+{ord(c):04X}")
def test_o_caractere_invisivel_colado_no_texto_nao_impede_o_pedido(fonte, con, marca):
    """A página manda o texto já limpo, e o envio traz o texto como foi colado: os dois têm de dar o mesmo, no começo, no meio e no fim, nos dois campos."""
    saude = sessao_de(fonte, "saude")
    for texto in (f"{marca}caneta azul", f"caneta{marca}azul", f"caneta azul{marca}"):
        for campos in ({"t_1": texto}, {"t_1": "papel", "b_1": texto}):
            r = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "abrir", "n_1": "1", "i_1": "material:1003", "a_1": "caneta azul", **campos}, sessao=saude)
            assert r["statusCode"] == 303, (texto, campos)
    assert {l["texto"] for l in con.execute("SELECT texto FROM item_do_pedido").fetchall()} == {"caneta azul", "papel"}


def _pagina(fonte, sessao):
    return re.search(r'name="pagina" value="([^"]+)"', tratar(fonte, "/pedido", sessao=sessao)["body"])[1]


def test_o_segundo_clique_da_mesma_pagina_abre_o_processo_que_o_primeiro_gravou(fonte, con):
    saude, central = sessao_de(fonte, "saude"), sessao_de(fonte, "central")
    quantos = lambda: con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"]  # noqa: E731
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
            {"tipo": "material", "codigo": 1001, "quantidade": "2.0", "texto": "papel"}]))
    fios = [threading.Thread(target=envia, args=(c,)) for c in conexoes]
    [f.start() for f in fios], [f.join() for f in fios]
    assert len(voltaram) == 4 and len({v["id"] for v in voltaram}) == 1 and um.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    [c.close() for c in conexoes]


def test_a_referencia_que_coincide_com_a_de_outro_pedido_vira_outra(fonte, con):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    abrir = lambda texto: processo_da_compra.abrir_pedido(con, quem, secretaria="saude", pagina="a1", itens=[  # noqa: E731
        {"tipo": "material", "codigo": 1001, "quantidade": 1, "texto": texto}])
    primeiro = abrir("papel")
    con.execute("UPDATE item_do_pedido SET texto = 'outro pedido'")                   # como se os seis caracteres fossem os de outro
    segundo = abrir("papel")
    assert segundo["id"] != primeiro["id"] and segundo["referencia"] != primeiro["referencia"]


def test_a_linha_escrita_so_em_trocar_por_outro_item_nao_some_do_pedido(fonte, con):
    saude = sessao_de(fonte, "saude")
    r = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "abrir", "t_1": "papel", "n_1": "1", "i_1": "material:1001", "b_2": "caneta azul",
                                          "i_2": "material:1003", "a_2": "caneta azul"}, sessao=saude)
    assert r["statusCode"] == 400 and "Cada linha precisa do texto" in r["body"] and 'name="b_2" type="text" maxlength="500" value="caneta azul"' in r["body"]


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
