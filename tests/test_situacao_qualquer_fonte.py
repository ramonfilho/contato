"""A conferência de vencimento com contrato de qualquer fonte, com a rescisão datada e com o mesmo contrato em duas
fontes (contato/situacao.py, 15/12/2026).

Os órgãos, os termos e o dia do teste (09/12/2026, com o corte de 120 dias em 08/04/2027) são os de
tests/test_situacao.py. A outra fonte tem um nome inventado, porque a regra não conhece fonte nenhuma pelo nome.
"""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato, comparacao_entre_fontes, contrato_entre_fontes, db, publicacao, situacao
from contato.lambdas import EventoInvalido, banco
from tests.test_situacao import (  # noqa: F401 - fixtures
    AGORA,
    PARES,
    cnpj,
    com_a_lista,
    con,
    consultar,
    gravar_lido,
    pub,
)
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



def comparar(con, contrato: dict, resultado: str) -> None:
    """Grava o resultado da comparação de um contrato que não foi ligado a cópia nenhuma."""
    with db.escrever(con), con.cursor() as cursor:
        contrato_entre_fontes.gravar(cursor, [{
            "fonte": contrato["fonte"], "chave_origem": contrato["chave_origem"], "outra_fonte": "pncp",
            "resultado": resultado, "chave_origem_na_outra_fonte": None, "regra_que_casou": None,
            "comparado_em": AGORA}])


def na_fila(con, **parametros) -> tuple[set, dict]:
    fila = classificacao_do_contrato.sem_resposta(con, agora=AGORA, **parametros)
    return {(par["fonte"], par["chave_origem"]) for par in fila["pares"]}, fila["fora_da_fila"]


def do(contrato: dict) -> tuple[str, str]:
    return contrato["fonte"], contrato["chave_origem"]


def test_do_contrato_repetido_em_duas_fontes_so_uma_copia_vai_ao_modelo_e_a_resposta_dela_tira_as_duas_da_fila(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    sozinho = pub(12, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [do_portal, da_outra, sozinho])
    antes, _ = na_fila(con)
    assert {do(do_portal), do(sozinho)} <= antes  # sem ligação, o Portal segue na fila como sempre
    ligar(con, da_outra, do_portal)
    pares, fora = na_fila(con)
    # Das duas cópias vai a de menor chave (a fonte inventada vem antes do Portal na ordem das letras).
    assert do(da_outra) in pares and do(sozinho) in pares and do(do_portal) not in pares
    assert fora["repetidos"] >= 1 and fora["esperam_a_comparacao"] == 0 == fora["a_comparacao_nao_julga"]
    classifica(con, da_outra, "produto_nosso")
    pares, fora = na_fila(con)
    assert do(do_portal) not in pares and do(da_outra) not in pares and fora["repetidos"] >= 1


def test_a_copia_de_menor_chave_nao_vai_ao_modelo_quando_a_outra_ja_tem_resposta(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [do_portal, da_outra])
    ligar(con, da_outra, do_portal)
    classifica(con, do_portal, "produto_nosso")
    pares, _ = na_fila(con)
    assert do(do_portal) not in pares and do(da_outra) not in pares


@pytest.mark.parametrize("da_copia, esperada", [("produto_nosso", "tem"), ("fora", None)])
def test_o_contrato_repetido_herda_na_conferencia_a_classificacao_da_copia(con, da_copia, esperada):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [do_portal, da_outra])  # sem leitura nenhuma gravada ainda
    ligar(con, da_outra, do_portal)
    classifica(con, do_portal, da_copia)  # só a cópia do Portal foi lida, e a da outra fonte herda
    linhas = consultar(con, cnpj=cnpj(2))["linhas"]
    if esperada is None:
        assert all(item["situacao"] != "tem" and not item["evidencia"] for item in linhas), linhas
        return
    (junta,) = linhas
    (evidencia,) = junta["evidencia"]
    assert (junta["situacao"], junta["evidencias"], evidencia["fonte"]) == (esperada, 1, OUTRA_FONTE)
    assert evidencia["classificacao_do_contrato"] == da_copia and evidencia["classificacao_herdada_de_copia"] is True


def test_a_classificacao_propria_passa_na_frente_da_herdada(con):
    do_portal = pub(2, 1, vigencia_fim="2027-12-31")
    da_outra = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [do_portal, da_outra])  # sem leitura nenhuma gravada ainda
    ligar(con, da_outra, do_portal)
    classifica(con, da_outra, "fora")
    classifica(con, do_portal, "produto_nosso")
    (evidencia,) = linha(con, 2)["evidencia"]
    assert evidencia["classificacao_do_contrato"] == "produto_nosso"
    assert evidencia["classificacao_herdada_de_copia"] is False


