"""Onde um documento pode começar dentro de um arquivo da compra (25/12/2026).

Para que serve: o PDF da compra traz vários documentos em seguida, e quem o corta (contato/partes_do_documento_da_compra.py) precisa saber em que linhas pode
cortar. O título ajuda a achar a borda e não decide que documento é: quem decide são os assuntos do trecho (contato/assuntos_do_documento.py).
O que consome: as páginas do texto de um arquivo.
O que devolve: a leitura do arquivo e as bordas possíveis, cada uma com a força do sinal, de 0 a uns 10. Os sinais são estes:
- o título: "ANEXO II - TERMO DE REFERÊNCIA", "APÊNDICE DO ANEXO I", "ESTUDO TÉCNICO PRELIMINAR", o número da compra no alto do edital.
- a numeração das seções que volta ao 1 depois de ter passado do 3.
- o contador de páginas que volta ao 1 ("1 de 12").
- a página que vem depois das assinaturas e abre com um título ou com a seção 1.
- o nome do arquivo que o juntador de PDF deixa no alto da página ("[ETP_v2.pdf]").
O alto de toda página também é borda possível, com força zero. A numeração que continua a de antes desfaz o título, e a lista de anexos do edital, o sumário e
a citação de um anexo numa frase não são título.
Quem usa: contato/partes_do_documento_da_compra.py.
Como se prova: tests/test_partes_do_documento_da_compra.py, e o gabarito das compras inteiro com scripts/gabarito_da_separacao.py mede.
"""
from __future__ import annotations

import bisect
import functools
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from contato.assuntos_do_documento import (
    ANEXO,
    ATA_DE_REGISTRO_DE_PRECOS,
    COM_ASSUNTOS,
    EDITAL,
    ESTUDO_TECNICO,
    MINUTA_DE_CONTRATO,
    TERMO_DE_REFERENCIA,
    dobra,
)
from contato.porta_do_cpf import corta_sem_cpf

Secao = tuple[int, ...]           # "4.1.2" vira (4, 1, 2)

FRACAO_DO_CABECALHO = 0.30        # a linha em 30% ou mais das páginas é cabeçalho ou rodapé
MINIMO_DE_PAGINAS_PARA_CABECALHO = 4
LINHA_COMPRIDA = 400              # o PDF que devolve a página numa linha só: ela é partida nos títulos e nas seções
LETRAS_DO_ALTO = 60               # o que pode haver acima do título para ele estar no alto da página, fora o timbre
LETRAS_DO_ALTO_DA_PRIMEIRA = 600  # na primeira página do arquivo o título vem depois do nome do órgão, do processo e do objeto
LETRAS_DA_FOLHA_DE_ROSTO = 300
LETRAS_DO_TIMBRE = 160
LETRAS_DE_UMA_PAGINA_CHEIA = 8_000  # o arquivo que não é PDF vem todo numa página, e o título repetido lá embaixo é de outro documento
FRACAO_DO_TIMBRE = 0.25
MAXIMO_DO_TITULO = 160
FRACAO_DE_MAIUSCULAS = 0.7
MAIOR_SECAO = 40                  # "44 PROCESSO DE DISPENSA" não é a seção 44

# ---------- os nomes dos documentos

_NUMERAL = r"(?:[ivxlc|]+|\d+|unico)(?:-[a-z\d])?(?:\.[ivxlc\d]+)*"
_ESPECIE = r"anexo|apendice|apenso|adendo|encarte"
_DONO = (r"edital|aviso|termo de referencia|tr\b|projeto basico|(?:minuta (?:d[eo] )?)?contrato|ata(?: de registro de precos?)?|estudos? tecnicos? preliminar(?:es)?|etp\b")
_SEPARADORES = r"[-–\u2014:.)(\"“]"
_ANEXO = re.compile(rf"^(?:do )?(?:{_ESPECIE})(?:\s*(?P<num>{_NUMERAL})(?![a-z\d]))?(?:\s*[-–\u2014:.)(]*\s*(?:d[oa]s?|ao?s?)\s+(?P<dono>{_DONO}|anexo {_NUMERAL})"
                    rf"(?=\s*(?:$|{_SEPARADORES})))?\s*{_SEPARADORES}*\s*(?P<nome>.*)$")
_COMECO_DE_ANEXO = ("anexo", "do anexo", "apendice", "apenso", "adendo", "encarte")
_ANEXO_PARTIDO = re.compile(rf"^(?:do )?(?:{_ESPECIE})\b.{{0,12}}\b(?:d[oa]s?|ao?)$")          # "ANEXO I DO", e a linha de baixo diz de quem
_ANEXO_DO_PROPRIO = re.compile(r"[-–\u2014:]\s*d[oa]s?\s*$")                                    # "ANEXO I - DO TERMO DE REFERÊNCIA" é o termo

_NOME_DO_ESTUDO = (r"(?:minuta d[eo] )?(?:etp\b\s*[-–:]?\s*)?estudos? tecnicos? preliminar(?:es)?\b|etp\b(?!\s*n\W*n)|"
                   r"(?:termo de referencia|projeto basico)\W+(?:etp\W+)?estudos? tecnicos? preliminar")
_NOME_DO_TERMO = r"(?:minuta d[eo] )?(?:termo de referencia|projeto basico)\b"
_NOME_DA_ATA = r"(?:minuta (?:d[ea]s? )?)?ata (?:de |do sistema de )?registro de precos?\b"
_NOME_DO_CONTRATO = (r"minuta\s+(?:d[eoa]s?\s+)?(?:termo\s+(?:de\s+)?)?(?:contrat|credenciament|instrumento)\w*|minuta contrat\w*|"
                     r"(?:termo de )?contrato (?:administrativo\b|n[uo.º° ])|instrumento (?:contratual|particular)|contrato$")
_NOME_DO_EDITAL = (r"(?:minuta (?:d[eo]s? )?)?(?:edital\b|aviso (?:de |da )?(?:dispensa|contratacao|licitacao|edital|credenciamento|chamamento))|retificacao d[eo] edital|"
                   r"(?:pregao|concorrencia|dispensa|inexigibilidade|credenciamento|chamamento|chamada publica|leilao)\b.{0,40}(?:n[uo.º°]|\d)|"
                   r"(?:pregao|concorrencia|dispensa)(?: eletronic[oa])?$|preambulo\b|processo (?:licitatorio|administrativo|de (?:dispensa|compra|contratacao))\b.{0,30}\d")
# Os papéis do processo que vêm soltos no arquivo, e os modelos que vêm como anexo
_PAPEL_SOLTO = (r"minuta d[aeo]s? (?!edital)|mapa de (?:gerenciamento de )?risco|relacao de itens|recibo de|parecer\b|despacho$|documento de (?:formalizacao|oficializacao)|"
                r"termo de (?:ciencia|recebimento|compromisso|vistoria|designacao|ratificacao|homologacao|adesao)|autorizacao d|errata\b|nota tecnica\b|preco medio|"
                r"(?:mapa|quadro) comparativo|orcamento de venda|cotacao de precos?\b")
_PAPEL = _PAPEL_SOLTO + r"|modelo d|declarac|proposta (?:comercial|de prec)|procuracao|carta de|planilha|matriz de (?:gerenciamento de )?(?:risco|aloca|responsab)|cronograma|memorial descritivo"
_NOMES = tuple((tipo, re.compile(f"^(?:{padrao})")) for tipo, padrao in (
    (ESTUDO_TECNICO, _NOME_DO_ESTUDO), (TERMO_DE_REFERENCIA, _NOME_DO_TERMO), (ATA_DE_REGISTRO_DE_PRECOS, _NOME_DA_ATA), (MINUTA_DE_CONTRATO, _NOME_DO_CONTRATO),
    (ANEXO, _PAPEL), (EDITAL, _NOME_DO_EDITAL)))
