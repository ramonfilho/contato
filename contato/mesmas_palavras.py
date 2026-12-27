"""As mesmas palavras dão a mesma resposta, com qualquer caixa e com espaço a mais, e palavras diferentes nunca viram uma só (26/12/2026).

Para que serve: na tela Compras parecidas, "oxigênio" e "Oxigênio" davam respostas diferentes. Havia duas causas, medidas no ar em 26/12/2026:
1- O texto. O modelo do sentido separa a caixa e o acento: só a maiúscula do começo já trocava 3 das 20 compras que o modelo que escolhe lê, e "OXIGÊNIO" trocava 13. A
   busca pelas palavras nunca teve esse problema.
2- O modelo que escolhe. Com a mesma palavra e a mesma lista, em 7 vezes ele disse que a compra era igual em 2 e que era só parecida em 5.
O que consome: nada. Quem usa: quem manda o pedido ao modelo do sentido (contato/vetor_de_sentido.py) e ao que escolhe (contato/juiz_da_base_de_leitura.py), e quem dá nome à
resposta guardada (contato/respostas_guardadas.py e contato/entrega_do_edital_de_fora.py). Como se prova: tests/test_mesmas_palavras.py.

Há um texto só (para_o_modelo): o que os modelos leem é também o que dá nome à resposta guardada. Ele vai em minúscula e com um espaço entre as palavras.
- A palavra escrita com acento fica como a pessoa a escreveu.
- A escrita sem acento, ou com ele pela metade ("licitaçao"), ganha o que a base mais usa nela, porque sem ele o modelo do sentido entende pior a palavra solta: em 128 palavras
  que estão no objeto de 1 a 4 compras, uma delas está entre as 3 primeiras em 44 com o acento devolvido e em 34 sem ele.
- A que, sem acento, já é o nome de outra coisa fica como está (SEM_TROCA). Em 26/12/2026 as macas viravam "maçãs", e a faca, "faça".
O acento de cada palavra vem de contato/acentos_da_base.json, feito por scripts/acentos_da_base.py com os documentos e os objetos das compras de Contagem.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

ACENTOS = Path(__file__).resolve().parent / "acentos_da_base.json"
# As palavras do arquivo que, sem acento, já são o nome de outra coisa: a baia não é a baía, o kit de faco não é "faço", e o forcado de quatro dentes não é "forçado". A forma de
# verbo não conta ("fabrica", "medico"), porque num pedido ela é sempre o nome sem o acento. O arquivo foi lido inteiro em 27/12/2026, e quem o refaz lê as palavras novas.
SEM_TROCA = frozenset(["are", "baia", "bobo", "caca", "copla", "diva", "epo", "faca", "faco", "forca", "forcado", "forcados", "forcas", "franca", "ira", "loucas", "macas", "manha", "marco", "max", "orca", "pais", "panama", "reles", "trancado", "trancados", "tripes"])
# O acento mais comum da base, nestas, é o de um pedaço de palavra cortado no fim da linha ("ção") ou o de outra coisa (a carne chã).
CERTAS = {"cao": "cão", "cha": "chá", "cos": "cós"}
LETRAS_COLADAS = {0xFB01: "fi", 0xFB02: "fl"}      # o "fi" e o "fl" que o PDF desenha como uma letra só, no texto copiado dele


def mesmas_palavras(texto: str) -> str:
    """O texto sem acento, em minúscula e com um espaço entre as palavras."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


@functools.cache
def _acentos() -> dict[str, str]:
    return {**{sem: com for sem, com in json.loads(ACENTOS.read_text(encoding="utf-8")).items() if sem not in SEM_TROCA}, **CERTAS}


def _com_o_acento_que_falta(escrita: str) -> str:
    """A palavra com o acento da base, quando ela veio sem nenhum ou com ele pela metade ("licitaçao"). O acento que a pessoa pôs nunca sai nem muda."""
    sem = mesmas_palavras(escrita)
    com = _acentos().get(sem, "")
    return com if len(com) == len(escrita) == len(sem) and all(letra in par for letra, par in zip(escrita, zip(com, sem))) else escrita


def para_o_modelo(texto: str) -> str:
    """O pedido como os modelos o leem. Só ganha acento a palavra a que ele falta, e o que não é letra (o ½, o m²) vai como veio."""
    limpo = " ".join(unicodedata.normalize("NFC", texto.translate(LETRAS_COLADAS)).lower().split())
    return re.sub(r"[^\W\d_]{3,}", lambda p: _com_o_acento_que_falta(p[0]), limpo)


def chave_da_resposta(*partes: Any) -> str:
    """O nome da resposta guardada: o resumo de tudo o que a pergunta tem. Mudou uma letra do que o modelo lê, a pergunta é outra. O texto do pedido não fica guardado."""
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
