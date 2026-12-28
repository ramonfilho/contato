"""Os nomes do dia a dia das famílias do Catálogo (contato/nomes_das_familias.py), pelo arquivo que vai no pacote."""
import pytest

from contato import compras_por_item, nomes_das_familias


@pytest.mark.parametrize("pedido,familia", [("durex largo", (False, "FITA ADESIVA")), ("datashow 3000 lumens", (False, "PROJETOR MULTIMÍDIA")),
                                            ("van escolar para os alunos da zona rural", (True, "PRESTAÇÃO DE SERVIÇO DE TRANSPORTE ESCOLAR ENVOLVENDO VEÍCULO/CONDUÇÃO/MANUTENÇÃO/COMBUSTÍVEL"))])
def test_o_nome_do_dia_a_dia_acha_a_familia_do_catalogo(pedido, familia):
    achadas = nomes_das_familias.familias_ditas(compras_por_item.palavras(pedido))
    assert familia in [f for f, _ in achadas] and achadas[0][1] == 1.0


def test_o_nome_inteiro_vale_mais_do_que_o_pedaco_e_texto_sem_nome_nenhum_nao_acha_nada():
    notas = dict(nomes_das_familias.familias_ditas(compras_por_item.palavras("pasta de dente")))
    assert notas[False, "DENTIFRÍCIO"] == 1.0 and notas.get((False, "DENTE ARTIFICIAL"), 0.0) < 0.5
    assert nomes_das_familias.familias_ditas(["xyzw"]) == [] == nomes_das_familias.familias_ditas([])
