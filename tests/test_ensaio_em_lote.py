"""O ensaio em lote (carga_mapa/ensaio_em_lote.py e a operação classificacoes.lidas_pelo_modelo_forte da função do
banco), de 14/12/2026.

Palavras do Ramon, 14/12/2026: "Eu precisaria que cada dúvida custasse no máximo 5 centavos" e "1.6, Pode testar. E
manter a parte fixa da pergunta em cache também é uma ótima opção." Os testes rodam sem a nuvem, sem rede e sem modelo
nenhum. Eles conferem que o envio manda um lote só, com o Opus 5.5 e o critério em cache, que o teto de US$ 1,50 é
somado antes do envio, que nada é gravado no banco, que a colheita grava o resultado no bucket com o custo medido, e
que a leitura de todo dia continua mandando o pedido que mandava.
"""
import inspect
import io
import json
import re
import urllib.error

import pytest

from carga_mapa import ensaio_em_lote as lote
from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import rota_do_modelo
from contato import classificacao_do_contrato as classificacao
from contato import criterio_da_classificacao as criterio
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_duvidas_da_classificacao import CHAVES, HORA, _linha, con, linha_do_modelo, pedir_ao_banco  # noqa: F401
from tests.test_leitura_do_modelo import AGORA, S3Falso, cfg, par

ENVIAR = {"op": "ensaio_em_lote", "pedido": "enviar"}
COLHER = {"op": "ensaio_em_lote", "pedido": "colher"}
ID_DO_LOTE = "msgbatch_01AbCdEfGh"
REGUA = {categoria: criterio.classificacao_da_categoria("ouvidoria", categoria) for categoria in criterio.CATEGORIAS}
LICENCA = '{"categoria": "licenca", "duvida": false, "motivo": "licença de sistema de ouvidoria"}'
OUTRO = '{"categoria": "outro", "duvida": false, "motivo": "o objeto é de outra coisa"}'
DUVIDA = '{"categoria": "modulo", "duvida": true, "motivo": "o objeto não diz se é o sistema inteiro"}'
SEGREDO = "chave-que-nunca-aparece"


class BancoDaAmostra:
    """A função do banco: só entrega a amostra do que o modelo forte já leu, os resolvidos antes dos que são dúvida."""

    def __init__(self, resolvidas: int = 6, em_duvida: int = 4, objeto: str | None = None):
        self.pares = []
        for numero in range(resolvidas + em_duvida):
            resolvida = numero < resolvidas
            base = par(numero)
            if objeto is not None:
                base["objeto"] = objeto
            self.pares.append({**base, "no_banco": {
                "classificacao": REGUA["licenca"] if resolvida else "fora", "em_duvida": not resolvida,
                "origem": "modelo_forte", "classificada_por": "claude-fable-5-2"}})
        self.resolvidas, self.em_duvida = resolvidas, em_duvida
        self.pedidos: list[dict] = []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        assert pedido["op"] == "classificacoes.lidas_pelo_modelo_forte"
        return {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO,
                "lidas_pelo_modelo_forte": len(self.pares), "resolvidas": self.resolvidas, "em_duvida": self.em_duvida,
                "amostra": {"resolvidas": self.resolvidas, "em_duvida": self.em_duvida},
                "pares": self.pares[:pedido["limite"]], "regua_por_produto": {"ouvidoria": REGUA}}


