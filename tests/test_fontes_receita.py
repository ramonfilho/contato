"""Os órgãos da Receita (contato/fontes/receita.py): o filtro dos zips, o tipo do órgão, as portas de equipe e a carga."""
import json

import pytest

from contato import db
from contato.fontes import ibge, receita


def test_filtro_do_zip_conta_cada_etapa_e_guarda_so_o_alvo(pasta_dados):
    resumo = json.loads((pasta_dados / "receita" / "filtrado" / "resumo_MG.json").read_text(encoding="utf-8"))
    # 9 linhas: 7 em MG (a de SP e a quebrada não contam), 6 ativas, 5 no CNAE 8411600, e 1 linha com número errado de colunas
    assert resumo["estabelecimentos"]["0"] == {"linhas": 9, "uf": 7, "uf_ativas": 6, "alvo": 5, "linhas_com_erro": 1}
    assert resumo["cnpj_basicos"] == 5


def test_filtro_de_empresas_traz_so_os_basicos_pedidos(pasta_dados):
    empresas = receita.ler_empresas_filtradas(pasta_dados, "MG")
    assert empresas["18000011"] == ("CAMARA MUNICIPAL DE ABADIA DOS DOURADOS", "1066")
    assert "99999999" not in empresas


@pytest.mark.parametrize(
    ("razao", "natureza", "esperado"),
    [
        ("CAMARA MUNICIPAL DE X", "1066", "camara"),
        ("FUNDO MUNICIPAL DE SAUDE DE X", "1244", "fundo_saude"),
        ("FUNDO MUNICIPAL DE ASSISTENCIA SOCIAL", "1244", "fundo_assistencia"),
        ("INSTITUTO DE PREVIDENCIA DOS SERVIDORES", "1112", "rpps"),
        ("SERVICO AUTONOMO DE AGUA E ESGOTO DE X", "1120", "saae"),
        ("SAAE DE X", "1120", "saae"),
        ("CONSORCIO INTERMUNICIPAL DE SAUDE", "1244", "consorcio"),
        ("AUTARQUIA MUNICIPAL DE TRANSITO", "1120", "autarquia"),
        ("SECRETARIA MUNICIPAL DE OBRAS", "1244", "outro"),
    ],
)
def test_classificar_tipo_pela_razao_e_a_natureza(razao, natureza, esperado):
    assert receita.classificar_tipo(razao, natureza) == esperado


def test_prefeitura_e_so_o_cnpj_do_siconfi_quando_ele_existe():
    siconfi = {"18000001000101"}
    assert receita.classificar_tipo("MUNICIPIO DE X", "1244", "18000001000101", siconfi) == "prefeitura"
    # a filial e o fundo que repetem "Municipio de X" não são a prefeitura
    assert receita.classificar_tipo("MUNICIPIO DE X", "1244", "18000014000114", siconfi) == "outro"
    # sem o Siconfi, vale o nome e a natureza 1244
    assert receita.classificar_tipo("MUNICIPIO DE X", "1244") == "prefeitura"
    assert receita.classificar_tipo("PREFEITURA MUNICIPAL DE X", "1244") == "prefeitura"


@pytest.mark.parametrize(
    ("ddd", "numero", "esperado"),
    [
        ("34", "36981000", "3436981000"),
        ("034", "36981000", "3436981000"),  # a Receita grava o zero do tronco
        ("0035", "36981000", "3536981000"),
        ("0000", "36981000", None),
        ("03", "36981000", None),
        ("34", "99999-0002", "34999990002"),
        ("34", "0000", None),
        ("37", "1234567", None),  # 7 dígitos
        ("00", "36981000", None),
        ("", "36981000", None),
    ],
)
def test_telefone_da_porta(ddd, numero, esperado):
    assert receita.telefone_da_porta(ddd, numero) == esperado


def test_email_da_porta_aceita_so_endereco_inteiro():
    assert receita.email_da_porta("  Prefeitura@Abadia.MG.gov.br ") == "prefeitura@abadia.mg.gov.br"
    assert receita.email_da_porta("contabilidade@x.mg,gov.br") is None
    assert receita.email_da_porta("uberaba.mg.gov.br") is None


