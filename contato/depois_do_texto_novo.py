"""O que roda depois que o banco guarda um texto novo de um documento da compra (19/12/2026).

Entrada: a função que chama o banco do piloto, a chave da compra, o sequencial do arquivo e o texto que o banco acabou de guardar
(a resposta de documentos_da_compra.gravar_texto disse gravado = true). Quem chama é a função dos leitores
(contato/documentos_da_compra_leitor.py), depois da pdfminer, e a leitura de imagem (contato/leitura_de_imagem.py), depois do OCR.
O que acontece: cada passo de PASSOS recebe o mesmo texto, na ordem. Um passo que falha não para os outros nem a leitura: a falha
volta na resposta e no log da rodada, e o texto continua guardado.
Saída: {"passos": quantos rodaram, "falhas": [nome do passo e o tipo do erro]}.

Hoje PASSOS está vazia. A separação do texto em partes (PR 190, contato/partes_do_documento.py, operação do banco
partes_do_documento_da_compra.gravar) entra aqui depois do merge dela, com um passo que chama separar_em_partes(texto) e grava as partes
pela operação do banco. Assim o texto novo de cada dia ganha as partes no mesmo passo em que entra, e o texto que a guarda recusou
nunca chega a ser separado.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

Pedir = Callable[[str, dict], Any]
Passo = Callable[[Pedir, str, int, str], Any]

# (nome, passo). Uma PR por passo acrescenta o dela aqui.
PASSOS: list[tuple[str, Passo]] = []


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
