"""A operação leitura.pagina da função do banco do piloto (18/12/2026): só leitura, lista fechada, sem usuário, senha, sessão nem CPF."""
from __future__ import annotations

import json
import re
from pathlib import Path

import psycopg
import pytest

from contato import db, leitura_do_piloto
from contato.lambdas import EventoInvalido, compras_banco

RAIZ = Path(__file__).resolve().parent.parent
CNPJ = "18715508000131"
AGORA = "2026-12-18T14:00:00-03:00"


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op, argumentos):
        return json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    return _pedir


@pytest.fixture
def com_dados(con):
    with db.escrever(con):
        for n in range(1, 6):
            con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, objeto, valor_estimado, lido_em, atualizado_em) "
                        "VALUES (%s, %s, %s, 100, %s, %s)", (f"{CNPJ}-1-{n:06d}/2026", CNPJ, f"compra {n}", AGORA, AGORA))
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, lido_em, atualizado_em) VALUES ('OUTRO-1', '11111111000191', %s, %s)", (AGORA, AGORA))
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                    "VALUES ('P/2026', %s, 2026, 2, 10, %s, %s)", (CNPJ, AGORA, AGORA))
        for n in (1, 2):
            con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, lido_em) VALUES ('P/2026', %s, %s, 2026, %s, %s)",
                        (n, CNPJ, f"item {n}", AGORA))
        con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, nome_lido, origem, como, calculada_em) "
                    "VALUES ('P/2026', 1, 'SECRETARIA DE OBRAS', 'pdf', 'pdf_unico', %s)", (AGORA,))
        chave = f"{CNPJ}-1-000001/2026"
        con.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) VALUES (%s, 1, %s, 'citou')", (chave, AGORA))
        con.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, titulo, lido_em) VALUES (%s, 1, 'citou', 'Edital 1', %s)", (chave, AGORA))
        con.execute("INSERT INTO referencia_ao_plano_na_compra (chave_compra, sequencial_documento, ordem, id_pca, itens, linha, lida_em) "
                    "VALUES (%s, 1, 1, 'P/2026', '{1,2}', 'ID PCA no PNCP: P/2026 | ID do item no PCA: 1', %s)", (chave, AGORA))
        for chave_c, cnpj_f, nome in (("C1", "12345678000199", "EMPRESA LTDA"), ("C2", "12345678901", "FULANO DE TAL"), ("C3", None, None)):
            con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, fornecedor_cnpj, fornecedor, copiado_em, atualizado_em) "
                        "VALUES ('pncp', %s, %s, %s, %s, %s, %s)", (chave_c, CNPJ, cnpj_f, nome, AGORA, AGORA))
    return con


def todas(pedir, conjunto, limite=2, **extra):
    linhas, depois, paginas = [], None, 0
    while True:
        pedido = {"conjunto": conjunto, "limite": limite, **extra}
        if depois:
            pedido["depois_de"] = depois
        r = pedir("leitura.pagina", pedido)
        linhas += r["linhas"]
        paginas += 1
        depois = r["proxima"]
        if depois is None:
            return linhas, paginas


def test_as_paginas_cobrem_cada_linha_uma_vez_e_em_ordem(com_dados, pedir):
    linhas, paginas = todas(pedir, "compras", limite=2)
    chaves = [l["chave_origem"] for l in linhas]
    assert len(chaves) == 6 and len(set(chaves)) == 6 and chaves == sorted(chaves) and paginas == 3
    itens, _ = todas(pedir, "itens_do_plano", limite=1)
    assert [(i["numero_item"], i["secretaria_lida"]) for i in itens] == [(1, "SECRETARIA DE OBRAS"), (2, None)]
    assert [c["itens"] for c in todas(pedir, "citacoes")[0]] == [[1, 2]]
    for conjunto in ("planos", "documentos", "leituras_de_documentos"):
        assert len(todas(pedir, conjunto)[0]) == 1


def test_o_filtro_de_cnpj_deixa_so_o_orgao(com_dados, pedir):
    linhas, _ = todas(pedir, "compras", cnpj=CNPJ)
    assert len(linhas) == 5 and {l["cnpj_orgao"] for l in linhas} == {CNPJ}