_E_DO_EDITAL = _NOMES[-1][1]
_E_PAPEL_SOLTO = re.compile(f"^(?:{_PAPEL_SOLTO})")
# "CONTRATO Nº 026/2025" e "ATA DE REGISTRO DE PREÇO N° 011/2025" são de outros órgãos, na pesquisa de preço. A minuta traz o número em branco
_NUMERADO = re.compile(r"(?:contrato|ata de registro de precos?)\b[^\d_x]{0,30}\d{1,4}\s*[/.]\s*\d{2,4}")
# A leitura por imagem cola o logotipo ao título: "és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO"
_TITULO_COLADO = (re.compile(r"^(?P<antes>.{1,40}?)\b(?P<titulo>(?:TERMO DE REFER[EÊ]NCIA|PROJETO B[AÁ]SICO|ESTUDOS? T[EÉ]CNICOS? PRELIMINAR(?:ES)?).*)$"),
                  re.compile(r"^(?P<antes>.{1,40}?)\b(?P<titulo>ANEXO\s+[IVXL\d]+\s*[-–\u2014:]\s*[A-ZÀ-Ý].*)$"))
_ITEM_DE_LISTA = re.compile(r"^\W*\d|^\W*(?:[A-Za-z]|[IVX]+)\s*[).–-]\s*$")                      # "C) ANEXO III - MINUTA" é item, e não logotipo
_NOME_DE_ARQUIVO = re.compile(r"^\[?[^\[\]]{3,120}\.(?:pdf|docx?|odt|xlsx?)\]?$", re.IGNORECASE)
# A quem o modelo de proposta é dirigido ("À Prefeitura do Município de Contagem"): às vezes ele vem sem título
_DESTINATARIO = re.compile(r"^(?:À|A|AO|Ao)\s+(?i:prefeitura|munic[ií]pio|secretaria|funda[cç][aã]o|autarquia|comiss[aã]o|c[aâ]mara|(?:sr|senhor|ilm|exm)[a-z.()]*\s|pregoeir)[^.]*$")
_TITULO_DE_TIPO = re.compile(r"^(?:anexo|apendice|apenso)\b|^(?:termo de referencia|projeto basico|estudos? tecnicos? preliminar)")

# ---------- as linhas

_QUEBRA_DA_LINHA_COMPRIDA = re.compile(r"\s(?=(?:ANEXO\s+[IVXL\d]+\b|AP[EÊ]NDICE\b|APENSO\b|MINUTA D|TERMO DE REFER[EÊ]NCIA\b|ESTUDO T[EÉ]CNICO PRELIMINAR\b|EDITAL D|AVISO D|"
                                       r"PREG[AÃ]O ELETR|\d{1,2}(?:\.\d{1,3}){0,3}\s*[.)–-]?\s+[A-ZÀ-Ý]))|"
                                       # as palavras vêm coladas: "SETOR ADMINISTRATIVOTERMO DE REFERÊNCIACONTRATAÇÃO DE EMPRESA"
                                       r"(?<=[A-ZÀ-Ý])(?=(?:TERMO DE REFER[EÊ]NCIA|ESTUDO T[EÉ]CNICO PRELIMINAR)(?:[A-ZÀ-Ý]|\s*$))|(?<=TERMO DE REFER[EÊ]NCIA)(?=[A-ZÀ-Ý]{3})|"
                                       r"(?<=ESTUDO T[EÉ]CNICO PRELIMINAR)(?=[A-ZÀ-Ý]{3})")
_PREFIXO_DE_PAGINA = re.compile(r"^p[aá]gina\s*\d+\s*(?:de\s*\d+)?\s*", re.IGNORECASE)
_DIGITOS = re.compile(r"\d+")
# O que o alto da página traz antes do título: o órgão, a secretaria, o endereço e as marcas do formulário
_TIMBRE = re.compile(r"^\W*(?:(?:prefeitura|municipio|camara|governo|estado|secretaria|subsecretaria|superintendencia|diretoria|departamento|coordenadoria|coordenacao|gerencia|"
                     r"gabinete|fundo|fundacao|autarquia|ministerio|universidade|instituto|unidade|folha|pagina|pag\b|fls?\b|completo|simplificado|www|https?|rua|avenida|praca|fone|"
                     r"telefone|tel|cep|e-?mail|cnpj|servico publico|poder|republica|tribunal|processo n|proc\b|uasg)\b|av\.|\d+\s*(?:/|de)\s*\d+$)")
_FORMULARIO = re.compile(r"\bunidade (?:solicitante|requisitante)\b|\bidentificacao d[oa] (?:termo|estudo|area)\b|^(?:tr|etp|dfd) n")
_NUMERO_DO_FORMULARIO = re.compile(r"^(?:tr|etp|dfd) n")
LINHAS_DO_FORMULARIO = 12
_ASSINATURA = re.compile(r"matr[ií]?cula|\bmat\b\.?:?|secretari[oa]\b|ordenador|assinad[oa]|assinatura|prefeit[oa] municipal|presidente|diretor|superintendente|pregoeir|"
                         r"agente de contratacao|__/__|_{8,}|\bde 20\d\d\.?$|^data\b|autoridade competente|gestor|fiscal|engenheir|crea\b|servidor|equipe de")
# As últimas linhas de um documento, quando sobram no alto da página seguinte: a aprovação, a assinatura, a data e o resto de uma tabela
_ULTIMAS_LINHAS = re.compile(r"^(?:[2-9]|[1-9]\d)\s*[.–-]\s*(?!anexo)[a-z]|\bmatricula\b|\bordenador|^data\s*:|^\W*(?:sub)?secretari[oa] (?:municipal|d[eoa])\b|procurador|"
                             r"\bcomissao de\b|\blote \d|_{8,}|__/__")
_CABECA_DA_TABELA = re.compile(r"\b(?:item|itens|descricao|quant\w*|qtd\w*|unidade|unid|medida|valor|codigo|catmat|especificacao|marca)\b")
_RISCO = re.compile(r"[_\-\s]{8,}")
_DEIXAM_A_FRASE_ABERTA = frozenset(
    ["de", "do", "da", "dos", "das", "o", "a", "os", "as", "com", "ao", "aos", "no", "na", "nos", "nas", "pelo", "pela", "conforme", "segundo", "neste", "nesse", "deste", "desse", "este", "esse", "e", "ou", "em", "por", "para", "seu", "sua", "um", "uma", "que", "se", "nesta", "nessa", "desta", "dessa", "esta", "essa", "constante", "constantes", "presente", "referido", "item", "itens"])
_CITACAO = re.compile(r"(?:(?:n|d)?est[ea]s?|(?:n|d)?ess[ea]s?|d[oa]s? (?:presente|portaria|lei|instrucao|decreto|resolucao|in\b|norma|edital|contrato|termo de referencia))\b")
_CABECALHO_DE_LISTA = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s*)?(?:(?:d[oa]s?|lista de|relacao de)\s+)?anexos\s*:?$")
_CONTADOR = re.compile(r"(?:^|\D)(\d{1,3})\s*(?:/|de)\s*(\d{1,3})\W{0,3}$", re.IGNORECASE)
MAXIMO_DO_CONTADOR = 600
_PALAVRA = re.compile(r"[a-z]{4,}")

# ---------- as seções

