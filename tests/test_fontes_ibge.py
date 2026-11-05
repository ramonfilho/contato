"""A lista de municípios (contato/fontes/ibge.py): IBGE mais Siconfi, gravada em municipio sem apagar o que outras tarefas escrevem."""
import json

import pytest

from contato import db
from contato.fontes import ibge


def test_ler_municipios_junta_localidades_e_siconfi(pasta_dados):
    municipios = ibge.ler_municipios("MG", pasta_dados)
    assert [m["ibge"] for m in municipios] == ["3100104", "3100203", "3106200", "3122355"]
    abadia = municipios[0]
    assert abadia == {"ibge": "3100104", "nome": "Abadia dos Dourados", "uf": "MG", "populacao": 1000,
                      "regiao_imediata": "Regiao Teste", "cnpj_prefeitura": "18000001000101"}


def test_ler_municipios_ignora_ente_estadual_e_de_outra_uf(pasta_dados):
    # o Siconfi sintético tem um ente estadual de MG e um município de SP: nenhum entra
    assert {m["ibge"] for m in ibge.ler_municipios("MG", pasta_dados)}.isdisjoint({"3100000", "3500000"})


def test_municipio_do_ibge_fora_do_siconfi_e_erro(tmp_path):
    (tmp_path / "ibge").mkdir()
    (tmp_path / "ibge" / "municipios.json").write_text(json.dumps([{"id": 3100104, "nome": "Abadia dos Dourados"}]))
    (tmp_path / "ibge" / "siconfi_entes.json").write_text(json.dumps({"items": []}))
    with pytest.raises(ValueError, match="3100104"):
        ibge.ler_municipios("MG", tmp_path)


def test_carregar_grava_e_nao_apaga_o_que_outras_tarefas_escrevem(novo_banco_url, pasta_dados, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    municipios = ibge.ler_municipios("MG", pasta_dados)
    assert ibge.carregar(con, municipios) == 4
    with db.escrever(con):
        con.execute("UPDATE municipio SET sg_ue_tse = '10015', nota = 7.5, onda = 2 WHERE ibge = '3100104'")
    municipios[0]["populacao"] = 7777
    ibge.carregar(con, municipios)
    linha = con.execute("SELECT populacao, sg_ue_tse, nota, onda FROM municipio WHERE ibge = '3100104'").fetchone()
    assert tuple(linha) == (7777, "10015", 7.5, 2)
    assert con.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == 4
    assert con.execute("SELECT valor FROM meta WHERE chave = 'ibge.municipios_lidos'").fetchone()[0] == "4"
    con.close()
