"""Os contratos do arquivo do Tribunal de Contas de Minas, na nuvem (migração 0019, 12/12/2026).

Entrada: a pasta de um download do Tribunal (contato/jobs/tce_download.py), no Mac (~/sistemas/venda/tce_mg/dt=AAAA-MM-DD/)
ou no S3 (s3://carga-mapa-<conta>/bruto/tce_mg/dt=AAAA-MM-DD/), com o manifesto.json e os pacotes
SICOM.<ano>.todos_municipios.contrato.zip e SICOM.<ano>.todos_municipios.orgao.zip. Cada pacote é um zip do estado
com um zip por cidade (853), e dentro dele os CSVs do SICOM, separados por ponto e vírgula, em UTF-8, com as datas
em AAAAMMDD. O CSV é lido sem tratar aspas (csv.QUOTE_NONE): a aspa dupla aparece dentro do objeto de alguns
contratos, e a leitura com aspas emendava linhas (35 das 24.830 linhas de 2026 da amostra de 11/12/2026 sumiam).
O que acontece:
1- ler_orgaos lê, do pacote de órgãos, o nome e o tipo de cada órgão (orgao.csv) e as unidades de cada um, as
   secretarias (orgaoUnidade.csv, desde 18/12/2026). O arquivo orgaoResp.csv, que traz pessoas, nunca é aberto.
2- ler_contratos percorre o pacote de contratos cidade a cidade e monta, de cada contrato, a linha com os campos de
   CAMPOS: o contrato (contratos.csv), os aditivos (termoContrato.csv, o maior novo término e a contagem), a rescisão
   (resContrato.csv), a unidade que assinou (o cod_unidade do contrato, completado com zeros até 5 dígitos e casado com o
   cadastro de unidades do mesmo órgão: unidade_codigo e unidade) e o fornecedor (contContrato.csv, só quando o documento dele é um CNPJ). O signatário e o
   representante ficam de fora. O tipo do órgão vira prefeitura, camara ou outro, e o CNPJ do órgão é preenchido no
   banco, pela tabela orgao (cidade e tipo), na hora de gravar.
3- a carga manda as linhas em lotes de LOTE à operação contratos_do_tribunal.gravar da Lambda banco
   (contato/lambdas/banco.py), cada lote numa transação, dentro do limite de 15 segundos por chamada. Carregar o mesmo
   arquivo de novo atualiza as linhas (a chave é o número sequencial do contrato no Tribunal) e não repete nenhuma. No
   fim de cada cidade a carga manda a cidade fechada, e o banco grava a linha dela em
   progresso_da_leitura_por_data_e_fonte (fonte tce_mg, lista contrato/<ano>, pedaço = o IBGE da cidade).
4- a comparação com o Portal saiu deste leitor em 15/12/2026. Quem compara é a peça única de
   contato/comparacao_entre_fontes.py, que serve qualquer par de fontes, lê os dois lados na tabela comum publicacao e
   grava o resultado só em comparacao_do_contrato_com_outra_fonte. Aqui ficou o comando comparar da linha de comando,
   que chama a operação contratos.comparar_entre_fontes com o par deste leitor, uma fatia por vez: sem opção, só os
   contratos suspeitos de produto nosso (os de contrato_potencial), e com --com-o-resto também o resto do arquivo,
   depois dos suspeitos. As quatro colunas da comparação na tabela do arquivo guardam o resultado de 12 e 13/12/2026
   e não são mais escritas.
5- todo contrato gravado vai, na mesma transação, para a tabela comum publicacao, com a fonte tce_mg na linha
   (15/12/2026, palavras do Ramon de 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos,
   diferenciando por fonte."). A tabela do arquivo continua recebendo a linha inteira, com as colunas que só o
   Tribunal tem, e a publicacao recebe as colunas que ela já tinha (levar_para_a_tabela_comum diz qual vai para onde).
   A operação contratos_do_tribunal.levar_para_a_tabela_comum leva, em fatias, os contratos que já estavam na tabela
   do arquivo antes desta mudança, sem reler arquivo nenhum, e só ela leva o resultado antigo da comparação (o de 12
   e 13/12/2026) para comparacao_do_contrato_com_outra_fonte, sem trocar o resultado que já estiver lá. A gravação
   da carga não copia mais esse resultado. Todo contrato levado passa, na mesma transação, pela marca de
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
7- ler_aditivos_sem_contrato acha, com os pacotes de todos os anos abertos, os aditivos cujo contrato não está em
   nenhum deles (16/12/2026, palavras do Ramon: "Então precisa contar. Precisamos ter aditivos contando como contratos
   ativos."). No arquivo de 11/12/2026 são 146.191 dos 535.984 aditivos, de 43.870 contratos. A pasta de um download
   pode ter só uma parte dos anos, e cada ano é lido da pasta mais nova que o tem, entre as que estão no mesmo lugar.
   Dois caminhos:
   a) o contrato está no arquivo com outra chave. A identidade dele é o órgão, o número, o ano e o dia da assinatura,
      que o aditivo também traz. O aditivo e a rescisão vão com a chave que o arquivo dá ao contrato, e o contrato
      ganha a maior data sem contar duas vezes.
   b) o contrato não está no arquivo. Quando a maior data nova é de hoje em diante, ele vai à operação
      termos_do_contrato.gravar_contratos_sem_o_original, depois dos termos, com o órgão, o dia da assinatura e o
      texto dos aditivos (dsc_alteracao) e dos itens deles (itemTrmContrato.csv). Quem decide se ele conta e quem
      grava é contato/termo_do_contrato.py, que serve qualquer fonte.
8- com so_o_que_mudou (16/12/2026, a carga da nuvem, contato/jobs/carga_fonte_fechada.py), a carga compara cada contrato
   e cada termo do arquivo com o que já está no banco, que veio do último arquivo carregado, e grava só o novo e o
   diferente. A cidade que já entrou com a data da pasta, ou com uma mais nova, nem é comparada, e por isso a carga que
   parou no meio continua de onde parou e a pasta antiga nunca troca o dado novo. O contrato que some do arquivo fica no
   banco, porque nenhuma carga apaga linha. O item 7 roda também nesse modo, com os termos dos contratos de outra
   chave comparados como os outros.
9- a apostila (apostContrato.csv, 23/12/2026) é o terceiro tipo de termo do item 6, com a data, o tipo, o valor e a
   descrição, e nunca muda o contrato. A carga a manda com os outros termos da cidade, e com so_o_que_mudou vai só a
   nova e a diferente. As apostilas dos arquivos que já entraram vão pelo comando apostilas (carregar_apostilas), em
   lotes com pausa, com as cidades pedidas primeiro.
Saída: quantas linhas foram gravadas por lote e por cidade, e o resultado da comparação por contrato.

Linha de comando (no Mac, com o perfil agentes da AWS, que só chama a função):
    python -m contato.tce_mg carregar <pasta ou s3://...> [--anos 2026 2025] [--cidades 3144409 ...] [--perfil agentes]
    python -m contato.tce_mg comparar [--perfil agentes] [--maximo 50000] [--limite 200] [--pausa 2]
                                      [--teto-da-fatia 8]
    python -m contato.tce_mg levar [--perfil agentes] [--maximo 700000] [--limite 500] [--pausa 2] [--teto-da-fatia 8]
                                   [--depois-de <chave>] [--tentativas 8] [--espera 30]
        A fatia acima do teto e a chamada que falha por tempo fazem o levar esperar e seguir, em vez de encerrar. Quando
        ele para, a última linha traz a posição e o comando inteiro de retomada, com --depois-de.
    python -m contato.tce_mg preencher-unidade <pasta ou s3://...> --cidades 3118601 [--lote 500] [--pausa 2]
        Preenche a unidade dos contratos que ja estavam na tabela do arquivo sem ela, so das cidades pedidas (--cidades e
        obrigatorio). Para no lote lento (mais de 8 s) ou na falha. Rodar de novo recomeca sem perder nada.
    python -m contato.tce_mg contar [--perfil agentes]
    python -m contato.tce_mg carregar <origem> --so-termos [--anos 2022 ...] [--perfil agentes]
    python -m contato.tce_mg aditivos-sem-contrato <origem> [--cidades 3144409 ...] [--perfil agentes]
        Só o item 7, para a base em que os contratos e os termos do mesmo arquivo já entraram. A carga já o faz.
    python -m contato.tce_mg apostilas <pasta ou s3://...> [--cidades 3118601] [--lote 500] [--pausa 2]
        Grava as apostilas dos arquivos que ja entraram, de todos os anos, sem regravar contrato, aditivo nem rescisao.
        Para no lote lento (mais de 8 s) ou na falha. Rodar de novo recomeca sem perder nada, e grava 0 no fim.
    python -m contato.tce_mg termos [--data-nova-depois-de 2036-12-31] [--perfil agentes]
    Todas aceitam --banco <url> para gravar direto num banco de teste, pelo mesmo código da Lambda (sem a nuvem).
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import functools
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
from typing import Any, NamedTuple

from contato import contagem_em_fatias
from contato import contrato_entre_fontes, db, termo_do_contrato, um_lote_por_vez
from contato import fonte_fechada
from contato import marca
from contato import comparacao_entre_fontes
from contato.envio_de_fonte_fechada import S3PeloAws

FONTE = "tce_mg"
FONTE_DO_PORTAL = "pncp"  # a outra fonte do par deste leitor em comparacao_entre_fontes.PARES: o Portal Nacional
OPERACAO_DA_COMPARACAO = "contratos.comparar_entre_fontes"
TABELA = "contrato_do_tribunal_de_contas_de_minas"
LISTA = "contrato/{ano}"
ETAPA = "contrato"
FUNCAO = "contato-venda-banco"
PERFIL = "agentes"
REGIAO = "us-east-1"
LOTE = 200               # linhas por chamada da Lambda: 200 linhas com objeto longo ficam bem abaixo dos 15 segundos
MAXIMO_POR_PEDIDO = 500  # o teto que a Lambda aceita num pedido
MAXIMO_DE_CIDADES = 100
MAXIMO_DA_COMPARACAO = comparacao_entre_fontes.MAXIMO_POR_CHAMADA
MAXIMO_A_LEVAR = 500         # contratos por chamada de levar_para_a_tabela_comum
# Os tetos da comparação no banco moram em contato/comparacao_entre_fontes.py desde 15/12/2026.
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
TIPOS_DO_ORGAO = ("prefeitura", "camara", "outro")
# Os CSVs do zip de uma cidade que cada leitura abre, pelo nome curto. O orgaoResp, que traz pessoas, nunca entra. Os
# itens do contrato (itemContrato, o maior arquivo) ficam fora, e os itens do aditivo só são lidos para o contrato que
# não está no arquivo, porque ali eles são o único texto que diz o que foi contratado.
APOSTILAS = "apostContrato"
CSVS_DA_CARGA = ("contratos", "termoContrato", "resContrato", APOSTILAS, "contContrato", "orgao")
CSVS_DOS_ORGAOS = ("orgao", "orgaoUnidade")  # o nome do órgão e o cadastro das unidades dele (as secretarias)
CODIGO_DA_UNIDADE = 5  # o cadastro escreve cod_unidade com 5 dígitos, e o contrato com 4 ou 5 (1131 e 01131)
CSVS_DOS_TERMOS = ("contratos", "termoContrato", "resContrato", APOSTILAS)
ITENS_DO_ADITIVO = "itemTrmContrato"

CAMPOS_TEXTO = ("codigo_do_orgao_na_cidade", "nome_do_orgao", "tipo_do_orgao_no_tribunal", "numero_do_contrato",
                "origem_do_contrato", "tipo_do_processo", "natureza_do_objeto", "tipo_do_instrumento",
                "veiculo_de_publicacao", "cnpj_do_fornecedor", "nome_do_fornecedor", "unidade_codigo", "unidade")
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
_LETRA_OU_NUMERO = re.compile(r"[^\W_]")
_MEMBRO = re.compile(r"^SICOM\.(\d{4})\.(\d{7})\.(contrato|orgao)\.zip$")
_MANIFESTO_DE_UMA_PASTA = re.compile(r"/dt=\d{4}-\d{2}-\d{2}/" + re.escape(fonte_fechada.MANIFESTO) + "$")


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
    contêiner da carga na nuvem, contato/jobs/carga_fonte_fechada.py), e pelo `aws s3 cp` com o perfil quando não vem (o
    Mac, onde o boto3 não está)."""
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


