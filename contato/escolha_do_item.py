"""A escolha do item do Catálogo Federal pelo modelo, no Novo pedido (item 2.1, 27/12/2026).

Para que serve: a busca de contato/encaixe_no_catalogo.py compara palavra com palavra, e a pessoa escreve "durex" onde o Catálogo escreve FITA ADESIVA.
Ela acertou 73 de 120 pedidos reais de prefeitura, e a régua do Ramon é "9 de 10 certo e 10 de 10 entre as opções" (21/12/2026).
Entrada: o texto que a pessoa escreveu numa linha do pedido.
Processamento:
1- Dois modelos dizem ao mesmo tempo com que nomes o Catálogo chama aquilo: o barato, com a lista das famílias maiores do Catálogo na frente (familias_do_catalogo.txt), e o médio, sem lista,
   que conhece as marcas, os remédios pelo nome da caixa e os nomes técnicos. Em 80 pedidos reais de prefeituras (27/12/2026), o item certo passou de 64 para 70 em cada 76 com o segundo.
2- O banco procura cada nome junto com o resto do pedido e devolve até uns 70 itens (encaixe_no_catalogo.para_o_modelo).
3- O modelo põe em ordem os 10 que melhor atendem o pedido, em três respostas ao mesmo tempo. O escolhido é o que duas delas põem em primeiro.
Saída: os itens na ordem do modelo. A tela junta com os que ela já mostrava (contato/tela_do_piloto.py).
Falha: qualquer erro ou demora vira EscolhaIndisponivel, e a linha fica com a sugestão que já estava, sem aviso nenhum.
Tempo: a sugestão da busca aparece na hora em que a pessoa sai do campo. A do modelo chega depois, em até PRAZO_S, enquanto ela escreve a linha seguinte.
Custo: dois textos fixos, guardados no cache do modelo (mínimo de 512 pedaços de palavra no Haiku 5.5), e o pedido depois deles. O CPF nunca vai na pergunta."""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from contato import juiz_da_base_de_leitura as juiz
from contato.porta_do_cpf import texto_sem_cpf

MODELO = juiz.MODELO
MODELO_DOS_NOMES = "claude-sonnet-5-6"      # uma pergunta curta por item, sem a lista das famílias: US$ 0,002
FAMILIAS = Path(__file__).resolve().parent / "familias_do_catalogo.txt"
PRAZO_S = 6.0                 # a pessoa não espera: depois disso a resposta não muda mais a linha
MAXIMO_DE_NOMES = 8
ESPERA_DO_MEDIO_S = 1.5       # o médio que passa disso fica de fora, e os nomes do barato seguem sozinhos: a pessoa não espera por ele
VOTOS = 3                     # nos 120 pedidos, um voto acerta de 94 a 98 pelo código exato, e a maioria de três acerta 100, com 0,1 s a mais
ESCOLHIDOS = 10
MAX_TOKENS_DOS_NOMES = 120
MAX_TOKENS_DO_MEDIO = 300       # ele pensa pouco antes de responder, e o que ele pensa conta aqui
MAX_TOKENS_DA_ESCOLHA = 400
TAMANHO_DO_ITEM = 420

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

NOMES_PELO_MEDIO = """Você traduz o pedido de compra de um servidor de prefeitura para os nomes do Catálogo Federal, a lista oficial de materiais e serviços do governo. Os nomes dele são técnicos e genéricos, no singular, com a coisa em primeiro lugar e sem marca.
Se o pedido cita uma marca, um modelo ou o nome da caixa de um remédio, diga o que aquilo é: o princípio ativo, a peça, o produto.
Se o fornecedor faz, troca, conserta, aluga, examina, ensina, apresenta ou licencia alguma coisa, é serviço: comece o nome pela palavra "serviço", e depois a ação.
Escreva 5 nomes diferentes, um por linha, do mais provável para o menos provável, cada um com até 4 palavras, e nada mais. Pense em como a indústria, a norma técnica, o comércio e um almoxarifado antigo chamariam a mesma coisa, e inclua a família mais larga em que ela caberia."""

