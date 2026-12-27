"""A escolha do item do Catálogo Federal pelo modelo, no Novo pedido (item 2.1, desenho de 27/12/2026).

Para que serve: a pessoa escreve "durex" e o Catálogo escreve FITA ADESIVA. A sugestão da busca aparece na hora em que ela sai do campo, e esta escolha chega em seguida e troca a sugestão.
Entrada: o texto que a pessoa escreveu numa linha do pedido.
Processamento:
1- O banco separa os finalistas sem modelo nenhum, pelo que os órgãos do país compraram com palavras parecidas (contato/compras_por_item.py).
2- O modelo médio lê os 12 primeiros em duas perguntas ao mesmo tempo: uma ele responde na hora, e na outra pensa antes. Em 100 compras reais de prefeituras, pensar sobe o acerto de 76 para 81.
   Mas o tempo e o custo da resposta são o quanto ele pensa (correlação de 0,99). Quando ele pensa muito, acerta tanto quanto a resposta direta. Por isso ele tem um teto de pensamento, e depois
   do teto ou do prazo vale a resposta direta.
3- Enquanto isso o modelo barato diz com que nomes o Catálogo chama a coisa, e o banco procura de novo com eles. Dali saem mais opções, e o item certo aparece entre elas em 98 dos 100.
Saída: os itens em ordem. O primeiro vai para a linha, e os outros são as opções que a pessoa vê se quiser trocar.
Falha: sem resposta do modelo, fica o primeiro da conta do banco. Sem o banco, vira EscolhaIndisponivel, e a linha fica com a sugestão que já estava. Nunca há aviso.
Tempo: até PRAZO_S, com o banco dentro. Custo: até uns 0,9 centavo de dólar por item. O CPF nunca vai na pergunta."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from contato import juiz_da_base_de_leitura as juiz
from contato.compras_por_item import palavras
from contato.porta_do_cpf import texto_sem_cpf

MODELO = juiz.MODELO                        # o barato, que diz os nomes
MODELO_QUE_ESCOLHE = "claude-sonnet-5-6"
FAMILIAS = Path(__file__).resolve().parent / "familias_do_catalogo.txt"
PRAZO_S = 2.8                 # do pedido da tela à resposta. A régua do Ramon é 3 segundos na tela
FINALISTAS_LIDOS = 12
MAXIMO_DE_NOMES = 8
OPCOES = 10
MAX_TOKENS_DOS_NOMES = 120
MAX_TOKENS_DIRETO = 60
MAX_TOKENS_PENSANDO = 280      # o que ele pensa conta aqui: o teto segura o tempo e o custo da pergunta mais cara
LETRAS_DA_DESCRICAO = 220
LETRAS_DO_EXEMPLO = 60
UNIDADES = frozenset(["mm", "cm", "ml", "kg", "mg", "lt", "litro", "metro", "grama", "polegada", "pol", "kgf", "mpa", "kv", "kva", "cv", "hp"])

ANTES_DAS_FAMILIAS = """Você traduz o pedido de compra de um servidor de prefeitura para os nomes do Catálogo Federal, a lista oficial de materiais e serviços do governo. Uma busca por palavras vai procurar cada nome que você escrever, e a primeira palavra do nome é a que ela exige.

As famílias do Catálogo com mais itens:
"""
DEPOIS_DAS_FAMILIAS = """
Como o Catálogo dá nome às coisas:
- O nome é técnico e genérico, no singular, com a coisa em primeiro lugar e sem marca. Band-aid é curativo, durex é fita adesiva, cotonete é haste flexível, geladeira é refrigerador, datashow é projetor multimídia, chapinha é prancha alisadora.
- Remédio é o princípio ativo, e não o nome da caixa: Tylenol é paracetamol. O sal entra no fim.
- Alimento fresco é o grupo: banana é fruta, alface é verdura in natura, cenoura é legume in natura, acém é carne bovina in natura, muçarela é queijo.
- Sigla vai por extenso.
- Pedido com uma ação (lavagem, conserto, instalação, aluguel, transporte, impressão) é serviço, mesmo quando começa pelo nome de um bem: a ação vem na frente, e o bem depois.
- Serviço começa pela palavra "serviço", e depois vem a ação que o Catálogo usa: serviço manutenção de ar condicionado, serviço locação de veículos, serviço confecção de faixas. No Catálogo os serviços são largos. Quem pede hora, diária ou quilômetro de uma máquina ou de um veículo está pedindo um serviço: locação de máquinas, locação de veículos ou transporte rodoviário, e não a máquina.
- Peça de veículo ou de equipamento é o nome da peça. A marca e o modelo do veículo ficam fora.

