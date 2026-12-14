"""Os órgãos da Receita (contato/fontes/receita.py): o filtro dos zips, o tipo do órgão, as portas de equipe e a carga."""
import json

import pytest

from contato import db
from contato.fontes import receita
from tests.cadastro_apoio import PREFEITURAS, gravar_municipios, gravar_prefeituras


def test_filtro_do_zip_conta_cada_etapa_e_guarda_so_o_alvo(pasta_dados):
    resumo = json.loads((pasta_dados / "receita" / "filtrado" / "resumo_MG.json").read_text(encoding="utf-8"))
    # 9 linhas: 7 em MG (a de SP e a quebrada não contam), 6 ativas, 5 no CNAE 8411600, e 1 linha com número errado de colunas
    assert resumo["estabelecimentos"]["0"] == {"linhas": 9, "uf": 7, "uf_ativas": 6, "alvo": 5, "linhas_com_erro": 1,
                                               "alvo_pelo_tipo_juridico": 0}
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
        ("ASSOCIACAO DOS MUNICIPIOS DO VALE", "3999", "associacao_de_municipios"),  # alvo desde 12/12/2026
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
    prefeituras = dict(PREFEITURAS)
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
    gravar_municipios(con)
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


# A seleção pelo tipo jurídico e a anotação nome_e_registro_da_receita_discordam (12/12/2026). Os casos são os quatro
# grupos dos 507 órgãos do desenho de 11/12/2026 (nome de água ou de previdência com outro registro municipal, registro
# de consórcio sem a palavra no nome, e nome de consórcio com registro municipal comum) e os que concordam.


@pytest.mark.parametrize(
    ("razao", "natureza", "tipo", "discordam"),
    [
        ("SERVICO AUTONOMO DE AGUA E ESGOTO DE X", "1120", "saae", 0),            # água, autarquia municipal
        ("DEPARTAMENTO MUNICIPAL DE AGUA E ESGOTO DE X", "1031", "saae", 1),      # água, órgão do Executivo
        ("FUNDO MUNICIPAL DE AGUA E ESGOTO", "1333", None, None),                 # a regra de nome de água recusa "fundo"
        ("INSTITUTO DE PREVIDENCIA DOS SERVIDORES DE X", "1120", "rpps", 0),      # previdência, autarquia municipal
        ("FUNDO DE PREVIDENCIA DOS SERVIDORES DE X", "1333", "rpps", 0),          # o fundo conta como instituto (956)
        ("FUNDO PREVIDENCIARIO MUNICIPAL", " 1309 ", "rpps", 0),                   # o código com espaço em volta
        ("FUNDAÇÃO DE PREVIDÊNCIA DE X", "1155", "rpps", 1),                      # previdência, fundação municipal
        ("INSTITUTO DE PREVIDENCIA DE X", "1031", "rpps", 1),                     # previdência, órgão do Executivo
        ("INSTITUTO DE PREVIDENCIA DE X", "1180", "rpps", 1),                     # previdência, órgão autônomo
        ("CONSORCIO INTERMUNICIPAL DE SAUDE", "1210", "consorcio", 0),            # registro e nome de consórcio
        ("CONSÓRCIO PÚBLICO DE RESÍDUOS", "1228", "consorcio", 0),
        ("ASSOCIACAO DOS MUNICIPIOS DO VALE", "1210", "associacao_de_municipios", 1),  # registro de consórcio, nome de associação
        ("CONSORCIO PUBLICO DA ASSOCIACAO DOS MUNICIPIOS", "1210", "consorcio", 0),  # a palavra consórcio vale antes
        ("AGENCIA REGULADORA INTERMUNICIPAL DO CONSORCIO X", "1210", "consorcio", 0),  # a agência entra (12/12/2026)
        ("AGENCIA REGULADORA DE SANEAMENTO DO VALE", "1228", "consorcio", 1),     # registro de consórcio, nome sem a palavra
        ("ASSOCIACAO DOS MUNICIPIOS DO VALE", "3999", "associacao_de_municipios", 0),  # registro e nome de associação
        ("Associação Mineira de Municípios", "3999", "associacao_de_municipios", 0),
        ("ASSOCIACAO COMERCIAL DE X", "3999", None, None),                        # associação que não é de municípios
        ("CONSELHO ESCOLAR DA ESCOLA X", "1228", "consorcio", 1),
        ("CONSORCIO INTERMUNICIPAL DE SAUDE", "1120", "consorcio", 1),            # nome de consórcio, registro comum
        ("CONSORCIO DE DESENVOLVIMENTO", "1333", "consorcio", 1),
        ("COMPANHIA DE AGUA E ESGOTO DE X", "1120", None, None),                  # a companhia espera (956)
        ("ASSOCIACAO DOS MUNICIPIOS DO VALE", "1120", "associacao_de_municipios", 1),  # associação com registro comum
        ("INSTITUTO DE PREVIDENCIA DO ESTADO", "1112", None, None),               # registro estadual fica fora
        ("SECRETARIA MUNICIPAL DE OBRAS", "1031", None, None),                    # registro municipal com outro nome
        ("MUNICIPIO DE X", "1244", None, None),                                   # a prefeitura não entra por aqui
    ],
)
def test_tipo_pelo_tipo_juridico_e_a_anotacao(razao, natureza, tipo, discordam):
    assert receita.tipo_pelo_tipo_juridico(razao, natureza) == tipo
    if tipo is not None:
        assert receita.nome_e_registro_discordam(razao, natureza) == discordam