_SECAO = re.compile(r"^\W{0,2}(\d{1,2})((?:\s?[.,]\s?\d{1,3}){0,4})\s*[.)°º–\u2014:-]*\s*[-–]?\s*(?=[A-ZÀ-Ý“\"(])")
_SECAO_SIMPLES = re.compile(r"^\W{0,2}\d{1,2}\s*[.)–\u2014:-]|^\W{0,2}\d{1,2}\s+[A-ZÀ-Ý]{3}")
_SEM_PONTO = re.compile(r"^\W{0,2}\d{1,2}\s+[A-ZÀ-Ý]")                                           # pode ser o número da página colado ao texto
_LINHA_DE_TABELA = re.compile(r"^\W{0,2}\d{1,2}(?:[.,]\d{1,3})?\s*[-–.]?\s*(?:cota|lote|item|un|und|unid|unidades?|pc|pct|pacotes?|cx|caixas?|kg|quilo(?:grama)?s?|gramas?|ml|mililitros?|"
                              r"m2|m3|m|metros?|hora|horas|h|mes|meses|diaria|litros?|serv|sv|par|jogo|kit|rolo|frascos?|sim|nao|r\$)\b")
# Por onde um termo, um estudo ou um edital começa. A planilha e a lista de especificações também começam do 1, mas não por aí
_ABERTURA = re.compile(r"^\W{0,2}\d{1,2}(?:\s?[.,]\s?\d{1,2})?\s*[.)°º–\u2014:-]*\s*[-–]?\s*(?:d[aeo]s? )?(?:objet|condicoes gerais|introducao|identificacao|informacoes|definic|"
                       r"descricao d[aeo] (?:necessidade|objeto|problema|solucao)|descricao sucinta|justificativa|disposicoes|preambulo|necessidade|apresentacao|finalidade|area requisitante|"
                       r"unidade (?:requisitante|solicitante)|orgao|setor requisitante|dados|fundamentacao|especificac|clausula primeira|generalidades)")

_HABILITACAO_JURIDICA = re.compile(r"^(?:1\s*[.)–-]?\s*)?habilitacao juridica\s*:?$")


@dataclass(slots=True)
class Borda:
    """Uma linha em que um documento pode começar."""
    pagina: int                   # de 0
    linha: int                    # a posição da linha na Leitura, de 0
    forca: float = 0.0
    tipo: str | None = None       # o documento que o título diz
    titulo: str | None = None
    sinal: str = "página"         # anexo, nome, logotipo, arquivo, destinatário, numeração ou página
    no_alto: bool = True          # está no alto da página, ou só com o timbre acima
    na_secao_1: bool = False      # a numeração volta ao 1 ali
    recontagem: bool = False      # o contador de páginas volta ao 1 ali
    numeral: str | None = None    # o do anexo
    dono: str | None = None       # de que documento o anexo é, quando o título diz ("ANEXO I DO TERMO DE REFERÊNCIA")
    corta: bool = False           # há texto do documento anterior acima dela, e a página é dividida ali


def linhas_e_lugares(pagina: str) -> list[tuple[str, int]]:
    """As linhas da página, limpas, e a posição de cada uma no texto da página, para cortar a página no título."""
    pedacos, lugar = [], 0
    for bruta in pagina.split("\n"):
        inicio = 0
        if len(bruta) > LINHA_COMPRIDA:
            for quebra in _QUEBRA_DA_LINHA_COMPRIDA.finditer(bruta):
                if quebra.end() - inicio >= 3:
                    pedacos.append((bruta[inicio:quebra.start()], lugar + inicio))
                    inicio = quebra.end()
        pedacos.append((bruta[inicio:], lugar + inicio))
        lugar += len(bruta) + 1
    limpas = ((_PREFIXO_DE_PAGINA.sub("", " ".join(pedaco.split())), onde) for pedaco, onde in pedacos)
    return [(linha, onde) for linha, onde in limpas if len(linha) >= 3]


@functools.lru_cache(maxsize=32768)
def _sem_numeros(linha: str) -> str:
    """A linha sem acento, com cada número trocado por #: a mesma no cabeçalho de todas as páginas."""
    return _DIGITOS.sub("#", dobra(linha))


def _cabecalhos(paginas: list[list[tuple[str, int]]]) -> set[str]:
    """As linhas que se repetem em 30% ou mais das páginas. Só existem em documento de 4 páginas ou mais. O título de um documento que se repete só num pedaço
    do arquivo não é cabeçalho: num arquivo com o estudo nas páginas 1 a 5 e o termo nas 7 a 14, ele abre a parte."""
    total = len(paginas)
    if total < MINIMO_DE_PAGINAS_PARA_CABECALHO:
        return set()
    por_pagina = [{_sem_numeros(linha) for linha, _ in linhas} for linhas in paginas]
    vezes = Counter(chave for chaves in por_pagina for chave in chaves)
    return {chave for chave, n in vezes.items() if n >= max(3, FRACAO_DO_CABECALHO * total) and not (
        _TITULO_DE_TIPO.match(chave) and not (chave in por_pagina[0] and chave in por_pagina[-1]))}


def contadores_de_pagina(paginas: list[str]) -> list[tuple[int, int] | None]:
    """O contador de cada página ("3/12", "Página 3 de 12") quando ele anda junto com as páginas: o mesmo total, e o número subindo de um em um em 3 páginas ou
    mais. O "2/3" solto de uma tabela não anda."""
    achados: dict[tuple[int, int], dict[int, int]] = defaultdict(dict)
    for pagina, texto in enumerate(paginas):
        linhas = [linha for linha in (" ".join(l.split()) for l in texto.split("\n")) if linha]
        for linha in linhas[:10] + linhas[-5:]:
            casou = _CONTADOR.search(linha[-24:])
            if casou and 1 <= int(casou[1]) <= int(casou[2]) <= MAXIMO_DO_CONTADOR and int(casou[2]) > 1:
                achados[int(casou[2]), pagina - int(casou[1])][pagina] = int(casou[1])
    contadores: list[tuple[int, int] | None] = [None] * len(paginas)
    for (total, _), numeros in sorted(achados.items(), key=lambda item: len(item[1])):
        if len(numeros) >= 3 or len(numeros) == total:
            for pagina, numero in numeros.items():
                contadores[pagina] = (numero, total)
    return contadores


def _secao(linha: str, dobrada: str) -> Secao | None:
    """A seção numerada que a linha abre. A linha de tabela e a do sumário não abrem nenhuma."""
    casou = _SECAO.match(linha)
    if not casou or "...." in linha or _LINHA_DE_TABELA.match(dobrada) or not casou[2] and not _SECAO_SIMPLES.match(linha):
        return None
    numero = int(casou[1])
    return (numero, *(int(n) for n in _DIGITOS.findall(casou[2]))) if 1 <= numero <= MAIOR_SECAO else None


def fracao_de_maiusculas(texto: str) -> float:
    letras = [c for c in texto if c.isalpha()]
    return sum(c.isupper() for c in letras) / len(letras) if letras else 0.0


def _deixa_a_frase_aberta(linha: str) -> bool:
    """A linha acaba em palavra de ligação ("conforme exigido neste"): a frase continua na linha de baixo ou na página seguinte."""
    palavras = dobra(linha).rstrip(" ,").split()
    return bool(palavras) and palavras[-1] in _DEIXAM_A_FRASE_ABERTA


