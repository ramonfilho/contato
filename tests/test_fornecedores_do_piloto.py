"""A aba de fornecedores da tela do piloto (item 4.3 do cartão "Pesquisa de preços", pacote fornecedores-de-contagem).

Banco de teste com dados inventados e três papéis: o setor central (vê todas as empresas), a secretaria de Saúde e a de Educação
(cada uma vê só as empresas dos contratos dela). Cobre a leitura (contato/fornecedores_do_piloto.py), a operação da função do banco
e a página (contato/fornecedores_na_tela.py) pela tela."""
import base64
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, fornecedores_do_piloto
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL, CHAVE_SAUDE, CHAVE_EDUCACAO = "central-teste-0001", "saude-teste-0002", "educacao-teste-0003"
ORGAO = "00000000000191"
SAUDE, EDUCACAO = "Secretaria Municipal de Saúde", "Secretaria Municipal de Educação"
AGORA = "2026-12-20T10:00:00-03:00"
ALFA, BETA, GAMA, DELTA = "11222333000181", "44555666000192", "77888999000103", "10203040000150"


def _contrato(con, chave, secretaria, fornecedor, cnpj, valor, assinada="2026-03-02", objeto="Fornecimento de teste", link=True, fonte="tce_mg"):
    con.execute(
        "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, "
        "situacao, copiado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Vigente', %s, %s)",
        (fonte, chave, ORGAO, secretaria, objeto, valor, cnpj, fornecedor, assinada, AGORA, AGORA))
    if link:
        con.execute("INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, copiado_em, atualizado_em) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)", (fonte, chave, fonte, chave, f"https://tribunal.invalid/{chave}", AGORA, AGORA))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    for email, nome, papel, secretaria, chave in (("central@teste.invalid", "Central de teste", "central", None, CHAVE_CENTRAL),
                                                  ("saude@teste.invalid", "Saude de teste", "secretaria", "saude", CHAVE_SAUDE),
                                                  ("educacao@teste.invalid", "Educacao de teste", "secretaria", "educacao", CHAVE_EDUCACAO)):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=email, nome=nome, papel=papel, senha_clara=chave, secretaria=secretaria)
    with db.escrever(conexao):
        _contrato(conexao, "CT-A1", SAUDE, "Farmácia Alfa Ltda", ALFA, 400000, "2026-03-02")
        _contrato(conexao, "CT-A2", SAUDE, "Farmácia Alfa Ltda", ALFA, 100000, "2026-06-10")
        _contrato(conexao, "CT-A3", EDUCACAO, "Farmácia Alfa Ltda", ALFA, 50000, "2025-11-01")
        _contrato(conexao, "CT-B1", EDUCACAO, "Cantina Beta Ltda", BETA, 300000)
        _contrato(conexao, "CT-G1", None, "Distribuidora Gama SA", GAMA, 1000)                              # sem secretaria: só o central
        _contrato(conexao, "CT-G2", "FMS   FUNDO MUNICIPAL DE SAÚDE", "Distribuidora Gama SA", GAMA, 2000)   # nome que o cadastro não reconhece
        _contrato(conexao, "CT-D1", SAUDE, "Delta Antiga", DELTA, 10)                                        # a mesma empresa com dois nomes
        _contrato(conexao, "CT-D2", SAUDE, "Delta Nova Ltda", DELTA, 20)
        _contrato(conexao, "CT-D3", SAUDE, "Delta Nova Ltda", DELTA, 30)
        _contrato(conexao, "CT-ABS", SAUDE, "Empresa Copia", "55666777000108", 999)                         # cópia absorvida por outro contrato
        conexao.execute("UPDATE contrato_do_cliente SET absorvido_por_fonte = 'tce_mg', absorvido_por_chave = 'CT-A1' WHERE chave_origem = 'CT-ABS'")
        _contrato(conexao, "CT-CPF", SAUDE, "Pessoa Física", "12345678901", 5)                              # CPF de 11 dígitos: nunca entra
        _contrato(conexao, "CT-SEMCNPJ", SAUDE, "Sem Documento", None, 7)
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def _id(con, email):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]


