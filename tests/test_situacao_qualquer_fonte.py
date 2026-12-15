"""A conferência de vencimento com contrato de qualquer fonte, com a rescisão datada e com o mesmo contrato em duas
fontes (contato/situacao.py, 15/12/2026).

Os órgãos, os termos e o dia do teste (09/12/2026, com o corte de 120 dias em 08/04/2027) são os de
tests/test_situacao.py. A outra fonte tem um nome inventado, porque a regra não conhece fonte nenhuma pelo nome.
"""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato, contrato_entre_fontes, db, publicacao, situacao
from contato.lambdas import EventoInvalido, banco
from tests.test_situacao import (AGORA, PARES, cnpj, com_a_lista, con, consultar, gravar_lido,  # noqa: F401 - fixtures
                                 pub)
from tests.test_situacao_classificacao import classifica

OUTRA_FONTE = "fonte_nova"


def da_outra_fonte(orgao: int, numero: int, **campos) -> dict:
    return {**pub(orgao, numero, **campos), "fonte": OUTRA_FONTE, "chave_origem": f"N-{orgao}-{numero}"}


def ligar(con, contrato: dict, copia: dict) -> None:
    """Grava a ligação do lado de contrato, como faz o leitor que comparou a fonte dele com a outra."""
    with db.escrever(con), con.cursor() as cursor:
        contrato_entre_fontes.gravar(cursor, [{
            "fonte": contrato["fonte"], "chave_origem": contrato["chave_origem"], "outra_fonte": copia["fonte"],
            "resultado": contrato_entre_fontes.TEM, "chave_origem_na_outra_fonte": copia["chave_origem"],
            "regra_que_casou": "mesmo_valor", "comparado_em": AGORA}])


def mudar(con, contrato: dict, **colunas) -> None:
    with db.escrever(con):
        for coluna, valor in colunas.items():
            con.execute(f"UPDATE publicacao SET {coluna} = %s WHERE fonte = %s AND chave_origem = %s",
                        (valor, contrato["fonte"], contrato["chave_origem"]))


def linha(con, orgao: int) -> dict:
    """A linha da ouvidoria do órgão. Os órgãos usados aqui são Câmaras, que só têm o par da ouvidoria."""
    linhas = consultar(con, cnpj=cnpj(orgao))["linhas"]
    assert len(linhas) == 1
    return linhas[0]


def da_camara(con) -> dict:
    contagem = situacao.contar(con, agora=AGORA, pares=PARES)
    return next(item["por_situacao"] for item in contagem["por_produto_e_tipo_de_orgao"]
                if (item["produto"], item["tipo_de_orgao"]) == ("ouvidoria", "camara"))


def test_o_contrato_de_outra_fonte_passa_pelos_mesmos_filtros_de_data_e_chega_a_lista_dos_orgaos(con):
    casos = ((2, "2027-12-31", "tem"), (12, "2027-02-01", "vence"), (22, "2026-10-01", "contrato_vencido"))
    gravar_lido(con, [da_outra_fonte(orgao, 1, vigencia_fim=fim) for orgao, fim, _ in casos])
    for orgao, _, esperada in casos:
        da_linha = linha(con, orgao)
        assert (da_linha["situacao"], da_linha["evidencia"][0]["fonte"]) == (esperada, OUTRA_FONTE)
    contagem = da_camara(con)
    assert (contagem["tem"], contagem["vence"], contagem["contrato_vencido"]) == (1, 1, 1)
    # Quem lê o resultado é a lista dos órgãos com potencial, pelas mesmas expressões.
    potencial = situacao.orgaos_com_potencial(con, agora=AGORA, pares=PARES,
                                              nomes={"ouvidoria": "Ouvidoria", "atendimento": "Atendimento"})
    por_orgao = {int(orgao["cnpj_do_orgao"]): orgao for orgao in potencial["orgaos"]}
    assert 2 not in por_orgao  # a Câmara que tem o produto por contrato de outra fonte sai da lista
    assert por_orgao[12]["vence"] == ["ouvidoria"] and por_orgao[22]["contrato_vencido"] == ["ouvidoria"]


