"""A busca geral e o relatório de custo de IA da tela do piloto (itens 12 e 13 do cartão do sistema 1), sobre um banco de teste
com dados inventados e dois papéis: o setor central (acha tudo) e a secretaria de Saúde (acha só o que é dela). Nenhuma chamada
de modelo pago: as chamadas de IA são linhas gravadas direto na tabela."""
import base64
from decimal import Decimal
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, chamadas_de_ia, db
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"
ORGAO = "00000000000191"  # CNPJ de teste, de órgão inventado
SAUDE, EDUCACAO = "Secretaria Municipal de Saúde", "Secretaria Municipal de Educação"
AGORA = "2026-12-18T10:00:00-03:00"


def _plano(con, item, id_pca, descricao, valor, secretaria_slug, nome_lido):
    con.execute(
        "INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, categoria, valor_total, data_desejada, lido_em) "
        "VALUES (%s, %s, %s, 2026, %s, 'Material de consumo', %s, '2026-05-10', %s)", (id_pca, item, ORGAO, descricao, valor, AGORA))
    sec = con.execute("SELECT id FROM secretaria WHERE slug = %s", (secretaria_slug,)).fetchone() if secretaria_slug else None
    con.execute(
        "INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (id_pca, item, sec["id"] if sec else None, nome_lido, "pdf" if nome_lido else "nenhuma", "pdf_unico" if nome_lido else "nao_casou", AGORA))


def _compra(con, chave, objeto, numero, unidade, valor):
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, numero_da_compra, processo, "
        "modalidade_nome, objeto, valor_estimado, situacao, publicada_em, link_do_portal, lido_em, atualizado_em) "
        "VALUES (%s, %s, 'Prefeitura de teste', %s, 2026, %s, %s, 'Pregão', %s, %s, 'Publicada', '2026-06-01', %s, %s, %s)",
        (chave, ORGAO, unidade, numero, f"PROC-{numero}", objeto, valor, f"https://portal.invalid/{chave}", AGORA, AGORA))


def _contrato(con, chave, objeto, secretaria, fornecedor, cnpj, valor):
    con.execute(
        "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, "
        "situacao, copiado_em, atualizado_em) VALUES ('tce_mg', %s, %s, %s, %s, %s, %s, %s, '2026-03-02', 'Vigente', %s, %s)",
        (chave, ORGAO, secretaria, objeto, valor, cnpj, fornecedor, AGORA, AGORA))
    con.execute("INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, copiado_em, atualizado_em) "
                "VALUES ('tce_mg', %s, 'tce_mg', %s, %s, %s, %s)", (chave, chave, f"https://tribunal.invalid/{chave}", AGORA, AGORA))


def _chamada(con, passo, documento, tipo, modelo, custo, estado="ok"):
    chamadas_de_ia.gravar(con, dict(tarefa="ler_plano", modelo=modelo, uso={"entrada": 100, "saida": 10, "cache_lidos": 0, "cache_escritos": 0},
                                    custo=custo, lote=False, itens=1, inicio=db.agora_iso(), passo=passo, documento=documento, tipo=tipo,
                                    **({"estado": estado} if estado != "ok" else {})))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara=CHAVE_CENTRAL)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste", papel="secretaria",
                         secretaria="saude", senha_clara=CHAVE_SAUDE)
    with db.escrever(conexao):
        conexao.execute(
            "INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
            "VALUES ('PCA-TESTE/2026', %s, 2026, 4, 0, %s, %s)", (ORGAO, AGORA, AGORA))
        _plano(conexao, 1, "PCA-TESTE/2026", "Aquisição de medicamentos da atenção básica", 900000, "saude", SAUDE)
        _plano(conexao, 2, "PCA-TESTE/2026", "Merenda escolar, gêneros perecíveis", 500000, "educacao", EDUCACAO)
        _plano(conexao, 3, "PCA-TESTE/2026", "Medicamentos de uso restrito sem secretaria", 100000, None, None)
        _plano(conexao, 4, "PCA-TESTE/2026", "Uniformes escolares", 70000, "educacao", EDUCACAO)
        _compra(conexao, "CTRL-SAUDE-1", "Registro de preços de medicamentos", "90012", SAUDE, 800000)
        _compra(conexao, "CTRL-EDU-1", "Registro de preços de merenda", "90013", EDUCACAO, 450000)
        _compra(conexao, "CTRL-SEMNOME-1", "Compra sem unidade reconhecida de oxigênio", "90014", "Unidade que o cadastro não tem", 30000)
        _compra(conexao, "CTRL-LIGADA-1", "Seringas descartáveis", "90015", "Outro nome de unidade", 20000)
        conexao.execute(
            "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, motivo, calculada_em) "
            "VALUES ('PCA-TESTE/2026', 1, 'compra', 'CTRL-LIGADA-1', 'pncp', 'certa', 'identificador', 4, '{}', %s)", (AGORA,))
        _contrato(conexao, "CT-SAUDE-1", "Fornecimento de medicamentos", SAUDE, "Farmácia Alfa Ltda", "11.222.333/0001-81", 400000)
        _contrato(conexao, "CT-EDU-1", "Fornecimento de merenda", EDUCACAO, "Cantina Beta Ltda", "44.555.666/0001-92", 300000)
        _contrato(conexao, "CT-SEM-1", "Contrato de aditivo sem secretaria de medicamentos", None, "Distribuidora Gama SA", "77.888.999/0001-03", 1000)
    _chamada(conexao, "ler_plano", "plano-2026", "leitura", "modelo-barato", 0.0125)
    _chamada(conexao, "ler_plano", "plano-2026", "leitura", "modelo-barato", 0.0075)
    _chamada(conexao, "redator", "compra-17", "redacao", "modelo-caro", 1.5)
    _chamada(conexao, "redator", None, "redacao", "modelo-caro", 0.25, estado="falhou")
    _chamada(conexao, "simulacao_de_prova", "prova", "leitura", "modelo-caro", 99.0)
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def _id(con, email):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]


