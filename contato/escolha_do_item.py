"""A escolha do item do Catálogo Federal pelo modelo, no Novo pedido (item 2.1, desenho de 27/12/2026).

Para que serve: a pessoa escreve "durex" e o Catálogo escreve FITA ADESIVA. A sugestão da busca aparece na hora em que ela sai do campo, e esta escolha chega em seguida e troca a sugestão.
Entrada: o texto que a pessoa escreveu numa linha do pedido.
Processamento: o banco separa os finalistas sem modelo nenhum, pelo que os órgãos do país compraram com palavras parecidas (contato/compras_por_item.py) e pelos nomes do dia a dia de cada família
do Catálogo (contato/nomes_das_familias.py). O modelo maior lê vinte, com a descrição quase inteira, e responde na hora, sem pensar: os três melhores e a certeza dele no primeiro. A escolha vai para
a linha assim que chega. Até 28/12/2026 havia uma segunda leitura, que nunca trocou o primeiro item nas 60 compras da prova. O dinheiro dela foi para a descrição mais comprida, que levou o acerto de
186 para 193 nos 220 pedidos já gastos. Pensar antes de escolher foi medido de cinco jeitos e não acertou mais em nenhum.
Saída: os itens em ordem. Os três primeiros ficam sempre à vista, com o mais provável já marcado: quem concorda não dá clique nenhum (Ramon, 31/12/2026: "Se o item certo aparece nas três escolhas
recomendadas, beleza. Se não reprovado total"). São as três que o modelo escolheu, e a que contraria o que a pessoa escreveu perde a frente (contato/contraria_o_pedido.py). Material
não é opção de quem pede um serviço, nem o contrário, e aí a linha mostra uma ou duas. Quando as três só mudam numa medida que
o pedido não diz, a linha pergunta a medida, com a sugestão já marcada (contato/medida_que_falta.py, 28/12/2026).
Falha: sem resposta do modelo, as três são as primeiras coisas diferentes da conta do banco, pela mesma regra. A resposta que chega depois do prazo fica guardada para o próximo pedido igual. Sem o banco, vira EscolhaIndisponivel, e a linha fica com a sugestão que já estava. Nunca há aviso.
Tempo: até PRAZO_S, com o banco dentro. Custo: menos de 1 centavo de dólar no pior caso (tests/test_escolha_do_item.py). O CPF nunca vai na pergunta."""
from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from contato import contraria_o_pedido, medida_que_falta
from contato import juiz_da_base_de_leitura as juiz
from contato.compras_por_item import palavras
from contato.porta_do_cpf import texto_sem_cpf

