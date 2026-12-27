"""O preço homologado de cada item das compras do Portal Nacional de Contratações Públicas, pronto para a pesquisa de preços (27/12/2026).

Para que serve: a segunda fonte da base de preços, ao lado dos contratos do Tribunal de Contas de Minas (contato/precos_do_tribunal.py), com compras do país inteiro.
De onde vem: o governo federal publica os mesmos dados da consulta do rascunho 237 em arquivos por mês, no repositório de dados abertos de compras, e refaz os do
mês corrente todo domingo às 9h. Um mês são dois arquivos e uns 40 MB. A consulta pedida de um em um precisaria de uns 50 minutos por dia publicado, com três segundos
entre os pedidos, e o Portal respondeu 429 (pedidos demais) em 27/12/2026.
O arquivo só traz as compras que passaram pelo Compras.gov.br. As de prefeitura que usa outra plataforma ficam de fora, e delas a base tem os contratos do Tribunal.

Entrada: a pasta com compra_AAAA_MM.csv.zip e compra_item_AAAA_MM.csv.zip. `baixar` traz os que faltam ou mudaram, um por vez, e para no primeiro erro.
O que fica de fora: item sem vencedor, item sem preço, disputa por maior desconto ou maior lance (o número não é preço de uma unidade) e obra ou serviço de engenharia
(o decreto municipal 826/2023 não vale para eles, art. 1º, § 1º).
Saída: linhas de Preco com fonte "portal". A empresa só entra com CNPJ, e a pessoa física sai sem nome e sem documento.
"""
from __future__ import annotations

import csv
import io
import re
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path

from contato.precos_do_tribunal import _CNPJ, Preco, _limpo, _numero

REPOSITORIO = "https://repositorio.dados.gov.br/seges/comprasgov/pncp"
PAUSA_S = 3
_NAO_E_PRECO = ("Maior desconto", "Maior lance", "Maior retorno econômico")
_OBRA = re.compile(r"^\s*(execu[cç][aã]o d[aeo]s?\s+)?(obras?|constru[cç][aã]o|reforma|pavimenta[cç][aã]o|recapeamento|terraplen\w+|servi[cç]os?\s+(comuns?\s+)?de\s+engenharia|engenharia)\b", re.I)


class ArquivoIndisponivel(RuntimeError):
    """O repositório recusou ou não respondeu. A leitura para com o que já baixou."""


def meses(de: str, ate: str) -> list[str]:
    """Os meses entre dois, escritos AAAA-MM, com os dois dentro."""
    ano, mes = map(int, de.split("-"))
    lista = []
    while f"{ano:04d}-{mes:02d}" <= ate:
        lista.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return lista


def _abrir(url: str, so_cabecalho: bool = False):
    pedido = urllib.request.Request(url, method="HEAD" if so_cabecalho else "GET", headers={"User-Agent": "Mozilla/5.0 (leitura de dados abertos)"})
    try:
        return urllib.request.urlopen(pedido, timeout=90)
    except (urllib.error.URLError, TimeoutError) as erro:
        raise ArquivoIndisponivel(f"{url.rsplit('/', 1)[-1]}: {erro}") from erro


def baixar(pasta: Path, de: str, ate: str, espera: Callable[[float], None] = time.sleep, ja_lidos: Mapping[str, int] | None = None) -> list[str]:
    """Traz os meses pedidos, um arquivo por vez. O que já está na pasta com o mesmo tamanho da origem não é baixado de novo. Devolve os meses que mudaram.
    Na nuvem a pasta nasce vazia todo dia, e quem diz o que mudou é `ja_lidos`, o tamanho de cada arquivo que já entrou na base. O mês que o governo ainda não publicou fica para depois."""
    mudaram = []
    for m in meses(de, ate):
        tamanhos: dict[str, int] = {}
        for tipo in ("compra", "compra_item"):
            nome = f"{tipo}_{m.replace('-', '_')}.csv.zip"
            try:
                with _abrir(_endereco(m, nome), so_cabecalho=True) as r:
                    tamanhos[nome] = int(r.headers.get("Content-Length") or 0)
            except ArquivoIndisponivel as erro:
                if getattr(erro.__cause__, "code", None) != 404:
                    raise
            espera(PAUSA_S)
        if len(tamanhos) < 2 or (ja_lidos is not None and all(ja_lidos.get(n) == t for n, t in tamanhos.items())):
            continue
        for nome, tamanho in tamanhos.items():
            aqui = pasta / nome
            if aqui.exists() and aqui.stat().st_size == tamanho:
                continue
            parte = aqui.with_suffix(".parte")
            with _abrir(_endereco(m, nome)) as r, parte.open("wb") as f:
                while pedaco := r.read(1 << 20):
                    f.write(pedaco)
            parte.replace(aqui)
            mudaram.append(m)
            espera(PAUSA_S)
    return sorted(set(mudaram))


def _endereco(mes: str, nome: str) -> str:
    return f"{REPOSITORIO}/{mes[:4]}/{mes[5:]}/{nome}"


def _linhas(arquivo: Path) -> Iterator[dict[str, str]]:
    with zipfile.ZipFile(arquivo) as z, z.open(z.namelist()[0]) as cru:
        yield from csv.DictReader(io.TextIOWrapper(cru, encoding="utf-8-sig", newline=""), delimiter=";")


def dos_arquivos(compras: Iterable[dict[str, str]], itens: Iterable[dict[str, str]]) -> Iterator[Preco]:
    """Junta o item à compra dele e devolve o preço de cada item que teve vencedor."""
    donas = {c["cod_compra"]: (_limpo(c["orgao_entidade_razao_social"], 160), _limpo(c["unidade_orgao_municipio_nome"], 80).title(), c["unidade_orgao_uf_sigla"].strip().upper())
             for c in compras if c.get("contratacao_excluida") != "True" and not _OBRA.match(c.get("objeto_compra") or "")}
    for i in itens:
        dona, preco = donas.get(i["cod_compra"]), _numero(i["valor_unitario_resultado"] or "")
        descricao = _limpo(i["descricao_detalhada"] or "") or _limpo(i["descricao_resumida"] or "")
        dia, quem = (i["data_resultado"] or "")[:10], (i["cod_fornecedor"] or "").strip()
        if (dona is None or preco is None or not descricao or len(dia) != 10 or len(dona[2]) != 2 or i["situacao_compra_item_nome"] != "Homologado"
                or i["criterio_julgamento_nome"] in _NAO_E_PRECO or _OBRA.match(descricao)):
            continue
        cnpj = quem if _CNPJ.match(quem) else None
        yield Preco("portal", f"{i['numero_controle_PNCP_compra']}-{i['numero_item_pncp']}", dia, dona[0] or "órgão sem nome no arquivo", dona[1], dona[2], cnpj,
                    (_limpo(i["nome_fornecedor"] or "", 160) or None) if cnpj else None, i["numero_controle_PNCP_compra"], descricao, _limpo(i["unidade_medida"] or "", 40) or None,
                    _numero(i["quantidade_resultado"] or "") or _numero(i["quantidade"] or ""), preco)


def ler(pasta: Path, mes: str) -> Iterator[Preco]:
    """Os preços de um mês (AAAA-MM), dos arquivos já baixados."""
    nome = f"{mes.replace('-', '_')}.csv.zip"
    yield from dos_arquivos(_linhas(pasta / f"compra_{nome}"), _linhas(pasta / f"compra_item_{nome}"))
