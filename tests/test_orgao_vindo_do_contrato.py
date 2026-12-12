"""O órgão de água e esgoto, de previdência municipal, o consórcio e a associação de municípios que entram no cadastro direto do contrato
(contato/orgao_vindo_do_contrato.py e a operação orgaos.incluir_os_vindos_de_contrato da função do banco)."""
from __future__ import annotations

import pytest

from contato import db
from contato import orgao_vindo_do_contrato as vindo
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_banco_restrito_carga import url_carga  # noqa: F401 - fixture do pytest
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest

HORA = "2026-12-07T10:00:00-03:00"
BH, ABAETE = "3106200", "3100203"
PREFEITURA, AGUA_NO_CADASTRO = "11111111000111", "22222222000122"
AGUA, PREVIDENCIA, CONSORCIO = "33333333000133", "44444444000144", "55555555000155"
COMPANHIA, SEM_CIDADE, FORA_DO_MAPA, AGENCIA, FEDERAL, ASSOCIACAO = (
    "66666666000166", "77777777000177", "88888888000188", "99999999000199", "10101010000110", "12121212000112")
NOME_DA_AGUA = "SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE EXEMPLÓPOLIS"


def publica(con, numero: int, cnpj: str, orgao: str, esfera: str | None = "M", ibge: str | None = BH,
            publicada_em: str | None = "2026-06-01T09:00:00-03:00") -> None:
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, cnpj_orgao, orgao, esfera, uf, ibge, publicada_em, "
        "lido_em, atualizado_em) VALUES ('pncp', %s, 'contrato', 'Compra de papel', %s, %s, %s, 'MG', %s, %s, %s, %s)",
        (f"{cnpj}-2-{numero:06d}/2026", cnpj, orgao, esfera, ibge, publicada_em, HORA, HORA))


def povoar(con) -> None:
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Belo Horizonte', 'MG'), (%s, 'Abaeté', 'MG')",
                    (BH, ABAETE))
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, 'prefeitura', 'MUNICIPIO DE EXEMPLOPOLIS'), "
                    "(%s, %s, 'autarquia', 'SAAE ANTIGO')", (PREFEITURA, BH, AGUA_NO_CADASTRO, BH))
        publica(con, 1, PREFEITURA, "MUNICIPIO DE EXEMPLOPOLIS")
        publica(con, 2, AGUA_NO_CADASTRO, "SERVICO AUTONOMO DE AGUA E ESGOTO")            # já está no cadastro
        publica(con, 3, AGUA, "SAAE EXEMPLOPOLIS", ibge=ABAETE, publicada_em="2026-01-10T09:00:00-03:00")
        publica(con, 4, AGUA, f"  {NOME_DA_AGUA} ", publicada_em="2026-06-01T09:00:00-03:00")  # a mais recente vale
        publica(con, 5, PREVIDENCIA, "FUNDO DE PREVIDENCIA SOCIAL DO MUNICIPIO DE ABAETE", ibge=ABAETE)
        publica(con, 6, CONSORCIO, "CONSORCIO INTERMUNICIPAL DE SAUDE DO VALE", esfera="N")
        publica(con, 7, COMPANHIA, "COMPANHIA DE SANEAMENTO DE EXEMPLOPOLIS")
        publica(con, 8, SEM_CIDADE, "INSTITUTO DE PREVIDENCIA DE LUGAR NENHUM", ibge=None)
        publica(con, 9, FORA_DO_MAPA, "SAAE DE OUTRO MAPA", ibge="9999999")
        publica(con, 10, AGENCIA, "AGENCIA REGULADORA DO CONSORCIO DO VALE", esfera="N")   # consórcio (12/12/2026)
        publica(con, 11, FEDERAL, "MINISTERIO DE EXEMPLO", esfera="F")
        publica(con, 12, ASSOCIACAO, "ASSOCIACAO DOS MUNICIPIOS DO VALE", esfera="N")      # em qualquer esfera


