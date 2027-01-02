"""O que completa o pedido para os documentos saírem prontos: o motivo, a entrega, os tamanhos, o plano anual e a verba (27/12/2026).

Entrada: o pedido já aberto (a secretaria e os itens), as compras antigas de Contagem (passado_da_compra) e a lei do orçamento.
Processamento: cada assunto já nasce com a melhor sugestão e com a frase que diz de onde ela saiu. Os tamanhos saem de compras reais (contato/tamanhos_de_compras.py). A entrega e a verba saem das compras antigas da mesma secretaria, e pesa
mais a que compra coisa parecida e a mais nova.
A verba (a dotação) é um campo só, com uma ou mais verbas da lei do orçamento. A primeira vem com três opções, que o programa separa e o modelo ordena: ele responde só com números da lista. As outras a pessoa acrescenta pela busca, sem modelo.
O plano anual é uma pergunta só, que chega com o item: o programa o acha pelo número da demanda ou mostra os lugares possíveis (contato/demanda_no_plano.py), e quem responde é a pessoa. O motivo não passa por modelo: a pessoa clica no que aconteceu, e o programa escreve a frase com o que o sistema já sabe. Ela pode mudar a frase (01/01/2027).
Saída: uma linha por assunto em complemento_do_pedido (migração 0064), com o que foi sugerido e o que a pessoa confirmou. compra.ler a devolve em "pedido" (`do_banco`).

As operações complemento.ler, complemento.o_modelo_disse, complemento.confirmar, complemento.trocar_verba e complemento.trocar_endereco ficam na função do banco (contato/lambdas/compras_banco.py). Quem chama o modelo é a tela.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from contato import acesso_do_piloto, avisos_da_compra, codigo_da_dotacao, db, demanda_no_plano, etapas_da_compra, falta_no_pedido, fonte_do_dinheiro, medidas_do_preco, orcamento_da_prefeitura, plano_pdf, responsavel_do_pedido, secretaria_do_plano, tamanhos_de_compras, troca_do_item, verba_da_compra
from contato.passado_das_compras import chave_da_via, mapa_dos_acentos
from contato.porta_do_cpf import texto_sem_cpf
from contato.processo_da_compra import FORA_DO_ALCANCE, ProcessoInvalido
from contato.verba_da_compra import NO_REGISTRO_DE_PRECOS

QUANTAS_OPCOES = 3
ITENS_LIDOS, LETRAS_DO_NOME = 8, 150
MAXIMO_DE_VERBAS = 12
DA_FOLHA = re.compile(r"^pagamento de pessoal", re.IGNORECASE)
PARA_FAZER = re.compile(r"\bpara (?:guardar|armazenar|conservar|organizar|transportar|levar|identificar|limpar|lavar|esterilizar|higienizar|substituir|trocar|repor|cumprir|instalar|proteger|"
                        r"distribuir|imprimir|servir|preparar|equipar|tratar|medir|aplicar|sinalizar|iluminar|consertar|reformar) \w", re.IGNORECASE)      # "para guardar vacina" diz para que serve. "Borracha para carimbo" só diz qual borracha é
CADA_DIAS = {7: 52, 15: 24, 30: 12, 60: 6, 90: 4, 180: 2}      # em um ano, quantas entregas dá cada intervalo
OPCOES_DA_DOTACAO = 24                 # em 70 compras a certa está entre as 24 em 57, e entre as 14 em 51
MAXIMO_DE_PARTES_DA_ENTREGA, MAXIMO_DE_TAMANHOS = 60, 14
LETRAS_DO_PEDIDO, COMPRAS_DA_DOTACAO = 500, 20      # o que cabe na pergunta ao modelo
DE_MATERIAL = ("30", "32", "52")        # os elementos da natureza da despesa que compram coisa: consumo, distribuição gratuita e equipamento. Os outros pagam serviço ou obra
NOMES_DA_VARIACAO = ("tamanho", "cor", "modelo")
SEM_PESO = frozenset(["para", "com", "dos", "das", "uma", "por", "que", "sem", "sob", "aos", "nas", "nos", "registro", "precos", "futura", "eventual", "contratacao", "empresa", "especializada", "aquisicao", "fornecimento", "prestacao", "servicos", "servico", "atender", "necessidades", "secretaria", "municipal", "contagem", "municipio", "prefeitura", "demanda", "conforme"])
FORA_DO_PLANO = ("Esta compra não está no plano anual de contratações, e por isso precisa antes da aprovação do secretário de Planejamento (Decreto Municipal 1.316/2024, "
                 "artigos 13 e 14).")
ESPERA_DA_PESQUISA = 120                # segundos. A pesquisa das medidas leva de 12 a 18 depois de o pedido abrir, e a que não veio até aqui não segura mais a página
NAO_MUDA_MAIS = "a compra já está na pesquisa de preços ou depois dela, e agora só mudam o endereço e o motivo"
# A prioridade e a ligação com outro pedido saíram da página e do papel (Ramon, 01/01/2027). O artigo 7 do Decreto 1.316/2024 pede as duas no papel que a prefeitura preenche no GovPlan. Se ela quiser os dados
# prontos para lá, True põe de volta os dois campos, as duas frases e a exigência. O que o pedido antigo já tinha continua gravado
PARA_O_GOVPLAN = False
PRIORIDADES = ("baixa", "média", "alta")
DIAS_ATE_A_COMPRA = 90                  # a data sugerida. A tela diz que é sugestão
NO_PLANO = demanda_no_plano.NO_PLANO
SEM_RESPOSTA_DO_PLANO = "A secretaria ainda não disse se esta compra está no plano anual de contratações."
O_PORQUE = "o que aconteceu para precisar agora"
# O que aconteceu, num clique (Ramon, 01/01/2027: "Escrever a linha é a função nossa."): o nome na tela e a frase dos documentos, com quem pede e os itens. Nenhuma diz o que o sistema não sabe
ACONTECEU = {"acabou": ("Acabou", "{} precisa repor {}, porque o estoque acabou."), "quebrou": ("Quebrou", "{} precisa de {}, porque o que estava em uso quebrou."),
             "contrato": ("O contrato vence", "{} precisa de {}, porque o contrato atual vence."), "justica": ("Ordem da Justiça", "{} precisa de {} para cumprir uma ordem da Justiça."),
             "nova": ("Atividade nova", "{} precisa de {} para uma atividade nova."), "outro": ("Outro motivo", "{} precisa de {}.")}
ACABOU_O_SERVICO = "{} precisa de {}, porque o serviço que havia acabou."          # serviço não fica em estoque
LETRAS_DO_MOTIVO, LETRAS_DO_OUTRO = 1000, 300
ESTAVA_NOS_DOCUMENTOS = "O código estava escrito nos documentos desta compra."
CONFIRMAR = {"motivo": "confirmar o motivo e a data", "entrega": "confirmar a entrega", "plano": "dizer se a compra está no plano anual", "dotacao": "confirmar a dotação"}
NO_CONTRATO = {"motivo": "motivo", "entrega": "entrega", "plano": "linha_do_plano", "dotacao": "dotacao"}


class ComplementoInvalido(ProcessoInvalido):
    """O que a pessoa enviou não cabe: a soma dos tamanhos não fecha, o endereço está vazio, a verba é de outra secretaria."""


class DeOutraSecretaria(ComplementoInvalido):
    """O que não é da secretaria da pessoa. Nem quem segue sem preencher passa por esta recusa."""


# ---------------------------------------------------------------------------------------------------------
# O que se parece com o pedido.

def palavras(texto: str) -> set[str]:
    limpas = re.findall(r"[a-z0-9]{3,}", mapa_dos_acentos(texto).lower())
    return {p[:7] for p in limpas if p not in SEM_PESO}


def semelhancas(pedido: str, textos: list[str]) -> list[float]:
    """De 0 a 1 para cada texto: quanto do pedido está nele, e a palavra rara pesa mais."""
    sacos, dele = [palavras(t) for t in textos], palavras(pedido)
    em_quantos = Counter(p for s in sacos for p in s)
    peso = {p: math.log(1 + len(sacos) / (1 + em_quantos[p])) for p in dele.union(*sacos)}
    norma = lambda s: math.sqrt(sum(peso[p] ** 2 for p in s)) or 1.0
    return [sum(peso[p] ** 2 for p in s.intersection(dele)) / (norma(s) * norma(dele)) for s in sacos]


def _anos_atras(dia: str | None, hoje: date) -> float:
    try:
        return max(0.0, (hoje - date.fromisoformat(str(dia)[:10])).days / 365)
    except ValueError:
        return 3.0


def com_peso(pedido: str, antigas: list[dict[str, Any]], hoje: date) -> list[dict[str, Any]]:
    """As compras antigas, da que mais serve à que menos serve. A parecida pesa mais, e cada ano de idade tira um quinto do peso."""
    for a, igual in zip(antigas, semelhancas(pedido, [a["objeto"] or "" for a in antigas]), strict=True):
        a["semelhanca"], a["peso"] = igual, (0.05 + igual) * 0.8 ** _anos_atras(a["publicada_em"], hoje)
    return sorted(antigas, key=lambda a: -a["peso"])


# ---------------------------------------------------------------------------------------------------------
# A sugestão de cada assunto: (valor, outras opções, origem).

def _numero(chave: str) -> str:
    """18715508000131-1-000208/2026 é a compra 208/2026."""
    achado = re.search(r"-0*(\d+)/(\d{4})$", chave)
    return f"{achado.group(1)}/{achado.group(2)}" if achado else chave


def texto_do_endereco(e: dict[str, Any]) -> str:
    cep = str(e.get("cep") or "")
    return ", ".join(p for p in (e["via"], e["numero"], f"Bairro {e['bairro']}" if e.get("bairro") else "", f"CEP {cep[:5]}-{cep[5:]}" if len(cep) == 8 else "") if p)


def sugerir_entrega(antigas: list[dict[str, Any]], todas: list[dict[str, Any]], servico: bool = False) -> tuple[dict[str, Any], list[Any], str]:
    vezes = "etapas" if servico else "entregas"
    ruas: dict[tuple[str, str], dict[str, Any]] = {}
    for a in antigas:
        for lugar, e in enumerate(a["enderecos"]):
            r = ruas.setdefault(chave_da_via(e["via"], e["numero"]), {"nota": 0.0, "jeitos": Counter(), "compra": a["chave"], "vezes": 0})
            r["nota"] += a["peso"] / (1 + lugar)
            r["vezes"] += 1
            r["jeitos"][texto_do_endereco(e)] += 1 + bool(e.get("cep")) + bool(e.get("bairro"))
    melhores = sorted(ruas.values(), key=lambda r: -r["nota"])[:QUANTAS_OPCOES]
    ditos = [r["jeitos"].most_common(1)[0][0] for r in melhores]
    prazos, periodos = Counter(), Counter()
    da_casa = Counter((a["prazo"]["dias"], a["prazo"]["uteis"]) for a in todas if a["prazo"])
    for a in antigas:
        if a["prazo"]:
            prazos[(a["prazo"]["dias"], a["prazo"]["uteis"])] += a["peso"]
        if a["semelhanca"] >= 0.12 and a["forma"] and a["forma"]["partes"] and a["forma"]["cada_dias"]:
            periodos[a["forma"]["cada_dias"]] += a["peso"]
    dias, uteis = (prazos or da_casa or Counter({(15, True): 1})).most_common(1)[0][0]
    cada = periodos.most_common(1)[0][0] if periodos else None
    valor = {"endereco": ditos[0] if ditos else "", "partes": CADA_DIAS.get(cada, 1) if cada else 1, "cada_dias": cada, "prazo_dias": dias, "prazo_uteis": uteis}
    if not ditos:
        return valor, [], "Nenhuma compra antiga desta secretaria diz onde entregar. O prazo é o mais comum nas compras de Contagem. Escreva o endereço."
    n = melhores[0]["vezes"]
    origem = (f"O endereço veio de {n} compra{'s' if n > 1 else ''} desta secretaria, e a mais parecida com o pedido é a {_numero(melhores[0]['compra'])}. "
              + ((f"O número de {vezes} também veio delas.") if cada else f"Elas não dizem quantas {vezes} foram, e por isso a sugestão é uma só."))
    return valor, ditos[1:], origem


def dividir(quantidade: Decimal, partes: dict[str, float]) -> list[dict[str, str]]:
    """A quantidade dividida pela proporção, em números inteiros que somam a quantidade."""
    total, inteiro = sum(partes.values()), int(quantidade)
    contas = {n: inteiro * p / total for n, p in partes.items()}
    saida = {n: int(c) for n, c in contas.items()}
    for n in sorted(contas, key=lambda n: saida[n] - contas[n])[:inteiro - sum(saida.values())]:
        saida[n] += 1
    return [{"nome": n, "quantidade": str(q)} for n, q in saida.items() if q]


def sugerir_variacao(item: dict[str, Any]) -> tuple[dict[str, Any], list[Any], str] | None:
    """O item que costuma ter tamanho ou cor, dividido como nas compras públicas de verdade. Sem compra que sirva de base, vem em branco para a pessoa preencher."""
    if item["tipo"] == "servico" or item["quantidade"] != int(item["quantidade"]) or item["quantidade"] < 2:
        return None
    achado = tamanhos_de_compras.sugerir(f"{item['texto']} {item['descricao'] or ''}")
    return achado and ({"nome": achado[0], "partes": dividir(item["quantidade"], achado[1]) if achado[1] else []}, [], achado[2])


def soma_das_partes(partes: Iterable[Mapping[str, Any]]) -> Decimal | None:
    """Quanto dá a divisão escrita, ou nada quando uma das quantidades não é número."""
    try:
        soma = sum((Decimal(str(x.get("quantidade") or "0").replace(",", ".")) for x in partes), Decimal(0))
    except InvalidOperation:
        return None
    return soma if soma.is_finite() else None


def fecha_com_o_pedido(item: Mapping[str, Any] | None, valor: Mapping[str, Any]) -> bool:
    """Se a divisão em tamanhos soma a quantidade do pedido. Sem partes, o item segue sem divisão."""
    return not valor.get("partes") or not item or item.get("quantidade") is None or soma_das_partes(valor["partes"]) == Decimal(str(item["quantidade"]))


def e_a_sugestao(item: Mapping[str, Any], valor: Mapping[str, Any]) -> bool:
    """Se a divisão é a que o sistema sugere para este item, na quantidade que ela soma. Essa se refaz quando a quantidade muda, e a que a pessoa escreveu não."""
    soma = soma_das_partes(valor.get("partes") or [])
    dele = sugerir_variacao({**item, "quantidade": soma}) if soma else None
    return dele is not None and dele[0]["nome"] == valor.get("nome") and _em_conta(dele[0]["partes"]) == _em_conta(valor["partes"])


def _em_conta(partes: Iterable[Mapping[str, Any]]) -> dict[str, Decimal | None]:
    return {x["nome"]: soma_das_partes([x]) for x in partes if x.get("quantidade")}


def dia_da_compra(hoje: date) -> date:
    """O dia sugerido para a contratação estar pronta: daqui a 90 dias ou, com a prefeitura fechada, o primeiro dia útil depois."""
    return avisos_da_compra.dia_util(hoje + timedelta(days=DIAS_ATE_A_COMPRA))


def ano_da_compra(hoje: date) -> int:
    """O ano em que a contratação fica pronta, que é o do plano e o da lei do orçamento: o pedido de dezembro se assina no ano seguinte."""
    return dia_da_compra(hoje).year


def quantos(quantidade: Any, unidade: str | None) -> str:
    """40 unidades, 12 meses, 1 caixa."""
    n, unidade = Decimal(str(quantidade)), unidade or "unidade"
    if n != 1 and unidade.isalpha():
        unidade = {"mês": "meses", "par": "pares"}.get(unidade.lower()) or (unidade[:-2] + "ões" if unidade.lower().endswith("ão") else unidade + "s" if unidade[-1].lower() in "aeiou" else unidade)
    return f"{_numero_br(format(n.normalize(), 'f'))} {unidade}"


def _nome_na_frase(texto: str) -> str:
    """O nome do item no meio da frase. O que o catálogo escreve inteiro em maiúsculas vai em minúsculas, e a sigla sozinha, como TNT, fica como está."""
    texto = _corta(" ".join(texto.split()), LETRAS_DO_NOME)
    return texto.lower() if " " in texto and texto.isupper() else texto[:1].lower() + texto[1:] if texto[1:2].islower() else texto


def _em_lista(ditos: list[str], itens: list[dict[str, Any]]) -> str:
    ditos = ditos or ["o que o pedido vai dizer"]
    if len(itens) > 4:
        return ", ".join(ditos) + f" e mais {len(itens) - 4} ite{'m' if len(itens) == 5 else 'ns'}"
    return ", ".join(ditos[:-1]) + (" e " if len(ditos) > 1 else "") + ditos[-1]


def frase_do_motivo(quem: str, itens: list[dict[str, Any]], aconteceu: str = "", outro: str = "") -> str:
    """A frase que vai para os documentos, só com quem pede, os itens, as quantidades e o clique. Em 31/12/2026 o modelo escreveu "o programa de cuidado", que não existe, e uma ambulância onde o pedido tinha duas."""
    quem = ("O " if re.match(r"(?:gabinete|instituto|fundo|departamento)\b", quem, re.IGNORECASE) else "A ") + quem
    frase = ACABOU_O_SERVICO if aconteceu == "acabou" and any(i.get("tipo") == "servico" for i in itens) else ACONTECEU[aconteceu or "outro"][1]
    frase = frase.format(quem, _em_lista([f"{quantos(i['quantidade'], i.get('unidade'))} de {_nome_na_frase(i['texto'])}" for i in itens[:4]], itens))
    return frase + (f" O motivo: {outro.rstrip(' .')}." if aconteceu == "outro" and diz_algo(outro) else "")


def frases_prontas(quem: str, itens: list[dict[str, Any]]) -> dict[str, str]:
    """A frase de cada clique. Em Outro motivo quem diz é a pessoa."""
    return {a: frase_do_motivo(quem, itens, a) for a in ACONTECEU if a != "outro"}


def diz_algo(escrito: str) -> bool:
    """Duas palavras diferentes ou mais, e uma delas com três letras ao menos. "ok" não diz nada."""
    ditas = set(re.findall(r"[a-z0-9]{2,}", mapa_dos_acentos(escrito).lower()))
    return len(ditas) > 1 and any(len(p) > 2 for p in ditas)


def _so_letras(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", mapa_dos_acentos(texto).lower()).strip()


def _so_repete_o_pedido(quem: str, itens: list[dict[str, Any]]) -> tuple[str, str]:
    """A frase sem motivo nenhum: a de hoje e a que o sistema gravava até 31/12/2026."""
    nome = lambda t: t[:1].lower() + t[1:] if t[1:2].islower() else t          # noqa: E731
    de_antes = [f"{nome(_corta(' '.join(i['texto'].split()), LETRAS_DO_NOME))} ({quantos(i['quantidade'], i.get('unidade'))})" for i in itens[:4]]
    ultimo = f" e mais {len(itens) - 4} itens" if len(itens) > 4 else ""
    return _so_letras(frase_do_motivo(quem, itens)), _so_letras(f"A secretaria precisa de {', '.join(de_antes[:-1]) + (' e ' if len(de_antes) > 1 else '') + ''.join(de_antes[-1:])}{ultimo}.")


def motivo_da_pessoa(motivo: dict[str, Any], quem: str, itens: list[dict[str, Any]]) -> str:
    """O motivo, se foi a pessoa que escreveu ou mudou, ou nada, se ele é uma das frases do programa."""
    texto = " ".join(str(motivo.get("motivo") or "").split())
    do_programa = {*map(_so_letras, frases_prontas(quem, itens).values()), *_so_repete_o_pedido(quem, itens), _so_letras(frase_do_motivo(quem, itens, "outro", str(motivo.get("outro") or "")))}
    return "" if _so_letras(texto) in do_programa else texto


def falta_do_motivo(quem: str, itens: list[dict[str, Any]], aconteceu: str, outro: str, texto: str) -> str:
    """O que a pessoa ainda não disse, ou nada. O clique basta, e só Outro motivo pede uma linha. Sem clique vale o texto inteiro, como na página de antes de 01/01/2027, se ele diz mais do que o pedido."""
    if aconteceu:
        return "qual é o motivo" if aconteceu == "outro" and not diz_algo(outro) else ""
    dito = _so_letras(texto)
    for repetido in _so_repete_o_pedido(quem, itens):
        dito = dito.removeprefix(repetido)
    return "" if diz_algo(dito) or (texto and PARA_FAZER.search(texto)) else O_PORQUE


def _dito_do_motivo(quem: str, itens: list[dict[str, Any]], aconteceu: str = "", outro: str = "", texto: str = "") -> dict[str, Any]:
    falta = falta_do_motivo(quem, itens, aconteceu, outro, texto)
    return {"motivo": (texto if aconteceu != "outro" else "") or frase_do_motivo(quem, itens, aconteceu, outro), "aconteceu": aconteceu, "outro": outro if aconteceu == "outro" else "", **({"falta_o_porque": falta} if falta else {})}


def sugerir_motivo(quem: str, itens: list[dict[str, Any]], hoje: date) -> tuple[dict[str, Any], list[Any], str]:
    """O que o documento de formalização da demanda pede e o pedido ainda não disse: o motivo e a data."""
    dia = dia_da_compra(hoje).isoformat()
    return {**_dito_do_motivo(quem, itens), "data": dia, **({"prioridade": PRIORIDADES[1], "vinculo": ""} if PARA_O_GOVPLAN else {})}, [], f"A data sugerida é o primeiro dia útil daqui a {DIAS_ATE_A_COMPRA} dias."


def texto_do_pedido(itens: list[dict[str, Any]]) -> str:
    return ". ".join(" ".join(p for p in (i["texto"], i["descricao"], i.get("classe_nome")) if p) for i in itens)


def _sem_abertura(texto: str) -> str:
    """O nome da coisa, sem a abertura de praxe: "Registro de preços para futura e eventual aquisição de ração para cães" vira "ração para cães"."""
    ditas = texto.split()
    while len(ditas) > 1 and palavras(ditas[0]) <= SEM_PESO:              # a palavra curta (de, e, a) não tem nenhuma, e sai também
        ditas.pop(0)
    return " ".join(ditas)


def _corta(texto: str, letras: int) -> str:
    """Até `letras`, sem partir palavra."""
    return texto if len(texto) <= letras else texto[:letras + 1].rsplit(" ", 1)[0].rstrip(" ,.")


def texto_para_o_modelo(itens: list[dict[str, Any]]) -> str:
    """O pedido em até LETRAS_DO_PEDIDO letras, mais as classes. O que decide fica: cada um dos primeiros ITENS_LIDOS itens aparece com o nome dele, sem a abertura de praxe, e a classe do catálogo nunca é cortada."""
    lidos = itens[:ITENS_LIDOS]
    cada = LETRAS_DO_PEDIDO // max(1, len(lidos))
    nome = lambda i: _corta(" ".join(p for p in (_sem_abertura(i["texto"]), i.get("descricao")) if p), cada)
    return ". ".join(" ".join(p for p in (nome(i), i.get("classe_nome")) if p) for i in lidos) + (f". E mais {len(itens) - ITENS_LIDOS} itens" if len(itens) > ITENS_LIDOS else "")


def tipo_do_pedido(itens: list[dict[str, Any]]) -> str | None:
    """"material" ou "servico" quando o pedido inteiro é de um tipo só, ou nada."""
    tipos = {i["tipo"] for i in itens}
    return tipos.pop() if len(tipos) == 1 else None


def _e_servico(itens: list[dict[str, Any]]) -> dict[str, bool]:
    """O serviço não é entregue, é feito: a frase do documento e os nomes dos campos da tela mudam."""
    return {"servico": True} if tipo_do_pedido(itens) == "servico" else {}


def _paga_so_pessoa(d: dict[str, Any], pedido: str) -> bool:
    """A verba da folha de pagamento e a de pessoa física não pagam compra comum, e a lei sozinha não as sugere (31/12/2026). São um terço das linhas da lei de 2026, e a coleta seletiva saía por pessoa física.
    A compra antiga que as usou continua trazendo as duas. O benefício do servidor sai da folha, e o aluguel de imóvel costuma ser pago a pessoa física."""
    dito = mapa_dos_acentos(pedido).lower()
    return (bool(DA_FOLHA.search(d["nome_da_acao"])) and not re.search(r"\b(beneficio|vale|estagi|seguro de vida|plano de saude)", dito)
            or d["natureza"][:6] == "339036" and not re.search(r"\b(imovel|imoveis|pessoa fisica)", dito))


def da_lei(d: dict[str, Any], compra: str | None = None) -> dict[str, Any]:
    """Uma linha da lei do orçamento como o campo a guarda. `compra` é a compra antiga que usou esta verba."""
    return {"codigo": orcamento_da_prefeitura.codigo(d), "acao": d["acao"], "nome_da_acao": orcamento_da_prefeitura.nome_em_portugues(d["nome_da_acao"]),
            "natureza": orcamento_da_prefeitura.NATUREZAS.get(d["natureza"][:6], d["natureza"]), "fonte": d["fonte"], "unidade": d["nome_da_unidade"], "ano": d["ano"], "compra": compra}


def sugerir_dotacao(pedido: str, antigas: list[dict[str, Any]], orcamento: list[dict[str, Any]], quantas: int = QUANTAS_OPCOES,
                    tipo: str | None = None, secretaria: str | None = None) -> tuple[list[dict[str, Any]], str]:
    """As dotações, da mais provável à menos: a das compras antigas parecidas da secretaria e, depois delas, as da lei do orçamento cuja ação fala do mesmo assunto.
    A natureza da despesa separa material de serviço: quando o pedido inteiro é de um `tipo`, a dotação do outro fica de fora, e só entra quando não há nenhuma do tipo do pedido.
    A compra antiga feita para várias secretarias traz a dotação de todas, e só entra a da `secretaria` que pede.
    Com a lei no banco, a dotação que não está nela não entra (31/12/2026): a ação 2075 saiu da lei de 2026, e a compra antiga a punha em primeiro."""
    na_lei = {(d["unidade"][:3], d["acao"], d["natureza"][:6]): d for d in reversed(orcamento)}
    notas: dict[tuple[str, str, str], float] = defaultdict(float)
    de_onde: dict[tuple[str, str, str], str] = {}
    escrito: dict[tuple[str, str, str], str] = {}
    for a in antigas:
        for lugar, bruto in enumerate(a["dotacoes"][:12]):
            unidade, _, _, _, acao, natureza = bruto.split(".")
            chave = (unidade[:3], acao, natureza[:6])
            if (secretaria and orcamento_da_prefeitura.secretaria_da_unidade(unidade) != secretaria) or (na_lei and chave not in na_lei):
                continue
            notas[chave] += a["peso"] / (1 + 0.25 * lugar)
            de_onde.setdefault(chave, a["chave"])
            escrito.setdefault(chave, bruto)
    for d, igual in zip(orcamento, semelhancas(pedido, [d["nome_da_acao"] for d in orcamento]), strict=True):
        if d["natureza"][:6] in orcamento_da_prefeitura.NATUREZAS and not _paga_so_pessoa(d, pedido):
            notas[(d["unidade"][:3], d["acao"], d["natureza"][:6])] += 0.03 * igual + 1e-15 * d["valor"]
    do_outro = lambda c: tipo is not None and (c[2][4:6] in DE_MATERIAL) != (tipo == "material")          # noqa: E731
    saida = []
    for chave in sorted([c for c in notas if not do_outro(c)] or notas, key=lambda c: -notas[c])[:quantas]:
        saida.append(da_lei(na_lei[chave], de_onde.get(chave)) if chave in na_lei else {
            "codigo": escrito[chave], "acao": chave[1], "nome_da_acao": "", "natureza": orcamento_da_prefeitura.NATUREZAS.get(chave[2], chave[2]), "fonte": "", "unidade": "", "ano": None, "compra": de_onde.get(chave)})
    return saida, origem_da_dotacao(saida[0]) if saida else ""


def origem_da_dotacao(d: dict[str, Any]) -> str:
    return f"A compra {_numero(d['compra'])}, da mesma secretaria, usou esta dotação." if d.get("compra") else "A ação da lei do orçamento fala do mesmo assunto do pedido."


# ---------------------------------------------------------------------------------------------------------
# A pergunta ao modelo. Ele devolve números que estão na lista, e o resto é descartado.

SISTEMA_DA_DOTACAO = """Você trabalha no planejamento da Prefeitura de Contagem. Recebe um pedido de compra, as dotações possíveis da secretaria que pede, numeradas, e compras antigas dela com \
os números das dotações que usaram. Diga de quais dotações o dinheiro deve sair.
Olhe a ação (para que serve o gasto) e a natureza (material de consumo, equipamento permanente, serviço de empresa, obra). A compra antiga do mesmo assunto é a melhor pista.
A ação de outro público ou de outro serviço não serve. Quando nenhuma fala do que o pedido faz, fique com a ação das atividades administrativas da secretaria.
Responda só com uma linha, com os números de 3 dotações da lista, da mais provável à menos provável, assim: DOTACOES: 4, 1, 9"""


def _chave_da_dotacao(codigo: str) -> tuple[str, str, str] | None:
    """O órgão, a ação e a natureza de um código, sem o que muda de um ano para o outro."""
    p = codigo.split(".")
    return (p[0][:3], p[4], p[5][:6]) if len(p) >= 6 else None


def pergunta_da_dotacao(pedido: str, opcoes: list[dict[str, Any]], antigas: list[dict[str, Any]], secretaria: str) -> dict[str, str]:
    """A compra antiga diz a dotação pelo número da lista, e não pelo código de 28 algarismos, que custa mais e não diz nada ao modelo."""
    lista = "\n".join(f"{n}. {o['nome_da_acao'] or 'ação ' + o['acao']} | {o['natureza']}" for n, o in enumerate(opcoes, 1))
    numero = {_chave_da_dotacao(o["codigo"]): n for n, o in reversed(list(enumerate(opcoes, 1)))}
    passado = []
    for a in antigas:
        usou = list(dict.fromkeys(str(numero[k]) for d in a["dotacoes"] if (k := _chave_da_dotacao(d)) in numero))[:4]
        if usou and len(passado) < COMPRAS_DA_DOTACAO:
            passado.append(f"- {' '.join((a['objeto'] or '').split())[:180]} => {', '.join(usou)}")
    return {"sistema": SISTEMA_DA_DOTACAO, "texto": f"AS DOTAÇÕES\n{lista or 'nenhuma'}\n\nCOMPRAS ANTIGAS DA SECRETARIA E AS DOTAÇÕES QUE USARAM\n{chr(10).join(passado) or 'nenhuma'}"
                                                   f"\n\nO PEDIDO\nSecretaria que pede: {secretaria}\n{pedido}"}




def numeros_da_resposta(resposta: str, marca: str) -> list[int]:
    achados = re.findall(rf"{marca}\s*:([^\n]*)", resposta or "", re.IGNORECASE)
    return list(dict.fromkeys(int(n) for n in re.findall(r"\d+", achados[-1])))[:QUANTAS_OPCOES] if achados else []


# ---------------------------------------------------------------------------------------------------------
# O banco.

def _do_ano(con: db.Conexao, tabela: str, ano: int) -> int | None:
    """O ano pedido, ou o último que está no banco: em janeiro a lei e o plano novos ainda podem não ter chegado."""
    anos = [l["ano"] for l in con.execute(f"SELECT DISTINCT ano FROM {tabela}").fetchall()]
    return ano if ano in anos else max(anos, default=None)


def _a_lei(con: db.Conexao, secretaria: str) -> tuple[list[dict[str, Any]], int | None, int]:
    """(as linhas da lei do orçamento em que esta secretaria gasta, o ano delas, o ano da compra). Quem não tem unidade na lei, como a Chefia de Gabinete, gasta pela de outro órgão, e vê todas."""
    ano = ano_da_compra(date.fromisoformat(db.agora_iso()[:10]))
    da_lei_de = _do_ano(con, "dotacao_do_orcamento", ano)
    todas = [dict(l) for l in con.execute("SELECT * FROM dotacao_do_orcamento WHERE ano = %s ORDER BY ordem", (da_lei_de,)).fetchall()]
    return [l for l in todas if not orcamento_da_prefeitura.tem_unidade(secretaria) or orcamento_da_prefeitura.secretaria_da_unidade(l["unidade"]) == secretaria], da_lei_de, ano


def _codigos_da_lei(con: db.Conexao, secretaria: str) -> dict[str, dict[str, Any]]:
    """Cada verba da secretaria na lei, pela forma única do código, com a fonte."""
    return {verba_da_compra.escrito(v): v for v in map(da_lei, _a_lei(con, secretaria)[0])}


@contextmanager
def _como_carga(con: db.Conexao) -> Iterator[None]:
    """A leitura em que o usuário do ar enxerga o cadastro da prefeitura inteiro. A regra de acesso por linha esconde a prefeitura e as secretarias de quem não diz quem é, e o que se diz
    só vale até o fim da transação. Sem ela, a página não abria no ar, e as linhas do plano vinham sem secretaria."""
    con.execute("BEGIN READ ONLY")
    try:
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        yield
    finally:
        con.execute("COMMIT")


def linhas_do_plano(con: db.Conexao, secretaria: str) -> list[dict[str, Any]]:
    """As linhas desta secretaria nos planos que o banco tem, do mais novo ao mais velho. A de outra secretaria e a que o plano já retirou não vêm."""
    with _como_carga(con):
        return [dict(l) for l in con.execute(
            "SELECT p.id_pca, p.ano, p.numero_item AS numero, COALESCE(p.classe_nome, p.descricao) AS classe, p.valor_total AS valor "
            "FROM item_do_plano_anual p JOIN secretaria_do_item_do_plano s USING (id_pca, numero_item) JOIN secretaria se ON se.id = s.secretaria_id "
            "WHERE se.slug = %s AND p.retirado_em IS NULL ORDER BY p.ano DESC, p.id_pca, p.numero_item", (secretaria,)).fetchall()]


def _plano_da_tela(con: db.Conexao, p: dict[str, Any], ano: int, demanda: str | None) -> dict[str, Any]:
    """O que o programa achou no plano: a demanda escrita, as `linhas` dela quando ela é certa, e os lugares possíveis quando não é. `demanda` é a que a pessoa acabou de digitar. Sem ela, vale a do rascunho
    e, depois, a gravada."""
    if not ainda_muda(p["etapa"]):
        return {}
    gravado = next((g["valor"] for g in p["gravadas"] if g["assunto"] == "plano" and g["confirmado"]), {})
    do_rascunho = ((p["rascunho"] or {}).get("campos") or {}).get("demanda")
    escrita = next((d for d in (demanda, do_rascunho, gravado.get("demanda")) if d is not None), "")[:40].strip()
    linhas, do_ano = linhas_do_plano(con, p["secretaria"]), _do_ano(con, "item_do_plano_anual", ano)
    achada = _a_demanda(escrita, linhas, ano)
    certa = achada["situacao"] == "achada"
    dela = [] if certa else achada["linhas"]          # a demanda de outro ano existe, e é só um lugar possível
    possiveis = [] if certa else [*dela, *(demanda_no_plano.possiveis(p["itens"], [l for l in linhas if l["ano"] == do_ano], semelhancas) if not dela else [])]
    return {"ano": ano, "ano_do_plano": do_ano, "escrita": escrita, "situacao": achada["situacao"], "demanda": achada["demanda"], "ano_da_demanda": achada["ano"],
            "linhas": achada["linhas"] if certa else [], "dela": bool(dela), "possiveis": possiveis}


def _a_demanda(escrita: str, linhas: list[dict[str, Any]], ano: int) -> dict[str, Any]:
    """A demanda escrita, procurada entre as da secretaria. Sem nada escrito, a situação vem vazia."""
    from contato import plano_anual  # só aqui: ele traz o leitor do portal, que o pacote da tela não leva
    return plano_anual.procurar_demanda(escrita, demanda_no_plano.da_secretaria(linhas), ano) if escrita else {"situacao": "", "demanda": None, "ano": None, "linhas": []}


def compras_antigas(con: db.Conexao, prefeitura: str, secretaria: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(as da secretaria, todas), com o que cada uma diz da entrega e da dotação. A secretaria sai do nome da unidade que comprou e, sem ele, da dotação escrita no edital."""
    with _como_carga(con):
        cadastro = secretaria_do_plano.cadastro_da_prefeitura(con, prefeitura)
        slugs = {l["id"]: l["slug"] for l in con.execute("SELECT id, slug FROM secretaria").fetchall()}
        todas = [dict(l) for l in con.execute(
            "SELECT c.chave_origem AS chave, c.objeto, c.publicada_em, c.unidade, p.enderecos, p.prazo, p.forma, p.dotacoes FROM passado_da_compra p "
            "JOIN compra_publicada_do_orgao c ON c.chave_origem = p.chave_compra").fetchall()]
    da_unidade: dict[str | None, str | None] = {}
    for a in todas:
        if a["unidade"] not in da_unidade:
            achada = plano_pdf.no_cadastro(a["unidade"], cadastro)
            da_unidade[a["unidade"]] = slugs.get(achada["id"]) if achada else None
        a["secretaria"] = da_unidade[a["unidade"]] or (orcamento_da_prefeitura.secretaria_da_unidade(a["dotacoes"][0]) if a["dotacoes"] else None)
        a["dotacoes"] = orcamento_da_prefeitura.no_orcamento_de(ano_da_compra(date.fromisoformat(db.agora_iso()[:10])), a["dotacoes"])
    return [a for a in todas if a["secretaria"] == secretaria], todas


