"""O filtro da Receita no Spark (carga_mapa/receita_spark.py) contra o filtro Python (contato/fontes/receita.py).

Os zips sintéticos trazem os casos que separam um leitor de CSV do outro: acento em latin-1, ; e aspas dobradas dentro de
campo, linha com o número errado de colunas, UF sem aspas, a marca de outra UF num campo que não é o da UF, fim de linha
\\r\\n, linha vazia, último registro sem \\n, a mesma empresa em dois arquivos e espaço em volta da razão social. A
extração corta os arquivos em pedaços de 2 linhas, para a ordem das linhas depender do pedaço e da posição.

O Spark local sobe com 1 GB de heap (carga_mapa/spark_local.py). Sem Java o teste pula no Mac e falha na CI.
"""
import gzip
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import fontes, receita_nuvem, receita_spark  # noqa: E402
from contato.fontes import receita  # noqa: E402

UFS_TESTE = ("DF", "MG", "RJ", "SP")


def estab(basico, *, uf='"MG"', situacao="02", cnae="8411600", fantasia="", bairro="CENTRO", email="", fim="\n"):
    campos = [basico, "0001", "01", "1", fantasia, situacao, "20200101", "00", "", "", "20000101", cnae, "", "RUA", "X", "1",
              "", bairro, "35000000", None, "0001", "34", "36981000", "", "", "", "", email, "", ""]
    texto = ";".join(uf if c is None else f'"{c}"' for c in campos)
    return texto + fim


ESTAB = {
    0: [
        estab("10000001", fantasia="SÃO JOÃO DO ORIENTE", email="prefeitura@saojoao.mg.gov.br"),
        estab("10000002", fantasia="BAR; CAFÉ"),
        estab("10000003", fantasia='ESCOLA ""X""'),
        estab("10000004", situacao="08"),
        estab("10000005", cnae="4711302"),
        estab("10000006", situacao="2"),
        estab("10000007", uf='"SP"', bairro="MG"),  # a marca ;"MG"; está no bairro
        '"1";"2";"MG";"SP";"quebrada"\n',
        estab("10000009", uf="MG"),  # UF sem aspas: o filtro Python nem lê a linha
        estab("10000010", fim="\r\n"),
        "\n",
        estab("10000012", uf='"DF"'),
    ],
    1: [estab("10000021"), estab("10000022", cnae="8412400"), estab("10000023", uf='"SP"'),
        # A seleção pelo tipo jurídico (12/12/2026): fora do CNAE alvo, quem entra é quem o passo 0 selecionou nas Empresas.
        estab("10000024", cnae="3600601"),                  # água, autarquia municipal (razão com acento)
        estab("10000025", cnae="8430200"),                  # previdência, órgão do Executivo (código com espaço em volta)
        estab("10000026", cnae="9430800"),                  # registro de consórcio, nome de associação
        estab("10000027", cnae="3600601"),                  # companhia de água: fica fora
        estab("10000028", cnae="3600601", situacao="08"),   # selecionada, mas inativa
        estab("10000029", cnae="8430200"),                  # previdência estadual: fica fora
        estab("10000030", cnae="8430200", uf='"SP"'),       # fundo de previdência de SP
        estab("10000033", cnae="9430800"),                  # associação de municípios, registro de associação privada
        estab("10000034", cnae="9430800"),                  # associação comercial: fica fora
        estab("10000035", cnae="3600601")],                 # agência reguladora com registro de consórcio: consórcio
    2: [estab("10000031", situacao="02"), estab("10000032", fim="")],  # o último registro sem \n
}
EMPRESAS = {
    5: ['"10000024";"SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE X";"1120";"05";"0,00";"05";""\n',
        '"10000025";"INSTITUTO DE PREVIDENCIA DOS SERVIDORES";" 1031 ";"05";"0,00";"05";""\n',
        '"10000026";"ASSOCIACAO DOS MUNICIPIOS DO VALE";"1210";"05";"0,00";"05";""\n',
        '"10000027";"COMPANHIA DE AGUA DE X";"1120";"05";"0,00";"05";""\n',
        '"10000028";"SAAE DE Y";"1120";"05";"0,00";"05";""\n',
        '"10000029";"INSTITUTO DE PREVIDENCIA DO ESTADO";"1112";"05";"0,00";"05";""\n',
        '"10000030";"FUNDO DE PREVIDENCIA DE Z";"1333";"05";"0,00";"05";""\n',
        '"10000033";"ASSOCIACAO DOS MUNICÍPIOS DO VALE DO RIO";"3999";"05";"0,00";"05";""\n',
        '"10000034";"ASSOCIACAO COMERCIAL DE X";"3999";"05";"0,00";"05";""\n',
        '"10000035";"AGENCIA REGULADORA INTERMUNICIPAL DO CONSORCIO DO VALE";"1210";"05";"0,00";"05";""\n',
        '"10000099";"CONSORCIO; SEM ESTABELECIMENTO";"1210";"05";"0,00";"05";""\n'],  # selecionada, sem linha ativa

    0: ['"10000001";"MUNICIPIO DE SÃO JOÃO";"1244";"05";"0,00";"05";""\n',
        '"10000002";"  CAMARA MUNICIPAL  ";" 1066 ";"05";"0,00";"05";""\n',
        '10000012;"FUNDO MUNICIPAL";"1244";"05";"0,00";"05";""\n',  # básico sem aspas
        '"99999999";"QUEBRA\nDE LINHA";"2062";"05";"0,00";"05";""\n',  # empresa que ninguém pediu, em duas linhas
        '"10000007";"MUNICIPIO DE X";"1244";"05";"0,00";"05";""\n'],
    3: ['"10000001";"MUNICIPIO DE SAO JOAO (NOVA)";"1244";"05";"0,00";"05";""\n',  # a última ocorrência vale
        '"10000021";"SECRETARIA";"1244";"05";"0,00";"05";""\n'],
}


