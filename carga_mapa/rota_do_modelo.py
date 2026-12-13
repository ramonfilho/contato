"""As duas rotas da chamada direta ao modelo, usadas pela leitura diária no modo direto (13/12/2026).

Entrada: o modelInput de um par, montado por carga_mapa/leitura_do_modelo.py (o texto do critério como texto de sistema
e o par como pedido, o mesmo do lote).
O que acontece: a rota escolhida monta o corpo do pedido, calcula o custo máximo dele com o preço dela e chama o modelo,
um par por chamada.
- "amazon": InvokeModel do Bedrock (bedrock-runtime), com o Claude Haiku 4.5 pelo perfil de inferência dos Estados
  Unidos. O corpo é o modelInput do lote, sem mudança. Preço sob demanda regional: US$ 1,10 por milhão de tokens de
  entrada e US$ 5,50 por milhão de saída (lista de preços da AWS lida em 12/12/2026, a mesma de lote_modelo.py).
- "anthropic": Messages API da Anthropic (https://api.anthropic.com/v1/messages), com a chave lida de um parâmetro
  cifrado do Parameter Store. O modelo é o Claude Haiku 5.5 (claude-haiku-5-5), o Haiku vigente em 13/12/2026 em
  https://platform.claude.com/docs/en/about-claude/models/overview . Preço lido no mesmo dia em
  https://platform.claude.com/docs/en/about-claude/pricing : US$ 0,10 por milhão de tokens de entrada e US$ 0,50 por
  milhão de saída, para pedido de até 100.000 tokens (o pedido de um par tem perto de 2.000). A página do modelo manda
  omitir temperature, e o pensamento dele vem ligado e conta como saída, então o pedido leva output_config.effort
  "low" e max_tokens de 1.024, como o gateway (contato/modelo.py). O tokenizador novo conta uns 30% a mais de tokens
  para o mesmo texto, e por isso a conta do custo máximo usa 1,5 caractere por token nesta rota, em vez de 2.
- A segunda leitura (rota_forte): a mesma Messages API e a mesma chave, com o Claude Fable 5.2 (claude-fable-5-2).
  Id e preço conferidos em 13/12/2026 nas duas páginas acima: US$ 8 por milhão de tokens de entrada e US$ 40 por
  milhão de saída, sem faixa de preço por tamanho do pedido. O pensamento dele vem sempre ligado e conta como saída,
  e o pedido é o mesmo do Haiku 5.5 (effort "low", max_tokens de 1.024, sem temperature). Com 1,5 caractere por
  token, o pedido de 4.824 caracteres custa no máximo 3.216 x 8 / 1.000.000 + 1.024 x 40 / 1.000.000 = US$ 0,066688.
Saída: o corpo da resposta do modelo (content, usage, stop_reason), igual nas duas rotas, ou ErroDaRota.

A imagem do laço só tem a biblioteca padrão e o boto3 da base, então a rota da Anthropic usa urllib, sem o SDK. O
endereço é fixo no código: a chave só viaja para o endereço oficial. O valor da chave nunca entra em log, em erro nem
em retorno.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

AMAZON = "amazon"
ANTHROPIC = "anthropic"
ROTAS = (AMAZON, ANTHROPIC)
ROTA_PADRAO = AMAZON  # a rota de hoje: o modelo da nuvem pelo Bedrock

PERFIL_AMAZON = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
MODELO_ANTHROPIC = "claude-haiku-5-5"
MODELO_FORTE = "claude-fable-5-2"  # o modelo da segunda leitura, que lê só os pares que ficaram em dúvida
PARAMETRO_DA_CHAVE = "/contato/venda/anthropic_leitura_do_modelo"
URL_ANTHROPIC = "https://api.anthropic.com/v1/messages"
VERSAO_DA_API = "2023-06-01"
TEMPO_DA_CHAMADA_EM_SEGUNDOS = 20
MAX_TOKENS_ANTHROPIC = 1024  # o pensamento do Haiku 5.5 conta aqui dentro, e a resposta é um JSON de uma linha
ESFORCO_ANTHROPIC = "low"

# O erro que repetir não resolve: chave recusada, sem permissão, sem crédito, limite de gasto, modelo que não existe.
_HTTP_DEFINITIVO = (400, 401, 402, 403, 404)
_AWS_DEFINITIVO = ("AccessDeniedException", "ValidationException", "ResourceNotFoundException",
                   "UnrecognizedClientException", "ExpiredTokenException")


class ErroDaRota(RuntimeError):
    """A chamada ao modelo falhou. definitivo diz que repetir não resolve, e a rodada para na hora."""

    def __init__(self, mensagem: str, definitivo: bool = False):
        super().__init__(mensagem)
        self.definitivo = definitivo


@dataclass(frozen=True)
class Rota:
    nome: str
    modelo: str  # o perfil de inferência do Bedrock ou o id do modelo na Anthropic
    preco_entrada_por_milhao: float
    preco_saida_por_milhao: float
    caracteres_por_token: float  # o divisor da conta do custo máximo: menos caracteres por token, mais folga
    max_tokens: int


def rota(nome: str, max_tokens_do_lote: int, perfil_amazon: str = "", modelo_anthropic: str = "") -> Rota:
    """A rota pelo nome. O perfil e o modelo vêm do ambiente da função, e vazios caem nos do código."""
    if nome == AMAZON:
        return Rota(AMAZON, perfil_amazon or PERFIL_AMAZON, 1.10, 5.50, 2, max_tokens_do_lote)
    if nome == ANTHROPIC:
        return Rota(ANTHROPIC, modelo_anthropic or MODELO_ANTHROPIC, 0.10, 0.50, 1.5, MAX_TOKENS_ANTHROPIC)
    raise ValueError(f"a rota {nome!r} não existe, e as rotas são {', '.join(ROTAS)}")


def rota_forte() -> Rota:
    """A rota da segunda leitura: a da Anthropic, com o modelo forte e o preço dele. O modelo é fixo no código, porque
    o preço da conta do teto é o dele."""
    return Rota(ANTHROPIC, MODELO_FORTE, 8.0, 40.0, 1.5, MAX_TOKENS_ANTHROPIC)


def corpo(da_rota: Rota, entrada: Mapping) -> dict:
    """O corpo do pedido de um par. Na Amazon é o modelInput do lote, e na Anthropic o mesmo texto no formato dela."""
    if da_rota.nome == AMAZON:
        return {**entrada, "max_tokens": da_rota.max_tokens}
    return {"model": da_rota.modelo, "max_tokens": da_rota.max_tokens,
            "output_config": {"effort": ESFORCO_ANTHROPIC}, "system": entrada["system"],
            "messages": entrada["messages"]}


def custo_maximo(da_rota: Rota, pedido: Mapping) -> float:
    """O custo máximo em dólares de uma chamada: os caracteres do corpo viram o teto dos tokens de entrada, e o
    max_tokens é o teto dos tokens de saída, ao preço da rota."""
    entrada = len(json.dumps(pedido, ensure_ascii=False)) / da_rota.caracteres_por_token
    return (entrada / 1e6 * da_rota.preco_entrada_por_milhao
            + int(pedido["max_tokens"]) / 1e6 * da_rota.preco_saida_por_milhao)


def custo_medido(da_rota: Rota, tokens_de_entrada: int, tokens_de_saida: int) -> float:
    return round(tokens_de_entrada / 1e6 * da_rota.preco_entrada_por_milhao
                 + tokens_de_saida / 1e6 * da_rota.preco_saida_por_milhao, 6)


def chama_amazon(bedrock_runtime, da_rota: Rota, pedido: Mapping) -> dict:
    """Uma chamada pelo InvokeModel do Bedrock. O erro do boto3 vira ErroDaRota com o código dele."""
    try:
        resposta = bedrock_runtime.invoke_model(
            modelId=da_rota.modelo, contentType="application/json", accept="application/json",
            body=json.dumps(pedido, ensure_ascii=False).encode("utf-8"))
        dado = json.loads(resposta["body"].read())
    except Exception as erro:  # noqa: BLE001 - o boto3 só existe na nuvem, e o erro dele é lido pelo código
        codigo = (getattr(erro, "response", None) or {}).get("Error", {}).get("Code", "") or type(erro).__name__
        raise ErroDaRota(f"Bedrock: {codigo}: {erro}"[:300], definitivo=codigo in _AWS_DEFINITIVO) from None
    if not isinstance(dado, dict):
        raise ErroDaRota("Bedrock: a resposta não é um objeto JSON")
    return dado


def chama_anthropic(chave: str, pedido: Mapping, abre: Callable = urllib.request.urlopen,
                    tempo: float = TEMPO_DA_CHAMADA_EM_SEGUNDOS) -> dict:
    """Uma chamada pela Messages API. O erro traz o status e o texto da Anthropic, e nunca o cabeçalho com a chave."""
    if not chave:
        raise ErroDaRota("Anthropic: a chave veio vazia do parâmetro", definitivo=True)
    requisicao = urllib.request.Request(
        URL_ANTHROPIC, data=json.dumps(pedido, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"x-api-key": chave, "anthropic-version": VERSAO_DA_API, "content-type": "application/json"})
    try:
        with abre(requisicao, timeout=tempo) as resposta:
            dado = json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        try:
            dito = (json.loads(erro.read()) or {}).get("error") or {}
        except Exception:  # noqa: BLE001 - o corpo do erro pode não ser JSON
            dito = {}
        texto = f"Anthropic: HTTP {erro.code} {dito.get('type', '')}: {dito.get('message', '')}"
        raise ErroDaRota(texto[:300].replace(chave, "***"), definitivo=erro.code in _HTTP_DEFINITIVO) from None
    except Exception as erro:  # noqa: BLE001 - rede, tempo esgotado ou resposta que não é JSON
        raise ErroDaRota(f"Anthropic: {type(erro).__name__}"[:300]) from None
    if not isinstance(dado, dict):
        raise ErroDaRota("Anthropic: a resposta não é um objeto JSON")
    return dado
