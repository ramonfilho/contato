"""A verba num campo só e as etapas cortadas na mesma compra (01/01/2027).

Os dois pacotes mexem na resposta da CCOAF, que diz se há dinheiro, e na requisição. Aqui a verba e a forma da compra mudam uma depois da outra, e a prova é que nenhum papel fica com a verba velha
e que a CCOAF responde de novo quando o que ela leu mudou."""
from __future__ import annotations

import pytest

from contato import etapas_da_compra, orcamento_da_prefeitura
from contato import db as banco_de_dados
from tests.test_compra_em_andamento import andar, banco, certo, com_precos, escrever, piloto, quem  # noqa: F401
from tests.test_forma_da_compra import _banco_do_teste, anda_ate, ate, cola, dispensa_ate, ler, mudar, onde, sem_estudo  # noqa: F401
from tests.test_forma_da_compra import abrir as abrir_a_compra
from tests.test_requisicao_e_liberacoes import documento, liberar

VELHA, NOVA = "1131.10.301.0016.2110.33903000.01500702", "1131.10.302.0017.2111.33903000.01600000"


@pytest.fixture
def lei(banco, quem):  # noqa: F811
    with banco_de_dados.escrever(banco):
        orcamento_da_prefeitura.carregar(banco)


def verba(usuario, compra, codigo):
    return certo("complemento.trocar_verba", usuario_id=usuario, processo_id=compra, dotacao={"codigos": [codigo.replace(".33903000.", ".33903000~")]})


def na_requisicao(quem, compra):  # noqa: F811
    return " ".join(str(x) for p in documento(quem["saude"], compra)[1].values() for x in (p["texto"], p["quadros"]))


def da_ccoaf(quem, compra):  # noqa: F811
    return "orcamento" in etapas_da_compra.liberacoes(ler(quem["central"], compra))


@pytest.mark.parametrize("forma,motivo", [("dispensa_por_valor", None), ("emergencia", "O telhado caiu."), ("fornecedor_unico", "Só o fabricante vende a peça original.")])
def test_sem_licitacao_a_verba_trocada_depois_do_sim_volta_a_ccoaf_e_o_que_foi_colado_fica(quem, lei, forma, motivo):  # noqa: F811
    compra = sem_estudo(quem, forma, motivo)
    verba(quem["saude"], compra, VELHA)
    dispensa_ate(quem, compra, "edital")
    cola(quem, compra)
    assert VELHA in na_requisicao(quem, compra) and da_ccoaf(quem, compra)
    assert verba(quem["central"], compra, NOVA)["voltou"]
    assert onde(quem["saude"], compra) == ("requisicao", "corrigir") and not da_ccoaf(quem, compra)
    texto = na_requisicao(quem, compra)
    assert NOVA in texto and VELHA not in texto and "antes de a compra seguir" in texto and "antes de o edital" not in texto
    anda_ate(quem, compra, "orcamento")
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="79/2026")
    assert onde(quem["central"], compra) == ("edital", "conferir") and da_ccoaf(quem, compra)
    assert certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo="edital")["partes"][0]["texto"] == "O texto do modelo da prefeitura."


@pytest.mark.parametrize("primeiro", ["verba", "forma"])
def test_a_forma_e_a_verba_mudam_na_mesma_volta_e_a_ccoaf_responde_uma_vez_para_as_duas(quem, lei, primeiro):  # noqa: F811
    compra = abrir_a_compra(quem["saude"])
    verba(quem["saude"], compra, VELHA)
    ate(quem["saude"], quem["central"], compra, "edital")
    passos = {"verba": lambda: verba(quem["central"] if primeiro == "verba" else quem["saude"], compra, NOVA), "forma": lambda: mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")}
    for passo in (primeiro, *(p for p in passos if p != primeiro)):
        passos[passo]()
    assert not da_ccoaf(quem, compra)
    anda_ate(quem, compra, "orcamento")
    texto = na_requisicao(quem, compra)
    assert NOVA in texto and VELHA not in texto and "antes de a compra seguir" in texto
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="79/2026")
    assert onde(quem["central"], compra) == ("edital", "conferir") and da_ccoaf(quem, compra)


def test_o_termo_que_volta_com_a_mesma_forma_e_outra_verba_passa_pela_ccoaf(quem, lei):  # noqa: F811
    """Com a mesma forma a compra iria direto ao edital. A verba nova pede a requisição e a CCOAF outra vez."""
    compra = abrir_a_compra(quem["saude"])
    verba(quem["saude"], compra, VELHA)
    ate(quem["saude"], quem["central"], compra, "edital")
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    mudar(quem["saude"], compra, "licitacao")
    assert onde(quem["saude"], compra)[0] == "termo-de-referencia" and da_ccoaf(quem, compra)
    verba(quem["saude"], compra, NOVA)
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")
    assert onde(quem["saude"], compra)[0] == "requisicao" and not da_ccoaf(quem, compra)
    texto = na_requisicao(quem, compra)
    assert NOVA in texto and VELHA not in texto
