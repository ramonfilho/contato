"""O job da carga (roadmap 2.4): python -m contato.jobs.carga_fontes grava as quatro fontes nas duas instâncias, sem rede."""
import json

import pytest

from contato import db
from contato.jobs import carga_fontes
from tests.cadastro_apoio import semear_banco


def _rodar(pasta_dados, banco, instancia, *extra):
    return carga_fontes.main(["--instancia", instancia, "--pasta-dados", str(pasta_dados), "--banco", str(banco), *extra])


def _conta(con, sql):
    return con.execute(sql).fetchone()[0]


def test_venda_todas_as_fontes(pasta_dados, novo_banco_url, capsys):
    banco = novo_banco_url()
    semear_banco(banco, "venda")
    assert _rodar(pasta_dados, banco, "venda") == 0
    saida = capsys.readouterr().out
    assert "venda ibge:" not in saida
    for fonte in ("receita", "tse", "sapl"):
        assert f"venda {fonte}:" in saida
    con = db.conectar("venda", banco)
    assert _conta(con, "SELECT COUNT(*) FROM municipio") == 4
    assert _conta(con, "SELECT COUNT(*) FROM orgao") == 7
    assert _conta(con, "SELECT COUNT(*) FROM orgao WHERE tipo = 'prefeitura'") == 4
    assert _conta(con, "SELECT COUNT(*) FROM municipio WHERE sg_ue_tse IS NOT NULL") == 3
    # do TSE de 2024: 3 prefeitos, 1 vice e 2 vereadores. Do TSE de 2022: governador, vice, senador e deputado federal
    # de Minas. E 1 vereador do SAPL. A venda não guarda suplente nem não eleito (16/11/2026).
    assert _conta(con, "SELECT COUNT(*) FROM pessoa") == 11
    assert _conta(con, "SELECT COUNT(*) FROM pessoa WHERE uf = 'MG'") == 4
    assert _conta(con, "SELECT COUNT(*) FROM pessoa WHERE papel_publico IN ('nao_eleito', 'suplente')") == 0
    assert _conta(con, "SELECT COUNT(*) FROM pessoa WHERE papel_publico = 'lideranca'") == 0
    run = con.execute("SELECT job, estado, itens, lidas, gravadas FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                      "ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run)[:2] == ("carga_fontes", "ok") and run["itens"] > 0
    # As contagens da rodada (item 0.1.18): no banco vazio, gravada é a linha que está lá, menos as cidades, que já estavam.
    no_banco = sum(_conta(con, f"SELECT COUNT(*) FROM {t}") for t in ("orgao", "pessoa", "forma_de_contato"))
    lidos = {c: int(v) for c, v in con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte "
                                               "WHERE chave LIKE '%\\_lidos'")}
    assert run["gravadas"] == no_banco and run["lidas"] == sum(lidos.values()) + 1  # mais o vereador do SAPL de cidade fora do cadastro
    marcas = {c: v for c, v in con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE '%.ultima_data'")}
    assert set(marcas) == {"receita.ultima_data", "tse_2024.ultima_data", "tse_2022.ultima_data",
                           "sapl.ultima_data"}
    con.close()


def test_partido_nao_carrega_orgao_e_guarda_todos_os_candidatos(pasta_dados, novo_banco_url, capsys):
    banco = novo_banco_url()
    semear_banco(banco, "partido")
    assert _rodar(pasta_dados, banco, "partido") == 0
    assert "o partido nao carrega orgao da Receita" in capsys.readouterr().out
    con = db.conectar("partido", banco)
    assert _conta(con, "SELECT COUNT(*) FROM orgao") == 0
    papeis = {p for (p,) in con.execute("SELECT DISTINCT papel_publico FROM pessoa")}
    assert papeis == {"prefeito", "vice", "vereador", "suplente", "nao_eleito",
                      "governador", "vice_governador", "senador", "deputado_federal"}
    assert _conta(con, "SELECT COUNT(*) FROM pessoa WHERE base_legal IS NOT NULL") == 0
    con.close()


def test_a_uf_br_traz_o_presidente_so_com_a_fonte_tse(pasta_dados, novo_banco_url):
    banco = novo_banco_url()
    assert _rodar(pasta_dados, banco, "partido", "--fonte", "tse", "--uf", "BR") == 0
    con = db.conectar("partido", banco)
    assert _conta(con, "SELECT COUNT(*) FROM pessoa WHERE uf = 'BR'") == 3  # presidente, vice e o não eleito
    con.close()
    # a venda guarda do BR só o presidente e o vice-presidente eleitos (v0.5.4)
    venda = novo_banco_url()
    assert _rodar(pasta_dados, venda, "venda", "--fonte", "tse", "--uf", "BR") == 0
    con = db.conectar("venda", venda)
    papeis = {p for (p,) in con.execute("SELECT papel_publico FROM pessoa WHERE uf = 'BR'")}
    assert papeis == {"presidente", "vice_presidente"}
    con.close()
    with pytest.raises(SystemExit):
        _rodar(pasta_dados, banco, "partido", "--uf", "BR")


@pytest.mark.parametrize("instancia", ["venda", "partido"])
def test_rodar_de_novo_nao_muda_nenhuma_contagem(pasta_dados, novo_banco_url, instancia):
    banco = novo_banco_url()
    tabelas = ("municipio", "orgao", "pessoa", "forma_de_contato")
    semear_banco(banco, instancia)
    assert _rodar(pasta_dados, banco, instancia) == 0
    con = db.conectar(instancia, banco)
    antes = [_conta(con, f"SELECT COUNT(*) FROM {t}") for t in tabelas]
    con.close()
    assert _rodar(pasta_dados, banco, instancia) == 0
    con = db.conectar(instancia, banco)
    assert [_conta(con, f"SELECT COUNT(*) FROM {t}") for t in tabelas] == antes
    assert _conta(con, "SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'carga_fontes' AND estado = 'ok'") == 2
    con.close()


def test_uma_fonte_so(pasta_dados, novo_banco_url, capsys):
    banco = novo_banco_url()
    semear_banco(banco, "venda")
    assert _rodar(pasta_dados, banco, "venda", "--fonte", "receita") == 0
    linhas = [l for l in capsys.readouterr().out.splitlines() if l.startswith("[carga_fontes] venda")]
    assert len(linhas) == 1 and json.loads(linhas[0].split(": ", 1)[1])["lidos"] == 7
    with pytest.raises(SystemExit):  # a fonte ibge saiu do job em 14/12/2026, com o download
        _rodar(pasta_dados, banco, "venda", "--fonte", "ibge")


def test_arquivo_ausente_falha_e_a_run_guarda_o_erro(novo_banco_url, tmp_path):
    banco = novo_banco_url()
    semear_banco(banco, "venda")
    assert _rodar(tmp_path / "vazia", banco, "venda", "--fonte", "receita") == 1
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, erro FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'carga_fontes'").fetchone()
    assert run[0] == "falhou" and "Municipios.zip" in run[1]
    con.close()


def test_a_receita_le_o_cnpj_das_prefeituras_no_cadastro_e_para_quando_falta(pasta_dados, novo_banco_url):
    """Desde 14/12/2026 a pasta de dados não tem arquivo do IBGE nem do Siconfi. O CNPJ de cada prefeitura vem da tabela
    orgao, e a carga para com o motivo escrito quando uma cidade está sem prefeitura no cadastro."""
    assert not (pasta_dados / "ibge").exists()
    banco = novo_banco_url()
    semear_banco(banco, "venda", prefeituras=False)
    assert _rodar(pasta_dados, banco, "venda", "--fonte", "receita") == 1
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, erro FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'carga_fontes'").fetchone()
    assert run[0] == "falhou" and "4 municipios de MG sem prefeitura no cadastro" in run[1]
    assert _conta(con, "SELECT COUNT(*) FROM orgao") == 0
    con.close()
    semear_banco(banco, "venda")
    assert _rodar(pasta_dados, banco, "venda", "--fonte", "receita") == 0
    con = db.conectar("venda", banco)
    assert _conta(con, "SELECT COUNT(*) FROM orgao WHERE tipo = 'prefeitura'") == 4
    assert _conta(con, "SELECT COUNT(*) FROM orgao") == 7
    con.close()


def test_as_linhas_da_rodada_do_dom_amm_tiram_o_ato_que_fica_de_fora():
    lido = {"materias_lidas": 40, "nomeacao": 6, "exoneracao": 3, "assinatura": 2, "substituicao": 1, "nome_de_cidade": 1,
            "ato_sem_municipio": 2, "pessoa_nova": 5}
    assert carga_fontes._linhas("dom_amm", lido) == (40, 8)
    assert carga_fontes._linhas("dom_amm", {"pulada": "sem materia"}) == (0, 0)