MODELO = juiz.MODELO                        # o barato, que diz os nomes
MODELO_QUE_ESCOLHE = "claude-sonnet-5-6"      # o que é pensado antes, no Mac
MODELO_NA_HORA = "claude-opus-5-6"            # o maior, que responde na hora sem pensar. Nos 160 pedidos do ajuste acertou o que o médio só acertava pensando
ESFORCOS = ("low", "medium")  # na hora, e na segunda leitura do que é pensado antes
PRAZO_S = 2.8                 # do pedido da tela à resposta. A régua do Ramon é 3 segundos na tela
ATRASADA_S = 10.0             # quanto a pergunta continua aberta depois que a pessoa já recebeu a escolha sem ela. A resposta já está paga, e fica guardada para o próximo pedido igual
ESPERA_PELA_OUTRA_S = 1.2     # quanto se espera pela escolha que outra pessoa já pediu para o mesmo texto. Uma escolha leva 1,24 s em 90% das vezes (28/12/2026), e o resto do prazo dá para outra
FINALISTAS_LIDOS = 12
# da leitura na hora: quantos finalistas, quantas letras da descrição de cada um, o teto da pergunta em letras, com a instrução dentro, e o da resposta em pedaços de palavra (a mais longa teve 14)
LIDOS_NA_HORA, LETRAS_DE_CADA, LETRAS_NA_HORA, MAX_TOKENS_NA_HORA = 20, 240, 5050, 20
CERTEZA_MINIMA = 70           # abaixo disso o modelo está em dúvida: o tipo do que ele escolheu não decide se a pessoa quer serviço ou material, e a medida que falta vira pergunta. Nos 220 pedidos já gastos, com 70 ou mais o modelo acertou 118 de 123, e abaixo disso 75 de 97 (28/12/2026)
MAXIMO_DE_NOMES = 5
LETRAS_DO_NOME = 60
OPCOES = 10
A_VISTA = contraria_o_pedido.A_VISTA
MUDAM_A_COISA = ("TIPO", "MATERIAL")      # no item de mesmo nome: poste de concreto ou de aço. A medida vira pergunta (contato/medida_que_falta.py), e cor e acabamento vão no texto da compra
MODELO_QUE_CONFERE = "claude-opus-5-6"    # a conferência de comprador, desligada: um modelo escolhe e outro confere
ESFORCO_DA_CONFERENCIA = "high"
MAX_TOKENS_DA_CONFERENCIA = 4000
MAX_TOKENS_DOS_NOMES = 80
MAX_TOKENS_SEM_PRAZO = 1300    # só no que é pensado antes, no Mac. Nos 100 pedidos o pensamento mais longo teve 960
LETRAS_POR_PEDACO = 1.6        # nas listas do Catálogo, com maiúscula, número e código, um pedaço de palavra tem 1,7 letra no meio (medido nos 100 pedidos em 27/12/2026)
LETRAS_POR_PEDACO_NA_HORA = 2.2   # em minúscula: 2,36 no meio dos 160 pedidos e 2,20 no menor (27/12/2026)
LETRAS_DA_PERGUNTA = 4300      # a pergunta de quem pensa até o fim
LETRAS_DA_DESCRICAO = 220
LETRAS_DO_EXEMPLO = 60
UNIDADES = frozenset(["mm", "cm", "ml", "kg", "mg", "lt", "litro", "metro", "grama", "polegada", "pol", "kgf", "mpa", "kv", "kva", "cv", "hp"])

NOMES = """Você traduz o pedido de compra de um servidor de prefeitura para os nomes do Catálogo Federal, a lista oficial de materiais e serviços do governo. Uma busca por palavras vai procurar cada nome que você escrever.

Como o Catálogo dá nome às coisas:
- O nome é técnico e genérico, no singular, com a coisa em primeiro lugar e sem marca. Band-aid é curativo, durex é fita adesiva, cotonete é haste flexível, geladeira é refrigerador, datashow é projetor multimídia, chapinha é prancha alisadora.
- Remédio é o princípio ativo, e não o nome da caixa: Tylenol é paracetamol. O sal entra no fim.
- Alimento fresco é o grupo: banana é fruta, alface é verdura in natura, cenoura é legume in natura, acém é carne bovina in natura, muçarela é queijo.
- Sigla vai por extenso.
- Pedido com uma ação (lavagem, conserto, instalação, aluguel, transporte, impressão) é serviço, mesmo quando começa pelo nome de um bem. O nome dele começa pela palavra "serviço", e depois vem a ação que o Catálogo usa: serviço manutenção de ar condicionado, serviço locação de veículos, serviço confecção de faixas. Quem pede hora, diária ou quilômetro de uma máquina ou de um veículo está pedindo um serviço, e não a máquina.
- Peça de veículo ou de equipamento é o nome da peça. A marca e o modelo do veículo ficam fora.

Como responder:
- Escreva 3 ou 4 nomes, um por linha, do mais provável para o menos provável, e nada mais.
- Cada linha começa por uma palavra diferente. Pense em como a indústria, a norma técnica e o comércio chamam a mesma coisa.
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

NA_HORA = """Um servidor de prefeitura escreveu um pedido de compra, e uma busca separou finalistas do Catálogo Federal, a lista oficial de materiais e serviços do governo. Entre chaves está quantos órgãos do país já compraram cada um.

Escolha o que um comprador experiente usaria:
1. É a própria coisa pedida, com o mesmo uso. Só o nome de uma coisa pede a coisa, e não um serviço feito com ela. Uma ação (consertar, instalar, limpar, alugar, dar aula) pede o serviço, e não o bem.
2. Não contraria nada do que foi escrito: dose, medida, material, cor, voltagem. A mesma medida em outra unidade é igual, e largura e comprimento podem vir trocados.
3. Entre os que passam, ganha o que mostra mais do que foi escrito. O genérico, que esconde uma característica pedida, perde.
4. O que não foi escrito só pesa contra quando muda o produto ou o uso.
5. No empate, vale o que mais órgãos compraram para a mesma coisa.

