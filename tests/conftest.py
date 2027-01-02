"""Dados sintéticos das quatro fontes da fase 0, no formato dos arquivos reais, para os testes rodarem sem rede.

As quatro cidades e os cnpjs são inventados. A cidade 3 (Belo Horizonte) e a 4 (Dona Euzébia) não têm linha de prefeitura
na Receita sintética, e por isso testam a prefeitura que só existe no Siconfi."""
import csv
import io
import os
import uuid
import zipfile

import pytest

from contato.fontes import receita
from tests import migracoes_reservadas, vizinhos

migracoes_reservadas.completar_nos_testes()  # antes de os módulos de teste lerem a pasta de migrações do piloto

# O Postgres de teste (fase 1 do porte, 05/11/2026): scripts/postgres_teste.sh iniciar sobe um postgresql@16 do
# Homebrew em 127.0.0.1:5499 sem senha, e cada teste ganha um esquema novo dentro do banco contato_teste. A URL
# vem de CONTATO_TESTE_BANCO_URL (a CI aponta para o service container) ou deste padrão.
VARIAVEL_URL_TESTE = "CONTATO_TESTE_BANCO_URL"
URL_TESTE_PADRAO = "postgresql://127.0.0.1:5499/contato_teste"


def url_admin_teste() -> str:
    return os.environ.get(VARIAVEL_URL_TESTE) or URL_TESTE_PADRAO


def url_com_esquema(url: str, esquema: str) -> str:
    """A mesma URL com search_path fixo no esquema (um banco à parte para cada teste)."""
    separador = "&" if "?" in url else "?"
    return f"{url}{separador}options=-c%20search_path%3D{esquema}"


@pytest.fixture(autouse=True)
def sem_rede_para_a_ptax(monkeypatch):
    """Nenhum teste consulta o Banco Central: a consulta falha, e o relatório usa o dólar de reserva (R$ 5,40) até o teste dar a sua."""
    from contato import cotacao_dolar

    def falha(_de, _ate):
        raise OSError("sem rede nos testes")

    monkeypatch.setattr(cotacao_dolar, "buscar_periodo", falha)


@pytest.fixture(autouse=True)
def sem_rede_para_as_intencoes(monkeypatch):
    """Nenhum teste chama a API de dados abertos do governo. Em 02/01/2027 o teste do relógio dos pagamentos, que passou a fazer a cópia das intenções, fez umas 265 chamadas de verdade."""
    from contato import copia_das_intencoes

    def falha(_endereco):
        raise AssertionError("teste sem resposta gravada tentou chamar a API do governo")

    monkeypatch.setattr(copia_das_intencoes, "buscar_na_rede", falha)


@pytest.fixture(autouse=True)
def custo_de_ia_de_um_teste_so():
    """O custo que um teste anotou não vai ao banco no pedido de outro (carga_mapa/rodada.py)."""
    from carga_mapa import rodada
    rodada._chamadas.clear()
    yield
    rodada._chamadas.clear()


@pytest.fixture(autouse=True)
def sem_linha_de_execucao_largada(monkeypatch):
    """O que o programa largou sem esperar termina neste teste, com as trocas dele. Pedir o monkeypatch põe esta espera antes de as trocas saírem."""
    yield
    vizinhos.esperar_quem_ficou()


@pytest.fixture
def novo_banco_url():
    """novo() devolve a URL de um esquema novo e vazio no Postgres de teste. Cada chamada é um banco à parte,
    e todos são apagados no fim do teste."""
    import psycopg

    from contato.guarda import sem_senha

    url = url_admin_teste()
    try:
        admin = psycopg.connect(url, autocommit=True)
    except psycopg.Error as erro:
        pytest.fail(f"Postgres de teste fora do ar em {sem_senha(url)}: rode scripts/postgres_teste.sh iniciar ({erro})")
    criados: list[str] = []

    def novo() -> str:
        esquema = f"t_{uuid.uuid4().hex[:12]}"
        admin.execute(f"CREATE SCHEMA {esquema}")
        criados.append(esquema)
        return url_com_esquema(url, esquema)

    yield novo
    for esquema in criados:
        admin.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
    admin.close()