# A conferência do que já entrou. A procura dos downloads no S3 saiu daqui em 16/12/2026, porque ela vale para qualquer
# fonte fechada (contato/fonte_fechada.py, downloads_completos).
_CIDADES_EM_DIA = "SELECT pedaco FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = %s AND lista = %s AND dia >= %s"


def cidades_em_dia(con: db.Conexao, ano: int, dia: str) -> set[str]:
    """O IBGE de cada cidade cujo arquivo daquele ano já entrou com a data `dia` ou com uma mais nova. Cada cidade
    carregada grava a linha dela no progresso, com a data da pasta (gravar, cidades_fechadas)."""
    return {linha["pedaco"] for linha in con.execute(_CIDADES_EM_DIA, (FONTE, LISTA.format(ano=ano), dia)).fetchall()}


def pacote_em_dia(con: db.Conexao, pacote: Mapping, dia: str) -> bool:
    """True quando todas as cidades do pacote de contratos estão em dia. O campo membros, que o manifesto traz, é o
    número de zips de cidade do pacote."""
    return 0 < int(pacote.get("membros", 0)) <= len(cidades_em_dia(con, int(pacote["ano"]), dia))


def ja_carregado(con: db.Conexao, dia: str, manifesto: Mapping) -> bool:
    """True quando cada pacote de contratos do manifesto já entrou inteiro, com a data `dia` ou com uma mais nova. A pasta
    antiga cujos anos uma pasta mais nova já trouxe conta como carregada."""
    pacotes = [a for a in manifesto.get("arquivos", []) if a.get("categoria") == "contrato"]
    return bool(pacotes) and all(pacote_em_dia(con, pacote, dia) for pacote in pacotes)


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


def _csvs_da_cidade(dados: bytes, quero: Sequence[str] = CSVS_DA_CARGA) -> dict[str, list[dict[str, str]]]:
    """Os CSVs do zip de uma cidade que estão em quero, pelo nome curto. Nenhum outro é aberto."""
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
    """O nome, o tipo e as unidades de cada órgão, pela cidade e pelo número sequencial do órgão, do pacote de órgãos de
    um ano. As unidades (secretarias) vêm do orgaoUnidade.csv, em "unidades": {código de 5 dígitos: nome}. O cadastro
    traz uma linha por unidade e subunidade em cada mês, e vale o nome da última linha do código."""
    orgaos: dict[tuple[str, str], dict[str, Any]] = {}
    with zipfile.ZipFile(caminho) as z:
        for _, ibge, nome in membros(caminho):
            csvs = _csvs_da_cidade(z.read(nome), CSVS_DOS_ORGAOS)
            for linha in csvs.get("orgao", []):
                orgaos[(ibge, linha.get("seq_orgao", ""))] = {
                    "nome": linha.get("nom_orgao", ""), "tipo": linha.get("tipo_orgao", ""), "unidades": {},
                }
            for linha in csvs.get("orgaoUnidade", []):
                orgao = orgaos.get((ibge, linha.get("seq_orgao", "")))
                codigo, unidade = _codigo_da_unidade(linha.get("cod_unidade")), _texto(linha.get("dsc_unidade"))
                if orgao is not None and codigo and unidade:
                    orgao["unidades"][codigo] = unidade
    return orgaos


def _codigo_da_unidade(texto: str | None) -> str | None:
    """O código da unidade como o cadastro escreve: só dígitos, completado com zeros à esquerda até 5. None sem código."""
    digitos = re.sub(r"\D", "", texto or "")
    return digitos.zfill(CODIGO_DA_UNIDADE) if digitos else None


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
        unidade_codigo = _codigo_da_unidade(c.get("cod_unidade"))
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
            "unidade_codigo": unidade_codigo,
            "unidade": (orgao.get("unidades") or {}).get(unidade_codigo) if unidade_codigo else None,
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


def montar_termos(csvs: Mapping[str, Sequence[Mapping[str, str]]], ano: int,
                  outra_chave: Mapping[str, str] | None = None) -> list[dict]:
    """Os termos de uma cidade, com os campos de termo_do_contrato.CAMPOS e a fonte deste leitor: um aditivo por linha
    do termoContrato.csv, uma rescisão por linha do resContrato.csv e uma apostila por linha do apostContrato.csv. Todo termo entra, com ou sem o contrato dele no
    mesmo zip, e com ou sem data. A data vai como veio, sem teto. O termo repetido fica com a última ocorrência, e a
    linha sem a chave do contrato (ou, no aditivo, sem a chave do aditivo) fica de fora. O texto livre do aditivo
    (dsc_alteracao) não vai no termo: quem lê é ler_aditivos_sem_contrato. A chave da rescisão junta o contrato, o
    número da rescisão e a data, porque o seq_rescisao_contrato sozinho se repete entre contratos. outra_chave diz, do
    contrato que o termo cita, a chave que o arquivo dá a ele, e só a ligação ao contrato muda: a chave do termo
    continua a mesma."""
    vazio = {campo: None for campo in termo_do_contrato.CAMPOS}
    outra_chave = outra_chave or {}
    linhas: dict[tuple[str, str], dict] = {}
    for termo in csvs.get("termoContrato", []):
        chave, contrato = termo.get("seq_termo_aditivo", ""), termo.get("seq_contrato", "")
        if not _NUMERO.match(chave) or not _NUMERO.match(contrato):
            continue
        valor = _valor(termo.get("vlr_termo_aditivo"))
        linhas[(termo_do_contrato.ADITIVO, chave)] = {
            **vazio, "fonte": FONTE, "tipo": termo_do_contrato.ADITIVO, "chave_origem": chave,
            "chave_origem_do_contrato": outra_chave.get(contrato, contrato),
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
            "chave_origem_do_contrato": outra_chave.get(contrato, contrato),
            "valor": valor if valor is not None and valor >= 0 else None,
            "rescindido_em": dia,
            "ano_do_arquivo": ano,
        }
    for apostila in csvs.get(APOSTILAS, []):
        chave, contrato = apostila.get("seq_apostilamento", ""), apostila.get("seq_contrato", "")
        if not _NUMERO.match(chave) or not _NUMERO.match(contrato):
            continue
        linhas[(termo_do_contrato.APOSTILA, chave)] = {
            **vazio, "fonte": FONTE, "tipo": termo_do_contrato.APOSTILA, "chave_origem": chave,
            "chave_origem_do_contrato": outra_chave.get(contrato, contrato),
            "numero": _texto(apostila.get("num_apostilamento")),
            "tipo_na_fonte": _texto(apostila.get("dsc_tipo_apost")),
            "alteracao_de_valor": _texto(apostila.get("dsc_tipo_alteracao")),
            "descricao": _texto(apostila.get("dsc_alteracao")),
            "valor": _valor(apostila.get("vlr_apostilamento")),
            "assinado_em": _data(apostila.get("dat_apostilamento")),
            "ano_do_arquivo": ano,
        }
    return list(linhas.values())


