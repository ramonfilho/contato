"""Os preços homologados por item (migração 0032, 20/12/2026). Postgres de teste, sem rede: o PNCP é uma função que devolve o JSON."""
from __future__ import annotations

import json

import psycopg
import pytest

from carga_mapa import pncp
from contato import db
from contato import itens_homologados_do_pncp as itens

DIA = "2026-12-17"
AGORA = "2026-12-20T17:00:00-03:00"


def resultado(n: int, compra: str = "15467406000232026", uf: str = "SP", **mudar) -> dict:
    base = {
        "idCompraItem": f"{compra}{n:05d}", "idCompra": compra, "numeroControlePNCPCompra": "10652179000115-1-000400/2026",
        "unidadeOrgaoCodigoUnidade": "154674", "unidadeOrgaoUfSigla": uf, "numeroItemPncp": n, "sequencialResultado": 1,
        "niFornecedor": "06146972000175", "tipoPessoa": "PJ", "nomeRazaoSocialFornecedor": "EMPRESA LTDA",
        "quantidadeHomologada": 8.0, "valorUnitarioHomologado": 5.68, "valorTotalHomologado": 45.44,
        "situacaoCompraItemResultadoNome": "Informado", "dataResultadoPncp": f"{DIA}T00:00:00",
        "orgaoEntidadeCnpj": "10652179000115", "moedaEstrangeiraId": None,
    }
    return base | mudar


def item_da_compra(n: int, compra: str = "15467406000232026", **mudar) -> dict:
    base = {"idCompraItem": f"{compra}{n:05d}", "descricaoResumida": f"Item {n}", "codItemCatalogo": 463749 + n,
            "materialOuServico": "M", "unidadeMedida": "Quilograma"}
    return base | mudar


class PncpFalso:
    """Responde por endereço. Guarda a ordem dos pedidos para o teste conferir um por vez."""

    def __init__(self, respostas: dict[str, tuple[int, dict | None]]):
        self.respostas = respostas
        self.pedidos: list[str] = []

    def __call__(self, url: str):
        self.pedidos.append(url)
        codigo, corpo = self.respostas[url]
        return codigo, json.dumps(corpo).encode() if corpo is not None else b""

    def cliente(self) -> pncp.Cliente:
        pausas: list[float] = []
        cliente = pncp.Cliente(buscar=self, dormir=pausas.append, tentativas=1)
        cliente.pausas = pausas  # type: ignore[attr-defined]
        return cliente


def pagina(registros: list[dict], total: int, paginas: int) -> tuple[int, dict]:
    return 200, {"resultado": registros, "totalRegistros": total, "totalPaginas": paginas, "paginasRestantes": 0}


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


def test_url_dos_resultados_e_dos_itens_da_compra():
    url = itens.montar_url_resultados(DIA, 3)
    assert url.startswith("https://dadosabertos.compras.gov.br/modulo-contratacoes/3_consultarResultadoItensContratacoes_PNCP_14133?")
    assert "dataResultadoPncpInicial=2026-12-17" in url and "dataResultadoPncpFinal=2026-12-17" in url
    assert "tamanhoPagina=500" in url and "pagina=3" in url
    assert itens.montar_url_itens_da_compra("123") == (
        "https://dadosabertos.compras.gov.br/modulo-contratacoes/2.1_consultarItensContratacoes_PNCP_14133_Id?tipo=idCompra&codigo=123")


def test_pessoa_fisica_entra_sem_cpf_e_sem_nome():
    linha = itens.linha_do_resultado(resultado(1, tipoPessoa="PF", niFornecedor="46389369700", nomeRazaoSocialFornecedor="FULANO DE TAL"), AGORA)
    assert linha["tipo_do_fornecedor"] == "pessoa_fisica"
    assert linha["cnpj_do_fornecedor"] is None and linha["nome_do_fornecedor"] is None
    assert itens.linha_do_resultado(resultado(1), AGORA)["cnpj_do_fornecedor"] == "06146972000175"


def test_sem_preco_unitario_ou_sem_chave_e_recusado():
    with pytest.raises(itens.ResultadoInvalido):
        itens.linha_do_resultado(resultado(1, valorUnitarioHomologado=None), AGORA)
    with pytest.raises(itens.ResultadoInvalido):
        itens.linha_do_resultado(resultado(1, idCompraItem=""), AGORA)


def test_dia_de_duas_paginas_grava_tudo_e_rodar_de_novo_nao_duplica(con):
    p1 = [resultado(n) for n in (1, 2)] + [resultado(3, valorUnitarioHomologado=None)]
    p2 = [resultado(4, uf="MG", sequencialResultado=2)]
    fonte = PncpFalso({itens.montar_url_resultados(DIA, 1): pagina(p1, 4, 2), itens.montar_url_resultados(DIA, 2): pagina(p2, 4, 2)})
    resumo = itens.carregar_dia(con, DIA, cliente=fonte.cliente())
    assert (resumo.total_na_api, resumo.resultados_lidos, resumo.gravados, len(resumo.recusados), resumo.parou_por) == (4, 4, 3, 1, None)
    assert itens.contar(con, DIA)["linhas"] == 3 and itens.contar(con, DIA)["de_minas"] == 1
    itens.carregar_dia(con, DIA, cliente=fonte.cliente())
    assert itens.contar(con, DIA) == {"linhas": 3, "com_preco_unitario": 3, "com_detalhe_lido": 0, "com_codigo_do_catalogo": 0,
                                      "de_minas": 1, "compras": 1, "de_minas_com_detalhe": 0}


