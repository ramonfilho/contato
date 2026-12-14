"""Os contratos do arquivo do Tribunal de Contas de Minas, na nuvem (migração 0019, 12/12/2026).

Entrada: a pasta de um download do Tribunal (contato/jobs/tce_download.py), no Mac (~/sistemas/venda/tce_mg/dt=AAAA-MM-DD/)
ou no S3 (s3://carga-mapa-<conta>/bruto/tce_mg/dt=AAAA-MM-DD/), com o manifesto.json e os pacotes
SICOM.<ano>.todos_municipios.contrato.zip e SICOM.<ano>.todos_municipios.orgao.zip. Cada pacote é um zip do estado
com um zip por cidade (853), e dentro dele os CSVs do SICOM, separados por ponto e vírgula, em UTF-8, com as datas
em AAAAMMDD. O CSV é lido sem tratar aspas (csv.QUOTE_NONE): a aspa dupla aparece dentro do objeto de alguns
contratos, e a leitura com aspas emendava linhas (35 das 24.830 linhas de 2026 da amostra de 11/12/2026 sumiam).
O que acontece:
1- ler_orgaos lê, do pacote de órgãos, o nome e o tipo de cada órgão (orgao.csv). O arquivo orgaoResp.csv, que traz
   pessoas, nunca é aberto.
2- ler_contratos percorre o pacote de contratos cidade a cidade e monta, de cada contrato, a linha com os campos de
   CAMPOS: o contrato (contratos.csv), a rescisão
   (resContrato.csv) e o fornecedor (contContrato.csv, só quando o documento dele é um CNPJ). O signatário e o
   representante ficam de fora. O tipo do órgão vira prefeitura, camara ou outro, e o CNPJ do órgão é preenchido no
   banco, pela tabela orgao (cidade e tipo), na hora de gravar.
3- a carga manda as linhas em lotes de LOTE à operação contratos_do_tribunal.gravar da Lambda banco
   (contato/lambdas/banco.py), cada lote numa transação, dentro do limite de 15 segundos por chamada. Carregar o mesmo
   arquivo de novo atualiza as linhas (a chave é o número sequencial do contrato no Tribunal) e não repete nenhuma. No
   fim de cada cidade a carga manda a cidade fechada, e o banco grava a linha dela em
   progresso_da_leitura_por_data_e_fonte (fonte tce_mg, lista contrato/<ano>, pedaço = o IBGE da cidade).
3.1- montar_aditivos monta, de cada linha do termoContrato.csv, o aditivo com os campos de CAMPOS_DO_ADITIVO. A carga
   manda os aditivos da cidade, antes dos contratos dela, à operação aditivos_do_tribunal.gravar, que grava na tabela
   aditivo_de_contrato_do_tribunal_de_contas_de_minas (migração 0023, 14/12/2026). O aditivo entra com ou sem o
   contrato dele na base, e com ou sem data nova de fim. Na mesma transação o banco refaz as duas colunas do contrato
   que dependem dos aditivos (fim_da_vigencia_pelos_aditivos e quantidade_de_aditivos), olhando os aditivos de todos
   os anos, e a gravação dos contratos faz a mesma conta para os contratos que chegaram. A regra de qual data vale
   mora só em DATA_QUE_VALE_ENTRE_OS_ADITIVOS. Até 14/12/2026 a conta era feita aqui, dentro do zip da cidade e do
   ano, e o aditivo de um ano não achava o contrato de outro: de 535.984 aditivos dos pacotes de 2022 a 2026, 273.052
   tinham o contrato só em pacote de outro ano, e 146.191 em nenhum.
4- comparar_com_o_portal percorre os contratos ainda não comparados e procura, na publicacao (fonte pncp, etapa
   contrato), o contrato do mesmo órgão (CNPJ) assinado com até 31 dias de diferença, com o valor dentro de 1% (régua
   A, mesmo_valor) ou com o objeto parecido (régua B, mesmo_objeto: pelo menos 5 palavras em comum e metade das
   palavras do texto mais curto). O resultado fica na própria linha: portal_tem, portal_nao_tem ou orgao_sem_cnpj.
   Cada comando da comparação tem um teto no banco (statement_timeout de 10 s, abaixo dos 15 s da função), e a
   transação que grava encerra a sessão que ficar parada esperando o comando seguinte (os tetos estão abaixo).
Saída: quantas linhas foram gravadas por lote e por cidade, e o resultado da comparação por contrato.

Linha de comando (no Mac, com o perfil agentes da AWS, que só chama a função):
    python -m contato.tce_mg carregar <pasta ou s3://...> [--anos 2026 2025] [--cidades 3144409 ...] [--perfil agentes]
                                      [--so-aditivos]
    python -m contato.tce_mg aditivos [--data-nova-depois-de 2036-12-31] [--perfil agentes]
    python -m contato.tce_mg comparar [--perfil agentes] [--maximo 50000] [--limite 200] [--pausa 2]
                                      [--teto-da-fatia 8]
    As três aceitam --banco <url> para gravar direto num banco de teste, pelo mesmo código da Lambda (sem a nuvem).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato import db, um_lote_por_vez

FONTE = "tce_mg"
TABELA = "contrato_do_tribunal_de_contas_de_minas"
LISTA = "contrato/{ano}"
ETAPA = "contrato"
FUNCAO = "contato-venda-banco"
PERFIL = "agentes"
REGIAO = "us-east-1"
LOTE = 200               # linhas por chamada da Lambda: 200 linhas com objeto longo ficam bem abaixo dos 15 segundos
MAXIMO_POR_PEDIDO = 500  # o teto que a Lambda aceita num pedido
MAXIMO_DE_CIDADES = 100
MAXIMO_DA_COMPARACAO = 500
# Os tetos da comparação (12/12/2026). Das 14:47 às 15:01 de 12/12 as chamadas da comparação passaram dos 15 s da
# função do banco, e cada chamada cortada deixava a leitura rodando no banco, somada às das chamadas seguintes.
# O statement_timeout corta no próprio banco o comando que passa de TETO_DA_COMPARACAO_MS, e a chamada volta com
# erro em vez de morrer no limite da função. Dentro da transação que grava, idle_in_transaction_session_timeout
# encerra a sessão parada mais de TETO_PARADA_NA_TRANSACAO_MS esperando o comando seguinte, que é o que sobra quando
# a função morre no meio da gravação: sem ele, a sessão órfã segura a trava de escrita e todo gravador espera.
TETO_DA_COMPARACAO_MS = 10_000
TETO_PARADA_NA_TRANSACAO_MS = 3_000
# A coleta do Portal (a função carga-mapa-laco-pncp) roda a cada 15 minutos (rate, local.ritmo em
# carga_mapa/terraform/main.tf), e em 12/12/2026 as rodadas começavam nos minutos 08, 23, 38 e 53. Com rate, o minuto
# vem da hora em que a regra nasceu: quem recriar a regra confere o minuto e passa --minuto-da-coleta. A comparação
# pela linha de comando, contra a nuvem, não chama a função do banco nos PAUSA_NA_COLETA_S segundos que começam em
# cada rodada, anda uma fatia por vez com PAUSA_ENTRE_FATIAS_S entre elas, e para na fatia que levar mais que
# TETO_DA_FATIA_S (o banco lento), sem nova tentativa.
MINUTO_DA_COLETA = 8   # o minuto da rodada dentro de cada quarto de hora, de 0 a 14
PAUSA_NA_COLETA_S = 180
LIMITE_DA_LINHA_DE_COMANDO = 200
PAUSA_ENTRE_FATIAS_S = 2.0
TETO_DA_FATIA_S = 8.0
DIAS_DE_TOLERANCIA = 31
TOLERANCIA_DE_VALOR = 0.01
PALAVRAS_EM_COMUM = 5
TIPOS_DO_ORGAO = ("prefeitura", "camara", "outro")
RESULTADOS = ("portal_tem", "portal_nao_tem", "orgao_sem_cnpj")
REGRAS = ("mesmo_valor", "mesmo_objeto")

CAMPOS_TEXTO = ("codigo_do_orgao_na_cidade", "nome_do_orgao", "tipo_do_orgao_no_tribunal", "numero_do_contrato",
                "origem_do_contrato", "tipo_do_processo", "natureza_do_objeto", "tipo_do_instrumento",
                "veiculo_de_publicacao", "cnpj_do_fornecedor", "nome_do_fornecedor")
CAMPOS_DATA = ("assinado_em", "vigencia_inicio", "vigencia_fim", "rescindido_em", "publicado_em")
CAMPOS_VALOR = ("valor_do_contrato", "valor_empenhado", "valor_pago")
CAMPOS_INTEIRO = ("ano_do_contrato",)
CAMPOS_OBRIGATORIOS = ("numero_sequencial_no_tribunal", "ano_do_exercicio", "codigo_ibge_da_cidade",
                       "numero_sequencial_do_orgao", "tipo_do_orgao", "objeto", "data_do_arquivo")
CAMPOS = (*CAMPOS_OBRIGATORIOS, *CAMPOS_TEXTO, *CAMPOS_DATA, *CAMPOS_VALOR, *CAMPOS_INTEIRO)
# As duas colunas do contrato que o banco calcula pelos aditivos de todos os anos (_REFAZER_NO_CONTRATO). O leitor não
# as manda mais. O pedido de um programa antigo que ainda as traga é aceito, e o valor dele não é gravado.
CAMPOS_QUE_O_BANCO_CALCULA = ("fim_da_vigencia_pelos_aditivos", "quantidade_de_aditivos")
# Os aditivos (migração 0023, 14/12/2026): uma linha por linha do termoContrato.csv, de qualquer ano.
TABELA_DOS_ADITIVOS = "aditivo_de_contrato_do_tribunal_de_contas_de_minas"
CAMPOS_DO_ADITIVO_OBRIGATORIOS = ("numero_sequencial_do_aditivo_no_tribunal", "numero_sequencial_do_contrato_no_tribunal",
                                  "ano_do_exercicio", "codigo_ibge_da_cidade", "data_do_arquivo")
CAMPOS_DO_ADITIVO_TEXTO = ("numero_sequencial_do_orgao", "numero_do_aditivo", "tipo_do_aditivo", "alteracao_de_valor")
CAMPOS_DO_ADITIVO_DATA = ("assinado_em", "novo_fim_da_vigencia")
CAMPOS_DO_ADITIVO_VALOR = ("valor_do_aditivo",)
CAMPOS_DO_ADITIVO = (*CAMPOS_DO_ADITIVO_OBRIGATORIOS, *CAMPOS_DO_ADITIVO_TEXTO, *CAMPOS_DO_ADITIVO_DATA,
                     *CAMPOS_DO_ADITIVO_VALOR)
CONTAGENS_DOS_ADITIVOS = ("aditivos", "com_contrato", "com_contrato_no_mesmo_ano", "com_contrato_em_outro_ano",
                          "sem_contrato", "com_data_nova", "sem_data_nova", "com_data_nova_depois_da_data_pedida")
CAMPOS_CIDADE = ("codigo_ibge_da_cidade", "ano_do_exercicio", "data_do_arquivo", "total_fonte")
COLUNAS_DA_COMPARACAO = ("publicacao_do_portal_que_corresponde", "resultado_da_comparacao_com_o_portal",
                         "regra_que_casou", "comparado_em")

_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_IBGE = re.compile(r"^[0-9]{7}$")
_NUMERO = re.compile(r"^[0-9]+$")
_MEMBRO = re.compile(r"^SICOM\.(\d{4})\.(\d{7})\.(contrato|orgao)\.zip$")
_PALAVRA = re.compile(r"[a-z0-9]{3,}")


class PedidoInvalido(ValueError):
    """Linha fora da regra: campo desconhecido, chave vazia ou campo com o tipo errado."""


class ArquivoInvalido(RuntimeError):
    """O pacote do Tribunal não tem a forma esperada (membro fora do padrão, CSV sem a coluna)."""


# ---------------------------------------------------------------------------------------------------------
# A leitura dos arquivos: pasta do Mac ou S3, o mesmo código.


def _e_s3(origem: str) -> bool:
    return str(origem).startswith("s3://")


def _balde_e_chave(uri: str) -> tuple[str, str]:
    """s3://balde/a/b vira ("balde", "a/b")."""
    balde, _, chave = str(uri)[len("s3://"):].partition("/")
    return balde, chave


