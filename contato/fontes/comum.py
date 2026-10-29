"""O que as quatro fontes repartem: nome sem acento, download com retomada e a marca de leitura em meta."""
from __future__ import annotations

import gzip
import os
import re
import sqlite3
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path

from contato import db

UF_CODIGO = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17", "MA": "21", "PI": "22",
    "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27", "SE": "28", "BA": "29", "MG": "31", "ES": "32",
    "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43", "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}
PASTA_DADOS_PADRAO = "~/sistemas/dados_fontes"
USER_AGENT = "Mozilla/5.0 (contato, fase 0)"
SEM_COMPRESSAO = {"Accept-Encoding": "identity"}  # o IBGE devolve gzip mesmo sem pedir, e o arquivo baixado tem de ser o texto
BLOCO = 1 << 20


class DownloadIncompleto(RuntimeError):
    """O servidor cortou a conexão antes do fim. Rodar de novo retoma de onde parou."""


def sem_acento(texto: str) -> str:
    """Maiúsculas, sem acento e com um espaço só entre as palavras: a chave para casar o NM_UE do TSE com o nome do IBGE."""
    base = unicodedata.normalize("NFD", str(texto))
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return " ".join(base.upper().replace("'", " ").replace("-", " ").split())


def pasta_dados(argumento: str | os.PathLike | None = None) -> Path:
    """A pasta dos arquivos baixados: o argumento, a variável CONTATO_DADOS ou ~/sistemas/dados_fontes. Fora do repositório."""
    return Path(argumento or os.environ.get("CONTATO_DADOS") or PASTA_DADOS_PADRAO).expanduser()


def baixar(url: str, destino: Path, *, cabecalhos: Mapping[str, str] | None = None, limite_s: float = 540.0) -> int:
    """Baixa url para destino, retomando de onde o arquivo parou (cabeçalho Range). Devolve o tamanho final em bytes.

    Arquivo já completo não baixa de novo. Levanta DownloadIncompleto quando a conexão cai no meio."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    cab = {"User-Agent": USER_AGENT, **SEM_COMPRESSAO, **(cabecalhos or {})}
    tamanho = destino.stat().st_size if destino.exists() else 0
    if tamanho:
        cab["Range"] = f"bytes={tamanho}-"
    pedido = urllib.request.Request(url, headers=cab)
    try:
        resposta = urllib.request.urlopen(pedido, timeout=limite_s)
    except urllib.error.HTTPError as erro:
        if erro.code == 416:  # o arquivo local já tem o tamanho todo
            return tamanho
        raise
    with resposta:
        retomou = resposta.status == 206
        esperado = int(resposta.headers.get("Content-Length") or 0)
        modo = "ab" if retomou else "wb"
        if not retomou:
            tamanho = 0
        origem = resposta
        if resposta.headers.get("Content-Encoding", "").lower() == "gzip":  # só os JSON pequenos das APIs chegam assim
            origem, esperado = gzip.GzipFile(fileobj=resposta), 0
        with open(destino, modo) as saida:
            lidos = 0
            while True:
                bloco = origem.read(BLOCO)
                if not bloco:
                    break
                saida.write(bloco)
                lidos += len(bloco)
    if esperado and lidos < esperado:
        raise DownloadIncompleto(f"{url}: vieram {lidos} de {esperado} bytes, rode de novo para retomar")
    return tamanho + lidos


def gravar_marca(con: sqlite3.Connection, fonte: str, ultima_data: str) -> None:
    """meta.<fonte>.ultima_data: de onde a fonte parou (docs/banco_de_dados.md, ficha de meta)."""
    con.execute(
        "INSERT INTO meta (chave, valor) VALUES (?, ?) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (f"{fonte}.ultima_data", ultima_data),
    )


def gravar_contagem(con: sqlite3.Connection, chave: str, valor: int) -> None:
    """meta.<chave>: uma contagem lida da fonte, para o aceite comparar com o banco."""
    con.execute(
        "INSERT INTO meta (chave, valor) VALUES (?, ?) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (chave, str(valor)),
    )


def hoje() -> str:
    return db.agora_iso()[:10]


PADRAO_SO_DIGITOS = re.compile(r"\D")