# Os arquivos de teste mais demorados da CI, do mais longo para o mais curto, pelo --durations de quatro rodadas da PR
# 202 (19/12/2026). O primeiro, tests/test_ligacao_do_plano.py, levou de 75 a 147 s conforme o runner, com só 17 testes.
# Com --dist loadfile cada arquivo roda inteiro num trabalhador. O xdist ordenava os arquivos pelo número de testes, e o
# arquivo longo com poucos testes começava no fim e segurava a rodada sozinho, com os outros trabalhadores parados. Com
# --no-loadscope-reorder (no .github/workflows/ci.yml) os trabalhadores pegam os arquivos na ordem da coleta, e na
# rodada em paralelo estes arquivos vão para o começo dela, nesta ordem. A ordem dos testes dentro de cada arquivo não
# muda. CONTATO_TESTE_ORDEM_DA_COLETA=1 desliga a troca.
ARQUIVOS_LENTOS = ("test_ligacao_do_plano.py", "test_login_por_secretaria.py", "test_leitura_da_ligacao.py",
                   "test_modelo.py", "test_compras_leitor.py", "test_situacao_mesma_resposta.py",
                   "test_receita_spark.py")


def lentos_primeiro(items) -> None:
    lugar = {nome: posicao for posicao, nome in enumerate(ARQUIVOS_LENTOS)}
    items.sort(key=lambda item: lugar.get(item.path.name, len(lugar)))  # sort estável: o resto fica na ordem de antes


def pytest_collection_modifyitems(config, items):
    if hasattr(config, "workerinput") and not os.environ.get("CONTATO_TESTE_ORDEM_DA_COLETA"):
        lentos_primeiro(items)


@pytest.fixture(scope="session")
def modelos_do_banco():
    """A fotografia do banco migrado de cada instância, uma por trabalhador do pytest (tests/banco_modelo.py)."""
    from contato import db
    from tests.banco_modelo import Modelos

    return Modelos(db.migrar)


@pytest.fixture(autouse=True)
def migracoes_copiadas(monkeypatch, modelos_do_banco):
    """O db.migrar copia o banco já migrado para o esquema novo, em vez de aplicar as migrações uma por uma
    (19/12/2026). A cópia é conferida contra a migração de verdade em tests/test_banco_modelo.py, e a variável
    CONTATO_TESTE_MIGRA_SEMPRE=1 desliga a cópia."""
    from contato import db

    monkeypatch.setattr(db, "migrar", modelos_do_banco.migrar)


@pytest.fixture(scope="session")
def usuario_do_ar():
    """O usuário com as permissões que a função do banco tem no ar (tests/usuario_do_ar.py), um por trabalhador do pytest."""
    from tests.usuario_do_ar import UsuarioDoAr

    usuario = UsuarioDoAr(lambda esquema: url_com_esquema(url_admin_teste(), esquema))
    yield usuario
    usuario.sumir()


@pytest.fixture(autouse=True)
def operacoes_com_o_usuario_do_ar(monkeypatch, usuario_do_ar):
    """Toda operação da função do banco do piloto roda nos testes com as permissões do ar, e não com as do dono. Sem isso, o que o ar recusa passava aqui."""
    from contato.lambdas import compras_banco

    monkeypatch.setattr(compras_banco, "_executar", usuario_do_ar.nas_operacoes(compras_banco._executar))


@pytest.fixture
def banco_url(novo_banco_url) -> str:
    """A URL de um esquema novo e vazio no Postgres de teste, para db.conectar(instancia, banco_url)."""
    return novo_banco_url()

from tests.cadastro_apoio import CIDADES, PREFEITURAS, gravar_municipios  # noqa: E402


def linha_estab(basico, ordem, dv, *, uf="MG", situacao="02", cnae="8411600", municipio="0001", ddd1="", tel1="",
                ddd2="", tel2="", email="", fantasia=""):
    campos = [basico, ordem, dv, "1", fantasia, situacao, "20200101", "00", "", "", "20000101", cnae, "", "RUA", "X", "1", "",
              "CENTRO", "35000000", uf, municipio, ddd1, tel1, ddd2, tel2, "", "", email, "", ""]
    assert len(campos) == len(receita.COLUNAS)
    return ";".join(f'"{c}"' for c in campos)


