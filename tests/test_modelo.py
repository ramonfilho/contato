"""O gateway com a API simulada: um servidor local responde como a Anthropic, e o SDK real fala com ele por HTTP. Nenhum
teste sai para a internet nem gasta token."""
import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic
import pytest

from contato import config, db, limite, modelo
from contato.modelo import HAIKU, SONNET, Uso

CHAVE_FALSA = "chave-falsa-do-teste"
CAMINHO_MENSAGENS = "/v1/messages"
CAMINHO_LOTES = "/v1/messages/batches"


def mensagem(texto="pede_orcamento", *, nome=HAIKU, parada="end_turn", entrada=10, saida=5, lidos=0, em5m=0, em1h=0, pensou=False):
    conteudo = [{"type": "thinking", "thinking": "", "signature": "assinatura"}] if pensou else []
    if texto is not None:
        conteudo.append({"type": "text", "text": texto})
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": nome,
        "content": conteudo,
        "stop_reason": parada,
        "stop_sequence": None,
        "usage": {
            "input_tokens": entrada,
            "output_tokens": saida,
            "cache_read_input_tokens": lidos,
            "cache_creation_input_tokens": em5m + em1h,
            "cache_creation": {"ephemeral_5m_input_tokens": em5m, "ephemeral_1h_input_tokens": em1h},
        },
    }


class ApiFalsa:
    """Guarda cada pedido e devolve as respostas na ordem, por método e caminho."""

    def __init__(self):
        self.pedidos = []
        self.fila = {}
        falsa = self

        class Atendente(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _responder(self, metodo):
                tamanho = int(self.headers.get("content-length") or 0)
                corpo = self.rfile.read(tamanho) if tamanho else b""
                falsa.pedidos.append(
                    {
                        "metodo": metodo,
                        "caminho": self.path,
                        "cabecalhos": {k.lower(): v for k, v in self.headers.items()},
                        "corpo": json.loads(corpo) if corpo else None,
                    }
                )
                codigo, dados = falsa.fila[(metodo, self.path)].pop(0)
                saida = dados.encode() if isinstance(dados, str) else json.dumps(dados).encode()
                self.send_response(codigo)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(saida)))
                self.end_headers()
                self.wfile.write(saida)

            def do_POST(self):
                self._responder("POST")

            def do_GET(self):
                self._responder("GET")

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atendente)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def responder(self, metodo, caminho, dados, codigo=200):
        self.fila.setdefault((metodo, caminho), []).append((codigo, dados))

    def cliente(self):
        return anthropic.Anthropic(api_key=CHAVE_FALSA, base_url=self.url, max_retries=0)

    def fechar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture
def api():
    falsa = ApiFalsa()
    yield falsa
    falsa.fechar()


@pytest.fixture(autouse=True)
def limite_livre(monkeypatch):
    """O gestor de limite só existe no Mac, e os testes que o conferem trocam esta resposta."""
    monkeypatch.setattr(limite, "pode_chamar_modelo", lambda origem="job": (True, ""))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


@pytest.fixture
def cfg():
    return config.carregar("venda")


def com_teto(cfg, valor):
    return dataclasses.replace(cfg, dados={**cfg.dados, "modelo": {"teto_diario_usd": valor}})


def gasto_anterior(con, custo, inicio=None):
    with db.escrever(con):
        con.execute(
            "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, inicio, estado, custo_usd) VALUES ('modelo.classificar', %s, %s, 'ok', %s)",
            ("a" * 32, inicio or db.agora_iso(), custo),
        )


def linha_de(con, run_id):
    return con.execute("SELECT * FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE run_id = %s", (run_id,)).fetchone()


