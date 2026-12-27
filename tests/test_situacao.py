"""A situação de cada órgão com cada produto: as seis situações, quem assinou, o período lido e os filtros (09/12/2026).

Os termos e os pares de produto e tipo de órgão são montados na mão, para o teste não depender do catálogo. O dia do
teste é 09/12/2026: o contrato vence quando acaba até 08/04/2027, 120 dias depois. O banco é o Postgres de teste.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from carga_mapa import laco
from carga_mapa import publicacao as leitor
from contato import classificacao_do_contrato, config, db, marca, prorrogacao, publicacao, situacao
from contato import criterio_da_classificacao as criterio
from contato.lambdas import banco
from tests.test_banco_restrito_carga import url_carga  # noqa: F401 - fixture do pytest
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest
from tests.test_marca import termos

AGORA = "2026-12-09T10:00:00-03:00"
LISTA = (*termos({"termo": "chatbot"}, produto="atendimento"),
         *termos({"termo": "software de ouvidoria"},
                 {"termo": "modulo de ouvidoria", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                 {"termo": "ouvidoria por formulario", "veredito": "entra_com_condicao", "evidencia": "sem_ia"},
                 {"termo": "atendentes de ouvidoria", "veredito": "entra_com_condicao",
                  "evidencia": "servico_de_gente"}))
OBJETO_DO_ROTULO = {"pacote": "Sistema de gestão com módulo de ouvidoria", "sem_ia": "Ouvidoria por formulário no site",
                    "servico_de_gente": "Contratação de atendentes de ouvidoria"}
PARES = [("ouvidoria", "prefeitura"), ("ouvidoria", "camara"), ("atendimento", "prefeitura")]
# O número de cada órgão é o CNPJ dele com zeros à esquerda. Cidade A: 1 a 6. Cidade B: 11 e 12. Cidade C: 21 e 22.
CIDADES = (("3100001", "Cidade A", "MG"), ("3100002", "Cidade B", "MG"), ("3500003", "Cidade C", "SP"))
ORGAOS = (
    (1, "3100001", "prefeitura", "MUNICIPIO DE A"), (2, "3100001", "camara", "CAMARA MUNICIPAL DE A"),
    (3, "3100001", "fundo_saude", "FUNDO MUNICIPAL DE SAUDE DE A"),
    (4, "3100001", "outro", "SECRETARIA MUNICIPAL DE EDUCACAO DE A"),
    (5, "3100001", "autarquia", "SERVICO DE TRANSITO DE A"), (6, "3100001", "outro", "ASSOCIACAO DOS AMIGOS DE A"),
    (11, "3100002", "prefeitura", "MUNICIPIO DE B"), (12, "3100002", "camara", "CAMARA MUNICIPAL DE B"),
    (21, "3500003", "prefeitura", "MUNICIPIO DE C"), (22, "3500003", "camara", "CAMARA MUNICIPAL DE C"),
)
OUVIDORIA = "Licença de software de ouvidoria"
CHATBOT = "Contratação de chatbot"


def cnpj(n: int) -> str:
    return f"{n:014d}"


def pub(orgao: int, numero: int, objeto: str = OUVIDORIA, etapa: str = "contrato", **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": f"{cnpj(orgao)}-2-{numero:06d}/2026", "etapa": etapa, "objeto": objeto,
            "cnpj_orgao": cnpj(orgao), "orgao": f"ORGAO {orgao}", **campos}


def gravar_lido(con, publicacoes: list[dict]) -> dict:
    """Grava as publicações e a leitura "produto_nosso", sem dúvida, de cada par de publicação e produto achado por termo.

    Sem a leitura, o contrato vale como dúvida (regra de 13/12/2026, conferida em tests/test_situacao_classificacao.py).
    Os testes deste arquivo conferem o que a consulta faz com o contrato que a leitura confirmou."""
    gravado = publicacao.gravar(con, publicacoes)
    pares = con.execute("SELECT fonte, chave_origem, produto, termo FROM contrato_potencial WHERE chave_origem = ANY(%s)",
                        ([item["chave_origem"] for item in publicacoes],)).fetchall()
    if pares:
        classificacao_do_contrato.gravar(con, [{
            "fonte": par["fonte"], "chave_origem": par["chave_origem"], "produto": par["produto"], "termo": par["termo"],
            "classificacao": "produto_nosso", "em_duvida": False, "classificada_por": "agente-teste", "versao_do_criterio": "2026-12-13", "origem": "teste"} for par in pares],
            agora=AGORA)
    return gravado


def povoar(con) -> None:
    with db.escrever(con):
        for ibge, nome, uf in CIDADES:
            con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, %s, %s)", (ibge, nome, uf))
        for numero, ibge, tipo, razao in ORGAOS:
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, %s, %s)",
                        (cnpj(numero), ibge, tipo, razao))


def ler_o_periodo(con, lista: str = "contrato", dias: int = 365, gravado: int = 98) -> None:
    """Registra como lido cada dia fechado do período, com gravado de cada 100 publicações da fonte no banco."""
    with db.escrever(con):
        con.execute(
            """INSERT INTO progresso_da_leitura_por_data_e_fonte (fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado,
                                          primeira_leitura_em, lido_em)
               SELECT 'pncp', %(lista)s::text, dia::date::text, 'contrato', NULL, dia::date::text, 100,
                      %(gravado)s::integer, %(agora)s::text, %(agora)s::text
               FROM generate_series(date '2026-12-09' - %(dias)s::integer, date '2026-12-06', interval '1 day') AS dia
               ON CONFLICT (fonte, lista, pedaco) DO UPDATE SET total_gravado = EXCLUDED.total_gravado""",
            {"lista": lista, "dias": dias, "gravado": gravado, "agora": AGORA})


@pytest.fixture
def com_a_lista(monkeypatch):
    monkeypatch.setattr(marca, "termos", lambda caminho=None: LISTA)


@pytest.fixture
def con(novo_banco_url, com_a_lista):
    conexao = db.conectar("venda", novo_banco_url())
    povoar(conexao)
    yield conexao
    conexao.close()


def consultar(con, **filtros) -> dict:
    return situacao.consultar(con, agora=AGORA, pares=PARES, **filtros)


def situacoes(resposta: dict) -> dict[tuple[int, str], str]:
    return {(int(linha["cnpj_do_orgao"]), linha["produto"]): linha["situacao"] for linha in resposta["linhas"]}


AS_SEIS = [
    pub(2, 1, tipo="Empenho", vigencia_inicio="2026-01-01", vigencia_fim="2027-12-31"),       # tem, por empenho
    pub(12, 1, tipo="Contrato (termo inicial)", vigencia_fim="2027-02-01"),                   # vence em 54 dias
    pub(22, 1, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),                       # compra aberta
    pub(1, 1, vigencia_fim="2026-10-01"),                                                     # venceu
    pub(11, 1, vigencia_fim="2027-12-31", cancelada=1),                                       # cancelado
]


def test_as_seis_situacoes_e_o_empenho_conta_como_tem(con):
    gravar_lido(con, AS_SEIS)
    resposta = consultar(con, produto="ouvidoria")
    assert situacoes(resposta) == {
        (2, "ouvidoria"): "tem", (12, "ouvidoria"): "vence", (22, "ouvidoria"): situacao.COMPRANDO_AGORA,
        (1, "ouvidoria"): "contrato_vencido", (11, "ouvidoria"): "contrato_vencido",
        (21, "ouvidoria"): "nao_lido_ainda"}
    assert resposta["periodo_lido_inteiro"] is False and resposta["hoje"] == "2026-12-09"
    da_camara = next(linha for linha in resposta["linhas"] if linha["cnpj_do_orgao"] == cnpj(2))
    assert (da_camara["orgao"], da_camara["tipo_de_orgao"], da_camara["municipio"], da_camara["uf"]) == (
        "CAMARA MUNICIPAL DE A", "camara", "Cidade A", "MG")
    assert da_camara["evidencias"] == 1 and da_camara["so_compra_que_ja_fechou"] is False
    evidencia = da_camara["evidencia"][0]
    assert (evidencia["tipo_do_documento"], evidencia["situacao"], evidencia["termo"]) == (
        "Empenho", "tem", "software de ouvidoria")
    assert (evidencia["cnpj_de_quem_assinou"], evidencia["tipo_de_quem_assinou"]) == (cnpj(2), "camara")
    ler_o_periodo(con)
    depois = consultar(con, produto="ouvidoria")
    assert depois["periodo_lido_inteiro"] is True
    assert situacoes(depois)[(21, "ouvidoria")] == "sem_evidencia" and situacoes(depois)[(2, "ouvidoria")] == "tem"


@pytest.mark.parametrize("campos, esperada", [
    ({"vigencia_fim": "2026-12-08"}, "contrato_vencido"),   # acabou ontem
    ({"vigencia_fim": "2026-12-09"}, "vence"),              # o último dia da vigência ainda vale
    ({"vigencia_fim": "2027-04-08"}, "vence"),              # 120 dias depois de hoje
    ({"vigencia_fim": "2027-04-09"}, "tem"),                # 121 dias
    ({}, "tem"),                                            # contrato sem data de fim
    ({"vigencia_inicio": "2027-01-01", "vigencia_fim": "2027-12-31"}, "tem"),  # assinado, com início no mês que vem
])
def test_o_corte_de_cada_situacao_do_contrato(con, campos, esperada):
    gravar_lido(con, [pub(2, 1, **campos)])
    assert situacoes(consultar(con, cnpj=cnpj(2))) == {(2, "ouvidoria"): esperada}


def test_a_linha_fica_com_a_melhor_situacao_e_mostra_ate_cinco_evidencias(con):
    gravar_lido(con, [
        pub(1, 1, vigencia_fim="2026-01-31"), pub(1, 2, vigencia_fim="2026-02-28"), pub(1, 3, vigencia_fim="2026-03-31"),
        pub(1, 4, vigencia_fim="2026-04-30"), pub(1, 5, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),
        pub(1, 6, vigencia_fim="2027-02-01"), pub(1, 7, vigencia_fim="2027-12-31"),
        pub(11, 1, etapa="compra", encerra_em="2026-12-01T18:00:00-03:00"),  # a compra que já fechou
    ])
    resposta = consultar(con, produto="ouvidoria", tipo_de_orgao="prefeitura")
    linhas = {int(linha["cnpj_do_orgao"]): linha for linha in resposta["linhas"]}
    assert linhas[1]["situacao"] == "tem" and linhas[1]["evidencias"] == 7
    assert [item["situacao"] for item in linhas[1]["evidencia"]] == [
        "tem", "vence", situacao.COMPRANDO_AGORA, "contrato_vencido", "contrato_vencido"]
    assert linhas[1]["evidencia"][3]["vigencia_fim"] == "2026-04-30"  # entre os vencidos, o que acabou por último
    assert linhas[11]["situacao"] == "nao_lido_ainda" and linhas[11]["so_compra_que_ja_fechou"] is True
    assert [item["situacao"] for item in linhas[11]["evidencia"]] == [None]
    assert linhas[21]["evidencia"] == [] and linhas[21]["so_compra_que_ja_fechou"] is False


def test_secretaria_e_fundo_contam_para_a_prefeitura_e_a_linha_mostra_quem_assinou(con):
    gravar_lido(con, [pub(5, 1, vigencia_fim="2027-12-31"), pub(6, 1, vigencia_fim="2027-12-31")])
    antes = consultar(con, cnpj=cnpj(1))
    assert situacoes(antes) == {(1, "ouvidoria"): "nao_lido_ainda", (1, "atendimento"): "nao_lido_ainda"}
    assert all(linha["evidencias"] == 0 for linha in antes["linhas"])  # autarquia e associação não contam
    gravar_lido(con, [pub(3, 1, CHATBOT, vigencia_fim="2027-12-31"),
                            pub(4, 1, vigencia_fim="2027-12-31", unidade="SECRETARIA MUNICIPAL DE EDUCACAO")])
    linhas = {linha["produto"]: linha for linha in consultar(con, cnpj=cnpj(1))["linhas"]}
    assert linhas["atendimento"]["situacao"] == "tem" and linhas["ouvidoria"]["situacao"] == "tem"
    do_fundo, da_secretaria = linhas["atendimento"]["evidencia"][0], linhas["ouvidoria"]["evidencia"][0]
    assert (do_fundo["cnpj_de_quem_assinou"], do_fundo["tipo_de_quem_assinou"], do_fundo["quem_assinou"]) == (
        cnpj(3), "fundo_saude", "ORGAO 3")
    assert (da_secretaria["cnpj_de_quem_assinou"], da_secretaria["tipo_de_quem_assinou"]) == (cnpj(4), "outro")
    assert da_secretaria["unidade_que_assinou"] == "SECRETARIA MUNICIPAL DE EDUCACAO"
    # O fundo da cidade A não muda a prefeitura da cidade B, e o fundo não ganha linha de produto que ele não compra.
    todas = situacoes(consultar(con))
    assert todas[(11, "atendimento")] == "nao_lido_ainda" and not [par for par in todas if par[0] in (3, 4, 5, 6)]


def test_a_consulta_so_responde_pelos_pares_que_a_empresa_vende(con):
    gravar_lido(con, [pub(2, 1, CHATBOT, vigencia_fim="2027-12-31")])  # a Câmara não compra o atendimento
    resposta = consultar(con)
    assert sorted(situacoes(resposta)) == sorted(
        [(1, "atendimento"), (1, "ouvidoria"), (11, "atendimento"), (11, "ouvidoria"), (21, "atendimento"),
         (21, "ouvidoria"), (2, "ouvidoria"), (12, "ouvidoria"), (22, "ouvidoria")])
    assert set(situacoes(resposta).values()) == {"nao_lido_ainda"}
    assert situacao.consultar(con, agora=AGORA, pares=[])["linhas"] == []


def test_a_prorrogacao_conferida_devolve_o_contrato_a_tem_e_a_rescisao_vence(con):
    contrato = pub(2, 1, vigencia_fim="2026-11-30")
    gravar_lido(con, [contrato])
    assert situacoes(consultar(con, cnpj=cnpj(2))) == {(2, "ouvidoria"): "contrato_vencido"}
    chave = {"fonte": "pncp", "chave_origem": contrato["chave_origem"]}
    prorrogacao.gravar(con, [{**chave, "fim_da_vigencia_no_contrato": "2026-11-30",
                              "fim_da_vigencia_nos_aditivos": "2027-11-30", "aditivos": 1}], agora=AGORA)
    linha = consultar(con, cnpj=cnpj(2))["linhas"][0]
    assert linha["situacao"] == "tem"
    assert (linha["evidencia"][0]["vigencia_fim"], linha["evidencia"][0]["fim_da_vigencia_conferido"],
            linha["evidencia"][0]["prorrogacao_conferida_em"]) == ("2026-11-30", "2027-11-30", AGORA)
    prorrogacao.gravar(con, [{**chave, "fim_da_vigencia_nos_aditivos": "2027-11-30", "aditivos": 2,
                              "rescindido": True}], agora=AGORA)
    linha = consultar(con, cnpj=cnpj(2))["linhas"][0]
    assert linha["situacao"] == "contrato_vencido" and linha["evidencia"][0]["rescindido"] == 1


def test_os_filtros_somam_e_a_pagina_seguinte_nao_repete_linha(con):
    gravar_lido(con, AS_SEIS)
    assert sorted(situacoes(consultar(con, uf="SP"))) == [(21, "atendimento"), (21, "ouvidoria"), (22, "ouvidoria")]
    assert sorted(situacoes(consultar(con, ibge="3100002", tipo_de_orgao="camara"))) == [(12, "ouvidoria")]
    assert situacoes(consultar(con, situacao="contrato_vencido")) == {
        (1, "ouvidoria"): "contrato_vencido", (11, "ouvidoria"): "contrato_vencido"}
    assert situacoes(consultar(con, situacao="tem", uf="SP")) == {}
    assert consultar(con, situacao="sem_evidencia")["linhas"] == []  # o período ainda não foi lido inteiro
    assert sorted(situacoes(consultar(con, situacao="nao_lido_ainda"))) == [
        (1, "atendimento"), (11, "atendimento"), (21, "atendimento"), (21, "ouvidoria")]
    vistas, depois_de, paginas = [], None, 0
    while True:
        pagina = consultar(con, limite=4, depois_de=depois_de)
        vistas += [(linha["cnpj_do_orgao"], linha["produto"]) for linha in pagina["linhas"]]
        paginas += 1
        depois_de = pagina["proxima"]
        if depois_de is None:
            break
    assert paginas == 3 and len(vistas) == 9 and len(set(vistas)) == 9 and vistas == sorted(vistas)


@pytest.mark.parametrize("filtros", [
    {"situacao": "comprou"}, {"tipo_de_orgao": "estado"}, {"cnpj": "123"}, {"ibge": "31"}, {"uf": "mg"},
    {"depois_de": "00000000000001"}, {"depois_de": ["00000000000001"]}, {"limite": 0}, {"limite": 501},
    {"produto": "Ouvidoria Digital"}, {"prioridade_baixa": "sim"},
])
def test_consultar_recusa_pedido_fora_da_regra(con, filtros):
    with pytest.raises(ValueError):
        consultar(con, **filtros)


def test_o_periodo_so_conta_como_lido_com_todo_dia_fechado_em_98_por_cento(con):
    contratos, compras, *de_hora_em_hora = situacao.fontes_lidas(con, datetime(2026, 12, 9).date())
    assert [(fonte["lista"], fonte["dias_do_periodo"], fonte["conta_para_orgao_lido"]) for fonte in de_hora_em_hora] == [
        (f"compra/{modalidade}", 28, False) for modalidade in laco.MODALIDADES_OUTRAS]
    assert (contratos["lista"], contratos["primeiro_dia"], contratos["ultimo_dia"], contratos["dias_do_periodo"],
            contratos["dias_lidos_inteiros"], contratos["lida_inteira"], contratos["conta_para_orgao_lido"]) == (
        "contrato", "2025-12-09", "2026-12-06", 363, 0, False, True)
    assert (compras["lista"], compras["dias_do_periodo"], compras["conta_para_orgao_lido"]) == ("compra/8", 28, False)
    ler_o_periodo(con)
    assert consultar(con)["fontes"][0]["dias_lidos_inteiros"] == 363 and consultar(con)["periodo_lido_inteiro"] is True
    with db.escrever(con):  # um dia só com 97 de 100 derruba o período inteiro
        con.execute("UPDATE progresso_da_leitura_por_data_e_fonte SET total_gravado = 97 WHERE lista = 'contrato' AND dia = '2026-06-01'")
    resposta = consultar(con)
    assert resposta["fontes"][0]["dias_lidos_inteiros"] == 362 and resposta["periodo_lido_inteiro"] is False
    assert set(situacoes(resposta).values()) == {"nao_lido_ainda"}
    # A lista das compras lida inteira aparece na resposta e não muda a regra.
    ler_o_periodo(con, lista="compra/8", dias=30)
    resposta = consultar(con)
    assert resposta["fontes"][1]["lida_inteira"] is True and resposta["periodo_lido_inteiro"] is False


def test_os_numeros_do_periodo_sao_os_do_leitor():
    assert [lista for lista, _ in situacao.LISTAS_DO_LEITOR_DE_HORA_EM_HORA] == [
        leitor.lista_de(modalidade) for modalidade in laco.MODALIDADES_OUTRAS]
    assert leitor.SITUACOES_CANCELADAS == (2, 3)  # revogada e anulada, as duas que o leitor marca como cancelada
    assert (situacao.DIAS_DO_PERIODO, situacao.DIAS_ABERTOS_NA_FONTE, situacao.DIAS_DAS_COMPRAS) == (
        laco.DIAS_CONFERIDOS_CONTRATOS, laco.DIAS_ABERTOS, laco.DIAS_CONFERIDOS)
    assert situacao.MINIMO_GRAVADO_PCT == 98  # só desta conta: o leitor relê o dia até ter o total inteiro
    assert (situacao.FONTE_DO_PERIODO_LIDO, situacao.LISTA_DOS_CONTRATOS, situacao.LISTA_DAS_COMPRAS) == (
        leitor.FONTE, leitor.LISTA_CONTRATOS, leitor.lista_de(8))
    fechados = laco.dias_fechados(datetime(2026, 12, 9, 10), laco.DIAS_CONFERIDOS_CONTRATOS)
    assert (fechados[-1].isoformat(), fechados[0].isoformat(), len(fechados)) == ("2025-12-09", "2026-12-06", 363)


def test_contar_soma_os_orgaos_por_produto_tipo_de_orgao_e_situacao(con):
    gravar_lido(con, AS_SEIS)
    resposta = situacao.contar(con, agora=AGORA, pares=PARES)
    por_par = {(item["produto"], item["tipo_de_orgao"]): item for item in resposta["por_produto_e_tipo_de_orgao"]}
    assert list(por_par) == [tuple(par) for par in PARES]
    assert por_par[("ouvidoria", "camara")]["orgaos"] == 3
    assert por_par[("ouvidoria", "camara")]["por_situacao"] == {
        "tem": 1, "vence": 1, situacao.COMPRANDO_AGORA: 1, "contrato_vencido": 0, "sem_evidencia": 0, "nao_lido_ainda": 0}
    assert por_par[("ouvidoria", "prefeitura")]["por_situacao"]["contrato_vencido"] == 2
    assert por_par[("ouvidoria", "prefeitura")]["por_situacao"]["nao_lido_ainda"] == 1
    assert por_par[("atendimento", "prefeitura")]["por_situacao"]["nao_lido_ainda"] == 3
    assert resposta["periodo_lido_inteiro"] is False and len(resposta["fontes"]) == 9
    assert resposta["orgaos_que_assinam_pela_prefeitura"] == {"fundo_saude": 1, "outro": 1}  # o fundo e a secretaria


def test_os_pares_vem_do_catalogo_e_o_tipo_de_orgao_errado_e_recusado(tmp_path):
    pares = situacao.pares_vendidos()
    assert pares and {tipo for _, tipo in pares} <= set(situacao.TIPOS_DE_ORGAO)
    assert {produto for produto, _ in pares} <= set(config.produtos_da_captacao())
    errado = tmp_path / "produtos.toml"
    errado.write_text('[produtos.teste]\nnome = "Teste"\nquem_compra = ["prefeitur"]\n', encoding="utf-8")
    with pytest.raises(config.ConfigError):
        situacao.pares_vendidos(errado)
    sem_par = tmp_path / "sem_par.toml"
    sem_par.write_text('[produtos.teste]\nnome = "Teste"\n', encoding="utf-8")
    assert situacao.pares_vendidos(sem_par) == []


def test_a_lambda_banco_consulta_e_conta_a_situacao(na_banco, com_a_lista, monkeypatch):
    monkeypatch.setattr(situacao, "pares_vendidos", lambda caminho=None: PARES)
    assert {"situacao_do_orgao.consultar", "situacao_do_orgao.contar"} <= set(banco.OPERACOES)
    dono = db.conectar("venda", na_banco)
    povoar(dono)
    gravar_lido(dono, [pub(2, 1, vigencia_fim="2099-12-31")])
    dono.close()
    resposta = banco.handler({"op": "situacao_do_orgao.consultar", "produto": "ouvidoria", "situacao": "tem"}, None)
    assert resposta["ok"] is True and situacoes(resposta["resultado"]) == {(2, "ouvidoria"): "tem"}
    contagem = banco.handler({"op": "situacao_do_orgao.contar"}, None)
    assert contagem["ok"] is True
    assert contagem["resultado"]["por_produto_e_tipo_de_orgao"][1]["por_situacao"]["tem"] == 1
    assert banco.handler({"op": "situacao_do_orgao.consultar", "agora": AGORA}, None)["ok"] is False
    assert banco.handler({"op": "situacao_do_orgao.consultar", "situacao": "comprou"}, None)["ok"] is False
    assert banco.handler({"op": "situacao_do_orgao.contar", "produto": "ouvidoria"}, None)["ok"] is False


def test_o_usuario_restrito_da_nuvem_consulta_a_situacao_e_grava_a_conferencia(url_carga, com_a_lista):
    url, _ = url_carga  # a URL do usuário restrito e o esquema das visões, que este teste não usa
    restrito = db.conectar_restrito("venda", url)
    try:
        povoar(restrito)
        contrato = pub(2, 1, vigencia_fim="2026-11-30")
        gravar_lido(restrito, [contrato])
        assert prorrogacao.gravar(restrito, [{"fonte": "pncp", "chave_origem": contrato["chave_origem"],
                                              "fim_da_vigencia_nos_aditivos": "2027-11-30", "aditivos": 1}],
                                  agora=AGORA) == {"gravadas": 1, "sem_publicacao": 0}
        assert situacoes(consultar(restrito, cnpj=cnpj(2))) == {(2, "ouvidoria"): "tem"}
        assert situacao.contar(restrito, agora=AGORA, pares=PARES)["por_produto_e_tipo_de_orgao"][1]["orgaos"] == 3
    finally:
        restrito.close()


# ---------------------------------------------------------------------------------------------------------
# A prioridade baixa: o contrato de pacote, sem IA ou de serviço de gente não define a situação e vira critério de prioridade enquanto vale


@pytest.mark.parametrize("rotulo", situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA)
def test_o_contrato_de_prioridade_baixa_nao_define_a_situacao_e_volta_como_criterio(con, rotulo):
    contrato = pub(2, 1, OBJETO_DO_ROTULO[rotulo], tipo="Contrato (termo inicial)", vigencia_fim="2027-12-31")
    gravar_lido(con, [contrato])
    linha = consultar(con, cnpj=cnpj(2))["linhas"][0]
    assert (linha["situacao"], linha["evidencias"], linha["evidencia"], linha["so_compra_que_ja_fechou"]) == (
        "nao_lido_ainda", 0, [], False)
    assert linha["contratos_de_prioridade_baixa"] == 1
    criterio = linha["criterio_de_prioridade_baixa"][0]
    assert (criterio["rotulo"], criterio["chave_origem"], criterio["situacao_do_contrato"], criterio["vigencia_fim"],
            criterio["cnpj_de_quem_assinou"], criterio["tipo_do_documento"]) == (
        rotulo, contrato["chave_origem"], "tem", "2027-12-31", cnpj(2), "Contrato (termo inicial)")
    ler_o_periodo(con)
    linha = consultar(con, cnpj=cnpj(2))["linhas"][0]
    assert linha["situacao"] == "sem_evidencia" and len(linha["criterio_de_prioridade_baixa"]) == 1


def test_o_criterio_sai_ao_lado_da_situacao_que_o_contrato_especifico_define(con):
    gravar_lido(con, [
        pub(2, 1, OBJETO_DO_ROTULO["pacote"], vigencia_fim="2027-12-31"),    # o pacote ainda vale
        pub(2, 2, vigencia_fim="2026-10-01"),                                # o específico venceu
        pub(12, 1, OBJETO_DO_ROTULO["sem_ia"], vigencia_fim="2026-10-01"),   # o sem IA já venceu
        pub(12, 2, vigencia_fim="2027-12-31"),                               # o específico ainda vale
        pub(22, 1, OBJETO_DO_ROTULO["servico_de_gente"], etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),
    ])
    linhas = {int(linha["cnpj_do_orgao"]): linha for linha in consultar(con, tipo_de_orgao="camara")["linhas"]}
    assert (linhas[2]["situacao"], linhas[2]["evidencias"], linhas[2]["contratos_de_prioridade_baixa"]) == (
        "contrato_vencido", 1, 1)
    assert linhas[2]["criterio_de_prioridade_baixa"][0]["situacao_do_contrato"] == "tem"
    # O contrato sem IA que já venceu deixa de gerar o critério e não aparece na linha.
    assert (linhas[12]["situacao"], linhas[12]["evidencias"], linhas[12]["contratos_de_prioridade_baixa"],
            linhas[12]["criterio_de_prioridade_baixa"]) == ("tem", 1, 0, [])
    # A compra aberta vale como comprando_agora com qualquer rótulo, porque a decisão fala só de contrato.
    assert (linhas[22]["situacao"], linhas[22]["contratos_de_prioridade_baixa"],
            linhas[22]["evidencia"][0]["tipo_de_evidencia"]) == (situacao.COMPRANDO_AGORA, 0, "servico_de_gente")
    assert sorted(situacoes(consultar(con, prioridade_baixa=True))) == [(2, "ouvidoria")]
    assert len(consultar(con, prioridade_baixa=False)["linhas"]) == 8
    contagem = situacao.contar(con, agora=AGORA, pares=PARES)["por_produto_e_tipo_de_orgao"]
    assert [item["com_criterio_de_prioridade_baixa"] for item in contagem] == [0, 1, 0]


def test_os_rotulos_de_prioridade_baixa_sao_rotulos_da_marca_e_o_especifico_fica_fora():
    assert set(situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA) <= set(marca.EVIDENCIAS)
    assert marca.ESPECIFICO not in situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA


@pytest.mark.parametrize("campos, esperada", [
    ({"vigencia_fim": "2027-02-01"}, "vence"),                 # acabando, ainda gera o critério
    ({"vigencia_fim": "2026-12-09"}, "vence"),                 # o último dia da vigência
    ({"vigencia_fim": "2026-12-08"}, None),                    # acabou ontem
    ({"vigencia_fim": "2027-12-31", "cancelada": 1}, None),    # cancelado
])
def test_o_contrato_de_pacote_so_gera_o_criterio_enquanto_vale(con, campos, esperada):
    gravar_lido(con, [pub(2, 1, OBJETO_DO_ROTULO["pacote"], **campos)])
    linha = consultar(con, cnpj=cnpj(2))["linhas"][0]
    assert (linha["situacao"], linha["evidencias"], linha["evidencia"]) == ("nao_lido_ainda", 0, [])
    assert [item["situacao_do_contrato"] for item in linha["criterio_de_prioridade_baixa"]] == (
        [esperada] if esperada else [])
    assert linha["contratos_de_prioridade_baixa"] == (1 if esperada else 0)
    assert len(consultar(con, cnpj=cnpj(2), prioridade_baixa=True)["linhas"]) == (1 if esperada else 0)


def test_o_pacote_vencido_que_foi_prorrogado_volta_a_gerar_o_criterio_e_o_rescindido_sai(con):
    contrato = pub(2, 1, OBJETO_DO_ROTULO["pacote"], vigencia_fim="2026-11-30")
    gravar_lido(con, [contrato])
    assert consultar(con, cnpj=cnpj(2))["linhas"][0]["criterio_de_prioridade_baixa"] == []
    chave = {"fonte": "pncp", "chave_origem": contrato["chave_origem"]}
    prorrogacao.gravar(con, [{**chave, "fim_da_vigencia_nos_aditivos": "2027-11-30", "aditivos": 1}], agora=AGORA)
    criterio = consultar(con, cnpj=cnpj(2))["linhas"][0]["criterio_de_prioridade_baixa"]
    assert [(item["rotulo"], item["situacao_do_contrato"], item["fim_da_vigencia_conferido"]) for item in criterio] == [
        ("pacote", "tem", "2027-11-30")]
    prorrogacao.gravar(con, [{**chave, "fim_da_vigencia_nos_aditivos": "2027-11-30", "aditivos": 2,
                              "rescindido": True}], agora=AGORA)
    assert consultar(con, cnpj=cnpj(2))["linhas"][0]["criterio_de_prioridade_baixa"] == []


def test_o_nome_de_cada_situacao_mora_so_nas_constantes():
    assert situacao.SITUACOES == (situacao.TEM, situacao.VENCE, situacao.COMPRANDO_AGORA, situacao.CONTRATO_VENCIDO,
                                  situacao.SEM_EVIDENCIA, situacao.NAO_LIDO_AINDA)
    depois_das_constantes = Path(situacao.__file__).read_text(encoding="utf-8").split("SITUACOES = (", 1)[1]
    for nome in situacao.SITUACOES:  # nenhum nome escrito de novo no código que vem depois das constantes
        assert f'"{nome}"' not in depois_das_constantes
    for modulo in (prorrogacao, banco):  # os outros módulos só citam o nome em texto de explicação, sem aspas
        codigo = Path(modulo.__file__).read_text(encoding="utf-8")
        assert not [nome for nome in situacao.SITUACOES if f'"{nome}"' in codigo]


def test_a_compra_aberta_se_chama_comprando_agora():
    """O nome fala de compra porque serve para dispensa, inexigibilidade e pregão (decisão de 09/12/2026)."""
    assert situacao.COMPRANDO_AGORA == "comprando_agora" and situacao.SITUACOES[2] == situacao.COMPRANDO_AGORA
    antigo = "licit" + "ando"  # o nome que saiu, montado aqui para o arquivo não o trazer escrito
    for modulo in (situacao, prorrogacao, banco):
        assert antigo not in Path(modulo.__file__).read_text(encoding="utf-8")


def aviso_do_portal(orgao: int, numero: int, modalidade: int, codigo: int = 1, nome: str = "Divulgada no PNCP") -> dict:
    """Um aviso de compra como a lista do Portal manda, só com os campos que o leitor (carga_mapa/publicacao.py) lê."""
    return {"numeroControlePNCP": f"{cnpj(orgao)}-1-{numero:06d}/2026", "modalidadeId": modalidade,
            "orgaoEntidade": {"cnpj": cnpj(orgao), "razaoSocial": f"ORGAO {orgao}"}, "objetoCompra": OUVIDORIA,
            "situacaoCompraId": codigo, "situacaoCompraNome": nome, "dataPublicacaoPncp": "2026-12-08T10:00:00",
            "dataEncerramentoProposta": "2026-12-20T09:00:00"}


def linha_do_orgao(resposta: dict, orgao: int) -> dict:
    return next(linha for linha in resposta["linhas"] if linha["cnpj_do_orgao"] == cnpj(orgao))


def test_o_aviso_de_cada_modalidade_do_leitor_de_hora_em_hora_conta_e_o_suspenso_fica_de_fora(con):
    """Um aviso aberto de cada uma das cinco modalidades, um órgão por modalidade, e um aviso suspenso na Câmara de C. O
    aviso passa pelo mesmo caminho da nuvem: o item do Portal vira linha no leitor e a linha é gravada com a marca."""
    orgaos = dict(zip(laco.MODALIDADES_OUTRAS[:5], (1, 2, 11, 12, 21)))  # as modalidades 6, 7, 4, 5 e 9, sem as duas da venda fora
    avisos = [aviso_do_portal(orgao, modalidade, modalidade) for modalidade, orgao in orgaos.items()]
    avisos.append(aviso_do_portal(22, 5, 5, codigo=4, nome="Suspensa"))  # concorrência presencial suspensa, como a de Itajaí
    gravar_lido(con, [leitor.linha(aviso, "dataPublicacaoPncp") for aviso in avisos])
    resposta = consultar(con, produto="ouvidoria")
    assert situacoes(resposta) == {**{(orgao, "ouvidoria"): situacao.COMPRANDO_AGORA for orgao in orgaos.values()},
                                   (22, "ouvidoria"): "nao_lido_ainda"}
    for modalidade, orgao in orgaos.items():
        evidencia = linha_do_orgao(resposta, orgao)["evidencia"][0]
        assert (evidencia["etapa"], evidencia["situacao"], evidencia["situacao_na_fonte"]) == (
            "compra", situacao.COMPRANDO_AGORA, "Divulgada no PNCP"), modalidade
    suspensa = linha_do_orgao(resposta, 22)
    assert suspensa["so_compra_que_ja_fechou"] is True and suspensa["evidencias"] == 1
    assert (suspensa["evidencia"][0]["situacao"], suspensa["evidencia"][0]["situacao_na_fonte"]) == (None, "Suspensa")
    por_par = {(item["produto"], item["tipo_de_orgao"]): item["por_situacao"]
               for item in situacao.contar(con, agora=AGORA, pares=PARES)["por_produto_e_tipo_de_orgao"]}
    assert por_par[("ouvidoria", "prefeitura")][situacao.COMPRANDO_AGORA] == 3  # os órgãos 1, 11 e 21
    assert por_par[("ouvidoria", "camara")][situacao.COMPRANDO_AGORA] == 2      # os órgãos 2 e 12, sem a Câmara de C


def test_o_credenciamento_e_o_concurso_ficam_fora_da_venda_e_a_modalidade_vizinha_continua_valendo(con):
    """Item 0.1.16 (Decisão 37): o leitor de hora em hora grava as compras por credenciamento (12) e por concurso (3), e
    nenhuma das duas vira comprando_agora nem aparece na evidência, mesmo com a marca de produto e a proposta aberta."""
    assert situacao.COMPRANDO_AGORA == "comprando_agora" and (12, 3) == criterio.MODALIDADES_FORA_DA_VENDA
    orgaos = {12: 1, 3: 2, 6: 11, 9: 12}  # credenciamento, concurso, pregão eletrônico e inexigibilidade
    gravar_lido(con, [leitor.linha(aviso_do_portal(orgao, modalidade, modalidade), "dataPublicacaoPncp")
                      for modalidade, orgao in orgaos.items()])
    resposta = consultar(con, produto="ouvidoria")
    assert situacoes(resposta) == {(1, "ouvidoria"): "nao_lido_ainda", (2, "ouvidoria"): "nao_lido_ainda",
                                   (11, "ouvidoria"): situacao.COMPRANDO_AGORA, (12, "ouvidoria"): situacao.COMPRANDO_AGORA,
                                   (21, "ouvidoria"): "nao_lido_ainda", (22, "ouvidoria"): "nao_lido_ainda"}
    for orgao in (1, 2):
        linha = linha_do_orgao(resposta, orgao)
        assert linha["evidencia"] == [] and linha["evidencias"] == 0 and linha["so_compra_que_ja_fechou"] is False
    por_par = {(item["produto"], item["tipo_de_orgao"]): item["por_situacao"]
               for item in situacao.contar(con, agora=AGORA, pares=PARES)["por_produto_e_tipo_de_orgao"]}
    assert por_par[("ouvidoria", "prefeitura")][situacao.COMPRANDO_AGORA] == 1  # só o órgão 11
    assert por_par[("ouvidoria", "camara")][situacao.COMPRANDO_AGORA] == 1      # só o órgão 12
    assert [lista for lista, _ in situacao.LISTAS_DO_LEITOR_DE_HORA_EM_HORA][-2:] == ["compra/12", "compra/3"]


@pytest.mark.parametrize("modalidade, codigo, nome", [
    (8, 4, "Suspensa"), (8, 2, "Revogada"), (8, 3, "Anulada"),  # a dispensa, do leitor de 15 minutos
    (6, 4, "Suspensa"), (9, 2, "Revogada"), (4, 3, "Anulada"),  # três das modalidades do leitor de hora em hora
])
def test_a_compra_que_a_fonte_parou_deixa_de_contar_quando_o_leitor_grava_por_cima(con, modalidade, codigo, nome):
    aberta = aviso_do_portal(22, 1, modalidade)
    gravar_lido(con, [leitor.linha(aberta, "dataPublicacaoPncp")])
    assert situacoes(consultar(con, produto="ouvidoria"))[(22, "ouvidoria")] == situacao.COMPRANDO_AGORA
    parada = {**aberta, "situacaoCompraId": codigo, "situacaoCompraNome": nome}
    gravar_lido(con, [leitor.linha(parada, "dataPublicacaoPncp")])
    da_camara = linha_do_orgao(consultar(con, produto="ouvidoria"), 22)
    assert (da_camara["situacao"], da_camara["so_compra_que_ja_fechou"]) == ("nao_lido_ainda", True)
    assert (da_camara["evidencia"][0]["situacao"], da_camara["evidencia"][0]["situacao_na_fonte"]) == (None, nome)


@pytest.mark.parametrize("campos, esperada", [
    ({}, situacao.COMPRANDO_AGORA),                                          # a linha copiada da tabela antiga, sem situação
    ({"situacao": "Divulgada no PNCP"}, situacao.COMPRANDO_AGORA),
    ({"situacao": "Suspensa"}, "nao_lido_ainda"),                            # a suspensa não vem marcada como cancelada
    ({"situacao": "SUSPENSA"}, "nao_lido_ainda"),                            # o nome vale com qualquer caixa
    ({"situacao": "Divulgada no PNCP", "cancelada": 1}, "nao_lido_ainda"),   # a marca de cancelada continua valendo
])
def test_o_nome_da_situacao_na_fonte_decide_se_a_compra_aberta_conta(con, campos, esperada):
    gravar_lido(con, [pub(22, 1, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00", **campos)])
    assert situacoes(consultar(con, produto="ouvidoria"))[(22, "ouvidoria")] == esperada
    assert set(situacao.SITUACOES_DE_COMPRA_PARADA) == {"suspensa", "revogada", "anulada"}
