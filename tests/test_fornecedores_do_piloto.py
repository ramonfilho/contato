"""A aba de fornecedores da tela do piloto (item 4.3 do cartão "Pesquisa de preços", pacote fornecedores-de-contagem).

Banco de teste com dados inventados e três usuários: o setor central, a secretaria de Saúde e a de Educação. Os três veem a mesma lista
(decisão 1088). Cobre a leitura (contato/fornecedores_do_piloto.py), a operação da função do banco
e a página (contato/fornecedores_na_tela.py) pela tela."""
import base64
import re
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, fornecedores_do_piloto, fornecedores_na_tela, nuvem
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
    assert r["resumo"] == {"empresas": 4, "contratos": 9, "valor": 400000 + 100000 + 50000 + 300000 + 1000 + 2000 + 10 + 20 + 30, "fora": 2, "copias": 1}
    # a conta da prova no ar: o que a aba mostra, o que ficou fora e as cópias somam a tabela inteira
    assert sum(r["resumo"][c] for c in ("contratos", "fora", "copias")) == con.execute("SELECT count(*) AS n FROM contrato_do_cliente").fetchone()["n"]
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


def test_a_secretaria_e_o_setor_central_recebem_a_mesma_lista(con):
    central = _id(con, "central@teste.invalid")
    for email in ("saude@teste.invalid", "educacao@teste.invalid"):
        for pedido in ({}, {"ordem": "valor"}, {"ordem": "contratos"}, {"q": "cantina"}, {"q": "77888999"}):
            assert fornecedores_do_piloto.listar(con, _id(con, email), **pedido) == fornecedores_do_piloto.listar(con, central, **pedido), (email, pedido)
    # o nome da secretaria sai o do cadastro também para quem é de outra secretaria
    with db.escrever(con):
        con.execute("UPDATE contrato_do_cliente SET secretaria = 'SECRETARIA MUNICIPAL DE EDUCACAO' WHERE chave_origem = 'CT-B1'")
    [beta] = fornecedores_do_piloto.listar(con, _id(con, "saude@teste.invalid"), "cantina")["empresas"]
    assert beta["itens"][0]["secretaria"] == EDUCACAO


def test_o_cpf_escrito_no_nome_e_no_objeto_nao_sai_nem_e_achado_pela_busca(fonte, con):
    cpf = "123.456." + "789-09"  # montado em duas partes, como nos outros testes: o grep de dado pessoal da CI barra o formato escrito inteiro
    liso = re.sub(r"\D", "", cpf)
    with db.escrever(con):
        _contrato(con, "CT-M1", SAUDE, f"Joana de Teste {liso}", "21222324000125", 1, objeto=f"Oficina com {cpf}, processo 12345678900")
        _contrato(con, "CT-M2", SAUDE, f"Pedro de Teste {cpf}", "31323334000135", 1)
        _contrato(con, "CT-M3", SAUDE, "11.222.333 Rosa de Teste", "41424344000145", 1)
    central = _id(con, "central@teste.invalid")
    por = _por_cnpj(fornecedores_do_piloto.listar(con, central, "de teste"))
    assert [por[c]["nome"] for c in ("21222324000125", "31323334000135", "41424344000145")] == ["Joana de Teste", "Pedro de Teste", "11.222.333 Rosa de Teste"]
    assert por["21222324000125"]["itens"][0]["objeto"] == "Oficina com [CPF oculto], processo 12345678900"
    for texto in (liso, cpf[:7], liso[:7]):
        assert fornecedores_do_piloto.listar(con, central, texto)["total"] == 0, texto
    corpo = tela.tratar(_pedido("/fornecedores", _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)), fonte, SEGREDO, BASE)["body"]
    assert "Joana de Teste" in corpo and liso not in corpo and cpf not in corpo


def test_busca_por_nome_sem_acento_e_por_cnpj(con):
    central = _id(con, "central@teste.invalid")
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "FARMACIA alfa"))) == {ALFA}
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "11.222.333"))) == {ALFA}
    assert set(_por_cnpj(fornecedores_do_piloto.listar(con, central, "ltda"))) == {ALFA, BETA, DELTA}
    achada = fornecedores_do_piloto.listar(con, central, "delta antiga")   # o nome antigo acha a empresa, com todos os contratos dela
    assert set(_por_cnpj(achada)) == {DELTA} and achada["empresas"][0]["contratos"] == 3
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