def test_classificar_vai_ao_haiku_com_o_bloco_fixo_em_cache(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    r = modelo.chamar(cfg, "classificar", "manda a proposta por aqui", bloco_fixo="instrucao fixa", con=con, cliente=api.cliente())
    assert r.texto == "pede_orcamento"
    corpo = api.pedidos[0]["corpo"]
    assert corpo["model"] == HAIKU
    assert corpo["output_config"] == {"effort": "low"}
    assert corpo["system"] == [{"type": "text", "text": "instrucao fixa", "cache_control": {"type": "ephemeral"}}]
    assert corpo["messages"] == [{"role": "user", "content": "manda a proposta por aqui"}]


def test_escrever_a_resposta_vai_ao_sonnet_na_chamada_normal(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem("texto da resposta", nome=SONNET))
    r = modelo.chamar(cfg, "escrever_resposta", "dados", con=con, cliente=api.cliente())
    assert api.pedidos[0]["corpo"]["model"] == SONNET
    assert "system" not in api.pedidos[0]["corpo"]
    assert r.modelo == SONNET


def test_a_chamada_grava_modelo_tokens_e_custo_em_runs(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(entrada=100, saida=20, lidos=800, em5m=600))
    r = modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    esperado = (100 * 0.1 + 20 * 0.5 + 800 * 0.01 + 600 * 0.125) / 1e6
    assert r.custo_usd == pytest.approx(esperado)
    linha = linha_de(con, r.run_id)
    assert linha["job"] == "modelo.classificar"
    assert linha["estado"] == "ok"
    assert linha["modelo"] == HAIKU
    assert linha["itens"] == 1
    assert linha["lote"] == 0
    assert (linha["tokens_entrada"], linha["tokens_saida"]) == (100, 20)
    assert (linha["tokens_cache_lidos"], linha["tokens_cache_escritos"]) == (800, 600)
    assert linha["custo_usd"] == pytest.approx(esperado)
    assert linha["fim"] is not None


def test_dentro_de_um_job_o_custo_soma_na_linha_dele(api, con, cfg):
    run_id = "b" * 32
    with db.escrever(con):
        con.execute("INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, inicio, estado) VALUES ('caixa', %s, %s, 'rodando')", (run_id, db.agora_iso()))
    for _ in range(2):
        api.responder("POST", CAMINHO_MENSAGENS, mensagem(entrada=100, saida=20))
        modelo.chamar(cfg, "classificar", "oi", con=con, run_id=run_id, cliente=api.cliente())
    linha = linha_de(con, run_id)
    assert (linha["job"], linha["estado"]) == ("caixa", "rodando")
    assert (linha["tokens_entrada"], linha["tokens_saida"]) == (200, 40)
    assert linha["custo_usd"] == pytest.approx(2 * (100 * 0.1 + 20 * 0.5) / 1e6)
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 1


def test_o_teto_barra_a_chamada_antes_de_ela_sair(api, con, cfg):
    gasto_anterior(con, 0.002)
    with pytest.raises(modelo.TetoEstourado, match="teto"):
        modelo.chamar(com_teto(cfg, 0.001), "classificar", "oi", con=con, cliente=api.cliente())
    assert api.pedidos == []
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 1


def test_o_teto_barra_tambem_o_lote(api, con, cfg):
    gasto_anterior(con, 0.002)
    with pytest.raises(modelo.TetoEstourado):
        modelo.chamar(com_teto(cfg, 0.001), "escrever_abordagem", {"a": "dados"}, con=con, cliente=api.cliente())
    assert api.pedidos == []


def test_abaixo_do_teto_a_chamada_sai(api, con, cfg):
    gasto_anterior(con, 0.0005)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    modelo.chamar(com_teto(cfg, 0.001), "classificar", "oi", con=con, cliente=api.cliente())
    assert len(api.pedidos) == 1


def test_o_teto_conta_so_o_gasto_de_hoje(api, con, cfg):
    gasto_anterior(con, 5.0, inicio="2026-01-02T10:00:00-03:00")
    assert modelo.gasto_hoje(con) == 0
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    modelo.chamar(com_teto(cfg, 0.001), "classificar", "oi", con=con, cliente=api.cliente())
    assert len(api.pedidos) == 1


def test_sem_teto_no_toml_nada_barra_porque_ele_decidiu_medir_antes(api, con, cfg):
    assert "teto_diario_usd" not in cfg.dados.get("modelo", {})
    gasto_anterior(con, 999.0)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    assert len(api.pedidos) == 1


def test_o_gestor_de_limite_barra_a_chamada(api, con, cfg, monkeypatch):
    origens = []

    def barra(origem="job"):
        origens.append(origem)
        return False, "acima do teto do dia"

    monkeypatch.setattr(limite, "pode_chamar_modelo", barra)
    with pytest.raises(modelo.LimiteBarrou, match="acima do teto"):
        modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    assert origens == ["modelo.classificar"]
    assert api.pedidos == []


def test_tarefa_desconhecida_e_recusada_sem_chamar(api, con, cfg):
    with pytest.raises(modelo.TarefaDesconhecida):
        modelo.chamar(cfg, "adivinhar", "oi", con=con, cliente=api.cliente())
    assert api.pedidos == []


def test_o_tipo_da_entrada_segue_a_tarefa(api, con, cfg):
    with pytest.raises(TypeError):
        modelo.chamar(cfg, "classificar", {"a": "b"}, con=con, cliente=api.cliente())
    with pytest.raises(TypeError):
        modelo.chamar(cfg, "escrever_abordagem", "texto", con=con, cliente=api.cliente())
    assert api.pedidos == []


def test_o_pensamento_fica_fora_do_texto(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem("reuniao", pensou=True))
    assert modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente()).texto == "reuniao"


