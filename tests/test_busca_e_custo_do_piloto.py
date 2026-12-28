"""A busca geral e o relatório de custo de IA da tela do piloto (itens 12 e 13 do cartão do sistema 1), sobre um banco de teste
com dados inventados e dois papéis: o setor central (acha tudo) e a secretaria de Saúde (acha só o que é dela). Nenhuma chamada
de modelo pago: as chamadas de IA são linhas gravadas direto na tabela."""
import base64
import time
from decimal import Decimal
from urllib.parse import urlencode

import unicodedata

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, chamadas_de_ia, db, respostas_guardadas
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

PTAX_REAL = tela.cotacao_dolar.buscar_periodo  # o conftest troca a função do módulo por uma que falha, e este teste precisa da verdadeira

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVE_CENTRAL = "central-teste-0001"
CHAVE_SAUDE = "saude-teste-0002"
ORGAO = "00000000000191"  # CNPJ de teste, de órgão inventado
SAUDE, EDUCACAO = "Secretaria Municipal de Saúde", "Secretaria Municipal de Educação"
AGORA = "2026-12-18T10:00:00-03:00"

@pytest.fixture(autouse=True)
def plano_anual_na_navegacao(monkeypatch):
    """O Plano anual saiu da navegação em 20/12/2026 e o código dele continua: estes testes ligam a navegação de volta."""
    from contato import tela_visual
    monkeypatch.setattr(tela_visual, "SISTEMAS_NA_NAVEGACAO", {"plano-anual": "Plano anual"})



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
                         senha_clara=CHAVE_CENTRAL, ve_custo=True)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste", papel="secretaria",
                         secretaria="saude", senha_clara=CHAVE_SAUDE)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="prefeitura@teste.invalid", nome="Central da prefeitura",
                         papel="central", senha_clara=CHAVE_CENTRAL)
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
                         "contrato": ["CT-SAUDE-1", "CT-SEM-1"], "documento": []}
    assert r["central"] is True
    assert [g["total"] for g in r["grupos"]] == [2, 1, 2, 0]


def test_a_secretaria_acha_so_o_que_e_dela_em_cada_um_dos_tres_lugares(con):
    r = busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), "medicamentos")
    assert _itens(r) == {"plano": ["PCA-TESTE/2026, item 1"], "compra": ["90012/2026"], "contrato": ["CT-SAUDE-1"], "documento": []}
    assert r["central"] is False
    for texto in ("merenda", "escolar", "Cantina", "90013", "44.555", "oxigenio", "Distribuidora Gama", "Educação"):
        achados = [g["total"] for g in busca_do_piloto.buscar(con, _id(con, "saude@teste.invalid"), texto)["grupos"]]
        assert achados == [0, 0, 0, 0], texto  # o que é da Educação, ou de ninguém, a Saúde não acha nem pelo nome do fornecedor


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
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "%%")["grupos"]] == [0, 0, 0, 0]
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "__")["grupos"]] == [0, 0, 0, 0]
    for ruim in ("", " ", "a", "x" * 501, None, 7):
        with pytest.raises(busca_do_piloto.TermoInvalido):
            busca_do_piloto.buscar(con, central, ruim)
    assert [g["total"] for g in busca_do_piloto.buscar(con, central, "'; DROP TABLE usuario; --")["grupos"]] == [0, 0, 0, 0]
    assert con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == 3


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
    assert "5 resultados para" in c and "Plano anual (2)" in c and "Compras publicadas (1)" in c and "Contratos (2)" in c
    assert "3 resultados para" in s and "Contratos (1)" in s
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


def _trinta_canetas(con):
    for i in range(30):
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, objeto, unidade, numero_da_compra, ano_da_compra, publicada_em, lido_em, atualizado_em) "
                    "VALUES (%s, '1', 'Aquisição de canetas azuis', %s, %s, 2026, '2026-05-05', 'x', 'x')", (f"CANETA-{i:02d}", SAUDE, str(i)))