class AnthropicFalsa:
    """A API dos lotes: guarda cada pedido, cria o lote e devolve o estado e as respostas no formato da Anthropic."""

    def __init__(self):
        self.pedidos: list[tuple] = []
        self.enviados: list[dict] = []
        self.situacao = "in_progress"
        self.textos: dict[int, str] = {}
        self.com_erro: set[int] = set()
        self.falha: Exception | None = None

    def linha(self, numero: int, pedido: dict) -> dict:
        if numero in self.com_erro:
            return {"custom_id": pedido["custom_id"],
                    "result": {"type": "errored", "error": {"type": "invalid_request_error", "message": "x"}}}
        uso = {"input_tokens": 300, "output_tokens": 250,
               "cache_creation_input_tokens": 1700 if numero == 0 else 0,
               "cache_read_input_tokens": 0 if numero == 0 else 1700}
        return {"custom_id": pedido["custom_id"], "result": {"type": "succeeded", "message": {
            "content": [{"type": "thinking", "thinking": "", "signature": "abc"},
                        {"type": "text", "text": self.textos.get(numero, LICENCA)}],
            "usage": uso, "stop_reason": "end_turn", "model": pedido["params"]["model"]}}}

    def __call__(self, metodo: str, url: str, corpo: dict | None = None) -> bytes:
        self.pedidos.append((metodo, url, corpo))
        if self.falha is not None:
            raise self.falha
        contagem = {"processing": 0, "succeeded": len(self.enviados), "errored": 0, "canceled": 0, "expired": 0}
        if metodo == "POST":
            self.enviados = corpo["requests"]
            return json.dumps({"id": ID_DO_LOTE, "processing_status": "in_progress", "request_counts": contagem,
                               "expires_at": "2026-12-15T09:00:00Z"}).encode("utf-8")
        if url.endswith("/results"):
            return "\n".join(json.dumps(self.linha(numero, pedido), ensure_ascii=False)
                             for numero, pedido in enumerate(self.enviados)).encode("utf-8")
        return json.dumps({"id": ID_DO_LOTE, "processing_status": self.situacao, "request_counts": contagem,
                           "expires_at": "2026-12-15T09:00:00Z"}).encode("utf-8")


def estado_do(s3: S3Falso) -> dict:
    return json.loads(s3.arquivos[lote.CHAVE_DO_ESTADO])


def enviado(do_banco: BancoDaAmostra | None = None, ev: dict = ENVIAR):
    do_banco, s3, anthropic = do_banco or BancoDaAmostra(), S3Falso(), AnthropicFalsa()
    resposta = lote.roda(ev, cfg(), s3, do_banco, anthropic, AGORA)
    return resposta, do_banco, s3, anthropic


# ---------- o envio ----------

def test_o_envio_manda_um_lote_so_com_o_opus_o_criterio_em_cache_e_nada_gravado_no_banco():
    resposta, do_banco, s3, anthropic = enviado()
    assert (resposta["ok"], resposta["ensaio_em_lote"], resposta["lote"]) == (True, "enviado", ID_DO_LOTE)
    assert resposta["gravou_na_tabela"] is False and resposta["proximo_pedido"] == COLHER
    assert do_banco.pedidos == [{"op": "classificacoes.lidas_pelo_modelo_forte", "limite": 100}]  # só a leitura
    assert [(metodo, url) for metodo, url, _ in anthropic.pedidos] == [
        ("POST", "https://api.anthropic.com/v1/messages/batches")]
    pedidos = anthropic.pedidos[0][2]["requests"]
    assert len(pedidos) == 10 and len({pedido["custom_id"] for pedido in pedidos}) == 10
    for pedido in pedidos:
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", pedido["custom_id"])
        corpo = pedido["params"]
        assert (corpo["model"], corpo["max_tokens"]) == ("claude-opus-5-5", 768)
        assert corpo["output_config"] == {"effort": "low"} and "stream" not in corpo and "temperature" not in corpo
        # A parte fixa é o critério inteiro, igual em todo pedido, num bloco com cache. O que muda é só o contrato.
        assert corpo["system"] == [{"type": "text", "text": criterio.TEXTO, "cache_control": {"type": "ephemeral"}}]
    # O texto do contrato é o mesmo que a segunda leitura de todo dia manda ao Fable.
    do_dia = leitura.corpo_direto(rota_do_modelo.rota_forte(), do_banco.pares[3], criterio.TEXTO)
    assert pedidos[3]["params"]["messages"] == do_dia["messages"]
    # O estado guarda o lote, a chave de cada par e a resposta do banco, sem o texto do contrato e sem chave nenhuma.
    estado = estado_do(s3)
    assert (estado["lote"], estado["dia"], len(estado["pares"])) == (ID_DO_LOTE, "2026-12-14", 10)
    assert estado["pares"][0]["no_banco"]["em_duvida"] is False and "objeto" not in estado["pares"][0]
    assert estado["maximo_enviado_no_dia"] == resposta["custo_maximo_do_lote_em_dolares"] <= lote.TETO_EM_DOLARES
    assert list(s3.arquivos) == [lote.CHAVE_DO_ESTADO]  # nem o estado da leitura diária nem o da segunda leitura