def ler_cidades(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                cidades: Sequence[str] | None = None, outra_chave: Mapping[str, str] | None = None,
                ) -> Iterator[tuple[str, int, list[dict], int, list[dict]]]:
    """Cidade a cidade do pacote de contratos: (ibge, ano, contratos montados, linhas do CSV de contratos, termos
    montados). outra_chave é o de montar_termos."""
    quero = set(cidades) if cidades else None
    with zipfile.ZipFile(caminho) as z:
        for ano, ibge, nome in membros(caminho):
            if quero is not None and ibge not in quero:
                continue
            csvs = _csvs_da_cidade(z.read(nome))
            yield (ibge, ano, montar_contratos(csvs, ano, ibge, dia, orgaos), len(csvs.get("contratos", [])),
                   montar_termos(csvs, ano, outra_chave))


def ler_contratos(caminho: Path, dia: str, orgaos: Mapping[tuple[str, str], Mapping[str, str]],
                  cidades: Sequence[str] | None = None) -> Iterator[tuple[str, int, list[dict], int]]:
    """Cidade a cidade do pacote de contratos, sem os termos: (ibge, ano, linhas montadas, linhas do CSV de
    contratos)."""
    for ibge, ano, linhas, no_csv, _ in ler_cidades(caminho, dia, orgaos, cidades):
        yield ibge, ano, linhas, no_csv


class AditivosSemContrato(NamedTuple):
    """O que ler_aditivos_sem_contrato achou."""

    outra_chave: dict[str, str]  # a chave que o aditivo cita, e a chave que o arquivo dá ao mesmo contrato
    termos: list[dict]           # os aditivos, as rescisões e as apostilas desses contratos, já com a chave do arquivo
    contratos: list[dict]        # os contratos que não estão no arquivo, com data nova de hoje em diante


def _identidade(linha: Mapping[str, str]) -> tuple[str, str, str, str] | None:
    """O que diz qual é o contrato, no CSV dos contratos e no dos aditivos: o órgão, o número sem os zeros da frente, o
    ano do contrato e o dia da assinatura. None quando falta um dos quatro.

    Medido no arquivo de 11/12/2026: entre os 389.793 aditivos cujo contrato está no arquivo com a mesma chave, a
    identidade acha um contrato só em 386.231, e é o certo em 386.200."""
    partes = (linha.get("seq_orgao", ""), linha.get("num_contrato", "").lstrip("0"), linha.get("num_ano_contrato", ""),
              _data(linha.get("dat_assinatura")) or "")
    return partes if all(partes) else None


def _montar_contrato_do_aditivo(chave: str, ibge: str, termos: Sequence[Mapping[str, str]],
                                itens: Mapping[str, Sequence[str]],
                                orgaos_por_ano: Mapping[int, Mapping[tuple[str, str], Mapping[str, str]]]) -> dict:
    """O contrato que não está no arquivo, com o que os aditivos dizem dele, nos campos de
    termo_do_contrato.CAMPOS_DO_CONTRATO. O texto junta os itens e a descrição de cada aditivo, do mais novo ao mais
    velho, sem repetir trecho e sem o trecho que não tem letra nem número. O órgão sai do arquivo de órgãos mais novo
    que o tiver."""
    do_mais_novo = sorted(termos, reverse=True,
                          key=lambda termo: (_data(termo.get("dat_ass_termo")) or "", int(termo["seq_termo_aditivo"])))
    trechos = [trecho for termo in do_mais_novo
               for trecho in (*itens.get(termo["seq_termo_aditivo"], ()), termo.get("dsc_alteracao", ""))]
    do_orgao = (ibge, do_mais_novo[0].get("seq_orgao", ""))
    orgao = next((orgaos_por_ano[ano][do_orgao] for ano in sorted(orgaos_por_ano, reverse=True)
                  if do_orgao in orgaos_por_ano[ano]), {})
    return {
        "fonte": FONTE, "chave_origem": chave, "ibge": ibge, "orgao": _texto(orgao.get("nome")),
        "tipo_do_orgao": tipo_do_orgao(orgao.get("tipo")),
        "objeto": " | ".join(dict.fromkeys(trecho for trecho in trechos if _LETRA_OU_NUMERO.search(trecho))) or None,
        "assinada_em": next((dia for termo in do_mais_novo if (dia := _data(termo.get("dat_assinatura")))), None),
    }


def ler_aditivos_sem_contrato(pacotes: Sequence[tuple[int, Path]],
                              orgaos_por_ano: Mapping[int, Mapping[tuple[str, str], Mapping[str, str]]],
                              cidades: Sequence[str] | None = None, hoje: dt.date | None = None) -> AditivosSemContrato:
    """Os aditivos cujo contrato não está no arquivo com a chave que eles citam (item 7 do cabeçalho).

    Entrada: os pacotes de contratos de todos os anos, porque 273.052 aditivos do arquivo de 11/12/2026 só acham o
    contrato no pacote de outro ano. Com um pacote a menos, o aditivo de contrato daquele ano pareceria sem contrato.
    O que acontece, uma cidade por vez: a procura pela chave e, quando ela não acha, pela identidade, que só vale quando
    acha um contrato só. O contrato que o arquivo repete com a mesma identidade fica com a chave do pacote mais novo, e
    no arquivo de 11/12/2026 nenhum dos contratos achados pela identidade se repete. Os itens dos aditivos só são lidos
    na cidade que tem contrato a entregar.
    Saída: AditivosSemContrato. O corte pela data de hoje só evita mandar os contratos que o banco recusaria, e quem
    decide se o contrato conta é contato/termo_do_contrato.py."""
    quero, de_hoje = set(cidades) if cidades else None, (hoje or dt.datetime.now(db.FUSO).date()).isoformat()
    achados = AditivosSemContrato({}, [], [])
    with contextlib.ExitStack() as abertos:
        por_cidade: dict[str, list[tuple[int, zipfile.ZipFile, str]]] = {}
        for _, caminho in sorted(pacotes, key=lambda item: item[0]):
            pacote = abertos.enter_context(zipfile.ZipFile(caminho))
            for ano, ibge, nome in membros(caminho):
                if quero is None or ibge in quero:
                    por_cidade.setdefault(ibge, []).append((ano, pacote, nome))
        for ibge in sorted(por_cidade):
            zips = [(ano, pacote.read(nome)) for ano, pacote, nome in por_cidade[ibge]]
            lidos = [(ano, _csvs_da_cidade(dados, CSVS_DOS_TERMOS)) for ano, dados in zips]
            por_chave = {linha["seq_contrato"]: linha for _, csvs in lidos for linha in csvs.get("contratos", [])
                         if _NUMERO.match(linha.get("seq_contrato", ""))}
            por_identidade = {_identidade(linha): chave for chave, linha in por_chave.items()}
            sem_contrato: dict[str, dict[str, dict[str, str]]] = {}
            for _, csvs in lidos:
                for termo in csvs.get("termoContrato", []):
                    contrato, aditivo = termo.get("seq_contrato", ""), termo.get("seq_termo_aditivo", "")
                    if contrato not in por_chave and _NUMERO.match(contrato) and _NUMERO.match(aditivo):
                        sem_contrato.setdefault(contrato, {})[aditivo] = termo
            outra_chave, a_entregar = {}, {}
            for contrato, termos in sem_contrato.items():
                no_arquivo = {por_identidade[quem] for quem in map(_identidade, termos.values())
                              if quem is not None and quem in por_identidade}
                if len(no_arquivo) == 1:
                    outra_chave[contrato] = no_arquivo.pop()
                elif max(_data(termo.get("dat_novo_termino")) or "" for termo in termos.values()) >= de_hoje:
                    a_entregar[contrato] = list(termos.values())
            if outra_chave:
                achados.outra_chave.update(outra_chave)
                for ano, csvs in lidos:
                    so_deles = {nome: [linha for linha in csvs.get(nome, [])
                                       if linha.get("seq_contrato") in outra_chave]
                                for nome in ("termoContrato", "resContrato", APOSTILAS)}
                    achados.termos.extend(montar_termos(so_deles, ano, outra_chave))
            if a_entregar:
                itens: dict[str, list[str]] = {}
                for _, dados in zips:
                    for item in _csvs_da_cidade(dados, (ITENS_DO_ADITIVO,)).get(ITENS_DO_ADITIVO, []):
                        if item.get("seq_contrato") in a_entregar:
                            itens.setdefault(item.get("seq_termo_aditivo", ""), []).append(item.get("dsc_item", ""))
                achados.contratos.extend(_montar_contrato_do_aditivo(contrato, ibge, termos, itens, orgaos_por_ano)
                                         for contrato, termos in a_entregar.items())
    return achados


