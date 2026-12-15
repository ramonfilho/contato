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
   CAMPOS: o contrato (contratos.csv), os aditivos (termoContrato.csv, o maior novo término e a contagem), a rescisão
   (resContrato.csv) e o fornecedor (contContrato.csv, só quando o documento dele é um CNPJ). O signatário e o
   representante ficam de fora. O tipo do órgão vira prefeitura, camara ou outro, e o CNPJ do órgão é preenchido no
   banco, pela tabela orgao (cidade e tipo), na hora de gravar.
3- a carga manda as linhas em lotes de LOTE à operação contratos_do_tribunal.gravar da Lambda banco
   (contato/lambdas/banco.py), cada lote numa transação, dentro do limite de 15 segundos por chamada. Carregar o mesmo
   arquivo de novo atualiza as linhas (a chave é o número sequencial do contrato no Tribunal) e não repete nenhuma. No
   fim de cada cidade a carga manda a cidade fechada, e o banco grava a linha dela em
   progresso_da_leitura_por_data_e_fonte (fonte tce_mg, lista contrato/<ano>, pedaço = o IBGE da cidade).
4- comparar_com_o_portal percorre os contratos ainda não comparados e procura, na publicacao (fonte pncp, etapa
   contrato), o contrato do mesmo órgão (CNPJ) assinado com até 31 dias de diferença, com o valor dentro de 1% (régua
   A, mesmo_valor) ou com o objeto parecido (régua B, mesmo_objeto: pelo menos 5 palavras em comum e metade das
   palavras do texto mais curto). O resultado fica na própria linha: portal_tem, portal_nao_tem ou orgao_sem_cnpj.
   Cada comando da comparação tem um teto no banco (statement_timeout de 10 s, abaixo dos 15 s da função), e a
   transação que grava encerra a sessão que ficar parada esperando o comando seguinte (os tetos estão abaixo).
