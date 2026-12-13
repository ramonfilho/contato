"""O critério da classificação do contrato: o texto com versão e a régua (contato/criterio_da_classificacao.py)."""
from __future__ import annotations

import hashlib

import pytest

from contato import classificacao_do_contrato as tabela
from contato import criterio_da_classificacao as criterio
from contato import situacao

# O resumo do texto de cada versão publicada. Quem mudar o texto cria uma versão nova e acrescenta a linha dela aqui.
RESUMOS = {"2026-12-13": "94358b9007212e7e2894057d9a583fdd4599c927b04bdea00fad78e7bdc7c981"}
FRASES_DO_RAMON = (
    "IA só conta quando for o tema principal.",
    "Para mim é óbvio que curso sem IA, outro assunto e coincidência de palavra fica fora.",
    "Mas se é dúvida dúvida mesmo, então entra na tabela como dúvida, uai.",
    "Conta. Dependendo do teor, curso de IA completo, dependendo, sistema.",
    "Digitalização feita por empresa é justamente o papel zero.",
)


def test_o_texto_de_cada_versao_nao_muda_sem_versao_nova():
    assert {versao: hashlib.sha256(texto.encode("utf-8")).hexdigest()
            for versao, texto in criterio.TEXTOS.items()} == RESUMOS
    assert criterio.TEXTOS[criterio.VERSAO] == criterio.TEXTO
    assert all(criterio.PADRAO_DA_VERSAO.match(versao) for versao in criterio.TEXTOS)


def test_o_texto_traz_as_frases_do_ramon_e_as_seis_categorias():
    for frase in FRASES_DO_RAMON:
        assert frase in criterio.TEXTO
    for categoria in criterio.CATEGORIAS:
        assert f"- {categoria}: " in criterio.TEXTO


@pytest.mark.parametrize(("produto", "categoria", "esperada"), [
    ("ouvidoria", "licenca", "produto_nosso"), ("treino_ia", "curso", "produto_nosso"),
    ("ouvidoria", "curso", "fora"), ("ouvidoria", "outro", "fora"), ("treino_ia", "outro", "fora"),
    ("ouvidoria", "coincidencia", "fora"), ("rpps", "modulo", "modulo"),
    ("papel_zero", "servico_pessoas", "servico_de_pessoas"),
])
def test_a_regua_traduz_a_categoria_para_a_classificacao_da_tabela(produto, categoria, esperada):
    assert criterio.classificacao_da_categoria(produto, categoria) == esperada


def test_a_categoria_desconhecida_e_recusada():
    with pytest.raises(ValueError):
        criterio.classificacao_da_categoria("ouvidoria", "talvez")


def test_a_regua_so_devolve_o_que_a_tabela_aceita_e_o_que_a_situacao_le():
    devolvidas = {criterio.classificacao_da_categoria(produto, categoria)
                  for produto in ("ouvidoria", criterio.PRODUTO_QUE_E_CURSO) for categoria in criterio.CATEGORIAS}
    assert devolvidas == set(tabela.CLASSIFICACOES)
    lidas = set(situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA) | set(situacao.CLASSIFICACOES_QUE_NAO_CONTAM)
    assert lidas | {"produto_nosso"} == set(tabela.CLASSIFICACOES)
    assert "fora" in situacao.CLASSIFICACOES_QUE_NAO_CONTAM
