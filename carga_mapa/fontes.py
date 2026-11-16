"""A varredura das fontes no contêiner do Fargate: o laço das 27 UFs em volta dos comandos que o pacote contato já tem.

    python -m carga_mapa.fontes ibge|sapl|dom_amm|tse|receita|dbt [--ufs MG,SP] [--pasta /dados] [--mes 2026-11]

Entrada: o nome da fonte, a lista de UFs (o padrão são as 27, porque o Ramon escreveu em 13/11/2026 "5.1- é Brasil."),
a pasta de trabalho no disco do contêiner e as variáveis CARGA_BALDE (o bucket) e CONTATO_VENDA_BANCO_URL (o banco).
O que acontece:
1- a fonte é baixada pelos comandos que já existem no repositório contato (`python -m contato.fontes.<fonte> baixar`
   ou `coletar`), uma UF por vez. Uma UF que falha não para as outras, e a falha sai no resumo.
2- a pasta baixada sobe para o S3 em bruto/<fonte>/dt=AAAA-MM-DD/, que é o arquivo bruto com a data. Arquivo maior que
   200 MB (os 21 zips da Receita) não sobe, para o bucket não crescer 7 GB por mês, e o filtrado dele sobe.
3- a carga grava no banco pelo `python -m contato.jobs.carga_fontes`, também uma UF por vez.
4- a opção dbt não baixa nada: ela abre a URL do banco em variáveis e chama o `dbt build` das tabelas derivadas.
Saída: uma linha de JSON com os comandos que rodaram, os que falharam, os arquivos enviados e as UFs que a fonte não
tem (puladas), e código 1 quando algo falhou.

O DOM da AMM é o diário dos municípios de Minas, então essa fonte só roda com MG. A Receita é filtrada no Glue, numa
passada só para as 27 UFs: o `carga_mapa.receita_nuvem` extrai os zips para o S3, roda o job do Spark e baixa o filtrado
para a pasta, antes da carga. A coleta do SAPL e a carga da Receita leem a lista de municípios do IBGE no disco, e cada
fonte roda num contêiner à parte, então essas duas baixam o IBGE de novo antes (ibge/municipios_<UF>.json, a DTB
guardada uma vez só).

O TSE pula o Distrito Federal: Brasília não tem prefeito nem vereador, e o zip nacional de candidatos de 2024 não tem o
consulta_cand_2024_DF.csv. Antes de 16/11/2026 a carga do DF parava com KeyError e a varredura do TSE saía com código 1
todo mês, mesmo com as outras 26 UFs gravadas.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from carga_mapa import armazem as arm
from carga_mapa import evento

UFS = ("AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO")
FONTES = ("ibge", "sapl", "dom_amm", "tse", "receita")
# A UF sem eleição municipal: o TSE de 2024 não tem candidato a prefeito nem a vereador no DF.
SEM_ELEICAO_MUNICIPAL = ("DF",)
TETO_ENVIO_BYTES = 200 * 1024 * 1024
PY = "python"


def ufs_puladas(fonte: str, ufs: tuple[str, ...]) -> tuple[str, ...]:
    """As UFs pedidas que a fonte não tem: no TSE, a UF sem eleição municipal."""
    return tuple(uf for uf in ufs if uf in SEM_ELEICAO_MUNICIPAL) if fonte == "tse" else ()


def comandos(fonte: str, pasta: str, hoje: date, ufs: tuple[str, ...] = UFS, mes: str | None = None,
             instancia: str = "venda") -> list[list[str]]:
    """Os comandos de download e de carga da fonte, na ordem em que rodam."""
    if fonte not in FONTES:
        raise ValueError(f"fonte desconhecida: {fonte}")
    puladas = ufs_puladas(fonte, ufs)
    ufs = tuple(uf for uf in ufs if uf not in puladas)
    if not ufs:
        return []
    mes = mes or hoje.strftime("%Y-%m")
    modulo = [PY, "-m", f"contato.fontes.{fonte}"]
    carga = [PY, "-m", "contato.jobs.carga_fontes", "--instancia", instancia, "--fonte", fonte, "--pasta-dados", pasta]
    if fonte == "dom_amm":
        if "MG" not in ufs:
            return []
        ontem = (hoje - timedelta(days=1)).isoformat()
        return [modulo + ["coletar", "--desde", ontem, "--pasta-dados", pasta],
                carga + ["--uf", "MG", "--desde", ontem]]
    lista: list[list[str]] = []
    ibge = [[PY, "-m", "contato.fontes.ibge", "baixar", "--uf", uf, "--pasta-dados", pasta] for uf in ufs]
    if fonte == "tse":  # os dois zips são nacionais, então o download roda uma vez
        lista.append(modulo + ["baixar", "--uf", ufs[0], "--pasta-dados", pasta])
    elif fonte == "receita":  # os 21 zips também são nacionais, e o filtro das 27 UFs roda no Glue numa passada só
        lista.append(modulo + ["baixar", "--uf", ufs[0], "--mes", mes, "--pasta-dados", pasta])
        lista += ibge
        lista.append([PY, "-m", "carga_mapa.receita_nuvem", "--mes", mes, "--pasta", pasta, "--ufs", ",".join(ufs)])
    elif fonte == "sapl":  # o coletar acha as câmaras pelos nomes dos municípios do IBGE
        lista += ibge
        lista += [modulo + ["coletar", "--uf", uf, "--pasta-dados", pasta] for uf in ufs]
    else:
        verbo = "coletar" if fonte == "sapl" else "baixar"
        lista += [modulo + [verbo, "--uf", uf, "--pasta-dados", pasta] for uf in ufs]
    extra = ["--mes", mes] if fonte == "receita" else []
    lista += [carga + ["--uf", uf] + extra for uf in ufs]
    return lista


def chave_do_arquivo(fonte: str, hoje: date, relativo: str) -> str:
    return f"bruto/{fonte}/dt={hoje.isoformat()}/{relativo}"


def subir_pasta(armazem, pasta: str | Path, fonte: str, hoje: date, teto_bytes: int = TETO_ENVIO_BYTES) -> dict:
    """Manda para o armazém todo arquivo da subpasta da fonte que cabe no teto. Devolve o que subiu e o que ficou."""
    raiz = Path(pasta)
    enviados: list[str] = []
    grandes: list[str] = []
    for arquivo in sorted(raiz.rglob("*")):
        if not arquivo.is_file():
            continue
        relativo = arquivo.relative_to(raiz).as_posix()
        if arquivo.stat().st_size > teto_bytes:
            grandes.append(relativo)
            continue
        armazem.gravar(chave_do_arquivo(fonte, hoje, relativo), arquivo.read_bytes())
        enviados.append(relativo)
    return {"enviados": enviados, "acima_do_teto": grandes}


def ambiente_dbt(url: str) -> dict[str, str]:
    """A URL do banco (postgresql://usuario@host:porta/base, com a senha depois do usuário) aberta nas variáveis que o dbt/profiles.yml lê."""
    partes = urlsplit(url)
    if partes.scheme not in ("postgresql", "postgres") or not partes.hostname:
        raise ValueError("a URL do banco precisa comecar com postgresql:// e ter o host")
    return {
        "DBT_HOST": partes.hostname,
        "DBT_PORT": str(partes.port or 5432),
        "DBT_USER": unquote(partes.username or ""),
        "DBT_PASSWORD": unquote(partes.password or ""),
        "DBT_DBNAME": partes.path.lstrip("/"),
    }


def rodar(fonte: str, pasta: str, armazem, hoje: date, ufs: tuple[str, ...] = UFS, mes: str | None = None,
          executar: Callable[[list[str]], int] = subprocess.call) -> dict:
    """Download, envio do bruto e carga. O envio acontece depois do último download e antes da primeira carga."""
    lista = comandos(fonte, pasta, hoje, ufs, mes)
    cargas = [c for c in lista if c[2] == "contato.jobs.carga_fontes"]
    downloads = [c for c in lista if c not in cargas]  # o download, e na Receita também o filtro no Glue
    falhas: list[str] = []

    def roda(grupo: list[list[str]]) -> None:
        for comando in grupo:
            codigo = executar(comando)
            if codigo != 0:
                falhas.append(f"{' '.join(comando[2:])}: saiu {codigo}")

    roda(downloads)
    envio = subir_pasta(armazem, pasta, fonte, hoje) if armazem is not None else {"enviados": [], "acima_do_teto": []}
    roda(cargas)
    return {"fonte": fonte, "comandos": len(lista), "falhas": falhas, "enviados": len(envio["enviados"]),
            "acima_do_teto": envio["acima_do_teto"], "puladas": list(ufs_puladas(fonte, ufs))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="varredura de uma fonte do mapa publico, Brasil inteiro")
    parser.add_argument("fonte", choices=FONTES + ("dbt",))
    parser.add_argument("--ufs", default=",".join(UFS))
    parser.add_argument("--pasta", default="/tmp/dados_fontes")
    parser.add_argument("--mes", default=None)
    args = parser.parse_args(argv)
    if args.fonte == "dbt":
        ambiente = {**os.environ, **ambiente_dbt(os.environ["CONTATO_VENDA_BANCO_URL"])}
        projeto = os.environ.get("CARGA_DBT_PASTA", "/app/dbt")
        return subprocess.call(["dbt", "build", "--project-dir", projeto, "--profiles-dir", projeto], env=ambiente)
    balde = os.environ.get("CARGA_BALDE", "")
    armazem = arm.ArmazemS3(balde) if balde else None
    ufs = tuple(uf.strip().upper() for uf in args.ufs.split(",") if uf.strip())
    resumo = rodar(args.fonte, args.pasta, armazem, evento.agora_brasilia().date(), ufs, args.mes)
    print(json.dumps({"varredura": resumo}, ensure_ascii=False), flush=True)
    return 1 if resumo["falhas"] else 0


if __name__ == "__main__":
    sys.exit(main())