Responda numa linha só, sem explicar: os números do melhor, do segundo e do terceiro finalista, separados por vírgula, e depois a sua certeza no melhor, de 0 a 100. A certeza é baixa quando nenhum é a coisa pedida, quando outro serve igual, ou quando os melhores são coisas diferentes e o pedido não diz qual delas é."""
# do guia oficial do modelo, para ele pensar o mínimo (platform.claude.com, prompting-claude-sonnet-5-6, 27/12/2026)
PENSA_O_MINIMO = "\n\nUse absolutely minimal thinking, however long or hard the request is. Go on instinct and reply immediately. Even one line of thinking is a noticeable delay."

CONFERENCIA = """Você é o comprador de uma prefeitura. Um servidor escreveu um pedido, e alguém separou alguns itens do Catálogo Federal para ele. No edital vai o texto inteiro do pedido, e o item entra como o código e o nome oficial da compra. O Catálogo quase nunca tem tudo o que o pedido diz, e isso sozinho não impede a compra.

Para cada item, diga se com ele a compra anda:
- sim: o item é a coisa pedida, com o mesmo uso, e nada do que ele diz contraria o pedido. O que faltar nele vai no texto do edital.
- ajuste: o item é a coisa pedida, mas ele fixa uma característica diferente da que o pedido diz, ou acrescenta uma coisa que muda a compra e ninguém pediu. O servidor teria de corrigir no edital ou trocar o código.
- não: o item é outra coisa, tem outro uso, ou deixa de fora uma parte do que foi pedido.

