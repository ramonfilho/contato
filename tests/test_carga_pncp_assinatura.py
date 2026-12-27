"""O job do leitor de assinaturas: python -m contato.jobs.carga_pncp_assinatura, com a rede e o modelo simulados."""
import json

import pytest

from contato import db
from contato.fontes import pncp_assinatura as p
from contato.jobs import carga_fontes, carga_pncp_assinatura

from tests.cadastro_apoio import semear_banco
from tests.test_pncp_assinatura import TEXTOS, _api_de_editais, _rede


def _banco_com_prefeituras(pasta_dados, novo_banco_url):
    banco = novo_banco_url()
    semear_banco(banco, "venda")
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


# ---------- o teto de 50 minutos da rodada (13/12/2026: a tarefa foi morta pelo serviço com 1 hora, 2 vezes) ----------

def test_job_passa_o_teto_de_50_minutos_por_padrao_e_o_zero_tira_o_teto(pasta_dados, novo_banco_url, monkeypatch):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    vistos = []

    def levantar(con, instancia, variavel, **kwargs):
        vistos.append(kwargs["teto_s"])
        return {"pessoas": 0, "portas_email": 0}

    monkeypatch.setattr(p, "levantar", levantar)
    base_argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3"]
    assert carga_pncp_assinatura.main(base_argv) == 0
    assert carga_pncp_assinatura.main(base_argv + ["--teto-minutos", "0"]) == 0
    assert carga_pncp_assinatura.main(base_argv + ["--teto-minutos", "12.5"]) == 0
    assert vistos == [3000.0, 0.0, 750.0]


def test_job_que_bate_no_teto_fecha_o_historico_ok_diz_o_que_ficou_e_sai_com_o_codigo_da_sobra(pasta_dados, novo_banco_url, capsys):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    agora = [0.0]

    def relogio():  # cada leitura do relógio anda 1 hora: o prazo vence antes do primeiro pedido
        agora[0] += 3600.0
        return agora[0]

    pedidos = []

    def abrir(url, limite_s, maximo_bytes):
        pedidos.append(url)
        raise AssertionError("o job pediu ao Portal depois do teto")

    rede, _ = _rede(abrir, relogio=relogio)
    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "21", "--modalidades", "6,4",
            "--sem-modelo"]
    assert carga_pncp_assinatura.main(argv, rede=rede) == carga_pncp_assinatura.CODIGO_COM_SOBRA == 75
    saida = capsys.readouterr().out
    assert '"parou_no_teto": true' in saida and '"janelas_para_a_proxima": 6' in saida and pedidos == []
    con = db.conectar("venda", banco)
    assert con.execute("SELECT estado FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'carga_pncp_assinatura' "
                       "ORDER BY id DESC LIMIT 1").fetchone()[0] == "ok"
    con.close()


def test_job_com_o_portal_recusando_fecha_sem_insistir_e_o_resumo_diz_quantas_janelas_ficaram(pasta_dados, novo_banco_url, capsys):
    """Em 14/12/2026 a consulta recebeu HTTP 429, o job insistiu 245 vezes, perdeu 32 janelas e fechou dizendo
    janelas_para_a_proxima 0. Agora o primeiro 429 para os pedidos, e as 6 janelas da rodada ficam gravadas."""
    from email.message import Message
    import urllib.error

    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    pedidos = []

    def abrir(url, limite_s, maximo_bytes):
        pedidos.append(url)
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", Message(), None)

    rede, esperas = _rede(abrir)
    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "21", "--modalidades", "6,4",
            "--sem-modelo"]
    assert carga_pncp_assinatura.main(argv, rede=rede) == carga_pncp_assinatura.CODIGO_COM_SOBRA  # o e-mail de aviso sai
    lido = capsys.readouterr()
    saida = lido.out
    assert "saída 75, porque a rodada deixou 6 janela(s) da consulta para a próxima (portal_recusou true)" in lido.err
    assert len(pedidos) == 1 and esperas == []  # um pedido recusado, nenhuma nova tentativa
    assert '"portal_recusou": true' in saida and '"janelas_para_a_proxima": 6' in saida and '"janelas_perdidas": 0' in saida
    assert '"pausa_da_proxima_consulta_s": 2.0' in saida and '"parou_no_teto": false' in saida
    con = db.conectar("venda", banco)
    estado = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                         (p.CHAVE_DA_CONSULTA,)).fetchone()[0]
    assert len(json.loads(estado)["pendentes"]) == 6


# ---------- o código de saída que avisa da sobra (14/12/2026, decisão 1014 do registro do Escritório) ----------

@pytest.mark.parametrize("resumo, codigo", [
    ({"janelas_para_a_proxima": 0, "portal_recusou": False}, 0),
    ({"janelas_para_a_proxima": 16, "portal_recusou": True}, 75),  # a carga das 13:33 de 14/12/2026
    ({"janelas_para_a_proxima": 6, "portal_recusou": False}, 75),  # o teto de tempo, sem recusa
    ({"janelas_para_a_proxima": 0, "portal_recusou": True}, 75),   # a recusa na leitura do edital, sem janela pendente
    ({"janelas_para_a_proxima": 0, "portal_recusou": False, "prefeituras_para_a_proxima": 40}, 0),
    ({}, 0),  # o resumo sem os dois campos não vira aviso
])
def test_o_codigo_de_saida_e_75_so_quando_sobra_janela_ou_o_portal_recusa(pasta_dados, novo_banco_url, monkeypatch, capsys,
                                                                         resumo, codigo):
    """A tarefa da nuvem que para com código diferente de 0 vira e-mail pela regra tarefa_parou_com_erro. O código vem
    depois de tudo: o resumo já saiu, o levantamento já pôs as portas em ordem e a linha do histórico já fechou ok."""
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    monkeypatch.setattr(p, "levantar", lambda con, instancia, variavel, **kwargs: {"pessoas": 2, "portas_email": 1, **resumo})
    argv = ["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3"]
    assert carga_pncp_assinatura.main(argv) == codigo
    lido = capsys.readouterr()
    assert "[carga_pncp_assinatura] venda 2026-10-18..2026-10-20: {" in lido.out and "[carga_pncp_assinatura] ok em" in lido.out
    assert ("saída 75" in lido.err) == (codigo == 75)
    con = db.conectar("venda", banco)
    assert tuple(con.execute("SELECT estado, itens, erro FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                             "WHERE job = 'carga_pncp_assinatura' ORDER BY id DESC LIMIT 1").fetchone()) == ("ok", 3, None)
    con.close()


def test_o_job_que_cai_com_excecao_continua_saindo_com_1_e_nao_com_o_codigo_da_sobra(pasta_dados, novo_banco_url, monkeypatch):
    banco = _banco_com_prefeituras(pasta_dados, novo_banco_url)

    def levantar(con, instancia, variavel, **kwargs):
        raise RuntimeError("o banco caiu no meio")

    monkeypatch.setattr(p, "levantar", levantar)
    assert carga_pncp_assinatura.main(["--instancia", "venda", "--banco", str(banco), "--ate", "2026-10-20", "--dias", "3"]) == 1