class Leitura:
    """As linhas do arquivo em ordem de leitura, sem cabeçalho e rodapé, com o que as bordas e o corte perguntam delas."""

    def __init__(self, paginas: list[str]) -> None:
        self.contadores = contadores_de_pagina(paginas)
        todas = [linhas_e_lugares(pagina) for pagina in paginas]
        cabecalhos = _cabecalhos(todas)
        self.numero_de_paginas = len(paginas)
        self.pagina_de: list[int] = []
        self.linhas: list[str] = []
        self.lugares: list[int] = []
        for pagina, linhas in enumerate(todas):
            for linha, lugar in linhas:
                if not cabecalhos or _sem_numeros(linha) not in cabecalhos:
                    self.pagina_de.append(pagina)
                    self.linhas.append(linha)
                    self.lugares.append(lugar)
        self.dobradas = [dobra(linha) for linha in self.linhas]
        self.inicio: dict[int, int] = {}
        self.fim: dict[int, int] = {}
        for k, pagina in enumerate(self.pagina_de):
            self.inicio.setdefault(pagina, k)
            self.fim[pagina] = k + 1
        self._le_o_timbre()
        self._le_as_secoes()
        self._le_o_que_esta_acima()

    def _le_o_timbre(self) -> None:
        """O timbre comprido, que o PDF devolve numa linha só com o endereço, só vale quando se repete. O logotipo que a leitura por imagem escreve cada vez de um
        jeito é reconhecido pelas palavras que o alto de três páginas ou mais traz."""
        compridas = Counter(_sem_numeros(d) for d in self.dobradas if LETRAS_DO_TIMBRE < len(d) <= 420)
        self.do_timbre = [bool(_TIMBRE.match(d)) and (len(d) <= LETRAS_DO_TIMBRE or compridas[_sem_numeros(d)] >= 3) for d in self.dobradas]
        vezes = Counter(palavra for pagina, k in self.inicio.items()
                        for palavra in {w for d in self.dobradas[k:min(k + 6, self.fim[pagina])] for w in _PALAVRA.findall(d)})
        self._do_logotipo = {palavra for palavra, n in vezes.items() if n >= 3}
        self._paginas_da_linha = Counter(chave for _, chave in {(pagina, _sem_numeros(d)) for pagina, d in zip(self.pagina_de, self.dobradas, strict=True)})

    def _le_as_secoes(self) -> None:
        self.secoes = [_secao(linha, dobrada) for linha, dobrada in zip(self.linhas, self.dobradas, strict=True)]
        # o número da página colado ao texto passa por seção: ele tem a mesma distância da página em muitas páginas
        soltas = [k for k, secao in enumerate(self.secoes) if secao and len(secao) == 1 and _SEM_PONTO.match(self.linhas[k])]
        por_distancia: dict[int, set[int]] = defaultdict(set)
        for k in soltas:
            por_distancia[self.pagina_de[k] - self.secoes[k][0]].add(self.pagina_de[k])
        de_pagina = {distancia for distancia, onde in por_distancia.items() if len(onde) >= max(4, 0.3 * self.numero_de_paginas)}
        for k in soltas:
            if self.pagina_de[k] - self.secoes[k][0] in de_pagina:
                self.secoes[k] = None
        self._onde_ha_secao = [k for k, secao in enumerate(self.secoes) if secao]

    def _le_o_que_esta_acima(self) -> None:
        """Por linha, as letras acima dela na página sem o timbre e o logotipo, a última marca de formulário acima dela, e se alguma linha acima é resto do documento
        anterior."""
        self.letras_acima = [0] * len(self.linhas)
        self._formulario_acima = [-1] * len(self.linhas)
        self._ultimas_acima = [False] * len(self.linhas)
        self._ha_texto_acima = [False] * len(self.linhas)
        self._fora_do_logotipo = [False] * len(self.linhas)
        self.letras_da_pagina: dict[int, int] = {}
        for pagina, inicio in self.inicio.items():
            letras, no_total, formulario, ultimas, ha_texto, risco = 0, 0, -1, False, False, False
            for k in range(inicio, self.fim[pagina]):
                self.letras_acima[k], self._formulario_acima[k], self._ultimas_acima[k], self._ha_texto_acima[k] = letras, formulario, ultimas, ha_texto
                dobrada = self.dobradas[k]
                if _FORMULARIO.search(dobrada):
                    formulario = k
                if _RISCO.fullmatch(dobrada):
                    risco = True               # sozinho ele enfeita o timbre, e com um nome embaixo é assinatura
                elif not self.do_timbre[k]:
                    ha_texto = True
                    no_total += len(self.linhas[k])
                    ultimas = ultimas or risco or bool(_ULTIMAS_LINHAS.search(dobrada))
                    self._fora_do_logotipo[k] = bool(self.secoes[k]) or len(dobrada) > 100 or not all(palavra in self._do_logotipo for palavra in _PALAVRA.findall(dobrada))
                    if self._fora_do_logotipo[k]:
                        letras += len(self.linhas[k])
            self.letras_da_pagina[pagina] = no_total

    def se_repete(self, k: int) -> bool:
        """A linha está em muitas páginas, mas não em tantas que o arquivo inteiro a tenha como cabeçalho: é o timbre ou o rodapé de um dos documentos."""
        return self._paginas_da_linha[_sem_numeros(self.dobradas[k])] >= max(2, FRACAO_DO_TIMBRE * self.numero_de_paginas)

    def esta_assinado(self, de: int, ate: int) -> bool:
        """Entre as linhas de `de` até antes de `ate` há duas ou mais com cara de assinatura: a matrícula, o cargo, a data, o traço. O nome da secretaria no timbre de um arquivo
        curto, em que a linha repetida ainda não é cabeçalho, não é assinatura."""
        return sum(bool(_ASSINATURA.search(self.dobradas[k])) and not self.se_repete(k) for k in range(de, ate)) >= 2

    def letras_entre(self, de: int, ate: int) -> int:
        """As letras das linhas de `de` até antes de `ate`, sem o timbre."""
        return sum(len(self.linhas[k]) for k in range(de, ate) if not self.do_timbre[k])

    def secoes_antes(self, k: int, quantas: int) -> list[Secao]:
        ate = bisect.bisect_left(self._onde_ha_secao, k)
        return [self.secoes[q] for q in self._onde_ha_secao[max(0, ate - quantas):ate]]

    def secoes_depois(self, k: int, quantas: int, paginas: int) -> list[Secao]:
        de = bisect.bisect_left(self._onde_ha_secao, k)
        return [self.secoes[q] for q in self._onde_ha_secao[de:de + quantas] if self.pagina_de[q] - self.pagina_de[k] <= paginas]

    def numeracao_continua(self, k: int) -> bool:
        """A numeração das seções depois da linha segue a de antes: o documento é o mesmo."""
        antes, depois = self.secoes_antes(k, 3), self.secoes_depois(k, 6, 6)
        if not antes or not depois:
            return False
        ultima, seguinte = antes[-1], depois[0]
        if len(antes) > 1 and ultima[0] == 1 and antes[-2][0] > 3:
            ultima = antes[-2]     # um "1." perdido no meio
        if ultima == (1,) or seguinte <= ultima or seguinte[0] - ultima[0] > 2:
            return False
        if ultima[0] == 1:         # do 1.3 para o 1.4 ou para o 2
            return not any(secao in ((1,), (1, 1)) for secao in depois[:4])
        return not any(secao[0] == 1 and len(secao) <= 2 for secao in depois[:4])

    def linha_anterior(self, k: int) -> tuple[str, bool]:
        """A linha de cima fora do timbre, que pode ter deixado uma frase aberta, e se ela está na mesma página."""
        q = k - 1
        while q >= 0 and self.do_timbre[q]:
            q -= 1
        return (self.linhas[q], self.pagina_de[q] == self.pagina_de[k]) if q >= 0 else ("", False)

    def tem_formulario_acima(self, k: int) -> bool:
        return self._formulario_acima[k] >= 0

    def no_alto(self, k: int) -> bool:
        """A linha está no alto da página: acima dela só há o timbre, ou o cabeçalho do formulário do próprio documento."""
        if 0 <= k - self._formulario_acima[k] <= LINHAS_DO_FORMULARIO and self._formulario_acima[k] >= 0:
            return True
        return self.letras_acima[k] <= (LETRAS_DO_ALTO if self.pagina_de[k] else LETRAS_DO_ALTO_DA_PRIMEIRA)

    def na_tabela_de_itens(self, k: int) -> bool:
        """Acima da linha, na mesma página, está a cabeça de uma tabela de itens ("Item", "Descrição", "Quantidade"): o nome de papel ali é o nome do item."""
        palavras = {palavra for q in range(self.inicio[self.pagina_de[k]], k) for palavra in _CABECA_DA_TABELA.findall(self.dobradas[q])}
        return len(palavras) >= 3 and not palavras.isdisjoint(("item", "itens"))

    def abre_na_secao_1(self, k: int, linhas: int = 4) -> bool:
        """Logo abaixo da linha vem a seção 1 de um documento."""
        for q in range(k + 1, min(self.fim[self.pagina_de[k]], k + 1 + linhas)):
            if self.secoes[q]:
                return self.secoes[q] in ((1,), (1, 1))
        return False

    def sobra_do_anterior(self, k: int) -> bool:
        """O texto acima da linha é o fim do documento anterior, e a página é dividida ali."""
        pagina = self.pagina_de[k]
        inicio = self.inicio[pagina]
        if pagina == 0:
            return not self.no_alto(k)
        if not self._ha_texto_acima[k] or self._formulario_acima[k] >= 0:
            return False
        if self.letras_da_pagina[pagina] <= LETRAS_DA_FOLHA_DE_ROSTO and k >= self.fim[pagina] - 3 and all(
                not self.secoes[q] and fracao_de_maiusculas(self.linhas[q]) >= 0.8 for q in range(inicio, k) if self._fora_do_logotipo[q]):
            return False           # a folha de rosto com o nome do anexo acima do numeral
        antes = next((q for q in range(inicio - 1, -1, -1) if not self.se_repete(q)), None)       # a última linha da página anterior, fora o rodapé
        ultima = self.linhas[antes].rstrip(" ,") if antes is not None else ""
        return (self.letras_acima[k] > LETRAS_DO_ALTO or self._ultimas_acima[k]
                or _deixa_a_frase_aberta(ultima) and len(ultima.split()[-1]) > 1)       # "Secretária de" / "Defesa Social"


