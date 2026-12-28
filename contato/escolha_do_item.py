"""A escolha do item do Catálogo Federal pelo modelo, no Novo pedido (item 2.1, desenho de 27/12/2026).

Para que serve: a pessoa escreve "durex" e o Catálogo escreve FITA ADESIVA. A sugestão da busca aparece na hora em que ela sai do campo, e esta escolha chega em seguida e troca a sugestão.
Entrada: o texto que a pessoa escreveu numa linha do pedido.
Processamento:
1- O banco separa os finalistas sem modelo nenhum, pelo que os órgãos do país compraram com palavras parecidas (contato/compras_por_item.py) e pelos nomes do dia a dia de cada família do Catálogo
   (contato/nomes_das_familias.py). Ao mesmo tempo o modelo barato diz com que nomes o Catálogo chama a coisa, e o banco separa de novo com eles.
2- O modelo maior lê os dez da lista dos nomes e responde na hora, sem pensar: 14 pedaços de palavra no máximo, e por isso nunca é cortado no teto. O médio lê a lista sem os nomes, que sai antes,
   e é a segunda leitura. Se o maior falha ou demora, vale a dela, e depois a conta do banco.
Saída: os itens em ordem. O primeiro vai para a linha, e os outros são as opções que a pessoa vê se quiser trocar. As três só ficam à vista na dúvida ("O SERVIDOR N TEM QUE FICAR LENDO NEM
ESCOLHENDO NADA.", Ramon, 27/12/2026): o maior disse que não tem certeza ou não respondeu a tempo, ou as duas leituras disseram itens diferentes, e os itens são coisas diferentes para quem compra.
Falha: sem resposta dos modelos, fica o primeiro da conta do banco. Sem o banco, vira EscolhaIndisponivel, e a linha fica com a sugestão que já estava. Nunca há aviso.
Tempo: até PRAZO_S, com o banco dentro. Custo: 0,75 centavo de dólar no meio e 0,90 no pior dos 160 pedidos do ajuste. O CPF nunca vai na pergunta."""
from __future__ import annotations

import contextlib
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
MODELO_QUE_ESCOLHE = "claude-sonnet-5-6"      # o que é pensado antes, no Mac, e a segunda leitura na hora
MODELO_NA_HORA = "claude-opus-5-6"            # o maior, que responde na hora sem pensar. Nos 160 pedidos do ajuste acertou o que o médio só acertava pensando
ESFORCOS = ("low", "medium")  # na hora, e na segunda leitura do que é pensado antes
PRAZO_S = 2.8                 # do pedido da tela à resposta. A régua do Ramon é 3 segundos na tela
PRAZO_DOS_NOMES_S = 1.3       # depois disso a escolha usa a lista sem eles
ESPERA_DA_SEGUNDA_S = 0.2     # a segunda leitura sai antes da primeira, e quase sempre já chegou
FINALISTAS_LIDOS = 12
LIDOS_NA_HORA = 10
LETRAS_NA_HORA = 170          # da descrição de cada finalista. Em minúscula, a mesma descrição tem metade dos pedaços de palavra
MAX_TOKENS_NA_HORA = 40       # o maior nunca passou de 14
MAX_TOKENS_DA_SEGUNDA = 60    # o médio pensa quando o pedido é difícil. Depois disso a resposta dele não conta
MAXIMO_DE_NOMES = 5
LETRAS_DO_NOME = 60
OPCOES = 10
A_VISTA = 3
MUDAM_A_COISA = ("TIPO", "MATERIAL")      # no item de mesmo nome: poste de concreto ou de aço. Tamanho, cor e acabamento vão no texto da compra
MODELO_QUE_CONFERE = "claude-opus-5-6"    # a conferência de comprador, desligada: um modelo escolhe e outro confere
ESFORCO_DA_CONFERENCIA = "high"
MAX_TOKENS_DA_CONFERENCIA = 4000
MAX_TOKENS_DOS_NOMES = 80
MAX_TOKENS_SEM_PRAZO = 1300    # só no que é pensado antes, no Mac. Nos 100 pedidos o pensamento mais longo teve 960
LETRAS_POR_PEDACO = 1.6        # nas listas do Catálogo, com maiúscula, número e código, um pedaço de palavra tem 1,7 letra no meio (medido nos 100 pedidos em 27/12/2026)
LETRAS_POR_PEDACO_NA_HORA = 2.2   # em minúscula: 2,36 no meio dos 160 pedidos e 2,20 no menor (27/12/2026)
LETRAS_DA_PERGUNTA_NA_HORA = 3100      # com a instrução dentro. As duas leituras e os nomes ficam abaixo de 1 centavo no pior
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

