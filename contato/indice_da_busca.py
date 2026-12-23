"""O índice próprio da busca de compra parecida: montagem, novidades do dia e leitura (item 0.1.12 do fluxo da compra, migração 0033).

Para que serve: a busca em outros órgãos (contato/compra_parecida_na_captacao.py) lê de 4 a 5 mil páginas soltas do disco por pedido, e no
banco de 1 GB ela é cancelada no teto de 8 s. Aqui cada palavra já guarda as posições das publicações que a têm, e a mesma regra roda sobre
essas listas, sem abrir o texto das 6.000 candidatas.

As publicações de 2024 em diante que a busca pode devolver ficam em blocos de dias inteiros, com perto de 67 mil cada, da mais nova para a
mais velha. Dentro do bloco cada uma tem uma posição. São três listas por palavra: r (o radical está no vetor da migração 0029, e escolhe a
candidata), s (o radical sai das formas do objeto, e dá a nota) e f (a forma exata, que dá a nota cheia). Os dados de cada publicação só são
abertos para as finalistas de cada grupo, e a tabela indice_da_busca_compra diz onde estão os outros contratos da mesma compra.

montar: lê a publicacao e a palavras_da_publicacao uma vez, na ordem em que estão no disco, monta os blocos em arquivo local e grava no lado
   parado. O freio segura a média de leitura e de gravação abaixo do que o disco do banco sustenta sem gastar o saldo dele.
novidades: junta num bloco só tudo o que mudou desde a montagem (a fila que os gatilhos da migração 0033 preenchem) e marca na base as
   posições trocadas. A base não é regravada. Quando a fila passa de MAXIMO_NA_FILA, ou as novidades de MAXIMO_DE_NOVIDADES, é hora de
   montar de novo.
buscar: a leitura. Devolve None quando o índice não serve (não montado, ou ano pedido antes de 2024), e a busca segue pelo caminho antigo.

O que muda para quem usa: a publicação nova entra na busca na rodada de novidades, e não mais na hora. A que foi cancelada ou apagada depois
da rodada some na hora, porque a linha é conferida na publicacao antes de sair.
Como se prova: tests/test_indice_da_busca.py compara a lista com a do caminho antigo.
"""
from __future__ import annotations

import array
import bisect
import collections
import contextlib
import datetime as dt
import hashlib
import heapq
import math
import pickle
import re
import struct
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from psycopg.errors import QueryCanceled
from psycopg.rows import tuple_row

from contato import base_de_leitura as leitura
from contato import db

PRIMEIRO_ANO = 2024
PUBLICACOES_POR_BLOCO = 65_000
MAXIMO_DE_NOVIDADES = 400_000
MAXIMO_NA_FILA = 150_000                 # acima disto a montagem inteira custa menos que buscar as linhas uma a uma
PAGINAS_POR_MUDANCA = 4                  # duas tabelas, com o índice de cada uma, em lugares soltos do disco
PAGINA = 8192
PAGINAS_POR_PEDACO = 512                 # 4 MB por leitura
MB_POR_SEGUNDO = 4.0                     # o db.t4g.micro sustenta 10,88 MB por segundo sem gastar o saldo do disco
GRAVACAO_POR_BYTE = 2.5                  # cada byte gravado vira tabela, índice e registro de transações
LENTIDAO = 4.0                           # pedaço que leva mais que isto vezes o previsto quer dizer disco sem saldo
PAUSA_NA_LENTIDAO_S = 30.0
BLOCOS_POR_VEZ = 3
CONTRATOS_POR_LINHA = 80                 # 80 vezes 22 bytes: a linha da tabela de compras cabe na página, sem ir para fora dela
TRAVA = "indice_da_busca"
_SEP = "\x1f"
_DA_COMPRA = struct.Struct("<qqhI")        # a compra, o momento, o bloco e a posição
_DATA = re.compile(r"^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d):(\d\d))?")
_GRUPOS = {"minas": 1, "brasil": 2, "federal": 3}
_NOMES = ("", "minas", "brasil", "federal")
PODE_SAIR = "(p.cancelada = 0 AND (p.esfera IN ('M', 'F') OR p.fonte = 'tce_mg'))"


class PrecisaMontarDeNovo(RuntimeError):
    """As novidades passaram do que um bloco só aguenta: rode a montagem."""


class JaRodando(RuntimeError):
    """Outra montagem ou rodada de novidades está em curso."""


# ------------------------------------------------------------------------------------------------ peças comuns

def momento(data: str | None) -> int | None:
    """A data como número que ordena igual ao texto: AAAAMMDD e a hora. Só o dia fica antes da meia-noite escrita, como no texto."""
    casou = _DATA.match(data or "")
    if casou is None:
        return None
    a, m, d, h, mi, s = casou.groups()
    return int(a + m + d) * 1_000_000 + (0 if h is None else int(h + mi + s) + 1)


def _h8(texto: str) -> int:
    return struct.unpack("<q", hashlib.blake2b(texto.encode(), digest_size=8).digest())[0]


