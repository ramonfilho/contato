"""A espera quando a API da Anthropic recusa (contato/espera_da_ia.py), com a API simulada e um relógio de mentira: nenhum teste espera de verdade nem sai para a rede.

Entrada: uma fila de respostas da API. O que se prova: uma recusa, várias seguidas, recusa por 2 minutos, 529 e queda de conexão, em cada parte com IA, e o que a página recebe para pedir de novo."""
from __future__ import annotations

import email.message
import io
import json
import types
import urllib.error

import pytest

from carga_mapa import rodada
from contato import edital, escolha_do_item, espera_da_ia, redator, tela_do_piloto
from contato import juiz_da_base_de_leitura as juiz
from contato import modelo

LIMITES = {"anthropic-ratelimit-requests-limit": "4000", "anthropic-ratelimit-requests-remaining": "3990", "anthropic-ratelimit-input-tokens-limit": "2000000",
           "anthropic-ratelimit-input-tokens-remaining": "1999000"}

CHAMAR = juiz.chamar


class Relogio:
    def __init__(self) -> None:
        self.agora, self.dormiu = 1000.0, []

    def time(self) -> float:
        return self.agora

    monotonic = time

    def sleep(self, segundos: float) -> None:
        self.dormiu.append(segundos)
        self.agora += segundos


@pytest.fixture
def relogio(monkeypatch) -> Relogio:
    r = Relogio()
    monkeypatch.setattr(espera_da_ia, "time", r)
    return r


def cabecalhos(**mais: str) -> email.message.Message:
    m = email.message.Message()
    for nome, valor in {**LIMITES, **{k.replace("_", "-"): v for k, v in mais.items()}}.items():
        m[nome] = valor
    return m


