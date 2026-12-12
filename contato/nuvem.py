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

import json
import os
from typing import Any

VARIAVEL_LAMBDA = "AWS_LAMBDA_FUNCTION_NAME"  # a própria Lambda define esta variável em toda execução
TEMPO_CONEXAO_S = 5
TEMPO_LEITURA_S = 30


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


def invocar(funcao: str, evento: dict, *, api: Any = None) -> Any:
    """Invoca a Lambda e espera a resposta (RequestResponse). Erro da função vira NuvemErro com o tipo e a mensagem."""
    try:
        lambda_api = api if api is not None else cliente("lambda")
        resposta = lambda_api.invoke(
            FunctionName=funcao,
            InvocationType="RequestResponse",
            Payload=json.dumps(evento).encode("utf-8"),
        )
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
