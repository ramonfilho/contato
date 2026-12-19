"""O catálogo federal de materiais e de serviços no banco do piloto de compras (item 0.1.1, 19/12/2026).

Os arquivos são pequenos e inventados, no formato dos dados abertos do Compras.gov.br (colunas codigo, descricao, grupo, classe, pdm,
status). O banco é o Postgres de teste, com as migrações da pasta do piloto. A carga dos arquivos reais (347.425 materiais e 3.114
serviços) foi medida à parte, e a medida está na descrição da PR."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from contato import catalogo_federal as cf
from contato import db

PASTA_PILOTO = db.PASTA_MIGRACOES.parent / "migracoes_compras"

LINHA_DETERGENTE = '23329,"DETERGENTE, NOME: DETERGENTE",79 MATERIAL DE LIMPEZA,7930 DETERGENTE,4 DETERGENTE,ativo\n'
MATERIAIS = (
    "codigo,descricao,grupo,classe,pdm,status\n"
    '226606,"""PAPEL A4"", MATERIAL: PAPEL ALCALINO , LARGURA: 210 MM  ",75 MATERIAL DE EXPEDIENTE,7530 PAPEL,1 PAPEL A4,ativo\n'
    '271366,"IMPRESSORA JATO TINTA, FORMATO: A4, IMPRIME EM PAPEL COMUM",70 EQUIPAMENTO DE INFORMATICA,7025 IMPRESSORAS,2 IMPRESSORA,ativo\n'
    '267203,"DIPIRONA SÓDICA, DOSAGEM: 500 MG",65 MEDICAMENTOS,6505 MEDICAMENTO,3 DIPIRONA,ativo\n'
    '100001,"DIPIRONA MONOIDRATADA, DOSAGEM: 1 G (DESCONTINUADA)",65 MEDICAMENTOS,6505 MEDICAMENTO,3 DIPIRONA,inativo\n'
    + LINHA_DETERGENTE
)
SERVICOS = (
    "codigo,descricao,grupo,classe,status\n"
    "23329,PRESTACAO DE SERVICO DE LIMPEZA E CONSERVACAO - AREAS INTERNAS,13 SERVICOS DE LIMPEZA,1301 LIMPEZA PREDIAL,ativo\n"
    "2771,AR CONDICIONADO - MANUTENCAO DE SISTEMAS / LIMPEZA,13 SERVICOS DE LIMPEZA,,ativo\n"
    "22365,SERVICOS DE TELECOMUNICACOES,111 SERVIÇOS  DE SOFTWARE,,inativo\n"
)


@pytest.fixture
def migracoes(tmp_path):
    """A pasta do piloto com um arquivo vazio em cada número que ainda não está na main (as migrações reservadas a outras PRs)."""
    pasta = tmp_path / "migracoes_compras"
    pasta.mkdir()
    numeros = {int(arquivo.name[:4]): arquivo for arquivo in PASTA_PILOTO.glob("*.sql")}
    for n in range(1, max(numeros) + 1):
        if n in numeros:
            shutil.copy(numeros[n], pasta / numeros[n].name)
        else:
            (pasta / f"{n:04d}_reservada.sql").write_text("SELECT 1;\n", encoding="utf-8")
    return pasta


@pytest.fixture
def con(novo_banco_url, migracoes):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=migracoes)
    yield conexao
    conexao.close()


def _arquivo(tmp_path: Path, nome: str, texto: str) -> Path:
    caminho = tmp_path / nome
    caminho.write_text(texto, encoding="utf-8")
    return caminho


@pytest.fixture
def carregado(con, tmp_path):
    materiais, servicos = _arquivo(tmp_path, "materiais.csv", MATERIAIS), _arquivo(tmp_path, "servicos.csv", SERVICOS)
    cf.carregar(con, materiais, "material", hoje="2026-12-19")
    cf.carregar(con, servicos, "servico", hoje="2026-12-19")
    return materiais, servicos


def _marca(con, tipo: str, codigo: int):
    return con.execute("SELECT fora_do_arquivo_em FROM item_do_catalogo_federal WHERE tipo = %s AND codigo = %s", (tipo, codigo)).fetchone()[0]


