"""O código da dotação orçamentária dentro de um texto, em qualquer escrita (31/12/2026).

Para que serve: dotação é o código que diz de qual verba sai o dinheiro. Cada pessoa o escreve de um jeito, com ponto, espaço, hífen, sem a natureza da despesa ou com "Fonte 1500" no fim. Quem lia
só o código todo ligado por pontos deixava duas verbas no mesmo papel.
Entrada: um texto. O que acontece: `achar` separa os pedaços do código (unidade, função, subfunção, programa, ação, natureza e fonte), e `iguais` compara os pedaços, e não as letras.
Saída: os códigos como a pessoa os escreveu, com os pedaços. Quem usa: contato/dotacao_da_compra.py, contato/complemento_do_pedido.py, que só aceita o código que se lê aqui,
contato/requisicao_da_compra.py, contato/previsao_de_recursos.py e contato/ficha_guardada.py. Como se prova: tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

_S = r"[^\S\n]{0,3}[.\-–—/|]?[^\S\n]{0,3}"            # o que separa dois pedaços: ponto, hífen, barra, espaço ou nada
_NATUREZA = r"[34][.\s]?[1-9][.\s]?\d{2}[.\s]?\d{2}(?:[.\s]?\d{2})?"
_COM_NATUREZA = rf"(?:[^\S\n]?[,;(]?{_S}(?:(?:natureza|elemento)(?:\s+d[ae]\s+despesa)?|nd)?[^\S\n]?:?{_S}(?P<n>{_NATUREZA})(?!\d))"
_FONTE = (r"(?:[^\S\n]?[,;(]?[^\S\n]{0,3}[.\-–—/|]?[^\S\n]{0,3}(?:fonte|fr)(?:\s+de\s+recursos?)?\s*:?\s*(?P<f>\d(?:[\d.]*\d)?)"          # - Fonte 1500
          r"|[^\S\n]{0,3}[.\-–—/|][^\S\n]{0,3}(?P<g>\d{3,10}(?:\.\d{3,4})*)(?![\d]|[.,/]\d)"                                                # .01600000
          r"|[^\S\n](?P<h>\d{4}(?:\d{4})?)(?=[^\S\n]*(?:[.,;)\n]\D|[.,;)]?$)))")                                                                # 33903000 1500, no fim da frase
_FIM = r"(?!\d|\.\d)"
_ANTES = r"(?<![\w.,])"
INTEIRO = re.compile(rf"{_ANTES}(?P<u>\d{{4}}){_S}(?P<fu>\d{{2}}){_S}(?P<s>\d{{3}}){_S}(?P<p>\d{{4}}){_S}(?P<a>\d\.?\d{{3}}){_COM_NATUREZA}?{_FONTE}?{_FIM}", re.IGNORECASE)
CURTO = re.compile(rf"{_ANTES}(?P<u>\d{{4}}){_S}(?P<a>\d\.?\d{{3}}){_COM_NATUREZA}{_FONTE}?{_FIM}", re.IGNORECASE)          # só a unidade, a ação e a natureza
COMECO = re.compile(rf"{_ANTES}(?P<u>1[01]\d\d|12\d\d|13\d\d)(?P<sep>[.\-/ ])(?P<fu>\d{{2}})(?P=sep)(?P<s>\d{{3}})(?:(?P=sep)(?P<p>\d{{4}}))?{_FIM}")          # quem só sabe o começo
# o de fora de Contagem, ou com outro número de algarismos: pelo menos seis números separados por ponto
DE_FORA = re.compile(r"\b\d{1,4}(?:\.\d{1,8}){5,}(?:\s*[-–/]\s*(?:fonte\s*:?\s*)?\d[\d.]*\d)*", re.IGNORECASE)
PEDACOS = ("unidade", "funcao", "subfuncao", "programa", "acao", "natureza", "fonte")


@dataclass(frozen=True)
class Codigo:
    """`texto` é o que está escrito, e os pedaços são o que ele quer dizer. O código de fora traz só `outro`."""
    texto: str
    inicio: int
    unidade: str = ""
    funcao: str = ""
    subfuncao: str = ""
    programa: str = ""
    acao: str = ""
    natureza: str = ""
    fonte: str = ""
    outro: str = ""

    @property
    def fim(self) -> int:
        return self.inicio + len(self.texto)

    @property
    def pedacos(self) -> tuple[str, ...]:
        return (*(getattr(self, k) for k in PEDACOS[:-2]), re.sub(r"\D", "", self.natureza).ljust(8, "0") if self.natureza else "", re.sub(r"\D", "", self.fonte).strip("0"), self.outro)

    def fala_da_mesma(self, outro: Codigo) -> bool:
        """Se um é o outro escrito com menos pedaços: 1131.10.301.0016.2110 e 1131.10.301.0016.2110.33903000, Fonte 1500."""
        os_dois = [(a, b) for a, b in zip(self.pedacos, outro.pedacos, strict=True) if a and b]
        curto = min((self, outro), key=lambda c: sum(map(bool, c.pedacos)))
        return bool(os_dois) and all(a == b for a, b in os_dois) and (bool(self.acao and outro.acao) or len(os_dois) == sum(map(bool, curto.pedacos)))


def achar(texto: str) -> Iterator[Codigo]:
    """Cada código do texto, na ordem. No mesmo lugar vale a leitura mais comprida."""
    texto, fim = texto or "", 0
    lidos = [(m.start(), -m.end(), n, m) for n, padrao in enumerate((INTEIRO, CURTO, COMECO, DE_FORA)) for m in padrao.finditer(texto)]
    for inicio, _, n, m in sorted(lidos, key=lambda x: x[:3]):
        if inicio < fim:
            continue
        fim, g = m.end(), m.groupdict()
        if n == 3:
            yield Codigo(m[0], inicio, outro=re.sub(r"\D", "", m[0]))
        else:
            yield Codigo(m[0], inicio, g["u"], g.get("fu") or "", g.get("s") or "", g.get("p") or "", (g.get("a") or "").replace(".", ""), g.get("n") or "", g.get("f") or g.get("g") or g.get("h") or "")


def ler(codigo: str) -> Codigo | None:
    """O primeiro código escrito em `codigo`."""
    return next(achar(codigo), None)


def iguais(a: str, b: str) -> bool:
    """Se os dois dizem a mesma dotação, com os mesmos pedaços, em qualquer escrita."""
    x, y = ler(a), ler(b)
    return a == b or bool(x and y and x.pedacos == y.pedacos)


def mesma(a: str, b: str) -> bool:
    x, y = ler(a), ler(b)
    return a == b or bool(x and y and x.fala_da_mesma(y))


def codigos(texto: str) -> list[str]:
    """Os códigos do texto, na ordem e uma vez cada um, como a pessoa os escreveu."""
    saem: dict[tuple[str, ...], str] = {}
    for c in achar(texto):
        saem.setdefault(c.pedacos, c.texto)
    return list(saem.values())
