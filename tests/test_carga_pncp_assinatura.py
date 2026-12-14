"""O job do leitor de assinaturas: python -m contato.jobs.carga_pncp_assinatura, com a rede e o modelo simulados."""
import json

from contato import db
from contato.fontes import pncp_assinatura as p
from contato.jobs import carga_fontes, carga_pncp_assinatura

from tests.cadastro_apoio import semear_banco
from tests.test_alarme_das_assinaturas import com_sobra, linha_de_resumo, sem_sobra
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
    # a rodada sem sobra grava o ponto 0 do alarme (assinaturas_alarme.tf), e o alarme ligado volta ao normal
    assert sem_sobra(linha_de_resumo(saida)) and not com_sobra(linha_de_resumo(saida))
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


def test_job_que_bate_no_teto_fecha_com_sucesso_e_o_resumo_diz_o_que_ficou(pasta_dados, novo_banco_url, capsys):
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
    assert carga_pncp_assinatura.main(argv, rede=rede) == 0
    saida = capsys.readouterr().out
    assert '"parou_no_teto": true' in saida and '"janelas_para_a_proxima": 6' in saida and pedidos == []
    # a janela que o teto deixou para a próxima rodada liga o alarme, e o job continua fechando com sucesso
    assert com_sobra(linha_de_resumo(saida)) and not sem_sobra(linha_de_resumo(saida))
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
    assert carga_pncp_assinatura.main(argv, rede=rede) == 0
    saida = capsys.readouterr().out
    assert len(pedidos) == 1 and esperas == []  # um pedido recusado, nenhuma nova tentativa
    assert '"portal_recusou": true' in saida and '"janelas_para_a_proxima": 6' in saida and '"janelas_perdidas": 0' in saida
    assert '"pausa_da_proxima_consulta_s": 2.0' in saida and '"parou_no_teto": false' in saida
    # a recusa do Portal liga o alarme pela linha de resumo, e o job continua fechando com sucesso
    assert com_sobra(linha_de_resumo(saida)) and not sem_sobra(linha_de_resumo(saida))
    con = db.conectar("venda", banco)
    estado = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                         (p.CHAVE_DA_CONSULTA,)).fetchone()[0]
    assert len(json.loads(estado)["pendentes"]) == 6
