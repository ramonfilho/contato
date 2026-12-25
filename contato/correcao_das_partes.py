"""A separação em partes de um documento da compra, com a correção conferida a olho quando ele tem uma (24/12/2026).

Para que serve: a regra (contato/partes_do_documento_da_compra.py) separa o texto sem saber de que compra ele é, e erra em alguns documentos antigos por um
motivo que é só daquele arquivo: o orçamento de um fornecedor grudado no fim, o modelo de proposta sem título, o termo que é quase um contrato. Uma regra para
cada um deles poderia estragar os outros. Aqui cada um é uma entrada de uma lista. É aqui também que o arquivo é comparado com o objeto da compra, porque é aqui
que se sabe de que compra ele é: o que não fala do objeto dela é de outra compra, e nenhuma parte dele é segura.
O que consome: a chave da compra, o número do arquivo, o texto dele, o objeto da compra quando quem chama o tem, e contato/partes_corrigidas_a_mao.json.
Quem usa: os três lugares do sistema que separam o documento de uma compra: a leitura diária (contato/depois_do_texto_novo.py), a operação que leva a regra
nova ao que já estava separado (contato/partes_no_banco.py, refazer) e a busca em outros órgãos (contato/busca_fora_de_contagem.py). No Mac,
scripts/separa_partes_dos_pdfs.py também.
Como se prova: tests/test_correcao_das_partes.py.

Cada documento da lista traz a compra, o número do arquivo (documento), a impressão do texto dele, o motivo e as partes, que são a separação inteira do arquivo. Cada
parte diz o tipo, a página em que começa (de), a página em que acaba (ate) e o título. A que começa no meio da página diz a frase em que começa (comeca_em), e a
anterior acaba ali. A que não pode chegar ao redator diz por quê (duvida).
A correção só vale para o arquivo que foi conferido, e quem diz isso é a impressão do texto: o resumo md5 das palavras dele, em ordem. Quando o órgão troca o arquivo, ou a
leitura dele muda, vale a regra. A impressão não conta número nem palavra curta, e por isso é a mesma no banco e na cópia do Mac, em que o CPF está coberto.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from contato.assuntos_do_documento import dobra_sem_guardar
from contato.partes_do_documento_da_compra import (DUVIDOSA, FRACAO_DO_OBJETO, SEGURA, Parte, confere_com_o_objeto, paginas_do_texto,
                                                   separar_em_partes)

ARQUIVO = Path(__file__).resolve().parent / "partes_corrigidas_a_mao.json"
_PALAVRA = re.compile(r"[a-z]{4,}")


@functools.cache
def _lista() -> dict[tuple[str, int], dict[str, Any]]:
    return {(d["compra"], d["documento"]): d for d in json.loads(ARQUIVO.read_text(encoding="utf-8"))["documentos"]}


def impressao_do_texto(texto: str) -> str:
    """O resumo md5 das palavras de quatro letras ou mais do texto, em ordem, sem acento e em minúscula."""
    return hashlib.md5(" ".join(_PALAVRA.findall(dobra_sem_guardar(texto))).encode(), usedforsecurity=False).hexdigest()


def _lugares(frase: str, texto: str) -> list[int]:
    """Onde a frase começa no texto, com qualquer espaço ou quebra de linha entre as palavras."""
    return [achou.start() for achou in re.finditer(r"\s+".join(re.escape(palavra) for palavra in frase.split()), texto)]


def _partes_da_lista(partes: list[dict[str, Any]], paginas: list[str]) -> list[Parte] | None:
    """As partes como a lista as traz, ou None quando faltam páginas ou a frase de um corte não está uma vez só na página dela."""
    if partes[-1]["ate"] > len(paginas):
        return None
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


def separar_documento(chave_compra: str, sequencial_documento: int, texto: str, *, cortado: bool = False, objeto: str | None = None,
                      fracao: float = FRACAO_DO_OBJETO) -> list[Parte]:
    """As partes do texto de um arquivo da compra: as da lista, quando ele está nela e é o mesmo que foi conferido, e as da regra em todo o resto. Com o `objeto` da compra, as
    partes do arquivo que não fala dele saem duvidosas. `fracao` é quanto do objeto se exige, e a compra de outro órgão manda FRACAO_DO_OBJETO_DE_FORA."""
    correcao = None if cortado else _lista().get((chave_compra, sequencial_documento))
    if correcao is not None and impressao_do_texto(texto) == correcao["impressao"]:
        da_lista = _partes_da_lista(correcao["partes"], paginas_do_texto(texto))
        if da_lista:
            return da_lista
    return confere_com_o_objeto(separar_em_partes(texto, cortado=cortado), objeto, texto, fracao)