def _zip(caminho: Path, nome_interno: str, linhas: list[str]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nome_interno, "".join(linhas).encode("latin-1"))


@pytest.fixture(scope="module")
def pasta(tmp_path_factory) -> Path:
    raiz = tmp_path_factory.mktemp("receita_spark")
    for n in receita.PARTES:
        _zip(raiz / "receita" / f"Estabelecimentos{n}.zip", "K.ESTABELE", ESTAB.get(n, []))
        _zip(raiz / "receita" / f"Empresas{n}.zip", "K.EMPRECSV", EMPRESAS.get(n, []))
    return raiz


@pytest.fixture(scope="module")
def spark():
    na_ci = bool(os.environ.get("CI"))
    try:
        from carga_mapa import spark_local
    except ImportError as erro:  # o pyspark está no requirements.txt
        pytest.fail(str(erro)) if na_ci else pytest.skip(str(erro))
    if spark_local.achar_java() is None:
        motivo = "sem Java 17 para o Spark local"
        pytest.fail(motivo) if na_ci else pytest.skip(motivo)
    sessao = spark_local.sessao(memoria="1g", nucleos=2, nome="teste_receita_spark")
    yield sessao
    sessao.stop()


@pytest.fixture(scope="module")
def as_duas_saidas(pasta, spark, tmp_path_factory):
    """O filtro Python (preparar, uma UF por vez) e o Spark (todas as UFs numa passada), cada um na sua pasta."""
    for uf in UFS_TESTE:
        receita.preparar(pasta, uf)
    entrada = tmp_path_factory.mktemp("entrada")
    receita_nuvem.extrair(pasta / "receita", entrada, linhas_por_pedaco=2)
    resultado = receita_spark.filtrar(spark, str(entrada), UFS_TESTE)
    saida = tmp_path_factory.mktemp("saida_spark")
    receita_spark.gravar(resultado, saida)
    return pasta / "receita" / "filtrado", saida, resultado


