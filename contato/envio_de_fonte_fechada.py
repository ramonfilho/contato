"""O envio do download de uma fonte fechada, do Mac para o S3 (16/12/2026).

    python -m contato.envio_de_fonte_fechada --fonte tce_mg --pasta ~/sistemas/venda/tce_mg/dt=2026-12-11

Entrada: o nome da fonte (contato/fonte_fechada.py) e a pasta dt=AAAA-MM-DD do download, com o manifesto.json.
O que acontece:
1- o manifesto incompleto para o envio antes do primeiro arquivo, com o que falta.
2- cada arquivo do disco é conferido contra o manifesto, no tamanho e no hash (SHA-256, o resumo de 64 letras e números
   que muda quando qualquer byte do arquivo muda).
3- o arquivo que já está no S3 com o mesmo tamanho e o mesmo hash é pulado. Por isso o envio interrompido continua de
   onde parou, e o envio repetido não manda nada. O endereço é sempre o mesmo, então nada fica em dobro.
4- o arquivo que falta sobe com o hash no pedido, e o S3 recusa o que chegar diferente. Depois o programa lê de volta o
   tamanho e o hash que o S3 guardou.
5- o manifesto.json sobe por último, do mesmo jeito. Enquanto ele não está lá, a carga da nuvem não lê a pasta.
Saída: os arquivos em s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD/ e um dicionário com o que subiu e o que já estava.

O caminho até o S3 é o programa aws com o perfil agentes, que o Mac já tem e que já grava neste balde. Nenhuma chave
nova e nenhuma função nova entraram, e a permissão escrita para este passo está em infra/github/agentes.tf. O programa
de download de cada fonte chama tenta, que não levanta erro: ela devolve o estado que ele guarda, enviado ou pendente.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import fonte_fechada
from contato.fonte_fechada import MANIFESTO, ManifestoIncompleto

PERFIL = "agentes"
REGIAO = "us-east-1"
TETO_DO_ARQUIVO = 5 * 1024 ** 3  # o maior arquivo que o S3 aceita num pedido só
LIMITE_CONSULTA_S = 120
LIMITE_ARQUIVO_S = 1800
ENVIADO, PENDENTE = "enviado", "pendente"


class EnvioFalhou(RuntimeError):
    """Um arquivo não subiu ou não bateu na conferência. A próxima tentativa continua do que falta."""


class S3PeloAws:
    """As três chamadas ao S3 que o envio e a prova fazem, pelo programa aws. O boto3 só existe na imagem da nuvem."""

    def __init__(self, balde: str = fonte_fechada.BALDE, perfil: str = PERFIL, regiao: str = REGIAO):
        self.balde, self.perfil, self.regiao = balde, perfil, regiao

    def _aws(self, operacao: str, *argumentos: str, limite_s: int = LIMITE_CONSULTA_S) -> dict:
        comando = ["aws", "s3api", operacao, "--bucket", self.balde, *argumentos, "--profile", self.perfil,
                   "--region", self.regiao, "--output", "json", "--no-cli-pager"]
        try:
            r = subprocess.run(comando, capture_output=True, text=True, timeout=limite_s, check=False)
        except FileNotFoundError as erro:
            raise EnvioFalhou("o programa aws não está instalado ou não está no caminho da tarefa") from erro
        except subprocess.TimeoutExpired as erro:
            raise EnvioFalhou(f"o pedido {operacao} ao S3 passou de {limite_s} segundos") from erro
        if r.returncode != 0:
            raise EnvioFalhou(f"o pedido {operacao} ao S3 falhou: {' '.join(r.stderr.split())[:300]}")
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def tamanhos(self, prefixo: str) -> dict[str, int]:
        """{chave: bytes} do que já está no prefixo."""
        resposta = self._aws("list-objects-v2", "--prefix", prefixo)
        return {objeto["Key"]: int(objeto["Size"]) for objeto in resposta.get("Contents") or []}

    def tamanho_e_hash(self, chave: str) -> tuple[int, str]:
        """O tamanho e o hash que o S3 guardou do objeto. O hash vem vazio no objeto que subiu sem SHA-256."""
        resposta = self._aws("head-object", "--key", chave, "--checksum-mode", "ENABLED")
        return int(resposta["ContentLength"]), _em_hexadecimal(resposta.get("ChecksumSHA256"))

    def manda(self, chave: str, arquivo: Path, sha256: str) -> None:
        self._aws("put-object", "--key", chave, "--body", str(arquivo), "--checksum-sha256",
                  base64.b64encode(bytes.fromhex(sha256)).decode("ascii"), limite_s=LIMITE_ARQUIVO_S)


def _em_hexadecimal(em_base64: str | None) -> str:
    """O hash do S3, que vem em base64, na forma do manifesto. O de um arquivo mandado em partes vira texto vazio."""
    try:
        return base64.b64decode(em_base64 or "", validate=True).hex()
    except ValueError:
        return ""


def sha256_do_arquivo(caminho: Path) -> str:
    with open(caminho, "rb") as aberto:
        return hashlib.file_digest(aberto, "sha256").hexdigest()


def confere_no_disco(pasta: Path) -> list[dict]:
    """Os arquivos do manifesto da pasta, cada um conferido no disco, com o próprio manifesto.json no fim da lista.
    Levanta ManifestoIncompleto quando o download não está inteiro e EnvioFalhou quando um arquivo não bate."""
    manifesto = pasta / MANIFESTO
    if not manifesto.is_file():
        raise ManifestoIncompleto(f"não há manifesto.json em {pasta}")
    try:
        arquivos = fonte_fechada.arquivos_do_manifesto(json.loads(manifesto.read_text(encoding="utf-8")))
    except json.JSONDecodeError as erro:
        raise ManifestoIncompleto(f"o manifesto.json de {pasta} não é um JSON") from erro
    falta = fonte_fechada.faltando(arquivos, {p.name: p.stat().st_size for p in pasta.iterdir() if p.is_file()})
    if falta:
        raise EnvioFalhou("a pasta do Mac não bate com o manifesto: " + ", ".join(falta))
    for arquivo in arquivos:
        if arquivo["bytes"] > TETO_DO_ARQUIVO:
            raise EnvioFalhou(f"{arquivo['nome']} passa de 5 GB, o teto do S3 para um pedido só")
        if sha256_do_arquivo(pasta / arquivo["nome"]) != arquivo["sha256"]:
            raise EnvioFalhou(f"{arquivo['nome']} mudou no disco depois do download, porque o hash não é o do manifesto")
    return [*arquivos, {"nome": MANIFESTO, "bytes": manifesto.stat().st_size, "sha256": sha256_do_arquivo(manifesto)}]


def envia(fonte: str, pasta: Path, s3: Any, diz: Callable[[str], None] = print) -> dict:
    """Manda o que falta da pasta, com o manifesto.json por último. Devolve o destino, o que subiu e o que já estava."""
    pasta = Path(pasta).expanduser()
    destino = fonte_fechada.fonte(fonte).pasta_no_balde(fonte_fechada.dia_da_pasta(pasta.name))
    arquivos = confere_no_disco(pasta)
    no_s3 = s3.tamanhos(destino)
    enviados, ja_estavam = [], []
    for arquivo in arquivos:
        chave, certo = destino + arquivo["nome"], (arquivo["bytes"], arquivo["sha256"])
        if no_s3.get(chave) == arquivo["bytes"] and s3.tamanho_e_hash(chave) == certo:
            ja_estavam.append(arquivo["nome"])
            continue
        s3.manda(chave, pasta / arquivo["nome"], arquivo["sha256"])
        guardado = s3.tamanho_e_hash(chave)
        if guardado != certo:
            raise EnvioFalhou(f"{arquivo['nome']} chegou diferente ao S3: {guardado[0]} bytes de {arquivo['bytes']}")
        enviados.append(arquivo["nome"])
        diz(f"{arquivo['nome']} subiu e foi conferido ({arquivo['bytes']} bytes)")
    return {"destino": f"s3://{s3.balde}/{destino.rstrip('/')}", "enviados": enviados, "ja_estavam": ja_estavam}


def tenta(fonte: str, pasta: Path, s3: Any = None, diz: Callable[[str], None] = print) -> dict:
    """O envio para quem chama de dentro de um programa de download: nunca levanta erro de envio, e devolve o estado que
    o programa guarda. Pendente continua pendente até uma tentativa dar certo."""
    estado = {"situacao": PENDENTE, "pasta": str(pasta), "motivo": "", "quando": time.strftime("%d/%m/%Y %H:%M:%S")}
    try:
        feito = envia(fonte, pasta, s3 or S3PeloAws(), diz)
    except (EnvioFalhou, OSError, ValueError) as erro:  # ManifestoIncompleto é um ValueError
        return {**estado, "motivo": str(erro)[:400]}
    return {**estado, "situacao": ENVIADO, "destino": feito["destino"], "enviados": len(feito["enviados"]),
            "ja_estavam": len(feito["ja_estavam"])}


def linhas_do_envio_parado(fonte: str, estado: dict) -> list[str]:
    """As linhas do aviso do chat quando o download está no Mac e não chegou à nuvem. São 2, e cada uma cabe nos 600
    caracteres que o lembrete do chat mostra, por isso o motivo entra cortado. O motivo inteiro fica no estado."""
    return [
        "Aviso do Escritório (outra sessão ignora, e a do Escritório repete em uma linha no bloco de estado de toda "
        f"resposta, até o aviso sumir): o arquivo da fonte {fonte_fechada.fonte(fonte).descricao} foi baixado em "
        f"{estado.get('pasta')} e não subiu para a nuvem em {estado.get('quando')} ({str(estado.get('motivo'))[:150]}).",
        "A tarefa do Mac tenta de novo na próxima rodada, sem baixar nada outra vez. À mão: python -m "
        f"contato.envio_de_fonte_fechada --fonte {fonte} --pasta {estado.get('pasta')}",
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m contato.envio_de_fonte_fechada", description=__doc__.splitlines()[0])
    p.add_argument("--fonte", required=True, choices=sorted(fonte_fechada.FONTES))
    p.add_argument("--pasta", required=True, type=Path, help="a pasta dt=AAAA-MM-DD do download")
    p.add_argument("--balde", default=fonte_fechada.BALDE)
    p.add_argument("--perfil", default=PERFIL, help="o perfil do programa aws")
    a = p.parse_args(argv)
    estado = tenta(a.fonte, a.pasta, S3PeloAws(a.balde, a.perfil))
    print(json.dumps(estado, ensure_ascii=False, indent=1))
    return 0 if estado["situacao"] == ENVIADO else 1


if __name__ == "__main__":
    sys.exit(main())
