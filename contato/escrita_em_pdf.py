"""Escreve um documento em PDF: parágrafos, listas, tabelas e campos de assinatura, com o alto e o pé da prefeitura em toda página (27/12/2026).

Por que está escrito aqui, sem biblioteca: a reportlab só abre com a Pillow, e as duas somam 8,5 MB. O pacote da função da tela tem 45,2 dos 52,4 MB que a nuvem aceita, e passaria dele.
Entrada: chamadas na ordem da leitura (faixa, titulo, paragrafo, lista, quadro, assinaturas), com trechos [(texto, negrito, falta)]. O trecho que falta preencher sai sobre amarelo.
Processamento: quebra em linhas e em páginas pelas medidas da letra (papel_da_prefeitura/medidas.json, feito por scripts/papel_da_prefeitura.py). A linha da tabela não se parte entre
duas páginas, a não ser quando é mais alta que quase meia página, e a cabeça da tabela volta em cada página. A tabela larga ganha páginas deitadas só para ela.
Saída: os bytes do PDF. O código de cada letra no arquivo é o Unicode dela, e por isso o texto se seleciona e se copia igual ao da tela, com acento.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import re
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

PASTA = Path(__file__).with_name("papel_da_prefeitura")
LARGA, ALTA = 595.28, 841.89                    # A4
ESQUERDA, DIREITA, ALTO, PE = 71.0, 57.0, 108.0, 64.0          # as margens do texto, em pontos
CORPO, ENTRE = 11.0, 1.3
RAIO = 29.0                                     # do carimbo da folha
LINHAS_DEMAIS, PASSO = 40, 12.0                 # a tabela com mais linhas que isso sai em letra 8,5, e o passo, em pontos, da conta que reparte a largura das colunas
AMARELO, CINZA, CLARO, RISCO = "1 .93 .35 rg", ".87 g", ".95 g", ".45 G .5 w"
Trecho = tuple[str, bool, bool]                 # (o texto, em negrito, falta preencher)
Grupos = dict[int, tuple[str, str]]
_DINHEIRO = re.compile(r"(R\$ ?)?-?\d[\d.,]*%?|sem preço")
# o número que não se parte entre duas linhas (preço, CNPJ, data, código da dotação), e a maior palavra de texto, em milésimos do corpo, que segura a largura de uma coluna
_NUMERO, PALAVRA_LARGA = re.compile(r"(?=.*\d)[\dR$ªº%°\ue000.,:/()-]+"), 11500.0
_CODIGO = re.compile(r"(?i)c[óo]digo|unidade or[çc]|projeto|elemento|fonte|^ano$")          # a coluna de números que não são quantia
# o que não se separa do número que vem depois: R$ 117.320,00, nº 14.133, art. 75, § 2º
_JUNTO, _COLA = re.compile(r"(?<!\w)(R\$|nº|n°|arts?\.|§§?) (?=\d)"), "\ue000"
# o endereço da internet que vira link no PDF, e o que vem colado nele e é da frase
_ENDERECO, _FIM_DA_FRASE = re.compile(r"https://[^\W_][^\s<>\"“”]*"), ".,;:!?…'’”»"
_INVISIVEIS = re.compile("[\x00-\x08\x0b-\x1f\x7f\u00ad\u200b-\u200d\u2060\ufeff]")


@functools.lru_cache(maxsize=1)
def medidas() -> dict[str, Any]:
    return json.loads((PASTA / "medidas.json").read_text(encoding="utf-8"))


class Letra:
    def __init__(self, qual: str, sigla: str) -> None:
        self.m, self.qual, self.sigla = medidas()[qual], qual, sigla
        self._larguras = {chr(int(c)): v[1] for c, v in self.m["letras"].items()}
        self.espaco = self._larguras[" "]

    @functools.lru_cache(maxsize=60_000)        # noqa: B019 - são duas letras, que vivem com o processo
    def palavra(self, texto: str) -> tuple[str, float]:
        """(os códigos em hexadecimal, a largura em milésimos do corpo)."""
        falta, texto = self.m["sem_letra"], texto.replace(_COLA, " ")
        return texto.encode("utf-16-be", "replace").hex(), sum(self._larguras.get(c, falta if ord(c) < 0x10000 else 2 * falta) for c in texto)


@functools.lru_cache(maxsize=1)
def letras() -> tuple[Letra, Letra]:
    return Letra("regular", "L1"), Letra("negrito", "L2")


def _palavras(trechos: list[Trecho]) -> list[list[Any]]:
    """[[pedaços, largura]]. Uma palavra pode ter pedaços diferentes, como o parêntese encostado no dado que falta."""
    palavras, aberta = [], None
    for texto, negrito, falta in trechos:
        letra = letras()[negrito]
        for n, parte in enumerate(_JUNTO.sub(rf"\1{_COLA}", _INVISIVEIS.sub("", texto).replace("\t", " ").replace("\n", " ")).split(" ")):
            if n:
                aberta = None
            if not parte:
                continue
            codigo, larga = letra.palavra(parte)
            if aberta is None:
                aberta = [[], 0.0]
                palavras.append(aberta)
            aberta[0].append((codigo, larga, letra, falta))
            aberta[1] += larga
    return palavras


def _escrita(palavra: list[Any]) -> str:
    return "".join(bytes.fromhex(codigo).decode("utf-16-be", "replace") for codigo, *_ in palavra[0])


def _endereco(palavra: str) -> str:
    """O endereço pronto para o link do PDF, ou vazio. A pontuação da frase fica de fora, e a letra que o link não aceita (acento, reticências, traço de texto) vai no código que o navegador entende."""
    achado = _ENDERECO.match(palavra)
    if not achado:
        return ""
    texto = achado[0]
    while texto[-1] in _FIM_DA_FRASE or any(texto.endswith(fecha) and texto.count(fecha) > texto.count(abre) for abre, fecha in ("()", "[]", "{}")):
        texto = texto[:-1]
    return quote(texto, safe="%/:?#[]@!$&'()*+,;=~") if _ENDERECO.match(texto) else ""


def _enderecos(linhas: list[tuple[list[Any], float]]) -> list[str]:
    """De cada linha da célula, o endereço inteiro de que ela é um pedaço, ou vazio. A coluna estreita parte o endereço em mais de uma linha, e cada pedaço sabe a palavra de onde saiu."""
    return [_endereco(p[0][2] if len(p[0]) > 2 else _escrita(p[0])) if len(p) == 1 else "" for p, _ in linhas]


def _parte_a_palavra(palavra: list[Any], cabe: float) -> list[list[Any]]:
    """A palavra mais larga que a linha, como um endereço da internet, continua na linha de baixo, de preferência depois de uma barra ou de um sinal que não esteja dentro de um
    número. Nenhum pedaço acaba em hífen, porque quem copia do PDF perderia esse hífen. O terceiro valor de cada pedaço é a palavra inteira."""
    inteira = _escrita(palavra)
    um_por_um = [(c, *letra.palavra(c), letra, falta) for codigo, _, letra, falta in palavra[0] for c in bytes.fromhex(codigo).decode("utf-16-be", "replace")]
    saida, de = [], 0
    while de < len(um_por_um):
        ate, larga = de, 0.0
        while ate < len(um_por_um) and (ate == de or larga + um_por_um[ate][2] <= cabe):
            larga += um_por_um[ate][2]
            ate += 1
        if ate < len(um_por_um):
            meio = de + (ate - de) // 2
            barra = next((i + 1 for i in range(ate - 1, meio, -1) if um_por_um[i][0] == "/"), 0) or next(
                (i + 1 for i in range(ate - 1, meio, -1) if um_por_um[i][0] in ":;,.)|+_=" and not um_por_um[i + 1][0].isdigit()), ate)
            while barra - 1 > de and um_por_um[barra - 1][0] == "-":
                barra -= 1
            ate = barra
        saida.append([[x[1:] for x in um_por_um[de:ate]], sum(x[2] for x in um_por_um[de:ate]), inteira])
        de = ate
    return saida


def _linhas(palavras: list[list[Any]], cabe: float) -> list[tuple[list[Any], float]]:
    """[(palavras, largura)] em milésimos do corpo."""
    espaco, saida, atual, soma = letras()[0].espaco, [], [], 0.0
    for p in palavras:
        for q in (_parte_a_palavra(p, cabe) if p[1] > cabe else (p,)):
            nova = soma + espaco + q[1] if atual else q[1]
            if atual and nova > cabe + .01:
                saida.append((atual, soma))
                atual, nova = [], q[1]
            atual.append(q)
            soma = nova
    if atual:
        saida.append((atual, soma))
    return saida


def _n(valor: float) -> str:
    return f"{valor:.2f}".rstrip("0").rstrip(".")


def _entre_parenteses(texto: str) -> str:
    """O texto como o PDF o guarda entre parênteses: a barra invertida e o parêntese de dentro levam uma barra antes."""
    return re.sub(r"([\\()])", r"\\\1", texto)


class Escrita:
    """Uma página é a lista das ordens de desenho dela. `y` é contado do alto da folha para baixo."""

    def __init__(self, *, linhas_do_alto: list[str], rascunho: bool = False, deitado: bool = False, brasao: bool = True, no_pe: str = "", carimbo: bool = False) -> None:
        """`no_pe` é o que diz de que documento e de que processo é a página solta. `carimbo` é o lugar redondo da folha, no alto à direita, dos papéis da licitação."""
        self.linhas_do_alto, self.rascunho, self.brasao, self.base_deitada, self.no_pe, self.carimbo = linhas_do_alto, rascunho, brasao, deitado, no_pe, carimbo and not rascunho
        self.paginas: list[dict[str, Any]] = []
        self.papel = 0          # um arquivo pode levar dois papéis, como a requisição e a previsão de recursos, e cada um conta as páginas dele
        self._pronta: tuple[Any, Any] | None = None
        self._ultimo: dict[str, Any] | None = None          # o último trecho escrito, que vai junto da assinatura quando ela cai na outra página
        self.pagina_nova(deitado)

    # ------------------------------------------------------------------------------------- a folha
    def pagina_nova(self, deitada: bool | None = None) -> None:
        deitada = self.paginas[-1]["deitada"] if deitada is None else deitada
        larga, alta = (ALTA, LARGA) if deitada else (LARGA, ALTA)
        self.paginas.append({"deitada": deitada, "larga": larga, "alta": alta, "ops": [], "links": [], "papel": self.papel, "no_pe": self.no_pe})
        self.y = ALTO

    def outro_papel(self, no_pe: str) -> None:
        self.papel, self.no_pe = self.papel + 1, no_pe
        self.pagina_nova(self.base_deitada)

    @property
    def folha(self) -> dict[str, Any]:
        return self.paginas[-1]

    @property
    def cabe(self) -> float:
        return self.folha["larga"] - ESQUERDA - DIREITA

    @property
    def livre(self) -> float:
        return self.folha["alta"] - PE - self.y

    def garante(self, altura: float) -> None:
        if self.livre < altura and self.y > ALTO:
            self.pagina_nova()

    def _guarda(self, refaz: Any, titulo: bool = False) -> None:
        """O lugar em que o trecho começa e como escrevê-lo de novo. O título e o parágrafo que vem depois dele são um trecho só."""
        if self._ultimo and self._ultimo["so_o_titulo"] and not titulo:
            self._ultimo["refaz"].append(refaz)
            self._ultimo["so_o_titulo"] = False
        else:
            self._ultimo = {"pagina": len(self.paginas), "ordens": len(self.folha["ops"]), "y": self.y, "refaz": [refaz], "so_o_titulo": titulo}

    def _retangulo(self, x: float, y: float, larga: float, alta: float, cor: str) -> None:
        self.folha["ops"].append(f"{cor} {_n(x)} {_n(self.folha['alta'] - y - alta)} {_n(larga)} {_n(alta)} re {'S' if cor.endswith('w') else 'f'}")

    def _linha(self, palavras: list[Any], larga: float, x: float, y: float, corpo: float, altura: float, cabe: float, alinha: str, folha: dict[str, Any] | None = None, cor: str = "0 g") -> None:
        """Uma linha de texto. `alinha` é e (esquerda), j (as duas margens), c (centro) ou d (direita)."""
        folha, k = folha or self.folha, corpo / 1000
        sobra, espaco, vao = cabe - larga * k, letras()[0].espaco, 0.0
        if alinha == "j" and len(palavras) > 1:
            vao = sobra / (len(palavras) - 1)
            vao = vao if vao < corpo * .75 else 0.0          # antes de um endereço comprido, a linha fica curta em vez de esticada
        elif alinha in "cd":
            x += sobra if alinha == "d" else sobra / 2
        onde, letra, texto, marcas, pos = f"1 0 0 1 {_n(x)} {_n(folha['alta'] - y - altura / 2 - corpo * .32)} Tm", None, [], [], x
        entre = f"0020>{_n(-vao / k)}<" if vao else "0020"
        for n, (pedacos, *_) in enumerate(palavras):
            if n:
                texto.append(entre)
                pos += espaco * k + vao
            for codigo, l, qual, falta in pedacos:
                if qual is not letra:
                    texto.append(f"{'>] TJ ' if letra else ''}/{qual.sigla} {_n(corpo)} Tf [<")
                    letra = qual
                texto.append(codigo)
                if falta:
                    if marcas and pos - marcas[-1][1] < espaco * k + vao + .1:
                        marcas[-1][1] = pos + l * k
                    else:
                        marcas.append([pos, pos + l * k])
                pos += l * k
        for de, ate in marcas:
            folha["ops"].append(f"{AMARELO} {_n(de - 1)} {_n(folha['alta'] - y - altura / 2 - corpo * .6)} {_n(ate - de + 2)} {_n(corpo * 1.2)} re f")
        folha["ops"].append(f"BT {cor} {onde} {''.join(texto)}>] TJ ET")

    # ------------------------------------------------------------------------------------- o texto
    def paragrafo(self, trechos: list[list[Trecho]], *, corpo: float = CORPO, recuo: float = 0, depois: float = 7, alinha: str = "j", ponto: bool = False) -> None:
        """`trechos` é uma lista por linha que o autor quebrou. Nunca sobra uma linha sozinha no pé nem no alto da página."""
        self._guarda(lambda: self.paragrafo(trechos, corpo=corpo, recuo=recuo, depois=depois, alinha=alinha, ponto=ponto))
        altura, cabe, feitas = corpo * ENTRE, self.cabe - recuo, []
        for pedaco in trechos:
            quebradas = _linhas(_palavras(pedaco), cabe * 1000 / corpo)
            feitas += [(p, l, alinha if alinha != "j" or n < len(quebradas) - 1 else "e") for n, (p, l) in enumerate(quebradas)]
        i = 0
        while i < len(feitas):
            faltam, cabem = len(feitas) - i, int((self.livre + .01) // altura)
            n = faltam if cabem >= faltam else cabem - 1 if faltam - cabem == 1 else cabem
            if n < min(2, faltam) and self.y > ALTO:
                self.pagina_nova()
                continue
            for p, l, como in feitas[i:i + max(1, n)]:
                if ponto and i == 0 and p is feitas[0][0]:
                    self.folha["ops"].append(f"1 J 3.2 w 0 G {_n(ESQUERDA + recuo - 9)} {_n(self.folha['alta'] - self.y - altura / 2)} m {_n(ESQUERDA + recuo - 8.99)} "
                                             f"{_n(self.folha['alta'] - self.y - altura / 2)} l S 0 J")
                self._linha(p, l, ESQUERDA + recuo, self.y, corpo, altura, cabe, como)
                self.y += altura
            i += max(1, n)
        self.y += depois

    def lista(self, itens: list[list[Trecho]]) -> None:
        for n, item in enumerate(itens):
            self.paragrafo([item], recuo=20, depois=3 if n < len(itens) - 1 else 7, ponto=True)

    def titulo(self, texto: str, corpo: float = 12, segue: float = 2 * CORPO * ENTRE) -> None:
        """Fica sempre na página do que vem depois dele. `segue` é a altura que precisa caber junto."""
        self._guarda(lambda: self.titulo(texto, corpo, segue), titulo=True)
        linhas = _linhas(_palavras([(texto, True, False)]), self.cabe * 1000 / corpo)
        self.garante(6 + len(linhas) * corpo * ENTRE + 4 + segue)
        self.y += 6 if self.y > ALTO else 0
        for p, l in linhas:
            self._linha(p, l, ESQUERDA, self.y, corpo, corpo * ENTRE, self.cabe, "e")
            self.y += corpo * ENTRE
        self.y += 4

    def faixa(self, linhas: list[str | list[Trecho]]) -> None:
        """O nome do documento, no centro de uma faixa cinza, como na capa dos editais da prefeitura."""
        quebradas = [x for linha in linhas for x in _linhas(_palavras([(linha, True, False)] if isinstance(linha, str) else linha), (self.cabe - 16) * 1000 / CORPO)]
        self._retangulo(ESQUERDA, self.y, self.cabe, len(quebradas) * 16 + 8, CINZA)
        self.y += 4
        for p, l in quebradas:
            self._linha(p, l, ESQUERDA, self.y, CORPO, 16, self.cabe, "c")
            self.y += 16
        self.y += 16

    # ------------------------------------------------------------------------------------- a tabela
    def _medida_do_quadro(self, celulas: list[list[list[list[Any]]]], colunas: int, deitada: bool) -> tuple[float, list[float], bool]:
        """(o corpo da letra, a largura de cada coluna, se a página deita). A maior letra em que nenhum número se parte, nem palavra de texto que não seja comprida demais, e só
        depois a folha deitada."""
        menor, inteira = [0.0] * colunas, [0.0] * colunas
        for linha in celulas:
            for c, segmentos in enumerate(linha):
                for palavras in segmentos:
                    if palavras:
                        menor[c] = max(menor[c], max(p[1] if p[1] <= PALAVRA_LARGA or _NUMERO.fullmatch(_escrita(p)) else PALAVRA_LARGA for p in palavras))
                        inteira[c] = max(inteira[c], sum(p[1] for p in palavras) + 226 * (len(palavras) - 1))
        folga = 8.6
        em_pe, de_lado = LARGA - ESQUERDA - DIREITA, ALTA - ESQUERDA - DIREITA
        letras_ = (10, 9.5, 9, 8.5) if len(celulas) <= LINHAS_DEMAIS else (8.5,)
        tentativas = [(c, em_pe, False) for c in letras_] if not deitada and colunas < 8 else []
        tentativas += [(c, de_lado, True) for c in (*letras_, 8, 7.5, 7)]
        for corpo, cabe, vira in tentativas:
            minimos = [m * corpo / 1000 + folga for m in menor]
            if sum(minimos) <= cabe * (.86 if not vira and colunas > 4 else 1):
                break
        else:
            minimos = [m * cabe / sum(minimos) for m in minimos]
        querem = [max(0.0, min(i * corpo / 1000 + folga, cabe) - m) for i, m in zip(inteira, minimos, strict=True)]
        sobra, pedem = cabe - sum(minimos), sum(querem)
        if pedem > sobra:
            return corpo, self._reparte(celulas, minimos, [m + sobra * q / pedem for m, q in zip(minimos, querem, strict=True)], corpo), vira
        largas = [m + q for m, q in zip(minimos, querem, strict=True)]
        return corpo, [x * cabe / sum(largas) for x in largas], vira

    @staticmethod
    def _reparte(celulas: list[list[list[list[Any]]]], minimos: list[float], largas: list[float], corpo: float) -> list[float]:
        """Passa largura de uma coluna para a outra enquanto a tabela fica mais baixa, que é o que decide quantas páginas ela toma. As linhas de cada célula saem da largura do texto dela, sem
        quebrar palavra por palavra, e na tabela grande a conta usa uma amostra das linhas, para o arquivo não demorar."""
        amostra = celulas[::max(1, len(celulas) // 60)]
        textos = [[[sum(p[1] for p in palavras) + 226 * (len(palavras) - 1) for palavras in segmentos if palavras] for segmentos in linha] for linha in amostra]
        # cada linha de texto perde em média meia palavra no fim
        linhas_da_celula = lambda segmentos, larga: sum(max(1, math.ceil(t * corpo / 1000 / max(1.0, larga - 8 - 2.4 * corpo * (t * corpo / 1000 > larga - 8)))) for t in segmentos)
        contas = [[linhas_da_celula(linha[c], largas[c]) if c < len(linha) else 0 for c in range(len(largas))] for linha in textos]
        altura = sum(map(max, contas))
        for _ in range(60):
            melhor = None
            for de in range(len(largas)):
                if largas[de] - PASSO < minimos[de]:
                    continue
                menos = [linhas_da_celula(linha[de], largas[de] - PASSO) if de < len(linha) else 0 for linha in textos]
                for para in range(len(largas)):
                    if para == de:
                        continue
                    mais = [linhas_da_celula(linha[para], largas[para] + PASSO) if para < len(linha) else 0 for linha in textos]
                    nova = sum(max((menos[n] if c == de else mais[n] if c == para else v) for c, v in enumerate(conta)) for n, conta in enumerate(contas))
                    if nova < (melhor[0] if melhor else altura):
                        melhor = (nova, de, para, menos, mais)
            if melhor is None:
                break
            altura, de, para, menos, mais = melhor
            largas = [l - PASSO if c == de else l + PASSO if c == para else l for c, l in enumerate(largas)]
            for n, conta in enumerate(contas):
                conta[de], conta[para] = menos[n], mais[n]
        return largas

    def quadro_deita(self, cabeca: list[Any], linhas: list[list[Any]]) -> bool:
        return self._prepara(cabeca, linhas)[2][2]

    def _prepara(self, cabeca: list[Any], linhas: list[list[Any]]) -> tuple[list[Any], int, tuple[float, list[float], bool]]:
        if self._pronta and self._pronta[0] is linhas:          # a mesma tabela é medida para o título, para a folha e para o desenho
            return self._pronta[1]
        colunas = max([len(cabeca), *(len(l) for l in linhas)], default=0)
        todas = [[[_palavras([(s, True, False)]) for s in str(c).split("\n")] for c in cabeca]] if cabeca else []
        todas += [[[_palavras(t) for t in (c if isinstance(c, list) else [[(s, False, False)] for s in str("" if c is None else c).split("\n")])] for c in l] for l in linhas]
        self._pronta = (linhas, (todas, colunas, self._medida_do_quadro(todas, colunas, self.base_deitada)))
        return self._pronta[1]

    def _nome_do_grupo(self, nome: str, corpo: float, largas: list[float]) -> list[tuple[list[Any], float]]:
        return _linhas(_palavras([(nome, True, False)]), (sum(largas) - 8) * 1000 / corpo)

    def _compoe(self, celulas: list[Any], corpo: float, largas: list[float], deitada: bool, tem_cabeca: bool, grupos: Grupos | None = None) -> tuple[Any, ...]:
        """As linhas de texto de cada célula, a altura de cada linha da tabela e quanto dela precisa caber junto no começo."""
        altura, folga = corpo * 1.24, 3.4
        prontas = [[[(p, l) for palavras in segmentos for p, l in _linhas(palavras, (largas[c] - 8) * 1000 / corpo)] for c, segmentos in enumerate(linha)] for linha in celulas]
        alto = lambda linha: max([len(c) for c in linha], default=1) * altura + 2 * folga
        cabecas = prontas[:1] if tem_cabeca else []
        corpo_da_tabela = prontas[len(cabecas):]
        da_cabeca = sum(map(alto, cabecas))
        do_grupo = len(self._nome_do_grupo(grupos[0][0], corpo, largas)) * altura + 2 * folga if grupos and 0 in grupos else 0
        inteira = (LARGA if deitada else ALTA) - ALTO - PE - da_cabeca
        # a tabela de até três linhas fica numa página só, e a maior começa com a primeira linha junto da cabeça
        toda = sum(map(alto, corpo_da_tabela)) if len(corpo_da_tabela) <= 3 else 10 ** 6
        comeco = da_cabeca + do_grupo + (toda if toda <= inteira * .45 else min(alto(corpo_da_tabela[0]), 90) if corpo_da_tabela else 0)
        return altura, folga, prontas, alto, cabecas, corpo_da_tabela, inteira, comeco

    def comeco_do_quadro(self, titulo: str, cabeca: list[Any], linhas: list[list[Any]], grupos: Grupos | None = None) -> float:
        """A altura que o título de uma parte precisa ter livre depois dele, para não ficar numa página e a tabela na outra."""
        celulas, _, (corpo, largas, deitada) = self._prepara(cabeca, linhas)
        return self._compoe(celulas, corpo, largas, deitada, bool(cabeca), grupos)[-1] + (10 + 10.5 * ENTRE if titulo else 0)

    def quadro(self, titulo: str, cabeca: list[Any], linhas: list[list[Any]], grupos: Grupos | None = None) -> None:
        """A célula é um texto, ou uma lista de linhas de trechos quando há dado faltando nela. `grupos` é {o número da linha: (o nome do grupo que começa nela, o nome curto)}: o nome
        toma a largura toda, não fica no pé da página sem a primeira linha dele, e o curto volta no alto da página em que o grupo continua."""
        if not cabeca and not linhas:
            return
        celulas, colunas, (corpo, largas, deitada) = self._prepara(cabeca, linhas)
        if deitada != self.folha["deitada"]:
            if self.y > ALTO:
                self.pagina_nova(deitada)
            else:
                self.paginas.pop()
                self.pagina_nova(deitada)
        altura, folga, prontas, alto, cabecas, corpo_da_tabela, inteira, comeco = self._compoe(celulas, corpo, largas, deitada, bool(cabeca), grupos)
        texto_de = [[str(l[c]) if c < len(l) and not isinstance(l[c], list) and l[c] is not None else "" for l in linhas] for c in range(colunas)]
        nomes = [str(c) if isinstance(c, str) else "" for c in cabeca] + [""] * colunas
        lados = ["d" if any(coluna) and all(_DINHEIRO.fullmatch(v) for v in coluna if v) and not _CODIGO.search(nomes[c]) else "e" for c, coluna in enumerate(texto_de)]
        # a tabela pequena vai com a assinatura quando ela cai na outra página, igual ao parágrafo
        if vai_junto := len(linhas) <= 3 and deitada == self.folha["deitada"]:
            self._guarda(lambda: self.quadro(titulo, cabeca, linhas, grupos))
        antes = self._ultimo if vai_junto else None
        if titulo:
            self.titulo(titulo, 10.5, comeco)
        else:
            self.garante(comeco)
        self._ultimo = None

        def desenha(linha: list[Any], de: int, ate: int, negrito: bool) -> None:
            mais = max([min(len(c), ate) - de for c in linha], default=1)
            alta, x = max(1, mais) * altura + 2 * folga, ESQUERDA
            if negrito:
                self._retangulo(ESQUERDA, self.y, sum(largas), alta, CINZA)
            for c in range(colunas):
                self._retangulo(x, self.y, largas[c], alta, RISCO)
                enderecos = _enderecos(linha[c] if c < len(linha) else [])[de:ate]
                for n, (p, l) in enumerate((linha[c] if c < len(linha) else [])[de:ate]):
                    self._linha(p, l, x + 4, self.y + folga + n * altura, corpo, altura, largas[c] - 8, lados[c])
                    if enderecos[n]:
                        embaixo = self.folha["alta"] - self.y - folga - (n + 1) * altura
                        self.folha["links"].append(([x + 4, embaixo, x + 4 + l * corpo / 1000, embaixo + altura], enderecos[n]))
                x += largas[c]
            self.y += alta

        def desenha_o_grupo(nome: str) -> None:
            escritas = self._nome_do_grupo(nome, corpo, largas)
            alta = len(escritas) * altura + 2 * folga
            self._retangulo(ESQUERDA, self.y, sum(largas), alta, CLARO)
            self._retangulo(ESQUERDA, self.y, sum(largas), alta, RISCO)
            for n, (p, l) in enumerate(escritas):
                self._linha(p, l, ESQUERDA + 4, self.y + folga + n * altura, corpo, altura, sum(largas) - 8, "e")
            self.y += alta

        def no_alto_de_novo(grupo: str) -> None:
            self.pagina_nova()
            for c in cabecas:
                desenha(c, 0, 10 ** 6, True)
            if grupo:
                desenha_o_grupo(f"{grupo} (continua)")

        for linha in cabecas:
            desenha(linha, 0, 10 ** 6, True)
        grupo = ""
        for n, linha in enumerate(corpo_da_tabela):
            de, total = 0, max([len(c) for c in linha], default=1)
            if grupos and n in grupos:
                nome, grupo = grupos[n]
                if n and len(self._nome_do_grupo(nome, corpo, largas)) * altura + 2 * folga + min(alto(linha), inteira * .45) > self.livre + .01:
                    no_alto_de_novo("")
                desenha_o_grupo(nome)
            # a última linha não vai sozinha para a outra página: a penúltima vai com ela
            junto = alto(corpo_da_tabela[-1]) if 0 < n == len(corpo_da_tabela) - 2 else 0
            if alto(linha) + junto > inteira * .45:
                junto = 0
            while True:
                precisa = (total - de) * altura + 2 * folga
                if precisa + junto <= self.livre + .01:
                    desenha(linha, de, 10 ** 6, False)
                    break
                cabem = int((self.livre - 2 * folga) // altura)
                if precisa > inteira * .45 and cabem >= 3:
                    desenha(linha, de, de + cabem, False)
                    de += cabem
                no_alto_de_novo(grupo)
        self.y += 12
        self._ultimo = antes

    def volta_a_folha(self) -> None:
        """Depois da tabela larga, o texto volta para a folha em pé."""
        if self.folha["deitada"] != self.base_deitada:
            self.pagina_nova(self.base_deitada)

    # ------------------------------------------------------------------------------------- a assinatura
    def assinaturas(self, dia: str, campos: list[dict[str, str]], lado_a_lado: bool = False) -> None:
        """Uma linha para assinar por pessoa, com o nome, a matrícula e o cargo embaixo. Dois por fileira quando são mais de dois, ou quando o texto continua depois da assinatura. O
        conjunto não se parte entre páginas."""
        por_fileira = 2 if len(campos) > 2 or (lado_a_lado and len(campos) == 2) else 1
        larga = 235.0 if por_fileira == 1 else 205.0
        # o cargo comprido, como o de quem responde pelo Meio Ambiente, segue na linha de baixo em vez de ser cortado
        em_linhas = lambda c: [(p, l) for texto, negrito in [(c["rotulo"], True)] + [(x, False) for x in c["linhas"]] for p, l in _linhas(_palavras([(texto, negrito, False)]), larga * 100)]
        fileiras = [[em_linhas(c) for c in campos[i:i + por_fileira]] for i in range(0, len(campos), por_fileira)]
        alturas = [52 + max(map(len, f)) * 14 for f in fileiras]
        self.volta_a_folha()
        precisa, u = 24 + sum(alturas), self._ultimo
        if self.livre < precisa and self.y > ALTO:
            # a assinatura não fica sozinha numa página: o último trecho vai com ela (Manual de Redação da Presidência da República, na parte do fecho)
            if u and u["pagina"] == len(self.paginas) and u["y"] > ALTO:
                del self.folha["ops"][u["ordens"]:]
                self.pagina_nova()
                for refaz in u["refaz"]:
                    refaz()
            self.garante(precisa)
        self.y += 10
        if dia:
            self.paragrafo([[(dia, False, False)]], alinha="c", depois=0)
        for fileira, alta in zip(fileiras, alturas, strict=True):
            passo = self.cabe / len(fileira)
            for n, linhas in enumerate(fileira):
                x, y = ESQUERDA + passo * n + (passo - larga) / 2, self.y + 44
                self.folha["ops"].append(f"0 G .6 w {_n(x)} {_n(self.folha['alta'] - y)} m {_n(x + larga)} {_n(self.folha['alta'] - y)} l S")
                for m, (p, l) in enumerate(linhas):
                    self._linha(p, l, x, y + 3 + m * 14, 10, 14, larga, "c")
            self.y += alta

    # ------------------------------------------------------------------------------------- o alto, o pé e o arquivo
    def _alto_e_pe(self, folha: dict[str, Any], n: int, total: int) -> tuple[str, str]:
        """(o que vai por baixo do texto, o que vai por cima)."""
        larga, alta, desenho = folha["larga"], folha["alta"], folha["ops"]
        folha["ops"] = []
        if self.brasao:
            b = medidas()["brasao"]
            folha["ops"].append(f"q {_n(78 * b['largura'] / b['altura'])} 0 0 78 {_n(ESQUERDA - 4)} {_n(alta - 96)} cm /B Do Q")
        y = 30.0
        for linha in self.linhas_do_alto:
            for p, l in _linhas(_palavras([(linha, linha.isupper(), False)]), 310 * 100):
                self._linha(p, l, (larga - 310) / 2, y, 10, 14, 310, "c", folha)
                y += 14
        if self.rascunho:
            x = larga - DIREITA - 74
            folha["ops"].append(f".7 .1 .1 RG 1 w {_n(x)} {_n(alta - 52)} 74 22 re S")
            for p, l in _linhas(_palavras([("Rascunho", True, False)]), 9e9):
                self._linha(p, l, x, 30, 12, 22, 74, "c", folha, ".7 .1 .1 rg")
        if self.carimbo:
            folha["ops"].append(f"q {RAIO / 1000:.4f} 0 0 {RAIO / 1000:.4f} {_n(larga - DIREITA - RAIO)} {_n(alta - 54)} cm /C Do Q")
        folha["ops"].append(f"0 G .6 w {_n(ESQUERDA)} {_n(50)} m {_n(larga - DIREITA)} {_n(50)} l S")
        for lado, trechos in (("d", [("Página", False, False), (f" {n}", True, False), (" de", False, False), (f" {total}", True, False)]), ("e", [(folha["no_pe"], False, False)])):
            for p, l in _linhas(_palavras(trechos), 9e9):
                self._linha(p, l, ESQUERDA, alta - 48, 9, 14, larga - ESQUERDA - DIREITA, lado, folha)
        por_cima, folha["ops"] = "\n".join(folha["ops"]), desenho
        fundo = ""
        if self.rascunho:
            r = medidas()["rascunho"]
            giro, corpo = math.atan2(alta, larga), 560 / r["largura"]
            c, s = math.cos(giro) * corpo, math.sin(giro) * corpo
            meio = r["largura"] / 2
            fundo = f"q .94 g {c:.5f} {s:.5f} {-s:.5f} {c:.5f} {_n(larga / 2 - c * meio + s * 320)} {_n(alta / 2 - s * meio - c * 320)} cm /R Do Q"
        return fundo, por_cima

    def bytes(self, titulo: str, autor: str, feito_em: datetime) -> bytes:
        objetos: list[bytes] = []

        def novo(dito: str | bytes, corrente: bytes | None = None, comprime: bool = True) -> int:
            dito = dito.encode("latin-1") if isinstance(dito, str) else dito
            if corrente is not None:
                if comprime:
                    corrente, dito = zlib.compress(corrente, 6), dito + b" /Filter /FlateDecode"
                dito = b"<< " + dito + b" /Length %d >>\nstream\n" % len(corrente) + corrente + b"\nendstream"
            objetos.append(dito)
            return len(objetos)

        catalogo, folhas = novo(""), novo("")
        fontes = " ".join(f"/{l.sigla} {_a_letra(l, novo)} 0 R" for l in letras())
        figuras = []
        if self.brasao:
            b = medidas()["brasao"]
            figura = novo(f"/Type /XObject /Subtype /Image /Width {b['largura']} /Height {b['altura']} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
                                              (PASTA / b["arquivo"]).read_bytes(), comprime=False)
            figuras.append(f"/B {figura} 0 R")
        if self.rascunho:
            r = medidas()["rascunho"]
            fundo = novo(f"/Type /XObject /Subtype /Form /BBox [0 -50 {r['largura']} 750]", r["traco"].encode())
            figuras.append(f"/R {fundo} 0 R")
        if self.carimbo:
            figuras.append(f'/C {novo("/Type /XObject /Subtype /Form /BBox [-1050 -1050 1050 1050]", medidas()["carimbo"]["traco"].encode())} 0 R')
        recursos = novo(f"<< /Font << {fontes} >> /XObject << {' '.join(figuras)} >> >>")
        filhas = []
        for folha in self.paginas:
            do_papel = [f for f in self.paginas if f["papel"] == folha["papel"]]
            fundo, por_cima = self._alto_e_pe(folha, next(n for n, f in enumerate(do_papel, 1) if f is folha), len(do_papel))
            ordens = "\n".join(x for x in (fundo, *folha["ops"], "/Artifact << /Type /Pagination >> BDC", por_cima, "EMC") if x)
            corrente = novo("", ordens.encode("latin-1"))
            ligados = [novo(f"<< /Type /Annot /Subtype /Link /Border [0 0 0] /Rect [{' '.join(map(_n, onde))}] /A << /S /URI /URI ({_entre_parenteses(para)}) >> >>") for onde, para in folha["links"]]
            anexos = f" /Annots [{' '.join(f'{n} 0 R' for n in ligados)}]" if ligados else ""
            filhas.append(novo(f"<< /Type /Page /Parent {folhas} 0 R /MediaBox [0 0 {_n(folha['larga'])} {_n(folha['alta'])}] /Resources {recursos} 0 R /Contents {corrente} 0 R{anexos} >>"))
        objetos[folhas - 1] = f"<< /Type /Pages /Count {len(filhas)} /Kids [{' '.join(f'{f} 0 R' for f in filhas)}] >>".encode()
        objetos[catalogo - 1] = f"<< /Type /Catalog /Pages {folhas} 0 R /Lang (pt-BR) /ViewerPreferences << /DisplayDocTitle true >> >>".encode()
        dito = lambda t: "<feff" + t.encode("utf-16-be").hex() + ">"
        dia = feito_em.strftime("D:%Y%m%d%H%M%S-03'00'")
        dados = novo(f"<< /Title {dito(titulo)} /Author {dito(autor)} /Producer (Bring) /CreationDate ({dia}) /ModDate ({dia}) >>")
        saida, onde = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
        for n, objeto in enumerate(objetos, 1):
            onde.append(len(saida))
            saida += b"%d 0 obj\n" % n + objeto + b"\nendobj\n"
        tabela, marca = len(saida), hashlib.sha256(bytes(saida)).hexdigest()[:32]
        saida += (f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in onde)
                  + f"trailer\n<< /Size {len(objetos) + 1} /Root {catalogo} 0 R /Info {dados} 0 R /ID [<{marca}> <{marca}>] >>\nstartxref\n{tabela}\n%%EOF\n").encode()
        return bytes(saida)


# ---------------------------------------------------------------------------------------------------------
# A letra dentro do arquivo. O que é igual em todo documento se prepara uma vez por processo.

@functools.lru_cache(maxsize=2)
def _letra_pronta(qual: str) -> tuple[bytes, int, bytes, str]:
    """(o arquivo da letra comprimido, o tamanho dele aberto, a tabela de código para desenho, as larguras)."""
    inteira, m = (PASTA / f"{qual}.ttf").read_bytes(), medidas()[qual]
    desenho = bytearray(2 * 65536)
    for codigo, (glifo, _) in m["letras"].items():
        desenho[2 * int(codigo):2 * int(codigo) + 2] = glifo.to_bytes(2, "big")
    return zlib.compress(inteira, 9), len(inteira), zlib.compress(bytes(desenho), 9), " ".join(f"{c} [{_n(v[1])}]" for c, v in m["letras"].items())


@functools.lru_cache(maxsize=1)
def _codigo_e_texto() -> bytes:
    """O mapa que diz ao leitor de PDF que letra copiar: o código já é o Unicode dela."""
    faixas = [f"<{a:02x}00> <{a:02x}ff> <{a:02x}00>" for a in range(256)]
    grupos = "\n".join(f"{len(g)} beginbfrange\n" + "\n".join(g) + "\nendbfrange" for g in (faixas[:100], faixas[100:200], faixas[200:]))
    return zlib.compress(("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n/CMapName /Adobe-Identity-UCS def "
                          f"/CMapType 2 def\n1 begincodespacerange <0000> <ffff> endcodespacerange\n{grupos}\nendcmap CMapName currentdict /CMap defineresource pop end end").encode(), 9)


def _a_letra(letra: Letra, novo: Any) -> int:
    arquivo, aberto, desenho, larguras = _letra_pronta(letra.qual)
    m, nome = letra.m, f"DOCPMC+{letra.m['nome']}"
    dentro = novo(f"/Length1 {aberto} /Filter /FlateDecode", arquivo, comprime=False)
    descreve = novo(f"<< /Type /FontDescriptor /FontName /{nome} /Flags 32 /FontBBox [{' '.join(map(str, m['caixa']))}] /ItalicAngle 0 /Ascent {m['subida']} /Descent {m['descida']} "
                    f"/CapHeight {m['maiuscula']} /StemV {140 if letra.qual == 'negrito' else 80} /FontFile2 {dentro} 0 R >>")
    mapa = novo("/Filter /FlateDecode", desenho, comprime=False)
    filha = novo(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{nome} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor {descreve} 0 R "
                 f"/DW {m['sem_letra']} /W [{larguras}] /CIDToGIDMap {mapa} 0 R >>")
    copia = novo("/Filter /FlateDecode", _codigo_e_texto(), comprime=False)
    return novo(f"<< /Type /Font /Subtype /Type0 /BaseFont /{nome} /Encoding /Identity-H /DescendantFonts [{filha} 0 R] /ToUnicode {copia} 0 R >>")
