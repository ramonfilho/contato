"""O pedido da secretaria pelo catálogo (item 2.1 do fluxo, migração 0035): a tela /pedido busca o item no catálogo federal, a
secretaria põe a quantidade e abre o pedido, que vira processo na etapa do pedido e aparece em /processos. Quem vê o quê é a regra de
acesso por linha do Postgres. Usuários, senhas e itens são fictícios (o catálogo de teste tem poucas linhas)."""
import base64
import time
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, processo_da_compra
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


def abre(fonte, sessao, **extra):
    return tratar(fonte, "/pedido", "POST", {"q": "papel", "q_material_1001": "20", "q_material_1002": "3,5", **extra}, sessao=sessao)


def test_a_secretaria_busca_no_catalogo_poe_a_quantidade_e_abre_o_pedido_que_vira_processo(fonte, con):
    saude = sessao_de(fonte, "saude")
    achados = tratar(fonte, "/pedido", sessao=saude, consulta="q=papel")
    assert achados["statusCode"] == 200
    for trecho in ("PAPEL SULFITE A4 BRANCO 75 G", "PAPEL TOALHA INTERFOLHA", 'name="q_material_1001"'):
        assert trecho in achados["body"]
    assert "CANETA" not in achados["body"] and 'name="q_material_1999" type="text" inputmode="decimal" size="8" value="" disabled' in achados["body"]
    assert 'href="/prefeituras/compras/pedido"' in achados["body"]
    r = abre(fonte, saude)
    assert r["statusCode"] == 303 and r["headers"]["location"] == BASE + "/processos?aberto=1"
    proc = con.execute("SELECT p.id, p.referencia, p.titulo, s.slug AS secretaria, si.slug AS sistema FROM processo p "
                       "JOIN secretaria s ON s.id = p.secretaria_id JOIN sistema si ON si.id = p.sistema_id").fetchone()
    assert (proc["secretaria"], proc["sistema"]) == ("saude", "edital-com-ia") and proc["referencia"].startswith("PED-")
    assert proc["titulo"].startswith("Pedido de 20 x PAPEL") and proc["titulo"].endswith("e mais 1")
    itens = con.execute("SELECT tipo, codigo, quantidade FROM item_do_pedido ORDER BY codigo").fetchall()
    assert [(i["tipo"], i["codigo"], float(i["quantidade"])) for i in itens] == [("material", 1001, 20.0), ("material", 1002, 3.5)]
    lista = tratar(fonte, "/processos", sessao=saude)["body"]
    assert proc["referencia"] in lista and "Pedido de 20 x PAPEL" in lista and "Pedido</td>" in lista
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    assert [(i["codigo"], float(i["quantidade"])) for i in processo_da_compra.itens_do_pedido(con, quem, proc["id"])] == [(1001, 20.0), (1002, 3.5)]


def test_a_secretaria_so_abre_e_so_ve_o_pedido_da_propria_secretaria_e_o_central_ve_todos(fonte, con):
    saude, educacao, central = (sessao_de(fonte, q) for q in ("saude", "educacao", "central"))
    assert abre(fonte, saude, secretaria="educacao")["statusCode"] == 303   # o campo de secretaria forjado é ignorado
    assert con.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id").fetchone()["slug"] == "saude"
    assert "PAPEL SULFITE" not in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert "Pedido de 20 x PAPEL" in tratar(fonte, "/processos", sessao=central)["body"]
    assert abre(fonte, central, secretaria="educacao", q_material_1002="")["statusCode"] == 303   # o central abre por outra secretaria
    assert "Pedido de 20 x PAPEL" in tratar(fonte, "/processos", sessao=educacao)["body"]
    assert abre(fonte, central)["statusCode"] == 400   # o central sem secretaria
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 2


