"""O CPF escrito no nome da empresa ou no objeto não sai em tela nem em resposta nenhuma (contato/cpf_no_texto.py), com qualquer separador.

Os CPFs daqui são inventados, com dígitos verificadores válidos, e montados em pedaços: o grep de dado pessoal da CI barra o formato inteiro."""
from __future__ import annotations

import json

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, compras_para_escolher, db, fornecedores_do_piloto, leitura_do_piloto, troca_do_item
from contato import compra_parecida_na_captacao as parecida
from contato.cpf_no_texto import cpf_com_bolinhas, nome_sem_cpf, sem_cpf
from contato.lambdas import compras_banco

A, B, C, D = "123", "456", "789", "09"          # um CPF inventado e válido
FORMAS = [A + B + C + D, f"{A}.{B}.{C}-" + D, f"{A}.{B}.{C} " + D, f"{A}.{B}.{C}/" + D, f"{A}.{B}.{C}." + D, f"{A} {B} {C} " + D,
          f"{A} {B} {C}-" + D, f"{A}-{B}-{C}-" + D, f"{A}/{B}/{C}/" + D, f"{A}.{B}.{C}" + D, f"{A}.{B}.{C} - " + D, f"{A}.{B}.{C}\u2013" + D,
          f"{A}\u00a0{B}\u00a0{C}\u00a0" + D]
AGORA = "2026-12-23T10:00:00-03:00"
CNPJ = "21222324000125"


@pytest.mark.parametrize("cpf", FORMAS)
def test_o_cpf_sai_com_qualquer_separador_no_nome_e_no_objeto(cpf):
    assert sem_cpf(f"Oficina com Joana, CPF {cpf}, em maio") == "Oficina com Joana, CPF [CPF oculto], em maio"
    for nome in (f"Joana de Teste {cpf}", f"{cpf} Joana de Teste", f"Joana de Teste CPF {cpf}", f"Joana de Teste - CPF: {cpf}", f"Joana de Teste CPF Nº {cpf}",
                 f"Joana de Teste{cpf}"):
        assert nome_sem_cpf(nome) == "Joana de Teste", nome
    assert nome_sem_cpf(f"JOANA DE TESTE   CPF {cpf} EIRELI") == "JOANA DE TESTE EIRELI"


def test_o_cpf_digitado_errado_sai_do_nome_e_da_forma_de_cpf():
    assert nome_sem_cpf("Joana de Teste 12345678900") == "Joana de Teste"
    assert sem_cpf(f"contrato de Joana, {A}.{B}.{C}-" + "00") == "contrato de Joana, [CPF oculto]"


def test_numero_que_nao_e_cpf_fica():
    for texto in ("Manutenção do elevador nº 12345678900 instalado no bloco B", "Processo 1234 567890 12345 6789 10 da saúde",
                  "Emenda individual 202412.34567/2024", "CNPJ 21.222.324/0001-25", "CNPJ 21222324000125", "Pregão 100 200 300 40 unidades",
                  "Valor de R$ 1.234.567,89", "portadora do CNPJ nº 00.000.000/000-00, com sede", "Processo 0001234-56.2023.8.13.0079", "Telefone (31) 98765-4321", "", None):
        assert sem_cpf(texto) == texto
    for nome in ("11.222.333 Rosa de Teste", "21.222.324 JOANA DE TESTE", "21.222.324/0001-25 JOANA", "3M do Brasil Ltda", "Posto 040 Km 512", None):
        assert nome_sem_cpf(nome) == nome


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central",
                         senha_clara="central-teste-0001", secretaria=None)
    with db.escrever(conexao):
        for n, cpf in enumerate(FORMAS):
            conexao.execute(
                "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, copiado_em, "
                "atualizado_em) VALUES ('tce_mg', %s, '00000000000191', %s, 1, %s, %s, '2026-03-02', %s, %s)",
                (f"CT-{n}", f"Oficina de violão com {cpf}", CNPJ, f"JOANA DE TESTE   CPF {cpf} EIRELI", AGORA, AGORA))
    yield conexao
    conexao.close()


def _limpo(resposta):
    texto = json.dumps(resposta, ensure_ascii=False, default=str)
    return not any(cpf in texto for cpf in FORMAS)


def test_a_aba_de_fornecedores_nao_mostra_nem_acha_pelo_cpf(con):
    uid = con.execute("SELECT id FROM usuario").fetchone()["id"]
    r = fornecedores_do_piloto.listar(con, uid)
    [empresa] = r["empresas"]
    assert empresa["nome"] == "JOANA DE TESTE EIRELI" and empresa["contratos"] == len(FORMAS) and _limpo(r)
    assert empresa["itens"][0]["objeto"] == "Oficina de violão com [CPF oculto]"
    for cpf in FORMAS:
        assert fornecedores_do_piloto.listar(con, uid, cpf)["total"] == 0, cpf
    assert fornecedores_do_piloto.listar(con, uid, "joana de teste eireli")["total"] == 1