def abrir_pacote(origem: str, nome: str, perfil: str = PERFIL, regiao: str = REGIAO,
                 pasta_temporaria: Path | None = None, cliente_s3: Any = None) -> Path:
    """O caminho local do pacote `nome` da origem. Da pasta do Mac é o próprio arquivo. Do S3 o arquivo é copiado para
    uma pasta temporária, e o caminho da cópia é devolvido. A cópia sai pelo cliente do boto3 quando cliente_s3 vem (o
    contêiner da carga mensal, contato/jobs/carga_tce_mg.py), e pelo `aws s3 cp` com o perfil quando não vem (o Mac,
    onde o boto3 não está)."""
    if not _e_s3(origem):
        caminho = Path(origem) / nome
        if not caminho.exists():
            raise ArquivoInvalido(f"nao achei {caminho}")
        return caminho
    destino = Path(pasta_temporaria or tempfile.mkdtemp(prefix="tce_mg_")) / nome
    chave = f"{str(origem).rstrip('/')}/{nome}"
    if cliente_s3 is not None:
        try:
            cliente_s3.download_file(*_balde_e_chave(chave), str(destino))
        except Exception as erro:  # o boto3 levanta ClientError, e o botocore não está no Mac nem na CI
            raise ArquivoInvalido(f"nao deu para copiar {chave}: {str(erro)[:200]}") from erro
        return destino
    r = subprocess.run(["aws", "s3", "cp", "--profile", perfil, "--region", regiao, "--only-show-errors", chave,
                        str(destino)], capture_output=True, text=True, timeout=1800, check=False)
    if r.returncode != 0:
        raise ArquivoInvalido(f"nao deu para copiar {chave}: {r.stderr.strip()[:200]}")
    return destino


def ler_manifesto(origem: str, perfil: str = PERFIL, regiao: str = REGIAO, cliente_s3: Any = None) -> dict:
    """O manifesto.json do download: a porta da carga. Diz os pacotes, o ano e a categoria de cada um."""
    caminho = abrir_pacote(origem, "manifesto.json", perfil, regiao, cliente_s3=cliente_s3)
    return json.loads(caminho.read_text(encoding="utf-8"))


def data_do_arquivo(origem: str) -> str:
    """A data da pasta dt=AAAA-MM-DD, que vira a coluna data_do_arquivo."""
    casou = re.search(r"dt=(\d{4}-\d{2}-\d{2})", str(origem))
    if not casou:
        raise ArquivoInvalido(f"a origem precisa ter a pasta dt=AAAA-MM-DD: {origem}")
    return casou.group(1)


# O download mais novo no S3 e a conferência do que já entrou: a porta da carga mensal (contato/jobs/carga_tce_mg.py).
PREFIXO_NO_BALDE = "bruto/tce_mg/"
_PASTA_DO_DOWNLOAD = re.compile(r"dt=\d{4}-\d{2}-\d{2}/$")
_CIDADES_DA_DATA = "SELECT COUNT(*) AS total FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = %s AND dia = %s"


def ultimo_download_no_s3(cliente_s3: Any, balde: str, prefixo: str = PREFIXO_NO_BALDE) -> str | None:
    """A pasta s3://balde/bruto/tce_mg/dt=AAAA-MM-DD do download mais novo que já tem o manifesto.json, ou None quando
    não há nenhuma. O manifesto sobe por último, então a pasta sem ele é um envio pela metade e fica de fora."""
    pastas: list[str] = []
    pedido: dict[str, Any] = {"Bucket": balde, "Prefix": prefixo, "Delimiter": "/"}
    while True:
        resposta = cliente_s3.list_objects_v2(**pedido)
        pastas += [p["Prefix"] for p in resposta.get("CommonPrefixes", []) if _PASTA_DO_DOWNLOAD.search(p["Prefix"])]
        if not resposta.get("IsTruncated"):
            break
        pedido["ContinuationToken"] = resposta["NextContinuationToken"]
    for pasta in sorted(pastas, reverse=True):
        if cliente_s3.list_objects_v2(Bucket=balde, Prefix=f"{pasta}manifesto.json", MaxKeys=1).get("KeyCount", 0):
            return f"s3://{balde}/{pasta.rstrip('/')}"
    return None