def test_cem_pares_do_tamanho_real_cabem_no_teto_e_o_pior_caso_e_somado_antes_do_envio():
    resposta, _, _, anthropic = enviado(BancoDaAmostra(60, 40))
    assert resposta["ensaio_em_lote"] == "enviado" and resposta["pares_do_lote"] == 100
    assert 1.0 < resposta["custo_maximo_do_lote_em_dolares"] <= lote.TETO_EM_DOLARES == 1.50
    # A conta de um pedido: os caracteres divididos por 2,0, pagos como gravação de cache no lote, mais a saída no teto.
    pedido = anthropic.pedidos[0][2]["requests"][0]["params"]
    caracteres = len(json.dumps(pedido, ensure_ascii=False))
    esperado = (caracteres / 2.0 * 4.0 * 1.25 + 768 * 20.0) * 0.5 / 1e6
    assert lote.custo_maximo(pedido) == pytest.approx(esperado)


def test_acima_do_teto_nada_e_enviado():
    gigante = "sistema de ouvidoria " * 2000
    resposta, _, s3, anthropic = enviado(BancoDaAmostra(60, 40, objeto=gigante))
    assert (resposta["ok"], resposta["ensaio_em_lote"]) == (False, "parou_no_teto")
    assert resposta["custo_maximo_do_lote_em_dolares"] > lote.TETO_EM_DOLARES
    assert anthropic.pedidos == [] and s3.arquivos == {}


def test_o_segundo_envio_espera_a_colheita_e_o_segundo_lote_do_dia_para_no_teto():
    do_banco = BancoDaAmostra(60, 40)
    resposta, _, s3, anthropic = enviado(do_banco)
    assert resposta["ensaio_em_lote"] == "enviado"
    repetido = lote.roda(ENVIAR, cfg(), s3, do_banco, anthropic, AGORA)
    assert (repetido["ok"], repetido["ensaio_em_lote"], repetido["lote"]) == (False, "ja_enviado", ID_DO_LOTE)
    assert len(anthropic.pedidos) == 1 and len(do_banco.pedidos) == 1
    anthropic.situacao = "ended"
    assert lote.roda(COLHER, cfg(), s3, do_banco, anthropic, AGORA)["ensaio_em_lote"] == "colhido"
    feitos = len(anthropic.pedidos)
    outro = lote.roda(ENVIAR, cfg(), s3, do_banco, anthropic, AGORA)
    assert (outro["ok"], outro["ensaio_em_lote"]) == (False, "parou_no_teto")
    assert outro["maximo_ja_enviado_no_dia_em_dolares"] == resposta["custo_maximo_do_lote_em_dolares"]
    assert len(anthropic.pedidos) == feitos  # nenhum pedido novo à Anthropic


def test_o_envio_que_falha_conta_o_maximo_no_dia_e_solta_a_trava():
    do_banco, s3, anthropic = BancoDaAmostra(60, 40), S3Falso(), AnthropicFalsa()
    anthropic.falha = rota_do_modelo.ErroDaRota("Anthropic: TimeoutError")
    resposta = lote.roda(ENVIAR, cfg(), s3, do_banco, anthropic, AGORA)
    assert (resposta["ok"], resposta["ensaio_em_lote"]) == (False, "envio_parou_com_erro")
    estado = estado_do(s3)
    assert "enviando_desde" not in estado and "lote" not in estado
    assert estado["maximo_enviado_no_dia"] == resposta["custo_maximo_do_lote_em_dolares"]
    anthropic.falha = None  # o lote pode ter sido criado: o segundo envio do mesmo dia para no teto
    assert lote.roda(ENVIAR, cfg(), s3, do_banco, anthropic, AGORA)["ensaio_em_lote"] == "parou_no_teto"


