"""As palavras de um texto como o Postgres as separa em to_tsvector('portuguese', normaliza_busca(texto)), feitas sem banco (23/12/2026).

Para que serve: a busca de compras de outros órgãos lida de um arquivo (contato/indice_de_fora.py) roda sem banco nenhum, e o pedido e as
publicações têm de virar as mesmas palavras que a busca do banco (contato/compra_parecida_na_captacao.py) usa, senão a lista muda.
Entrada: um texto. O que acontece: 1- a normaliza_busca da migração 0028 (sem acento, minúsculas, plural no singular), 2- o corte em pedaços
que o separador padrão do Postgres faz (src/backend/tsearch/wparser_def.c): "e/ou" é um pedaço só, "ar-condicionado" vira o inteiro e as duas
partes, e o endereço de site e o e-mail ficam inteiros, 3- o radical de cada pedaço pelo algoritmo Snowball do português, o mesmo do Postgres,
sem as palavras de pouco uso da lista dele. Saída: o conjunto das palavras, só as de três letras ou mais e sem algarismo.
Como se prova: tests/test_palavras_como_no_postgres.py compara com o Postgres de teste, caso a caso.
"""
from __future__ import annotations

import re
from functools import lru_cache

from contato import compra_parecida_na_captacao as busca

# share/tsearch_data/portuguese.stop do PostgreSQL 16, só as que sobrevivem à normaliza_busca (sem acento) contam na prática
PARADAS = frozenset(["de", "a", "o", "que", "e", "do", "da", "em", "um", "para", "com", "não", "uma", "os", "no", "se", "na", "por", "mais", "as", "dos", "como", "mas", "ao", "ele", "das", "à", "seu", "sua", "ou", "quando", "muito", "nos", "já", "eu", "também", "só", "pelo", "pela", "até", "isso", "ela", "entre", "depois", "sem", "mesmo", "aos", "seus", "quem", "nas", "me", "esse", "eles", "você", "essa", "num", "nem", "suas", "meu", "às", "minha", "numa", "pelos", "elas", "qual", "nós", "lhe", "deles", "essas", "esses", "pelas", "este", "dele", "tu", "te", "vocês", "vos", "lhes", "meus", "minhas", "teu", "tua", "teus", "tuas", "nosso", "nossa", "nossos", "nossas", "dela", "delas", "esta", "estes", "estas", "aquele", "aquela", "aqueles", "aquelas", "isto", "aquilo", "estou", "está", "estamos", "estão", "estive", "esteve", "estivemos", "estiveram", "estava", "estávamos", "estavam", "estivera", "estivéramos", "esteja", "estejamos", "estejam", "estivesse", "estivéssemos", "estivessem", "estiver", "estivermos", "estiverem", "hei", "há", "havemos", "hão", "houve", "houvemos", "houveram", "houvera", "houvéramos", "haja", "hajamos", "hajam", "houvesse", "houvéssemos", "houvessem", "houver", "houvermos", "houverem", "houverei", "houverá", "houveremos", "houverão", "houveria", "houveríamos", "houveriam", "sou", "somos", "são", "era", "éramos", "eram", "fui", "foi", "fomos", "foram", "fora", "fôramos", "seja", "sejamos", "sejam", "fosse", "fôssemos", "fossem", "for", "formos", "forem", "serei", "será", "seremos", "serão", "seria", "seríamos", "seriam", "tenho", "tem", "temos", "tém", "tinha", "tínhamos", "tinham", "tive", "teve", "tivemos", "tiveram", "tivera", "tivéramos", "tenha", "tenhamos", "tenham", "tivesse", "tivéssemos", "tivessem", "tiver", "tivermos", "tiverem", "terei", "terá", "teremos", "terão", "teria", "teríamos", "teriam"])

