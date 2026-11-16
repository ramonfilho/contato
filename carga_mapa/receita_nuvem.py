"""A Receita na nuvem, do lado do contêiner da varredura: extrai os zips para o S3, roda o job do Glue e traz o filtrado.

    python -m carga_mapa.receita_nuvem --mes 2026-11 --pasta /tmp/dados_fontes [--ufs MG,SP]

Entrada: os 20 zips que `python -m contato.fontes.receita baixar` deixou em <pasta>/receita (Estabelecimentos0..9 e
Empresas0..9), e as variáveis CARGA_BALDE (o bucket) e CARGA_GLUE_JOB (o nome do job, que o Terraform entrega).
O que acontece:
1- extrair: cada zip é lido em fluxo e regravado em pedaços de até 2 milhões de linhas, gzip e UTF-8 (o Spark não lê zip
   nem latin-1). A linha é cortada só no \\n, como no filtro Python, e cada pedaço sobe para
   s3://<balde>/receita/mes=<mês>/utf8/ e sai do disco do contêiner, que tem 20 GB.
2- o job do Glue (carga_mapa/receita_spark.py) roda com essa entrada e grava o filtrado de todas as UFs em
   s3://<balde>/receita/mes=<mês>/filtrado/. O contêiner espera o fim, de minuto em minuto, por até 3 horas.
3- o filtrado desce para <pasta>/receita/filtrado, onde `contato.jobs.carga_fontes` o lê, como se o filtro Python
   tivesse rodado ali.
Saída: uma linha de JSON com as linhas e os pedaços de cada zip, o estado do job, os arquivos baixados e o resumo SHA-256
do filtrado. Código 1 quando o job não termina em SUCCEEDED.

Antes do passo 1, os 20 zips são conferidos (conferir_zips): zip que falta, vazio ou que não abre para tudo com a
lista dos ruins, antes de apagar ou subir qualquer coisa no S3. Em 16/11/2026 o Estabelecimentos6 e o 7 chegaram com
0 bytes, e a extração subiu 4,7 GB dos seis primeiros antes de parar em "File is not a zip file".

Com --entrada-de <mês>, o passo 1 não roda: o job lê os pedaços que já estão em s3://<balde>/receita/mes=<mês>/utf8/ e
grava em receita/mes=<--mes>/filtrado/. É assim que o contêiner prova a cadeia com a amostra que ficou no bucket.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from carga_mapa.receita_spark import PARTES, UFS

LINHAS_POR_PEDACO = 2_000_000
ESPERA_MAX_S = 3 * 3600
FINAIS = ("SUCCEEDED", "FAILED", "STOPPED", "TIMEOUT", "ERROR", "EXPIRED")
TIPOS = (("Estabelecimentos", "estabelecimentos"), ("Empresas", "empresas"))


def _primeiro_arquivo(z: zipfile.ZipFile) -> str:
    nomes = [n for n in z.namelist() if not n.endswith("/")]
    if not nomes:
        raise ValueError("zip vazio")
    return nomes[0]


class ZipsRuins(ValueError):
    """Um ou mais dos 20 zips não servem para a extração. A mensagem lista cada um e o motivo."""


def conferir_zips(pasta_receita: Path) -> None:
    """Confere os 20 zips antes da extração e levanta ZipsRuins com todos os que faltam, estão vazios ou não abrem."""
    ruins = []
    for prefixo, _ in TIPOS:
        for n in PARTES:
            caminho = pasta_receita / f"{prefixo}{n}.zip"
            if not caminho.exists():
                ruins.append(f"{caminho.name} não existe")
            elif caminho.stat().st_size == 0:
                ruins.append(f"{caminho.name} tem 0 bytes")
            elif not zipfile.is_zipfile(caminho):
                ruins.append(f"{caminho.name} não abre como zip ({caminho.stat().st_size} bytes)")
    if ruins:
        raise ZipsRuins(f"{len(ruins)} de {len(TIPOS) * len(PARTES)} zips da Receita em {pasta_receita} não servem: "
                        + ", ".join(ruins) + ". Nada foi extraído nem apagado no S3: baixe de novo "
                        "(python -m contato.fontes.receita baixar) e rode a extração depois")


def extrair_zip(zip_path: Path, destino: Path, linhas_por_pedaco: int = LINHAS_POR_PEDACO,
                entregar: Callable[[Path], None] | None = None) -> dict:
    """Regrava o CSV do zip em <destino>/<nome do zip>_<pedaço>.csv.gz, em UTF-8. O latin-1 vira UTF-8 sem perda."""
    destino.mkdir(parents=True, exist_ok=True)
    nome = zip_path.stem
    pedaco = total = 0
    with zipfile.ZipFile(zip_path) as z, z.open(_primeiro_arquivo(z)) as bruto:
        linhas = io.BufferedReader(bruto, 1 << 20)
        while True:
            atual = destino / f"{nome}_{pedaco:04d}.csv.gz"
            no_pedaco = 0
            with gzip.open(atual, "wb", compresslevel=1) as saida:
                for linha in linhas:  # o mesmo iterador continua de onde o pedaço anterior parou
                    saida.write(linha.decode("latin-1").encode("utf-8"))
                    no_pedaco += 1
                    if no_pedaco == linhas_por_pedaco:
                        break
            total += no_pedaco
            if entregar:
                entregar(atual)
            if no_pedaco < linhas_por_pedaco:
                break
            pedaco += 1
    return {"linhas": total, "pedacos": pedaco + 1}


def extrair(pasta_receita: Path, destino: Path, linhas_por_pedaco: int = LINHAS_POR_PEDACO,
            entregar: Callable[[Path, str], None] | None = None) -> dict:
    """Os 20 zips, em destino/estabelecimentos e destino/empresas, que é o layout que o job do Spark lê."""
    resumo = {}
    for prefixo, pasta in TIPOS:
        for n in PARTES:
            nome = f"{prefixo}{n}"
            entrega = (lambda caminho, p=pasta: entregar(caminho, p)) if entregar else None
            resumo[nome] = extrair_zip(pasta_receita / f"{nome}.zip", destino / pasta, linhas_por_pedaco, entrega)
    return resumo


def apagar_prefixo(s3, balde: str, prefixo: str) -> int:
    """Apaga o que sobrou de uma rodada anterior do mesmo mês, para pedaço velho não entrar na leitura."""
    apagados = 0
    for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=balde, Prefix=prefixo):
        chaves = [{"Key": o["Key"]} for o in pagina.get("Contents", [])]
        if chaves:
            s3.delete_objects(Bucket=balde, Delete={"Objects": chaves, "Quiet": True})
            apagados += len(chaves)
    return apagados


def esperar_job(glue, job: str, execucao: str, dormir: Callable[[float], None] = time.sleep,
                espera_max_s: int = ESPERA_MAX_S, intervalo_s: int = 60) -> str:
    esperado = 0
    while True:
        estado = glue.get_job_run(JobName=job, RunId=execucao)["JobRun"]["JobRunState"]
        if estado in FINAIS or esperado >= espera_max_s:
            return estado
        dormir(intervalo_s)
        esperado += intervalo_s


def contar_prefixo(s3, balde: str, prefixo: str) -> int:
    return sum(len(pagina.get("Contents", []))
               for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=balde, Prefix=prefixo))


def resumo_sha(pasta: Path, nomes: list[str]) -> str:
    """Um SHA-256 só para o filtrado inteiro: nome e SHA-256 de cada arquivo, na ordem dos nomes. É a mesma conta de
    analises/receita_glue_prova.py, então o resumo do contêiner se compara com o da prova de 13/11/2026."""
    h = hashlib.sha256()
    for nome in nomes:
        h.update(nome.encode() + b"\0" + hashlib.sha256((pasta / nome).read_bytes()).digest())
    return h.hexdigest()


def nuvem(mes: str, pasta: Path, balde: str, job: str, ufs: tuple[str, ...] = UFS, s3=None, glue=None,
          dormir: Callable[[float], None] = time.sleep, linhas_por_pedaco: int = LINHAS_POR_PEDACO,
          intervalo_s: int = 60, entrada_de: str | None = None) -> dict:
    """Os três passos. s3 e glue são clientes do boto3, trocados por falsos no teste. intervalo_s é a espera entre
    duas consultas ao estado do job (60 na varredura mensal, menos na prova da amostra). entrada_de é o mês de uma
    entrada que já está no S3 (receita/mes=<entrada_de>/utf8/): com ele, o passo 1 não roda, nenhum zip é lido e o job
    lê esses pedaços. Serve à prova da cadeia pelo contêiner com a amostra que ficou no bucket."""
    if s3 is None or glue is None:
        import boto3

        s3 = s3 or boto3.client("s3")
        glue = glue or boto3.client("glue")
    if entrada_de is None:
        conferir_zips(Path(pasta) / "receita")  # antes de qualquer apagar ou subir no S3
    base = f"receita/mes={mes}"
    apagar_prefixo(s3, balde, f"{base}/filtrado/")
    if entrada_de is None:
        apagar_prefixo(s3, balde, f"{base}/utf8/")
        with tempfile.TemporaryDirectory() as tmp:
            def subir(caminho: Path, tipo: str) -> None:
                s3.upload_file(str(caminho), balde, f"{base}/utf8/{tipo}/{caminho.name}")
                caminho.unlink()

            extraido = extrair(Path(pasta) / "receita", Path(tmp), linhas_por_pedaco, subir)
        entrada = f"{base}/utf8"
    else:
        entrada = f"receita/mes={entrada_de}/utf8"
        pedacos = contar_prefixo(s3, balde, f"{entrada}/")
        if not pedacos:
            raise ValueError(f"nenhum pedaço em s3://{balde}/{entrada}/")
        extraido = {"reusado": entrada, "pedacos": pedacos}
    execucao = glue.start_job_run(JobName=job, Arguments={
        "--entrada": f"s3://{balde}/{entrada}",
        "--saida": f"s3://{balde}/{base}/filtrado",
        "--ufs": ",".join(ufs),
    })["JobRunId"]
    estado = esperar_job(glue, job, execucao, dormir, intervalo_s=intervalo_s)
    baixados: list[str] = []
    destino = Path(pasta) / "receita" / "filtrado"
    if estado == "SUCCEEDED":
        destino.mkdir(parents=True, exist_ok=True)
        for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=balde, Prefix=f"{base}/filtrado/"):
            for objeto in pagina.get("Contents", []):
                nome = objeto["Key"].rsplit("/", 1)[-1]
                s3.download_file(balde, objeto["Key"], str(destino / nome))
                baixados.append(nome)
    nomes = sorted(n for n in baixados if n != "diagnostico_spark.json")
    return {"extraido": extraido, "job": job, "execucao": execucao, "estado": estado, "baixados": len(baixados),
            "bytes_baixados": sum((destino / n).stat().st_size for n in baixados),
            "sha256_filtrado": resumo_sha(destino, nomes) if nomes else None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Receita: extrai para o S3, roda o Glue e baixa o filtrado")
    parser.add_argument("--mes", required=True)
    parser.add_argument("--pasta", required=True)
    parser.add_argument("--ufs", default=",".join(UFS))
    parser.add_argument("--entrada-de", default=None,
                        help="mês de uma entrada que já está no S3: o job lê receita/mes=<este>/utf8 e nenhum zip é lido")
    parser.add_argument("--intervalo-s", type=int, default=60, help="espera entre duas consultas ao estado do job")
    args = parser.parse_args(argv)
    ufs = tuple(u.strip().upper() for u in args.ufs.split(",") if u.strip())
    resumo = nuvem(args.mes, Path(args.pasta), os.environ["CARGA_BALDE"], os.environ["CARGA_GLUE_JOB"], ufs,
                   intervalo_s=args.intervalo_s, entrada_de=args.entrada_de)
    print(json.dumps({"receita_nuvem": resumo}, ensure_ascii=False), flush=True)
    return 0 if resumo["estado"] == "SUCCEEDED" else 1


if __name__ == "__main__":
    sys.exit(main())
