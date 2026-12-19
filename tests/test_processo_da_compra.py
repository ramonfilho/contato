"""O processo de cada compra, do pedido até a assinatura (contato/processo_da_compra.py, migração 0014), num esquema vazio do
Postgres de teste. O isolamento entre secretarias tem o arquivo próprio, tests/test_login_por_secretaria.py."""
from __future__ import annotations

import datetime as dt
import json

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import EventoInvalido, compras_banco

ETAPAS = ["pedido", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "conferencia", "requisicao", "edital",
          "aprovacoes", "publicacao-e-disputa", "vencedor", "contrato"]
AGORA = "2026-12-19T10:00:00-03:00"


def gravar_compra(con, chave, objeto="Compra de teste"):
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em) VALUES (%s, '00000000000191', 'Unidade de teste', 2026, '10', %s, "
        "'Divulgada', '2026-12-01', %s, %s, %s)", (chave, objeto, f"https://portal.invalid/{chave}", AGORA, AGORA))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    yield conexao
    conexao.close()


@pytest.fixture
def central(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central",
                                senha_clara="c" * 20)


@pytest.fixture
def saude(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria",
                                secretaria="saude", senha_clara="s" * 20)


@pytest.fixture
def faz(con):
    """faz("devolver", usuario, ...) chama a operação processo.devolver da função do banco."""
    return lambda op, usuario_id, **campos: compras_banco.executar(con, f"processo.{op}", {"usuario_id": usuario_id, **campos})


@pytest.fixture
def processo(faz, saude):
    return faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="Luvas")["id"]


def test_as_etapas_sao_as_do_fluxo_da_compra_na_ordem(con):
    linhas = con.execute("SELECT slug, passo FROM etapa_do_processo ORDER BY passo").fetchall()
    assert [l["slug"] for l in linhas] == ETAPAS
    assert [l["passo"] for l in linhas] == list(range(2, 13))


def test_do_pedido_a_assinatura_com_uma_devolucao_no_caminho(faz, saude, central, processo):
    lido = faz("ler", saude, processo_id=processo)
    assert lido["processo"]["etapa"] == "pedido" and lido["processo"]["etapa_nome"] == "Pedido"
    assert lido["processo"]["situacao"] == "aberto" and lido["historico"] == [] and lido["compras_publicadas"] == []
    for etapa in ETAPAS[1:5]:
        faz("avancar", saude, processo_id=processo, para_etapa=etapa)
    faz("devolver", central, processo_id=processo, para_etapa="pesquisa-de-precos", motivo="  A cotação passou de 6 meses.  ")
    lido = faz("ler", saude, processo_id=processo)
    assert lido["processo"]["etapa"] == "pesquisa-de-precos"
    devolucoes = [m for m in lido["historico"] if m["tipo"] == "devolucao"]
    assert [(m["de_etapa"], m["para_etapa"], m["motivo"]) for m in devolucoes] == [
        ("conferencia", "pesquisa-de-precos", "A cotação passou de 6 meses.")]
    assert abs(dt.datetime.fromisoformat(devolucoes[0]["feito_em"]) - dt.datetime.now(db.FUSO)) < dt.timedelta(minutes=5)
    for etapa in ETAPAS[3:]:
        faz("avancar", saude, processo_id=processo, para_etapa=etapa)
    faz("assinar", central, processo_id=processo)
    lido = faz("ler", saude, processo_id=processo)
    assert (lido["processo"]["etapa"], lido["processo"]["situacao"]) == ("contrato", "assinado")
    assert [m["tipo"] for m in lido["historico"]] == ["avanco"] * 4 + ["devolucao"] + ["avanco"] * 8 + ["assinatura"]
    assert all(m["motivo"] is None for m in lido["historico"] if m["tipo"] != "devolucao")
    json.dumps(lido)


def test_a_lista_de_processos_traz_a_etapa_de_cada_um(con, faz, saude, processo):
    faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/2", titulo="Seringas")
    faz("avancar", saude, processo_id=processo, para_etapa="estudo-tecnico")
    faz("avancar", saude, processo_id=processo, para_etapa="edital")  # a compra que pula etapa: o avanço diz aonde chega
    lista = compras_banco.executar(con, "acesso.processos", {"usuario_id": saude, "sistema": "edital-com-ia"})["processos"]
    assert {p["referencia"]: (p["etapa"], p["etapa_nome"]) for p in lista} == {
        "2026/1": ("edital", "Edital"), "2026/2": ("pedido", "Pedido")}
    assert next(p["id"] for p in lista if p["referencia"] == "2026/1") == processo


