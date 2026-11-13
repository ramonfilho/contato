"""A prova de que o job do Glue, na AWS, grava o mesmo que o filtro Python, na mesma amostra real da prova local.

    export CONTATO_RECEITA_COMPARTILHAMENTO=<identificador do link público> AWS_PROFILE=<perfil> AWS_REGION=us-east-1
    export CARGA_BALDE=$(terraform -chdir=carga_mapa/terraform output -raw balde)
    export CARGA_GLUE_JOB=$(terraform -chdir=carga_mapa/terraform output -raw job_receita)
    python analises/receita_glue_prova.py amostra <pasta de trabalho fora do repositório> [--mes 2026-10]
    python analises/receita_glue_prova.py nuvem <pasta> [--mes-s3 prova-2026-10]
    python analises/receita_glue_prova.py comparar <pasta>

Entrada: a amostra de `analises/receita_spark_prova.py`, montada pela mesma função e com os mesmos parâmetros (os
primeiros 12 MB dos Estabelecimentos 1, 2 e 3 e as Empresas 1 e 2 inteiras, do mês 2026-10). A leitura é sempre do
começo de cada arquivo, então a amostra sai com as mesmas linhas da prova local. O bucket e o nome do job vêm das saídas
do Terraform. A pasta dados/sistemas/cnpj do Escritório não é lida.
O que acontece, em três passos que rodam separados, cada um em poucos minutos, com o estado guardado na pasta:
1- amostra: monta os 20 zips em <pasta>/python/receita e roda o filtro Python (`contato.fontes.receita.preparar`) para
   as 27 UFs, uma de cada vez, como roda hoje.
2- nuvem: copia os zips para <pasta>/nuvem/receita e roda `carga_mapa.receita_nuvem.nuvem`, o mesmo código que o contêiner
   da varredura mensal roda: extrai em pedaços UTF-8 de 1.500 linhas (o tamanho da prova local, para cada arquivo ter
   vários pedaços), sobe para s3://<bucket>/receita/mes=<mes-s3>/utf8/, chama o job do Glue, espera o fim e baixa o
   filtrado para <pasta>/nuvem/receita/filtrado. O id da execução fica em <pasta>/execucao.json assim que o Glue o
   devolve, para o passo 3 retomar se a espera for cortada.
3- comparar: espera a execução, se ela ainda não acabou, baixa o filtrado que faltar, compara byte a byte os arquivos
   das duas saídas e lê no Glue o tempo cobrado, para o custo da rodada.
Saída: uma linha de JSON por passo, só com contagens, tempos, o resumo SHA-256 de cada saída e o custo, sem dado da
Receita, sem o nome do bucket e sem id de conta. Nada é apagado: a pasta de trabalho fica com quem a criou, e a amostra no
S3 fica em receita/mes=<mes-s3>/ (a próxima rodada da prova limpa esse prefixo antes de subir, pelo `receita_nuvem`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "analises"))
from carga_mapa import receita_nuvem, receita_spark  # noqa: E402
from contato.fontes import receita  # noqa: E402
from receita_spark_prova import montar_amostra  # noqa: E402

LINHAS_POR_PEDACO = 1500
# Lista de preços da AWS para us-east-1, Glue 6.0 na classe STANDARD (o mesmo valor do comentário de glue.tf). O Glue
# cobra por segundo, com o mínimo de 1 minuto por execução, e cada trabalhador G.1X é 1 DPU.
PRECO_DPU_HORA = 0.308
DPU_POR_TRABALHADOR = {"G.025X": 0.25, "G.1X": 1, "G.2X": 2, "G.4X": 4, "G.8X": 8}
COBRANCA_MINIMA_S = 60
ESPERA_COMPARAR_S = 8 * 60


def _clientes():
    import boto3

    regiao = os.environ.get("AWS_REGION", "us-east-1")
    return boto3.client("s3", region_name=regiao), boto3.client("glue", region_name=regiao)


class GlueQueAnota:
    """O cliente do Glue com uma diferença: grava o id da execução no disco assim que o start_job_run responde."""

    def __init__(self, glue, arquivo: Path) -> None:
        self._glue = glue
        self._arquivo = arquivo

    def start_job_run(self, **kwargs):
        resposta = self._glue.start_job_run(**kwargs)
        self._arquivo.write_text(json.dumps({"execucao": resposta["JobRunId"], "job": kwargs["JobName"],
                                             "inicio": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
        return resposta

    def __getattr__(self, nome):
        return getattr(self._glue, nome)


def resumo_sha(pasta: Path, nomes: list[str]) -> str:
    h = hashlib.sha256()
    for nome in nomes:
        h.update(nome.encode() + b"\0" + hashlib.sha256((pasta / nome).read_bytes()).digest())
    return h.hexdigest()


def passo_amostra(pasta: Path, mes: str) -> dict:
    base = pasta / "python"
    (base / "receita").mkdir(parents=True, exist_ok=False)
    relogio = time.monotonic()
    amostra = montar_amostra(base, mes, 12, (1, 2, 3), (1, 2))
    tempo_amostra = round(time.monotonic() - relogio, 1)
    relogio = time.monotonic()
    for uf in receita_spark.UFS:
        receita.preparar(base, uf)
    return {"passo": "amostra", "mes": mes, "amostra": amostra,
            "tempos": {"amostra_s": tempo_amostra, "filtro_python_s": round(time.monotonic() - relogio, 1)}}


def passo_nuvem(pasta: Path, mes_s3: str) -> dict:
    origem = pasta / "python" / "receita"
    base = pasta / "nuvem"
    filtrado = base / "receita" / "filtrado"
    if filtrado.exists() and any(filtrado.iterdir()):
        raise SystemExit(f"{filtrado} já tem arquivos de uma rodada anterior: use outra pasta de trabalho")
    s3, glue = _clientes()  # antes de tocar no disco, para a falha de credencial não deixar meia pasta
    (base / "receita").mkdir(parents=True, exist_ok=True)
    for zip_path in sorted(origem.glob("*.zip")):
        shutil.copy2(zip_path, base / "receita" / zip_path.name)
    relogio = time.monotonic()
    resumo = receita_nuvem.nuvem(mes_s3, base, os.environ["CARGA_BALDE"], os.environ["CARGA_GLUE_JOB"],
                                 receita_spark.UFS, s3=s3, glue=GlueQueAnota(glue, pasta / "execucao.json"),
                                 linhas_por_pedaco=LINHAS_POR_PEDACO, intervalo_s=10)
    pedacos = sum(v["pedacos"] for v in resumo["extraido"].values())
    linhas = sum(v["linhas"] for v in resumo["extraido"].values())
    return {"passo": "nuvem", "mes_s3": mes_s3, "estado": resumo["estado"], "pedacos_no_s3": pedacos,
            "linhas_extraidas": linhas, "arquivos_baixados": resumo["baixados"],
            "tempo_total_s": round(time.monotonic() - relogio, 1)}


def _baixar_se_faltar(s3, mes_s3: str, destino: Path) -> int:
    if destino.exists() and any(destino.iterdir()):
        return 0
    destino.mkdir(parents=True, exist_ok=True)
    balde = os.environ["CARGA_BALDE"]
    baixados = 0
    for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=balde, Prefix=f"receita/mes={mes_s3}/filtrado/"):
        for objeto in pagina.get("Contents", []):
            s3.download_file(balde, objeto["Key"], str(destino / objeto["Key"].rsplit("/", 1)[-1]))
            baixados += 1
    return baixados


def passo_comparar(pasta: Path, mes_s3: str) -> dict:
    anotado = json.loads((pasta / "execucao.json").read_text(encoding="utf-8"))
    s3, glue = _clientes()
    estado = receita_nuvem.esperar_job(glue, anotado["job"], anotado["execucao"],
                                       espera_max_s=ESPERA_COMPARAR_S, intervalo_s=15)
    execucao = glue.get_job_run(JobName=anotado["job"], RunId=anotado["execucao"])["JobRun"]
    if estado != "SUCCEEDED":
        return {"passo": "comparar", "estado": estado, "erro": execucao.get("ErrorMessage", "")}
    nuvem = pasta / "nuvem" / "receita" / "filtrado"
    baixados_agora = _baixar_se_faltar(s3, mes_s3, nuvem)
    python = pasta / "python" / "receita" / "filtrado"
    nomes = sorted(p.name for p in python.iterdir() if not p.name.endswith(".parcial"))
    nomes_glue = sorted(p.name for p in nuvem.iterdir() if p.name != "diagnostico_spark.json")
    diferentes = [n for n in nomes if not (nuvem / n).exists() or (nuvem / n).read_bytes() != (python / n).read_bytes()]
    alvo_por_uf = {uf: sum(json.loads((python / f"resumo_{uf}.json").read_text(encoding="utf-8"))["estabelecimentos"][str(n)]["alvo"]
                           for n in receita.PARTES) for uf in receita_spark.UFS}
    empresas = sum(1 for uf in receita_spark.UFS for linha in (python / f"empresas_{uf}.csv").read_text(encoding="utf-8").splitlines() if linha)
    diagnostico = nuvem / "diagnostico_spark.json"

    trabalhadores = execucao.get("NumberOfWorkers") or 0
    dpu = trabalhadores * DPU_POR_TRABALHADOR.get(execucao.get("WorkerType", ""), 1)
    segundos = execucao.get("ExecutionTime") or 0
    dpu_segundos = execucao.get("DPUSeconds") or dpu * max(segundos, COBRANCA_MINIMA_S)
    custo = dpu_segundos / 3600 * PRECO_DPU_HORA
    return {
        "passo": "comparar",
        "estado": estado,
        "glue": {"versao": execucao.get("GlueVersion"), "classe": execucao.get("ExecutionClass"),
                 "trabalhadores": trabalhadores, "tipo": execucao.get("WorkerType"), "tempo_execucao_s": segundos,
                 "inicio": str(execucao.get("StartedOn")), "fim": str(execucao.get("CompletedOn")),
                 "dpu_segundos_cobrados": dpu_segundos, "preco_dpu_hora_usd": PRECO_DPU_HORA,
                 "custo_usd": round(custo, 4)},
        "baixados_agora": baixados_agora,
        "arquivos_python": len(nomes),
        "arquivos_glue": len(nomes_glue),
        "mesmos_nomes": nomes == nomes_glue,
        "arquivos_iguais": len(nomes) - len(diferentes),
        "arquivos_diferentes": diferentes,
        "sha256_python": resumo_sha(python, nomes),
        "sha256_glue": resumo_sha(nuvem, nomes) if not diferentes else None,
        "alvo_total": sum(alvo_por_uf.values()),
        "ufs_com_alvo": sum(1 for v in alvo_por_uf.values() if v),
        "linhas_de_empresas_nas_27_ufs": empresas,
        "diagnostico_spark": json.loads(diagnostico.read_text(encoding="utf-8")) if diagnostico.exists() else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("passo", choices=("amostra", "nuvem", "comparar"))
    parser.add_argument("pasta")
    parser.add_argument("--mes", default="2026-10")
    parser.add_argument("--mes-s3", default="prova-2026-10")
    args = parser.parse_args(argv)
    pasta = Path(args.pasta) / "prova_receita_glue"
    if args.passo == "amostra":
        saida = passo_amostra(pasta, args.mes)
    elif args.passo == "nuvem":
        saida = passo_nuvem(pasta, args.mes_s3)
    else:
        saida = passo_comparar(pasta, args.mes_s3)
    print(json.dumps(saida, ensure_ascii=False, default=str), flush=True)
    if args.passo == "comparar":
        return 0 if saida.get("estado") == "SUCCEEDED" and not saida.get("arquivos_diferentes") and saida.get("mesmos_nomes") else 1
    if args.passo == "nuvem":
        return 0 if saida["estado"] == "SUCCEEDED" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