def test_a_chamada_repetida_durante_o_envio_nao_manda_outro_lote():
    do_banco, s3, anthropic = BancoDaAmostra(), S3Falso(), AnthropicFalsa()
    s3.put_object(Bucket=cfg().balde, Key=lote.CHAVE_DO_ESTADO,
                  Body=json.dumps({"enviando_desde": AGORA.isoformat(timespec="seconds")}).encode("utf-8"))
    resposta = lote.roda(ENVIAR, cfg(), s3, do_banco, anthropic, AGORA)
    assert resposta["ensaio_em_lote"] == "outro_envio_em_curso" and not anthropic.pedidos and not do_banco.pedidos


@pytest.mark.parametrize("ev", [
    {"op": "ensaio_em_lote"}, {**ENVIAR, "pares": 0}, {**ENVIAR, "pares": 101}, {**ENVIAR, "pares": True},
    {**ENVIAR, "modelo": "claude-fable-5-2"}, {**ENVIAR, "teto_desta_rodada_em_dolares": 45}, {**COLHER, "pares": 10},
    {"op": "ensaio_em_lote", "pedido": "gravar"}])
def test_o_evento_fora_do_formato_e_recusado_sem_tocar_em_nada(ev):
    resposta, do_banco, s3, anthropic = enviado(ev=ev)
    assert (resposta["ok"], resposta["ensaio_em_lote"]) == (False, "recusado")
    assert not do_banco.pedidos and not anthropic.pedidos and not s3.arquivos


# ---------- a colheita ----------

def test_a_colheita_espera_o_lote_acabar_sem_gravar_resultado():
    _, do_banco, s3, anthropic = enviado()
    resposta = lote.roda(COLHER, cfg(), s3, do_banco, anthropic, AGORA)
    assert (resposta["ok"], resposta["ensaio_em_lote"], resposta["situacao"]) == (True, "esperando_o_lote", "in_progress")
    assert anthropic.pedidos[-1][:2] == ("GET", f"https://api.anthropic.com/v1/messages/batches/{ID_DO_LOTE}")
    assert list(s3.arquivos) == [lote.CHAVE_DO_ESTADO] and "colhido_em" not in estado_do(s3)
    sem_lote = lote.roda(COLHER, cfg(), S3Falso(), do_banco, anthropic, AGORA)
    assert (sem_lote["ok"], sem_lote["ensaio_em_lote"]) == (False, "nada_a_colher")


