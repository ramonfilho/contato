"""A busca de compras de outros órgãos lida de um arquivo de índice, sem banco nenhum na hora do pedido (item 0.1.9, 23/12/2026).

Para que serve: a mesma busca no banco da captação (contato/compra_parecida_na_captacao.py) para no teto de 8 s, porque o banco de 1 GB lê o
disco a cada pedido. Aqui a resposta sai de dois arquivos que o programa das 06:00 monta (contato/montagem_do_indice_de_fora.py).
Quem usa: contato/entrega_do_edital_de_fora.py, pela interface Procurar dela (procura_no_arquivo).
Entrada: o objeto do pedido, o limite por grupo e o registro ("compra", "contrato" ou nenhum).
O que acontece: 1- o pedido vira palavras sem banco (contato/palavras_como_no_postgres.py), 2- a função lê, numa leva só de leituras ao mesmo
tempo, a ficha de cada palavra: em quais publicações ela aparece, da mais nova para a mais velha, 3- com a mesma regra da busca do banco
ficam as 6.000 publicações mais novas que podem chegar à nota mínima, e a nota sai das próprias fichas, 4- só o texto das compras da
resposta (até 60) é lido. A regra, os pesos e a ordem são os da busca do banco, e as funções da regra são importadas de lá.
Saída: a mesma lista "compras" da busca do banco, mais "indice_de" (a hora em que o arquivo leu o banco). Publicação gravada depois dessa
hora só aparece no dia seguinte.
buscar_por_nomes (25/12/2026) é a mesma busca com vários textos de uma vez, o pedido e os nomes da coisa. As fichas de todos são lidas numa leva, e o texto só é
lido para as compras que ficam. Uma busca para cada texto fazia 325 leituras no depósito, contra 85 da busca com um texto, e somava 0,3 s.
Como se prova: tests/test_indice_de_fora.py compara as duas buscas sobre o mesmo banco de teste.

O FORMATO (versão 1). Três objetos: <pasta>/atual.json (o ponteiro, gravado por último), <pasta>/<versao>/indice.bin e textos.bin.
A publicação é um número: 0 é a mais nova (pela data, e no empate pela chave). indice.bin tem as SECOES, uma atrás da outra, e depois as fichas.
A ficha de uma palavra: u32 com o número de listas, depois (u16 tamanho do nome, nome, u32 quantas) de cada lista, alinhamento em 4 bytes, e
as listas. O nome é uma forma da palavra ("usina"), "-" (publicações que têm a forma e em que o Postgres não guarda a palavra, como "alegre"
dentro de "alegre/mg") ou "+" (o contrário). A lista curta são números u32, e a longa são as contagens por bloco de 65.536 (u32) e o
resto de cada número (u16). textos.bin tem grupos de 64 publicações, cada um um JSON comprimido.
"""
from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import http.client
import json
import math
import os
import struct
import threading
import time
import urllib.parse
import zlib
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from contato import base_de_leitura as leitura
from contato import compra_parecida_na_captacao as busca
from contato import nuvem
from contato import palavras_como_no_postgres as separador

FORMATO = 1
PONTEIRO = "atual.json"
PASTA_NO_BALDE = "indice_de_fora"
INDICE, TEXTOS = "indice.bin", "textos.bin"
BLOCO = 65_536
TEXTOS_POR_GRUPO = 64
SECOES = (("palavras", "u1"), ("palavras_ini", "<u4"), ("fichas_ini", "<u8"), ("frequencia", "<u4"), ("grupo", "u1"), ("compra", "<u4"),
          ("vez_no_dia", "<u2"), ("textos_ini", "<u8"))
E_CONTRATO, E_COMPRA = 4, 8                # no byte de grupo: os dois primeiros bits são o grupo (0 é nenhum, 1 a 3 são busca.GRUPOS)
CAMPOS = ("fonte", "etapa", "chave_origem", "chave_compra", "cnpj_orgao", "orgao", "municipio", "uf", "esfera", "objeto", "valor_estimado",
          "valor_final", "publicada_em", "assinada_em", "situacao", "modalidade", "registro_preco")
SEM_A_PALAVRA, SO_A_PALAVRA = "-", "+"
LEITURAS_AO_MESMO_TEMPO = 32
PEDACO_DA_PARTE_FIXA = 4 * 1024 * 1024
CONFERE_O_PONTEIRO_A_CADA_S = 600.0
TEMPO_DE_CADA_LEITURA_S = 5.0
FOLGA = 1e-12
UM = 10 ** leitura.CASAS                   # a nota 1 em décimos de milésimo
LEVAS_DE_TEXTO = 4
CABEM_NAS_LEVAS = 2 * LEVAS_DE_TEXTO       # cada leva pede até o dobro do limite: nenhuma compra depois disto chega a ser lida
MINAS = busca.GRUPOS.index("minas") + 1
Trecho = tuple[str, int, int]              # objeto, primeiro byte e fim (sem incluir)