def _itens(resultado):
    return {g["tipo"]: [i["numero"] for i in g["itens"]] for g in resultado["grupos"]}


# ---------------------------------------------------------------------------------------------------------
# Item 12: a busca.

def test_o_setor_central_acha_tudo_inclusive_o_que_nao_tem_secretaria(con):
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "medicamentos")
    assert _itens(r) == {"plano": ["PCA-TESTE/2026, item 1", "PCA-TESTE/2026, item 3"], "compra": ["90012/2026"],
                         "contrato": ["CT-SAUDE-1", "CT-SEM-1"]}
    assert r["central"] is True
    assert [g["total"] for g in r["grupos"]] == [2, 1, 2]


def test_a_secretaria_acha_so_o_que_e_dela_em_cada_um_dos_tres_lugares(con):
    r = busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), "medicamentos")
    assert _itens(r) == {"plano": ["PCA-TESTE/2026, item 1"], "compra": ["90012/2026"], "contrato": ["CT-SAUDE-1"]}
    assert r["central"] is False
    for texto in ("merenda", "escolar", "Cantina", "90013", "44.555", "oxigenio", "Distribuidora Gama", "Educação"):
        achados = [g["total"] for g in busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), texto)["grupos"]]
        assert achados == [0, 0, 0], texto  # o que é da Educação, ou de ninguém, a Saúde não acha nem pelo nome do fornecedor


def test_compra_ligada_a_uma_linha_do_plano_da_secretaria_aparece_para_ela_e_so_para_ela(con):
    saude = busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), "seringas")
    assert _itens(saude)["compra"] == ["90015/2026"]
    central = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "seringas")
    assert _itens(central)["compra"] == ["90015/2026"]
    # a ligação em dúvida não vale para a permissão
    with db.escrever(con):
        con.execute("UPDATE ligacao_do_plano_anual SET situacao = 'duvida'")
    assert busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), "seringas")["grupos"][1]["total"] == 0


@pytest.mark.parametrize("texto, tipo, numero", [
    ("farmacia alfa", "contrato", "CT-SAUDE-1"),            # fornecedor, sem acento e em minúscula
    ("FARMÁCIA", "contrato", "CT-SAUDE-1"),                 # fornecedor, com acento e maiúscula
    ("11222333", "contrato", "CT-SAUDE-1"),                 # CNPJ do fornecedor só com os dígitos
    ("90012", "compra", "90012/2026"),                      # número da compra
    ("90012/2026", "compra", "90012/2026"),                 # número da compra com o ano
    ("CTRL-SAUDE-1", "compra", "90012/2026"),               # número no portal
    ("saude", "plano", "PCA-TESTE/2026, item 1"),           # nome da secretaria no plano, sem acento
    ("atenção básica", "plano", "PCA-TESTE/2026, item 1"),  # objeto
])
def test_acha_por_objeto_secretaria_fornecedor_e_numero_da_compra(con, texto, tipo, numero):
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), texto)
    assert numero in _itens(r)[tipo]


def test_curinga_e_texto_curto_nao_viram_busca_ampla(con):
    central = _id(con, "central@teste.invalid")
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "%%")["grupos"]] == [0, 0, 0]
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "__")["grupos"]] == [0, 0, 0]
    for ruim in ("", " ", "a", "x" * 81, None, 7):
        with pytest.raises(busca_do_piloto.TermoInvalido):
            busca_do_piloto.buscar(con, central, ruim)
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "'; DROP TABLE usuario; --")["grupos"]] == [0, 0, 0]
    assert con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == 2