# ---------- os títulos

def _tipo_do_nome(dobrado: str) -> str | None:
    return next((tipo for tipo, nome in _NOMES if nome.match(dobrado)), None)


def _tipo_do_dono(dono: str | None) -> str | None:
    if not dono:
        return None
    if dono.startswith(("termo", "tr", "projeto")):
        return TERMO_DE_REFERENCIA
    if dono.startswith(("estudo", "etp")):
        return ESTUDO_TECNICO
    if "contrato" in dono:
        return MINUTA_DE_CONTRATO
    return ATA_DE_REGISTRO_DE_PRECOS if dono.startswith("ata") else None


def _valor_do_numeral(numeral: str) -> int:
    base = re.split(r"[-.]", numeral.replace("|", "i"))[0]
    if base.isdigit():
        return int(base)
    if base == "unico":
        return 1
    valores = [{"i": 1, "l": 1, "v": 5, "x": 10, "c": 100}[letra] for letra in base]       # o "l" é o I da leitura por imagem
    return sum(-v if i + 1 < len(valores) and v < valores[i + 1] else v for i, v in enumerate(valores))


def _linhas_de_anexo(leitura: Leitura) -> dict[int, tuple[re.Match[str], int]]:
    """As linhas que começam por anexo, apêndice ou apenso, com quantas linhas o título usa ("ANEXO I DO" e, embaixo, "TERMO DE REFERÊNCIA - DESIGNAÇÃO")."""
    achadas = {}
    for k, dobrada in enumerate(leitura.dobradas):
        if not dobrada.startswith(_COMECO_DE_ANEXO) or _CABECALHO_DE_LISTA.match(dobrada):
            continue
        usa = 1
        if _ANEXO_PARTIDO.match(dobrada) and k + 1 < leitura.fim[leitura.pagina_de[k]]:
            dobrada, usa = f"{dobrada} {leitura.dobradas[k + 1]}", 2
        casou = _ANEXO.match(dobrada)
        if casou:
            achadas[k] = (casou, usa)
    return achadas


def _listas_de_anexos(leitura: Leitura, achadas: dict[int, tuple[re.Match[str], int]]) -> tuple[set[int], dict[int, int]]:
    """As linhas que são da lista de anexos do edital, e não título. A lista tem dois numerais em linhas vizinhas, ou vem depois de "ANEXOS:", ou continua a da
    página anterior. O último anexo da fila é título quando tem a seção 1 ou o corpo dele logo abaixo: a borda dele fica no alto da fila, e `muda` diz qual é.
    Na lista que continua a da página anterior, a seção 1 logo abaixo é do próprio edital."""
    na_lista: set[int] = set()
    muda: dict[int, int] = {}
    parou_em: dict[int, int] = {}          # página -> o último numeral da lista que chega ao pé dela
    por_pagina: dict[int, list[int]] = defaultdict(list)
    for k, (casou, _) in achadas.items():
        if casou["num"]:
            por_pagina[leitura.pagina_de[k]].append(k)
    for pagina, inicio in leitura.inicio.items():
        fim = leitura.fim[pagina]
        filas: list[list[int]] = []
        for k in por_pagina.get(pagina, []):
            if filas and sum(not leitura.do_timbre[q] and bool(_PALAVRA.search(leitura.dobradas[q])) for q in range(filas[-1][-1] + 1, k)) <= 2:
                filas[-1].append(k)
            else:
                filas.append([k])
        for fila in filas:
            primeira, ultima = fila[0], fila[-1]
            anunciada = any(_CABECALHO_DE_LISTA.match(leitura.dobradas[q]) or leitura.linhas[q].endswith(":") and len(leitura.linhas[q].split()) >= 4
                            for q in range(max(inicio, primeira - 2), primeira))
            varios = len({achadas[k][0]["num"] for k in fila}) >= 2
            continua = (pagina - 1 in parou_em and leitura.no_alto(primeira) and _valor_do_numeral(achadas[primeira][0]["num"]) == parou_em[pagina - 1] + 1
                        and not leitura.abre_na_secao_1(primeira))
            if not (varios or anunciada or continua):
                continue
            abre = leitura.abre_na_secao_1(ultima)
            tem_corpo = (any(len(nome) >= 4 for nome in (achadas[ultima][0]["nome"], *leitura.linhas[ultima + 1:min(fim, ultima + 2)])) and sum(len(l) for l in leitura.linhas[ultima + 1:fim]) > LETRAS_DA_FOLHA_DE_ROSTO
                         and not leitura.numeracao_continua(ultima))
            fecha_a_lista = varios and leitura.linhas[ultima].endswith((".", ";"))      # "ANEXO X – MINUTA DE CONTRATO E SEUS ANEXOS." é o último item, mesmo com um "1." logo abaixo
            dirigido = any(_DESTINATARIO.match(linha) for linha in leitura.linhas[ultima + 1:min(fim, ultima + 4)])      # o modelo de proposta começa por "À Prefeitura"
            if abre and not continua and not fecha_a_lista or dirigido or tem_corpo and leitura.no_alto(primeira) and not anunciada and not continua:
                na_lista.update(range(primeira, ultima))
                if not abre and not dirigido and len(fila) > 1 and leitura.no_alto(primeira):
                    muda[ultima] = primeira
            else:
                na_lista.update(range(primeira, ultima + 1 + (2 if len(achadas[ultima][0]["nome"].strip()) < 4 else 0)))
        ultima_linha = leitura.dobradas[fim - 1]
        if filas and filas[-1][-1] in na_lista and sum(not leitura.do_timbre[q] for q in range(filas[-1][-1] + 1, fim)) <= 3:
            parou_em[pagina] = _valor_do_numeral(achadas[filas[-1][-1]][0]["num"])
        elif _CABECALHO_DE_LISTA.match(ultima_linha) or ultima_linha.endswith((":", "seguintes anexos")) and "anexo" in ultima_linha:
            parou_em[pagina] = 0
    return na_lista, muda