def _estab(basico, *, cnae, situacao="02", municipio="0001", uf="MG"):
    campos = [basico, "0001", "01", "1", "", situacao, "20200101", "00", "", "", "20000101", cnae, "", "RUA", "X", "1",
              "", "CENTRO", "35000000", uf, municipio, "34", "36981000", "", "", "", "", f"contato@{basico}.mg.gov.br", "", ""]
    return ";".join(f'"{c}"' for c in campos) + "\n"


# (básico, razão, natureza, CNAE, situação): o que entra pelo tipo jurídico, o que fica fora e o que entra pelo CNAE alvo.
CASOS_TIPO_JURIDICO = [
    ("18100001", "SERVICO AUTONOMO DE AGUA E ESGOTO DE ABADIA", "1120", "3600601", "02"),   # saae, concordam
    ("18100002", "DEPARTAMENTO MUNICIPAL DE AGUA E ESGOTO", "1031", "3600601", "02"),       # saae, discordam
    ("18100003", "INSTITUTO DE PREVIDENCIA DOS SERVIDORES DE ABADIA", "1120", "8430200", "02"),  # rpps, concordam
    ("18100004", "FUNDO DE PREVIDENCIA DOS SERVIDORES", "1333", "8430200", "02"),           # rpps, o fundo concorda
    ("18100005", "FUNDAÇÃO DE PREVIDÊNCIA DE ABADIA", "1155", "8430200", "02"),              # rpps, discordam
    ("18100006", "CONSORCIO INTERMUNICIPAL DE SAUDE", "1210", "8610101", "02"),              # consorcio, concordam
    ("18100007", "ASSOCIACAO DOS MUNICIPIOS DO ALTO PARANAIBA", "1210", "9430800", "02"),    # associacao, discordam
    ("18100008", "CONSORCIO PUBLICO DE RESIDUOS", "1120", "3811400", "02"),                  # consorcio, discordam
    ("18100009", "COMPANHIA DE AGUA E ESGOTO DE ABADIA", "1120", "3600601", "02"),           # fora: companhia
    ("18100010", "INSTITUTO DE PREVIDENCIA DO ESTADO", "1112", "8430200", "02"),             # fora: estadual
    ("18100011", "SAAE DE ABADIA", "1120", "3600601", "08"),                                # fora: inativo
    ("18100012", "PREFEITURA MUNICIPAL DE ABADIA", "1244", "8411600", "02"),                 # pelo CNAE, como sempre
    ("18100013", "INSTITUTO DE PREVIDENCIA DE ABADIA", "1120", "8411600", "02"),             # pelo CNAE: não comparado
    ("18100014", "ASSOCIACAO DOS MUNICIPIOS DO VALE DO RIO", "3999", "9430800", "02"),       # associacao, concordam
    ("18100015", "ASSOCIACAO COMERCIAL DE ABADIA", "3999", "9430800", "02"),                 # fora: outra associação
    ("18100016", "AGENCIA REGULADORA INTERMUNICIPAL DO CONSORCIO DO VALE", "1210", "3600601", "02"),  # consorcio, concordam
]