def test_o_contrato_de_fonte_que_se_compara_espera_o_resultado_dele_antes_de_ir_ao_modelo(con, monkeypatch):
    """Quem diz que a fonte se compara é a lista de pares da peça única, e o contrato só sai da espera com o resultado
    DELE. Até 15/12/2026 a regra olhava se existia alguma linha da fonte na tabela da comparação: a fonte nova, antes
    da primeira comparação, mandava todos os suspeitos direto ao modelo."""
    primeiro = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    segundo = da_outra_fonte(12, 1, vigencia_fim="2027-12-31")
    do_portal = pub(13, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [primeiro, segundo, do_portal])
    for contrato in (primeiro, segundo):
        mudar(con, contrato, assinada_em="2026-01-10")
    # A fonte fora da lista de pares não tem o que esperar.
    assert (OUTRA_FONTE, "pncp") not in comparacao_entre_fontes.PARES
    pares, fora = na_fila(con)
    assert {do(primeiro), do(segundo), do(do_portal)} <= pares and fora["esperam_a_comparacao"] == 0
    # A fonte entra na lista: os dois contratos esperam, mesmo sem nenhuma linha dela na tabela da comparação.
    monkeypatch.setattr(comparacao_entre_fontes, "PARES", ((OUTRA_FONTE, "pncp"),))
    assert con.execute("SELECT COUNT(*) FROM comparacao_do_contrato_com_outra_fonte").fetchone()[0] == 0
    pares, fora = na_fila(con)
    assert do(primeiro) not in pares and do(segundo) not in pares and fora["esperam_a_comparacao"] >= 2
    assert do(do_portal) in pares  # o Portal é o lado procurado, e não espera
    # O resultado de um contrato solta só ele.
    comparar(con, primeiro, contrato_entre_fontes.NAO_TEM)
    pares, fora = na_fila(con)
    assert do(primeiro) in pares and do(segundo) not in pares and fora["esperam_a_comparacao"] >= 1
    comparar(con, segundo, contrato_entre_fontes.NAO_TEM)
    pares, fora = na_fila(con)
    assert do(segundo) in pares and fora["esperam_a_comparacao"] == 0
    # A fonte procurada em duas outras: o contrato espera o resultado dele nas duas.
    monkeypatch.setattr(comparacao_entre_fontes, "PARES", ((OUTRA_FONTE, "pncp"), (OUTRA_FONTE, "portal_do_estado")))
    pares, fora = na_fila(con)
    assert do(primeiro) not in pares and do(segundo) not in pares and fora["esperam_a_comparacao"] >= 2
    with db.escrever(con), con.cursor() as cursor:
        contrato_entre_fontes.gravar(cursor, [{
            "fonte": primeiro["fonte"], "chave_origem": primeiro["chave_origem"], "outra_fonte": "portal_do_estado",
            "resultado": contrato_entre_fontes.NAO_TEM, "chave_origem_na_outra_fonte": None, "regra_que_casou": None,
            "comparado_em": AGORA}])
    pares, _ = na_fila(con)
    assert do(primeiro) in pares and do(segundo) not in pares


def test_o_contrato_de_orgao_sem_cnpj_que_a_comparacao_nao_julga_vai_ao_modelo(con):
    contrato = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [contrato])
    mudar(con, contrato, assinada_em="2026-01-10")
    comparar(con, contrato, contrato_entre_fontes.ORGAO_SEM_CNPJ)
    assert classificacao_do_contrato.O_ORGAO_SEM_CNPJ_VAI_AO_MODELO is True
    pares, fora = na_fila(con)
    assert do(contrato) in pares and fora["a_comparacao_nao_julga"] == 0
    pares, fora = na_fila(con, orgao_sem_cnpj_vai=False)  # a escolha mora num ponto só e desliga sem migração
    assert do(contrato) not in pares and fora["a_comparacao_nao_julga"] >= 1


def test_o_contrato_sem_data_de_assinatura_gravado_como_nao_achado_espera_fora_da_fila(con):
    sem_data = da_outra_fonte(2, 1, vigencia_fim="2027-12-31")
    com_data = da_outra_fonte(12, 1, vigencia_fim="2027-12-31")
    publicacao.gravar(con, [sem_data, com_data])
    mudar(con, sem_data, assinada_em=None)
    mudar(con, com_data, assinada_em="2026-01-10")
    for contrato in (sem_data, com_data):
        comparar(con, contrato, contrato_entre_fontes.NAO_TEM)
    assert classificacao_do_contrato.O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO is False
    pares, fora = na_fila(con)
    assert do(com_data) in pares and do(sem_data) not in pares and fora["a_comparacao_nao_julga"] >= 1
    pares, fora = na_fila(con, sem_data_de_assinatura_vai=True)
    assert do(sem_data) in pares and fora["a_comparacao_nao_julga"] == 0