5- todo contrato gravado vai, na mesma transação, para a tabela comum publicacao, com a fonte tce_mg na linha
   (15/12/2026, palavras do Ramon de 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos,
   diferenciando por fonte."). A tabela do arquivo continua recebendo a linha inteira, com as colunas que só o
   Tribunal tem, e a publicacao recebe as colunas que ela já tinha (levar_para_a_tabela_comum diz qual vai para onde).
   O resultado da comparação com o Portal vai junto para comparacao_do_contrato_com_outra_fonte
   (contato/contrato_entre_fontes.py, migração 0023), que liga a linha do Tribunal à linha do Portal. A operação
   contratos_do_tribunal.levar_para_a_tabela_comum leva, em fatias, os contratos que já estavam na tabela do arquivo
   antes desta mudança, sem reler arquivo nenhum. Todo contrato levado passa, na mesma transação, pela marca de
   produto de toda publicação (contato/marca.py, marcar_as_gravadas): o que casa com um termo do catálogo entra na
   fila da leitura pelo modelo e na situação, como o contrato de qualquer fonte.
6- montar_termos monta, de cada linha do termoContrato.csv, um aditivo, e de cada linha do resContrato.csv, uma
   rescisão, com os campos de contato/termo_do_contrato.py. A carga manda os termos da cidade, antes dos contratos
   dela, à operação termos_do_contrato.gravar, que os grava na tabela termo_do_contrato (migração 0024, 15/12/2026)
   com a fonte na linha, com ou sem o contrato na base. A peça única da ligação (termo_do_contrato.ligar) refaz na
   publicacao o fim pelos aditivos, a contagem de aditivos, se o contrato foi rescindido e a data da rescisão,
   olhando os termos de todos os anos, na gravação dos termos e na gravação do contrato. As colunas
   fim_da_vigencia_pelos_aditivos, quantidade_de_aditivos e rescindido_em da tabela do arquivo continuam com a conta
   de dentro do pacote do mesmo ano, como antes, e não vão mais para a publicacao.
Saída: quantas linhas foram gravadas por lote e por cidade, e o resultado da comparação por contrato.

Linha de comando (no Mac, com o perfil agentes da AWS, que só chama a função):
    python -m contato.tce_mg carregar <pasta ou s3://...> [--anos 2026 2025] [--cidades 3144409 ...] [--perfil agentes]
    python -m contato.tce_mg comparar [--perfil agentes] [--maximo 50000] [--limite 200] [--pausa 2]
                                      [--teto-da-fatia 8]
    python -m contato.tce_mg levar [--perfil agentes] [--maximo 700000] [--limite 500] [--pausa 2] [--teto-da-fatia 8]
                                   [--depois-de <chave>] [--tentativas 8] [--espera 30]
        A fatia acima do teto e a chamada que falha por tempo fazem o levar esperar e seguir, em vez de encerrar. Quando
        ele para, a última linha traz a posição e o comando inteiro de retomada, com --depois-de.
    python -m contato.tce_mg contar [--perfil agentes]
    python -m contato.tce_mg carregar <origem> --so-termos [--anos 2022 ...] [--perfil agentes]
    python -m contato.tce_mg termos [--data-nova-depois-de 2036-12-31] [--perfil agentes]
    Todas aceitam --banco <url> para gravar direto num banco de teste, pelo mesmo código da Lambda (sem a nuvem).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato import contagem_em_fatias
from contato import contrato_entre_fontes, db, termo_do_contrato, um_lote_por_vez
from contato import marca

FONTE = "tce_mg"
FONTE_DO_PORTAL = "pncp"  # a outra fonte da comparação: o Portal Nacional de Contratações Públicas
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
MAXIMO_A_LEVAR = 500         # contratos por chamada de levar_para_a_tabela_comum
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
# A espera do levar (15/12/2026). Em 15/12/2026 a lentidão do banco veio em janelas de minutos (08:46 a 08:48, 10:53 a
# 10:57 e 11:09 a 11:25): a fatia de 500 contratos, que leva 1 s, passou a levar de 7 a 14 s, a função do banco corta a
# chamada em 15 s, e o comando parava na primeira fatia acima do teto e recomeçava do zero. Agora a fatia acima do teto
# e a chamada que falha por tempo fazem o comando esperar e seguir. A espera começa em ESPERA_DO_LEVAR_S, dobra a cada
# fatia lenta ou falha por tempo seguida e para de crescer em TETO_DA_ESPERA_DO_LEVAR_S. Com TENTATIVAS_DO_LEVAR = 8
# as esperas somam 30 + 60 + 120 + 240 + 300 + 300 + 300 = 1.350 s (22 min e 30 s), mais que a janela de 16 minutos,
# a mais longa das três. A fatia que volta dentro do teto zera a conta.
TENTATIVAS_DO_LEVAR = 8
ESPERA_DO_LEVAR_S = 30.0
TETO_DA_ESPERA_DO_LEVAR_S = 300.0
MAXIMO_DO_LEVAR = 700_000
# O que o texto do erro traz quando a chamada falhou por tempo: o limite da função ("Task timed out after 15.00
# seconds", Sandbox.Timedout), a leitura do aws ("Read timeout on endpoint URL") e os tetos do próprio banco
# (QueryCanceled com "statement timeout", LockNotAvailable com "lock timeout"). A comparação é em minúsculas.
SINAIS_DE_FALHA_POR_TEMPO = ("timed out", "timedout", "timeout", "querycanceled", "locknotavailable")
DIAS_DE_TOLERANCIA = 31
TOLERANCIA_DE_VALOR = 0.01
PALAVRAS_EM_COMUM = 5
TIPOS_DO_ORGAO = ("prefeitura", "camara", "outro")
RESULTADOS = ("portal_tem", "portal_nao_tem", "orgao_sem_cnpj")
REGRAS = ("mesmo_valor", "mesmo_objeto")

CAMPOS_TEXTO = ("codigo_do_orgao_na_cidade", "nome_do_orgao", "tipo_do_orgao_no_tribunal", "numero_do_contrato",
                "origem_do_contrato", "tipo_do_processo", "natureza_do_objeto", "tipo_do_instrumento",
                "veiculo_de_publicacao", "cnpj_do_fornecedor", "nome_do_fornecedor")
CAMPOS_DATA = ("assinado_em", "vigencia_inicio", "vigencia_fim", "fim_da_vigencia_pelos_aditivos", "rescindido_em",
               "publicado_em")
CAMPOS_VALOR = ("valor_do_contrato", "valor_empenhado", "valor_pago")
CAMPOS_INTEIRO = ("ano_do_contrato", "quantidade_de_aditivos")
CAMPOS_OBRIGATORIOS = ("numero_sequencial_no_tribunal", "ano_do_exercicio", "codigo_ibge_da_cidade",
                       "numero_sequencial_do_orgao", "tipo_do_orgao", "objeto", "data_do_arquivo")
CAMPOS = (*CAMPOS_OBRIGATORIOS, *CAMPOS_TEXTO, *CAMPOS_DATA, *CAMPOS_VALOR, *CAMPOS_INTEIRO)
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
    fica com a última ocorrência."""
    aditivos: dict[str, dict] = {}
    for termo in csvs.get("termoContrato", []):
        chave = termo.get("seq_contrato", "")
        atual = aditivos.setdefault(chave, {"quantos": 0, "fim": None})
        atual["quantos"] += 1
        fim = _data(termo.get("dat_novo_termino"))
        if fim and (atual["fim"] is None or fim > atual["fim"]):
            atual["fim"] = fim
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
        aditivo = aditivos.get(chave, {"quantos": 0, "fim": None})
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
            "fim_da_vigencia_pelos_aditivos": aditivo["fim"],
            "rescindido_em": rescisoes.get(chave),
            "publicado_em": _data(c.get("dat_publicacao")),
            "valor_do_contrato": _valor(c.get("vlr_contrato")),
            "valor_empenhado": _valor(c.get("vlr_empenhado")),
            "valor_pago": _valor(c.get("vlr_pago")),
            "ano_do_contrato": _inteiro_ou_nulo(c.get("num_ano_contrato")),
            "quantidade_de_aditivos": aditivo["quantos"],
        }
    return list(linhas.values())


def montar_termos(csvs: Mapping[str, Sequence[Mapping[str, str]]], ano: int) -> list[dict]:
    """Os termos de uma cidade, com os campos de termo_do_contrato.CAMPOS e a fonte deste leitor: um aditivo por linha
    do termoContrato.csv e uma rescisão por linha do resContrato.csv. Todo termo entra, com ou sem o contrato dele no
    mesmo zip, e com ou sem data. A data vai como veio, sem teto. O termo repetido fica com a última ocorrência, e a
    linha sem a chave do contrato (ou, no aditivo, sem a chave do aditivo) fica de fora. O texto livre do aditivo
    (dsc_alteracao) não é lido. A chave da rescisão junta o contrato, o número da rescisão e a data, porque o
    seq_rescisao_contrato sozinho se repete entre contratos."""
    vazio = {campo: None for campo in termo_do_contrato.CAMPOS}
    linhas: dict[tuple[str, str], dict] = {}
    for termo in csvs.get("termoContrato", []):
        chave, contrato = termo.get("seq_termo_aditivo", ""), termo.get("seq_contrato", "")
        if not _NUMERO.match(chave) or not _NUMERO.match(contrato):
            continue
        valor = _valor(termo.get("vlr_termo_aditivo"))
        linhas[(termo_do_contrato.ADITIVO, chave)] = {
            **vazio, "fonte": FONTE, "tipo": termo_do_contrato.ADITIVO, "chave_origem": chave,
            "chave_origem_do_contrato": contrato,
            "numero": _texto(termo.get("num_termo_aditivo")),
            "tipo_na_fonte": _texto(termo.get("dsc_tipo_termo")),
            "alteracao_de_valor": _texto(termo.get("dsc_tipo_alteracao")),
            "valor": valor if valor is not None and valor >= 0 else None,
            "assinado_em": _data(termo.get("dat_ass_termo")),
            "novo_fim_da_vigencia": _data(termo.get("dat_novo_termino")),
            "ano_do_arquivo": ano,
        }
    for rescisao in csvs.get("resContrato", []):
        contrato = rescisao.get("seq_contrato", "")
        if not _NUMERO.match(contrato):
            continue
        dia = _data(rescisao.get("dat_rescicao"))
        chave = f"{contrato}/{(rescisao.get('seq_rescisao_contrato') or '').strip() or '0'}/{dia or 'sem-data'}"
        valor = _valor(rescisao.get("vlr_rescisao"))
        linhas[(termo_do_contrato.RESCISAO, chave)] = {
            **vazio, "fonte": FONTE, "tipo": termo_do_contrato.RESCISAO, "chave_origem": chave,
            "chave_origem_do_contrato": contrato,
            "valor": valor if valor is not None and valor >= 0 else None,
            "rescindido_em": dia,
            "ano_do_arquivo": ano,
        }
    return list(linhas.values())


def ler_cidades(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                cidades: Sequence[str] | None = None) -> Iterator[tuple[str, int, list[dict], int, list[dict]]]:
    """Cidade a cidade do pacote de contratos: (ibge, ano, contratos montados, linhas do CSV de contratos, termos
    montados)."""
    quero = set(cidades) if cidades else None
    with zipfile.ZipFile(caminho) as z:
        for ano, ibge, nome in membros(caminho):
            if quero is not None and ibge not in quero:
                continue
            csvs = _csvs_da_cidade(z.read(nome))
            yield (ibge, ano, montar_contratos(csvs, ano, ibge, dia, orgaos), len(csvs.get("contratos", [])),
                   montar_termos(csvs, ano))


def ler_contratos(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                  cidades: Sequence[str] | None = None) -> Iterator[tuple[str, int, list[dict], int]]:
    """Cidade a cidade do pacote de contratos, sem os termos: (ibge, ano, linhas montadas, linhas do CSV de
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
    sobra = sorted(set(item) - set(CAMPOS))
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
    linha["quantidade_de_aditivos"] = linha["quantidade_de_aditivos"] or 0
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


# O contrato do arquivo na tabela comum (15/12/2026). Cada coluna da publicacao recebe a coluna do arquivo que diz a
# mesma coisa, e a coluna da publicacao sem par no arquivo fica vazia (a esfera, o poder, a modalidade, o processo).
# A data de publicação no diário do órgão, que o arquivo traz só com o dia, vai para a publicada_em como veio, no
# formato da coluna (db.dia_em_coluna_de_hora), e quem lê a publicada_em passa a ler a de qualquer fonte. Seis colunas
# que só o arquivo tem ganham lugar na tabela comum desde a migração 0025 (15/12/2026), com nome que serve a qualquer
# fonte: o ano do exercício, a chave do órgão na fonte, a natureza do objeto, o veículo, o valor empenhado e o valor
# pago. A cidade e a UF vêm da tabela municipio, pelo IBGE. A linha levada de novo troca as colunas abaixo e o
# atualizado_em, e o lido_em fica o da primeira vez.
# O fim pelos aditivos, a contagem de aditivos e a rescisão não saem daqui: quem os escreve na publicacao é a peça única
# da ligação (termo_do_contrato.ligar), com os termos de todos os anos, e _levar a chama para os contratos que leva.
_PARA_A_TABELA_COMUM = (
    ("fonte", "%(fonte)s::text"), ("chave_origem", "t.numero_sequencial_no_tribunal"), ("etapa", f"'{ETAPA}'"),
    ("cnpj_orgao", "t.cnpj_do_orgao"), ("orgao", "t.nome_do_orgao"), ("uf", "m.uf"),
    ("ibge", "t.codigo_ibge_da_cidade"), ("municipio", "m.nome"), ("objeto", "t.objeto"),
    ("valor_final", "t.valor_do_contrato"), ("fornecedor_cnpj", "t.cnpj_do_fornecedor"),
    ("fornecedor", "t.nome_do_fornecedor"), ("assinada_em", "t.assinado_em"), ("vigencia_inicio", "t.vigencia_inicio"),
    ("publicada_em", db.dia_em_coluna_de_hora("t.publicado_em")),
    ("vigencia_fim", "t.vigencia_fim"), ("cancelada", "0"), ("tipo", "t.tipo_do_instrumento"),
    ("ano_do_exercicio", "t.ano_do_exercicio"), ("chave_do_orgao_na_fonte", "t.numero_sequencial_do_orgao"),
    ("natureza_do_objeto", "t.natureza_do_objeto"), ("veiculo_de_publicacao", "t.veiculo_de_publicacao"),
    ("valor_empenhado", "t.valor_empenhado"), ("valor_pago", "t.valor_pago"),
    ("lido_em", "%(agora)s::text"), ("atualizado_em", "%(agora)s::text"),
)
_LEVAR = (
    f"INSERT INTO publicacao ({', '.join(coluna for coluna, _ in _PARA_A_TABELA_COMUM)}) "
    f"SELECT {', '.join(origem for _, origem in _PARA_A_TABELA_COMUM)} "
    f"FROM {TABELA} t LEFT JOIN municipio m ON m.ibge = t.codigo_ibge_da_cidade "
    "WHERE t.numero_sequencial_no_tribunal = ANY(%(chaves)s) "
    "ON CONFLICT (fonte, chave_origem) DO UPDATE SET "
    + ", ".join(f"{coluna} = EXCLUDED.{coluna}" for coluna, _ in _PARA_A_TABELA_COMUM
                if coluna not in ("fonte", "chave_origem", "lido_em"))
)
# O resultado da comparação com o Portal, da linha do arquivo para a tabela que liga o mesmo contrato em duas fontes.
_LEVAR_A_COMPARACAO = (
    f"INSERT INTO {contrato_entre_fontes.TABELA} ({', '.join(contrato_entre_fontes.COLUNAS)}) "
    "SELECT %(fonte)s::text, t.numero_sequencial_no_tribunal, %(outra_fonte)s::text, "
    f"CASE t.resultado_da_comparacao_com_o_portal WHEN 'portal_tem' THEN '{contrato_entre_fontes.TEM}' "
    f"WHEN 'portal_nao_tem' THEN '{contrato_entre_fontes.NAO_TEM}' ELSE '{contrato_entre_fontes.ORGAO_SEM_CNPJ}' END, "
    "CASE WHEN t.resultado_da_comparacao_com_o_portal = 'portal_tem' THEN t.publicacao_do_portal_que_corresponde END, "
    "t.regra_que_casou, t.comparado_em "
    f"FROM {TABELA} t WHERE t.numero_sequencial_no_tribunal = ANY(%(chaves)s) "
    "AND t.resultado_da_comparacao_com_o_portal IS NOT NULL AND t.comparado_em IS NOT NULL "
    "ON CONFLICT (fonte, chave_origem, outra_fonte) DO UPDATE SET "
    + ", ".join(f"{coluna} = EXCLUDED.{coluna}" for coluna in contrato_entre_fontes.COLUNAS[3:])
)
_CHAVES_A_LEVAR = (f"SELECT numero_sequencial_no_tribunal FROM {TABELA} WHERE numero_sequencial_no_tribunal > %s "
                   "ORDER BY numero_sequencial_no_tribunal LIMIT %s")


def _levar(con: db.Conexao, cursor: Any, chaves: Sequence[str], agora: str) -> tuple[int, int, dict]:
    """Leva os contratos das chaves, da tabela do arquivo para a publicacao, e o resultado da comparação deles para a
    tabela da ligação, dentro da transação de quem chama. Cada contrato levado passa pela marca de produto de toda
    publicação. Devolve (contratos levados, comparações levadas, o resultado da marca)."""
    parametros = {"fonte": FONTE, "outra_fonte": FONTE_DO_PORTAL, "agora": agora, "chaves": list(chaves)}
    cursor.execute(_LEVAR, parametros)
    levados = cursor.rowcount
    cursor.execute(_LEVAR_A_COMPARACAO, parametros)
    comparacoes = cursor.rowcount
    termo_do_contrato.ligar(cursor, FONTE, chaves, agora)  # o termo que chegou antes do contrato é ligado aqui
    return levados, comparacoes, marca.marcar_as_gravadas(con, cursor, FONTE, chaves, agora)


def levar_para_a_tabela_comum(con: db.Conexao, depois_de: Any = None, limite: Any = None) -> dict:
    """Leva uma fatia dos contratos da tabela do arquivo para a tabela comum publicacao, com a fonte na linha, sem
    reler arquivo nenhum. Serve para os contratos gravados antes de 15/12/2026, quando a gravação ainda não levava.

    depois_de é a chave (numero_sequencial_no_tribunal) da última linha da fatia anterior, e limite é quantos
    contratos (até MAXIMO_A_LEVAR). Levar de novo o mesmo contrato troca a linha, sem repetir. Devolve
    {"levados": n, "comparacoes": m, "marcas": k, "erro_marca": null ou o erro da marca, "proxima": chave ou null
    quando acabou}. Nenhuma linha é apagada."""
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou nulo")
    if limite is not None and (not _inteiro(limite) or not 1 <= limite <= MAXIMO_A_LEVAR):
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_A_LEVAR}")
    limite = limite or MAXIMO_A_LEVAR
    chaves = [linha["numero_sequencial_no_tribunal"]
              for linha in con.execute(_CHAVES_A_LEVAR, (depois_de or "", limite)).fetchall()]
    if not chaves:
        return {"levados": 0, "comparacoes": 0, "marcas": 0, "erro_marca": None, "proxima": None}
    with db.escrever(con), con.cursor() as cursor:
        levados, comparacoes, da_marca = _levar(con, cursor, chaves, db.agora_iso())
    return {"levados": levados, "comparacoes": comparacoes, **da_marca,
            "proxima": chaves[-1] if len(chaves) == limite else None}


# Os aditivos deste leitor que acham o contrato no pacote do mesmo ano e os que só acham em pacote de outro ano. O ano do
# contrato mora na tabela do arquivo, e por isso esta conta fica aqui, e a contagem comum em termo_do_contrato.contar.
_ADITIVOS_POR_ANO = (
    "SELECT COUNT(*) FILTER (WHERE c.ano_do_exercicio = t.ano_do_arquivo) AS no_mesmo_ano, "
    "COUNT(*) FILTER (WHERE c.ano_do_exercicio <> t.ano_do_arquivo) AS em_outro_ano "
    f"FROM {termo_do_contrato.TABELA} t JOIN {TABELA} c ON c.numero_sequencial_no_tribunal = t.chave_origem_do_contrato "
    "WHERE t.fonte = %(fonte)s AND t.tipo = %(tipo)s"
)


def contar_termos(con: db.Conexao, data_nova_depois_de: Any = None, depois_de: Any = None, limite: Any = None) -> dict:
    """Só lê, uma fatia por pedido: a contagem dos termos deste leitor na tabela comum (termo_do_contrato.contar, com
    a fonte dele) e, dos aditivos que acham o contrato, quantos o acham no pacote do mesmo ano e quantos só no de outro
    ano. A conta por ano olha os mesmos termos de cada lote da contagem comum, e `proxima` diz onde o pedido seguinte
    continua."""
    chave = termo_do_contrato.CHAVE
    por_ano = {"no_mesmo_ano": 0, "em_outro_ano": 0}

    def aditivos_do_lote(fatia: contagem_em_fatias.Fatia, antes: tuple | None, depois: tuple) -> None:
        condicoes = [contagem_em_fatias.ate_a_posicao(chave, "t."),
                     *([contagem_em_fatias.depois_da_posicao(chave, "t.")] if antes is not None else [])]
        linha = fatia.ler(_ADITIVOS_POR_ANO + " AND " + " AND ".join(condicoes),
                          {"fonte": FONTE, "tipo": termo_do_contrato.ADITIVO,
                           **contagem_em_fatias.valores_da_posicao("depois", antes),
                           **contagem_em_fatias.valores_da_posicao("ate", depois)})[0]
        for campo in por_ano:
            por_ano[campo] += int(linha[campo] or 0)

    try:
        contagem = termo_do_contrato.contar(con, FONTE, data_nova_depois_de, depois_de, limite, aditivos_do_lote)
    except termo_do_contrato.PedidoInvalido as erro:
        raise PedidoInvalido(str(erro)) from erro
    return {**contagem, "aditivos_com_contrato_no_mesmo_ano": por_ano["no_mesmo_ano"],
            "aditivos_com_contrato_em_outro_ano": por_ano["em_outro_ano"]}


def gravar(con: db.Conexao, contratos: Any, cidades_fechadas: Any = None) -> dict:
    """Grava ou atualiza os contratos numa transação, preenche o CNPJ do órgão pela tabela orgao, leva cada contrato
    para a tabela comum publicacao (com a fonte na linha) e, para cada cidade fechada, grava a linha do progresso.
    Devolve {"gravadas": n, "com_cnpj_do_orgao": m, "na_tabela_comum": p, "marcas": q, "erro_marca": null ou o erro
    da marca, "cidades_fechadas": k}."""
    linhas = conferir(contratos)
    cidades = [_conferir_cidade(numero, item)
               for numero, item in enumerate(_lista("cidades_fechadas", cidades_fechadas or [], MAXIMO_DE_CIDADES), start=1)]
    if not linhas and not cidades:
        return {"gravadas": 0, "com_cnpj_do_orgao": 0, "na_tabela_comum": 0, "marcas": 0, "erro_marca": None,
                "cidades_fechadas": 0}
    agora = db.agora_iso()
    com_cnpj = na_comum = 0
    da_marca: dict = {"marcas": 0, "erro_marca": None}
    with db.escrever(con), con.cursor() as cursor:
        if linhas:
            chaves = [linha["numero_sequencial_no_tribunal"] for linha in linhas]
            cursor.executemany(_GRAVAR, [(*(linha[c] for c in CAMPOS), agora, agora) for linha in linhas])
            cursor.execute(_CNPJ_DO_ORGAO, (chaves,))
            com_cnpj = cursor.rowcount
            na_comum, _, da_marca = _levar(con, cursor, chaves, agora)
        for cidade in cidades:
            total = int(con.execute(_CONTAR_CIDADE, (cidade["codigo_ibge_da_cidade"], cidade["ano_do_exercicio"])).fetchone()["total"])
            con.execute(_GRAVAR_PROGRESSO, (FONTE, LISTA.format(ano=cidade["ano_do_exercicio"]), cidade["codigo_ibge_da_cidade"],
                                            ETAPA, cidade["data_do_arquivo"], cidade["total_fonte"], total, agora, agora))
    return {"gravadas": len(linhas), "com_cnpj_do_orgao": com_cnpj, "na_tabela_comum": na_comum, **da_marca,
            "cidades_fechadas": len(cidades)}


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
        # O mesmo resultado vai para a tabela que liga o contrato das duas fontes (migração 0023), na mesma transação.
        con.execute(_LEVAR_A_COMPARACAO, {"fonte": FONTE, "outra_fonte": FONTE_DO_PORTAL,
                                          "chaves": [linha["numero_sequencial_no_tribunal"] for linha in fila]})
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
            if "errorMessage" in dados:
                # A função morreu antes de montar a resposta dela (o limite de 15 s, por exemplo), e quem responde é o
                # serviço da AWS, com errorMessage e errorType. Sem este ramo o erro saía como "None: None".
                raise RuntimeError(f"{op}: a funcao nao respondeu: {dados.get('errorType')}: "
                                   f"{str(dados.get('errorMessage'))[:300]}")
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
             so_termos: bool = False) -> dict:
    """Lê os pacotes da origem (pasta ou s3://) e grava tudo pelo destino, em lotes. Devolve as contagens. Com
    cliente_s3 (o boto3 do contêiner da carga mensal), a cópia do S3 sai pelo cliente, e cada pacote de contratos
    copiado sai da pasta temporária depois de lido. Os termos de cada cidade (aditivos e rescisões) vão antes dos
    contratos dela, pela operação termos_do_contrato.gravar. Com so_termos só os termos são gravados: nenhum contrato
    é regravado e nenhuma cidade é fechada no progresso (é a carga dos termos sobre contratos que já estão na base)."""
    manifesto = ler_manifesto(origem, perfil, regiao, cliente_s3=cliente_s3)
    dia = data_do_arquivo(origem)
    pacotes = [a for a in manifesto.get("arquivos", []) if a.get("categoria") in ("contrato", "orgao")]
    if anos:
        pacotes = [a for a in pacotes if int(a.get("ano", 0)) in set(anos)]
    orgaos_por_ano: dict[int, dict] = {}
    for a in pacotes:
        if a["categoria"] == "orgao":
            orgaos_por_ano[int(a["ano"])] = ler_orgaos(abrir_pacote(origem, a["nome"], perfil, regiao, cliente_s3=cliente_s3))
    total = {"contratos": 0, "cidades": 0, "chamadas": 0, "segundos": 0.0, "com_cnpj_do_orgao": 0, "termos": 0,
             "termos_sem_contrato_na_hora": 0, "contratos_ligados_pelos_termos": 0}
    for a in sorted((a for a in pacotes if a["categoria"] == "contrato"), key=lambda a: -int(a["ano"])):
        ano = int(a["ano"])
        # O arquivo de órgãos do ano é o certo. Sem ele (2022 a 2024 só têm contratos), vale o mais novo que existir.
        orgaos = orgaos_por_ano.get(ano) or (orgaos_por_ano[max(orgaos_por_ano)] if orgaos_por_ano else {})
        caminho = abrir_pacote(origem, a["nome"], perfil, regiao, cliente_s3=cliente_s3)
        for ibge, ano_do_membro, linhas, no_csv, termos in ler_cidades(caminho, dia, orgaos, cidades):
            for inicio_do_lote in range(0, len(termos), lote):
                inicio = time.monotonic()
                resultado = destino.pedir("termos_do_contrato.gravar",
                                          {"termos": termos[inicio_do_lote:inicio_do_lote + lote]})
                total["chamadas"] += 1
                total["segundos"] += time.monotonic() - inicio
                total["termos"] += int(resultado.get("gravados", 0))
                total["termos_sem_contrato_na_hora"] += int(resultado.get("sem_contrato_na_hora", 0))
                total["contratos_ligados_pelos_termos"] += int(resultado.get("contratos_ligados", 0))
            if so_termos:
                total["cidades"] += 1
                diz(f"[tce_mg] {ano_do_membro} {ibge}: {len(termos)} termos")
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
            diz(f"[tce_mg] {ano_do_membro} {ibge}: {len(termos)} termos e {len(linhas)} contratos em "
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

def falhou_por_tempo(erro: BaseException) -> bool:
    """Diz se a chamada falhou por tempo (o limite da função, a leitura do aws ou um teto do banco), que é a falha que
    o levar espera e repete. Qualquer outro erro encerra a carga na hora."""
    if isinstance(erro, (subprocess.TimeoutExpired, TimeoutError)):
        return True
    texto = str(erro).lower()
    return any(sinal in texto for sinal in SINAIS_DE_FALHA_POR_TEMPO)


def comando_para_retomar(depois_de: str, limite: int, pausa: float, teto_da_fatia: float | None, tentativas: int,
                         espera: float, maximo: int | None = None, opcoes_do_destino: Sequence[str] = ()) -> str:
    """O comando inteiro que retoma o levar da posição depois_de, com as mesmas opções da rodada que parou. Sem
    depois_de (nada andou desde o início da tabela) o comando sai sem --depois-de."""
    partes = ["python", "-m", "contato.tce_mg", "levar"]
    if depois_de:
        partes += ["--depois-de", depois_de]
    partes += ["--limite", str(limite), "--pausa", f"{pausa:g}"]
    if teto_da_fatia is not None:
        partes += ["--teto-da-fatia", f"{teto_da_fatia:g}"]
    partes += ["--tentativas", str(tentativas), "--espera", f"{espera:g}"]
    if maximo is not None:
        partes += ["--maximo", str(maximo)]
    return shlex.join([*partes, *opcoes_do_destino])


def levar(destino, maximo: int = MAXIMO_DO_LEVAR, diz=print, limite: int = MAXIMO_A_LEVAR, pausa: float = 0.0,
          teto_da_fatia: float | None = None, relogio=time.monotonic, dorme=time.sleep, depois_de: str = "",
          tentativas: int = TENTATIVAS_DO_LEVAR, espera: float = ESPERA_DO_LEVAR_S,
          opcoes_do_destino: Sequence[str] = (), agora=dt.datetime.now) -> dict:
    """Leva para a tabela comum, em fatias de limite contratos, uma de cada vez, os contratos que já estão na tabela
    do arquivo, até acabar ou chegar a maximo.

    Entrada: depois_de é a posição em que a rodada começa (a chave impressa como proxima na rodada anterior, ou vazio
    para o início da tabela). O que acontece: a fatia que leva mais que teto_da_fatia segundos já gravou, e o comando
    espera e segue para a seguinte. A chamada que falha por tempo (falhou_por_tempo) não conta como gravada, e o
    comando espera e repete a mesma fatia, o que é seguro porque levar de novo só troca as mesmas linhas. A espera
    começa em espera segundos, dobra a cada fatia lenta ou falha por tempo seguida e não passa de
    TETO_DA_ESPERA_DO_LEVAR_S. A fatia dentro do teto zera a conta. Com tentativas fatias lentas ou falhas seguidas, ou
    com um erro que não é de tempo, a carga para. Saída: o total, com proxima (a posição em que a rodada seguinte
    começa), parou_por (o motivo, ou nulo quando acabou ou chegou a maximo) e retomar_com (o comando inteiro de
    retomada, quando parou). Cada linha do registro sai com o dia e a hora."""
    if not _inteiro(limite) or not 1 <= limite <= MAXIMO_A_LEVAR:
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_A_LEVAR}")
    if not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou vazio para o início")
    if not _inteiro(tentativas) or tentativas < 1:
        raise PedidoInvalido("tentativas tem de ser inteiro a partir de 1")
    if espera < 0:
        raise PedidoInvalido("espera tem de ser zero ou mais segundos")

    def fala(texto: str) -> None:
        diz(f"[tce_mg] {agora():%Y-%m-%d %H:%M:%S} {texto}")

    total = {"levados": 0, "comparacoes": 0, "chamadas": 0, "proxima": depois_de or None, "parou_por": None,
             "retomar_com": None, "comecou_em": agora().isoformat(timespec="seconds"), "terminou_em": None}
    seguidas = 0  # fatias lentas ou falhas por tempo, uma atrás da outra
    while total["levados"] < maximo:
        inicio = relogio()
        try:
            resultado = destino.pedir("contratos_do_tribunal.levar_para_a_tabela_comum",
                                      {"depois_de": depois_de, "limite": limite})
        except Exception as erro:  # noqa: BLE001 - toda falha encerra com a posição e o comando de retomada
            motivo = f"erro na fatia depois de {depois_de}: {str(erro)[:300]}"
            if not falhou_por_tempo(erro):
                total["parou_por"] = motivo
                break
            seguidas += 1
            if seguidas >= tentativas:
                total["parou_por"] = f"{motivo} ({seguidas} fatias lentas ou falhas por tempo seguidas)"
                break
            segundos = min(espera * 2 ** (seguidas - 1), TETO_DA_ESPERA_DO_LEVAR_S)
            fala(f"a chamada falhou por tempo e a fatia depois de {depois_de or 'o inicio'} nao conta como gravada: "
                 f"{str(erro)[:300]}. Espera de {segundos:.0f} s e repete a mesma fatia "
                 f"({seguidas} de {tentativas} seguidas)")
            dorme(segundos)
            continue
        gasto = relogio() - inicio
        total["chamadas"] += 1
        total["levados"] += int(resultado.get("levados", 0))
        total["comparacoes"] += int(resultado.get("comparacoes", 0))
        depois_de = resultado.get("proxima")
        total["proxima"] = depois_de
        fala(f"fatia {total['chamadas']}: {resultado.get('levados', 0)} levados em {gasto:.1f} s, "
             f"proxima {depois_de}")
        if not depois_de:
            break
        if teto_da_fatia is not None and gasto > teto_da_fatia:
            seguidas += 1
            lenta = f"fatia lenta: {gasto:.1f} s, acima de {teto_da_fatia:.1f} s"
            if seguidas >= tentativas:
                total["parou_por"] = f"{lenta} ({seguidas} fatias lentas ou falhas por tempo seguidas)"
                break
            segundos = min(espera * 2 ** (seguidas - 1), TETO_DA_ESPERA_DO_LEVAR_S)
            fala(f"{lenta}. A fatia gravou. Espera de {segundos:.0f} s antes da seguinte "
                 f"({seguidas} de {tentativas} seguidas)")
            dorme(segundos)
            continue
        seguidas = 0
        if pausa:
            dorme(pausa)
    if total["parou_por"]:
        resto = maximo - total["levados"] if maximo != MAXIMO_DO_LEVAR else None
        total["retomar_com"] = comando_para_retomar(depois_de or "", limite, pausa, teto_da_fatia, tentativas, espera,
                                                    resto, opcoes_do_destino)
        fala(f"parou: {total['parou_por']}")
        fala(f"posicao: {'depois da chave ' + depois_de if depois_de else 'o inicio da tabela'}")
        fala(f"para retomar: {total['retomar_com']}")
    total["terminou_em"] = agora().isoformat(timespec="seconds")
    fala(f"tabela comum: {json.dumps(total, ensure_ascii=False)}")
    return total