def _nome_nas_linhas_de_baixo(leitura: Leitura, k: int, usa: int) -> tuple[str | None, str]:
    """O nome do anexo que está abaixo do numeral ("ANEXO VIII" / "MINUTA" / "ATA DE REGISTRO DE PREÇO"). O número do processo não é o nome dele."""
    perto = [q for q in range(k + usa, min(leitura.fim[leitura.pagina_de[k]], k + usa + 5))
             if not leitura.do_timbre[q] and not _E_DO_EDITAL.match(leitura.dobradas[q])][:2]
    titulo = ""
    for i, q in enumerate(perto):
        if leitura.secoes[q]:
            break
        titulo += " " + leitura.linhas[q]
        tipo = _tipo_do_nome(leitura.dobradas[q]) or (_tipo_do_nome(" ".join(leitura.dobradas[z] for z in perto[i:i + 2])) if i + 1 < len(perto) else None)
        if tipo:
            return tipo, titulo
    return None, titulo


def _titulos_de_anexo(leitura: Leitura, achadas: dict[int, tuple[re.Match[str], int]], na_lista: set[int], muda: dict[int, int]) -> dict[int, Borda]:
    """As linhas de anexo que são título, já como borda. Ficam de fora o item da lista, a citação e o fim de uma frase."""
    titulos: dict[int, Borda] = {}
    for k, (casou, usa) in achadas.items():
        linha, nome = leitura.linhas[k], casou["nome"].strip()
        if k in na_lista or _CITACAO.match(nome):
            continue
        titulo = linha if usa == 1 else f"{linha} {leitura.linhas[k + 1]}"
        dono, tipo = _tipo_do_dono(casou["dono"]), None
        if len(nome) >= 4 and _tipo_do_nome(nome) != EDITAL:
            tipo = _tipo_do_nome(nome)
        else:                      # "ANEXO VI" ou "ANEXO VI - CONCORRÊNCIA ELETRÔNICA Nº 1/2025", e o nome do documento embaixo
            tipo, resto = _nome_nas_linhas_de_baixo(leitura, k, usa)
            titulo += resto
            if tipo is None and dono and usa == 1 and _ANEXO_DO_PROPRIO.search(leitura.dobradas[k][:casou.start("dono")]):
                tipo, dono = dono, None
        if tipo == EDITAL:
            tipo = None            # o anexo nunca é o edital: é o número da compra que ele cita
        if casou["num"] is None and not (tipo and (casou["dono"] or tipo == ESTUDO_TECNICO or len(nome) < 4 or re.match(r"^\w+\s*[-–\u2014:(]", linha))):
            continue               # sem numeral, só vale com o nome do documento
        do_nome = linha[casou.start("nome"):] if usa == 1 and len(nome) >= 4 and len(linha) == len(leitura.dobradas[k]) else linha
        em_maiusculas = fracao_de_maiusculas(do_nome[:24] if len(do_nome) > 40 else do_nome) >= FRACAO_DE_MAIUSCULAS
        no_alto, ultimo_sinal = leitura.no_alto(k), linha[-1:] if len(linha) <= 200 else ""
        if em_maiusculas:
            forca = 6.0
        elif no_alto and leitura.letras_da_pagina[leitura.pagina_de[k]] <= LETRAS_DA_FOLHA_DE_ROSTO:
            forca = 5.0
        elif not (ultimo_sinal in (".", ",", ";", ":") and len(nome) >= 4) and len(linha.split()) <= 14 and not do_nome[:1].islower():
            forca = 4.0 if no_alto else 1.5
        else:
            continue
        anterior, na_mesma_pagina = leitura.linha_anterior(k)
        if ultimo_sinal in (";", ",") and not leitura.abre_na_secao_1(k) or _deixa_a_frase_aberta(anterior) and (
                not em_maiusculas or na_mesma_pagina and not tipo and len(anterior.split()) >= 5):
            continue
        onde = muda.get(k, k)
        if leitura.numeracao_continua(onde):
            forca = forca - 2 if forca >= 5 and leitura.no_alto(onde) else 0.0
        if forca > 0:
            titulos[onde] = Borda(leitura.pagina_de[onde], onde, forca, tipo or ANEXO, corta_sem_cpf(titulo, MAXIMO_DO_TITULO), "anexo", leitura.no_alto(onde), numeral=casou["num"], dono=dono)
    return titulos


def _titulo_de_nome(leitura: Leitura, k: int, titulos_de_anexo: dict[int, Borda]) -> Borda | None:
    """A borda que o nome de um documento sozinho na linha abre ("TERMO DE REFERÊNCIA", "MINUTA DO CONTRATO", "PREGÃO ELETRÔNICO Nº 8/2026"), ou o nome do arquivo que o
    juntador de PDF deixou, ou a quem o modelo de proposta é dirigido."""
    linha, dobrada, pagina = leitura.linhas[k], leitura.dobradas[k], leitura.pagina_de[k]
    if _NUMERO_DO_FORMULARIO.match(dobrada) and leitura.tem_formulario_acima(k):
        return None
    na_pagina = k - leitura.inicio[pagina]
    no_alto = na_pagina <= 40 and leitura.no_alto(k)
    if na_pagina < 2 and _NOME_DE_ARQUIVO.match(linha):
        nome = re.sub(r"[\W_]+", " ", dobrada)
        tipo = ESTUDO_TECNICO if re.search(r"\betp\b|estudo tecnico", nome) else TERMO_DE_REFERENCIA if re.search(r"\btr\b|termo de referencia|projeto basico", nome) else ANEXO
        return Borda(pagina, k, 6.0, tipo, corta_sem_cpf(linha, MAXIMO_DO_TITULO), "arquivo", leitura.no_alto(k))
    tipo = _tipo_do_nome(dobrada) if len(linha) <= MAXIMO_DO_TITULO or linha.isupper() else None
    colado = depois_do_timbre = False
    if tipo is None and na_pagina < 6 and len(linha) <= 200:
        casou = next((c for c in (padrao.match(linha) for padrao in _TITULO_COLADO) if c), None)
        ultima = casou["antes"].split()[-1:] if casou else []
        if casou and not _ITEM_DE_LISTA.match(casou["antes"]) and not (ultima and (len(ultima[0]) > 1 or ultima[0].islower()) and dobra(ultima[0]) in _DEIXAM_A_FRASE_ABERTA):
            tipo = _tipo_do_nome(dobra(re.sub(r"^ANEXO\s+\S+\s*[-–\u2014:]\s*", "", casou["titulo"]))) or (ANEXO if casou["titulo"].startswith("ANEXO") else None)
            colado = True
            depois_do_timbre = bool(_TIMBRE.match(dobra(casou["antes"])))      # "Estado de Minas Gerais TERMO DE REFERÊNCIA"
    if tipo is None and no_alto and len(linha) <= 90 and _DESTINATARIO.match(linha):
        return Borda(pagina, k, 3.0, ANEXO, linha, "destinatário", True)
    if tipo is None or linha.endswith((",", ";")) or tipo == ANEXO and leitura.na_tabela_de_itens(k):
        return None
    maiusculas = fracao_de_maiusculas(linha)
    if not (maiusculas >= 0.75 or colado or len(linha.split()) <= 12 and linha[:1].isupper() and not linha.endswith(".")):
        return None
    anterior, na_mesma_pagina = leitura.linha_anterior(k)
    if _deixa_a_frase_aberta(anterior) and (maiusculas < 0.8 or na_mesma_pagina and len(anterior.split()) >= 5):
        return None
    if tipo in (MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS) and _NUMERADO.search(dobrada):
        forca = 2.0 if no_alto else 0.0
    elif not no_alto and (tipo in (ANEXO, EDITAL) or maiusculas < 0.75):
        forca = 0.0                # no meio da página, "DECLARAÇÃO" é nome de seção e "PREGÃO Nº" é citação
    elif colado:
        forca = 5.0 if depois_do_timbre else 3.0
    elif maiusculas < 0.75:
        forca = 4.0 if dobrada.startswith("minuta") else 2.0      # "Termo de Referência" em minúsculas pode ser o cabeçalho, e "Minuta da Ata de Registro de Preços" é o título
    else:
        forca = 4.0 if tipo == ANEXO and not _E_PAPEL_SOLTO.match(dobrada) else 5.0
    if tipo == EDITAL and any(q in titulos_de_anexo for q in range(max(leitura.inicio[pagina], k - 4), k)):
        forca = 0.0                # o número da compra logo abaixo do título de um anexo
    continua = leitura.numeracao_continua(k)
    if continua:
        forca = max(0.0, forca - 3) if tipo in COM_ASSUNTOS and tipo != EDITAL and no_alto else 0.0
    antes = leitura.inicio.get(pagina - 1)
    if forca and no_alto and antes is not None and any(_sem_numeros(l) == _sem_numeros(linha) for l in leitura.linhas[antes:min(leitura.fim[pagina - 1], antes + 9)]):
        forca = 0.0 if continua else min(forca, 2.0)       # o mesmo título está no alto da página anterior: é o cabeçalho do documento aberto
    return Borda(pagina, k, forca, tipo, corta_sem_cpf(linha, MAXIMO_DO_TITULO), "logotipo" if colado else "nome", leitura.no_alto(k)) if forca > 0 else None