@pytest.mark.parametrize("parada, texto", [("max_tokens", None), ("max_tokens", "metade do tex"), ("refusal", None)])
def test_resposta_incompleta_levanta_mas_o_custo_fica_gravado(api, con, cfg, parada, texto):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(texto, parada=parada, entrada=100, saida=1024))
    with pytest.raises(modelo.RespostaIncompleta, match=parada):
        modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    linha = con.execute("SELECT custo_usd, tokens_saida FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()
    assert linha["tokens_saida"] == 1024
    assert linha["custo_usd"] == pytest.approx((100 * 0.1 + 1024 * 0.5) / 1e6)


def test_erro_da_api_vira_linha_falhou_sem_a_chave(api, con, cfg):
    erro = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    api.responder("POST", CAMINHO_MENSAGENS, erro, codigo=401)
    with pytest.raises(anthropic.AuthenticationError):
        modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    linha = con.execute("SELECT estado, custo_usd, erro FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()
    assert (linha["estado"], linha["custo_usd"]) == ("falhou", 0)
    assert "AuthenticationError" in linha["erro"]
    assert CHAVE_FALSA not in linha["erro"]


def test_erro_da_api_dentro_de_um_job_fica_com_o_molde(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, {"type": "error", "error": {"type": "api_error", "message": "x"}}, codigo=500)
    with pytest.raises(anthropic.InternalServerError):
        modelo.chamar(cfg, "classificar", "oi", con=con, run_id="c" * 32, cliente=api.cliente())
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 0


def test_a_chave_sai_do_segredo_da_instancia_e_vai_so_no_cabecalho(api, novo_banco_url, cfg, monkeypatch):
    monkeypatch.setenv("CONTATO_VENDA_ANTHROPIC", CHAVE_FALSA)
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", novo_banco_url())
    monkeypatch.setattr(modelo, "URL_API", api.url)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    r = modelo.chamar("venda", "classificar", "oi")
    pedido = api.pedidos[0]
    assert pedido["cabecalhos"]["authorization"] == f"Bearer {CHAVE_FALSA}"
    assert CHAVE_FALSA not in json.dumps(pedido["corpo"])
    assert CHAVE_FALSA not in repr(r)


def test_sem_a_chave_nada_sai(api, con, cfg, monkeypatch):
    monkeypatch.delenv("CONTATO_VENDA_ANTHROPIC", raising=False)
    monkeypatch.setattr(config, "_keychain", lambda instancia, nome: None)
    monkeypatch.setattr(modelo, "URL_API", api.url)
    with pytest.raises(config.ConfigError, match="anthropic"):
        modelo.chamar(cfg, "classificar", "oi", con=con)
    assert api.pedidos == []


def lote_em(estado, url=None):
    return {
        "id": "msgbatch_1",
        "type": "message_batch",
        "processing_status": estado,
        "request_counts": {"processing": 0, "succeeded": 0, "errored": 0, "canceled": 0, "expired": 0},
        "created_at": "2026-11-06T10:30:00Z",
        "expires_at": "2026-11-07T10:30:00Z",
        "ended_at": None,
        "cancel_initiated_at": None,
        "archived_at": None,
        "results_url": url,
    }


def test_a_abordagem_vai_em_lote_ao_sonnet_com_o_cache_de_1_hora(api, con, cfg):
    api.responder("POST", CAMINHO_LOTES, lote_em("in_progress"))
    lote = modelo.chamar(cfg, "escrever_abordagem", {"alfenas": "dados 1", "lavras": "dados 2"}, bloco_fixo="fixo", con=con, cliente=api.cliente())
    assert (lote.lote_id, lote.pedidos, lote.modelo) == ("msgbatch_1", 2, SONNET)
    pedidos = api.pedidos[0]["corpo"]["requests"]
    assert [p["custom_id"] for p in pedidos] == ["alfenas", "lavras"]
    assert pedidos[0]["params"]["model"] == SONNET
    assert pedidos[0]["params"]["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert pedidos[1]["params"]["messages"][0]["content"] == "dados 2"
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 0


def test_coletar_devolve_none_enquanto_o_lote_roda(api, con, cfg):
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", lote_em("in_progress"))
    assert modelo.coletar_lote(cfg, "escrever_abordagem", "msgbatch_1", con=con, cliente=api.cliente()) is None
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 0


def test_coletar_soma_o_custo_com_o_desconto_e_separa_as_falhas(api, con, cfg):
    url_resultados = f"{CAMINHO_LOTES}/msgbatch_1/results"
    pronto = lote_em("ended", api.url + url_resultados)
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", pronto)
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", pronto)
    bom = mensagem("texto de alfenas", nome=SONNET, entrada=600, saida=250, lidos=3500)
    cortado = mensagem("metade", nome=SONNET, parada="max_tokens", entrada=600, saida=250, em1h=3500)
    linhas = [
        {"custom_id": "alfenas", "result": {"type": "succeeded", "message": bom}},
        {"custom_id": "lavras", "result": {"type": "succeeded", "message": cortado}},
        {"custom_id": "varginha", "result": {"type": "expired"}},
    ]
    api.responder("GET", url_resultados, "\n".join(json.dumps(linha) for linha in linhas))
    r = modelo.coletar_lote(cfg, "escrever_abordagem", "msgbatch_1", con=con, cliente=api.cliente())
    assert r.textos == {"alfenas": "texto de alfenas"}
    assert r.falhas == {"lavras": "max_tokens", "varginha": "expired"}
    esperado = (600 * 1.0 + 250 * 5.0 + 3500 * 0.05) / 1e6 + (600 * 1.0 + 250 * 5.0 + 3500 * 2.0) / 1e6
    assert r.custo_usd == pytest.approx(esperado)
    linha = linha_de(con, r.run_id)
    assert (linha["job"], linha["modelo"], linha["lote"], linha["itens"]) == ("modelo.escrever_abordagem", SONNET, 1, 1)
    assert (linha["tokens_entrada"], linha["tokens_saida"]) == (1200, 500)
    assert (linha["tokens_cache_lidos"], linha["tokens_cache_escritos"]) == (3500, 3500)
    assert linha["custo_usd"] == pytest.approx(esperado)


def preparar_prova(api, novo_banco_url, monkeypatch, resposta):
    monkeypatch.setenv("CONTATO_VENDA_ANTHROPIC", CHAVE_FALSA)
    url = novo_banco_url()
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    monkeypatch.setattr(modelo, "URL_API", api.url)
    api.responder("POST", CAMINHO_MENSAGENS, resposta)
    return url


def test_a_prova_faz_uma_chamada_e_le_a_linha_de_volta_sem_mostrar_a_chave(api, novo_banco_url, monkeypatch, capsys):
    preparar_prova(api, novo_banco_url, monkeypatch, mensagem(entrada=20, saida=8, em5m=700))
    assert modelo.main(["provar", "venda"]) == 0
    saida = capsys.readouterr()
    relatorio = json.loads(saida.out)
    assert relatorio["texto"] == "pede_orcamento"
    assert relatorio["abaixo_de_1_centavo"] is True
    assert relatorio["custo_usd"] == pytest.approx((20 * 0.1 + 8 * 0.5 + 700 * 0.125) / 1e6)
    assert relatorio["linha_em_runs"]["custo_usd"] == pytest.approx(relatorio["custo_usd"])
    assert relatorio["linha_em_runs"]["job"] == "modelo.classificar"
    assert len(api.pedidos) == 1
    assert CHAVE_FALSA not in saida.out + saida.err


def test_a_prova_acima_de_1_centavo_sai_com_erro(api, novo_banco_url, monkeypatch, capsys):
    preparar_prova(api, novo_banco_url, monkeypatch, mensagem(entrada=200_000))
    assert modelo.main(["provar", "venda"]) == 1
    assert json.loads(capsys.readouterr().out)["abaixo_de_1_centavo"] is False


def test_a_prova_barrada_nao_mostra_a_chave_e_sai_com_erro(api, novo_banco_url, monkeypatch, capsys):
    preparar_prova(api, novo_banco_url, monkeypatch, mensagem())
    monkeypatch.setattr(limite, "pode_chamar_modelo", lambda origem="job": (False, "acima"))
    assert modelo.main(["provar", "venda"]) == 1
    saida = capsys.readouterr()
    assert "LimiteBarrou" in saida.err
    assert CHAVE_FALSA not in saida.out + saida.err
    assert api.pedidos == []


def preparar_ambiente(api, novo_banco_url, monkeypatch):
    """A chave falsa, um banco novo e a API simulada, sem resposta na fila."""
    monkeypatch.setenv("CONTATO_VENDA_ANTHROPIC", CHAVE_FALSA)
    url = novo_banco_url()
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    monkeypatch.setattr(modelo, "URL_API", api.url)
    monkeypatch.setattr(modelo, "INTERVALO_LOTE_S", 0)
    return url


def contar_runs(url):
    conexao = db.conectar("venda", url)
    try:
        return conexao.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"]
    finally:
        conexao.close()


def test_a_prova_do_sonnet_faz_uma_chamada_normal_e_confere_a_linha(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem("Olá, temos o material.", nome=SONNET, entrada=124, saida=130))
    assert modelo.main(["provar", "venda", "--sonnet"]) == 0
    saida = capsys.readouterr()
    relatorio = json.loads(saida.out)
    assert (relatorio["passo"], relatorio["modelo"], relatorio["texto"]) == ("sonnet", SONNET, "Olá, temos o material.")
    assert relatorio["conferencia"] == "ok"
    assert relatorio["custo_usd"] == pytest.approx((124 * 2 + 130 * 10) / 1e6)
    assert relatorio["linha_em_runs"]["job"] == "modelo.escrever_resposta"
    assert relatorio["linha_em_runs"]["lote"] == 0
    assert len(api.pedidos) == 1
    corpo = api.pedidos[0]["corpo"]
    assert (corpo["model"], corpo["messages"][0]["content"]) == (SONNET, modelo.TEXTO_PROVA_SONNET)
    assert corpo["system"] == [
        {"type": "text", "text": modelo.bloco_copy_venda(), "cache_control": {"type": "ephemeral"}}
    ]
    assert CHAVE_FALSA not in saida.out + saida.err


def test_a_prova_do_sonnet_acima_do_limite_sai_com_erro(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(nome=SONNET, entrada=60_000))
    assert modelo.main(["provar", "venda", "--sonnet"]) == 1
    relatorio = json.loads(capsys.readouterr().out)
    assert relatorio["abaixo_do_limite"] is False
    assert relatorio["conferencia"] == "ok"


def responder_lote_pronto(api, resultados, *, rodando_antes=0):
    """O lote fica in_progress em rodando_antes perguntas e depois termina. O SDK lê o lote de novo antes de baixar
    os resultados, por isso o ended vai duas vezes."""
    url_resultados = f"{CAMINHO_LOTES}/msgbatch_1/results"
    for _ in range(rodando_antes):
        api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", lote_em("in_progress"))
    pronto = lote_em("ended", api.url + url_resultados)
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", pronto)
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", pronto)
    api.responder("GET", url_resultados, "\n".join(json.dumps(linha) for linha in resultados))


def test_a_prova_do_lote_submete_espera_e_confere_a_linha(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_LOTES, lote_em("in_progress"))
    resposta = mensagem("Prezados, apresentamos o atendimento.", nome=SONNET, entrada=110, saida=177)
    responder_lote_pronto(api, [{"custom_id": "t1", "result": {"type": "succeeded", "message": resposta}}], rodando_antes=2)
    assert modelo.main(["provar", "venda", "--lote"]) == 0
    saida = capsys.readouterr()
    relatorio = json.loads(saida.out)
    assert (relatorio["passo"], relatorio["lote_id"]) == ("lote", "msgbatch_1")
    assert relatorio["texto"] == "Prezados, apresentamos o atendimento."
    assert relatorio["conferencia"] == "ok"
    assert relatorio["custo_usd"] == pytest.approx((110 * 2 + 177 * 10) * 0.5 / 1e6)
    assert relatorio["linha_em_runs"]["job"] == "modelo.escrever_abordagem"
    assert relatorio["linha_em_runs"]["lote"] == 1
    submissao = api.pedidos[0]["corpo"]["requests"]
    assert [(p["custom_id"], p["params"]["messages"][0]["content"]) for p in submissao] == [
        ("t1", modelo.TEXTO_PROVA_LOTE)
    ]
    assert submissao[0]["params"]["system"] == [
        {"type": "text", "text": modelo.bloco_copy_venda(), "cache_control": {"type": "ephemeral", "ttl": "1h"}}
    ]
    assert [p["metodo"] for p in api.pedidos].count("POST") == 1
    assert "msgbatch_1 submetido" in saida.err
    assert CHAVE_FALSA not in saida.out + saida.err


def test_o_lote_que_nao_termina_na_espera_sai_com_2_e_o_lote_id(api, novo_banco_url, monkeypatch, capsys):
    url = preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_LOTES, lote_em("in_progress"))
    api.responder("GET", f"{CAMINHO_LOTES}/msgbatch_1", lote_em("in_progress"))
    assert modelo.main(["provar", "venda", "--lote", "--espera", "0"]) == 2
    relatorio = json.loads(capsys.readouterr().out)
    assert (relatorio["lote_id"], relatorio["situacao"]) == ("msgbatch_1", "ainda rodando")
    assert contar_runs(url) == 0


def test_o_lote_id_retoma_a_espera_sem_submeter_outro_lote(api, novo_banco_url, monkeypatch, capsys):
    url = preparar_ambiente(api, novo_banco_url, monkeypatch)
    resposta = mensagem("texto", nome=SONNET, entrada=110, saida=177)
    responder_lote_pronto(api, [{"custom_id": "t1", "result": {"type": "succeeded", "message": resposta}}])
    assert modelo.main(["provar", "venda", "--lote", "--lote-id", "msgbatch_1"]) == 0
    assert json.loads(capsys.readouterr().out)["conferencia"] == "ok"
    assert all(p["metodo"] == "GET" for p in api.pedidos)
    assert contar_runs(url) == 1


def test_o_lote_com_pedido_que_falhou_sai_com_erro(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_LOTES, lote_em("in_progress"))
    responder_lote_pronto(api, [{"custom_id": "t1", "result": {"type": "expired"}}])
    assert modelo.main(["provar", "venda", "--lote"]) == 1
    conferencia = json.loads(capsys.readouterr().out)["conferencia"]
    assert any("falhas no lote" in erro for erro in conferencia)


@pytest.mark.parametrize(
    "argumentos",
    [["--lote-id", "msgbatch_1"], ["--espera", "5"], ["--sonnet", "--lote"], ["--lote", "--espera", "-1"]],
)
def test_opcoes_que_nao_combinam_sao_recusadas_antes_de_qualquer_chamada(argumentos):
    with pytest.raises(SystemExit) as saida:
        modelo.main(["provar", "venda", *argumentos])
    assert saida.value.code == 2


def test_a_espera_do_lote_pergunta_ate_terminar_e_para_no_prazo(monkeypatch, cfg):
    agora = [0.0]
    dormidas = []

    def dormir(segundos):
        dormidas.append(segundos)
        agora[0] += segundos

    respostas = iter([None, None, "terminado"])
    monkeypatch.setattr(modelo, "coletar_lote", lambda *a, **k: next(respostas))
    opcoes = {"cliente": None, "registro": None, "intervalo_s": 20, "relogio": lambda: agora[0], "dormir": dormir}
    assert modelo.esperar_lote(cfg, "escrever_abordagem", "msgbatch_1", espera_s=100, **opcoes) == "terminado"
    assert dormidas == [20, 20]

    agora[0] = 0.0
    dormidas.clear()
    monkeypatch.setattr(modelo, "coletar_lote", lambda *a, **k: None)
    assert modelo.esperar_lote(cfg, "escrever_abordagem", "msgbatch_1", espera_s=30, **opcoes) is None
    assert dormidas == [20, 10]


def test_a_conferencia_acha_a_diferenca_entre_runs_e_a_resposta():
    uso = Uso(entrada=124, saida=130)
    custo = modelo.custo_usd(SONNET, uso)
    linha = {"estado": "ok", "modelo": SONNET, "lote": 0, "tokens_entrada": 124, "tokens_saida": 130,
             "tokens_cache_lidos": 0, "tokens_cache_escritos": 0, "custo_usd": custo}
    assert modelo.conferir_linha(linha, nome_modelo=SONNET, uso=uso, custo=custo, lote=False) == []
    errada = {**linha, "tokens_saida": 13, "custo_usd": custo * 2}
    erros = modelo.conferir_linha(errada, nome_modelo=SONNET, uso=uso, custo=custo, lote=False)
    assert any(erro.startswith("tokens_saida") for erro in erros)
    assert any(erro.startswith("custo_usd") for erro in erros)
    assert modelo.conferir_linha(None, nome_modelo=SONNET, uso=uso, custo=custo, lote=False) == [
        "a linha nao existe em historico_de_execucao_dos_programas_com_custo_e_erro"
    ]
    assert modelo.conferir_linha(linha, nome_modelo=SONNET, uso=uso, custo=custo * 3, lote=False)[-1].startswith(
        "custo refeito pela tabela"
    )


@pytest.mark.parametrize(
    "nome, uso, lote",
    [
        (SONNET, Uso(124, 130), False),
        (SONNET, Uso(110, 177, 3500, 0, 3500), True),
        (HAIKU, Uso(20, 8, 0, 700, 0), False),
        (HAIKU, Uso(150_000, 10), False),
    ],
)
def test_o_custo_pela_tabela_bate_com_o_do_gateway(nome, uso, lote):
    assert modelo.custo_pela_tabela(nome, uso, lote=lote) == pytest.approx(modelo.custo_usd(nome, uso, lote=lote))


def test_o_bloco_da_prova_passa_do_minimo_de_cache():
    # A documentação pede 512 tokens, e o tokenizador atual dá uns 2,5 caracteres por token.
    assert len(modelo.BLOCO_PROVA) / 2.5 > 512


def test_o_uso_soma_campo_a_campo():
    assert Uso(1, 2, 3, 4, 5) + Uso(10, 20, 30, 40, 50) == Uso(11, 22, 33, 44, 55)


def test_o_bloco_da_copy_traz_os_links_reais_e_a_regra_do_pedido_de_apresentacao():
    """O bloco das provas do Sonnet e do lote: os dois links da página das Câmaras (a apresentação e a agenda da
    conversa de 30 minutos), a frase de 16/11/2026 sobre mandar o link, e a escrita sem travessão e sem ponto e
    vírgula."""
    bloco = modelo.bloco_copy_venda()
    assert "https://camaras.bring-data.com" in bloco
    assert "https://calendar.app.google/11UW4wZ4thrgqu1S8" in bloco
    assert "conversa de 30 minutos" in bloco
    assert "20 minutos" not in bloco
    assert "já envia e não diz que pode enviar" in bloco
    assert "não necessariamente com IA" in bloco
    assert "\u2014" not in bloco
    assert ";" not in bloco


# ------------------------------------------------------------------ o juiz por IA (tarefa julgar)

def veredito(aprovado=True, motivos=()):
    return json.dumps({"motivos": [dict(zip(("criterio", "trecho", "explicacao"), m)) for m in motivos], "aprovado": aprovado})


MOTIVO_CARGO = ("cargo", "secretário de Obras de Alfenas", "os dados dizem secretária municipal de Fazenda")


def julgar(cfg, con, api, texto=modelo.MENSAGEM_PROVA_JUIZ_BOA, canal="email", **opcoes):
    return modelo.julgar(cfg, texto, modelo.DADOS_PROVA_JUIZ, canal=canal, tom=modelo.TOM_PROVA_JUIZ, con=con,
                         cliente=api.cliente(), **opcoes)


def test_o_juiz_aprova_a_mensagem_com_os_fatos_iguais_aos_dados(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito()))
    v = julgar(cfg, con, api)
    assert (v.aprovado, v.motivos) == (True, ())
    corpo = api.pedidos[0]["corpo"]
    assert corpo["model"] == HAIKU
    assert corpo["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": modelo.ESQUEMA_JUIZ}}
    assert corpo["system"] == [{"type": "text", "text": modelo.BLOCO_JUIZ, "cache_control": {"type": "ephemeral"}}]
    pedido = corpo["messages"][0]["content"]
    assert "Helena Prado" in pedido and "secretária municipal de Fazenda" in pedido
    assert modelo.TOM_PROVA_JUIZ in pedido
    assert "<canal>email</canal>" in pedido
    assert pedido.endswith(f"<mensagem>\n{modelo.MENSAGEM_PROVA_JUIZ_BOA}\n</mensagem>")


