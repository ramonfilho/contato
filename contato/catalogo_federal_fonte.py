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
import http.client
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
TAMANHO_DA_FAIXA = 8 * 1024 * 1024   # um pedido por faixa de 8 MiB: 16 pedidos para os 130 MB do catmat
TENTATIVAS_POR_FAIXA = 6             # falhas seguidas sem avançar nenhum byte, antes de desistir
ESPERA_INICIAL_S = 2.0               # dobra a cada falha seguida (2, 4, 8, 16, 32), com teto de ESPERA_MAXIMA_S
ESPERA_MAXIMA_S = 60.0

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


def registrar(mensagem: str) -> None:
    """O log da carga: vai para o stderr, que na Lambda é o CloudWatch."""
    print(f"[compras-catalogo] {mensagem}", file=sys.stderr, flush=True)


class FonteMudou(DownloadIncompleto):
    """O ETag da fonte mudou no meio do download: o que já foi lido é de outra versão e a leitura tem de recomeçar."""


class LeitorPorFaixas(io.RawIOBase):
    """Lê o arquivo da fonte em faixas de bytes (Range), uma requisição por vez, com nova tentativa e espera crescente (19/12/2026).

    Entrada: o endereço, o ETag e o tamanho que o HEAD devolveu. Motivo: na primeira carga na nuvem a fonte derrubou com
    ConnectionResetError (Errno 104) o download único de 130 MB uns 15 s depois de começar, e uma faixa de 8 MiB cabe em poucos segundos.
    O que acontece: cada faixa vai com `Range: bytes=INICIO-FIM` e `If-Range: ETAG`. A resposta tem de ser 206 e começar no byte pedido.
    Se a conexão cai no meio da faixa, os bytes que chegaram ficam e a nova tentativa começa no primeiro byte que falta. As esperas
    entre tentativas são 2, 4, 8, 16 e 32 s, e a contagem zera quando uma tentativa avança. Resposta 200 (o servidor ignorou If-Range)
    vira um HEAD: ETag diferente é FonteMudou, e ETag igual quer dizer que o servidor não entende faixa.
    Saída: os bytes do arquivo, na ordem. Cada falha entra no log com o byte, a faixa, a tentativa e a resposta do servidor (código,
    cabeçalhos Server, Via e X-Cache, e o começo do corpo), que é o que separa "o servidor corta download longo" de "o servidor recusa
    o endereço da AWS": recusa aparece como código 403 (ou semelhante) já no primeiro byte, corte aparece como queda no meio, em byte > 0."""

    def __init__(self, url: str, etag: str, total: int, abrir_url: Callable = urllib.request.urlopen, *,
                 tamanho_da_faixa: int = TAMANHO_DA_FAIXA, tentativas: int = TENTATIVAS_POR_FAIXA,
                 espera_inicial: float = ESPERA_INICIAL_S, espera_maxima: float = ESPERA_MAXIMA_S,
                 dormir: Callable[[float], None] = time.sleep, log: Callable[[str], None] = registrar,
                 relogio: Callable[[], float] = time.monotonic, timeout: int = 60):
        super().__init__()
        self.url, self.etag, self.total = url, etag, total
        self.headers = {"Content-Length": str(total), "ETag": etag}   # a mesma forma de uma resposta inteira, para quem lê
        self._abrir, self._faixa, self._tentativas = abrir_url, tamanho_da_faixa, tentativas
        self._espera_inicial, self._espera_maxima = espera_inicial, espera_maxima
        self._dormir, self._log, self._relogio, self._timeout = dormir, log, relogio, timeout
        self._posicao = 0     # o próximo byte do arquivo que ainda não foi entregue a quem lê
        self._pedaco = b""
        self._deslocamento = 0
        self._inicio = relogio()
        self.pedidos = 0
        self.falhas = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        if self._deslocamento >= len(self._pedaco):
            if self._posicao >= self.total:
                return 0
            self._pedaco, self._deslocamento = self._buscar(), 0
        n = min(len(buffer), len(self._pedaco) - self._deslocamento)
        buffer[:n] = self._pedaco[self._deslocamento:self._deslocamento + n]
        self._deslocamento += n
        return n

    def resumo(self) -> str:
        segundos = max(self._relogio() - self._inicio, 1e-9)
        return (f"{self.url.rsplit('/', 1)[-1]}: {self._posicao} de {self.total} bytes em {self.pedidos} faixas, {self.falhas} falhas "
                f"repetidas, {segundos:.1f} s, {self._posicao / segundos / 1e6:.2f} MB/s")

    def _buscar(self) -> bytes:
        inicio_da_faixa = self._posicao
        fim = min(inicio_da_faixa + self._faixa, self.total) - 1   # inclusive, como no cabeçalho Range
        recebido = bytearray()
        seguidas = 0
        espera = self._espera_inicial
        while inicio_da_faixa + len(recebido) <= fim:
            byte = inicio_da_faixa + len(recebido)
            antes = len(recebido)
            self.pedidos += 1
            t0 = self._relogio()
            try:
                self._ler_ate_o_fim(byte, fim, recebido)
                seguidas = 0
            except FonteMudou:
                raise
            except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as erro:
                self.falhas += 1
                avancou = len(recebido) > antes
                seguidas = 1 if avancou else seguidas + 1
                if avancou:
                    espera = self._espera_inicial
                what = self._descreve(erro)
                self._log(f"FALHA {self.url.rsplit('/', 1)[-1]} faixa {byte}-{fim} tentativa {seguidas}/{self._tentativas}: {what}; "
                          f"chegaram {len(recebido) - antes} bytes desta tentativa em {self._relogio() - t0:.1f} s; "
                          f"arquivo em {inicio_da_faixa + len(recebido)} de {self.total} bytes")
                imediata = isinstance(erro, urllib.error.HTTPError) and erro.code in (404, 416)
                if imediata or seguidas >= self._tentativas:
                    raise DownloadIncompleto(
                        f"{self.url}: parou no byte {inicio_da_faixa + len(recebido)} de {self.total} depois de {seguidas} "
                        f"tentativa(s) seguida(s): {what}") from None
                self._dormir(espera)
                espera = min(espera * 2, self._espera_maxima)
        self._posicao = fim + 1
        return bytes(recebido)

    @staticmethod
    def _descreve(erro: BaseException) -> str:
        if isinstance(erro, urllib.error.HTTPError):
            corpo = b""
            try:
                corpo = erro.read(200)
            except Exception:  # noqa: BLE001 - o corpo só ajuda no log
                pass
            cab = erro.headers or {}
            extras = ", ".join(f"{k}={cab.get(k)!r}" for k in ("Server", "Via", "X-Cache", "Retry-After") if cab.get(k))
            return f"HTTP {erro.code} {erro.reason} ({extras}) corpo {corpo[:200]!r}"
        return f"{type(erro).__name__}: {erro}"

    def _ler_ate_o_fim(self, byte: int, fim: int, recebido: bytearray) -> None:
        pedido = urllib.request.Request(self.url, headers={"User-Agent": AGENTE, "Range": f"bytes={byte}-{fim}", "If-Range": self.etag})
        with self._abrir(pedido, timeout=self._timeout) as resposta:
            codigo = getattr(resposta, "status", None) or 206
            if codigo == 200:
                self._confere_se_mudou(byte)
            cab = resposta.headers
            inicio_dito = (cab.get("Content-Range") or "").replace("bytes ", "").split("-")[0]
            if codigo != 206 or inicio_dito != str(byte):
                raise FaixasIndisponiveis(f"{self.url}: pedi bytes={byte}-{fim} e veio HTTP {codigo} Content-Range {cab.get('Content-Range')!r}")
            if cab.get("ETag") not in (None, self.etag):
                raise FonteMudou(f"{self.url}: o ETag mudou de {self.etag} para {cab.get('ETag')} no byte {byte}")
            while len(recebido) < fim - (self._posicao) + 1:
                pedaco = resposta.read(256 * 1024)
                if not pedaco:
                    raise http.client.IncompleteRead(b"", fim - byte + 1)
                recebido.extend(pedaco)
                if self._posicao + len(recebido) > fim + 1:
                    raise FaixasIndisponiveis(f"{self.url}: a faixa {byte}-{fim} veio com bytes a mais")

    def _confere_se_mudou(self, byte: int) -> None:
        with abrir_endereco(self.url, "HEAD", self._abrir) as cabeca:
            atual = cabeca.headers.get("ETag")
        if atual != self.etag:
            raise FonteMudou(f"{self.url}: o ETag mudou de {self.etag} para {atual} no byte {byte}")
        raise FaixasIndisponiveis(f"{self.url}: o servidor devolveu o arquivo inteiro (HTTP 200) a um pedido de faixa, sem mudar de versão")