def test_o_postgres_e_quem_separa_os_itens_do_pedido_e_recusa_a_gravacao_em_secretaria_alheia(con):
    saude = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"])
    educacao = acesso.autenticar(con, "educacao@teste.invalid", CHAVES["educacao"])
    novo = processo_da_compra.abrir_pedido(con, saude.id, secretaria="saude", itens=[{"tipo": "servico", "codigo": 2001, "quantidade": 12}])
    assert processo_da_compra.itens_do_pedido(con, educacao.id, novo["id"]) == []
    with acesso.visao_do_usuario(con, educacao.id) as v:
        assert v.execute("SELECT count(*) AS n FROM item_do_pedido").fetchone()["n"] == 0
    with pytest.raises(processo_da_compra.ProcessoInvalido):   # abrir o pedido na secretaria dos outros
        processo_da_compra.abrir_pedido(con, educacao.id, secretaria="saude", itens=[{"tipo": "servico", "codigo": 2001, "quantidade": 1}])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):   # a regra, e não o Python, recusa item em processo que ele não vê
        with acesso.acao_do_usuario(con, educacao.id) as a:
            a.execute("INSERT INTO item_do_pedido (processo_id, tipo, codigo, descricao, quantidade) VALUES (%s, 'servico', 2001, 'x', 1)", (novo["id"],))
    assert con.execute("SELECT count(*) AS n FROM item_do_pedido").fetchone()["n"] == 1
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1


@pytest.mark.parametrize("itens,trecho", [
    ([], "de 1 a 50 itens"),
    ([{"tipo": "material", "codigo": 9999, "quantidade": 1}], "nao esta no catalogo"),
    ([{"tipo": "material", "codigo": 1999, "quantidade": 1}], "nao esta ativo"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": 0}], "maior que zero"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": -2}], "maior que zero"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": "abc"}], "tem de ser um numero"),
    ([{"tipo": "material", "codigo": 1001, "quantidade": 1}, {"tipo": "material", "codigo": 1001, "quantidade": 2}], "duas vezes"),
    ([{"tipo": "outro", "codigo": 1001, "quantidade": 1}], "fora do catalogo"),
])
def test_pedido_fora_da_regra_e_recusado_sem_abrir_processo_nenhum(con, itens, trecho):
    quem = acesso.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    retorno = compras_banco.executar(con, "pedido.abrir", {"usuario_id": quem, "secretaria": "saude", "itens": itens})
    assert retorno["aberto"] is False and trecho in retorno["texto"]
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0 and not con.in_transaction


def test_a_tela_recusa_pedido_sem_quantidade_ou_com_quantidade_ruim_e_sem_sessao_leva_ao_login(fonte, con):
    saude = sessao_de(fonte, "saude")
    for extra, trecho in (({"q_material_1001": "", "q_material_1002": ""}, "pelo menos um item"),
                          ({"q_material_1001": "zero"}, "maior que zero"), ({"q_material_1001": "-1"}, "maior que zero")):
        r = abre(fonte, saude, **extra)
        assert r["statusCode"] == 400 and trecho in r["body"] and "PAPEL SULFITE" in r["body"]   # a busca volta na página
    assert con.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0
    assert tratar(fonte, "/pedido")["statusCode"] == 303
    assert "Digite pelo menos 2 letras" in tratar(fonte, "/pedido", sessao=saude, consulta="q=a")["body"]
    assert "Nenhum item do catálogo" in tratar(fonte, "/pedido", sessao=saude, consulta="q=zzzzqq")["body"]


def test_a_busca_no_catalogo_responde_rapido_e_a_pagina_carrega_em_ate_1_segundo(novo_banco_url):
    """Com 50 mil itens de enchimento no banco de teste. A medida com os 350 mil itens (347.425 materiais e 3.114 serviços) está na PR."""
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude",
                         senha_clara=CHAVES["saude"])
    semear_catalogo(conexao, extra=50_000)
    fonte = tela.fonte_direta(conexao)
    saude = sessao_de(fonte, "saude")
    for texto in ("papel", "cadeira madeira", "luva borracha modelo", "1001"):
        t0 = time.perf_counter()
        pagina = tratar(fonte, "/pedido", sessao=saude, consulta=f"q={texto.replace(' ', '+')}")
        assert pagina["statusCode"] == 200 and time.perf_counter() - t0 < 1.0, texto
    conexao.close()