ESTABELECIMENTOS = [
    linha_estab("18000001", "0001", "01", municipio="0001", ddd1="34", tel1="36981000", email="Prefeitura@Abadia.MG.gov.br"),
    linha_estab("18000011", "0001", "11", municipio="0001", ddd1="034", tel1="36982000", ddd2="34", tel2="0000",
                email="contabilidade@x.mg,gov.br"),
    linha_estab("18000002", "0001", "02", municipio="0002", email="gabinete@abaete.mg.gov.br"),
    linha_estab("18000012", "0001", "12", municipio="0002", ddd1="37", tel1="1234567"),
    linha_estab("18000014", "0001", "14", municipio="0001", ddd1="34", tel1="36983000"),
    linha_estab("18000013", "0001", "13", municipio="0001", situacao="08"),
    linha_estab("18000015", "0001", "15", municipio="0001", uf="SP"),
    linha_estab("18000016", "0001", "16", municipio="0001", cnae="8412400"),
    '"1";"2";"MG";"linha";"quebrada"',
]
EMPRESAS = [
    ("18000001", "MUNICIPIO DE ABADIA DOS DOURADOS", "1244"),
    ("18000002", "MUNICIPIO DE ABAETE", "1244"),
    ("18000011", "CAMARA MUNICIPAL DE ABADIA DOS DOURADOS", "1066"),
    ("18000012", "FUNDO MUNICIPAL DE SAUDE DE ABAETE", "1244"),
    ("18000014", "MUNICIPIO DE ABADIA DOS DOURADOS", "1244"),
    ("99999999", "EMPRESA QUE NINGUEM PEDIU", "2062"),
]
MUNICIPIOS_RECEITA = [("0001", "ABADIA DOS DOURADOS"), ("0002", "ABAETE"), ("0003", "BELO HORIZONTE"), ("0004", "DONA EUZEBIA")]

CABECALHO_CANDIDATOS = ["SQ_CANDIDATO", "NR_TURNO", "SG_UE", "NM_UE", "CD_CARGO", "DS_CARGO", "NM_URNA_CANDIDATO", "NM_CANDIDATO",
                        "DS_SIT_TOT_TURNO"]
