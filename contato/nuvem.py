"""O pouco de AWS que o pacote usa quando roda numa Lambda (tarefa 3 da captação, plano de 06/11/2026).

Entrada: o nome de um parâmetro do Parameter Store ou de uma Lambda, e um evento em JSON.
O que acontece: o boto3 só é importado aqui dentro, na hora da chamada, e por isso o Mac e a CI rodam os testes sem
ele instalado. O cliente tem tempo curto e nenhuma nova tentativa automática, porque repetir a invocação de uma
gravação poderia somar o mesmo custo duas vezes em historico_de_execucao_dos_programas_com_custo_e_erro.
Saída: o valor do parâmetro, ou o JSON que a Lambda devolveu.

Os nomes dos parâmetros seguem /contato/<instancia>/<nome> (/contato/venda/portao_modelo, /contato/venda/anthropic).
O valor de um parâmetro cifrado nunca entra em log, erro ou retorno de quem chama.
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import hmac
import http.client
import json
import os
import re
import select
import ssl
import threading
from typing import Any

VARIAVEL_LAMBDA = "AWS_LAMBDA_FUNCTION_NAME"  # a própria Lambda define esta variável em toda execução
TEMPO_CONEXAO_S = 5
TEMPO_LEITURA_S = 30


PADRAO_FUNCAO = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VARIAVEIS_DA_CHAVE = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
_leve_desligado = False  # vira True quando a AWS recusa a assinatura da chamada leve: dali em diante só o boto3
# Uma conexão por host e por linha de execução (thread): a tela pergunta aos dois bancos ao mesmo tempo, em duas linhas, e uma
# HTTPSConnection não aceita dois pedidos juntos. As linhas da tela são fixas (busca_nos_dois_bancos), então a reserva não cresce.
_conexoes: dict[tuple[str, int], http.client.HTTPSConnection] = {}


class NuvemErro(RuntimeError):
    """Falha ao falar com a AWS. A mensagem nunca traz o valor de um segredo."""


def na_lambda(ambiente: dict[str, str] | None = None) -> bool:
    """True quando o código roda dentro de uma Lambda."""
    return bool((os.environ if ambiente is None else ambiente).get(VARIAVEL_LAMBDA))


def nome_parametro(instancia: str, nome: str) -> str:
    return f"/contato/{instancia}/{nome}"


def cliente(servico: str, regiao: str | None = None) -> Any:
    """O cliente do boto3, importado só agora, com tempo curto e sem nova tentativa. regiao nula usa a do ambiente."""
    try:
        import boto3
        from botocore.config import Config
    except ImportError as erro:
        raise NuvemErro(f"boto3 ausente neste ambiente ({erro})") from None
    opcoes = Config(
        connect_timeout=TEMPO_CONEXAO_S,
        read_timeout=TEMPO_LEITURA_S,
        retries={"max_attempts": 1, "mode": "standard"},
    )
    if regiao is None:
        return boto3.client(servico, config=opcoes)
    return boto3.client(servico, config=opcoes, region_name=regiao)


def ler_parametro(nome: str, *, decifrar: bool = False, ssm: Any = None) -> str:
    """O valor de um parâmetro do Parameter Store. Levanta NuvemErro sem o valor na mensagem."""
    try:
        api = ssm if ssm is not None else cliente("ssm")
        resposta = api.get_parameter(Name=nome, WithDecryption=decifrar)
        return str(resposta["Parameter"]["Value"])
    except NuvemErro:
        raise
    except Exception as erro:  # noqa: BLE001 - qualquer falha da AWS vira o mesmo erro, sem valor dentro
        raise NuvemErro(f"parametro {nome} nao lido: {type(erro).__name__}") from None


def _assinar(chave: str, segredo: str, token: str | None, regiao: str, host: str, caminho: str, corpo: bytes,
             agora: dt.datetime, extras: dict[str, str] | None = None, *, servico: str = "lambda", metodo: str = "POST",
             consulta: str = "") -> dict[str, str]:
    """Os cabeçalhos assinados (AWS Signature V4) de um pedido. Só a biblioteca padrão. Devolve tudo o que vai no pedido menos o host:
    x-amz-date, o token da sessão (quando há), os cabeçalhos extras e authorization."""
    data = agora.strftime("%Y%m%dT%H%M%SZ")
    dia = data[:8]
    cabecalhos = {"host": host, "x-amz-date": data, **{k.lower(): v for k, v in (extras or {}).items()}}
    if token:
        cabecalhos["x-amz-security-token"] = token
    nomes = sorted(cabecalhos)
    canonicos = "".join(f"{n}:{cabecalhos[n].strip()}\n" for n in nomes)
    assinados = ";".join(nomes)
    pedido = f"{metodo}\n{caminho}\n{consulta}\n{canonicos}\n{assinados}\n{hashlib.sha256(corpo).hexdigest()}"
    escopo = f"{dia}/{regiao}/{servico}/aws4_request"
    para_assinar = f"AWS4-HMAC-SHA256\n{data}\n{escopo}\n{hashlib.sha256(pedido.encode()).hexdigest()}"

    def hm(k: bytes, texto: str) -> bytes:
        return hmac.new(k, texto.encode(), hashlib.sha256).digest()

    k = hm(hm(hm(hm(("AWS4" + segredo).encode(), dia), regiao), servico), "aws4_request")
    assinatura = hmac.new(k, para_assinar.encode(), hashlib.sha256).hexdigest()
    saida = {n: v for n, v in cabecalhos.items() if n != "host"}
    saida["authorization"] = f"AWS4-HMAC-SHA256 Credential={chave}/{escopo}, SignedHeaders={assinados}, Signature={assinatura}"
    return saida


@functools.cache
def _contexto_tls() -> ssl.SSLContext:
    return ssl.create_default_context()


def _conexao_viva(host: str) -> http.client.HTTPSConnection:
    """A conexão https aberta com a API da Lambda, reaproveitada entre chamadas da mesma execução. Conexão que o servidor já
    fechou (o socket fica legível sem pedido nenhum) é descartada antes do uso, e por isso nenhum pedido é repetido."""
    chave = (host, threading.get_ident())
    con = _conexoes.get(chave)
    if con is not None and con.sock is not None:
        try:
            fechada = bool(select.select([con.sock], [], [], 0)[0])
        except (OSError, ValueError):
            fechada = True
        if fechada:
            con.close()
            con = None
    if con is None or con.sock is None:
        con = http.client.HTTPSConnection(host, timeout=TEMPO_CONEXAO_S, context=_contexto_tls())
        con.connect()
        con.sock.settimeout(TEMPO_LEITURA_S)
        _conexoes[chave] = con
    return con


def _invocar_leve(funcao: str, corpo: bytes, ambiente: dict[str, str] | None = None, *,
                  tipo: str = "RequestResponse") -> tuple[bytes, bool] | None:
    """A chamada RequestResponse à API da Lambda sem o boto3, que numa função de 256 MB leva de 4 a 7 segundos só para ser importado
    e iniciado (medido nos registros da tela em 18/12 e 20/12/2026). Devolve (corpo, a função falhou), ou None quando esse caminho
    não vale (fora da Lambda, sem chave no ambiente, nome de função fora do padrão, ou a AWS recusou a assinatura) e o boto3 assume.
    Com tipo "Event" a AWS só enfileira a chamada e responde 202 sem esperar a função (o disparo da baixa na hora, em `disparar`)."""
    global _leve_desligado
    env = os.environ if ambiente is None else ambiente
    if _leve_desligado or not env.get(VARIAVEL_LAMBDA) or not all(env.get(v) for v in VARIAVEIS_DA_CHAVE) or not PADRAO_FUNCAO.match(funcao):
        return None
    regiao = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
    if not regiao:
        return None
    host = f"lambda.{regiao}.amazonaws.com"
    caminho = f"/2015-03-31/functions/{funcao}/invocations"
    cab = _assinar(env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"], env.get("AWS_SESSION_TOKEN"), regiao, host, caminho, corpo,
                   dt.datetime.now(dt.timezone.utc), {"x-amz-invocation-type": tipo})
    try:
        con = _conexao_viva(host)
        con.request("POST", caminho, body=corpo, headers={**cab, "content-length": str(len(corpo))})
        resposta = con.getresponse()
        dados = resposta.read()
        if resposta.getheader("connection", "").lower() == "close":
            con.close()
    except Exception as erro:  # noqa: BLE001 - qualquer falha da rede vira o mesmo erro, e a conexão quebrada sai da reserva
        antiga = _conexoes.pop((host, threading.get_ident()), None)
        if antiga is not None:
            antiga.close()
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    if resposta.status in (400, 401, 403):
        _leve_desligado = True  # a função não rodou (a recusa é da assinatura ou da permissão), então repetir pelo boto3 não duplica nada
        return None
    if resposta.status != (202 if tipo == "Event" else 200):
        raise NuvemErro(f"invocacao de {funcao} falhou: HTTP {resposta.status}: {dados[:200]!r}")
    return dados, bool(resposta.getheader("x-amz-function-error"))


def invocar(funcao: str, evento: dict, *, api: Any = None) -> Any:
    """Invoca a Lambda e espera a resposta (RequestResponse). Erro da função vira NuvemErro com o tipo e a mensagem.
    Dentro de uma Lambda e sem `api`, a chamada vai pela API direto (_invocar_leve), com a conexão reaproveitada."""
    try:
        carga = json.dumps(evento).encode("utf-8")
    except (TypeError, ValueError) as erro:
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    pronta = _invocar_leve(funcao, carga) if api is None else None
    if pronta is not None:
        corpo, falhou = pronta
        resposta: dict[str, Any] = {"FunctionError": "Unhandled" if falhou else None}
    else:
        try:
            lambda_api = api if api is not None else cliente("lambda")
            resposta = lambda_api.invoke(FunctionName=funcao, InvocationType="RequestResponse", Payload=carga)
            corpo = resposta["Payload"].read()
        except NuvemErro:
            raise
        except Exception as erro:  # noqa: BLE001 - qualquer falha da AWS vira o mesmo erro
            raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    try:
        dados = json.loads(corpo) if corpo else None
    except json.JSONDecodeError:
        raise NuvemErro(f"{funcao} devolveu algo que nao e JSON: {corpo[:200]!r}") from None
    if resposta.get("FunctionError"):
        tipo = dados.get("errorType") if isinstance(dados, dict) else None
        mensagem = dados.get("errorMessage") if isinstance(dados, dict) else dados
        raise NuvemErro(f"{funcao} falhou: {tipo}: {str(mensagem)[:300]}")
    return dados


def disparar(funcao: str, evento: dict, *, api: Any = None) -> None:
    """Invoca a Lambda sem esperar a resposta (InvocationType Event): a AWS guarda o evento, responde 202 em dezenas de milissegundos e
    roda a função depois. Quem chama não recebe o resultado. Falha ao enfileirar vira NuvemErro."""
    try:
        carga = json.dumps(evento).encode("utf-8")
    except (TypeError, ValueError) as erro:
        raise NuvemErro(f"disparo de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    if api is None and _invocar_leve(funcao, carga, tipo="Event") is not None:
        return
    try:
        lambda_api = api if api is not None else cliente("lambda")
        resposta = lambda_api.invoke(FunctionName=funcao, InvocationType="Event", Payload=carga)
    except NuvemErro:
        raise
    except Exception as erro:  # noqa: BLE001 - qualquer falha da AWS vira o mesmo erro
        raise NuvemErro(f"disparo de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    if resposta.get("StatusCode") != 202:
        raise NuvemErro(f"disparo de {funcao} falhou: StatusCode {resposta.get('StatusCode')}")