class IndiceAusente(RuntimeError):
    """Não há índice montado, ou ele não pôde ser lido."""


# ---------- de onde os bytes vêm ----------

class FonteEmPasta:
    """Os arquivos numa pasta do disco (os testes, a medida, e a função que baixou tudo ao acordar)."""

    def __init__(self, pasta: str | Path) -> None:
        self.pasta = Path(pasta)

    def inteiro(self, nome: str) -> bytes:
        try:
            return (self.pasta / nome).read_bytes()
        except OSError as erro:
            raise IndiceAusente(f"{nome}: {type(erro).__name__}") from None

    def trechos(self, pedidos: list[Trecho]) -> list[bytes]:
        saida: list[bytes] = []
        abertos: dict[str, Any] = {}
        try:
            for nome, ini, fim in pedidos:
                if nome not in abertos:
                    abertos[nome] = open(self.pasta / nome, "rb")
                saida.append(os.pread(abertos[nome].fileno(), fim - ini, ini))
        except OSError as erro:
            raise IndiceAusente(f"leitura do indice: {type(erro).__name__}") from None
        finally:
            for f in abertos.values():
                f.close()
        return saida


class FonteNoS3:
    """Os arquivos no depósito, lidos por trecho e vários ao mesmo tempo. Sem o boto3, que custa segundos para subir numa função fria:
    o pedido é assinado por contato/nuvem.py, com a conexão de cada linha de execução reaproveitada."""

    def __init__(self, balde: str, pasta: str, *, regiao: str | None = None, ambiente: dict[str, str] | None = None,
                 abrir: Callable[[str], http.client.HTTPConnection] | None = None) -> None:
        self.env = os.environ if ambiente is None else ambiente
        self.regiao = regiao or self.env.get("AWS_REGION") or "us-east-1"
        self.host, self.pasta = f"{balde}.s3.{self.regiao}.amazonaws.com", pasta.strip("/")
        self._abrir = abrir or (lambda host: http.client.HTTPSConnection(host, timeout=TEMPO_DE_CADA_LEITURA_S, context=nuvem._contexto_tls()))
        self._minha = threading.local()
        self._linhas = ThreadPoolExecutor(LEITURAS_AO_MESMO_TEMPO, thread_name_prefix="indice")

    def _pede(self, nome: str, faixa: str | None) -> bytes:
        caminho = "/" + urllib.parse.quote(f"{self.pasta}/{nome}")
        extras = {"x-amz-content-sha256": hashlib.sha256(b"").hexdigest(), **({"range": faixa} if faixa else {})}
        cab = nuvem._assinar(self.env["AWS_ACCESS_KEY_ID"], self.env["AWS_SECRET_ACCESS_KEY"], self.env.get("AWS_SESSION_TOKEN"), self.regiao,
                             self.host, caminho, b"", dt.datetime.now(dt.timezone.utc), extras, servico="s3", metodo="GET")
        con = getattr(self._minha, "con", None)
        if con is None:
            con = self._minha.con = self._abrir(self.host)
        con.request("GET", caminho, headers=cab)
        r = con.getresponse()
        corpo = r.read()
        if r.status not in (200, 206):
            raise IndiceAusente(f"{nome}: HTTP {r.status}")
        return corpo

    def _le(self, nome: str, faixa: str | None = None, tamanho: int | None = None) -> bytes:
        """Uma leitura, com uma repetição: a conexão guardada pode ter sido fechada entre dois pedidos, e a leitura não muda nada."""
        for vez in (1, 2):
            try:
                corpo = self._pede(nome, faixa)
                if tamanho is not None and len(corpo) != tamanho:
                    raise IndiceAusente(f"{nome}: vieram {len(corpo)} bytes de {tamanho}")
                return corpo
            except (IndiceAusente, OSError, http.client.HTTPException, KeyError) as erro:
                con, self._minha.con = getattr(self._minha, "con", None), None
                if con is not None:
                    con.close()
                if vez == 2:
                    raise erro if isinstance(erro, IndiceAusente) else IndiceAusente(f"{nome}: {type(erro).__name__}") from None
        raise AssertionError

    def _trecho(self, t: Trecho) -> bytes:
        nome, ini, fim = t
        return self._le(nome, f"bytes={ini}-{fim - 1}", fim - ini) if fim > ini else b""

    def inteiro(self, nome: str) -> bytes:
        return self._le(nome)

    def trechos(self, pedidos: list[Trecho]) -> list[bytes]:
        return list(self._linhas.map(self._trecho, pedidos))


# ---------- a ficha de uma palavra ----------