@pytest.fixture
def orgaos(pasta_dados):
    municipios = ibge.ler_municipios("MG", pasta_dados)
    prefeituras = {m["ibge"]: m["cnpj_prefeitura"] for m in municipios}
    ibge_por_nome = {"ABADIA DOS DOURADOS": "3100104", "ABAETE": "3100203", "BELO HORIZONTE": "3106200", "DONA EUZEBIA": "3122355"}
    cidades = receita.ler_municipios_receita(pasta_dados / "receita" / "Municipios.zip")
    return receita.montar_orgaos(
        receita.ler_filtrados(pasta_dados, "MG"), receita.ler_empresas_filtradas(pasta_dados, "MG"), cidades, ibge_por_nome, prefeituras
    )


def test_montar_orgaos_traz_toda_prefeitura_do_siconfi(orgaos):
    lista, descartes = orgaos
    por_cnpj = {o["cnpj"]: o for o in lista}
    assert sum(o["tipo"] == "prefeitura" for o in lista) == 4
    # Belo Horizonte e Dona Euzébia não têm linha na Receita sintética: entram pelo Siconfi, sem porta
    assert por_cnpj["18000003000103"]["fonte"] == "siconfi"
    assert por_cnpj["18000003000103"]["portas"] == []
    assert descartes["prefeitura_so_no_siconfi"] == 2
    # a filial com o nome da prefeitura não vira prefeitura
    assert por_cnpj["18000014000114"]["tipo"] == "outro"


def test_montar_orgaos_normaliza_as_portas_e_conta_o_que_recusou(orgaos):
    lista, descartes = orgaos
    por_cnpj = {o["cnpj"]: o for o in lista}
    assert por_cnpj["18000001000101"]["portas"] == [("telefone", "3436981000"), ("email", "prefeitura@abadia.mg.gov.br")]
    camara = por_cnpj["18000011000111"]
    assert camara["tipo"] == "camara"
    assert camara["portas"] == [("telefone", "3436982000")]  # DDD 034 corrigido, o '0000' e o e-mail com vírgula recusados
    assert descartes["telefone_invalido"] == 2  # o '0000' da câmara e os 7 dígitos do fundo
    assert descartes["email_invalido"] == 1
    assert descartes["lido_prefeitura_telefone"] == 1
    assert descartes["lido_prefeitura_email"] == 2  # a de Abadia e a de Abaeté


def test_carregar_grava_orgao_e_porta_e_nao_duplica(novo_banco_url, orgaos, pasta_dados, tmp_path):
    lista, _ = orgaos
    con = db.conectar("venda", novo_banco_url())
    ibge.carregar(con, ibge.ler_municipios("MG", pasta_dados))
    primeira = receita.carregar(con, lista, "2026-10")
    with db.escrever(con):
        con.execute("UPDATE orgao SET site = 'https://abadia.exemplo.gov.br' WHERE cnpj = '18000001000101'")
        con.execute("UPDATE forma_de_contato SET estado = 'tentada' WHERE canal = 'email' AND cnpj_orgao = '18000001000101'")
    segunda = receita.carregar(con, lista, "2026-10")
    assert primeira == segunda
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == len(lista) == 7
    assert con.execute("SELECT COUNT(*) FROM forma_de_contato").fetchone()[0] == 5
    # o que outras tarefas escreveram fica como está
    assert con.execute("SELECT site FROM orgao WHERE cnpj = '18000001000101'").fetchone()[0] == "https://abadia.exemplo.gov.br"
    assert con.execute("SELECT estado FROM forma_de_contato WHERE canal = 'email' AND cnpj_orgao = '18000001000101'").fetchone()[0] == "tentada"
    assert con.execute("SELECT fonte FROM orgao WHERE cnpj = '18000001000101'").fetchone()[0] == "receita_2026-10"
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'receita.ultima_data'").fetchone()[0] == "2026-10"
    con.close()


def test_cabecalho_exige_a_variavel_e_nao_a_imprime(monkeypatch):
    monkeypatch.delenv(receita.VARIAVEL_COMPARTILHAMENTO, raising=False)
    with pytest.raises(RuntimeError, match=receita.VARIAVEL_COMPARTILHAMENTO):
        receita.cabecalho_autorizacao()
    monkeypatch.setenv(receita.VARIAVEL_COMPARTILHAMENTO, "identificador-de-teste")
    assert receita.cabecalho_autorizacao()["Authorization"].startswith("Basic ")