SISTEMA_DA_ESCOLHA = f"""Você escolhe o item do Catálogo Federal, a lista oficial de materiais e serviços do governo, que atende o pedido de compra de um servidor de prefeitura. Você recebe o pedido, do jeito que a pessoa escreveu, e uma lista numerada de itens, separados por família, com a classe de cada família.

Responda em duas linhas, e em nada mais:
Análise: em até 40 palavras, a coisa que o pedido quer, as características escritas nele, e em que os dois ou três itens mais próximos diferem.
Itens: os números dos {ESCOLHIDOS} itens que melhor atendem o pedido, do melhor para o pior, separados por vírgula.
O primeiro número é o item que vai para a compra, e os outros são as opções que a pessoa vê se quiser trocar. Se a lista tem menos de {ESCOLHIDOS} itens, responda todos.

Como escolher, nesta ordem:
1. O item é a mesma coisa que o pedido pede: o próprio produto, e não uma peça, um acessório, um insumo ou a embalagem dele. Quem pede um serviço recebe um item de serviço, e quem pede um material recebe um material. É serviço a troca, o conserto, o aluguel, o exame, a apresentação, o curso, a obra e a camada aplicada, a refeição pronta entregue (marmita, lanche) e a licença ou assinatura de programa de computador. Hora, diária ou quilômetro de máquina ou de veículo é locação. Programa por assinatura, por prazo ou de plataforma na internet é software como serviço (SaaS), licença sem prazo é licenciamento de direitos permanentes, e o material chamado SOFTWARE só serve quando a lista não tem nenhum dos dois.
2. O que a pessoa escreveu manda. Compare uma por uma a medida, a capacidade, a dose, a concentração, a tensão, o material, a cor, o tipo, o uso e a forma. Fica na frente o item que bate com mais coisas escritas no pedido. A mesma medida em outra unidade é igual: 50 cm são 500 mm, 1 litro são 1.000 ml, 1 g são 1.000 mg.
3. Item com uma medida, dose ou capacidade diferente da pedida fica atrás do item da mesma coisa que não diz a medida.
4. Característica que o item traz e o pedido não escreveu só pesa contra ele quando muda o produto ou o uso, como o modelo feito para um ambiente especial, para uso veterinário ou para outro público. Entre dois itens iguais no resto, prefira o mais simples e o mais comum numa prefeitura. O tipo que quase todo mundo compra é o que a pessoa quer quando não diz o tipo.
5. Quando o pedido é genérico, prefira o item genérico da coisa.
6. Use a classe da família para não trocar de produto por causa de uma palavra igual: folha de papel não é folha de porta, e cabo de vassoura não é cabo elétrico.
7. Nas outras opções, ponha primeiro as que também servem para o pedido, com a medida certa, e depois as variações mais próximas. Quando você tiver dúvida entre duas famílias, ponha pelo menos dois itens de cada uma."""


class EscolhaIndisponivel(RuntimeError):
    """O modelo não respondeu a tempo ou respondeu fora da forma. A linha fica com a sugestão que já estava."""


def _corpo(sistema: str, pergunta: str, max_tokens: int) -> dict[str, Any]:
    return {"model": MODELO, "max_tokens": max_tokens, "thinking": {"type": "disabled"},
            "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": pergunta}]}


def corpo_dos_nomes(texto: str) -> dict[str, Any]:
    return _corpo(ANTES_DAS_FAMILIAS + FAMILIAS.read_text(encoding="utf-8") + DEPOIS_DAS_FAMILIAS, f"Pedido: {_do_pedido(texto)}", MAX_TOKENS_DOS_NOMES)