def test_o_limite_por_grupo_mostra_o_total_real(con):
    with db.escrever(con):
        for n in range(30):
            _compra(con, f"CTRL-MUITA-{n}", f"Pacote de papel numero {n}", f"8{n:04d}", SAUDE, 100)
    r = busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), "papel")
    compras = r["grupos"][1]
    assert compras["total"] == 30 and len(compras["itens"]) == busca_do_piloto.LIMITE_POR_GRUPO


def test_usuario_que_nao_existe_e_recusado(con):
    with pytest.raises(acesso.AcessoNegado):
        busca_do_piloto.buscar(con, 99999, "medicamentos")


def test_a_operacao_da_funcao_do_banco_recusa_campo_a_mais_e_texto_ruim(con):
    assert "busca.buscar" in compras_banco.OPERACOES
    uid = _id(con, "central@teste.invalid")
    assert compras_banco.executar(con, "busca.buscar", {"usuario_id": uid, "q": "merenda"})["grupos"][0]["total"] == 1
    for ruim in ({"usuario_id": uid}, {"usuario_id": uid, "q": "merenda", "sql": "x"}, {"usuario_id": uid, "q": "a"}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "busca.buscar", ruim)


# --- pela tela, com os dois papéis logados

def _pedido(rota, sessao, consulta=""):
    return {"rawPath": BASE + rota, "requestContext": {"http": {"method": "GET"}}, "cookies": [f"{tela.COOKIE}={sessao}"],
            "rawQueryString": consulta}


def _sessao(fonte, email, chave):
    corpo = urlencode({"email": email, "senha": chave})
    r = tela.tratar({"rawPath": BASE + "/entrar", "requestContext": {"http": {"method": "POST"}}, "cookies": [], "body": base64.b64encode(corpo.encode()).decode(),
                     "isBase64Encoded": True}, fonte, SEGREDO, BASE)
    return next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "=")).split(";")[0].split("=", 1)[1]


def test_a_tela_mostra_a_busca_real_em_grupos_e_cada_papel_so_ve_o_seu(fonte):
    central, saude = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL), _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    c = tela.tratar(_pedido("/busca", central, "q=medicamentos"), fonte, SEGREDO, BASE)["body"]
    s = tela.tratar(_pedido("/busca", saude, "q=medicamentos"), fonte, SEGREDO, BASE)["body"]
    assert "5 resultado(s)" in c and "Plano anual (2)" in c and "Compras publicadas (1)" in c and "Contratos (2)" in c
    assert "3 resultado(s)" in s and "Contratos (1)" in s
    assert "Distribuidora Gama" not in s and "sem secretaria de medicamentos" not in s and "Sem secretaria identificada" in c
    assert "Dados de exemplo" not in c and "Dados de exemplo" not in s
    assert 'href="https://portal.invalid/CTRL-SAUDE-1"' in s and 'rel="noopener"' in s
    r = tela.tratar(_pedido("/busca", saude, "q=Cantina"), fonte, SEGREDO, BASE)["body"]
    assert "Nada encontrado." in r and "Cantina Beta" not in r
    assert "Digite ao menos 2 letras." in tela.tratar(_pedido("/busca", saude, "q=a"), fonte, SEGREDO, BASE)["body"]
    assert "Digite o que procura." in tela.tratar(_pedido("/busca", saude), fonte, SEGREDO, BASE)["body"]
    # texto com marcação não vira marcação
    xss = tela.tratar(_pedido("/busca", central, "q=%3Cscript%3Ealert(1)%3C%2Fscript%3E"), fonte, SEGREDO, BASE)["body"]
    assert "<script>alert" not in xss


# ---------------------------------------------------------------------------------------------------------
# Item 13: o relatório de custo.