def test_o_juiz_reprova_o_cargo_trocado_de_alfenas(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(False, [MOTIVO_CARGO])))
    v = julgar(cfg, con, api, modelo.MENSAGEM_PROVA_JUIZ_ALFENAS)
    assert v.aprovado is False
    assert v.motivos == (modelo.Motivo(*MOTIVO_CARGO),)
    assert "secretário de Obras de Alfenas" in api.pedidos[0]["corpo"]["messages"][0]["content"]


def test_a_mensagem_de_alfenas_so_muda_o_cargo():
    boa, alfenas = modelo.MENSAGEM_PROVA_JUIZ_BOA, modelo.MENSAGEM_PROVA_JUIZ_ALFENAS
    assert boa != alfenas
    assert alfenas.replace("secretário de Obras de Alfenas", "secretária municipal de Fazenda de Alfenas") == boa


def test_cada_chamada_do_juiz_grava_modelo_tokens_e_custo_em_runs(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(), entrada=300, saida=120, em5m=1100))
    v = julgar(cfg, con, api)
    esperado = (300 * 0.1 + 120 * 0.5 + 1100 * 0.125) / 1e6
    assert v.custo_usd == pytest.approx(esperado)
    linha = linha_de(con, v.run_id)
    assert (linha["job"], linha["estado"], linha["modelo"], linha["lote"]) == ("modelo.julgar", "ok", HAIKU, 0)
    assert (linha["tokens_entrada"], linha["tokens_saida"], linha["tokens_cache_escritos"]) == (300, 120, 1100)
    assert linha["custo_usd"] == pytest.approx(esperado)