def test_o_tipo_escolhido_anda_por_paginas_sem_repetir_nem_perder_item(con):
    _trinta_canetas(con)
    uid = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    pede = lambda **mais: compras_banco.executar(con, "busca.buscar", {"usuario_id": uid, "q": "canetas", **mais})  # noqa: E731
    vistos = []
    for pagina in (1, 2, 3):
        r = pede(tipo="compra", pagina=pagina)
        assert (r["tipo"], r["pagina"], r["por_pagina"]) == ("compra", pagina, 10)
        vistos += [i["numero"] for g in r["grupos"] for i in g["itens"]]
        assert {g["tipo"]: g["total"] for g in r["grupos"]} == {g["tipo"]: g["total"] for g in pede()["grupos"]}      # a contagem de cada tipo não muda com a escolha
    assert len(vistos) == len(set(vistos)) == 30
    assert pede()["grupos"][1]["itens"] == pede(tipo="compra")["grupos"][1]["itens"]
    fim = pede(tipo="compra", pagina=99)
    assert fim["pagina"] == 3 and len(fim["grupos"][1]["itens"]) == 10                  # a página que passa do fim vira a última
    vazio = pede(tipo="plano", pagina=4)
    assert vazio["pagina"] == 1 and not any(g["itens"] for g in vazio["grupos"])
    for ruim in ({"tipo": "tudo"}, {"tipo": "compra", "pagina": 0}, {"tipo": "compra", "pagina": "2"}, {"pagina": 2}, {"tipo": "compra", "pagina": True}):
        with pytest.raises(compras_banco.EventoInvalido):
            pede(**ruim)


def test_a_tela_da_busca_escolhe_o_tipo_e_numera_as_paginas(con, fonte):
    _trinta_canetas(con)
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    abre = lambda consulta: tela.tratar(_pedido("/busca", central, consulta), fonte, SEGREDO, BASE)["body"]  # noqa: E731
    tudo = abre("q=canetas")
    assert "Refine a busca" not in tudo and tudo.count('class="br-card resultado"') == 10
    assert '<option value="" selected>Tudo (30)</option>' in tudo and '<option value="compra">Compras publicadas (30)</option>' in tudo
    assert '<option value="contrato" disabled>Contratos (0)</option>' in tudo
    assert "1 a 10 de 30" in tudo and f'href="{BASE}/busca?q=canetas&amp;tipo=compra&amp;pagina=3" aria-label="Página 3"' in tudo
    segunda = abre("q=canetas&tipo=compra&pagina=2")
    assert '<option value="compra" selected>' in segunda and "11 a 20 de 30" in segunda
    assert 'aria-label="Página 2" aria-current="page"' in segunda and f'href="{BASE}/busca?q=canetas&amp;tipo=compra" aria-label="Página 1"' in segunda
    assert "Nada encontrado deste tipo." in abre("q=canetas&tipo=contrato")
    assert '<option value="" selected>' in abre("q=canetas&tipo=outro&pagina=2")            # o endereço mexido à mão abre tudo


def test_a_busca_abre_nos_segundos_em_que_a_tela_ja_trocou_e_a_funcao_do_banco_ainda_nao(con, fonte, monkeypatch):
    """Na publicação a tela troca uns 11 segundos antes da função do banco. A de antes recebe só usuario_id e q, manda até 25 de cada tipo, e não diz a página nem a data de fim."""
    _trinta_canetas(con)
    central, de_hoje = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL), compras_banco.executar

    def de_antes(conexao, op, argumentos):
        if "sessao" in argumentos:
            raise compras_banco.EventoInvalido(f"{op} recebe so os campos de antes")
        if op != "busca.buscar":
            return de_hoje(conexao, op, argumentos)
        assert set(argumentos) == {"usuario_id", "q"}
        r = busca_do_piloto.buscar(conexao, argumentos["usuario_id"], argumentos["q"], 25)
        novos = {"vigencia_fim", "cancelada", "rescindido", "rescindido_em", "aditivos"}
        return {"termo": r["termo"], "central": r["central"],
                "grupos": [{**g, "itens": [{campo: v for campo, v in i.items() if campo not in novos} for i in g["itens"]]} for g in r["grupos"]]}
    monkeypatch.setattr(compras_banco, "executar", de_antes)
    poucas, muitas = (tela.tratar(_pedido("/busca", central, f"q={q}"), fonte, SEGREDO, BASE) for q in ("medicamentos", "canetas"))
    assert poucas["statusCode"] == 200 and "Contratos (2)" in poucas["body"] and "Data de fim não publicada" not in poucas["body"]
    assert muitas["statusCode"] == 200 and muitas["body"].count('class="br-card resultado"') == 25 and "1 a 25 de 30" in muitas["body"]


