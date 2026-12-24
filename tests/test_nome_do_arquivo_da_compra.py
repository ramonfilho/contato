"""O título que o órgão deu ao arquivo no portal diz se ele é o termo ou o estudo (24/12/2026). Os títulos são de compras reais de Contagem, e muitos
chegam do portal com sublinhado no lugar da letra com acento."""
from __future__ import annotations

import pytest

from contato.nome_do_arquivo_da_compra import documento_do_titulo
from contato.partes_do_documento_da_compra import ESTUDO_TECNICO, TERMO_DE_REFERENCIA


@pytest.mark.parametrize("titulo", [
    "Termo de Referência", "TERMO DE REFERENCIA", "TERMO_DE_REFER_NCIA_Aud._CAF_VS.03.pdf", "ANX_1-TR_assinado (1)", "NOVO PROJETO BASICO_rev 02.rar",
    "PROJETO_BASICO.rar", "PROJETO_B_SICO.pdf", "PROJ._BASICO_LICITA__O_Campo_Estrelinha_VS.01.pdf", "24._Termo_de_Refer_ncia_-_ATUALIZADO.pdf",
    "TERMO DE REFERENCIA200115_000010_2026.pdf", "TR200115_000013_2026.pdf", "T.REFER_NCIA_PTSA_REMANESCENTE_rev.04.pdf", "TermoReferencia.pdf"])
def test_o_titulo_do_termo_e_o_do_projeto_basico_dao_termo(titulo):
    assert documento_do_titulo(titulo) == TERMO_DE_REFERENCIA


@pytest.mark.parametrize("titulo", ["TR Pregão Quiosques Retificado", "Termo de Referência Iluminação Pública.pdf", "TR análises clínicas.pdf", "TR Recursos Humanos.pdf",
                                    "TR link de internet.pdf", "Termo de Referência - ata de registro de preços de papel.pdf"])
def test_a_palavra_que_vem_depois_do_termo_e_o_assunto_da_compra(titulo):
    assert documento_do_titulo(titulo) == TERMO_DE_REFERENCIA


@pytest.mark.parametrize("titulo", ["ETP_Campo_Estrelilha__vs01.pdf", "Estudo Técnico Preliminar.pdf", "ESTUDO_T_CNICO_PRELIMINAR", "Estudos Técnicos Preliminares.pdf",
                                    "ETP200115_000010_2026.pdf", "33.1._Estudo_T_cnico_Preliminar__-_ATUALIZADO.pdf"])
def test_o_titulo_do_estudo_da_estudo(titulo):
    assert documento_do_titulo(titulo) == ESTUDO_TECNICO


@pytest.mark.parametrize("titulo", [
    # os que só falam do termo ou da proposta
    "CE 004 2026 - TERMO DE HOMOLOGACAO", "Termo_Adjudica__o_e_Homologa__o.pdf", "Termo de Revogacao.PDF", "Relat_rio_an_lise__rea_T_nica.pdf",
    "Impugnacao ao termo de referencia.pdf", "Resposta sobre o Termo de Referencia.pdf", "Errata do Termo de Referencia.pdf", "Link do projeto basico.pdf",
    "Termo de Referencia - errata.pdf", "TR resposta ao questionamento 01.pdf", "Relatorio de analise do termo de referencia.pdf", "Retifica__o_do_TR.pdf",
    # os que têm as letras no meio de outra palavra ou são outro anexo
    "ANX_7-TermoSelecao", "CONTRATO TRANSPORTE.pdf", "MEMORIAL_DESCRITIVO.pdf", "PROJETO_ARQUITETURA.rar", "PROJETOS_E_MEMORIAL.zip", "MAPA_DE_RISCOS_Campo_Alto.pdf",
    "EDITAL CE 005-2026 - Campo Alto.pdf", "", "63052_ea90e47e-b403-4158-b106-653ec7d6f945.pdf"])
def test_o_titulo_que_nao_diz_ou_que_so_fala_do_termo_nao_da_nada(titulo):
    assert documento_do_titulo(titulo) is None


@pytest.mark.parametrize("titulo", [None, 4, ["TR"], {"titulo": "TR"}])
def test_o_titulo_que_nao_e_texto_nao_da_nada(titulo):
    assert documento_do_titulo(titulo) is None
