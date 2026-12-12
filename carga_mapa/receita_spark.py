"""O filtro da Receita em PySpark, para o AWS Glue 6.0 (Spark 4.1.1, Python 3.13, Java 17).

Faz o mesmo que `contato.fontes.receita.preparar` (os estabelecimentos ativos no CNAE alvo e a razão social deles), com
duas diferenças de forma: lê as UFs pedidas numa passada só, em vez de reler os 20 zips uma vez por UF, e lê os CSVs já
extraídos em UTF-8, porque o Spark não lê zip (quem extrai é `carga_mapa.receita_nuvem.extrair`).

Entrada: --entrada <pasta ou s3://...> com estabelecimentos/Estabelecimentos<n>_<pedaço>.csv.gz e
empresas/Empresas<n>_<pedaço>.csv.gz, com n de 0 a 9; --saida <pasta ou s3://...>; --ufs (padrão: as 27); --cnaes
(padrão: 8411600); --naturezas-municipais e --naturezas-consorcio (os tipos jurídicos da seleção de 12/12/2026, com o
padrão do filtro Python, e vazio desliga a seleção). Este arquivo é o script do job no Glue e não importa nada do
repositório, só a biblioteca padrão, o pyspark e, para gravar no S3, o boto3 que o Glue já traz.

O que acontece:
0- Seleção pelo tipo jurídico (12/12/2026): só as linhas de Empresas que trazem um dos códigos pedidos entre ; voltam ao
   driver, onde o csv do Python separa os campos e a cópia da regra de nome do filtro Python diz quem entra: o registro de
   consórcio público, e o registro municipal com nome de água e esgoto, de previdência ou de consórcio.
1- Estabelecimentos: cada linha passa pela regra do filtro Python. Ela só é lida quando tem o texto ;"UF"; de uma UF
   pedida, quem separa os campos é o mesmo csv do Python (numa UDF, para aspas e ; dentro de campo darem o mesmo
   resultado), a linha ativa entra quando está no CNAE alvo ou no passo 0, e as seis contagens do resumo saem por UF e
   por arquivo numa agregação só.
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
import unicodedata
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
ESQUEMA_ANALISE = ("struct<marcadas:array<string>,valida:boolean,uf:string,ativa:boolean,campos:array<string>,"
                   "pelo_tipo_juridico:boolean>")
TODAS = "*"  # a marca que toda linha recebe, para contar as linhas de cada arquivo na mesma agregação
I_BASICO, I_RAZAO, I_NATUREZA = 0, 1, 2  # as colunas de Empresas que a seleção lê

# A seleção pelo tipo jurídico (12/12/2026): cópias de contato/fontes/receita.py e da regra de nome de
# contato/orgao_vindo_do_contrato.py, conferidas por tests/test_receita_spark.py. O órgão que entra por aqui está fora do
# CNAE alvo (o serviço de água na atividade de captação de água, o instituto de previdência na seguridade social).
NATUREZAS_MUNICIPAIS = ("1031", "1120", "1155", "1180", "1279", "1309", "1333")
NATUREZAS_CONSORCIO = ("1210", "1228")
NATUREZAS_ASSOCIACAO = ("3999",)
AGUA_E_ESGOTO, PREVIDENCIA, CONSORCIO, ASSOCIACAO_DE_MUNICIPIOS = "saae", "rpps", "consorcio", "associacao_de_municipios"
_ASSOCIACAO = re.compile(r"associacao( publica)?( [a-z]+)? d[aeo]s? (municipios|prefeituras)")
_AGENCIA_REGULADORA = re.compile(r"agencia regulad")
# A 3999 é o registro de toda associação privada do país. Só a linha de Empresas que fala em municípios ou prefeituras
# antes do código volta ao driver (um superconjunto da regra _ASSOCIACAO, que decide depois), para não trazer milhões
# de linhas. A razão social é a coluna 2 e a natureza a coluna 3, por isso a marca vem antes do código. O (?iu) é o
# "ignora maiúsculas" do Java com Unicode, para o Í de MUNICÍPIOS casar.
_MARCA_DA_ASSOCIACAO = "(?iu)(munic[ií]pios|prefeituras).*"
_FORA_DA_PREVIDENCIA = re.compile(r"consorcio|complementar|ministerio|fundo municipal de (saude|educacao|assistencia)")
_PREVIDENCIA = re.compile(r"previd|prev\b|aposentad|\bpens(ao|oes)\b|\brpps\b|seguridade social|regime proprio")
_FORA_DA_AGUA = re.compile(
    r"fundo|agencia|regulac|secretaria|camara|companhia|empresa|consorcio|previd|sociedade|associac|fundacao")
_AGUA = re.compile(
    r"\b(saae|samae|semae|dmae|demae|daae|dae|samasa|semasa|sanear)\b"
    r"|servico autonomo (municipal )?(de )?(agua|aqua|saneamento)"
    r"|aguas? e esgo|agua,? esgoto"
    r"|servico (municipal |colatinense )?de (agua|saneamento)"
    r"|departamento (municipal )?de (agua|saneamento)"
    r"|superintendencia de agua"
    r"|autarquia (municipal )?de (agua|saneamento)"
    r"|^saneamento (basico|ambiental|de) |^aguas? de ")


def nome_limpo(nome):
    """Cópia de contato.orgao_vindo_do_contrato.nome_limpo: minúsculas, sem acento, um espaço entre as palavras."""
    base = unicodedata.normalize("NFD", (nome or "").lower())
    return " ".join("".join(letra for letra in base if unicodedata.category(letra) != "Mn").split())


def tipo_pelo_nome(nome, esfera):
    """Cópia de contato.orgao_vindo_do_contrato.tipo_pelo_nome, com a esfera municipal escrita como "M"."""
    n = nome_limpo(nome)
    if not n:
        return None
    if "consorcio" in n:
        return None if _AGENCIA_REGULADORA.search(n) else CONSORCIO
    if _ASSOCIACAO.search(n):
        return ASSOCIACAO_DE_MUNICIPIOS
    if esfera != "M":
        return None
    if _PREVIDENCIA.search(n) and not _FORA_DA_PREVIDENCIA.search(n):
        return PREVIDENCIA
    if _AGUA.search(n + " ") and not _FORA_DA_AGUA.search(n):
        return AGUA_E_ESGOTO
    return None


def tipo_pelo_tipo_juridico(razao, natureza, municipais=NATUREZAS_MUNICIPAIS, consorcios=NATUREZAS_CONSORCIO,
                            associacoes=NATUREZAS_ASSOCIACAO):
    """Cópia de contato.fontes.receita.tipo_pelo_tipo_juridico."""
    natureza = natureza.strip()
    pelo_nome = tipo_pelo_nome(razao, "M")
    if natureza in set(consorcios):
        if pelo_nome == ASSOCIACAO_DE_MUNICIPIOS:
            return ASSOCIACAO_DE_MUNICIPIOS
        return None if _AGENCIA_REGULADORA.search(nome_limpo(razao)) else CONSORCIO
    if natureza in set(associacoes):
        return ASSOCIACAO_DE_MUNICIPIOS if pelo_nome == ASSOCIACAO_DE_MUNICIPIOS else None
    if natureza in set(municipais):
        return pelo_nome
    return None


def ler_campos(linha: str) -> list[str]:
    """O leitor do filtro Python para uma linha. O \\n volta ao fim porque o leitor binário de lá deixava a linha com ele."""
    return next(csv.reader([linha + "\n"], delimiter=";", quotechar='"'), [])


def analisador(ufs: tuple[str, ...], cnaes: frozenset[str], basicos_pelo_tipo_juridico: frozenset[str] = frozenset()):
    """A função da UDF: para uma linha de Estabelecimentos, as UFs cuja marca ;"UF"; aparece nela, se ela tem as 30 colunas,
    a UF escrita nela, se está ativa, os campos quando ela é alvo (ativa, e no CNAE ou no passo 0) e se o alvo veio do
    passo 0. A UF do alvo é conferida depois."""
    marcas = tuple((uf, f';"{uf}";') for uf in ufs)
    n_colunas = len(COLUNAS)

    def analisar(linha):  # sem anotação de tipo, porque o pyspark tenta ler o tipo da UDF por ela
        csv.field_size_limit(LIMITE_CAMPO)
        marcadas = [uf for uf, marca in marcas if marca in linha]
        if not marcadas:
            return ([], None, None, None, None, None)
        campos = ler_campos(linha)
        if len(campos) != n_colunas:
            return (marcadas, False, None, False, None, None)
        ativa = campos[I_SITUACAO] in SITUACAO_ATIVA
        no_cnae = campos[I_CNAE] in cnaes
        alvo = ativa and (no_cnae or campos[I_BASICO] in basicos_pelo_tipo_juridico)
        return (marcadas, True, campos[I_UF], ativa, campos if alvo else None, alvo and not no_cnae)

    return analisar


def _padrao_de_codigos(naturezas) -> str:
    # Com ou sem aspas e com espaço em volta (a Receita já gravou " 1066 "), porque o filtro Python compara o código sem espaço.
    return ';"?\\s*(' + "|".join(re.escape(n) for n in sorted(naturezas)) + ')\\s*"?;'


def selecionar_basicos(spark, pasta: str, municipais: tuple[str, ...] = NATUREZAS_MUNICIPAIS,
                       consorcios: tuple[str, ...] = NATUREZAS_CONSORCIO,
                       associacoes: tuple[str, ...] = NATUREZAS_ASSOCIACAO) -> list[str]:
    """O passo 0: os CNPJ básicos de Empresas que entram pelo tipo jurídico, em ordem. Só a linha que traz um dos códigos
    entre ; (com ou sem aspas) volta ao driver (e, no registro de associação privada, só a que também fala em municípios ou
    prefeituras), e lá o csv do Python separa os campos e a regra decide. Um básico selecionado em qualquer parte entra,
    como o dict.update do filtro Python."""
    from pyspark.sql import functions as F

    naturezas = sorted(set(municipais) | set(consorcios) | set(associacoes))
    if not naturezas:
        return []
    linhas = ler_linhas(spark, pasta, "Empresas")
    publicas = set(municipais) | set(consorcios)
    condicao = None
    if publicas:
        condicao = F.col("value").rlike(_padrao_de_codigos(publicas))
    if associacoes:
        da_associacao = F.col("value").rlike(_MARCA_DA_ASSOCIACAO + _padrao_de_codigos(associacoes))
        condicao = da_associacao if condicao is None else (condicao | da_associacao)
    candidatas = linhas.filter(condicao).select("value").collect()
    conjunto = set(naturezas)
    csv.field_size_limit(LIMITE_CAMPO)
    achados: set[str] = set()
    for linha in candidatas:
        try:
            campos = ler_campos(linha["value"])
        except csv.Error:
            continue
        if len(campos) >= 3 and campos[I_NATUREZA].strip() in conjunto:
            if tipo_pelo_tipo_juridico(campos[I_RAZAO].strip(), campos[I_NATUREZA].strip(), municipais, consorcios, associacoes):
                achados.add(campos[I_BASICO])
    return sorted(achados)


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


def filtrar(spark, entrada: str, ufs: tuple[str, ...] = UFS, cnaes: tuple[str, ...] = (CNAE_ORGAO,),
            municipais: tuple[str, ...] = NATUREZAS_MUNICIPAIS, consorcios: tuple[str, ...] = NATUREZAS_CONSORCIO,
            associacoes: tuple[str, ...] = NATUREZAS_ASSOCIACAO) -> dict:
    """Os passos 0, 1 e 2. Devolve, por UF, as contagens e as linhas alvo de cada arquivo, e as razões sociais achadas."""
    from pyspark.sql import functions as F

    if __name__ != "__main__":
        # Fora do Glue (no teste e na prova) a UDF vai por valor, e o processo Python do Spark não precisa achar o módulo.
        from pyspark import cloudpickle

        cloudpickle.register_pickle_by_value(sys.modules[__name__])
    spark.conf.set("spark.sql.execution.pythonUDF.arrow.enabled", "false")
    entrada = entrada.rstrip("/")
    ufs = tuple(ufs)
    pelo_tipo = selecionar_basicos(spark, f"{entrada}/empresas", tuple(municipais), tuple(consorcios), tuple(associacoes))
    analisar = F.udf(analisador(ufs, frozenset(cnaes), frozenset(pelo_tipo)), ESQUEMA_ANALISE).asNondeterministic()

    linhas = ler_linhas(spark, f"{entrada}/estabelecimentos", "Estabelecimentos")
    analisadas = linhas.select("parte", "pedaco", "pos", analisar("value").alias("a"))
    por_uf = analisadas.select(
        "parte", "pedaco", "pos",
        F.explode(F.concat(F.array(F.lit(TODAS)), F.col("a.marcadas"))).alias("m"),
        F.col("a.valida").alias("valida"), F.col("a.uf").alias("uf"), F.col("a.ativa").alias("ativa"),
        F.col("a.campos").alias("campos"), F.col("a.pelo_tipo_juridico").alias("pelo_tipo_juridico"),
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
        soma(alvo & F.col("pelo_tipo_juridico")).alias("alvo_pelo_tipo_juridico"),
        F.collect_list(F.when(alvo, F.struct("pedaco", "pos", "campos"))).alias("linhas_alvo"),
    ).collect()

    total_por_parte = {n: 0 for n in PARTES}
    contagens = {uf: {n: {"linhas": 0, "uf": 0, "uf_ativas": 0, "alvo": 0, "linhas_com_erro": 0, "alvo_pelo_tipo_juridico": 0}
                      for n in PARTES} for uf in ufs}
    alvos = {uf: {n: [] for n in PARTES} for uf in ufs}
    for g in grupos:
        if g["m"] == TODAS:
            total_por_parte[g["parte"]] = g["linhas"]
            continue
        c = contagens[g["m"]][g["parte"]]
        c.update(uf=g["uf"], uf_ativas=g["uf_ativas"], alvo=g["alvo"], linhas_com_erro=g["linhas_com_erro"],
                 alvo_pelo_tipo_juridico=g["alvo_pelo_tipo_juridico"])
        ordenadas = sorted(g["linhas_alvo"], key=lambda r: (r["pedaco"], r["pos"]))
        alvos[g["m"]][g["parte"]] = [list(r["campos"]) for r in ordenadas]
    for uf in ufs:
        for n in PARTES:
            contagens[uf][n]["linhas"] = total_por_parte[n]

    basicos = sorted({campos[0] for por_parte in alvos.values() for lista in por_parte.values() for campos in lista})
    empresas, partidas = ler_empresas(spark, f"{entrada}/empresas", basicos)
    return {"ufs": ufs, "contagens": contagens, "alvos": alvos, "empresas": empresas,
            "diagnostico": {"empresas_linhas_partidas": partidas, "cnpj_basicos": len(basicos),
                            "basicos_pelo_tipo_juridico": len(pelo_tipo)}}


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
    parser.add_argument("--naturezas-municipais", default=",".join(NATUREZAS_MUNICIPAIS),
                        help="tipos jurídicos municipais da seleção pelo registro da Receita (vazio desliga)")
    parser.add_argument("--naturezas-consorcio", default=",".join(NATUREZAS_CONSORCIO),
                        help="tipos jurídicos de consórcio público da seleção (vazio desliga)")
    parser.add_argument("--naturezas-associacao", default=",".join(NATUREZAS_ASSOCIACAO),
                        help="tipos jurídicos de associação privada da seleção, só com nome de associação de municípios (vazio desliga)")
    args, _ = parser.parse_known_args(argv)  # o Glue manda também --JOB_NAME, --JOB_RUN_ID e outros
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.appName("receita_filtro").getOrCreate()
    ufs = tuple(u.strip().upper() for u in args.ufs.split(",") if u.strip())
    cnaes = tuple(c.strip() for c in args.cnaes.split(",") if c.strip())
    municipais = tuple(n.strip() for n in args.naturezas_municipais.split(",") if n.strip())
    consorcios = tuple(n.strip() for n in args.naturezas_consorcio.split(",") if n.strip())
    associacoes = tuple(n.strip() for n in args.naturezas_associacao.split(",") if n.strip())
    resultado = filtrar(spark, args.entrada, ufs, cnaes, municipais, consorcios, associacoes)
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
