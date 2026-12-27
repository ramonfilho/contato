"""A consulta da situação dá a mesma resposta de antes lendo só as marcas de quem assina (contato/situacao.py, 16/12/2026).

Até 16/12/2026 o pedido de um órgão e um produto abria a publicação de todas as marcas do país e levava 14 segundos na
nuvem. Desde então a função _cortes lê antes a lista das marcas de quem assina pelos órgãos do pedido e põe a lista no
corte dos comandos grandes. Cada teste faz o mesmo pedido duas vezes, com os cortes de antes (cortes_de_antes) e com os
de agora, e exige a mesma resposta. O comando da evidência é o mesmo nas duas, e só o corte muda.

Os órgãos, os termos e o dia do teste (09/12/2026, com o corte de 120 dias em 08/04/2027) são os de
tests/test_situacao.py. O órgão 99 não existe no mapa.
"""
from __future__ import annotations

import pytest

from contato import publicacao, situacao
from tests.test_situacao import (  # noqa: F401 - fixtures
    AGORA,
    CHATBOT,
    CIDADES,
    OBJETO_DO_ROTULO,
    ORGAOS,
    PARES,
    cnpj,
    com_a_lista,
    con,
    gravar_lido,
    pub,
)
from tests.test_situacao_classificacao import classifica
from tests.test_situacao_qualquer_fonte import OUTRA_FONTE, da_outra_fonte, ligar, mudar

VALE = {"vigencia_fim": "2027-12-31"}        # vale por mais de 120 dias depois do dia do teste
VENCEU = {"vigencia_fim": "2026-10-01"}
VENCE_LOGO = {"vigencia_fim": "2027-02-01"}  # acaba 54 dias depois do dia do teste
FORA_DO_MAPA = 99
NOMES = {"ouvidoria": "Ouvidoria", "atendimento": "Atendimento"}


def cortes_de_antes(con, valores: dict, dos_orgaos: str) -> tuple[dict, dict]:
    """Os cortes da evidência como eram até 16/12/2026: o órgão do pedido e o produto dele, sem a lista das marcas. No
    comando que lê os órgãos da página, só o órgão."""
    produto = " AND m.produto = %(produto)s" if "produto" in valores and dos_orgaos != situacao._DA_PAGINA else ""
    return {"filtro_do_orgao": produto + dos_orgaos.format(dono="a"),
            "filtro_da_prefeitura": produto + dos_orgaos.format(dono="prefeitura")}, valores


def gravar_os_casos(con) -> None:
    """Um contrato em cada caso que a consulta trata de um jeito. A Câmara 22 e a prefeitura 21 ficam sem contrato."""
    em_duas_fontes, a_copia = pub(2, 1, **VENCEU), da_outra_fonte(2, 1, **VENCE_LOGO)
    com_copia_sem_cnpj, sem_cnpj = pub(12, 1, **VENCEU), {**da_outra_fonte(12, 9, **VALE), "cnpj_orgao": None}
    rescindido = pub(11, 1, **VALE)
    gravar_lido(con, [
        em_duas_fontes, a_copia, com_copia_sem_cnpj, sem_cnpj, rescindido,
        pub(2, 2),                                                                  # sem data de fim
        pub(1, 1, objeto="Licença de software de ouvidoria e de chatbot", **VENCEU),  # dois produtos num contrato
        pub(1, 2, objeto=OBJETO_DO_ROTULO["pacote"], **VALE),                       # prioridade baixa
        pub(3, 1, **VENCE_LOGO), pub(4, 1, objeto=CHATBOT, **VALE),                 # o fundo e a secretaria de A
        pub(5, 1, **VALE), pub(6, 1, **VALE),                                       # não assinam pela prefeitura
        pub(11, 2, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),
        pub(12, 2, etapa="compra", encerra_em="2026-12-01T18:00:00-03:00"),
        pub(FORA_DO_MAPA, 1, **VALE)])
    ligar(con, a_copia, em_duas_fontes)
    ligar(con, com_copia_sem_cnpj, sem_cnpj)
    mudar(con, rescindido, rescindido=1, rescindido_em="2026-11-01")
    # A leitura do modelo está só na cópia, que não tem CNPJ, e o contrato da Câmara 12 herda a leitura dela.
    herda, lida = da_outra_fonte(12, 3, **VALE), {**pub(12, 3, **VALE), "cnpj_orgao": None}
    fora, sem_leitura = pub(2, 3, **VALE), pub(11, 3, objeto=CHATBOT, **VENCE_LOGO)
    publicacao.gravar(con, [herda, lida, fora, sem_leitura])
    ligar(con, herda, lida)
    classifica(con, lida, "produto_nosso", em_duvida=True)
    classifica(con, fora, "fora")


