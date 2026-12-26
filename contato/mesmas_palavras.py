"""As mesmas palavras dão a mesma resposta, com qualquer caixa, com espaço a mais e com ou sem acento (26/12/2026).

Para que serve: na tela Compras parecidas, "oxigênio" e "Oxigênio" davam respostas diferentes. Havia duas causas, medidas no ar em 26/12/2026:
1- O texto. O modelo do sentido separa a caixa e o acento: só a maiúscula do começo já trocava 3 das 20 compras que o modelo que escolhe lê, e "OXIGÊNIO" trocava 13. A
   busca pelas palavras nunca teve esse problema.
2- O modelo que escolhe. Com a mesma palavra e a mesma lista, em 7 vezes ele disse que a compra era igual em 2 e que era só parecida em 5.
O que consome: nada. Quem usa: quem manda o pedido ao modelo do sentido (contato/vetor_de_sentido.py) e ao que escolhe (contato/juiz_da_base_de_leitura.py), e quem dá nome à
resposta guardada (contato/respostas_guardadas.py e contato/entrega_do_edital_de_fora.py). Como se prova: tests/test_mesmas_palavras.py.

A forma única é minúscula, sem acento e com um espaço entre as palavras. Em 68 pedidos do gabarito do repositório, ela acha a compra certa entre as 20 tantas vezes quanto o
texto como digitado (67), e entre as 10 também (64). Devolver o acento por um dicionário tirado da base não achou mais nenhuma.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any


def mesmas_palavras(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def chave_da_resposta(*partes: Any) -> str:
    """O nome da resposta guardada: o resumo de tudo o que a pergunta tem. Mudou uma letra do que o modelo lê, a pergunta é outra. O texto do pedido não fica guardado."""
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