def ja_carregado(con: db.Conexao, dia: str, manifesto: Mapping) -> bool:
    """True quando o progresso já tem uma linha com a data `dia` para cada cidade de cada pacote de contratos do
    manifesto. O campo membros de cada pacote é o número de zips de cidade dele (um por cidade e ano), e cada cidade
    carregada grava a linha dela com a data do arquivo (gravar, cidades_fechadas)."""
    esperadas = sum(int(a.get("membros", 0)) for a in manifesto.get("arquivos", []) if a.get("categoria") == "contrato")
    if esperadas <= 0:
        return False
    return int(con.execute(_CIDADES_DA_DATA, (FONTE, dia)).fetchone()["total"]) >= esperadas


def _linhas_do_csv(dados: bytes) -> list[dict[str, str]]:
    """As linhas de um CSV do SICOM como dicionários pelo cabeçalho. Separador ponto e vírgula, aspas não tratadas."""
    texto = io.StringIO(dados.decode("utf-8", errors="replace"))
    leitor = csv.reader(texto, delimiter=";", quoting=csv.QUOTE_NONE)
    cabecalho = next(leitor, None)
    if not cabecalho:
        return []
    cabecalho = [c.strip().lstrip("﻿") for c in cabecalho]
    linhas = []
    for valores in leitor:
        if not valores:
            continue
        linhas.append({coluna: (valores[i].strip() if i < len(valores) else "") for i, coluna in enumerate(cabecalho)})
    return linhas


def _csvs_da_cidade(dados: bytes) -> dict[str, list[dict[str, str]]]:
    """Os CSVs do zip de uma cidade, pelo nome curto (contratos, termoContrato, resContrato, contContrato, orgao).
    O orgaoResp, que traz pessoas, não é lido. O itemContrato (os itens, o maior arquivo) também fica fora."""
    quero = {"contratos", "termoContrato", "resContrato", "contContrato", "orgao"}
    saida: dict[str, list[dict[str, str]]] = {}
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        for nome in z.namelist():
            curto = nome.rsplit(".", 2)[-2] if nome.endswith(".csv") else ""
            if curto in quero:
                saida[curto] = _linhas_do_csv(z.read(nome))
    return saida


def membros(caminho: Path) -> list[tuple[int, str, str]]:
    """Os zips de cidade do pacote: (ano, ibge, nome do membro), em ordem de IBGE."""
    itens = []
    with zipfile.ZipFile(caminho) as z:
        for nome in z.namelist():
            casou = _MEMBRO.match(nome)
            if not casou:
                raise ArquivoInvalido(f"membro fora do padrao SICOM.<ano>.<ibge>.<categoria>.zip: {nome}")
            itens.append((int(casou.group(1)), casou.group(2), nome))
    return sorted(itens, key=lambda item: item[1])


def ler_orgaos(caminho: Path) -> dict[tuple[str, str], dict[str, str]]:
    """O nome e o tipo de cada órgão, pela cidade e pelo número sequencial do órgão, do pacote de órgãos de um ano."""
    orgaos: dict[tuple[str, str], dict[str, str]] = {}
    with zipfile.ZipFile(caminho) as z:
        for _, ibge, nome in membros(caminho):
            for linha in _csvs_da_cidade(z.read(nome)).get("orgao", []):
                orgaos[(ibge, linha.get("seq_orgao", ""))] = {
                    "nome": linha.get("nom_orgao", ""), "tipo": linha.get("tipo_orgao", ""),
                }
    return orgaos


def tipo_do_orgao(texto: str | None) -> str:
    """prefeitura, camara ou outro, a partir do tipo que o Tribunal escreve (02 - PREFEITURA MUNICIPAL)."""
    chao = _sem_acento(texto or "").upper()
    if "PREFEITURA" in chao:
        return "prefeitura"
    if "CAMARA" in chao:
        return "camara"
    return "outro"


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _data(texto: str | None) -> str | None:
    """AAAAMMDD do SICOM vira AAAA-MM-DD. O que não é data (vazio, ' - ', lixo) vira None."""
    digitos = re.sub(r"\D", "", texto or "")
    if len(digitos) != 8:
        return None
    try:
        return dt.date(int(digitos[:4]), int(digitos[4:6]), int(digitos[6:])).isoformat()
    except ValueError:
        return None


def _valor(texto: str | None) -> float | None:
    try:
        valor = float((texto or "").replace(",", "."))
    except ValueError:
        return None
    return valor if valor >= 0 else None


def _inteiro_ou_nulo(texto: str | None) -> int | None:
    return int(texto) if texto and _NUMERO.match(texto) else None


def _texto(texto: str | None) -> str | None:
    limpo = (texto or "").strip()
    return limpo if limpo and limpo != "-" else None


def montar_contratos(csvs: Mapping[str, Sequence[Mapping[str, str]]], ano: int, ibge: str, dia: str,
                     orgaos: Mapping[tuple[str, str], Mapping[str, str]]) -> list[dict]:
    """As linhas de CAMPOS de uma cidade, a partir dos CSVs dela. A linha repetida (o mesmo seq_contrato duas vezes)
    fica com a última ocorrência. Os aditivos não entram aqui: eles saem de montar_aditivos, e as duas colunas do
    contrato que dependem deles (CAMPOS_QUE_O_BANCO_CALCULA) são calculadas no banco, com os aditivos de todos os anos."""
    rescisoes = {r.get("seq_contrato", ""): _data(r.get("dat_rescicao")) for r in csvs.get("resContrato", [])}
    fornecedores: dict[str, tuple[str | None, str | None]] = {}
    for contratado in csvs.get("contContrato", []):
        documento = re.sub(r"\D", "", contratado.get("num_doc_credor", ""))
        if _CNPJ.match(documento):  # a pessoa física (CPF mascarado) fica de fora, documento e nome
            fornecedores[contratado.get("seq_contrato", "")] = (documento, _texto(contratado.get("dsc_nome_credor")))
    linhas: dict[str, dict] = {}
    for c in csvs.get("contratos", []):
        chave = c.get("seq_contrato", "")
        if not _NUMERO.match(chave):
            continue
        orgao = orgaos.get((ibge, c.get("seq_orgao", "")), {})
        tipo_bruto = _texto(orgao.get("tipo"))
        fornecedor = fornecedores.get(chave, (None, None))
        linhas[chave] = {
            "numero_sequencial_no_tribunal": chave,
            "ano_do_exercicio": ano,
            "codigo_ibge_da_cidade": ibge,
            "numero_sequencial_do_orgao": c.get("seq_orgao", ""),
            "tipo_do_orgao": tipo_do_orgao(tipo_bruto),
            "objeto": _texto(c.get("dsc_objetocontrato")) or "(sem objeto no arquivo)",
            "data_do_arquivo": dia,
            "codigo_do_orgao_na_cidade": _texto(c.get("cod_orgao")),
            "nome_do_orgao": _texto(orgao.get("nome")),
            "tipo_do_orgao_no_tribunal": tipo_bruto,
            "numero_do_contrato": _texto(c.get("num_contrato")),
            "origem_do_contrato": _texto(c.get("dsc_decorrentelicitacao")),
            "tipo_do_processo": _texto(c.get("dsc_tipo_processo")),
            "natureza_do_objeto": _texto(c.get("dsc_naturezaobjeto")),
            "tipo_do_instrumento": _texto(c.get("tipo_instrumento")),
            "veiculo_de_publicacao": _texto(c.get("dsc_veiculopublicacao")),
            "cnpj_do_fornecedor": fornecedor[0],
            "nome_do_fornecedor": fornecedor[1],
            "assinado_em": _data(c.get("dat_assinatura")),
            "vigencia_inicio": _data(c.get("dat_iniciovigencia")),
            "vigencia_fim": _data(c.get("dat_fimvigencia")),
            "rescindido_em": rescisoes.get(chave),
            "publicado_em": _data(c.get("dat_publicacao")),
            "valor_do_contrato": _valor(c.get("vlr_contrato")),
            "valor_empenhado": _valor(c.get("vlr_empenhado")),
            "valor_pago": _valor(c.get("vlr_pago")),
            "ano_do_contrato": _inteiro_ou_nulo(c.get("num_ano_contrato")),
        }
    return list(linhas.values())