@pytest.fixture
def igual(con, monkeypatch):
    """igual(funcao, **pedido) responde com os cortes de agora e com os de antes, exige a mesma resposta e a devolve."""
    gravar_os_casos(con)

    def conferir(funcao, **pedido) -> dict:
        de_agora = funcao(con, agora=AGORA, pares=PARES, **pedido)
        with monkeypatch.context() as troca:
            troca.setattr(situacao, "_cortes", cortes_de_antes)
            de_antes = funcao(con, agora=AGORA, pares=PARES, **pedido)
        assert de_agora == de_antes, pedido
        return de_agora
    return conferir


def test_os_casos_que_mudam_a_conta_estao_na_resposta_e_ela_e_a_de_antes(igual):
    def linha(orgao: int, produto: str = "ouvidoria") -> dict:
        (unica,) = igual(situacao.consultar, cnpj=cnpj(orgao), produto=produto)["linhas"]
        return unica

    # O contrato com cópia em outra fonte conta uma vez, com a maior data de fim, e o sem data de fim vale.
    camara = linha(2)
    assert (camara["situacao"], camara["evidencias"]) == ("tem", 2)
    sem_fim, em_duas_fontes = camara["evidencia"]
    assert sem_fim["vigencia_fim"] is None and sem_fim["fim_da_vigencia_conferido"] is None
    assert (em_duas_fontes["fonte"], em_duas_fontes["copias_em_outra_fonte"],
            em_duas_fontes["fim_da_vigencia_conferido"]) == (OUTRA_FONTE, 1, "2027-02-01")
    # A cópia sem CNPJ não entra na lista das marcas da Câmara, e continua emprestando a data de fim e a leitura.
    vencido_na_fonte, compra_que_fechou = linha(12)["evidencia"]
    assert (vencido_na_fonte["vigencia_fim"], vencido_na_fonte["fim_da_vigencia_conferido"]) == ("2026-10-01", "2027-12-31")
    assert (compra_que_fechou["etapa"], compra_que_fechou["situacao"]) == ("compra", None)
    (herdada,) = linha(12)["contrato_em_duvida"]
    assert (herdada["fonte"], herdada["classificacao_herdada_de_copia"]) == (OUTRA_FONTE, True)
    # O órgão do mapa sem contrato nenhum tem a linha vazia, e o órgão fora do mapa não tem linha.
    sem_contrato = linha(22)
    assert (sem_contrato["situacao"], sem_contrato["evidencias"], sem_contrato["evidencia"]) == ("nao_lido_ainda", 0, [])
    assert igual(situacao.consultar, cnpj=cnpj(FORA_DO_MAPA), produto="ouvidoria")["linhas"] == []
    # O fundo e a secretaria continuam contando para a prefeitura, e a autarquia e a associação continuam de fora.
    assert {item["cnpj_de_quem_assinou"] for item in linha(1)["evidencia"]} == {cnpj(1), cnpj(3)}
    assert {item["cnpj_de_quem_assinou"] for item in linha(1, "atendimento")["evidencia"]} == {cnpj(1), cnpj(4)}
    assert linha(1)["contratos_de_prioridade_baixa"] == 1 and linha(11, "atendimento")["contratos_ainda_nao_lidos"] == 1


