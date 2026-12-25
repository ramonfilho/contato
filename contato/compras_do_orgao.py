"""O endereço de uma compra no portal federal (PNCP), montado do número de controle.

Entrada: o número de controle (CNPJ-1-SEQUENCIAL/ANO).
O que acontece: o CNPJ, o ano e o sequencial saem do número e entram no endereço da página da compra.
Saída: o endereço, ou None quando o número não tem esse formato.

Quem usa: a cópia noturna das compras (contato/compras_da_copia.py), na compra do cliente e na de órgão fora da lista.
"""
from __future__ import annotations

PAGINA_DA_COMPRA = "https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}"


def link_da_compra(numero_controle: str | None) -> str | None:
    """O endereço da compra no portal, a partir do número de controle (CNPJ-1-SEQUENCIAL/ANO)."""
    try:
        chave, ano = (numero_controle or "").split("/")
        cnpj, _, sequencial = chave.split("-")
        return PAGINA_DA_COMPRA.format(cnpj=cnpj, ano=int(ano), sequencial=int(sequencial))
    except ValueError:
        return None