def test_um_pedido_por_vez_com_pausa_de_3_segundos(con):
    fonte = PncpFalso({itens.montar_url_resultados(DIA, 1): pagina([resultado(1)], 1, 1)})
    cliente = fonte.cliente()
    itens.carregar_dia(con, DIA, cliente=cliente)
    assert cliente._espera_s == 3.0 and len(fonte.pedidos) == 1
    assert pncp.ESPERA_ENTRE_PEDIDOS_S == 3.0


def test_o_primeiro_429_para_a_leitura_e_guarda_o_que_ja_leu(con):
    fonte = PncpFalso({itens.montar_url_resultados(DIA, 1): pagina([resultado(1), resultado(2)], 3, 2),
                       itens.montar_url_resultados(DIA, 2): (429, None)})
    resumo = itens.carregar_dia(con, DIA, maximo_de_compras=5, cliente=fonte.cliente())
    assert "HTTP 429" in (resumo.parou_por or "")
    assert len(fonte.pedidos) == 2  # nenhuma nova tentativa depois do 429, e a segunda leitura nem começou
    assert itens.contar(con, DIA)["linhas"] == 2


def test_detalhes_preenchem_catalogo_e_unidade_minas_primeiro_e_a_nova_leitura_nao_apaga(con):
    sp, mg = "15467406000232026", "98765406000232026"
    registros = [resultado(1, sp), resultado(2, sp), resultado(1, mg, uf="MG"), resultado(2, mg, uf="MG")]
    fonte = PncpFalso({
        itens.montar_url_resultados(DIA, 1): pagina(registros, 4, 1),
        itens.montar_url_itens_da_compra(mg): pagina([item_da_compra(1, mg), item_da_compra(2, mg, codItemCatalogo=None, materialOuServico="S")], 2, 1),
        itens.montar_url_itens_da_compra(sp): pagina([item_da_compra(1, sp), item_da_compra(2, sp)], 2, 1),
    })
    resumo = itens.carregar_dia(con, DIA, maximo_de_compras=1, cliente=fonte.cliente())
    assert resumo.compras_com_detalhe == 1
    assert fonte.pedidos[1] == itens.montar_url_itens_da_compra(mg)  # Minas primeiro
    assert itens.contar(con, DIA)["com_detalhe_lido"] == 2 and itens.contar(con, DIA)["com_codigo_do_catalogo"] == 1
    itens.carregar_dia(con, DIA, maximo_de_compras=5, cliente=fonte.cliente())  # a fila só tem a compra de SP
    assert itens.contar(con, DIA)["com_detalhe_lido"] == 4 and itens.contar(con, DIA)["com_codigo_do_catalogo"] == 3
    linha = con.execute("SELECT descricao_do_item, unidade_de_medida, tipo_do_item FROM item_homologado_do_pncp "
                        "WHERE id_do_item_no_portal = %s", (f"{mg}00002",)).fetchone()
    assert tuple(linha) == ("Item 2", "Quilograma", "servico")


def test_ler_o_dia_de_novo_nao_apaga_o_detalhe_ja_gravado(con):
    compra = "15467406000232026"
    fonte = PncpFalso({itens.montar_url_resultados(DIA, 1): pagina([resultado(1)], 1, 1),
                       itens.montar_url_itens_da_compra(compra): pagina([item_da_compra(1)], 1, 1)})
    itens.carregar_dia(con, DIA, maximo_de_compras=1, cliente=fonte.cliente())
    itens.carregar_dia(con, DIA, cliente=fonte.cliente())
    assert itens.contar(con, DIA)["com_codigo_do_catalogo"] == 1


def test_a_compra_sem_resposta_sai_da_fila(con):
    compra = "15467406000232026"
    fonte = PncpFalso({itens.montar_url_resultados(DIA, 1): pagina([resultado(1)], 1, 1),
                       itens.montar_url_itens_da_compra(compra): (204, None)})
    itens.carregar_dia(con, DIA, maximo_de_compras=1, cliente=fonte.cliente())
    assert itens.compras_sem_detalhe(con, DIA, 10) == [] and itens.contar(con, DIA)["com_codigo_do_catalogo"] == 0


def test_o_banco_recusa_preco_unitario_negativo(con):
    with pytest.raises(psycopg.errors.CheckViolation):
        itens.gravar(con, [itens.linha_do_resultado(resultado(1), AGORA) | {"preco_unitario_homologado": -1.0}])
