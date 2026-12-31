"""O código da dotação orçamentária dentro de um texto, em qualquer escrita (31/12/2026).

Para que serve: dotação é o código que diz de qual verba sai o dinheiro. Cada pessoa o escreve de um jeito, com ponto, espaço, hífen, sem a natureza da despesa ou com "Fonte 1500" no fim. Quem lia
só o código todo ligado por pontos deixava duas verbas no mesmo papel.
Nem toda escrita se lê, como "2110 Codigo 33.90.30.00 Fonte: 1500", com palavra no meio. O número que sobra fora do código lido não é ignorado: `tem_sobra`, `juntos`, `perto` e `parece` o acham, e quem
grava recusa e diz o que escrever. A escrita que ninguém previu para ali, em vez de virar duas verbas no papel.
Entrada: um texto. O que acontece: `achar` separa os pedaços do código (unidade, função, subfunção, programa, ação, natureza e fonte), e `iguais` compara os pedaços, e não as letras.
Saída: os códigos como a pessoa os escreveu, com os pedaços. Quem usa: contato/dotacao_da_compra.py, contato/complemento_do_pedido.py, que só aceita o código que se lê aqui,
contato/requisicao_da_compra.py, contato/previsao_de_recursos.py e contato/ficha_guardada.py. Como se prova: tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

_S = r"[^\S\n]{0,3}[.\-–—/|]?[^\S\n]{0,3}"            # o que separa dois pedaços: ponto, hífen, barra, espaço ou nada
_NATUREZA = r"[34][.\s]?[1-9][.\s]?\d{2}[.\s]?\d{2}(?:[.\s]?\d{2})?"
_COM_NATUREZA = rf"(?:[^\S\n]?[,;(]?{_S}(?:(?:natureza|elemento)(?:\s+d[ae]\s+despesa)?|nd)?[^\S\n]?:?{_S}(?P<n>{_NATUREZA})(?!\d))"
_FONTE = (r"(?:[^\S\n]?[,;(]?[^\S\n]{0,3}[.\-–—/|]?[^\S\n]{0,3}(?:fontes?|fr)(?:\s+de\s+recursos?)?\s*:?\s*(?P<f>\d(?:[\d.]*\d)?)"          # - Fonte 1500
          r"|[^\S\n]{0,3}[.\-–—/|][^\S\n]{0,3}(?P<g>\d{3,10}(?:\.\d{3,4})*)(?![\d]|[.,/]\d)"                                                # .01600000
          r"|[^\S\n](?P<h>\d{4}(?:\d{4})?)(?=[^\S\n]*(?:[.,;)\n]\D|[.,;)]?$)))")                                                                # 33903000 1500, no fim da frase
_FIM = r"(?!\d|\.\d)"
_ANTES = r"(?<![\w.,])"
INTEIRO = re.compile(rf"{_ANTES}(?P<u>\d{{4}}){_S}(?P<fu>\d{{2}}){_S}(?P<s>\d{{3}}){_S}(?P<p>\d{{4}}){_S}(?P<a>\d\.?\d{{3}}){_COM_NATUREZA}?{_FONTE}?{_FIM}", re.IGNORECASE)
CURTO = re.compile(rf"{_ANTES}(?P<u>\d{{4}}){_S}(?P<a>\d\.?\d{{3}}){_COM_NATUREZA}{_FONTE}?{_FIM}", re.IGNORECASE)          # só a unidade, a ação e a natureza
COMECO = re.compile(rf"{_ANTES}(?P<u>1[01]\d\d|12\d\d|13\d\d)\.(?P<fu>\d{{2}})\.(?P<s>\d{{3}})(?:\.(?P<p>\d{{4}}))?(?!/\d){_FIM}")          # quem só sabe o começo
# o de fora de Contagem, ou com outro número de algarismos: pelo menos seis números separados por ponto
DE_FORA = re.compile(r"\b\d{1,4}(?:\.\d{1,8}){5,}(?:\s*[-–/]\s*(?:fonte\s*:?\s*)?\d[\d.]*\d)*", re.IGNORECASE)
ESCREVA = ("Escreva a dotação só com números e pontos, por exemplo 1131.10.301.0016.2110.33903000.01500000: unidade, função, subfunção, programa, ação, natureza da despesa e fonte. "
           "Tire as palavras e os outros números do meio")
# o número que não é da dotação, na mesma frase dela: o dia, o valor, o prazo, o ano e o número da lei ou do processo
_DE_OUTRA_COISA = re.compile(
    r"\d{1,2}/\d{1,2}/\d{2,4}|R\$\s*\d[\d.,]*|\b\d[\d.,]*\s*(?:\([^()\d\n]*\)\s*)?(?:%|(?:por\s+cento|dias?|m[eê]s(?:es)?|anos?|horas?)\b)"
    r"|\b(?:exerc[ií]cios?(?:\s+financeiros?)?|anos?|janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)(?:\s+de)?\s+20\d\d(?:\s*(?:,|e|a)\s*20\d\d)*\b"
    r"|\b(?:lei(?:\s+complementar)?|decreto|portaria|artigos?|arts?\.|cl[aá]usulas?|processo|protocolo|contrato|edital|preg[aã]o|anexo)\s+(?:n[º°o.]{1,2}\s*)?\d[\d./-]*|\bPED-\d{4}-\w+", re.IGNORECASE)          # PED-2026-339015 é o número do pedido
_NUMERO = re.compile(r"\d(?:[\d.]*\d)?")
_NOME = (r"(?:(?:naturezas?|elementos?)(?:\s+d[ae]\s+despesa)?|nd|fontes?(?:\s+de\s+recursos?)?|fr|f|c[óo]d(?:igo)?|reduzid[ao]|ficha|projeto|atividade|a[çc][ãa]o|programa|unidade)\b[^\w\n]{0,4}"
         r"(?P<n>\d[\d.]*\d)(?!\w|[^\S\n][a-z]{1,3}\b)")
_COM_NOME = re.compile(rf"\b{_NOME}|(?<![\w.,/-])(?P<m>{_NATUREZA})(?!\w|[.,/-]\w)", re.IGNORECASE)          # Fonte: 1500, e o número com cara de natureza da despesa
_LINHA_DE_BAIXO = re.compile(rf"[^\n]*\n{{1,2}}[^\S\n]*(?:[-–•*][^\S\n]*)?{_NOME}", re.IGNORECASE)          # o código numa linha, e "Natureza: 33903000" na de baixo
_PERTO = 300          # letras em volta do código: o que passa disso fala de outra coisa
_FIM_DA_FRASE = re.compile(r"\n|[.!?]\s+(?=[A-ZÀ-Ý])")
_LOGO_ANTES = re.compile(r"(?<![\w.,])\d[\d.]*\d[^\w\n]{0,4}$")
_QUASE = re.compile(rf"{_ANTES}\d{{4}}{_S}\d{{2}}{_S}\d{{3}}[^\w\n]{{1,4}}\d[\d.\-–/ ]*")          # quatro pedaços ou mais que ninguém leu: 1131 10 301 16 2110
_QUASE_CURTO = re.compile(rf"{_ANTES}\d{{4}}(?:[^\w\n]{{1,4}}\d{{2,8}}){{2,}}")
PEDACOS = ("unidade", "funcao", "subfuncao", "programa", "acao", "natureza", "fonte")


def _so_a_fonte(fonte: str) -> str:
    """1500, 01500000 e 1.500.000 são a mesma fonte, e 150 é outra."""
    numeros = re.sub(r"\D", "", fonte).lstrip("0")
    return numeros[:4] if not numeros[4:].strip("0") else numeros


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
        return (*(getattr(self, k) for k in PEDACOS[:-2]), re.sub(r"\D", "", self.natureza).ljust(8, "0") if self.natureza else "", _so_a_fonte(self.fonte), self.outro)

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


def _sem_os_codigos(texto: str) -> str:
    """O texto com espaços no lugar de cada código, do mesmo tamanho."""
    saida, fim = [], 0
    for c in achar(texto):
        saida += [texto[fim:c.inicio], " " * len(c.texto)]
        fim = c.fim
    return "".join([*saida, texto[fim:]])


def _so_o_que_pode_ser(texto: str) -> str:
    return _DE_OUTRA_COISA.sub(lambda m: " " * len(m[0]), _sem_os_codigos(texto))


def tem_sobra(codigo: str) -> bool:
    """Se o campo que só diz a dotação traz algum número fora do código lido. Gravado assim, ele guardaria um pedaço da verba que o sistema não sabe trocar."""
    return bool(re.search(r"\d", _sem_os_codigos(codigo)))


def juntos(texto: str) -> Counter[str]:
    """Os números que podem ser um pedaço de um código do texto e que não foram lidos: os que vêm depois dele na mesma frase, o que vem encostado antes, e os das linhas de baixo que começam pelo
    nome do pedaço ("Fonte: 1500")."""
    limpo, lidos, onde = _so_o_que_pode_ser(texto), list(achar(texto)), {}
    for c, seguinte in zip(lidos, [*(x.inicio for x in lidos[1:]), len(texto)], strict=False):          # sem código nenhum, não há o que olhar
        ate = m.start() if (m := _FIM_DA_FRASE.search(texto, c.fim, seguinte)) else seguinte
        onde.update({n.start(): n[0] for n in _NUMERO.finditer(limpo, c.fim, ate)})
        if m := _LOGO_ANTES.search(limpo[max(0, c.inicio - 40):c.inicio]):
            onde[max(0, c.inicio - 40) + m.start()] = m[0]
        fim = c.fim
        while m := _LINHA_DE_BAIXO.match(limpo, fim, seguinte):
            onde[m.start("n")], fim = m["n"], m.end()
    return Counter(re.sub(r"\D", "", n) for n in onde.values())


def perto(texto: str) -> Counter[str]:
    """Os números em volta de cada código, em qualquer linha, que dizem o nome de um pedaço ou têm cara de natureza da despesa. O nome da compra também pode ter um, como "fonte 1200", e por isso
    só o que a correção acrescenta conta."""
    limpo, onde = _so_o_que_pode_ser(texto), {}
    for c in achar(texto):
        for n in _COM_NOME.finditer(limpo, max(0, c.inicio - _PERTO), c.fim + _PERTO):
            onde[n.start()] = re.sub(r"\D", "", n["n"] or n["m"])
    return Counter(n for n in onde.values() if len(n) >= 3)


def parece(texto: str, *, saiu_um: bool = False) -> Counter[str]:
    """O que tem cara de dotação e ninguém leu, como 1131 10 301 16 2110. Quando um código acabou de sair do texto (`saiu_um`), basta parecer um pedaço dele."""
    limpo = _so_o_que_pode_ser(texto)
    achados = [re.sub(r"\D", "", m[0]) for p in ((_QUASE, _QUASE_CURTO, _COM_NOME) if saiu_um else (_QUASE,)) for m in p.finditer(limpo)]
    return Counter(n for n in achados if len(n) >= 3)