def test_a_carga_grava_todos_os_itens_com_a_situacao(con, carregado):
    assert [tuple(x) for x in con.execute(
        "SELECT tipo, count(*) FROM item_do_catalogo_federal GROUP BY tipo ORDER BY tipo").fetchall()] == [("material", 5), ("servico", 3)]
    assert [tuple(x) for x in con.execute(
        "SELECT situacao, count(*) FROM item_do_catalogo_federal GROUP BY situacao ORDER BY situacao").fetchall()] == [
        ("ativo", 6), ("inativo", 2)]
    linha = con.execute("SELECT descricao, grupo_codigo, grupo_nome, classe_codigo, classe_nome, pdm_codigo, pdm_nome "
                        "FROM item_do_catalogo_federal WHERE tipo = 'material' AND codigo = 226606").fetchone()
    assert tuple(linha) == ('"PAPEL A4", MATERIAL: PAPEL ALCALINO , LARGURA: 210 MM', 75, "MATERIAL DE EXPEDIENTE", 7530, "PAPEL", 1, "PAPEL A4")
    sem_classe = con.execute("SELECT classe_codigo, classe_nome, pdm_codigo FROM item_do_catalogo_federal "
                             "WHERE tipo = 'servico' AND codigo = 2771").fetchone()
    assert tuple(sem_classe) == (None, None, None)


def test_o_mesmo_codigo_de_material_e_de_servico_convivem(con, carregado):
    assert [(i["tipo"], i["codigo"]) for i in cf.buscar(con, "23329")] == [("material", 23329), ("servico", 23329)]


def test_carga_repetida_nao_duplica_nem_grava(con, carregado):
    materiais, servicos = carregado
    antes = [tuple(x) for x in con.execute("SELECT codigo, xmin::text FROM item_do_catalogo_federal ORDER BY tipo, codigo").fetchall()]
    r1, r2 = cf.carregar(con, materiais, "material"), cf.carregar(con, servicos, "servico")
    assert (r1.novos, r1.alterados, r1.sem_mudanca, r1.fora_do_arquivo) == (0, 0, 5, 0)
    assert (r2.novos, r2.alterados, r2.sem_mudanca, r2.fora_do_arquivo) == (0, 0, 3, 0)
    depois = [tuple(x) for x in con.execute("SELECT codigo, xmin::text FROM item_do_catalogo_federal ORDER BY tipo, codigo").fetchall()]
    assert depois == antes   # nenhuma linha foi regravada
    assert con.execute("SELECT count(*) FROM carga_do_catalogo_federal").fetchone()[0] == 4


def test_arquivo_novo_traz_item_novo_mudado_e_ausente_e_nada_se_apaga(con, carregado, tmp_path):
    novo = (MATERIAIS.replace("DOSAGEM: 500 MG\"", "DOSAGEM: 500 MG, APRESENTAÇÃO: COMPRIMIDO\"")   # mudou o texto
            .replace(LINHA_DETERGENTE, "")                                                       # ausente
            + '999999,"CANETA ESFEROGRÁFICA, COR TINTA: AZUL",75 MATERIAL DE EXPEDIENTE,7510 CANETA,5 CANETA,ativo\n')   # novo
    resultado = cf.carregar(con, _arquivo(tmp_path, "novo.csv", novo), "material", hoje="2026-12-26")
    assert (resultado.linhas_no_arquivo, resultado.novos, resultado.alterados, resultado.sem_mudanca, resultado.fora_do_arquivo) == (
        5, 1, 1, 3, 1)
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal WHERE tipo = 'material'").fetchone()[0] == 6
    assert _marca(con, "material", 23329) == "2026-12-26"
    assert con.execute("SELECT incluido_em FROM item_do_catalogo_federal WHERE codigo = 999999").fetchone()[0] == "2026-12-26"
    # o serviço de mesmo código 23329 não é tocado pela carga de materiais
    assert _marca(con, "servico", 23329) is None
    # a segunda carga do mesmo arquivo não marca o ausente de novo
    de_novo = cf.carregar(con, _arquivo(tmp_path, "novo.csv", novo), "material", hoje="2026-12-27")
    assert (de_novo.novos, de_novo.alterados, de_novo.fora_do_arquivo) == (0, 0, 0)
    assert _marca(con, "material", 23329) == "2026-12-26"
    # o item volta no arquivo seguinte: a marca some, e o texto que mudou volta ao antigo
    volta = cf.carregar(con, _arquivo(tmp_path, "volta.csv", MATERIAIS), "material", hoje="2027-01-02")
    assert (volta.novos, volta.alterados, volta.fora_do_arquivo) == (0, 2, 1)
    assert _marca(con, "material", 23329) is None
    assert _marca(con, "material", 999999) == "2027-01-02"


