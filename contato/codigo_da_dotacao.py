"""O código da dotação orçamentária dentro de um texto, em qualquer escrita (31/12/2026).

Para que serve: dotação é o código que diz de qual verba sai o dinheiro. Cada pessoa o escreve de um jeito: com ou sem a unidade, com ponto, espaço, hífen ou barra, com o nome da ação no meio, colado
de uma planilha. Quem comparava a escrita deixava duas verbas no mesmo papel. Aqui, e só aqui, toda escrita vira os mesmos pedaços antes de qualquer comparação.
Entrada: um texto. O que acontece: `achar` separa os pedaços do código (unidade, função, subfunção, programa, ação, natureza e fonte) e os põe na forma da lei do orçamento: 1.13.1 vira 1131, o programa
16 vira 0016, e a natureza 339030 vira 33903000. `iguais` compara os pedaços. O código sem a unidade é o mesmo do que a tem, porque na lei do orçamento cada ação é de uma unidade só. `mesma` aceita também o
que só um dos dois diz, como o subelemento.
O número ao lado do código só é a fonte quando está na lista oficial (contato/fonte_do_dinheiro.py). O ano em 33903000/2027 não está, e fica em `ao_lado`, que ninguém grava nem imprime (31/12/2026).
O número que sobra fora do código lido não é ignorado: `tem_sobra`, `juntos`, `perto` e `parece` o acham, e quem grava recusa e diz o que escrever.
Saída: os códigos com os pedaços, e `escrito`, que é a forma única em que o sistema os grava: 1131.10.301.0016.2110.33903000.01500000. Quem usa: contato/verba_da_compra.py,
contato/dotacao_da_compra.py, contato/complemento_do_pedido.py, contato/previsao_de_recursos.py e contato/leitura_do_termo.py. Como se prova: tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from contato import fonte_do_dinheiro

_S = r"[\s.,:;()\-–—/|_]{0,40}"          # o que separa dois pedaços: ponto, espaço, hífen, barra, a coluna ou a linha da planilha, ou nada
_ROTULO = (r"(?:[óo]rg[ãa]o|unidade|or[çc]ament[áa]ri[ao]|(?:sub-?)?fun[çc][ãa]o|programa|trabalho|funcional|program[áa]tic[ao]|projeto|atividade|a[çc][ãa]o|naturezas?|elementos?|despesas?|c[óo]d(?:igo)?"
           r"|nd|d[aeo])(?![^\W\d_])")
_G = rf"{_S}(?:{_ROTULO}{_S}){{0,6}}"
_NOME_NO_MEIO = r"[^\S\n]{0,3}[-–—(/|:\t\n](?:[^\d\n.;\0]|\.(?=\S)){2,90}?"          # - Atenção básica -, (FMS), ou a coluna do nome
_J = rf"(?:{_G}|{_NOME_NO_MEIO}{_G})"
_P = r"[ .,\-]"
_UNIDADE = (rf"(?P<u>(?P<junta>1[0-3]\d\d)|(?:1{_P}1{_P}?[0-3]\d{_P}\d|1{_P}[0-3]\d{_P}\d|11[0-3]\d{_P}\d|1{_P}1[0-3]\d\d|1{_P}1{_P}[0-3]\d|1[0-3]{_P}\d\d|1{_P}[0-3]\d\d)(?!\d))")          # 1131, 1.13.1, 1.1.13.1, 1113.1, 1.1131: as de Contagem vão de 1011 a 1321
_NATUREZA = r"(?:(?:3[.,\s]?[1-3]|4[.,\s]?[4-6])[.,\s]?(?:[2-7]\d|80|9[0-6])|9999)[.,\s]?\d{2}(?:[^\S\n]{0,3}[.\-–/]?[^\S\n]{0,3}\d{2})?"          # 33903000, 3.3.90.30, 339030-25
_COM_NATUREZA = rf"(?:{_J}(?P<n>{_NATUREZA})(?:(?!\d)|(?=\d{{8}}(?!\d))))"
_MEDIDA = r"(?!\w|[^\S\n]?(?:v|w|a|va|kva|kw|volts?|watts?|amperes?)\b)"
_FONTE = (rf"(?:{_J}(?:fontes?|recursos?|fr|dr|f)(?![^\W\d_])(?:\s+de\s+recursos?)?{_S}(?P<f>\d[^\S\n]\d{{3}}(?!\d)|\d[\d.]*\d){_MEDIDA}"          # - Fonte 1500
          rf"|{_S}(?P<g>\d[12]\d{{6}})(?![\d]|[.,]\d)"          # 01600000, em qualquer coluna, e também em 01600000/2027
          r"%s)")
_FONTE_CURTA = (r"|(?:[.\-–—/|]|[^\S\n]{0,3}[.\-–—/|][^\S\n]{0,3}(?!\d{3,5}[^\S\n]*(?:%|dias|meses|anos|horas)))(?P<h>\d{3,10}(?:\.\d{3,4})*)(?![\d]|[.,/]\d)"          # .1500
                r"|[^\S\n](?P<i>\d{4}(?:\d{4})?)(?=[^\S\n]*(?:[.,;)\n]\D|[.,;)]?$))")          # 33903000 1500, no fim da frase
_RESTO = rf"(?:{_COM_NATUREZA}{_FONTE % _FONTE_CURTA}?|{(_FONTE % '').replace('<f>', '<f2>').replace('<g>', '<g2>')})?"          # sem a natureza, 2110 / 2111 são duas ações, e não uma fonte
_FIM = r"(?!\d|\.\d)"
_ANTES = r"(?<![\w.,])"
_ACAO = r"(?P<a>\d\.?\d{3})"
INTEIRO = re.compile(rf"{_ANTES}{_UNIDADE}{_J}(?P<fu>\d{{2}}){_J}(?P<s>(?!00)\d{{3}}){_J}(?P<p>00\d\d|9999|(?(junta)(?<!\d)\d{{1,3}}(?!\d)|(?!))){_J}{_ACAO}{_RESTO}{_FIM}", re.IGNORECASE)
_FUNCAO = r"(?:0[1-9]|1\d|2[0-8]|99)"
_ENTRE = r"[\s.,\-–/]{1,6}"
SEM_UNIDADE = re.compile(rf"(?<![\w.,/])(?P<fu>{_FUNCAO}){_ENTRE}(?P<s>\d{{3}}){_ENTRE}(?P<p>00\d\d|9999)(?!\d){_J}{_ACAO}(?!\d){_RESTO}{_FIM}", re.IGNORECASE)          # 10.301.0016.2110
CURTO = re.compile(rf"{_ANTES}{_UNIDADE}{_G}(?=[0129]){_ACAO}{_COM_NATUREZA}{_FONTE % _FONTE_CURTA}?{_FIM}", re.IGNORECASE)          # só a unidade, a ação e a natureza
COMECO = re.compile(rf"{_ANTES}(?P<u>1[01]\d\d|12\d\d|13\d\d)\.(?P<fu>\d{{2}})\.(?P<s>\d{{3}})(?:\.(?P<p>\d{{4}}))?(?!/\d){_FIM}")          # quem só sabe o começo
# o de fora de Contagem, ou com outro número de algarismos: pelo menos seis números separados por ponto
DE_FORA = re.compile(r"\b\d{1,4}(?:\.\d{1,8}){5,}(?:\s*[-–/]\s*(?:fonte\s*:?\s*)?\d[\d.]*\d)*", re.IGNORECASE)
ESCREVA = ("Escreva a dotação só com números e pontos, por exemplo 1131.10.301.0016.2110.33903000.01500000: unidade, função, subfunção, programa, ação, natureza da despesa e fonte. "
           "Tire as palavras e os outros números do meio")
# o número que não é da dotação, na mesma frase dela: o dia, o valor, o prazo e o ano, e depois o número da lei ou do processo e a quantidade. Cada um tem a forma dele, e nenhum pode comer um pedaço do
# código: a palavra ano, mês, dias ou horas logo depois do código apagava o código inteiro, e o papel saía com duas verbas (quarta conferência, 31/12/2026)
_NAO_E_NATUREZA = (r"(?<!\d{6}-)(?<!\.\d\d-)(?<!\D(?:3[1-3]|4[4-6])\d\d[ .,/\-])(?<!\D(?:3[1-3]|4[4-6])[ .,/\-]\d\d[ .,/\-])"
                   r"(?<!\D[34][ .,/\-]\d[ .,/\-]\d\d[ .,/\-])")          # o 30 de 3 3 90 30, e o 25 de 339030-25
_MUITOS = r"(?:dias|meses|anos|horas|dia\(s\)|m[eê]s\(es\)|ano\(s\)|hora\(s\))(?!\w)"
_NA_LINHA = r"(?:[^\S\n]*(?:\([^()\d\n]*\)[^\S\n]*)?|[^\S\n]*(?:\([^()\d\n]*\)[^\S\n]*)?\n[^\S\n]*(?=(?-i:[a-z])))"          # a linha só quebra no meio do prazo quando a de baixo continua a frase
_PRAZO = (rf"(?<![\w.])(?<!\d,){_NAO_E_NATUREZA}(?:(?P<prazo>\d{{1,3}}(?:\.\d{{3}})+|\d{{1,5}})(?:[.,]\d{{1,2}})?{_NA_LINHA}(?:%|por\s+cento\b|{_MUITOS})"
          rf"|0?[01](?:,\d+)?{_NA_LINHA}(?:dia|m[eê]s|ano|hora)\b)")          # 30 dias, 12 (doze) meses, 1.000 horas, 1 ano. "2111 ano corrente" não é prazo
_MEDIDAS = (
    r"(?<![\w./])\d{1,2}/\d{1,2}/(?:\d{2}|[12]\d{3})(?![\w/])"
    rf"|(?<![\w.]){_NAO_E_NATUREZA}\d{{1,2}}º?\s+de\s+(?:janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b"
    r"|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|R\$\s*(?:\d{1,3}(?:\.\d{3})+|\d{1,12})(?:[.,]\d{1,2})?(?!\d|[.,/-]\d)"
    rf"|{_PRAZO}"
    r"|\b(?:exerc[ií]cios?(?:\s+financeiros?)?|or[çc]amentos?|anos?|janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)(?:\s+de)?\s+20\d\d(?:\s*(?:,|e|a)\s*20\d\d)*\b(?!\.\d)")
_DO_CODIGO = re.compile(r"(?:\d|(?<![^\W\d_])(?:a[çc][ãa]o|atividade|naturezas?|elementos?|fontes?|recursos?|fr|f))[\s.:(\-–—/|]{0,6}$", re.IGNORECASE)          # o que vem logo antes de um pedaço do código
_DO_TEMPO_E_DO_VALOR = re.compile(_MEDIDAS, re.IGNORECASE)
_DE_OUTRA_COISA = re.compile(
    _MEDIDAS + r"|\b(?:lei(?:\s+complementar|\s+or[çc]ament[áa]ria(?:\s+anual)?)?|reserva|empenho|decreto|portaria|artigos?|arts?\.|cl[aá]usulas?|processo|protocolo|contrato|edital|parecer|of[ií]cio|sei|item|itens|preg[aã]o|anexo)\s+(?:[A-Z]{2,4}(?:/[A-Z]{2,4})*\s+)?(?:n[º°o.]{1,2}\s*)?(?!1[0-3]\d\d\.\d\d\.\d{3}\.\d)\d[\d./-]*|\bPED-\d{4}-\w+"
    r"|(?<![\w.,/:-])(?<!fonte )(?<!ficha )(?<!digo )(?<!zida )(?<!zido )\d{1,3}(?=[^\S\n][a-zà-ÿ]{4,})(?![^\S\n](?:fonte|ficha|recurso|projeto|programa|natureza|elemento))", re.IGNORECASE)          # PED-2026-339015 é o número do pedido
_NUMERO = re.compile(r"\d(?:[\d.]*\d)?")
_NOME = (r"(?:(?:naturezas?|elementos?)(?:\s+d[ae]\s+despesa)?|nd|fontes?(?:\s+de\s+recursos?)?|fr|f|c[óo]d(?:igo)?|reduzid[ao]|ficha|projeto|atividade|a[çc][ãa]o|programa|unidade)\b[^\w\n]{0,4}"
         r"(?P<n>\d[\d.]*\d)(?!\w|[^\S\n][a-z]{1,3}\b)")
_COM_NOME = re.compile(rf"\b{_NOME}|(?<![\w.,/-])(?P<m>{_NATUREZA})(?!\w|[.,/-]\w)", re.IGNORECASE)          # Fonte: 1500, e o número com cara de natureza da despesa
_LINHA_DE_BAIXO = re.compile(rf"[^\n]*\n{{1,2}}[^\S\n]*(?:[-–•*][^\S\n]*)?{_NOME}", re.IGNORECASE)          # o código numa linha, e "Natureza: 33903000" na de baixo
_PERTO = 300          # letras em volta do código: o que passa disso fala de outra coisa
_FIM_DA_FRASE = re.compile(r"\n|[.!?]\s+(?=[A-ZÀ-Ý])")
_LOGO_ANTES = re.compile(r"(?<![\w.,])\d[\d.]*\d[^\w\n]{0,4}$")
_L = r"[^\S\n]{0,3}[.\-–—/|]?[^\S\n]{0,3}"
_QUASE = re.compile(rf"{_ANTES}\d{{4}}{_L}\d{{2}}{_L}\d{{3}}[^\w\n]{{1,4}}\d[\d.\-–/ ]*")          # quatro pedaços ou mais que ninguém leu
_QUASE_SEM = re.compile(rf"(?<![\w.,/]){_FUNCAO}[^\w\n]{{1,4}}\d{{3}}[^\w\n]{{1,4}}\d{{1,4}}[^\w\n]{{1,4}}\d\.?\d{{3}}(?!\d)|{_ANTES}1[0-3]\d\d\.[0-29]\d{{3}}(?![\d/]|[.,]\d)")          # o mesmo sem a unidade, e só a unidade e a ação
_QUASE_CURTO = re.compile(rf"{_ANTES}\d{{4}}(?:[^\w\n]{{1,4}}\d{{2,8}}){{2,}}")
NATUREZAS = {"339030": "material de consumo", "339032": "material para distribuição gratuita", "339039": "serviços de empresa", "339040": "serviços de tecnologia",
             "449052": "equipamento e material permanente", "449051": "obra", "339036": "serviços de pessoa física", "339033": "passagens"}
PEDACOS = ("unidade", "funcao", "subfuncao", "programa", "acao", "natureza", "fonte")


def _so_a_fonte(fonte: str) -> str:
    """1500, 01500000 e 1.500.000 são a mesma fonte, e 150 e 15000 são outras."""
    numeros = re.sub(r"\D", "", fonte).lstrip("0")
    return numeros[:4] if len(numeros) == 7 and numeros.endswith("000") else numeros


@dataclass(frozen=True)
class Codigo:
    """`texto` é o que está escrito, e os pedaços são o que ele quer dizer, na forma da lei do orçamento. O código de fora traz só `outro`."""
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
    ao_lado: str = ""          # o número que estava no lugar da fonte e não é fonte nenhuma: o ano, o telefone, a ficha

    @property
    def fim(self) -> int:
        return self.inicio + len(self.texto)

    @property
    def pedacos(self) -> tuple[str, ...]:
        return (*(getattr(self, k) for k in PEDACOS[:-1]), _so_a_fonte(self.fonte or self.ao_lado), self.outro)

    @property
    def escrito(self) -> str:
        """A forma única em que o sistema grava e imprime o código, venha ele como vier."""
        if self.outro:
            return self.texto
        inteiro = ".".join(p for k in PEDACOS[:-1] if (p := getattr(self, k)))
        return inteiro + (f"{'.' if self.natureza else ' - Fonte '}{self.fonte}" if self.fonte else "")

    @property
    def com_nome(self) -> bool:
        """Se há palavra da pessoa no meio dos pedaços, como o nome da ação."""
        return bool(re.search(r"[^\W\d_]{2}", _SO_ROTULOS.sub("", self.texto)))

    def _mesmo_elemento(self, outro: Codigo) -> bool:
        """339030-25 é 33903000 com o subelemento, que a lei do orçamento não diz. 339030-25 e 339030-15 são diferentes."""
        a, b = self.natureza, outro.natureza
        return a == b or bool(a and b and a[:6] == b[:6] and "00" in (a[6:], b[6:]))

    def igual(self, outro: Codigo) -> bool:
        """Os mesmos pedaços. A unidade que um dos dois não diz não conta: na lei do orçamento cada ação é de uma unidade só."""
        a, b = self.pedacos, outro.pedacos
        return a == b or bool(a[1:] == b[1:] and self.programa and self.acao and not (self.unidade and outro.unidade))

    def fala_da_mesma(self, outro: Codigo) -> bool:
        """Se um é o outro escrito com menos pedaços: 1131.10.301.0016.2110 e 1131.10.301.0016.2110.33903025, Fonte 1500."""
        os_dois = [(a, a if n == 5 and self._mesmo_elemento(outro) else b) for n, (a, b) in enumerate(zip(self.pedacos, outro.pedacos, strict=True)) if a and b]
        curto = min((self, outro), key=lambda c: sum(map(bool, c.pedacos)))
        return bool(os_dois) and all(a == b for a, b in os_dois) and (bool(self.acao and outro.acao) or len(os_dois) == sum(map(bool, curto.pedacos)))


_SO_ROTULOS = re.compile(rf"(?<![^\W\d_])(?:{_ROTULO}|(?:fontes?|fr|dr|recursos?)(?![^\W\d_]))", re.IGNORECASE)


def _com_os_pedacos(texto: str, m: re.Match[str]) -> Codigo:
    g = {k: re.sub(r"\D", "", v or "") for k, v in m.groupdict().items()}
    do = lambda *nomes: next((g[k] for k in nomes if g.get(k)), "")  # noqa: E731
    fim = m.end()
    if texto.count("(", m.start(), fim) > texto.count(")", m.start(), fim) and texto.startswith(")", fim):          # (Fonte 1500) sai inteiro
        fim += 1
    numero = do("f", "g", "h", "i", "f2", "g2")
    fonte = fonte_do_dinheiro.oficial(numero)
    return Codigo(texto[m.start():fim], m.start(), do("u")[-4:], do("fu"), do("s"), do("p").zfill(4) if do("p") else "", do("a"), do("n").ljust(8, "0") if do("n") else "", fonte,
                  ao_lado="" if fonte else numero)


def _apagar(padrao: re.Pattern[str], texto: str, por: str) -> str:
    """O texto sem os números que não são da dotação, do mesmo tamanho. O número de quatro algarismos ou mais que vem encostado no código, ou depois do nome de um pedaço, não é prazo: em
    1131 10 301 0016 2111 dias de entrega, 2111 é a ação."""
    def troca(m: re.Match[str]) -> str:
        do_codigo = len(re.sub(r"\D", "", m["prazo"] or "")) >= 4 and _DO_CODIGO.search(texto[max(0, m.start() - 20):m.start()])
        return m[0] if do_codigo else por * len(m[0])
    return padrao.sub(troca, texto)


def achar(texto: str) -> Iterator[Codigo]:
    """Cada código do texto, na ordem. No mesmo lugar vale a leitura mais comprida, e a de Contagem antes da de fora. O dia, o valor, o prazo e o ano nunca são um pedaço."""
    texto, fim = texto or "", 0
    limpo = _apagar(_DO_TEMPO_E_DO_VALOR, texto, "\0")
    lidos = [(m.start(), n == 4, -m.end(), n, m) for n, padrao in enumerate((INTEIRO, SEM_UNIDADE, CURTO, COMECO, DE_FORA)) for m in padrao.finditer(limpo)]
    for inicio, _, _, n, m in sorted(lidos, key=lambda x: x[:4]):
        if inicio >= fim:
            lido = Codigo(m[0], inicio, outro=re.sub(r"\D", "", m[0])) if n == 4 else _com_os_pedacos(texto, m)
            fim = lido.fim
            yield lido


def ler(codigo: str) -> Codigo | None:
    """O primeiro código escrito em `codigo`."""
    return next(achar(codigo), None)


def na_forma_unica(codigo: str) -> str:
    """O código como o sistema o grava, ou o texto como veio quando não há código nele."""
    lido = ler(codigo)
    return lido.escrito if lido else codigo


def iguais(a: str, b: str) -> bool:
    """Se os dois dizem a mesma dotação, com os mesmos pedaços, em qualquer escrita."""
    x, y = ler(a), ler(b)
    return a == b or bool(x and y and x.igual(y))


def mesma(a: str, b: str) -> bool:
    x, y = ler(a), ler(b)
    return a == b or bool(x and y and x.fala_da_mesma(y))


def codigos(texto: str) -> list[str]:
    """Os códigos do texto, na ordem, uma vez cada um e já na forma única."""
    saem: list[Codigo] = []
    for c in achar(texto):
        if (ja := next((n for n, x in enumerate(saem) if x.igual(c)), None)) is None:
            saem.append(c)
        elif not saem[ja].unidade:          # o mesmo código escrito também com a unidade
            saem[ja] = c
    return list(dict.fromkeys(c.escrito for c in saem))


def _sem_os_codigos(texto: str) -> str:
    """O texto com espaços no lugar de cada código, do mesmo tamanho."""
    saida, fim = [], 0
    for c in achar(texto):
        saida += [texto[fim:c.inicio], " " * len(c.texto)]
        fim = c.fim
    return "".join([*saida, texto[fim:]])


def _so_o_que_pode_ser(texto: str) -> str:
    return _apagar(_DE_OUTRA_COISA, _sem_os_codigos(texto), " ")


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
    achados = [re.sub(r"\D", "", m[0]) for p in ((_QUASE, _QUASE_SEM, _QUASE_CURTO, _COM_NOME) if saiu_um else (_QUASE, _QUASE_SEM)) for m in p.finditer(limpo)]
    return Counter(n for n in achados if len(n) >= 3)


def numeros(texto: str) -> Counter[str]:
    """Os números que podem ser um pedaço de dotação, estejam onde estiverem."""
    return Counter(re.sub(r"\D", "", m[0]) for m in _NUMERO.finditer(_so_o_que_pode_ser(texto)))
