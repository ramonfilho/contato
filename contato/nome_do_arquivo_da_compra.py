"""Que documento um arquivo da compra é, pelo título que o órgão deu a ele no portal nacional (24/12/2026).

Para que serve: o portal pede que o órgão escolha o tipo de cada arquivo, e o termo de referência também sai como "Outros Documentos" ou "Ato que
autoriza a Contratação Direta". Quem escolhia o arquivo só pelo tipo não o baixava. Na amostra de 24/12/2026, das 25 compras em que o edital só traz
a folha de rosto do termo, 6 têm o termo inteiro no portal com outro tipo ("PROJ._BASICO_LICITA__O_Campo.pdf", "TERMO_DE_REFER_NCIA_Aud.pdf").
O que consome: o título do arquivo na lista do portal, que muitas vezes chega sem acento, com sublinhado no lugar da letra ("REFER_NCIA").
Quem usa: o leitor dos documentos (contato/documentos_da_compra_leitor.py), a entrega do edital de outro órgão
(contato/entrega_do_edital_de_fora.py) e a busca fora de Contagem (contato/busca_fora_de_contagem.py).
Como se prova: tests/test_nome_do_arquivo_da_compra.py, com os títulos reais da amostra.

O título só diz o que vale a pena baixar. Quem diz se o texto é mesmo o termo é a separação em partes (contato/partes_do_documento_da_compra.py).
"""
from __future__ import annotations

import re

from contato.partes_do_documento_da_compra import ESTUDO_TECNICO, TERMO_DE_REFERENCIA, dobra

# O acento que o portal trocou por sublinhado vira espaço ("refer ncia", "b sico", "t cnico"). "TR" e "ETP" só valem como palavra inteira.
_TERMO = re.compile(r"\btermo de refer ?e?ncia\b|\bproj(?:eto)? b ?a?sico\b|\btr\b")
_ESTUDO = re.compile(r"\bestudo t ?e?cnico prelim|\betp\b")
# O documento SOBRE o termo: a resposta, a análise, o recurso e a ata que o citam no título.
_FALA_DO_TERMO = re.compile(r"\b(?:rel|relat ?o?rio|an ?a?lise|parecer|julgamento|respostas?|esclarecimentos?|questionamentos?|impugna\w*|recursos?|contrarraz\w*|link|"
                            r"comunicado|ata|erratas?|retifica\w*|adjudica\w*|homologa\w*|revoga\w*|dilig ?e?ncias?|pedidos?|publica\w*|extrato|ratifica\w*)\b")


def documento_do_titulo(titulo: object) -> str | None:
    """TERMO_DE_REFERENCIA, ESTUDO_TECNICO ou None, quando o título não diz ou é de um documento que só fala do termo."""
    if not isinstance(titulo, str):
        return None
    limpo = " ".join(re.sub(r"[^a-z0-9]+", " ", dobra(titulo)).split())
    if _FALA_DO_TERMO.search(limpo):
        return None
    return TERMO_DE_REFERENCIA if _TERMO.search(limpo) else ESTUDO_TECNICO if _ESTUDO.search(limpo) else None