def _por_cnpj(r):
    return {e["cnpj"]: e for e in r["empresas"]}


def test_o_setor_central_ve_todas_as_empresas_com_todos_os_contratos(con):
    r = fornecedores_do_piloto.listar(con, _id(con, "central@teste.invalid"))
    assert r["central"] is True
    assert r["resumo"] == {"empresas": 4, "contratos": 9, "valor": 400000 + 100000 + 50000 + 300000 + 1000 + 2000 + 10 + 20 + 30}
    assert r["total"] == 4 and r["pagina"] == 1 and r["paginas"] == 1
    por = _por_cnpj(r)
    assert set(por) == {ALFA, BETA, GAMA, DELTA}
    assert por[ALFA]["contratos"] == 3 and sorted(c["numero"] for c in por[ALFA]["itens"]) == ["CT-A1", "CT-A2", "CT-A3"]
    assert por[GAMA]["contratos"] == 2   # sem secretaria e com nome que o cadastro não reconhece: o central vê os dois
    assert por[DELTA]["nome"] == "Delta Nova Ltda"   # o nome mais usado nos contratos da empresa
    assert por[ALFA]["ultimo"] == "2026-06-10" and por[ALFA]["valor"] == 550000


def test_contrato_absorvido_cpf_e_contrato_sem_cnpj_nunca_entram(con):
    for email in ("central@teste.invalid", "saude@teste.invalid"):
        r = fornecedores_do_piloto.listar(con, _id(con, email))
        assert "55666777000108" not in _por_cnpj(r) and "12345678901" not in _por_cnpj(r)
        numeros = {c["numero"] for e in r["empresas"] for c in e["itens"]}
        assert not numeros & {"CT-ABS", "CT-CPF", "CT-SEMCNPJ"}


def test_cada_secretaria_ve_so_as_empresas_dos_contratos_dela(con):
    saude = fornecedores_do_piloto.listar(con, _id(con, "saude@teste.invalid"))
    educacao = fornecedores_do_piloto.listar(con, _id(con, "educacao@teste.invalid"))
    assert saude["central"] is False and educacao["central"] is False
    assert set(_por_cnpj(saude)) == {ALFA, DELTA} and set(_por_cnpj(educacao)) == {ALFA, BETA}
    # a empresa que vende às duas aparece nas duas, e cada uma conta só os contratos dela
    assert sorted(c["numero"] for c in _por_cnpj(saude)[ALFA]["itens"]) == ["CT-A1", "CT-A2"]
    assert _por_cnpj(saude)[ALFA]["contratos"] == 2 and _por_cnpj(saude)[ALFA]["valor"] == 500000
    assert [c["numero"] for c in _por_cnpj(educacao)[ALFA]["itens"]] == ["CT-A3"] and _por_cnpj(educacao)[ALFA]["valor"] == 50000
    assert saude["resumo"] == {"empresas": 2, "contratos": 5, "valor": 500060} and educacao["resumo"] == {"empresas": 2, "contratos": 2, "valor": 350000}
    # nada da Educação, do que não tem secretaria nem do nome que o cadastro não reconhece chega à Saúde
    assert GAMA not in _por_cnpj(saude) and BETA not in _por_cnpj(saude) and GAMA not in _por_cnpj(educacao)
    assert all(c["secretaria"] == SAUDE for e in saude["empresas"] for c in e["itens"])


def test_busca_por_nome_sem_acento_e_por_cnpj_so_no_que_o_usuario_ve(con):
    central, saude = _id(con, "central@teste.invalid"), _id(con, "saude@teste.invalid")
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "FARMACIA alfa"))) == {ALFA}
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "11.222.333"))) == {ALFA}
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "ltda"))) == {ALFA, BETA, DELTA}
    achada = fornecedores_do_piloto.listar(con, central, "delta antiga")   # o nome antigo acha a empresa, com todos os contratos dela
    assert set(_por_cnpj(achada)) == {DELTA} and achada["empresas"][0]["contratos"] == 3
    for texto in ("cantina", "44555666", "gama", "77888999"):               # empresas que a Saúde não vê, nem pelo nome nem pelo CNPJ
        assert fornecedores_do_piloto.listar(con, saude, texto)["total"] == 0, texto
    for curinga in ("%%", "__", "%", "'; DROP TABLE usuario; --"):
        assert fornecedores_do_piloto.listar(con, central, curinga)["total"] == 0, curinga
    assert con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == 3


