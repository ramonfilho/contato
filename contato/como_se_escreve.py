"""A quantidade e o CNPJ como se escrevem aqui, na página e no PDF (28/12/2026).

Entrada: o valor como o banco o guarda. Processamento: põe o ponto, a vírgula, a barra e o traço no lugar. Saída: o texto.
Este arquivo não importa nada do sistema: a função do banco também o carrega, quando escreve o PDF do documento aprovado (contato/papel_da_compra.py).
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any


def quantidade_falada(valor: Any) -> str:
    """1.000 e 3,5, como se escreve aqui."""
    inteiro, _, resto = f"{Decimal(str(valor)).normalize():f}".partition(".")
    return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")


def cnpj_escrito(texto: str) -> str:
    """Com os pontos, a barra e o traço. O que não tem o formato de um CNPJ volta como veio."""
    return f"{texto[:2]}.{texto[2:5]}.{texto[5:8]}/{texto[8:12]}-{texto[12:]}" if re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", texto) else texto