Responda uma linha por item, na ordem em que eles estão, e nada mais: o código, dois pontos, o que nele contraria, acrescenta ou deixa de fora do pedido, em até 12 palavras, uma barra e sim, ajuste ou não."""


class EscolhaIndisponivel(RuntimeError):
    """O modelo não respondeu a tempo ou respondeu fora da forma. A linha fica com a sugestão que já estava."""


def _corpo(sistema: str, pergunta: str, max_tokens: int) -> dict[str, Any]:
    return {"model": MODELO, "max_tokens": max_tokens, "thinking": {"type": "disabled"},
            "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": pergunta}]}


def corpo_dos_nomes(texto: str) -> dict[str, Any]:
    return _corpo(NOMES, f"Pedido: {_do_pedido(texto)}", MAX_TOKENS_DOS_NOMES)


def corpo_da_escolha(texto: str, itens: list[dict[str, Any]], *, esforco: str = ESFORCOS[0], quantos: int = FINALISTAS_LIDOS) -> dict[str, Any]:
    """A pergunta de quem pensa até o fim, no Mac (scripts/pensa_os_itens.py)."""
    pergunta, ate = "", LETRAS_DA_DESCRICAO
    while not pergunta or (len(ESCOLHA) + len(pergunta) > LETRAS_DA_PERGUNTA and ate > 60):      # descrições compridas demais perdem o fim, todas igual
        linhas = [f"{i['codigo']}. {'Serviço' if i['tipo'] == 'servico' else 'Material'}. {i['descricao'][:ate]} {{{i['orgaos']} órgãos"
                  f"{': ' + i['exemplo'][:LETRAS_DO_EXEMPLO] if i['exemplo'] else ''}}}" for i in itens[:quantos]]
        pergunta, ate = f"Pedido: {_do_pedido(texto)}\n\nFinalistas:\n" + "\n".join(linhas), ate - 10
    corpo = _corpo(ESCOLHA, pergunta, MAX_TOKENS_SEM_PRAZO)
    del corpo["thinking"]      # o modelo médio não aceita desligar o pensamento
    return {**corpo, "model": MODELO_QUE_ESCOLHE, "output_config": {"effort": esforco}}


def _enxuta(descricao: str) -> str:
    """A descrição em minúscula e sem os rótulos compridos que não dizem nada: cabe mais do que muda o item no mesmo dinheiro."""
    limpa = re.sub(r"\s+([,.])", r"\1", descricao.strip().lower())
    limpa = re.sub(r"caracter[íi]sticas? adiciona(?:is|l)(?: \d+)?: ?", "", limpa)
    return " ".join(re.sub(r"\bquantidade ", "qtd ", re.sub(r"\baplicação: ", "uso: ", limpa)).split())


def corpo_na_hora(texto: str, itens: list[dict[str, Any]]) -> dict[str, Any]:
    """A pergunta que se responde sem pensar: os finalistas numerados, em minúscula, com quantos órgãos compraram cada um."""
    pergunta, ate = "", LETRAS_DE_CADA
    while not pergunta or (len(NA_HORA + PENSA_O_MINIMO + pergunta) > LETRAS_NA_HORA and ate > 60):      # descrições compridas demais perdem o fim, todas igual
        linhas = [f"{n}. {'Serviço' if i['tipo'] == 'servico' else 'Material'}. {_enxuta(i['descricao'])[:ate]} {{{i['orgaos']}}}" for n, i in enumerate(itens[:LIDOS_NA_HORA], 1)]
        pergunta, ate = f"Pedido: {_do_pedido(texto)}\n\nFinalistas:\n" + "\n".join(linhas), ate - 10
    # sem cache: a instrução tem menos de 512 pedaços de palavra, o mínimo da API para guardar, e a linha custa o mesmo na primeira vez e na décima
    return {"model": MODELO_NA_HORA, "max_tokens": MAX_TOKENS_NA_HORA, "system": [{"type": "text", "text": NA_HORA + PENSA_O_MINIMO}], "output_config": {"effort": ESFORCOS[0]},
            "messages": [{"role": "user", "content": pergunta}]}


def lido_na_hora(resposta: str, itens: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """(os até três itens que o modelo respondeu, em ordem, a certeza dele no primeiro). itens são os que ele leu. Vale a última linha escrita, e o último número dela é a certeza."""
    linha = next((l for l in reversed(resposta.splitlines()) if l.strip()), "")
    *lugares, certeza = [int(n) for n in re.findall(r"\d+", linha)] or [0]
    return [itens[n - 1] for n in dict.fromkeys(lugares) if 1 <= n <= len(itens)][:A_VISTA], certeza


def corpo_da_conferencia(texto: str, itens: list[dict[str, Any]]) -> dict[str, Any]:
    linhas = "\n".join(f"{i['codigo']}. {'Serviço' if i['tipo'] == 'servico' else 'Material'}. {i['descricao']}" for i in itens)
    corpo = _corpo(CONFERENCIA, f"Pedido: {_do_pedido(texto)}\n\nItens:\n{linhas}", MAX_TOKENS_DA_CONFERENCIA)
    del corpo["thinking"]
    return {**corpo, "model": MODELO_QUE_CONFERE, "output_config": {"effort": ESFORCO_DA_CONFERENCIA}}


def que_servem(resposta: str, itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os itens com que a compra anda sem mexer em nada, na ordem em que estavam."""
    sim = set(re.findall(r"(?im)^\W*(\d+)\b.*\Wsim\W*$", resposta))
    return [i for i in itens if str(i["codigo"]) in sim]


def _custo(modelo: str, uso: dict[str, Any]) -> float:
    """O gasto de uma resposta, em dólar, pela tabela conferida (contato/precos_modelo.json). O que veio do cache custa menos."""
    preco = json.loads(Path(juiz.PRECOS).read_text(encoding="utf-8"))["modelos"][modelo]["faixas"][0]
    return sum((uso.get(campo) or 0) * preco[nome] for campo, nome in (("input_tokens", "entrada"), ("cache_creation_input_tokens", "cache_escrita_5m"),
                                                                       ("cache_read_input_tokens", "cache_leitura"), ("output_tokens", "saida"))) / 1e6


def _do_pedido(texto: str) -> str:
    return " ".join(texto_sem_cpf(texto).split())


def nomes(resposta: str) -> list[str]:
    """Os nomes que o modelo escreveu, um por linha, sem marcador nem repetição. A linha comprida é explicação, e não nome."""
    limpos = [re.sub(r"^[\s\-*•\d.)]+", "", linha).strip(" .;:\"'") for linha in resposta.splitlines()]
    return list(dict.fromkeys(n for n in limpos if 3 <= len(n) <= LETRAS_DO_NOME and not n.lower().startswith("pedido")))[:MAXIMO_DE_NOMES]


def _escrito(dado: dict[str, Any]) -> str:
    """O texto da resposta, mesmo quando ela parou no teto: os nomes que já saíram servem."""
    return "".join(b.get("text", "") for b in dado.get("content") or [] if b.get("type") == "text")


