"""O pedido do trabalho em lote ao modelo de linguagem, pelo Bedrock (12/12/2026): a função carga-mapa-lote-modelo.

Entrada: o evento da função, com a operação.
  {"op": "pede", "entrada": "s3://<balde>/modelo/entrada/<lote>/<arquivo>.jsonl",
   "saida": "s3://<balde>/modelo/saida/<lote>/", "nome": "<nome do trabalho, opcional>",
   "teto_deste_pedido_em_dolares": <teto próprio, opcional, até LIMITE_DURO_EM_DOLARES>}
  {"op": "estado", "trabalho": "<ARN do trabalho>"}
  {"op": "para", "trabalho": "<ARN do trabalho>"}
O que acontece: no "pede", a função lê o arquivo de entrada no S3 e confere cada linha, que precisa de um recordId
único e de um modelInput com as mensagens e o max_tokens da resposta. Ela conta as linhas (de 100 a 100.000, as cotas
da AWS para o Claude Haiku 4.5) e calcula o custo máximo do trabalho: os caracteres do modelInput divididos por
CARACTERES_POR_TOKEN dão o teto dos tokens de entrada, e o max_tokens de cada linha dá o teto dos tokens de saída, aos
preços do lote. Com o custo máximo acima de TETO_EM_DOLARES a função para antes do pedido. O pedido chamado à mão
pode trazer um teto próprio, que vale só para ele e nunca passa de LIMITE_DURO_EM_DOLARES: o valor acima do limite,
zero, negativo ou que não é número é recusado antes de a função ler a entrada. Abaixo do teto que valeu, ela pede o
trabalho ao Bedrock (CreateModelInvocationJob) com o perfil de inferência dos Estados Unidos e o papel do lote, que o
Bedrock assume para ler a entrada e gravar a saída. O "estado" lê o trabalho (GetModelInvocationJob), e o "para" o
interrompe (StopModelInvocationJob).
Saída: {"ok": true, ...} com o ARN do trabalho, as linhas e o custo máximo, ou {"ok": false, "erro": ...}. A função
não levanta exceção, e quem decide é o campo ok.

Os preços são os do lote do Claude Haiku 4.5, lidos em 12/12/2026 na lista de preços oficial da AWS (Price List,
oferta AmazonBedrockFoundationModels, região us-east-1, publicada em 12/12/2026 às 00:04 UTC): US$ 0,55 por milhão de
tokens de entrada e US$ 2,75 por milhão de tokens de saída. É o preço regional, que vale para o perfil us. (o global,
do perfil global., é US$ 0,50 e US$ 2,50), e é a metade do preço sob demanda do mesmo modelo (US$ 1,10 e US$ 5,50).
"""
from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

# O teto de cada trabalho, pela decisão de 12/12/2026: a passada mensal custa de US$ 0,60 a US$ 0,80, com teto de US$ 2.
TETO_EM_DOLARES = 2.0
# O limite duro de qualquer pedido, com ou sem teto próprio (13/12/2026). Palavras do Ramon sobre a primeira leitura
# dos 2.417 pares, que custa no máximo US$ 4,00 e não cabe no teto acima: "6.9 sobe o teto. Quero pronto agora. Depois
# diminui o teto." O teto do código fica em US$ 2,00, e só a chamada à mão traz um teto próprio, até este limite.
LIMITE_DURO_EM_DOLARES = 5.0
CAMPO_DO_TETO_PROPRIO = "teto_deste_pedido_em_dolares"
PRECO_ENTRADA_POR_MILHAO = 0.55
PRECO_SAIDA_POR_MILHAO = 2.75
# O Claude lê o português com mais de 3 caracteres por token. Dois caracteres por token dão folga, para o custo máximo
# nunca ficar abaixo do custo real.
CARACTERES_POR_TOKEN = 2
MINIMO_DE_LINHAS = 100  # cota fixa da AWS (L-EDFC771A)
MAXIMO_DE_LINHAS = 100_000  # cota da AWS (L-28612175)
MAX_TOKENS_POR_LINHA = 1024  # a resposta da classificação tem umas 50 palavras, e o teto segura a linha que fugir disso
PASTA_ENTRADA = "modelo/entrada/"
PASTA_SAIDA = "modelo/saida/"
# O nome do trabalho que o Bedrock aceita: letra ou número no começo, até 63 caracteres.
NOME_VALIDO = re.compile(r"[a-zA-Z0-9](-*[a-zA-Z0-9+\-.]){0,62}")
OPERACOES = ("pede", "estado", "para")


class LoteRecusado(ValueError):
    """O pedido ou o arquivo não passou na conferência, e nada foi pedido ao Bedrock."""