def test_a_busca_geral_nao_mostra_o_cpf_nem_diz_de_quem_ele_e(con):
    uid = con.execute("SELECT id FROM usuario").fetchone()["id"]
    r = compras_banco.executar(con, "busca.buscar", {"usuario_id": uid, "q": "violão"})
    [contratos] = [g for g in r["grupos"] if g["tipo"] == "contrato"]
    assert contratos["total"] == len(FORMAS) and _limpo(r)
    assert {i["fornecedor"] for i in contratos["itens"]} == {"JOANA DE TESTE EIRELI"}
    assert {i["titulo"] for i in contratos["itens"]} == {"Oficina de violão com [CPF oculto]"}
    assert busca_do_piloto.buscar(con, uid, "joana de teste eireli")["grupos"]


def test_a_leitura_por_pagina_sai_sem_o_cpf_e_anda_ate_o_fim(con):
    vistos, depois = [], None
    while True:
        r = leitura_do_piloto.pagina(con, "contratos", depois, 5)
        assert _limpo(r)
        vistos += [l["chave_origem"] for l in r["linhas"]]
        depois = r["proxima"]
        if depois is None:
            break
    assert len(vistos) == len(set(vistos)) == len(FORMAS)


def test_a_compra_escolhida_como_modelo_sai_sem_o_cpf(con, monkeypatch):
    class Um:
        def fetchone(self):
            return {"id": 1, "objeto": "Oficina com " + FORMAS[2]}

    class Falsa:
        def execute(self, *a):
            return Um()
    monkeypatch.setattr(troca_do_item, "corte", lambda *a: 0)          # o pedido sem troca
    assert compras_para_escolher._vigente(Falsa(), 1, "edital")["objeto"] == "Oficina com [CPF oculto]"


def test_as_compras_de_outros_orgaos_saem_sem_o_cpf():
    linha = dict.fromkeys(("etapa", "chave_compra", "chave_origem", "publicada_em", "assinada_em", "fonte", "orgao", "cnpj_orgao", "municipio", "uf",
                           "esfera", "valor_final", "valor_estimado", "situacao", "modalidade", "registro_preco"))
    assert parecida.linha_da_resposta({**linha, "objeto": "Oficina com " + FORMAS[2]}, "Minas", 0.5, 1)["objeto"] == "Oficina com [CPF oculto]"


def _documento(con, texto):
    con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, objeto, lido_em, atualizado_em) VALUES ('c1', '00000000000191', 'Oficina', %s, %s)",
                (AGORA, AGORA))
    con.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) VALUES ('c1', 1, %s, 'citou')", (AGORA,))
    con.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, titulo, situacao, lido_em) VALUES ('c1', 1, 'Edital', 'citou', %s)", (AGORA,))
    con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, metodo, gravado_em) "
                "VALUES ('c1', 1, %s, %s, 'pdftotext', %s)", (texto, len(texto), AGORA))


@pytest.mark.parametrize("cpf", FORMAS)
@pytest.mark.parametrize("longe", range(80, 112, 3))
def test_as_bolinhas_guardam_o_tamanho_e_o_numero_que_nao_e_cpf(cpf, longe):
    texto = "x" * longe + f" CPF {cpf} e o elevador 12345678900"
    limpo = cpf_com_bolinhas(texto)
    assert len(limpo) == len(texto) and cpf not in limpo and "•••" in limpo and limpo.endswith("elevador 12345678900")


def test_o_trecho_do_edital_na_busca_esconde_o_cpf_ate_o_partido_pelo_corte_e_o_texto_guardado_fica(con):
    uid = con.execute("SELECT id FROM usuario").fetchone()["id"]
    cpf = f"{A}.{B}.{C}-" + D
    for antes in (*range(92, 116), 40):          # o corte do trecho cai em cada algarismo do CPF que vem antes, e também antes e depois dele
        for depois in (30, *range(148, 172, 2)):
            texto = "palavra " * 30 + cpf + " " + "y" * antes + " berimbau " + "z" * depois + " " + cpf + " fim" * 40
            with db.escrever(con):
                con.execute("DELETE FROM texto_do_documento_da_compra")
                con.execute("DELETE FROM leitura_de_documentos_da_compra")
                con.execute("DELETE FROM compra_publicada_do_orgao")
                _documento(con, texto)
            [doc] = next(g for g in busca_do_piloto.buscar(con, uid, "berimbau")["grupos"] if g["tipo"] == "documento")["itens"]
            assert not any(c.isdigit() for c in doc["trecho"]), (antes, depois, doc["trecho"])
            assert doc["trecho"][slice(*doc["destaque"])] == "berimbau"
    assert con.execute("SELECT texto FROM texto_do_documento_da_compra").fetchone()["texto"] == texto


