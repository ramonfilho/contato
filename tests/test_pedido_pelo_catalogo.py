"""O pedido da secretaria em texto livre (item 2.1 do fluxo, migração 0035): a secretaria escreve o que precisa e a quantidade, o sistema
encaixa o texto num item do catálogo federal e mostra o código e a descrição, ela confere ou troca por outro item e abre o pedido, que vira
processo na etapa do pedido e aparece em /processos. O texto que ela escreveu fica gravado junto do item, mesmo depois da troca. Quem vê o quê é a regra de
acesso por linha do Postgres. Usuários, senhas e itens são fictícios (o catálogo de teste tem poucas linhas)."""
import base64
import re
import shutil
import threading
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import catalogo_federal, db, encaixe_no_catalogo, processo_da_compra
from contato import tela_do_piloto as tela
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
    assert "Material 1003 - CANETA ESFEROGRAFICA AZUL" in nova["body"] and 'name="t_1" value="papel"' in nova["body"]
    assert 'name="a_1" value="caneta azul"' in nova["body"]   # a página guarda a busca que gerou a lista
    assert abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1003"}, buscas={1: "caneta azul"}, a_1="caneta azul")["statusCode"] == 303
    linhas = con.execute("SELECT codigo, texto FROM item_do_pedido ORDER BY id").fetchall()
    assert [(l["codigo"], l["texto"]) for l in linhas] == [(1002, "papel"), (1003, "papel")]   # item trocado, texto original guardado