def montar_aditivos(csvs: Mapping[str, Sequence[Mapping[str, str]]], ano: int, ibge: str, dia: str) -> list[dict]:
    """Os aditivos de uma cidade, um por linha do termoContrato.csv, com os campos de CAMPOS_DO_ADITIVO. Todo aditivo
    entra, com ou sem o contrato dele no mesmo zip, e com ou sem data nova de fim. O aditivo repetido (o mesmo
    seq_termo_aditivo duas vezes) fica com a última ocorrência, e a linha sem a chave do aditivo ou sem a chave do
    contrato fica de fora. O texto livre do aditivo (dsc_alteracao) não é lido."""
    linhas: dict[str, dict] = {}
    for termo in csvs.get("termoContrato", []):
        chave, contrato = termo.get("seq_termo_aditivo", ""), termo.get("seq_contrato", "")
        if not _NUMERO.match(chave) or not _NUMERO.match(contrato):
            continue
        linhas[chave] = {
            "numero_sequencial_do_aditivo_no_tribunal": chave,
            "numero_sequencial_do_contrato_no_tribunal": contrato,
            "ano_do_exercicio": ano,
            "codigo_ibge_da_cidade": ibge,
            "data_do_arquivo": dia,
            "numero_sequencial_do_orgao": _texto(termo.get("seq_orgao")),
            "numero_do_aditivo": _texto(termo.get("num_termo_aditivo")),
            "tipo_do_aditivo": _texto(termo.get("dsc_tipo_termo")),
            "alteracao_de_valor": _texto(termo.get("dsc_tipo_alteracao")),
            "assinado_em": _data(termo.get("dat_ass_termo")),
            "novo_fim_da_vigencia": _data(termo.get("dat_novo_termino")),
            "valor_do_aditivo": _valor(termo.get("vlr_termo_aditivo")),
        }
    return list(linhas.values())


def ler_cidades(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                cidades: Sequence[str] | None = None) -> Iterator[tuple[str, int, list[dict], int, list[dict]]]:
    """Cidade a cidade do pacote de contratos: (ibge, ano, contratos montados, linhas do CSV de contratos, aditivos
    montados)."""
    quero = set(cidades) if cidades else None
    with zipfile.ZipFile(caminho) as z:
        for ano, ibge, nome in membros(caminho):
            if quero is not None and ibge not in quero:
                continue
            csvs = _csvs_da_cidade(z.read(nome))
            yield (ibge, ano, montar_contratos(csvs, ano, ibge, dia, orgaos), len(csvs.get("contratos", [])),
                   montar_aditivos(csvs, ano, ibge, dia))


def ler_contratos(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                  cidades: Sequence[str] | None = None) -> Iterator[tuple[str, int, list[dict], int]]:
    """Cidade a cidade do pacote de contratos, sem os aditivos: (ibge, ano, linhas montadas, linhas do CSV de
    contratos)."""
    for ibge, ano, linhas, no_csv, _ in ler_cidades(caminho, dia, orgaos, cidades):
        yield ibge, ano, linhas, no_csv


# ---------------------------------------------------------------------------------------------------------
# A conferência e a gravação, do lado do banco (a Lambda banco chama gravar).


def _lista(nome: str, itens: Any, maximo: int) -> Sequence:
    if not isinstance(itens, Sequence) or isinstance(itens, (str, bytes)):
        raise PedidoInvalido(f"{nome} tem de ser uma lista")
    if len(itens) > maximo:
        raise PedidoInvalido(f"no maximo {maximo} itens em {nome} por pedido, e vieram {len(itens)}")
    return itens


def _inteiro(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _conferir(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"contrato {numero}: tem de ser um objeto")
    sobra = sorted(set(item) - set(CAMPOS) - set(CAMPOS_QUE_O_BANCO_CALCULA))
    if sobra:
        raise PedidoInvalido(f"contrato {numero}: campos desconhecidos {sobra}")
    chave = item.get("numero_sequencial_no_tribunal")
    if not isinstance(chave, str) or not _NUMERO.match(chave):
        raise PedidoInvalido(f"contrato {numero}: numero_sequencial_no_tribunal tem de ser texto so com digitos")
    if not _inteiro(item.get("ano_do_exercicio")) or not 2000 <= item["ano_do_exercicio"] <= 2100:
        raise PedidoInvalido(f"contrato {numero}: ano_do_exercicio tem de ser um ano entre 2000 e 2100")
    if not isinstance(item.get("codigo_ibge_da_cidade"), str) or not _IBGE.match(item["codigo_ibge_da_cidade"]):
        raise PedidoInvalido(f"contrato {numero}: codigo_ibge_da_cidade tem de ser o IBGE de 7 digitos")
    if not isinstance(item.get("numero_sequencial_do_orgao"), str) or not item["numero_sequencial_do_orgao"].strip():
        raise PedidoInvalido(f"contrato {numero}: numero_sequencial_do_orgao tem de ser texto")
    if item.get("tipo_do_orgao") not in TIPOS_DO_ORGAO:
        raise PedidoInvalido(f"contrato {numero}: tipo_do_orgao tem de ser um de {list(TIPOS_DO_ORGAO)}")
    if not isinstance(item.get("objeto"), str) or not item["objeto"].strip():
        raise PedidoInvalido(f"contrato {numero}: objeto tem de ser texto")
    if _data_iso(item.get("data_do_arquivo")) is None:
        raise PedidoInvalido(f"contrato {numero}: data_do_arquivo tem de ser uma data AAAA-MM-DD")
    for campo in CAMPOS_TEXTO:
        valor = item.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise PedidoInvalido(f"contrato {numero}: {campo} tem de ser texto ou nulo")
    for campo in CAMPOS_DATA:
        valor = item.get(campo)
        if valor is not None and _data_iso(valor) is None:
            raise PedidoInvalido(f"contrato {numero}: {campo} tem de ser uma data AAAA-MM-DD ou nulo")
    for campo in CAMPOS_VALOR:
        valor = item.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0):
            raise PedidoInvalido(f"contrato {numero}: {campo} tem de ser numero sem sinal ou nulo")
    for campo in CAMPOS_INTEIRO:
        valor = item.get(campo)
        if valor is not None and not _inteiro(valor):
            raise PedidoInvalido(f"contrato {numero}: {campo} tem de ser inteiro ou nulo")
    linha = {campo: item.get(campo) for campo in CAMPOS}
    if not (linha["cnpj_do_fornecedor"] and _CNPJ.match(linha["cnpj_do_fornecedor"])):
        linha["cnpj_do_fornecedor"] = linha["nome_do_fornecedor"] = None  # sem CNPJ, o nome do fornecedor não entra
    return linha


def _data_iso(texto: Any) -> dt.date | None:
    if not isinstance(texto, str) or len(texto) != 10:
        return None
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        return None


def conferir(contratos: Any) -> list[dict]:
    """A lista conferida, ou PedidoInvalido com o número do primeiro contrato fora da regra."""
    itens = _lista("contratos", contratos, MAXIMO_POR_PEDIDO)
    return [_conferir(numero, item) for numero, item in enumerate(itens, start=1)]


def _conferir_cidade(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping) or set(item) != set(CAMPOS_CIDADE):
        raise PedidoInvalido(f"cidade {numero}: os campos sao {list(CAMPOS_CIDADE)}")
    if not isinstance(item["codigo_ibge_da_cidade"], str) or not _IBGE.match(item["codigo_ibge_da_cidade"]):
        raise PedidoInvalido(f"cidade {numero}: codigo_ibge_da_cidade tem de ser o IBGE de 7 digitos")
    if not _inteiro(item["ano_do_exercicio"]):
        raise PedidoInvalido(f"cidade {numero}: ano_do_exercicio tem de ser inteiro")
    if _data_iso(item["data_do_arquivo"]) is None:
        raise PedidoInvalido(f"cidade {numero}: data_do_arquivo tem de ser uma data AAAA-MM-DD")
    if not _inteiro(item["total_fonte"]) or item["total_fonte"] < 0:
        raise PedidoInvalido(f"cidade {numero}: total_fonte tem de ser inteiro sem sinal")
    return dict(item)


_COLUNAS = (*CAMPOS, "lido_em", "atualizado_em")
_GRAVAR = (
    f"INSERT INTO {TABELA} ({', '.join(_COLUNAS)}) VALUES ({', '.join(['%s'] * len(_COLUNAS))}) "
    "ON CONFLICT (numero_sequencial_no_tribunal) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS[1:], "atualizado_em"))
)
# O CNPJ do órgão vem da tabela orgao, pela cidade e pelo tipo. A Câmara e a prefeitura são um por cidade no mapa, e
# o órgão de tipo outro (fundo, autarquia) fica sem CNPJ, porque o arquivo do Tribunal não o traz.
_CNPJ_DO_ORGAO = (
    f"UPDATE {TABELA} t SET cnpj_do_orgao = o.cnpj FROM orgao o "
    "WHERE t.numero_sequencial_no_tribunal = ANY(%s) AND t.tipo_do_orgao IN ('prefeitura', 'camara') "
    "AND o.ibge = t.codigo_ibge_da_cidade AND o.tipo = t.tipo_do_orgao"
)
_CONTAR_CIDADE = f"SELECT COUNT(*) AS total FROM {TABELA} WHERE codigo_ibge_da_cidade = %s AND ano_do_exercicio = %s"
_GRAVAR_PROGRESSO = (
    "INSERT INTO progresso_da_leitura_por_data_e_fonte "
    "(fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado, primeira_leitura_em, lido_em) "
    "VALUES (%s, %s, %s, %s, NULL, %s, %s, %s, %s, %s) "
    "ON CONFLICT (fonte, lista, pedaco) DO UPDATE SET dia = EXCLUDED.dia, total_fonte = EXCLUDED.total_fonte, "
    "total_gravado = EXCLUDED.total_gravado, lido_em = EXCLUDED.lido_em"
)


