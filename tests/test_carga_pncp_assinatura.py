"""O job do leitor de assinaturas: python -m contato.jobs.carga_pncp_assinatura, com a rede e o modelo simulados."""
from contato import db
from contato.fontes import pncp_assinatura as p
from contato.jobs import carga_fontes, carga_pncp_assinatura

from tests.test_pncp_assinatura import TEXTOS, _api_de_editais, _rede


def _banco_com_prefeituras(pasta_dados, novo_banco_url):
    banco = novo_banco_url()
    assert carga_fontes.main(["--instancia", "venda", "--pasta-dados", str(pasta_dados), "--banco", str(banco),
                              "--fonte", "ibge"]) == 0
    assert carga_fontes.main(["--instancia", "venda", "--pasta-dados", str(pasta_dados), "--banco", str(banco),
                              "--fonte", "receita"]) == 0
    return banco


def _modelo(janela, instancia, variavel, *, uso):
    uso.chamadas += 1
    uso.tokens_entrada += 800
    uso.tokens_saida += 50
    return [p.Assinatura("Bia Souza Lima", "Pregoeira", "servidor", "modelo")]


def test_job_grava_pessoas_porta_e_o_custo_do_modelo_em_runs(pasta_dados, novo_banco_url, capsys):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3", "--modalidades", "6"]
    rede, _ = _rede(_api_de_editais(), tentativas=2)
    assert carga_pncp_assinatura.main(argv, rede=rede, ler_texto=TEXTOS.get, modelo=_modelo) == 0
    saida = capsys.readouterr().out
    assert "venda 2026-10-18..2026-10-20" in saida and '"pessoas": 2' in saida
    con = db.conectar("venda", banco)
    run = con.execute("SELECT job, estado, itens, modelo, tokens_entrada, tokens_saida, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                      "ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("carga_pncp_assinatura", "ok", 3, "claude-haiku-5-5", 800, 50, 0.000105)
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'pncp' AND ibge IS NULL").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM forma_de_contato WHERE origem = 'pncp' AND setor = 'licitacao'").fetchone()[0] == 1
    con.close()


def test_job_sem_modelo_nao_grava_custo(pasta_dados, novo_banco_url):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3", "--sem-modelo"]
    assert carga_pncp_assinatura.main(argv, rede=_rede(_api_de_editais())[0], ler_texto=TEXTOS.get,
                                      modelo=lambda *a, **k: (_ for _ in ()).throw(AssertionError("chamou"))) == 0
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, itens, modelo, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("ok", 2, None, 0)
    con.close()


def test_rodada_que_cai_no_meio_guarda_os_tokens_do_modelo_em_runs(pasta_dados, novo_banco_url):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)

    def modelo_e_depois_cai(janela, instancia, variavel, *, uso):
        _modelo(janela, instancia, variavel, uso=uso)
        raise RuntimeError("queda depois da chamada ao modelo")

    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3", "--modalidades", "6"]
    assert carga_pncp_assinatura.main(argv, rede=_rede(_api_de_editais())[0], ler_texto=TEXTOS.get,
                                      modelo=modelo_e_depois_cai) != 0
    con = db.conectar("venda", banco)
    run = con.execute("SELECT estado, modelo, tokens_entrada, tokens_saida FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(run) == ("falhou", "claude-haiku-5-5", 800, 50)
    con.close()


def test_partido_pula_o_job(novo_banco_url, tmp_path, capsys):
    banco = novo_banco_url()
    assert carga_pncp_assinatura.main(["--instancia", "partido", "--banco", str(banco)], rede=_rede(lambda *a: 1 / 0)[0]) == 0
    assert "partido: pulada" in capsys.readouterr().out
    con = db.conectar("partido", banco)
    assert tuple(con.execute("SELECT job, estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()) == ("carga_pncp_assinatura", "ok", 0)
    con.close()