def test_as_copias_do_script_do_glue_batem_com_o_filtro_python():
    assert receita_spark.COLUNAS == receita.COLUNAS
    assert receita_spark.SITUACAO_ATIVA == receita.SITUACAO_ATIVA
    assert receita_spark.CNAE_ORGAO == receita.CNAE_ORGAO
    assert list(receita_spark.PARTES) == list(receita.PARTES)
    assert receita_spark.UFS == fontes.UFS
    import csv

    assert receita_spark.LIMITE_CAMPO == csv.field_size_limit()  # o receita.py fixa o limite quando é importado
    # A seleção pelo tipo jurídico (12/12/2026): as listas, a regra de nome e a regra do registro são cópias.
    from contato import orgao_vindo_do_contrato as regra

    assert receita_spark.NATUREZAS_MUNICIPAIS == receita.NATUREZAS_MUNICIPAIS
    assert receita_spark.NATUREZAS_CONSORCIO == receita.NATUREZAS_CONSORCIO
    assert receita_spark.NATUREZAS_ASSOCIACAO == receita.NATUREZAS_ASSOCIACAO
    assert (receita_spark.AGUA_E_ESGOTO, receita_spark.PREVIDENCIA, receita_spark.CONSORCIO,
            receita_spark.ASSOCIACAO_DE_MUNICIPIOS) == regra.TIPOS
    for nome in ("_ASSOCIACAO", "_FORA_DA_PREVIDENCIA", "_PREVIDENCIA", "_FORA_DA_AGUA", "_AGUA"):
        assert getattr(receita_spark, nome).pattern == getattr(regra, nome).pattern, nome
    for razao, natureza in [("SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO", "1120"), ("Instituto de Previdência", " 1031 "),
                            ("ASSOCIACAO DOS MUNICIPIOS", "1210"), ("ASSOCIACAO DOS MUNICIPIOS", "1120"),
                            ("ASSOCIACAO DOS MUNICIPIOS", "3999"), ("Associação Mineira de Municípios", "3999"),
                            ("ASSOCIACAO COMERCIAL", "3999"), ("AGENCIA REGULADORA DO CONSORCIO", "1210"),
                            ("CONSORCIO PUBLICO DA ASSOCIACAO DOS MUNICIPIOS", "1210"),
                            ("COMPANHIA DE AGUA", "1120"), ("CONSORCIO DE SAUDE", "1333"), ("INSTITUTO DE PREVIDENCIA", "1112"),
                            ("FUNDO DE PREVIDENCIA", "1309"), ("", "1210"), ("SAAE DE X", "2062")]:
        assert receita_spark.tipo_pelo_tipo_juridico(razao, natureza) == receita.tipo_pelo_tipo_juridico(razao, natureza), (razao, natureza)
        assert receita_spark.nome_limpo(razao) == regra.nome_limpo(razao)


def test_extracao_vira_utf8_em_pedacos_sem_perder_linha(pasta, tmp_path):
    resumo = receita_nuvem.extrair_zip(pasta / "receita" / "Estabelecimentos0.zip", tmp_path, linhas_por_pedaco=5)
    assert resumo == {"linhas": 12, "pedacos": 3}
    texto = ""
    for pedaco in sorted(tmp_path.glob("Estabelecimentos0_*.csv.gz")):
        with gzip.open(pedaco) as f:
            texto += f.read().decode("utf-8")
    assert texto == "".join(ESTAB[0])
    assert "SÃO JOÃO DO ORIENTE" in texto


def test_spark_grava_os_mesmos_bytes_que_o_filtro_python(as_duas_saidas):
    python, spark_saida, _ = as_duas_saidas
    nomes = sorted(p.name for p in python.iterdir())
    assert len(nomes) == len(UFS_TESTE) * 12  # 10 estab, empresas e resumo por UF
    for nome in nomes:
        assert (spark_saida / nome).read_bytes() == (python / nome).read_bytes(), nome