@dataclass(frozen=True)
class Config:
    balde: str  # o bucket de dados da carga, o único onde a entrada e a saída podem ficar
    papel: str  # o ARN do papel que o Bedrock assume (carga-mapa-lote-modelo-bedrock)
    perfil: str  # o perfil de inferência, como us.anthropic.claude-haiku-4-5-20251001-v1:0


def config_do_ambiente(ambiente: Mapping[str, str] = os.environ) -> Config:
    return Config(
        balde=ambiente.get("CARGA_BALDE", ""),
        papel=ambiente.get("CARGA_PAPEL_DO_LOTE", ""),
        perfil=ambiente.get("CARGA_PERFIL_DO_LOTE", ""),
    )


def separa_uri(uri: str) -> tuple[str, str]:
    """O bucket e a chave de um caminho s3://."""
    if not uri.startswith("s3://"):
        raise LoteRecusado(f"o caminho {uri!r} não é do S3")
    balde, _, chave = uri[len("s3://"):].partition("/")
    return balde, chave


def confere_linhas(texto: str) -> tuple[int, int, int]:
    """Confere cada linha da entrada. Devolve as linhas, os caracteres dos modelInput e a soma dos max_tokens."""
    linhas = caracteres = saida_maxima = 0
    vistos: set[str] = set()
    for numero, bruta in enumerate(texto.splitlines(), start=1):
        if not bruta.strip():
            continue
        try:
            registro = json.loads(bruta)
        except json.JSONDecodeError as erro:
            raise LoteRecusado(f"a linha {numero} não é JSON ({erro.msg})") from None
        chave = registro.get("recordId") if isinstance(registro, dict) else None
        entrada = registro.get("modelInput") if isinstance(registro, dict) else None
        if not isinstance(chave, str) or not chave or chave in vistos:
            raise LoteRecusado(f"a linha {numero} tem o recordId vazio ou repetido")
        if not isinstance(entrada, dict) or not entrada.get("messages"):
            raise LoteRecusado(f"a linha {numero} não tem as mensagens no modelInput")
        maximo = entrada.get("max_tokens")
        if isinstance(maximo, bool) or not isinstance(maximo, int) or not 1 <= maximo <= MAX_TOKENS_POR_LINHA:
            raise LoteRecusado(f"a linha {numero} precisa de max_tokens de 1 a {MAX_TOKENS_POR_LINHA}")
        vistos.add(chave)
        linhas += 1
        caracteres += len(json.dumps(entrada, ensure_ascii=False))
        saida_maxima += maximo
    return linhas, caracteres, saida_maxima


def custo_maximo(caracteres: int, saida_maxima: int) -> float:
    """O custo máximo em dólares: os tokens de entrada no máximo (caracteres / 2) e os de saída no máximo, ao preço do lote."""
    entrada = caracteres / CARACTERES_POR_TOKEN
    return round(entrada / 1e6 * PRECO_ENTRADA_POR_MILHAO + saida_maxima / 1e6 * PRECO_SAIDA_POR_MILHAO, 4)


