"""Código provisório das duas funções do banco do piloto de compras, até a publicação trazer o código de verdade.

Entrada: qualquer evento. O que acontece: a função lê da própria URL do banco só o endereço e a porta, e abre uma
conexão TCP de até 3 segundos, sem usuário e sem senha. Saída: se a porta do banco respondeu, o que prova a rede e os
dois grupos de segurança. Nenhuma parte da URL sai na resposta nem no log.
"""
import os
import socket
from urllib.parse import urlsplit


def handler(evento: object, contexto: object = None) -> dict:
    instancia = os.environ.get("CONTATO_INSTANCIA", "")
    partes = urlsplit(os.environ.get(f"CONTATO_{instancia.upper()}_BANCO_URL", ""))
    if not partes.hostname:
        return {"ok": False, "codigo": "provisorio", "porta_do_banco": "sem a URL do banco"}
    try:
        with socket.create_connection((partes.hostname, partes.port or 5432), timeout=3):
            porta = "aberta"
    except OSError as erro:
        porta = f"fechada ({type(erro).__name__})"
    return {"ok": porta == "aberta", "codigo": "provisorio", "porta_do_banco": porta}
