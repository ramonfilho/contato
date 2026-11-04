"""Apoio dos testes do leitor de portal: a rede que responde com as páginas gravadas em tests/fixtures/portal/.

Cada pasta tem mapa.json (endereço pedido, status, endereço final e o arquivo da página) e as páginas minimizadas (sem
script, estilo e comentário, com o celular trocado por 90000-0000). A rede gravada nunca abre soquete: o endereço que o
leitor pede e que não está no mapa vai para `nao_gravados`, e os testes exigem a lista vazia (se não está, a descoberta
mudou e as páginas precisam ser gravadas de novo)."""
from __future__ import annotations

import json
import socket
import ssl
import urllib.error
from pathlib import Path

from contato.fontes import portal_prefeitura as pp

PASTA = Path(__file__).parent / "fixtures" / "portal"


def pastas() -> list[str]:
    return sorted(p.name for p in PASTA.iterdir() if (p / "mapa.json").exists())


def _erro(tipo: str, http: int | None, url: str) -> BaseException:
    if tipo == "dns":
        return urllib.error.URLError(socket.gaierror(8, "nodename nor servname provided, or not known"))
    if tipo == "tls":
        return ssl.SSLCertVerificationError("certificate verify failed")
    if tipo == "tempo":
        return urllib.error.URLError(TimeoutError("timed out"))
    if tipo == "recusou":
        return urllib.error.URLError(ConnectionRefusedError())
    if tipo == "reset":
        return urllib.error.URLError(ConnectionResetError())
    if tipo.startswith("http_"):
        return urllib.error.HTTPError(url, int(tipo[5:]), "gravado", {}, None)
    return urllib.error.URLError("rede")


class Gravada:
    def __init__(self, pasta: str):
        self.pasta = PASTA / pasta
        self.mapa = json.loads((self.pasta / "mapa.json").read_text(encoding="utf-8"))
        self.nao_gravados: list[str] = []
        self.pedidos: list[str] = []

    def abrir(self, url: str, limite_s: float, maximo: int) -> pp.Resposta:
        self.pedidos.append(url)
        reg = self.mapa["respostas"].get(url)
        if reg is None:
            self.nao_gravados.append(url)
            raise urllib.error.URLError(ConnectionRefusedError())
        if "erro" in reg:
            raise _erro(reg["erro"], reg.get("http"), url)
        corpo = (self.pasta / reg["arquivo"]).read_bytes() if "arquivo" in reg else b""
        return pp.Resposta(reg["status"], corpo, reg["url_final"], {"content-type": reg.get("content_type", "")})

    def abrir_sem_seguir(self, url: str, limite_s: float) -> pp.Resposta:
        reg = self.mapa["sem_seguir"].get(url)
        if reg is None:
            self.nao_gravados.append("sem_seguir " + url)
            raise urllib.error.URLError(ConnectionRefusedError())
        cab = {"location": reg["location"]} if reg.get("location") else {}
        return pp.Resposta(reg["status"], b"", url, cab)

    def rede(self) -> pp.Rede:
        return pp.Rede(abrir=self.abrir, abrir_sem_seguir=self.abrir_sem_seguir, dormir=lambda _s: None,
                       relogio=lambda: 0.0, sorteio=lambda: 0.0)

    def texto_das_paginas(self) -> str:
        """O texto visível de todas as páginas gravadas, sem acento e em minúscula (para conferir que o nome está nela)."""
        partes = []
        for reg in self.mapa["respostas"].values():
            if "arquivo" in reg:
                pagina = pp.ler_pagina(reg["url_final"], (self.pasta / reg["arquivo"]).read_text(encoding="utf-8"))
                partes.append(" ".join(pagina.linhas))
        return pp.comum.sem_acento(" ".join(partes)).lower()