def test_paginas_de_25_ordem_e_pagina_fora_do_fim(con):
    with db.escrever(con):
        for n in range(30):
            _contrato(con, f"CT-P{n}", SAUDE, f"Empresa Paginada {n:02d}", f"9{n:013d}", 100 + n, link=False)
    central = _id(con, "central@teste.invalid")
    primeira = fornecedores_do_piloto.listar(con, central)
    segunda = fornecedores_do_piloto.listar(con, central, pagina=2)
    assert primeira["total"] == 34 and primeira["paginas"] == 2 and len(primeira["empresas"]) == 25 and len(segunda["empresas"]) == 9
    nomes = [e["nome"] for e in primeira["empresas"]] + [e["nome"] for e in segunda["empresas"]]
    assert nomes == sorted(nomes, key=str.lower) and len(set(nomes)) == 34   # ordem por nome, sem repetir nem faltar empresa entre páginas
    assert fornecedores_do_piloto.listar(con, central, pagina=999)["pagina"] == 2
    por_valor = fornecedores_do_piloto.listar(con, central, ordem="valor")["empresas"]
    assert [e["valor"] for e in por_valor] == sorted((e["valor"] for e in por_valor), reverse=True)
    assert por_valor[0]["cnpj"] == ALFA
    por_contratos = fornecedores_do_piloto.listar(con, central, ordem="contratos")["empresas"]
    assert [e["contratos"] for e in por_contratos][:3] == [3, 3, 2]   # Alfa e Delta com 3, e Gama com 2


def test_pedido_fora_da_regra_e_usuario_que_nao_existe(con):
    central = _id(con, "central@teste.invalid")
    for ruim in ({"ordem": "preco"}, {"pagina": 0}, {"pagina": True}, {"pagina": "2"}, {"q": 7}, {"q": "x" * 81}):
        with pytest.raises(fornecedores_do_piloto.PedidoInvalido):
            fornecedores_do_piloto.listar(con, central, **ruim)
    with pytest.raises(acesso.AcessoNegado):
        fornecedores_do_piloto.listar(con, 99999)


def test_a_operacao_da_funcao_do_banco_so_le_e_recusa_campo_a_mais(con):
    assert "fornecedores.listar" in compras_banco.OPERACOES
    uid = _id(con, "central@teste.invalid")
    antes = con.execute("SELECT count(*) AS n, max(atualizado_em) AS m FROM contrato_do_cliente").fetchone()
    r = compras_banco.executar(con, "fornecedores.listar", {"usuario_id": uid, "q": "cantina", "ordem": "nome", "pagina": 1})
    assert r["total"] == 1 and r["empresas"][0]["cnpj"] == BETA
    assert con.execute("SELECT count(*) AS n, max(atualizado_em) AS m FROM contrato_do_cliente").fetchone() == antes
    for ruim in ({}, {"usuario_id": uid, "sql": "x"}, {"usuario_id": uid, "ordem": "preco"}, {"usuario_id": 0}, {"usuario_id": True},
                 {"usuario_id": uid, "pagina": 0}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "fornecedores.listar", ruim)


# --- pela tela, com os papéis logados

def _pedido(rota, sessao=None, consulta="", metodo="GET", corpo=""):
    pedido = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": [f"{tela.COOKIE}={sessao}"] if sessao else [],
              "rawQueryString": consulta}
    if corpo:
        pedido.update({"body": base64.b64encode(corpo.encode()).decode(), "isBase64Encoded": True})
    return pedido


def _sessao(fonte, email, chave):
    r = tela.tratar(_pedido("/entrar", metodo="POST", corpo=urlencode({"email": email, "senha": chave})), fonte, SEGREDO, BASE)
    return next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "=")).split(";")[0].split("=", 1)[1]


