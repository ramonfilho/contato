"""A separação em partes de um documento da compra, com a correção conferida a olho quando ele tem uma (24/12/2026).

Para que serve: a regra (contato/partes_do_documento_da_compra.py) separa o texto sem saber de que compra ele é, e erra em alguns documentos antigos por um
motivo que é só daquele arquivo: o termo sem título depois do estudo, o título que a leitura por imagem estragou, o texto que veio numa página só, o
orçamento de um fornecedor grudado no fim. Uma regra para cada um deles poderia estragar os outros. Aqui cada um é uma entrada de uma lista.
O que consome: a chave da compra, o número do arquivo, o texto dele e contato/partes_corrigidas_a_mao.json.
Quem usa: os três lugares do sistema que separam o documento de uma compra: a leitura diária (contato/depois_do_texto_novo.py), a operação que leva a regra
nova ao que já estava separado (contato/partes_no_banco.py, refazer) e a busca em outros órgãos (contato/busca_fora_de_contagem.py). No Mac,
scripts/separa_partes_dos_pdfs.py também.
Como se prova: tests/test_correcao_das_partes.py.

Cada documento da lista traz a compra, o número do arquivo (documento), quantas páginas ele tem, o motivo e um destes dois campos:
- partes: a separação inteira do arquivo. Cada parte diz o tipo, a página em que começa (de), a página em que acaba (ate) e o título. A que começa no meio da
  página diz a frase em que começa (comeca_em), e a anterior acaba ali. A que não pode chegar ao redator diz por quê (duvida).
- outro_objeto: uma frase do arquivo que mostra que ele trata de outra compra. As partes são as da regra, e nenhuma é segura.
A correção só vale para o arquivo que foi conferido. Com outro número de páginas, sem a frase ou com a frase duas vezes na página, vale a regra: o órgão
trocou o arquivo ou a leitura dele mudou.
"""
from __future__ import annotations

import functools
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from contato.partes_do_documento_da_compra import DUVIDOSA, SEGURA, Parte, paginas_do_texto, separar_em_partes

ARQUIVO = Path(__file__).resolve().parent / "partes_corrigidas_a_mao.json"


@functools.cache
def _lista() -> dict[tuple[str, int], dict[str, Any]]:
    return {(d["compra"], d["documento"]): d for d in json.loads(ARQUIVO.read_text(encoding="utf-8"))["documentos"]}


def _lugares(frase: str, texto: str) -> list[int]:
    """Onde a frase começa no texto, com qualquer espaço ou quebra de linha entre as palavras."""
    return [achou.start() for achou in re.finditer(r"\s+".join(re.escape(palavra) for palavra in frase.split()), texto)]


def _partes_da_lista(partes: list[dict[str, Any]], paginas: list[str]) -> list[Parte] | None:
    """As partes como a lista as traz, ou None quando a frase de um corte não está uma vez só na página dela."""
    cortes: list[int | None] = []
    for parte in partes:
        lugares = _lugares(parte["comeca_em"], paginas[parte["de"] - 1]) if "comeca_em" in parte else [None]
        if len(lugares) != 1:
            return None
        cortes.append(lugares[0])
    prontas = []
    for parte, corte, seguinte, corte_do_fim in zip(partes, cortes, [*partes[1:], None], [*cortes[1:], None], strict=True):
        prontas.append(Parte(parte["tipo"], parte["de"], parte["ate"], parte["titulo"], DUVIDOSA if "duvida" in parte else SEGURA, parte.get("duvida"),
                             corte, corte_do_fim if seguinte and seguinte["de"] == parte["ate"] else None))
    return prontas


def separar_documento(chave_compra: str, sequencial_documento: int, texto: str, *, cortado: bool = False) -> list[Parte]:
    """As partes do texto de um arquivo da compra: as da lista, quando ele está nela e é o mesmo que foi conferido, e as da regra em todo o resto."""
    pela_regra = separar_em_partes(texto, cortado=cortado)
    correcao = _lista().get((chave_compra, sequencial_documento))
    if correcao is None or cortado:
        return pela_regra
    paginas = paginas_do_texto(texto)
    if len(paginas) != correcao["paginas"]:
        return pela_regra
    if "outro_objeto" in correcao:
        return [replace(p, separacao=DUVIDOSA, motivo=correcao["motivo"]) for p in pela_regra] if _lugares(correcao["outro_objeto"], texto) else pela_regra
    return _partes_da_lista(correcao["partes"], paginas) or pela_regra