def _o_pedido(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        achado = v.execute("SELECT se.slug, se.nome, pr.slug AS prefeitura, p.secretaria_id, p.aberto_por FROM processo p JOIN secretaria se ON se.id = p.secretaria_id JOIN prefeitura pr ON pr.id = se.prefeitura_id "
                           "WHERE p.id = %s", (processo_id,)).fetchone()
        itens = [dict(l) for l in v.execute("SELECT id, tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]
        gravadas = _gravadas(v, processo_id)
        etapa = v.execute("SELECT para_etapa FROM movimento_do_processo WHERE processo_id = %s AND para_etapa IS NOT NULL ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
        outros = [dict(l) for l in v.execute(
            "SELECT p.referencia, (SELECT string_agg(i.texto, ', ' ORDER BY i.id) FROM item_do_pedido i WHERE i.processo_id = p.id) AS itens FROM processo p "
            "WHERE p.secretaria_id = (SELECT secretaria_id FROM processo WHERE id = %s) AND p.id <> %s ORDER BY p.id DESC LIMIT 30", (processo_id, processo_id)).fetchall()]
        rascunho = v.execute(f"SELECT {SO_DO_PEDIDO} AS campos, gravado_em FROM rascunho_do_complemento WHERE processo_id = %s AND usuario_id = %s AND {SO_DO_PEDIDO} <> '{{}}'", (processo_id, usuario_id)).fetchone() if _ha_rascunho(v) else None
        trocas, de_quem_pede = troca_do_item.ler_trocas(v, [processo_id]).get(processo_id), responsavel_do_pedido.campos_gravados(v, processo_id)
    if rascunho and trocas:          # o motivo, a entrega e a verba não são do item, e ficam como ela os escreveu. Os tamanhos do item que mudou e o plano saem do campo e aparecem ao lado
        rascunho = sem_o_item_de_antes(dict(rascunho), trocas, itens, achado["nome"] if achado else "")
    if achado is None:
        raise ComplementoInvalido(FORA_DO_ALCANCE)
    responde = responsavel_do_pedido.de_agora(con, de_quem_pede, achado["aberto_por"])
    classes = {(l["tipo"], l["codigo"]): dict(l) for l in con.execute(
        "SELECT tipo, codigo, classe_nome, grupo_nome FROM item_do_catalogo_federal WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([i["tipo"] for i in itens], [i["codigo"] for i in itens])).fetchall()}
    for i in itens:
        i.update({c: classes.get((i["tipo"], i["codigo"]), {}).get(c) for c in ("classe_nome", "grupo_nome")})
    return {"secretaria": achado["slug"], "nome": achado["nome"], "prefeitura": achado["prefeitura"], "itens": itens, "gravadas": gravadas, "responsavel": responde, "secretaria_id": achado["secretaria_id"], "aberto_por": achado["aberto_por"], "etapa": etapa["para_etapa"] if etapa else None, "outros_pedidos": [{**o, "itens": (o["itens"] or "")[:60]} for o in outros], "rascunho": dict(rascunho) if rascunho else None}


def _ela_deixou_vazio(g: Mapping[str, Any]) -> bool:
    """A pessoa passou por este assunto e seguiu sem ele. A sugestão do sistema só entra em campo em que ninguém mexeu (02/01/2027)."""
    return not g["confirmado"] and bool(g["valor"].get(falta_no_pedido.SEGUIU))


def _verba_esvaziada(g: dict[str, Any]) -> dict[str, Any]:
    """A verba que a pessoa deixou vazia, sem código nenhum. Até 02/01/2027 a sugestão ficava gravada junto, e voltava marcada. Ela continua entre as opções."""
    if not _ela_deixou_vazio(g):
        return g
    return {**g, "valor": {falta_no_pedido.SEGUIU: True}, "opcoes": _com_a_que_saiu(g)}


def _com_a_que_saiu(g: Mapping[str, Any]) -> list[dict[str, Any]]:
    """As opções da verba depois que ela saiu do campo: a que estava nele vem primeiro, e a pessoa ainda a acha na lista."""
    valor = g["valor"]
    era = [{k: x for k, x in valor.items() if k not in (falta_no_pedido.SEGUIU, "outras")}, *(valor.get("outras") or [])]
    saem: dict[str, dict[str, Any]] = {}
    for d in (*era, *g["opcoes"]):
        if d.get("codigo"):
            saem.setdefault(verba_da_compra.escrito(d) or d["codigo"], d)
    return list(saem.values())


def _gravadas(v: db.Conexao, processo_id: int, todas: bool = False) -> list[dict[str, Any]]:
    """O que vale hoje em cada assunto. Com `todas`, vem também o que já valeu, da mais nova para a mais velha."""
    return [_verba_esvaziada(dict(l)) if l["assunto"] == "dotacao" else dict(l) for l in v.execute(
        "SELECT " + ("" if todas else "DISTINCT ON (assunto, item_id) ") + "id, assunto, item_id, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em FROM complemento_do_pedido "
        "WHERE processo_id = %s AND id > %s ORDER BY assunto, item_id, id DESC", (processo_id, troca_do_item.corte(v, processo_id, "complemento"))).fetchall()]


def _gravar(a: db.Conexao, usuario_id: int, processo_id: int, assunto: str, item_id: int | None, valor: dict[str, Any], opcoes: list[Any], origem: str, *, pelo_modelo: bool = False,
            confirmado: bool = False) -> None:
    a.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, item_id, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) "
              "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", (processo_id, assunto, item_id, json.dumps(valor, ensure_ascii=False, default=float),
                                                                    json.dumps(opcoes, ensure_ascii=False, default=float), origem[:500], pelo_modelo, confirmado, usuario_id, db.agora_iso()))


def perguntas_do_preco(gravadas: list[dict[str, Any]], criado_em: str) -> dict[str, Any]:
    """{"prontas": se não há mais o que esperar, "perguntas": de 0 a 3, no formato de medidas_do_preco.perguntas, "vistas": se a pessoa já respondeu ou seguiu com elas na tela}.
    A compra simples não tem nenhuma. A espera acaba ESPERA_DA_PESQUISA segundos depois de o pedido abrir, e a pesquisa que chega mais tarde entra quando a página abrir de novo.
    O pedido sem data não tem de onde contar, e não segura a página."""
    dita = next((g for g in gravadas if g["assunto"] == "objeto"), None)
    abriu = avisos_da_compra.instante(criado_em)
    passou = abriu is None or (datetime.fromisoformat(db.agora_iso()) - abriu).total_seconds() > ESPERA_DA_PESQUISA
    return {"prontas": dita is not None or passou, "perguntas": medidas_do_preco.perguntas(dita["valor"]) if dita else [], "vistas": bool(dita and dita["confirmado"])}


def preco_do_banco(v: db.Conexao, processo_id: int) -> dict[str, Any]:
    linha = v.execute("SELECT criado_em FROM processo WHERE id = %s", (processo_id,)).fetchone()
    if linha is None:
        raise ComplementoInvalido(FORA_DO_ALCANCE)
    return perguntas_do_preco(_gravadas(v, processo_id), linha["criado_em"])


def _opcoes_da_tela(g: dict[str, Any]) -> list[Any]:
    """As dotações são guardadas todas, para o modelo escolher, e só as primeiras aparecem."""
    return g["opcoes"][:QUANTAS_OPCOES - (1 if g["assunto"] != "dotacao" or verba_da_compra.lista(g["valor"]) else 0)]


def medidas(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Só as perguntas do preço. As páginas não as mostram mais desde 01/01/2027, e quem ainda pede é a página aberta antes disso."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        return preco_do_banco(v, processo_id)


def _pesquisa_respondida(pesquisa: dict[str, Any], precos: dict[str, Any]) -> dict[str, Any]:
    """A pesquisa com o que a pessoa mudou. O campo que ela deixou como estava continua valendo pela sugestão, com a origem."""
    ditas = {q["chave"]: q["resposta"] or q["sugestao"] for q in medidas_do_preco.perguntas(pesquisa)}
    novas = {k: " ".join(str(r).split())[:200] for k, r in precos.items() if k in ditas}
    return medidas_do_preco.responder(pesquisa, mudou) if (mudou := {k: r for k, r in novas.items() if r != ditas[k]}) else pesquisa


def responder_medidas(con: db.Conexao, usuario_id: int, processo_id: int, *, precos: dict[str, Any]) -> dict[str, Any]:
    """As respostas da página da compra aberta antes de 01/01/2027, que ainda tinha as perguntas."""
    p = _o_pedido(con, usuario_id, processo_id)
    if not ainda_muda(p["etapa"]):
        raise ComplementoInvalido(NAO_MUDA_MAIS)
    if dita := next((g for g in p["gravadas"] if g["assunto"] == "objeto"), None):
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            _gravar(a, usuario_id, processo_id, "objeto", None, _pesquisa_respondida(dita["valor"], precos), [], dita["origem"], pelo_modelo=True, confirmado=True)
    return medidas(con, usuario_id, processo_id)


def objeto_do_banco(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    """A pesquisa das medidas, inteira, com o que a pessoa respondeu. É o que o redator lê em compra["objeto"]."""
    return next((g["valor"] for g in _gravadas(v, processo_id) if g["assunto"] == "objeto"), None)


def dos_documentos_para_o_campo(a: db.Conexao, usuario_id: int, processo_id: int, secretaria: str, opcoes: list[dict[str, Any]], lei: Iterable[str] | None = None) -> bool:
    """A compra aberta antes de o campo existir: o código que os documentos dela dizem passa para o campo, já confirmado, porque alguém o enviou assim.
    Quando o campo existe e ficou em branco, o código entra como sugestão, e a pessoa confirma. Falso quando nenhum código se lê,
    ou quando o campo já tem alguma coisa."""
    gravadas = [g for g in _gravadas(a, processo_id) if g["assunto"] == "dotacao"]
    if any(g["confirmado"] or _ela_deixou_vazio(g) or g["valor"].get("registro_de_precos") or verba_da_compra.lista(g["valor"]) for g in gravadas):
        return False
    textos = [l["texto"] or "" for l in a.execute("SELECT DISTINCT ON (documento_id, ordem) texto FROM parte_do_documento WHERE processo_id = %s AND documento_id > %s ORDER BY documento_id, ordem, id DESC", (processo_id, troca_do_item.corte(a, processo_id, "documento"))).fetchall()]
    ditos = [c.escrito for t in textos for c in verba_da_compra.os_codigos(t) if not c.unidade or not orcamento_da_prefeitura.tem_unidade(secretaria) or orcamento_da_prefeitura.secretaria_da_unidade(c.unidade) == secretaria]
    if ditos:          # a fonte passa pela mesma regra do campo: o ano escrito ao lado do código não entra
        lei = orcamento_da_prefeitura.do_arquivo(ano_da_compra(date.fromisoformat(db.agora_iso()[:10]))) if lei is None else list(lei)
        ditos = [verba_da_compra.inteiro(*verba_da_compra.com_a_fonte(c, lei)[:2]) or c for c in ditos]
        _gravar(a, usuario_id, processo_id, "dotacao", None, verba_da_compra.valor_de({"codigo": c} for c in list(dict.fromkeys(ditos))[:MAXIMO_DE_VERBAS]), opcoes[:QUANTAS_OPCOES - 1], ESTAVA_NOS_DOCUMENTOS,
                pelo_modelo=True, confirmado=not gravadas)
    return bool(ditos)


def _dotacao_vazia(p: dict[str, Any], lei: list[dict[str, Any]]) -> bool:
    """A verba que ninguém confirmou e que está em branco, ou que é sugestão de antes de 31/12/2026 e não está na lei do orçamento."""
    na_lei = {verba_da_compra.escrito(da_lei(l)) for l in lei}
    return any(g["assunto"] == "dotacao" and not g["confirmado"] and not _ela_deixou_vazio(g) and not g["valor"].get("registro_de_precos")
               and (not (ditas := verba_da_compra.codigos(g["valor"])) or bool(na_lei) and not set(ditas) <= na_lei) for g in p["gravadas"])


def _sugestoes_que_faltaram(p: dict[str, Any], antigas: list[dict[str, Any]], todas: Any, dotacoes: list[dict[str, Any]], de_onde: str, vazia: bool) -> list[tuple[str, dict[str, Any], list[Any], str]]:
    """O pedido aberto antes de a lei do orçamento e as compras antigas entrarem no banco guardou a dotação e o endereço vazios. Enquanto ninguém confirma, ele recebe a sugestão que faltou."""
    abertas = {g["assunto"]: g["valor"] for g in p["gravadas"] if not g["confirmado"] and not _ela_deixou_vazio(g)}
    novas = []
    if vazia and dotacoes:
        novas.append(("dotacao", dotacoes[0], dotacoes[1:], de_onde))
    if "entrega" in abertas and not abertas["entrega"].get("endereco"):
        entrega, outros, de_quem = sugerir_entrega(antigas, todas, bool(_e_servico(p["itens"])))
        if entrega.get("endereco"):
            novas.append(("entrega", {**entrega, **_e_servico(p["itens"])}, outros, de_quem))
    return novas


def ler(con: db.Conexao, usuario_id: int, processo_id: int, *, demanda: str | None = None) -> dict[str, Any]:
    """O complemento do pedido. Na primeira vez calcula e grava as sugestões, sem esperar o modelo, e "perguntas" traz o que a tela ainda tem de perguntar a ele.
    "lei" são as verbas da secretaria na lei do orçamento, que a página filtra sozinha quando a pessoa procura outra, sem pedir nada ao servidor."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    ditos, texto = {g["assunto"] for g in p["gravadas"]}, texto_do_pedido(p["itens"])
    lei, ano_da_lei, ano = _a_lei(con, p["secretaria"])
    vazia, da_verba, pergunta = _dotacao_vazia(p, lei), next((g for g in p["gravadas"] if g["assunto"] == "dotacao"), None), {}
    sem_ler = bool(da_verba and da_verba["confirmado"] and not da_verba["valor"].get("registro_de_precos") and not verba_da_compra.lista(da_verba["valor"]))
    if not {"motivo", "entrega", "dotacao"} <= ditos or vazia or sem_ler or not (da_verba["pelo_modelo"] or da_verba["confirmado"] or _ela_deixou_vazio(da_verba)):
        antigas, todas = compras_antigas(con, p["prefeitura"], p["secretaria"])
        antigas = com_peso(texto, antigas, hoje)
        da_casa = lei if orcamento_da_prefeitura.tem_unidade(p["secretaria"]) else []
        dotacoes, de_onde = sugerir_dotacao(texto, antigas, da_casa, OPCOES_DA_DOTACAO, tipo_do_pedido(p["itens"]), p["secretaria"])
        pergunta = {"dotacao": pergunta_da_dotacao(texto_para_o_modelo(p["itens"]), dotacoes, antigas, p["nome"])}
        if vazias := _sugestoes_que_faltaram(p, antigas, todas, dotacoes, de_onde, vazia):
            with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
                for nova in vazias:
                    _gravar(a, usuario_id, processo_id, nova[0], None, *nova[1:])
                p["gravadas"] = _gravadas(a, processo_id)
        if not ditos - {"objeto"}:                      # a pesquisa das medidas pode terminar antes de a página abrir
            with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
                if ainda_muda(p["etapa"]):          # depois disso só a verba muda, e a compra antiga não ganha dado que ninguém confirmou
                    entrega, outros, de_quem = sugerir_entrega(antigas, todas, bool(_e_servico(p["itens"])))
                    _gravar(a, usuario_id, processo_id, "entrega", None, {**entrega, **_e_servico(p["itens"])}, outros, de_quem)
                    for i in p["itens"]:
                        if dela := sugerir_variacao(i):
                            _gravar(a, usuario_id, processo_id, "variacao", i["id"], *dela)
                    _gravar(a, usuario_id, processo_id, "motivo", None, *sugerir_motivo(p["nome"], p["itens"], hoje))
                if not dos_documentos_para_o_campo(a, usuario_id, processo_id, p["secretaria"], dotacoes, [verba_da_compra.escrito(da_lei(l)) for l in lei]):
                    _gravar(a, usuario_id, processo_id, "dotacao", None, dotacoes[0] if dotacoes else {"codigo": ""}, dotacoes[1:],
                            de_onde or "Não há compra antiga nem lei do orçamento para esta secretaria. Procure a verba.")
                troca_do_item.devolver_o_escrito(a, usuario_id, processo_id, _gravadas(a, processo_id), _e_servico(p["itens"]), _gravar, p["itens"], p["nome"])
                p["gravadas"] = _gravadas(a, processo_id)
        elif sem_ler:                                   # o código antigo que ninguém consegue ler: o campo aparece vazio, com as opções, e a pessoa escolhe
            p["gravadas"] = [{**g, "opcoes": dotacoes} if g is da_verba else g for g in p["gravadas"]]
    abertas = {g["assunto"] for g in p["gravadas"] if not g["pelo_modelo"] and not g["confirmado"] and not _ela_deixou_vazio(g)}
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        era_do_item = troca_do_item.o_que_era_do_item(v, processo_id, p["rascunho"], p["itens"], p["nome"])
    return {"itens": p["itens"], "secretaria": p["nome"], "outros_pedidos": p["outros_pedidos"], "pedido": no_formato(p["gravadas"], p["itens"]), "opcoes": {g["assunto"]: _opcoes_da_tela(g) for g in p["gravadas"]},
            "perguntas": {k: t for k, t in pergunta.items() if k in abertas and p["itens"]}, "rascunho": _rascunho_da_tela(p, usuario_id), "do_item_de_antes": era_do_item,
            "lei": [[verba_da_compra.escrito(d), d["nome_da_acao"], d["natureza"], d["unidade"]] for d in map(da_lei, lei)], "ano_da_lei": ano_da_lei, "ano_da_compra": ano, "plano": _plano_da_tela(con, p, ano, demanda),
            "visto": max((g["id"] for g in p["gravadas"]), default=0), "quem_pede": responsavel_do_pedido.da_tela(con, usuario_id, p["secretaria_id"], p["aberto_por"])}


def _rascunho_da_tela(p: dict[str, Any], usuario_id: int) -> dict[str, Any] | None:
    """O que a própria pessoa escreveu e não confirmou. `de_outra` traz as partes do pedido que hoje valem como outra pessoa confirmou, e a tela avisa antes de ela trocar.
    A hora não entra na conta: quem abriu a página antes da colega pode começar a escrever só depois de ela confirmar."""
    r, de_outra = p["rascunho"], {g["assunto"] for g in p["gravadas"] if g["confirmado"] and g["usuario_id"] != usuario_id}
    return r and {**r, "de_outra": sorted("preco" if assunto == "objeto" else assunto for assunto in de_outra)}      # "preco" é o nome desta parte na tela


TELAS = "telas"          # dentro do mesmo rascunho: o que ela escreveu nas outras páginas da compra, por formulário (guardar_tela)
SO_DO_PEDIDO = f"(campos - '{TELAS}')"
CABE_NO_RASCUNHO = 95_000          # letras. O banco recusa o rascunho acima de 100.000 (migração 0072)
NOME_DA_TELA = re.compile(r"[\w-]{1,80}\|[\w.:-]{0,80}", re.ASCII)
DO_ITEM_DE_ANTES = "do_item_de_antes"          # dentro do rascunho: o que ela tinha escrito para o item que mudou, guardado junto do que escreve depois


def sem_o_item_de_antes(rascunho: dict[str, Any], trocas: list[dict[str, Any]], itens: list[dict[str, Any]] | None = None, quem: str = "") -> dict[str, Any]:
    """O rascunho depois de uma troca do item. O motivo, a entrega e a verba ficam nos campos como ela os escreveu. `do_item` traz os tamanhos do item que mudou e a resposta do plano, para a página mostrar
    ao lado, e `mudou` diz que o item é outro desde que ela escreveu."""
    campos, mudou, desde = dict(rascunho["campos"]), {}, [t for t in trocas if rascunho["gravado_em"] <= t["feita_em"]]
    outro = any(not troca_do_item.so_ajusta(t) for t in desde)          # só a quantidade, ou uma linha a menos, não tira nada do campo
    do_item = json.loads(campos.pop(DO_ITEM_DE_ANTES, "[]"))
    for m in (m for t in desde for m in t["mudou"] if troca_do_item.outro_item(m)):
        mudou.setdefault(m["item_id"], m["antes"]["texto"] if m["antes"] else "")
    if desde and itens is not None and campos.get("motivo") and not motivo_da_pessoa(campos, quem, troca_do_item.itens_de_antes(itens, desde)):
        campos["motivo"] = ""          # a frase do programa sai de novo, com os itens e as quantidades de agora
    campos = {k: v for k, v in campos.items() if not (desde and re.fullmatch(r"v\d+ok", k))}          # com a quantidade nova, os tamanhos se confirmam de novo
    de_agora = {i["id"]: i for i in itens or []}
    for n in {m["item_id"] for t in desde for m in t["mudou"] if m["antes"] and m["depois"] and m["antes"]["quantidade"] != m["depois"]["quantidade"]}:
        partes = [{"nome": campos.get(f"v{n}n{k}", ""), "quantidade": campos.get(f"v{n}q{k}", "")} for k in range(MAXIMO_DE_TAMANHOS)]
        if n in de_agora and e_a_sugestao(de_agora[n], {"nome": campos.get(f"v{n}"), "partes": partes}):          # a sugestão da quantidade de antes não volta por cima da nova
            campos = {k: v for k, v in campos.items() if not re.fullmatch(rf"v{n}(pede|[nq]\d+)?", k)}
    for item_id, texto in mudou.items():
        dela = [(campos.pop(f"v{item_id}n{k}", "").strip(), campos.pop(f"v{item_id}q{k}", "").strip()) for k in range(100)]
        nome = campos.pop(f"v{item_id}", "") or "tamanhos"
        campos.pop(f"v{item_id}pede", None)
        if outro and (ditas := ", ".join(f"{n or 'sem nome'}: {q or 'sem quantidade'}" for n, q in dela if n or q)):
            do_item.append({"nome": f"{nome[:1].upper()}{nome[1:]} de {texto}, ainda sem confirmar", "texto": ditas})
    if outro:          # o modelo é escolhido de novo para o item novo
        campos.pop("modelo_da_compra", None)
    if outro and (plano := campos.pop("plano", "")):
        do_item.append({"nome": "Plano anual, ainda sem confirmar", "texto": "A compra não está no plano." if plano == "fora" else "A compra está no plano."})
    return {**rascunho, "campos": campos, "do_item": do_item, "mudou": outro}


def tem_rascunho(a: db.Conexao, usuario_id: int, processo_id: int) -> bool:
    return _ha_rascunho(a) and a.execute(f"SELECT 1 FROM rascunho_do_complemento WHERE processo_id = %s AND usuario_id = %s AND {SO_DO_PEDIDO} <> '{{}}'", (processo_id, usuario_id)).fetchone() is not None


def _ha_rascunho(v: db.Conexao) -> bool:
    """Nos minutos da publicação o código novo encontra o banco sem a migração 0072, e a página abre e confirma do mesmo jeito."""
    return bool(v.execute("SELECT to_regclass('rascunho_do_complemento') IS NOT NULL").fetchone()[0])


def _guardar_rascunho(a: db.Conexao, usuario_id: int, processo_id: int, campos: dict[str, str], chegou: int) -> None:
    a.execute("INSERT INTO rascunho_do_complemento AS r (processo_id, usuario_id, campos, chegou, gravado_em) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (processo_id, usuario_id) DO UPDATE "
              f"SET campos = EXCLUDED.campos || jsonb_strip_nulls(jsonb_build_object('{TELAS}', r.campos->'{TELAS}')), chegou = EXCLUDED.chegou, gravado_em = EXCLUDED.gravado_em WHERE r.chegou <= EXCLUDED.chegou",
              (processo_id, usuario_id, json.dumps(campos, ensure_ascii=False), chegou, db.agora_iso()))


def telas_guardadas(v: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, dict[str, Any]]:
    """{formulário: {"versao", "campos": [[nome, valor]]}} do que esta pessoa escreveu nas páginas da compra e ainda não gravou."""
    l = v.execute(f"SELECT campos->'{TELAS}' AS telas FROM rascunho_do_complemento WHERE processo_id = %s AND usuario_id = %s", (processo_id, usuario_id)).fetchone() if _ha_rascunho(v) else None
    return {nome: {"versao": t["versao"], "campos": t["campos"]} for nome, t in ((l and l["telas"]) or {}).items() if t["campos"]}


def _guardar_tela(a: db.Conexao, usuario_id: int, processo_id: int, tela: str, campos: list[list[str]], chegou: int) -> None:
    (nome, versao), um = tela.split("|", 1), (processo_id, usuario_id)
    a.execute("INSERT INTO rascunho_do_complemento (processo_id, usuario_id, campos, chegou, gravado_em) VALUES (%s, %s, '{}', 0, %s) ON CONFLICT (processo_id, usuario_id) DO NOTHING", (*um, db.agora_iso()))
    l = a.execute("SELECT campos, gravado_em FROM rascunho_do_complemento WHERE processo_id = %s AND usuario_id = %s FOR UPDATE", um).fetchone()
    telas = dict(l["campos"].get(TELAS) or {})
    if telas.get(nome, {}).get("chegou", 0) > chegou:          # a gravação atrasada não passa por cima da mais nova, nem volta depois do envio aceito
        return
    telas = {n: t for n, t in telas.items() if n != nome and (t["campos"] or t["chegou"] > chegou - 86_400_000)}
    dela = {nome: {"versao": versao, "chegou": chegou, "campos": [[n, texto_sem_cpf(t)] for n, t in campos]}}
    junto = lambda: json.dumps({**l["campos"], TELAS: {**telas, **dela}}, ensure_ascii=False)  # noqa: E731
    while len(junto()) > CABE_NO_RASCUNHO and telas:          # o mais antigo sai para o de agora caber
        telas.pop(min(telas, key=lambda n: telas[n]["chegou"]))
    if len(junto()) > CABE_NO_RASCUNHO:
        raise ComplementoInvalido("o texto é maior do que o rascunho guarda")
    # a hora é a do rascunho do pedido, quando há um: é por ela que se sabe se ele é de antes de uma troca do item
    quando = l["gravado_em"] if set(l["campos"]) - {TELAS} else db.agora_iso()
    a.execute("UPDATE rascunho_do_complemento SET campos = %s, gravado_em = %s WHERE processo_id = %s AND usuario_id = %s", (junto(), quando, *um))


def rascunho(con: db.Conexao, usuario_id: int, processo_id: int, *, campos: Any, chegou: int, tela: str | None = None) -> dict[str, Any]:
    """Guarda o que a pessoa escreveu e ainda não confirmou, no lugar do rascunho anterior dela. A gravação atrasada, que chegou à porta antes da última ou antes de ela confirmar, não muda nada.
    Com `tela` ("formulário|versão"), `campos` são os pares [nome, valor] daquele formulário de outra página da compra, e a lista vazia o apaga. Os outros ficam como estão."""
    if tela is not None:
        if not isinstance(tela, str) or not NOME_DA_TELA.fullmatch(tela) or type(chegou) is not int or not isinstance(campos, list) or len(campos) > 80 or not all(
                isinstance(c, list) and len(c) == 2 and all(isinstance(x, str) for x in c) and len(c[0]) <= 60 for c in campos):
            raise ComplementoInvalido("o rascunho de uma página traz o nome do formulário e os pares de campo e texto")
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
                raise ComplementoInvalido(FORA_DO_ALCANCE)
            if not _ha_rascunho(a):
                raise ComplementoInvalido("o sistema está sendo atualizado, e o rascunho ainda não foi guardado")
            _guardar_tela(a, usuario_id, processo_id, tela, campos, chegou)
        return {"feito": True}
    if not isinstance(campos, dict) or not all(isinstance(v, str) for v in campos.values()) or not isinstance(chegou, int):
        raise ComplementoInvalido("o rascunho traz só os textos dos campos e a hora em que chegou")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
            raise ComplementoInvalido(FORA_DO_ALCANCE)
        if not _ha_rascunho(a):
            raise ComplementoInvalido("o sistema está sendo atualizado, e o rascunho ainda não foi guardado")      # a página recebe 404 e tenta de novo em 10 segundos
        dela, trocas = {k: texto_sem_cpf(v)[:2000] for k, v in campos.items()}, troca_do_item.ler_trocas(a, [processo_id]).get(processo_id)
        antes = a.execute(f"SELECT {SO_DO_PEDIDO} AS campos, gravado_em FROM rascunho_do_complemento WHERE processo_id = %s AND usuario_id = %s", (processo_id, usuario_id)).fetchone() if trocas else None
        if antes and (do_item := sem_o_item_de_antes(dict(antes), trocas)["do_item"]):
            dela[DO_ITEM_DE_ANTES] = json.dumps(do_item, ensure_ascii=False)
        _guardar_rascunho(a, usuario_id, processo_id, dela, chegou)
    return {"feito": True}


def limpar_rascunhos(con: db.Conexao) -> int:
    """Tira o rascunho de conta apagada e o que passou de 30 dias sem ninguém mexer. O da compra apagada já saiu junto com ela. Quem apaga é a função do dono (migração 0072)."""
    if con.execute("SELECT to_regprocedure('limpar_rascunho_do_complemento()') IS NULL AS falta").fetchone()["falta"]:
        return 0                      # entre a troca do código e a migração, a rotina do dia segue sem esta parte
    return con.execute("SELECT limpar_rascunho_do_complemento() AS n").fetchone()["n"]


SEM_IA = " A IA não ordenou as verbas em "          # a marca do motivo da falha, no fim da origem da sugestão


def o_modelo_disse(con: db.Conexao, usuario_id: int, processo_id: int, *, respostas: dict[str, str], falha: str = "") -> dict[str, Any]:
    """Grava a escolha do modelo no lugar da primeira sugestão da verba. O que a pessoa já confirmou não muda, e a resposta fora do formato deixa a sugestão como estava.
    Sem resposta, `falha` diz por quê, e o motivo fica gravado junto da sugestão do programa (Ramon, 01/01/2027, entrada 1409 do registro de decisões)."""
    p = _o_pedido(con, usuario_id, processo_id)
    aberta = next((g for g in p["gravadas"] if g["assunto"] == "dotacao" and not g["confirmado"] and not g["pelo_modelo"] and not _ela_deixou_vazio(g)), None)
    antes = [aberta["valor"], *aberta["opcoes"]] if aberta else []
    if ordem := [antes[n - 1] for n in numeros_da_resposta(respostas.get("dotacao", ""), "DOTACOES") if 1 <= n <= len(antes)]:
        outras = list({d["codigo"]: d for d in [*ordem[1:], *antes] if d["codigo"] != ordem[0]["codigo"]}.values())
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if not any(g["assunto"] == "dotacao" and g["confirmado"] for g in _gravadas(a, processo_id)):            # a pessoa pode ter confirmado enquanto o modelo pensava
                _gravar(a, usuario_id, processo_id, "dotacao", None, ordem[0], outras[:QUANTAS_OPCOES - 1], origem_da_dotacao(ordem[0]), pelo_modelo=True)
    elif aberta and " ".join(str(falha).split()):
        da_sugestao, _, ja_dito = aberta["origem"].partition(SEM_IA)
        motivo = " ".join(str(falha).split())[:160]
        if not ja_dito.endswith(f": {motivo}."):          # a mesma falha de novo não vira outra linha
            agora = db.agora_iso()
            with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
                if not any(g["assunto"] == "dotacao" and (g["confirmado"] or g["pelo_modelo"]) for g in _gravadas(a, processo_id)):
                    _gravar(a, usuario_id, processo_id, "dotacao", None, aberta["valor"], aberta["opcoes"], f"{da_sugestao[:250]}{SEM_IA}{agora[8:10]}/{agora[5:7]}/{agora[:4]}, às {agora[11:16]}: {motivo}.")
    return ler(con, usuario_id, processo_id)


def _inteiro_de(valor: Any, nome: str, maximo: int) -> int:
    if not re.fullmatch(r"\d{1,4}", str(valor or "").strip()) or not 1 <= int(str(valor)) <= maximo:
        raise ComplementoInvalido(f"{nome} tem de ser um número de 1 a {maximo}")
    return int(str(valor))


def endereco_conferido(escrito: Any) -> str:
    endereco = texto_sem_cpf(" ".join(str(escrito or "").split()))
    if not 8 <= len(endereco) <= 300:
        raise ComplementoInvalido("escreva o endereço da entrega, com a rua e o número")
    return endereco


def _entrega_conferida(e: dict[str, Any]) -> dict[str, Any]:
    endereco = endereco_conferido(e.get("endereco"))
    partes = _inteiro_de(e.get("partes"), "o número de entregas", MAXIMO_DE_PARTES_DA_ENTREGA)
    if partes > 1 and not e.get("cada_dias"):          # com uma entrega só a pergunta não aparece. Sem JavaScript ela aparece agora, na página que volta
        raise ComplementoInvalido("diga de quanto em quanto tempo será cada uma")
    return {"endereco": endereco, "partes": partes, "cada_dias": _inteiro_de(e.get("cada_dias"), "o intervalo entre as entregas", 365) if partes > 1 else None,
            "prazo_dias": _inteiro_de(e.get("prazo_dias"), "o prazo da entrega", 365), "prazo_uteis": bool(e.get("prazo_uteis"))}


def _variacao_conferida(item: dict[str, Any], v: dict[str, Any]) -> dict[str, Any]:
    """A soma fecha com a quantidade do pedido. Sem partes, o item não varia."""
    if v.get("nome") not in NOMES_DA_VARIACAO or not isinstance(v.get("partes"), list) or len(v["partes"]) > MAXIMO_DE_TAMANHOS:
        raise ComplementoInvalido("a divisão do item é por tamanho, cor ou modelo")
    partes, soma = [], Decimal(0)
    for parte in v["partes"]:
        nome = " ".join(str(parte.get("nome") or "").split())[:40]
        try:
            quantidade = Decimal(str(parte.get("quantidade") or "0").replace(",", "."))
        except InvalidOperation:
            raise ComplementoInvalido(f"a quantidade de {nome or 'um dos tamanhos'} tem de ser um número") from None
        if not quantidade.is_finite() or quantidade < 0 or (quantidade > 0) and not nome:
            raise ComplementoInvalido("escreva o nome e a quantidade de cada tamanho, cor ou modelo")
        if quantidade:
            partes.append({"nome": nome, "quantidade": f"{quantidade.normalize():f}"})
            soma += quantidade
    if partes and soma != item["quantidade"]:
        raise ComplementoInvalido(f"a soma de {(item['texto'] or '')[:60]} deu {soma.normalize():f}, e o pedido é de {item['quantidade'].normalize():f}".replace(".", ","))
    return {"nome": v["nome"], "partes": partes}


def _variacao_como_veio(v: dict[str, Any]) -> dict[str, Any]:
    """A divisão de quem seguiu sem confirmar, com a soma que tiver. Ela volta ao campo, e a que não fecha não sai em documento nenhum (no_formato)."""
    if v.get("nome") not in NOMES_DA_VARIACAO or not isinstance(v.get("partes"), list) or len(v["partes"]) > MAXIMO_DE_TAMANHOS:
        raise ComplementoInvalido("a divisão do item é por tamanho, cor ou modelo")
    partes = []
    for parte in v["partes"]:
        nome, escrita = (" ".join(str(parte.get(k) or "").split())[:40] for k in ("nome", "quantidade"))
        conta = soma_das_partes([{"quantidade": escrita}])
        if conta is None or conta:          # o tamanho em branco ou com zero não conta, como na conferência
            partes.append({"nome": nome, "quantidade": escrita if conta is None else f"{conta.normalize():f}"})
    return {"nome": v["nome"], "partes": partes}


def ainda_muda(etapa: str | None) -> bool:
    """Os dados do pedido mudam até o estudo técnico. Da pesquisa de preços em diante, os documentos já saíram com eles."""
    na_tela = etapas_da_compra.DO_BANCO.get(etapa or "", etapa)
    return etapas_da_compra.ORDEM.get(na_tela or "", 0) < etapas_da_compra.ORDEM["pesquisa-de-precos"]


def frase_conferida(m: dict[str, Any], itens: list[dict[str, Any]], quem: str) -> dict[str, Any]:
    """O clique vira a frase, e a que a pessoa mudou vale como ela deixou. O clique trocado sem JavaScript chega com a frase do clique anterior, e vale a do novo."""
    escrito, outro = (texto_sem_cpf(" ".join(str(m.get(c) or "").split())) for c in ("motivo", "outro"))
    aconteceu = str(m.get("aconteceu") or "")
    if aconteceu and aconteceu not in ACONTECEU:
        raise ComplementoInvalido("escolha o que aconteceu para a secretaria precisar desta compra")
    if len(outro) > LETRAS_DO_OUTRO or len(escrito) > LETRAS_DO_MOTIVO:
        raise ComplementoInvalido(f"escreva o motivo em até {LETRAS_DO_OUTRO if len(outro) > LETRAS_DO_OUTRO else '1.000'} letras")
    texto = motivo_da_pessoa({"motivo": escrito, "outro": outro}, quem, itens)
    if texto and aconteceu not in ("", "outro") and not diz_algo(texto):
        raise ComplementoInvalido("escreva o motivo numa frase, ou apague o que escreveu para usar a frase pronta")
    return _dito_do_motivo(quem, itens, aconteceu, outro, texto)


def _dia_conferido(dia: str, hoje: date) -> str:
    try:
        cedo = date.fromisoformat(dia) < hoje
    except ValueError:
        raise ComplementoInvalido("escreva o dia em que a contratação precisa estar pronta") from None
    if cedo:
        raise ComplementoInvalido("o dia em que a contratação precisa estar pronta já passou. Escolha outro")
    return dia


def _motivo_conferido(m: dict[str, Any], outros: list[dict[str, Any]], hoje: date, itens: list[dict[str, Any]], quem: str) -> dict[str, Any]:
    dito, dia, vinculo = frase_conferida(m, itens, quem), _dia_conferido(str(m.get("data") or "")[:10], hoje), str(m.get("vinculo") or "").strip()
    if PARA_O_GOVPLAN and m.get("prioridade") not in PRIORIDADES:
        raise ComplementoInvalido("a prioridade é baixa, média ou alta")
    if PARA_O_GOVPLAN and vinculo and vinculo not in {o["referencia"] for o in outros}:
        raise ComplementoInvalido("o outro pedido não é desta secretaria")
    return {**dito, "data": dia,
            **({"prioridade": m["prioridade"], "vinculo": vinculo} if PARA_O_GOVPLAN else {})}


def _do_govplan(gravado: dict[str, Any] | None) -> dict[str, Any]:
    """A prioridade e a ligação que o pedido já tinha seguem gravadas quando a pessoa confirma de novo, mesmo fora da página."""
    return {c: gravado["valor"][c] for c in ("prioridade", "vinculo") if gravado and c in gravado["valor"]}


def _plano_conferido(plano: dict[str, Any], linhas: list[dict[str, Any]] | None = None, ano: int = 0) -> dict[str, Any]:
    """O sim ou o não da pessoa. O sim leva o item da demanda que ela digitou, ou o lugar possível que ela escolheu ("item": "2027/106"), sempre entre as `linhas` da secretaria. O número que não está entre elas
    não vai a papel nenhum, e fica só o sim. A página aberta antes de 31/12/2026 ainda manda o número da linha, e quem escolheu uma linha disse que a compra está no plano."""
    if plano.get("fora_do_plano"):
        return {"fora_do_plano": True}
    linhas = linhas or []
    achada = _a_demanda(" ".join(str(plano.get("demanda") or "").split())[:40], linhas, ano)
    certa = achada["linhas"] if achada["situacao"] == "achada" else []
    if item := str(plano.get("item") or ""):
        escolhida = [l for l in linhas if demanda_no_plano.qual(l) == item]
        if not escolhida:
            raise DeOutraSecretaria("o item escolhido não está no plano anual da sua secretaria. Responda de novo")
        if certa and item not in map(demanda_no_plano.qual, certa):
            raise ComplementoInvalido(f"a demanda {achada['demanda']} é de outro item do plano. Confira o número da demanda ou apague-o")
        do_item = achada["demanda"] if item in map(demanda_no_plano.qual, achada["linhas"]) else None
        return demanda_no_plano.valor_de(achada["linhas"] if do_item else escolhida[:1], do_item)
    if plano.get("no_plano") or str(plano.get("numero") or "").strip():
        return demanda_no_plano.valor_de(certa, achada["demanda"])
    raise ComplementoInvalido("diga se a compra está no plano anual de contratações")


def _dotacao_conferida(con: db.Conexao, usuario_id: int, processo_id: int, dotacao: Mapping[str, Any], secretaria: str) -> dict[str, Any]:
    """O valor que o campo guarda: uma ou mais verbas, na ordem da pessoa, cada uma uma vez. Vale a que a página mostrou ou a que está na lei do orçamento. A lei não traz o crédito aberto depois
    dela, e por isso o código inteiro que a pessoa procurou e que não está na lista também vale, se for da secretaria dela. A fonte é a da lei ou a que ela escolheu na lista oficial
    (contato/fonte_do_dinheiro.py), e nunca o número escrito ao lado do código. Sem fonte escolhida, a verba é gravada sem ela."""
    if dotacao.get("registro_de_precos"):
        return {"registro_de_precos": True}
    pedidas = dotacao["codigos"] if isinstance(dotacao.get("codigos"), list) else [dotacao.get("codigo") or ""]
    pedidas = [c for c in dict.fromkeys(str(c).strip() for c in pedidas) if c]
    if not pedidas:
        raise ComplementoInvalido("escolha a verba da compra")
    if len(pedidas) > MAXIMO_DE_VERBAS:
        raise ComplementoInvalido(f"a compra vai até {MAXIMO_DE_VERBAS} verbas")
    lei = _codigos_da_lei(con, secretaria)
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:           # a resposta do modelo pode ter chegado ao banco sem chegar à tela, e a pessoa confirma o que ela viu
        da_tela = {verba_da_compra.escrito(d): {k: x for k, x in d.items() if k != "outras"} for g in _gravadas(v, processo_id, todas=True) if g["assunto"] == "dotacao"
                   for d in (*g["opcoes"], *(g["valor"].get("outras") or ()), g["valor"])}
    saem = {}
    for pedida in pedidas:
        escrita, escolhida = fonte_do_dinheiro.separar(pedida)
        if escolhida and not fonte_do_dinheiro.oficial(escolhida):
            raise ComplementoInvalido(fonte_do_dinheiro.FORA_DA_LISTA)
        codigo = escrita if escrita in lei else verba_da_compra.escrito({"codigo": _codigo_conferido(escrita, secretaria)})
        lido = codigo_da_dotacao.ler(codigo)
        if lido is None or not lido.natureza or not lido.unidade:
            raise ComplementoInvalido(f"o código da verba está pela metade. {codigo_da_dotacao.ESCREVA}")
        if escolhida is not None or codigo not in lei and not (lido.fonte and codigo in da_tela):          # a que já estava gravada com a fonte fica como está
            sem, fonte, _ = verba_da_compra.com_a_fonte(codigo, lei, escolhida)
            codigo = verba_da_compra.inteiro(sem, fonte)
            da_linha = next((v for c, v in lei.items() if c.startswith(f"{sem}.")), None)          # o dinheiro de outra fonte é da mesma ação, e leva os nomes dela
            da_tela.setdefault(codigo, {**da_linha, "codigo": codigo, "fonte": fonte} if da_linha else {})
        saem[codigo] = next((v for v in (da_tela.get(codigo), lei.get(codigo)) if v and v.get("nome_da_acao")), {"codigo": codigo})
    return verba_da_compra.valor_de(saem.values())


def _codigo_conferido(codigo: str, secretaria: str) -> str:
    """O código começa pela unidade do orçamento, e a unidade diz a secretaria. A dotação de outra não é gravada, venha da lista, da busca ou mandada por fora da página.
    Quem não tem unidade na lista, como a Chefia de Gabinete, gasta pela unidade de outro órgão, e o sistema não sabe qual: vale o código que a pessoa escrever, e a CCOAF confirma."""
    if not codigo:
        raise ComplementoInvalido("escreva o código da dotação")
    codigo = " ".join(re.sub(r"\s*[\t\n]\s*", " | ", codigo.strip()).split())          # a coluna da planilha continua separando os pedaços
    escritos = list(codigo_da_dotacao.achar(codigo))
    if escritos and not escritos[0].outro and not re.search(r"\d", codigo[:escritos[0].inicio]):          # qualquer escrita vira a forma única, e o que vem depois dela fica
        codigo = escritos[0].escrito + codigo[escritos[0].fim:]
    dona, sem_unidade = orcamento_da_prefeitura.secretaria_da_unidade(codigo), not orcamento_da_prefeitura.tem_unidade(secretaria)
    if not re.match(r"\d{4}\.\d", codigo) if sem_unidade else dona is None:
        raise ComplementoInvalido("o código da dotação começa pelo número da unidade no orçamento, como 1131.10.301. Confira o código")
    if dona != secretaria and not sem_unidade:
        raise ComplementoInvalido("esta dotação é de outra secretaria. Escolha uma da sua")
    if len(escritos) != 1 or codigo_da_dotacao.ler(codigo).inicio:          # o código que o sistema não lê ficaria velho nos documentos quando alguém o trocasse
        raise ComplementoInvalido("escreva um código de cada vez" if len(escritos) > 1
                                  else f"o sistema não reconheceu o código da dotação. {codigo_da_dotacao.ESCREVA}")
    if codigo_da_dotacao.tem_sobra(codigo):          # o número que ficasse de fora sairia velho num papel e novo no outro
        raise ComplementoInvalido(f"há número que o sistema não reconheceu no código da dotação. {codigo_da_dotacao.ESCREVA}")
    return codigo


def _gravar_o_conferido(a: db.Conexao, usuario_id: int, processo_id: int, novos: list[tuple[str, int | None, dict[str, Any]]]) -> None:
    """O que a pessoa deixou como o sistema sugeriu, agora ou antes, fica com a origem da sugestão. O que ela mudou diz que foi ela."""
    historia = _gravadas(a, processo_id, todas=True)
    for assunto, item_id, valor in novos:
        dela, escrito = [g for g in historia if (g["assunto"], g["item_id"]) == (assunto, item_id)], json.loads(json.dumps(valor, default=float))
        igual = next((g for g in dela if g["valor"] == escrito), None)
        if igual is None or igual is not dela[0] or not igual["confirmado"]:
            _gravar(a, usuario_id, processo_id, assunto, item_id, valor, dela[0]["opcoes"] if dela else [], igual["origem"] if igual else "Escrito por quem fez o pedido.",
                    pelo_modelo=bool(dela and dela[0]["pelo_modelo"]), confirmado=True)


def _se_outra_confirmou(gravadas: list[dict[str, Any]], usuario_id: int, visto: int | None) -> None:
    """`visto` é a última linha gravada que a página mostrou. Quem abriu a página antes de a colega confirmar é avisada uma vez, e a página que volta já conta com a confirmação dela."""
    if visto is not None and any(g["confirmado"] and g["usuario_id"] != usuario_id and g["id"] > visto for g in gravadas):
        raise ComplementoInvalido("outra pessoa confirmou este pedido depois que você abriu a página. O que você escreveu está abaixo, e confirmar de novo troca o que ela gravou")


def _vazios(p: dict[str, Any], motivo: dict[str, Any], entrega: dict[str, Any], plano: dict[str, Any], dotacao: dict[str, Any]) -> list[str]:
    """Os campos obrigatórios que o envio trouxe em branco. O que veio escrito errado não entra aqui: a conferência de cada um recusa e diz por quê."""
    m = {k: " ".join(str(motivo.get(k) or "").split()) for k in ("motivo", "aconteceu", "outro", "data")}
    sem_motivo = falta_do_motivo(p["nome"], p["itens"], m["aconteceu"], m["outro"], motivo_da_pessoa(m, p["nome"], p["itens"]))
    cheio = {"motivo": not sem_motivo, "data": m["data"], "endereco": str(entrega.get("endereco") or "").strip(), "entrega": str(entrega.get("partes") or "").strip() and str(entrega.get("prazo_dias") or "").strip(),
             "plano": any(plano.get(k) for k in ("fora_do_plano", "no_plano", "item", "numero", "depois")), "verba": dotacao.get("registro_de_precos") or dotacao.get("codigo") or any(str(c).strip() for c in dotacao.get("codigos") or [])}
    return [c for c, sim in cheio.items() if not sim]


def _pela_metade(assunto: str, motivo: dict[str, Any], entrega: dict[str, Any], p: dict[str, Any], hoje: date, antes: dict[str, Any]) -> dict[str, Any]:
    """O assunto que ela deixou incompleto, com o que já tinha escrito nele. Cada campo passa pela conferência dele, e o que não vale conta como vazio, sem prender o resto."""
    if assunto == "motivo":
        return {**_do_govplan({"valor": antes}), **(_se_vale(frase_conferida, motivo, p["itens"], p["nome"]) or _dito_do_motivo(p["nome"], p["itens"])),
                "data": _se_vale(_dia_conferido, str(motivo.get("data") or "")[:10], hoje) or ""}
    if assunto == "entrega":
        partes, cada = _se_vale(_inteiro_de, entrega.get("partes"), "", MAXIMO_DE_PARTES_DA_ENTREGA), _se_vale(_inteiro_de, entrega.get("cada_dias"), "", 365)
        if partes and partes > 1 and not cada:          # várias entregas sem o intervalo não dizem quando cada uma chega
            partes = None
        return {"endereco": _se_vale(endereco_conferido, entrega.get("endereco")) or "", "partes": partes, "cada_dias": cada if partes and partes > 1 else None,
                "prazo_dias": _se_vale(_inteiro_de, entrega.get("prazo_dias"), "", 365), "prazo_uteis": bool(entrega.get("prazo_uteis")), **_e_servico(p["itens"])}
    return {}


def _se_vale(confere: Any, *dados: Any) -> Any:
    try:
        return confere(*dados)
    except DeOutraSecretaria:
        raise
    except ComplementoInvalido:
        return None


def _o_que_nao_valeu(assunto: str, ficou: dict[str, Any], motivo: dict[str, Any], entrega: dict[str, Any], plano: dict[str, Any]) -> dict[str, str]:
    """O que ela escreveu e a conferência não aceitou, com os nomes dos campos da página. Fica no rascunho dela, e volta ao campo para ela acertar."""
    if assunto == "motivo":
        frase = {k: motivo.get(k) for k in ("motivo", "aconteceu", "outro") if motivo.get(k)} if ficou.get("falta_o_porque") else {}
        return {k: str(v) for k, v in {**frase, **({"data": motivo["data"]} if motivo.get("data") and not ficou["data"] else {})}.items()}
    if assunto == "entrega":
        return {k: str(entrega[k]) for k in ("endereco", "partes", "cada_dias", "prazo_dias") if entrega.get(k) and not ficou[k] and (k != "cada_dias" or not ficou["partes"])}
    if assunto == "plano":          # o número da demanda sem o sim nem o não também volta com ela
        dito = "fora" if plano.get("fora_do_plano") else str(plano.get("item") or "") or ("sim" if plano.get("no_plano") else "")
        return {k: v for k, v in (("plano", dito), ("demanda", str(plano.get("demanda") or "")[:40])) if v}
    return {}


def confirmar(con: db.Conexao, usuario_id: int, processo_id: int, *, motivo: dict[str, Any], entrega: dict[str, Any], variacoes: list[dict[str, Any]], plano: dict[str, Any], dotacao: dict[str, Any],
              precos: dict[str, str] | None = None, visto: int | None = None, seguir: bool | None = None, quem_pede: dict[str, str] | None = None) -> dict[str, Any]:
    """Grava o que a pessoa conferiu, tudo de uma vez. `precos` são as respostas das medidas, pela chave, e só a que ela mudou é gravada: sem mudança, vale a sugestão. `dotacao` traz {"codigos": [...]} ou {"registro_de_precos": True}.
    Com campo obrigatório vazio nada é gravado, e volta {"faltam": [...]}, até a pessoa dizer que segue sem preencher (`seguir`). Aí o que ela preencheu fica confirmado, e o assunto incompleto fica como ela o deixou.
    Quem diz que segue não é recusada por um campo: o que não passa na conferência conta como vazio, e o que ela escreveu volta ao campo pelo rascunho (02/01/2027). Sem `seguir`, a conferência recusa e diz por quê."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    if not ainda_muda(p["etapa"]):
        raise ComplementoInvalido(NAO_MUDA_MAIS)
    _se_outra_confirmou(p["gravadas"], usuario_id, visto)
    responde = None if quem_pede is None else responsavel_do_pedido.conferir(con, usuario_id, p["secretaria_id"], p["aberto_por"], p["responsavel"], quem_pede)
    faltam, sem_responsavel = _vazios(p, motivo, entrega, plano, dotacao), responde["falta"] if responde else falta_no_pedido.falta_no_responsavel(p["responsavel"])
    faltam = [c for c in falta_no_pedido.NOMES if c in faltam or c == "tamanhos" and any(v.get("confirmado") is False for v in variacoes)]
    if seguir is False and (faltam or sem_responsavel):
        return {"feito": False, "faltam": [*(["responsavel"] if sem_responsavel else []), *faltam]}
    incompletos = [a for a, campos in falta_no_pedido.DO_ASSUNTO.items() if any(c in faltam for c in campos)]
    itens, antes = {i["id"]: i for i in p["itens"]}, {(g["assunto"], g["item_id"]): g for g in p["gravadas"]}
    novos: list[tuple[str, int | None, dict[str, Any]]] = []
    por_confirmar: list[tuple[str, int | None, dict[str, Any]]] = []
    volta: dict[str, str] = {}

    def confere(assunto: str, conta: Any) -> None:
        if assunto in incompletos:
            return
        try:
            novos.append((assunto, None, conta()))
        except ComplementoInvalido as erro:
            if not seguir or isinstance(erro, DeOutraSecretaria):
                raise
            incompletos.append(assunto)
    confere("motivo", lambda: {**_do_govplan(antes.get(("motivo", None))), **_motivo_conferido(motivo, p["outros_pedidos"], hoje, p["itens"], p["nome"])})
    confere("entrega", lambda: {**_entrega_conferida(entrega), **_e_servico(p["itens"])})
    for v in variacoes:
        if v.get("item_id") not in itens:
            raise ComplementoInvalido("o item não é deste pedido")
        conferida = _se_vale(_variacao_conferida, itens[v["item_id"]], v) if seguir else None
        if v.get("confirmado") is False or seguir and conferida is None:          # a página aberta antes de 02/01/2027 não pergunta, e o envio dela confirma como antes
            por_confirmar.append(("variacao", v["item_id"], _variacao_como_veio(v)))
        else:
            novos.append(("variacao", v["item_id"], conferida or _variacao_conferida(itens[v["item_id"]], v)))
    if not plano.get("depois"):                          # a página aberta antes de 31/12/2026, que ainda esperava a linha do plano
        confere("plano", lambda: _plano_conferido(plano, linhas_do_plano(con, p["secretaria"]), ano_da_compra(hoje)))
    if "dotacao" not in incompletos:          # a página só oferece a verba da lei da secretaria, e a que veio de fora dela é sempre recusada
        novos.append(("dotacao", None, _dotacao_conferida(con, usuario_id, processo_id, dotacao, p["secretaria"])))
    if precos and (pesquisa := antes.get(("objeto", None))):
        novos.append(("objeto", None, _pesquisa_respondida(pesquisa["valor"], precos)))        # quem seguiu com as perguntas na tela já as viu, e a página da compra não pergunta de novo
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        _se_outra_confirmou(_gravadas(a, processo_id), usuario_id, visto)          # de novo com a trava: a colega pode ter confirmado neste instante
        _gravar_o_conferido(a, usuario_id, processo_id, novos)
        if responde:
            responsavel_do_pedido.gravar(a, usuario_id, processo_id, responde)
        for assunto, item_id, valor in por_confirmar:          # ela seguiu sem confirmar: fica o que ela escreveu, e a sugestão em que ela não mexeu continua do sistema
            dela = antes.get((assunto, item_id))
            igual = dela is not None and {k: x for k, x in dela["valor"].items() if k != falta_no_pedido.SEGUIU} == json.loads(json.dumps(valor, default=float))
            if not igual or dela["confirmado"] or not dela["valor"].get(falta_no_pedido.SEGUIU):
                _gravar(a, usuario_id, processo_id, assunto, item_id, {**valor, falta_no_pedido.SEGUIU: True}, dela["opcoes"] if dela else [], dela["origem"] if igual else troca_do_item.DA_PESSOA)
        for assunto in incompletos:
            dela = antes.get((assunto, None))
            ficou = _pela_metade(assunto, motivo, entrega, p, hoje, dela["valor"] if dela else {})
            volta.update(_o_que_nao_valeu(assunto, ficou, motivo, entrega, plano))
            da_verba = assunto == "dotacao"          # a origem da sugestão que saiu do campo sai com ela
            _gravar(a, usuario_id, processo_id, assunto, None, {**ficou, falta_no_pedido.SEGUIU: True}, (_com_a_que_saiu(dela) if da_verba else dela["opcoes"]) if dela else [],
                    dela["origem"] if dela and not da_verba else troca_do_item.DA_PESSOA, pelo_modelo=bool(dela and dela["pelo_modelo"]))
        if _ha_rascunho(a):
            _guardar_rascunho(a, usuario_id, processo_id, {k: texto_sem_cpf(v)[:2000] for k, v in volta.items()}, int(time.time() * 1000))     # o rascunho some na mesma transação, e o que ainda estiver a caminho chega tarde
        return {"feito": True, "pedido": no_formato(_gravadas(a, processo_id), p["itens"])}


def preparar(con: db.Conexao, *, limite: int) -> dict[str, Any]:
    """Põe no banco o orçamento e lê o que falta das compras antigas. Toda publicação chama, enquanto "faltam" for maior que zero (scripts/aws/carrega_o_orcamento.py)."""
    from contato import passado_das_compras
    return {**orcamento_da_prefeitura.carregar(con), **passado_das_compras.atualizar(con, limite)}


# ---------------------------------------------------------------------------------------------------------
# O que os documentos leem (compra.ler, na chave "pedido").

def _numero_br(texto: Any) -> str:
    return str(texto).replace(".", ",")


def falta_no_motivo(valor: dict[str, Any]) -> str:
    falta = valor.get("falta_o_porque")          # antes de 01/01/2027 ficava gravado só que faltava
    return f" [FALTA: {O_PORQUE if falta is True else falta}]" if falta else ""


def prazo_do_motivo(valor: dict[str, Any]) -> str:
    if not valor.get("data"):
        return "[FALTA: o dia em que a contratação precisa estar pronta]"
    return f"A contratação precisa estar pronta até {date.fromisoformat(valor['data']).strftime('%d/%m/%Y')}." + (f" A prioridade é {valor.get('prioridade') or PRIORIDADES[1]}." if PARA_O_GOVPLAN else "")


def vinculo_do_motivo(valor: dict[str, Any]) -> str:
    if not PARA_O_GOVPLAN:
        return ""
    return f"Esta compra depende do pedido {valor['vinculo']}." if valor.get("vinculo") else "Esta compra não depende de outro pedido."


def texto_da_pessoa(p: dict[str, Any] | None) -> str:
    """O nome, o cargo, a matrícula e a portaria, como saem no papel. O que falta no cadastro aparece como falta. A portaria só entra quando a pessoa tem uma.
    A conta apagada não volta à tela Usuários, e a falta dela não manda ninguém para lá. Quem não tem cadastro se completa na página do pedido."""
    p = p or {}
    if not p.get("nome"):
        return "[FALTA: o responsável pelo pedido]"
    falta = [nome for campo, nome in (("cargo", "o cargo"), ("matricula", "a matrícula")) if not p.get(campo)]
    partes = [p["nome"], p.get("cargo"), f"matrícula {p['matricula']}" if p.get("matricula") else "", p.get("portaria")]
    return ", ".join(x for x in partes if x) + (f" [FALTA: {' e '.join(falta)}{'' if p.get('apagada') else ' de quem pede' if p.get('cadastrada') is False else ', na tela Usuários'}]" if falta else "")


def texto_do_assunto(assunto: str, valor: dict[str, Any], item: dict[str, Any] | None = None, confirmado: bool = True) -> str:
    """A frase pronta para o documento."""
    if assunto == "motivo":
        return " ".join((valor["motivo"] + falta_no_motivo(valor), prazo_do_motivo(valor), vinculo_do_motivo(valor))).strip()
    if assunto == "entrega" and not (valor.get("partes") and valor.get("prazo_dias")):
        return f"O endereço é {valor.get('endereco') or '[FALTA: o endereço]'}. [FALTA: o número de entregas e o prazo]"
    if assunto == "entrega" and valor.get("servico"):
        etapas = f"em {valor['partes']} etapas, uma a cada {valor['cada_dias']} dias, e cada etapa começa" if valor["partes"] > 1 else "de uma vez só, e começa"
        return (f"O serviço será feito neste endereço: {valor['endereco'] or '[FALTA: o endereço do serviço]'}, {etapas} em até "
                f"{valor['prazo_dias']} dia{'s' if valor['prazo_dias'] > 1 else ''} {'úteis' if valor['prazo_uteis'] else 'corridos'} depois da ordem de serviço.")
    if assunto == "entrega":
        partes = f"em {valor['partes']} partes, uma a cada {valor['cada_dias']} dias, e cada parte chega" if valor["partes"] > 1 else "de uma vez só, e chega"
        dias = f"{valor['prazo_dias']} dia{'s' if valor['prazo_dias'] > 1 else ''} {'úteis' if valor['prazo_uteis'] else 'corridos'}"
        return f"A entrega será neste endereço: {valor['endereco'] or '[FALTA: o endereço da entrega]'}, {partes} em até {dias} depois da ordem de fornecimento."
    if assunto == "variacao":
        partes = [f"{_numero_br(x['quantidade'])} de {valor['nome']} {x['nome']}" for x in valor["partes"]]
        return f"{(item or {}).get('texto', 'O item')}: {', '.join(partes[:-1])}{' e ' if len(partes) > 1 else ''}{partes[-1]}." if partes else (
            "" if confirmado else f"{(item or {}).get('texto', 'O item')}: a quantidade por {valor['nome']} ainda não foi escrita.")
    if assunto == "plano":
        return SEM_RESPOSTA_DO_PLANO if not confirmado else FORA_DO_PLANO if valor.get("fora_do_plano") else demanda_no_plano.frase(valor)
    return verba_da_compra.frase(valor, confirmado)


def _dividido_por_engano(g: dict[str, Any], item: dict[str, Any] | None) -> bool:
    """A divisão que ninguém confirmou, num item que não varia. Até 01/01/2027 a bolinha de tênis de mesa saía dividida em números de calçado, e a sugestão ficou gravada."""
    return bool(item) and g["assunto"] == "variacao" and not g["confirmado"] and not tamanhos_de_compras.varia(f"{item['texto']} {item.get('descricao') or ''}")


def _pela_regra_dos_textos(g: dict[str, Any]) -> dict[str, Any]:
    """Os textos que a pessoa escreve passam pela mesma regra do resto do sistema (contato/porta_do_cpf.py)."""
    return {**g, "valor": {c: texto_sem_cpf(v) if c in ("endereco", "motivo", "outro") and isinstance(v, str) else v for c, v in g["valor"].items()}}


def _com_o_dia_util(g: dict[str, Any]) -> dict[str, Any]:
    """A data que o sistema sugeriu e ninguém confirmou, gravada antes de 01/01/2027, pode cair no fim de semana. Ela passa para o primeiro dia útil. A que a pessoa escreveu não muda."""
    dia = avisos_da_compra.dia(g["valor"].get("data")) if g["assunto"] == "motivo" and not g["confirmado"] and not g["valor"].get(falta_no_pedido.SEGUIU) else None
    if dia is None:
        return g
    hoje = date.fromisoformat(db.agora_iso()[:10])
    return {**g, "valor": {**g["valor"], "data": (dia_da_compra(hoje) if dia < hoje else avisos_da_compra.dia_util(dia)).isoformat()}}


def no_formato(gravadas: list[dict[str, Any]], itens: list[dict[str, Any]]) -> dict[str, Any]:
    por_id = {i["id"]: i for i in itens}
    gravadas = [_com_o_dia_util(_pela_regra_dos_textos(g)) for g in gravadas]
    gravadas = [g for g in gravadas if g["assunto"] != "objeto" and not (g["assunto"] == "variacao" and por_id and g["item_id"] not in por_id) and not _dividido_por_engano(g, por_id.get(g["item_id"]))]        # a pesquisa das medidas sai em compra["objeto"]
    saida: dict[str, Any] = {"motivo": None, "entrega": None, "variacoes": [], "linha_do_plano": None, "dotacao": None}
    for g in gravadas:
        um = {**g["valor"], "texto": texto_do_assunto(g["assunto"], g["valor"], por_id.get(g["item_id"]), g["confirmado"]), "origem": g["origem"], "confirmado": g["confirmado"], "por": g["usuario_id"],
              "em": g["gravado_em"]}
        if g["assunto"] == "dotacao":
            um["verbas"] = verba_da_compra.lista(g["valor"])
        if g["assunto"] == "variacao":
            if not fecha_com_o_pedido(por_id.get(g["item_id"]), g["valor"]):          # a soma velha não sai em documento nenhum, e a página continua mostrando o que está escrito
                um.update(nao_fecha=True, confirmado=False, texto=texto_do_assunto("variacao", {**g["valor"], "partes": []}, por_id.get(g["item_id"]), False))
            saida["variacoes"].append({"item_id": g["item_id"], **um})
        else:
            saida[NO_CONTRATO[g["assunto"]]] = um
    if (saida["motivo"] or saida["entrega"]) and not (saida["linha_do_plano"] or {}).get("confirmado"):          # a pergunta que só a pessoa responde
        saida["linha_do_plano"] = {"texto": SEM_RESPOSTA_DO_PLANO, "origem": "", "confirmado": False, "por": None, "em": None}
    return saida


def do_banco(v: db.Conexao, processo_id: int, itens: list[dict[str, Any]]) -> dict[str, Any]:
    return no_formato(_gravadas(v, processo_id), itens)


INFORMADOS = {"tamanho": "Tamanhos informados", "cor": "Cores informadas", "modelo": "Modelos informados"}


def tamanhos_no_papel(v: dict[str, Any]) -> str:
    """A divisão do item, como sai no papel. A que a pessoa escreveu e não confirmou diz de quem veio, sem marca de falta (02/01/2027). A sugestão do sistema em que ninguém mexeu não sai, porque ninguém a informou."""
    if v["confirmado"]:
        return v["texto"]
    return f"{INFORMADOS[v['nome']]} pela secretaria. {v['texto']}" if v.get("partes") and not v.get("nao_fecha") and v["origem"] in (troca_do_item.DA_PESSOA, troca_do_item.DE_ANTES) else ""


def para_o_documento(pedido: dict[str, Any]) -> list[dict[str, str]]:
    """As frases que entram no documento. A que a pessoa ainda não confirmou leva o aviso que a tela pinta."""
    saida = []
    for assunto, uns in (("motivo", [pedido.get("motivo")]), ("entrega", [pedido["entrega"]]), ("variacao", pedido["variacoes"]), ("plano", [pedido["linha_do_plano"]]), ("dotacao", [pedido["dotacao"]])):
        for um in uns:
            if assunto == "variacao":
                saida += [{"assunto": assunto, "texto": dito}] if (dito := tamanhos_no_papel(um)) else []
            elif um and um["texto"]:
                saida.append({"assunto": assunto, "texto": um["texto"] + ("" if um["confirmado"] else f" [FALTA: {CONFIRMAR[assunto]}]")})
    return saida