def test_a_tela_mostra_a_aba_e_cada_papel_so_ve_as_suas_empresas(fonte):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    c = tela.tratar(_pedido("/fornecedores", central), fonte, SEGREDO, BASE)
    s = tela.tratar(_pedido("/fornecedores", saude), fonte, SEGREDO, BASE)
    assert c["statusCode"] == 200 and s["statusCode"] == 200
    assert "Empresas (4)" in c["body"] and "Empresas (2)" in s["body"]
    for texto in ("Farmácia Alfa Ltda", "Cantina Beta Ltda", "Distribuidora Gama SA", "11.222.333/0001-81", "3 contratos", "Sem secretaria identificada"):
        assert texto in c["body"], texto
    assert "Cantina Beta" not in s["body"] and "Distribuidora Gama" not in s["body"] and "Sem secretaria identificada" not in s["body"]
    assert "Você vê só os contratos da sua secretaria." in s["body"] and "Você vê só" not in c["body"]
    assert "2 contratos" in s["body"] and '<th scope="col">Secretaria</th>' not in s["body"]
    assert 'href="https://tribunal.invalid/CT-A1"' in s["body"] and 'rel="noopener"' in s["body"]
    assert f'href="{BASE}/fornecedores"' in s["body"] and 'aria-current="page"' in s["body"]
    assert "Dados de exemplo" not in c["body"]


def test_a_tela_busca_por_get_e_nao_tem_formulario_que_grave(fonte, con):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tela.tratar(_pedido("/fornecedores", central, urlencode({"q": "cantina", "ordem": "valor"})), fonte, SEGREDO, BASE)["body"]
    assert "Empresas (1)" in r and "Cantina Beta" in r and "Farmácia Alfa" not in r
    assert 'method="get" action="/prefeituras/compras/fornecedores"' in r and 'method="post"' not in r.split("<main")[1]
    vazio = tela.tratar(_pedido("/fornecedores", saude, "q=cantina"), fonte, SEGREDO, BASE)["body"]
    assert "Nenhuma empresa encontrada." in vazio and "Cantina Beta Ltda" not in vazio
    # POST na aba é recusado, com e sem sessão, e nada é gravado
    antes = con.execute("SELECT count(*) AS n FROM contrato_do_cliente").fetchone()["n"]
    for sessao in (central, saude, None):
        r = tela.tratar(_pedido("/fornecedores", sessao, metodo="POST", corpo="q=x"), fonte, SEGREDO, BASE)
        assert r["statusCode"] == 405
    assert con.execute("SELECT count(*) AS n FROM contrato_do_cliente").fetchone()["n"] == antes
    # sem sessão a página manda para o login, e o endereço mais longo não existe
    sem = tela.tratar(_pedido("/fornecedores"), fonte, SEGREDO, BASE)
    assert sem["statusCode"] == 303 and sem["headers"]["location"].endswith("/entrar")
    assert tela.tratar(_pedido("/fornecedores/" + ALFA, central), fonte, SEGREDO, BASE)["statusCode"] == 404


def test_texto_com_marcacao_e_link_que_nao_e_http_nao_viram_codigo(fonte, con):
    with db.escrever(con):
        _contrato(con, "CT-X1", SAUDE, "<script>alert(1)</script> Ltda", "13141516000117", 1, objeto="<img src=x onerror=alert(2)>", link=False)
        con.execute("INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, copiado_em, atualizado_em) "
                    "VALUES ('tce_mg', 'CT-X1', 'tce_mg', 'CT-X1', 'javascript:alert(3)', %s, %s)", (AGORA, AGORA))
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    corpo = tela.tratar(_pedido("/fornecedores", central, "q=alert"), fonte, SEGREDO, BASE)["body"]
    assert "<script>alert" not in corpo and "<img src=x" not in corpo and "javascript:" not in corpo and "&lt;script&gt;" in corpo
    consulta = tela.tratar(_pedido("/fornecedores", central, urlencode({"q": "<script>", "ordem": "';drop", "pagina": "abc"})), fonte, SEGREDO, BASE)
    assert consulta["statusCode"] == 200 and "<script>alert" not in consulta["body"]