def contrato_no_arquivo(origem: str, linha: Mapping) -> dict | None:
    """O contrato como o arquivo traz, com os nomes de coluna da tabela comum, ou None quando ele não está no arquivo.
    linha é a linha dele em publicacao, e dela saem a chave, a cidade e o ano, para abrir só o zip daquela cidade. É a
    parte deste leitor na prova que segue um contrato até a lista alvo (contato/prova_de_fonte_fechada.py)."""
    dia, ano = data_do_arquivo(origem), int(linha["ano_do_exercicio"])
    for pacote in ler_manifesto(origem)["arquivos"]:
        if pacote.get("categoria") != "contrato" or int(pacote["ano"]) != ano:
            continue
        for _, _, contratos, _ in ler_contratos(abrir_pacote(origem, pacote["nome"]), dia, {}, [linha["ibge"]]):
            for contrato in contratos:
                if contrato["numero_sequencial_no_tribunal"] == linha["chave_origem"]:
                    return {"objeto": contrato["objeto"], "assinada_em": contrato["assinado_em"],
                            "vigencia_inicio": contrato["vigencia_inicio"], "vigencia_fim": contrato["vigencia_fim"],
                            "valor_final": contrato["valor_do_contrato"]}
    return None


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
    ("unidade_codigo", "t.unidade_codigo"), ("unidade", "t.unidade"),
    ("lido_em", "%(agora)s::text"), ("atualizado_em", "%(agora)s::text"),
)
# A unidade (a secretaria, 18/12/2026) vazia no arquivo não apaga a que a linha da publicacao já tem.
_SO_PREENCHE = ("unidade_codigo", "unidade")
_LEVAR = (
    f"INSERT INTO publicacao ({', '.join(coluna for coluna, _ in _PARA_A_TABELA_COMUM)}) "
    f"SELECT {', '.join(origem for _, origem in _PARA_A_TABELA_COMUM)} "
    f"FROM {TABELA} t LEFT JOIN municipio m ON m.ibge = t.codigo_ibge_da_cidade "
    "WHERE t.numero_sequencial_no_tribunal = ANY(%(chaves)s) "
    "ON CONFLICT (fonte, chave_origem) DO UPDATE SET "
    + ", ".join(f"{coluna} = COALESCE(EXCLUDED.{coluna}, publicacao.{coluna})" if coluna in _SO_PREENCHE
                else f"{coluna} = EXCLUDED.{coluna}" for coluna, _ in _PARA_A_TABELA_COMUM
                if coluna not in ("fonte", "chave_origem", "lido_em"))
)
# O resultado antigo da comparação com o Portal (o de 12 e 13/12/2026, gravado na linha do arquivo), levado para a
# tabela que liga o mesmo contrato em duas fontes. Só a operação levar_para_a_tabela_comum roda este comando, e ele
# nunca troca a linha que já existe: o resultado que a peça única gravou (contato/comparacao_entre_fontes.py) fica.
_LEVAR_A_COMPARACAO = (
    f"INSERT INTO {contrato_entre_fontes.TABELA} ({', '.join(contrato_entre_fontes.COLUNAS)}) "
    "SELECT %(fonte)s::text, t.numero_sequencial_no_tribunal, %(outra_fonte)s::text, "
    f"CASE t.resultado_da_comparacao_com_o_portal WHEN 'portal_tem' THEN '{contrato_entre_fontes.TEM}' "
    f"WHEN 'portal_nao_tem' THEN '{contrato_entre_fontes.NAO_TEM}' ELSE '{contrato_entre_fontes.ORGAO_SEM_CNPJ}' END, "
    "CASE WHEN t.resultado_da_comparacao_com_o_portal = 'portal_tem' THEN t.publicacao_do_portal_que_corresponde END, "
    "t.regra_que_casou, t.comparado_em "
    f"FROM {TABELA} t WHERE t.numero_sequencial_no_tribunal = ANY(%(chaves)s) "
    "AND t.resultado_da_comparacao_com_o_portal IS NOT NULL AND t.comparado_em IS NOT NULL "
    "ON CONFLICT (fonte, chave_origem, outra_fonte) DO NOTHING"
)
_CHAVES_A_LEVAR = (f"SELECT numero_sequencial_no_tribunal FROM {TABELA} WHERE numero_sequencial_no_tribunal > %s "
                   "ORDER BY numero_sequencial_no_tribunal LIMIT %s")


def _levar(con: db.Conexao, cursor: Any, chaves: Sequence[str], agora: str,
           com_a_comparacao_antiga: bool = False) -> tuple[int, int, dict]:
    """Leva os contratos das chaves, da tabela do arquivo para a publicacao, dentro da transação de quem chama. Cada
    contrato levado passa pela marca de produto de toda publicação. Com com_a_comparacao_antiga (só a operação
    levar_para_a_tabela_comum), leva também o resultado de 12 e 13/12/2026 que está na linha do arquivo, para o
    contrato que ainda não tem linha na tabela da comparação. A gravação da carga não leva: desde 15/12/2026 quem
    escreve o resultado é a peça única, e a cópia a cada gravação trocaria o resultado novo pelo antigo. Devolve
    (contratos levados, comparações levadas, o resultado da marca)."""
    parametros = {"fonte": FONTE, "outra_fonte": FONTE_DO_PORTAL, "agora": agora, "chaves": list(chaves)}
    cursor.execute(_LEVAR, parametros)
    levados = cursor.rowcount
    comparacoes = 0
    if com_a_comparacao_antiga:
        cursor.execute(_LEVAR_A_COMPARACAO, parametros)
        comparacoes = cursor.rowcount
    termo_do_contrato.ligar(cursor, FONTE, chaves, agora)  # o termo que chegou antes do contrato é ligado aqui
    return levados, comparacoes, marca.marcar_as_gravadas(con, cursor, FONTE, chaves, agora)