def test_o_que_cada_lado_achou(as_duas_saidas):
    _, spark_saida, resultado = as_duas_saidas
    resumo_mg = json.loads((spark_saida / "resumo_MG.json").read_text(encoding="utf-8"))
    # Arquivo 0: 12 linhas. Em MG, 9 têm a marca ;"MG"; (a da UF sem aspas não tem), a quebrada é o erro, 7 são de MG
    # (a do bairro é de SP), 6 estão ativas e 5 estão no CNAE.
    assert resumo_mg["estabelecimentos"]["0"] == {"linhas": 12, "uf": 7, "uf_ativas": 6, "alvo": 5, "linhas_com_erro": 1,
                                                  "alvo_pelo_tipo_juridico": 0}
    # Arquivo 1: 13 linhas, 11 de MG (a 23 e a 30 são de SP), 10 ativas (a 28 não), e 6 no alvo: a 21 pelo CNAE e a 24, a 25,
    # a 26, a 33 e a 35 (a agência reguladora com registro de consórcio, aprovada em 12/12/2026) pelo tipo jurídico. A 27
    # (companhia), a 29 (estadual) e a 34 (associação comercial) não foram selecionadas, e a 28 foi, mas está inativa.
    assert resumo_mg["estabelecimentos"]["1"] == {"linhas": 13, "uf": 11, "uf_ativas": 10, "alvo": 6, "linhas_com_erro": 0,
                                                  "alvo_pelo_tipo_juridico": 5}
    assert resumo_mg["estabelecimentos"]["2"]["alvo"] == 2
    resumo_sp = json.loads((spark_saida / "resumo_SP.json").read_text(encoding="utf-8"))
    assert resumo_sp["estabelecimentos"]["1"] == {"linhas": 13, "uf": 2, "uf_ativas": 2, "alvo": 2, "linhas_com_erro": 0,
                                                  "alvo_pelo_tipo_juridico": 1}
    alvo1 = (spark_saida / "estab1_MG_alvo.csv").read_text(encoding="utf-8").splitlines()
    assert [linha.split(";")[0] for linha in alvo1[1:]] == ["10000021", "10000024", "10000025", "10000026", "10000033", "10000035"]
    empresas = (spark_saida / "empresas_MG.csv").read_text(encoding="utf-8").splitlines()
    assert empresas[0] == "10000001;MUNICIPIO DE SAO JOAO (NOVA);1244"
    assert "10000002;CAMARA MUNICIPAL;1066" in empresas
    assert "10000024;SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE X;1120" in empresas
    assert "10000025;INSTITUTO DE PREVIDENCIA DOS SERVIDORES;1031" in empresas  # o código sem o espaço
    assert "10000026;ASSOCIACAO DOS MUNICIPIOS DO VALE;1210" in empresas
    assert "10000033;ASSOCIACAO DOS MUNICÍPIOS DO VALE DO RIO;3999" in empresas
    assert "10000035;AGENCIA REGULADORA INTERMUNICIPAL DO CONSORCIO DO VALE;1210" in empresas
    assert not any(linha.startswith(("10000027", "10000028", "10000029", "10000034", "10000099")) for linha in empresas)
    assert (spark_saida / "empresas_DF.csv").read_bytes() == b"10000012;FUNDO MUNICIPAL;1244\r\n"
    assert (spark_saida / "empresas_RJ.csv").read_bytes() == b""
    # 11 de antes (8 de MG, 2 de SP e 1 do DF) mais 5 de MG e 1 de SP pelo tipo jurídico. O passo 0 selecionou 7 básicos:
    # 24, 25, 26, 28, 30, 33 e 35, mais a 99, que não tem estabelecimento.
    assert resultado["diagnostico"] == {"empresas_linhas_partidas": 0, "cnpj_basicos": 17, "basicos_pelo_tipo_juridico": 8}


def test_sem_tipo_juridico_o_filtro_e_o_de_antes(pasta, spark, tmp_path_factory):
    """Com as duas listas vazias (os parâmetros --naturezas-* vazios), só o CNAE alvo entra, como até 11/12/2026."""
    entrada = tmp_path_factory.mktemp("entrada_sem_tipo")
    receita_nuvem.extrair(pasta / "receita", entrada, linhas_por_pedaco=2)
    resultado = receita_spark.filtrar(spark, str(entrada), ("MG",), municipais=(), consorcios=(), associacoes=())
    assert resultado["contagens"]["MG"][1] == {"linhas": 13, "uf": 11, "uf_ativas": 10, "alvo": 1, "linhas_com_erro": 0,
                                               "alvo_pelo_tipo_juridico": 0}
    assert resultado["diagnostico"]["basicos_pelo_tipo_juridico"] == 0


class S3Falso:
    def __init__(self) -> None:
        self.objetos: dict[str, bytes] = {}
        self.apagados: list[str] = []

    def upload_file(self, origem, balde, chave):
        self.objetos[chave] = Path(origem).read_bytes()

    def download_file(self, balde, chave, destino):
        Path(destino).write_bytes(self.objetos[chave])

    def delete_objects(self, Bucket, Delete):
        for o in Delete["Objects"]:
            self.apagados.append(o["Key"])
            self.objetos.pop(o["Key"], None)

    def get_paginator(self, nome):
        assert nome == "list_objects_v2"
        objetos = self.objetos

        class Paginador:
            def paginate(self, Bucket, Prefix):
                return [{"Contents": [{"Key": k} for k in sorted(objetos) if k.startswith(Prefix)]}]

        return Paginador()


