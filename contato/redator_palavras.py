"""As palavras que quem lê e quem escreve os documentos da compra comparam: o texto sem acento, o campo que falta, o número com a unidade e o endereço (27/12/2026).

Para que serve: a leitura da compra em andamento precisa destas expressões e não precisa das listas de exigências, que contato/redator_conferencia.py carrega. Fora daqui, a leitura do
painel levaria dois arquivos de dados que ela não usa. Quem usa: a ficha guardada, a leitura do termo, os trechos e a conferência do redator. Como se prova: tests/test_caminho_do_leitor.py.
"""
from __future__ import annotations

import re
import unicodedata

VEZ_DA_LEITURA = "leitura-"          # quem pega a vez de escrever com este começo é a leitura do documento inteiro, e a página diz "conferindo o documento"
FALTA = re.compile(r"\[FALTA:[^\]\n]{2,300}\]")
_ENDERECO = re.compile(r"(?i:\b(?:rua|avenida|av\.|pra[cç]a|rodovia|alameda|travessa|estrada))\s+(?:(?:de|da|do|das|dos|e)\s+)?[A-ZÀ-Ý][\wÀ-ÿ'.]+(?:\s+(?:de|da|do|das|dos|e|[A-ZÀ-Ý][\wÀ-ÿ'.]+))*"
                       r"(?:\s*,\s*(?:n[º°o.]*\s*)?\d[\d.]*)?")
_UNIDADES = (r"dias?|horas?|minutos?|meses|m[eê]s|anos?|semanas?|unidades?|pe[cç]as?|caixas?|pacotes?|kits?|pares|litros?|quilos?|kg|g|km|metros?|m2|m²|cm|mm|"
             r"pessoas?|servidores|alunos?|pacientes?|fam[ií]lias|vagas|postos|visitas|vezes|parcelas|por\s+cento|%")
_COM_UNIDADE = re.compile(r"(\d[\d.]*(?:,\d+)?)\s*(?:\([^)]{2,40}\)\s*)?(" + _UNIDADES + r")(?!\w)", re.IGNORECASE)


def simples(texto: str) -> str:
    """Sem acento, em minúscula e com um espaço só: a forma em que dois textos se comparam."""
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem).strip().lower()
