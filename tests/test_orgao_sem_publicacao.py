"""Os órgãos do cadastro sem nenhuma publicação nos 12 meses lidos (contato/orgao_sem_publicacao.py e a operação
orgaos.sem_publicacao_no_periodo_lido da função do banco)."""
from __future__ import annotations

import pytest

from contato import db, orgao_sem_publicacao
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest
from tests.test_orgao_vindo_do_contrato import ABAETE, BH, publica
from tests.test_situacao import AGORA, ler_o_periodo

SAO_PAULO = "3550308"
PREFEITURA, AGUA, PREVIDENCIA, CONSORCIO, CAMARA, AUTARQUIA = (
    "11111111000111", "22222222000122", "33333333000133", "44444444000144", "55555555000155", "66666666000166")


def povoar(con) -> None:
    """AGORA é 09/12/2026, e por isso o período lido começa em 09/12/2025."""
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Belo Horizonte', 'MG'), (%s, 'Abaeté', 'MG'), "
                    "(%s, 'São Paulo', 'SP')", (BH, ABAETE, SAO_PAULO))
        for cnpj, ibge, tipo, razao in ((PREFEITURA, BH, "prefeitura", "MUNICIPIO DE EXEMPLOPOLIS"),
                                        (AGUA, BH, "saae", "SAAE DE EXEMPLOPOLIS"),
                                        (PREVIDENCIA, ABAETE, "rpps", "INSTITUTO DE PREVIDENCIA DE ABAETE"),
                                        (CONSORCIO, SAO_PAULO, "consorcio", "CONSORCIO DO VALE"),
                                        (CAMARA, BH, "camara", "CAMARA MUNICIPAL DE EXEMPLOPOLIS"),
                                        (AUTARQUIA, BH, "autarquia", "AUTARQUIA DE EXEMPLOPOLIS")):
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, %s, %s)", (cnpj, ibge, tipo, razao))
        publica(con, 1, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS", publicada_em="2026-06-01T09:00:00-03:00")  # no período
        publica(con, 2, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS", publicada_em="2025-06-01T09:00:00-03:00")
        publica(con, 3, AGUA, "SAAE DE EXEMPLOPOLIS", publicada_em="2025-06-01T09:00:00-03:00")       # só antes do período
        publica(con, 4, AGUA, "SAAE DE EXEMPLOPOLIS", publicada_em="2025-03-01T09:00:00-03:00")
        publica(con, 5, CAMARA, "CAMARA MUNICIPAL DE EXEMPLOPOLIS", publicada_em=None)                # sem data
        publica(con, 6, AUTARQUIA, "AUTARQUIA DE EXEMPLOPOLIS", publicada_em="2025-12-08T23:00:00-03:00")  # a véspera


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    povoar(conexao)
    yield conexao
    conexao.close()


def listar(con, **filtros) -> dict:
    return orgao_sem_publicacao.listar(con, agora=AGORA, **filtros)


def test_a_lista_traz_so_o_orgao_sem_publicacao_no_periodo_e_a_frase_segue_a_leitura(con):
    antes_de_ler = listar(con)
    assert antes_de_ler["periodo_lido_inteiro"] is False
    assert {linha["o_que_a_leitura_diz"] for linha in antes_de_ler["linhas"]} == {"ainda não lido"}

    ler_o_periodo(con)
    resposta = listar(con)
    assert (resposta["periodo_lido_inteiro"], resposta["primeiro_dia_do_periodo"]) == (True, "2025-12-09")
    assert [linha["cnpj"] for linha in resposta["linhas"]] == [AGUA, PREVIDENCIA, CONSORCIO, AUTARQUIA]
    assert {linha["o_que_a_leitura_diz"] for linha in resposta["linhas"]} == {"nada nos 12 meses lidos"}
    assert (resposta["total"], resposta["proxima"]) == (4, None)
    assert resposta["por_tipo"] == {"saae": 1, "rpps": 1, "consorcio": 1, "autarquia": 1}
    agua, previdencia = resposta["linhas"][0], resposta["linhas"][1]
    assert agua == {"cnpj": AGUA, "nome": "SAAE DE EXEMPLOPOLIS", "tipo": "saae", "ibge": BH, "cidade": "Belo Horizonte",
                    "uf": "MG", "ultima_publicacao_em": "2025-06-01T09:00:00-03:00",
                    "o_que_a_leitura_diz": "nada nos 12 meses lidos"}
    assert (previdencia["cidade"], previdencia["ultima_publicacao_em"]) == ("Abaeté", None)  # nunca publicou


def test_os_filtros_somam_e_a_pagina_seguinte_nao_repete_orgao(con):
    assert [linha["cnpj"] for linha in listar(con, tipo_de_orgao="rpps")["linhas"]] == [PREVIDENCIA]
    de_sao_paulo = listar(con, uf="SP")
    assert ([linha["cnpj"] for linha in de_sao_paulo["linhas"]], de_sao_paulo["por_tipo"]) == ([CONSORCIO], {"consorcio": 1})
    assert listar(con, tipo_de_orgao="saae", uf="SP")["total"] == 0
    assert listar(con, tipo_de_orgao="prefeitura")["linhas"] == []       # a prefeitura publicou no período
    assert listar(con, tipo_de_orgao="camara")["linhas"] == []           # a publicação sem data conta como do período

    primeira = listar(con, limite=3)
    assert ([linha["cnpj"] for linha in primeira["linhas"]], primeira["proxima"]) == ([AGUA, PREVIDENCIA, CONSORCIO], CONSORCIO)
    segunda = listar(con, limite=3, depois_de=primeira["proxima"])
    assert ([linha["cnpj"] for linha in segunda["linhas"]], segunda["proxima"]) == ([AUTARQUIA], None)
    assert primeira["total"] == segunda["total"] == 4                    # o total é do filtro, e não da página


@pytest.mark.parametrize("filtros", [{"tipo_de_orgao": "escola"}, {"uf": "mg"}, {"uf": 31}, {"depois_de": "123"},
                                     {"depois_de": ["1", "2"]}, {"limite": 0}, {"limite": 501}, {"limite": "10"}])
def test_listar_recusa_pedido_fora_da_regra(con, filtros):
    with pytest.raises(PedidoInvalido):
        listar(con, **filtros)


def test_a_consulta_so_le(con):
    orgaos = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    publicacoes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")]
    listar(con)
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")] == publicacoes


def test_a_lambda_banco_lista_os_orgaos_sem_publicacao(na_banco):
    assert "orgaos.sem_publicacao_no_periodo_lido" in banco.OPERACOES
    dono = db.conectar("venda", na_banco)
    povoar(dono)
    resposta = banco.handler({"op": "orgaos.sem_publicacao_no_periodo_lido", "tipo_de_orgao": "rpps", "uf": "MG"}, None)
    assert resposta["ok"] is True
    assert [linha["cnpj"] for linha in resposta["resultado"]["linhas"]] == [PREVIDENCIA]
    assert resposta["resultado"]["linhas"][0]["o_que_a_leitura_diz"] == "ainda não lido"
    assert banco.handler({"op": "orgaos.sem_publicacao_no_periodo_lido", "uf": "mg"}, None)["ok"] is False
    with pytest.raises(EventoInvalido):
        banco.executar(dono, "orgaos.sem_publicacao_no_periodo_lido", {"agora": AGORA})
    dono.close()


def test_o_contrato_de_outra_fonte_nao_tira_o_orgao_da_lista(con):
    """15/12/2026: a publicacao recebe contrato de outras fontes, sem a data em que a linha entrou na fonte. A lista
    continua falando só da fonte do período lido, e o órgão calado nela continua na lista."""
    ler_o_periodo(con)
    antes = [linha["cnpj"] for linha in listar(con)["linhas"]]
    assert AGUA in antes
    hora = db.agora_iso()
    with db.escrever(con):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, objeto, cancelada, lido_em, atualizado_em) "
                    "VALUES ('fonte_nova', 'C-1', 'contrato', %s, 'CONTRATO DE OUTRA FONTE', 0, %s, %s)", (AGUA, hora, hora))
    depois = listar(con)
    assert [linha["cnpj"] for linha in depois["linhas"]] == antes
    assert next(linha for linha in depois["linhas"] if linha["cnpj"] == AGUA)["ultima_publicacao_em"].startswith("2025-06-01")