@pytest.mark.parametrize("certo", ["medicamentos", "Secretaria de Saúde", "educação"])
def test_a_busca_geral_responde_igual_com_qualquer_caixa_acento_e_espaco(con, certo):
    uid = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    sem = "".join(c for c in unicodedata.normalize("NFD", certo) if not unicodedata.combining(c))
    respostas = [compras_banco.executar(con, "busca.buscar", {"usuario_id": uid, "q": q})["grupos"]
                 for q in (certo, certo.upper(), certo.capitalize(), certo.lower(), sem, sem.upper(), "  " + certo.replace(" ", "   ") + " ")]
    assert any(g["total"] for g in respostas[0]) and all(r == respostas[0] for r in respostas)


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
    assert linhas[0] == ["Passo", "Documento", "Tipo", "Modelo", "Chamadas", "Sem pagar", "Custo (US$)", "Custo (R$)"]
    corpo, rodape = linhas[1:-1], linhas[-1]
    assert len(corpo) == 3 and rodape[0] == "Total" and rodape[4:6] == ["4", "0"]
    assert sum(Decimal(l[6].replace(",", ".")) for l in corpo) == Decimal(rodape[6].replace(",", ".")) == Decimal("1.7700")
    assert sum(Decimal(l[7].replace(",", ".")) for l in corpo) == Decimal(rodape[7].replace(",", "."))
    assert float(rodape[6].replace(",", ".")) == pytest.approx(chamadas_de_ia.relatorio(con)["total"]["custo_usd"], abs=1e-4)
    so_redacao = tela.tratar(_pedido("/custo-ia", central, "tipo=redacao&passo=redator"), fonte, SEGREDO, BASE)["body"]
    assert "modelo-caro" in so_redacao and "modelo-barato" not in so_redacao.split("<tbody>")[1]
    assert "Nada encontrado com esses filtros." in tela.tratar(_pedido("/custo-ia", central, "de=2030-01-01"), fonte, SEGREDO, BASE)["body"]
    lixo = tela.tratar(_pedido("/custo-ia", central, "tipo=drop&passo=A%27--&modelo=&de=ontem&pagina=x"), fonte, SEGREDO, BASE)
    assert lixo["statusCode"] == 200 and "modelo-barato" in lixo["body"]