# ---------------------------------------------------------------------------------------------------------
# Os aditivos, de qualquer ano, e as duas colunas do contrato que saem deles (migração 0023, 14/12/2026).

# A regra de qual data dos aditivos vale para o contrato mora só aqui: a maior data nova de fim entre os aditivos do
# contrato, de qualquer ano. É a regra que o leitor já usava dentro do pacote do mesmo ano, e a mesma da conferência
# de prorrogação do Portal (carga_mapa/prorrogacao.py, o fim mais distante entre os termos). O aditivo sem data nova
# entra na contagem e não muda a data. Não há teto de data: a data que o órgão digitou errada (22/11/2202) vale como
# veio, como antes. Na medição de 14/12/2026 a maior data e a data do aditivo mais recente davam resultado diferente em
# 641 dos 610.383 contratos. Para trocar pela do aditivo mais recente, troca-se só esta expressão, por exemplo por
# (ARRAY_AGG(a.novo_fim_da_vigencia ORDER BY a.assinado_em DESC NULLS LAST, a.ano_do_exercicio DESC,
#  a.numero_sequencial_do_aditivo_no_tribunal::bigint DESC) FILTER (WHERE a.novo_fim_da_vigencia IS NOT NULL))[1]
# e recarregam-se os aditivos, que refazem a coluna de cada contrato.
DATA_QUE_VALE_ENTRE_OS_ADITIVOS = "MAX(a.novo_fim_da_vigencia)"

_COLUNAS_DO_ADITIVO = (*CAMPOS_DO_ADITIVO, "lido_em", "atualizado_em")
_GRAVAR_ADITIVO = (
    f"INSERT INTO {TABELA_DOS_ADITIVOS} ({', '.join(_COLUNAS_DO_ADITIVO)}) "
    f"VALUES ({', '.join(['%s'] * len(_COLUNAS_DO_ADITIVO))}) "
    "ON CONFLICT (numero_sequencial_do_aditivo_no_tribunal) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS_DO_ADITIVO[1:], "atualizado_em"))
)
# Refaz as duas colunas só nos contratos pedidos que têm pelo menos um aditivo na tabela, e só quando o valor muda. O
# contrato sem aditivo na tabela fica como está (nulo e zero no contrato novo), porque nenhuma operação apaga aditivo.
_REFAZER_NO_CONTRATO = (
    f"UPDATE {TABELA} t SET fim_da_vigencia_pelos_aditivos = r.fim, quantidade_de_aditivos = r.quantos, "
    "atualizado_em = %s "
    f"FROM (SELECT a.numero_sequencial_do_contrato_no_tribunal AS contrato, {DATA_QUE_VALE_ENTRE_OS_ADITIVOS} AS fim, "
    f"COUNT(*) AS quantos FROM {TABELA_DOS_ADITIVOS} a "
    "WHERE a.numero_sequencial_do_contrato_no_tribunal = ANY(%s) GROUP BY 1) r "
    "WHERE t.numero_sequencial_no_tribunal = r.contrato AND (t.fim_da_vigencia_pelos_aditivos IS DISTINCT FROM r.fim "
    "OR t.quantidade_de_aditivos IS DISTINCT FROM r.quantos)"
)
_SEM_CONTRATO_NO_PEDIDO = (
    "SELECT COUNT(*) AS total FROM unnest(%s::text[]) AS pedido (contrato) "
    f"WHERE NOT EXISTS (SELECT 1 FROM {TABELA} t WHERE t.numero_sequencial_no_tribunal = pedido.contrato)"
)
_CONTAR_ADITIVOS = (
    "SELECT COUNT(*) AS aditivos, "
    "COUNT(*) FILTER (WHERE t.numero_sequencial_no_tribunal IS NOT NULL) AS com_contrato, "
    "COUNT(*) FILTER (WHERE t.ano_do_exercicio = a.ano_do_exercicio) AS com_contrato_no_mesmo_ano, "
    "COUNT(*) FILTER (WHERE t.ano_do_exercicio <> a.ano_do_exercicio) AS com_contrato_em_outro_ano, "
    "COUNT(*) FILTER (WHERE t.numero_sequencial_no_tribunal IS NULL) AS sem_contrato, "
    "COUNT(*) FILTER (WHERE a.novo_fim_da_vigencia IS NOT NULL) AS com_data_nova, "
    "COUNT(*) FILTER (WHERE a.novo_fim_da_vigencia IS NULL) AS sem_data_nova, "
    "COUNT(*) FILTER (WHERE a.novo_fim_da_vigencia > %s::text) AS com_data_nova_depois_da_data_pedida "
    f"FROM {TABELA_DOS_ADITIVOS} a LEFT JOIN {TABELA} t "
    "ON t.numero_sequencial_no_tribunal = a.numero_sequencial_do_contrato_no_tribunal"
)


def _conferir_aditivo(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"aditivo {numero}: tem de ser um objeto")
    sobra = sorted(set(item) - set(CAMPOS_DO_ADITIVO))
    if sobra:
        raise PedidoInvalido(f"aditivo {numero}: campos desconhecidos {sobra}")
    for campo in ("numero_sequencial_do_aditivo_no_tribunal", "numero_sequencial_do_contrato_no_tribunal"):
        if not isinstance(item.get(campo), str) or not _NUMERO.match(item[campo]):
            raise PedidoInvalido(f"aditivo {numero}: {campo} tem de ser texto so com digitos")
    if not _inteiro(item.get("ano_do_exercicio")) or not 2000 <= item["ano_do_exercicio"] <= 2100:
        raise PedidoInvalido(f"aditivo {numero}: ano_do_exercicio tem de ser um ano entre 2000 e 2100")
    if not isinstance(item.get("codigo_ibge_da_cidade"), str) or not _IBGE.match(item["codigo_ibge_da_cidade"]):
        raise PedidoInvalido(f"aditivo {numero}: codigo_ibge_da_cidade tem de ser o IBGE de 7 digitos")
    if _data_iso(item.get("data_do_arquivo")) is None:
        raise PedidoInvalido(f"aditivo {numero}: data_do_arquivo tem de ser uma data AAAA-MM-DD")
    for campo in CAMPOS_DO_ADITIVO_TEXTO:
        valor = item.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise PedidoInvalido(f"aditivo {numero}: {campo} tem de ser texto ou nulo")
    for campo in CAMPOS_DO_ADITIVO_DATA:
        valor = item.get(campo)
        if valor is not None and _data_iso(valor) is None:
            raise PedidoInvalido(f"aditivo {numero}: {campo} tem de ser uma data AAAA-MM-DD ou nulo")
    for campo in CAMPOS_DO_ADITIVO_VALOR:
        valor = item.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0):
            raise PedidoInvalido(f"aditivo {numero}: {campo} tem de ser numero sem sinal ou nulo")
    return {campo: item.get(campo) for campo in CAMPOS_DO_ADITIVO}