Como responder:
- Escreva sempre de 3 a 5 nomes, um por linha, do mais provável para o menos provável, e nada mais.
- Cada linha começa por uma palavra diferente, porque a busca exige a primeira. Pense em como a indústria, a norma técnica e o comércio chamam a mesma coisa.
- Se uma família da lista é a coisa pedida, copie o nome dela. A lista não tem todas.
- Não copie o pedido e não escreva medida, cor, marca nem quantidade: a busca já usa as do pedido.

Pedido: CHAPINHA PROFISSIONAL BIVOLT
prancha alisadora
alisador cabelo
modelador cabelo

Pedido: 200 KM RODADO DE VAN COM MOTORISTA
serviço locação de veículos
serviço transporte rodoviário de passageiros
serviço fretamento de van

Pedido: DATASHOW 3000 LUMENS
projetor multimídia
equipamento projeção
data show"""

ESCOLHA = """Um servidor de prefeitura escreveu um pedido de compra, e uma busca separou os finalistas do Catálogo Federal, a lista oficial de materiais e serviços do governo. Entre chaves está quantos órgãos do país já compraram cada um e como um deles descreveu a compra.

Escolha o item que um comprador experiente usaria para este pedido:
1. É a própria coisa pedida, com o mesmo uso. Quem escreve só o nome de uma coisa quer a coisa, e não um serviço feito com ela.
2. Nada do que a pessoa escreveu é contrariado. A mesma medida em outra unidade é igual.
3. O item mostra o que ela escreveu: um item genérico, que esconde uma característica pedida, perde para o que a mostra.
4. Uma característica que ela não escreveu só pesa contra o item quando muda o produto ou o uso.
5. No empate, vale o que mais órgãos compraram para a mesma coisa.

Responda numa linha só, e em nada mais, sem explicar: o código do melhor item, e depois dele o do segundo e o do terceiro melhores, separados por vírgula."""
DIRETO = "\n\nResponda já, sem pensar antes."


class EscolhaIndisponivel(RuntimeError):
    """O modelo não respondeu a tempo ou respondeu fora da forma. A linha fica com a sugestão que já estava."""


def _corpo(sistema: str, pergunta: str, max_tokens: int) -> dict[str, Any]:
    return {"model": MODELO, "max_tokens": max_tokens, "thinking": {"type": "disabled"},
            "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": pergunta}]}


def corpo_dos_nomes(texto: str) -> dict[str, Any]:
    return _corpo(ANTES_DAS_FAMILIAS + FAMILIAS.read_text(encoding="utf-8") + DEPOIS_DAS_FAMILIAS, f"Pedido: {_do_pedido(texto)}", MAX_TOKENS_DOS_NOMES)


def corpo_da_escolha(texto: str, itens: list[dict[str, Any]], pensando: bool) -> dict[str, Any]:
    linhas = [f"{i['codigo']}. {'Serviço' if i['tipo'] == 'servico' else 'Material'}. {i['descricao'][:LETRAS_DA_DESCRICAO]} {{{i['orgaos']} órgãos"
              f"{': ' + i['exemplo'][:LETRAS_DO_EXEMPLO] if i['exemplo'] else ''}}}" for i in itens[:FINALISTAS_LIDOS]]
    corpo = _corpo(ESCOLHA, f"Pedido: {_do_pedido(texto)}\n\nFinalistas:\n" + "\n".join(linhas) + ("" if pensando else DIRETO), MAX_TOKENS_PENSANDO if pensando else MAX_TOKENS_DIRETO)
    del corpo["thinking"]      # este modelo recusa o pensamento desligado: a instrução no fim da pergunta é o que faz ele responder na hora
    return {**corpo, "model": MODELO_QUE_ESCOLHE, "output_config": {"effort": "low"}}


def _custo(modelo: str, uso: dict[str, Any]) -> float:
    """O gasto de uma resposta, em dólar, pela tabela conferida (contato/precos_modelo.json). O que veio do cache custa menos."""
    preco = json.loads(Path(juiz.PRECOS).read_text(encoding="utf-8"))["modelos"][modelo]["faixas"][0]
    return sum((uso.get(campo) or 0) * preco[nome] for campo, nome in (("input_tokens", "entrada"), ("cache_creation_input_tokens", "cache_escrita_5m"),
                                                                       ("cache_read_input_tokens", "cache_leitura"), ("output_tokens", "saida"))) / 1e6


def _do_pedido(texto: str) -> str:
    return " ".join(texto_sem_cpf(texto).split())


def nomes(resposta: str) -> list[str]:
    """Os nomes que o modelo escreveu, um por linha, sem marcador nem repetição."""
    limpos = [re.sub(r"^[\s\-*•\d.)]+", "", linha).strip(" .;:\"'") for linha in resposta.splitlines()]
    return list(dict.fromkeys(n[:80] for n in limpos if len(n) >= 3))[:MAXIMO_DE_NOMES]


def na_ordem(resposta: str, itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os itens dos códigos que o modelo respondeu, na ordem dele. Código que não estava na pergunta não conta."""
    por_codigo = {str(i["codigo"]): i for i in reversed(itens[:FINALISTAS_LIDOS])}
    return [por_codigo[c] for c in dict.fromkeys(re.findall(r"\d+", resposta)) if c in por_codigo]


