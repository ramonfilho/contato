"""O segundo vetor de cada compra, feito do objeto sem o texto que quase toda compra repete (contato/objeto_da_compra.py, sem_texto_padrao, migração 0048), e a
nota da compra, que é a melhor das duas (contato/vetor_de_sentido.py, Comparador)."""
from __future__ import annotations

import pytest

from contato import vetor_de_sentido as vs
from contato.objeto_da_compra import sem_texto_padrao
from tests.test_busca_em_paralelo import DO_ASSUNTO, GENERICA, PEDIDO, _centros_no_eixo_0


@pytest.mark.parametrize("objeto, fica", [
    ("[Portal de Compras Públicas] - REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE CAFÉ TORRADO E MOÍDO", "café torrado e moído"),
    ("Contratação de empresa especializada para prestação de serviços de dedetização e desratização, conforme condições, quantidades e exigências estabelecidas no edital",
     "dedetização e desratização"),
    ("Café", "café"),                                      # nada a tirar
    ("Contratação de empresa", "contratação de empresa"),  # a regra não deixa o texto vazio
])
def test_o_texto_padrao_sai_e_o_que_foi_comprado_fica(objeto, fica):
    assert sem_texto_padrao(objeto) == fica


def test_a_nota_da_compra_e_a_melhor_das_duas_e_sem_o_segundo_vale_o_primeiro(monkeypatch):
    _centros_no_eixo_0(monkeypatch)
    comparador = vs.Comparador(vs.de_base64(vs.para_base64(PEDIDO)))
    generica, do_assunto = (vs.aprontar(vs.de_base64(vs.para_base64(v))) for v in (GENERICA, DO_ASSUNTO))
    so_o_primeiro, so_o_bom = comparador.notas(vs.VetoresDaCompra(generica)), comparador.notas(vs.VetoresDaCompra(do_assunto))
    os_dois = comparador.notas(vs.VetoresDaCompra(generica, do_assunto))
    assert os_dois == (so_o_primeiro[0], so_o_bom[1]) and so_o_bom[1] > so_o_primeiro[1]          # o cosseno cru é sempre o do primeiro
    assert comparador.notas(vs.VetoresDaCompra(do_assunto, generica))[1] == so_o_bom[1]