def _codifica(posicoes: list[int], total: int) -> bytes:
    """Lista de 4 bytes por posição quando a palavra é rara, e um bit por publicação do bloco quando é comum. Vai o que ocupa menos."""
    if len(posicoes) * 4 < total // 8:
        return array.array("I", posicoes).tobytes()
    mapa = bytearray(total // 8 + 1)
    for i in posicoes:
        mapa[i >> 3] |= 1 << (i & 7)
    return bytes(mapa)


def _posicoes(dado: bytes, n: int, total: int) -> list[int]:
    if n * 4 < total // 8:
        return list(array.array("I", dado))
    return _ligados(dado)


def _ligados(mapa: bytes) -> list[int]:
    return [i * 8 + j for i, v in enumerate(mapa) if v for j in range(8) if v >> j & 1]


def _bits(dado: bytes, n: int, total: int) -> int:
    """A lista guardada como um inteiro com um bit por publicação do bloco."""
    if n * 4 < total // 8:
        mapa = bytearray(total // 8 + 1)
        for i in array.array("I", dado):
            mapa[i >> 3] |= 1 << (i & 7)
        dado = bytes(mapa)
    return int.from_bytes(dado, "little")


class Freio:
    """Segura a média de bytes por segundo. Pedaço muito mais lento que o previsto é sinal de disco sem saldo, e ganha uma pausa longa."""

    def __init__(self, mb_por_segundo: float, *, dorme: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                 avisa: Callable[[str], None] = print, ate: float | None = None):
        self.por_segundo, self.dorme, self.relogio, self.avisa, self.ate = mb_por_segundo * 1_000_000, dorme, relogio, avisa, ate
        self.bytes = 0
        self.pausas_longas = 0

    def passa(self, quantos: float, passou: float = 0.0, no_banco: float | None = None) -> None:
        """quantos bytes foram, em quanto tempo ao todo (passou), e quanto desse tempo foi do banco (sem o número, o tempo todo)."""
        self.bytes += int(quantos)
        if self.ate is not None and self.relogio() > self.ate:
            raise TimeoutError("a rodada passou do tempo dela e parou sem trocar o indice em uso")
        previsto, espera = quantos / self.por_segundo, passou if no_banco is None else no_banco
        if espera > max(LENTIDAO * previsto, 2.0):
            self.pausas_longas += 1
            self.avisa(f"disco lento: {quantos / 1e6:.1f} MB em {espera:.1f} s, pausa de {PAUSA_NA_LENTIDAO_S:.0f} s")
            self.dorme(PAUSA_NA_LENTIDAO_S)
        elif previsto > passou:
            self.dorme(previsto - passou)


@contextlib.contextmanager
def _uma_por_vez(con: db.Conexao) -> Iterator[None]:
    if not con.execute("SELECT pg_try_advisory_lock(hashtext(current_schema() || %s)) AS ok", (TRAVA,)).fetchone()["ok"]:
        raise JaRodando("outra rodada do indice da busca esta em curso")
    try:
        yield
    finally:
        if not con.closed:
            con.execute("SELECT pg_advisory_unlock(hashtext(current_schema() || %s))", (TRAVA,))


@contextlib.contextmanager
def _retrato(con: db.Conexao) -> Iterator[None]:
    """Uma transação só de leitura que enxerga o banco parado no instante em que começou."""
    con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        yield
    except BaseException:
        if not con.closed:
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def _controle(con: db.Conexao) -> Any:
    return con.execute("SELECT base, novidade, base_montada_em, novidade_em FROM indice_da_busca_controle WHERE id = 1").fetchone()


def _tira_da_fila(con: db.Conexao, lidas: list[tuple[str, str, int]]) -> None:
    for k in range(0, len(lidas), 5000):
        lote = lidas[k:k + 5000]
        con.execute("DELETE FROM indice_da_busca_fila f USING unnest(%s::text[], %s::text[], %s::bigint[]) AS x(fonte, chave, vez) "
                    "WHERE f.fonte = x.fonte AND f.chave_origem = x.chave AND f.vez = x.vez",
                    ([v[0] for v in lote], [v[1] for v in lote], [v[2] for v in lote]))


class _Radicais:
    """O radical de cada forma pelo dicionário do Postgres, perguntado uma vez por forma."""

    def __init__(self, con: db.Conexao):
        self.con = con
        self.de: dict[str, str | None] = {}

    def aprende(self, formas: Iterable[str]) -> None:
        novas = sorted(set(formas) - self.de.keys())
        for k in range(0, len(novas), 20_000):
            for linha in self.con.execute("SELECT x.f, (ts_lexize('portuguese_stem', x.f))[1] AS r FROM unnest(%s::text[]) AS x(f)",
                                          (novas[k:k + 20_000],)).fetchall():
                self.de[linha["f"]] = linha["r"]


def _em_ordem(con: db.Conexao, chaves: list[str], momentos: list[int]) -> list[int]:
    """A ordem das candidatas da busca: a mais nova primeiro e, no empate, a chave na ordem do próprio banco."""
    return [linha["i"] - 1 for linha in con.execute(
        "SELECT x.i FROM unnest(%s::text[], %s::bigint[]) WITH ORDINALITY AS x(chave, momento, i) ORDER BY x.momento DESC, x.chave, x.i",
        (chaves, momentos)).fetchall()]


class _Bloco:
    """As publicações de um bloco, já em ordem, com as três listas de cada palavra."""

    def __init__(self) -> None:
        self.fonte: list[str] = []
        self.chave: list[str] = []
        self.momento: list[int] = []
        self.tipo = bytearray()                # o grupo vezes 2, mais 1 quando é contrato, mais 8 quando a base já tinha a publicação
        self.compra: list[int] = []
        self.listas: dict[str, list[int]] = {}

    def acrescenta(self, fonte: str, chave: str, quando: int, grupo: int, contrato: int, compra: int, formas: Iterable[str],
                   vetor: Iterable[str], radicais: dict[str, str | None], da_base: bool = False) -> None:
        i = len(self.chave)
        self.fonte.append(fonte)
        self.chave.append(chave)
        self.momento.append(quando)
        self.tipo.append(grupo * 2 + contrato + 8 * da_base)
        self.compra.append(compra)
        listas = self.listas
        for p in vetor:
            if leitura._palavra_que_conta(p):
                listas.setdefault("r" + p, []).append(i)
        dos_radicais = set()
        for f in formas:
            r = radicais.get(f)
            if r and leitura._palavra_que_conta(r):
                listas.setdefault("f" + f, []).append(i)
                dos_radicais.add(r)
        for r in dos_radicais:
            listas.setdefault("s" + r, []).append(i)

    def linha(self) -> tuple[Any, ...]:
        n = len(self.chave)
        dias: list[int] = []
        inicios: list[int] = []
        for i, m in enumerate(self.momento):
            if not dias or dias[-1] != m // 1_000_000:
                dias.append(m // 1_000_000)
                inicios.append(i)
        q = lambda v: array.array("q", v).tobytes()  # noqa: E731
        return n, dias, inicios, bytes(self.tipo), q(self.momento), q(_h8(f + "|" + c) for f, c in zip(self.fonte, self.chave))

    def compras(self, bloco: int) -> list[tuple[int, int, int, int]]:
        return sorted((c, m, bloco, i) for i, (c, m) in enumerate(zip(self.compra, self.momento)))

    def palavras(self, radicais: dict[str, str | None] | None = None) -> Iterator[tuple[str, int, bytes]]:
        """As linhas de palavra. Com os radicais, a lista igual à do radical não se repete: a s igual à r não sai, e a f igual à s sai só com
        o n negativo. As três são iguais na maioria das palavras."""
        n, listas = len(self.chave), self.listas
        for palavra in sorted(listas):
            lista = listas[palavra]
            if radicais is not None:
                if palavra[0] == "s" and listas.get("r" + palavra[1:]) == lista:
                    continue
                if palavra[0] == "f" and listas["s" + str(radicais[palavra[1:]])] == lista:
                    yield palavra, -len(lista), b""
                    continue
            yield palavra, len(lista), _codifica(lista, n)
        if radicais is not None:   # o radical que só o vetor tem precisa dizer que a s dele é vazia
            for palavra in listas:
                if palavra[0] == "r" and "s" + palavra[1:] not in listas:
                    yield "s" + palavra[1:], 0, b""


def _grava_bloco(con: db.Conexao, lado: int, bloco: int, b: _Bloco, freio: Freio) -> None:
    t = time.monotonic()
    linha = b.linha()
    con.execute(f"INSERT INTO indice_da_busca_bloco_{lado} (bloco, n, dias, inicios, tipo, momento, chave) VALUES (%s, %s, %s, %s, %s, %s, %s)", (bloco, *linha))
    quantos = sum(len(x) for x in linha if isinstance(x, bytes))
    with con.cursor() as cur, cur.copy(f"COPY indice_da_busca_posicao_{lado} (bloco, pos, compra, fonte, chave_origem) FROM STDIN") as copia:
        for i, (f, c) in enumerate(zip(b.fonte, b.chave)):
            copia.write_row((bloco, i, b.compra[i], f, c))
            quantos += 48 + len(f) + len(c)
    freio.passa(quantos * GRAVACAO_POR_BYTE, time.monotonic() - t)


def _grava_palavras(con: db.Conexao, lado: int, linhas: Iterable[tuple[str, int, int, bytes]], freio: Freio) -> int:
    """Um COPY só, na ordem (palavra, bloco): as linhas da mesma palavra ficam vizinhas no disco."""
    quantas, junto, t = 0, 0, time.monotonic()
    with con.cursor() as cur, cur.copy(f"COPY indice_da_busca_palavra_{lado} (palavra, bloco, n, posicoes) FROM STDIN (FORMAT BINARY)") as copia:
        copia.set_types(["text", "int4", "int4", "bytea"])
        for linha in linhas:
            copia.write_row(linha)
            quantas += 1
            junto += 60 + len(linha[0]) + len(linha[3])
            if junto > 1_000_000:
                freio.passa(junto * GRAVACAO_POR_BYTE, time.monotonic() - t)
                junto, t = 0, time.monotonic()
    freio.passa(junto * GRAVACAO_POR_BYTE)
    return quantas


def _grava_compras(con: db.Conexao, lado: int, em_ordem: Iterable[tuple[int, int, int, int]], freio: Freio) -> None:
    """Onde estão as publicações de cada compra. Cada linha junta várias compras vizinhas, e uma compra nunca fica dividida entre duas."""
    juntas, primeira, ultima, junto, t = bytearray(), 0, None, 0, time.monotonic()
    with con.cursor() as cur, cur.copy(f"COPY indice_da_busca_compra_{lado} (primeira, onde) FROM STDIN (FORMAT BINARY)") as copia:
        copia.set_types(["int8", "bytea"])
        for entrada in em_ordem:
            if entrada[0] != ultima and len(juntas) >= CONTRATOS_POR_LINHA * _DA_COMPRA.size:
                copia.write_row((primeira, bytes(juntas)))
                junto += 60 + len(juntas)
                juntas.clear()
                if junto > 1_000_000:
                    freio.passa(junto * GRAVACAO_POR_BYTE, time.monotonic() - t)
                    junto, t = 0, time.monotonic()
            if not juntas:
                primeira = entrada[0]
            juntas += _DA_COMPRA.pack(*entrada)
            ultima = entrada[0]
        if juntas:
            copia.write_row((primeira, bytes(juntas)))
    freio.passa((junto + len(juntas)) * GRAVACAO_POR_BYTE)


# ------------------------------------------------------------------------------------------------ a montagem

class _PorDia:
    """Linhas de texto separadas em um arquivo por dia, juntadas na memória e gravadas de tempo em tempo."""

    def __init__(self, pasta: Path, prefixo: str):
        self.pasta, self.prefixo, self.tamanho = pasta, prefixo, 0
        self.guardadas: collections.defaultdict[int, list[str]] = collections.defaultdict(list)
        self.quantas: collections.Counter[int] = collections.Counter()

    def caminho(self, dia: int) -> Path:
        return self.pasta / f"{self.prefixo}_{dia}.txt"

    def poe(self, dia: int, campos: tuple[str, ...]) -> None:
        linha = _SEP.join(campos)
        self.guardadas[dia].append(linha)
        self.quantas[dia] += 1
        self.tamanho += len(linha)
        if self.tamanho > 32_000_000:
            self.despeja()

    def despeja(self) -> None:
        for dia, linhas in self.guardadas.items():
            with self.caminho(dia).open("a", encoding="utf-8", newline="\n") as arquivo:
                arquivo.write("\n".join(linhas) + "\n")
        self.guardadas.clear()
        self.tamanho = 0

    def le(self, dia: int) -> list[list[str]]:
        caminho = self.caminho(dia)
        if not caminho.exists():
            return []
        with caminho.open(encoding="utf-8", newline="\n") as arquivo:
            return [linha[:-1].split(_SEP) for linha in arquivo]


def _em_pedacos(con: db.Conexao, tabela: str, consulta: str, freio: Freio) -> Iterator[list[tuple[Any, ...]]]:
    """A tabela inteira na ordem do disco, um pedaço de páginas por vez, com o freio entre um pedaço e outro."""
    paginas = int(con.execute("SELECT pg_relation_size(%s::regclass) / %s AS n", (tabela, PAGINA)).fetchone()["n"])
    with con.cursor(row_factory=tuple_row) as cur:
        for inicio in range(0, paginas, PAGINAS_POR_PEDACO):
            t = time.monotonic()
            linhas = cur.execute(consulta, (f"({inicio},0)", f"({inicio + PAGINAS_POR_PEDACO},0)")).fetchall()
            levou = time.monotonic() - t
            yield linhas
            freio.passa(min(PAGINAS_POR_PEDACO, paginas - inicio) * PAGINA, time.monotonic() - t, levou)


def montar(con: db.Conexao, *, mb_por_segundo: float = MB_POR_SEGUNDO, pasta: str | None = None, por_bloco: int = PUBLICACOES_POR_BLOCO,
           minutos: float | None = None, avisa: Callable[[str], None] = print, dorme: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Monta a base inteira no lado parado e troca. Se cair no meio, o índice em uso continua como estava, e a rodada seguinte recomeça."""
    inicio = time.monotonic()
    freio = Freio(mb_por_segundo, dorme=dorme, avisa=avisa, ate=None if minutos is None else inicio + minutos * 60)
    with _uma_por_vez(con), tempfile.TemporaryDirectory(dir=pasta) as temporaria:
        lido = _le_para_a_montagem(con, Path(temporaria), freio)
        lidos = freio.bytes
        avisa(f"lidas {sum(lido.textos.quantas.values())} publicacoes e {len(lido.df)} palavras, {lidos / 1e6:.0f} MB em {time.monotonic() - inicio:.0f} s")
        lado = 2 if _controle(con)["base"] == 1 else 1
        for tabela in ("palavra", "posicao", "bloco", "compra", "raridade"):
            con.execute(f"TRUNCATE indice_da_busca_{tabela}_{lado}")
        radicais = _Radicais(con)
        arquivos, total = [], 0
        for k, dias in enumerate(_dias_de_cada_bloco(lido.textos.quantas, por_bloco)):
            arquivo, quantas = _faz_o_bloco(con, lado, k, dias, lido, radicais, freio)
            arquivos.append(arquivo)
            total += quantas
        avisa(f"{len(arquivos)} blocos com {total} publicacoes em {time.monotonic() - inicio:.0f} s")
        linhas = _grava_e_troca(con, lado, arquivos, lido, freio)
        return {"publicacoes": total, "blocos": len(arquivos), "linhas_de_palavra": linhas, "palavras": len(lido.df), "lado": lado,
                "mb_lidos": round(lidos / 1e6), "mb_gravados": round((freio.bytes - lidos) / 1e6), "pausas_longas": freio.pausas_longas,
                "segundos": round(time.monotonic() - inicio)}


class _Leitura:
    """O que a montagem tirou do banco: um arquivo por dia com os textos e com as palavras, a contagem de cada palavra e a fila lida."""

    def __init__(self, onde: Path):
        self.onde = onde
        self.textos, self.vetores = _PorDia(onde, "t"), _PorDia(onde, "v")
        self.df: collections.Counter[str] = collections.Counter()
        self.fila: list[tuple[str, str, int]] = []


def _le_para_a_montagem(con: db.Conexao, onde: Path, freio: Freio) -> _Leitura:
    """As duas tabelas numa transação só, para a palavra e o texto serem do mesmo instante."""
    from contato import compra_parecida_na_captacao as parecida

    lido, corte = _Leitura(onde), PRIMEIRO_ANO * 10_000
    quando: dict[str | None, int] = {}   # a mesma data volta milhares de vezes

    def momento_de(data: str | None) -> int:
        if data not in quando:
            quando[data] = momento(data) or 0
        return quando[data]

    with _retrato(con):
        lido.fila = [(x["fonte"], x["chave_origem"], x["vez"]) for x in con.execute(
            "SELECT fonte, chave_origem, vez FROM indice_da_busca_fila").fetchall()]
        for linhas in _em_pedacos(con, "palavras_da_publicacao",
                                  "SELECT fonte, chave_origem, data, array_to_string(tsvector_to_array(vetor), ' ') FROM palavras_da_publicacao "
                                  "WHERE ctid >= %s::tid AND ctid < %s::tid AND vetor IS NOT NULL", freio):
            for fonte, chave, data, vetor in linhas:
                lido.df.update(vetor.split(" ") if vetor else ())
                dia = momento_de(data) // 1_000_000
                if dia >= corte:
                    lido.vetores.poe(dia, (fonte, chave, vetor))
        lido.vetores.despeja()
        for linhas in _em_pedacos(con, "publicacao",
                                  "SELECT p.fonte, p.chave_origem, coalesce(p.publicada_em, p.assinada_em), p.etapa = 'contrato', "
                                  "CASE WHEN p.etapa = 'contrato' THEN coalesce(nullif(p.chave_compra, ''), p.chave_origem) ELSE p.chave_origem END, "
                                  f"p.esfera, p.uf, CASE WHEN {PODE_SAIR} THEN coalesce(p.objeto, '') END, CASE WHEN NOT {PODE_SAIR} "
                                  "THEN array_to_string(tsvector_to_array(to_tsvector('portuguese', normaliza_busca(p.objeto))), ' ') END "
                                  "FROM publicacao p WHERE p.ctid >= %s::tid AND p.ctid < %s::tid", freio):
            podem = []
            for linha in linhas:
                if linha[7] is None:
                    lido.df.update(linha[8].split(" ") if linha[8] else ())
                elif momento_de(linha[2]) // 1_000_000 >= corte:
                    podem.append(linha)
            formas = parecida._formas_de_varios([x[7] for x in podem]) if podem else []
            for (fonte, chave, data, contrato, compra, esfera, uf, _, _), fs in zip(podem, formas):
                grupo = parecida._grupo({"esfera": esfera, "fonte": fonte, "uf": uf})
                lido.textos.poe(momento_de(data) // 1_000_000, (fonte, chave, str(momento_de(data)), str(_GRUPOS[grupo]), "1" if contrato else "0",
                                                                str(_h8(fonte + "|" + compra)), " ".join(fs)))
        lido.textos.despeja()
    return lido


def _dias_de_cada_bloco(quantas: dict[int, int], por_bloco: int) -> list[list[int]]:
    """Dias inteiros, do mais novo para o mais velho, juntados até passar do tamanho do bloco."""
    blocos: list[list[int]] = []
    soma = por_bloco
    for dia in sorted(quantas, reverse=True):
        if soma >= por_bloco:
            blocos.append([])
            soma = 0
        blocos[-1].append(dia)
        soma += quantas[dia]
    return blocos


def _faz_o_bloco(con: db.Conexao, lado: int, numero: int, dias: list[int], lido: _Leitura, radicais: _Radicais, freio: Freio) -> tuple[Path, int]:
    """Grava os dados de cada posição e deixa as listas de palavra em arquivo, porque elas vão ao banco todas juntas, em ordem de palavra."""
    bloco = _bloco_dos_dias(con, dias, lido.vetores, lido.textos, radicais)
    _grava_bloco(con, lado, numero, bloco, freio)
    arquivo = lido.onde / f"p_{numero}"
    with arquivo.open("wb") as saida:
        for linha in sorted(bloco.palavras(radicais.de)):
            pickle.dump(linha, saida, protocol=5)
    with _das_compras(arquivo).open("wb") as saida:
        for entrada in bloco.compras(numero):
            saida.write(_DA_COMPRA.pack(*entrada))
    return arquivo, len(bloco.chave)


def _grava_raridade(con: db.Conexao, lado: int, df: dict[str, int], freio: Freio) -> None:
    t = time.monotonic()
    with con.cursor() as cur, cur.copy(f"COPY indice_da_busca_raridade_{lado} (palavra, df) FROM STDIN") as copia:
        for palavra in sorted(df):
            copia.write_row((palavra, df[palavra]))
    freio.passa(sum(40 + len(p) for p in df) * GRAVACAO_POR_BYTE, time.monotonic() - t)


def _das_compras(arquivo: Path) -> Path:
    return arquivo.with_name(arquivo.name + "_compras")


def _entradas(caminho: Path) -> Iterator[tuple[int, int, int, int]]:
    with caminho.open("rb") as arquivo:
        while pedaco := arquivo.read(_DA_COMPRA.size * 4096):
            yield from _DA_COMPRA.iter_unpack(pedaco)


def _grava_e_troca(con: db.Conexao, lado: int, arquivos: list[Path], lido: _Leitura, freio: Freio) -> int:
    linhas = _grava_palavras(con, lado, heapq.merge(*(_do_arquivo(a, i) for i, a in enumerate(arquivos)), key=lambda x: (x[0], x[1])), freio)
    _grava_compras(con, lado, heapq.merge(*(_entradas(_das_compras(a)) for a in arquivos)), freio)
    _grava_raridade(con, lado, lido.df, freio)
    with db.escrever(con):
        con.execute("UPDATE indice_da_busca_controle SET base = %s, novidade = NULL, base_montada_em = %s, novidade_em = %s WHERE id = 1",
                    (lado, db.agora_iso(), db.agora_iso()))
        _tira_da_fila(con, lido.fila)
    return linhas


def _compra(x: Any) -> str:
    """A identidade da compra, a mesma da busca: os contratos da mesma compra viram uma linha só."""
    return x["fonte"] + "|" + ((x["chave_compra"] if x["etapa"] == "contrato" else x["chave_origem"]) or x["chave_origem"])


def _do_arquivo(caminho: Path, bloco: int) -> Iterator[tuple[str, int, int, bytes]]:
    with caminho.open("rb") as arquivo:
        while True:
            try:
                palavra, n, posicoes = pickle.load(arquivo)
            except EOFError:
                return
            yield palavra, bloco, n, posicoes


def _bloco_dos_dias(con: db.Conexao, dias: list[int], vetores: _PorDia, textos: _PorDia, radicais: _Radicais) -> _Bloco:
    linhas: list[list[str]] = []
    dos_vetores: dict[tuple[str, str], str] = {}
    for dia in dias:
        linhas += textos.le(dia)
        dos_vetores.update({(f, c): v for f, c, v in vetores.le(dia)})
    linhas = [x for x in linhas if (x[0], x[1]) in dos_vetores]
    radicais.aprende({f for x in linhas for f in x[6].split()})
    bloco = _Bloco()
    for i in _em_ordem(con, [x[1] for x in linhas], [int(x[2]) for x in linhas]):
        fonte, chave, quando, grupo, contrato, compra, formas = linhas[i]
        bloco.acrescenta(fonte, chave, int(quando), int(grupo), int(contrato), int(compra), formas.split(), dos_vetores[(fonte, chave)].split(),
                         radicais.de)
    return bloco


# ------------------------------------------------------------------------------------------------ as novidades

def novidades(con: db.Conexao, *, mb_por_segundo: float = MB_POR_SEGUNDO, minutos: float | None = None, avisa: Callable[[str], None] = print,
              dorme: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Põe na busca o que mudou desde a última rodada. Sem a base montada não faz nada."""
    from contato import compra_parecida_na_captacao as parecida

    inicio = time.monotonic()
    freio = Freio(mb_por_segundo, dorme=dorme, avisa=avisa, ate=None if minutos is None else inicio + minutos * 60)
    with _uma_por_vez(con):
        with _retrato(con):
            controle = _controle(con)
            base, antigo = controle["base"], controle["novidade"]
            if base is None:
                return {"base": None, "mudaram": 0, "novidades": 0}
            na_fila = [(x["fonte"], x["chave_origem"], x["vez"]) for x in con.execute(
                "SELECT fonte, chave_origem, vez FROM indice_da_busca_fila LIMIT %s", (MAXIMO_NA_FILA + 1,)).fetchall()]
            if len(na_fila) > MAXIMO_NA_FILA:
                raise PrecisaMontarDeNovo(f"mais de {MAXIMO_NA_FILA} publicacoes mudaram: rode a montagem")
            mudaram = {(f, c) for f, c, _ in na_fila}
            lidas: list[Any] = []
            for k in range(0, len(na_fila), 500):
                lote, t = na_fila[k:k + 500], time.monotonic()
                lidas += con.execute(
                    "SELECT p.fonte, p.chave_origem, p.etapa, p.chave_compra, p.esfera, p.uf, p.objeto, s.data, tsvector_to_array(s.vetor) AS vetor "
                    "FROM unnest(%s::text[], %s::text[]) AS x(fonte, chave) JOIN publicacao p ON p.fonte = x.fonte AND p.chave_origem = x.chave "
                    "JOIN palavras_da_publicacao s ON s.fonte = p.fonte AND s.chave_origem = p.chave_origem WHERE s.vetor IS NOT NULL",
                    ([x[0] for x in lote], [x[1] for x in lote])).fetchall()
                freio.passa(len(lote) * PAGINAS_POR_MUDANCA * PAGINA, time.monotonic() - t)
            datadas = [(x, momento(x["data"])) for x in lidas]
            novas = [(x, m) for x, m in datadas if m is not None and m // 1_000_000 >= PRIMEIRO_ANO * 10_000]
            guardadas, listas_antigas = _novidades_guardadas(con, antigo, mudaram, freio) if mudaram else ([], [])
            trocadas = {} if antigo is None else {x["bloco"]: bytearray(x["mapa"]) for x in con.execute(
                f"SELECT bloco, mapa FROM indice_da_busca_trocada_{antigo}").fetchall()}
            procuradas = {_h8(f + "|" + c) for f, c in mudaram}
            blocos = [x["bloco"] for x in con.execute(f"SELECT bloco FROM indice_da_busca_bloco_{base} ORDER BY bloco").fetchall()] if mudaram else []
            na_base: set[int] = set()
            for numero in blocos:
                t = time.monotonic()
                chaves = array.array("q", con.execute(f"SELECT chave FROM indice_da_busca_bloco_{base} WHERE bloco = %s", (numero,)).fetchone()["chave"])
                freio.passa(len(chaves) * 8, time.monotonic() - t)
                if procuradas.isdisjoint(chaves):
                    continue
                mapa = trocadas.setdefault(numero, bytearray(len(chaves) // 8 + 1))
                for i, h in enumerate(chaves):
                    if h in procuradas:
                        na_base.add(h)
                        mapa[i >> 3] |= 1 << (i & 7)
        if not mudaram:
            con.execute("UPDATE indice_da_busca_controle SET novidade_em = %s WHERE id = 1", (db.agora_iso(),))
            return {"base": base, "mudaram": 0, "novidades": None}
        if len(guardadas) + len(novas) > MAXIMO_DE_NOVIDADES:
            raise PrecisaMontarDeNovo(f"as novidades passaram de {MAXIMO_DE_NOVIDADES} publicacoes: rode a montagem")
        lidos = freio.bytes
        radicais = _Radicais(con)
        formas = parecida._formas_de_varios([x["objeto"] or "" for x, _ in novas]) if novas else []
        radicais.aprende(set().union(*formas) if formas else ())
        # As de antes entram sem palavra, com as listas delas renumeradas logo abaixo, porque as palavras já estão guardadas.
        todas: list[tuple[Any, ...]] = [(*g[:6], (), (), g[6]) for g in guardadas]
        todas += [(x["fonte"], x["chave_origem"], m, _GRUPOS[parecida._grupo(x)], int(x["etapa"] == "contrato"), _h8(_compra(x)), fs, x["vetor"],
                   _h8(x["fonte"] + "|" + x["chave_origem"]) in na_base)
                  for (x, m), fs in zip(novas, formas)]
        bloco, posto = _Bloco(), [0] * len(todas)
        for nova, i in enumerate(_em_ordem(con, [x[1] for x in todas], [x[2] for x in todas])):
            posto[i] = nova
            bloco.acrescenta(*todas[i][:8], radicais.de, todas[i][8])
        for palavra, lista in listas_antigas:
            bloco.listas.setdefault(palavra, []).extend(posto[i] for i in lista)
        for lista in bloco.listas.values():
            lista.sort()
        lado = 4 if antigo == 3 else 3
        for tabela in ("palavra", "posicao", "bloco", "compra", "raridade", "trocada"):
            con.execute(f"TRUNCATE indice_da_busca_{tabela}_{lado}")
        parada = 3 - base   # o lado velho da base, que ninguém lê desde a última montagem
        if con.execute(f"SELECT EXISTS (SELECT 1 FROM indice_da_busca_bloco_{parada}) AS tem").fetchone()["tem"]:
            for tabela in ("palavra", "posicao", "bloco", "compra", "raridade"):
                con.execute(f"TRUNCATE indice_da_busca_{tabela}_{parada}")
        if todas:
            _grava_bloco(con, lado, 0, bloco, freio)
            _grava_palavras(con, lado, ((p, 0, n, b) for p, n, b in bloco.palavras()), freio)
            _grava_compras(con, lado, bloco.compras(0), freio)
            # Só a publicação que a base não tinha soma na raridade: a que só mudou já foi contada na montagem.
            somam = {p[1:]: sum(1 for i in lista if bloco.tipo[i] < 8) for p, lista in bloco.listas.items() if p[0] == "r"}
            _grava_raridade(con, lado, {p: n for p, n in somam.items() if n}, freio)
        for numero, mapa in sorted(trocadas.items()):
            con.execute(f"INSERT INTO indice_da_busca_trocada_{lado} (bloco, mapa) VALUES (%s, %s)", (numero, bytes(mapa)))
        with db.escrever(con):
            con.execute("UPDATE indice_da_busca_controle SET novidade = %s, novidade_em = %s WHERE id = 1", (lado, db.agora_iso()))
            _tira_da_fila(con, na_fila)
        return {"base": base, "mudaram": len(mudaram), "novidades": len(todas), "blocos_com_troca": len(trocadas), "mb_lidos": round(lidos / 1e6, 1),
                "mb_gravados": round((freio.bytes - lidos) / 1e6, 1), "pausas_longas": freio.pausas_longas, "segundos": round(time.monotonic() - inicio, 1)}


def _novidades_guardadas(con: db.Conexao, lado: int | None, mudaram: set[tuple[str, str]],
                         freio: Freio) -> tuple[list[tuple[Any, ...]], list[tuple[str, list[int]]]]:
    """As novidades das rodadas anteriores que não mudaram de novo, com as listas de palavra renumeradas para a ordem desta lista."""
    linha = None if lado is None else con.execute(f"SELECT * FROM indice_da_busca_bloco_{lado} WHERE bloco = 0").fetchone()
    if linha is None:
        return [], []
    total = linha["n"]
    momentos = array.array("q", linha["momento"])
    novo = [-1] * total
    ficam: list[tuple[Any, ...]] = []
    for x in con.execute(f"SELECT pos, compra, fonte, chave_origem FROM indice_da_busca_posicao_{lado} WHERE bloco = 0 ORDER BY pos").fetchall():
        i = x["pos"]
        if (x["fonte"], x["chave_origem"]) not in mudaram:
            novo[i] = len(ficam)
            ficam.append((x["fonte"], x["chave_origem"], momentos[i], linha["tipo"][i] // 2 % 4, linha["tipo"][i] % 2, x["compra"], linha["tipo"][i] >= 8))
    listas: list[tuple[str, list[int]]] = []
    lidos = total * 98
    with con.cursor(binary=True) as cur:
        cur.execute(f"SELECT palavra, n, posicoes FROM indice_da_busca_palavra_{lado}")
        for x in cur:
            lidos += 60 + len(x["posicoes"])
            lista = [novo[i] for i in _posicoes(x["posicoes"], x["n"], total) if novo[i] >= 0]
            if lista:
                listas.append((x["palavra"], lista))
    freio.passa(lidos)
    return ficam, listas


# ------------------------------------------------------------------------------------------------ a leitura

class _Lido:
    """Um bloco lido para um pedido: as listas das palavras do pedido e as candidatas, da mais nova para a mais velha."""

    def __init__(self, lado: int, linha: Any, palavras: dict[str, tuple[int, bytes]], trocada: bytes | None, conjuntos: list[list[str]],
                 faixa: tuple[int, int]):
        self.lado, self.bloco, self.n, self.dias, self.inicios = lado, linha["bloco"], linha["n"], linha["dias"], linha["inicios"]
        self.negados = [-d for d in self.dias]
        self.palavras = palavras
        self._feitas: dict[str, int] = {}
        candidatas = 0
        for conjunto in conjuntos:
            m = self.lista("r" + conjunto[0])
            for p in conjunto[1:]:
                if not m:
                    break
                m &= self.lista("r" + p)
            candidatas |= m
        if trocada is not None:
            candidatas &= ~int.from_bytes(trocada, "little")
        # As posições dos dias pedidos (o dia mais novo vem primeiro).
        primeira = self.comeco(bisect.bisect_left(self.negados, -faixa[1]))
        depois = self.comeco(bisect.bisect_right(self.negados, -faixa[0]))
        candidatas &= ((1 << depois) - 1) & ~((1 << primeira) - 1)
        self.posicoes = _ligados(candidatas.to_bytes(self.n // 8 + 1, "little")) if candidatas else []

    def comeco(self, i: int) -> int:
        return self.inicios[i] if i < len(self.inicios) else self.n

    def lista(self, palavra: str, radical: str | None = None) -> int:
        if palavra not in self._feitas:
            achada = self.palavras.get(palavra)
            if achada is None:
                feita = self.lista("r" + palavra[1:]) if palavra[0] == "s" and self.lado in (1, 2) else 0
            elif achada[0] < 0:
                feita = self.lista("s" + str(radical))
            else:
                feita = _bits(achada[1], achada[0], self.n)
            self._feitas[palavra] = feita
        return self._feitas[palavra]

    def dia(self, posicao: int) -> int:
        return self.dias[bisect.bisect_right(self.inicios, posicao) - 1]


def buscar(con: db.Conexao, *, pedido: frozenset[str], formas_do_pedido: dict[str, frozenset[str]], limite: int, primeiro_ano: int,
           linhas_na_tabela: int, prazo: float) -> dict[str, Any] | None:
    """A regra da busca lida do índice. Devolve as linhas da publicacao já escolhidas, ou None quando o índice não serve para este pedido."""
    from contato import compra_parecida_na_captacao as parecida

    if primeiro_ano < PRIMEIRO_ANO or _controle(con)["base"] is None:
        return None
    con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        con.execute("SET LOCAL enable_seqscan = off")
        achado = _busca(con, parecida, pedido, formas_do_pedido, limite, primeiro_ano, linhas_na_tabela, prazo)
    except QueryCanceled as erro:
        con.execute("ROLLBACK")
        raise parecida.BuscaMuitoLonga(f"a busca passou de {parecida.TEMPO_MAXIMO_DA_CONSULTA_MS} ms no banco e foi cancelada") from erro
    except BaseException:
        if not con.closed:
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")
    return achado


def _busca(con: db.Conexao, parecida: Any, pedido: frozenset[str], formas_do_pedido: dict[str, frozenset[str]], limite: int, primeiro_ano: int,
           n: int, prazo: float) -> dict[str, Any] | None:
    no_banco = 0.0

    def le(consulta: str, valores: tuple[Any, ...] = (), binario: bool = False) -> list[Any]:
        nonlocal no_banco
        resta = int((prazo - time.monotonic()) * 1000)
        if resta < 1:
            raise parecida.BuscaMuitoLonga(f"a busca passou de {parecida.TEMPO_MAXIMO_DA_CONSULTA_MS} ms no banco e parou")
        t = time.perf_counter()
        con.execute(f"SET LOCAL statement_timeout = {resta}")
        linhas = con.execute(consulta, valores, binary=binario).fetchall()
        no_banco += time.perf_counter() - t
        return linhas

    controle = _controle(con)
    base, novidade = controle["base"], controle["novidade"]
    if base is None:
        return None
    do_pedido = sorted(pedido)
    das_formas = sorted({f for p in pedido for f in formas_do_pedido.get(p, ())})
    chaves = ["r" + p for p in do_pedido] + ["s" + p for p in do_pedido] + ["f" + f for f in das_formas]
    da_novidade = {} if novidade is None else {x["palavra"]: (x["n"], bytes(x["posicoes"])) for x in le(
        f"SELECT palavra, n, posicoes FROM indice_da_busca_palavra_{novidade} WHERE palavra = ANY(%s) AND bloco = 0", (chaves,), True)}
    # A raridade: a palavra comum sai da estatística do índice da 0028, como no caminho antigo, e a rara da contagem da montagem, mais o que
    # as novidades trouxeram.
    comuns = le("SELECT x.p, x.f FROM palavras_comuns_do_objeto() c, unnest(c.palavras, c.fracoes) AS x(p, f) WHERE x.p = ANY(%s)", (do_pedido,))
    contadas = {x["palavra"]: int(x["df"]) for x in le(f"SELECT palavra, df FROM indice_da_busca_raridade_{base} WHERE palavra = ANY(%s)", (do_pedido,))}
    if novidade is not None:
        for x in le(f"SELECT palavra, df FROM indice_da_busca_raridade_{novidade} WHERE palavra = ANY(%s)", (do_pedido,)):
            contadas[x["palavra"]] = contadas.get(x["palavra"], 0) + int(x["df"])
    df = {p: contadas.get(p, 0) for p in pedido}
    df.update({x["p"]: int(round(x["f"] * n)) for x in comuns})
    peso = {p: math.log((n + 1) / (df[p] + 0.5)) for p in pedido}
    existentes = {p: w for p, w in peso.items() if df[p] > 0}
    total = sum(peso.values())
    saida: dict[str, Any] = {"peso": peso, "decisivas": [], "linhas": [], "lidas": 0, "cortada": False, "blocos": 0,
                             "indice_de": controle["novidade_em"]}
    if sum(existentes.values()) < leitura.LIMIAR_DE_COMPRA_PARECIDA * total:
        return {**saida, "ms_no_banco": no_banco * 1000}
    saida["decisivas"] = parecida._palavras_que_decidem(existentes, total)
    conjuntos = parecida._conjuntos_que_bastam(existentes, total) or [[p] for p in saida["decisivas"]]
    conjuntos = [sorted(c, key=lambda p: (df[p], p)) for c in conjuntos]
    faixa = (primeiro_ano * 10_000 + 101, dt.date.today().year * 10_000 + 1231)
    trocadas = {} if novidade is None else {x["bloco"]: bytes(x["mapa"]) for x in le(
        f"SELECT bloco, mapa FROM indice_da_busca_trocada_{novidade}", (), True)}
    lidos: list[_Lido] = []
    if da_novidade:
        for linha in le(f"SELECT bloco, n, dias, inicios FROM indice_da_busca_bloco_{novidade}"):
            lidos.append(_Lido(novidade, linha, da_novidade, None, conjuntos, faixa))
    das_novas = [-lidos[0].dia(i) for i in lidos[0].posicoes] if lidos else []
    blocos = [b for b in le(f"SELECT bloco, n, dias, inicios FROM indice_da_busca_bloco_{base} ORDER BY bloco")
              if b["dias"][0] >= faixa[0] and b["dias"][-1] <= faixa[1]]
    teto = parecida.MAXIMO_DE_CANDIDATAS
    da_base, basta = 0, False
    for k in range(0, len(blocos), BLOCOS_POR_VEZ):
        lote = blocos[k:k + BLOCOS_POR_VEZ]
        por_bloco: dict[int, dict[str, tuple[int, bytes]]] = {}
        for x in le(f"SELECT palavra, bloco, n, posicoes FROM indice_da_busca_palavra_{base} WHERE palavra = ANY(%s) AND bloco = ANY(%s)",
                    (chaves, [b["bloco"] for b in lote]), True):
            por_bloco.setdefault(x["bloco"], {})[x["palavra"]] = (x["n"], bytes(x["posicoes"]))
        for b in lote:
            saida["blocos"] += 1
            lido = _Lido(base, b, por_bloco.get(b["bloco"], {}), trocadas.get(b["bloco"]), conjuntos, faixa)
            da_base += len(lido.posicoes)
            lidos.append(lido)
            # Para quando as candidatas dos dias já vistos passam do teto: o que falta é mais velho que todas elas.
            basta = da_base + bisect.bisect_right(das_novas, -b["dias"][-1]) > teto
            if basta:
                break
        if basta:
            break
    achadas = sum(len(x.posicoes) for x in lidos)
    saida["cortada"] = achadas > teto
    if achadas > teto:
        _corta(lidos, teto, le)
    saida["lidas"] = min(achadas, teto)
    notas = [(x, i, v) for x in lidos for i, v in _notas(x, pedido, formas_do_pedido, peso, total)]
    saida["linhas"] = _escolhe(notas, limite, le) if notas else []
    return {**saida, "ms_no_banco": no_banco * 1000}


def _corta(lidos: list[_Lido], teto: int, le: Callable[..., list[Any]]) -> None:
    """Deixa só as `teto` candidatas mais novas. No dia do corte, quando ele tem candidata em mais de um bloco, a hora de cada uma decide."""
    por_dia: collections.Counter[int] = collections.Counter(x.dia(i) for x in lidos for i in x.posicoes)
    junto, dia = 0, 0
    for dia in sorted(por_dia, reverse=True):
        if junto + por_dia[dia] > teto:
            break
        junto += por_dia[dia]
    no_dia = [(k, i) for k, x in enumerate(lidos) for i in x.posicoes if x.dia(i) == dia]
    if len({k for k, _ in no_dia}) > 1:
        horas = {}
        for k in {k for k, _ in no_dia}:
            x = lidos[k]
            onde = bisect.bisect_left(x.negados, -dia)
            de, ate = x.inicios[onde], x.comeco(onde + 1)
            dado = le(f"SELECT substring(momento FROM %s FOR %s) AS m FROM indice_da_busca_bloco_{x.lado} WHERE bloco = %s",
                      (de * 8 + 1, (ate - de) * 8, x.bloco), True)[0]["m"]
            horas[k] = (de, array.array("q", bytes(dado)))
        no_dia.sort(key=lambda par: (-horas[par[0]][1][par[1] - horas[par[0]][0]], par))
    ficam = set(no_dia[:teto - junto])
    for k, x in enumerate(lidos):
        x.posicoes = [i for i in x.posicoes if x.dia(i) > dia or (k, i) in ficam]


def _notas(x: _Lido, pedido: frozenset[str], formas_do_pedido: dict[str, frozenset[str]], peso: dict[str, float],
           total: float) -> list[tuple[int, float]]:
    """A cobertura de cada candidata: o peso inteiro com a forma do pedido no objeto, e a fração quando só o radical bate."""
    if not x.posicoes:
        return []
    soma = dict.fromkeys(x.posicoes, 0.0)
    for p in pedido:
        com_radical = x.lista("s" + p)
        if not com_radical:
            continue
        formas = formas_do_pedido.get(p, ())
        com_forma = 0 if formas else com_radical
        for f in formas:
            com_forma |= x.lista("f" + f, p)
        rs = com_radical.to_bytes(x.n // 8 + 1, "little")
        fs = (com_forma & com_radical).to_bytes(x.n // 8 + 1, "little")
        inteiro, parte = peso[p], peso[p] * leitura.FRACAO_DO_SO_RADICAL
        for i in x.posicoes:
            if rs[i >> 3] >> (i & 7) & 1:
                soma[i] += inteiro if fs[i >> 3] >> (i & 7) & 1 else parte
    corte = leitura.LIMIAR_DE_COMPRA_PARECIDA - 1e-12
    return [(i, round(v / total, 12)) for i, v in soma.items() if v / total >= corte]


_Onde = tuple[int, int, int]             # o lado, o bloco e a posição


def _em_lados(onde: Iterable[_Onde]) -> dict[int, tuple[list[int], list[int]]]:
    lados: dict[int, tuple[list[int], list[int]]] = {}
    for lado, bloco, i in onde:
        blocos, posicoes = lados.setdefault(lado, ([], []))
        blocos.append(bloco)
        posicoes.append(i)
    return lados


class _Finalistas:
    """Junta os contratos da mesma compra e acha as melhores compras de cada grupo, abrindo só as publicações que disputam as vagas."""

    def __init__(self, notas: list[tuple[_Lido, int, float]], le: Callable[..., list[Any]]):
        self.le = le
        self.nota: dict[_Onde, float] = {(x.lado, x.bloco, i): v for x, i, v in notas}
        self.dia: dict[_Onde, int] = {(x.lado, x.bloco, i): x.dia(i) for x, i, _ in notas}
        self.tipo: dict[tuple[int, int], bytes] = {}
        self.lados = sorted({x.lado for x, _, _ in notas})
        for lado in self.lados:
            for x in le(f"SELECT bloco, tipo FROM indice_da_busca_bloco_{lado} WHERE bloco = ANY(%s)", (sorted({b for ld, b, _ in self.nota if ld == lado}),), True):
                self.tipo[(lado, x["bloco"])] = bytes(x["tipo"])
        self.publicacao: dict[_Onde, Any] = {}                        # a linha de indice_da_busca_posicao das que foram abertas
        self.compras: dict[int, tuple[tuple[int, int], int, _Onde, int]] = {}   # a compra: a ordem, o grupo, quem a representa e os contratos

    def grupo(self, o: _Onde) -> int:
        return self.tipo[o[:2]][o[2]] // 2 % 4

    def ordem(self, o: _Onde) -> tuple[int, int]:
        """A nota maior primeiro, na precisão da resposta, e depois o dia mais novo."""
        return -round(self.nota[o] * 10 ** leitura.CASAS), -self.dia[o]

    def abre(self, quais: Iterable[_Onde]) -> None:
        for lado, (blocos, posicoes) in _em_lados(o for o in quais if o not in self.publicacao).items():
            for x in self.le(f"SELECT i.bloco, i.pos, i.compra, i.fonte, i.chave_origem FROM unnest(%s::int[], %s::int[]) AS x(bloco, pos) "
                             f"JOIN indice_da_busca_posicao_{lado} i ON i.bloco = x.bloco AND i.pos = x.pos", (blocos, posicoes)):
                self.publicacao[(lado, x["bloco"], x["pos"])] = x

    def junta(self, compras: set[int]) -> None:
        """Acha todas as candidatas de cada compra e quem a representa, com a mesma conta do caminho antigo: da mais nova para a mais
        velha, a seguinte toma o lugar quando a nota dela passa da nota já arredondada da que está lá."""
        delas: dict[int, list[tuple[int, _Onde]]] = {c: [] for c in compras}
        for lado in self.lados:
            linhas = {x["primeira"]: bytes(x["onde"]) for x in self.le(
                f"SELECT c.primeira, c.onde FROM unnest(%s::bigint[]) AS x(compra) CROSS JOIN LATERAL (SELECT primeira, onde FROM "
                f"indice_da_busca_compra_{lado} WHERE primeira <= x.compra ORDER BY primeira DESC LIMIT 1) c", (sorted(compras),), True)}
            for dado in linhas.values():
                for compra, quando, bloco, i in _DA_COMPRA.iter_unpack(dado):
                    if compra in delas and (lado, bloco, i) in self.nota:
                        delas[compra].append((-quando, (lado, bloco, i)))
        for compra, membros in delas.items():
            membros.sort()
            quem = membros[0][1]
            for _, o in membros[1:]:
                if self.nota[o] > round(self.nota[quem], leitura.CASAS):
                    quem = o
            self.compras[compra] = (self.ordem(quem), self.grupo(quem), quem, sum(self.tipo[o[:2]][o[2]] % 2 for _, o in membros))

    def melhores(self, limite: int) -> list[tuple[_Onde, int, int]]:
        do_grupo: dict[int, list[tuple[tuple[int, int], _Onde]]] = {1: [], 2: [], 3: []}
        for o in self.nota:
            do_grupo[self.grupo(o)].append((self.ordem(o), o))
        for lista in do_grupo.values():
            lista.sort()
        quantas, falta, fim = limite + 5, {g for g, lista in do_grupo.items() if lista}, {}
        while falta:
            abertas: list[_Onde] = []
            for g in falta:
                lista = do_grupo[g]
                fim[g] = lista[min(quantas, len(lista)) - 1][0]      # quem empata com a última aberta também abre
                abertas += [o for ordem, o in lista if ordem <= fim[g]]
            self.abre(abertas)
            self.junta({self.publicacao[o]["compra"] for o in abertas} - self.compras.keys())
            falta = {g for g in falta if fim[g] < do_grupo[g][-1][0]
                     and sum(1 for ordem, dela, _, _ in self.compras.values() if dela == g and ordem <= fim[g]) < limite}
            quantas *= 3
        saida: list[tuple[_Onde, int, int]] = []
        for g in (1, 2, 3):
            do_g = [c for c in self.compras.values() if c[1] == g and c[0] <= fim[g]]
            self.abre(c[2] for c in do_g)
            do_g.sort(key=lambda c: (c[0], self.publicacao[c[2]]["chave_origem"]))
            saida += [(quem, g, contratos) for _, _, quem, contratos in do_g[:limite]]
        return saida


def _escolhe(notas: list[tuple[_Lido, int, float]], limite: int, le: Callable[..., list[Any]]) -> list[dict[str, Any]]:
    """Lê na publicacao só as linhas que saem na resposta. A que deixou de poder sair depois da rodada fica fora aqui."""
    finalistas = _Finalistas(notas, le)
    escolhidas = finalistas.melhores(limite)
    chaves = [(finalistas.publicacao[o]["fonte"], finalistas.publicacao[o]["chave_origem"]) for o, _, _ in escolhidas]
    linhas = {(x["fonte"], x["chave_origem"]): x for x in le(
        "SELECT p.fonte, p.etapa, p.chave_origem, p.chave_compra, p.cnpj_orgao, p.orgao, p.municipio, p.uf, p.esfera, p.objeto, p.valor_estimado, "
        "p.valor_final, p.publicada_em, p.assinada_em, p.situacao FROM unnest(%s::text[], %s::text[]) AS x(fonte, chave) "
        f"JOIN publicacao p ON p.fonte = x.fonte AND p.chave_origem = x.chave WHERE {PODE_SAIR}", ([f for f, _ in chaves], [c for _, c in chaves]))}
    return [{"grupo": _NOMES[g], "semelhanca": round(finalistas.nota[o], leitura.CASAS), "contratos_da_compra": contratos, "linha": linhas[chave]}
            for (o, g, contratos), chave in zip(escolhidas, chaves) if chave in linhas]
