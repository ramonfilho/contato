"""A varredura das fontes no contêiner do Fargate: o laço das 27 UFs em volta dos comandos que o pacote contato já tem.

    python -m carga_mapa.fontes sapl|dom_amm|tse|receita|dbt [--ufs MG,SP] [--pasta /dados] [--mes 2026-11]

Entrada: o nome da fonte, a lista de UFs (o padrão são as 27, porque o Ramon escreveu em 13/11/2026 "5.1- é Brasil.",
e no TSE também o BR),
a pasta de trabalho no disco do contêiner e as variáveis CARGA_BALDE (o bucket) e CONTATO_VENDA_BANCO_URL (o banco).
O que acontece:
1- a fonte é baixada pelos comandos que já existem no repositório contato (`python -m contato.fontes.<fonte> baixar`
   ou `coletar`), uma UF por vez. Uma UF que falha não para as outras, e a falha sai no resumo.
2- a pasta baixada sobe para o S3 em bruto/<fonte>/dt=AAAA-MM-DD/, que é o arquivo bruto com a data. Arquivo maior que
   200 MB (os 21 zips da Receita) não sobe, para o bucket não crescer 7 GB por mês, e o filtrado dele sobe.
3- a carga grava no banco pelo `python -m contato.jobs.carga_fontes`, também uma UF por vez. Na Receita, depois da
   carga das 27 UFs, o `python -m contato.jobs.carga_cidades_dos_consorcios` grava as cidades de cada consórcio pelos
   contratos do Portal Nacional já na tabela publicacao, porque o par só entra quando o consórcio está em orgao, e é a
   carga da Receita que o põe lá.
4- a opção dbt não baixa nada: ela abre a URL do banco em variáveis e chama o `dbt build` das tabelas derivadas.
Saída: uma linha de JSON com os comandos que rodaram, os que falharam e os arquivos enviados, e código 1 quando algo
falhou. A varredura inteira da Receita e a do TSE, sem --ufs e sem --mes, deixam também uma linha cada uma no registro de
rodada (NO_REGISTRO), certa só quando nenhum comando falhou.

O DOM da AMM é o diário dos municípios de Minas, então essa fonte só roda com MG. A Receita é filtrada no Glue, numa
passada só para as 27 UFs: o `carga_mapa.receita_nuvem` extrai os zips para o S3, roda o job do Spark e baixa o filtrado
para a pasta, antes da carga.

Nenhuma fonte baixa o IBGE nem o Siconfi desde 14/12/2026, quando o download foi apagado. A tabela municipio do banco
continua valendo: o coletar do SAPL lê nela os nomes dos municípios, e a carga da Receita lê o CNPJ de cada prefeitura
na tabela orgao, que já tem as 5.570.

O TSE lê duas eleições, a municipal de 2024 e a geral de 2022, e roda nas 27 UFs e no BR (UFS_TSE). O Distrito
Federal não tem eleição municipal, e o contato.fontes.tse lê nele só a geral (governador, senador e deputado distrital).
Nas versões 0.5.1 e 0.5.2, que liam só a municipal, a varredura pulava o DF, porque a carga dele parava com KeyError no
consulta_cand_2024_DF.csv, que não existe. O BR é a unidade do presidente e do vice-presidente de 2022, que a venda
guarda desde a v0.5.4.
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
from typing import Any
from urllib.parse import unquote, urlsplit

from carga_mapa import armazem as arm
from carga_mapa import evento, rodada

UFS = ("AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO")
# A unidade eleitoral do presidente e do vice-presidente, a mesma de contato.fontes.tse.UE_NACIONAL. Fica escrita aqui
# porque este arquivo entra também na imagem do laço, que não tem o pacote contato.
UE_NACIONAL = "BR"
UFS_TSE = UFS + (UE_NACIONAL,)
FONTES = ("sapl", "dom_amm", "tse", "receita")
# O nome no registro de rodada da varredura que o fluxo mensal sobe sem esperar o fim. A AWS não diz se ela acabou bem, e cada comando dela só
# conta da parte dele: em 24/12/2026 a conferência dos programas agendados dava a carga como certa com 29 dos 30 comandos da Receita em falha,
# porque o último, o das cidades dos consórcios, só lê o banco. As outras fontes rodam no fluxo diário, que espera cada tarefa.
NO_REGISTRO = {"receita": "varredura_receita", "tse": "varredura_tse"}
TETO_ENVIO_BYTES = 200 * 1024 * 1024
PY = "python"


class VarreduraFalhou(RuntimeError):
    """Algum comando da varredura terminou com erro. A mensagem diz quais."""


def ufs_padrao(fonte: str) -> tuple[str, ...]:
    """As UFs da fonte quando o comando não passa --ufs: as 27, e no TSE também o BR do presidente e do vice."""
    return UFS_TSE if fonte == "tse" else UFS


def comandos(fonte: str, pasta: str, hoje: date, ufs: tuple[str, ...] | None = None, mes: str | None = None,
             instancia: str = "venda") -> list[list[str]]:
    """Os comandos de download e de carga da fonte, na ordem em que rodam. Sem ufs, valem as de ufs_padrao."""
    if fonte not in FONTES:
        raise ValueError(f"fonte desconhecida: {fonte}")
    if ufs is None:
        ufs = ufs_padrao(fonte)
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
    if fonte == "tse":  # os quatro zips (2024 e 2022) são nacionais, então o download roda uma vez
        lista.append(modulo + ["baixar", "--uf", ufs[0], "--pasta-dados", pasta])
    elif fonte == "receita":  # os 21 zips também são nacionais, e o filtro das 27 UFs roda no Glue numa passada só
        lista.append(modulo + ["baixar", "--uf", ufs[0], "--mes", mes, "--pasta-dados", pasta])
        lista.append([PY, "-m", "carga_mapa.receita_nuvem", "--mes", mes, "--pasta", pasta, "--ufs", ",".join(ufs)])
    else:  # o sapl: o coletar acha as câmaras pelos nomes dos municípios, lidos na tabela municipio do banco
        lista += [modulo + ["coletar", "--uf", uf, "--pasta-dados", pasta] for uf in ufs]
    extra = ["--mes", mes] if fonte == "receita" else []
    lista += [carga + ["--uf", uf] + extra for uf in ufs]
    if fonte == "receita":  # as cidades de cada consórcio pelo Portal, depois que a Receita pôs os consórcios em orgao
        lista.append([PY, "-m", "contato.jobs.carga_cidades_dos_consorcios", "--instancia", instancia])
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


def rodar(fonte: str, pasta: str, armazem, hoje: date, ufs: tuple[str, ...] | None = None, mes: str | None = None,
          executar: Callable[[list[str]], int] = subprocess.call) -> dict:
    """Download, envio do bruto e carga. O envio acontece depois do último download e antes da primeira carga."""
    lista = comandos(fonte, pasta, hoje, ufs, mes)
    cargas = [c for c in lista if c[2].startswith("contato.jobs.")]  # a carga, e na Receita o job que vem depois dela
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
    return {"fonte": fonte, "comandos": len(lista), "falhas": falhas,
            "enviados": len(envio["enviados"]), "acima_do_teto": envio["acima_do_teto"]}


def _registro_de_rodada() -> Callable[[dict], Any] | None:
    from contato import nova_tentativa  # só na imagem das fontes: a do laço leva este arquivo sem o pacote contato

    return nova_tentativa.registro_pela_conexao()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="varredura de uma fonte do mapa publico, Brasil inteiro")
    parser.add_argument("fonte", choices=FONTES + ("dbt",))
    parser.add_argument("--ufs", default=None,
                        help="as UFs separadas por virgula (o padrao sao as 27, e no TSE tambem o BR)")
    parser.add_argument("--pasta", default="/tmp/dados_fontes")
    parser.add_argument("--mes", default=None)
    args = parser.parse_args(argv)
    if args.fonte == "dbt":
        ambiente = {**os.environ, **ambiente_dbt(os.environ["CONTATO_VENDA_BANCO_URL"])}
        projeto = os.environ.get("CARGA_DBT_PASTA", "/app/dbt")
        return subprocess.call(["dbt", "build", "--project-dir", projeto, "--profiles-dir", projeto], env=ambiente)
    balde = os.environ.get("CARGA_BALDE", "")
    armazem = arm.ArmazemS3(balde) if balde else None
    if args.ufs is None:
        ufs = ufs_padrao(args.fonte)
    else:
        ufs = tuple(uf.strip().upper() for uf in args.ufs.split(",") if uf.strip())

    def varrer() -> dict:
        resumo = rodar(args.fonte, args.pasta, armazem, evento.agora_brasilia().date(), ufs, args.mes)
        print(json.dumps({"varredura": resumo}, ensure_ascii=False), flush=True)
        if resumo["falhas"]:
            raise VarreduraFalhou(". ".join(resumo["falhas"]))
        return resumo

    inteira = args.ufs is None and args.mes is None   # a de algumas UFs ou de outro mês não prova a carga do mês, e não deixa linha
    try:
        if inteira and args.fonte in NO_REGISTRO:
            rodada.rodar(NO_REGISTRO[args.fonte], varrer, lambda resumo: (None, None), _registro_de_rodada)
        else:
            varrer()
    except VarreduraFalhou:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