def levar_para_a_tabela_comum(con: db.Conexao, depois_de: Any = None, limite: Any = None) -> dict:
    """Leva uma fatia dos contratos da tabela do arquivo para a tabela comum publicacao, com a fonte na linha, sem
    reler arquivo nenhum. Serve para os contratos gravados antes de 15/12/2026, quando a gravação ainda não levava.

    depois_de é a chave (numero_sequencial_no_tribunal) da última linha da fatia anterior, e limite é quantos
    contratos (até MAXIMO_A_LEVAR). Levar de novo o mesmo contrato troca a linha, sem repetir. O resultado antigo da
    comparação (comparacoes) só entra para o contrato que ainda não tem linha na tabela da comparação. Devolve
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
        levados, comparacoes, da_marca = _levar(con, cursor, chaves, db.agora_iso(), com_a_comparacao_antiga=True)
    return {"levados": levados, "comparacoes": comparacoes, **da_marca,
            "proxima": chaves[-1] if len(chaves) == limite else None}


# A unidade nos contratos que já estavam na publicacao (18/12/2026). Mexe só em unidade_codigo e unidade das linhas da
# fonte tce_mg de UMA cidade, com o valor da tabela do arquivo, e só onde o valor difere. Não passa pela marca de produto,
# nem pela ligação dos termos, nem toca atualizado_em: a cópia noturna do piloto compara o conteúdo da linha, e a coluna
# que mudou já a faz regravar. Arquivo sem código de unidade não apaga a unidade que a publicacao tem.
_CHAVES_DA_CIDADE = (f"SELECT numero_sequencial_no_tribunal FROM {TABELA} WHERE codigo_ibge_da_cidade = %s "
                     "AND numero_sequencial_no_tribunal > %s ORDER BY numero_sequencial_no_tribunal LIMIT %s")
_PREENCHER_A_UNIDADE = (
    "UPDATE publicacao p SET unidade_codigo = t.unidade_codigo, unidade = t.unidade "
    f"FROM {TABELA} t WHERE p.fonte = %(fonte)s AND p.chave_origem = t.numero_sequencial_no_tribunal "
    "AND p.chave_origem = ANY(%(chaves)s) AND t.unidade_codigo IS NOT NULL "
    "AND (p.unidade_codigo IS DISTINCT FROM t.unidade_codigo OR p.unidade IS DISTINCT FROM t.unidade)"
)
_SEM_PAR_NO_ARQUIVO = (
    f"SELECT COUNT(*) AS total FROM publicacao p WHERE p.fonte = %s AND p.ibge = %s AND NOT EXISTS "
    f"(SELECT 1 FROM {TABELA} t WHERE t.numero_sequencial_no_tribunal = p.chave_origem)"
)


def preencher_a_unidade(con: db.Conexao, ibge: Any, depois_de: Any = None, limite: Any = None) -> dict:
    """Leva a unidade (unidade_codigo e unidade) da tabela do arquivo para a publicacao, nas linhas da fonte tce_mg de uma
    cidade, uma fatia por pedido. ibge é o código de 7 dígitos (obrigatório), depois_de a chave da última linha da fatia
    anterior e limite quantos contratos do arquivo (até MAXIMO_A_LEVAR). Só as duas colunas mudam, e só onde o valor
    difere, e por isso repetir o pedido muda 0. Devolve {"mudadas": n, "lidas": k, "proxima": chave ou null,
    "completo": bool, "sem_par_no_arquivo": linhas da publicacao da cidade que o arquivo não tem (só quando completo,
    senão null)}. Nenhuma linha é criada nem apagada."""
    if not isinstance(ibge, str) or not _IBGE.match(ibge):
        raise PedidoInvalido("ibge tem de ser o codigo de 7 digitos, em texto")
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou nulo")
    if limite is not None and (not _inteiro(limite) or not 1 <= limite <= MAXIMO_A_LEVAR):
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_A_LEVAR}")
    limite = limite or MAXIMO_A_LEVAR
    chaves = [linha["numero_sequencial_no_tribunal"]
              for linha in con.execute(_CHAVES_DA_CIDADE, (ibge, depois_de or "", limite)).fetchall()]
    mudadas = 0
    if chaves:
        with db.escrever(con), con.cursor() as cursor:
            cursor.execute(_PREENCHER_A_UNIDADE, {"fonte": FONTE, "chaves": chaves})
            mudadas = cursor.rowcount
    proxima = chaves[-1] if len(chaves) == limite else None
    sem_par = None
    if proxima is None:
        sem_par = int(con.execute(_SEM_PAR_NO_ARQUIVO, (FONTE, ibge)).fetchone()["total"])
    return {"mudadas": mudadas, "lidas": len(chaves), "proxima": proxima, "completo": proxima is None,
            "sem_par_no_arquivo": sem_par}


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


# O que a comparação olha: todo campo do arquivo, menos a data do download, que muda a cada pasta, e menos a unidade
# (18/12/2026): se a unidade contasse, a primeira carga com ela regravaria todo contrato do Tribunal de uma vez. O contrato
# novo e o que muda por outro motivo levam a unidade na gravação, e o antigo recebe a unidade pelo passo à parte
# (preencher_unidades), em lotes pequenos e fora das horas da coleta.
CAMPOS_FORA_DA_COMPARACAO = ("data_do_arquivo", "unidade_codigo", "unidade")
_CAMPOS_COMPARADOS = tuple(campo for campo in CAMPOS if campo not in CAMPOS_FORA_DA_COMPARACAO)
_DA_CIDADE = (f"SELECT cnpj_do_orgao, {', '.join(_CAMPOS_COMPARADOS)} FROM {TABELA} "
              "WHERE codigo_ibge_da_cidade = %s AND ano_do_exercicio = %s")
_CNPJS_DO_MAPA = "SELECT ibge, tipo, cnpj FROM orgao WHERE tipo IN ('prefeitura', 'camara')"


def cnpjs_do_mapa(con: db.Conexao) -> dict[tuple[str, str], set[str]]:
    """Os CNPJs das prefeituras e das Câmaras da tabela orgao, por cidade e tipo. A tabela não tem índice por cidade, e
    por isso a carga lê todos de uma vez, em vez de varrer a tabela a cada cidade."""
    cnpjs: dict[tuple[str, str], set[str]] = {}
    for orgao in con.execute(_CNPJS_DO_MAPA).fetchall():
        cnpjs.setdefault((orgao["ibge"], orgao["tipo"]), set()).add(orgao["cnpj"])
    return cnpjs


def contratos_que_mudaram(con: db.Conexao, ibge: str, ano: int, contratos: Sequence[Mapping],
                          cnpjs: Mapping[tuple[str, str], set[str]], conta: dict | None = None) -> list[Mapping]:
    """Só lê: dos contratos de uma cidade num ano, os que ainda não estão na tabela do arquivo ou que estão diferentes
    nela, na ordem em que vieram. O contrato igual também sai quando o CNPJ gravado do órgão não é mais um dos da tabela
    orgao (cnpjs, de cnpjs_do_mapa), porque é na gravação que ele é preenchido. Com conta, soma em contratos_novos o que
    ainda não estava na tabela e em contratos_mudados o resto, que é o número que o aviso do arquivo novo mostra."""
    gravados = {linha["numero_sequencial_no_tribunal"]: linha for linha in con.execute(_DA_CIDADE, (ibge, ano)).fetchall()}
    saida = []
    for numero, contrato in enumerate(contratos, start=1):
        novo = _conferir(numero, contrato)
        gravado = gravados.get(novo["numero_sequencial_no_tribunal"])
        if (gravado is None or any(novo[campo] != gravado[campo] for campo in _CAMPOS_COMPARADOS)
                or gravado["cnpj_do_orgao"] not in cnpjs.get((ibge, novo["tipo_do_orgao"]), {gravado["cnpj_do_orgao"]})):
            saida.append(contrato)
            if conta is not None:
                conta["contratos_novos" if gravado is None else "contratos_mudados"] += 1
    return saida


_PREENCHER_UNIDADE = (
    f"UPDATE {TABELA} t SET unidade_codigo = u.unidade_codigo, unidade = u.unidade "
    "FROM unnest(%(chaves)s::text[], %(codigos)s::text[], %(nomes)s::text[]) AS u(chave, unidade_codigo, unidade) "
    "WHERE t.numero_sequencial_no_tribunal = u.chave AND t.unidade_codigo IS NULL"
)


def preencher_unidade(con: db.Conexao, contratos: Any) -> dict:
    """Preenche a unidade (a secretaria) dos contratos que já estavam na tabela do arquivo sem ela, até MAXIMO_POR_PEDIDO
    por pedido, numa transação. Cada item é {numero_sequencial_no_tribunal, unidade_codigo, unidade}, com o código de 5
    dígitos e o nome nulo quando o cadastro não o tem. Só escreve no contrato que ainda está sem código (repetir o pedido
    não troca nada), nunca cria linha, não mexe em atualizado_em e não toca a publicacao. Devolve {"recebidos": n,
    "preenchidos": m}."""
    itens = _lista("contratos", contratos, MAXIMO_POR_PEDIDO)
    chaves, codigos, nomes = [], [], []
    for numero, item in enumerate(itens, start=1):
        if not isinstance(item, Mapping) or set(item) != {"numero_sequencial_no_tribunal", "unidade_codigo", "unidade"}:
            raise PedidoInvalido(f"contrato {numero}: tem de ter so numero_sequencial_no_tribunal, unidade_codigo e unidade")
        chave, codigo, nome = item["numero_sequencial_no_tribunal"], item["unidade_codigo"], item["unidade"]
        if not isinstance(chave, str) or not _NUMERO.match(chave):
            raise PedidoInvalido(f"contrato {numero}: numero_sequencial_no_tribunal tem de ser texto so com digitos")
        if not isinstance(codigo, str) or not re.fullmatch(r"\d{5}", codigo):
            raise PedidoInvalido(f"contrato {numero}: unidade_codigo tem de ter 5 digitos")
        if nome is not None and (not isinstance(nome, str) or not nome.strip()):
            raise PedidoInvalido(f"contrato {numero}: unidade tem de ser texto ou nulo")
        chaves.append(chave)
        codigos.append(codigo)
        nomes.append(nome)
    if not chaves:
        return {"recebidos": 0, "preenchidos": 0}
    with db.escrever(con), con.cursor() as cursor:
        cursor.execute(_PREENCHER_UNIDADE, {"chaves": chaves, "codigos": codigos, "nomes": nomes})
        preenchidos = cursor.rowcount
    return {"recebidos": len(chaves), "preenchidos": preenchidos}


# O passo à parte que preenche a unidade dos contratos antigos (18/12/2026). Lê os pacotes de contrato e de órgão do
# download, como a carga, e manda a unidade de cada contrato das cidades pedidas em lotes de LOTE_DA_UNIDADE. Não roda
# sozinho: é comando à mão, para as cidades de quem precisa do dado (hoje Contagem, 3118601), e não tem janela de hora.
LOTE_DA_UNIDADE = 500
PAUSA_DA_UNIDADE_S = 2.0
TETO_DO_LOTE_DA_UNIDADE_S = 8.0  # abaixo do corte de 12 s do comando no banco


def preencher_unidades(origem: str, destino, cidades: Sequence[str], perfil: str = PERFIL,
                       regiao: str = REGIAO, lote: int = LOTE_DA_UNIDADE, pausa: float = PAUSA_DA_UNIDADE_S,
                       teto_do_lote: float = TETO_DO_LOTE_DA_UNIDADE_S, diz=print, cliente_s3: Any = None,
                       dorme=time.sleep, relogio=time.monotonic) -> dict:
    """Manda a unidade de cada contrato das cidades pedidas à operação contratos_do_tribunal.preencher_unidade, em lotes,
    um de cada vez. Entrada: a pasta do download (como no carregar) e os IBGE das cidades, que são obrigatórios: o passo
    nunca varre o estado inteiro. O que acontece: o lote que leva mais que teto_do_lote segundos ou que falha para o
    comando, sem nova tentativa. Só o contrato sem unidade no banco é escrito, então rodar de novo é seguro e recomeça
    sem perder nada. Saída: {"lotes", "enviados", "preenchidos", "parou_por"}, com parou_por nulo quando acabou."""
    if not _inteiro(lote) or not 1 <= lote <= MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"lote tem de ser inteiro entre 1 e {MAXIMO_POR_PEDIDO}")
    if not isinstance(cidades, Sequence) or isinstance(cidades, str) or not cidades or not all(
            isinstance(c, str) and _IBGE.match(c) for c in cidades):
        raise PedidoInvalido("cidades tem de ser uma lista de IBGE de 7 digitos, com pelo menos uma")
    total: dict = {"lotes": 0, "enviados": 0, "preenchidos": 0, "parou_por": None}
    quero = set(cidades)

    def itens():
        with tempfile.TemporaryDirectory(prefix="tce_mg_") as pasta:
            _, de_todos_os_anos, orgaos_por_ano = _copiar_os_pacotes(origem, Path(pasta), perfil, regiao, cliente_s3)
            for ano, caminho in sorted(de_todos_os_anos, key=lambda item: -item[0]):
                orgaos = orgaos_por_ano.get(ano) or (orgaos_por_ano[max(orgaos_por_ano)] if orgaos_por_ano else {})
                with zipfile.ZipFile(caminho) as z:
                    for _, ibge, nome in membros(caminho):
                        if ibge not in quero:
                            continue
                        csvs = _csvs_da_cidade(z.read(nome), ("contratos",))
                        for linha in montar_contratos(csvs, ano, ibge, "2000-01-01", orgaos):
                            if linha["unidade_codigo"]:
                                yield {"numero_sequencial_no_tribunal": linha["numero_sequencial_no_tribunal"],
                                       "unidade_codigo": linha["unidade_codigo"], "unidade": linha["unidade"]}

    fatia: list[dict] = []

    def manda() -> bool:
        inicio = relogio()
        try:
            resultado = destino.pedir("contratos_do_tribunal.preencher_unidade", {"contratos": fatia})
        except Exception as erro:  # noqa: BLE001 - toda falha encerra o comando, sem nova tentativa
            total["parou_por"] = f"o lote {total['lotes'] + 1} falhou: {type(erro).__name__}"
            return False
        gasto = relogio() - inicio
        total["lotes"] += 1
        total["enviados"] += len(fatia)
        total["preenchidos"] += int(resultado.get("preenchidos", 0))
        fatia.clear()
        if gasto > teto_do_lote:
            total["parou_por"] = f"o lote {total['lotes']} levou {gasto:.1f} s, acima do teto de {teto_do_lote:.0f} s"
            return False
        diz(f"[tce_mg] unidade: {json.dumps(total, ensure_ascii=False)}")
        dorme(pausa)
        return True

    for item in itens():
        fatia.append(item)
        if len(fatia) == lote and not manda():
            return total
    if fatia:
        manda()
    return total


def carregar_apostilas(origem: str, destino, cidades: Sequence[str] | None = None, perfil: str = PERFIL,
                       regiao: str = REGIAO, lote: int = MAXIMO_POR_PEDIDO, pausa: float = PAUSA_ENTRE_FATIAS_S,
                       teto_do_lote: float = TETO_DA_FATIA_S, diz=print, cliente_s3: Any = None,
                       dorme=time.sleep, relogio=time.monotonic) -> dict:
    """Só as apostilas (item 9 do cabeçalho), para a base em que os contratos do mesmo arquivo já entraram.

    Entrada: a pasta do download, com os pacotes de todos os anos (como no carregar), e as cidades, ou todas. O que
    acontece: cada lote vai à operação termos_do_contrato.gravar com so_o_que_mudou, um de cada vez, com a chave que o
    arquivo dá ao contrato, a mesma da carga. O lote que leva mais que teto_do_lote segundos ou que falha para o comando,
    sem nova tentativa, e rodar de novo é seguro, porque a apostila igual à da tabela não é gravada. Saída: {"lotes",
    "enviadas", "gravadas", "iguais", "sem_contrato_na_hora", "parou_por"}, com parou_por nulo quando acabou."""
    if not _inteiro(lote) or not 1 <= lote <= MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"lote tem de ser inteiro entre 1 e {MAXIMO_POR_PEDIDO}")
    if cidades is not None and (isinstance(cidades, str) or not cidades or not all(
            isinstance(c, str) and _IBGE.match(c) for c in cidades)):
        raise PedidoInvalido("cidades tem de ser uma lista de IBGE de 7 digitos, ou nulo para todas")
    total: dict = {"lotes": 0, "enviadas": 0, "gravadas": 0, "iguais": 0, "sem_contrato_na_hora": 0, "parou_por": None}
    apostilas: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="tce_mg_") as pasta:
        pacotes = _copiar_os_pacotes(origem, Path(pasta), perfil, regiao, cliente_s3)
        outra_chave = ler_aditivos_sem_contrato(pacotes.de_todos_os_anos, pacotes.orgaos_por_ano, cidades).outra_chave
        for ano, caminho in sorted(pacotes.de_todos_os_anos, key=lambda item: -item[0]):
            with zipfile.ZipFile(caminho) as z:
                for _, ibge, nome in membros(caminho):
                    if cidades is None or ibge in cidades:
                        apostilas += montar_termos(_csvs_da_cidade(z.read(nome), (APOSTILAS,)), ano, outra_chave)
    for inicio_do_lote in range(0, len(apostilas), lote):
        fatia = apostilas[inicio_do_lote:inicio_do_lote + lote]
        inicio = relogio()
        try:
            resultado = destino.pedir("termos_do_contrato.gravar", {"termos": fatia, "so_o_que_mudou": True})
        except Exception as erro:  # noqa: BLE001 - toda falha encerra o comando, sem nova tentativa
            total["parou_por"] = f"o lote {total['lotes'] + 1} falhou: {type(erro).__name__}: {str(erro)[:300]}"
            break
        gasto = relogio() - inicio
        total["lotes"] += 1
        total["enviadas"] += len(fatia)
        for campo, no_banco in (("gravadas", "gravados"), ("iguais", "iguais"),
                                ("sem_contrato_na_hora", "sem_contrato_na_hora")):
            total[campo] += int(resultado.get(no_banco, 0))
        diz(f"[tce_mg] apostilas: {json.dumps(total, ensure_ascii=False)}")
        if gasto > teto_do_lote:
            total["parou_por"] = f"o lote {total['lotes']} levou {gasto:.1f} s, acima do teto de {teto_do_lote:.0f} s"
            break
        if pausa and inicio_do_lote + lote < len(apostilas):
            dorme(pausa)
    return total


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


class Pacotes(NamedTuple):
    """Os pacotes de um download no disco. Cada pacote de contratos vem como (ano, caminho)."""

    da_pasta: list[tuple[int, Path]]          # os contratos da pasta pedida, que são os que a carga grava
    de_todos_os_anos: list[tuple[int, Path]]  # os contratos de cada ano, da pasta mais nova que tem o ano
    orgaos_por_ano: dict[int, dict]           # os órgãos de cada ano, já lidos, da pasta mais nova que tem o ano


def _pastas_com_manifesto(origem: str, perfil: str, regiao: str, cliente_s3: Any) -> list[str]:
    """As pastas dt=AAAA-MM-DD do lugar da origem que já têm o manifesto.json, que é o último arquivo a chegar."""
    if not _e_s3(origem):
        manifestos = [str(caminho) for caminho in Path(origem).parent.glob(f"dt=*/{fonte_fechada.MANIFESTO}")]
    else:
        balde, chave = _balde_e_chave(origem)
        pedido = {"Bucket": balde, "Prefix": chave.rpartition("/")[0] + "/"}
        if cliente_s3 is None:
            chaves = list(S3PeloAws(balde, perfil, regiao).tamanhos(pedido["Prefix"]))
        else:
            chaves, pagina = [], {"IsTruncated": True}
            while pagina.get("IsTruncated"):
                pagina = cliente_s3.list_objects_v2(**pedido)
                chaves += [objeto["Key"] for objeto in pagina.get("Contents", [])]
                pedido["ContinuationToken"] = pagina.get("NextContinuationToken")
        manifestos = [f"s3://{balde}/{chave}" for chave in chaves]
    return [m.rpartition("/")[0] for m in manifestos if _MANIFESTO_DE_UMA_PASTA.search(m)]


def _copiar_os_pacotes(origem: str, pasta: Path, perfil: str, regiao: str, cliente_s3: Any) -> Pacotes:
    """Os pacotes que a carga e o item 7 do cabeçalho usam, no disco. A cópia do S3 fica em pasta, que quem chama apaga
    no fim, e da pasta do Mac o caminho é o do próprio arquivo.

    A pasta pedida pode ter só uma parte dos anos: o programa de download traz 2022 a 2024 uma vez só. Sem os outros
    anos, o aditivo de um contrato deles pareceria sem contrato. Por isso cada ano sai da pasta mais nova que o tem,
    entre as que estão no mesmo lugar e têm o manifesto completo."""
    origem = str(origem).rstrip("/") if _e_s3(origem) else str(Path(origem).absolute())

    @functools.cache
    def no_disco(de: str, nome: str) -> Path:
        copia = pasta / f"dt={data_do_arquivo(de)}"  # o pacote de um ano tem o mesmo nome em todas as pastas
        copia.mkdir(exist_ok=True)
        return abrir_pacote(de, nome, perfil, regiao, copia, cliente_s3)

    nomes: dict[str, dict[tuple[str, int], str]] = {}
    for de in sorted({origem, *_pastas_com_manifesto(origem, perfil, regiao, cliente_s3)}, key=data_do_arquivo):
        try:
            manifesto = json.loads(no_disco(de, fonte_fechada.MANIFESTO).read_text(encoding="utf-8"))
            if de != origem:
                fonte_fechada.arquivos_do_manifesto(manifesto)
        except ValueError:  # o manifesto que não é um JSON, ou o que diz que o download não terminou
            if de == origem:
                raise
            continue
        nomes[de] = {(a["categoria"], int(a["ano"])): a["nome"] for a in manifesto.get("arquivos", [])
                     if a.get("categoria") in ("contrato", "orgao")}
    mais_novos = {qual: (de, nome) for de, da_pasta in nomes.items() for qual, nome in da_pasta.items()}
    return Pacotes(
        [(ano, no_disco(origem, nome)) for (categoria, ano), nome in nomes[origem].items() if categoria == "contrato"],
        [(ano, no_disco(*onde)) for (categoria, ano), onde in mais_novos.items() if categoria == "contrato"],
        {ano: ler_orgaos(no_disco(*onde)) for (categoria, ano), onde in mais_novos.items() if categoria == "orgao"})


def _mandar(destino, op: str, campo: str, itens: Sequence[dict], lote: int, total: dict) -> Iterator[dict]:
    """Manda os itens pela operação op em lotes, soma as chamadas e os segundos em total e devolve cada resposta."""
    for inicio_do_lote in range(0, len(itens), lote):
        inicio = time.monotonic()
        resultado = destino.pedir(op, {campo: itens[inicio_do_lote:inicio_do_lote + lote]})
        total["chamadas"] += 1
        total["segundos"] += time.monotonic() - inicio
        yield resultado


def _mandar_os_aditivos_sem_contrato(destino, achados: AditivosSemContrato, lote: int, total: dict, diz,
                                     so_o_que_mudou: bool = False) -> None:
    """Entrega o que ler_aditivos_sem_contrato achou: os termos dos contratos que estão no arquivo com outra chave, e
    depois os contratos que só vieram em aditivo. Com so_o_que_mudou (o DestinoBanco da carga na nuvem), o termo que já
    está igual na tabela não vai de novo. O contrato que só veio em aditivo vai sempre, porque é a data de hoje que
    decide se ele conta, e repetir troca as mesmas linhas. Em total entram só números, e a resposta do banco sai em
    diz."""
    termos = termo_do_contrato.que_mudaram(destino.con, FONTE, achados.termos) if so_o_que_mudou else achados.termos
    total["contratos_com_outra_chave"] = len(achados.outra_chave)
    total["termos_com_outra_chave"] = sum(int(resultado.get("gravados", 0)) for resultado in _mandar(
        destino, "termos_do_contrato.gravar", "termos", termos, lote, total))
    soma: dict = {"recebidos": 0, "gravados": 0, "erro_da_busca": None}
    for resultado in _mandar(destino, "termos_do_contrato.gravar_contratos_sem_o_original", "contratos",
                             achados.contratos, lote, total):
        for campo, valor in resultado.items():
            soma[campo] = soma.get(campo) or valor if campo == "erro_da_busca" else soma.get(campo, 0) + int(valor)
    total["contratos_sem_o_original"] = soma["gravados"]
    diz(f"[tce_mg] contratos que so vieram em aditivo: {json.dumps(soma, ensure_ascii=False)}")


def carregar(origem: str, destino, anos: Sequence[int] | None = None, cidades: Sequence[str] | None = None,
             perfil: str = PERFIL, regiao: str = REGIAO, lote: int = LOTE, diz=print, cliente_s3: Any = None,
             so_termos: bool = False, so_o_que_mudou: bool = False) -> dict:
    """Lê os pacotes da origem (pasta ou s3://) e grava tudo pelo destino, em lotes. Devolve as contagens, só com
    números. Com cliente_s3 (o boto3 do contêiner da carga na nuvem), a cópia do S3 sai pelo cliente. Os pacotes copiados
    ficam numa pasta temporária, todos juntos, porque o aditivo procura o contrato nos pacotes de todos os anos, e saem
    dela no fim. Os termos de cada cidade (aditivos e rescisões) vão antes dos contratos dela, pela operação
    termos_do_contrato.gravar. Com so_termos só os termos são gravados: nenhum contrato é regravado e nenhuma cidade é
    fechada no progresso (é a carga dos termos sobre contratos que já estão na base). Com so_o_que_mudou, que pede o
    DestinoBanco porque a comparação lê o banco, o pacote e a cidade em dia são pulados e das outras cidades só vai o que
    é novo ou diferente. A cidade sem diferença nenhuma ainda fecha a linha dela no progresso. No fim, depois de todos os
    termos, vai o item 7 do cabeçalho, também com so_termos e com so_o_que_mudou. anos corta os pacotes que são
    gravados, e não os que são lidos para saber quais aditivos estão sem contrato."""
    dia = data_do_arquivo(origem)
    do_manifesto = {int(a["ano"]): a for a in ler_manifesto(origem, perfil, regiao, cliente_s3=cliente_s3).get("arquivos", [])
                    if a.get("categoria") == "contrato"}
    total: dict = {"contratos": 0, "cidades": 0, "chamadas": 0, "segundos": 0.0, "com_cnpj_do_orgao": 0, "termos": 0,
                   "termos_sem_contrato_na_hora": 0, "contratos_ligados_pelos_termos": 0, "contratos_iguais": 0,
                   "termos_iguais": 0, "contratos_novos": 0, "contratos_mudados": 0}
    cnpjs = cnpjs_do_mapa(destino.con) if so_o_que_mudou else {}

    def manda_termos(termos: Sequence[dict]) -> None:
        for resultado in _mandar(destino, "termos_do_contrato.gravar", "termos", termos, lote, total):
            total["termos"] += int(resultado.get("gravados", 0))
            total["termos_sem_contrato_na_hora"] += int(resultado.get("sem_contrato_na_hora", 0))
            total["contratos_ligados_pelos_termos"] += int(resultado.get("contratos_ligados", 0))

    with tempfile.TemporaryDirectory(prefix="tce_mg_") as pasta:
        da_pasta, de_todos_os_anos, orgaos_por_ano = _copiar_os_pacotes(origem, Path(pasta), perfil, regiao, cliente_s3)
        sem_contrato = ler_aditivos_sem_contrato(de_todos_os_anos, orgaos_por_ano, cidades)
        for ano, caminho in sorted(da_pasta, key=lambda item: -item[0]):
            if (anos and ano not in anos) or (so_o_que_mudou and pacote_em_dia(destino.con, do_manifesto.get(ano, {}), dia)):
                continue
            # O arquivo de órgãos do ano é o certo. Sem ele (2022 a 2024 só têm contratos), vale o mais novo que há.
            orgaos = orgaos_por_ano.get(ano) or (orgaos_por_ano[max(orgaos_por_ano)] if orgaos_por_ano else {})
            ja_entraram = cidades_em_dia(destino.con, ano, dia) if so_o_que_mudou else set()
            for ibge, ano_do_membro, linhas, no_csv, termos in ler_cidades(caminho, dia, orgaos, cidades,
                                                                           sem_contrato.outra_chave):
                if ibge in ja_entraram:
                    continue
                if so_o_que_mudou:
                    do_arquivo = len(linhas), len(termos)
                    linhas = contratos_que_mudaram(destino.con, ibge, ano_do_membro, linhas, cnpjs, total)
                    termos = termo_do_contrato.que_mudaram(destino.con, FONTE, termos)
                    total["contratos_iguais"] += do_arquivo[0] - len(linhas)
                    total["termos_iguais"] += do_arquivo[1] - len(termos)
                manda_termos(termos)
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
    # O laço só passa pelos termos dos anos que grava, e o contrato que está no arquivo com outra chave precisa de todos
    # os termos dele, de todos os anos, na mesma chave. Por isso eles vão outra vez, juntos.
    _mandar_os_aditivos_sem_contrato(destino, sem_contrato, lote, total, diz, so_o_que_mudou)
    return total


def gravar_aditivos_sem_contrato(origem: str, destino, cidades: Sequence[str] | None = None, perfil: str = PERFIL,
                                 regiao: str = REGIAO, lote: int = LOTE, diz=print, cliente_s3: Any = None,
                                 so_o_que_mudou: bool = False) -> dict:
    """Só o item 7 do cabeçalho, para a base em que os contratos e os termos do mesmo arquivo já entraram: lê os
    pacotes, regrava os termos dos contratos que estão no arquivo com outra chave e entrega os contratos que só vieram
    em aditivo. Nenhum outro contrato é regravado e nenhuma cidade é fechada no progresso. Repetir troca as mesmas
    linhas. É o passo que a carga da nuvem (contato/jobs/carga_fonte_fechada.py) roda na noite em que a pasta mais nova
    já entrou inteira, com so_o_que_mudou, que é o de _mandar_os_aditivos_sem_contrato."""
    with tempfile.TemporaryDirectory(prefix="tce_mg_") as pasta:
        pacotes = _copiar_os_pacotes(origem, Path(pasta), perfil, regiao, cliente_s3)
        sem_contrato = ler_aditivos_sem_contrato(pacotes.de_todos_os_anos, pacotes.orgaos_por_ano, cidades)
    total: dict = {"chamadas": 0, "segundos": 0.0}
    _mandar_os_aditivos_sem_contrato(destino, sem_contrato, lote, total, diz, so_o_que_mudou)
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
             dorme=time.sleep, com_o_resto: bool = False, refazer_resultado: str | None = None) -> dict:
    """Roda a comparação com o Portal em fatias de limite linhas, uma de cada vez, até acabar a fila ou chegar a maximo
    linhas. Quem compara é a peça única (contato/comparacao_entre_fontes.py), chamada com o par deste leitor.

    Sem com_o_resto, só os contratos suspeitos de produto nosso entram, e a rodada acaba quando a resposta diz que
    nenhum suspeito ficou sem resultado. Com com_o_resto, os suspeitos continuam na frente e o resto do arquivo vem
    depois, pela posição que cada resposta devolve em proxima. Com refazer_resultado (tem, nao_tem ou orgao_sem_cnpj),
    a rodada compara de novo só os contratos que já saíram com aquele resultado, também por posição, e nenhum outro
    entra.

    Entre uma fatia e a seguinte espera pausa segundos. Com respeita_a_coleta, não chama a função nos PAUSA_NA_COLETA_S
    segundos de cada rodada da coleta do Portal. Para, sem nova tentativa, na primeira fatia que voltar com erro ou que
    levar mais que teto_da_fatia segundos (o banco lento), com o motivo em parou_por. proxima é a chave da última fatia."""
    if not _inteiro(limite) or not 1 <= limite <= MAXIMO_DA_COMPARACAO:
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_DA_COMPARACAO}")
    somadas = ("comparadas", *contrato_entre_fontes.RESULTADOS, *contrato_entre_fontes.REGRAS)
    total = {**{campo: 0 for campo in somadas}, "chamadas": 0, "suspeitos_por_comparar": None, "proxima": None,
             "parou_por": None}
    if com_o_resto and refazer_resultado:
        raise PedidoInvalido("com_o_resto e refazer_resultado são rodadas diferentes")
    do_par = {"fonte": FONTE, "outra_fonte": FONTE_DO_PORTAL, "limite": limite}
    da_rodada = {"so_suspeitos": False} if com_o_resto else {"refazer_resultado": refazer_resultado}
    por_posicao = com_o_resto or bool(refazer_resultado)
    depois_de = ""  # só por posição: a chave que proxima encadeia de fatia em fatia
    while total["comparadas"] < maximo:
        espera = espera_da_coleta(agora(), minuto_da_coleta) if respeita_a_coleta else 0.0
        if espera:
            diz(f"[tce_mg] rodada da coleta do Portal: pausa de {espera:.0f} s")
            dorme(espera)
        inicio = relogio()
        try:
            resultado = destino.pedir(OPERACAO_DA_COMPARACAO,
                                      {**do_par, **da_rodada, "depois_de": depois_de} if por_posicao else do_par)
        except (RuntimeError, subprocess.TimeoutExpired) as erro:
            total["parou_por"] = f"erro na fatia depois de {depois_de}: {str(erro)[:300]}"
            break
        gasto = relogio() - inicio
        total["chamadas"] += 1
        for chave in somadas:
            total[chave] += int(resultado.get(chave, 0))
        faltam = resultado.get("suspeitos_por_comparar")
        total["suspeitos_por_comparar"] = faltam
        estava_em = depois_de
        depois_de = resultado.get("proxima") if por_posicao else depois_de
        total["proxima"] = depois_de if por_posicao else None
        diz(f"[tce_mg] fatia {total['chamadas']}: {resultado.get('comparadas', 0)} comparadas em {gasto:.1f} s, "
            f"suspeitos por comparar {faltam}, proxima {total['proxima']}")
        if por_posicao and depois_de is None:
            break
        if por_posicao and depois_de == estava_em and not resultado.get("comparadas"):
            total["parou_por"] = f"a fatia não comparou nenhum contrato nem saiu da posição {depois_de!r}"
            break
        if not por_posicao and faltam == 0:
            break
        if not por_posicao and not resultado.get("comparadas"):
            total["parou_por"] = f"a fatia não comparou nenhum contrato e ainda faltam {faltam} suspeitos"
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
                    help="grava so os aditivos, as rescisoes e as apostilas, sem regravar contrato e sem fechar cidade no progresso")
    p2 = sub.add_parser("comparar", help="compara com o Portal os contratos suspeitos de produto nosso sem resultado")
    qual = p2.add_mutually_exclusive_group()
    qual.add_argument("--com-o-resto", action="store_true",
                      help="depois dos suspeitos, compara tambem o resto do arquivo, na ordem da chave")
    qual.add_argument("--refazer-resultado", choices=contrato_entre_fontes.RESULTADOS, default=None,
                      help="compara de novo so os contratos que ja sairam com este resultado")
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
    p5 = sub.add_parser("termos", help="conta os aditivos, as rescisoes e as apostilas gravados: com contrato, sem contrato e com data")
    p5.add_argument("--data-nova-depois-de", default=None,
                    help="conta tambem os aditivos com data nova depois desta data (AAAA-MM-DD)")
    p6 = sub.add_parser("aditivos-sem-contrato",
                        help="faz contar o contrato que so veio em aditivo, sem carregar o resto do arquivo de novo")
    p6.add_argument("origem", help="a pasta dt=AAAA-MM-DD no Mac, ou s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    p6.add_argument("--cidades", nargs="*", default=None, help="so estes IBGE de 7 digitos")
    p7 = sub.add_parser("preencher-unidade",
                        help="preenche a unidade dos contratos antigos das cidades pedidas, em lotes")
    p7.add_argument("origem", help="a pasta dt=AAAA-MM-DD no Mac, ou s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    p7.add_argument("--cidades", nargs="+", required=True, help="so estes IBGE de 7 digitos (Contagem: 3118601)")
    p7.add_argument("--lote", type=int, default=LOTE_DA_UNIDADE, dest="lote_da_unidade", help="contratos por lote, de 1 a 500")
    p7.add_argument("--pausa", type=float, default=PAUSA_DA_UNIDADE_S, help="segundos entre um lote e o seguinte")
    p8 = sub.add_parser("apostilas", help="grava as apostilas dos arquivos que ja entraram, em lotes")
    p8.add_argument("origem", help="a pasta dt=AAAA-MM-DD no Mac, ou s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    p8.add_argument("--cidades", nargs="+", default=None, help="so estes IBGE de 7 digitos (Contagem: 3118601)")
    p8.add_argument("--lote", type=int, default=MAXIMO_POR_PEDIDO, dest="lote_das_apostilas", help="apostilas por lote, de 1 a 500")
    p8.add_argument("--pausa", type=float, default=PAUSA_ENTRE_FATIAS_S, help="segundos entre um lote e o seguinte")
    for p in (p4, p5):
        p.add_argument("--lote", type=int, default=None, help="linhas por leitura em cada fatia da contagem")
    for p in (p1, p2, p3, p4, p5, p6, p7, p8):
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
        elif args.comando == "preencher-unidade":
            total = preencher_unidades(args.origem, destino, args.cidades, args.perfil, args.regiao,
                                       lote=args.lote_da_unidade, pausa=args.pausa)
        elif args.comando == "apostilas":
            total = carregar_apostilas(args.origem, destino, args.cidades, args.perfil, args.regiao,
                                       lote=args.lote_das_apostilas, pausa=args.pausa)
        elif args.comando == "aditivos-sem-contrato":
            total = gravar_aditivos_sem_contrato(args.origem, destino, args.cidades, args.perfil, args.regiao)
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
                             minuto_da_coleta=args.minuto_da_coleta, com_o_resto=args.com_o_resto,
                             refazer_resultado=args.refazer_resultado)
    finally:
        if con is not None:
            con.close()
    print(json.dumps(total, ensure_ascii=False))
    return 1 if total.get("parou_por") else 0


if __name__ == "__main__":
    sys.exit(main())
