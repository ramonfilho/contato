"""Quais formas de compra (pregão, dispensa, credenciamento) servem de modelo para o documento de outra (Decisões 143 e 144, 23/12/2026).

Para que serve: o edital de uma licitação e o aviso de uma dispensa têm estruturas muito diferentes, e um não serve para redigir o outro.
Entrada: o tipo do documento, o grupo da compra nova (licitacao, dispensa ou credenciamento) e a modalidade da compra parecida, pelo nome.
Processamento: contato/formas_que_nao_se_misturam.json diz, para cada tipo, os grupos que não se misturam. É o único parâmetro da regra.
Saída: verdadeiro quando a compra pode servir. Tipo fora do arquivo, grupo não informado e modalidade fora dos grupos nunca excluem.
Quem usa: contato/compras_para_escolher.py e contato/tela_compras_parecidas.py. Como se prova: tests/test_compras_para_escolher.py.
"""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "formas_que_nao_se_misturam.json"
GRUPOS = {"licitacao": "Licitação (pregão ou concorrência)", "dispensa": "Dispensa", "credenciamento": "Credenciamento"}


def _nome(texto: object) -> str:
    """Sem acento, caixa nem pontuação: "Pregão - Eletrônico", "pregao_eletronico" e "Pregão eletrônico" são a mesma modalidade."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z]+", sem_acento.lower())).removesuffix(" registro de precos")


@functools.cache
def _regra() -> dict[str, dict[str, str]]:
    """{tipo do documento: {modalidade: grupo}}"""
    grupos = json.loads(ARQUIVO.read_text(encoding="utf-8"))["grupos"]
    return {tipo: {_nome(m): grupo for grupo, modalidades in g.items() for m in modalidades} for tipo, g in grupos.items()}


def tem_regra(tipo: str) -> bool:
    return tipo in _regra()


def serve(tipo: str, grupo_do_pedido: str | None, modalidade: object) -> bool:
    grupo = _regra().get(tipo, {}).get(_nome(modalidade))
    return grupo_do_pedido is None or grupo is None or grupo == grupo_do_pedido
