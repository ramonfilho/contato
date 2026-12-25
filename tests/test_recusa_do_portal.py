"""O que a rodada faz quando o portal recusa um item da fila (contato/recusa_do_portal.py). As filas que usam a regra têm os testes delas, cada uma com o primeiro da
fila recusado em três rodadas: tests/test_documentos_da_compra.py, tests/test_documentos_diarios_na_nuvem.py, tests/test_conferencia_dos_numeros.py,
tests/test_repasse_do_diario.py, tests/test_normas_atualizacao.py e tests/test_leis_federais_da_camara.py."""
from __future__ import annotations

import pytest

from contato import recusa_do_portal as r


@pytest.mark.parametrize("vezes", [1, 2, 12])
def test_a_conta_volta_do_motivo_guardado(vezes):
    assert r.quantas(r.com_a_conta(vezes, "HTTP 500 ao pedir o arquivo 3 da compra")) == vezes


@pytest.mark.parametrize("outro", [None, "", "HTTP 404", "o pedido falhou (URLError)", "texto gravado", "antes, o portal recusou 2 vezes: HTTP 500"])
def test_o_motivo_que_fala_de_outra_coisa_nao_conta_recusa(outro):
    assert r.quantas(outro) == 0


@pytest.mark.parametrize("na_lista, do_robo, segue", [(False, False, False), (True, False, True), (True, True, False), (False, True, False)])
def test_so_a_segunda_recusa_do_mesmo_item_deixa_a_rodada_seguir(na_lista, do_robo, segue):
    assert r.Recusas().segue(na_lista, do_robo) is segue
    assert r.Recusas(recusou_o_anterior=True).segue(na_lista, do_robo) is False


def test_a_leitura_boa_no_meio_separa_duas_recusas():
    recusas, conta = r.Recusas(), {"a": 1, "b": 1, "c": 1}
    assert recusas.segue_contando(conta, "a", False)
    recusas.leu()
    assert recusas.segue_contando(conta, "b", False) and not recusas.segue_contando(conta, "c", False)
    assert conta == {"a": 2, "b": 2, "c": 2}