def test_a_busca_digitada_sem_atualizar_itens_volta_na_pagina_com_o_item_dela_e_nada_e_gravado(fonte, con):
    saude = sessao_de(fonte, "saude")
    # ela escreve "caneta azul" em Trocar por outro item e clica direto em Abrir pedido, com o papel ainda escolhido na lista
    r = abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1001"}, buscas={1: "caneta azul"})
    assert r["statusCode"] == 200 and "ainda não tinha sido aplicada" in r["body"]
    assert 'name="i_1" value="material:1003" checked>' in r["body"] and 'name="b_1" type="text" maxlength="500" value="caneta azul"' in r["body"]
    assert 'name="a_1" value="caneta azul"' in r["body"] and con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    # o item escolhido também aparece entre os resultados da busca nova: mesmo assim a página volta, porque a busca não foi aplicada
    r = abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1001"}, buscas={1: "papel"}, a_1="caneta azul")
    assert r["statusCode"] == 200 and "ainda não tinha sido aplicada" in r["body"] and 'name="a_1" value="papel"' in r["body"]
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
    ([{"tipo": "material", "codigo": 1001, "quantidade": 1, "texto": "x"}, {"tipo": "material", "codigo": 1001, "quantidade": 2, "texto": "y"}], "duas vezes"),
    ([{"tipo": "outro", "codigo": 1001, "quantidade": 1, "texto": "x"}], "fora do catalogo"),
])
def test_pedido_fora_da_regra_e_recusado_sem_abrir_processo_nenhum(con, itens, trecho):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    retorno = compras_banco.executar(con, "pedido.abrir", {"usuario_id": quem, "secretaria": "saude", "itens": itens})
    assert retorno["aberto"] is False and trecho in retorno["texto"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0 and not con.in_transaction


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


# A escolha do sistema só chega pré-selecionada (pedido do Ramon de 21/12/2026): os candidatos ficam todos na tela, cada um a um clique, e
# a troca fica guardada em troca_no_encaixe. O modelo é simulado: a escolha é uma função do teste no lugar de escolha_ligada.

def _radios(pagina, n=1):
    """As opções da linha n na página, na ordem, e a que veio marcada."""
    opcoes = re.findall(rf'<input type="radio" id="i_{n}_\d+" name="i_{n}" value="([^"]+)"( checked)?>', pagina)
    return [valor for valor, _ in opcoes], [valor for valor, marcado in opcoes if marcado]


def _sugerido(pagina, n=1):
    return re.search(rf'name="s_{n}" value="([^"]*)"', pagina).group(1)


def _trocas(con):
    return con.execute("SELECT processo_id, usuario_id, texto, busca, sugerido_tipo, sugerido_codigo, sugerido_por, escolhido_tipo, "
                       "escolhido_codigo, feita_em FROM troca_no_encaixe ORDER BY id").fetchall()


def test_a_escolha_do_modelo_vem_so_pre_selecionada_e_o_servidor_troca_com_um_clique(fonte, con, monkeypatch):
    saude = sessao_de(fonte, "saude")
    sem_modelo, _ = _radios(encaixa(fonte, saude, [("papel", "5")])["body"])
    assert len(sem_modelo) >= 2   # o caso só serve com mais de um candidato
    # o modelo simulado escolhe o último candidato da lista que recebe
    monkeypatch.setattr(encaixe_no_catalogo, "escolha_ligada", lambda: (lambda texto, lista: len(lista) - 1))
    pagina = encaixa(fonte, saude, [("papel", "5")])["body"]
    opcoes, marcadas = _radios(pagina)
    assert sorted(opcoes) == sorted(sem_modelo) and marcadas == [sem_modelo[-1]]   # todos na tela, o do modelo só marcado
    assert _sugerido(pagina) == sem_modelo[-1] + ":modelo"
    outro = next(o for o in opcoes if o != marcadas[0])
    # ela fica com o sugerido: o pedido abre e nenhuma troca é gravada
    assert abre(fonte, saude, [("papel", "5")], escolhas={1: marcadas[0]}, s_1=_sugerido(pagina))["statusCode"] == 303
    assert _trocas(con) == []
    # um clique em outro candidato: o pedido abre com ele e a troca fica guardada com o texto, o sugerido, o escolhido, quem e quando
    assert abre(fonte, saude, [("papel", "5")], escolhas={1: outro}, s_1=_sugerido(pagina))["statusCode"] == 303
    ultimo = con.execute("SELECT max(id) AS id FROM processo").fetchone()["id"]
    assert con.execute("SELECT tipo || ':' || codigo AS k FROM item_do_pedido WHERE processo_id = %s", (ultimo,)).fetchone()["k"] == outro
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    [troca] = _trocas(con)
    assert (troca["processo_id"], troca["usuario_id"], troca["texto"], troca["busca"]) == (ultimo, quem, "papel", None)
    assert f'{troca["sugerido_tipo"]}:{troca["sugerido_codigo"]}' == marcadas[0] and troca["sugerido_por"] == "modelo"
    assert f'{troca["escolhido_tipo"]}:{troca["escolhido_codigo"]}' == outro and troca["feita_em"][:4] == db.agora_iso()[:4]


def test_com_o_modelo_lento_a_tela_volta_a_busca_em_1_5_s_e_continua_a_um_clique(fonte, con, monkeypatch):
    saude = sessao_de(fonte, "saude")
    sem_modelo, marcadas_sem = _radios(encaixa(fonte, saude, [("papel", "5")])["body"])
    solta = threading.Event()

    def lento(texto, lista):
        solta.wait(10)
        return len(lista) - 1

    monkeypatch.setattr(encaixe_no_catalogo, "escolha_ligada", lambda: lento)
    try:
        t0 = time.perf_counter()
        pagina = encaixa(fonte, saude, [("papel", "5")])["body"]
        gasto = time.perf_counter() - t0
    finally:
        solta.set()
    assert encaixe_no_catalogo.LIMITE_DO_MODELO_S <= gasto < encaixe_no_catalogo.LIMITE_DO_MODELO_S + 0.5
    opcoes, marcadas = _radios(pagina)
    assert opcoes == sem_modelo and marcadas == marcadas_sem == [sem_modelo[0]]   # a ordem e o marcado da busca atual
    assert _sugerido(pagina) == sem_modelo[0] + ":busca"
    assert abre(fonte, saude, [("papel", "5")], escolhas={1: sem_modelo[1]}, s_1=_sugerido(pagina))["statusCode"] == 303
    [troca] = _trocas(con)
    assert troca["sugerido_por"] == "busca" and f'{troca["escolhido_tipo"]}:{troca["escolhido_codigo"]}' == sem_modelo[1]


def test_a_troca_pela_busca_digitada_guarda_a_busca_e_o_sugerido_do_texto(fonte, con):
    saude = sessao_de(fonte, "saude")
    pagina = encaixa(fonte, saude, [("papel", "2")])["body"]
    sugerido = _sugerido(pagina)
    assert sugerido.endswith(":busca")
    # ela escreve "caneta azul" em Trocar por outro item e atualiza: o sugerido do texto dela continua na página
    nova = tratar(fonte, "/pedido", "POST", {"token": tok(saude), "acao": "encaixar", "t_1": "papel", "n_1": "2", "b_1": "caneta azul",
                                             "s_1": sugerido}, sessao=saude)["body"]
    assert _sugerido(nova) == sugerido
    assert abre(fonte, saude, [("papel", "2")], escolhas={1: "material:1003"}, buscas={1: "caneta azul"}, a_1="caneta azul",
                s_1=_sugerido(nova))["statusCode"] == 303
    [troca] = _trocas(con)
    assert (troca["texto"], troca["busca"], troca["escolhido_codigo"]) == ("papel", "caneta azul", 1003)
    assert f'{troca["sugerido_tipo"]}:{troca["sugerido_codigo"]}:{troca["sugerido_por"]}' == sugerido


@pytest.mark.parametrize("sugerido,busca,grava", [
    ("material:1001:busca", "", False),          # ficou com o sugerido
    ("material:1002:modelo", "", True),          # trocou
    ("", "", False),                             # nada sugerido e nada buscado: não há troca a guardar
    ("", "sulfite", True),                       # nada sugerido para o texto e ela achou pela busca
    ("material:abc:modelo", "", False),          # sugerido fora do formato vale como sem sugestão
    ("material:1002:outro", "", False),
    (123, "", False),
])
def test_abrir_pedido_so_grava_troca_quando_o_escolhido_e_outro(con, sugerido, busca, grava):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    item = {"tipo": "material", "codigo": 1001, "quantidade": 2, "texto": "papel", "sugerido": sugerido, "busca": busca}
    novo = processo_da_compra.abrir_pedido(con, quem, secretaria="saude", itens=[item])
    assert novo["trocas"] == int(grava) and len(_trocas(con)) == int(grava)
    if grava:
        assert _trocas(con)[0]["usuario_id"] == quem and _trocas(con)[0]["escolhido_codigo"] == 1001


def test_a_troca_so_e_gravada_pelo_proprio_usuario_e_so_e_vista_por_quem_ve_o_processo(con):
    saude = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    educacao = acesso.autenticar(con, "educacao@teste.invalid", CHAVES["educacao"]).id
    item = {"tipo": "material", "codigo": 1001, "quantidade": 2, "texto": "papel", "sugerido": "material:1002:modelo", "busca": ""}
    novo = processo_da_compra.abrir_pedido(con, saude, secretaria="saude", itens=[item])
    with acesso.visao_do_usuario(con, educacao) as v:
        assert v.execute("SELECT count(*) AS n FROM troca_no_encaixe").fetchone()["n"] == 0
    with acesso.visao_do_usuario(con, saude) as v:
        assert v.execute("SELECT count(*) AS n FROM troca_no_encaixe").fetchone()["n"] == 1
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with acesso.acao_do_usuario(con, saude) as a:   # gravar em nome de outro usuário é recusado pelo Postgres
            a.execute("INSERT INTO troca_no_encaixe (processo_id, usuario_id, texto, escolhido_tipo, escolhido_codigo, feita_em) "
                      "VALUES (%s, %s, 'x', 'material', 1001, '2026-12-21')", (novo["id"], educacao))


# A publicação (.github/workflows/publica.yml) troca o código das funções do piloto no terraform apply e só depois chama a função
# carga-mapa-compras-migracao. Nesse intervalo o código novo roda com o banco ainda sem a migração do encaixe: a busca segue a regra
# antiga, o encaixe não procura sinônimo e o pedido abre sem gravar a troca. Quando a migração chega, a mesma conexão passa ao caminho novo.

def test_o_codigo_novo_no_banco_ainda_sem_a_migracao_do_encaixe_segue_o_caminho_antigo(novo_banco_url, tmp_path):
    [migracao] = compras_banco.PASTA.glob("*_encaixe_com_numero_junto_sinonimos_e_trocas.sql")
    numero = int(migracao.name[:4])
    antes = tmp_path / "antes_do_encaixe"
    antes.mkdir()
    for arquivo in compras_banco.PASTA.glob("*.sql"):
        if int(arquivo.name[:4]) < numero:
            shutil.copy(arquivo, antes / arquivo.name)
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=antes)
    try:
        acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
        acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria",
                             secretaria="saude", senha_clara=CHAVES["saude"])
        semear_catalogo(conexao)
        assert db.versao_atual(conexao) == numero - 1 and not catalogo_federal.tem_a_estrutura_do_encaixe(conexao)
        assert [i["codigo"] for i in catalogo_federal.buscar(conexao, "caneta azul", None, 5)] == [1003]
        _, alta, _, termos = encaixe_no_catalogo._ordenar(conexao, "papel verde")
        assert not alta and termos   # a confiança baixa levaria o encaixe à tabela de sinônimos, que ainda não existe
        assert {encaixe_no_catalogo.encaixar(conexao, "papel verde")["item"]["codigo"]} <= {1001, 1002}
        quem = acesso.autenticar(conexao, "saude@teste.invalid", CHAVES["saude"]).id
        item = {"tipo": "material", "codigo": 1001, "quantidade": 2, "texto": "papel", "sugerido": "material:1002:modelo", "busca": ""}
        assert processo_da_compra.abrir_pedido(conexao, quem, secretaria="saude", itens=[item])["trocas"] == 0
        # a migração chega com a conexão aberta, como na função do banco que já estava de pé
        assert db.migrar(conexao, compras_banco.PASTA) == [numero]
        assert catalogo_federal.tem_a_estrutura_do_encaixe(conexao)
        assert [i["codigo"] for i in catalogo_federal.buscar(conexao, "caneta azul", None, 5)] == [1003]
        assert processo_da_compra.abrir_pedido(conexao, quem, secretaria="saude", itens=[item])["trocas"] == 1
    finally:
        conexao.close()
