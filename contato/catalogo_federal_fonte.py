"""O passo anterior à carga do catálogo federal: baixar o CATMAT e o CATSER da fonte oficial e convertê-los (19/12/2026).

Quem usa: a carga semanal do catálogo (contato/catalogo_federal.py lê o que este programa grava) e qualquer pessoa que precise refazer os dois
arquivos. Sem este passo a carga não se repete, porque o materiais.csv e o servicos.csv só existiam soltos no Mac.

Fonte oficial: o repositório de dados abertos da SEGES, no Compras.gov.br, nos dois endereços
    https://repositorio.dados.gov.br/seges/comprasgov/catalogo_cnbs/catmat.csv   (materiais, uns 130 MB, 347.425 itens em 19/12/2026)
    https://repositorio.dados.gov.br/seges/comprasgov/catalogo_cnbs/catser.csv   (serviços, uns 0,5 MB, 3.114 itens)
O LEIAME.md da mesma pasta diz: UTF-8, ponto e vírgula como separador, nome das colunas na primeira linha, e os dois arquivos substituídos
inteiros todo sábado às 6h. Em 19/12/2026 (um sábado) o servidor devolvia Last-Modified às 09:02 GMT, ou seja, 06:02 em Brasília, e o
Content-Length do catmat.csv era 129.889.190 bytes, o tamanho exato do arquivo que o Mac já tinha. É uma medida só: a regra do sábado ficou
confirmada por uma semana, e não por várias.

Entrada: o endereço (ou um arquivo local, para a prova) e o tipo, material ou servico.
O que acontece:
1- baixar: um pedido GET com leitura em fluxo (nunca o arquivo inteiro na memória, porque o destino é uma função de nuvem de 256 MB). O texto
   passa linha a linha pelo conversor e vai direto para o arquivo de saída. A memória guarda só o conjunto dos códigos já vistos (uns 350 mil
   números), para recusar código repetido.
2- converter: troca as colunas do dado aberto pelas da carga (codigo, descricao, grupo, classe, pdm, status), junta código e nome em
   "59 COMPONENTES ..." e troca a coluna de status True/False por ativo/inativo. Recusa na hora linha sem código, sem descrição, com
   código repetido ou com status diferente de True e False, porque a carga recusaria depois de ter gasto o download.
3- conferir: o tamanho lido tem de ser o Content-Length, e a impressão da versão (ETag e Last-Modified) tem de ser a mesma antes e depois do
   download. Se a fonte trocou o arquivo no meio da leitura, o download é descartado e tentado de novo (3 tentativas).
4- o arquivo só ganha o nome final depois de tudo conferido (grava num .parte e renomeia).
Saída: os dois CSV e o resumo da conferência, com a data de publicação da fonte e o aviso quando ela está mais velha que o último
sábado às 6h (a carga semanal ainda não substituiu o arquivo, ou a publicação atrasou).

Linha de comando:
    python -m contato.catalogo_federal_fonte baixar PASTA_DE_SAIDA
    python -m contato.catalogo_federal_fonte converter catmat.csv catser.csv PASTA_DE_SAIDA     (arquivos já baixados, sem rede)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import io
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Iterable, Iterator
from typing import IO, Callable

URL_BASE = "https://repositorio.dados.gov.br/seges/comprasgov/catalogo_cnbs/"
URL_MATERIAIS = URL_BASE + "catmat.csv"
URL_SERVICOS = URL_BASE + "catser.csv"
FUSO_BRASILIA = dt.timezone(dt.timedelta(hours=-3), "BRT")  # sem horário de verão desde 2019
HORA_DA_TROCA = dt.time(6, 0)  # sábado, 6h, segundo o LEIAME da fonte
TENTATIVAS = 3
TAMANHO_DO_PEDACO = 1024 * 1024
AGENTE = "Mozilla/5.0 (compatible; carga-catalogo-federal)"

COLUNAS = {
    "material": ["codigo", "descricao", "grupo", "classe", "pdm", "status"],
    "servico": ["codigo", "descricao", "grupo", "classe", "status"],
}
# As colunas do dado aberto de cada tipo (o que o conversor exige na primeira linha).
COLUNAS_DA_FONTE = {
    "material": ("codigoGrupo", "nomeGrupo", "codigoClasse", "nomeClasse", "codigoPdm", "nomePdm", "codigoItem", "descricaoItem",
                 "statusItem"),
    "servico": ("codigoGrupo", "nomeGrupo", "codigoClasse", "nomeClasse", "codigoServico", "nomeServico", "statusServico"),
}
_STATUS = {"True": "ativo", "False": "inativo"}


class FonteInvalida(ValueError):
    """O arquivo da fonte não está no formato esperado. Repetir o download não conserta."""


class DownloadIncompleto(FonteInvalida):
    """O arquivo veio cortado ou a fonte o trocou no meio da leitura. Repetir o download pode consertar."""


@dataclass
class Conversao:
    tipo: str
    linhas: int = 0
    ativos: int = 0
    inativos: int = 0
    bytes_lidos: int = 0


@dataclass
class Baixa:
    tipo: str
    destino: str
    conversao: Conversao
    ultima_modificacao: dt.datetime | None
    etag: str | None
    avisos: list[str] = field(default_factory=list)


def _linha_do_item(tipo: str, r: dict) -> tuple[str, str, list[str]]:
    """O código, a descrição e a linha de saída de uma linha do dado aberto. A ordem das colunas é a da carga."""
    grupo = f"{r['codigoGrupo']} {r['nomeGrupo']}"
    status = _STATUS.get(r["statusItem" if tipo == "material" else "statusServico"])
    if tipo == "material":
        codigo, descricao = r["codigoItem"], r["descricaoItem"]
        saida = [codigo, descricao, grupo, f"{r['codigoClasse']} {r['nomeClasse']}", f"{r['codigoPdm']} {r['nomePdm']}", status]
    else:
        codigo, descricao = r["codigoServico"], r["nomeServico"]
        classe = f"{r['codigoClasse']} {r['nomeClasse']}" if r["codigoClasse"] else ""  # serviço sem classe sai vazio
        saida = [codigo, descricao, grupo, classe, status]
    return codigo, descricao, saida


def linhas_convertidas(entrada: Iterable[str], tipo: str, nome: str = "arquivo") -> Iterator[list[str]]:
    """Lê o CSV da fonte em fluxo e devolve, uma a uma, as linhas já na forma da carga (sem o cabeçalho). Só guarda o conjunto dos códigos vistos."""
    if tipo not in COLUNAS:
        raise FonteInvalida(f"tipo desconhecido: {tipo!r}")
    leitor = csv.DictReader(entrada, delimiter=";", strict=True)
    faltam = [c for c in COLUNAS_DA_FONTE[tipo] if c not in (leitor.fieldnames or [])]
    if faltam:
        raise FonteInvalida(f"{nome}: faltam as colunas {faltam}")
    vistos: set[str] = set()
    total = 0
    for numero, linha in enumerate(leitor, start=2):
        codigo, descricao, nova = _linha_do_item(tipo, linha)
        if not (codigo or "").strip():
            raise FonteInvalida(f"{nome} linha {numero}: código vazio")
        if not (descricao or "").strip():
            raise FonteInvalida(f"{nome} linha {numero}: descrição vazia no código {codigo}")
        if codigo in vistos:
            raise FonteInvalida(f"{nome} linha {numero}: código repetido {codigo}")
        if nova[-1] is None:
            valor = linha["statusItem" if tipo == "material" else "statusServico"]
            raise FonteInvalida(f"{nome} linha {numero}: status {valor!r} no código {codigo} (esperado True ou False)")
        vistos.add(codigo)
        total += 1
        yield nova
    if not total:
        raise FonteInvalida(f"{nome}: arquivo sem nenhum item")


def converter(entrada: IO[str], saida: IO[str], tipo: str, nome: str = "arquivo") -> Conversao:
    """Lê o CSV da fonte em fluxo e grava o CSV da carga."""
    escritor = csv.writer(saida)
    escritor.writerow(COLUNAS[tipo] if tipo in COLUNAS else [])
    resultado = Conversao(tipo)
    for nova in linhas_convertidas(entrada, tipo, nome):
        escritor.writerow(nova)
        resultado.linhas += 1
        if nova[-1] == "ativo":
            resultado.ativos += 1
        else:
            resultado.inativos += 1
    return resultado


class ContadorDeBytes(io.RawIOBase):
    """Embrulha o fluxo de bytes e conta o que passou, para conferir contra o Content-Length."""

    def __init__(self, fluxo):
        super().__init__()
        self._fluxo = fluxo
        self.lidos = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        pedaco = self._fluxo.read(len(buffer))
        buffer[:len(pedaco)] = pedaco
        self.lidos += len(pedaco)
        return len(pedaco)


def texto_do_fluxo(fluxo_de_bytes) -> io.TextIOWrapper:
    return io.TextIOWrapper(io.BufferedReader(fluxo_de_bytes, TAMANHO_DO_PEDACO), encoding="utf-8-sig", newline="")


def ultimo_sabado_6h(agora: dt.datetime) -> dt.datetime:
    """O instante da troca semanal mais recente que já passou: o último sábado às 6h de Brasília."""
    local = agora.astimezone(FUSO_BRASILIA)
    dias = (local.weekday() - 5) % 7  # sábado é 5
    troca = dt.datetime.combine(local.date() - dt.timedelta(days=dias), HORA_DA_TROCA, tzinfo=FUSO_BRASILIA)
    if troca > local:
        troca -= dt.timedelta(days=7)
    return troca


def aviso_de_atraso(ultima_modificacao: dt.datetime | None, agora: dt.datetime) -> str | None:
    """O aviso quando o arquivo da fonte é mais velho que a última troca semanal. Sem a data, o aviso diz que não deu para conferir."""
    if ultima_modificacao is None:
        return "a fonte não devolveu Last-Modified: não deu para conferir se o arquivo é o da última troca de sábado"
    troca = ultimo_sabado_6h(agora)
    if ultima_modificacao < troca:
        return (f"o arquivo da fonte é de {ultima_modificacao.astimezone(FUSO_BRASILIA):%d/%m/%Y %H:%M}, anterior à última troca "
                f"semanal ({troca:%d/%m/%Y %H:%M}): a publicação atrasou ou a troca ainda não aconteceu")
    return None


def data_do_cabecalho(valor: str | None) -> dt.datetime | None:
    if not valor:
        return None
    try:
        return email.utils.parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        return None


def abrir_endereco(url: str, metodo: str = "GET", abrir_url: Callable = urllib.request.urlopen, timeout: int = 60):
    return abrir_url(urllib.request.Request(url, method=metodo, headers={"User-Agent": AGENTE}), timeout=timeout)


def baixar(url: str, destino: str | Path, tipo: str, abrir_url: Callable = urllib.request.urlopen,
           agora: dt.datetime | None = None, espera: float = 5.0) -> Baixa:
    """Baixa o arquivo da fonte em fluxo, converte e grava o destino. Tenta até 3 vezes se o arquivo veio cortado ou mudou no meio."""
    destino = Path(destino)
    ultimo_erro: Exception | None = None
    for tentativa in range(1, TENTATIVAS + 1):
        parte = destino.with_name(destino.name + ".parte")
        try:
            with abrir_endereco(url, "HEAD", abrir_url) as cabeca:
                etag_antes = cabeca.headers.get("ETag")
            with abrir_endereco(url, "GET", abrir_url) as resposta:
                cabecalhos = resposta.headers
                esperado = cabecalhos.get("Content-Length")
                contador = ContadorDeBytes(resposta)
                try:
                    with open(parte, "w", encoding="utf-8", newline="") as fo:
                        resultado = converter(texto_do_fluxo(contador), fo, tipo, nome=url.rsplit("/", 1)[-1])
                except (FonteInvalida, csv.Error, UnicodeDecodeError):
                    # arquivo cortado quebra o CSV no meio: com o tamanho errado, o culpado é o download e não o arquivo
                    if esperado is not None and int(esperado) != contador.lidos:
                        raise DownloadIncompleto(f"{url}: veio cortado, {contador.lidos} bytes de {esperado}") from None
                    raise
                resultado.bytes_lidos = contador.lidos
                if esperado is not None and int(esperado) != contador.lidos:
                    raise DownloadIncompleto(f"{url}: veio cortado, {contador.lidos} bytes de {esperado}")
                etag = cabecalhos.get("ETag")
                modificado = data_do_cabecalho(cabecalhos.get("Last-Modified"))
            with abrir_endereco(url, "HEAD", abrir_url) as cabeca:
                etag_depois = cabeca.headers.get("ETag")
            if len({e for e in (etag_antes, etag, etag_depois) if e}) > 1:
                raise DownloadIncompleto(f"{url}: a fonte trocou o arquivo durante o download ({etag_antes} / {etag} / {etag_depois})")
            os.replace(parte, destino)
            avisos = [a for a in (aviso_de_atraso(modificado, agora or dt.datetime.now(dt.timezone.utc)),) if a]
            return Baixa(tipo, str(destino), resultado, modificado, etag, avisos)
        except DownloadIncompleto as e:
            parte.unlink(missing_ok=True)
            ultimo_erro = e
        except (FonteInvalida, csv.Error, UnicodeDecodeError):
            parte.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            parte.unlink(missing_ok=True)
            ultimo_erro = e
        if tentativa < TENTATIVAS:
            time.sleep(espera)
    raise DownloadIncompleto(f"{url}: {TENTATIVAS} tentativas sem sucesso, a última: {ultimo_erro}")


def converter_arquivo(origem: str | Path, destino: str | Path, tipo: str) -> Conversao:
    """O mesmo conversor sobre um arquivo local, em fluxo. É o caminho da prova contra os arquivos que já existem."""
    destino = Path(destino)
    parte = destino.with_name(destino.name + ".parte")
    try:
        with open(origem, "rb") as fi, open(parte, "w", encoding="utf-8", newline="") as fo:
            resultado = converter(texto_do_fluxo(fi), fo, tipo, nome=Path(origem).name)
        os.replace(parte, destino)
    finally:
        parte.unlink(missing_ok=True)
    return resultado


def _imprime(r: Conversao, destino: str) -> None:
    print(f"{r.tipo}: {r.linhas} linhas ({r.ativos} ativas, {r.inativos} inativas) em {destino}")


def principal(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="comando", required=True)
    b = sub.add_parser("baixar", help="baixa da fonte oficial e converte")
    b.add_argument("pasta")
    c = sub.add_parser("converter", help="converte arquivos já baixados")
    c.add_argument("catmat")
    c.add_argument("catser")
    c.add_argument("pasta")
    a = p.parse_args(argv)
    pasta = Path(a.pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        if a.comando == "baixar":
            for url, tipo, nome in ((URL_MATERIAIS, "material", "materiais.csv"), (URL_SERVICOS, "servico", "servicos.csv")):
                r = baixar(url, pasta / nome, tipo)
                _imprime(r.conversao, r.destino)
                print(f"  fonte: Last-Modified {r.ultima_modificacao}, ETag {r.etag}")
                for aviso in r.avisos:
                    print(f"  AVISO: {aviso}")
        else:
            for origem, tipo, nome in ((a.catmat, "material", "materiais.csv"), (a.catser, "servico", "servicos.csv")):
                _imprime(converter_arquivo(origem, pasta / nome, tipo), str(pasta / nome))
    except FonteInvalida as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