def test_a_tela_e_a_planilha_dizem_em_cada_linha_quantas_se_responderam_sem_pagar(con, fonte):
    central, abre = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL), lambda rota: tela.tratar(_pedido(rota, central), fonte, SEGREDO, BASE)["body"]
    antes = abre("/custo-ia")
    for assunto, quantas in (("compra_parecida", 3), ("relacao", 4), ("compra_de_fora", 2)):
        respostas_guardadas.contar(con, assunto, quantas)
    pagina = abre("/custo-ia")
    celulas = lambda pedaco: [c.split(">", 1)[1].split("<")[0] for c in pedaco.split("<td")[1:]]  # noqa: E731
    linhas = [celulas(l) for l in pagina.split('aria-label="Tabela de custo de IA"')[1].split("<tbody>")[1].split("</tbody>")[0].split("<tr>")[1:]]
    assert sorted(l for l in linhas if l[3] == "Já guardada") == [["Compras parecidas", "(sem documento)", "Leitura", "Já guardada", "0", "7", "US$ 0,0000", "R$ 0,0000"],
                                                                  ["Compras parecidas de outros órgãos", "(sem documento)", "Leitura", "Já guardada", "0", "2", "US$ 0,0000", "R$ 0,0000"]]
    # o cartão do alto e o rodapé somam as linhas, e nem as chamadas nem o custo mudam por causa delas
    assert '<p class="rotulo">Respondidas sem pagar</p><p class="grande">9</p>' in pagina and {l[5] for l in linhas if l[3] != "Já guardada"} == {"0"}
    assert [celulas(p.split("<tfoot>")[1])[:3] for p in (antes, pagina)] == [["4", "0", "US$ 1,7700"], ["4", "9", "US$ 1,7700"]]
    planilha = [l.split(";") for l in abre("/custo-ia/exportar").lstrip("\ufeff").strip().split("\r\n")]
    assert ["compras_parecidas", "(sem documento)", "Leitura", "Já guardada", "0", "7", "0,0000", "0,0000"] in planilha and planilha[-1][4:6] == ["4", "9"]


def test_sem_nenhuma_chamada_a_tela_diz_que_ainda_nao_ha_registro(con, fonte):
    with db.escrever(con):
        con.execute("DELETE FROM chamada_de_ia")
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert "Ainda não há chamadas de IA registradas." in tela.tratar(_pedido("/custo-ia", central), fonte, SEGREDO, BASE)["body"]


def test_celula_do_relatorio_nao_vira_formula(con, fonte):
    _chamada(con, "redator", "=1+1", "redacao", "modelo-caro", 0.01)
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert "'=1+1" in tela.tratar(_pedido("/custo-ia/exportar", central), fonte, SEGREDO, BASE)["body"]


# Custo só da Bring Data (18/12/2026): a permissão ve_custo, e só ela, abre a página.

def test_central_da_prefeitura_sem_a_permissao_nao_ve_o_link_nem_abre_o_endereco(fonte):
    sem_permissao = {"central da prefeitura": _sessao(fonte, "prefeitura@teste.invalid", CHAVE_CENTRAL),
                     "secretaria": _sessao(fonte, "saude@teste.invalid", CHAVE_SAUDE)}
    for quem, sessao in sem_permissao.items():
        for rota in ("/custo-ia", "/custo-ia/exportar", "/custo-ia/outra"):
            assert tela.tratar(_pedido(rota, sessao), fonte, SEGREDO, BASE)["statusCode"] == 404, (quem, rota)
        for pagina in ("/", "/plano-anual", "/busca"):
            corpo = tela.tratar(_pedido(pagina, sessao), fonte, SEGREDO, BASE)["body"]
            assert "custo-ia" not in corpo and "Custo de IA" not in corpo, (quem, pagina)
    com_permissao = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert "custo-ia" in tela.tratar(_pedido("/", com_permissao), fonte, SEGREDO, BASE)["body"]


def test_a_permissao_do_custo_so_existe_para_o_central_e_o_banco_tambem_recusa(con):
    with pytest.raises(acesso.CadastroInvalido, match="central"):
        acesso.criar_usuario(con, prefeitura="contagem", email="x@teste.invalid", nome="X", papel="secretaria", secretaria="saude",
                             senha_clara=CHAVE_SAUDE, ve_custo=True)
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation), db.escrever(con):
        con.execute("UPDATE usuario SET ve_custo = true WHERE email = 'saude@teste.invalid'")
    assert acesso.cascata(con, _id(con, "prefeitura@teste.invalid"))["usuario"]["ve_custo"] is False
    assert acesso.cascata(con, _id(con, "central@teste.invalid"))["usuario"]["ve_custo"] is True


def test_redefinir_sem_a_permissao_desliga_o_custo(con):
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara=CHAVE_CENTRAL)
    assert acesso.cascata(con, _id(con, "central@teste.invalid"))["usuario"]["ve_custo"] is False