def na_ordem(resposta: str, itens: list[dict[str, Any]], quantos: int = FINALISTAS_LIDOS) -> list[dict[str, Any]]:
    """Os itens dos códigos que o modelo respondeu, na ordem dele. Código que não estava na pergunta não conta."""
    por_codigo = {str(i["codigo"]): i for i in reversed(itens[:quantos])}
    return [por_codigo[c] for c in dict.fromkeys(re.findall(r"\d+", resposta)) if c in por_codigo]


def _ditas(texto: str) -> set[str]:
    return {p for p in palavras(texto) if not p[0].isdigit() and p not in UNIDADES}


def _outra_coisa(a: dict[str, Any], b: dict[str, Any], texto: str) -> bool:
    """Se trocar um item pelo outro muda o que chega na prefeitura. Material e serviço são coisas diferentes, e nomes diferentes também. O nome que cabe no outro, ou que divide com ele metade das
    palavras, é a mesma coisa com outro código. Com o nome igual, só muda quando o tipo ou o material é outro e o pedido não diz qual: poste de concreto ou de aço, azeitona verde ou preta."""
    if a["tipo"] != b["tipo"]:
        return True
    x, y = (_ditas(i["descricao"].split(",")[0] if i["tipo"] == "material" else i["descricao"]) for i in (a, b))
    if x != y:
        return not (x <= y or y <= x) and 2 * len(x & y) < len(x | y)
    for rotulo in MUDAM_A_COISA:
        x, y = (_ditas("".join(re.findall(rf",\s*{rotulo}:([^,]*)", i["descricao"])[:1])) for i in (a, b))
        if x - y and y - x and not (x ^ y) & _ditas(texto) and (rotulo == "TIPO" or not x & y):      # aço forjado e aço forjado temperado são o mesmo material
            return True
    return False


def diferentes(itens: list[dict[str, Any]], texto: str = "") -> list[dict[str, Any]]:
    """Os primeiros da lista que são coisas diferentes para quem compra: poste de concreto, de aço e de madeira, e não três tamanhos do mesmo (Decisão 319, 27/12/2026) nem o mesmo item com outro
    código. É a ordem da conta do banco, que não sabe qual das coisas a pessoa quer."""
    ditos: list[dict[str, Any]] = []
    for item in itens:
        if all(_outra_coisa(item, outro, texto) for outro in ditos):
            ditos.append(item)
    return ditos[:A_VISTA]


class _NaHora:
    """As perguntas de um pedido da página, com um prazo só e a soma do que elas custaram."""

    def __init__(self, texto: str, chave: str, chamada: Callable[..., dict] | None, prazo_s: float):
        self.texto, self.chave, self.chamada, self.ate, self.gastos = texto, chave, chamada or juiz.chamar, time.perf_counter() + prazo_s, []

    @staticmethod
    def no_pior_caso(corpo: dict[str, Any]) -> float:
        """O custo da pergunta que não voltou a tempo, com a resposta inteira."""
        letras = sum(len(b["text"]) for b in corpo["system"]) + len(corpo["messages"][0]["content"])
        return _custo(corpo["model"], {"input_tokens": int(letras / LETRAS_POR_PEDACO_NA_HORA), "output_tokens": corpo["max_tokens"]})

    def falta(self) -> float:
        return max(0.0, self.ate - time.perf_counter())

    def perguntar(self, corpo: dict[str, Any], tempo: float) -> dict[str, Any]:
        try:
            dado = self.chamada(self.chave, corpo, tempo=max(0.1, tempo))
        except Exception:      # a pergunta que não voltou também se paga: conta-se o pior, com a resposta inteira
            self.gastos.append(self.no_pior_caso(corpo))
            raise
        self.gastos.append(_custo(corpo["model"], dado.get("usage") or {}))
        return dado

    def ler(self, itens: list[dict[str, Any]], mais_s: float = 0.0) -> tuple[list[dict[str, Any]], int]:
        """Vazio e sem certeza nenhuma quando a resposta falha ou demora mais do que o prazo e mais_s."""
        with contextlib.suppress(Exception):
            return lido_na_hora(juiz._texto_da_resposta(self.perguntar(corpo_na_hora(self.texto, itens), self.falta() + mais_s)), itens[:LIDOS_NA_HORA])
        return [], 0