@pytest.fixture(scope="module")
def pasta_tipo_juridico(tmp_path_factory):
    """Zips sintéticos só com os casos da seleção pelo tipo jurídico, com o filtro Python já rodado para MG."""
    import zipfile

    pasta = tmp_path_factory.mktemp("receita_tipo_juridico")
    (pasta / "receita").mkdir()
    estabs = "".join(_estab(b, cnae=cnae, situacao=sit) for b, _, _, cnae, sit in CASOS_TIPO_JURIDICO)
    empresas = "".join(f'"{b}";"{r}";"{nat}";"05";"0,00";"05";""\n' for b, r, nat, _, _ in CASOS_TIPO_JURIDICO)
    for n in receita.PARTES:
        with zipfile.ZipFile(pasta / "receita" / f"Estabelecimentos{n}.zip", "w") as z:
            z.writestr("K.ESTABELE", (estabs if n == 0 else "").encode("latin-1"))
        with zipfile.ZipFile(pasta / "receita" / f"Empresas{n}.zip", "w") as z:
            z.writestr("K.EMPRECSV", (empresas if n == 0 else "").encode("latin-1"))
    with zipfile.ZipFile(pasta / "receita" / "Municipios.zip", "w") as z:
        z.writestr("F.MUNICCSV", '"0001";"ABADIA DOS DOURADOS"\n'.encode("latin-1"))
    receita.preparar(pasta, "MG")
    return pasta