def test_a_consulta_da_a_resposta_de_antes_em_todo_orgao_cidade_filtro_e_pagina(igual):
    orgaos = [numero for numero, *_ in ORGAOS] + [FORA_DO_MAPA]
    de_quem = ([{"cnpj": cnpj(numero)} for numero in orgaos] + [{"ibge": ibge} for ibge, *_ in CIDADES]
               + [{"cnpj": cnpj(2), "ibge": "3100001"}, {"cnpj": cnpj(2), "ibge": "3100002"}, {"ibge": "9999999"}, {}])
    filtros = ([{}, {"uf": "MG"}, {"tipo_de_orgao": "camara"}, {"prioridade_baixa": True}, {"prioridade_baixa": False},
                {"limite": 1}, {"depois_de": [cnpj(2), "ouvidoria"]}]
               + [{"situacao": nome} for nome in situacao.SITUACOES])
    com_linha = 0
    for orgao in de_quem:
        for produto in ({}, {"produto": "ouvidoria"}, {"produto": "atendimento"}):
            for filtro in filtros:
                com_linha += bool(igual(situacao.consultar, **orgao, **produto, **filtro)["linhas"])
    assert com_linha > 150  # a comparação não passa por comparar listas vazias


def test_a_lista_dos_orgaos_com_potencial_e_a_de_antes_em_toda_pagina(igual):
    for limite in (1, 2, 1000):
        depois, vistos = None, []
        while True:
            pagina = igual(situacao.orgaos_com_potencial, depois_de=depois, limite=limite, nomes=NOMES)
            vistos += [int(orgao["cnpj_do_orgao"]) for orgao in pagina["orgaos"]]
            depois = pagina["proxima"]
            if depois is None:
                break
        assert vistos == [1, 11, 21, 22]  # as Câmaras 2 e 12 têm o único produto vendido a elas
    igual(situacao.orgaos_com_potencial, so_com_contrato_ou_compra=True, nomes=NOMES)


def test_o_pedido_que_diz_o_orgao_so_abre_as_marcas_de_quem_assina_por_ele(con, monkeypatch):
    """A trava do custo: todo comando grande de um pedido com órgão leva a lista das marcas, e a lista só tem as de quem
    assina por ele, dos produtos do pedido. Sem a lista, o banco volta a abrir a publicação de todas as marcas do país."""
    gravar_os_casos(con)
    executar, listas = con.execute, []

    def espia(comando, valores=None, **extra):
        if "evidencia_de_cada_linha" in comando:
            assert comando.count("m.chave_origem = ANY(%(marcas)s)") == (2 if "marcas" in valores else 0)
            listas.append(valores.get("marcas"))
        return executar(comando, valores, **extra)

    def marcas_lidas(funcao, **pedido) -> list:
        listas.clear()
        funcao(con, agora=AGORA, pares=PARES, **pedido)
        return list(listas)

    def chaves(*contratos: dict) -> list[str]:
        return sorted(contrato["chave_origem"] for contrato in contratos)

    monkeypatch.setattr(con, "execute", espia)
    da_camara = chaves(pub(2, 1), pub(2, 2), pub(2, 3), da_outra_fonte(2, 1))
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(2), produto="ouvidoria") == [da_camara, da_camara]
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(2), produto="atendimento") == [[]]  # não é vendido a Câmaras
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(22)) == [[]]                        # o órgão sem contrato
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(FORA_DO_MAPA)) == [[]]
    da_prefeitura = chaves(pub(1, 1), pub(1, 2), pub(3, 1), pub(4, 1))  # sem a autarquia 5 e a associação 6
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(1)) == [da_prefeitura, da_prefeitura]
    assert marcas_lidas(situacao.consultar, cnpj=cnpj(1), produto="atendimento") == [chaves(pub(1, 1), pub(4, 1))] * 2
    assert marcas_lidas(situacao.orgaos_com_potencial, depois_de=cnpj(1), limite=1, nomes=NOMES) == [da_camara]
    # O pedido do mapa inteiro não tem órgão para cortar, e a evidência da página dele já leva a lista.
    (do_mapa, da_pagina) = marcas_lidas(situacao.consultar, uf="MG", tipo_de_orgao="camara", limite=1)
    assert do_mapa is None and da_pagina == da_camara
