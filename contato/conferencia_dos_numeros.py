"""A segunda leitura só dos números da página escaneada (Decisão 190 do Ramon, 23/12/2026: "Cento e noventa, sim.").

A pergunta aprovada: "o texto lido de página escaneada recebe uma segunda leitura só dos números, e o número em que as duas discordam fica
sinalizado?" O motivo: em 150 pontos o tesseract troca o dígito encostado na borda da tabela (44905207 saiu 24905207) e perde coluna.
Entrada: a imagem da página em RESOLUCAO pontos (PGM em cinza, já no giro da primeira leitura) e o texto da primeira leitura.
O que acontece:
1- apagar_bordas pinta de branco as linhas retas da tabela, e o dígito deixa de encostar nelas.
2- O tesseract lê essa imagem (contato/leitura_de_imagem.py chama o programa).
3- divergencias compara só os números das duas leituras. O número igual nas duas não aparece. O que saiu diferente vem com as duas
   leituras, e o que só uma achou vem com a outra nula.
Saída: a lista das divergências. O texto da primeira leitura nunca muda, e nenhuma das duas leituras é escolhida.
O que ela não pega: o número que sai errado igual nas duas leituras, e a troca de ponto por vírgula (os algarismos são os mesmos).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np

RESOLUCAO = "300"
ESCURO = 160                 # abaixo disso o ponto é tinta (0 é preto e 255 é branco)
COMPRIMENTO_DA_LINHA = 150   # meia polegada em 300 pontos: nenhuma letra de texto tem um traço reto desse tamanho
FOLGA = 2                    # pontos apagados a mais de cada lado da linha, por causa da borda borrada
CABECALHO_PGM = re.compile(rb"^P5\s+(\d+)\s+(\d+)\s+(\d+)\s")
NUMERO = re.compile(r"\d+(?:[.,/\-'’]\d+)*")
VIZINHANCA = 25              # caracteres de cada lado, para casar o mesmo número nas duas leituras
SEMELHANCA_DO_PAR = 0.6
MAXIMO_DE_PONTOS = 40_000_000   # a folha A2 em 300 pontos tem 35 milhões. A maior não é conferida, para caber nos 2 GB da tarefa
FAIXA = 256                  # linhas da imagem por vez, para a conta das corridas não ocupar memória
TRECHO = 40                  # caracteres da segunda leitura de cada lado do número que só ela achou
MAXIMO_DE_NUMEROS = 3000     # por arquivo, para o pedido caber na função do banco


def _linhas(tinta: np.ndarray, comprimento: int) -> np.ndarray:
    """Marca os pontos que estão numa corrida horizontal de tinta com pelo menos `comprimento` pontos."""
    altura, largura = tinta.shape
    saida = np.zeros_like(tinta)
    if largura < comprimento:
        return saida
    for topo in range(0, altura, FAIXA):
        faixa = tinta[topo:topo + FAIXA]
        soma = np.zeros((len(faixa), largura + 1), dtype=np.int32)
        np.cumsum(faixa, axis=1, dtype=np.int32, out=soma[:, 1:])
        cheia = (soma[:, comprimento:] - soma[:, :-comprimento]) == comprimento   # a janela que começa em x é toda de tinta
        if cheia.any():   # cada janela cheia pinta [x, x + comprimento)
            passo = np.zeros((len(faixa), largura + 1), dtype=np.int32)
            passo[:, :cheia.shape[1]] += cheia
            passo[:, comprimento:comprimento + cheia.shape[1]] -= cheia
            saida[topo:topo + FAIXA] = np.cumsum(passo, axis=1, dtype=np.int32)[:, :largura] > 0
    return saida


def _engorda(marca: np.ndarray, folga: int) -> np.ndarray:
    """Cresce a marca `folga` pontos para cima e para baixo."""
    maior = marca.copy()
    for n in range(1, folga + 1):
        maior[n:] |= marca[:-n]
        maior[:-n] |= marca[n:]
    return maior


def apagar_bordas(pgm: bytes) -> bytes:
    """A mesma imagem PGM em cinza sem as linhas retas de meia polegada ou mais, deitadas e em pé."""
    achou = CABECALHO_PGM.match(pgm)
    if not achou or int(achou.group(3)) > 255:
        raise ValueError("a imagem nao e um PGM de 8 bits")
    largura, altura = int(achou.group(1)), int(achou.group(2))
    dados = np.frombuffer(pgm, dtype=np.uint8, count=largura * altura, offset=achou.end()).reshape(altura, largura).copy()
    tinta = dados < ESCURO
    deitadas = _engorda(_linhas(tinta, COMPRIMENTO_DA_LINHA), FOLGA)
    em_pe = _engorda(_linhas(tinta.T, COMPRIMENTO_DA_LINHA), FOLGA).T
    dados[deitadas | em_pe] = 255
    return b"P5\n%d %d\n255\n" % (largura, altura) + dados.tobytes()


@dataclass(frozen=True)
class Numero:
    texto: str
    inicio: int
    fim: int
    vizinhos: str

    @property
    def algarismos(self) -> str:
        return re.sub(r"\D", "", self.texto)


def numeros(texto: str) -> list[Numero]:
    def perto(m: re.Match) -> str:
        return re.sub(r"[\W\d_]+", " ", texto[max(0, m.start() - VIZINHANCA):m.start()] + " " + texto[m.end():m.end() + VIZINHANCA]).lower()
    return [Numero(m.group(), m.start(), m.end(), perto(m)) for m in NUMERO.finditer(texto)]


def _parecidos(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def _tira_os_iguais(a: list[Numero], b: list[Numero]) -> tuple[list[Numero], list[Numero]]:
    """Casa os números de mesmos algarismos, um por um. Quando um lado tem mais, sobra o de vizinhança menos parecida."""
    por_a, por_b = defaultdict(list), defaultdict(list)
    for n in a:
        por_a[n.algarismos].append(n)
    for n in b:
        por_b[n.algarismos].append(n)
    sobra_a, sobra_b = [], []
    for chave in por_a.keys() | por_b.keys():
        la, lb = por_a[chave], por_b[chave]
        if len(la) != len(lb) and la and lb:
            maior, menor = (la, lb) if len(la) > len(lb) else (lb, la)
            livres = list(maior)
            for n in menor:
                livres.remove(max(livres, key=lambda x: _parecidos(x.vizinhos, n.vizinhos)))
            la, lb = (livres, []) if maior is la else ([], livres)
        elif la and lb:
            la, lb = [], []
        sobra_a += la
        sobra_b += lb
    return sorted(sobra_a, key=lambda n: n.inicio), sorted(sobra_b, key=lambda n: n.inicio)


def _tira_os_partidos(texto: str, partidos: list[Numero], inteiros: list[Numero]) -> tuple[list[Numero], list[Numero]]:
    """O mesmo número partido por um espaço numa das leituras ("45.955 .633" e "45.955.633") não é divergência."""
    procurados = Counter(n.algarismos for n in inteiros)
    usados: set[int] = set()
    achados: Counter = Counter()
    for i in range(len(partidos)):
        juntos = partidos[i].algarismos
        for j in range(i + 1, min(i + 5, len(partidos))):
            if i in usados or not re.fullmatch(r"[ .,/\-]{1,3}", texto[partidos[j - 1].fim:partidos[j].inicio]):
                break
            juntos += partidos[j].algarismos
            if procurados[juntos] > achados[juntos]:
                achados[juntos] += 1
                usados.update(range(i, j + 1))
                break
    restam = []
    for n in inteiros:
        if achados[n.algarismos] > 0:
            achados[n.algarismos] -= 1
        else:
            restam.append(n)
    return [n for i, n in enumerate(partidos) if i not in usados], restam


def _trecho(texto: str, n: Numero) -> str:
    return " ".join(texto[max(0, n.inicio - TRECHO):n.fim + TRECHO].split())


def divergencias(primeira: str, segunda: str) -> list[dict]:
    """Os números em que as duas leituras discordam, na ordem do texto da primeira, e depois os que só a segunda achou.

    Cada um: {"primeira", "segunda", "inicio", "fim", "trecho"}. inicio e fim são a posição na primeira leitura. Quando só a segunda achou,
    os dois são nulos e o trecho é o da segunda leitura em volta do número."""
    a, b = _tira_os_iguais(numeros(primeira), numeros(segunda))
    a, b = _tira_os_partidos(primeira, a, b)
    b, a = _tira_os_partidos(segunda, b, a)
    notas = []
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            nota = (_parecidos(x.algarismos, y.algarismos) + _parecidos(x.vizinhos, y.vizinhos)) / 2
            if nota >= SEMELHANCA_DO_PAR:
                notas.append((-nota, i, j))
    par_de_a: dict[int, int] = {}
    usados_b: set[int] = set()
    for _, i, j in sorted(notas):
        if i not in par_de_a and j not in usados_b:
            par_de_a[i] = j
            usados_b.add(j)
    saida = [{"primeira": x.texto, "segunda": b[par_de_a[i]].texto if i in par_de_a else None, "inicio": x.inicio, "fim": x.fim,
              "trecho": None}
             for i, x in enumerate(a)]
    return saida + [{"primeira": None, "segunda": y.texto, "inicio": None, "fim": None, "trecho": _trecho(segunda, y)}
                    for j, y in enumerate(b) if j not in usados_b]
