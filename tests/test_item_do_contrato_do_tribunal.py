"""Os itens dos contratos do Tribunal de Contas de Minas, com o preço unitário (migração 0031, 20/12/2026).

O download dos testes é inventado no formato do Tribunal (tests/test_tce_mg.py, _download_de_anos), com a cidade do recorte
(Natércia, 3144409) e o itemContrato.csv escrito com as colunas reais do arquivo de 17/12/2026. Nenhum teste chama a nuvem."""
import json
import shutil

import pytest

from contato import db, item_do_contrato_do_tribunal as itens, tce_mg
from contato.lambdas import EventoInvalido, banco
from tests.test_tce_mg import IBGE, PREFEITURA, SILENCIO, _download_de_anos, _mapa, _original


def _item(chave: str, contrato: str, descricao: str, quantidade: str, preco: str, **resto) -> dict:
    return {"seq_item_contrato": chave, "seq_contrato": contrato, "seq_orgao": PREFEITURA, "cod_item": "123",
            "dsc_item": descricao, "dsc_unid_medida": "UNIDADE", "dsc_tipo_material_serv": "4 - PRÓPRIO",
            "num_quant_item": quantidade, "vlr_item": preco, **resto}


def _contrato_com_valor(chave: str, numero: str, valor: str) -> dict:
    return {**_original(chave, numero, "20260110"), "vlr_contrato": valor}


def _de_2026() -> dict[int, dict[str, list[dict]]]:
    """Três contratos: o 10 fecha com os itens (2 x 50,25 + 3 x 100 = 400,50), o 20 não fecha (um item de 10 para um contrato
    de 1.000) e o 30 não tem item nenhum. O item 3 repete a chave do 2 (vale o último), o 6 vem sem preço e o 7 é de um contrato
    que o arquivo não traz."""
    return {2026: {
        "contratos": [_contrato_com_valor("10", "1", "400.50"), _contrato_com_valor("20", "2", "1000"),
                      _contrato_com_valor("30", "3", "50")],
        "itemContrato": [
            _item("1", "10", "PARAFUSO SEXTAVADO ACO", "2", "50.25"),
            _item("2", "10", "Lâmpada LED 9W", "3", "100"),
            _item("2", "10", "Lâmpada LED 9W (declarada de novo)", "3", "100"),
            _item("4", "20", "SERVICO DE PINTURA", "1", "10"),
            _item("6", "20", "ITEM SEM PRECO", "", ""),
            _item("7", "999", "ITEM DE CONTRATO FORA DO ARQUIVO", "1.5", "2.5", dsc_unid_medida=""),
        ]}}


def _banco_com_a_carga(novo_banco_url, tmp_path, **opcoes):
    pasta = _download_de_anos(tmp_path, "2026-12-11", _de_2026(), anos_dos_orgaos=(2026,))
    con = db.conectar("venda", novo_banco_url())
    _mapa(con)
    total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), **SILENCIO, **opcoes)
    return pasta, con, total


def _linhas(con) -> dict[str, dict]:
    return {l["numero_sequencial_do_item_no_tribunal"]: dict(l)
            for l in con.execute("SELECT * FROM item_do_contrato_do_tribunal ORDER BY 1").fetchall()}


def test_a_carga_grava_cada_item_com_quantidade_unidade_e_preco_unitario(novo_banco_url, tmp_path):
    _, con, total = _banco_com_a_carga(novo_banco_url, tmp_path)
    try:
        linhas = _linhas(con)
        assert sorted(linhas) == ["1", "2", "4", "6", "7"]  # a chave repetida (2) fica uma vez, com a última linha
        um = linhas["1"]
        assert (um["numero_sequencial_no_tribunal"], um["ano_do_exercicio"], um["codigo_ibge_da_cidade"]) == ("10", 2026, IBGE)
        assert (um["descricao"], um["unidade_de_medida"], um["codigo_do_item"], um["origem_do_codigo"]) == (
            "PARAFUSO SEXTAVADO ACO", "UNIDADE", "123", "4 - PRÓPRIO")
        assert (um["quantidade"], str(um["preco_unitario"])) == (2, "50.25")  # decimal exato, sem 50.250000000001
        assert linhas["2"]["descricao"] == "Lâmpada LED 9W (declarada de novo)"
        assert (linhas["6"]["quantidade"], linhas["6"]["preco_unitario"]) == (None, None)  # sem número, o item fica, sem preço
        assert linhas["7"]["unidade_de_medida"] is None and str(linhas["7"]["quantidade"]) == "1.5"
        # 6 linhas no arquivo, 5 itens na tabela: a repetida não conta duas vezes.
        assert (total["itens_no_arquivo"], total["itens"], total["contratos"]) == (5, 5, 3)
    finally:
        con.close()