@pytest.mark.parametrize("cpf", FORMAS)
def test_o_pedaco_em_volta_do_numero_em_duvida_na_tela_esconde_o_cpf(cpf):
    """O pedaço de texto em volta de cada número em dúvida vai à tela, o das páginas do trecho achado e o das outras. O CPF vira bolinhas nele,
    mesmo partido pelo corte, também no pedaço que veio da segunda leitura, e some das duas leituras do número."""
    for distancia in range(0, 45, 3):
        pagina = f"credora Joana CPF {cpf} " + "x" * distancia + " codigo 24905201 do elemento"
        texto, i, segunda = pagina + "\f" + pagina, pagina.index("24905201"), len(pagina) + 1
        numeros = [{"pagina": n, "primeira": "24905201", "segunda": "44905207", "inicio": c + i, "fim": c + i + 8, "trecho": None} for n, c in ((1, 0), (2, segunda))]
        numeros += [{"pagina": n, "primeira": None, "segunda": "7/2026", "inicio": None, "fim": None, "trecho": f"CPF {cpf} OBRA 7/2026"} for n in (1, 2)]
        paginas = [{"pagina": 1, "inicio": 0, "fim": len(pagina)}, {"pagina": 2, "inicio": segunda, "fim": len(texto)}]
        r = busca_do_piloto._numeros_em_duvida({"paginas_conferidas": paginas, "numeros": numeros}, texto, 0, 5)
        assert [len(r[lista]) for lista in ("numeros_em_duvida", "numeros_em_duvida_fora_do_trecho")] == [2, 2]
        for n in r["numeros_em_duvida"] + r["numeros_em_duvida_fora_do_trecho"]:
            assert (n["primeira"] or n["segunda"]) in n["trecho"]
            assert not any(c.isdigit() for c in n["trecho"].replace("24905201", "").replace("7/2026", "")), (distancia, n["trecho"])
    o_proprio = {"pagina": 1, "primeira": cpf, "segunda": cpf, "inicio": 0, "fim": len(cpf), "trecho": None}
    r = busca_do_piloto._numeros_em_duvida({"paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": len(cpf)}], "numeros": [o_proprio]}, cpf, 0, 5)
    assert not any(c.isdigit() for campo in ("primeira", "segunda", "trecho") for c in r["numeros_em_duvida"][0][campo])


def test_o_credor_sai_sem_o_cpf_e_a_conta_por_mes_continua_igual(con):
    nomes = [f"MUNICIPIO DE TESTE {cpf}" for cpf in FORMAS] + ["CAMARA DE TESTE", "PREFEITURA 12345678900"]
    with db.escrever(con):
        for mes in (1, 2):
            for n, nome in enumerate(nomes):
                con.execute("INSERT INTO pagamento_a_credor (ano, mes, credor, credor_normalizado, pagamentos, valor_centavos, naps, fonte, lido_em) "
                            "VALUES (2026, %s, %s, %s, 1, %s, '1', 'teste', %s)", (mes, nome, nome, 10 ** (n % 9) * mes, AGORA[:10]))
    for limite in (1, 3, 500):
        linhas, depois = [], None
        while True:
            r = leitura_do_piloto.pagina(con, "pagamentos_a_credor", depois, limite)
            assert _limpo(r)
            linhas, depois = linhas + r["linhas"], r["proxima"]
            if depois is None:
                break
        assert len(linhas) == len({(l["mes"], l.get("chave_do_credor", l["credor"])) for l in linhas}) == 2 * len(nomes)
        no_banco = {l["mes"]: int(l["soma"]) for l in con.execute("SELECT mes, sum(valor_centavos) AS soma FROM pagamento_a_credor GROUP BY mes").fetchall()}
        assert {m: sum(l["valor_centavos"] for l in linhas if l["mes"] == m) for m in (1, 2)} == no_banco
        assert {l["credor"] for l in linhas} == {"MUNICIPIO DE TESTE [CPF oculto]", "CAMARA DE TESTE", "PREFEITURA 12345678900"}
    with pytest.raises(leitura_do_piloto.PedidoInvalido):
        leitura_do_piloto.pagina(con, "pagamentos_a_credor", [2026, 1, "md5:nada"])
