"""A segunda fonte da pesquisa de preços: os arquivos mensais do Portal Nacional (contato/precos_do_portal.py)."""
from __future__ import annotations

import io

import pytest

from contato import precos_do_portal as portal

COMPRA = {"cod_compra": "1", "orgao_entidade_razao_social": "MUNICIPIO DE BETIM", "unidade_orgao_municipio_nome": "BETIM", "unidade_orgao_uf_sigla": "MG", "contratacao_excluida": "False",
          "objeto_compra": "Material esportivo"}
ITEM = {"cod_compra": "1", "descricao_resumida": "BOLA DE FUTSAL", "descricao_detalhada": "", "valor_unitario_resultado": "110.50000000", "data_resultado": "2026-05-28 00:00:00",
        "cod_fornecedor": "11222333000181", "nome_fornecedor": "CASA DO ESPORTE", "situacao_compra_item_nome": "Homologado", "criterio_julgamento_nome": "Menor preço",
        "numero_controle_PNCP_compra": "18715391000196-1-000010/2026", "numero_item_pncp": "3", "unidade_medida": "UNIDADE", "quantidade_resultado": "20.0", "quantidade": "25.0"}


def um(compra=None, **muda):
    return list(portal.dos_arquivos([{**COMPRA, **(compra or {})}], [{**ITEM, **muda}]))


def test_o_item_com_vencedor_vira_preco_com_a_compra_e_a_empresa():
    (p,) = um()
    assert (p.fonte, p.chave, p.dia, p.cidade, p.uf, p.cnpj, p.empresa) == ("portal", "18715391000196-1-000010/2026-3", "2026-05-28", "Betim", "MG", "11222333000181", "CASA DO ESPORTE")
    assert p.preco == 110.5 and p.quantidade == 20.0 and p.compra == "18715391000196-1-000010/2026"


@pytest.mark.parametrize("muda", [{"situacao_compra_item_nome": "Fracassado"}, {"valor_unitario_resultado": ""}, {"criterio_julgamento_nome": "Maior desconto"},
                                  {"descricao_resumida": "Reforma da escola"}, {"data_resultado": ""}, {"cod_compra": "9"}])
def test_o_que_nao_e_preco_de_uma_unidade_fica_de_fora(muda):
    assert um(**muda) == []


def test_compra_de_obra_e_compra_excluida_ficam_de_fora():
    assert um({"objeto_compra": "Execução de obra de pavimentação"}) == [] and um({"contratacao_excluida": "True"}) == []


def test_a_pessoa_fisica_sai_sem_nome_e_sem_documento():
    (p,) = um(cod_fornecedor="12345678909", nome_fornecedor="Fulano de Tal")
    assert p.cnpj is None and p.empresa is None


def test_os_meses_entre_dois():
    assert portal.meses("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_so_baixa_o_arquivo_que_mudou(tmp_path, monkeypatch):
    class Resposta(io.BytesIO):
        headers = {"Content-Length": "4"}
    pedidos = []
    monkeypatch.setattr(portal, "_abrir", lambda url, so_cabecalho=False: pedidos.append(so_cabecalho) or Resposta(b"zip!"))
    assert portal.baixar(tmp_path, "2026-05", "2026-05", espera=lambda s: None) == ["2026-05"] and pedidos == [True, True, False, False]
    pedidos.clear()
    assert portal.baixar(tmp_path, "2026-05", "2026-05", espera=lambda s: None) == [] and pedidos == [True, True]