def teto_proprio(valor: object) -> float:
    """O teto próprio de uma chamada à mão, conferido: um número maior que zero e até LIMITE_DURO_EM_DOLARES."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise LoteRecusado(f"o teto próprio precisa ser um número em dólares, e veio {valor!r}")
    if not 0 < valor <= LIMITE_DURO_EM_DOLARES:
        raise LoteRecusado(f"o teto próprio de US$ {valor:.2f} está fora da faixa aceita: maior que zero e até o "
                           f"limite duro de US$ {LIMITE_DURO_EM_DOLARES:.2f}")
    return float(valor)


def pede(evento: Mapping, cfg: Config, s3, bedrock, agora: datetime) -> dict:
    # O teto próprio é conferido antes de qualquer leitura. Sem o campo, vale o teto do código.
    com_teto_proprio = CAMPO_DO_TETO_PROPRIO in evento
    teto = teto_proprio(evento[CAMPO_DO_TETO_PROPRIO]) if com_teto_proprio else TETO_EM_DOLARES
    entrada, saida = str(evento.get("entrada", "")), str(evento.get("saida", ""))
    balde_entrada, chave_entrada = separa_uri(entrada)
    balde_saida, chave_saida = separa_uri(saida)
    if balde_entrada != cfg.balde or not chave_entrada.startswith(PASTA_ENTRADA) or not chave_entrada.endswith(".jsonl"):
        raise LoteRecusado(f"a entrada precisa ser um arquivo .jsonl em s3://{cfg.balde}/{PASTA_ENTRADA}")
    if balde_saida != cfg.balde or not chave_saida.startswith(PASTA_SAIDA) or not chave_saida.endswith("/"):
        raise LoteRecusado(f"a saída precisa ser uma pasta (terminada em /) em s3://{cfg.balde}/{PASTA_SAIDA}")
    nome = str(evento.get("nome") or f"passada-{agora:%Y%m%d-%H%M%S}")
    if not NOME_VALIDO.fullmatch(nome):
        raise LoteRecusado(f"o nome {nome!r} não serve de nome de trabalho no Bedrock")
    texto = s3.get_object(Bucket=balde_entrada, Key=chave_entrada)["Body"].read().decode("utf-8")
    linhas, caracteres, saida_maxima = confere_linhas(texto)
    if not MINIMO_DE_LINHAS <= linhas <= MAXIMO_DE_LINHAS:
        raise LoteRecusado(f"a entrada tem {linhas} linhas, e o lote aceita de {MINIMO_DE_LINHAS} a {MAXIMO_DE_LINHAS}")
    custo = custo_maximo(caracteres, saida_maxima)
    if custo > teto:
        raise LoteRecusado(f"o custo máximo de US$ {custo:.4f} passa do teto de US$ {teto:.2f}")
    resposta = bedrock.create_model_invocation_job(
        jobName=nome,
        roleArn=cfg.papel,
        modelId=cfg.perfil,
        inputDataConfig={"s3InputDataConfig": {"s3Uri": entrada, "s3InputFormat": "JSONL"}},
        outputDataConfig={"s3OutputDataConfig": {"s3Uri": saida}},
    )
    return {
        "ok": True, "op": "pede", "trabalho": resposta["jobArn"], "nome": nome, "linhas": linhas,
        "tokens_de_entrada_no_maximo": caracteres // CARACTERES_POR_TOKEN, "tokens_de_saida_no_maximo": saida_maxima,
        "custo_maximo_em_dolares": custo, "teto_em_dolares": teto, "teto_proprio": com_teto_proprio,
    }


def _texto(valor: object) -> str:
    return valor.isoformat() if isinstance(valor, datetime) else str(valor or "")


def _trabalho(evento: Mapping) -> str:
    trabalho = str(evento.get("trabalho", ""))
    if not trabalho.startswith("arn:aws:bedrock:") or ":model-invocation-job/" not in trabalho:
        raise LoteRecusado("falta o ARN do trabalho em lote (arn:aws:bedrock:...:model-invocation-job/...)")
    return trabalho


def estado(evento: Mapping, bedrock) -> dict:
    trabalho = _trabalho(evento)
    r = bedrock.get_model_invocation_job(jobIdentifier=trabalho)
    return {
        "ok": True, "op": "estado", "trabalho": r.get("jobArn", trabalho), "situacao": r.get("status", ""),
        "mensagem": r.get("message", ""), "pedido_em": _texto(r.get("submitTime")), "fim": _texto(r.get("endTime")),
        "saida": r.get("outputDataConfig", {}).get("s3OutputDataConfig", {}).get("s3Uri", ""),
    }


def para(evento: Mapping, bedrock) -> dict:
    trabalho = _trabalho(evento)
    bedrock.stop_model_invocation_job(jobIdentifier=trabalho)
    return {"ok": True, "op": "para", "trabalho": trabalho}


def executa(evento: Mapping, cfg: Config, s3, bedrock, agora: datetime) -> dict:
    op = str(evento.get("op", "")) if isinstance(evento, Mapping) else ""
    try:
        if not (cfg.balde and cfg.papel and cfg.perfil):
            raise LoteRecusado("faltam CARGA_BALDE, CARGA_PAPEL_DO_LOTE ou CARGA_PERFIL_DO_LOTE no ambiente da função")
        if op == "pede":
            return pede(evento, cfg, s3, bedrock, agora)
        if op == "estado":
            return estado(evento, bedrock)
        if op == "para":
            return para(evento, bedrock)
        raise LoteRecusado(f"a operação {op!r} não existe, e as operações são {', '.join(OPERACOES)}")
    except Exception as erro:  # a função sempre responde, e o campo ok diz se deu certo
        return {"ok": False, "op": op, "erro": f"{type(erro).__name__}: {erro}"[:800]}


def handler(evento_aws: object = None, contexto: object = None) -> dict:
    import boto3  # só existe na nuvem e na imagem

    evento = evento_aws if isinstance(evento_aws, Mapping) else {}
    resposta = executa(evento, config_do_ambiente(), boto3.client("s3"), boto3.client("bedrock"),
                       datetime.now(timezone.utc))
    print(json.dumps(resposta, ensure_ascii=False))
    return resposta
