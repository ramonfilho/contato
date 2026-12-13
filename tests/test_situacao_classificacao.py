"""A situação do órgão lendo a classificação do contrato (tabela classificacao_do_contrato_potencial, 12/12/2026).

Cada teste grava um contrato marcado pelo termo, grava a classificação dele pela mesma função que a nuvem usa
(contato/classificacao_do_contrato.py) e confere o que a consulta da situação faz com o contrato. As regras:
1- em dúvida, o contrato passa pelos filtros de data de qualquer contrato e leva a dúvida junto: o que venceu conta
   como contrato vencido, o que acaba em até 120 dias conta como vence, e o que vale por mais tempo entra só como
   dúvida, sem contar como "tem", e o órgão continua na lista alvo (decisão 973 e a frase do Ramon de 13/12/2026).
2- modulo e servico_de_pessoas, sem dúvida, deixam o órgão no alvo com o critério de prioridade baixa (898 e 965).
3- fora, sem dúvida, tira o contrato da linha (931 e 976).
4- produto_nosso, sem dúvida, e o contrato sem classificação seguem o rótulo do termo, como antes da tabela.
O banco, os órgãos e o dia do teste (09/12/2026) são os de tests/test_situacao.py.
"""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato, publicacao, situacao
from tests.test_situacao import (AGORA, OBJETO_DO_ROTULO, PARES, cnpj, com_a_lista, con,  # noqa: F401 - fixtures
                                 consultar, ler_o_periodo, pub)

VALE = {"vigencia_fim": "2027-12-31"}       # o contrato vale por mais de 120 dias: sozinho, daria "tem"
VENCEU = {"vigencia_fim": "2026-10-01"}     # o contrato acabou antes do dia do teste
VENCE_LOGO = {"vigencia_fim": "2027-02-01"}  # o contrato acaba 54 dias depois do dia do teste: sozinho, daria "vence"
COMPRA_ABERTA = {"etapa": "compra", "encerra_em": "2026-12-20T18:00:00-03:00"}


def classifica(con, contrato: dict, resposta: str, em_duvida: bool = False, termo: str | None = None) -> None:
    """Grava a classificação do contrato na ouvidoria, pelo termo que marca o contrato quando o termo não vem."""
    if termo is None:
        termo = con.execute(
            "SELECT termo FROM contrato_potencial WHERE fonte = %s AND chave_origem = %s AND produto = 'ouvidoria'",
            (contrato["fonte"], contrato["chave_origem"])).fetchone()["termo"]
    gravado = classificacao_do_contrato.gravar(con, [{
        "fonte": contrato["fonte"], "chave_origem": contrato["chave_origem"], "produto": "ouvidoria", "termo": termo,
        "classificacao": resposta, "em_duvida": em_duvida, "classificada_por": "agente-teste"}], agora=AGORA)
    assert gravado == {"gravadas": 1, "sem_publicacao": 0}


def linha(con, orgao: int, **filtros) -> dict:
    """A linha da ouvidoria do órgão. Os órgãos usados aqui são Câmaras, que só têm o par da ouvidoria."""
    linhas = consultar(con, cnpj=cnpj(orgao), **filtros)["linhas"]
    assert len(linhas) == 1
    return linhas[0]


def contas(da_linha: dict) -> tuple[int, int, int]:
    return (da_linha["evidencias"], da_linha["contratos_de_prioridade_baixa"], da_linha["contratos_em_duvida"])


def test_o_contrato_sem_classificacao_vale_como_antes(con):
    publicacao.gravar(con, [pub(2, 1, **VALE)])
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 0)
    assert da_camara["contrato_em_duvida"] == []
    evidencia = da_camara["evidencia"][0]
    assert evidencia["classificacao_do_contrato"] is None and evidencia["classificacao_em_duvida"] is None


