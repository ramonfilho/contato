"""O filtro da Receita em PySpark, para o AWS Glue 6.0 (Spark 4.1.1, Python 3.13, Java 17).

Faz o mesmo que `contato.fontes.receita.preparar` (os estabelecimentos ativos no CNAE alvo e a razão social deles), com
duas diferenças de forma: lê as UFs pedidas numa passada só, em vez de reler os 20 zips uma vez por UF, e lê os CSVs já
extraídos em UTF-8, porque o Spark não lê zip (quem extrai é `carga_mapa.receita_nuvem.extrair`).

Entrada: --entrada <pasta ou s3://...> com estabelecimentos/Estabelecimentos<n>_<pedaço>.csv.gz e
empresas/Empresas<n>_<pedaço>.csv.gz, com n de 0 a 9; --saida <pasta ou s3://...>; --ufs (padrão: as 27); --cnaes
(padrão: 8411600). Este arquivo é o script do job no Glue e não importa nada do repositório, só a biblioteca padrão, o
pyspark e, para gravar no S3, o boto3 que o Glue já traz.

O que acontece:
1- Estabelecimentos: cada linha passa pela regra do filtro Python. Ela só é lida quando tem o texto ;"UF"; de uma UF
   pedida, quem separa os campos é o mesmo csv do Python (numa UDF, para aspas e ; dentro de campo darem o mesmo
   resultado), e as cinco contagens do resumo saem por UF e por arquivo numa agregação só.
2- Empresas: só as linhas que começam por um CNPJ básico que sobrou no passo 1 voltam ao driver, onde o csv do Python
   separa os campos e vale a última ocorrência (arquivo de número maior, e dentro dele a última linha), como o
   dict.update do filtro Python.
3- O resultado é pequeno (uns 30 mil estabelecimentos no Brasil inteiro), então ele é gravado pelo driver com o mesmo
   csv.writer e o mesmo json.dumps do filtro Python.

Saída: por UF, os arquivos que `contato.jobs.carga_fontes` lê, byte a byte iguais aos do filtro Python:
estab<n>_<UF>_alvo.csv, empresas_<UF>.csv e resumo_<UF>.json. Ao lado deles, diagnostico_spark.json conta as linhas de
Empresas partidas por quebra de linha dentro das aspas, o único caso em que o Spark (que lê linha a linha) e o filtro
Python (que lê o arquivo inteiro com o csv) podem divergir.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import tempfile
from pathlib import Path

UFS = ("AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO")
PARTES = range(10)
CNAE_ORGAO = "8411600"
# As colunas, a situação ativa e o limite de campo são cópias de contato/fontes/receita.py, porque o script roda no
# Glue sem o pacote contato. O teste tests/test_receita_spark.py confere que as cópias não se separaram do original.
COLUNAS = [
    "cnpj_basico", "ordem", "dv", "matriz", "fantasia", "situacao", "data_sit", "motivo", "cidade_ext", "pais",
    "data_inicio", "cnae_principal", "cnae_sec", "tipo_logr", "logr", "numero", "compl", "bairro", "cep", "uf",
    "municipio", "ddd1", "tel1", "ddd2", "tel2", "ddd_fax", "fax", "email", "sit_esp", "data_sit_esp",
]
SITUACAO_ATIVA = ("02", "2")
LIMITE_CAMPO = 10**7
I_SITUACAO, I_CNAE, I_UF = 5, 11, 19
# Estabelecimentos3_0007.csv.gz: arquivo 3 da Receita, pedaço 7 da extração.
PADRAO_ARQUIVO = r"^(?:Estabelecimentos|Empresas)(\d)_(\d+)\.csv(?:\.gz)?$"
ESQUEMA_ANALISE = "struct<marcadas:array<string>,valida:boolean,uf:string,ativa:boolean,campos:array<string>>"
TODAS = "*"  # a marca que toda linha recebe, para contar as linhas de cada arquivo na mesma agregação


def ler_campos(linha: str) -> list[str]:
    """O leitor do filtro Python para uma linha. O \\n volta ao fim porque o leitor binário de lá deixava a linha com ele."""
    return next(csv.reader([linha + "\n"], delimiter=";", quotechar='"'), [])


def analisador(ufs: tuple[str, ...], cnaes: frozenset[str]):
    """A função da UDF: para uma linha de Estabelecimentos, as UFs cuja marca ;"UF"; aparece nela, se ela tem as 30 colunas,
    a UF escrita nela, se está ativa, e os campos quando ela é alvo (ativa e no CNAE). A UF do alvo é conferida depois."""
    marcas = tuple((uf, f';"{uf}";') for uf in ufs)
    n_colunas = len(COLUNAS)

    def analisar(linha):  # sem anotação de tipo, porque o pyspark tenta ler o tipo da UDF por ela
        csv.field_size_limit(LIMITE_CAMPO)
        marcadas = [uf for uf, marca in marcas if marca in linha]
        if not marcadas:
            return ([], None, None, None, None)
        campos = ler_campos(linha)
        if len(campos) != n_colunas:
            return (marcadas, False, None, False, None)
        ativa = campos[I_SITUACAO] in SITUACAO_ATIVA
        alvo = ativa and campos[I_CNAE] in cnaes
        return (marcadas, True, campos[I_UF], ativa, campos if alvo else None)

    return analisar


def _arquivos(df, tipo: str) -> None:
    """Confere que a pasta tem os dez arquivos da Receita (de 0 a 9), cada um em um ou mais pedaços."""
    nomes = [p.rstrip("/").rsplit("/", 1)[-1] for p in df.inputFiles()]
    partes = set()
    for nome in nomes:
        achado = re.match(PADRAO_ARQUIVO, nome)
        if not achado or not nome.startswith(tipo):
            raise ValueError(f"arquivo fora do padrao em {tipo}: {nome}")
        partes.add(int(achado.group(1)))
    if partes != set(PARTES):
        raise ValueError(f"{tipo}: faltam os arquivos {sorted(set(PARTES) - partes)}")


def ler_linhas(spark, pasta: str, tipo: str):
    """As linhas de uma pasta, separadas só no \\n (como o leitor binário do filtro Python), com o arquivo, o pedaço e a
    posição. A posição sai antes de qualquer embaralhamento, então dentro de um pedaço ela segue a ordem do arquivo."""
    from pyspark.sql import functions as F

    df = spark.read.option("lineSep", "\n").text(pasta)
    _arquivos(df, tipo)
    nome = F.col("_metadata.file_name")
    return df.select(
        F.col("value"),
        F.regexp_extract(nome, PADRAO_ARQUIVO, 1).cast("int").alias("parte"),
        F.regexp_extract(nome, PADRAO_ARQUIVO, 2).cast("int").alias("pedaco"),
        F.monotonically_increasing_id().alias("pos"),
    )


def filtrar(spark, entrada: str, ufs: tuple[str, ...] = UFS, cnaes: tuple[str, ...] = (CNAE_ORGAO,)) -> dict:
    """Os passos 1 e 2. Devolve, por UF, as contagens e as linhas alvo de cada arquivo, e as razões sociais achadas."""
    from pyspark.sql import functions as F

    if __name__ != "__main__":
        # Fora do Glue (no teste e na prova) a UDF vai por valor, e o processo Python do Spark não precisa achar o módulo.
        from pyspark import cloudpickle

        cloudpickle.register_pickle_by_value(sys.modules[__name__])
    spark.conf.set("spark.sql.execution.pythonUDF.arrow.enabled", "false")
    entrada = entrada.rstrip("/")
    ufs = tuple(ufs)
    analisar = F.udf(analisador(ufs, frozenset(cnaes)), ESQUEMA_ANALISE).asNondeterministic()

    linhas = ler_linhas(spark, f"{entrada}/estabelecimentos", "Estabelecimentos")
    analisadas = linhas.select("parte", "pedaco", "pos", analisar("value").alias("a"))
    por_uf = analisadas.select(
        "parte", "pedaco", "pos",
        F.explode(F.concat(F.array(F.lit(TODAS)), F.col("a.marcadas"))).alias("m"),
        F.col("a.valida").alias("valida"), F.col("a.uf").alias("uf"), F.col("a.ativa").alias("ativa"),
        F.col("a.campos").alias("campos"),
    )
    na_uf = F.col("valida") & (F.col("uf") == F.col("m"))
    alvo = na_uf & F.col("ativa") & F.col("campos").isNotNull()

    def soma(condicao):
        return F.sum(F.when(condicao, 1).otherwise(0))

    grupos = por_uf.groupBy("m", "parte").agg(
        F.count(F.lit(1)).alias("linhas"),
        soma(na_uf).alias("uf"),
        soma(na_uf & F.col("ativa")).alias("uf_ativas"),
        soma(alvo).alias("alvo"),
        soma(~F.col("valida")).alias("linhas_com_erro"),
        F.collect_list(F.when(alvo, F.struct("pedaco", "pos", "campos"))).alias("linhas_alvo"),
    ).collect()

    total_por_parte = {n: 0 for n in PARTES}
    contagens = {uf: {n: {"linhas": 0, "uf": 0, "uf_ativas": 0, "alvo": 0, "linhas_com_erro": 0} for n in PARTES} for uf in ufs}
    alvos = {uf: {n: [] for n in PARTES} for uf in ufs}
    for g in grupos:
        if g["m"] == TODAS:
            total_por_parte[g["parte"]] = g["linhas"]
            continue
        c = contagens[g["m"]][g["parte"]]
        c.update(uf=g["uf"], uf_ativas=g["uf_ativas"], alvo=g["alvo"], linhas_com_erro=g["linhas_com_erro"])
        ordenadas = sorted(g["linhas_alvo"], key=lambda r: (r["pedaco"], r["pos"]))
        alvos[g["m"]][g["parte"]] = [list(r["campos"]) for r in ordenadas]
    for uf in ufs:
        for n in PARTES:
            contagens[uf][n]["linhas"] = total_por_parte[n]

    basicos = sorted({campos[0] for por_parte in alvos.values() for lista in por_parte.values() for campos in lista})
    empresas, partidas = ler_empresas(spark, f"{entrada}/empresas", basicos)
    return {"ufs": ufs, "contagens": contagens, "alvos": alvos, "empresas": empresas,
            "diagnostico": {"empresas_linhas_partidas": partidas, "cnpj_basicos": len(basicos)}}


def ler_empresas(spark, pasta: str, basicos: list[str]) -> tuple[dict[str, tuple[str, str]], int]:
    """{cnpj_basico: (razao_social, natureza_juridica)} dos básicos pedidos, com a última ocorrência valendo."""
    from pyspark.sql import functions as F

    linhas = ler_linhas(spark, pasta, "Empresas")
    if not basicos:
        return {}, 0
    pedidos = spark.createDataFrame([(b,) for b in basicos], "basico string")
    chave = F.regexp_extract("value", r'^"?([^";]*)', 1)
    candidatas = (linhas.withColumn("chave", chave)
                  .join(F.broadcast(pedidos), F.col("chave") == F.col("basico"), "left_semi")
                  .select("parte", "pedaco", "pos", "value")
                  .collect())
    conjunto = set(basicos)
    achados: dict[str, tuple[str, str]] = {}
    partidas = 0
    csv.field_size_limit(LIMITE_CAMPO)
    for linha in sorted(candidatas, key=lambda r: (r["parte"], r["pedaco"], r["pos"])):
        try:
            campos = ler_campos(linha["value"])
        except csv.Error:
            partidas += 1
            continue
        if len(campos) < 3 or campos[-1].endswith(("\n", "\r")):
            partidas += 1
        if len(campos) >= 3 and campos[0] in conjunto:
            achados[campos[0]] = (campos[1].strip(), campos[2].strip())
    return achados, partidas


def gravar(resultado: dict, pasta: Path) -> list[Path]:
    """Grava os arquivos de cada UF como o filtro Python grava, com o mesmo csv.writer e o mesmo json.dumps."""
    pasta.mkdir(parents=True, exist_ok=True)
    gravados: list[Path] = []
    for uf in resultado["ufs"]:
        basicos_uf = set()
        resumo: dict = {"estabelecimentos": {}}
        for n in PARTES:
            arquivo = pasta / f"estab{n}_{uf}_alvo.csv"
            linhas = resultado["alvos"][uf][n]
            with open(arquivo, "w", newline="", encoding="utf-8") as fo:
                escritor = csv.writer(fo, delimiter=";")
                escritor.writerow(COLUNAS)
                escritor.writerows(linhas)
            basicos_uf.update(campos[0] for campos in linhas)
            resumo["estabelecimentos"][n] = dict(resultado["contagens"][uf][n])
            gravados.append(arquivo)
        empresas = {b: resultado["empresas"][b] for b in basicos_uf if b in resultado["empresas"]}
        arquivo = pasta / f"empresas_{uf}.csv"
        with open(arquivo, "w", newline="", encoding="utf-8") as fo:
            csv.writer(fo, delimiter=";").writerows((b, r, nat) for b, (r, nat) in sorted(empresas.items()))
        gravados.append(arquivo)
        resumo["cnpj_basicos"] = len(basicos_uf)
        arquivo = pasta / f"resumo_{uf}.json"
        arquivo.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
        gravados.append(arquivo)
    arquivo = pasta / "diagnostico_spark.json"
    arquivo.write_text(json.dumps(resultado["diagnostico"], ensure_ascii=False, indent=1), encoding="utf-8")
    gravados.append(arquivo)
    return gravados


def gravar_destino(resultado: dict, saida: str) -> int:
    """Grava numa pasta local, ou numa pasta temporária do driver e depois no S3 quando a saída é s3://balde/prefixo."""
    if not saida.startswith("s3://"):
        return len(gravar(resultado, Path(saida)))
    import boto3

    balde, _, prefixo = saida[len("s3://"):].partition("/")
    s3 = boto3.client("s3")
    with tempfile.TemporaryDirectory() as tmp:
        arquivos = gravar(resultado, Path(tmp))
        for arquivo in arquivos:
            s3.upload_file(str(arquivo), balde, f"{prefixo.rstrip('/')}/{arquivo.name}")
    return len(arquivos)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="filtro da Receita no Spark (job do Glue)")
    parser.add_argument("--entrada", required=True)
    parser.add_argument("--saida", required=True)
    parser.add_argument("--ufs", default=",".join(UFS))
    parser.add_argument("--cnaes", default=CNAE_ORGAO)
    args, _ = parser.parse_known_args(argv)  # o Glue manda também --JOB_NAME, --JOB_RUN_ID e outros
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.appName("receita_filtro").getOrCreate()
    ufs = tuple(u.strip().upper() for u in args.ufs.split(",") if u.strip())
    cnaes = tuple(c.strip() for c in args.cnaes.split(",") if c.strip())
    resultado = filtrar(spark, args.entrada, ufs, cnaes)
    gravados = gravar_destino(resultado, args.saida)
    alvo = sum(len(lista) for por_parte in resultado["alvos"].values() for lista in por_parte.values())
    print(json.dumps({"receita_spark": {"ufs": len(ufs), "alvo": alvo, "empresas": len(resultado["empresas"]),
                                        "arquivos": gravados, **resultado["diagnostico"]}}), flush=True)
    return 0


if __name__ == "__main__":
    # O Glue marca a execução como FAILED com qualquer SystemExit, até o de código 0: na primeira execução na AWS
    # (13/11/2026) o filtrado das 27 UFs chegou inteiro ao S3 e o estado saiu FAILED com "SystemExit: 0". Por isso o
    # script só chama sys.exit quando o código não é zero.
    codigo = main(sys.argv[1:])
    if codigo:
        sys.exit(codigo)