# O que o separador junta à palavra sem ser letra nem algarismo: o acento solto e o espaço de largura zero (p_isspecial no Postgres)
_SOLTO = "\u0300-\u036f\u200b-\u200d\xad"
_ALTO = "\xb2\xb3\xb9\xbc-\xbe"   # os algarismos altos e as frações, que o separador trata como espaço
_COMECO = rf"[^\W_{_ALTO}]"
_LETRA = rf"[^\W\d_{_ALTO}]"
_NA_PALAVRA = rf"(?:{_COMECO}|[{_SOLTO}])"
_HOST = r"[a-z0-9]+(?:[-_.][a-z0-9]+)*\.[a-z]{2,}(?![a-z0-9])"
_NO_ARQUIVO = r"(?:[a-z0-9_-]|\.(?=[a-z0-9_])|/(?=[a-z0-9_]|\.[a-z0-9_]))"
_PEDACOS = re.compile(
    rf"""(?P<tag></?[a-z:_][\w:.\-]*(?:\s[a-z0-9=\-_\#/:.&?%~\s"']*)?/?>)
    |(?P<entidade>&(?:\#[0-9]+|\#x[0-9a-f]+|[a-z:_][\w:.\-]*);)
    |(?P<protocolo>[a-z]+://)
    |(?P<email>[a-z0-9]+(?:[-_.][a-z0-9]+)*@{_HOST})
    |(?P<host>{_HOST})(?P<porta>:[0-9]+)?(?P<caminho>/[!-~]+)?
    |(?P<numero>[+-][0-9]+(?:\.[0-9]+)*|[0-9]+(?:\.[0-9]+)+)
    |(?P<arquivo>(?:[a-z][a-z0-9]*[./](?=[a-z0-9_])|[0-9]+[a-z][a-z0-9]*\.(?=[a-z0-9_])|[0-9]+[a-z0-9]*/(?=[a-z0-9_])|(?:~|\.\.?)?/(?=[a-z0-9_])){_NO_ARQUIVO}*)
    |(?P<hifen>[0-9]*{_LETRA}{_NA_PALAVRA}*(?:-[0-9]*{_LETRA}{_NA_PALAVRA}*)+)
    |(?P<palavra>{_COMECO}{_NA_PALAVRA}*)""", re.VERBOSE)
_SIMPLES = re.compile(rf"{_COMECO}{_NA_PALAVRA}*")
_ESPECIAL = re.compile(r"[-/.@&<~:]")


@lru_cache(maxsize=400_000)
def radical(palavra: str) -> str | None:
    """O ts_lexize('portuguese_stem', palavra) do Postgres: None quando a palavra é de pouco uso."""
    return None if palavra in PARADAS else _raiz(palavra)


def _raiz(palavra: str) -> str:
    global _STEMMER
    if _STEMMER is None:
        from snowballstemmer import portuguese_stemmer  # só aqui: quem não usa a busca em arquivo não paga a importação
        _STEMMER = portuguese_stemmer.PortugueseStemmer()
    return _STEMMER.stemWord(palavra)


_STEMMER = None


def normaliza(texto: str) -> str:
    """A normaliza_busca da migração 0028."""
    return busca._TERMINA_EM_PLURAL.sub(busca._singular, texto.translate(busca._TABELA))


@lru_cache(maxsize=200_000)
def _do_trecho(trecho: str) -> tuple[tuple[str, bool], ...]:
    """Os pedaços de um trecho sem espaço: (pedaço, se o dicionário português se aplica a ele). Arquivo, site e e-mail ficam como estão."""
    saida: list[tuple[str, bool]] = []
    for m in _PEDACOS.finditer(trecho):
        tipo = m.lastgroup
        if m["host"]:
            saida.append((m["host"] + (m["porta"] or ""), False))
            if m["caminho"]:
                saida += [(m.group(), False), (m["caminho"], False)]
        elif tipo in ("email", "arquivo"):
            saida.append((m.group(), False))
        elif tipo == "hifen":
            saida.append((m.group(), True))
            saida += [(p, True) for p in m.group().split("-")]
        elif tipo == "palavra":
            saida.append((m.group(), True))
    return tuple(saida)


def pedacos(normalizado: str) -> list[tuple[str, bool]]:
    if not _ESPECIAL.search(normalizado):
        return [(p.lower(), True) for p in _SIMPLES.findall(normalizado)]
    if "<" in normalizado:
        return list(_do_trecho(normalizado.lower()))
    saida: list[tuple[str, bool]] = []
    for trecho in normalizado.lower().split():
        saida += _do_trecho(trecho) if _ESPECIAL.search(trecho) else [(p, True) for p in _SIMPLES.findall(trecho)]
    return saida


def _conta(p: str) -> bool:
    return len(p) >= 3 and not any(c.isdigit() for c in p)


def palavras(texto: str) -> frozenset[str]:
    """O mesmo que base_de_leitura.palavras devolve para um texto."""
    achadas = {radical(p) if do_dicionario else p for p, do_dicionario in pedacos(normaliza(texto))}
    return frozenset(p for p in achadas if p and _conta(p))


def formas_por_radical(texto: str) -> dict[str, frozenset[str]]:
    """O mesmo que base_de_leitura.formas_do_pedido devolve: cada palavra do texto com as formas que dão nela. Cada forma é cortada de novo,
    como lá, e por isso "ar-condicionado" conta também para "condicion"."""
    do_texto = palavras(texto)
    mapa: dict[str, set[str]] = {}
    for forma in {p for p, _ in pedacos(normaliza(texto)) if _conta(p)}:
        for p, do_dicionario in pedacos(forma):
            r = radical(p) if do_dicionario else p
            if r in do_texto:
                mapa.setdefault(r, set()).add(forma)
    return {r: frozenset(f) for r, f in mapa.items()}