def test_o_relatorio_agrupa_por_passo_documento_tipo_e_modelo_sem_as_linhas_de_prova(con):
    rel = chamadas_de_ia.relatorio(con)
    chaves = {(l["passo"], l["documento"], l["tipo"], l["modelo"]): l for l in rel["por_linha"]}
    assert set(chaves) == {("ler_plano", "plano-2026", "leitura", "modelo-barato"), ("redator", "compra-17", "redacao", "modelo-caro"),
                           ("redator", "(sem documento)", "redacao", "modelo-caro")}
    assert chaves[("ler_plano", "plano-2026", "leitura", "modelo-barato")]["chamadas"] == 2
    assert chaves[("redator", "(sem documento)", "redacao", "modelo-caro")]["falharam"] == 1
    assert rel["total"]["chamadas"] == 4 and rel["total"]["custo_usd"] == pytest.approx(0.0125 + 0.0075 + 1.5 + 0.25)
    assert sum(l["custo_usd"] for l in rel["por_linha"]) == pytest.approx(rel["total"]["custo_usd"])
    assert "simulacao_de_prova" not in rel["opcoes"]["passos"] and rel["opcoes"]["tipos"] == ["leitura", "redacao"]
    filtrado = chamadas_de_ia.relatorio(con, passo="redator", tipo="redacao", modelo="modelo-caro")
    assert filtrado["total"]["chamadas"] == 2 and len(filtrado["por_linha"]) == 2
    assert filtrado["opcoes"]["passos"] == ["ler_plano", "redator"]  # as opções não encolhem com o filtro
    with pytest.raises(chamadas_de_ia.PedidoInvalido):
        chamadas_de_ia.relatorio(con, tipo="inventado")
    assert compras_banco.executar(con, "chamadas_de_ia.relatorio", {"passo": "ler_plano"})["total"]["chamadas"] == 2
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "chamadas_de_ia.relatorio", {"sql": "x"})


def test_a_tela_de_custo_so_para_o_central_com_total_igual_a_soma_das_linhas(fonte):
    central, saude = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL), _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    r = tela.tratar(_pedido("/custo-ia", central), fonte, SEGREDO, BASE)
    assert r["statusCode"] == 200 and "Dados de exemplo" not in r["body"] and "simulacao" not in r["body"].lower() and "prova" not in r["body"]
    for texto in ("Ler plano", "plano-2026", "Leitura", "Redação", "modelo-barato", "(sem documento)", "Exportar para planilha"):
        assert texto in r["body"], texto
    # US$ 1,7700 e R$ 9,5580 (1,77 x 5,40): o rodapé é a soma das linhas, e o cartão é o mesmo valor com duas casas
    assert "US$ 1,7700" in r["body"] and "R$ 9,5580" in r["body"] and "R$ 9,56" in r["body"]
    for rota in ("/custo-ia", "/custo-ia/exportar"):
        assert tela.tratar(_pedido(rota, saude), fonte, SEGREDO, BASE)["statusCode"] == 404
    assert "/custo-ia" not in tela.tratar(_pedido("/plano-anual", saude), fonte, SEGREDO, BASE)["body"]


def test_planilha_de_custo_fecha_com_o_relatorio_e_filtro_funciona(con, fonte):
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    planilha = tela.tratar(_pedido("/custo-ia/exportar", central), fonte, SEGREDO, BASE)
    assert planilha["headers"]["content-type"].startswith("text/csv")
    linhas = [l.split(";") for l in planilha["body"].lstrip("\ufeff").strip().split("\r\n")]
    assert linhas[0] == ["Passo", "Documento", "Tipo", "Modelo", "Chamadas", "Custo (US$)", "Custo (R$)"]
    corpo, rodape = linhas[1:-1], linhas[-1]
    assert len(corpo) == 3 and rodape[0] == "Total" and rodape[4] == "4"
    assert sum(Decimal(l[5].replace(",", ".")) for l in corpo) == Decimal(rodape[5].replace(",", ".")) == Decimal("1.7700")
    assert sum(Decimal(l[6].replace(",", ".")) for l in corpo) == Decimal(rodape[6].replace(",", "."))
    assert float(rodape[5].replace(",", ".")) == pytest.approx(chamadas_de_ia.relatorio(con)["total"]["custo_usd"], abs=1e-4)
    so_redacao = tela.tratar(_pedido("/custo-ia", central, "tipo=redacao&passo=redator"), fonte, SEGREDO, BASE)["body"]
    assert "modelo-caro" in so_redacao and "modelo-barato" not in so_redacao.split("<tbody>")[1]
    assert "Nada encontrado com esses filtros." in tela.tratar(_pedido("/custo-ia", central, "de=2030-01-01"), fonte, SEGREDO, BASE)["body"]
    lixo = tela.tratar(_pedido("/custo-ia", central, "tipo=drop&passo=A%27--&modelo=&de=ontem&pagina=x"), fonte, SEGREDO, BASE)
    assert lixo["statusCode"] == 200 and "modelo-barato" in lixo["body"]


def test_sem_nenhuma_chamada_a_tela_diz_que_ainda_nao_ha_registro(con, fonte):
    with db.escrever(con):
        con.execute("DELETE FROM chamada_de_ia")
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert "Ainda não há chamadas de IA registradas." in tela.tratar(_pedido("/custo-ia", central), fonte, SEGREDO, BASE)["body"]


def test_celula_do_relatorio_nao_vira_formula(con, fonte):
    _chamada(con, "redator", "=1+1", "redacao", "modelo-caro", 0.01)
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert "'=1+1" in tela.tratar(_pedido("/custo-ia/exportar", central), fonte, SEGREDO, BASE)["body"]
