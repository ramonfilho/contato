"""O job do leitor de portais: python -m contato.jobs.carga_portal_prefeitura, com a rede gravada e o modelo simulado."""
from contato import db
from contato.fontes import portal_prefeitura as pp
from contato.jobs import carga_fontes, carga_portal_prefeitura
from tests.cadastro_apoio import semear_banco
from tests.portal_gravado_apoio import Gravada


def _banco_com_prefeituras(pasta_dados, novo_banco_url):
    banco = novo_banco_url()
    semear_banco(banco, "venda")
    assert carga_fontes.main(["--instancia", "venda", "--pasta-dados", str(pasta_dados), "--banco", str(banco),
                              "--fonte", "receita"]) == 0
    return banco


def _leitor_gravado(pasta):
    """Cada cidade do banco lê o portal gravado de `pasta`, como se fosse o site dela."""
    def leitor(rede, cidade):
        gravada = Gravada(pasta)
        return pp.ler_site(gravada.rede(), gravada.mapa["cidade"])
    return leitor


def _modelo(janela, cidade, instancia, variavel, *, uso):
    uso.chamadas += 1
    uso.tokens_entrada += 800
    uso.tokens_saida += 50
    return [pp.Titular("Bia Souza Lima", "Secretária", "Saúde", "modelo", -1, None, "secretario")]


def _leitura_com_janela(cidade):
    leitura = pp.Leitura(cidade=cidade, estado="ok", padrao=1, site="https://www.x.mg.gov.br/", paginas=2)
    leitura.janela_modelo, leitura.url_da_janela = "Bia Souza Lima cuida da Saúde", "https://www.x.mg.gov.br/secretarias"
    return leitura


def test_job_grava_com_as_paginas_gravadas_de_reduto(pasta_dados, novo_banco_url, capsys):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--sem-modelo", "--trabalhadores", "1"]
    assert carga_portal_prefeitura.main(argv, leitor=_leitor_gravado("reduto")) == 0
    saida = capsys.readouterr().out
    assert "venda MG" in saida and '"abriram": 1' in saida and '"com_titular": 1' in saida
    con = db.conectar("venda", banco)
    run = con.execute("SELECT job, estado, itens, modelo, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert run[0] == "carga_portal_prefeitura" and run[1] == "ok" and run[2] > 14 and run[3] is None
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'portal' AND ibge IS NULL AND cnpj_orgao IS NOT NULL").fetchone()[0] == 14
    assert con.execute("SELECT COUNT(*) FROM forma_de_contato WHERE origem = 'site_prefeitura' AND canal = 'telefone'").fetchone()[0] >= 8
    site, horario = con.execute("SELECT site, horario_atendimento FROM orgao WHERE site IS NOT NULL").fetchone()
    assert site.startswith("https://") and horario.startswith("Segunda a sexta")
    nome = con.execute("SELECT nome, pasta FROM pessoa WHERE nome = 'Luziane Pereira Batista Mol'").fetchone()
    assert tuple(nome) == ("Luziane Pereira Batista Mol", "Saúde")
    con.close()


def test_job_rodado_de_novo_nao_duplica_e_pula_o_que_ja_tem_site(pasta_dados, novo_banco_url, capsys):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--sem-modelo", "--trabalhadores", "1"]
    assert carga_portal_prefeitura.main(argv, leitor=_leitor_gravado("tapira")) == 0
    con = db.conectar("venda", banco)
    antes = con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'portal'").fetchone()[0]
    cnpj = con.execute("SELECT cnpj FROM orgao WHERE site IS NOT NULL").fetchone()[0]
    con.close()
    capsys.readouterr()
    assert carga_portal_prefeitura.main(argv + ["--refazer"], leitor=_leitor_gravado("tapira")) == 0
    con = db.conectar("venda", banco)
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'portal' AND cnpj_orgao = %s", (cnpj,)).fetchone()[0] == antes
    con.close()


def test_job_com_modelo_guarda_tokens_e_custo_em_runs(pasta_dados, novo_banco_url):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--trabalhadores", "1"]
    assert carga_portal_prefeitura.main(argv, leitor=lambda rede, cidade: _leitura_com_janela(cidade), modelo=_modelo) == 0
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, modelo, tokens_entrada, tokens_saida, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("ok", "claude-haiku-5-5", 800, 50, 0.000105)
    assert con.execute("SELECT nome FROM pessoa WHERE fonte = 'portal'").fetchone()[0] == "Bia Souza Lima"
    con.close()


def test_job_sem_modelo_nao_chama_o_modelo_e_nao_grava_custo(pasta_dados, novo_banco_url):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--sem-modelo", "--trabalhadores", "1"]

    def proibido(*a, **k):
        raise AssertionError("chamou o modelo")

    assert carga_portal_prefeitura.main(argv, leitor=lambda rede, cidade: _leitura_com_janela(cidade), modelo=proibido) == 0
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, modelo, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("ok", None, 0)
    con.close()


def test_rodada_que_cai_no_meio_guarda_os_tokens_do_modelo_em_runs(pasta_dados, novo_banco_url):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)

    def modelo_e_depois_cai(janela, cidade, instancia, variavel, *, uso):
        _modelo(janela, cidade, instancia, variavel, uso=uso)
        raise RuntimeError("queda depois da chamada ao modelo")

    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--trabalhadores", "1"]
    assert carga_portal_prefeitura.main(argv, leitor=lambda rede, cidade: _leitura_com_janela(cidade), modelo=modelo_e_depois_cai) != 0
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, modelo, tokens_entrada, tokens_saida FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("falhou", "claude-haiku-5-5", 800, 50)
    con.close()


def test_site_que_bloqueia_fica_marcado_e_a_rodada_seguinte_nao_tenta(pasta_dados, novo_banco_url, capsys):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--max-orgaos", "1", "--sem-modelo", "--trabalhadores", "1"]
    bloqueado = lambda rede, cidade: pp.Leitura(cidade=cidade, estado="bloqueado", motivo="403", padrao=1)  # noqa: E731
    assert carga_portal_prefeitura.main(argv, leitor=bloqueado) == 0
    assert '"bloqueados": {"403": 1}' in capsys.readouterr().out
    con = db.conectar("venda", banco)
    marcas = con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE 'portal_prefeitura.bloqueado.%'").fetchall()
    assert len(marcas) == 1 and marcas[0][1].endswith(" 403")
    con.close()
    assert carga_portal_prefeitura.main(argv, leitor=bloqueado) == 0
    saida = capsys.readouterr().out
    assert '"bloqueados_antes": 1' in saida


def test_partido_pula_o_job(novo_banco_url, tmp_path, capsys):
    banco = novo_banco_url()
    assert carga_portal_prefeitura.main(["--instancia", "partido", "--banco", str(banco)]) == 0
    assert "partido: pulada" in capsys.readouterr().out
    con = db.conectar("partido", banco)
    assert tuple(con.execute("SELECT job, estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()) == ("carga_portal_prefeitura", "ok", 0)
    con.close()
