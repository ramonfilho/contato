"""Decisão 102 do Ramon, 22/12/2026 ("Decisão 102, a primeira."): uma operação só de leitura que conta os contratos do piloto por
secretaria e por nome original do cadastro, para provar no ar o que cada login de secretaria enxerga depois da ligação dos fundos
(item 0.4). Banco de teste com contratos inventados: nomes de secretaria e de fundo, um nome fora do cadastro, um sem nome e uma cópia
absorvida."""
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import EventoInvalido, compras_banco

ORGAO = "00000000000191"
AGORA = "2026-12-22T10:00:00-03:00"
NOMES = {  # nome original -> (dono esperado, quantos contratos)
    "Secretaria Municipal de Saúde": ("saude", 3), "FMS   FUNDO MUNICIPAL DE SAÚDE": ("saude", 2),
    "FME   FUNDO MUNICIPAL DE EDUCAÇÃO": ("educacao", 2), "SECRETARIA MUNICIPAL DE EDUCAÇÃO": ("educacao", 1),
    "Unidade Única": (None, 4), None: (None, 1)}


def _contrato(con, chave, secretaria, absorvido=False):
    con.execute(
        "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, "
        "situacao, copiado_em, atualizado_em, absorvido_por_fonte, absorvido_por_chave) VALUES ('tce_mg', %s, %s, %s, 'objeto de teste', 1000, "
        "'11222333000181', 'Fornecedora Teste Ltda', '2026-03-02', 'Vigente', %s, %s, %s, %s)",
        (chave, ORGAO, secretaria, AGORA, AGORA, "tce_mg" if absorvido else None, "X" if absorvido else None))


@pytest.fixture
def banco(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="c", papel="central", senha_clara="senha-central-0001", secretaria=None)
    for slug in ("saude", "educacao"):
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{slug}@teste.invalid", nome=slug, papel="secretaria",
                             senha_clara=f"senha-{slug}-0001", secretaria=slug)
    with db.escrever(con):
        i = 0
        for nome, (_, n) in NOMES.items():
            for _ in range(n):
                i += 1
                _contrato(con, f"C-{i}", nome)
        _contrato(con, "COPIA-1", "Secretaria Municipal de Saúde", absorvido=True)
    yield con
    con.close()


def _uid(con, slug):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (f"{slug}@teste.invalid",)).fetchone()["id"]


def _por_secretaria(con, slug, **extra):
    return compras_banco.executar(con, "contratos_do_cliente.por_secretaria", {"usuario_id": _uid(con, slug), **extra})


def test_a_central_ve_o_total_por_nome_e_por_dono(banco):
    r = _por_secretaria(banco, "central")
    assert r["total"] == 13 and r["o_usuario_ve"] == 13          # a cópia absorvida não conta
    assert r["por_dono"] == {"educacao": 3, "saude": 5}
    assert r["sem_dono"] == 4 and r["sem_secretaria"] == 1
    por_nome = {x["secretaria"]: (x["dono"], x["contratos"]) for x in r["por_nome"]}
    assert por_nome == NOMES


def test_cada_secretaria_ve_so_a_soma_dos_donos_dela(banco):
    assert _por_secretaria(banco, "saude")["o_usuario_ve"] == 5
    assert _por_secretaria(banco, "educacao")["o_usuario_ve"] == 3
    assert _por_secretaria(banco, "saude")["secretarias_do_usuario"] == ["saude"]


def test_com_dono_vem_a_chave_de_cada_contrato_dele(banco):
    chaves = _por_secretaria(banco, "central", dono="saude")["chaves"]
    assert len(chaves) == 5 and {c[2] for c in chaves} == {"Secretaria Municipal de Saúde", "FMS   FUNDO MUNICIPAL DE SAÚDE"}
    assert all(c[1] != "COPIA-1" for c in chaves)


def test_a_operacao_so_le_e_recusa_pedido_mal_feito(banco):
    antes = banco.execute("SELECT COUNT(*) AS n FROM contrato_do_cliente").fetchone()["n"]
    _por_secretaria(banco, "central", dono="saude")
    assert banco.execute("SELECT COUNT(*) AS n FROM contrato_do_cliente").fetchone()["n"] == antes
    for pedido in ({}, {"usuario_id": _uid(banco, "central"), "x": 1}, {"usuario_id": 999999}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(banco, "contratos_do_cliente.por_secretaria", pedido)


def _compra(con, chave, unidade):
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em, origem, esfera, uf) "
        "VALUES (%s, %s, %s, 2026, '0', 'compra de teste', 'Divulgada', '2026-12-22', 'https://portal.invalid/teste', %s, %s, "
        "'contagem', 'municipal', 'MG')", (chave, ORGAO, unidade, AGORA, AGORA))


def test_compras_por_secretaria_central_ve_todas_e_cada_uma_so_as_dela(banco):
    with db.escrever(banco):
        for i, u in enumerate(["Secretaria Municipal de Saúde"] * 2 + ["FME   FUNDO MUNICIPAL DE EDUCAÇÃO"] + ["Unidade Única"] * 2):
            _compra(banco, f"K-{i}", u)
    cen = compras_banco.executar(banco, "compras_do_orgao.por_secretaria", {"usuario_id": _uid(banco, "central")})
    assert cen["total"] == 5 and cen["o_usuario_ve"] == 5 and cen["por_dono"] == {"educacao": 1, "saude": 2} and cen["sem_dono"] == 2
    sau = compras_banco.executar(banco, "compras_do_orgao.por_secretaria", {"usuario_id": _uid(banco, "saude")})
    edu = compras_banco.executar(banco, "compras_do_orgao.por_secretaria", {"usuario_id": _uid(banco, "educacao")})
    assert sau["o_usuario_ve"] == 2 and edu["o_usuario_ve"] == 1
    with pytest.raises(EventoInvalido):
        compras_banco.executar(banco, "compras_do_orgao.por_secretaria", {})