def test_a_soma_de_quantidade_vezes_preco_fecha_com_o_valor_do_contrato(novo_banco_url, tmp_path, capsys):
    url = novo_banco_url()
    pasta = _download_de_anos(tmp_path, "2026-12-11", _de_2026(), anos_dos_orgaos=(2026,))
    con = db.conectar("venda", url)
    try:
        _mapa(con)
        assert tce_mg.main(["carregar", str(pasta), "--banco", url]) == 0
        # Contrato 10: 2 x 50,25 + 3 x 100 = 400,50 (fecha). Contrato 20: 10 contra 1.000 (não fecha). O 999 não está na tabela.
        assert itens.contar(con, IBGE, 2026) == {"itens": 5, "contratos_com_item": 3, "contratos_fora_da_tabela": 1,
                                                 "contratos_que_fecham": 1}
        assert itens.contar(con, IBGE) == itens.contar(con, IBGE, 2026)
        assert itens.contar(con, "3100104")["itens"] == 0
        capsys.readouterr()
        assert tce_mg.main(["itens", "--ibge", IBGE, "--ano", "2026", "--banco", url]) == 0  # o comando da prova
        assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["contratos_que_fecham"] == 1
    finally:
        con.close()


def test_carregar_de_novo_nao_repete_item_e_so_o_que_mudou_manda_so_o_novo(novo_banco_url, tmp_path):
    pasta, con, _ = _banco_com_a_carga(novo_banco_url, tmp_path)
    try:
        antes = _linhas(con)
        # O disparo simulado da carga do dia: a mesma pasta, comparada com o banco, não manda item nenhum.
        total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), so_o_que_mudou=True, **SILENCIO)
        assert (total["itens"], total["itens_novos"], total["itens_mudados"]) == (0, 0, 0)
        assert _linhas(con) == antes
        # Uma pasta mais nova com um item novo e um preço corrigido manda só esses dois.
        mais_nova = _de_2026()
        mais_nova[2026]["itemContrato"] += [_item("8", "30", "TINTA ACRILICA 18L", "4", "12.5")]
        mais_nova[2026]["itemContrato"][0] = _item("1", "10", "PARAFUSO SEXTAVADO ACO", "2", "51")
        nova = _download_de_anos(tmp_path / "nova", "2026-12-18", mais_nova, anos_dos_orgaos=(2026,))
        total = tce_mg.carregar(str(nova), tce_mg.DestinoBanco(con), so_o_que_mudou=True, **SILENCIO)
        assert (total["itens"], total["itens_novos"], total["itens_mudados"]) == (2, 1, 1)
        depois = _linhas(con)
        assert sorted(depois) == ["1", "2", "4", "6", "7", "8"]
        assert depois["1"]["preco_unitario"] == 51 and depois["1"]["data_do_arquivo"] == "2026-12-18"
        assert depois["2"] == antes["2"]  # o item que não mudou não foi regravado
    finally:
        con.close()


def test_so_itens_grava_so_a_tabela_dos_itens_sem_tocar_em_contrato_nem_no_progresso(novo_banco_url, tmp_path):
    pasta = _download_de_anos(tmp_path, "2026-12-11", _de_2026(), anos_dos_orgaos=(2026,))
    con = db.conectar("venda", novo_banco_url())
    try:
        _mapa(con)
        total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), so_itens=True, **SILENCIO)
        assert (total["itens"], total["contratos"], total["termos"]) == (5, 0, 0)
        assert con.execute("SELECT COUNT(*) FROM contrato_do_tribunal_de_contas_de_minas").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM progresso_da_leitura_por_data_e_fonte").fetchone()[0] == 0
        assert len(_linhas(con)) == 5
    finally:
        con.close()