class GlueFalso:
    def __init__(self, s3: S3Falso, estados: list[str]) -> None:
        self.s3, self.estados, self.chamadas = s3, list(estados), []

    def start_job_run(self, JobName, Arguments):
        self.chamadas.append((JobName, Arguments))
        self.s3.objetos["receita/mes=2026-11/filtrado/estab0_MG_alvo.csv"] = b"cabecalho\r\n"
        return {"JobRunId": "jr_1"}

    def get_job_run(self, JobName, RunId):
        return {"JobRun": {"JobRunState": self.estados.pop(0)}}


def _so_os_zips(pasta: Path, destino: Path) -> Path:
    """Uma pasta nova com os 20 zips, para o filtrado baixado não cair na pasta do teste de comparação."""
    (destino / "receita").mkdir()
    for n in receita.PARTES:
        for nome in (f"Estabelecimentos{n}.zip", f"Empresas{n}.zip"):
            (destino / "receita" / nome).symlink_to(pasta / "receita" / nome)
    return destino


def test_nuvem_sobe_os_pedacos_roda_o_glue_e_baixa_o_filtrado(pasta, tmp_path):
    _so_os_zips(pasta, tmp_path)
    s3 = S3Falso()
    s3.objetos["receita/mes=2026-11/utf8/estabelecimentos/Estabelecimentos0_0099.csv.gz"] = b"velho"
    glue = GlueFalso(s3, ["RUNNING", "SUCCEEDED"])
    dormidas: list[float] = []
    resumo = receita_nuvem.nuvem("2026-11", tmp_path, "balde", "carga-mapa-receita", ("MG",), s3=s3, glue=glue,
                                 dormir=dormidas.append, linhas_por_pedaco=5)
    assert resumo["estado"] == "SUCCEEDED" and resumo["baixados"] == 1 and dormidas == [60]
    assert "receita/mes=2026-11/utf8/estabelecimentos/Estabelecimentos0_0099.csv.gz" in s3.apagados
    chaves = [k for k in s3.objetos if "/utf8/" in k]
    assert "receita/mes=2026-11/utf8/estabelecimentos/Estabelecimentos0_0002.csv.gz" in chaves
    assert "receita/mes=2026-11/utf8/empresas/Empresas9_0000.csv.gz" in chaves
    assert glue.chamadas == [("carga-mapa-receita", {"--entrada": "s3://balde/receita/mes=2026-11/utf8",
                                                     "--saida": "s3://balde/receita/mes=2026-11/filtrado", "--ufs": "MG"})]
    assert (tmp_path / "receita" / "filtrado" / "estab0_MG_alvo.csv").read_bytes() == b"cabecalho\r\n"


def test_job_que_falha_nao_baixa_nada(pasta, tmp_path):
    _so_os_zips(pasta, tmp_path)
    s3 = S3Falso()
    resumo = receita_nuvem.nuvem("2026-11", tmp_path, "balde", "j", ("MG",), s3=s3, glue=GlueFalso(s3, ["FAILED"]),
                                 dormir=lambda s: None)
    assert resumo["estado"] == "FAILED" and resumo["baixados"] == 0
    assert not (tmp_path / "receita" / "filtrado").exists()


def test_entrada_de_reusa_a_amostra_do_bucket_sem_ler_zip(tmp_path):
    """Sem nenhum zip na pasta: o job lê os pedaços de outro mês que já estão no S3, e o resumo SHA sai na saída."""
    s3 = S3Falso()
    s3.objetos["receita/mes=prova/utf8/estabelecimentos/Estabelecimentos1_0000.csv.gz"] = b"x"
    s3.objetos["receita/mes=prova/utf8/empresas/Empresas1_0000.csv.gz"] = b"y"
    s3.objetos["receita/mes=2026-11/filtrado/velho.csv"] = b"velho"
    glue = GlueFalso(s3, ["SUCCEEDED"])
    resumo = receita_nuvem.nuvem("2026-11", tmp_path, "balde", "j", ("MG",), s3=s3, glue=glue, dormir=lambda s: None,
                                 entrada_de="prova")
    assert resumo["extraido"] == {"reusado": "receita/mes=prova/utf8", "pedacos": 2}
    assert glue.chamadas == [("j", {"--entrada": "s3://balde/receita/mes=prova/utf8",
                                    "--saida": "s3://balde/receita/mes=2026-11/filtrado", "--ufs": "MG"})]
    assert "receita/mes=2026-11/filtrado/velho.csv" in s3.apagados
    assert not any("/utf8/" in k for k in s3.apagados)  # a amostra de origem fica intacta
    assert resumo["baixados"] == 1 and resumo["bytes_baixados"] == len(b"cabecalho\r\n")
    destino = tmp_path / "receita" / "filtrado"
    assert resumo["sha256_filtrado"] == receita_nuvem.resumo_sha(destino, ["estab0_MG_alvo.csv"])


