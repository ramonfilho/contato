"""Os municípios: código IBGE, nome, população, região imediata e o CNPJ da prefeitura (método, seção 4 e 6).

Duas fontes públicas, sem chave:
- a API de localidades do IBGE (servicodados.ibge.gov.br) dá o código de 7 dígitos, o nome e a região imediata.
- a API do Siconfi (apidatalake.tesouro.gov.br, rota entes) dá a população do exercício e o CNPJ da prefeitura.

A API de localidades não responde fora do Brasil: da Virgínia (us-east-1), onde roda a carga do mapa, a conexão fica
sem resposta (medido em 13/11/2026, nos dois esquemas, http e https). Quando ela falha, ou com CONTATO_IBGE_ORIGEM=dtb,
os mesmos três campos vêm da Divisão Territorial Brasileira (DTB) do IBGE, publicada todo ano no geoftp.ibge.gov.br, que
responde de lá. O arquivo municipios_<UF>.json sai no mesmo formato da API, e o resto do módulo não muda. A UF vai no
nome do arquivo para as 27 UFs caberem na mesma pasta, como a varredura da carga do mapa baixa.

Quando o geoftp ou o Siconfi não abre conexão, o download desiste em menos de 1 minuto (2 tentativas com 20 s de espera
pela conexão no geoftp e 60 s no Siconfi), levanta FonteFora e o comando sai com o código 75. Em 14/12/2026 o geoftp
ficou sem conexão, cada UF esperou os 130 s do sistema operacional, e as 27 UFs somaram a hora inteira
que o Airflow sem servidor dá a uma tarefa, duas vezes.

    python -m contato.fontes.ibge baixar --uf MG --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path

from contato import db
from contato.fontes import comum

URL_LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{codigo}/municipios"
URL_SICONFI = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/entes"
URL_DTB = "https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/divisao_territorial/{ano}/DTB_{ano}.zip"
VARIAVEL_ORIGEM = "CONTATO_IBGE_ORIGEM"
LIMITE_API_S = 20.0
# O tempo que cada pedido espera pela conexão e por cada bloco de resposta, em segundos. O Siconfi devolve o Brasil
# inteiro (uns 900 KB) numa resposta só, por isso o limite maior que o do zip da DTB.
LIMITE_DTB_S = 20.0
LIMITE_SICONFI_S = 60.0
TENTATIVAS_DE_CONEXAO = 2
ESPERA_ENTRE_CONEXOES_S = 5.0
# O código de saída do comando quando a fonte não abre conexão (EX_TEMPFAIL do sysexits.h). A varredura da carga do mapa
# (carga_mapa/fontes.py, CODIGO_FONTE_FORA) lê este número para não repetir a espera nas outras 26 UFs.
CODIGO_FONTE_FORA = 75
_TABELA = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
# Fernando de Noronha é distrito estadual de Pernambuco: está na lista do IBGE, não tem prefeitura e por isso não está
# no Siconfi. Entra sem população e sem CNPJ, e qualquer outro código fora do Siconfi continua sendo erro.
SEM_PREFEITURA = {"2605459"}
FONTE = "ibge"


class FonteFora(RuntimeError):
    """O servidor da fonte não abriu conexão, ou parou de responder, em todas as tentativas. Outro ano da DTB não resolve."""


def baixar_sem_esperar(url: str, destino: Path, limite_s: float, *,
                       dormir: Callable[[float], None] = time.sleep) -> int:
    """O comum.baixar com espera curta pela conexão e TENTATIVAS_DE_CONEXAO tentativas. A resposta HTTP de erro (o 404
    do ano que não existe) sobe como está, e a conexão que não abre vira FonteFora. A segunda tentativa retoma o pedaço
    que a primeira deixou, e sem sucesso o pedaço sai do disco, para ninguém ler um arquivo pela metade."""
    ultimo: Exception | None = None
    for tentativa in range(TENTATIVAS_DE_CONEXAO):
        if tentativa:
            dormir(ESPERA_ENTRE_CONEXOES_S)
        try:
            return comum.baixar(url, destino, limite_s=limite_s)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, comum.DownloadIncompleto) as erro:
            ultimo = erro
    Path(destino).unlink(missing_ok=True)
    raise FonteFora(f"{url} sem conexao em {TENTATIVAS_DE_CONEXAO} tentativas de {limite_s:.0f} s: {ultimo}")


def arquivos(pasta: Path, uf: str) -> tuple[Path, Path]:
    return pasta / "ibge" / f"municipios_{uf}.json", pasta / "ibge" / "siconfi_entes.json"


def baixar(uf: str, pasta: Path) -> str:
    """Grava os dois JSON na pasta de dados e devolve a origem dos municípios (api ou dtb). O IBGE só aceita GET, e o
    Siconfi devolve o Brasil inteiro (uns 900 KB)."""
    localidades, siconfi = arquivos(pasta, uf)
    for destino in (localidades, siconfi):
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.unlink(missing_ok=True)
    origem = "dtb"
    if os.environ.get(VARIAVEL_ORIGEM, "api") != "dtb":
        try:  # uma tentativa só, sem espera: a DTB logo abaixo é a segunda via quando a API cai ou responde vazio
            comum.baixar(URL_LOCALIDADES.format(codigo=comum.UF_CODIGO[uf]), localidades, limite_s=LIMITE_API_S,
                         esperas_s=())
            origem = "api"
        except (urllib.error.URLError, TimeoutError, OSError, comum.DownloadInvalido):
            localidades.unlink(missing_ok=True)
    if origem == "dtb":
        localidades.write_text(json.dumps(localidades_da_dtb(uf, pasta), ensure_ascii=False), encoding="utf-8")
    baixar_sem_esperar(URL_SICONFI, siconfi, LIMITE_SICONFI_S)
    return origem


def baixar_dtb(pasta: Path, hoje: date | None = None) -> Path:
    """O zip da DTB mais nova que o geoftp tem, do ano corrente até três anos antes, guardado em <pasta>/ibge. O geoftp
    sem conexão levanta FonteFora no primeiro ano pedido, sem tentar os anos anteriores."""
    ano = (hoje or date.today()).year
    for tentativa in range(ano, ano - 4, -1):
        destino = pasta / "ibge" / f"DTB_{tentativa}.zip"
        if destino.exists() and zipfile.is_zipfile(destino):
            return destino
        try:
            baixar_sem_esperar(URL_DTB.format(ano=tentativa), destino, LIMITE_DTB_S)
        except (urllib.error.HTTPError, comum.DownloadInvalido):  # o ano que não existe, ou o zip que não abre
            destino.unlink(missing_ok=True)
            continue
        if zipfile.is_zipfile(destino):
            return destino
        destino.unlink(missing_ok=True)
    raise FileNotFoundError(f"nenhuma DTB de {ano - 3} a {ano} no geoftp do IBGE")


def linhas_ods(conteudo: bytes) -> list[list[str]]:
    """As linhas da primeira planilha de um .ods (content.xml), com as células repetidas abertas."""
    linhas: list[list[str]] = []
    for linha in ET.fromstring(conteudo).iter(_TABELA + "table-row"):
        celulas: list[str] = []
        for celula in linha.findall(_TABELA + "table-cell"):
            repetir = min(int(celula.get(_TABELA + "number-columns-repeated", "1")), 32)
            celulas += ["".join(celula.itertext()).strip()] * repetir
        linhas.append(celulas)
    return linhas


def municipios_da_dtb(zip_dtb: Path, uf: str) -> list[dict]:
    """Os municípios da UF no formato da API de localidades: id, nome e regiao-imediata.nome."""
    with zipfile.ZipFile(zip_dtb) as externo:
        nome_ods = next(n for n in externo.namelist() if n.upper().endswith("_MUNICIPIOS.ODS"))
        with zipfile.ZipFile(externo.open(nome_ods)) as ods:
            linhas = linhas_ods(ods.read("content.xml"))
    cabecalho = next(i for i, linha in enumerate(linhas) if "Código Município Completo" in linha)
    colunas = linhas[cabecalho]
    c_uf, c_codigo = colunas.index("UF"), colunas.index("Código Município Completo")
    c_nome, c_imediata = colunas.index("Nome_Município"), colunas.index("Nome Região Geográfica Imediata")
    codigo_uf = comum.UF_CODIGO[uf]
    saida = []
    for linha in linhas[cabecalho + 1:]:
        if len(linha) <= max(c_uf, c_codigo, c_nome, c_imediata) or linha[c_uf] != codigo_uf:
            continue
        saida.append({"id": int(linha[c_codigo]), "nome": linha[c_nome], "regiao-imediata": {"nome": linha[c_imediata]}})
    if not saida:
        raise ValueError(f"a DTB {zip_dtb.name} nao tem municipio de {uf}")
    return saida


def localidades_da_dtb(uf: str, pasta: Path) -> list[dict]:
    return municipios_da_dtb(baixar_dtb(pasta), uf)


def ler_municipios(uf: str, pasta: Path) -> list[dict]:
    """Junta as duas fontes pelo código IBGE. Levanta ValueError se um município do IBGE não tem linha no Siconfi."""
    localidades, siconfi = arquivos(pasta, uf)
    entes = {
        str(item["cod_ibge"]): item
        for item in json.loads(siconfi.read_text(encoding="utf-8"))["items"]
        if item.get("uf") == uf and item.get("esfera") == "M"
    }
    saida = []
    for item in json.loads(localidades.read_text(encoding="utf-8")):
        ibge = str(item["id"])
        ente = entes.get(ibge)
        if ente is None and ibge in SEM_PREFEITURA:
            ente = {}
        if ente is None:
            raise ValueError(f"o municipio {ibge} {item['nome']} do IBGE nao esta no Siconfi")
        regiao = item.get("regiao-imediata") or {}
        saida.append(
            {
                "ibge": ibge,
                "nome": item["nome"],
                "uf": uf,
                "populacao": int(ente["populacao"]) if ente.get("populacao") is not None else None,
                "regiao_imediata": regiao.get("nome"),
                "cnpj_prefeitura": str(ente["cnpj"]).zfill(14) if ente.get("cnpj") else None,
            }
        )
    return sorted(saida, key=lambda m: m["ibge"])


def carregar(con: db.Conexao, municipios: list[dict]) -> int:
    """Grava a linha de cada cidade. Rodar de novo atualiza nome, população e região, e deixa sg_ue_tse, nota e onda como estão."""
    agora = db.agora_iso()
    with db.escrever(con):
        for m in municipios:
            con.execute(
                "INSERT INTO municipio (ibge, nome, uf, populacao, regiao_imediata, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (ibge) DO UPDATE SET nome = excluded.nome, uf = excluded.uf, populacao = excluded.populacao, "
                "regiao_imediata = excluded.regiao_imediata, atualizado_em = excluded.atualizado_em",
                (m["ibge"], m["nome"], m["uf"], m["populacao"], m["regiao_imediata"], agora),
            )
        comum.gravar_marca(con, FONTE, comum.hoje())
        comum.gravar_contagem(con, "ibge.municipios_lidos", len(municipios))
    return len(municipios)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.ibge")
    parser.add_argument("comando", choices=("baixar",))
    parser.add_argument("--uf", default="MG", choices=sorted(comum.UF_CODIGO))
    parser.add_argument("--pasta-dados", default=None)
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    try:
        origem = baixar(args.uf, pasta)
    except FonteFora as erro:
        print(f"ibge: FONTE FORA, nada baixado de {args.uf}: {erro}", file=sys.stderr)
        return CODIGO_FONTE_FORA
    print(f"ibge: {len(ler_municipios(args.uf, pasta))} municipios de {args.uf} em {pasta / 'ibge'} (origem {origem})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