def orgaos(con) -> dict[str, tuple]:
    linhas = con.execute("SELECT cnpj, ibge, tipo, razao, fonte, nome_e_registro_da_receita_discordam FROM orgao")
    return {linha["cnpj"]: tuple(linha)[1:] for linha in linhas}


def publicacoes(con) -> list[dict]:
    return [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY fonte, chave_origem")]


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    povoar(conexao)
    yield conexao
    conexao.close()


@pytest.mark.parametrize("nome, esfera, esperado", [
    ("SERVICO AUTONOMO DE AGUA E ESGOTO DE EXEMPLOPOLIS", "M", "saae"),
    ("Serviço Autônomo de Água e Esgoto", "M", "saae"),
    ("SAAE - EXEMPLOPOLIS", "M", "saae"),
    ("DEPARTAMENTO MUNICIPAL DE AGUA E ESGOTO", "M", "saae"),
    ("SUPERINTENDENCIA DE AGUA E ESGOTOS DA CIDADE", "M", "saae"),
    ("AGUAS DE EXEMPLOPOLIS", "M", "saae"),
    ("SANEAMENTO BASICO DE EXEMPLOPOLIS", "M", "saae"),
    ("SAAE - EXEMPLOPOLIS", "E", None),                                   # só a esfera municipal
    ("SAAE - EXEMPLOPOLIS", None, None),
    ("COMPANHIA DE AGUA E ESGOTO DE EXEMPLOPOLIS", "M", None),            # a companhia fica de fora
    ("EMPRESA MUNICIPAL DE AGUA E SANEAMENTO", "M", None),
    ("AGENCIA REGULADORA DE SERVICOS DE AGUA E ESGOTO", "M", None),       # a agência reguladora fica de fora
    ("FUNDO MUNICIPAL DE SANEAMENTO E AGUAS DE EXEMPLOPOLIS", "M", None),
    ("INSTITUTO DE PREVIDENCIA DOS SERVIDORES MUNICIPAIS", "M", "rpps"),
    ("FUNDO DE PREVIDENCIA SOCIAL DO MUNICIPIO DE EXEMPLOPOLIS", "M", "rpps"),  # o fundo conta como instituto
    ("EXEMPLOPOLIS PREV", "M", "rpps"),
    ("IPREV", "M", "rpps"),
    ("FUNDO DE APOSENTADORIA E PENSOES DOS SERVIDORES", "M", "rpps"),
    ("REGIME PROPRIO DE PREVIDENCIA SOCIAL - RPPS", "M", "rpps"),
    ("INSTITUTO DE PREVIDENCIA DO ESTADO", "E", None),
    ("FUNDACAO DE PREVIDENCIA COMPLEMENTAR DO SERVIDOR", "M", None),
    ("FUNDO MUNICIPAL DE SAUDE", "M", None),
    ("PREVENCAO E DEFESA CIVIL", "M", None),
    ("CONSORCIO INTERMUNICIPAL DE SAUDE DO VALE", "N", "consorcio"),      # o consórcio entra com qualquer esfera
    ("Consórcio Público de Saneamento Básico", "M", "consorcio"),
    ("CONSORCIO DE PREVIDENCIA DOS MUNICIPIOS", "M", "consorcio"),
    ("AGENCIA REGULADORA INTERMUNICIPAL DE SANEAMENTO DO CONSORCIO DO VALE", "M", "consorcio"),  # desde 12/12/2026
    ("ASSOCIACAO DOS MUNICIPIOS DO CONSORCIO DO VALE", "M", "consorcio"),
    ("CONSORCIO PUBLICO DA ASSOCIACAO DOS MUNICIPIOS DO VALE", "N", "consorcio"),   # a palavra consórcio vale antes
    ("ASSOCIACAO DOS MUNICIPIOS DA MICRORREGIAO DO VALE", "M", "associacao_de_municipios"),  # alvo (12/12/2026)
    ("Associação dos Municípios da Microrregião do Vale", "N", "associacao_de_municipios"),  # em qualquer esfera
    ("ASSOCIACAO MINEIRA DE MUNICIPIOS", "N", "associacao_de_municipios"),  # a AMM, com o gentílico no nome
    ("ASSOCIACAO MATOGROSSENSE DOS MUNICIPIOS", "N", "associacao_de_municipios"),
    ("ASSOCIACAO BRASILEIRA DE MUNICIPIOS", "N", "associacao_de_municipios"),
    ("ASSOCIACAO COMERCIAL E INDUSTRIAL DE EXEMPLOPOLIS", "M", None),       # associação que não é de municípios
    ("ASSOCIACAO DE MUNICIPIOS DO ALTO RIO PARDO", "M", "associacao_de_municipios"),
    ("ASSOCIACAO PUBLICA DOS MUNICIPIOS DO VALE", "M", "associacao_de_municipios"),
    ("ASSOCIACAO DAS PREFEITURAS DO VALE", "M", "associacao_de_municipios"),
    ("ASSOCIACAO DOS SERVIDORES MUNICIPAIS", "M", None),                  # associação que não é de municípios
    ("MUNICIPIO DE EXEMPLOPOLIS", "M", None),
    ("", "M", None),
    (None, "M", None),
])
def test_o_tipo_sai_do_nome_e_a_companhia_fica_de_fora(nome, esfera, esperado):
    assert vindo.tipo_pelo_nome(nome, esfera) == esperado


def test_so_contar_diz_quantos_entrariam_e_nao_grava_nada(con):
    antes, publicadas = orgaos(con), publicacoes(con)
    contagem = vindo.incluir(con, so_contar=True)
    assert (contagem["gravou"], contagem["incluidos"]) == (False, 5)
    assert contagem["por_tipo"] == {"saae": 1, "rpps": 1, "consorcio": 2, "associacao_de_municipios": 1}
    assert contagem["fora_do_cadastro_com_publicacao"] == 9
    assert contagem["fora"] == {"sem_cidade_na_publicacao": 1, "cidade_fora_do_mapa": 1, "cnpj_fora_do_formato": 0,
                                "nome_mais_recente_de_outro_tipo": 0}
    assert orgaos(con) == antes and publicacoes(con) == publicadas


def test_os_quatro_tipos_entram_com_a_cidade_e_o_nome_da_publicacao_mais_recente_e_o_resto_fica_como_estava(con):
    antes, publicadas = orgaos(con), publicacoes(con)
    resultado = vindo.incluir(con)
    assert (resultado["gravou"], resultado["incluidos"]) == (True, 5)
    assert resultado["por_tipo"] == {"saae": 1, "rpps": 1, "consorcio": 2, "associacao_de_municipios": 1}
    depois = orgaos(con)
    assert set(depois) - set(antes) == {AGUA, PREVIDENCIA, CONSORCIO, AGENCIA, ASSOCIACAO}
    assert depois[AGUA] == (BH, "saae", NOME_DA_AGUA, "pncp", None)  # a cidade e o nome da publicação de junho
    assert depois[PREVIDENCIA] == (ABAETE, "rpps", "FUNDO DE PREVIDENCIA SOCIAL DO MUNICIPIO DE ABAETE", "pncp", None)
    assert depois[CONSORCIO] == (BH, "consorcio", "CONSORCIO INTERMUNICIPAL DE SAUDE DO VALE", "pncp", None)
    assert depois[AGENCIA] == (BH, "consorcio", "AGENCIA REGULADORA DO CONSORCIO DO VALE", "pncp", None)
    assert depois[ASSOCIACAO] == (BH, "associacao_de_municipios", "ASSOCIACAO DOS MUNICIPIOS DO VALE", "pncp", None)
    assert {cnpj: depois[cnpj] for cnpj in antes} == antes  # quem já estava no cadastro não foi regravado
    assert depois[AGUA_NO_CADASTRO][1:3] == ("autarquia", "SAAE ANTIGO")
    assert publicacoes(con) == publicadas                   # nenhuma linha da publicacao foi tocada
    assert con.execute("SELECT atualizado_em FROM orgao WHERE cnpj = %s", (AGUA,)).fetchone()[0] is not None

    de_novo = vindo.incluir(con)                            # rodar de novo não inclui nem regrava nada
    assert (de_novo["incluidos"], de_novo["fora_do_cadastro_com_publicacao"]) == (0, 4)
    assert orgaos(con) == depois


def test_a_fatia_de_cnpj_limita_quem_entra_e_o_pedido_torto_e_recusado(con):
    so_o_meio = vindo.incluir(con, cnpj_de="4", cnpj_ate="5")
    assert (so_o_meio["incluidos"], so_o_meio["por_tipo"]["rpps"]) == (1, 1)
    assert so_o_meio["fatia"] == {"cnpj_de": "4", "cnpj_ate": "5"}
    assert set(orgaos(con)) == {PREFEITURA, AGUA_NO_CADASTRO, PREVIDENCIA}
    for pedido in ({"so_contar": "sim"}, {"cnpj_de": 123}, {"cnpj_ate": ""}, {"cnpj_de": "1" * 15}):
        with pytest.raises(PedidoInvalido):
            vindo.incluir(con, **pedido)


def test_o_orgao_que_entra_no_cadastro_entre_a_leitura_e_a_gravacao_nao_e_regravado(con, monkeypatch):
    achado = vindo.a_incluir(con)
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES (%s, %s, 'autarquia', 'VEIO DA RECEITA', "
                    "'receita_2026-10')", (AGUA, ABAETE))
    monkeypatch.setattr(vindo, "a_incluir", lambda con, cnpj_de=None, cnpj_ate=None: achado)
    resultado = vindo.incluir(con)
    assert (resultado["incluidos"], resultado["por_tipo"]["saae"]) == (4, 0)
    assert orgaos(con)[AGUA] == (ABAETE, "autarquia", "VEIO DA RECEITA", "receita_2026-10", None)


def test_a_lambda_banco_conta_e_inclui_os_orgaos_vindos_de_contrato(na_banco):
    assert "orgaos.incluir_os_vindos_de_contrato" in banco.OPERACOES
    dono = db.conectar("venda", na_banco)
    povoar(dono)
    contagem = banco.handler({"op": "orgaos.incluir_os_vindos_de_contrato", "so_contar": True}, None)
    assert contagem["ok"] is True and contagem["resultado"]["incluidos"] == 5
    assert set(orgaos(dono)) == {PREFEITURA, AGUA_NO_CADASTRO}
    gravacao = banco.handler({"op": "orgaos.incluir_os_vindos_de_contrato"}, None)
    assert gravacao["ok"] is True and gravacao["resultado"]["por_tipo"] == {"saae": 1, "rpps": 1, "consorcio": 2,
                                                                              "associacao_de_municipios": 1}
    assert set(orgaos(dono)) == {PREFEITURA, AGUA_NO_CADASTRO, AGUA, PREVIDENCIA, CONSORCIO, AGENCIA, ASSOCIACAO}
    assert banco.handler({"op": "orgaos.incluir_os_vindos_de_contrato", "so_contar": "sim"}, None)["ok"] is False
    with pytest.raises(EventoInvalido):
        banco.executar(dono, "orgaos.incluir_os_vindos_de_contrato", {"tipo": "saae"})
    dono.close()


def test_o_usuario_restrito_da_nuvem_inclui_o_orgao_e_nao_toca_na_publicacao(url_carga):
    url, _ = url_carga  # a URL do usuário restrito e o esquema das visões, que este teste não usa
    restrito = db.conectar_restrito("venda", url)
    try:
        povoar(restrito)
        publicadas = publicacoes(restrito)
        assert vindo.incluir(restrito)["incluidos"] == 5
        assert orgaos(restrito)[AGUA] == (BH, "saae", NOME_DA_AGUA, "pncp", None)
        assert publicacoes(restrito) == publicadas
    finally:
        restrito.close()
