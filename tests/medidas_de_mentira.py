"""As três perguntas que mexem no preço, de mentira, no formato que contato/medidas_do_preco.py devolve (o alto do corte da construção, 27/12/2026, 17:14). Serve aos testes e à prova das telas."""
from __future__ import annotations

from typing import Any


def _medida(chave: str, pergunta: str, por_que: str, sugestao: str, origem: str, peso: int = 3) -> dict[str, Any]:
    return {"chave": chave, "item": 1, "pergunta": pergunta, "por_que": por_que, "sugestao": sugestao, "origem": origem, "resposta": "", "peso": peso}


PESQUISA = {"simples": False, "origem": "Quatro termos de referência de outros órgãos.", "medidas": [
    _medida("i1_visitas_por_mes", "Quantas visitas por mês?", "O preço do mês muda com o número de visitas.", "1 visita", "o valor mais comum em 3 de 4 termos de referência de outros órgãos"),
    _medida("i1_potencia_dos_aparelhos", "Qual é a potência dos aparelhos?", "O aparelho maior leva mais tempo e mais peça.", "de 9.000 a 24.000 BTU", "o valor mais comum em 2 de 4 termos de referência de outros órgãos"),
    _medida("i1_pecas", "Quem paga as peças?", "Com a peça dentro do preço, a empresa cobra mais por mês.", "", ""),
    _medida("i1_cor", "Qual é a cor?", "A cor não muda o preço.", "", "", 1)]}
SIMPLES = {"simples": True, "origem": "O pedido já diz tudo.", "medidas": []}


def perguntas(pesquisa: dict[str, Any] | None) -> list[dict[str, Any]]:
    p = pesquisa or {}
    return [] if p.get("simples") else [{k: m[k] for k in ("chave", "item", "pergunta", "por_que", "sugestao", "origem", "resposta")} for m in p.get("medidas") or [] if m["peso"] >= 2][:3]


def responder(pesquisa: dict[str, Any], respostas: dict[str, str]) -> dict[str, Any]:
    return {**pesquisa, "medidas": [{**m, "resposta": respostas[m["chave"]]} if m["chave"] in respostas else m for m in pesquisa["medidas"]]}