class Api:
    """A API de mentira. Cada vez ela dá o próximo da fila: um número é a recusa com aquele status, "queda" é a conexão que caiu, e "ok" é a resposta. `ate` recusa até aquela hora."""

    def __init__(self, relogio: Relogio, *fila, espera: str | None = None, ate: float = 0.0, codigo: str = "", **mais: str):
        self.relogio, self.fila, self.espera, self.ate, self.codigo, self.mais, self.tempos, self.horas = relogio, list(fila), espera, ate, codigo, mais, [], []

    def __call__(self, requisicao, timeout):
        self.tempos.append(timeout)
        self.horas.append(self.relogio.agora)
        vez = 429 if self.relogio.agora < self.ate else self.fila.pop(0) if self.fila else "ok"
        if vez == "queda":
            raise ConnectionResetError("caiu")
        if vez == "demora":
            raise TimeoutError("demorou")
        if vez != "ok":
            espera = self.espera if not self.ate else str(int(self.ate - self.relogio.agora) + 1)
            dito = {"type": "error", "error": {"type": "overloaded_error" if vez == 529 else "rate_limit_error", "message": "cheia", **({"details": {"error_code": self.codigo}} if self.codigo else {})}}
            raise urllib.error.HTTPError(juiz.URL, vez, "x", cabecalhos(**({"retry_after": espera} if espera else {}), **self.mais), io.BytesIO(json.dumps(dito).encode()))
        saida = io.BytesIO(json.dumps({"stop_reason": "end_turn", "model": "m", "content": [{"type": "text", "text": "resposta"}], "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode())
        saida.headers = cabecalhos()
        return saida


PEDIDO = {"model": "claude-sonnet-5-6", "system": "pergunta que ninguem espera", "messages": []}


def registro(capsys) -> list[dict]:
    return [json.loads(l) for l in capsys.readouterr().out.splitlines() if "pergunta-a-ia" in l]


# ---------- a função única ----------

def test_uma_recusa_espera_o_que_a_api_pediu_e_volta_com_a_resposta(relogio, monkeypatch, capsys):
    monkeypatch.setenv("AWS_EXECUTION_ENV", "teste")
    api = Api(relogio, 429, espera="7")
    assert juiz.chamar("k", PEDIDO, api, 20.0)["model"] == "m"
    assert len(relogio.dormiu) == 1 and 7 <= relogio.dormiu[0] <= 7 + 7 * espera_da_ia.SORTEIO
    assert api.tempos[0] == 20.0 and api.tempos[1] == pytest.approx(20.0 - relogio.dormiu[0])      # a segunda vez só tem o que sobrou do prazo
    linha = registro(capsys)[0]
    assert (linha["tentativas"], linha["recusas"], linha["esperou_s"]) == (2, ["429"], round(relogio.dormiu[0], 1)) and "falhou" not in linha
    assert linha["limites"] == {"requests": [4000, 3990], "input-tokens": [2000000, 1999000]} and linha["modelo"] == "claude-sonnet-5-6"


@pytest.mark.parametrize("recusa", [429, 529, 500, "queda"])
def test_varias_recusas_seguidas_sem_o_tempo_pedido_dobram_a_espera(relogio, recusa):
    juiz.chamar("k", PEDIDO, Api(relogio, recusa, recusa, recusa), 20.0)
    for dormiu, base in zip(relogio.dormiu, (0.5, 1.0, 2.0), strict=True):
        assert base <= dormiu <= base + 0.5


def test_a_recusa_de_dois_minutos_desiste_sem_esperar_e_diz_quando_voltar(relogio):
    api = Api(relogio, ate=relogio.agora + 120)
    with pytest.raises(juiz.ErroDoJuiz, match="HTTP 429 rate_limit_error") as erro:
        juiz.chamar("k", PEDIDO, api, 20.0)
    assert relogio.dormiu == [] and 120 <= erro.value.volte_em <= 126 and len(api.tempos) == 1
    with pytest.raises(juiz.ErroDoJuiz) as outra:      # a pergunta seguinte não bate na porta antes da hora
        juiz.chamar("k", PEDIDO, api, 20.0)
    assert len(api.tempos) == 1 and outra.value.volte_em >= 120
    juiz.chamar("k", {**PEDIDO, "model": "claude-opus-5-6"}, Api(relogio), 20.0)      # a cota é de cada modelo
    relogio.agora += erro.value.volte_em
    assert juiz.chamar("k", PEDIDO, api, 20.0) and len(api.tempos) == 2


def test_sem_o_tempo_pedido_as_recusas_seguidas_fecham_a_porta_cada_vez_por_mais_tempo(relogio):
    api, fechada = Api(relogio, *[529] * 99), []
    while len(fechada) < 6:
        antes = len(api.tempos)
        with pytest.raises(juiz.ErroDoJuiz) as erro, espera_da_ia.a_pessoa_espera():
            juiz.chamar("k", PEDIDO, api, 8.0)
        assert erro.value.volte_em >= 5      # a página nunca volta em meio segundo
        if espera := espera_da_ia._falta(espera_da_ia._livre_em, PEDIDO["model"]):
            fechada.append(espera)
            saiu = len(api.tempos)
            with pytest.raises(juiz.ErroDoJuiz):
                juiz.chamar("k", PEDIDO, api, 4.0)      # com a porta fechada, nenhuma pergunta sai
            assert len(api.tempos) == saiu and saiu - antes <= 2
            relogio.agora += espera
    assert fechada == pytest.approx([5, 10, 20, 40, 40, 40]) and len(api.tempos) == espera_da_ia.SEGUIDAS + 5
    api.fila.clear()
    juiz.chamar("k", PEDIDO, api, 8.0)
    api.fila += [529] * espera_da_ia.SEGUIDAS
    for _ in range(3):
        with pytest.raises(juiz.ErroDoJuiz), espera_da_ia.a_pessoa_espera():
            juiz.chamar("k", PEDIDO, api, 8.0)
    assert espera_da_ia._falta(espera_da_ia._livre_em, PEDIDO["model"]) == pytest.approx(5)      # ele respondeu no meio, e a conta recomeçou


def test_as_perguntas_recusadas_juntas_contam_uma_vez_so(relogio):
    saiu = relogio.agora
    for _ in range(20):
        espera_da_ia._recusou("m", None, saiu)
    assert espera_da_ia._recuo["m"] == (espera_da_ia.SEGUIDAS, 1) and espera_da_ia._falta(espera_da_ia._livre_em, "m") == 5


def test_com_a_pessoa_esperando_a_pergunta_quase_nao_segura_e_depois_volta_ao_normal(relogio):
    with espera_da_ia.a_pessoa_espera(), pytest.raises(juiz.ErroDoJuiz):
        juiz.chamar("k", PEDIDO, Api(relogio, 529, 529, 529), 8.0)
    assert sum(relogio.dormiu) <= espera_da_ia.COM_A_PESSOA_S
    relogio.dormiu.clear()
    assert juiz.chamar("k", PEDIDO, Api(relogio, 529, 529), 8.0) and len(relogio.dormiu) == 2


def test_o_zero_no_cabecalho_nao_vira_uma_enxurrada(relogio):
    juiz.chamar("k", PEDIDO, Api(relogio, 429, 429, 429, espera="0"), 20.0)
    assert relogio.dormiu == sorted(relogio.dormiu) and relogio.dormiu[0] >= 0.5


def test_a_conexao_que_caiu_tarde_nao_se_paga_de_novo_na_mesma_chamada(relogio, monkeypatch):
    monkeypatch.setattr(juiz, "REPETE_ATE_S", -1.0)
    api = Api(relogio, "queda")
    with pytest.raises(juiz.ErroDoJuiz, match="ConnectionResetError") as erro:
        juiz.chamar("k", PEDIDO, api, 20.0)
    assert len(api.tempos) == 1 and erro.value.volte_em      # a página, se ainda precisa, pede outra vez


def test_as_pessoas_recusadas_juntas_nao_voltam_juntas():
    esperas = {espera_da_ia.pausa(20.0, 1) for _ in range(50)}
    assert len(esperas) == 50 and min(esperas) >= 20 and max(esperas) <= 25


@pytest.mark.parametrize("caso", [{"codigo": "enforced_spend_limit_reached"}, {"x_should_retry": "false"}])
def test_o_que_nao_passa_esperando_nao_se_repete(relogio, caso):
    api = Api(relogio, 429, 429, **caso)
    with pytest.raises(juiz.ErroDoJuiz) as erro:
        juiz.chamar("k", PEDIDO, api, 20.0)
    assert len(api.tempos) == 1 and relogio.dormiu == [] and erro.value.volte_em is None


def test_o_tempo_esgotado_e_o_pedido_errado_nao_se_repetem(relogio):
    for vez in ("demora", 400, 401):
        api = Api(relogio, vez)
        with pytest.raises(juiz.ErroDoJuiz) as erro:
            juiz.chamar("k", PEDIDO, api, 20.0)
        assert len(api.tempos) == 1 and erro.value.volte_em is None


@pytest.mark.parametrize("dito,vale", [("7", 7.0), ("0", 0.0), ("1.5", 1.5), (None, None), ("", None), ("-3", None), ("nan", None), ("inf", None), ("Fri, 01 Jan", None)])
def test_o_tempo_pedido_que_nao_e_numero_nao_conta(dito, vale):
    assert espera_da_ia.pedida({"retry-after": dito} if dito is not None else {}) == vale


def test_a_chave_nao_sai_na_mensagem_nem_cortada_no_meio(relogio):
    def recusa(requisicao, timeout):
        raise urllib.error.HTTPError(juiz.URL, 400, "x", cabecalhos(), io.BytesIO(json.dumps({"error": {"type": "t", "message": "a" * 185 + "segredo-comprido"}}).encode()))
    with pytest.raises(juiz.ErroDoJuiz) as erro:
        juiz.chamar("segredo-comprido", PEDIDO, recusa, 5.0)
    assert "segredo" not in str(erro.value)


def test_o_custo_e_o_do_modelo_que_respondeu(relogio):
    for nome in ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"):
        juiz.chamar("k", {**PEDIDO, "model": nome}, Api(relogio))
    linhas = list(rodada._chamadas)
    assert [l["modelo"] for l in linhas] == ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]
    assert linhas[0]["custo"] < linhas[1]["custo"] < linhas[2]["custo"]


# ---------- cada parte ----------

def _itens(n: int = 3) -> list[dict]:
    return [{"tipo": "material", "codigo": k, "descricao": f"ITEM {k}", "unidades": [], "orgaos": 1, "lugar": k, "compraram": 1, "compras": 1} for k in range(1, n + 1)]


def test_o_item_nao_passa_do_prazo_da_pessoa_quando_a_api_recusa(relogio):
    api = Api(relogio, ate=relogio.agora + 120)
    r = escolha_do_item.escolher("papel", lambda nomes: _itens(), "k", lambda chave, corpo, tempo: juiz.chamar(chave, corpo, api, tempo))
    assert len(api.tempos) == 1 and api.tempos[0] <= escolha_do_item.PRAZO_S      # a pergunta saiu, e foi recusada
    assert r["por"] == "conta" and r["itens"] and relogio.dormiu == []      # a linha fica com a escolha do programa, na hora


def test_o_item_espera_a_recusa_curta_dentro_do_prazo(relogio):
    api = Api(relogio, 429, espera="1")
    juiz.chamar("k", {"model": escolha_do_item.MODELO_NA_HORA, "system": [{"type": "text", "text": "x"}], "messages": []}, api, escolha_do_item.PRAZO_S)
    assert len(api.tempos) == 2 and relogio.dormiu[0] + api.tempos[1] <= escolha_do_item.PRAZO_S + 0.001


@pytest.mark.parametrize("sistema", [juiz.SISTEMA_COM_PARECIDA, juiz.SISTEMA_DE_FORA, juiz.SISTEMA_DOS_NOMES])
def test_a_pergunta_que_a_pessoa_espera_quase_nao_segura_a_lista(relogio, sistema):
    with pytest.raises(juiz.ErroDoJuiz) as erro:
        juiz.chamar("k", {"model": juiz.MODELO, "system": sistema}, Api(relogio, 429, 429, espera="3"))
    assert relogio.dormiu == [] and erro.value.volte_em >= 3


def _pergunta(monkeypatch, api) -> dict:
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/o/nome")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "k")
    monkeypatch.setattr(juiz, "chamar", lambda chave, pedido, tempo: CHAMAR(chave, pedido, api, tempo))
    ditas: dict = {}
    pedido = {"dotacao": {"modelo": "claude-sonnet-5-6", "sistema": "s", "texto": "t"}}
    resposta = espera_da_ia.com_o_recado(lambda: ditas.update(tela_do_piloto.perguntar_ao_modelo(pedido)) or {"statusCode": 200, "headers": {}})
    return {"ditas": ditas, "volte_em": resposta["headers"].get(espera_da_ia.CABECALHO)}


def test_a_verba_recusada_diz_a_pagina_quando_voltar_e_na_volta_chega(relogio, monkeypatch):
    api = Api(relogio, ate=relogio.agora + 120)
    r = _pergunta(monkeypatch, api)
    assert r["ditas"] == {} and 120 <= int(r["volte_em"]) <= 127
    relogio.agora += int(r["volte_em"])
    r = _pergunta(monkeypatch, api)
    assert r == {"ditas": {"dotacao": "resposta"}, "volte_em": None}


def test_a_verba_espera_sozinha_a_recusa_que_cabe_no_prazo_dela(relogio, monkeypatch):
    r = _pergunta(monkeypatch, Api(relogio, 529, 429, "queda", espera="4"))
    assert r == {"ditas": {"dotacao": "resposta"}, "volte_em": None} and len(relogio.dormiu) == 3


def test_o_recado_de_um_pedido_nao_passa_para_o_outro():
    def avisa():
        espera_da_ia.avisar_a_pagina(3.2)
        return {"headers": {"a": "b"}}
    assert espera_da_ia.com_o_recado(avisa)["headers"] == {"a": "b", "x-volte-em": "4"}
    assert espera_da_ia.com_o_recado(lambda: {"headers": {}})["headers"] == {}


# ---------- os documentos ----------

class _Escritor:
    def __init__(self, relogio: Relogio, ate: float):
        self.relogio, self.ate, self.vezes = relogio, ate, 0

    def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
        self.vezes += 1
        if self.relogio.agora < self.ate:
            raise redator.ServicoForaDoAr("o serviço do modelo respondeu 429", 45.0, "429", {"requests": [4000, 0]})
        return redator.Resposta("texto", modelo.Uso(), 1.0)


def _redacao(escritor: _Escritor, relogio: Relogio, resta: float) -> types.SimpleNamespace:
    import threading
    fim = relogio.agora + resta
    return types.SimpleNamespace(escritor=escritor, sistema="s", trava=threading.Lock(), quedas=0, chamadas=0, anotar=lambda *a: None, resta=lambda: fim - relogio.agora, dormir=relogio.sleep)


def test_o_documento_espera_dois_minutos_de_recusa_e_segue(relogio, monkeypatch, capsys):
    monkeypatch.setenv("AWS_EXECUTION_ENV", "teste")
    escritor = _Escritor(relogio, relogio.agora + 120)
    assert redator.Redacao.perguntar(_redacao(escritor, relogio, 840), "entrada", "redacao_le") == "texto"
    assert escritor.vezes == 4
    assert all(45 <= d <= 50 for d in relogio.dormiu)      # o que o serviço pediu, inteiro, e nunca menos
    linha = registro(capsys)[0]
    assert linha["tentativas"] == escritor.vezes and set(linha["recusas"]) == {"429"} and linha["esperou_s"] >= 120 and linha["limites"] == {"requests": [4000, 0]}


def test_o_edital_espera_do_mesmo_jeito(relogio):
    escritor = _Escritor(relogio, relogio.agora + 120)
    assert edital.RedacaoDoEdital.perguntar(_redacao(escritor, relogio, 840), "entrada", "edital_le", "s") == "texto"
    assert escritor.vezes == 4 and all(45 <= d <= 50 for d in relogio.dormiu)


def test_o_documento_para_quando_a_espera_nao_cabe_no_tempo_da_funcao(relogio):
    escritor = _Escritor(relogio, relogio.agora + 9999)
    with pytest.raises(redator.ServicoForaDoAr):
        redator.Redacao.perguntar(_redacao(escritor, relogio, 200), "entrada", "redacao_le")
    assert sum(relogio.dormiu) <= 200 - 60