def _qual(item: dict[str, Any]) -> tuple[str, int]:
    return item["tipo"], item["codigo"]


def pergunta_da_medida(texto: str, tres: list[dict[str, Any]], medidas: Callable[[str, list[int]], list[dict[str, Any]]] | None = None) -> dict[str, Any] | None:
    """{"rotulo", "itens"} quando as três opções são a mesma coisa em medidas que o pedido não diz: a linha mostra uma opção por medida do Catálogo, três ou mais, com as três entre elas. Senão, None, e ficam as três.
    medidas(rótulo, códigos) traz do Catálogo um item por medida, e sem ela, ou quando ela falha, ficam as três. O botão só diz "9 cm", e por isso sai a resposta que leva a um item que não diz o mesmo que
    o pedido no resto: em "tijolo cerâmico 8 furos", o de 9 cm tinha 6 furos (31/12/2026)."""
    rotulo = medida_que_falta.rotulo(texto, tres)
    if not rotulo or not medidas:
        return None
    with contextlib.suppress(Exception):
        itens = contraria_o_pedido.os_que_dizem_o_mesmo(texto, medidas(rotulo, [i["codigo"] for i in tres]))
        if len(itens) >= A_VISTA and {_qual(i) for i in tres} <= {_qual(i) for i in itens}:
            return {"rotulo": rotulo, "itens": itens}
    return None


def _escolhido(texto: str, itens: list[dict[str, Any]], lidos: list[dict[str, Any]], certeza: int, medidas: Callable[[str, list[int]], list[dict[str, Any]]] | None) -> dict[str, Any]:
    """O que a linha mostra, com o que o modelo leu ou, com lidos vazio, só com a conta do banco."""
    frente = lidos or diferentes(itens[:OPCOES], texto)
    por_nome = {_qual(i): i for i in reversed([*frente, *itens])}
    # com certeza, o tipo do que o modelo escolheu é o que a pessoa pede: serviço ou material
    candidatos = [por_nome[c] for c in dict.fromkeys(map(_qual, [*frente, *itens]))]
    ordem = contraria_o_pedido.as_tres(texto, candidatos, lidos[0]["tipo"] if lidos and certeza >= CERTEZA_MINIMA else "", len(lidos))
    medida = pergunta_da_medida(texto, ordem[:A_VISTA], medidas) if lidos and certeza < CERTEZA_MINIMA else None
    return {"itens": ordem[:OPCOES], "por": "escolha" if lidos else "conta", "duvidou": certeza < CERTEZA_MINIMA, "a_vista": [] if medida else contraria_o_pedido.a_vista(texto, ordem, candidatos[0]), "medida": medida}


