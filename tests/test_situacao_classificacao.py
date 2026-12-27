"""A situação do órgão lendo a classificação do contrato (tabela classificacao_do_contrato_potencial, 12/12/2026).

Cada teste grava um contrato achado pelo termo, grava ou deixa de gravar a classificação dele pela mesma função que
a nuvem usa (contato/classificacao_do_contrato.py) e confere o que a consulta da situação faz com o contrato. As regras:
1- em dúvida, o contrato passa pelos filtros de data de qualquer contrato e leva a dúvida junto: o que venceu conta
   como contrato vencido, o que acaba em até 120 dias conta como vence, e o que vale por mais tempo entra só como
   dúvida, sem contar como "tem", e o órgão continua na lista alvo (decisão 973 e a frase do Ramon de 13/12/2026).
   A dúvida tem duas origens: a leitura que ficou em dúvida e o contrato que ainda não foi lido, que é o par sem linha
   na tabela (decisões 986 e 987, de 13/12/2026: o termo é só a rede, e nenhum termo decide sozinho).
2- modulo e servico_de_pessoas, sem dúvida, deixam o órgão no alvo com o critério de prioridade baixa (898 e 965).
3- fora, sem dúvida, tira o contrato da linha (931 e 976).
4- produto_nosso, sem dúvida, conta e segue o rótulo do termo.
O banco, os órgãos e o dia do teste (09/12/2026) são os de tests/test_situacao.py.
"""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato, publicacao, situacao
from tests.test_situacao import (  # noqa: F401 - fixtures
    AGORA,
    OBJETO_DO_ROTULO,
    PARES,
    cnpj,
    com_a_lista,
    con,
    consultar,
    ler_o_periodo,
    pub,
)

VALE = {"vigencia_fim": "2027-12-31"}       # o contrato vale por mais de 120 dias: sozinho, daria "tem"
VENCEU = {"vigencia_fim": "2026-10-01"}     # o contrato acabou antes do dia do teste
VENCE_LOGO = {"vigencia_fim": "2027-02-01"}  # o contrato acaba 54 dias depois do dia do teste: sozinho, daria "vence"
COMPRA_ABERTA = {"etapa": "compra", "encerra_em": "2026-12-20T18:00:00-03:00"}


def classifica(con, contrato: dict, resposta: str, em_duvida: bool = False, termo: str | None = None) -> None:
    """Grava a classificação do contrato na ouvidoria, pelo termo que achou o contrato quando o termo não vem."""
    if termo is None:
        termo = con.execute(
            "SELECT termo FROM contrato_potencial WHERE fonte = %s AND chave_origem = %s AND produto = 'ouvidoria'",
            (contrato["fonte"], contrato["chave_origem"])).fetchone()["termo"]
    gravado = classificacao_do_contrato.gravar(con, [{
        "fonte": contrato["fonte"], "chave_origem": contrato["chave_origem"], "produto": "ouvidoria", "termo": termo,
        "classificacao": resposta, "em_duvida": em_duvida, "classificada_por": "agente-teste",
        "versao_do_criterio": "2026-12-13", "origem": "teste"}], agora=AGORA)
    assert gravado == {"gravadas": 1, "sem_publicacao": 0}


def linha(con, orgao: int, **filtros) -> dict:
    """A linha da ouvidoria do órgão. Os órgãos usados aqui são Câmaras, que só têm o par da ouvidoria."""
    linhas = consultar(con, cnpj=cnpj(orgao), **filtros)["linhas"]
    assert len(linhas) == 1
    return linhas[0]


def contas(da_linha: dict) -> tuple[int, int, int]:
    return (da_linha["evidencias"], da_linha["contratos_de_prioridade_baixa"], da_linha["contratos_em_duvida"])


def nao_lido(da_linha: dict, posicao: int = 0) -> tuple:
    """O que a linha diz do contrato em dúvida da posição: a origem, a situação do contrato e a classificação."""
    item = da_linha["contrato_em_duvida"][posicao]
    return (item["origem_da_duvida"], item["situacao_do_contrato"], item["classificacao_do_contrato"],
            item["classificacao_em_duvida"])


# ---------------------------------------------------------------------------------------------------------
# O contrato ainda não lido: o par sem linha na tabela da classificação vale como dúvida (13/12/2026)