def listas_em_bytes(numeros: np.ndarray, blocos: int) -> bytes:
    """Uma lista crescente de publicações, no jeito que ocupa menos: os números inteiros, ou as contagens por bloco e o resto de cada um."""
    if len(numeros) <= 2 * blocos:
        return numeros.astype("<u4").tobytes()
    alto = np.bincount(numeros >> 16, minlength=blocos).astype("<u4").tobytes()
    baixo = (numeros % BLOCO).astype("<u2").tobytes()
    return alto + baixo + b"\0" * (-len(baixo) % 4)


def ficha_em_bytes(listas: list[tuple[str, np.ndarray]], blocos: int) -> bytes:
    cabeca = struct.pack("<I", len(listas))
    for nome, numeros in listas:
        n = nome.encode()
        cabeca += struct.pack("<H", len(n)) + n + struct.pack("<I", len(numeros))
    return cabeca + b"\0" * (-len(cabeca) % 4) + b"".join(listas_em_bytes(numeros, blocos) for _, numeros in listas)


class Lista:
    """Uma lista de publicações de uma ficha. Só os blocos pedidos viram números."""
    __slots__ = ("dados", "ini", "n", "blocos", "acumulado")

    def __init__(self, dados: bytes, ini: int, n: int, blocos: int) -> None:
        self.dados, self.ini, self.n, self.blocos, self.acumulado = dados, ini, n, blocos, None
        if n > 2 * blocos:
            self.acumulado = np.concatenate(([0], np.cumsum(np.frombuffer(dados, "<u4", blocos, ini).astype(np.int64))))

    def tamanho(self) -> int:
        return 4 * self.n if self.acumulado is None else 4 * self.blocos + 2 * self.n + (2 * self.n) % 4

    def entre(self, b0: int, b1: int) -> np.ndarray:
        """Os números dos blocos b0 (incluído) a b1 (fora), em ordem crescente."""
        if self.acumulado is None:
            x = np.frombuffer(self.dados, "<u4", self.n, self.ini).astype(np.int64)
            return x[np.searchsorted(x, b0 * BLOCO):np.searchsorted(x, b1 * BLOCO)]
        a, z = int(self.acumulado[b0]), int(self.acumulado[b1])
        baixo = np.frombuffer(self.dados, "<u2", z - a, self.ini + 4 * self.blocos + 2 * a).astype(np.int64)
        return baixo + np.repeat(np.arange(b0, b1, dtype=np.int64) * BLOCO, np.diff(self.acumulado[b0:b1 + 1]))


def ficha(dados: bytes, blocos: int) -> dict[str, Lista]:
    """As listas de uma ficha. A palavra que só aparece em publicação fora do índice (antiga, cancelada, estadual) tem a ficha vazia."""
    if not dados:
        return {}
    (quantas,), p = struct.unpack_from("<I", dados), 4
    nomes = []
    for _ in range(quantas):
        (t,) = struct.unpack_from("<H", dados, p)
        nomes.append((dados[p + 2:p + 2 + t].decode(), struct.unpack_from("<I", dados, p + 2 + t)[0]))
        p += 6 + t
    p += -p % 4
    saida = {}
    for nome, n in nomes:
        saida[nome] = Lista(dados, p, n, blocos)
        p += saida[nome].tamanho()
    return saida


# ---------- o índice aberto ----------

