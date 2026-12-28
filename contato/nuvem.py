"""O pouco de AWS que o pacote usa quando roda numa Lambda (tarefa 3 da captação, plano de 06/11/2026).

Entrada: o nome de um parâmetro do Parameter Store, de uma Lambda ou de um modelo do Bedrock (desde 22/12/2026, o modelo de vetores
da busca por sentido, contato/vetor_de_sentido.py), e um evento em JSON.
O que acontece: o boto3 só é importado aqui dentro, na hora da chamada, e por isso o Mac e a CI rodam os testes sem
ele instalado. O cliente tem tempo curto e nenhuma nova tentativa automática, porque repetir a invocação de uma
gravação poderia somar o mesmo custo duas vezes em historico_de_execucao_dos_programas_com_custo_e_erro.
Saída: o valor do parâmetro, ou o JSON que a Lambda devolveu.

Os nomes dos parâmetros seguem /contato/<instancia>/<nome> (/contato/venda/portao_modelo, /contato/venda/anthropic).
O valor de um parâmetro cifrado nunca entra em log, erro ou retorno de quem chama.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import hashlib
import hmac
import http.client
import json
import os
import random
import re
import select
import ssl
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterator
from typing import Any

from contato.porta_do_cpf import para_o_log

VARIAVEL_LAMBDA = "AWS_LAMBDA_FUNCTION_NAME"  # a própria Lambda define esta variável em toda execução
TEMPO_CONEXAO_S = 5
TEMPO_LEITURA_S = 30
ESPERA_DA_VAGA_S = 20.0       # quanto uma chamada espera a vaga de uma função com todas as cópias ocupadas (HTTP 429). A função não rodou, e esperar não repete nada


PADRAO_FUNCAO = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VARIAVEIS_DA_CHAVE = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
_leve_desligado = False  # vira True quando a AWS recusa a assinatura da chamada leve: dali em diante só o boto3
_conexoes: dict[str, list[http.client.HTTPSConnection]] = {}       # as que esperam o próximo pedido, por host
_tranca = threading.Lock()
PARADAS_POR_HOST = 4
PARADA_NO_MAXIMO_S = 50.0                # a que espera há mais tempo pode ter caído do outro lado sem aviso, porque a AWS congela a função entre os pedidos


class NuvemErro(RuntimeError):
    """Falha ao falar com a AWS. A mensagem nunca traz o valor de um segredo."""


class LimiteDoModelo(NuvemErro):
    """O Bedrock recusou a chamada pelo limite de chamadas da conta (HTTP 429, ThrottlingException). Quem chama em série para na primeira
    (contato/vetor_de_sentido.py, preencher): com a cota em zero, cada chamada seguinte também falharia."""


class ChamadaRecusada(NuvemErro):
    """A AWS respondeu que a chamada não vale (sem permissão, função que não existe) ou a função terminou com erro. Repetir dá no mesmo. O tempo esgotado e o
    excesso de chamadas não são isto."""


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


def _pedir_leve(servico: str, alvo: str, versao: str, campos: dict[str, Any]) -> dict[str, Any] | None:
    """Uma leitura da AWS em JSON sem o boto3, pela mesma assinatura e conexão da chamada leve da Lambda. Uma cópia nova da tela esperava o boto3 ser importado
    antes da primeira pergunta ao modelo (na prova de 23/12/2026, a etapa do modelo levou de 2,1 a 2,4 s nas cópias novas, contra 0,7 a 1,2 s).
    Devolve None em qualquer falha, e o boto3 assume: é só leitura, e repetir não grava nada."""
    regiao = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    if not na_lambda() or not regiao or not all(os.environ.get(v) for v in VARIAVEIS_DA_CHAVE):
        return None
    host = f"{servico}.{regiao}.amazonaws.com"
    corpo = json.dumps(campos).encode("utf-8")
    try:
        cab = _assinar(os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"], os.environ.get("AWS_SESSION_TOKEN"), regiao, host, "/", corpo,
                       dt.datetime.now(dt.timezone.utc), {"content-type": f"application/x-amz-json-{versao}", "x-amz-target": alvo}, servico=servico)
        with conexao(host) as con:
            con.sock.settimeout(TEMPO_CONEXAO_S)
            con.request("POST", "/", body=corpo, headers={**cab, "content-length": str(len(corpo))})
            resposta, dados = resposta_inteira(con)
        lido = json.loads(dados) if resposta.status == 200 else None
        return lido if isinstance(lido, dict) else None
    except Exception:  # noqa: BLE001 - nada da resposta (que pode ter o segredo) vira mensagem
        return None


def _ler_parametro_leve(nome: str, decifrar: bool) -> str | None:
    try:
        return str((_pedir_leve("ssm", "AmazonSSM.GetParameter", "1.1", {"Name": nome, "WithDecryption": decifrar}) or {})["Parameter"]["Value"])
    except (KeyError, TypeError):
        return None


class LeituraLeve:
    """As duas leituras do crédito da chave (contato/gasto_da_chave.py, situacao) sem o boto3, para a tela Custo de IA abrir em menos de 1 segundo. Os nomes e as respostas são
    os do boto3, que assume quando a leitura leve falha."""

    def __init__(self, servico: str):
        self.servico = servico

    def get_parameter(self, **campos: Any) -> dict[str, Any]:
        lido = _pedir_leve("ssm", "AmazonSSM.GetParameter", "1.1", campos)
        if lido is None or "Parameter" not in lido:
            return cliente("ssm").get_parameter(**campos)
        quando = lido["Parameter"].get("LastModifiedDate")
        return {"Parameter": {**lido["Parameter"], "LastModifiedDate": dt.datetime.fromtimestamp(float(quando or 0), dt.timezone.utc)}}

    def get_metric_data(self, **campos: Any) -> dict[str, Any]:
        em_numero = {c: v.timestamp() if isinstance(v, dt.datetime) else v for c, v in campos.items()}
        lido = _pedir_leve("monitoring", "GraniteServiceVersion20100801.GetMetricData", "1.0", em_numero)
        return lido if lido is not None and "MetricDataResults" in lido else cliente("cloudwatch").get_metric_data(**campos)


def ler_parametro(nome: str, *, decifrar: bool = False, ssm: Any = None) -> str:
    """O valor de um parâmetro do Parameter Store. Levanta NuvemErro sem o valor na mensagem. Dentro de uma Lambda e sem `ssm`, a leitura vai
    direto (_ler_parametro_leve), e o boto3 só entra se ela falhar."""
    if ssm is None:
        valor = _ler_parametro_leve(nome, decifrar)
        if valor is not None:
            return valor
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
    """Uma conexão https aberta com o host, tirada da reserva ou nova. Conexão que o servidor já fechou (o socket fica legível sem pedido nenhum) ou
    parada há mais de PARADA_NO_MAXIMO_S é descartada antes do uso, e por isso nenhum pedido é repetido."""
    while True:
        with _tranca:
            reserva = _conexoes.get(host)
            con = reserva.pop() if reserva else None
        if con is None:
            break
        try:
            fechada = con.sock is None or time.time() - con.parada_desde > PARADA_NO_MAXIMO_S or bool(select.select([con.sock], [], [], 0)[0])
        except (OSError, ValueError):
            fechada = True
        if not fechada:
            return con
        con.close()
    con = http.client.HTTPSConnection(host, timeout=TEMPO_CONEXAO_S, context=_contexto_tls())
    con.connect()
    con.sock.settimeout(TEMPO_LEITURA_S)
    return con


def _devolver(host: str, con: http.client.HTTPSConnection) -> None:
    con.parada_desde = time.time()
    with _tranca:
        reserva = _conexoes.setdefault(host, [])
        if len(reserva) < PARADAS_POR_HOST:
            reserva.append(con)
            return
    con.close()


@contextlib.contextmanager
def conexao(host: str) -> Iterator[http.client.HTTPSConnection]:
    """Uma conexão só de quem pediu, enquanto dura o pedido: a página fala com a função do vetor e com a do banco ao mesmo tempo (24/12/2026). Ela volta
    para a reserva quando a resposta foi lida inteira. A que falhou no meio é fechada, e a próxima chamada não a encontra."""
    con = _conexao_viva(host)
    try:
        yield con
    except BaseException:
        con.close()
        raise
    if con.sock is not None:
        _devolver(host, con)


def resposta_inteira(con: http.client.HTTPSConnection) -> tuple[http.client.HTTPResponse, bytes]:
    resposta = con.getresponse()
    dados = resposta.read()
    if resposta.getheader("connection", "").lower() == "close":
        con.close()
    return resposta, dados


def abrir_antes(host: str, quantas: int) -> None:
    """Deixa `quantas` conexões abertas na reserva, para quem vai precisar delas daqui a pouco não esperar o aperto de mão do TLS."""
    abertas = [_conexao_viva(host) for _ in range(quantas)]
    for con in abertas:
        _devolver(host, con)


def _invocar_leve(funcao: str, corpo: bytes, ambiente: dict[str, str] | None = None,
                  leitura_s: float = TEMPO_LEITURA_S, tipo: str = "RequestResponse") -> tuple[bytes, bool] | None:
    """A chamada à API da Lambda sem o boto3, que numa função de 256 MB leva de 4 a 7 segundos só para ser importado
    e iniciado (medido nos registros da tela em 18/12 e 20/12/2026). Devolve (corpo, a função falhou), ou None quando esse caminho
    não vale (fora da Lambda, sem chave no ambiente, nome de função fora do padrão, ou a AWS recusou a assinatura) e o boto3 assume."""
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
        with conexao(host) as con:
            con.sock.settimeout(leitura_s)  # a reserva é a mesma para todas as funções, e cada chamada diz quanto espera
            con.request("POST", caminho, body=corpo, headers={**cab, "content-length": str(len(corpo))})
            resposta, dados = resposta_inteira(con)
    except Exception as erro:  # noqa: BLE001 - qualquer falha da rede vira o mesmo erro
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    if resposta.status in (400, 401, 403):
        _leve_desligado = True  # a função não rodou (a recusa é da assinatura ou da permissão), então repetir pelo boto3 não duplica nada
        return None
    if resposta.status == 429:
        raise FuncaoCheia(f"invocacao de {funcao} falhou: HTTP 429: todas as copias ocupadas")
    if resposta.status != (202 if tipo == "Event" else 200):
        raise NuvemErro(f"invocacao de {funcao} falhou: HTTP {resposta.status}: {para_o_log(repr(dados[:2000]))[:200]}")
    return dados, bool(resposta.getheader("x-amz-function-error"))


class FuncaoCheia(NuvemErro):
    """Todas as cópias que a função pode ter estão ocupadas (HTTP 429). O pedido não chegou a rodar."""


_fila_ate: float | None = None      # até quando a página desta cópia pode ficar na fila, somando todas as chamadas dela


def esperar_vaga_ate(momento: float | None) -> None:
    """A página diz até quando espera (time.monotonic). Uma cópia atende um pedido por vez, e por isso o prazo é um só."""
    global _fila_ate
    _fila_ate = momento


def tempo_na_fila() -> float:
    """Quantos segundos a próxima espera ainda pode levar."""
    return ESPERA_DA_VAGA_S if _fila_ate is None else min(ESPERA_DA_VAGA_S, _fila_ate - time.monotonic())


def pausa_na_fila(esperou_s: float) -> float:
    """Quem espera há mais tempo pergunta mais vezes, e por isso entra antes de quem chegou agora. A pergunta vai à nuvem e não toca no banco."""
    return max(0.05, 0.15 - 0.03 * esperou_s) * random.uniform(0.5, 1.0)


def _com_vaga(funcao: str, chamar: Callable[[], Any]) -> Any:
    """Chama, e com a função cheia espera a vaga e chama de novo, até o prazo da página."""
    inicio, limite, vezes = time.monotonic(), tempo_na_fila(), 0
    while True:
        try:
            resposta = chamar()
            if vezes:
                print(f"[nuvem] {funcao} estava cheia: esperou {time.monotonic() - inicio:.2f} s", file=sys.stderr, flush=True)
            return resposta
        except FuncaoCheia:
            pausa, vezes = pausa_na_fila(time.monotonic() - inicio), vezes + 1
            if time.monotonic() - inicio + pausa > limite:
                raise
        time.sleep(pausa)


def invocar(funcao: str, evento: dict, *, api: Any = None, leitura_s: float = TEMPO_LEITURA_S) -> Any:
    """Invoca a Lambda e espera a resposta (RequestResponse). Erro da função vira NuvemErro com o tipo e a mensagem.
    Dentro de uma Lambda e sem `api`, a chamada vai pela API direto (_invocar_leve), com a conexão reaproveitada.
    leitura_s é quanto essa chamada direta espera a resposta (o boto3 espera sempre TEMPO_LEITURA_S).
    Com todas as cópias da função ocupadas o pedido não roda, e a chamada espera a vez dela (_com_vaga)."""
    return _com_vaga(funcao, lambda: _invocar_uma_vez(funcao, evento, api, leitura_s))


def _invocar_uma_vez(funcao: str, evento: dict, api: Any, leitura_s: float) -> Any:
    try:
        carga = json.dumps(evento).encode("utf-8")
    except (TypeError, ValueError) as erro:
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    pronta = _invocar_leve(funcao, carga, leitura_s=leitura_s) if api is None else None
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
            codigo = str(((getattr(erro, "response", None) or {}).get("Error") or {}).get("Code", ""))
            raise (FuncaoCheia if codigo == "TooManyRequestsException" else NuvemErro)(
                f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None
    try:
        dados = json.loads(corpo) if corpo else None
    except json.JSONDecodeError:
        raise NuvemErro(f"{funcao} devolveu algo que nao e JSON: {para_o_log(repr(corpo[:2000]))[:200]}") from None
    if resposta.get("FunctionError"):
        tipo = dados.get("errorType") if isinstance(dados, dict) else None
        mensagem = dados.get("errorMessage") if isinstance(dados, dict) else dados
        raise NuvemErro(f"{funcao} falhou: {tipo}: {para_o_log(mensagem)[:300]}")
    return dados


def invocar_juntas(funcao: str, eventos: list[dict], leitura_s: float = TEMPO_LEITURA_S) -> list[Any]:
    """Uma chamada por evento, todas ao mesmo tempo, cada uma na própria conexão. As conexões abrem antes, os pedidos saem um atrás do outro sem
    esperar resposta, e só depois as respostas são lidas. Só dentro de uma Lambda. Cada item é a resposta, ou o NuvemErro daquela chamada."""
    env = os.environ
    regiao = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
    if not na_lambda() or not regiao or not all(env.get(v) for v in VARIAVEIS_DA_CHAVE) or not PADRAO_FUNCAO.match(funcao):
        raise NuvemErro("as chamadas juntas so saem de dentro de uma Lambda")
    host, caminho = f"lambda.{regiao}.amazonaws.com", f"/2015-03-31/functions/{funcao}/invocations"
    conexoes: list[http.client.HTTPSConnection] = []
    respostas: list[Any] = []
    try:
        for _ in eventos:
            con = http.client.HTTPSConnection(host, timeout=TEMPO_CONEXAO_S, context=_contexto_tls())
            conexoes.append(con)
            con.connect()
        pedidos = [(corpo, _assinar(env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"], env.get("AWS_SESSION_TOKEN"), regiao, host, caminho, corpo,
                                    dt.datetime.now(dt.timezone.utc), {"x-amz-invocation-type": "RequestResponse"}))
                   for corpo in (json.dumps(evento).encode("utf-8") for evento in eventos)]
        for con, (corpo, cab) in zip(conexoes, pedidos, strict=True):
            con.request("POST", caminho, body=corpo, headers={**cab, "content-length": str(len(corpo))})
        fim = time.monotonic() + leitura_s          # o prazo é um só para todas
        for con in conexoes:
            try:
                con.sock.settimeout(max(0.05, fim - time.monotonic()))
                resposta = con.getresponse()
                dados = resposta.read()
                if resposta.status != 200 or resposta.getheader("x-amz-function-error"):
                    passageira = resposta.status == 429 or resposta.status >= 500
                    raise (NuvemErro if passageira else ChamadaRecusada)(
                        f"invocacao de {funcao} falhou: HTTP {resposta.status}: {para_o_log(repr(dados[:2000]))[:200]}")
                respostas.append(json.loads(dados))
            except NuvemErro as erro:
                respostas.append(erro)
            except Exception as erro:  # noqa: BLE001 - tempo esgotado ou conexão caída: só esta chamada falhou
                respostas.append(NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}"))
        return respostas
    except OSError as erro:
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}") from None
    finally:
        for con in conexoes:
            con.close()


def disparar(funcao: str, evento: dict, *, api: Any = None) -> None:
    """Pede a execução da Lambda e volta sem esperar o resultado (InvocationType Event, a AWS responde 202 ao receber). Só o pedido que a AWS
    não aceita vira NuvemErro: o erro da própria função fica no log dela."""
    carga = json.dumps(evento).encode("utf-8")
    if api is None and _invocar_leve(funcao, carga, tipo="Event") is not None:
        return
    try:
        (api if api is not None else cliente("lambda")).invoke(FunctionName=funcao, InvocationType="Event", Payload=carga)
    except NuvemErro:
        raise
    except Exception as erro:  # noqa: BLE001 - qualquer falha da AWS vira o mesmo erro
        raise NuvemErro(f"invocacao de {funcao} falhou: {type(erro).__name__}: {erro}") from None


# ------------------------------------------------------------------------------------------- modelo do Bedrock (22/12/2026)

_modelo_leve_desligado = False  # vira True quando o Bedrock recusa a assinatura ou a permissão da chamada leve: dali em diante só o boto3
PADRAO_MODELO = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def caminho_do_modelo(modelo: str) -> tuple[str, str]:
    """O caminho do InvokeModel do Bedrock: o que vai no pedido (o nome do modelo codificado uma vez, "titan-embed-text-v2%3A0") e o
    que entra na assinatura (codificado duas vezes, "%253A"), porque a assinatura V4 codifica de novo cada pedaço do caminho em todo
    serviço que não é o S3. Conferido contra o botocore em 22/12/2026 (tests/test_vetor_de_sentido.py)."""
    um = urllib.parse.quote(modelo, safe="")
    return f"/model/{um}/invoke", f"/model/{urllib.parse.quote(um, safe='')}/invoke"


def _invocar_modelo_leve(modelo: str, corpo: bytes, ambiente: dict[str, str] | None = None) -> bytes | None:
    """O InvokeModel do Bedrock sem o boto3, pela mesma assinatura e pela mesma conexão reaproveitada da chamada leve da Lambda. Devolve o
    corpo da resposta, ou None quando esse caminho não vale (fora da Lambda, sem chave no ambiente, nome de modelo fora do padrão, ou o
    Bedrock recusou a assinatura ou a permissão) e o boto3 assume. Pedido recusado por conteúdo (400) vira NuvemErro, sem repetir."""
    global _modelo_leve_desligado
    env = os.environ if ambiente is None else ambiente
    if _modelo_leve_desligado or not env.get(VARIAVEL_LAMBDA) or not all(env.get(v) for v in VARIAVEIS_DA_CHAVE) or not PADRAO_MODELO.match(modelo):
        return None
    regiao = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
    if not regiao:
        return None
    host = f"bedrock-runtime.{regiao}.amazonaws.com"
    caminho, assinado = caminho_do_modelo(modelo)
    extras = {"content-type": "application/json", "accept": "application/json"}
    cab = _assinar(env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"], env.get("AWS_SESSION_TOKEN"), regiao, host, assinado, corpo,
                   dt.datetime.now(dt.timezone.utc), extras, servico="bedrock")
    try:
        with conexao(host) as con:
            con.sock.settimeout(TEMPO_LEITURA_S)
            con.request("POST", caminho, body=corpo, headers={**cab, "content-length": str(len(corpo))})
            resposta, dados = resposta_inteira(con)
    except Exception as erro:  # noqa: BLE001 - qualquer falha da rede vira o mesmo erro
        raise NuvemErro(f"modelo {modelo} falhou: {type(erro).__name__}: {erro}") from None
    if resposta.status in (401, 403):
        _modelo_leve_desligado = True  # o modelo não rodou (a recusa é da assinatura ou da permissão): repetir pelo boto3 não cobra duas vezes
        return None
    if resposta.status == 429:
        raise LimiteDoModelo(f"modelo {modelo} falhou: HTTP 429: {para_o_log(repr(dados[:2000]))[:200]}")
    if resposta.status != 200:
        raise NuvemErro(f"modelo {modelo} falhou: HTTP {resposta.status}: {para_o_log(repr(dados[:2000]))[:200]}")
    return dados


def invocar_modelo(modelo: str, pedido: dict, *, api: Any = None) -> dict:
    """Chama um modelo do Bedrock (InvokeModel) e devolve o JSON da resposta. Dentro de uma Lambda e sem `api`, a chamada vai pela API
    direto (_invocar_modelo_leve), sem importar o boto3, que numa função pequena leva segundos para subir. Fora dela vai pelo boto3."""
    try:
        carga = json.dumps(pedido).encode("utf-8")
    except (TypeError, ValueError) as erro:
        raise NuvemErro(f"modelo {modelo} falhou: {type(erro).__name__}: {erro}") from None
    corpo = _invocar_modelo_leve(modelo, carga) if api is None else None
    if corpo is None:
        try:
            runtime = api if api is not None else cliente("bedrock-runtime")
            resposta = runtime.invoke_model(modelId=modelo, body=carga, contentType="application/json", accept="application/json")
            corpo = resposta["body"].read()
        except NuvemErro:
            raise
        except Exception as erro:  # noqa: BLE001 - qualquer falha da AWS vira o mesmo erro
            codigo = str(((getattr(erro, "response", None) or {}).get("Error") or {}).get("Code", ""))
            classe = LimiteDoModelo if codigo in ("ThrottlingException", "TooManyRequestsException") else NuvemErro
            raise classe(f"modelo {modelo} falhou: {type(erro).__name__}: {para_o_log(erro)[:300]}") from None
    try:
        dados = json.loads(corpo)
    except json.JSONDecodeError:
        raise NuvemErro(f"modelo {modelo} devolveu algo que nao e JSON: {para_o_log(repr(corpo[:2000]))[:200]}") from None
    if not isinstance(dados, dict):
        raise NuvemErro(f"modelo {modelo} devolveu {type(dados).__name__} em vez de um objeto")
    return dados