def test_o_contrato_ainda_nao_lido_que_vale_por_mais_de_120_dias_entra_so_como_duvida(con):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    ler_o_periodo(con)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.SEM_EVIDENCIA and contas(da_camara) == (0, 0, 1)
    assert da_camara["contratos_ainda_nao_lidos"] == 1 and da_camara["evidencia"] == []
    assert da_camara["criterio_de_prioridade_baixa"] == [] and da_camara["so_compra_que_ja_fechou"] is False
    assert da_camara["contrato_em_duvida"][0]["chave_origem"] == contrato["chave_origem"]
    assert nao_lido(da_camara) == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.TEM, None, None)
    assert consultar(con, cnpj=cnpj(2), situacao=situacao.TEM)["linhas"] == []   # o termo sozinho não dá "tem"
    assert linha(con, 2, situacao=situacao.SEM_EVIDENCIA)["contratos_em_duvida"] == 1


def test_o_contrato_ainda_nao_lido_que_ja_venceu_conta_como_contrato_vencido(con):
    publicacao.gravar(con, [pub(2, 1, **VENCEU)])
    ler_o_periodo(con)
    da_camara = linha(con, 2, situacao=situacao.CONTRATO_VENCIDO)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert da_camara["contratos_ainda_nao_lidos"] == 1 and da_camara["so_compra_que_ja_fechou"] is False
    assert nao_lido(da_camara) == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.CONTRATO_VENCIDO, None, None)
    assert consultar(con, cnpj=cnpj(2), situacao=situacao.SEM_EVIDENCIA)["linhas"] == []


def test_o_contrato_ainda_nao_lido_que_acaba_em_ate_120_dias_conta_como_vence(con):
    publicacao.gravar(con, [pub(2, 1, **VENCE_LOGO)])
    ler_o_periodo(con)
    da_camara = linha(con, 2, situacao=situacao.VENCE)
    assert da_camara["situacao"] == situacao.VENCE and contas(da_camara) == (0, 0, 1)
    assert da_camara["contratos_ainda_nao_lidos"] == 1
    assert nao_lido(da_camara) == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.VENCE, None, None)


def test_o_contrato_ainda_nao_lido_cancelado_conta_como_contrato_vencido(con):
    publicacao.gravar(con, [pub(2, 1, cancelada=1, **VALE)])
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_camara) == (0, 0, 1)
    assert nao_lido(da_camara)[:2] == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.CONTRATO_VENCIDO)


def test_o_orgao_com_um_contrato_lido_como_licenca_e_outro_ainda_nao_lido_tem_o_produto(con):
    licenca, sem_leitura = pub(2, 1, **VALE), pub(2, 2, **VALE)
    publicacao.gravar(con, [licenca, sem_leitura])
    classifica(con, licenca, "produto_nosso")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 1)
    assert da_camara["contratos_ainda_nao_lidos"] == 1
    assert da_camara["evidencia"][0]["chave_origem"] == licenca["chave_origem"]
    assert da_camara["contrato_em_duvida"][0]["chave_origem"] == sem_leitura["chave_origem"]
    assert nao_lido(da_camara) == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.TEM, None, None)


def test_a_compra_em_andamento_conta_sem_leitura_e_fica_na_frente_do_contrato_ainda_nao_lido(con):
    so_a_compra, compra, contrato = pub(22, 1, **COMPRA_ABERTA), pub(12, 1, **COMPRA_ABERTA), pub(12, 2, **VALE)
    publicacao.gravar(con, [so_a_compra, compra, contrato])
    da_camara = linha(con, 22)
    assert da_camara["situacao"] == situacao.COMPRANDO_AGORA and contas(da_camara) == (1, 0, 0)
    assert da_camara["contratos_ainda_nao_lidos"] == 0 and da_camara["contrato_em_duvida"] == []
    evidencia = da_camara["evidencia"][0]
    assert (evidencia["situacao"], evidencia["classificacao_do_contrato"]) == (situacao.COMPRANDO_AGORA, None)
    com_contrato = linha(con, 12)                   # o contrato que vale e ninguém leu não tira a compra aberta da linha
    assert com_contrato["situacao"] == situacao.COMPRANDO_AGORA and contas(com_contrato) == (1, 0, 1)
    assert com_contrato["contratos_ainda_nao_lidos"] == 1