def test_o_movimento_guarda_quem_fez(con, faz, saude, central, processo):
    faz("avancar", saude, processo_id=processo, para_etapa="conferencia")
    faz("devolver", central, processo_id=processo, para_etapa="pedido", motivo="Falta a quantidade.")
    assert [l["usuario_id"] for l in con.execute("SELECT usuario_id FROM movimento_do_processo ORDER BY id").fetchall()] == [saude, central]


@pytest.mark.parametrize("op, campos, recusa", [
    ("devolver", {"para_etapa": "pedido", "motivo": "   "}, "motivo"),
    ("devolver", {"para_etapa": "pedido", "motivo": "x" * 2001}, "motivo"),
    ("devolver", {"para_etapa": "edital", "motivo": "Volta."}, "etapa anterior"),
    ("devolver", {"para_etapa": "conferencia", "motivo": "Volta."}, "etapa anterior"),
    ("avancar", {"para_etapa": "conferencia"}, "etapa posterior"),
    ("avancar", {"para_etapa": "pedido"}, "etapa posterior"),
    ("avancar", {"para_etapa": "nao-existe"}, "fora da lista"),
    ("assinar", {}, "ultima etapa"),
])
def test_movimento_fora_da_regra_e_recusado_e_nao_deixa_rastro(faz, saude, processo, op, campos, recusa):
    faz("avancar", saude, processo_id=processo, para_etapa="conferencia")
    antes = faz("ler", saude, processo_id=processo)
    with pytest.raises(EventoInvalido, match=recusa):
        faz(op, saude, processo_id=processo, **campos)
    assert faz("ler", saude, processo_id=processo) == antes


def test_depois_da_assinatura_o_processo_nao_anda(faz, saude, processo):
    faz("avancar", saude, processo_id=processo, para_etapa="contrato")
    faz("assinar", saude, processo_id=processo)
    for op, campos in (("devolver", {"para_etapa": "pedido", "motivo": "Volta."}), ("assinar", {})):
        with pytest.raises(EventoInvalido, match="ja foi assinado"):
            faz(op, saude, processo_id=processo, **campos)


def test_o_banco_recusa_devolucao_sem_motivo_mesmo_fora_do_programa(con, saude, processo):
    for tipo, motivo in (("devolucao", None), ("devolucao", "  "), ("avanco", "motivo que nao cabe aqui")):
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em) "
                        "VALUES (%s, %s, 'conferencia', 'pedido', %s, %s, %s)", (processo, tipo, motivo, saude, AGORA))


def test_referencia_repetida_na_mesma_secretaria_e_recusada_sem_mudar_o_processo(faz, saude, processo):
    with pytest.raises(EventoInvalido, match="ja tem um processo"):
        faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="Outro título")
    assert faz("ler", saude, processo_id=processo)["processo"]["titulo"] == "Luvas"


def test_a_compra_publicada_fica_ligada_ao_processo(con, faz, saude, central, processo):
    for chave in ("COMPRA-1", "COMPRA-2"):
        gravar_compra(con, chave, f"Luvas {chave}")
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")["nova"] is True
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")["nova"] is False
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-2")["nova"] is True  # a licitação repetida
    compras = faz("ler", saude, processo_id=processo)["compras_publicadas"]
    assert [(c["chave_origem"], c["objeto"], c["publicada_em"]) for c in compras] == [
        ("COMPRA-1", "Luvas COMPRA-1", "2026-12-01"), ("COMPRA-2", "Luvas COMPRA-2", "2026-12-01")]
    with pytest.raises(EventoInvalido, match="fora do banco"):
        faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-9")


def test_processo_gravado_antes_da_0014_aparece_no_pedido(con, faz, saude):
    antigo = acesso.registrar_processo(con, sistema="plano-anual", secretaria="saude", referencia="antigo", titulo="De carga")
    assert faz("ler", saude, processo_id=antigo)["processo"]["etapa"] == "pedido"


@pytest.mark.parametrize("op, argumentos", [
    ("processo.ler", {"usuario_id": 1}), ("processo.ler", {"usuario_id": 1, "processo_id": "1"}),
    ("processo.ler", {"usuario_id": True, "processo_id": 1}), ("processo.ler", {"usuario_id": 1, "processo_id": 1, "a_mais": 1}),
    ("processo.avancar", {"usuario_id": 1, "processo_id": 1, "para_etapa": 3}),
    ("processo.devolver", {"usuario_id": 1, "processo_id": 1, "para_etapa": "pedido"}),
    ("processo.abrir", {"usuario_id": 1, "sistema": "edital-com-ia", "secretaria": "saude", "referencia": "", "titulo": "x"}),
])
def test_campo_errado_e_recusado_antes_de_tocar_no_banco(op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(None, op, argumentos)