def test_o_fornecedor_so_sai_com_cnpj_de_14_digitos_e_cpf_vira_nulo(com_dados, pedir):
    por_chave = {c["chave_origem"]: c for c in todas(pedir, "contratos")[0]}
    assert por_chave["C1"]["fornecedor_cnpj"] == "12345678000199" and por_chave["C1"]["fornecedor"] == "EMPRESA LTDA"
    assert por_chave["C2"]["fornecedor_cnpj"] is None and por_chave["C2"]["fornecedor"] is None
    assert "12345678901" not in json.dumps(por_chave) and "FULANO" not in json.dumps(por_chave)


def test_pedido_fora_da_lista_fechada_e_recusado(com_dados, pedir):
    for ruim in ({"conjunto": "usuario"}, {"conjunto": "chamada_de_ia"}, {"conjunto": "compras; DROP TABLE usuario"}, {"conjunto": "compras", "sql": "SELECT 1"},
                 {"conjunto": "compras", "limite": 501}, {"conjunto": "compras", "limite": 0}, {"conjunto": "compras", "limite": True},
                 {"conjunto": "compras", "depois_de": "x"}, {"conjunto": "compras", "depois_de": [1]}, {"conjunto": "itens_do_plano", "depois_de": ["P", "1"]},
                 {"conjunto": "compras", "cnpj": "1 OR 1=1"}, {}):
        with pytest.raises(EventoInvalido):
            pedir("leitura.pagina", ruim)


def test_nenhum_conjunto_toca_usuario_senha_sessao_ou_chamada_de_ia(con):
    proibidas = ("usuario", "processo", "prefeitura", "setor", "sistema", "chamada_de_ia", "registro_de_prova_da_ligacao", "secretaria")
    colunas_do_usuario = {l[0] for l in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'usuario'").fetchall()}
    assert colunas_do_usuario, "o teste precisa achar as colunas de senha do usuario"
    for nome, c in leitura_do_piloto.CONJUNTOS.items():
        tabelas = set(re.findall(r"(?:from|join)\s+([a-z_]+)", c["de"].lower()))
        assert tabelas.isdisjoint(proibidas), nome
        nomes = {x.strip().split(" ")[-1].split(".")[-1] for x in c["colunas"].split(",")}
        assert nomes.isdisjoint({"senha", "senha_hash", "hash_da_senha", "token", "sessao", "email", "cpf"}), nome
        assert nomes.isdisjoint(colunas_do_usuario - {"id", "nome", "criado_em", "atualizado_em"}), nome


def test_a_transacao_nao_deixa_escrever_e_a_leitura_nao_muda_nada(com_dados, pedir):
    antes = com_dados.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0]
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        with leitura_do_piloto.transacao_so_leitura(com_dados):
            com_dados.execute("DELETE FROM compra_publicada_do_orgao")
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        with leitura_do_piloto.transacao_so_leitura(com_dados):
            com_dados.execute("UPDATE compra_publicada_do_orgao SET objeto = 'x'")
    todas(pedir, "compras")
    assert com_dados.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0] == antes
    assert com_dados.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE objeto = 'x'").fetchone()[0] == 0
    with db.escrever(com_dados):  # a transação de leitura terminou: a conexão volta a escrever
        com_dados.execute("UPDATE compra_publicada_do_orgao SET objeto = 'ok' WHERE chave_origem = 'OUTRO-1'")


def test_resposta_grande_e_cortada_e_o_cursor_aponta_a_ultima_linha_que_coube(com_dados, pedir, monkeypatch):
    monkeypatch.setattr(leitura_do_piloto, "BYTES_MAXIMOS_DA_RESPOSTA", 800)
    r = pedir("leitura.pagina", {"conjunto": "compras", "limite": 500})
    assert 1 <= len(r["linhas"]) < 6 and r["proxima"] == [r["linhas"][-1]["chave_origem"]]
    linhas, _ = todas(pedir, "compras", limite=500)
    assert len(linhas) == 6


def test_a_operacao_esta_na_mesma_funcao_sem_endereco_publico_nem_permissao_nova():
    assert "leitura.pagina" in compras_banco.OPERACOES
    for ruim in ({"op": "leitura.sql", "sql": "SELECT 1"}, {"op": "leitura"}, "leitura.pagina", None):
        assert compras_banco.handler(ruim)["ok"] is False
    for arquivo in (RAIZ / "carga_mapa" / "terraform").glob("*.tf"):
        texto = arquivo.read_text()
        for bloco in re.findall(r'resource "aws_lambda_(?:function_url|permission)" "[^"]+" \{.*?\n\}', texto, flags=re.S):
            assert "compras_banco" not in bloco, f"{arquivo.name}: a função do banco ganhou endereço ou permissão nova"