@pytest.mark.parametrize("rotulo", situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA)
def test_o_contrato_ainda_nao_lido_e_duvida_com_qualquer_rotulo_do_termo(con, rotulo):
    objeto = OBJETO_DO_ROTULO[rotulo]
    valendo, vencido = pub(2, 1, objeto=objeto, **VALE), pub(12, 1, objeto=objeto, **VENCEU)
    publicacao.gravar(con, [valendo, vencido])
    ler_o_periodo(con)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.SEM_EVIDENCIA and contas(da_camara) == (0, 0, 1)
    assert da_camara["criterio_de_prioridade_baixa"] == []
    assert consultar(con, cnpj=cnpj(2), prioridade_baixa=True)["linhas"] == []
    da_outra = linha(con, 12)
    assert da_outra["situacao"] == situacao.CONTRATO_VENCIDO and contas(da_outra) == (0, 0, 1)


def test_a_origem_separa_a_leitura_em_duvida_do_contrato_ainda_nao_lido(con):
    lido_com_duvida, sem_leitura = pub(2, 1, **VALE), pub(2, 2, **VENCE_LOGO)
    publicacao.gravar(con, [lido_com_duvida, sem_leitura])
    classifica(con, lido_com_duvida, "modulo", em_duvida=True)
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.VENCE and contas(da_camara) == (0, 0, 2)
    assert da_camara["contratos_ainda_nao_lidos"] == 1
    por_chave = {item["chave_origem"]: (item["origem_da_duvida"], item["classificacao_do_contrato"])
                 for item in da_camara["contrato_em_duvida"]}
    assert por_chave == {lido_com_duvida["chave_origem"]: (situacao.ORIGEM_DA_DUVIDA_NA_LEITURA, "modulo"),
                         sem_leitura["chave_origem"]: (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, None)}
    assert situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA != situacao.NAO_LIDO_AINDA   # um fala do objeto, o outro do período


def test_a_leitura_tira_o_contrato_da_conta_dos_ainda_nao_lidos(con):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    assert linha(con, 2)["contratos_ainda_nao_lidos"] == 1
    classifica(con, contrato, "produto_nosso")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 0)
    assert da_camara["contratos_ainda_nao_lidos"] == 0


# ---------------------------------------------------------------------------------------------------------
# A leitura que ficou em dúvida e as respostas sem dúvida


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
    assert em_duvida["origem_da_duvida"] == situacao.ORIGEM_DA_DUVIDA_NA_LEITURA
    assert da_camara["contratos_ainda_nao_lidos"] == 0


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
    classifica(con, contrato, "produto_nosso")
    sem_duvida = linha(con, 2)                      # lido sem dúvida, o contrato de pacote que venceu sai da conta
    assert sem_duvida["situacao"] == situacao.SEM_EVIDENCIA and contas(sem_duvida) == (0, 0, 0)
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
    classifica(con, especifico, "produto_nosso")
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
    classifica(con, contrato, "produto_nosso")
    assert contas(linha(con, 2)) == (0, 1, 0)       # lido sem dúvida, o rótulo do termo gera o critério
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
    classifica(con, especifico, "produto_nosso")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.TEM and contas(da_camara) == (1, 0, 1)
    assert da_camara["evidencia"][0]["chave_origem"] == especifico["chave_origem"]
    assert da_camara["contrato_em_duvida"][0]["chave_origem"] == em_duvida["chave_origem"]


@pytest.mark.parametrize("resposta", situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA)
def test_modulo_e_servico_de_pessoas_lidos_deixam_o_orgao_no_alvo_com_o_criterio(con, resposta):
    contrato = pub(2, 1, **VALE)                    # o termo é específico: lido como produto nosso, daria "tem"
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
    classifica(con, contrato, "produto_nosso")
    pelo_termo = linha(con, 2)["criterio_de_prioridade_baixa"][0]
    assert (pelo_termo["rotulo"], pelo_termo["origem_do_rotulo"]) == ("pacote", situacao.ORIGEM_NO_TERMO)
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
    classifica(con, especifico, "produto_nosso")
    so_o_fora = linha(con, 2)
    assert so_o_fora["situacao"] == situacao.SEM_EVIDENCIA and contas(so_o_fora) == (0, 0, 0)
    assert so_o_fora["evidencia"] == [] and so_o_fora["so_compra_que_ja_fechou"] is False
    com_outro_contrato = linha(con, 12)
    assert com_outro_contrato["situacao"] == situacao.TEM and contas(com_outro_contrato) == (1, 0, 0)
    assert com_outro_contrato["evidencia"][0]["chave_origem"] == especifico["chave_origem"]