def test_a_busca_por_palavras_usa_o_indice_criado_com_a_tabela_e_ignora_acento_e_maiuscula(novo_banco_url, tmp_path):
    _, con, _ = _banco_com_a_carga(novo_banco_url, tmp_path)
    try:
        expressao = ("to_tsvector('portuguese', translate(descricao, "
                     "'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ', "
                     "'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz'))")
        achou = con.execute(f"SELECT numero_sequencial_do_item_no_tribunal FROM item_do_contrato_do_tribunal "
                            f"WHERE {expressao} @@ plainto_tsquery('portuguese', 'lampada') ORDER BY 1").fetchall()
        assert [l[0] for l in achou] == ["2"]
        con.execute("SET enable_seqscan = off")
        plano = json.dumps(con.execute(
            f"EXPLAIN (FORMAT JSON) SELECT 1 FROM item_do_contrato_do_tribunal WHERE {expressao} @@ plainto_tsquery('portuguese', 'parafusos')"
        ).fetchone()[0])
        assert "idx_item_do_contrato_do_tribunal_palavras_da_descricao" in plano  # o plural acha o singular, pelo índice
    finally:
        con.close()


def test_a_funcao_do_banco_grava_e_conta_os_itens_e_recusa_pedido_fora_da_regra(novo_banco_url):
    con = db.conectar("venda", novo_banco_url())
    try:
        assert "itens_do_contrato_do_tribunal.gravar" in banco.OPERACOES and "itens_do_contrato_do_tribunal.contar" in banco.OPERACOES
        linha = {"numero_sequencial_do_item_no_tribunal": "1", "numero_sequencial_no_tribunal": "10", "ano_do_exercicio": 2026,
                 "codigo_ibge_da_cidade": IBGE, "data_do_arquivo": "2026-12-11", "descricao": "PARAFUSO", "quantidade": 2,
                 "preco_unitario": 50.25}
        assert banco.executar(con, "itens_do_contrato_do_tribunal.gravar", {"itens": [linha]}) == {"gravados": 1}
        assert banco.executar(con, "itens_do_contrato_do_tribunal.contar", {"ibge": IBGE})["itens"] == 1
        with pytest.raises(EventoInvalido):
            banco.executar(con, "itens_do_contrato_do_tribunal.gravar", {"itens": [], "outro": 1})
        with pytest.raises(EventoInvalido):
            banco.executar(con, "itens_do_contrato_do_tribunal.contar", {"ano": 2026})  # a função exige a cidade
        for ruim in ({**linha, "preco_unitario": -1}, {**linha, "preco_unitario": True}, {**linha, "descricao": " "},
                     {**linha, "numero_sequencial_do_item_no_tribunal": "x1"}, {**linha, "campo_novo": 1},
                     {**linha, "codigo_ibge_da_cidade": "123"}, {**linha, "data_do_arquivo": "11/12/2026"}):
            with pytest.raises(itens.PedidoInvalido):
                itens.gravar(con, [ruim])
        with pytest.raises(itens.PedidoInvalido):
            itens.gravar(con, [linha] * (itens.MAXIMO_POR_PEDIDO + 1))
    finally:
        con.close()


def test_o_arquivo_de_volta_apaga_a_tabela_e_a_ida_de_novo_a_recria(novo_banco_url):
    con = db.conectar("venda", novo_banco_url())
    try:
        assert "item_do_contrato_do_tribunal" in db.tabelas(con)
        volta = db.PASTA_MIGRACOES / "volta" / "0031_item_do_contrato_do_tribunal.sql"
        with db.escrever(con):
            for comando in db.declaracoes(volta.read_text(encoding="utf-8")):
                con.execute(comando)
        assert "item_do_contrato_do_tribunal" not in db.tabelas(con)
        with db.escrever(con):
            for comando in db.declaracoes((db.PASTA_MIGRACOES / "0031_item_do_contrato_do_tribunal.sql").read_text(encoding="utf-8")):
                con.execute(comando)
        assert "item_do_contrato_do_tribunal" in db.tabelas(con)
    finally:
        con.close()


def test_a_carga_so_le_o_itemcontrato_das_cidades_pedidas_e_o_pacote_sem_o_arquivo_nao_quebra(novo_banco_url, tmp_path):
    sem_itens = {2026: {"contratos": _de_2026()[2026]["contratos"]}}
    pasta = _download_de_anos(tmp_path, "2026-12-11", sem_itens, anos_dos_orgaos=(2026,))
    con = db.conectar("venda", novo_banco_url())
    try:
        _mapa(con)
        total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), **SILENCIO)
        assert (total["contratos"], total["itens_no_arquivo"], total["itens"]) == (3, 0, 0)
        total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), cidades=["3100104"], **SILENCIO)
        assert total["cidades"] == 0
    finally:
        con.close()
    shutil.rmtree(pasta)
