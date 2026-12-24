"""Que documento um arquivo da compra é, pelo título que o órgão deu a ele no portal nacional (24/12/2026).

Para que serve: o portal pede que o órgão escolha o tipo de cada arquivo, e o termo de referência também sai como "Outros Documentos" ou "Ato que
autoriza a Contratação Direta". Quem escolhia o arquivo só pelo tipo não o baixava. Na amostra de 24/12/2026, das 25 compras em que o edital só traz
a folha de rosto do termo, 6 têm o termo inteiro no portal com outro tipo ("PROJ._BASICO_LICITA__O_Campo.pdf", "TERMO_DE_REFER_NCIA_Aud.pdf").
O que consome: o título do arquivo na lista do portal, que muitas vezes chega sem acento, com sublinhado no lugar da letra ("REFER_NCIA").
Quem usa: o leitor dos documentos (contato/documentos_da_compra_leitor.py), a entrega do edital de outro órgão
(contato/entrega_do_edital_de_fora.py) e a busca fora de Contagem (contato/busca_fora_de_contagem.py).
Como se prova: tests/test_nome_do_arquivo_da_compra.py, com títulos reais. Nos arquivos da base que o portal já marca como termo, o título o reconhece em
58 de 63, e nos marcados como estudo, em 31 de 35 (24/12/2026). Os que faltam têm título que não diz nada ("Arquivo.pdf").

O título só diz o que vale a pena baixar. Quem diz se o texto é mesmo o termo é a separação em partes (contato/partes_do_documento_da_compra.py).
"""
from __future__ import annotations

import re

from contato.partes_do_documento_da_compra import ESTUDO_TECNICO, TERMO_DE_REFERENCIA, dobra

# O acento que o portal trocou por sublinhado vira espaço ("refer ncia", "b sico", "t cnico"). "TR" e "ETP" só valem como palavra inteira, com ou sem o
# número colado ("TR200115").
_TERMO = re.compile(r"\bt(?:ermos?)? ?(?:de ?)?refer ?e?ncias?(?![a-z])|\bproj(?:eto)? ?b ?a?sico(?![a-z])|\btr\d*\b")
_ESTUDO = re.compile(r"\bestudos? t ?e?cnicos? prelim|\betp\d*\b")
# O documento SOBRE o termo. Estas palavras dizem isso em qualquer lugar do título ("Termo de referência - errata").
_FALA_DO_TERMO = re.compile(r"\b(?:erratas?|impugna\w*|esclarecimentos?|questionamentos?|respostas?|contrarraz\w*|homologa\w*|adjudica\w*|revoga\w*|ratifica\w*)\b")
# E estas só antes do nome do termo ("Relatório de análise do termo de referência"). Depois dele são o assunto da compra: "TR análises clínicas",
# "Termo de Referência Recursos Humanos", "TR link de internet".
_FALA_DO_QUE_VEM_DEPOIS = re.compile(r"\b(?:rel|relat ?o?rio|an ?a?lises?|parecer|julgamento|recursos?|link|comunicado|ata|retificac\w*|retifica o|dilig ?e?ncias?|pedidos?|"
                                     r"publicac\w*|publica o|extrato)\b")


def documento_do_titulo(titulo: object) -> str | None:
    """TERMO_DE_REFERENCIA, ESTUDO_TECNICO ou None, quando o título não diz ou é de um documento que só fala do termo."""
    if not isinstance(titulo, str):
        return None
    limpo = " ".join(re.sub(r"[^a-z0-9]+", " ", dobra(titulo)).split())
    achou = _TERMO.search(limpo) or _ESTUDO.search(limpo)
    if not achou or _FALA_DO_TERMO.search(limpo) or _FALA_DO_QUE_VEM_DEPOIS.search(limpo[:achou.start()]):
        return None
    return TERMO_DE_REFERENCIA if achou.re is _TERMO else ESTUDO_TECNICO