def test_a_classificacao_lida_por_outro_termo_nao_entra_e_o_contrato_vale_como_ainda_nao_lido(con):
    contrato = pub(2, 1, **VALE)
    publicacao.gravar(con, [contrato])
    classifica(con, contrato, "fora", termo="termo que nao achou o contrato")
    da_camara = linha(con, 2)
    assert da_camara["situacao"] == situacao.NAO_LIDO_AINDA and contas(da_camara) == (0, 0, 1)
    assert nao_lido(da_camara) == (situacao.ORIGEM_DA_DUVIDA_SEM_LEITURA, situacao.TEM, None, None)


# Desde 13/12/2026 a leitura vale também na compra em andamento (os testes ficam no fim do arquivo). A compra lida sem
# dúvida como produto nosso segue valendo como comprando agora.
def test_a_compra_aberta_lida_sem_duvida_como_produto_nosso_vale_como_comprando_agora(con):
    compra = pub(22, 1, **COMPRA_ABERTA)
    publicacao.gravar(con, [compra])
    classifica(con, compra, "produto_nosso")
    da_camara = linha(con, 22)
    assert da_camara["situacao"] == situacao.COMPRANDO_AGORA and contas(da_camara) == (1, 0, 0)
    evidencia = da_camara["evidencia"][0]
    assert (evidencia["classificacao_do_contrato"], evidencia["classificacao_em_duvida"]) == ("produto_nosso", False)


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
    assert das_camaras["com_contrato_ainda_nao_lido"] == 0


def test_a_contagem_soma_os_orgaos_com_contrato_ainda_nao_lido(con):
    valendo, vencido, licenca = pub(2, 1, **VALE), pub(12, 1, **VENCEU), pub(22, 1, **VALE)
    publicacao.gravar(con, [valendo, vencido, licenca])
    ler_o_periodo(con)
    classifica(con, licenca, "produto_nosso")
    contagem = situacao.contar(con, agora=AGORA, pares=PARES)
    das_camaras = next(item for item in contagem["por_produto_e_tipo_de_orgao"]
                       if (item["produto"], item["tipo_de_orgao"]) == ("ouvidoria", "camara"))
    assert das_camaras["orgaos"] == 3
    assert (das_camaras["por_situacao"][situacao.TEM], das_camaras["por_situacao"][situacao.SEM_EVIDENCIA],
            das_camaras["por_situacao"][situacao.CONTRATO_VENCIDO]) == (1, 1, 1)
    assert das_camaras["com_contrato_em_duvida"] == 2 and das_camaras["com_contrato_ainda_nao_lido"] == 2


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


COMPRA_FECHADA = {"etapa": "compra", "encerra_em": "2026-12-01T18:00:00-03:00"}


def test_a_compra_em_andamento_lida_como_fora_deixa_de_valer_como_comprando_agora(con):
    """13/12/2026: o modelo da nuvem lê também a compra em andamento (LE_A_COMPRA_EM_ANDAMENTO). A compra lida sem
    dúvida como fora sai da linha, como o contrato lido como fora."""
    compra, contrato = pub(22, 1, **COMPRA_ABERTA), pub(12, 1, **VALE)
    publicacao.gravar(con, [compra, contrato])
    classifica(con, compra, "fora")
    classifica(con, contrato, "fora")
    da_compra, do_contrato = linha(con, 22), linha(con, 12)
    assert da_compra["situacao"] != situacao.COMPRANDO_AGORA and da_compra["situacao"] == do_contrato["situacao"]
    assert contas(da_compra) == contas(do_contrato) == (0, 0, 0)
    assert da_compra["evidencia"] == [] and da_compra["contrato_em_duvida"] == []