def gravar_aditivos(con: db.Conexao, aditivos: Any) -> dict:
    """Grava ou atualiza os aditivos numa transação e, na mesma transação, refaz as duas colunas dos contratos deles
    que já estão na base (_REFAZER_NO_CONTRATO). O aditivo sem contrato na base fica gravado, e nenhum contrato é
    criado por causa dele. Devolve {"gravados": n, "com_data_nova": d, "sem_contrato_na_hora": s,
    "contratos_refeitos": c}. sem_contrato_na_hora conta os aditivos do pedido cujo contrato não estava na base na hora
    da gravação, e a contagem que vale depois da carga inteira é a de contar_aditivos."""
    linhas = [_conferir_aditivo(numero, item)
              for numero, item in enumerate(_lista("aditivos", aditivos, MAXIMO_POR_PEDIDO), start=1)]
    if not linhas:
        return {"gravados": 0, "com_data_nova": 0, "sem_contrato_na_hora": 0, "contratos_refeitos": 0}
    agora = db.agora_iso()
    contratos = [linha["numero_sequencial_do_contrato_no_tribunal"] for linha in linhas]
    with db.escrever(con), con.cursor() as cursor:
        cursor.executemany(_GRAVAR_ADITIVO, [(*(linha[c] for c in CAMPOS_DO_ADITIVO), agora, agora) for linha in linhas])
        cursor.execute(_REFAZER_NO_CONTRATO, (agora, sorted(set(contratos))))
        refeitos = cursor.rowcount
        sem_contrato = int(con.execute(_SEM_CONTRATO_NO_PEDIDO, (contratos,)).fetchone()["total"])
    return {"gravados": len(linhas), "com_data_nova": sum(1 for linha in linhas if linha["novo_fim_da_vigencia"]),
            "sem_contrato_na_hora": sem_contrato, "contratos_refeitos": refeitos}


def contar_aditivos(con: db.Conexao, data_nova_depois_de: Any = None) -> dict:
    """Só lê: quantos aditivos a tabela tem, quantos acham o contrato (no pacote do mesmo ano ou de outro ano), quantos
    não acham contrato nenhum, quantos trazem data nova de fim e, quando data_nova_depois_de vem, quantos trazem data
    nova depois dela (a contagem das datas absurdas, sem teto no código)."""
    if data_nova_depois_de is not None and _data_iso(data_nova_depois_de) is None:
        raise PedidoInvalido("data_nova_depois_de tem de ser uma data AAAA-MM-DD, ou nulo")
    linha = con.execute(_CONTAR_ADITIVOS, (data_nova_depois_de,)).fetchone()
    return {**{chave: int(linha[chave] or 0) for chave in CONTAGENS_DOS_ADITIVOS},
            "data_nova_depois_de": data_nova_depois_de}


def gravar(con: db.Conexao, contratos: Any, cidades_fechadas: Any = None) -> dict:
    """Grava ou atualiza os contratos numa transação, preenche o CNPJ do órgão pela tabela orgao, refaz as duas colunas
    que dependem dos aditivos (_REFAZER_NO_CONTRATO, com os aditivos de todos os anos que já estão na tabela dos
    aditivos) e, para cada cidade fechada, grava a linha do progresso. A gravação do contrato não toca nessas duas
    colunas, e por isso o contrato regravado não perde a data que um aditivo de outro ano deu. Devolve {"gravadas": n,
    "com_cnpj_do_orgao": m, "cidades_fechadas": k}."""
    linhas = conferir(contratos)
    cidades = [_conferir_cidade(numero, item)
               for numero, item in enumerate(_lista("cidades_fechadas", cidades_fechadas or [], MAXIMO_DE_CIDADES), start=1)]
    if not linhas and not cidades:
        return {"gravadas": 0, "com_cnpj_do_orgao": 0, "cidades_fechadas": 0}
    agora = db.agora_iso()
    com_cnpj = 0
    with db.escrever(con), con.cursor() as cursor:
        if linhas:
            cursor.executemany(_GRAVAR, [(*(linha[c] for c in CAMPOS), agora, agora) for linha in linhas])
            cursor.execute(_CNPJ_DO_ORGAO, ([linha["numero_sequencial_no_tribunal"] for linha in linhas],))
            com_cnpj = cursor.rowcount
            cursor.execute(_REFAZER_NO_CONTRATO, (agora, [linha["numero_sequencial_no_tribunal"] for linha in linhas]))
        for cidade in cidades:
            total = int(con.execute(_CONTAR_CIDADE, (cidade["codigo_ibge_da_cidade"], cidade["ano_do_exercicio"])).fetchone()["total"])
            con.execute(_GRAVAR_PROGRESSO, (FONTE, LISTA.format(ano=cidade["ano_do_exercicio"]), cidade["codigo_ibge_da_cidade"],
                                            ETAPA, cidade["data_do_arquivo"], cidade["total_fonte"], total, agora, agora))
    return {"gravadas": len(linhas), "com_cnpj_do_orgao": com_cnpj, "cidades_fechadas": len(cidades)}


# ---------------------------------------------------------------------------------------------------------
# A comparação com o Portal (a tabela publicacao, fonte pncp).


def palavras(texto: str | None) -> set[str]:
    """As palavras de 3 letras ou mais do texto, sem acento e em minúsculas."""
    return set(_PALAVRA.findall(_sem_acento(texto or "").lower()))


def objetos_parecidos(a: str | None, b: str | None) -> bool:
    """A régua B: pelo menos PALAVRAS_EM_COMUM em comum e metade das palavras do texto mais curto."""
    pa, pb = palavras(a), palavras(b)
    if not pa or not pb:
        return False
    comum = len(pa & pb)
    return comum >= PALAVRAS_EM_COMUM and comum * 2 >= min(len(pa), len(pb))


def valores_parecidos(a: float | None, b: float | None) -> bool:
    """A régua A: a diferença dentro de TOLERANCIA_DE_VALOR do maior dos dois."""
    if a is None or b is None:
        return False
    maior = max(abs(a), abs(b))
    return abs(a - b) <= TOLERANCIA_DE_VALOR * maior if maior else True


def casar(contrato: Mapping[str, Any], candidatos: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    """A publicação do Portal que corresponde ao contrato do Tribunal, e a régua que casou. Os candidatos já são do
    mesmo CNPJ. A régua A (mesmo_valor) vem antes da régua B (mesmo_objeto), e dentro de cada uma vale a assinatura
    mais próxima."""
    assinatura = _data_iso(contrato.get("assinado_em"))
    if assinatura is None:
        return None
    perto = []
    for c in candidatos:
        data = _data_iso(c.get("assinada_em"))
        if data is None:
            continue
        dias = abs((data - assinatura).days)
        if dias <= DIAS_DE_TOLERANCIA:
            perto.append((dias, c))
    perto.sort(key=lambda item: item[0])
    for dias, c in perto:
        if valores_parecidos(contrato.get("valor_do_contrato"), c.get("valor_final")):
            return str(c["chave_origem"]), "mesmo_valor"
    for dias, c in perto:
        if objetos_parecidos(contrato.get("objeto"), c.get("objeto")):
            return str(c["chave_origem"]), "mesmo_objeto"
    return None


_FILA = (
    f"SELECT numero_sequencial_no_tribunal, cnpj_do_orgao, assinado_em, valor_do_contrato, objeto FROM {TABELA} "
    "WHERE numero_sequencial_no_tribunal > %s {filtro} ORDER BY numero_sequencial_no_tribunal LIMIT %s"
)
# Sem cursor e sem refazer (a chamada do relógio, carga_mapa/terraform/tce_mg.tf), a fila sai pelo índice da coluna do
# resultado (idx_contrato_do_tribunal_comparacao, migração 0019), na ordem dele: a consulta lê só linhas sem resultado
# e para no limite, em qualquer ponto da fila. Na ordem da chave e sem cursor, cada chamada passaria antes por todas as
# linhas já comparadas, que crescem a cada chamada.
_FILA_DO_RELOGIO = (
    f"SELECT numero_sequencial_no_tribunal, cnpj_do_orgao, assinado_em, valor_do_contrato, objeto FROM {TABELA} "
    "WHERE resultado_da_comparacao_com_o_portal IS NULL ORDER BY resultado_da_comparacao_com_o_portal LIMIT %s"
)
_CANDIDATOS = (
    "SELECT chave_origem, cnpj_orgao, assinada_em, valor_final, objeto FROM publicacao "
    "WHERE fonte = 'pncp' AND etapa = 'contrato' AND cnpj_orgao = ANY(%s) AND assinada_em >= %s AND assinada_em <= %s"
)
_RESULTADO = (
    f"UPDATE {TABELA} SET publicacao_do_portal_que_corresponde = %s, resultado_da_comparacao_com_o_portal = %s, "
    "regra_que_casou = %s, comparado_em = %s WHERE numero_sequencial_no_tribunal = %s"
)


def comparar_com_o_portal(con: db.Conexao, depois_de: Any = None, limite: Any = None, refazer: Any = False) -> dict:
    """Compara uma fatia dos contratos do Tribunal com os contratos do Portal e grava o resultado em cada linha.

    depois_de é a chave (numero_sequencial_no_tribunal) da última linha da fatia anterior, e limite é quantas linhas
    (até MAXIMO_DA_COMPARACAO). Sem refazer, só o contrato ainda não comparado entra. Devolve as contagens da fatia e
    proxima, que entra como depois_de na chamada seguinte, ou null quando acabou.

    Sem depois_de e sem refazer é a chamada do relógio (carga_mapa/terraform/tce_mg.tf): a fila sai pelo índice da
    coluna do resultado (_FILA_DO_RELOGIO), proxima volta sempre null, e a chamada seguinte, também sem cursor, pega as
    linhas que continuam sem resultado. Cada comando tem o teto TETO_DA_COMPARACAO_MS, e o teto da sessão volta ao
    padrão no fim, mesmo quando um comando é cortado."""
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou nulo")
    if limite is not None and (not _inteiro(limite) or not 1 <= limite <= MAXIMO_DA_COMPARACAO):
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_DA_COMPARACAO}")
    if not isinstance(refazer, bool):
        raise PedidoInvalido("refazer tem de ser true ou false")
    con.execute(f"SET statement_timeout = {int(TETO_DA_COMPARACAO_MS)}")
    try:
        return _comparar_fatia(con, depois_de, limite, refazer)
    finally:
        if not con.closed:
            con.execute("RESET statement_timeout")