def test_entrada_de_vazia_nao_chama_o_glue(tmp_path):
    s3 = S3Falso()
    glue = GlueFalso(s3, ["SUCCEEDED"])
    with pytest.raises(ValueError, match="nenhum pedaço"):
        receita_nuvem.nuvem("2026-11", tmp_path, "balde", "j", ("MG",), s3=s3, glue=glue, entrada_de="nada")
    assert glue.chamadas == []


def test_resumo_sha_e_o_mesmo_da_prova_de_13_11(tmp_path):
    """O contêiner e analises/receita_glue_prova.py fazem a mesma conta, para o resumo de um se comparar com o do outro."""
    sys.path.insert(0, str(Path(receita_nuvem.__file__).resolve().parent.parent / "analises"))
    prova = pytest.importorskip("receita_glue_prova")
    (tmp_path / "a.csv").write_bytes(b"1;2\r\n")
    (tmp_path / "b.csv").write_bytes(b"")
    assert receita_nuvem.resumo_sha(tmp_path, ["a.csv", "b.csv"]) == prova.resumo_sha(tmp_path, ["a.csv", "b.csv"])


def test_script_do_glue_nao_sai_por_sys_exit_no_sucesso():
    """O Glue marca FAILED qualquer SystemExit, até o de código 0, então o fim do script só sai por sys.exit com erro."""
    fonte = Path(receita_spark.__file__).read_text(encoding="utf-8")
    final = fonte.split('if __name__ == "__main__":', 1)[1]
    assert "sys.exit(main(" not in final
    assert "if codigo:" in final


def test_zip_vazio_ou_que_nao_abre_para_antes_de_mexer_no_s3(pasta, tmp_path):
    """O caso de 16/11/2026: o Estabelecimentos6 e o 7 com 0 bytes. A extração não começa e o S3 fica como estava."""
    _so_os_zips(pasta, tmp_path)
    for nome, corpo in (("Estabelecimentos6.zip", b""), ("Estabelecimentos7.zip", b""), ("Empresas3.zip", b"<html>")):
        (tmp_path / "receita" / nome).unlink()  # o link para o zip bom sai, e no lugar fica o arquivo ruim
        (tmp_path / "receita" / nome).write_bytes(corpo)
    (tmp_path / "receita" / "Empresas9.zip").unlink()
    s3 = S3Falso()
    s3.objetos["receita/mes=2026-11/utf8/estabelecimentos/Estabelecimentos0_0000.csv.gz"] = b"da rodada anterior"
    s3.objetos["receita/mes=2026-11/filtrado/estab0_MG_alvo.csv"] = b"da rodada anterior"
    antes = dict(s3.objetos)
    glue = GlueFalso(s3, ["SUCCEEDED"])
    with pytest.raises(receita_nuvem.ZipsRuins) as erro:
        receita_nuvem.nuvem("2026-11", tmp_path, "balde", "j", ("MG",), s3=s3, glue=glue, dormir=lambda s: None)
    mensagem = str(erro.value)
    assert mensagem.startswith("4 de 20 zips da Receita")
    for trecho in ("Estabelecimentos6.zip tem 0 bytes", "Estabelecimentos7.zip tem 0 bytes",
                   "Empresas3.zip não abre como zip (6 bytes)", "Empresas9.zip não existe"):
        assert trecho in mensagem
    assert s3.objetos == antes and s3.apagados == [] and glue.chamadas == []


def test_os_20_zips_bons_passam_na_conferencia(pasta, tmp_path):
    _so_os_zips(pasta, tmp_path)
    receita_nuvem.conferir_zips(tmp_path / "receita")  # não levanta