def test_selecao_pelo_tipo_juridico_poe_no_alvo_quem_esta_fora_do_cnae(pasta_tipo_juridico):
    selecao = receita.selecionar_por_tipo_juridico(pasta_tipo_juridico)
    assert sorted(selecao) == [f"181000{n:02d}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 11, 13, 14, 16)]  # a 11 é inativa, a 13 está no CNAE
    assert selecao["18100005"] == ("FUNDAÇÃO DE PREVIDÊNCIA DE ABADIA", "1155", "rpps")
    assert selecao["18100014"] == ("ASSOCIACAO DOS MUNICIPIOS DO VALE DO RIO", "3999", "associacao_de_municipios")
    resumo = json.loads((pasta_tipo_juridico / "receita" / "filtrado" / "resumo_MG.json").read_text(encoding="utf-8"))
    assert resumo["estabelecimentos"]["0"] == {"linhas": 16, "uf": 16, "uf_ativas": 15, "alvo": 12, "linhas_com_erro": 0,
                                               "alvo_pelo_tipo_juridico": 10}
    basicos = sorted(e["cnpj_basico"] for e in receita.ler_filtrados(pasta_tipo_juridico, "MG"))
    assert basicos == [f"181000{n:02d}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 12, 13, 14, 16)]
    assert receita.ler_empresas_filtradas(pasta_tipo_juridico, "MG")["18100007"] == ("ASSOCIACAO DOS MUNICIPIOS DO ALTO PARANAIBA", "1210")


@pytest.fixture(scope="module")
def orgaos_tipo_juridico(pasta_tipo_juridico):
    cidades = receita.ler_municipios_receita(pasta_tipo_juridico / "receita" / "Municipios.zip")
    return receita.montar_orgaos(receita.ler_filtrados(pasta_tipo_juridico, "MG"), receita.ler_empresas_filtradas(pasta_tipo_juridico, "MG"),
                                 cidades, {"ABADIA DOS DOURADOS": "3100104"}, {})


def test_montar_orgaos_da_o_tipo_e_a_anotacao_a_quem_entrou_pelo_tipo_juridico(orgaos_tipo_juridico):
    lista, descartes = orgaos_tipo_juridico
    por_basico = {o["cnpj"][:8]: o for o in lista}
    assert len(lista) == 12 and descartes["lido_pelo_tipo_juridico"] == 10
    esperado = {"18100001": ("saae", 0), "18100002": ("saae", 1), "18100003": ("rpps", 0), "18100004": ("rpps", 0),
                "18100005": ("rpps", 1), "18100006": ("consorcio", 0), "18100007": ("associacao_de_municipios", 1),
                "18100008": ("consorcio", 1), "18100012": ("prefeitura", None), "18100013": ("rpps", None),
                "18100014": ("associacao_de_municipios", 0), "18100016": ("consorcio", 0)}
    assert {b: (o["tipo"], o["nome_e_registro_da_receita_discordam"]) for b, o in por_basico.items()} == esperado
    assert por_basico["18100005"]["razao"] == "FUNDAÇÃO DE PREVIDÊNCIA DE ABADIA"
    assert por_basico["18100001"]["portas"] == [("telefone", "3436981000"), ("email", "contato@18100001.mg.gov.br")]


def test_carregar_grava_a_anotacao_e_conta_quem_entrou_pelo_tipo_juridico(novo_banco_url, orgaos_tipo_juridico, pasta_dados):
    lista, _ = orgaos_tipo_juridico
    con = db.conectar("venda", novo_banco_url())
    gravar_municipios(con)
    primeira = receita.carregar(con, lista, "2026-12")
    assert primeira["orgao_pelo_tipo_juridico"] == 10
    assert primeira["nome_e_registro_da_receita_discordam_1"] == 4 and primeira["nome_e_registro_da_receita_discordam_0"] == 6
    assert primeira["orgao_saae"] == 2 and primeira["orgao_rpps"] == 4 and primeira["orgao_consorcio"] == 3
    assert primeira["orgao_associacao_de_municipios"] == 2
    linhas = con.execute("SELECT cnpj, tipo, nome_e_registro_da_receita_discordam, fonte FROM orgao ORDER BY cnpj").fetchall()
    assert [(linha["cnpj"][:8], linha["tipo"], linha["nome_e_registro_da_receita_discordam"]) for linha in linhas] == [
        ("18100001", "saae", 0), ("18100002", "saae", 1), ("18100003", "rpps", 0), ("18100004", "rpps", 0), ("18100005", "rpps", 1),
        ("18100006", "consorcio", 0), ("18100007", "associacao_de_municipios", 1), ("18100008", "consorcio", 1),
        ("18100012", "prefeitura", None), ("18100013", "rpps", None), ("18100014", "associacao_de_municipios", 0),
        ("18100016", "consorcio", 0)]
    assert {linha["fonte"] for linha in linhas} == {"receita_2026-12"}
    # a anotação é regravada em cada carga, e rodar de novo dá o mesmo resultado
    assert receita.carregar(con, lista, "2026-12") == primeira
    con.close()


# ---------- o CNPJ de cada prefeitura vem do cadastro (orgao), sem arquivo do Siconfi (14/12/2026) ----------

def test_prefeituras_do_cadastro_le_orgao_e_para_quando_falta_ou_sobra_prefeitura(novo_banco_url):
    con = db.conectar("venda", novo_banco_url())
    with pytest.raises(ValueError, match="sem municipio de MG na tabela municipio"):
        receita.prefeituras_do_cadastro(con, "MG")
    gravar_municipios(con)
    with pytest.raises(ValueError, match="4 municipios de MG sem prefeitura no cadastro"):
        receita.prefeituras_do_cadastro(con, "MG")
    gravar_prefeituras(con)
    assert receita.prefeituras_do_cadastro(con, "MG") == PREFEITURAS
    with pytest.raises(ValueError, match="sem municipio de AC na tabela municipio"):
        receita.prefeituras_do_cadastro(con, "AC")
    with db.escrever(con):  # uma segunda linha com o tipo prefeitura na mesma cidade: a carga para em vez de escolher
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) "
                    "VALUES ('18000001000292', '3100104', 'prefeitura', 'MUNICIPIO DE ABADIA DOS DOURADOS', 'pncp')")
    with pytest.raises(ValueError, match="1 municipios de MG com mais de uma prefeitura no cadastro.*3100104 Abadia"):
        receita.prefeituras_do_cadastro(con, "MG")
    con.close()


def test_fernando_de_noronha_fica_sem_prefeitura_e_nao_para_a_carga(novo_banco_url):
    con = db.conectar("venda", novo_banco_url())
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('2605459', 'Fernando de Noronha', 'PE')")
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('2611606', 'Recife', 'PE')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) "
                    "VALUES ('18000005000105', '2611606', 'prefeitura', 'MUNICIPIO DO RECIFE', 'siconfi')")
    assert receita.prefeituras_do_cadastro(con, "PE") == {"2611606": "18000005000105"}
    con.close()


def test_o_modulo_do_download_do_ibge_e_do_siconfi_nao_existe_mais():
    import importlib

    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("contato.fontes.ibge")
