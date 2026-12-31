"""A mesma palavra, ou só parecida? A regra das duas buscas do sistema de compras: a do alto da página e a do item no Novo pedido (27/12/2026).

Para que serve: quem digitava "poste" recebia primeiro serviço postal e correios. A busca media a semelhança por pedaços de três letras (word_similarity, do pg_trgm), e
"poste" com "postal" dá 0,67, acima do corte de 0,6. E "poste de concreto" trazia asfalto e jazigo, porque a palavra "concreto" sozinha já passava no mesmo corte.
O que consome: nada, nem banco. Entrada: o que a pessoa digitou e as linhas achadas, com o texto de cada uma. Saída: as linhas na ordem da regra, sem as que não valem.
A regra:
1- A palavra inteira vem na frente. O plural e o acento contam como a mesma palavra ("poste" e "postes", "descartavel" e "descartável"), e a de acento igual ao digitado vem antes
   da outra ("maca" antes de "maçã").
2- A parecida por letras é só erro de digitação ("posti", "concretto"), e só aparece quando nenhuma linha tem a palavra inteira.
3- A linha com todas as palavras vem antes. Nas outras, a palavra rara vale mais que a comum, e a primeira, que diz a coisa, vale o dobro. A linha em que só bate o resto sai.
4- Um código inteiro ("PED-2026-3D8EE7") é uma coisa só: quem o digita quer só a linha que tem aquele código, e não a que tem um pedaço dele.
Quem usa: contato/busca_do_piloto.py e contato/parecidas_na_busca.py. Como se prova: tests/test_palavra_inteira.py.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from typing import Any, TypeVar

Linha = TypeVar("Linha")
_COM_ACENTO, _SEM_ACENTO = "áàâãäéèêëíìîïóòôõöúùûüçñ", "aaaaaeeeeiiiiooooouuuucn"
_TIRA_O_ACENTO = str.maketrans(_COM_ACENTO, _SEM_ACENTO)
ACENTOS = (_COM_ACENTO, _SEM_ACENTO)          # para o translate() do Postgres
_PALAVRA = re.compile(rf"[a-z0-9{_COM_ACENTO}]+")
PEQUENAS = frozenset(["a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "e", "ou", "com", "sem", "para", "pra", "por", "pelo", "pela", "pelos", "pelas", "ao", "aos"])
# o que se diz antes da coisa: "aquisição de poste" procura poste. Só valem quando não há outra palavra
DA_COMPRA = frozenset("aquisição aquisicao compra compras contratação contratacao fornecimento serviço serviços servico servicos empresa especializada registro preço preços preco precos".split())
_PLURAL_EM_AES = {"pães": "pão", "cães": "cão", "capitães": "capitão", "alemães": "alemão", "escrivães": "escrivão", "tabeliães": "tabelião", "guardiães": "guardião"}
_PLURAL_EM_AES |= {k.translate(_TIRA_O_ACENTO): v.translate(_TIRA_O_ACENTO) for k, v in _PLURAL_EM_AES.items()}
# o fim do plural e o do singular. A ordem importa: vale o primeiro que servir
_FINS = (("ões", ("ão",)), ("oes", ("ao",)), ("ais", ("al",)), ("éis", ("el",)), ("eis", ("el", "il")), ("óis", ("ol",)), ("ois", ("ol",)), ("uis", ("ul",)), ("ns", ("m",)))
MINIMO_DO_ERRO = 4          # palavra com menos letras não ganha tolerância a erro, porque casaria com tudo
DUAS_LETRAS_A_PARTIR_DE = 8
PESO_DA_PRIMEIRA = 2         # em português a coisa vem primeiro e o que a descreve vem depois: em "poste de concreto", quem procura quer poste
PARTE_QUE_BASTA = 0.5       # quanto do peso das palavras digitadas a linha precisa ter


def sem_acento(palavra: str) -> str:
    return palavra.lower().translate(_TIRA_O_ACENTO)


def palavras(texto: str) -> list[str]:
    """As palavras do texto, em minúscula e com o acento que têm."""
    return _PALAVRA.findall(texto.lower())


def que_contam(texto: str) -> list[str]:
    """As palavras digitadas que dizem o que se procura, sem repetir: "poste DE concreto" são duas. Se só há palavra pequena, valem elas."""
    todas = list(dict.fromkeys(palavras(texto)))
    sem_pequenas = [p for p in todas if p not in PEQUENAS]
    return [p for p in sem_pequenas if p not in DA_COMPRA] or sem_pequenas or todas


def codigo(digitado: str) -> re.Pattern[str] | None:
    """O que acha o código digitado num texto em minúscula e sem acento, com qualquer sinal entre os pedaços, ou None quando o digitado não é um código inteiro. É código o que tem três
    pedaços ou mais, ligados por traço, barra ou ponto e sem espaço, com letra e com um número de quatro letras ou mais num deles. "covid-19", "ca-50" e "cap-50/70" são palavras."""
    pedacos = re.split(r"[-/._]", sem_acento(digitado).strip(" .,:()\"'"))
    if len(pedacos) < 3 or not all(re.fullmatch(r"[a-z0-9]+", p) for p in pedacos) or not re.search("[a-z]", "".join(pedacos)) or not any(len(p) > 3 and re.search("[0-9]", p) for p in pedacos):
        return None
    return re.compile(f"(?<![a-z0-9]){'[^a-z0-9]*'.join(pedacos)}(?![a-z0-9])")


@lru_cache(maxsize=100_000)
def singulares(palavra: str) -> frozenset[str]:
    """O singular possível da palavra, que pode ser mais de um ("bases" é de "base", "gases" é de "gás"). Duas palavras são a mesma quando têm um em comum."""
    if len(palavra) < 4 or not palavra.endswith("s") or not palavra.isalpha():
        return frozenset((palavra,))
    if palavra in _PLURAL_EM_AES:
        return frozenset((palavra, _PLURAL_EM_AES[palavra]))
    achados = {palavra, palavra[:-1]}
    for fim, troca in _FINS:
        if palavra.endswith(fim) and len(palavra) > len(fim) + 1:
            return frozenset((palavra, *(palavra[:-len(fim)] + t for t in troca)))
    if palavra[-3:] in ("res", "zes", "ses", "nes", "les"):
        achados.add(palavra[:-2])
    if palavra.endswith("is"):
        achados.add(palavra[:-1] + "l")
    return frozenset(achados)


# o fim do singular e os plurais possíveis dele, sem acento, para o índice de palavras do Postgres. O que a regra do singular não aceita sai em formas_escritas
_PLURAIS = (("ao", ("oes", "aes", "aos")), ("al", ("ais", "ales")), ("el", ("eis",)), ("il", ("is", "eis")), ("ol", ("ois",)), ("ul", ("uis", "ules")), ("m", ("ns",)),
            ("r", ("res",)), ("z", ("zes",)), ("n", ("ns", "nes")), ("s", ("ses",)))


@lru_cache(maxsize=20_000)
def formas_escritas(palavra: str) -> tuple[str, ...]:
    """A palavra sem acento, no singular e no plural: as escritas que mesma() aceita. É o que se procura no índice de palavras dos documentos, que guarda tudo sem acento.
    O radical do Postgres não serve ali, porque ele é o mesmo em "poste" e em "posto"."""
    sem = sem_acento(palavra)
    escritas = {sem}
    for um in singulares(sem):
        troca = next(((fim, plurais) for fim, plurais in _PLURAIS if um.endswith(fim)), None)
        escritas |= {um, um + "s", *((um[:-len(troca[0])] + p for p in troca[1]) if troca else ())}
    return (sem, *sorted(e for e in escritas if e != sem and len(e) > 1 and mesma(sem, e)))


@lru_cache(maxsize=200_000)
def mesma(digitada: str, outra: str) -> int:
    """2 quando é a mesma palavra, no singular ou no plural. 1 quando só o acento muda. 0 quando é outra palavra."""
    if not singulares(digitada).isdisjoint(singulares(outra)):
        return 2
    return int(not singulares(sem_acento(digitada)).isdisjoint(singulares(sem_acento(outra))))


def letras_trocadas(a: str, b: str, teto: int) -> int:
    """Quantas letras trocadas, a mais, a menos ou fora do lugar separam as duas. Acima do teto, devolve teto + 1."""
    if abs(len(a) - len(b)) > teto:
        return teto + 1
    antes: list[int] = []
    linha = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        antes2, antes, linha = antes, linha, [i]
        for j, y in enumerate(b, 1):
            custo = min(antes[j] + 1, linha[j - 1] + 1, antes[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                custo = min(custo, antes2[j - 2] + 1)
            linha.append(custo)
        if min(linha) > teto:
            return teto + 1
    return linha[-1]


@lru_cache(maxsize=200_000)
def parecida(digitada: str, outra: str) -> bool:
    """Erro de digitação: começa com a mesma letra e tem uma letra trocada, a mais, a menos ou fora do lugar. São duas a partir de 8 letras. A palavra pela metade também vale."""
    a, b = sem_acento(digitada), sem_acento(outra)
    if len(a) < MINIMO_DO_ERRO or len(b) < MINIMO_DO_ERRO or a[0] != b[0] or not a.isalpha() or not b.isalpha():
        return False
    teto = 2 if len(a) >= DUAS_LETRAS_A_PARTIR_DE else 1
    return b.startswith(a) or any(letras_trocadas(x, y, teto) <= teto for x in singulares(a) for y in singulares(b))


class _Indice:
    """As palavras de uma lista de textos: em quais textos cada uma está, e as do vocabulário que têm cada singular, com o acento e sem ele. Os mesmos 893 títulos são olhados até 15 vezes numa busca,
    uma por nome da coisa, e montar isto a cada vez levava de 0,1 a 0,2 s dela (31/12/2026)."""

    def __init__(self, textos: Iterable[list[str]]):
        self.onde: dict[str, dict[int, None]] = {}
        self.com: dict[str, list[str]] = {}
        self.sem: dict[str, list[str]] = {}
        for i, t in enumerate(textos):
            for p in t:
                self.onde.setdefault(p, {})[i] = None
        for v in self.onde:
            for um in singulares(v):
                self.com.setdefault(um, []).append(v)
            for um in singulares(sem_acento(v)):
                self.sem.setdefault(um, []).append(v)


@lru_cache(maxsize=4)
def _na_ordem_do_alfabeto(textos: tuple[str, ...]) -> _Indice:
    return _Indice(map(_separadas, textos))


class _Textos:
    """Os textos de uma busca, na ordem em que vieram, com o índice deles. O índice é montado na ordem do alfabeto, porque cada busca traz os mesmos títulos em outra ordem."""

    def __init__(self, textos: Iterable[str | None]):
        self.textos = [t or "" for t in textos]
        self.ordem = sorted(range(len(self.textos)), key=self.textos.__getitem__)
        self.indice = _na_ordem_do_alfabeto(tuple(self.textos[i] for i in self.ordem))

    def o_que_tem(self, valem: list[dict[str, int]]) -> list[list[int]]:
        """Para cada texto, quanto vale nele cada palavra digitada. Só se olham os textos que têm uma das que valem."""
        saida = [[0] * len(valem) for _ in self.textos]
        for i, palavras_que_valem in enumerate(valem):
            for v, quanto in palavras_que_valem.items():
                for n in self.indice.onde.get(v, ()):
                    tem = saida[self.ordem[n]]
                    tem[i] = max(tem[i], quanto)
        return saida


def _as_parecidas(digitada: str, indice: _Indice) -> dict[str, int]:
    """As palavras a uma ou duas letras da digitada. A que só começa com ela vale quando nenhuma está tão perto: "post" é "poste", e não "postais". Entre as que estão perto vale a que
    mais linhas têm, no singular ou no plural: "post" é "poste", que está em 13 compras de Contagem, e não "posto", que está em 6."""
    linhas_com = {v: set(onde) for v, onde in indice.onde.items() if parecida(digitada, v)}
    a = sem_acento(digitada)
    teto = 2 if len(a) >= DUAS_LETRAS_A_PARTIR_DE else 1
    perto = [v for v in linhas_com if any(letras_trocadas(a, y, teto) <= teto for y in singulares(sem_acento(v)))]
    if not perto:
        return dict.fromkeys(linhas_com, 1)
    familias = [[v for v in perto if mesma(um, v)] for um in perto]
    return dict.fromkeys(min(familias, key=lambda f: (-len(set().union(*(linhas_com[v] for v in f))), min(f))), 1)


def _juntas(digitadas: list[str], do_texto: list[str]) -> bool:
    """As palavras digitadas aparecem no texto uma ao lado da outra e na mesma ordem, sem contar as pequenas."""
    n = len(digitadas)
    return any(all(mesma(d, t) for d, t in zip(digitadas, do_texto[i:i + n])) for i in range(len(do_texto) - n + 1))


def _as_mesmas(digitadas: Iterable[str], indice: _Indice) -> list[dict[str, int]]:
    """Para cada palavra digitada, as do vocabulário que são a mesma, com o que mesma() diz do par. Vai pelo singular, sem passar por todos os pares: um pedido de 500 letras tem 60
    palavras, os títulos têm 6 mil, e par a par a busca levava o dobro do tempo."""
    return [{**{v: 1 for um in singulares(sem_acento(p)) for v in indice.sem.get(um, ())}, **{v: 2 for um in singulares(p) for v in indice.com.get(um, ())}} for p in digitadas]


@lru_cache(maxsize=8192)
def _separadas(texto: str) -> list[str]:
    """As palavras do título, guardadas: a mesma busca olha os mesmos títulos uma vez por nome da coisa."""
    return palavras(texto)


def _valem(procuradas: list[str], indice: _Indice, achadas: Iterable[str]) -> list[dict[str, int]]:
    """Para cada palavra procurada, as dos textos que valem, e quanto: 2 a mesma, 1 a de outro acento. A parecida só entra quando nem os textos nem o outro lugar têm a inteira."""
    em_outro_lugar = {p for a in achadas for p in procuradas if mesma(p, a)}
    return [inteiras or ({} if p in em_outro_lugar else _as_parecidas(p, indice)) for p, inteiras in zip(procuradas, _as_mesmas(procuradas, indice))]


def quantas_valem(procuradas: list[str], textos: Iterable[str | None], achadas: Iterable[str] = ()) -> list[int]:
    """Quantas das palavras procuradas cada texto tem, com a letra errada perdoada como em em_ordem."""
    olhados = _Textos(textos)
    return [sum(map(bool, tem)) for tem in olhados.o_que_tem(_valem(procuradas, olhados.indice, achadas))]


def as_certas(digitadas: list[str], textos: Iterable[str | None], no_catalogo: Iterable[str]) -> list[set[str]]:
    """Para cada palavra digitada com erro, as dos textos que a corrigem. A palavra que os textos ou o catálogo têm inteira não tem erro e não aparece."""
    indice = _Textos(textos).indice
    return [certas for p, inteiras in zip(digitadas, _as_mesmas(digitadas, indice)) if not inteiras and (certas := set(_valem([p], indice, no_catalogo)[0]))]


def quantas_inteiras(digitadas: list[str], textos: Iterable[str | None]) -> list[int]:
    """Quantas das palavras digitadas cada texto tem inteiras."""
    olhados = _Textos(textos)
    return [sum(map(bool, tem)) for tem in olhados.o_que_tem(_as_mesmas(digitadas, olhados.indice))]


def em_ordem(digitado: str, linhas: Iterable[Linha], texto: Callable[[Linha], str | None] = str, *, achadas: Iterable[str] = (),
             fica: Callable[[Linha], Any] | None = None, so_com_a_metade: bool = False) -> list[Linha]:
    """As linhas na ordem da regra, e sem as que não valem. Entre duas que empatam, vale a ordem em que vieram.
    `texto` diz onde procurar em cada linha. `achadas` são as palavras digitadas que outro lugar da mesma página já tem inteiras, e que por isso não aceitam parecida.
    `fica` diz que a linha não sai mesmo sem palavra nenhuma, e vai para o fim: é para a que veio pelo sentido, e não pelas letras.
    `so_com_a_metade` tira a linha com menos de PARTE_QUE_BASTA do peso mesmo quando nenhuma chega lá: em "câmera de segurança", a que só diz segurança pública."""
    todas = list(linhas)
    procuradas = que_contam(digitado)
    if not procuradas:
        return todas
    olhados = _Textos(map(texto, todas))
    tem = olhados.o_que_tem(_valem(procuradas, olhados.indice, achadas))
    quantas = [sum(1 for t in tem if t[i]) for i in range(len(procuradas))]
    pesos = [math.log(1 + (len(todas) + 1) / q) * (PESO_DA_PRIMEIRA if i == 0 else 1) if q else 0.0 for i, q in enumerate(quantas)]
    # a palavra que nenhuma linha tem pesa como a mais rara: sem isso, a linha só com a palavra comum pareceria resposta inteira
    total = sum(p or max([*pesos, 1.0]) for p in pesos)
    notas = [sum(p for p, m in zip(pesos, t) if m) for t in tem]
    corte = total * PARTE_QUE_BASTA if so_com_a_metade or any(n >= total * PARTE_QUE_BASTA for n in notas) else 0.0
    escolhidas: list[tuple[tuple[bool, bool, float, int, int], Linha]] = []
    for i, (linha, t, nota) in enumerate(zip(todas, tem, notas)):
        if nota > 0 and nota >= corte:
            inteira = all(t)
            junta = inteira and _juntas(procuradas, [p for p in _separadas(olhados.textos[i]) if p not in PEQUENAS])
            escolhidas.append(((not inteira, not junta, -round(nota, 6), -sum(t), i), linha))
        elif fica is not None and fica(linha):
            escolhidas.append(((True, True, 1.0, 0, i), linha))
    return [linha for _, linha in sorted(escolhidas, key=lambda e: e[0])]