# O dólar do relatório: PTAX de venda do Banco Central do dia da chamada.

def _cotacoes(valores):
    """Um buscador de teste: {data: valor}. Data fora do mapa é dia sem publicação. Guarda os períodos pedidos."""
    pedidos = []

    def buscar(de, ate):
        pedidos.append((de.isoformat(), ate.isoformat()))
        return {dia: Decimal(v) for dia, v in valores.items() if de.isoformat() <= dia <= ate.isoformat()}
    buscar.pedidos = pedidos
    return buscar


def test_o_relatorio_converte_cada_dia_pela_ptax_do_proprio_dia_e_grava_a_cotacao(con, fonte):
    _chamada(con, "redator", "doc-sabado", "redacao", "modelo-caro", 2.0)
    with db.escrever(con):
        con.execute("UPDATE chamada_de_ia SET inicio = '2026-12-11T10:00:00-03:00' WHERE documento IS NOT DISTINCT FROM 'plano-2026'")
        con.execute("UPDATE chamada_de_ia SET inicio = '2026-12-12T10:00:00-03:00' WHERE documento = 'doc-sabado'")  # sábado
        con.execute("UPDATE chamada_de_ia SET inicio = '2026-12-14T10:00:00-03:00' WHERE documento IS DISTINCT FROM 'plano-2026' AND documento "
                    "IS DISTINCT FROM 'doc-sabado' AND passo <> 'simulacao_de_prova'")
    buscar = _cotacoes({"2026-12-11": "5.00", "2026-12-14": "6.00"})
    relatorio = fonte.custo({})
    cotacoes = tela.cotacoes_do_relatorio(fonte, relatorio, buscar, hoje=tela.date(2026, 12, 18))
    assert cotacoes["2026-12-11"]["venda"] == Decimal("5.00") and cotacoes["2026-12-14"]["venda"] == Decimal("6.00")
    assert cotacoes["2026-12-12"] == {"venda": Decimal("5.00"), "publicada": "2026-12-11", "origem": "banco_central"}  # sábado: vale a sexta
    linhas, total, _ = tela.linhas_do_custo(relatorio, cotacoes)
    assert total["usd"] == Decimal("3.7700")  # 0,02 + 2,0 + 1,5 + 0,25
    assert total["brl"] == Decimal("0.0200") * 5 + Decimal("2.0") * 5 + Decimal("1.75") * 6  # = 20,6000
    gravadas = {g["data_pedida"]: g for g in fonte.cotacoes_gravadas()}
    assert gravadas["2026-12-12"]["data_publicada"] == "2026-12-11" and Decimal(gravadas["2026-12-14"]["venda"]) == Decimal("6.0000")
    # segunda visita: tudo gravado, nada é buscado de novo
    assert buscar.pedidos == [("2026-12-04", "2026-12-14")]      # os três dias num pedido só
    de_novo = _cotacoes({})
    assert tela.cotacoes_do_relatorio(fonte, fonte.custo({}), de_novo, hoje=tela.date(2026, 12, 18))["2026-12-12"]["venda"] == Decimal("5.00")
    assert de_novo.pedidos == []