def diferentes(itens: list[dict[str, Any]], quantos: int = 3) -> list[dict[str, Any]]:
    """Os primeiros da lista que mudam a compra de verdade: poste de concreto, de aço e de madeira, e não três tamanhos do mesmo (Decisão 319, 27/12/2026).
    Cada um diz uma coisa que os outros não dizem, sem contar números e medidas. Vazio quando não há pelo menos dois assim: a linha fica com um item só, como sempre."""
    ditas: list[tuple[dict[str, Any], set[str]]] = []
    for item in itens:
        dele = {p for p in palavras(item["descricao"]) if not p[0].isdigit() and p not in UNIDADES} | {item["tipo"]}
        if all(dele - outro and outro - dele for _, outro in ditas):
            ditas.append((item, dele))
    return [i for i, _ in ditas[:quantos]] if len(ditas) > 1 else []


def escolher(texto: str, finalistas: Callable[[list[str]], list[dict[str, Any]]], chave: str, chamada: Callable[..., dict] | None = None,
             prazo_s: float = PRAZO_S) -> dict[str, Any]:
    """{"itens": em ordem, "por": quem escolheu o primeiro (pensando, direto ou conta), "a_vista": até três itens
    diferentes de verdade, quando falta informação no pedido e as duas respostas do modelo não concordam, ou nenhum quando concordam, "custo": em dólar}.
    finalistas(nomes) devolve os do banco, em ordem, com os nomes que o modelo barato disse ou sem nenhum."""
    chamada = chamada or juiz.chamar
    ate = time.perf_counter() + prazo_s
    gastos: list[float] = []

    def falta() -> float:
        return max(0.0, ate - time.perf_counter())

    def perguntar(corpo: dict[str, Any]) -> str:
        dado = chamada(chave, corpo, tempo=max(0.1, falta()))
        gastos.append(_custo(corpo["model"], dado.get("usage") or {}))
        return juiz._texto_da_resposta(dado)

    def pelos_nomes() -> list[dict[str, Any]]:
        ditos = nomes(perguntar(corpo_dos_nomes(texto)))
        return finalistas(ditos) if ditos else []

    def pronto(futuro: Future, espera: float) -> list[dict[str, Any]]:
        try:
            return futuro.result(timeout=espera)
        except Exception:  # noqa: BLE001  (a resposta que falhou ou demorou fica de fora, e as outras seguem)
            return []

    fila = ThreadPoolExecutor(3)
    try:
        dos_nomes = fila.submit(pelos_nomes)
        itens = finalistas([])
        if not itens:
            raise EscolhaIndisponivel("nenhum item para escolher")
        direto, pensando = (fila.submit(lambda corpo: na_ordem(perguntar(corpo), itens), corpo_da_escolha(texto, itens, p)) for p in (False, True))
        pensados = pronto(pensando, falta())
        diretos, com_nomes = pronto(direto, falta()), pronto(dos_nomes, falta())
    finally:
        fila.shutdown(wait=False, cancel_futures=True)
    escolhidos = pensados or diretos or itens[:1]
    todos = {(i["tipo"], i["codigo"]): i for i in reversed([*escolhidos[:3], *diretos[:2], *com_nomes[:6], *itens])}
    ordem = dict.fromkeys((i["tipo"], i["codigo"]) for i in [*escolhidos[:3], *diretos[:2], *com_nomes[:6], *itens])
    escolha = [todos[c] for c in ordem][:OPCOES]
    em_duvida = not (pensados and diretos and pensados[0] is diretos[0])
    return {"itens": escolha, "a_vista": diferentes(escolha) if em_duvida else [], "por": "pensando" if pensados else "direto" if diretos else "conta", "custo": sum(gastos)}