def test_a_colheita_grava_o_resultado_no_bucket_com_o_custo_medido_e_a_comparacao_com_o_fable():
    _, do_banco, s3, anthropic = enviado()
    anthropic.situacao = "ended"
    # O par 1 o Fable resolveu e o Opus classifica de outro jeito, o 6 continua dúvida e o 7 volta com erro do lote.
    anthropic.textos = {1: OUTRO, 6: DUVIDA}
    anthropic.com_erro = {7}
    resposta = lote.roda(COLHER, cfg(), s3, do_banco, anthropic, AGORA)
    assert (resposta["ok"], resposta["ensaio_em_lote"], resposta["gravou_na_tabela"]) == (True, "colhido", False)
    assert len(do_banco.pedidos) == 1  # a colheita não fala com o banco
    assert [pedido[1].rsplit("/", 1)[-1] for pedido in anthropic.pedidos[1:]] == [ID_DO_LOTE, "results"]
    assert (resposta["pares_enviados"], resposta["pares_respondidos"]) == (10, 9)
    assert resposta["resultados_do_lote"] == {"succeeded": 9, "errored": 1}
    assert resposta["paradas_do_modelo"] == {"end_turn": 9} and resposta["pararam_no_max_tokens"] == 0
    # O uso somado das 9 respostas: a primeira grava o cache e as outras 8 leem dele.
    assert resposta["tokens"] == {"input_tokens": 2700, "cache_creation_input_tokens": 1700,
                                  "cache_read_input_tokens": 13600, "output_tokens": 2250, "entrada_total": 18000}
    assert (resposta["pares_que_gravaram_o_cache"], resposta["pares_que_leram_do_cache"]) == (1, 8)
    # (2.700 x 2,00 + 1.700 x 2,50 + 13.600 x 0,10 + 2.250 x 10,00) / 1.000.000 = US$ 0,03351
    assert resposta["custo_medido_em_dolares"] == pytest.approx(0.03351)
    assert resposta["custo_medido_por_duvida_em_dolares"] == pytest.approx(0.03351 / 9, abs=1e-6)
    assert resposta["dentro_do_teto"] is True and resposta["maior_saida_de_um_par_em_tokens"] == 250
    assert (resposta["o_fable_tinha_resolvido"], resposta["o_fable_tinha_deixado_em_duvida"]) == (6, 4)
    assert (resposta["o_opus_resolveu"], resposta["o_opus_deixou_em_duvida"]) == (8, 1)
    mesma_no_par_1 = REGUA["outro"] == REGUA["licenca"]
    assert resposta["cruzamento"] == {
        "os_dois_resolveram": 6, "os_dois_resolveram_com_a_mesma_classificacao": 5 + mesma_no_par_1,
        "so_o_fable_resolveu": 0, "so_o_opus_resolveu": 2, "nenhum_dos_dois_resolveu": 1}
    iguais = 5 + mesma_no_par_1 + (REGUA["modulo"] == "fora") + 2 * (REGUA["licenca"] == "fora")
    assert resposta["mesma_classificacao_que_o_fable"] == iguais
    assert resposta["classificacao_diferente_da_do_fable"] == 9 - iguais == len(resposta["discordancias"])
    primeira = resposta["discordancias"][0]
    chave = do_banco.pares[1]["chave_origem"]
    assert primeira["id"] == f"ouvidoria|ouvidoria digital|{chave}" and primeira["chave_origem"] == chave
    assert primeira["agora"]["categoria"] == "outro" and primeira["no_banco"]["classificada_por"] == "claude-fable-5-2"
    # O arquivo do resultado tem o resumo e uma linha por par, com o uso inteiro de cada resposta.
    assert resposta["arquivo"] == f"s3://{cfg().balde}/{lote.PASTA}resultado_{ID_DO_LOTE}.json"
    arquivo = json.loads(s3.arquivos[f"{lote.PASTA}resultado_{ID_DO_LOTE}.json"])
    assert arquivo["custo_medido_em_dolares"] == resposta["custo_medido_em_dolares"] and len(arquivo["por_par"]) == 10
    assert arquivo["por_par"][0]["uso"]["cache_creation_input_tokens"] == 1700
    assert arquivo["por_par"][7]["resultado"] == "errored" and "agora" not in arquivo["por_par"][7]
    assert estado_do(s3)["colhido_em"] and SEGREDO not in json.dumps(arquivo)


def test_a_colheita_que_falha_devolve_o_erro_e_nao_grava_resultado():
    _, do_banco, s3, anthropic = enviado()
    anthropic.falha = rota_do_modelo.ErroDaRota("Anthropic: HTTP 529 overloaded_error: cheio")
    resposta = lote.roda(COLHER, cfg(), s3, do_banco, anthropic, AGORA)
    assert (resposta["ok"], resposta["ensaio_em_lote"]) == (False, "colheita_parou_com_erro")
    assert list(s3.arquivos) == [lote.CHAVE_DO_ESTADO]


# ---------- a Anthropic por HTTP, sem rede ----------

class RespostaFalsa(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *argumentos):
        return False


