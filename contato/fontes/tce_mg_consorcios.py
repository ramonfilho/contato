"""O leitor dos contratos do TCE-MG que acha as cidades que compõem cada consórcio (passo 4 do desenho de 11/12/2026).

Entrada: a pasta com os arquivos SICOM.<ano>.todos_municipios.contrato.zip do portal de dados abertos do TCE-MG
(https://dadosabertos.tce.mg.gov.br/), um por ano, cada um com um zip por cidade de Minas (853), e dentro dele os CSVs
do módulo de contratos, separados por ponto e vírgula. Dois deles entram aqui: contratos.csv (um contrato por linha, com
cod_municipio, que é o IBGE da cidade que contratou, dsc_objetocontrato e dat_assinatura) e contContrato.csv (o
contratado de cada contrato, com num_doc_credor e dsc_nome_credor). A cópia no Mac fica em
~/sistemas/venda/tce_mg/dt=<data>/, baixada pelo contato/jobs/tce_download.py.

Processamento: o contrato cujo contratado é um consórcio liga a cidade ao consórcio. O contratado é consórcio quando o
CNPJ dele está na lista recebida (os consórcios do cadastro ou da Receita) ou quando o nome dele diz consórcio pela regra
de contato/orgao_vindo_do_contrato.py (a agência reguladora intermunicipal com a palavra consórcio no nome entra, desde
12/12/2026, e a associação de municípios fica de fora). O contrato cujo
objeto fala em rateio é o contrato de rateio da lei 11.107/2005, que só a cidade consorciada assina, e vale mais do que
outro contrato com o consórcio. O contratado identificado por CPF fica de fora.

Saída: um par por consórcio e cidade, com de onde veio, a data do contrato mais recente, quantos contratos sustentam o
par e o nome do contratado como o TCE-MG escreveu, pronto para a operação consorcios.gravar_cidades da função do banco
(linhas_para_gravar tira os campos que a operação não recebe).
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable
from pathlib import Path

from contato.orgao_vindo_do_contrato import CONSORCIO, tipo_pelo_nome

RATEIO = "contrato_de_rateio_no_tce_mg"
OUTRO_CONTRATO = "outro_contrato_no_tce_mg"
FONTES = (RATEIO, OUTRO_CONTRATO)   # da mais forte para a mais fraca, os mesmos valores de contato/cidades_do_consorcio.py
CAMPOS_DA_GRAVACAO = ("cnpj_do_consorcio", "ibge_da_cidade", "de_onde_veio", "contrato_mais_recente_em")

_ARQUIVO_DO_ANO = re.compile(r"^SICOM\.(\d{4})\.todos_municipios\.contrato\.zip$")
_CNPJ = re.compile(r"^\d{14}$")
_IBGE = re.compile(r"^\d{7}$")
_DATA = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_RATEIO = re.compile(r"rateio", re.IGNORECASE)
_CONTRATOS = ".contrato.contratos.csv"
_CONTRATADOS = ".contrato.contContrato.csv"

# O objeto de alguns contratos passa dos 128 KB que o csv aceita por padrão (a primeira cidade lida em 12/12/2026 parou
# nele). O limite é o mesmo que contato/fontes/receita.py fixa ao ser importado, para os dois leitores concordarem.
csv.field_size_limit(10**7)


def arquivos_de_contratos(pasta: Path) -> list[Path]:
    """Os arquivos anuais de contratos da pasta, do ano mais antigo para o mais novo."""
    achados = [(int(m.group(1)), caminho) for caminho in Path(pasta).iterdir()
               if (m := _ARQUIVO_DO_ANO.match(caminho.name))]
    return [caminho for _, caminho in sorted(achados)]


def _texto(bruto: bytes) -> str:
    """O CSV do TCE-MG vem em UTF-8, e o arquivo antigo pode vir em latin-1: o acento errado quebraria a regra de nome."""
    try:
        return bruto.decode("utf-8")
    except UnicodeDecodeError:
        return bruto.decode("latin-1")


def _linhas(z: zipfile.ZipFile, sufixo: str) -> list[dict]:
    nomes = [nome for nome in z.namelist() if nome.endswith(sufixo)]
    if not nomes:
        return []
    with z.open(nomes[0]) as f:
        texto = _texto(f.read())
    return list(csv.DictReader(io.StringIO(texto, newline=""), delimiter=";"))


def _data_iso(valor: str | None) -> str | None:
    m = _DATA.match((valor or "").strip())
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def e_consorcio(cnpj: str, nome: str | None, consorcios: frozenset[str]) -> bool:
    return cnpj in consorcios or tipo_pelo_nome(nome, None) == CONSORCIO


def ler(pasta: Path, consorcios: Iterable[str] = ()) -> dict:
    """Lê todos os anos da pasta e devolve os pares consórcio e cidade, com os totais do que foi lido."""
    conhecidos = frozenset(consorcios)
    pares: dict[tuple[str, str], dict] = {}
    arquivos = arquivos_de_contratos(pasta)
    cidades: set[str] = set()
    contratos = contratos_com_consorcio = 0
    for arquivo in arquivos:
        with zipfile.ZipFile(arquivo) as ano:
            for membro in ano.namelist():
                if not membro.endswith(".zip"):
                    continue
                with ano.open(membro) as f:
                    bruto = f.read()
                with zipfile.ZipFile(io.BytesIO(bruto)) as cidade:
                    contratados: dict[str, list[dict]] = {}
                    for linha in _linhas(cidade, _CONTRATADOS):
                        contratados.setdefault(linha.get("seq_contrato", ""), []).append(linha)
                    for contrato in _linhas(cidade, _CONTRATOS):
                        ibge = (contrato.get("cod_municipio") or "").strip()
                        if not _IBGE.match(ibge):
                            continue
                        cidades.add(ibge)
                        contratos += 1
                        data = _data_iso(contrato.get("dat_assinatura"))
                        rateio = bool(_RATEIO.search(contrato.get("dsc_objetocontrato") or ""))
                        for contratado in contratados.get(contrato.get("seq_contrato", ""), []):
                            cnpj = (contratado.get("num_doc_credor") or "").strip()
                            nome = (contratado.get("dsc_nome_credor") or "").strip()
                            if not _CNPJ.match(cnpj) or not e_consorcio(cnpj, nome, conhecidos):
                                continue
                            contratos_com_consorcio += 1
                            par = pares.setdefault((cnpj, ibge), {
                                "cnpj_do_consorcio": cnpj, "ibge_da_cidade": ibge, "de_onde_veio": OUTRO_CONTRATO,
                                "contrato_mais_recente_em": None, "contratos": 0, "nome_do_consorcio": nome})
                            par["contratos"] += 1
                            if rateio:
                                par["de_onde_veio"] = RATEIO
                            if data is not None and (par["contrato_mais_recente_em"] is None
                                                     or data >= par["contrato_mais_recente_em"]):
                                par["contrato_mais_recente_em"] = data
                                par["nome_do_consorcio"] = nome
    return {"pares": [pares[chave] for chave in sorted(pares)], "arquivos": [a.name for a in arquivos],
            "cidades": len(cidades), "contratos": contratos, "contratos_com_consorcio": contratos_com_consorcio}


def linhas_para_gravar(pares: Iterable[dict]) -> list[dict]:
    """Só os quatro campos que a operação consorcios.gravar_cidades recebe."""
    return [{campo: par[campo] for campo in CAMPOS_DA_GRAVACAO} for par in pares]