def _comparar_fatia(con: db.Conexao, depois_de: str | None, limite: int | None, refazer: bool) -> dict:
    """O corpo de comparar_com_o_portal, já com o teto de cada comando posto na sessão."""
    limite = limite or MAXIMO_DA_COMPARACAO
    pelo_relogio = depois_de is None and not refazer
    if pelo_relogio:
        fila = con.execute(_FILA_DO_RELOGIO, (limite,)).fetchall()
    else:
        filtro = "" if refazer else "AND resultado_da_comparacao_com_o_portal IS NULL"
        fila = con.execute(_FILA.format(filtro=filtro), (depois_de or "", limite)).fetchall()
    contagem = {resultado: 0 for resultado in RESULTADOS}
    regras = {regra: 0 for regra in REGRAS}
    if not fila:
        return {"comparadas": 0, **contagem, **regras, "proxima": None}
    cnpjs = sorted({linha["cnpj_do_orgao"] for linha in fila if linha["cnpj_do_orgao"]})
    datas = [linha["assinado_em"] for linha in fila if linha["assinado_em"]]
    candidatos: dict[str, list] = {}
    if cnpjs and datas:
        folga = dt.timedelta(days=DIAS_DE_TOLERANCIA)
        de = (dt.date.fromisoformat(min(datas)) - folga).isoformat()
        ate = (dt.date.fromisoformat(max(datas)) + folga).isoformat()
        for c in con.execute(_CANDIDATOS, (cnpjs, de, ate)).fetchall():
            candidatos.setdefault(c["cnpj_orgao"], []).append(dict(zip(c.keys(), c)))
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(f"SET LOCAL idle_in_transaction_session_timeout = {int(TETO_PARADA_NA_TRANSACAO_MS)}")
        for linha in fila:
            contrato = dict(zip(linha.keys(), linha))
            if not contrato["cnpj_do_orgao"]:
                resultado, chave, regra = "orgao_sem_cnpj", None, None
            else:
                casou = casar(contrato, candidatos.get(contrato["cnpj_do_orgao"], []))
                if casou:
                    chave, regra = casou
                    resultado = "portal_tem"
                    regras[regra] += 1
                else:
                    resultado, chave, regra = "portal_nao_tem", None, None
            contagem[resultado] += 1
            con.execute(_RESULTADO, (chave, resultado, regra, agora, contrato["numero_sequencial_no_tribunal"]))
    proxima = fila[-1]["numero_sequencial_no_tribunal"] if not pelo_relogio and len(fila) == limite else None
    return {"comparadas": len(fila), **contagem, **regras, "proxima": proxima}


# ---------------------------------------------------------------------------------------------------------
# A carga pelo Mac: cada lote vira uma chamada da Lambda banco (ou uma gravação direta, com --banco).


class DestinoLambda:
    """Chama a função do banco pelo aws lambda invoke, com o perfil que só chama a função. Devolve o resultado.

    Cada chamada espera a vez na trava de contato/um_lote_por_vez.py: a carga feita à mão roda um lote por vez."""

    def __init__(self, perfil: str = PERFIL, regiao: str = REGIAO, funcao: str = FUNCAO, pasta: Path | None = None):
        self.perfil, self.regiao, self.funcao = perfil, regiao, funcao
        self.pasta = pasta or Path(tempfile.mkdtemp(prefix="tce_mg_lambda_"))

    def pedir(self, op: str, argumentos: dict) -> dict:
        carga = self.pasta / "pedido.json"
        resposta = self.pasta / "resposta.json"
        carga.write_text(json.dumps({"op": op, **argumentos}, ensure_ascii=False), encoding="utf-8")
        with um_lote_por_vez.a_vez():
            r = subprocess.run(["aws", "lambda", "invoke", "--profile", self.perfil, "--region", self.regiao,
                                "--function-name", self.funcao, "--cli-binary-format", "raw-in-base64-out",
                                "--cli-read-timeout", "60", "--payload", f"file://{carga}", str(resposta)],
                               capture_output=True, text=True, timeout=120, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"aws lambda invoke falhou: {r.stderr.strip()[:300]}")
        dados = json.loads(resposta.read_text(encoding="utf-8"))
        if not dados.get("ok"):
            raise RuntimeError(f"{op}: {dados.get('tipo')}: {dados.get('erro')}")
        return dados["resultado"]


class DestinoBanco:
    """Grava direto num banco, pelo mesmo executar da Lambda banco. É o caminho do teste e do --banco."""

    def __init__(self, con: db.Conexao):
        self.con = con

    def pedir(self, op: str, argumentos: dict) -> dict:
        from contato.lambdas import banco

        return banco.executar(self.con, op, argumentos)


def carregar(origem: str, destino, anos: Sequence[int] | None = None, cidades: Sequence[str] | None = None,
             perfil: str = PERFIL, regiao: str = REGIAO, lote: int = LOTE, diz=print, cliente_s3: Any = None,
             so_aditivos: bool = False) -> dict:
    """Lê os pacotes da origem (pasta ou s3://) e grava tudo pelo destino, em lotes. Devolve as contagens. Com
    cliente_s3 (o boto3 do contêiner da carga mensal), a cópia do S3 sai pelo cliente, e cada pacote de contratos
    copiado sai da pasta temporária depois de lido. Os aditivos de cada cidade vão antes dos contratos dela, pela
    operação aditivos_do_tribunal.gravar. Com so_aditivos só os aditivos são gravados: nenhum contrato é regravado e
    nenhuma cidade é fechada no progresso (é a recarga dos aditivos sobre contratos que já estão na base)."""
    manifesto = ler_manifesto(origem, perfil, regiao, cliente_s3=cliente_s3)
    dia = data_do_arquivo(origem)
    pacotes = [a for a in manifesto.get("arquivos", []) if a.get("categoria") in ("contrato", "orgao")]
    if anos:
        pacotes = [a for a in pacotes if int(a.get("ano", 0)) in set(anos)]
    orgaos_por_ano: dict[int, dict] = {}
    for a in pacotes:
        if a["categoria"] == "orgao":
            orgaos_por_ano[int(a["ano"])] = ler_orgaos(abrir_pacote(origem, a["nome"], perfil, regiao, cliente_s3=cliente_s3))
    total = {"contratos": 0, "cidades": 0, "chamadas": 0, "segundos": 0.0, "com_cnpj_do_orgao": 0, "aditivos": 0,
             "aditivos_sem_contrato_na_hora": 0, "contratos_refeitos_pelos_aditivos": 0}
    for a in sorted((a for a in pacotes if a["categoria"] == "contrato"), key=lambda a: -int(a["ano"])):
        ano = int(a["ano"])
        # O arquivo de órgãos do ano é o certo. Sem ele (2022 a 2024 só têm contratos), vale o mais novo que existir.
        orgaos = orgaos_por_ano.get(ano) or (orgaos_por_ano[max(orgaos_por_ano)] if orgaos_por_ano else {})
        caminho = abrir_pacote(origem, a["nome"], perfil, regiao, cliente_s3=cliente_s3)
        for ibge, ano_do_membro, linhas, no_csv, aditivos in ler_cidades(caminho, dia, orgaos, cidades):
            for inicio_do_lote in range(0, len(aditivos), lote):
                inicio = time.monotonic()
                resultado = destino.pedir("aditivos_do_tribunal.gravar",
                                          {"aditivos": aditivos[inicio_do_lote:inicio_do_lote + lote]})
                total["chamadas"] += 1
                total["segundos"] += time.monotonic() - inicio
                total["aditivos"] += int(resultado.get("gravados", 0))
                total["aditivos_sem_contrato_na_hora"] += int(resultado.get("sem_contrato_na_hora", 0))
                total["contratos_refeitos_pelos_aditivos"] += int(resultado.get("contratos_refeitos", 0))
            if so_aditivos:
                total["cidades"] += 1
                diz(f"[tce_mg] {ano_do_membro} {ibge}: {len(aditivos)} aditivos")
                continue
            fechada = {"codigo_ibge_da_cidade": ibge, "ano_do_exercicio": ano_do_membro, "data_do_arquivo": dia,
                       "total_fonte": no_csv}
            fatias = [linhas[i:i + lote] for i in range(0, len(linhas), lote)] or [[]]
            for numero, fatia in enumerate(fatias, start=1):
                argumentos = {"contratos": fatia}
                if numero == len(fatias):
                    argumentos["cidades_fechadas"] = [fechada]
                inicio = time.monotonic()
                resultado = destino.pedir("contratos_do_tribunal.gravar", argumentos)
                gasto = time.monotonic() - inicio
                total["chamadas"] += 1
                total["segundos"] += gasto
                total["contratos"] += int(resultado.get("gravadas", 0))
                total["com_cnpj_do_orgao"] += int(resultado.get("com_cnpj_do_orgao", 0))
            total["cidades"] += 1
            diz(f"[tce_mg] {ano_do_membro} {ibge}: {len(aditivos)} aditivos e {len(linhas)} contratos em "
                f"{len(fatias)} chamadas de contrato")
        if cliente_s3 is not None:
            caminho.unlink(missing_ok=True)
    return total


