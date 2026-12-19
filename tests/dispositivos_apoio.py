"""Separa o texto de um artigo de norma em dispositivos (caput, inciso, parágrafo e alínea), para os testes da lista de exigências.

Entrada: o texto do artigo como a base das normas o guarda, com uma quebra de linha entre os dispositivos.
O que acontece: cada linha que começa com a marca de um dispositivo ("I - ", "§ 1º", "Parágrafo único", "a) ") abre um dispositivo
novo, e a linha sem marca continua o anterior, porque alguns decretos vieram do PDF com a frase quebrada no meio.
Saída: {"caput": texto, "I": texto, "§ 1º": texto, "§ 1º, II": texto, "XXIII, a": texto}, com os espaços em branco unificados."""
import re

_PARAGRAFO = re.compile(r"^§\s*(\d+)(?:\s*[º°o])?(-[A-Z])?")
_INCISO = re.compile(r"^([IVXLC]+)\s*[-–]\s")
_ALINEA = re.compile(r"^([a-z])\)\s")


def em_linha(texto: str) -> str:
    """O texto com todo espaço em branco repetido, inclusive a quebra de linha, reduzido a um espaço."""
    return re.sub(r"\s+", " ", texto).strip()


def dispositivos(texto: str) -> dict[str, str]:
    partes: dict[str, str] = {}
    paragrafo, inciso, atual = "", "", "caput"
    for linha in texto.split("\n"):
        if achou := _PARAGRAFO.match(linha):
            numero = int(achou.group(1))
            paragrafo, inciso = f"§ {numero}{'º' if numero < 10 else ''}{achou.group(2) or ''}", ""
            atual = paragrafo
        elif linha.startswith("Parágrafo único"):
            paragrafo, inciso = "parágrafo único", ""
            atual = paragrafo
        elif achou := _INCISO.match(linha):
            inciso = ", ".join(p for p in (paragrafo, achou.group(1)) if p)
            atual = inciso
        elif achou := _ALINEA.match(linha):
            atual = ", ".join(p for p in (inciso or paragrafo, achou.group(1)) if p)
        else:
            partes[atual] = em_linha(f"{partes.get(atual, '')} {linha}")
            continue
        partes[atual] = em_linha(linha)
    return partes