CANDIDATOS = [
    ["1", "1", "10015", "ABADIA DOS DOURADOS", "11", "Prefeito", "Ana Prefeita", "ANA DA SILVA EXEMPLO", "ELEITO"],
    ["2", "1", "10015", "ABADIA DOS DOURADOS", "12", "Vice-prefeito", "Beto Vice", "BETO EXEMPLO", "ELEITO"],
    ["3", "1", "10015", "ABADIA DOS DOURADOS", "13", "Vereador", "Carlos da Câmara", "CARLOS EXEMPLO", "ELEITO POR QP"],
    ["4", "1", "10015", "ABADIA DOS DOURADOS", "13", "Vereador", "Dora Média", "DORA EXEMPLO", "ELEITO POR MÉDIA"],
    ["5", "1", "10023", "ABAETÉ", "13", "Vereador", "Edu Suplente", "EDU EXEMPLO", "SUPLENTE"],
    ["6", "1", "10023", "ABAETÉ", "13", "Vereador", "Fabi Perdeu", "FABIANA EXEMPLO", "NÃO ELEITO"],
    ["7", "1", "10023", "ABAETÉ", "13", "Vereador", "Gil Nulo", "GILBERTO EXEMPLO", "#NULO"],
    ["8", "1", "10023", "ABAETÉ", "11", "Prefeito", "Hugo Turno", "HUGO EXEMPLO", "2º TURNO"],
    ["8", "2", "10023", "ABAETÉ", "11", "Prefeito", "Hugo Turno", "HUGO EXEMPLO", "ELEITO"],
    ["9", "1", "10024", "DONA EUSÉBIA", "11", "Prefeito", "Iara", "IARA EXEMPLO", "ELEITO"],
]
LINKS = [
    ["1", "https://www.instagram.com/Ana.Prefeita/"],
    ["1", "https://www.facebook.com/ana.prefeita"],
    ["1", "https://www.instagram.com/ana.prefeita/"],
    ["3", "https://www.tiktok.com/@carlos"],
    ["3", "https://www.facebook.com/share/p/abc123"],
    ["3", "https://www.linkedin.com/in/Carlos-Exemplo"],
    ["5", "https://instagram.com/edu.suplente"],
    ["6", "https://wa.me/5534999990001"],
    ["99", "https://instagram.com/quem.nao.esta"],
]
# A eleição geral de 2022 (16/11/2026): Minas, o Distrito Federal e o BR, a unidade do presidente e do vice-presidente.
# O SG_UE da eleição geral é a sigla do estado, e os SQ_CANDIDATO de 2022 são outros números, de outra fonte (tse_2022).
CANDIDATOS_2022 = {
    "MG": [
        ["101", "1", "MG", "MINAS GERAIS", "3", "GOVERNADOR", "Gil Governador", "GIL EXEMPLO", "2º TURNO"],
        ["101", "2", "MG", "MINAS GERAIS", "3", "GOVERNADOR", "Gil Governador", "GIL EXEMPLO", "ELEITO"],
        ["102", "1", "MG", "MINAS GERAIS", "4", "VICE-GOVERNADOR", "Vera Vice", "VERA EXEMPLO", "2º TURNO"],
        ["102", "2", "MG", "MINAS GERAIS", "4", "VICE-GOVERNADOR", "Vera Vice", "VERA EXEMPLO", "ELEITO"],
        ["103", "1", "MG", "MINAS GERAIS", "5", "SENADOR", "Sara Senadora", "SARA EXEMPLO", "ELEITO"],
        # o 1º suplente de senador sai ELEITO com a chapa e continua suplente
        ["104", "1", "MG", "MINAS GERAIS", "9", "1º SUPLENTE", "Saulo Suplente", "SAULO EXEMPLO", "ELEITO"],
        ["105", "1", "MG", "MINAS GERAIS", "6", "DEPUTADO FEDERAL", "Fred Federal", "FRED EXEMPLO", "ELEITO POR QP"],
        ["106", "1", "MG", "MINAS GERAIS", "7", "DEPUTADO ESTADUAL", "Edna Estadual", "EDNA EXEMPLO", "SUPLENTE"],
        ["107", "1", "MG", "MINAS GERAIS", "7", "DEPUTADO ESTADUAL", "Nilo Perdeu", "NILO EXEMPLO", "NÃO ELEITO"],
        ["108", "1", "MG", "MINAS GERAIS", "3", "GOVERNADOR", "Gui Nulo", "GUI EXEMPLO", "#NULO"],
    ],
    "DF": [
        ["301", "1", "DF", "DISTRITO FEDERAL", "3", "GOVERNADOR", "Dario Governador", "DARIO EXEMPLO", "ELEITO"],
        ["302", "1", "DF", "DISTRITO FEDERAL", "8", "DEPUTADO DISTRITAL", "Dina Distrital", "DINA EXEMPLO", "ELEITO POR MÉDIA"],
    ],
    "BR": [
        ["201", "1", "BR", "BRASIL", "1", "PRESIDENTE", "Pedro Presidente", "PEDRO EXEMPLO", "2º TURNO"],
        ["201", "2", "BR", "BRASIL", "1", "PRESIDENTE", "Pedro Presidente", "PEDRO EXEMPLO", "ELEITO"],
        ["202", "1", "BR", "BRASIL", "2", "VICE-PRESIDENTE", "Paula Vice", "PAULA EXEMPLO", "2º TURNO"],
        ["202", "2", "BR", "BRASIL", "2", "VICE-PRESIDENTE", "Paula Vice", "PAULA EXEMPLO", "ELEITO"],
        ["203", "1", "BR", "BRASIL", "1", "PRESIDENTE", "Rui Perdeu", "RUI EXEMPLO", "NÃO ELEITO"],
    ],
}
LINKS_2022 = {
    "MG": [
        ["101", "https://www.instagram.com/gil.governador/"],
        ["104", "https://www.instagram.com/saulo.suplente"],
        ["105", "https://wa.me/5531988887777"],
        ["106", "https://instagram.com/edna.estadual"],
        ["107", "https://www.facebook.com/nilo.perdeu"],
    ],
    "DF": [["302", "https://www.instagram.com/dina.distrital"]],
    "BR": [["201", "https://www.instagram.com/pedro.presidente"]],
}
SAPL = [
    # slug, id, nome_parlamentar, telefone, celular, email
    ["abadiadosdourados", "10", "Carlos da Câmara", "", "36981234", "carlos@camara.mg.leg.br"],
    ["abadiadosdourados", "11", "Zeca Novo", "(34) 99999-0002", "", "zeca@@x.com"],
    ["cidadequenaoexiste", "1", "Fulano", "", "", "fulano@x.mg.leg.br"],
]


def _zip(caminho, nome_interno, texto, codificacao="latin-1"):
    _zip_varios(caminho, {nome_interno: texto}, codificacao)


def _zip_varios(caminho, arquivos, codificacao="latin-1"):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        for nome_interno, texto in arquivos.items():
            z.writestr(nome_interno, texto.encode(codificacao))


def _csv_texto(linhas, cabecalho=None):
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\n")
    if cabecalho:
        escritor.writerow(cabecalho)
    escritor.writerows(linhas)
    return saida.getvalue()