Responda numa linha só, sem explicar: os números do melhor, do segundo e do terceiro finalista, separados por vírgula, e depois a palavra certo. No lugar de certo, escreva dúvida quando nenhum é a coisa pedida, ou quando os melhores são coisas diferentes e o pedido não diz qual delas é."""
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


def _minuscula(descricao: str) -> str:
    return re.sub(r"\s+([,.])", r"\1", descricao.strip().lower())


def corpo_na_hora(texto: str, itens: list[dict[str, Any]], modelo: str, teto: int) -> dict[str, Any]:
    """A pergunta que se responde sem pensar: os finalistas numerados, em minúscula, com quantos órgãos compraram cada um."""
    ate, pergunta = LETRAS_NA_HORA, ""
    while not pergunta or (len(NA_HORA + PENSA_O_MINIMO + pergunta) > LETRAS_DA_PERGUNTA_NA_HORA and ate > 60):      # descrições compridas demais perdem o fim, todas igual
        linhas = [f"{n}. {'Serviço' if i['tipo'] == 'servico' else 'Material'}. {_minuscula(i['descricao'])[:ate]} {{{i['orgaos']}}}" for n, i in enumerate(itens[:LIDOS_NA_HORA], 1)]
        pergunta, ate = f"Pedido: {_do_pedido(texto)}\n\nFinalistas:\n" + "\n".join(linhas), ate - 10
    # sem cache: a instrução tem menos de 512 pedaços de palavra, o mínimo da API para guardar, e a linha custa o mesmo na primeira vez e na décima
    return {"model": modelo, "max_tokens": teto, "system": [{"type": "text", "text": NA_HORA + PENSA_O_MINIMO}], "output_config": {"effort": ESFORCOS[0]},
            "messages": [{"role": "user", "content": pergunta}]}


def lido_na_hora(resposta: str, itens: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """(os até três itens que o modelo respondeu, em ordem, se ele disse que não tem certeza). Vale a última linha escrita."""
    linha = next((l for l in reversed(resposta.splitlines()) if l.strip()), "")
    lugares = dict.fromkeys(int(n) for n in re.findall(r"\d+", linha))
    return [itens[n - 1] for n in lugares if 1 <= n <= len(itens[:LIDOS_NA_HORA])][:A_VISTA], "vida" in linha.lower()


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
    código. Vazio quando não há pelo menos dois assim: a linha fica com um item só, como sempre."""
    ditos: list[dict[str, Any]] = []
    for item in itens:
        if all(_outra_coisa(item, outro, texto) for outro in ditos):
            ditos.append(item)
    return ditos[:A_VISTA] if len(ditos) > 1 else []