class FaixasIndisponiveis(DownloadIncompleto):
    """O servidor não atendeu o pedido de faixa como devia: não adianta repetir."""


def abrir_fonte(url: str, cabecalhos_do_head, abrir_url: Callable = urllib.request.urlopen, *, em_faixas: bool = True, **opcoes):
    """O que ler o arquivo da fonte: por faixas quando o HEAD diz que o servidor aceita (Accept-Ranges: bytes, Content-Length e ETag), e
    num GET único quando não diz. Os dois servem de gerenciador de contexto, têm .read() e .headers com Content-Length e ETag."""
    total = cabecalhos_do_head.get("Content-Length")
    etag = cabecalhos_do_head.get("ETag")
    aceita = "bytes" in (cabecalhos_do_head.get("Accept-Ranges") or "").lower()
    if em_faixas and aceita and total and etag:
        return LeitorPorFaixas(url, etag, int(total), abrir_url, **opcoes)
    registrar(f"{url.rsplit('/', 1)[-1]}: o HEAD nao anuncia faixas (Accept-Ranges={cabecalhos_do_head.get('Accept-Ranges')!r}), lendo num GET so")
    return abrir_endereco(url, "GET", abrir_url)


def baixar(url: str, destino: str | Path, tipo: str, abrir_url: Callable = urllib.request.urlopen,
           agora: dt.datetime | None = None, espera: float = 5.0, opcoes_de_faixa: dict | None = None) -> Baixa:
    """Baixa o arquivo da fonte em fluxo, converte e grava o destino. Tenta até 3 vezes se o arquivo veio cortado ou mudou no meio."""
    destino = Path(destino)
    ultimo_erro: Exception | None = None
    for tentativa in range(1, TENTATIVAS + 1):
        parte = destino.with_name(destino.name + ".parte")
        try:
            with abrir_endereco(url, "HEAD", abrir_url) as cabeca:
                etag_antes = cabeca.headers.get("ETag")
                cabecalhos_da_cabeca = dict(cabeca.headers)
            with abrir_fonte(url, cabecalhos_da_cabeca, abrir_url, **(opcoes_de_faixa or {})) as resposta:
                cabecalhos = resposta.headers
                esperado = cabecalhos.get("Content-Length")
                contador = ContadorDeBytes(resposta)
                try:
                    with open(parte, "w", encoding="utf-8", newline="") as fo:
                        resultado = converter(texto_do_fluxo(contador), fo, tipo, nome=url.rsplit("/", 1)[-1])
                except DownloadIncompleto:
                    raise
                except (FonteInvalida, csv.Error, UnicodeDecodeError):
                    # arquivo cortado quebra o CSV no meio: com o tamanho errado, o culpado é o download e não o arquivo
                    if esperado is not None and int(esperado) != contador.lidos:
                        raise DownloadIncompleto(f"{url}: veio cortado, {contador.lidos} bytes de {esperado}") from None
                    raise
                if isinstance(resposta, LeitorPorFaixas):
                    registrar(resposta.resumo())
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
        except FaixasIndisponiveis:
            parte.unlink(missing_ok=True)
            raise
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