def test_dentro_de_um_job_o_custo_do_juiz_soma_na_linha_dele(api, con, cfg):
    run_id = "d" * 32
    with db.escrever(con):
        con.execute("INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, inicio, estado) VALUES ('mensagem', %s, %s, 'rodando')", (run_id, db.agora_iso()))
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(), entrada=300, saida=120))
    julgar(cfg, con, api, run_id=run_id)
    linha = linha_de(con, run_id)
    assert (linha["job"], linha["tokens_entrada"], linha["tokens_saida"]) == ("mensagem", 300, 120)
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 1


@pytest.mark.parametrize(
    "canal, texto, medido, limite",
    [("email", " ".join(["palavra"] * 121), 121, 120), ("whatsapp", "x" * 401, 401, 400), ("instagram", "x" * 501, 501, 500)],
)
def test_a_mensagem_que_nao_cabe_no_canal_e_reprovada_sem_chamar_o_modelo(api, con, cfg, canal, texto, medido, limite):
    v = julgar(cfg, con, api, texto, canal=canal)
    assert v.aprovado is False
    assert [m.criterio for m in v.motivos] == ["tamanho"]
    assert f"{medido}" in v.motivos[0].explicacao and f"{limite}" in v.motivos[0].explicacao
    assert (v.tamanho.medido, v.tamanho.limite, v.tamanho.cabe) == (medido, limite, False)
    assert (v.resultado, v.custo_usd, v.run_id) == (None, 0.0, None)
    assert api.pedidos == []
    assert con.execute("SELECT COUNT(*) AS n FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()["n"] == 0


def test_o_tamanho_conta_palavras_no_email_e_caracteres_no_whatsapp():
    assert modelo.medir("três palavras aqui", "email").medido == 3
    assert modelo.medir("três palavras aqui", "whatsapp").medido == 18
    assert modelo.medir(" ".join(["a"] * 120), "email").cabe is True
    assert modelo.medir("x" * 400, "whatsapp").cabe is True
    assert modelo.medir(modelo.MENSAGEM_PROVA_JUIZ_BOA, "email").cabe is True


@pytest.mark.parametrize(
    "texto, canal, tom", [("oi", "telegram", "formal"), ("   ", "email", "formal"), ("oi", "email", "  ")]
)
def test_canal_desconhecido_mensagem_vazia_e_tom_vazio_sao_recusados_sem_chamar(api, con, cfg, texto, canal, tom):
    with pytest.raises(ValueError):
        modelo.julgar(cfg, texto, {}, canal=canal, tom=tom, con=con, cliente=api.cliente())
    assert api.pedidos == []


def test_motivo_com_aprovado_true_reprova_porque_o_juiz_falha_fechado(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(True, [MOTIVO_CARGO])))
    v = julgar(cfg, con, api)
    assert v.aprovado is False
    assert [m.criterio for m in v.motivos] == ["cargo"]


