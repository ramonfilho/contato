"""Os passos que a prefeitura faz fora do sistema, numa lista curta na página da compra (Decisão 277, 24/12/2026).

Entrada: a compra que compra_em_andamento.ler devolve, com a etapa em que ela está, se a compra está no plano anual e se algum item é de informática.
Processamento: cada lembrete só aparece quando a compra precisa dele e enquanto ainda dá tempo. Nenhum segura a compra, e ninguém digita nada.
Saída: [{texto, norma, link}], na ordem em que os passos acontecem. Os artigos foram lidos em contato/dados/base_dos_decretos/decretos_contagem.
"""
from __future__ import annotations

from typing import Any

from contato import etapas_da_compra as etapas


# a consulta pública do Compras.gov.br, sem senha. O endereço é o que o próprio portal dá em gov.br/compras, na página Consulta Detalhada (conferido em 02/01/2027)
CONSULTA_DAS_INTENCOES = "https://www2.comprasnet.gov.br/siasgnet-irp/consultarIRPComprasNet.do?method=iniciar"


def lembretes(compra: dict[str, Any]) -> list[dict[str, str]]:
    agora = etapas.ORDEM[etapas.situar(compra)["etapa"]]
    no_plano = (compra.get("pedido") or {}).get("linha_do_plano") or {}
    todos = (
        ("termo-de-referencia", True, "Veja se outro órgão já avisou que vai comprar a mesma coisa. O aviso se chama intenção de registro de preços.", "Decreto 846/2023, artigo 12"),
        ("requisicao", bool(no_plano.get("fora_do_plano")), "Peça o sim do secretário de Planejamento, porque a compra não está no plano anual.", "decreto 1.316/2024, artigos 13 e 14"),
        ("termo-de-referencia", bool(compra.get("de_informatica")), "Peça o parecer da Secretaria de Tecnologia da Informação, porque a compra tem item de informática.", "decreto 1.379/2024, artigo 1º"))
    return [{"texto": texto, "norma": norma, "link": CONSULTA_DAS_INTENCOES if "846/2023" in norma else ""} for ate, precisa, texto, norma in todos if precisa and agora <= etapas.ORDEM[ate]]