def test_a_tela_mostra_a_mesma_aba_a_cada_papel(fonte):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    c = tela.tratar(_pedido("/fornecedores", central), fonte, SEGREDO, BASE)
    s = tela.tratar(_pedido("/fornecedores", saude), fonte, SEGREDO, BASE)
    assert c["statusCode"] == 200 and s["statusCode"] == 200
    assert c["body"].split("<h1>")[1] == s["body"].split("<h1>")[1]   # do título para baixo, a página é a mesma
    assert "Empresas (4)" in c["body"]
    for texto in ("Farmácia Alfa Ltda", "Cantina Beta Ltda", "Distribuidora Gama SA", "11.222.333/0001-81", "3 contratos", "Sem secretaria identificada"):
        assert texto in c["body"], texto
    assert "2 contratos ficaram fora desta lista, porque o registro deles não traz o CNPJ da empresa." in s["body"]
    assert "Pessoa Física" not in s["body"] and "12345678901" not in s["body"] and '<th scope="col">Secretaria</th>' in s["body"]
    assert 'href="https://tribunal.invalid/CT-A1"' in s["body"] and 'rel="noopener"' in s["body"]
    assert f'href="{BASE}/fornecedores"' in s["body"] and 'aria-current="page"' in s["body"]
    assert "Dados de exemplo" not in c["body"]


def test_a_tela_busca_por_get_e_nao_tem_formulario_que_grave(fonte, con):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tela.tratar(_pedido("/fornecedores", central, urlencode({"q": "cantina", "ordem": "valor"})), fonte, SEGREDO, BASE)["body"]
    assert "Empresas (1)" in r and "Cantina Beta" in r and "Farmácia Alfa" not in r
    assert 'method="get" action="/prefeituras/compras/fornecedores"' in r and 'method="post"' not in r.split("<main")[1]
    vazio = tela.tratar(_pedido("/fornecedores", saude, "q=nenhuma-com-este-nome"), fonte, SEGREDO, BASE)["body"]
    assert "Nenhuma empresa encontrada." in vazio
    # POST na aba é recusado, com e sem sessão, e nada é gravado
    antes = con.execute("SELECT count(*) AS n FROM contrato_do_cliente").fetchone()["n"]
    for sessao in (central, saude, None):
        r = tela.tratar(_pedido("/fornecedores", sessao, metodo="POST", corpo="q=x"), fonte, SEGREDO, BASE)
        assert r["statusCode"] == 405
    assert con.execute("SELECT count(*) AS n FROM contrato_do_cliente").fetchone()["n"] == antes
    # sem sessão a página manda para o login, e o endereço mais longo não existe
    sem = tela.tratar(_pedido("/fornecedores"), fonte, SEGREDO, BASE)
    assert sem["statusCode"] == 303 and sem["headers"]["location"].endswith("/entrar?volta=%2Fprefeituras%2Fcompras%2Ffornecedores")      # e volta para cá depois de entrar
    assert tela.tratar(_pedido("/fornecedores/" + ALFA, central), fonte, SEGREDO, BASE)["statusCode"] == 404


def test_a_aba_mostra_a_data_da_ultima_copia_boa_e_nada_sem_ela(fonte, con, monkeypatch):
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    assert "Última atualização dos contratos" not in tela.tratar(_pedido("/fornecedores", saude), fonte, SEGREDO, BASE)["body"]
    monkeypatch.setattr(db, "agora_iso", lambda *a, **k: "2026-12-22T23:52:10-03:00")
    compras_banco.executar(con, "contratos_do_cliente.marcar_copia", {})
    assert "Última atualização dos contratos: 22/12/2026, às 23:52." in tela.tratar(_pedido("/fornecedores", saude), fonte, SEGREDO, BASE)["body"]
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "contratos_do_cliente.marcar_copia", {"x": 1})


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


# --- os contratos da empresa em outros órgãos (parte 2, Decisão 205)

def _de_fora(n=1, **mais):
    contrato = {"fonte": "pncp", "chave_origem": "1", "orgao": "Prefeitura de Betim", "municipio": "Betim", "uf": "MG", "objeto": "<b>Café</b>",
                "valor_final": 1500.0, "assinada_em": "2026-05-01", "fim": "2027-05-01", "situacao": None, "cancelada": 0, "rescindido": None,
                "aditivos": None, "link": "https://portal.invalid/1"}
    return {"contratos": [contrato] * n, "ha_mais": False, "guardados": {"desde": "2022-01-01", "faltam_de": "2024-09-11", "faltam_ate": "2025-12-09"}, **mais}


