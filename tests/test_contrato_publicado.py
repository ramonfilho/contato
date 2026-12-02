"""Os contratos de cada cidade (migração 0006, proposta de 02/12/2026).

O critério do Ramon, 02/12/2026: "Construir um lugar no banco para guardar os contratos de cada cidade, para achar as
cidades que ainda não têm contrato de nenhum dos nossos produtos." O teste grava três cidades e confere que a consulta
acha só a cidade lida por todas as fontes exigidas e sem publicação de produto nosso.
"""
import pytest

from contato import db

HORA = "2026-12-02T10:00:00-03:00"
BASE = {
    "fonte": "pncp", "chave_origem": "A-1", "etapa": "contrato", "ibge": "3100104", "uf": "MG", "esfera": "M",
    "orgao_nome": "CAMARA MUNICIPAL", "objeto": "Contratação de sistema de ouvidoria", "lido_em": HORA, "atualizado_em": HORA,
}
CONSULTA = (
    "SELECT ibge FROM cidade_contrato WHERE publicacoes = 0 "
    "AND string_to_array(fontes_lidas, ',') @> ARRAY['pncp', 'diario_oficial'] ORDER BY ibge"
)


def _insere(con, **campos):
    linha = {**BASE, **campos}
    colunas = ", ".join(linha)
    con.execute(f"INSERT INTO contrato_publicado ({colunas}) VALUES ({', '.join(['%s'] * len(linha))})", tuple(linha.values()))


def _banco(banco_url):
    con = db.conectar("venda", banco_url)
    with db.escrever(con):
        for ibge, nome in (("3100104", "Abadia"), ("3100203", "Abaeté"), ("3106200", "Belo Horizonte"), ("3111200", "Campo Belo")):
            con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, %s, 'MG')", (ibge, nome))
    return con


def test_a_consulta_acha_so_a_cidade_lida_e_sem_produto_nosso(banco_url):
    con = _banco(banco_url)
    with db.escrever(con):
        _insere(con)  # Abadia tem contrato de ouvidoria
        con.execute(
            "INSERT INTO contrato_produto (contrato_id, produto, regra, classificado_em) "
            "SELECT id, 'ouvidoria', 'teste', %s FROM contrato_publicado", (HORA,)
        )
        # Abadia, Abaeté e Belo Horizonte lidas pelas duas fontes, Campo Belo só pelo Portal Nacional
        for ibge in ("3100104", "3100203", "3106200"):
            for fonte in ("pncp", "diario_oficial"):
                con.execute("INSERT INTO leitura_cidade (ibge, fonte, lida_em, resultado) VALUES (%s, %s, %s, 'ok')", (ibge, fonte, HORA))
        con.execute("INSERT INTO leitura_cidade (ibge, fonte, lida_em, resultado) VALUES ('3111200', 'pncp', %s, 'ok')", (HORA,))
        # Belo Horizonte tem um contrato do estado dentro da cidade e outro fora dos nossos produtos: nenhum dos dois conta
        _insere(con, chave_origem="B-1", ibge="3106200", esfera="E", orgao_nome="SECRETARIA DE ESTADO")
        con.execute(
            "INSERT INTO contrato_produto (contrato_id, produto, regra, classificado_em) "
            "SELECT id, 'ouvidoria', 'teste', %s FROM contrato_publicado WHERE chave_origem = 'B-1'", (HORA,)
        )
        _insere(con, chave_origem="B-2", ibge="3106200", objeto="Compra de material de escritório")
    assert [linha[0] for linha in con.execute(CONSULTA)] == ["3100203", "3106200"]
    con.close()


def test_leitura_que_falhou_nao_conta_como_cidade_lida(banco_url):
    con = _banco(banco_url)
    with db.escrever(con):
        con.execute("INSERT INTO leitura_cidade (ibge, fonte, lida_em, resultado) VALUES ('3100203', 'pncp', %s, 'ok')", (HORA,))
        con.execute("INSERT INTO leitura_cidade (ibge, fonte, lida_em, resultado) VALUES ('3100203', 'diario_oficial', %s, 'falhou')", (HORA,))
    assert con.execute(CONSULTA).fetchall() == []
    with db.escrever(con):
        con.execute("UPDATE leitura_cidade SET resultado = 'sem_painel' WHERE fonte = 'diario_oficial'")
    assert [linha[0] for linha in con.execute(CONSULTA)] == ["3100203"]
    con.close()


def test_o_banco_recusa_a_linha_fora_da_regra(banco_url):
    con = _banco(banco_url)
    errados = (
        {"etapa": "edital"},
        {"esfera": "X"},
        {"ibge": "123"},
        {"fonte": "TCE Minas"},
        {"cnpj_orgao": "111.111.111/0001-11"},
        {"fornecedor_cnpj": "12345678901"},  # 11 dígitos é CPF e nunca entra
        {"valor": -1.0},
        {"data_assinatura": "13/11/2026"},
        {"publicada_em": "2026-11-16T16:39:54"},
        {"cancelado": 2},
    )
    for campos in errados:
        with pytest.raises(db.IntegrityError), db.escrever(con):
            _insere(con, **campos)
    with db.escrever(con):
        _insere(con, fornecedor_cnpj="11111111000111", data_assinatura="2026-11-13")
    with pytest.raises(db.IntegrityError), db.escrever(con):
        _insere(con)  # a mesma fonte e a mesma chave de origem
    assert con.execute("SELECT COUNT(*) FROM contrato_publicado").fetchone()[0] == 1
    con.close()


def test_apagar_a_publicacao_apaga_o_produto_dela_e_produto_fora_do_formato_e_recusado(banco_url):
    con = _banco(banco_url)
    with db.escrever(con):
        _insere(con)
        con.execute(
            "INSERT INTO contrato_produto (contrato_id, produto, regra, classificado_em) "
            "SELECT id, 'camara', 'teste', %s FROM contrato_publicado", (HORA,)
        )
    for errado in ("Câmara", "a", "camara-municipal"):
        with pytest.raises(db.IntegrityError), db.escrever(con):
            con.execute(
                "INSERT INTO contrato_produto (contrato_id, produto, regra, classificado_em) "
                "SELECT id, %s, 'teste', %s FROM contrato_publicado", (errado, HORA)
            )
    with db.escrever(con):
        con.execute("DELETE FROM contrato_publicado")
    assert con.execute("SELECT COUNT(*) FROM contrato_produto").fetchone()[0] == 0
    con.close()