@pytest.mark.parametrize("palpite", classificacao_do_contrato.CLASSIFICACOES)
def test_o_contrato_em_duvida_nao_define_a_situacao_e_o_orgao_continua_na_lista(con, palpite):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    classifica(con, contrato, palpite, em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.SEM_EVIDENCIA and contas(da_camara) == (0, 0, 1)
    assert da_camara["evidencia"] == [] and da_camara["criterio_de_prioridade_baixa"] == []
    em_duvida = da_camara["contrato_em_duvida"][0]
    assert (em_duvida["chave_origem"], em_duvida["classificacao_do_contrato"], em_duvida["classificacao_em_duvida"],
            em_duvida["situacao_do_contrato"]) == (contrato["chave_origem"], palpite, True, situacao.TEM)


@pytest.mark.parametrize("palpite", classificacao_do_contrato.CLASSIFICACOES)
def test_o_contrato_em_duvida_que_ja_venceu_conta_como_contrato_vencido_e_leva_a_duvida(con, palpite):
    contrato = pub(2, 1, **VENCEU)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    classifica(con, contrato, palpite, em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert da_camara["evidencia"] == [] and da_camara["so_compra_que_ja_fechou"] is False
    em_duvida = da_camara["contrato_em_duvida"][0]
    assert (em_duvida["chave_origem"], em_duvida["classificacao_do_contrato"], em_duvida["classificacao_em_duvida"],
            em_duvida["situacao_do_contrato"]) == (contrato["chave_origem"], palpite, True, situacao.CONTRATO_VENCIDO)
    assert linha(con, 2, situacao=situacao.CONTRATO_VENCIDO)["contratos_em_duvida"] == 1   # o filtro que já existia
    assert consultar(con, cnpj=cnpj(2), situacao=situacao.SEM_EVIDENCIA)["linhas"] == []


def test_o_contrato_em_duvida_que_acaba_em_ate_120_dias_conta_como_vence(con):
    contrato = pub(2, 1, **VENCE_LOGO)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    classifica(con, contrato, "produto_nosso", em_duvida=True)
    da_camara = linha(con, 2, situacao=situacao.VENCE)
    assert da_camara["situacao"] == situacao.VENCE and contas(da_camara) == (0, 0, 1)
    em_duvida = da_camara["contrato_em_duvida"][0]
    assert (em_duvida["classificacao_em_duvida"], em_duvida["situacao_do_contrato"]) == (True, situacao.VENCE)


def test_o_contrato_em_duvida_cancelado_conta_como_contrato_vencido(con):
    contrato = pub(2, 1, cancelada=1, **VALE)
    publicacao.gravar(con, [contrato])
    classifica(con, contrato, "produto_nosso", em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert da_camara["contrato_em_duvida"][0]["situacao_do_contrato"] == situacao.CONTRATO_VENCIDO


def test_o_empenho_em_duvida_passa_pelos_mesmos_filtros(con):
    vencido, valendo = pub(2, 1, tipo="Empenho", **VENCEU), pub(12, 1, tipo="Empenho", **VALE)
    publicacao.gravar(con, [vencido, valendo])
    ler_o_periodo(con)
    classifica(con, vencido, "produto_nosso", em_duvida=True)
    classifica(con, valendo, "produto_nosso", em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert da_camara["contrato_em_duvida"][0]["tipo_do_documento"] == "Empenho"
    da_outra = linha(con, 12)                       # o que vale por mais de 120 dias entra só como dúvida
    assert da_outra["situacao"] == situacao.SEM_EVIDENCIA and contas(da_outra) == (0, 0, 1)


def test_a_duvida_vale_igual_no_contrato_de_rotulo_de_termo_que_ja_venceu(con):
    contrato = pub(2, 1, objeto=OBJETO_DO_ROTULO["pacote"], **VENCEU)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    sem_leitura = linha(con, 2)                     # sem a dúvida, o contrato de pacote que venceu sai da conta
    assert sem_leitura["situacao"] == situacao.SEM_EVIDENCIA and contas(sem_leitura) == (0, 0, 0)
    classifica(con, contrato, "modulo", em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert da_camara["criterio_de_prioridade_baixa"] == []


def test_a_linha_escolhe_entre_o_contrato_em_duvida_e_os_outros_pela_mesma_ordem(con):
    """Ao lado da dúvida vencida: o contrato específico dá tem, a dúvida que vence dá vence, e a compra aberta dá
    comprando agora."""
    vencidos = [pub(orgao, 1, **VENCEU) for orgao in (2, 12, 22)]
    especifico, vence_logo, compra = pub(2, 2, **VALE), pub(12, 2, **VENCE_LOGO), pub(22, 2, **COMPRA_ABERTA)
    publicacao.gravar(con, [*vencidos, especifico, vence_logo, compra])
    for em_duvida in (*vencidos, vence_logo):
        classifica(con, em_duvida, "produto_nosso", em_duvida=True)
    com_especifico, com_duvida_que_vence, com_compra = linha(con, 2), linha(con, 12), linha(con, 22)
    assert com_especifico["situacao"] == situacao.TEM and contas(com_especifico) == (1, 0, 1)
    assert com_duvida_que_vence["situacao"] == situacao.VENCE and contas(com_duvida_que_vence) == (0, 0, 2)
    assert [item["situacao_do_contrato"] for item in com_duvida_que_vence["contrato_em_duvida"]] == [
        situacao.VENCE, situacao.CONTRATO_VENCIDO]
    assert com_compra["situacao"] == situacao.COMPRANDO_AGORA and contas(com_compra) == (1, 0, 1)


def test_a_duvida_no_contrato_de_rotulo_de_termo_nao_vira_criterio_de_prioridade_baixa(con):
    contrato = pub(2, 1, objeto=OBJETO_DO_ROTULO["pacote"], **VALE)
    publicacao.gravar(con, [contrato])
    assert contas(linha(con, 2)) == (0, 1, 0)       # antes da leitura, o rótulo do termo gera o critério
    classifica(con, contrato, "modulo", em_duvida=True)
    assert contas(linha(con, 2)) == (0, 0, 1)
    assert consultar(con, cnpj=cnpj(2), prioridade_baixa=True)["linhas"] == []


def test_a_classificacao_final_troca_a_duvida(con):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    classifica(con, contrato, "fora", em_duvida=True)
    assert linha(con, 2)["situacao"] == situacao.NAO_LIDO_AINDA
    classifica(con, contrato, "produto_nosso")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 0)
    evidencia = da_camara["evidencia"][0]
    assert (evidencia["classificacao_do_contrato"], evidencia["classificacao_em_duvida"]) == ("produto_nosso", False)


def test_o_contrato_especifico_define_a_situacao_ao_lado_do_contrato_em_duvida(con):
    em_duvida, especifico = pub(2, 1, **VALE), pub(2, 2, **VALE)
    publicacao.gravar(con, [em_duvida, especifico])
    classifica(con, em_duvida, "modulo", em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 1)
    assert da_camara["evidencia"][0]["chave_origem"] == especifico["chave_origem"]
    assert da_camara["contrato_em_duvida"][0]["chave_origem"] == em_duvida["chave_origem"]


@pytest.mark.parametrize("resposta", situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA)
def test_modulo_e_servico_de_pessoas_lidos_deixam_o_orgao_no_alvo_com_o_criterio(con, resposta):
    contrato = pub(2, 1, **VALE)                    # o termo é específico: sem a leitura, a linha seria "tem"
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    classifica(con, contrato, resposta)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.SEM_EVIDENCIA and contas(da_camara) == (0, 1, 0)
    criterio = da_camara["criterio_de_prioridade_baixa"][0]
    assert (criterio["rotulo"], criterio["origem_do_rotulo"], criterio["situacao_do_contrato"],
            criterio["classificacao_do_contrato"], criterio["classificacao_em_duvida"]) == (
        resposta, situacao.ORIGEM_NA_CLASSIFICACAO, situacao.TEM, resposta, False)
    assert linha(con, 2, prioridade_baixa=True)["produto"] == "ouvidoria"
    assert consultar(con, cnpj=cnpj(2), prioridade_baixa=False)["linhas"] == []


@pytest.mark.parametrize("resposta", situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA)
def test_modulo_e_servico_de_pessoas_vencidos_saem_da_conta(con, resposta):
    contrato = pub(2, 1, **VENCEU)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    classifica(con, contrato, resposta)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.SEM_EVIDENCIA and contas(da_camara) == (0, 0, 0)


def test_a_leitura_passa_na_frente_do_rotulo_do_termo(con):
    contrato = pub(2, 1, objeto=OBJETO_DO_ROTULO["pacote"], **VALE)
    publicacao.gravar(con, [contrato])
    sem_leitura = linha(con, 2)["criterio_de_prioridade_baixa"][0]
    assert (sem_leitura["rotulo"], sem_leitura["origem_do_rotulo"]) == ("pacote", situacao.ORIGEM_NO_TERMO)
    classifica(con, contrato, "servico_de_pessoas")
    com_leitura = linha(con, 2)["criterio_de_prioridade_baixa"][0]
    assert (com_leitura["rotulo"], com_leitura["origem_do_rotulo"]) == (
        "servico_de_pessoas", situacao.ORIGEM_NA_CLASSIFICACAO)


def test_produto_nosso_sem_duvida_segue_o_rotulo_do_termo(con):
    especifico, de_pacote = pub(2, 1, **VALE), pub(12, 1, objeto=OBJETO_DO_ROTULO["pacote"], **VALE)
    publicacao.gravar(con, [especifico, de_pacote])
    classifica(con, especifico, "produto_nosso")
    classifica(con, de_pacote, "produto_nosso")
    assert linha(con, 2)["situacao"] == situacao.TEM
    da_outra = linha(con, 12)
    assert da_outra["situacao"] == situacao.NAO_LIDO_AINDA and contas(da_outra) == (0, 1, 0)
    criterio = da_outra["criterio_de_prioridade_baixa"][0]
    assert (criterio["rotulo"], criterio["origem_do_rotulo"], criterio["classificacao_do_contrato"]) == (
        "pacote", situacao.ORIGEM_NO_TERMO, "produto_nosso")


def test_fora_sem_duvida_tira_o_contrato_da_linha(con):
    fora, outro_fora, especifico = pub(2, 1, **VALE), pub(12, 1, **VALE), pub(12, 2, **VALE)
    publicacao.gravar(con, [fora, outro_fora, especifico])
    ler_o_periodo(con)
    classifica(con, fora, "fora")
    classifica(con, outro_fora, "fora")
    so_o_fora = linha(con, 2)
    assert so_o_fora["situacao"] == situacao.SEM_EVIDENCIA and contas(so_o_fora) == (0, 0, 0)
    assert so_o_fora["evidencia"] == [] and so_o_fora["so_compra_que_ja_fechou"] is False
    com_outro_contrato = linha(con, 12)
    assert com_outro_contrato["situacao"] == situacao.TEM and contas(com_outro_contrato) == (1, 0, 0)
    assert com_outro_contrato["evidencia"][0]["chave_origem"] == especifico["chave_origem"]


def test_a_classificacao_lida_por_outro_termo_nao_entra(con):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    classifica(con, contrato, "fora", termo="termo que nao marca o contrato")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 0)
    assert da_camara["evidencia"][0]["classificacao_do_contrato"] is None


@pytest.mark.parametrize("resposta, em_duvida", [("fora", False), ("modulo", False), ("produto_nosso", True)])
def test_a_compra_aberta_vale_como_comprando_agora_com_qualquer_classificacao(con, resposta, em_duvida):
    compra = pub(22, 1, **COMPRA_ABERTA)
    publicacao.gravar(con, [compra])
    classifica(con, compra, resposta, em_duvida=em_duvida)
    da_camara = linha(con, 22)
    assert da_camara["situacao"] == situacao.COMPRANDO_AGORA and contas(da_camara) == (1, 0, 0)
    evidencia = da_camara["evidencia"][0]
    assert (evidencia["classificacao_do_contrato"], evidencia["classificacao_em_duvida"]) == (resposta, em_duvida)


def test_a_contagem_soma_os_orgaos_com_contrato_em_duvida(con):
    em_duvida, modulo, fora = pub(2, 1, **VALE), pub(12, 1, **VALE), pub(22, 1, **VALE)
    publicacao.gravar(con, [em_duvida, modulo, fora])
    ler_o_periodo(con)
    classifica(con, em_duvida, "produto_nosso", em_duvida=True)
    classifica(con, modulo, "modulo")
    classifica(con, fora, "fora")
    contagem = situacao.contar(con, agora=AGORA, pares=PARES)
    das_camaras = next(item for item in contagem["por_produto_e_tipo_de_orgao"]
                       if (item["produto"], item["tipo_de_orgao"]) == ("ouvidoria", "camara"))
    assert das_camaras["orgaos"] == 3 and das_camaras["por_situacao"][situacao.SEM_EVIDENCIA] == 3
    assert das_camaras["com_criterio_de_prioridade_baixa"] == 1 and das_camaras["com_contrato_em_duvida"] == 1


def test_a_contagem_poe_o_contrato_em_duvida_vencido_em_contrato_vencido(con):
    vencido, valendo = pub(2, 1, **VENCEU), pub(12, 1, **VALE)
    publicacao.gravar(con, [vencido, valendo])
    ler_o_periodo(con)
    classifica(con, vencido, "produto_nosso", em_duvida=True)
    classifica(con, valendo, "produto_nosso", em_duvida=True)
    contagem = situacao.contar(con, agora=AGORA, pares=PARES)
    das_camaras = next(item for item in contagem["por_produto_e_tipo_de_orgao"]
                       if (item["produto"], item["tipo_de_orgao"]) == ("ouvidoria", "camara"))
    assert das_camaras["por_situacao"][situacao.CONTRATO_VENCIDO] == 1
    assert das_camaras["por_situacao"][situacao.SEM_EVIDENCIA] == 2 and das_camaras["com_contrato_em_duvida"] == 2