def test_reprovado_sem_motivo_continua_reprovado_e_diz_que_faltou_o_motivo(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(False)))
    v = julgar(cfg, con, api)
    assert v.aprovado is False
    assert [m.criterio for m in v.motivos] == ["juiz"]


@pytest.mark.parametrize(
    "texto",
    [
        "isto nao e json",
        json.dumps({"aprovado": True}),
        json.dumps({"motivos": [], "aprovado": "sim"}),
        json.dumps({"motivos": [{"criterio": "preco", "trecho": "x", "explicacao": "y"}], "aprovado": False}),
        json.dumps({"motivos": [{"criterio": "cargo"}], "aprovado": False}),
    ],
)
def test_resposta_fora_do_esquema_levanta_e_o_custo_fica_em_runs(api, con, cfg, texto):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(texto, entrada=300, saida=50))
    with pytest.raises(modelo.JuizSemVeredito):
        julgar(cfg, con, api)
    linha = con.execute("SELECT job, custo_usd FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()
    assert linha["job"] == "modelo.julgar"
    assert linha["custo_usd"] == pytest.approx((300 * 0.1 + 50 * 0.5) / 1e6)


def test_recusa_do_modelo_levanta_e_a_mensagem_nao_tem_veredito(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(None, parada="refusal"))
    with pytest.raises(modelo.RespostaIncompleta, match="refusal"):
        julgar(cfg, con, api)


def test_o_teto_barra_o_juiz_antes_de_ele_chamar(api, con, cfg):
    gasto_anterior(con, 0.002)
    with pytest.raises(modelo.TetoEstourado):
        julgar(com_teto(cfg, 0.001), con, api)
    assert api.pedidos == []


def test_o_bloco_do_juiz_passa_do_minimo_de_cache():
    assert len(modelo.BLOCO_JUIZ) / 2.5 > 512


def test_os_criterios_do_esquema_sao_os_da_decisao():
    criterios = modelo.ESQUEMA_JUIZ["properties"]["motivos"]["items"]["properties"]["criterio"]["enum"]
    assert criterios == ["nome", "cargo", "numero", "data", "orgao", "tom"]
    for criterio in criterios:
        assert f"\n{criterio}: " in modelo.BLOCO_JUIZ


def test_as_outras_tarefas_nao_pedem_formato(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem())
    modelo.chamar(cfg, "classificar", "oi", con=con, cliente=api.cliente())
    assert "format" not in api.pedidos[0]["corpo"]["output_config"]


def test_a_prova_do_juiz_aprova_a_boa_e_reprova_a_de_alfenas(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(), entrada=400, saida=150, em5m=1100))
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(False, [MOTIVO_CARGO]), entrada=400, saida=180, lidos=1100))
    assert modelo.main(["provar", "venda", "--juiz"]) == 0
    saida = capsys.readouterr()
    relatorio = json.loads(saida.out)
    assert (relatorio["passo"], relatorio["modelo"], relatorio["conferencia"]) == ("juiz", HAIKU, "ok")
    boa, alfenas = relatorio["casos"]
    assert (boa["caso"], boa["aprovado"], boa["motivos"]) == ("aprovada", True, [])
    assert (alfenas["caso"], alfenas["aprovado"]) == ("reprovada", False)
    assert alfenas["motivos"][0]["criterio"] == "cargo"
    assert boa["linha_em_runs"]["job"] == alfenas["linha_em_runs"]["job"] == "modelo.julgar"
    assert boa["custo_usd"] == pytest.approx((400 * 0.1 + 150 * 0.5 + 1100 * 0.125) / 1e6)
    assert alfenas["custo_usd"] == pytest.approx((400 * 0.1 + 180 * 0.5 + 1100 * 0.01) / 1e6)
    assert relatorio["custo_total_usd"] == pytest.approx(boa["custo_usd"] + alfenas["custo_usd"])
    mensagens = [p["corpo"]["messages"][0]["content"] for p in api.pedidos]
    assert mensagens[0].endswith(f"{modelo.MENSAGEM_PROVA_JUIZ_BOA}\n</mensagem>")
    assert mensagens[1].endswith(f"{modelo.MENSAGEM_PROVA_JUIZ_ALFENAS}\n</mensagem>")
    assert CHAVE_FALSA not in saida.out + saida.err


