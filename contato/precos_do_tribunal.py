"""O preço de cada item dos contratos do Tribunal de Contas de Minas, pronto para a pesquisa de preços (27/12/2026).

Para que serve: a pesquisa de preços do sistema de compras precisa do que outros órgãos públicos já pagaram por cada item, com a data e a fonte. O
arquivo itemContrato do pacote do Tribunal traz uma linha por item de contrato, e o vlr_item é o preço de UMA unidade: em Contagem, a soma de
quantidade vezes preço fecha com o valor do contrato em 254 dos 270 contratos de 2025 (medido em 20/12/2026, rascunho 238, de onde vem esta leitura).

Entrada: a pasta com os pacotes já baixados pelo leitor do Tribunal (SICOM.<ano>.todos_municipios.contrato.zip e .orgao.zip). Nada é baixado aqui.
O que acontece: cada cidade é lida de uma vez, o item encontra o contrato dele (data da assinatura, órgão, empresa), e fica de fora o que não serve
como preço: obra e serviço de engenharia (o decreto municipal 826/2023 não vale para eles, art. 1º, § 1º), item sem preço, sem descrição ou sem data.
O mesmo item que o arquivo repete com o mesmo contrato, a mesma descrição e o mesmo preço entra uma vez.
Saída: linhas da tabela preco_de_compra_concluida (contato/precos_no_banco.py), com o órgão e a empresa ao lado. Empresa só com CNPJ: a pessoa física
sai sem nome e sem documento.
"""
from __future__ import annotations

import datetime as dt
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from contato import tce_mg

CSVS = ("contratos", "contContrato", "itemContrato")
DESCRICAO_MAXIMA = 400                      # o que passa disso é repetição do edital, e não muda qual produto é
_DE_OBRA = ("1 -", "4 -", "5 -", "6 -", "7 -")  # obras, concessão, permissão, alienação e compra para obra
_NUMERO = re.compile(r"^[0-9]+$")
_CNPJ = re.compile(r"^[0-9]{14}$")
_ESPACOS = re.compile(r"\s+")


class Preco(NamedTuple):
    fonte: str              # tribunal ou portal
    chave: str              # a chave do item na fonte: a mesma chave de novo troca a linha, e nunca repete
    dia: str                # AAAA-MM-DD: a assinatura do contrato, ou o resultado no Portal
    orgao: str              # o nome do órgão que comprou
    cidade: str
    uf: str
    cnpj: str | None        # da empresa que vendeu, só quando é empresa
    empresa: str | None
    compra: str             # como a pessoa acha a compra na fonte: "contrato 193/2024" ou o número do Portal
    descricao: str
    unidade: str | None
    quantidade: float | None
    preco: float            # de uma unidade, em reais


def _dia(texto: str) -> str | None:
    try:
        return dt.datetime.strptime(texto.strip(), "%Y%m%d").date().isoformat()
    except ValueError:
        return None


def _numero(texto: str) -> float | None:
    try:
        valor = float(texto)
    except ValueError:
        return None
    return valor if valor > 0 else None


def _limpo(texto: str, maximo: int = DESCRICAO_MAXIMA) -> str:
    return _ESPACOS.sub(" ", texto.replace("\x00", " ")).strip()[:maximo].strip()


def _da_cidade(csvs: dict, ibge: str, cidade: str, orgaos: dict) -> Iterator[Preco]:
    empresas: dict[str, tuple[str, str]] = {}
    for c in csvs.get("contContrato", []):
        doc = c.get("num_doc_credor", "").strip()
        if _CNPJ.match(doc):
            empresas.setdefault(c.get("seq_contrato", ""), (doc, _limpo(c.get("dsc_nome_credor", ""), 160)))
    contratos = {}
    for c in csvs.get("contratos", []):
        dia = _dia(c.get("dat_assinatura", ""))
        if dia and not c.get("dsc_naturezaobjeto", "").startswith(_DE_OBRA):
            contratos[c["seq_contrato"]] = (dia, f"contrato {c.get('num_contrato', '').strip()}/{c.get('num_ano_contrato', '').strip()}")
    vistos = set()
    for i in csvs.get("itemContrato", []):
        dono, chave = contratos.get(i.get("seq_contrato", "")), i.get("seq_item_contrato", "")
        preco, descricao = _numero(i.get("vlr_item", "")), _limpo(i.get("dsc_item", ""))
        if dono is None or preco is None or not descricao or not _NUMERO.match(chave) or i.get("cod_item_sinapi") or i.get("cod_item_sicro"):
            continue
        igual = (i["seq_contrato"], descricao, preco)
        if igual in vistos:
            continue
        vistos.add(igual)
        cnpj, empresa = empresas.get(i["seq_contrato"], (None, None))
        orgao = orgaos.get((ibge, i.get("seq_orgao", "")), {}).get("nome") or "órgão sem nome no arquivo"
        yield Preco("tribunal", chave, dono[0], _limpo(orgao, 160), cidade, "MG", cnpj, empresa or None, dono[1], descricao,
                    _limpo(i.get("dsc_unid_medida", ""), 40) or None, _numero(i.get("num_quant_item", "")), preco)


def ler(pasta: Path, ano: int, cidades: dict[str, str], so: set[str] | None = None) -> Iterator[Preco]:
    """Os preços de um ano, cidade a cidade. cidades é {ibge: nome}, e so corta a leitura a algumas cidades."""
    pacote = pasta / f"SICOM.{ano}.todos_municipios.contrato.zip"
    do_ano = pasta / f"SICOM.{ano}.todos_municipios.orgao.zip"
    orgaos = tce_mg.ler_orgaos(do_ano) if do_ano.exists() else {}
    with zipfile.ZipFile(pacote) as z:
        for _, ibge, nome in tce_mg.membros(pacote):
            if so is None or ibge in so:
                yield from _da_cidade(tce_mg._csvs_da_cidade(z.read(nome), CSVS), ibge, cidades.get(ibge, ibge), orgaos)