def escolher(texto: str, finalistas: Callable[[list[str]], list[dict[str, Any]]], chave: str, chamada: Callable[..., dict] | None = None,
             prazo_s: float = PRAZO_S, medidas: Callable[[str, list[int]], list[dict[str, Any]]] | None = None, atrasada: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """{"itens": em ordem, "por": quem escolheu (escolha ou conta), "duvidou": se a escolha não é certa, "a_vista": as três opções, com a mais provável na frente, "medida": a pergunta que toma o lugar
    delas (pergunta_da_medida), "ia": se o modelo respondeu, atrasou ou falhou, "ms_do_modelo": quanto se esperou por ele, "custo": em dólar}. As três são as de contraria_o_pedido.as_tres, com o modelo ou sem ele. finalistas(nomes) devolve os do banco, em ordem, e medidas(rótulo, códigos),
    um item do Catálogo por medida. Com atrasada, a pergunta que passou do prazo continua aberta por mais ATRASADA_S, e a escolha dela chega por essa função, fora do tempo da pessoa."""
    na_hora = _NaHora(texto, chave, chamada, prazo_s)
    itens = finalistas([])
    if not itens:
        raise EscolhaIndisponivel("nenhum item para escolher")
    fila, atrasou = ThreadPoolExecutor(1), False
    comeco, pergunta = time.perf_counter(), fila.submit(na_hora.ler, itens, ATRASADA_S if atrasada else 0.0)

    def entregar_a_atrasada() -> None:
        lidos, certeza = pergunta.result()
        if lidos and atrasada:
            atrasada({**_escolhido(texto, itens, lidos, certeza, medidas), "custo": sum(na_hora.gastos)})
    try:
        try:
            lidos, certeza = pergunta.result(timeout=na_hora.falta())
        except TimeoutError:
            lidos, certeza, atrasou = [], 0, True
            if atrasada:
                fila.submit(entregar_a_atrasada)      # na mesma fila, e por isso depois da resposta
        do_modelo = {"ia": "atrasou" if atrasou else "respondeu" if lidos else "falhou", "ms_do_modelo": round(1000 * (time.perf_counter() - comeco))}
        no_prazo = lambda rotulo, codigos: fila.submit(medidas, rotulo, codigos).result(timeout=na_hora.falta())
        saida = _escolhido(texto, itens, lidos, certeza, no_prazo if medidas else None)
    finally:
        fila.shutdown(wait=False, cancel_futures=not (atrasou and atrasada))
    return {**saida, **do_modelo, "custo": na_hora.no_pior_caso(corpo_na_hora(texto, itens)) if atrasou else sum(na_hora.gastos)}


def pensar_ate_o_fim(texto: str, finalistas: Callable[[list[str]], list[dict[str, Any]]], perguntar: Callable[[dict[str, Any]], str],
                     conferir: bool = False) -> dict[str, Any]:
    """A escolha sem prazo, que fica guardada e serve a todos (scripts/pensa_os_itens.py). {"itens": em ordem, "a_vista": as três opções, pela mesma regra da escolha na hora, "duvida": se as leituras
    discordaram}. São duas leituras: a da tela, e outra que também lê os itens achados pelos nomes e pensa com mais esforço. Quando elas discordam, uma terceira desempata, menos quando a segunda
    escolheu um item que só ela leu: a terceira lê a mesma lista da primeira, e votaria sempre contra ele. Aí vale a segunda. Nos 100 pedidos do ajuste isso levou o acerto do primeiro de 82 para 85.
    conferir liga a conferência de comprador: outro modelo relê as opções e a primeira que serve sem mexer vai para a frente. Está desligada, à espera do Ramon dizer o que conta como certo."""
    itens = finalistas([])
    if not itens:
        raise EscolhaIndisponivel("nenhum item para escolher")
    ditos = nomes(perguntar(corpo_dos_nomes(texto)))
    com_nomes = finalistas(ditos) if ditos else []

    def qual(item: dict[str, Any]) -> tuple[str, int]:
        return item["tipo"], item["codigo"]

    def ler(lista: list[dict[str, Any]], esforco: str) -> list[dict[str, Any]]:
        return na_ordem(perguntar(corpo_da_escolha(texto, lista, esforco=esforco, quantos=len(lista))), lista, len(lista))[:3]

    lidos = itens[:FINALISTAS_LIDOS]
    ja = {qual(i) for i in lidos}
    leituras = [ler(lidos, ESFORCOS[0]), ler(lidos + [i for i in com_nomes if qual(i) not in ja][:6], ESFORCOS[1])]
    duvida = not all(leituras) or qual(leituras[0][0]) != qual(leituras[1][0])
    if duvida and not (leituras[1] and qual(leituras[1][0]) not in ja):
        leituras.append(ler(lidos, ESFORCOS[1]))
    votos = [qual(l[0]) for l in leituras if l]
    primeiros = sorted(dict.fromkeys(votos), key=lambda v: -votos.count(v)) if votos.count(max(votos, key=votos.count, default=())) > 1 else list(dict.fromkeys(reversed(votos[:2])))
    todos = [i for l in reversed(leituras[:2]) for i in l] + [i for l in leituras[2:] for i in l] + com_nomes[:6] + itens
    por_nome = {qual(i): i for i in reversed(todos)}
    escolha = [por_nome[c] for c in dict.fromkeys([*primeiros, *map(qual, todos)])][:OPCOES]
    if conferir and (servem := que_servem(perguntar(corpo_da_conferencia(texto, escolha)), escolha)):
        escolha = [servem[0], *(i for i in escolha if i is not servem[0])]
    ordem = contraria_o_pedido.as_tres(texto, escolha, "" if duvida else escolha[0]["tipo"], min(A_VISTA, len({qual(i) for l in leituras for i in l})))
    return {"itens": ordem, "a_vista": contraria_o_pedido.a_vista(texto, ordem, escolha[0]), "duvida": duvida}