def test_o_pedido_http_leva_a_chave_so_no_cabecalho_e_o_erro_nunca_a_mostra():
    vistos = []

    def abre(requisicao, timeout):
        vistos.append((requisicao, timeout))
        return RespostaFalsa(b'{"id": "msgbatch_1"}')

    dito = lote.pede_a_anthropic(SEGREDO, "POST", lote.URL_DOS_LOTES, {"requests": []}, abre=abre)
    requisicao, tempo = vistos[0]
    assert dito == b'{"id": "msgbatch_1"}' and tempo == lote.TEMPO_DO_PEDIDO_EM_SEGUNDOS
    assert (requisicao.get_method(), requisicao.full_url) == ("POST", "https://api.anthropic.com/v1/messages/batches")
    assert requisicao.get_header("X-api-key") == SEGREDO and SEGREDO not in requisicao.data.decode("utf-8")
    assert requisicao.get_header("Anthropic-version") == rota_do_modelo.VERSAO_DA_API
    lote.pede_a_anthropic(SEGREDO, "GET", f"{lote.URL_DOS_LOTES}/msgbatch_1", abre=abre)
    assert vistos[1][0].get_method() == "GET" and vistos[1][0].data is None

    def recusa(requisicao, timeout):
        corpo = json.dumps({"error": {"type": "authentication_error", "message": f"chave {SEGREDO} inválida"}})
        raise urllib.error.HTTPError(requisicao.full_url, 401, "x", {}, io.BytesIO(corpo.encode("utf-8")))

    with pytest.raises(rota_do_modelo.ErroDaRota) as erro:
        lote.pede_a_anthropic(SEGREDO, "GET", lote.URL_DOS_LOTES, abre=recusa)
    assert "HTTP 401" in str(erro.value) and SEGREDO not in str(erro.value)

    def cai(requisicao, timeout):
        raise TimeoutError(f"sem resposta com {SEGREDO}")

    with pytest.raises(rota_do_modelo.ErroDaRota) as erro:
        lote.pede_a_anthropic(SEGREDO, "GET", lote.URL_DOS_LOTES, abre=cai)
    assert str(erro.value) == "Anthropic: TimeoutError"
    with pytest.raises(rota_do_modelo.ErroDaRota, match="vazia"):
        lote.pede_a_anthropic("", "GET", lote.URL_DOS_LOTES, abre=abre)
    # O pedido não segue redirecionamento: a chave nunca vai a outro endereço.
    assert lote._SemRedirecionar().redirect_request(None, None, 302, "Found", {}, "https://outro.example") is None


def test_a_chave_e_lida_do_parametro_uma_vez_e_o_erro_da_leitura_sai_sem_valor(monkeypatch):
    lidos, pedidos = [], []

    class Ssm:
        def get_parameter(self, Name, WithDecryption):
            lidos.append((Name, WithDecryption))
            return {"Parameter": {"Value": f" {SEGREDO}\n"}}

    monkeypatch.setattr(lote, "pede_a_anthropic", lambda *argumentos: pedidos.append(argumentos) or b"{}")
    pedir = lote.cliente_da_anthropic(lambda servico: Ssm(), cfg())
    pedir("GET", lote.URL_DOS_LOTES)
    pedir("POST", lote.URL_DOS_LOTES, {"requests": []})
    assert lidos == [(rota_do_modelo.PARAMETRO_DA_CHAVE, True)]
    assert [pedido[0] for pedido in pedidos] == [SEGREDO, SEGREDO]

    def sem_acesso(servico):
        raise PermissionError(f"negado {SEGREDO}")

    with pytest.raises(rota_do_modelo.ErroDaRota) as erro:
        lote.cliente_da_anthropic(sem_acesso, cfg())("GET", lote.URL_DOS_LOTES)
    assert rota_do_modelo.PARAMETRO_DA_CHAVE in str(erro.value) and SEGREDO not in str(erro.value)


# ---------- a leitura de todo dia continua a mesma ----------