def test_o_contrato_de_outra_fonte_ainda_nao_lido_entra_na_fila_do_modelo_e_vale_como_duvida(con):
    contrato = da_outra_fonte(2, 1, vigencia_fim="2027-02-01")
    publicacao.gravar(con, [contrato])
    fila = classificacao_do_contrato.sem_resposta(con, agora=AGORA)
    assert [(par["fonte"], par["chave_origem"], par["produto"]) for par in fila["pares"]] == [
        (OUTRA_FONTE, contrato["chave_origem"], "ouvidoria")]
    da_linha = linha(con, 2)
    assert (da_linha["situacao"], da_linha["contratos_ainda_nao_lidos"]) == ("vence", 1)
    assert da_linha["contrato_em_duvida"][0]["fonte"] == OUTRA_FONTE


@pytest.mark.parametrize("rescindido_em, esperada, fim", [
    ("2026-11-01", "contrato_vencido", "2026-11-01"),  # a rescisão já passou
    ("2027-01-15", "vence", "2027-01-15"),             # a rescisão cai dentro dos 120 dias
    ("2027-06-01", "tem", "2027-06-01"),               # a rescisão cai depois dos 120 dias
    (None, "contrato_vencido", "2027-12-31"),          # rescindido sem data: encerrado desde já, como antes
])
def test_o_contrato_rescindido_vale_como_encerrado_na_data_da_rescisao(con, rescindido_em, esperada, fim):
    contrato = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    gravar_lido(con, [contrato])
    assert linha(con, 2)["situacao"] == "tem"
    mudar(con, contrato, rescindido=1, rescindido_em=rescindido_em)
    da_linha = linha(con, 2)
    evidencia = da_linha["evidencia"][0]
    assert (da_linha["situacao"], evidencia["rescindido"], evidencia["rescindido_em"],
            evidencia["fim_da_vigencia_conferido"]) == (esperada, 1, rescindido_em, fim)