def _volta_ao_1(leitura: Leitura, k: int) -> Borda | None:
    """A numeração das seções volta ao 1 depois de ter passado do 3, e segue daí. A lista de especificações, que também volta, não tem subseção nem abre pelo objeto."""
    secao = leitura.secoes[k]
    if not secao or secao[0] != 1 or len(secao) > 2 or len(secao) == 2 and (secao[1] > 1 or leitura.secoes_antes(k, 1) == [(1,)]):
        return None
    antes, depois = leitura.secoes_antes(k, 40), leitura.secoes_depois(k + 1, 30, 10) if k + 1 < len(leitura.linhas) else []
    vinha_andando = len({s[0] for s in antes}) >= 2 and any(b[0] in (a[0], a[0] + 1) and b > a for a, b in zip(antes, antes[1:]))
    if not vinha_andando or not (antes[-1][0] >= 3 or max(s[0] for s in antes[-3:]) >= 4):
        return None
    segue = (any(s[0] == 2 for s in depois) and (any(s[0] == 3 for s in depois) or len(depois) >= 6)
             or sum(1 for s in depois[:8] if s[0] == 1 and len(s) > 1) >= 4)
    retoma = any(s[0] > 3 and s[0] >= antes[-1][0] for s in depois[:5])       # foi só um "1." perdido no meio do mesmo documento
    if not segue or retoma:
        return None
    linha = leitura.linhas[k]
    if _ABERTURA.match(leitura.dobradas[k]):
        forca = 3.5
    elif linha.isupper() and len(linha) > 8 and any(len(s) > 1 and s[0] <= 2 for s in depois[:4]):
        forca = 2.0
    else:
        return None
    no_alto = leitura.no_alto(k)
    return Borda(leitura.pagina_de[k], k, forca + (1.0 if no_alto else 0.0), None, corta_sem_cpf(linha, MAXIMO_DO_TITULO), "numeração", no_alto, na_secao_1=True)


# ---------- as bordas do arquivo

def _altos_de_pagina(leitura: Leitura, bordas: dict[int, Borda]) -> None:
    """O alto de cada página é borda possível, com força zero, mais o que o contador de páginas e as assinaturas da página anterior somam."""
    for pagina in range(1, leitura.numero_de_paginas):
        if pagina not in leitura.inicio:
            continue
        inicio, fim = leitura.inicio[pagina], leitura.fim[pagina]
        primeira = next((k for k in range(inicio, fim) if not leitura.do_timbre[k] and len(leitura.dobradas[k]) >= 4), None)
        if primeira is None:
            continue
        linha = leitura.linhas[primeira]
        ja_ha = next((bordas[k] for k in range(inicio, min(fim, primeira + 3)) if k in bordas and bordas[k].no_alto), None)
        titulo = (len(linha) <= 90 and fracao_de_maiusculas(linha) >= 0.8 and sum(c.isalpha() for c in linha) >= 6 and leitura.secoes[primeira] is None
                  and not linha.endswith((",", ";")))
        conta, conta_antes = leitura.contadores[pagina], leitura.contadores[pagina - 1]
        forca, recontagem = 0.0, False
        if not leitura.numeracao_continua(primeira):
            if conta and conta[0] == 1 and not (conta_antes and conta_antes[0] == 1):
                forca, recontagem = 4.0, True
            elif (titulo or ja_ha is not None and ja_ha.na_secao_1) and leitura.esta_assinado(max(0, inicio - 8), inicio):
                forca = 2.5
        if ja_ha is not None:
            ja_ha.forca += forca
            ja_ha.recontagem = ja_ha.recontagem or recontagem
        elif inicio not in bordas or forca > bordas[inicio].forca:
            bordas[inicio] = Borda(pagina, inicio, forca, None, corta_sem_cpf(linha, MAXIMO_DO_TITULO) if titulo else None, recontagem=recontagem)
        else:
            bordas[inicio].no_alto = True


def _junta_as_vizinhas(leitura: Leitura, bordas: dict[int, Borda]) -> list[int]:
    """O título e a seção 1 logo abaixo dele são uma borda só: fica a primeira linha, com o nome que a de baixo diz melhor. Devolve as que ficaram, em ordem."""
    ficaram: list[int] = []
    for k in sorted(k for k, borda in bordas.items() if borda.forca > 0):
        borda = bordas[k]
        acima = bordas[ficaram[-1]] if ficaram and bordas[ficaram[-1]].pagina == borda.pagina else None
        if (acima and acima.sinal == borda.sinal == "anexo" and acima.numeral and borda.numeral and _valor_do_numeral(acima.numeral) != _valor_do_numeral(borda.numeral) and acima.dono is None and borda.dono is None
                and acima.linha == ficaram[-1] and leitura.letras_entre(acima.linha + 1, k) <= 260):
            acima.tipo, acima.titulo, acima.numeral = borda.tipo, borda.titulo, borda.numeral      # "ANEXO III - ESTUDO TÉCNICO (documento nº tal)", e em seguida o anexo IV: o III só foi citado
            acima.na_secao_1, acima.forca = acima.na_secao_1 or borda.na_secao_1, max(acima.forca, borda.forca)
            del bordas[k]
            continue
        if (acima and acima.no_alto and acima.tipo in COM_ASSUNTOS and borda.tipo == acima.tipo and not (borda.sinal == "anexo" and borda.forca > acima.forca)
                and leitura.letras_entre(acima.linha + 1, k) <= LETRAS_DE_UMA_PAGINA_CHEIA):
            del bordas[k]          # o mesmo título repetido no corpo da página
            acima.na_secao_1 = acima.na_secao_1 or borda.na_secao_1
            acima.forca = max(acima.forca, borda.forca)
            continue
        if acima is None or leitura.letras_entre(acima.linha + 1, k) > 260 or (
                acima.tipo in COM_ASSUNTOS and borda.tipo in COM_ASSUNTOS and borda.tipo != acima.tipo and borda.sinal == "anexo"):
            ficaram.append(k)
            continue
        del bordas[k]
        if borda.na_secao_1:
            acima.forca += 1.5
            acima.na_secao_1 = True
        encostada = sum(not leitura.do_timbre[q] for q in range(acima.linha + 1, k)) <= 2
        if acima.tipo is None or (acima.tipo in (ANEXO, EDITAL) and acima.sinal != "anexo" and borda.tipo in COM_ASSUNTOS and borda.tipo != EDITAL
                                  and borda.sinal != "logotipo" and encostada):
            acima.tipo, acima.titulo, acima.dono, acima.numeral = borda.tipo, borda.titulo or acima.titulo, borda.dono, acima.numeral or borda.numeral
        if acima.tipo == EDITAL and acima.sinal == "nome" and borda.sinal == "anexo":     # o número da compra acima do título do anexo é só a referência dele
            acima.tipo, acima.titulo, acima.dono, acima.sinal = borda.tipo, borda.titulo, borda.dono, borda.sinal
        if borda.tipo in (None, acima.tipo):
            acima.forca = max(acima.forca, borda.forca)
    return ficaram