def _opcoes_do_destino(args: argparse.Namespace) -> list[str]:
    """As opções do destino que entram no comando de retomada. A URL do --banco nunca é impressa, porque pode trazer
    senha: no lugar dela vai um aviso de que é a mesma URL."""
    if args.banco:
        return ["--banco", "<a mesma URL do banco de teste>"]
    opcoes = ["--perfil", args.perfil]
    if args.regiao != REGIAO:
        opcoes += ["--regiao", args.regiao]
    if args.funcao != FUNCAO:
        opcoes += ["--funcao", args.funcao]
    return opcoes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.tce_mg", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    p1 = sub.add_parser("carregar", help="le os pacotes de um download e grava na nuvem")
    p1.add_argument("origem", help="a pasta dt=AAAA-MM-DD no Mac, ou s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    p1.add_argument("--anos", type=int, nargs="*", default=None)
    p1.add_argument("--cidades", nargs="*", default=None, help="so estes IBGE de 7 digitos")
    p1.add_argument("--so-termos", action="store_true",
                    help="grava so os aditivos e as rescisoes, sem regravar contrato e sem fechar cidade no progresso")
    p2 = sub.add_parser("comparar", help="compara os contratos ainda nao comparados com o Portal")
    p2.add_argument("--maximo", type=int, default=50000)
    p2.add_argument("--limite", type=int, default=LIMITE_DA_LINHA_DE_COMANDO, help="linhas por chamada, de 1 a 500")
    p2.add_argument("--pausa", type=float, default=PAUSA_ENTRE_FATIAS_S, help="segundos entre uma fatia e a seguinte")
    p2.add_argument("--teto-da-fatia", type=float, default=TETO_DA_FATIA_S,
                    help="para na fatia que levar mais que estes segundos")
    p2.add_argument("--minuto-da-coleta", type=int, default=MINUTO_DA_COLETA, choices=range(15),
                    help="o minuto em que a rodada da coleta do Portal começa em cada quarto de hora")
    p3 = sub.add_parser("levar", help="leva para a tabela comum os contratos que ja estao na tabela do arquivo")
    p3.add_argument("--maximo", type=int, default=MAXIMO_DO_LEVAR)
    p3.add_argument("--limite", type=int, default=MAXIMO_A_LEVAR, help="contratos por chamada, de 1 a 500")
    p3.add_argument("--pausa", type=float, default=PAUSA_ENTRE_FATIAS_S, help="segundos entre uma fatia e a seguinte")
    p3.add_argument("--teto-da-fatia", type=float, default=TETO_DA_FATIA_S,
                    help="a fatia que levar mais que estes segundos conta como lenta: o comando espera e segue")
    p3.add_argument("--depois-de", default="",
                    help="a chave em que a rodada anterior parou (a proxima impressa), para retomar dali")
    p3.add_argument("--tentativas", type=int, default=TENTATIVAS_DO_LEVAR,
                    help="quantas fatias lentas ou falhas por tempo seguidas a carga aguenta antes de parar")
    p3.add_argument("--espera", type=float, default=ESPERA_DO_LEVAR_S,
                    help="segundos da primeira espera depois de fatia lenta ou falha por tempo (dobra ate 300)")
    p4 = sub.add_parser("contar", help="conta as linhas da tabela comum por fonte, e as comparacoes entre fontes")
    p4.add_argument("--fonte", default=None, help="conta so as linhas desta fonte")
    p5 = sub.add_parser("termos", help="conta os aditivos e as rescisoes gravados: com contrato, sem contrato e com data")
    p5.add_argument("--data-nova-depois-de", default=None,
                    help="conta tambem os aditivos com data nova depois desta data (AAAA-MM-DD)")
    for p in (p4, p5):
        p.add_argument("--lote", type=int, default=None, help="linhas por leitura em cada fatia da contagem")
    for p in (p1, p2, p3, p4, p5):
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
                             so_termos=args.so_termos)
        elif args.comando == "termos":
            total = contagem_em_fatias.somar_as_fatias(
                destino.pedir, "contratos_do_tribunal.contar_termos",
                {"data_nova_depois_de": args.data_nova_depois_de, **({"limite": args.lote} if args.lote else {})},
                diz=contagem_em_fatias.andamento_na_saida_de_erro)
        elif args.comando == "levar":
            total = levar(destino, args.maximo, limite=args.limite, pausa=args.pausa, teto_da_fatia=args.teto_da_fatia,
                          depois_de=args.depois_de, tentativas=args.tentativas, espera=args.espera,
                          opcoes_do_destino=_opcoes_do_destino(args))
        elif args.comando == "contar":
            total = contagem_em_fatias.somar_as_fatias(
                destino.pedir, "contratos.contar_por_fonte",
                {**({"fonte": args.fonte} if args.fonte else {}), **({"limite": args.lote} if args.lote else {})},
                diz=contagem_em_fatias.andamento_na_saida_de_erro)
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