@pytest.fixture
def captacao(monkeypatch):
    """A função dos outros órgãos, de mentira: anota os pedidos e devolve `resposta`."""
    class Falsa:
        pedidos: list = []
        resposta: dict = {"ok": True, "resultado": _de_fora()}
    falsa = Falsa()
    falsa.pedidos = []
    monkeypatch.setenv(fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setattr(nuvem, "invocar", lambda funcao, pedido, **k: falsa.pedidos.append((funcao, pedido)) or falsa.resposta)
    return falsa


def test_ao_abrir_a_empresa_a_tela_busca_os_contratos_dela_em_outros_orgaos(fonte, captacao):
    saude = _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    aba = tela.tratar(_pedido("/fornecedores", saude), fonte, SEGREDO, BASE)["body"]
    assert aba.count("data-outros=") == 4 and f'data-outros="{BASE}/fornecedores?empresa={ALFA}"' in aba and captacao.pedidos == []
    r = tela.tratar(_pedido("/fornecedores", saude, f"empresa={ALFA}&pedaco=1"), fonte, SEGREDO, BASE)
    assert r["statusCode"] == 200 and r["body"].startswith('<div class="outros-orgaos">') and "<html" not in r["body"]
    for texto in ("1 contrato, em 1 órgão.", "Prefeitura de Betim", "Betim - MG", "&lt;b&gt;Café", "R$ 1.500,00", "01/05/2026", "01/05/2027",
                  "Guardamos os contratos publicados no portal nacional desde 01/01/2022.",
                  "Os publicados de 11/09/2024 a 09/12/2025 ainda estão sendo copiados e podem faltar aqui."):
        assert texto in r["body"], texto
    [(funcao, pedido)] = captacao.pedidos
    assert funcao == "funcao-de-fora" and pedido["op"] == "contratos_de_fora.da_empresa" and pedido["cnpj"] == ALFA and pedido["ibge"] == "3118601"
    assert ORGAO in pedido["orgaos"] and len(pedido["orgaos"]) <= 200   # os órgãos que a aba já mostra ficam fora do pedido
    inteira = tela.tratar(_pedido("/fornecedores", saude, f"empresa={ALFA}"), fonte, SEGREDO, BASE)["body"]   # o caminho sem JavaScript
    assert "<h1>Farmácia Alfa Ltda</h1>" in inteira and r["body"] in inteira


def test_o_pedaco_diz_quando_ha_mais_quando_nao_ha_nenhum_e_quando_a_copia_acabou(fonte, captacao):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)

    def pede(**mais):
        captacao.resposta = {"ok": True, "resultado": _de_fora(**mais)}
        return tela.tratar(_pedido("/fornecedores", central, f"empresa={ALFA}&pedaco=1"), fonte, SEGREDO, BASE)["body"]
    assert "Os 100 contratos mais recentes, em 1 órgão." in pede(n=100, ha_mais=True)
    vazio = pede(n=0, guardados={"desde": "2022-01-01", "faltam_de": None, "faltam_ate": None})
    assert "Não há contrato desta empresa com outro órgão entre os que temos guardados." in vazio and "ainda estão sendo copiados" not in vazio


def test_empresa_fora_da_aba_falha_da_captacao_e_quem_nao_entrou(fonte, con, captacao, monkeypatch):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    for cnpj in ("99888777000166", "123", "12345678901", "55666777000108"):
        assert tela.tratar(_pedido("/fornecedores", central, f"empresa={cnpj}&pedaco=1"), fonte, SEGREDO, BASE)["statusCode"] == 404, cnpj
    assert tela.tratar(_pedido("/fornecedores", None, f"empresa={ALFA}&pedaco=1"), fonte, SEGREDO, BASE)["statusCode"] == 303
    assert captacao.pedidos == []   # nenhum desses chegou à captação
    captacao.resposta = {"ok": False, "erro": "IndiceAusente"}
    with pytest.raises(tela.FonteIndisponivel):   # a tela responde 503, e o tela.js pede de novo
        tela.tratar(_pedido("/fornecedores", central, f"empresa={ALFA}&pedaco=1"), fonte, SEGREDO, BASE)
    monkeypatch.delenv(fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA)
    assert "data-outros=" not in tela.tratar(_pedido("/fornecedores", central), fonte, SEGREDO, BASE)["body"]
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "fornecedores.empresa", {"usuario_id": 1})
