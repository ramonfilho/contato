"""Os passos que a prefeitura faz fora do sistema, numa lista curta na página da compra (Decisão 277, 24/12/2026).

Entrada: a compra que compra_em_andamento.ler devolve, com a etapa em que ela está, a linha do plano anual e se algum item é de informática.
Processamento: cada lembrete só aparece quando a compra precisa dele e enquanto ainda dá tempo. Nenhum segura a compra, e ninguém digita nada.
Saída: [{texto, norma}], na ordem em que os passos acontecem. Os artigos foram lidos em contato/dados/base_dos_decretos/decretos_contagem.
"""
from __future__ import annotations

from typing import Any

from contato import etapas_da_compra as etapas


def lembretes(compra: dict[str, Any]) -> list[dict[str, str]]:
    agora = etapas.ORDEM[etapas.situar(compra)["etapa"]]
    linha_do_plano = (compra.get("pedido") or {}).get("linha_do_plano") or {}
    todos = (
        ("termo-de-referencia", True, "Veja se outro órgão já está comprando a mesma coisa, na lista das intenções de registro de preços.", "decreto 846/2023, artigo 12"),
        ("requisicao", bool(linha_do_plano.get("fora_do_plano")), "Peça o sim do secretário de Planejamento, porque a compra não está no plano anual.", "decreto 1.316/2024, artigos 13 e 14"),
        ("termo-de-referencia", bool(compra.get("de_informatica")), "Peça o parecer da Secretaria de Tecnologia da Informação, porque a compra tem item de informática.", "decreto 1.379/2024, artigo 1º"),
        ("requisicao", True, "Junte à requisição o checklist da Secretaria de Administração.", "decreto 361/2021, artigo 1º"),
        ("requisicao", True, "Mande a requisição à CCOAF, a câmara que libera o dinheiro, até 3 dias úteis antes da reunião da semana.", "decreto 361/2021, artigo 2º"))
    return [{"texto": texto, "norma": norma} for ate, precisa, texto, norma in todos if precisa and agora <= etapas.ORDEM[ate]]
