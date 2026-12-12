"""As cidades que compõem cada consórcio (contato/cidades_do_consorcio.py, o leitor contato/fontes/tce_mg_consorcios.py,
a segunda fonte pelos contratos do Portal Nacional já na tabela publicacao, o job contato/jobs/carga_cidades_dos_consorcios.py
e as operações consorcios.* da função do banco)."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import date

import pytest

from contato import cidades_do_consorcio as cidades
from contato import db
from contato.fontes import tce_mg_consorcios as tce
from contato.jobs import carga_cidades_dos_consorcios as job
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest

BH, ABAETE, NATERCIA, SAO_PAULO = "3106200", "3100203", "3144409", "3550308"
PREFEITURA, CONSORCIO_DO_VALE, CONSORCIO_DO_SUL = "11111111000111", "44444444000144", "55555555000155"
FORA_DO_CADASTRO, DA_LISTA, AGENCIA = "66666666000166", "99999999000199", "88888888000188"
RATEIO, OUTRO = cidades.RATEIO, cidades.OUTRO_CONTRATO
RATEIO_P, OUTRO_P = cidades.RATEIO_NO_PORTAL, cidades.OUTRO_CONTRATO_NO_PORTAL
TABELA = cidades.TABELA
HORA = "2026-06-01T09:00:00-03:00"


def povoar(con) -> None:
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Belo Horizonte', 'MG'), (%s, 'Abaeté', 'MG'), "
                    "(%s, 'Natércia', 'MG'), (%s, 'São Paulo', 'SP')", (BH, ABAETE, NATERCIA, SAO_PAULO))
        for cnpj, ibge, tipo, razao in ((PREFEITURA, BH, "prefeitura", "MUNICIPIO DE EXEMPLOPOLIS"),
                                        (CONSORCIO_DO_VALE, BH, "consorcio", "CONSORCIO INTERMUNICIPAL DO VALE"),
                                        (CONSORCIO_DO_SUL, SAO_PAULO, "consorcio", "CONSORCIO DO SUL")):
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, %s, %s)", (cnpj, ibge, tipo, razao))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    povoar(conexao)
    yield conexao
    conexao.close()


def par(cnpj: str, ibge: str, fonte: str = RATEIO, data: str | None = "2026-03-01") -> dict:
    return {"cnpj_do_consorcio": cnpj, "ibge_da_cidade": ibge, "de_onde_veio": fonte, "contrato_mais_recente_em": data}


def gravados(con, cnpj: str) -> dict:
    linhas = con.execute(f"SELECT * FROM {TABELA} WHERE cnpj_do_consorcio = %s", (cnpj,))
    return {linha["ibge_da_cidade"]: (linha["de_onde_veio"], linha["contrato_mais_recente_em"]) for linha in linhas}


def test_gravar_grava_o_par_novo_deixa_de_fora_quem_nao_esta_no_cadastro_e_so_fortalece_o_par_que_existe(con):
    primeira = cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10"),
                                    par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, None), par(FORA_DO_CADASTRO, BH),
                                    par(PREFEITURA, ABAETE), par(CONSORCIO_DO_VALE, "9999999")])
    assert primeira == {"gravadas": 3, "atualizadas": 0, "ja_estavam_iguais": 0, "consorcio_fora_do_cadastro": 1,
                        "nao_e_consorcio_no_cadastro": 1, "cidade_fora_do_mapa": 1,
                        "consorcios_fora_do_cadastro": [FORA_DO_CADASTRO]}
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO, "2026-03-01"), ABAETE: (OUTRO, "2024-05-10")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (OUTRO, None)}

    de_novo = cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10")])
    assert (de_novo["gravadas"], de_novo["atualizadas"], de_novo["ja_estavam_iguais"]) == (0, 0, 2)

    # O rateio mais recente fortalece o par de Abaeté. O outro contrato, mais antigo, não enfraquece o par de BH.
    terceira = cidades.gravar(con, [par(CONSORCIO_DO_VALE, ABAETE, RATEIO, "2025-01-15"),
                                    par(CONSORCIO_DO_VALE, BH, OUTRO, "2020-01-01"),
                                    par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, "2023-02-02")])
    assert (terceira["gravadas"], terceira["atualizadas"], terceira["ja_estavam_iguais"]) == (0, 2, 1)
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO, "2026-03-01"), ABAETE: (RATEIO, "2025-01-15")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (OUTRO, "2023-02-02")}
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == 3                 # orgao não é tocada


@pytest.mark.parametrize("linhas", [
    [], "x", [par(CONSORCIO_DO_VALE, BH), "x"], [{"cnpj_do_consorcio": CONSORCIO_DO_VALE, "ibge_da_cidade": BH}],
    [{**par(CONSORCIO_DO_VALE, BH), "nome": "x"}], [par("123", BH)], [par(CONSORCIO_DO_VALE, "31062")],
    [par(CONSORCIO_DO_VALE, BH, "site_do_consorcio")], [par(CONSORCIO_DO_VALE, BH, RATEIO, "10/03/2026")],
    [par(CONSORCIO_DO_VALE, BH, RATEIO, 2026)], [par(CONSORCIO_DO_VALE, BH)] * (cidades.LIMITE_DE_LINHAS + 1),
])
def test_gravar_recusa_o_pedido_fora_da_regra_antes_de_gravar_qualquer_par(con, linhas):
    with pytest.raises(PedidoInvalido):
        cidades.gravar(con, linhas)
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA}").fetchone()[0] == 0


def test_as_leituras_listam_por_consorcio_e_por_cidade_e_dizem_se_a_sede_esta_entre_as_cidades(con):
    cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10"),
                         par(CONSORCIO_DO_SUL, ABAETE, OUTRO, None)])
    antes = [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA} ORDER BY 1, 2")]

    do_vale = cidades.cidades_de_um_consorcio(con, CONSORCIO_DO_VALE)
    assert (do_vale["no_cadastro"], do_vale["nome"], do_vale["ibge_da_sede"], do_vale["tipo_no_cadastro"],
            do_vale["total"], do_vale["a_sede_esta_entre_as_cidades"]) == \
        (True, "CONSORCIO INTERMUNICIPAL DO VALE", BH, "consorcio", 2, True)
    assert do_vale["cidades"] == [
        {"ibge": ABAETE, "cidade": "Abaeté", "uf": "MG", "de_onde_veio": OUTRO, "contrato_mais_recente_em": "2024-05-10",
         "e_a_sede": False},
        {"ibge": BH, "cidade": "Belo Horizonte", "uf": "MG", "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-03-01", "e_a_sede": True}]
    do_sul = cidades.cidades_de_um_consorcio(con, CONSORCIO_DO_SUL)
    assert (do_sul["total"], do_sul["a_sede_esta_entre_as_cidades"]) == (1, False)   # a sede é São Paulo
    desconhecido = cidades.cidades_de_um_consorcio(con, FORA_DO_CADASTRO)
    assert (desconhecido["no_cadastro"], desconhecido["nome"], desconhecido["cidades"], desconhecido["total"]) == \
        (False, None, [], 0)

    abaete = cidades.consorcios_de_uma_cidade(con, ABAETE)
    assert (abaete["no_mapa"], abaete["cidade"], abaete["uf"], abaete["total"]) == (True, "Abaeté", "MG", 2)
    assert abaete["consorcios"] == [
        {"cnpj": CONSORCIO_DO_SUL, "nome": "CONSORCIO DO SUL", "ibge_da_sede": SAO_PAULO, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": None},
        {"cnpj": CONSORCIO_DO_VALE, "nome": "CONSORCIO INTERMUNICIPAL DO VALE", "ibge_da_sede": BH, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": "2024-05-10"}]
    assert cidades.consorcios_de_uma_cidade(con, SAO_PAULO)["total"] == 0
    assert cidades.consorcios_de_uma_cidade(con, "9999999") == {"ibge_da_cidade": "9999999", "no_mapa": False,
                                                                "cidade": None, "uf": None, "consorcios": [], "total": 0}
    for pedido in ("123", 1, None, "3106200x", ["3106200"]):
        with pytest.raises(PedidoInvalido):
            cidades.cidades_de_um_consorcio(con, pedido)
        with pytest.raises(PedidoInvalido):
            cidades.consorcios_de_uma_cidade(con, pedido)
    assert [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA} ORDER BY 1, 2")] == antes   # só leu


def test_contar_separa_quem_tem_cidade_conhecida_quem_nao_tem_e_quem_e_de_minas(con):
    assert cidades.contar(con) == {
        "consorcios": {"no_cadastro": 2, "com_cidades_conhecidas": 0, "sem_cidades_conhecidas": 2,
                       "com_duas_cidades_ou_mais": 0, "com_a_sede_entre_as_cidades": 0},
        "de_minas": {"no_cadastro": 1, "com_cidades_conhecidas": 0, "sem_cidades_conhecidas": 1},
        "pares": 0, "pares_por_fonte": {RATEIO: 0, RATEIO_P: 0, OUTRO: 0, OUTRO_P: 0}}
    cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO),
                         par(CONSORCIO_DO_SUL, NATERCIA, OUTRO)])
    conta = cidades.contar(con)
    assert conta["consorcios"] == {"no_cadastro": 2, "com_cidades_conhecidas": 2, "sem_cidades_conhecidas": 0,
                                   "com_duas_cidades_ou_mais": 1, "com_a_sede_entre_as_cidades": 1}
    assert conta["de_minas"] == {"no_cadastro": 1, "com_cidades_conhecidas": 1, "sem_cidades_conhecidas": 0}
    assert (conta["pares"], conta["pares_por_fonte"]) == (3, {RATEIO: 1, RATEIO_P: 0, OUTRO: 2, OUTRO_P: 0})


def test_a_lambda_banco_grava_le_e_conta_as_cidades_dos_consorcios(na_banco):
    assert {"consorcios.gravar_cidades", "consorcios.cidades_de_um_consorcio", "consorcios.de_uma_cidade",
            "consorcios.contar_cidades_conhecidas", "consorcios.gravar_cidades_pelo_portal"} <= set(banco.OPERACOES)
    dono = db.conectar("venda", na_banco)
    povoar(dono)
    gravou = banco.handler({"op": "consorcios.gravar_cidades", "linhas": [par(CONSORCIO_DO_VALE, ABAETE)]}, None)
    assert gravou["ok"] is True and gravou["resultado"]["gravadas"] == 1
    lido = banco.handler({"op": "consorcios.cidades_de_um_consorcio", "cnpj": CONSORCIO_DO_VALE}, None)
    assert [cidade["ibge"] for cidade in lido["resultado"]["cidades"]] == [ABAETE]
    assert banco.handler({"op": "consorcios.de_uma_cidade", "ibge": ABAETE}, None)["resultado"]["total"] == 1
    assert banco.handler({"op": "consorcios.contar_cidades_conhecidas"}, None)["resultado"]["pares"] == 1
    assert banco.handler({"op": "consorcios.gravar_cidades", "linhas": []}, None)["ok"] is False
    # A segunda fonte, pelo Portal: a publicação de BH com o consórcio do Vale como fornecedor vira o par.
    publica_contratos(dono)
    contagem = banco.handler({"op": "consorcios.gravar_cidades_pelo_portal", "so_contar": True}, None)
    assert contagem["ok"] is True and (contagem["resultado"]["pares"], contagem["resultado"]["gravadas"]) == (3, 0)
    fatia = banco.handler({"op": "consorcios.gravar_cidades_pelo_portal", "publicada_de": "2026-02-01",
                           "publicada_ate": "2026-03-01"}, None)
    assert fatia["ok"] is True and (fatia["resultado"]["pares"], fatia["resultado"]["gravadas"]) == (1, 1)
    assert gravados(dono, CONSORCIO_DO_VALE) == {ABAETE: (RATEIO, "2026-03-01"), BH: (RATEIO_P, "2026-02-01")}
    assert banco.handler({"op": "consorcios.gravar_cidades_pelo_portal", "publicada_de": "01/02/2026"}, None)["ok"] is False
    for op, argumentos in (("consorcios.gravar_cidades", {"pares": []}), ("consorcios.cidades_de_um_consorcio", {}),
                           ("consorcios.de_uma_cidade", {"ibge": ABAETE, "uf": "MG"}),
                           ("consorcios.contar_cidades_conhecidas", {"uf": "MG"}),
                           ("consorcios.gravar_cidades_pelo_portal", {"linhas": []})):
        with pytest.raises(EventoInvalido):
            banco.executar(dono, op, argumentos)
    dono.close()


# A segunda fonte: os contratos do Portal Nacional já na tabela publicacao, com o consórcio como fornecedor.

def publica(con, numero: int, cnpj_orgao: str, fornecedor: str | None, objeto: str, esfera: str | None = "M",
            ibge: str | None = BH, publicada_em: str | None = HORA, assinada_em: str | None = None,
            etapa: str = "contrato", fonte: str = "pncp", tipo: str = "Contrato (termo inicial)") -> None:
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, cnpj_orgao, orgao, esfera, uf, ibge, publicada_em, "
        "assinada_em, fornecedor_cnpj, fornecedor, tipo, lido_em, atualizado_em) "
        "VALUES (%s, %s, %s, %s, %s, 'ORGAO', %s, 'MG', %s, %s, %s, %s, %s, %s, %s, %s)",
        (fonte, f"{cnpj_orgao}-2-{numero:06d}/2026", etapa, objeto, cnpj_orgao, esfera, ibge, publicada_em, assinada_em,
         fornecedor, None if fornecedor is None else "FORNECEDOR", tipo, HORA, HORA))


def publica_contratos(con) -> None:
    """Quatro contratos que provam três pares, mais um de cidade fora do mapa e sete que não provam nada."""
    with db.escrever(con):
        # BH paga rateio ao consórcio do Vale: a assinatura é a data do par.
        publica(con, 1, PREFEITURA, CONSORCIO_DO_VALE, "Contrato de RATEIO do exercício de 2026",
                publicada_em="2026-02-05T10:00:00-03:00", assinada_em="2026-02-01")
        # Abaeté tem dois contratos comuns com o Vale: a data é a mais recente, e sem assinatura vale o dia da publicação.
        publica(con, 2, "22222222000122", CONSORCIO_DO_VALE, "Patrulha mecanizada", ibge=ABAETE,
                publicada_em="2025-11-12T10:00:00-03:00", assinada_em="2025-11-10")
        publica(con, 3, "22222222000122", CONSORCIO_DO_VALE, "Locação de máquinas", ibge=ABAETE,
                publicada_em="2026-04-03T10:00:00-03:00")
        # São Paulo publica o rateio do consórcio do Sul como empenho, como o Paraná faz.
        publica(con, 4, "33333333000133", CONSORCIO_DO_SUL, "Empenho de rateio de março", ibge=SAO_PAULO,
                publicada_em="2026-03-20T10:00:00-03:00", assinada_em="2026-03-15", tipo="Empenho")
        # Cidade fora do mapa: contada, sem virar par.
        publica(con, 5, "33333333000133", CONSORCIO_DO_SUL, "Rateio", ibge="9999999",
                publicada_em="2026-03-21T10:00:00-03:00")
        # Nada disto prova par: esfera estadual, fornecedor que não é consórcio, fornecedor fora do cadastro, compra em
        # vez de contrato, outra fonte, sem cidade, sem fornecedor.
        publica(con, 6, "77777777000177", CONSORCIO_DO_VALE, "RATEIO estadual", esfera="E", ibge=NATERCIA)
        publica(con, 7, "22222222000122", PREFEITURA, "Convênio com a capital", ibge=ABAETE)
        publica(con, 8, "22222222000122", FORA_DO_CADASTRO, "Rateio de consórcio desconhecido", ibge=ABAETE)
        publica(con, 9, "22222222000122", CONSORCIO_DO_VALE, "Rateio em compra", ibge=NATERCIA, etapa="compra")
        publica(con, 10, "22222222000122", CONSORCIO_DO_VALE, "Rateio no Tribunal", ibge=NATERCIA, fonte="tce_mg")
        publica(con, 11, "22222222000122", CONSORCIO_DO_VALE, "Rateio sem cidade", ibge=None)
        publica(con, 12, "22222222000122", None, "Rateio sem fornecedor", ibge=NATERCIA)


def test_gravar_pelo_portal_tira_os_pares_dos_contratos_do_portal_e_o_rateio_e_o_sinal_mais_forte(con):
    publica_contratos(con)
    orgaos_antes = con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0]
    publicacoes_antes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY fonte, chave_origem")]

    contagem = cidades.gravar_pelo_portal(con, so_contar=True)
    assert contagem == {"fatia": {"publicada_de": None, "publicada_ate": None}, "gravou": False, "contratos_lidos": 5,
                        "pares": 3, "consorcios": 2, "por_fonte": {RATEIO_P: 2, OUTRO_P: 1}, "cidade_fora_do_mapa": 1,
                        "gravadas": 0, "atualizadas": 0, "ja_estavam_iguais": 0}
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA}").fetchone()[0] == 0                   # só contou

    gravou = cidades.gravar_pelo_portal(con)
    assert (gravou["gravou"], gravou["gravadas"], gravou["atualizadas"], gravou["ja_estavam_iguais"]) == (True, 3, 0, 0)
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO_P, "2026-02-01"), ABAETE: (OUTRO_P, "2026-04-03")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (RATEIO_P, "2026-03-15")}

    # A fatia de publicada_em: de inclusive, ate exclusive. Só o contrato de BH foi publicado em fevereiro.
    fatia = cidades.gravar_pelo_portal(con, "2026-02-01", "2026-03-01")
    assert (fatia["fatia"], fatia["contratos_lidos"], fatia["pares"], fatia["ja_estavam_iguais"]) == \
        ({"publicada_de": "2026-02-01", "publicada_ate": "2026-03-01"}, 1, 1, 1)
    assert cidades.gravar_pelo_portal(con, "2026-02-05T10:00:00-03:00", "2026-02-05T10:00:01-03:00")["pares"] == 1
    assert cidades.gravar_pelo_portal(con, publicada_ate="2025-11-01")["pares"] == 0
    assert cidades.gravar_pelo_portal(con, publicada_de="2026-05-01")["pares"] == 0

    for de, ate, so_contar in (("01/02/2026", None, False), (None, "2026-02", False), ("2026-03-01", "2026-02-01", False),
                               ("2026-02-01", "2026-02-01", False), (None, None, "sim"), (20260201, None, False)):
        with pytest.raises(PedidoInvalido):
            cidades.gravar_pelo_portal(con, de, ate, so_contar)
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == orgaos_antes
    assert [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY fonte, chave_origem")] == \
        publicacoes_antes                                                                        # publicacao não é tocada


def test_as_duas_fontes_se_somam_e_o_rateio_de_uma_nao_e_enfraquecido_pelo_outro_contrato_da_outra(con):
    # O Tribunal já deu três pares: rateio em BH, outro contrato em Abaeté e outro contrato em São Paulo.
    cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH, RATEIO, "2026-03-01"),
                         par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10"),
                         par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, "2023-02-02")])
    publica_contratos(con)
    gravou = cidades.gravar_pelo_portal(con)
    assert (gravou["gravadas"], gravou["atualizadas"], gravou["ja_estavam_iguais"]) == (0, 2, 1)
    # BH: o rateio do Tribunal fica, e a data mais recente também. Abaeté: continua outro contrato, mas do Tribunal, com a
    # data nova do Portal. São Paulo: o rateio do Portal vence o outro contrato do Tribunal.
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO, "2026-03-01"), ABAETE: (OUTRO, "2026-04-03")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (RATEIO_P, "2026-03-15")}
    # E no sentido contrário: o outro contrato do Tribunal não enfraquece o rateio do Portal.
    de_novo = cidades.gravar(con, [par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, "2026-05-05")])
    assert (de_novo["gravadas"], de_novo["atualizadas"]) == (0, 1)
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (RATEIO_P, "2026-05-05")}
    assert cidades.contar(con)["pares_por_fonte"] == {RATEIO: 1, RATEIO_P: 1, OUTRO: 1, OUTRO_P: 0}


def test_as_fatias_de_publicada_em_cobrem_os_meses_pedidos_sem_buraco_e_incluem_o_dia_final():
    fatias = cidades.fatias_de_publicada_em(date(2026, 12, 16))
    assert fatias[0] == ("2025-12-17", "2026-01-01") and fatias[-1][1] == "2026-12-17" and len(fatias) == 25
    assert all(a[1] == b[0] for a, b in zip(fatias, fatias[1:]))                          # sem buraco
    assert all(date.fromisoformat(b) - date.fromisoformat(a) <= __import__("datetime").timedelta(days=15) for a, b in fatias)
    assert cidades.fatias_de_publicada_em(date(2026, 3, 31), meses=1, dias=31) == [("2026-03-01", "2026-04-01")]
    assert cidades.fatias_de_publicada_em(date(2026, 1, 15), meses=12, dias=400) == [("2025-01-16", "2026-01-16")]
    assert cidades.fatias_de_publicada_em(date(2026, 3, 30), meses=1, dias=10)[0] == ("2026-02-28", "2026-03-10")  # dia 31 não existe
    for meses, dias in ((0, 15), (12, 0)):
        with pytest.raises(PedidoInvalido):
            cidades.fatias_de_publicada_em(date(2026, 12, 16), meses, dias)


def test_gravar_em_fatias_soma_as_fatias_e_conta_cada_consorcio_uma_vez(con):
    publica_contratos(con)
    soma = cidades.gravar_pelo_portal_em_fatias(con, date(2026, 6, 1), meses=12, dias=15, so_contar=True)
    assert (soma["fatias"], soma["publicada_de"], soma["publicada_ate"]) == (25, "2025-06-02", "2026-06-02")  # 365 dias
    assert (soma["gravou"], soma["contratos_lidos"], soma["pares"], soma["consorcios"]) == (False, 5, 3, 2)
    assert (soma["por_fonte"], soma["cidade_fora_do_mapa"], soma["gravadas"]) == ({RATEIO_P: 2, OUTRO_P: 1}, 1, 0)
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA}").fetchone()[0] == 0
    gravou = cidades.gravar_pelo_portal_em_fatias(con, date(2026, 6, 1))
    assert (gravou["gravou"], gravou["gravadas"], gravou["pares"]) == (True, 3, 3)
    # Só o último mês: o contrato de Abaeté de abril está nele, e nada mais.
    ultimo = cidades.gravar_pelo_portal_em_fatias(con, date(2026, 4, 30), meses=1)
    assert (ultimo["pares"], ultimo["ja_estavam_iguais"], ultimo["contratos_lidos"]) == (1, 1, 1)


def test_o_job_da_carga_mensal_grava_as_cidades_pelo_portal_e_registra_a_rodada(novo_banco_url, capsys):
    banco_url = novo_banco_url()
    con = db.conectar("venda", banco_url)
    povoar(con)
    publica_contratos(con)
    assert job.main(["--instancia", "venda", "--banco", banco_url, "--ate", "2026-06-01", "--so-contar"]) == 0
    def resumo_da_tela() -> dict:
        saida = capsys.readouterr().out
        return json.loads(saida.split(f"[{job.NOME}] venda: ", 1)[1].splitlines()[0])

    contagem = resumo_da_tela()
    assert (contagem["pares"], contagem["gravou"], contagem["gravadas"], contagem["fatias"]) == (3, False, 0, 25)
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA}").fetchone()[0] == 0
    assert job.main(["--instancia", "venda", "--banco", banco_url, "--ate", "2026-06-01", "--meses", "12",
                     "--dias-por-fatia", "15"]) == 0
    resumo = resumo_da_tela()
    assert (resumo["gravadas"], resumo["fatias"], resumo["gravou"]) == (3, 25, True)
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO_P, "2026-02-01"), ABAETE: (OUTRO_P, "2026-04-03")}
    rodadas = [dict(linha) for linha in con.execute(
        "SELECT job, estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY inicio")]
    assert rodadas == [{"job": job.NOME, "estado": "ok", "itens": 3}] * 2
    with pytest.raises(SystemExit) as saida:                                  # recusado antes de tocar o banco
        job.main(["--instancia", "venda", "--banco", banco_url, "--meses", "0"])
    assert saida.value.code == 2
    assert con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == 2
    con.close()


# O leitor dos contratos do TCE-MG.

CABECALHO_CONTRATOS = ("seq_contrato;seq_orgao;cod_municipio;cod_orgao;num_anoexercicio;dsc_objetocontrato;"
                       "dat_assinatura;vlr_contrato")
CABECALHO_CONTRATADOS = "seq_contratado;seq_contrato;seq_orgao;cod_orgao;num_doc_credor;dsc_nome_credor"


def _csv(cabecalho: str, linhas: list[str]) -> str:
    return "\n".join([cabecalho, *linhas]) + "\n"


def _zip_da_cidade(ano: int, ibge: str, contratos: list[str], contratados: list[str], codificacao: str = "utf-8") -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr(f"{ano}.{ibge}.contrato.contratos.csv", _csv(CABECALHO_CONTRATOS, contratos).encode(codificacao))
        z.writestr(f"{ano}.{ibge}.contrato.contContrato.csv", _csv(CABECALHO_CONTRATADOS, contratados).encode(codificacao))
        z.writestr(f"{ano}.{ibge}.contrato.itemContrato.csv", "seq_item_contrato;seq_contrato\n")
    return saida.getvalue()


def _pasta_do_tce(tmp_path):
    de_2025 = {
        BH: _zip_da_cidade(2025, BH, [
            f"1;10;{BH};01;2025;CONTRATO DE RATEIO 2025 DO CONSORCIO;20250110;1000",
            f"2;10;{BH};01;2025;COMPRA DE PAPEL;20250201;500",
            f"3;10;{BH};01;2025;SERVICOS DE SAUDE;20250601;700",
            f"4;10;{BH};01;2025;SEM CONTRATADO;20250701;1"],
            [f"11;1;10;01;{CONSORCIO_DO_VALE};CONSORCIO INTERMUNICIPAL DO VALE",
             "12;2;10;01;19952313000178;PAPELARIA EXEMPLO LTDA",
             f"13;3;10;01;{DA_LISTA};ASSOCIACAO DE EMPRESAS DE SAUDE"]),
    }
    de_2026 = {
        BH: _zip_da_cidade(2026, BH, [f"5;10;{BH};01;2026;SERVICOS DE SAUDE DO CONSORCIO;20260301;900"],
                           [f"14;5;10;01;{CONSORCIO_DO_VALE};CONSORCIO INTERMUNICIPAL DO VALE"]),
        ABAETE: _zip_da_cidade(2026, ABAETE, [
            f"6;20;{ABAETE};01;2026;Rateio das despesas do consórcio;20260115;300",
            f"7;20;{ABAETE};01;2026;REGULACAO;20260120;100",
            f"8;20;{ABAETE};01;2026;SHOW;20260130;100",
            "9;20;;01;2026;SEM CIDADE;20260130;1"],
            [f"15;6;20;01;{CONSORCIO_DO_SUL};CONSÓRCIO DO SUL",
             f"16;7;20;01;{AGENCIA};AGENCIA REGULADORA DO CONSORCIO DO SUL",
             "17;8;20;01;085***066**;ARTISTA DA CIDADE",
             f"18;9;20;01;{CONSORCIO_DO_SUL};CONSÓRCIO DO SUL"], codificacao="latin-1"),
    }
    for ano, cidades_do_ano in ((2025, de_2025), (2026, de_2026)):
        with zipfile.ZipFile(tmp_path / f"SICOM.{ano}.todos_municipios.contrato.zip", "w") as z:
            for ibge, conteudo in cidades_do_ano.items():
                z.writestr(f"SICOM.{ano}.{ibge}.contrato.zip", conteudo)
    (tmp_path / "SICOM.2026.todos_municipios.orgao.zip").write_bytes(b"nao e lido")
    (tmp_path / "manifesto.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_o_leitor_do_tce_mg_liga_a_cidade_ao_consorcio_pelo_contrato_e_o_rateio_vale_mais(tmp_path):
    pasta = _pasta_do_tce(tmp_path)
    assert [a.name for a in tce.arquivos_de_contratos(pasta)] == ["SICOM.2025.todos_municipios.contrato.zip",
                                                                  "SICOM.2026.todos_municipios.contrato.zip"]
    lido = tce.ler(pasta, consorcios=[DA_LISTA])
    assert (lido["arquivos"], lido["cidades"], lido["contratos"], lido["contratos_com_consorcio"]) == \
        (["SICOM.2025.todos_municipios.contrato.zip", "SICOM.2026.todos_municipios.contrato.zip"], 2, 8, 5)
    assert lido["pares"] == [
        {"cnpj_do_consorcio": CONSORCIO_DO_VALE, "ibge_da_cidade": BH, "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-03-01", "contratos": 2, "nome_do_consorcio": "CONSORCIO INTERMUNICIPAL DO VALE"},
        {"cnpj_do_consorcio": CONSORCIO_DO_SUL, "ibge_da_cidade": ABAETE, "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-01-15", "contratos": 1, "nome_do_consorcio": "CONSÓRCIO DO SUL"},
        # A agência reguladora intermunicipal com a palavra consórcio no nome é consórcio desde 12/12/2026 (a condição do
        # Ramon, perto das 10:15, cumprida pela pesquisa agencias_reguladoras_2026-12-12.md).
        {"cnpj_do_consorcio": AGENCIA, "ibge_da_cidade": ABAETE, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": "2026-01-20", "contratos": 1, "nome_do_consorcio": "AGENCIA REGULADORA DO CONSORCIO DO SUL"},
        {"cnpj_do_consorcio": DA_LISTA, "ibge_da_cidade": BH, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": "2025-06-01", "contratos": 1, "nome_do_consorcio": "ASSOCIACAO DE EMPRESAS DE SAUDE"}]
    assert tce.linhas_para_gravar(lido["pares"])[3] == par(DA_LISTA, BH, OUTRO, "2025-06-01")
    # Sem a lista, o contratado que só é consórcio pelo CNPJ fica de fora, e quem é consórcio pelo nome continua.
    assert [p["cnpj_do_consorcio"] for p in tce.ler(pasta)["pares"]] == [CONSORCIO_DO_VALE, CONSORCIO_DO_SUL, AGENCIA]


def test_os_pares_do_leitor_entram_na_tabela_pela_gravacao(con, tmp_path):
    lido = tce.ler(_pasta_do_tce(tmp_path), consorcios=[DA_LISTA])
    resultado = cidades.gravar(con, tce.linhas_para_gravar(lido["pares"]))
    assert (resultado["gravadas"], resultado["consorcio_fora_do_cadastro"], resultado["consorcios_fora_do_cadastro"]) == \
        (2, 2, [AGENCIA, DA_LISTA])
    assert cidades.contar(con)["consorcios"]["com_cidades_conhecidas"] == 2


def test_o_usuario_restrito_ganha_a_escrita_da_tabela_em_toda_publicacao():
    """A operação migrar da função da migração aplica carga_mapa.permissoes.aplicar em toda publicação. A tabela nasceu na
    0016 sem concessão, e fora dessa lista o usuário restrito da função do banco e da carga mensal não grava nenhum par."""
    from carga_mapa import permissoes

    assert "cidades_que_compoem_cada_consorcio" in permissoes.ESCRITA
