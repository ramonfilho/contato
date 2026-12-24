"""Os outros nomes do bem ou serviço de um pedido, para a busca em outros órgãos (item 0.1.12, Decisão 219, 23/12/2026).

Para que serve: a busca acha a compra pelas palavras do objeto. Quando outro órgão chama a mesma coisa por outro nome, a compra certa nem entra
na lista. Aqui o modelo barato escreve de 3 a 5 outros nomes, e a busca roda também com cada um.
O que consome: a chave da Anthropic que o juiz já usa (contato/juiz_da_base_de_leitura.py). Nada em banco.
Quem usa: contato/entrega_do_edital_de_fora.py, só com CONTATO_ENTREGA_OUTROS_NOMES em "1".
Como se prova: tests/test_outros_nomes.py (sem rede).

Entrada: o objeto do pedido. O que acontece: 1- o modelo escreve os nomes, um por linha (`pedir`), 2- quem chama busca com cada nome, 3- `juntar`
faz uma lista só. As compras da busca do pedido vêm primeiro, e as dos nomes entram nos lugares que sobram, porque um nome curto dá nota alta a muita
coisa: nos 41 pedidos de 23/12/2026, misturar tudo com Minas na frente tirou da lista as compras certas de 14 a 19 pedidos.
Saída: os nomes e o custo, e a lista única com `nota`.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from contato import juiz_da_base_de_leitura as juiz

MAXIMO_DE_NOMES = 5
TAMANHO_DO_NOME = (4, 140)
MAX_TOKENS = 200                 # cinco nomes curtos têm uns 60 tokens
SISTEMA = ("Órgãos públicos compram a mesma coisa com nomes diferentes. Escreva de 3 a 5 outros nomes que o objeto da compra de outro órgão usaria para o "
           "mesmo bem ou serviço principal do pedido. Um nome por linha, com 2 a 6 palavras, do jeito que sai no edital. Não repita as palavras do "
           "pedido quando houver outra forma de dizer. Não escreva órgão, cidade, bairro, rua, nome próprio, quantidade nem explicação. Responda só com os nomes.\n"
           "Exemplo, para \"contratação de carro-pipa\": transporte de água potável, caminhão tanque para abastecimento de água, "
           "distribuição de água por caminhão.")
MARCADOR = re.compile(r"^[\s\-*•\"']*(?:\d{1,2}[.)]\s*)?[\"']?")


def corpo(objeto: str) -> dict[str, Any]:
    return {"model": juiz.MODELO, "max_tokens": MAX_TOKENS, "system": SISTEMA, "thinking": {"type": "disabled"},
            "messages": [{"role": "user", "content": f"Pedido: {' '.join(objeto.split())}\n\nOutros nomes:"}]}


def ler(resposta: str) -> list[str]:
    """Os nomes da resposta, sem marcador, sem repetir e sem linha longa, que é explicação."""
    nomes: list[str] = []
    for linha in resposta.splitlines():
        nome = MARCADOR.sub("", linha).strip(" .;,\"'")
        if TAMANHO_DO_NOME[0] <= len(nome) <= TAMANHO_DO_NOME[1] and not nome.endswith(":") and nome.lower() not in {n.lower() for n in nomes}:
            nomes.append(nome)
    return nomes[:MAXIMO_DE_NOMES]


def pedir(objeto: str, chave: str, tempo: float, chamada: Callable[..., dict] | None = None) -> dict[str, Any]:
    """{"nomes", "custo_usd"}. Levanta ErroDoJuiz quando o modelo não responde. A resposta cortada vale pelos nomes que trouxe."""
    dado = (chamada or juiz.chamar)(chave, corpo(objeto), tempo=tempo)
    texto = "".join(b.get("text", "") for b in dado.get("content") or [] if isinstance(b, dict) and b.get("type") == "text")
    return {"nomes": ler(texto), "custo_usd": round(juiz.custo_em_dolar(dado.get("usage") or {}), 8)}


def juntar(do_pedido: list[dict[str, Any]], dos_nomes: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Uma lista só: primeiro as compras da busca do pedido, na ordem dela, e depois as que só os outros nomes acharam, da nota maior para a menor.
    A `nota` é a média das notas da compra em todas as buscas, com zero onde ela não apareceu.
    A que só os nomes acharam leva `so_pelos_nomes`, para continuar atrás das outras quando a lista muda de ordem (o topo dela é o que a tela
    mostra quando o modelo não escolhe nenhuma). Minas vem na frente em cada uma das duas partes."""
    buscas = [do_pedido, *dos_nomes]
    compras: dict[str, dict[str, Any]] = {}
    soma: dict[str, float] = {}
    for busca in buscas:
        for c in busca:
            compras.setdefault(c["chave"], c)
            soma[c["chave"]] = soma.get(c["chave"], 0.0) + (c.get("semelhanca") or 0.0)
    com_nota = {k: {**c, "nota": round(soma[k] / len(buscas), 4)} for k, c in compras.items()}
    originais = [com_nota.pop(c["chave"]) for c in do_pedido]
    return originais + sorted(({**c, "so_pelos_nomes": True} for c in com_nota.values()), key=lambda c: (c.get("uf") != "MG", -c["nota"]))