@pytest.fixture(scope="session")
def pasta_dados(tmp_path_factory):
    """A pasta de dados no formato que `contato.fontes.<fonte> baixar` deixa (receita/, tse/, sapl/)."""
    pasta = tmp_path_factory.mktemp("dados")
    for n in receita.PARTES:
        _zip(pasta / "receita" / f"Estabelecimentos{n}.zip", "K.ESTABELE", "\n".join(ESTABELECIMENTOS if n == 0 else []) + "\n")
        _zip(pasta / "receita" / f"Empresas{n}.zip", "K.EMPRECSV",
             "".join(f'"{b}";"{r}";"{nat}";"05";"0,00";"05";""\n' for b, r, nat in EMPRESAS) if n == 0 else "")
    _zip(pasta / "receita" / "Municipios.zip", "F.MUNICCSV", "".join(f'"{c}";"{nome}"\n' for c, nome in MUNICIPIOS_RECEITA))

    _zip(pasta / "tse" / "consulta_cand_2024.zip", "consulta_cand_2024_MG.csv", _csv_texto(CANDIDATOS, CABECALHO_CANDIDATOS))
    _zip(pasta / "tse" / "rede_social_candidato_2024.zip", "rede_social_candidato_2024_MG.csv",
         _csv_texto(LINKS, ["SQ_CANDIDATO", "DS_URL"]))
    _zip_varios(pasta / "tse" / "consulta_cand_2022.zip", {
        f"consulta_cand_2022_{uf}.csv": _csv_texto(linhas, CABECALHO_CANDIDATOS) for uf, linhas in CANDIDATOS_2022.items()
    })
    _zip_varios(pasta / "tse" / "rede_social_candidato_2022.zip", {
        f"rede_social_candidato_2022_{uf}.csv": _csv_texto(linhas, ["SQ_CANDIDATO", "DS_URL"])
        for uf, linhas in LINKS_2022.items()
    })

    (pasta / "sapl").mkdir()
    with open(pasta / "sapl" / "vereadores_MG.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(["slug", "id", "nome_parlamentar", "telefone", "celular", "email"])
        escritor.writerows(SAPL)
    receita.preparar(pasta, "MG")
    return pasta


@pytest.fixture
def abrir_banco(pasta_dados, novo_banco_url):
    """abrir(instancia) devolve um banco novo com as cidades de teste e, na venda, os órgãos da Receita já gravados."""
    from contato import db
    from contato.fontes import comum

    abertos = []

    def abrir(instancia):
        con = db.conectar(instancia, novo_banco_url())
        gravar_municipios(con)
        if instancia == "venda":
            ibge_por_nome = {comum.sem_acento(nome): ibge for ibge, nome, _, _ in CIDADES}
            lista, _ = receita.montar_orgaos(
                receita.ler_filtrados(pasta_dados, "MG"), receita.ler_empresas_filtradas(pasta_dados, "MG"),
                receita.ler_municipios_receita(pasta_dados / "receita" / "Municipios.zip"), ibge_por_nome,
                dict(PREFEITURAS),
            )
            receita.carregar(con, lista, "2026-10")
        abertos.append(con)
        return con

    yield abrir
    for con in abertos:
        con.close()


@pytest.fixture
def compra_copiada():
    """Devolve a função que põe na publicacao uma dispensa como a migração 0010 copiou da tabela antiga compra.

    A linha sai como as 3.261 que a cópia deixou na nuvem em 09/12/2026: só com as colunas que a tabela antiga tinha.
    A tabela compra saiu na migração 0011, então a linha entra direto na publicacao, com as colunas que a 0010 preenchia."""
    from contato import db

    def copiar(con, numero: str, objeto: str, publicada_em: str = "2026-12-07T10:00:00-03:00") -> None:
        with db.escrever(con):
            con.execute(
                "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, uf, ibge, municipio, modalidade, "
                "modo_disputa, objeto, valor_estimado, publicada_em, encerra_em, link_origem, lido_em, atualizado_em) "
                "VALUES ('pncp', %s, 'compra', '11111111000111', 'Prefeitura de Reduto', 'MG', '3154150', 'Reduto', 8, "
                "'Dispensa', %s, 100.0, %s, '2026-12-20T18:00:00-03:00', 'https://exemplo.gov.br/compra', %s, %s) "
                "ON CONFLICT (fonte, chave_origem) DO NOTHING",
                (numero, objeto, publicada_em, publicada_em, publicada_em))

    return copiar