def corpo_dos_nomes_pelo_medio(texto: str) -> dict[str, Any]:
    corpo = _corpo(NOMES_PELO_MEDIO, f"Pedido: {_do_pedido(texto)}", MAX_TOKENS_DO_MEDIO)
    del corpo["thinking"]      # este modelo não aceita o pensamento desligado, e o esforço baixo é o jeito de ele quase não pensar
    return {**corpo, "model": MODELO_DOS_NOMES, "output_config": {"effort": "low"}}


def e_servico(resposta_do_medio: str) -> bool:
    """O modelo médio começa o primeiro nome por "serviço" quando o pedido é para alguém fazer, e não para entregar."""
    ditos = nomes(resposta_do_medio)
    return bool(ditos) and ditos[0].lower().startswith("serviç")


def corpo_da_escolha(texto: str, itens: list[dict[str, Any]], servico: bool = False) -> dict[str, Any]:
    dica = "\nO pedido é de um serviço: o primeiro número é de um item da família [serviço], mesmo que o nome dele seja largo." if servico else ""
    return _corpo(SISTEMA_DA_ESCOLHA, f"Pedido: {_do_pedido(texto)}{dica}\n\nItens:\n{lista(itens)[0]}", MAX_TOKENS_DA_ESCOLHA)


def _custo(modelo: str, uso: dict[str, Any]) -> float:
    """O gasto de uma resposta, em dólar, pela tabela conferida (contato/precos_modelo.json). O que veio do cache custa menos."""
    preco = json.loads(Path(juiz.PRECOS).read_text(encoding="utf-8"))["modelos"][modelo]["faixas"][0]
    return sum((uso.get(campo) or 0) * preco[nome] for campo, nome in (("input_tokens", "entrada"), ("cache_creation_input_tokens", "cache_escrita_5m"),
                                                                       ("cache_read_input_tokens", "cache_leitura"), ("output_tokens", "saida"))) / 1e6


def _do_pedido(texto: str) -> str:
    return " ".join(texto_sem_cpf(texto).split())


def _familia(item: dict[str, Any]) -> tuple[str, str]:
    """(o nome da família, o resto da descrição). No material o nome vem antes da primeira vírgula, e o serviço não tem características."""
    descricao = " ".join(item["descricao"].split())
    if item["tipo"] == "servico":
        return "serviço", descricao
    nome, _, resto = descricao.partition(",")
    return nome.strip(), resto.strip()