def escolher(texto: str, finalistas: Callable[[list[str]], list[dict[str, Any]]], chave: str, chamada: Callable[..., dict] | None = None,
             prazo_s: float = PRAZO_S) -> dict[str, Any]:
    """{"itens": em ordem, "por": quem escolheu o primeiro (escolha, segunda ou conta), "duvidou": se a escolha não é certa, "a_vista": até três coisas diferentes quando há dúvida,
    "custo": em dólar}. Há dúvida quando o modelo maior disse que não tem certeza, quando a segunda leitura disse outro item ou quando a resposta dele não chegou.
    finalistas(nomes) devolve os do banco, em ordem, com os nomes que o modelo barato disse ou sem nenhum."""
    chamada = chamada or juiz.chamar
    ate = time.perf_counter() + prazo_s
    gastos: list[float] = []
    com_nomes: list[dict[str, Any]] = []

    def falta() -> float:
        return max(0.0, ate - time.perf_counter())

    def perguntar(corpo: dict[str, Any], tempo: float) -> dict[str, Any]:
        try:
            dado = chamada(chave, corpo, tempo=max(0.1, tempo))
        except Exception:      # a pergunta que não voltou também se paga: conta-se o pior, com a resposta inteira
            letras = sum(len(b["text"]) for b in corpo["system"]) + len(corpo["messages"][0]["content"])
            gastos.append(_custo(corpo["model"], {"input_tokens": int(letras / LETRAS_POR_PEDACO_NA_HORA), "output_tokens": corpo["max_tokens"]}))
            raise
        gastos.append(_custo(corpo["model"], dado.get("usage") or {}))
        return dado

    def ler(itens: list[dict[str, Any]], modelo: str, teto: int) -> tuple[list[dict[str, Any]], bool]:
        return lido_na_hora(juiz._texto_da_resposta(perguntar(corpo_na_hora(texto, itens, modelo, teto), falta())), itens)

    def com_os_nomes(sem_nomes: Future) -> tuple[list[dict[str, Any]], bool]:
        with contextlib.suppress(Exception):      # sem os nomes, a escolha usa a lista que já saiu
            ditos = nomes(_escrito(perguntar(corpo_dos_nomes(texto), min(falta(), PRAZO_DOS_NOMES_S))))
            com_nomes.extend(finalistas(ditos) if ditos else [])
        return ler(com_nomes or sem_nomes.result(), MODELO_NA_HORA, MAX_TOKENS_NA_HORA)

    def pronto(futuro: Future, espera: float) -> tuple[list[dict[str, Any]], bool]:
        try:
            return futuro.result(timeout=espera)
        except Exception:  # noqa: BLE001  (a resposta que falhou ou demorou fica de fora, e as outras seguem)
            return [], True

    fila = ThreadPoolExecutor(3)
    try:
        sem_nomes = fila.submit(finalistas, [])
        primeira = fila.submit(com_os_nomes, sem_nomes)
        itens = sem_nomes.result()
        if not itens:
            raise EscolhaIndisponivel("nenhum item para escolher")
        segunda = fila.submit(ler, itens, MODELO_QUE_ESCOLHE, MAX_TOKENS_DA_SEGUNDA)
        lidos, duvidou = pronto(primeira, falta())
        outros, _ = pronto(segunda, min(falta(), ESPERA_DA_SEGUNDA_S) if lidos else falta())
    finally:
        fila.shutdown(wait=False, cancel_futures=True)

    def qual(item: dict[str, Any]) -> tuple[str, int]:
        return item["tipo"], item["codigo"]

    na_frente = [*lidos[:1], *outros[:1], *lidos[1:], *outros[1:]]
    ordem = {qual(i): i for i in reversed([*lidos, *outros, *com_nomes[:6], *itens])}
    escolha = [ordem[c] for c in dict.fromkeys(map(qual, [*(lidos or outros), *outros[:2], *com_nomes[:6], *itens]))][:OPCOES]
    duvidou = duvidou or not lidos or bool(outros and qual(outros[0]) != qual(lidos[0]))
    return {"itens": escolha, "por": "escolha" if lidos else "segunda" if outros else "conta", "duvidou": duvidou,
            "a_vista": diferentes(na_frente or escolha, texto) if duvidou else [], "custo": sum(gastos)}


def pensar_ate_o_fim(texto: str, finalistas: Callable[[list[str]], list[dict[str, Any]]], perguntar: Callable[[dict[str, Any]], str],
                     conferir: bool = False) -> dict[str, Any]:
    """A escolha sem prazo, que fica guardada e serve a todos (scripts/pensa_os_itens.py). {"itens": em ordem, "a_vista": até três quando as leituras disseram coisas diferentes, "duvida": se elas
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
    ditos = [por_nome[c] for c in dict.fromkeys([*primeiros, *votos])]
    if conferir and (servem := que_servem(perguntar(corpo_da_conferencia(texto, escolha)), escolha)):
        escolha = [servem[0], *(i for i in escolha if i is not servem[0])]
        ditos = [servem[0], *(i for i in ditos if i is not servem[0])]
    return {"itens": escolha, "a_vista": diferentes(ditos, texto) if duvida else [], "duvida": duvida}