def test_a_leitura_de_todo_dia_manda_o_pedido_que_mandava_e_o_ensaio_entra_so_pela_operacao_dele():
    do_dia = leitura.corpo_direto(rota_do_modelo.rota_forte(), par(1), criterio.TEXTO)
    assert do_dia["system"] == criterio.TEXTO and "cache_control" not in json.dumps(do_dia)
    assert (do_dia["model"], do_dia["max_tokens"]) == ("claude-fable-5-2", 1024)
    entrada = inspect.getsource(leitura.handler)
    assert "if ev.get(\"op\") == OP_DO_ENSAIO_EM_LOTE:" in entrada and "roda_as_duas(" in entrada
    assert leitura.OP_DO_ENSAIO_EM_LOTE == lote.OP == "ensaio_em_lote"
    # As pastas não se misturam: o estado do ensaio em lote fica numa pasta só dele.
    assert lote.CHAVE_DO_ESTADO not in (leitura.CHAVE_DO_ESTADO, leitura.CHAVE_DO_ENSAIO, leitura.CHAVE_DA_SEGUNDA_LEITURA)
    assert lote.CHAVE_DO_ESTADO.startswith("modelo/entrada/leitura-diaria/ensaio_em_lote/")


# ---------- a amostra, na função do banco ----------

@pytest.mark.parametrize(("resolvidas", "em_duvida", "limite", "esperado"), [
    (418, 283, 100, (60, 40)), (1, 2, 2, (1, 1)), (0, 5, 3, (0, 3)), (5, 0, 3, (3, 0)), (99, 1, 10, (10, 0)),
    (3, 3, 100, (3, 3)), (0, 0, 100, (0, 0))])
def test_as_cotas_da_amostra_seguem_a_proporcao_real(resolvidas, em_duvida, limite, esperado):
    assert classificacao.cotas_da_amostra(resolvidas, em_duvida, limite) == esperado
    assert sum(esperado) == min(limite, resolvidas + em_duvida)


def test_no_banco_a_amostra_traz_so_o_que_o_modelo_forte_leu_na_proporcao_real_e_nao_grava(con):  # noqa: F811
    assert "classificacoes.lidas_pelo_modelo_forte" in banco.OPERACOES
    pedir = pedir_ao_banco(con)
    antes = [_linha(con, chave) for chave in CHAVES]
    toda = pedir({"op": "classificacoes.lidas_pelo_modelo_forte"})
    assert (toda["lidas_pelo_modelo_forte"], toda["resolvidas"], toda["em_duvida"]) == (3, 1, 2)
    assert toda["amostra"] == {"resolvidas": 1, "em_duvida": 2} and toda["criterio"] == criterio.TEXTO
    assert toda["pares"][0]["chave_origem"] == CHAVES[2] and toda["pares"][0]["no_banco"]["em_duvida"] is False
    assert {dito["chave_origem"] for dito in toda["pares"][1:]} == set(CHAVES[:2])
    assert all(dito["no_banco"]["origem"] == "modelo_forte" for dito in toda["pares"])
    assert "ouvidoria" in toda["regua_por_produto"]
    # A amostra menor guarda a proporção e é a mesma em todo pedido.
    menor = pedir({"op": "classificacoes.lidas_pelo_modelo_forte", "limite": 2})
    assert menor["amostra"] == {"resolvidas": 1, "em_duvida": 1} and len(menor["pares"]) == 2
    assert menor == pedir({"op": "classificacoes.lidas_pelo_modelo_forte", "limite": 2})
    assert [_linha(con, chave) for chave in CHAVES] == antes  # só leu
    # O par que voltou a ser só do modelo da nuvem não foi lido pelo modelo forte e sai da amostra.
    classificacao.gravar(con, [linha_do_modelo(CHAVES[0], origem="modelo_da_nuvem")], agora=HORA)
    assert pedir({"op": "classificacoes.lidas_pelo_modelo_forte"})["lidas_pelo_modelo_forte"] == 2
    with pytest.raises(EventoInvalido):
        banco.executar(con, "classificacoes.lidas_pelo_modelo_forte", {"limite": 2, "depois_de": []})
    with pytest.raises(PedidoInvalido, match="limite"):
        classificacao.lidas_pelo_modelo_forte(con, limite=101)