def lista(itens: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """(o texto da lista, os itens na ordem dos números). Os da mesma família ficam juntos, e o nome dela aparece uma vez só."""
    familias: dict[tuple[str, str], list[tuple[dict[str, Any], str]]] = {}
    for item in itens:
        nome, resto = _familia(item)
        familias.setdefault((nome, item.get("classe") or ""), []).append((item, resto))
    linhas, ordem = [], []
    for (nome, classe), de_la in familias.items():
        linhas.append(f"[{nome}{f', classe {classe.lower()}' if classe else ''}]")
        for item, resto in de_la:
            ordem.append(item)
            linhas.append(f"{len(ordem)}. {resto[:TAMANHO_DO_ITEM] or 'sem outra característica'}")
    return "\n".join(linhas), ordem


def nomes(resposta: str) -> list[str]:
    """Os nomes que o modelo escreveu, um por linha, sem marcador nem repetição."""
    limpos = [re.sub(r"^[\s\-*•\d.)]+", "", linha).strip(" .;:\"'") for linha in resposta.splitlines()]
    return list(dict.fromkeys(n[:80] for n in limpos if len(n) >= 3))[:MAXIMO_DE_NOMES]


def na_ordem(resposta: str, itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os itens dos números que o modelo respondeu, na ordem dele. Número fora da lista não conta."""
    _, ordem = lista(itens)
    depois = re.split(r"(?i)\bitens\W*:", resposta)[-1] if re.search(r"(?i)\bitens\W*:", resposta) else resposta.splitlines()[-1]
    numeros = [int(n) for n in re.findall(r"\d+", depois)]      # a linha da análise também tem números, e não conta
    return [ordem[n - 1] for n in dict.fromkeys(numeros) if 1 <= n <= len(ordem)][:ESCOLHIDOS]


def pela_maioria(votos: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Os itens das respostas numa lista só: na frente o que duas ou mais puseram em primeiro, e os outros pela soma das posições."""
    chave = lambda i: (i["tipo"], i["codigo"])  # noqa: E731
    primeiros = Counter(chave(v[0]) for v in votos if v)
    pontos: Counter = Counter()
    itens = {}
    for voto in votos:
        for posicao, item in enumerate(voto):
            pontos[chave(item)] += ESCOLHIDOS - posicao
            itens[chave(item)] = item
    return [itens[c] for c in sorted(itens, key=lambda c: (-primeiros[c] if primeiros[c] >= 2 else 0, -pontos[c], c))][:ESCOLHIDOS]


def escolher(texto: str, buscar: Callable[[list[str]], list[dict[str, Any]]], chave: str, chamada: Callable[..., dict] | None = None,
             prazo_s: float = PRAZO_S, espera_do_medio_s: float = ESPERA_DO_MEDIO_S) -> dict[str, Any]:
    """{"itens": os escolhidos em ordem, "nomes": os que o modelo disse, "custo": em dólar}. buscar(nomes) devolve os candidatos do banco."""
    chamada = chamada or juiz.chamar
    ate = time.perf_counter() + prazo_s
    custo = 0.0

    def perguntar(corpo: dict[str, Any]) -> tuple[str, float]:
        falta = ate - time.perf_counter()
        if falta <= 0:
            raise EscolhaIndisponivel("o prazo acabou")
        try:
            dado = chamada(chave, corpo, tempo=falta)
            return juiz._texto_da_resposta(dado), _custo(corpo["model"], dado.get("usage") or {})
        except juiz.ErroDoJuiz as erro:
            raise EscolhaIndisponivel(str(erro)) from None

    def votar(corpo: dict[str, Any], itens: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float]:
        try:
            resposta, gasto = perguntar(corpo)
        except EscolhaIndisponivel:
            return [], 0.0
        return na_ordem(resposta, itens), gasto

    def dizer_os_nomes(corpo: dict[str, Any]) -> tuple[str, float]:
        try:
            return perguntar(corpo)
        except EscolhaIndisponivel:
            return "", 0.0

    comeco = time.perf_counter()
    fila = ThreadPoolExecutor(2)
    medio, barato = fila.submit(dizer_os_nomes, corpo_dos_nomes_pelo_medio(texto)), fila.submit(dizer_os_nomes, corpo_dos_nomes(texto))
    fila.shutdown(wait=False)
    do_barato = barato.result()
    try:
        do_medio = medio.result(timeout=max(0.0, espera_do_medio_s - (time.perf_counter() - comeco)))
    except TimeoutError:
        do_medio = ("", 0.0)
    respostas = [do_medio, do_barato]
    custo = sum(gasto for _, gasto in respostas)
    ditos = nomes("\n".join(resposta for resposta, _ in respostas))      # sem nome nenhum, a busca pelo texto do pedido ainda dá o que escolher
    itens = buscar(ditos)
    if not itens:
        raise EscolhaIndisponivel("nenhum item para escolher")
    corpo = corpo_da_escolha(texto, itens, e_servico(do_medio[0]) and any(i["tipo"] == "servico" for i in itens))
    with ThreadPoolExecutor(VOTOS) as fila:
        votos = list(fila.map(lambda _: votar(corpo, itens), range(VOTOS)))
    escolhidos = pela_maioria([v for v, _ in votos])
    custo += sum(gasto for _, gasto in votos)
    if not escolhidos:
        raise EscolhaIndisponivel("o modelo não escolheu item nenhum")
    return {"itens": escolhidos, "nomes": ditos, "custo": custo}
