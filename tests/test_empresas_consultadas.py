"""As empresas consultadas de cada item (contato/empresas_consultadas.py): quem respondeu, quem não respondeu, o que não se grava, e quem não vê."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_compra_em_andamento import andar, ate, banco, certo, chamar, piloto, quem  # noqa: F401

HOJE = dt.date.today().isoformat()


@pytest.fixture
def compra(quem):  # noqa: F811
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    return r["id"]


def o_item(quem, compra):  # noqa: F811
    return certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=compra)["itens"][0]


def anota(quem, compra, acao="consultou", de="saude", **campos):  # noqa: F811
    return certo("consultadas.anotar", usuario_id=quem[de], processo_id=compra, item_id=o_item(quem, compra)["item_id"], acao=acao, **campos)


def test_a_empresa_consultada_aparece_sem_resposta_ate_a_resposta_chegar(quem, compra):  # noqa: F811
    assert anota(quem, compra, empresa="Ortopedia Betim Ltda.", cnpj="11.222.333/0001-81", dia=HOJE) == {"feito": True}
    assert anota(quem, compra, empresa="ORTOPEDIA BETIM LTDA", dia=HOJE) == {"feito": False}      # a mesma empresa, uma vez só
    item = o_item(quem, compra)
    uma = item["consultadas"][0]
    assert len(item["consultadas"]) == 1 and uma["cnpj"] == "11222333000181" and uma["pedido_em"] == HOJE and uma["respondeu_em"] is None
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Ortopedia Betim LTDA", valor="500", dia=HOJE)
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Outra que respondeu", valor="510", dia=HOJE)
    item = o_item(quem, compra)
    assert [(e["empresa"], e["pedido_em"], e["respondeu_em"]) for e in item["consultadas"]] == [("Ortopedia Betim Ltda.", HOJE, HOJE), ("Outra que respondeu", None, HOJE)]
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="desfez_a_cotacao", preco_id=item["cotacoes"][0]["id"])
    assert o_item(quem, compra)["consultadas"][0]["respondeu_em"] is None                          # desfeita a resposta, ela volta a não ter respondido
    assert anota(quem, compra, acao="desfez", consulta_id=uma["id"]) == {"feito": True}
    assert anota(quem, compra, acao="desfez", consulta_id=uma["id"]) == {"feito": False}
    assert [e["empresa"] for e in o_item(quem, compra)["consultadas"]] == ["Outra que respondeu"]


@pytest.mark.parametrize("campos, frase", [
    ({"empresa": " ", "dia": HOJE}, "Escreva o nome da empresa."), ({"empresa": "Empresa A", "dia": "ontem"}, "Escreva o dia"), ({"empresa": "Empresa A", "cnpj": "123", "dia": HOJE}, "14 números"),
    ({"empresa": "Empresa A", "dia": (dt.date.today() + dt.timedelta(days=3)).isoformat()}, "depois de hoje")])
def test_o_que_falta_volta_como_frase_e_nao_grava(quem, compra, campos, frase):  # noqa: F811
    assert frase in anota(quem, compra, **campos)["recusado"] and o_item(quem, compra)["consultadas"] == []


def test_so_muda_na_vez_de_quem_pesquisa_e_a_outra_secretaria_nao_alcanca(quem, compra, banco):  # noqa: F811
    assert "não está com você" in anota(quem, compra, de="central", empresa="Empresa A", dia=HOJE)["recusado"]
    assert "não foi encontrada" in anota(quem, compra, de="obras", empresa="Empresa A", dia=HOJE)["recusado"]
    anota(quem, compra, empresa="Empresa A", dia=HOJE)
    item = o_item(quem, compra)["item_id"]
    for n in range(3):
        certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa=f"Empresa {n}", valor="500", dia=HOJE)
    assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert "não está com você" in anota(quem, compra, empresa="Empresa B", dia=HOJE)["recusado"]
    with banco.transacao() if hasattr(banco, "transacao") else banco as b:
        assert b.execute("SELECT count(*) AS n FROM consulta_a_empresa WHERE processo_id = %s", (compra,)).fetchone()["n"] == 1