class Indice:
    """O ponteiro e a parte fixa (o dicionário e as colunas) na memória. As fichas e os textos vêm da fonte a cada pedido."""

    def __init__(self, fonte: Any) -> None:
        self.fonte = fonte
        try:
            self.ponteiro = p = json.loads(fonte.inteiro(PONTEIRO))
            if p["formato"] != FORMATO:
                raise IndiceAusente(f"o indice esta no formato {p['formato']}, e a funcao le o {FORMATO}")
            self.pasta, self.linhas, self.publicacoes = p["versao"], p["linhas"], p["publicacoes"]
            self.comuns, self.dias = p["comuns"], np.array(p["dias"], np.int64).reshape(-1, 2)
            fim = p["fixa"]
            fixa = b"".join(fonte.trechos([(self.nome(INDICE), a, min(a + PEDACO_DA_PARTE_FIXA, fim)) for a in range(0, fim, PEDACO_DA_PARTE_FIXA)]))
            col = {nome: np.frombuffer(fixa, tipo, p["secoes"][nome][1], p["secoes"][nome][0]) for nome, tipo in SECOES}
        except (KeyError, ValueError, TypeError) as erro:
            raise IndiceAusente(f"o indice nao abriu: {type(erro).__name__}") from None
        self._palavras = col["palavras"].tobytes()
        self._ini, self._fichas, self._freq = col["palavras_ini"], col["fichas_ini"], col["frequencia"]
        self.grupo, self.compra, self.vez, self._textos = col["grupo"], col["compra"], col["vez_no_dia"], col["textos_ini"]
        self.blocos = self.publicacoes // BLOCO + 1

    def nome(self, arquivo: str) -> str:
        return f"{self.pasta}/{arquivo}"

    def _da_vez(self, i: int) -> bytes:
        return self._palavras[self._ini[i]:self._ini[i + 1]]

    def _qual(self, palavra: str) -> int | None:
        alvo = palavra.encode()
        i = bisect.bisect_left(range(len(self._freq)), alvo, key=self._da_vez)
        return i if i < len(self._freq) and self._da_vez(i) == alvo else None

    def frequencias(self, palavras: list[str]) -> dict[str, int]:
        """Em quantas linhas cada palavra aparece, como a busca do banco conta (busca._frequencias): a palavra comum pela fração que o
        Postgres estimou, e as outras pela contagem exata."""
        saida = {}
        for p in palavras:
            i = self._qual(p)
            if p in self.comuns:
                saida[p] = int(round(self.comuns[p] * self.linhas))
            else:
                saida[p] = 0 if i is None else int(self._freq[i])
        return saida

    def fichas(self, palavras: list[str]) -> dict[str, dict[str, Lista]]:
        achadas = [(p, i) for p in palavras if (i := self._qual(p)) is not None]
        lidas = self.fonte.trechos([(self.nome(INDICE), int(self._fichas[i]), int(self._fichas[i + 1])) for _, i in achadas])
        return {p: ficha(dados, self.blocos) for (p, _), dados in zip(achadas, lidas)}

    def textos(self, publicacoes: list[int]) -> dict[int, dict[str, Any]]:
        grupos = sorted({n // TEXTOS_POR_GRUPO for n in publicacoes})
        lidos = self.fonte.trechos([(self.nome(TEXTOS), int(self._textos[g]), int(self._textos[g + 1])) for g in grupos])
        abertos = {g: json.loads(zlib.decompress(dados)) for g, dados in zip(grupos, lidos)}
        return {n: dict(zip(CAMPOS, abertos[n // TEXTOS_POR_GRUPO][n % TEXTOS_POR_GRUPO])) for n in publicacoes}

    def antes_do_ano(self, ano: int) -> int:
        """O número da primeira publicação de antes do ano (as mais novas têm os números menores)."""
        i = int(np.searchsorted(-self.dias[:, 0], -(ano * 10_000), side="right"))
        return int(self.dias[i, 1]) if i < len(self.dias) else self.publicacoes

    def dia(self, publicacoes: np.ndarray) -> np.ndarray:
        return self.dias[np.searchsorted(self.dias[:, 1], publicacoes, side="right") - 1, 0]


# ---------- a busca ----------

def _candidatas(ix: Indice, fichas: dict[str, dict[str, Lista]], conjuntos: list[list[str]], ate: int) -> tuple[np.ndarray, bool]:
    """As MAXIMO_DE_CANDIDATAS publicações mais novas que têm todas as palavras de algum dos conjuntos, e se havia mais. Cada palavra é
    um bit, e a leitura anda dos blocos mais novos para os mais velhos, dobrando o passo, até juntar o que precisa."""
    usadas = sorted({p for c in conjuntos for p in c})
    colunas = (len(usadas) + 63) // 64
    lugar = {p: (j // 64, np.uint64(1 << (j % 64))) for j, p in enumerate(usadas)}
    pedidos = np.zeros((len(conjuntos), colunas), np.uint64)
    for i, c in enumerate(conjuntos):
        for p in c:
            pedidos[i, lugar[p][0]] |= lugar[p][1]
    achadas: list[np.ndarray] = []
    soma, b, passo = 0, 0, 1
    while b * BLOCO < ate and soma <= busca.MAXIMO_DE_CANDIDATAS:
        z = min(b + passo, ix.blocos)
        tem = np.zeros(((z - b) * BLOCO, colunas), np.uint64)
        for p in usadas:
            coluna, bit = lugar[p]
            listas = fichas.get(p, {})
            for nome, lista in listas.items():
                if nome not in (SEM_A_PALAVRA, SO_A_PALAVRA):
                    tem[lista.entre(b, z) - b * BLOCO, coluna] |= bit
            if SEM_A_PALAVRA in listas:
                tem[listas[SEM_A_PALAVRA].entre(b, z) - b * BLOCO, coluna] &= ~bit
            if SO_A_PALAVRA in listas:
                tem[listas[SO_A_PALAVRA].entre(b, z) - b * BLOCO, coluna] |= bit
        cheias = np.flatnonzero(tem.any(axis=1))
        if len(cheias):
            if colunas == 1:
                tipos, qual = np.unique(tem[cheias, 0], return_inverse=True)
                tipos = tipos[:, None]
            else:
                tipos, qual = np.unique(tem[cheias], axis=0, return_inverse=True)
            bons = np.zeros(len(tipos), bool)
            for m in pedidos:
                bons |= (np.bitwise_and(tipos, m) == m).all(axis=1)
            d = cheias[bons[qual.reshape(-1)]] + b * BLOCO
            achadas.append(d[d < ate])
            soma += len(achadas[-1])
        b, passo = z, passo * 2
    todas = np.concatenate(achadas) if achadas else np.empty(0, np.int64)
    return todas[:busca.MAXIMO_DE_CANDIDATAS], len(todas) > busca.MAXIMO_DE_CANDIDATAS


def _notas(d: np.ndarray, palavras: list[str], peso: dict[str, float], total: float, formas: dict[str, frozenset[str]],
           fichas: dict[str, dict[str, Lista]]) -> np.ndarray:
    """A cobertura (base_de_leitura.cobertura) de cada candidata: o peso inteiro quando ela tem uma forma do pedido, e a metade no radical."""
    nota = np.zeros(len(d))
    if not len(d):
        return nota
    b0, b1 = int(d[0]) // BLOCO, int(d[-1]) // BLOCO + 1
    for p in palavras:
        inteira, radical = np.zeros(len(d), bool), np.zeros(len(d), bool)
        do_pedido = formas.get(p, frozenset())
        for nome, lista in fichas.get(p, {}).items():
            if nome in (SEM_A_PALAVRA, SO_A_PALAVRA):
                continue
            x = lista.entre(b0, b1)
            if not len(x):
                continue
            tem = x[np.minimum(np.searchsorted(x, d), len(x) - 1)] == d
            radical |= tem
            if nome in do_pedido or not do_pedido:
                inteira |= tem
        nota += peso[p] * np.where(inteira, 1.0, np.where(radical, leitura.FRACAO_DO_SO_RADICAL, 0.0))
    return nota / total


def _aponta_a_compra(linha: dict[str, Any]) -> bool:
    """Se a linha leva a uma compra do portal: a própria compra, ou o contrato que diz a chave dela. O contrato do Tribunal de Minas não diz."""
    chave = linha["chave_compra"] if linha["etapa"] == "contrato" else linha["chave_origem"]
    casou = busca.PADRAO_DA_CHAVE.match(chave or "") if linha["fonte"] == "pncp" else None
    return casou is not None and casou[2] == "1"


def _so_as_que_apontam_a_compra(ix: Indice, do_grupo: dict[int, list[tuple[float, int, int, int]]], limite: int, junto: Iterable[int] = (),
                                lidos: dict[int, dict[str, Any]] | None = None) -> dict[int, list[tuple[tuple[float, int, int, int], dict[str, Any]]]]:
    """As primeiras de cada grupo que levam a uma compra do portal, com o texto. Só o texto diz se o contrato traz a chave da compra, então a
    leitura vai por levas, no máximo LEVAS_DE_TEXTO. Em Minas cada leva é o dobro do que falta, por causa dos contratos do Tribunal de Contas.
    A segunda ida ao depósito já traz o texto de todas as levas que ainda podem vir (2 vezes o que falta em cada uma), e por isso são no máximo duas: 18 de 81 buscas faziam três ou
    quatro, uma esperando a outra. As publicações de `junto` são lidas na primeira, e tudo o que foi lido fica em `lidos`."""
    ficam: dict[int, list[tuple[tuple[float, int, int, int], dict[str, Any]]]] = {g: [] for g in do_grupo}
    textos = {} if lidos is None else lidos
    lidas = dict.fromkeys(do_grupo, 0)
    for vez in range(LEVAS_DE_TEXTO):
        leva = {g: todas[lidas[g]:lidas[g] + (2 if g == MINAS or lidas[g] > len(ficam[g]) else 1) * (limite - len(ficam[g]))]
                for g, todas in do_grupo.items() if len(ficam[g]) < limite}
        pedir = {a[1] for parte in leva.values() for a in parte}.union(junto if vez == 0 else ())
        if not pedir:
            break
        if not pedir <= textos.keys():
            if vez:
                ate = {g: lidas[g] + 2 * (LEVAS_DE_TEXTO - vez) * (limite - len(ficam[g])) for g in leva}
                pedir.update(a[1] for g in leva for a in do_grupo[g][lidas[g]:ate[g]])
            textos.update(ix.textos(sorted(pedir - textos.keys())))
        for g, parte in leva.items():
            lidas[g] += len(parte)
            ficam[g] += [(a, textos[a[1]]) for a in parte if _aponta_a_compra(textos[a[1]])]
    return {g: pares[:limite] for g, pares in ficam.items()}


class _Procura(NamedTuple):
    """Um texto a procurar: as palavras dele, o peso de cada uma, as formas em que ele as escreveu e os conjuntos delas que bastam para a nota mínima."""
    objeto: str
    palavras: list[str]
    peso: dict[str, float]
    total: float
    formas: dict[str, frozenset[str]]
    conjuntos: list[list[str]]


def _o_que_procurar(ix: Indice, objeto: str) -> _Procura:
    objeto = objeto.strip()
    texto = leitura.sem_endereco(objeto)
    pedido = separador.palavras(texto)
    if not pedido:   # o objeto que é só endereço fica com as palavras inteiras (base_de_leitura._texto_do_pedido)
        texto, pedido = objeto, separador.palavras(objeto)
    if not pedido:
        raise busca.EntradaInvalida("o objeto nao tem nenhuma palavra que a busca entenda (so numeros ou palavras curtas)")
    formas = separador.formas_por_radical(texto)
    palavras = sorted(pedido)
    n = ix.linhas
    df = ix.frequencias(palavras)
    peso = {p: math.log((n + 1) / (df[p] + 0.5)) for p in palavras}
    total = sum(peso.values())
    existentes = {p: w for p, w in peso.items() if df[p] > 0}
    conjuntos: list[list[str]] = []
    if sum(existentes.values()) >= leitura.LIMIAR_DE_COMPRA_PARECIDA * total:
        conjuntos = busca._conjuntos_que_bastam(existentes, total) or [[p] for p in busca._palavras_que_decidem(existentes, total)]
    return _Procura(objeto, palavras, peso, total, formas, conjuntos)


class _Achadas(NamedTuple):
    """As compras que uma busca achou, em colunas, uma linha por compra e na ordem do número dela. A nota é inteira, em décimos de milésimo, para a soma de várias ser exata.
    Em colunas porque são umas 3 mil compras por texto, e a busca com todos os nomes da coisa junta uns 9 textos: linha por linha isso tomava um terço do tempo dela."""
    compra: np.ndarray
    nota: np.ndarray
    doc: np.ndarray           # a melhor publicação da compra
    grupo: np.ndarray
    contratos: np.ndarray
    propria: np.ndarray       # tem linha própria, e não só o contrato
    soma: np.ndarray          # das notas de todos os textos


def _inicios(compra: np.ndarray) -> np.ndarray:
    """Onde começa cada compra, numa coluna em que as linhas da mesma compra estão juntas."""
    return np.flatnonzero(np.concatenate(([True], compra[1:] != compra[:-1]))) if len(compra) else np.empty(0, np.int64)


def _com_a_nota(ix: Indice, q: _Procura, fichas: dict[str, dict[str, Lista]], primeiro_ano: int, registro: str | None,
                compra_pelo_contrato: bool) -> tuple[_Achadas, int, bool]:
    """As compras que passam da nota mínima, quantas candidatas foram lidas e se havia mais."""
    d, cortada = _candidatas(ix, fichas, q.conjuntos, ix.antes_do_ano(primeiro_ano)) if q.conjuntos else (np.empty(0, np.int64), False)
    bits = ix.grupo[d]
    fica = bits % 4 > 0
    if registro is not None and not compra_pelo_contrato:
        fica &= np.bitwise_and(bits, E_CONTRATO if registro == "contrato" else E_COMPRA) > 0
    d = d[fica]
    lidas = len(d)
    crua = _notas(d, q.palavras, q.peso, q.total, q.formas, fichas)
    boas = np.flatnonzero(crua >= leitura.LIMIAR_DE_COMPRA_PARECIDA - FOLGA)
    d, crua = d[boas], crua[boas]
    nota, compra, bits = np.rint(crua * UM).astype(np.int64), ix.compra[d], ix.grupo[d]
    propria = np.bitwise_and(bits, E_COMPRA) > 0 if compra_pelo_contrato else np.zeros(len(d), bool)
    # A publicação que fica é a da busca do banco, que anda da mais nova para a mais velha e troca quando a nota passa da guardada, já arredondada: a de linha própria antes, depois
    # a de nota maior. Entre as de mesma nota fica a mais nova, e a mais velha quando o arredondamento foi para baixo, porque a nota inteira dela passa da guardada.
    vez = np.arange(len(d))
    ordem = np.lexsort((np.where(crua > nota / UM + FOLGA, -vez, vez + len(d)), -nota, ~propria, compra))
    ini = _inicios(compra[ordem])
    quais = ordem[ini]
    contratos = np.add.reduceat((np.bitwise_and(bits, E_CONTRATO) > 0)[ordem].astype(np.int64), ini) if len(ini) else np.empty(0, np.int64)
    return _Achadas(compra[quais], nota[quais], d[quais], bits[quais] % 4, contratos, propria[quais], nota[quais]), lidas, cortada


def _juntar(de_cada_texto: list[_Achadas]) -> _Achadas:
    """As compras de vários textos numa lista só. Cada uma fica com a melhor publicação (a de linha própria antes, depois a de nota maior, depois a do primeiro texto), com a
    maior contagem de contratos e com a soma das notas."""
    compra, nota, doc, grupo, contratos, propria, _ = (np.concatenate(coluna) for coluna in zip(*de_cada_texto))
    texto = np.repeat(np.arange(len(de_cada_texto)), [len(a.compra) for a in de_cada_texto])
    ordem = np.lexsort((texto, -nota, ~propria, compra))
    ini = _inicios(compra[ordem])
    quais = ordem[ini]
    junta = lambda como, coluna: como.reduceat(coluna[ordem], ini) if len(ini) else coluna  # noqa: E731
    return _Achadas(compra[quais], nota[quais], doc[quais], grupo[quais], junta(np.maximum, contratos), propria[quais], junta(np.add, nota))


def _em_ordem(ix: Indice, a: _Achadas, *antes: np.ndarray) -> np.ndarray:
    """O lugar de cada compra: da maior nota para a menor, depois o que vier em `antes`, depois da maior soma, e depois da mais nova para a mais velha."""
    return np.lexsort((ix.vez[a.doc], -ix.dia(a.doc), -a.soma, *reversed(antes), -a.nota))


def _linhas(a: _Achadas, quais: np.ndarray) -> list[tuple[float, int, int, int]]:
    """(nota, publicação, grupo, contratos) das compras pedidas."""
    return list(zip((a.nota[quais] / UM).tolist(), a.doc[quais].tolist(), a.grupo[quais].tolist(), a.contratos[quais].tolist()))


def _de_cada_grupo(ix: Indice, a: _Achadas) -> dict[int, np.ndarray]:
    ordem = _em_ordem(ix, a)
    return {g: ordem[a.grupo[ordem] == g] for g in range(1, len(busca.GRUPOS) + 1)}


def buscar(ix: Indice, *, objeto: Any, limite: Any = busca.LIMITE_PADRAO_POR_GRUPO, primeiro_ano: Any = busca.PRIMEIRO_ANO,
           registro: Any = None, compra_pelo_contrato: bool = False) -> dict[str, Any]:
    """A mesma entrada e a mesma lista de contato/compra_parecida_na_captacao.buscar.
    Com registro "compra" e compra_pelo_contrato, entra também a compra que a captação só conhece pelo contrato, com o objeto e o órgão do
    contrato e a chave da compra em baixar. A captação guarda a linha da compra desde 09/11/2026 e a do contrato desde 2024: no arquivo de
    23/12/2026 eram 147.021 compras com linha própria e 704.754 só pelo contrato. A compra com linha própria sai como sem a opção, com o
    objeto, a nota e a forma dela, mesmo quando um contrato dela é mais parecido."""
    busca.confere_a_entrada(objeto, limite, primeiro_ano, registro)
    if primeiro_ano < ix.ponteiro["primeiro_ano"]:
        raise busca.EntradaInvalida(f"o indice so tem publicacoes de {ix.ponteiro['primeiro_ano']} em diante")
    inicio = time.perf_counter()
    q = _o_que_procurar(ix, objeto)
    t_pedido = time.perf_counter()
    fichas = ix.fichas(q.palavras) if q.conjuntos else {}
    t_fichas = time.perf_counter()
    achadas, lidas, cortada = _com_a_nota(ix, q, fichas, primeiro_ano, registro, compra_pelo_contrato)
    do_grupo = {g: _linhas(achadas, quais[:CABEM_NAS_LEVAS * limite]) for g, quais in _de_cada_grupo(ix, achadas).items()}
    t_nota = time.perf_counter()
    if compra_pelo_contrato:
        por_grupo = _so_as_que_apontam_a_compra(ix, do_grupo, limite)
    else:
        textos = ix.textos([a[1] for todas in do_grupo.values() for a in todas[:limite]])
        por_grupo = {g: [(a, textos[a[1]]) for a in todas[:limite]] for g, todas in do_grupo.items()}
    compras = [busca.linha_da_resposta(texto_, busca.GRUPOS[g - 1], a[0], a[3]) for g, pares in por_grupo.items() for a, texto_ in pares]
    fim = time.perf_counter()
    ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
    return {"objeto": q.objeto, "limiar": leitura.LIMIAR_DE_COMPRA_PARECIDA, "primeiro_ano": primeiro_ano, "compras": compras,
            "palavras_do_pedido": {p: round(q.peso[p], leitura.CASAS) for p in sorted(q.palavras, key=lambda p: -q.peso[p])},
            "linhas_na_tabela": ix.linhas, "candidatas_lidas": lidas, "candidatas_cortadas": cortada, "indice_de": ix.ponteiro["lido_em"],
            "tempos_ms": {"montagem_do_pedido": ms(inicio, t_pedido), "fichas": ms(t_pedido, t_fichas), "nota_de_parecenca": ms(t_fichas, t_nota),
                          "textos": ms(t_nota, fim), "total": ms(inicio, fim)}}


def _so_estes_acham(a: _Achadas, na_frente: _Achadas, na_ordem: np.ndarray, quantas: int) -> list[tuple[float, int, int, int]]:
    """As primeiras de `na_ordem` que os textos da frente não acharam, ou acharam com nota menor."""
    nota_la = np.zeros(len(a.compra), np.int64)
    _, aqui, la = np.intersect1d(a.compra, na_frente.compra, assume_unique=True, return_indices=True)
    nota_la[aqui] = na_frente.nota[la]
    return _linhas(a, na_ordem[nota_la[na_ordem] < a.nota[na_ordem]][:quantas])


def buscar_por_nomes(ix: Indice, textos: list[str], *, limite: int, registro: str | None = None, compra_pelo_contrato: bool = False, comum: str | None = None,
                     outros: Iterable[str] = (), proprias: int = 0, comuns: int = 0, dos_outros: int = 0, primeiro_ano: int = busca.PRIMEIRO_ANO) -> dict[str, list[dict[str, Any]]]:
    """A busca com vários textos numa leitura só: o pedido e os nomes da coisa. A compra vale pela maior das notas e, no empate, pela soma de todas.
    Saída, cada lista na ordem de buscar:
    "compras": as de sempre, até `limite` por grupo. Os federais ficam de fora quando Minas e o resto do país enchem os grupos deles, porque quem pede não chega neles.
    "proprias": até `proprias` das seguintes que têm linha própria, a única que traz a modalidade.
    "comuns": até `comuns` das que só `comum` acha. Ele é o nome de uma coisa mais comum que faz o mesmo papel, para o pedido que ninguém comprou.
    "dos_outros": até `dos_outros` das que só os nomes de `outros` acham. São os que poucas respostas do modelo deram, e por isso acrescentam sem mexer nas outras listas."""
    procuras: dict[str, list[_Procura]] = {"textos": [], "outros": [], "comum": []}
    for n, (de_quem, texto) in enumerate([*(("textos", t) for t in textos), *(("outros", t) for t in outros), *([("comum", comum)] if comum else [])]):
        try:
            busca.confere_a_entrada(texto, limite, primeiro_ano, registro)
            procuras[de_quem].append(_o_que_procurar(ix, texto))
        except busca.EntradaInvalida:
            if n == 0:
                raise
    fichas = ix.fichas(sorted({p for quais in procuras.values() for q in quais if q.conjuntos for p in q.palavras}))
    achadas = {de_quem: [_com_a_nota(ix, q, fichas, primeiro_ano, registro, compra_pelo_contrato)[0] for q in quais] for de_quem, quais in procuras.items()}
    juntas = _juntar(achadas["textos"])
    dos_grupos = _de_cada_grupo(ix, juntas)
    do_grupo = {g: _linhas(juntas, quais[:CABEM_NAS_LEVAS * limite]) for g, quais in dos_grupos.items()}
    seguintes = np.concatenate([quais[limite:] for quais in dos_grupos.values()])
    a_mais = {"proprias": _linhas(juntas, seguintes[juntas.propria[seguintes]][:proprias]), "comuns": [], "dos_outros": []}
    for a in achadas["comum"]:
        a_mais["comuns"] = _so_estes_acham(a, juntas, _em_ordem(ix, a, ~a.propria, a.grupo), comuns)
    if achadas["outros"]:
        a = _juntar(achadas["outros"])
        a_mais["dos_outros"] = _so_estes_acham(a, juntas, _em_ordem(ix, a), dos_outros)
    if len(do_grupo[MINAS]) >= 2 * limite and len(do_grupo[MINAS + 1]) >= limite:
        do_grupo[len(busca.GRUPOS)].clear()
    lidos: dict[int, dict[str, Any]] = {}
    por_grupo = _so_as_que_apontam_a_compra(ix, do_grupo, limite, [a[1] for quais in a_mais.values() for a in quais], lidos)
    linha = lambda a: busca.linha_da_resposta(lidos[a[1]], busca.GRUPOS[a[2] - 1], a[0], a[3])  # noqa: E731
    ja = {a[1] for pares in por_grupo.values() for a, _ in pares}
    return {"compras": [linha(a) for pares in por_grupo.values() for a, _ in pares],
            **{nome: [linha(a) for a in quais if a[1] not in ja and _aponta_a_compra(lidos[a[1]])] for nome, quais in a_mais.items()}}


# ---------- a função acordada ----------

class Aberto:
    """O índice que a função guarda entre os pedidos. O ponteiro é relido a cada 10 minutos, e a versão nova do dia entra sozinha. Se a
    releitura falhar, o índice que já está na memória continua servindo, porque os arquivos dele ficam no depósito por mais dias."""

    def __init__(self, fonte: Any, relogio: Callable[[], float] = time.monotonic) -> None:
        self.fonte, self._relogio, self._indice, self._visto = fonte, relogio, None, 0.0

    def indice(self) -> Indice:
        agora = self._relogio()
        if self._indice is None:
            self._indice, self._visto = Indice(self.fonte), agora
        elif agora - self._visto > CONFERE_O_PONTEIRO_A_CADA_S:
            self._visto = agora
            try:
                if json.loads(self.fonte.inteiro(PONTEIRO))["versao"] != self._indice.pasta:
                    self._indice = Indice(self.fonte)
            except (IndiceAusente, ValueError, KeyError):
                pass
        return self._indice