def test_o_mesmo_contrato_em_duas_fontes_conta_uma_vez_e_vale_a_maior_data_de_fim(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2026-10-01")
    gravar_lido(con, [do_portal, da_outra])
    solta = linha(con, 2)
    assert (solta["situacao"], solta["evidencias"]) == ("tem", 2)  # sem a ligação, são dois contratos
    ligar(con, da_outra, do_portal)
    junta = linha(con, 2)
    assert (junta["situacao"], junta["evidencias"], len(junta["evidencia"])) == ("tem", 1, 1)
    # Fica a linha de menor chave, e a data de fim que vale é a maior entre as duas cópias.
    evidencia = junta["evidencia"][0]
    assert (evidencia["fonte"], evidencia["vigencia_fim"], evidencia["fim_da_vigencia_conferido"],
            evidencia["copias_em_outra_fonte"]) == (OUTRA_FONTE, "2026-10-01", "2027-12-31", 1)
    assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 2  # as duas linhas continuam na tabela
    assert situacao.contratos_por_fonte(con, agora=AGORA, pares=PARES)["contratos_por_fonte"] == [
        {"fonte": OUTRA_FONTE, "tem": 1, "vence": 0, "contrato_vencido": 0}]  # o par conta uma vez


def test_a_contagem_por_fonte_mostra_a_outra_fonte_em_vence_e_em_vencido_e_a_funcao_do_banco_a_devolve(con, monkeypatch):
    gravar_lido(con, [pub(2, 1, vigencia_fim="2027-12-31"), da_outra_fonte(12, 1, vigencia_fim="2027-02-01"),
                      da_outra_fonte(22, 1, vigencia_fim="2026-10-01"),
                      da_outra_fonte(3, 1, vigencia_fim="2026-10-01")])  # o do fundo conta também para a prefeitura
    publicacao.gravar(con, [da_outra_fonte(22, 2, vigencia_fim="2026-09-01")])  # ainda não lido: conta como dúvida
    esperado = [{"fonte": OUTRA_FONTE, "tem": 0, "vence": 1, "contrato_vencido": 3},
                {"fonte": "pncp", "tem": 1, "vence": 0, "contrato_vencido": 0}]
    contagem = situacao.contratos_por_fonte(con, agora=AGORA, pares=PARES)
    assert contagem["contratos_por_fonte"] == esperado and contagem["dias_para_vencer"] == 120
    # A função do banco devolve a mesma contagem, com a data de hoje e os pares do catálogo, e recusa campo a mais.
    assert "situacao_do_orgao.contratos_por_fonte" in banco.OPERACOES
    monkeypatch.setattr(situacao, "pares_vendidos", lambda caminho=None: PARES)
    da_funcao = banco.executar(con, "situacao_do_orgao.contratos_por_fonte", {})
    assert [item["fonte"] for item in da_funcao["contratos_por_fonte"]] == [OUTRA_FONTE, "pncp"]
    with pytest.raises(EventoInvalido):
        banco.executar(con, "situacao_do_orgao.contratos_por_fonte", {"fonte": "pncp"})


def test_a_ligacao_vale_nos_dois_sentidos_e_a_copia_vencida_nao_conta_como_outro_contrato(con):
    do_portal = pub(2, 1, vigencia_fim="2026-10-01")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-02-01")
    gravar_lido(con, [do_portal, da_outra])
    assert (linha(con, 2)["situacao"], linha(con, 2)["evidencias"]) == ("vence", 2)
    ligar(con, do_portal, da_outra)  # a ligação gravada do lado do Portal vale igual
    junta = linha(con, 2)
    assert (junta["situacao"], junta["evidencias"], junta["evidencia"][0]["fim_da_vigencia_conferido"]) == (
        "vence", 1, "2027-02-01")
    contagem = da_camara(con)
    assert (contagem["vence"], contagem["contrato_vencido"], contagem["tem"]) == (1, 0, 0)


def test_no_par_a_rescisao_de_uma_copia_encerra_o_contrato_e_a_copia_cancelada_nao_empresta_a_data(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-06-30")
    gravar_lido(con, [do_portal, da_outra])
    ligar(con, da_outra, do_portal)

    def do_par() -> tuple:
        da_linha = linha(con, 2)
        return (da_linha["situacao"], da_linha["evidencias"], da_linha["evidencia"][0]["fim_da_vigencia_conferido"])

    assert do_par() == ("tem", 1, "2027-12-31")
    mudar(con, do_portal, cancelada=1)  # a cópia cancelada na fonte não empresta a data, e o par não está cancelado
    assert do_par() == ("tem", 1, "2027-06-30")
    mudar(con, da_outra, cancelada=1)   # com todas as cópias canceladas o contrato conta como cancelado
    assert do_par()[:2] == ("contrato_vencido", 1)
    mudar(con, do_portal, cancelada=0, rescindido=1, rescindido_em="2026-11-20")
    mudar(con, da_outra, cancelada=0)   # a rescisão de uma cópia encerra o contrato na data dela
    assert do_par() == ("contrato_vencido", 1, "2026-11-20")
    assert linha(con, 2)["evidencia"][0]["rescindido"] == 1
    mudar(con, da_outra, rescindido=1, rescindido_em="2026-11-05")  # com duas rescisões vale a primeira data
    assert do_par() == ("contrato_vencido", 1, "2026-11-05")


def test_a_copia_que_nao_entra_na_evidencia_nao_tira_a_outra_da_conta(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [do_portal, da_outra])
    ligar(con, da_outra, do_portal)
    classifica(con, do_portal, "produto_nosso")
    classifica(con, da_outra, "fora")  # a cópia de menor chave foi lida como fora do produto e sai da evidência
    junta = linha(con, 2)
    assert (junta["situacao"], junta["evidencias"], junta["evidencia"][0]["fonte"]) == ("tem", 1, "pncp")