def espera_da_coleta(agora: dt.datetime, minuto_da_coleta: int = MINUTO_DA_COLETA) -> float:
    """Os segundos que faltam para acabar a pausa da rodada da coleta em que agora cai, ou 0.0 fora dela. A pausa
    começa no minuto_da_coleta de cada quarto de hora e dura PAUSA_NA_COLETA_S (a que passa do quarto continua no
    seguinte)."""
    no_quarto = (agora.minute % 15) * 60 + agora.second + agora.microsecond / 1_000_000
    desde_a_rodada = (no_quarto - minuto_da_coleta * 60) % 900
    return PAUSA_NA_COLETA_S - desde_a_rodada if desde_a_rodada < PAUSA_NA_COLETA_S else 0.0


def comparar(destino, maximo: int = 50000, diz=print, limite: int = MAXIMO_DA_COMPARACAO, pausa: float = 0.0,
             teto_da_fatia: float | None = None, respeita_a_coleta: bool = False,
             minuto_da_coleta: int = MINUTO_DA_COLETA, relogio=time.monotonic, agora=dt.datetime.now,
             dorme=time.sleep) -> dict:
    """Roda a comparação com o Portal em fatias de limite linhas, uma de cada vez, até acabar a fila ou chegar a maximo
    linhas.

    Entre uma fatia e a seguinte espera pausa segundos. Com respeita_a_coleta, não chama a função nos PAUSA_NA_COLETA_S
    segundos de cada rodada da coleta do Portal. Para, sem nova tentativa, na primeira fatia que voltar com erro ou que
    levar mais que teto_da_fatia segundos (o banco lento), com o motivo em parou_por. proxima é a chave da última fatia."""
    if not _inteiro(limite) or not 1 <= limite <= MAXIMO_DA_COMPARACAO:
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_DA_COMPARACAO}")
    total = {"comparadas": 0, **{r: 0 for r in RESULTADOS}, **{r: 0 for r in REGRAS}, "chamadas": 0,
             "proxima": None, "parou_por": None}
    depois_de = ""  # com cursor desde a primeira chamada: a fila anda na ordem da chave, e proxima encadeia as fatias
    while total["comparadas"] < maximo:
        espera = espera_da_coleta(agora(), minuto_da_coleta) if respeita_a_coleta else 0.0
        if espera:
            diz(f"[tce_mg] rodada da coleta do Portal: pausa de {espera:.0f} s")
            dorme(espera)
        inicio = relogio()
        try:
            resultado = destino.pedir("contratos_do_tribunal.comparar_com_o_portal",
                                      {"depois_de": depois_de, "limite": limite})
        except (RuntimeError, subprocess.TimeoutExpired) as erro:
            total["parou_por"] = f"erro na fatia depois de {depois_de}: {str(erro)[:300]}"
            break
        gasto = relogio() - inicio
        total["chamadas"] += 1
        for chave in ("comparadas", *RESULTADOS, *REGRAS):
            total[chave] += int(resultado.get(chave, 0))
        depois_de = resultado.get("proxima")
        total["proxima"] = depois_de
        diz(f"[tce_mg] fatia {total['chamadas']}: {resultado.get('comparadas', 0)} comparadas em {gasto:.1f} s, "
            f"proxima {depois_de}")
        if not depois_de:
            break
        if teto_da_fatia is not None and gasto > teto_da_fatia:
            total["parou_por"] = f"fatia lenta: {gasto:.1f} s, acima de {teto_da_fatia:.1f} s"
            break
        if pausa:
            dorme(pausa)
    diz(f"[tce_mg] comparacao: {json.dumps(total, ensure_ascii=False)}")
    return total

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.tce_mg", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    p1 = sub.add_parser("carregar", help="le os pacotes de um download e grava na nuvem")
    p1.add_argument("origem", help="a pasta dt=AAAA-MM-DD no Mac, ou s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    p1.add_argument("--anos", type=int, nargs="*", default=None)
    p1.add_argument("--cidades", nargs="*", default=None, help="so estes IBGE de 7 digitos")
    p1.add_argument("--so-aditivos", action="store_true",
                    help="grava so os aditivos, sem regravar contrato e sem fechar cidade no progresso")
    p2 = sub.add_parser("comparar", help="compara os contratos ainda nao comparados com o Portal")
    p2.add_argument("--maximo", type=int, default=50000)
    p2.add_argument("--limite", type=int, default=LIMITE_DA_LINHA_DE_COMANDO, help="linhas por chamada, de 1 a 500")
    p2.add_argument("--pausa", type=float, default=PAUSA_ENTRE_FATIAS_S, help="segundos entre uma fatia e a seguinte")
    p2.add_argument("--teto-da-fatia", type=float, default=TETO_DA_FATIA_S,
                    help="para na fatia que levar mais que estes segundos")
    p2.add_argument("--minuto-da-coleta", type=int, default=MINUTO_DA_COLETA, choices=range(15),
                    help="o minuto em que a rodada da coleta do Portal começa em cada quarto de hora")
    p3 = sub.add_parser("aditivos", help="conta os aditivos gravados: com contrato, sem contrato e com data nova")
    p3.add_argument("--data-nova-depois-de", default=None,
                    help="conta tambem os aditivos com data nova depois desta data (AAAA-MM-DD)")
    for p in (p1, p2, p3):
        p.add_argument("--perfil", default=PERFIL)
        p.add_argument("--regiao", default=REGIAO)
        p.add_argument("--funcao", default=FUNCAO)
        p.add_argument("--banco", default=None, help="URL de um banco de teste, para gravar direto sem a nuvem")
    args = parser.parse_args(argv)
    con = None
    if args.banco:
        con = db.conectar("venda", args.banco)
        destino = DestinoBanco(con)
    else:
        destino = DestinoLambda(args.perfil, args.regiao, args.funcao)
    try:
        if args.comando == "carregar":
            total = carregar(args.origem, destino, args.anos, args.cidades, args.perfil, args.regiao,
                             so_aditivos=args.so_aditivos)
        elif args.comando == "aditivos":
            total = destino.pedir("aditivos_do_tribunal.contar", {"data_nova_depois_de": args.data_nova_depois_de})
        else:
            total = comparar(destino, args.maximo, limite=args.limite, pausa=args.pausa,
                             teto_da_fatia=args.teto_da_fatia, respeita_a_coleta=con is None,
                             minuto_da_coleta=args.minuto_da_coleta)
    finally:
        if con is not None:
            con.close()
    print(json.dumps(total, ensure_ascii=False))
    return 1 if total.get("parou_por") else 0


if __name__ == "__main__":
    sys.exit(main())