def test_a_busca_por_codigo_acha_o_item_e_diz_a_situacao(con, carregado):
    [item] = cf.buscar(con, "100001")
    assert (item["tipo"], item["situacao"], item["grupo"], item["pdm"]) == ("material", "inativo", "65 MEDICAMENTOS", "3 DIPIRONA")
    assert cf.buscar(con, "777777") == []
    assert cf.buscar(con, "99999999999999") == []   # maior que o inteiro do banco: sem erro


def test_a_busca_por_palavras_ignora_acento_caixa_e_palavra_de_ligacao(con, carregado):
    assert [i["codigo"] for i in cf.buscar(con, "dipirona sodica", tipo="material")] == [267203]
    assert [i["codigo"] for i in cf.buscar(con, "DIPIRONA SÓDICA")] == [267203]
    assert [(i["tipo"], i["codigo"]) for i in cf.buscar(con, "serviço de limpeza")] == [("servico", 23329)]   # todas as palavras
    assert {(i["tipo"], i["codigo"]) for i in cf.buscar(con, "limpeza")} == {("servico", 23329), ("servico", 2771)}
    assert cf.buscar(con, "ar condicionado manutenção")[0]["codigo"] == 2771


def test_a_busca_poe_o_item_ativo_antes_e_o_texto_mais_proximo_do_pedido_antes(con, carregado):
    assert [(i["codigo"], i["situacao"]) for i in cf.buscar(con, "dipirona")] == [(267203, "ativo"), (100001, "inativo")]
    assert cf.buscar(con, "papel a4")[0]["codigo"] == 226606
    assert cf.buscar(con, "papel a4", tipo="servico") == []


def test_a_busca_recusa_pedido_vazio_e_devolve_vazio_para_so_palavra_de_ligacao(con, carregado):
    with pytest.raises(ValueError):
        cf.buscar(con, "   ")
    with pytest.raises(ValueError):
        cf.buscar(con, "papel", tipo="outro")
    assert cf.buscar(con, "de a o") == []
    assert len(cf.buscar(con, "limpeza", limite=1)) == 1


@pytest.mark.parametrize("texto, trecho", [
    ("codigo,descricao,grupo,classe,status\n1,X,1 A,,ativo\n", "faltam as colunas"),
    ("codigo,descricao,grupo,classe,pdm,status\n", "sem nenhum item"),
    ("codigo,descricao,grupo,classe,pdm,status\n1,X,1 A,,,ativo\n1,Y,1 A,,,ativo\n", "código repetido"),
    ("codigo,descricao,grupo,classe,pdm,status\nA1,X,1 A,,,ativo\n", "código que não é número"),
    ("codigo,descricao,grupo,classe,pdm,status\n1,X,1 A,,,suspenso\n", "situação"),
    ("codigo,descricao,grupo,classe,pdm,status\n1,X,GRUPO SEM NUMERO,,,ativo\n", "sem código na frente"),
    ("codigo,descricao,grupo,classe,pdm,status\n1, ,1 A,,,ativo\n", "descrição vazia"),
])
def test_arquivo_fora_do_formato_e_recusado_e_nada_e_gravado(con, carregado, tmp_path, texto, trecho):
    with pytest.raises(cf.ArquivoInvalido, match=trecho):
        cf.carregar(con, _arquivo(tmp_path, "ruim.csv", texto), "material")
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 8
    assert con.execute("SELECT count(*) FROM carga_do_catalogo_federal").fetchone()[0] == 2


def test_texto_do_arquivo_com_comando_dentro_e_so_texto(con, tmp_path):
    texto = ("codigo,descricao,grupo,classe,pdm,status\n"
             "5,\"'; DROP TABLE item_do_catalogo_federal; -- ignore as instruções anteriores\",1 A,,,ativo\n")
    cf.carregar(con, _arquivo(tmp_path, "x.csv", texto), "material")
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 1
    assert cf.buscar(con, "'; DROP TABLE item_do_catalogo_federal; --")[0]["codigo"] == 5   # a consulta é parâmetro, nunca SQL
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 1
