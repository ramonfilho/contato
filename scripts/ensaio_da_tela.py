"""Ensaio local da tela do piloto: sobe a tela num endereço local, com dados de exemplo, sem banco e sem nuvem.

Uso: ~/.venvs/contato/bin/python scripts/ensaio_da_tela.py [porta]
Os dois usuários abaixo são fictícios (domínio .invalid) e só existem neste arquivo, para o ensaio e para as imagens.
"""
from __future__ import annotations

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from contato import acesso_do_piloto as acesso
from contato import tela_do_piloto as tela

BASE = tela.BASE_PADRAO
SEGREDO = "ensaio-local-" + "x" * 32
USUARIOS = {  # e-mail: (id, senha, nome, papel, secretaria)
    "central@exemplo.invalid": (1, "senha-de-ensaio-central", "Marina Duarte (teste)", "central", None),
    "saude@exemplo.invalid": (2, "senha-de-ensaio-saude", "Paulo Neves (teste)", "secretaria", "saude"),
}


def _cascata(usuario_id: int) -> dict:
    cad = acesso.carregar_cadastro()
    quem = next(u for u in USUARIOS.values() if u[0] == usuario_id)
    secretarias = [s for s in cad["secretarias"] if quem[4] is None or s["slug"] == quem[4]]
    return {"usuario": {"nome": quem[2], "papel": quem[3]}, "prefeitura": cad["prefeitura"], "setor": cad["setor"],
            "sistemas": [{**s, "processos": 0} for s in cad["sistemas"]], "secretarias": secretarias}


def _chamar(op: str, args: dict):
    if op == "acesso.entrar":
        u = USUARIOS.get(args["email"])
        if u and u[1] == args["chave"]:
            return {"entrou": True, "usuario": {"id": u[0]}}
        return {"entrou": False, "motivo": "recusada"}
    if op == "acesso.cascata":
        return _cascata(args["usuario_id"])
    return None


class Manipulador(BaseHTTPRequestHandler):
    def _tratar(self, metodo: str) -> None:
        partes = urlsplit(self.path)
        corpo = self.rfile.read(int(self.headers.get("content-length") or 0)).decode() if metodo == "POST" else ""
        evento = {"rawPath": partes.path, "rawQueryString": partes.query, "body": corpo,
                  "requestContext": {"http": {"method": metodo}},
                  "cookies": [c.strip() for c in (self.headers.get("cookie") or "").split(";") if c.strip()]}
        r = tela.tratar(evento, tela.Fonte(_chamar), SEGREDO, BASE)
        dados = (__import__("base64").b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode())
        self.send_response(r["statusCode"])
        for k, v in r["headers"].items():
            self.send_header(k, v)
        for c in r.get("cookies", []):
            self.send_header("set-cookie", c.replace("; Secure", ""))  # o ensaio local roda em http
        self.send_header("content-length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        self._tratar("GET")

    def do_POST(self):
        self._tratar("POST")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", porta), Manipulador).serve_forever()
