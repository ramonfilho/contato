"""O que roda depois que o banco guarda um texto novo de um documento da compra (19/12/2026).

Entrada: a função que chama o banco do piloto, a chave da compra, o sequencial do arquivo e o texto que o banco acabou de guardar
(a resposta de documentos_da_compra.gravar_texto disse gravado = true). Quem chama é a função dos leitores
(contato/documentos_da_compra_leitor.py), depois da pdfminer, e a leitura de imagem (contato/leitura_de_imagem.py), depois do OCR.
O que acontece: cada passo de PASSOS recebe o mesmo texto, na ordem. Um passo que falha não para os outros nem a leitura: a falha
volta na resposta e no log da rodada, e o texto continua guardado.
Saída: {"passos": quantos rodaram, "falhas": [nome do passo e o tipo do erro]}.

O passo de hoje (19/12/2026) é a separação do texto em partes, a mesma do PR 190 (contato/partes_do_documento_da_compra.py, a regra
de VERSAO_DA_REGRA), com a correção conferida a olho dos documentos que têm uma (contato/correcao_das_partes.py, 24/12/2026). O objeto da compra não chega
aqui, e quem confere o arquivo com ele é o banco, na gravação. O passo separa o texto, monta o texto de cada parte e grava pela operação partes_do_documento_da_compra.gravar com
o md5 do texto de que as partes saíram. O banco (contato/partes_no_banco.py, migração 0028) confere que esse md5 é o do texto
gravado e decide: o documento sem partes ganha as partes, o documento cujas partes vieram de outro texto (por exemplo, a leitura de
imagem trocou o texto por um melhor) tem as partes refeitas, com a separação antiga guardada inteira em
parte_do_documento_da_compra_substituida, e o documento cujas partes já vieram deste texto fica intacto. Assim o documento novo de
cada dia ganha as partes no mesmo passo em que o texto entra, pela função dos leitores ou pela leitura de imagem, e o texto que a
guarda recusou nunca chega a ser separado. A separação é texto entrando e lista saindo, sem rede: nos 355
textos de Contagem do Mac ela leva 0,05 s na mediana e 0,4 s no maior (796 mil caracteres), medidos em 19/12/2026.
"""
from __future__ import annotations

import hashlib
import sys
from collections.abc import Callable
from typing import Any

from contato import correcao_das_partes
from contato import partes_do_documento_da_compra as partes

Pedir = Callable[[str, dict], Any]
Passo = Callable[[Pedir, str, int, str], Any]

OP_GRAVAR_PARTES = "partes_do_documento_da_compra.gravar"
MAXIMO_DO_TEXTO = 1_500_000   # o mesmo de documentos_da_compra.MAXIMO_DO_TEXTO: as partes saem do texto como o banco o guarda


def separar_em_partes(pedir: Pedir, chave_compra: str, sequencial_documento: int, texto: str) -> dict:
    """Separa o texto que o banco acabou de guardar e manda as partes com o md5 desse texto. O banco grava, refaz ou deixa intacto.
    O texto em branco não tem parte e vai com a lista vazia: se o documento tinha partes de outro texto, elas deixam de valer."""
    guardado = texto.replace("\x00", "")[:MAXIMO_DO_TEXTO]
    achadas = correcao_das_partes.separar_documento(chave_compra, sequencial_documento, guardado, cortado=partes.parou_no_teto(guardado, MAXIMO_DO_TEXTO))
    return pedir(OP_GRAVAR_PARTES, {"chave_compra": chave_compra, "documentos": [{
        "sequencial_documento": sequencial_documento, "versao_da_regra": partes.VERSAO_DA_REGRA,
        "md5_do_texto": hashlib.md5(guardado.encode("utf-8")).hexdigest(),
        "partes": [{**p.como_dicionario(), "texto": partes.texto_da_parte(guardado, p)} for p in achadas]}]})


# (nome, passo). Uma PR por passo acrescenta o dela aqui.
PASSOS: list[tuple[str, Passo]] = [("partes", separar_em_partes)]


def rodar(pedir: Pedir, chave_compra: str, sequencial_documento: int, texto: str) -> dict:
    falhas: list[str] = []
    for nome, passo in PASSOS:
        try:
            passo(pedir, chave_compra, sequencial_documento, texto)
        except Exception as erro:  # noqa: BLE001 - um passo que falha não derruba a leitura, e a falha vai para a resposta
            falhas.append(f"{nome}: {type(erro).__name__}")
            print(f"[depois-do-texto-novo] {nome} falhou em {chave_compra}/{sequencial_documento}: {type(erro).__name__}",
                  file=sys.stderr, flush=True)
    return {"passos": len(PASSOS), "falhas": falhas}
