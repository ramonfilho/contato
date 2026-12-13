"""Onde o laço guarda o arquivo bruto e o cursor: uma pasta no teste e o S3 na nuvem, com a mesma interface.

Entrada: uma chave (o caminho dentro do bucket) e o conteúdo em bytes.
O que acontece: gravar escreve o objeto, e ler devolve os bytes ou None quando a chave não existe. O boto3 só é
importado dentro de ArmazemS3, então o teste local roda sem ele e sem credencial.
Saída: o arquivo bruto de cada página lida fica em bruto/pncp/<rota>/dt=AAAA-MM-DD/modalidade=<n>/<hora>_p<página>.json,
com a data no caminho, e o cursor fica em estado/pncp_<rota>_<modalidade>.json.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path


def chave_bruta(rota: str, dia: str, modalidade: int, lido_em: datetime, pagina: int) -> str:
    """dia vem como AAAAMMDD (o formato do PNCP) e vai para o caminho como AAAA-MM-DD, a partição que o Athena e o dbt leem."""
    data = f"{dia[0:4]}-{dia[4:6]}-{dia[6:8]}"
    return f"bruto/pncp/{rota}/dt={data}/modalidade={modalidade}/{lido_em.strftime('%Y%m%dT%H%M%S')}_p{pagina:04d}.json"


def chave_estado(rota: str, modalidade: int) -> str:
    return f"estado/pncp_{rota}_{modalidade}.json"


def chave_releitura(rota: str, modalidade: int) -> str:
    """O estado da releitura dos dias incompletos: o cursor de cada dia em releitura e as marcas de relido e de alerta."""
    return f"estado/pncp_releitura_{rota}_{modalidade}.json"


def chave_reserva(rota: str, modalidade: int) -> str:
    """O estado da reserva diária: o cursor de cada dia que ainda não fechou e a hora em que cada dia fechou."""
    return f"estado/pncp_reserva_{rota}_{modalidade}.json"


class ArmazemPasta:
    """O armazém do teste e da rodada local: cada chave vira um arquivo debaixo da pasta."""

    def __init__(self, pasta: str | Path) -> None:
        self.pasta = Path(pasta)

    def gravar(self, chave: str, conteudo: bytes) -> None:
        destino = self.pasta / chave
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)

    def ler(self, chave: str) -> bytes | None:
        destino = self.pasta / chave
        return destino.read_bytes() if destino.exists() else None

    def listar(self, prefixo: str) -> list[tuple[str, str]]:
        """(chave, etag) de cada arquivo debaixo do prefixo. O etag daqui é o MD5 do conteúdo, como no S3."""
        raiz = self.pasta / prefixo
        if not raiz.is_dir():
            return []
        return sorted((arquivo.relative_to(self.pasta).as_posix(), hashlib.md5(arquivo.read_bytes()).hexdigest())
                      for arquivo in raiz.rglob("*") if arquivo.is_file())


class ArmazemS3:
    """O armazém da nuvem: um bucket do S3. O cliente pode vir pronto (teste) ou nasce do boto3 na primeira chamada."""

    def __init__(self, balde: str, cliente: object | None = None) -> None:
        self.balde = balde
        self._cliente = cliente

    def _s3(self):
        if self._cliente is None:
            import boto3  # só existe na nuvem e na imagem

            self._cliente = boto3.client("s3")
        return self._cliente

    def gravar(self, chave: str, conteudo: bytes) -> None:
        self._s3().put_object(Bucket=self.balde, Key=chave, Body=conteudo, ContentType="application/json")

    def ler(self, chave: str) -> bytes | None:
        s3 = self._s3()
        try:
            return s3.get_object(Bucket=self.balde, Key=chave)["Body"].read()
        except s3.exceptions.NoSuchKey:
            return None

    def listar(self, prefixo: str) -> list[tuple[str, str]]:
        """(chave, etag) de cada objeto debaixo do prefixo, página por página. O etag muda quando o conteúdo muda."""
        s3, achados, pedido = self._s3(), [], {"Bucket": self.balde, "Prefix": prefixo}
        while True:
            resposta = s3.list_objects_v2(**pedido)
            achados.extend((objeto["Key"], str(objeto.get("ETag", "")).strip('"')) for objeto in resposta.get("Contents", []))
            if not resposta.get("IsTruncated"):
                return achados
            pedido["ContinuationToken"] = resposta["NextContinuationToken"]


def ler_json(armazem, chave: str) -> dict | None:
    conteudo = armazem.ler(chave)
    return None if conteudo is None else json.loads(conteudo)


def gravar_json(armazem, chave: str, valor: dict) -> None:
    armazem.gravar(chave, json.dumps(valor, ensure_ascii=False, sort_keys=True).encode("utf-8"))