@pytest.mark.parametrize(
    "boa, alfenas, erro",
    [
        (veredito(), veredito(), "reprovada: o juiz devolveu aprovado=True"),
        (veredito(False, [MOTIVO_CARGO]), veredito(False, [MOTIVO_CARGO]), "aprovada: o juiz devolveu aprovado=False"),
        (veredito(), veredito(False, [("data", "12 de março", "x")]), "reprovada: nenhum motivo de cargo"),
    ],
)
def test_a_prova_do_juiz_sai_com_erro_quando_o_veredito_nao_bate(api, novo_banco_url, monkeypatch, capsys, boa, alfenas, erro):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(boa))
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(alfenas))
    assert modelo.main(["provar", "venda", "--juiz"]) == 1
    conferencia = json.loads(capsys.readouterr().out)["conferencia"]
    assert any(item.startswith(erro) for item in conferencia)


def test_a_prova_do_juiz_acima_de_1_centavo_sai_com_erro(api, novo_banco_url, monkeypatch, capsys):
    preparar_ambiente(api, novo_banco_url, monkeypatch)
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(), entrada=200_000))
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(veredito(False, [MOTIVO_CARGO])))
    assert modelo.main(["provar", "venda", "--juiz"]) == 1
    conferencia = json.loads(capsys.readouterr().out)["conferencia"]
    assert any(item.startswith("aprovada: custo") for item in conferencia)


@pytest.mark.parametrize("argumentos", [["--juiz", "--sonnet"], ["--juiz", "--lote"], ["--juiz", "--espera", "5"]])
def test_o_juiz_nao_combina_com_as_outras_provas(argumentos):
    with pytest.raises(SystemExit) as saida:
        modelo.main(["provar", "venda", *argumentos])
    assert saida.value.code == 2
