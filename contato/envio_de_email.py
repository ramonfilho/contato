"""O envio de e-mail do sistema de compras, atrás de uma função só (27/12/2026).

Para que serve: mandar à pessoa o código da senha esquecida. Entra: para quem, o assunto e o texto. Sai: o número da mensagem no serviço, ou EmailNaoSaiu.
O caminho de hoje é o SES, o serviço de e-mail da AWS (escolha do Ramon, decisão 1087), com o remetente de CONTATO_TELA_REMETENTE. Outro caminho é outra função no lugar de
pela_aws, com os mesmos quatro textos, e nada mais muda. Quem usa: contato/tela_da_senha_esquecida.py. Como se prova: tests/test_senha_esquecida.py, com envio de mentira."""
from __future__ import annotations

import os
import sys

VARIAVEL_DO_REMETENTE = "CONTATO_TELA_REMETENTE"
NOME = "Sistema de compras"
NAO_SAIU = "[envio-de-email] nao saiu:"      # a linha do registro que vira e-mail para a equipe (contato/aviso_de_lentidao.py)


class EmailNaoSaiu(RuntimeError):
    """O serviço não aceitou a mensagem, ou não há remetente ligado."""


def pela_aws(remetente: str, para: str, assunto: str, texto: str) -> str:
    import boto3  # só aqui: a tela que não manda e-mail não paga a importação
    from botocore.config import Config
    ses = boto3.client("sesv2", config=Config(connect_timeout=2, read_timeout=5, retries={"mode": "standard", "max_attempts": 2}))
    parte = lambda t: {"Data": t, "Charset": "UTF-8"}  # noqa: E731
    return ses.send_email(FromEmailAddress=f"{NOME} <{remetente}>", Destination={"ToAddresses": [para]},
                          Content={"Simple": {"Subject": parte(assunto), "Body": {"Text": parte(texto)}}})["MessageId"]


def ligado() -> bool:
    return bool(os.environ.get(VARIAVEL_DO_REMETENTE, "").strip())


def enviar(para: str, assunto: str, texto: str, caminho=None) -> str:
    """O log leva só o tipo do erro: a frase do serviço pode trazer o e-mail da pessoa."""
    if not ligado():
        raise EmailNaoSaiu("sem remetente")
    try:
        return (caminho or pela_aws)(os.environ[VARIAVEL_DO_REMETENTE].strip(), para, assunto, texto)
    except Exception as erro:  # noqa: BLE001 - qualquer falha do serviço é a mesma coisa para quem espera o código
        tipo = str((getattr(erro, "response", None) or {}).get("Error", {}).get("Code") or type(erro).__name__)
        print(f"{NAO_SAIU} {tipo[:60]}", file=sys.stderr, flush=True)
        raise EmailNaoSaiu(tipo) from None