def _junta_o_formulario(leitura: Leitura, bordas: dict[int, Borda], ficaram: list[int]) -> None:
    """O cabeçalho do formulário entre o título, no alto da página, e a seção 1 não separa os dois ("Termo de Referência 35/2026", "Informações Básicas", "Editado por")."""
    for a, z in zip(ficaram, ficaram[1:]):
        if a not in bordas or z not in bordas or bordas[a].pagina != bordas[z].pagina:
            continue
        titulo, secao_1 = bordas[a], bordas[z]
        if (titulo.no_alto and titulo.tipo in COM_ASSUNTOS and secao_1.sinal == "numeração" and secao_1.tipo in (None, titulo.tipo) and secao_1.numeral is None
                and not any(leitura.secoes[q] and leitura.secoes[q][0] > 1 for q in range(a, z)) and sum(len(l) for l in leitura.linhas[a:z]) <= 1000):
            del bordas[z]
            titulo.na_secao_1, titulo.forca = True, max(titulo.forca, secao_1.forca)


def _sobe_ao_rotulo(leitura: Leitura, k: int) -> int:
    """A primeira linha do documento, quando o PDF devolve antes do título uma linha que já é dele: a quem o modelo é dirigido, o rótulo que acaba em dois-pontos ou a seção 1 (no anexo
    da documentação ela é a "Habilitação jurídica", às vezes sem o número)."""
    inicio = leitura.inicio[leitura.pagina_de[k]]
    while k > inicio:
        acima = leitura.linhas[k - 1]
        rotulo = acima.endswith(":") and len(acima) <= 40 and fracao_de_maiusculas(acima) >= FRACAO_DE_MAIUSCULAS
        if not (rotulo or _DESTINATARIO.match(acima) or _HABILITACAO_JURIDICA.match(leitura.dobradas[k - 1])
                or leitura.secoes[k - 1] == (1,) and _ABERTURA.match(leitura.dobradas[k - 1])):
            break
        k -= 1
    return k


def _leva_ao_alto_da_pagina(leitura: Leitura, bordas: dict[int, Borda]) -> None:
    """A borda do título que está no alto da primeira página do arquivo, ou numa folha de rosto, é o alto da página. A que tem texto do documento anterior acima
    corta a página."""
    for k in sorted(k for k, borda in bordas.items() if borda.forca > 0):
        borda = bordas[k]
        inicio = leitura.inicio[borda.pagina]
        borda.corta = leitura.sobra_do_anterior(k)
        comeco = _sobe_ao_rotulo(leitura, k) if borda.corta else k
        if comeco != k and comeco not in bordas:
            del bordas[k]
            borda.linha = comeco
            bordas[comeco] = borda
        elif k != inicio and (borda.no_alto if borda.pagina == 0 else not borda.corta and not borda.no_alto):
            del bordas[k]
            borda.linha, borda.no_alto, borda.corta = inicio, True, False
            if inicio not in bordas or bordas[inicio].forca < borda.forca:
                bordas[inicio] = borda


def _titulo_no_pe_da_pagina(leitura: Leitura, bordas: dict[int, Borda]) -> None:
    """O título que ficou no pé da página, sem o texto do documento depois dele. Quando a página seguinte abre na seção 1 ou num título do mesmo tipo, as duas bordas são uma
    só, e fica a do pé: o título já é do documento novo."""
    for k in sorted(k for k, borda in bordas.items() if borda.forca > 0 and (borda.corta or not borda.no_alto)):
        borda = bordas[k]
        seguinte = leitura.inicio.get(borda.pagina + 1)
        if seguinte is None or seguinte not in bordas or leitura.letras_entre(k + 1, leitura.fim[borda.pagina]) > LETRAS_DO_ALTO or (
                not borda.corta and leitura.letras_da_pagina[borda.pagina] <= LETRAS_DA_FOLHA_DE_ROSTO):
            continue
        outra = bordas[seguinte]
        if outra.tipo is None and outra.na_secao_1 or outra.tipo is not None and outra.tipo == borda.tipo and (borda.tipo != ANEXO or outra.numeral == borda.numeral):
            borda.na_secao_1 = borda.na_secao_1 or outra.na_secao_1
            borda.forca = max(borda.forca, outra.forca) + 1.5
            bordas[seguinte] = Borda(outra.pagina, seguinte)


def _so_o_primeiro_dos_repetidos(bordas: dict[int, Borda]) -> None:
    """O mesmo título de anexo no alto das páginas seguintes é o cabeçalho dele: o anexo começa na primeira vez, mesmo que ela esteja no meio da página ("Anexo I - Manutenção dos
    Extintores", com a tabela logo abaixo e em mais quatorze páginas)."""
    do_alto = {borda.pagina: borda for borda in bordas.values() if borda.no_alto and borda.forca > 0 and borda.titulo}
    for k in sorted(bordas):
        borda, pagina = bordas[k], bordas[k].pagina + 1
        while (borda.forca > 0 and borda.sinal == "anexo" and pagina in do_alto and do_alto[pagina].tipo == borda.tipo
               and dobra(do_alto[pagina].titulo or "") == dobra(borda.titulo or "")):
            borda.forca = max(borda.forca, do_alto[pagina].forca)
            do_alto[pagina].forca = 0.0
            pagina += 1


def bordas_de(leitura: Leitura) -> list[Borda]:
    """As bordas possíveis do arquivo, em ordem de leitura. A primeira é sempre a primeira linha."""
    if not leitura.linhas:
        return []
    achadas = _linhas_de_anexo(leitura)
    na_lista, muda = _listas_de_anexos(leitura, achadas)
    de_anexo = _titulos_de_anexo(leitura, achadas, na_lista, muda)
    bordas = dict(de_anexo)
    for k in range(len(leitura.linhas)):
        if k in achadas or k in na_lista:
            continue
        for borda in (_titulo_de_nome(leitura, k, de_anexo), _volta_ao_1(leitura, k)):
            if borda and (k not in bordas or borda.forca > bordas[k].forca):
                bordas[k] = borda
    _altos_de_pagina(leitura, bordas)
    _junta_o_formulario(leitura, bordas, _junta_as_vizinhas(leitura, bordas))
    _leva_ao_alto_da_pagina(leitura, bordas)
    _titulo_no_pe_da_pagina(leitura, bordas)
    _so_o_primeiro_dos_repetidos(bordas)
    bordas.setdefault(0, Borda(leitura.pagina_de[0], 0))
    return [bordas[k] for k in sorted(bordas)]