@pytest.mark.parametrize("palpite", ["fora", "modulo", "servico_de_pessoas", "produto_nosso"])
def test_a_compra_em_andamento_lida_com_duvida_continua_valendo_e_sai_sinalizada_como_duvida(con, palpite):
    """Ramon, 13/12/2026 às 11:02:37: "o que o modelo não decidir fica como dúvida, o órgão continua na lista
    (sinalizado como dúvoda), e uma pessoa resolve com o modelo forte dela." A compra leva a mesma anotação de origem
    do contrato em dúvida, com qualquer palpite."""
    compra, contrato = pub(22, 1, **COMPRA_ABERTA), pub(12, 1, **VALE)
    publicacao.gravar(con, [compra, contrato])
    classifica(con, compra, palpite, em_duvida=True)
    classifica(con, contrato, palpite, em_duvida=True)
    da_compra, do_contrato = linha(con, 22), linha(con, 12)
    assert da_compra["situacao"] == situacao.COMPRANDO_AGORA and contas(da_compra) == (0, 0, 1)
    assert da_compra["evidencia"] == [] and da_compra["criterio_de_prioridade_baixa"] == []
    assert da_compra["contratos_ainda_nao_lidos"] == 0 and da_compra["so_compra_que_ja_fechou"] is False
    assert nao_lido(da_compra) == (situacao.ORIGEM_DA_DUVIDA_NA_LEITURA, situacao.COMPRANDO_AGORA, palpite, True)
    assert da_compra["contrato_em_duvida"][0]["chave_origem"] == compra["chave_origem"]
    # A mesma anotação de origem do contrato em dúvida, e a mesma conta.
    assert nao_lido(do_contrato)[0] == nao_lido(da_compra)[0] and contas(do_contrato) == contas(da_compra)
    assert consultar(con, cnpj=cnpj(22), situacao=situacao.COMPRANDO_AGORA)["linhas"][0]["contratos_em_duvida"] == 1


@pytest.mark.parametrize("rotulo", situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA)
def test_a_compra_em_andamento_lida_como_modulo_ou_servico_de_pessoas_segue_o_contrato_do_mesmo_rotulo(con, rotulo):
    """O contrato lido sem dúvida como módulo ou serviço de pessoas não define a situação e vira critério de
    prioridade baixa (decisões 898 e 965). A compra em andamento com a mesma resposta recebe o mesmo tratamento."""
    compra, contrato = pub(22, 1, **COMPRA_ABERTA), pub(12, 1, **VALE)
    publicacao.gravar(con, [compra, contrato])
    classifica(con, compra, rotulo)
    classifica(con, contrato, rotulo)
    da_compra, do_contrato = linha(con, 22), linha(con, 12)
    assert da_compra["situacao"] != situacao.COMPRANDO_AGORA and da_compra["situacao"] == do_contrato["situacao"]
    assert contas(da_compra) == contas(do_contrato) == (0, 1, 0)
    assert da_compra["evidencia"] == [] and da_compra["contrato_em_duvida"] == []
    (da_lista,), (do_lado,) = da_compra["criterio_de_prioridade_baixa"], do_contrato["criterio_de_prioridade_baixa"]
    assert (da_lista["rotulo"], da_lista["origem_do_rotulo"]) == (do_lado["rotulo"], do_lado["origem_do_rotulo"]) == (
        rotulo, situacao.ORIGEM_NA_CLASSIFICACAO)
    assert (da_lista["chave_origem"], da_lista["situacao_do_contrato"]) == (
        compra["chave_origem"], situacao.COMPRANDO_AGORA)


def test_a_compra_que_ja_fechou_segue_o_contrato_que_venceu_com_a_mesma_resposta(con):
    """A compra de prioridade baixa que já fechou sai da conta, como o contrato de prioridade baixa que venceu. A que
    fechou em dúvida leva a anotação de dúvida, como o contrato em dúvida que venceu, e a que fechou sem leitura fica
    como era antes da leitura da compra."""
    modulo, em_duvida, sem_leitura = (pub(22, 1, **COMPRA_FECHADA), pub(12, 1, **COMPRA_FECHADA),
                                      pub(2, 1, **COMPRA_FECHADA))
    contrato_vencido = pub(22, 2, **VENCEU)
    publicacao.gravar(con, [modulo, em_duvida, sem_leitura, contrato_vencido])
    classifica(con, modulo, "modulo")
    classifica(con, contrato_vencido, "modulo")
    classifica(con, em_duvida, "modulo", em_duvida=True)
    lida_como_modulo = linha(con, 22)
    assert contas(lida_como_modulo) == (0, 0, 0) and lida_como_modulo["criterio_de_prioridade_baixa"] == []
    com_duvida = linha(con, 12)
    assert com_duvida["situacao"] != situacao.COMPRANDO_AGORA and contas(com_duvida) == (0, 0, 1)
    assert nao_lido(com_duvida) == (situacao.ORIGEM_DA_DUVIDA_NA_LEITURA, None, "modulo", True)
    sem = linha(con, 2)
    assert contas(sem) == (1, 0, 0) and sem["so_compra_que_ja_fechou"] is True