def test_falha_da_consulta_usa_a_ultima_cotacao_gravada_e_diz_a_data_dela(con, fonte):
    fonte.gravar_cotacoes([{"data_pedida": "2026-12-10", "data_publicada": "2026-12-10", "venda": "5.1234"}])
    with db.escrever(con):
        con.execute("UPDATE chamada_de_ia SET inicio = '2026-12-16T09:00:00-03:00'")
    relatorio = fonte.custo({})
    cotacoes = tela.cotacoes_do_relatorio(fonte, relatorio, tela.cotacao_dolar.buscar_periodo, hoje=tela.date(2026, 12, 18))  # a do conftest falha
    assert cotacoes["2026-12-16"] == {"venda": Decimal("5.1234"), "publicada": "2026-12-10", "origem": "ultima_gravada"}
    assert fonte.cotacoes_gravadas()[-1]["data_pedida"] == "2026-12-10"  # a falha não grava nada
    central = _sessao(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    corpo = tela.tratar(_pedido("/custo-ia", central), fonte, SEGREDO, BASE, buscar_cotacao=tela.cotacao_dolar.buscar_periodo)["body"]
    assert "PTAX" in corpo and "10/12/2026" in corpo


def test_hoje_util_sem_cotacao_publicada_ainda_nao_e_gravado_e_sem_nada_vale_o_dolar_de_reserva():
    quinta = "2026-12-17"
    cotacoes, novas = tela.cotacao_dolar.cotacoes_dos_dias([quinta], [], tela.date(2026, 12, 17), _cotacoes({"2026-12-16": "5.50"}))
    assert cotacoes[quinta]["publicada"] == "2026-12-16" and novas == []  # as 13h ainda não saiu a de hoje: busca de novo depois
    cotacoes, novas = tela.cotacao_dolar.cotacoes_dos_dias([quinta], [], tela.date(2026, 12, 18), _cotacoes({"2026-12-16": "5.50"}))
    assert novas == [{"data_pedida": quinta, "data_publicada": "2026-12-16", "venda": "5.50"}]
    cotacoes, novas = tela.cotacao_dolar.cotacoes_dos_dias([quinta], [], tela.date(2026, 12, 18), _cotacoes({}))
    assert cotacoes[quinta]["origem"] == "reserva" and cotacoes[quinta]["venda"] == Decimal("5.40") and novas == []


def test_a_resposta_do_banco_central_e_lida_do_json_oficial(monkeypatch):
    import datetime as dt
    import io
    import json
    pedidos = []

    def abrir(url, timeout):
        pedidos.append((url, timeout))
        return io.BytesIO(json.dumps({"value": [{"cotacaoVenda": 5.1, "dataHoraCotacao": "2026-12-16 13:05:00.0"}, {"cotacaoVenda": 5.2, "dataHoraCotacao": "2026-12-17 10:05:00.0"},
                                                {"cotacaoVenda": 5.4321, "dataHoraCotacao": "2026-12-17 13:11:00.0"}]}).encode())

    monkeypatch.setattr(tela.cotacao_dolar.urllib.request, "urlopen", abrir)
    assert PTAX_REAL(dt.date(2026, 12, 10), dt.date(2026, 12, 17)) == {"2026-12-16": Decimal("5.1"), "2026-12-17": Decimal("5.4321")}      # vale o último boletim do dia
    assert len(pedidos) == 1 and pedidos[0][0].startswith("https://olinda.bcb.gov.br/") and "+" not in pedidos[0][0] and "12-10-2026" in pedidos[0][0] and "12-17-2026" in pedidos[0][0] and pedidos[0][1] == 6
    monkeypatch.setattr(tela.cotacao_dolar.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b'{"value": []}'))
    assert PTAX_REAL(dt.date(2026, 12, 12), dt.date(2026, 12, 12)) == {}  # sábado: o Banco Central não publica


def test_o_banco_central_lento_nao_segura_a_pagina_e_a_resposta_dele_vale_na_proxima():
    import threading
    solta, pedidos = threading.Event(), []

    def lento(de, ate):
        pedidos.append((de, ate))
        solta.wait(10)
        return {"2026-12-16": Decimal("5.50")}
    comecou = time.monotonic()
    cotacoes, novas = tela.cotacao_dolar.cotacoes_dos_dias(["2026-12-16"], [], tela.date(2026, 12, 18), lento)
    assert time.monotonic() - comecou < 1 and cotacoes["2026-12-16"]["origem"] == "reserva" and novas == []
    solta.set()
    cotacoes, novas = tela.cotacao_dolar.cotacoes_dos_dias(["2026-12-16"], [], tela.date(2026, 12, 18), lento)
    assert cotacoes["2026-12-16"]["venda"] == Decimal("5.50") and len(novas) == len(pedidos) == 1
