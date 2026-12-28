"""O que completa o pedido para os documentos saírem prontos: a entrega, os tamanhos, a linha do plano anual e a dotação (27/12/2026).

Entrada: o pedido já aberto (a secretaria e os itens), as compras antigas de Contagem (passado_da_compra), o plano anual de contratações e a lei do orçamento.
Processamento: cada assunto já nasce com a melhor sugestão e com a frase que diz de onde ela saiu. Os tamanhos saem de compras reais (contato/tamanhos_de_compras.py). A entrega e a dotação saem das compras antigas da mesma secretaria, e pesa
mais a que compra coisa parecida e a mais nova. A linha do plano sai primeiro da classe do item no Catálogo Federal, e depois o modelo lê os assuntos do plano e a corrige, porque
em 6 de 15 compras medidas a linha era de outra secretaria. O modelo também escolhe entre as dotações. Ele responde só com número de linha e código que estão na lista.
Saída: uma linha por assunto em complemento_do_pedido (migração 0064), com o que foi sugerido e o que a pessoa confirmou. compra.ler a devolve em "pedido" (`do_banco`).

As operações pedido.complemento, pedido.o_modelo_disse e pedido.confirmar ficam na função do banco (contato/lambdas/compras_banco.py). Quem chama o modelo é a tela.
A pesquisa do objeto (contato/pesquisa_do_objeto.py) roda na função do redator quando o pedido abre: ela lê `do_mesmo_objeto` e `descricoes_pagas`, e grava com `guardar_objeto`.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from contato import acesso_do_piloto, db, etapas_da_compra, medidas_do_preco, orcamento_da_prefeitura, plano_pdf, secretaria_do_plano, tamanhos_de_compras
from contato.passado_das_compras import chave_da_via, mapa_dos_acentos
from contato.porta_do_cpf import resposta_sem_cpf
from contato.processo_da_compra import FORA_DO_ALCANCE, ProcessoInvalido

QUANTAS_OPCOES = 3
QUE_CITAM_O_PLANO = Path(__file__).parent / "dados" / "compras_que_citam_o_plano.json"
OUTROS_ASSUNTOS, ITENS_LIDOS, LETRAS_DO_NOME = 16, 8, 120      # medido em 35 compras: com 300 letras, 12 assuntos ou nome de assunto com 40 letras, a certa em primeiro cai de 34 para 30
CADA_DIAS = {7: 52, 15: 24, 30: 12, 60: 6, 90: 4, 180: 2}      # em um ano, quantas entregas dá cada intervalo
OPCOES_DA_DOTACAO = 24                 # em 70 compras a certa está entre as 24 em 57, e entre as 14 em 51
RESTO = re.compile(r"^(todos os )?outros$|^todos os outros|n\.? ?c\.? ?p\.?$|^itens diversos$", re.IGNORECASE)      # a classe do que não coube em nenhuma outra não diz que compra a mesma coisa
MAXIMO_DE_PARTES_DA_ENTREGA, MAXIMO_DE_TAMANHOS = 60, 14
TEXTOS_DA_PESQUISA, TAMANHO_DA_PESQUISA = 12, 200_000      # da pesquisa do objeto: textos por procura e letras do que se guarda
EXEMPLOS_DO_PLANO, LETRAS_DO_EXEMPLO, LETRAS_DO_ASSUNTO, LETRAS_DO_PEDIDO, COMPRAS_DA_DOTACAO = 5, 90, 60, 500, 20      # o que cabe na pergunta do plano para ela custar menos de 1 centavo de dólar
DE_MATERIAL = ("30", "32", "52")        # os elementos da natureza da despesa que compram coisa: consumo, distribuição gratuita e equipamento. Os outros pagam serviço ou obra
EXEMPLO_PARECIDO = 0.1                 # abaixo disso a compra antiga só tem palavra solta em comum com o pedido, e o exemplo atrapalha
NOMES_DA_VARIACAO = ("tamanho", "cor", "modelo")
SEM_PESO = frozenset(["para", "com", "dos", "das", "uma", "por", "que", "sem", "sob", "aos", "nas", "nos", "registro", "precos", "futura", "eventual", "contratacao", "empresa", "especializada", "aquisicao", "fornecimento", "prestacao", "servicos", "servico", "atender", "necessidades", "secretaria", "municipal", "contagem", "municipio", "prefeitura", "demanda", "conforme"])
FORA_DO_PLANO = ("Esta compra não está no plano anual de contratações, e por isso precisa antes da aprovação do secretário de Planejamento (Decreto Municipal 1.316/2024, "
                 "artigos 13 e 14).")
SEM_LINHA_SUGERIDA = ("O sistema não achou no plano anual de contratações uma linha desta secretaria que sirva para esta compra, e a secretaria ainda não confirmou. Fora do plano, a compra precisa "
                      "antes da aprovação do secretário de Planejamento (Decreto Municipal 1.316/2024, artigos 13 e 14).")
SEM_SECRETARIA = "sem secretaria no plano"
NO_REGISTRO_DE_PRECOS = "A dotação orçamentária será indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18)."
ESPERA_DA_PESQUISA = 120                # segundos. A pesquisa das medidas leva de 12 a 18 depois de o pedido abrir, e a que não veio até aqui não segura mais a página
ESPERA_DO_PLANO = 25                   # segundos. O modelo tem 20 para achar a linha do plano (TEMPO_DO_COMPLEMENTO_S, na tela), e a que não veio até aqui a pessoa escolhe
NAO_MUDA_MAIS = "a compra já está na pesquisa de preços ou depois dela, e estes dados não mudam mais"
PRIORIDADES = ("baixa", "média", "alta")      # o que o artigo 7 do Decreto Municipal 1.316/2024 aceita
DIAS_ATE_A_COMPRA = 90                  # a data sugerida quando o plano não ajuda. A tela diz que é sugestão
CONFIRMAR = {"motivo": "confirmar o motivo, a data e a prioridade", "entrega": "confirmar a entrega", "variacao": "confirmar os tamanhos", "plano": "confirmar a linha do plano anual", "dotacao": "confirmar a dotação"}
NO_CONTRATO = {"motivo": "motivo", "entrega": "entrega", "plano": "linha_do_plano", "dotacao": "dotacao"}


ITENS_DO_PEDIDO = "(SELECT jsonb_agg(jsonb_build_object('texto', i.texto) ORDER BY i.id) FROM item_do_pedido i WHERE i.processo_id = p.id)"


class ComplementoInvalido(ProcessoInvalido):
    """O que a pessoa enviou não cabe: a soma dos tamanhos não fecha, o endereço está vazio, a linha não é do plano."""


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


def _nome_igual(texto: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", mapa_dos_acentos(texto or "").lower())


def _linha(l: dict[str, Any]) -> dict[str, Any]:
    return {k: l.get(k) for k in ("ano", "numero", "classe_codigo", "classe", "secretaria", "valor", "data")}


def sem_dona(linha: dict[str, Any]) -> bool:
    """O plano não diz de qual secretaria é a linha, e por isso ela aparece para todas (27/12/2026). A linha que traz um nome que o cadastro não reconhece tem dona, e continua escondida das outras:
    as 48 do plano de 2027 sem secretaria ligada estão em nome do Instituto de Previdência."""
    return not linha["secretaria_slug"] and not (linha["secretaria"] or "").strip()


def ano_da_compra(hoje: date) -> int:
    """O ano em que a contratação fica pronta, que é o do plano e o da lei do orçamento: o pedido de dezembro se assina no ano seguinte."""
    return (hoje + timedelta(days=DIAS_ATE_A_COMPRA)).year


def _classes_do_pedido(itens: list[dict[str, Any]]) -> set[str]:
    """A classe e o grupo de cada item no Catálogo Federal, que são os nomes que o plano usa."""
    return {_nome_igual(i.get(c)) for i in itens for c in ("classe_nome", "grupo_nome")} - {""}


def arrumar_plano(linhas: list[dict[str, Any]], servem: set[str], itens: list[dict[str, Any]], secretaria: str, ano: int) -> tuple[dict[str, Any], list[Any], str]:
    """(a sugerida, as outras, de onde ela saiu). A sugerida é sempre linha da secretaria que pede e do assunto da coisa pedida: o primeiro do modelo, quando ele diz em `servem` que o assunto compra a mesma coisa, ou a
    classe do item no Catálogo Federal. Sem ela, a sugestão é a compra fora do plano, e a linha da secretaria com outro assunto fica embaixo, para a pessoa olhar, junto da que o plano deixou sem secretaria. A linha de outra secretaria nunca aparece. Em 27/12/2026 o documento de um barco dizia que a
    compra estava na linha de um drone, e seis documentos citavam a linha de outra secretaria."""
    a_vista = [l for l in linhas if l["secretaria_slug"] == secretaria or sem_dona(l)]           # cada secretaria só vê e só grava a linha que é dela, ou a que não é de ninguém
    if not linhas:
        return {"fora_do_plano": True}, [], "Nenhuma linha do plano anual tem este assunto."
    classes, do_ano = _classes_do_pedido(itens), linhas[0]["ano"]
    serve = lambda l: l["classe"] in servem or _nome_igual(l["classe"]) in classes
    aviso = "" if do_ano == ano else f" O plano de {ano} ainda não está no sistema, e o que vale aqui é o de {do_ano}."
    primeira = lambda l: l is linhas[0] and l["classe"] in servem and not RESTO.search(l["classe"].strip()) or _nome_igual(l["classe"]) in classes
    if certa := next((l for l in a_vista if primeira(l) and not sem_dona(l)), None):
        return _linha(certa), [_linha(l) for l in a_vista if l is not certa][:QUANTAS_OPCOES - 1], f"Esta secretaria tem no plano de {do_ano} uma linha com o assunto do pedido." + aviso
    por_que = f"Esta secretaria não tem linha com este assunto no plano de {do_ano}." if any(serve(l) for l in linhas) else f"Nenhuma linha do plano de {do_ano} compra a mesma coisa que o pedido."
    return {"fora_do_plano": True}, [_linha(l) for l in a_vista[:QUANTAS_OPCOES]], por_que + (" As mais próximas estão abaixo." if a_vista else "") + aviso


def sugerir_plano(itens: list[dict[str, Any]], linhas: list[dict[str, Any]], secretaria: str, ano: int) -> tuple[dict[str, Any], list[Any], str]:
    """Pela classe do item no Catálogo Federal, que é a mesma do plano, e pelas palavras. A linha da secretaria que pede vem na frente. É a resposta na hora: o modelo a corrige."""
    classes = _classes_do_pedido(itens)
    notas = [(igual + (2 if _nome_igual(l["classe"]) in classes else 0) + (0.5 if l["secretaria_slug"] == secretaria else 0), igual, l)
             for l, igual in zip(linhas, semelhancas(texto_do_pedido(itens), [l["classe"] or "" for l in linhas]), strict=True)]
    melhores = [l for nota, igual, l in sorted(notas, key=lambda n: (-n[0], -(n[2]["valor"] or 0))) if igual > 0 or nota >= 2]
    return arrumar_plano(melhores, set(), itens, secretaria, ano)


def quantos(quantidade: Any, unidade: str | None) -> str:
    """40 unidades, 12 meses, 1 caixa."""
    n, unidade = Decimal(str(quantidade)), unidade or "unidade"
    if n != 1 and unidade.isalpha():
        unidade = {"mês": "meses", "par": "pares"}.get(unidade.lower()) or (unidade + "s" if unidade[-1].lower() in "aeiou" else unidade)
    return f"{_numero_br(format(n.normalize(), 'f'))} {unidade}"


def _itens_ditos(itens: list[dict[str, Any]]) -> str:
    ditos = [f"{i['texto']} ({quantos(i['quantidade'], i.get('unidade'))})" for i in itens[:4]] or ["o que o pedido vai dizer"]
    return ", ".join(ditos[:-1]) + (" e " if len(ditos) > 1 else "") + ditos[-1] + (f" e mais {len(itens) - 4} itens" if len(itens) > 4 else "")


def data_da_compra(linha: dict[str, Any], hoje: date) -> tuple[str, str]:
    """(o dia em que a contratação precisa estar pronta, de onde ele saiu). O plano anual diz um dia para cada linha."""
    depois, dita = (hoje + timedelta(days=DIAS_ATE_A_COMPRA)).isoformat(), str(linha.get("data") or "")[:10]
    if dita >= hoje.isoformat():
        return dita, f"A data é a que o plano anual traz na linha {linha['numero']}."
    return depois, ("A data que o plano traz já passou, e por isso a" if dita else "A") + f" data sugerida é daqui a {DIAS_ATE_A_COMPRA} dias."


def sugerir_motivo(itens: list[dict[str, Any]], linha: dict[str, Any], hoje: date) -> tuple[dict[str, Any], list[Any], str]:
    """O que o documento de formalização da demanda pede e o pedido ainda não disse: o motivo, a data, a prioridade e a ligação com outro pedido (Decreto 1.316/2024, artigo 7, I, V, VI e VII)."""
    dia, de_onde = data_da_compra(linha, hoje)
    return {"motivo": f"A secretaria precisa de {_itens_ditos(itens)} para manter os serviços que presta à população.", "data": dia, "prioridade": "média", "vinculo": ""}, [], de_onde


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


def sugerir_dotacao(pedido: str, antigas: list[dict[str, Any]], orcamento: list[dict[str, Any]], quantas: int = QUANTAS_OPCOES,
                    tipo: str | None = None, secretaria: str | None = None) -> tuple[list[dict[str, Any]], str]:
    """As dotações, da mais provável à menos: a das compras antigas parecidas da secretaria e, depois delas, as da lei do orçamento cuja ação fala do mesmo assunto.
    A natureza da despesa separa material de serviço: quando o pedido inteiro é de um `tipo`, a dotação do outro fica de fora, e só entra quando não há nenhuma do tipo do pedido.
    A compra antiga feita para várias secretarias traz a dotação de todas, e só entra a da `secretaria` que pede."""
    da_lei = {(d["unidade"][:3], d["acao"], d["natureza"][:6]): d for d in reversed(orcamento)}
    notas: dict[tuple[str, str, str], float] = defaultdict(float)
    de_onde: dict[tuple[str, str, str], str] = {}
    escrito: dict[tuple[str, str, str], str] = {}
    for a in antigas:
        for lugar, bruto in enumerate(a["dotacoes"][:12]):
            unidade, _, _, _, acao, natureza = bruto.split(".")
            if secretaria and orcamento_da_prefeitura.secretaria_da_unidade(unidade) != secretaria:
                continue
            chave = (unidade[:3], acao, natureza[:6])
            notas[chave] += a["peso"] / (1 + 0.25 * lugar)
            de_onde.setdefault(chave, a["chave"])
            escrito.setdefault(chave, bruto)
    for d, igual in zip(orcamento, semelhancas(pedido, [d["nome_da_acao"] for d in orcamento]), strict=True):
        if d["natureza"][:6] in orcamento_da_prefeitura.NATUREZAS:
            notas[(d["unidade"][:3], d["acao"], d["natureza"][:6])] += 0.03 * igual + 1e-15 * d["valor"]
    do_outro = lambda c: tipo is not None and (c[2][4:6] in DE_MATERIAL) != (tipo == "material")
    saida = []
    for chave in sorted([c for c in notas if not do_outro(c)] or notas, key=lambda c: -notas[c] * (1 if c in da_lei or not da_lei else 0.5))[:quantas]:
        d = da_lei.get(chave)
        saida.append({"codigo": orcamento_da_prefeitura.codigo(d) if d else escrito[chave], "acao": chave[1], "nome_da_acao": orcamento_da_prefeitura.nome_em_portugues(d["nome_da_acao"]) if d else "",
                      "natureza": orcamento_da_prefeitura.NATUREZAS.get(chave[2], chave[2]), "fonte": d["fonte"] if d else "", "unidade": d["nome_da_unidade"] if d else "",
                      "ano": d["ano"] if d else None, "compra": de_onde.get(chave)})
    return saida, origem_da_dotacao(saida[0]) if saida else ""


def origem_da_dotacao(d: dict[str, Any]) -> str:
    return f"A compra {_numero(d['compra'])}, da mesma secretaria, usou esta dotação." if d.get("compra") else "A ação da lei do orçamento fala do mesmo assunto do pedido."


# ---------------------------------------------------------------------------------------------------------
# As duas perguntas ao modelo. Ele devolve números que estão na lista, e o resto é descartado.

SISTEMA_DO_PLANO = """Você trabalha no setor de compras da Prefeitura de Contagem. Recebe um pedido de compra e os assuntos do plano anual de contratações, numerados. Diga em qual assunto do plano o \
pedido se encaixa.
Escolha o assunto que compra a mesma coisa que o pedido, mesmo escrito com outras palavras, pelo que a coisa é e não pelo lugar onde será usada.
O pedido diz em quais assuntos a secretaria que pede já tem linha. O certo costuma ser um deles, mas muitas compras usam a linha de outra secretaria.
Quando a prefeitura já pôs num assunto uma compra igual à do pedido, siga o que ela fez, mesmo que outro nome pareça melhor.
Responda só com duas linhas. Na primeira, os números de 3 assuntos diferentes, do mais provável ao menos provável. Na segunda, quais desses 3 compram mesmo a coisa pedida, ou nenhum: o assunto só \
parecido não serve, porque trator não é caminhão, e a pistola de pintura não é a tinta. Assim:
ASSUNTOS: 12, 140, 7
SERVEM: 12

OS ASSUNTOS DO PLANO
"""
SISTEMA_DA_DOTACAO = """Você trabalha no planejamento da Prefeitura de Contagem. Recebe um pedido de compra, as dotações possíveis da secretaria que pede, numeradas, e compras antigas dela com \
os números das dotações que usaram. Diga de quais dotações o dinheiro deve sair.
Olhe a ação (para que serve o gasto) e a natureza (material de consumo, equipamento permanente, serviço de empresa, obra). A compra antiga do mesmo assunto é a melhor pista.
A ação de outro público ou de outro serviço não serve. Quando nenhuma fala do que o pedido faz, fique com a ação das atividades administrativas da secretaria.
Responda só com uma linha, com os números de 3 dotações da lista, da mais provável à menos provável, assim: DOTACOES: 4, 1, 9"""


def assuntos_do_plano(linhas: list[dict[str, Any]]) -> list[str]:
    """Os assuntos do plano, um de cada, em ordem alfabética. O número do assunto é o lugar dele aqui, o mesmo na pergunta e na leitura da resposta."""
    return sorted({l["classe"] for l in linhas if l["classe"]})


def pergunta_do_plano(itens: list[dict[str, Any]], linhas: list[dict[str, Any]], secretaria: str, slug: str, citadas: list[dict[str, Any]], tipos: dict[str, str]) -> dict[str, str]:
    """{"sistema", "texto"}. O sistema traz a instrução e os assuntos do plano do mesmo tipo do pedido, material ou serviço (`tipos`, de tipos_dos_assuntos). O texto traz a secretaria, o
    pedido, as compras parecidas e os assuntos do outro tipo que elas ou as palavras do pedido apontam.
    A linha dentro do assunto é regra (`linhas_do_modelo`), e por isso o modelo recebe perto de 100 assuntos em vez das 580 linhas. A pergunta caiu de 4,3 para 0,7 centavo de dólar.
    `citadas` são as compras antigas que escreveram a linha do plano no edital: {objeto, classe}. As mais parecidas com o pedido entram como exemplo."""
    assuntos, texto = assuntos_do_plano(linhas), texto_para_o_modelo(itens)
    numero, de_nome = {a: n for n, a in enumerate(assuntos, 1)}, {_nome_igual(a): a for a in assuntos}
    exemplos: list[tuple[str, str]] = []
    for igual, k in sorted(((s, k) for k, s in enumerate(semelhancas(texto, [x["objeto"] or "" for x in citadas]))), reverse=True):
        if igual >= EXEMPLO_PARECIDO and len(exemplos) < EXEMPLOS_DO_PLANO and (assunto := de_nome.get(_nome_igual(citadas[k]["classe"]))):
            exemplos.append((" ".join((citadas[k]["objeto"] or "").split())[:LETRAS_DO_EXEMPLO], assunto))
    tipo = Counter(i["tipo"] for i in itens).most_common(1)[0][0] if itens else "material"
    curto = lambda a: (re.sub(r"^SERVIÇOS DE ", "", " ".join(a.split())) if tipo == "servico" else " ".join(a.split()))[:LETRAS_DO_ASSUNTO].capitalize()
    bloco = lambda quais: "\n".join(f"{numero[a]} {curto(a)}" for a in quais)
    do_tipo = [a for a in assuntos if tipos.get(a, tipo) == tipo]
    dos_exemplos, do_pedido = {a for _, a in exemplos}, palavras(texto)
    em_comum = {a: len(palavras(a).intersection(do_pedido)) + 9 * (a in dos_exemplos) for a in assuntos if a not in do_tipo}      # primeiro os das compras parecidas, depois os que têm mais palavras do pedido
    outros = bloco(sorted(sorted((a for a, n in em_comum.items() if n), key=lambda a: -em_comum[a])[:OUTROS_ASSUNTOS]))
    dela = sorted({numero[l["classe"]] for l in linhas if l["secretaria_slug"] == slug and l["classe"]})
    partes = [f"OUTROS ASSUNTOS QUE PODEM SERVIR\n{outros}" if outros else "",
              "COMO A PREFEITURA JÁ CLASSIFICOU\n" + "\n".join(f"- {objeto} => {numero[assunto]}" for objeto, assunto in exemplos) if exemplos else "",
              f"O PEDIDO\nSecretaria que pede: {secretaria}. Ela tem linha nos assuntos {', '.join(map(str, dela))}.\n{texto}" if dela else f"O PEDIDO\nSecretaria que pede: {secretaria}\n{texto}"]
    return {"sistema": SISTEMA_DO_PLANO + bloco(do_tipo), "texto": "\n\n".join(p for p in partes if p)}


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


SISTEMA_DO_MOTIVO = """Você trabalha na secretaria que pede uma compra na Prefeitura de Contagem. Escreva o motivo da compra para o documento que abre o processo, em até 2 frases e 300 letras: \
para que a secretaria usa a coisa e o que fica parado sem ela.
Use só o que está no pedido e nas compras antigas parecidas. Não escreva número, data, lei, marca, nome de programa, de lugar ou de pessoa que não esteja no pedido, e não diga que algo \
acabou, quebrou, venceu ou aumentou.
Comece com "A secretaria precisa de". Escreva em português simples, sem travessão e sem ponto e vírgula. Responda só com o texto do motivo."""


def pergunta_do_motivo(itens: list[dict[str, Any]], antigas: list[dict[str, Any]], secretaria: str) -> dict[str, str]:
    parecidas = [f"- {' '.join((a['objeto'] or '').split())[:260]}" for a in antigas if a["semelhanca"] >= 0.15][:3]
    antes = "COMPRAS ANTIGAS PARECIDAS DA SECRETARIA\n" + "\n".join(parecidas) + "\n\n" if parecidas else ""
    return {"sistema": SISTEMA_DO_MOTIVO, "texto": f"{antes}O PEDIDO\nSecretaria que pede: {secretaria}\n{', '.join(_corta(_sem_abertura(i['texto']), LETRAS_DO_NOME) for i in itens[:ITENS_LIDOS])}"}


def motivo_do_modelo(resposta: str, itens: list[dict[str, Any]]) -> str | None:
    """O motivo escrito pelo modelo, ou nada quando ele comenta o pedido em vez de escrever, passa do tamanho ou traz número que não está no pedido."""
    if not (resposta or "").strip().startswith("A secretaria precisa de") or "\n" in resposta.strip():
        return None
    texto = re.sub(r"\s*[—–]\s*", ", ", " ".join((resposta or "").split())).replace(";", ",").strip(' "')
    do_pedido = set(re.findall(r"\d+", texto_do_pedido(itens)))      # a quantidade não vai para o modelo, que a leria como outra coisa
    return texto if 30 <= len(texto) <= 500 and set(re.findall(r"\d+", texto)) <= do_pedido else None


def numeros_da_resposta(resposta: str, marca: str) -> list[int]:
    achados = re.findall(rf"{marca}\s*:([^\n]*)", resposta or "", re.IGNORECASE)
    return list(dict.fromkeys(int(n) for n in re.findall(r"\d+", achados[-1])))[:QUANTAS_OPCOES] if achados else []


def linhas_do_modelo(resposta: str, linhas: list[dict[str, Any]], slug: str) -> list[dict[str, Any]] | None:
    """Em cada assunto que o modelo escolheu, a linha da secretaria que pede e a que o plano deixou sem secretaria. Quando não há nenhuma das duas, a de maior valor, que diz se o plano compra a
    mesma coisa. None quando a resposta não veio no formato."""
    assuntos = assuntos_do_plano(linhas)
    maior = lambda quais: sorted(quais, key=lambda l: -(l["valor"] or 0))[:1]
    saida: list[dict[str, Any]] = []
    for n in numeros_da_resposta(resposta, "ASSUNTOS"):
        if 1 <= n <= len(assuntos):
            do_assunto = [l for l in linhas if l["classe"] == assuntos[n - 1]]
            saida += maior([l for l in do_assunto if l["secretaria_slug"] == slug]) + maior([l for l in do_assunto if sem_dona(l)]) or maior(do_assunto)
    return saida or ([] if re.search(r"ASSUNTOS\s*:\s*nenhum", resposta or "", re.IGNORECASE) else None)


def assuntos_que_servem(resposta: str, linhas: list[dict[str, Any]]) -> set[str]:
    """Os assuntos que o modelo disse que compram a coisa pedida, entre os que ele escolheu. Sem a segunda linha da resposta, nenhum."""
    assuntos, escolhidos = assuntos_do_plano(linhas), numeros_da_resposta(resposta, "ASSUNTOS")
    return {assuntos[n - 1] for n in numeros_da_resposta(resposta, "SERVEM") if n in escolhidos and 1 <= n <= len(assuntos)}


# ---------------------------------------------------------------------------------------------------------
# O banco.

def _do_ano(con: db.Conexao, tabela: str, ano: int) -> int | None:
    """O ano pedido, ou o último que está no banco: em janeiro a lei e o plano novos ainda podem não ter chegado."""
    anos = [l["ano"] for l in con.execute(f"SELECT DISTINCT ano FROM {tabela}").fetchall()]
    return ano if ano in anos else max(anos, default=None)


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


def linhas_do_plano(con: db.Conexao, ano: int) -> list[dict[str, Any]]:
    with _como_carga(con):
        return [dict(l) for l in con.execute(
            "SELECT p.ano, p.numero_item AS numero, p.classe_codigo, COALESCE(p.classe_nome, p.descricao) AS classe, COALESCE(se.nome, s.nome_lido, p.unidade_requisitante) AS secretaria, "
            "se.slug AS secretaria_slug, p.valor_total AS valor, p.data_desejada AS data FROM item_do_plano_anual p LEFT JOIN secretaria_do_item_do_plano s USING (id_pca, numero_item) "
            "LEFT JOIN secretaria se ON se.id = s.secretaria_id WHERE p.ano = %s AND p.retirado_em IS NULL ORDER BY p.numero_item", (_do_ano(con, "item_do_plano_anual", ano),)).fetchall()]


def tipos_dos_assuntos(con: db.Conexao) -> dict[str, str]:
    """{assunto do plano: "material" ou "servico"}, pelo nome da classe ou do grupo no Catálogo Federal, que é o do plano. O nome que está nos dois lados fica de fora, e vai nas duas listas."""
    tipos: dict[str, set[str]] = defaultdict(set)
    for l in con.execute("SELECT DISTINCT tipo, classe_nome, grupo_nome FROM item_do_catalogo_federal").fetchall():
        for nome in (l["classe_nome"], l["grupo_nome"]):
            tipos[_nome_igual(nome)].add(l["tipo"])
    do_plano = [l["classe"] for l in con.execute("SELECT DISTINCT COALESCE(classe_nome, descricao) AS classe FROM item_do_plano_anual WHERE retirado_em IS NULL").fetchall()]
    return {a: next(iter(tipos[_nome_igual(a)])) for a in do_plano if a and len(tipos.get(_nome_igual(a), ())) == 1}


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
    return [a for a in todas if a["secretaria"] == secretaria], todas


def compras_que_citam(con: db.Conexao) -> list[dict[str, Any]]:
    """As compras antigas que dizem a linha do plano, para o modelo ver como a prefeitura escolheu antes: as que a leitura dos documentos achou e as 31 conferidas em 27/12/2026."""
    lidas = [dict(l) for l in con.execute(
        "SELECT DISTINCT c.objeto, COALESCE(p.classe_nome, p.descricao) AS classe FROM referencia_ao_plano_na_compra r JOIN compra_publicada_do_orgao c ON c.chave_origem = r.chave_compra "
        "JOIN item_do_plano_anual p ON p.id_pca = r.id_pca AND p.numero_item = ANY(r.itens) WHERE r.vigente").fetchall()]
    conferidas = [{"objeto": x["objeto"], "classe": x["classe"]} for x in json.loads(QUE_CITAM_O_PLANO.read_text(encoding="utf-8"))["compras"]]
    ditas = {(" ".join((l["objeto"] or "").split())[:300], l["classe"]) for l in lidas}
    return lidas + [x for x in conferidas if (x["objeto"], x["classe"]) not in ditas]


def _o_pedido(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        achado = v.execute("SELECT se.slug, se.nome, pr.slug AS prefeitura FROM processo p JOIN secretaria se ON se.id = p.secretaria_id JOIN prefeitura pr ON pr.id = se.prefeitura_id "
                           "WHERE p.id = %s", (processo_id,)).fetchone()
        itens = [dict(l) for l in v.execute("SELECT id, tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]
        gravadas = _gravadas(v, processo_id)
        etapa = v.execute("SELECT para_etapa FROM movimento_do_processo WHERE processo_id = %s AND para_etapa IS NOT NULL ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
        outros = [dict(l) for l in v.execute(
            "SELECT p.referencia, (SELECT string_agg(i.texto, ', ' ORDER BY i.id) FROM item_do_pedido i WHERE i.processo_id = p.id) AS itens FROM processo p "
            "WHERE p.secretaria_id = (SELECT secretaria_id FROM processo WHERE id = %s) AND p.id <> %s ORDER BY p.id DESC LIMIT 30", (processo_id, processo_id)).fetchall()]
    if achado is None:
        raise ComplementoInvalido(FORA_DO_ALCANCE)
    classes = {(l["tipo"], l["codigo"]): dict(l) for l in con.execute(
        "SELECT tipo, codigo, classe_nome, grupo_nome FROM item_do_catalogo_federal WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([i["tipo"] for i in itens], [i["codigo"] for i in itens])).fetchall()}
    for i in itens:
        i.update({c: classes.get((i["tipo"], i["codigo"]), {}).get(c) for c in ("classe_nome", "grupo_nome")})
    return {"secretaria": achado["slug"], "nome": achado["nome"], "prefeitura": achado["prefeitura"], "itens": itens, "gravadas": gravadas, "etapa": etapa["para_etapa"] if etapa else None, "outros_pedidos": [{**o, "itens": (o["itens"] or "")[:60]} for o in outros]}


def _gravadas(v: db.Conexao, processo_id: int, todas: bool = False) -> list[dict[str, Any]]:
    """O que vale hoje em cada assunto. Com `todas`, vem também o que já valeu, da mais nova para a mais velha."""
    return [dict(l) for l in v.execute(
        "SELECT " + ("" if todas else "DISTINCT ON (assunto, item_id) ") + "assunto, item_id, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em FROM complemento_do_pedido "
        "WHERE processo_id = %s AND valor ->> 'a_vez' IS NULL ORDER BY assunto, item_id, id DESC", (processo_id,)).fetchall()]          # a vez de uma rodada não é resposta de ninguém


def _gravar(a: db.Conexao, usuario_id: int, processo_id: int, assunto: str, item_id: int | None, valor: dict[str, Any], opcoes: list[Any], origem: str, *, pelo_modelo: bool = False,
            confirmado: bool = False) -> None:
    a.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, item_id, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) "
              "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", (processo_id, assunto, item_id, json.dumps(valor, ensure_ascii=False, default=float),
                                                                    json.dumps(opcoes, ensure_ascii=False, default=float), origem[:500], pelo_modelo, confirmado, usuario_id, db.agora_iso()))


def perguntas_do_preco(gravadas: list[dict[str, Any]], criado_em: str = "") -> dict[str, Any]:
    """{"prontas": se não há mais o que esperar, "perguntas": de 0 a 3, no formato de medidas_do_preco.perguntas, "resto": o que o sistema já preencheu e
    a pessoa confere numa lista, "vistas": se a pessoa já respondeu ou seguiu com elas na tela}.
    A compra simples não tem nenhuma. A espera acaba ESPERA_DA_PESQUISA segundos depois de o pedido abrir, e a pesquisa que chega mais tarde entra quando a página abrir de novo."""
    dita = next((g for g in gravadas if g["assunto"] == "objeto"), None)
    passou = bool(criado_em) and (datetime.fromisoformat(db.agora_iso()) - datetime.fromisoformat(criado_em)).total_seconds() > ESPERA_DA_PESQUISA
    return {"prontas": dita is not None or passou, "vistas": bool(dita and dita["confirmado"]),
            **{k: getattr(medidas_do_preco, k)(dita["valor"]) if dita else [] for k in ("perguntas", "resto")}}


def preco_do_banco(v: db.Conexao, processo_id: int) -> dict[str, Any]:
    linha = v.execute("SELECT criado_em FROM processo WHERE id = %s", (processo_id,)).fetchone()
    if linha is None:
        raise ComplementoInvalido(FORA_DO_ALCANCE)
    return perguntas_do_preco(_gravadas(v, processo_id), linha["criado_em"])


def _opcoes_da_tela(g: dict[str, Any]) -> list[Any]:
    return g["opcoes"][:QUANTAS_OPCOES - (0 if g["valor"].get("fora_do_plano") else 1)]


def linha_que_falta(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    """A linha do plano de quem confirmou o resto do pedido antes de ela chegar: {"chegou": se o modelo já respondeu, "esperando": se ele ainda pode responder, "linha": a sugerida, "opcoes": as outras}.
    Tudo sai da mesma leitura: a resposta que entra no banco entre duas leituras fazia a página dizer que a linha chegou e mostrar a de antes.
    None quando a pessoa já confirmou a linha, ou quando o resto do pedido também espera por ela."""
    gravadas = [g for g in _gravadas(v, processo_id) if g["assunto"] != "objeto"]
    g = next((g for g in gravadas if g["assunto"] == "plano"), None)
    if g is None or g["confirmado"] or any(not outra["confirmado"] for outra in gravadas if outra is not g):
        return None
    faz = (datetime.fromisoformat(db.agora_iso()) - datetime.fromisoformat(g["gravado_em"])).total_seconds()
    return {"chegou": g["pelo_modelo"], "esperando": not g["pelo_modelo"] and faz < ESPERA_DO_PLANO, "opcoes": _opcoes_da_tela(g),
            "linha": {**g["valor"], "origem": g["origem"], "confirmado": False}}


def medidas(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Só as perguntas do preço, que a página busca a cada 3 segundos enquanto a pesquisa do objeto não termina."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        return preco_do_banco(v, processo_id)


def _o_que_mudou(pesquisa: dict[str, Any], precos: dict[str, Any]) -> dict[str, str]:
    """As respostas da página que ainda não estão gravadas assim. O botão confirma todas as que estão na página, como estão escritas, e a que a pessoa deixou em branco continua em aberto."""
    ditas = {q["chave"]: q["resposta"] for q in [*medidas_do_preco.perguntas(pesquisa), *medidas_do_preco.resto(pesquisa)]}
    return {k: r for k, r in ((k, " ".join(str(r).split())[:200]) for k, r in precos.items() if k in ditas) if r != ditas[k]}


def _pesquisa_respondida(pesquisa: dict[str, Any], precos: dict[str, Any]) -> dict[str, Any]:
    mudou = _o_que_mudou(pesquisa, precos)
    return medidas_do_preco.responder(pesquisa, mudou) if mudou else pesquisa


def responder_medidas(con: db.Conexao, usuario_id: int, processo_id: int, *, precos: dict[str, Any]) -> dict[str, Any]:
    """As respostas dadas na página da compra, quando a pesquisa terminou depois de a pessoa confirmar o pedido."""
    p = _o_pedido(con, usuario_id, processo_id)
    if not ainda_muda(p["etapa"]):
        raise ComplementoInvalido(NAO_MUDA_MAIS)
    if dita := next((g for g in p["gravadas"] if g["assunto"] == "objeto"), None):
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            _gravar(a, usuario_id, processo_id, "objeto", None, _pesquisa_respondida(dita["valor"], precos), [], dita["origem"], pelo_modelo=True, confirmado=True)
    return medidas(con, usuario_id, processo_id)


def _da_pesquisa(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    return next((g["valor"] for g in _gravadas(v, processo_id) if g["assunto"] == "objeto"), None)


def o_que_impede(v: db.Conexao, processo_id: int) -> str | None:
    """Por que o estudo ou o termo ainda não segue: a sugestão que ninguém confirmou. A compra sem pesquisa do objeto segue como antes."""
    pesquisa = _da_pesquisa(v, processo_id)
    faltam = medidas_do_preco.em_aberto(pesquisa) if pesquisa else []
    return f"falta confirmar na página Complete o pedido: {', '.join(faltam[:4])}{f' e mais {len(faltam) - 4}' if len(faltam) > 4 else ''}" if faltam else None


def objeto_do_banco(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    """A pesquisa das medidas, com o que a pessoa respondeu. É o que o redator lê em compra["objeto"]. O texto dos termos de fora fica no banco: ele só serve à próxima compra igual."""
    pesquisa = _da_pesquisa(v, processo_id)
    return None if pesquisa is None else {k: x for k, x in pesquisa.items() if k not in ("guardadas", "lista")}


def do_mesmo_objeto(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O que o banco já tem do mesmo objeto, para a pesquisa que começa quando o pedido abre: os termos de Contagem, inteiros, e o que uma compra anterior da mesma secretaria já tirou do
    portal ("guardadas" é texto público de outros órgãos)."""
    from contato import perguntas_da_compra, pesquisa_do_objeto
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        meu = v.execute(f"SELECT p.titulo, {ITENS_DO_PEDIDO} AS itens FROM processo p WHERE p.id = %s", (processo_id,)).fetchone()
        outras = [({"titulo": "", "itens": l["itens"]}, l["valor"]) for l in v.execute(
            f"SELECT c.valor, {ITENS_DO_PEDIDO} AS itens FROM complemento_do_pedido c JOIN processo p ON p.id = c.processo_id WHERE c.assunto = 'objeto' AND p.id <> %s "
            "AND (jsonb_array_length(COALESCE(c.valor -> 'guardadas', '[]')) > 0 OR c.valor -> 'lista' IS NOT NULL) ORDER BY c.id DESC LIMIT 300", (processo_id,)).fetchall() if l["itens"]]
    if meu is None:
        raise ComplementoInvalido(FORA_DO_ALCANCE)
    if not meu["itens"]:
        return {"de_contagem": [], "guardadas": [], "lista": None}
    compra = {"titulo": meu["titulo"], "itens": meu["itens"]}
    return {"de_contagem": [{"orgao": t.orgao, "texto": t.texto} for t in pesquisa_do_objeto.do_banco(con, compra)], "guardadas": pesquisa_do_objeto.do_mesmo_objeto(compra, outras),
            "lista": next((p["lista"] for _, p in outras if perguntas_da_compra.reaproveitar(p.get("lista"), compra, medidas_do_preco.VERSAO, date.fromisoformat(db.agora_iso()[:10]))), None)}


def descricoes_pagas(con: db.Conexao, *, textos: Any) -> dict[str, Any]:
    """Como cada órgão descreveu o item nas compras concluídas: é de onde sai a medida que mais se usa (contato/valores_do_objeto.py). Preço nenhum sai daqui."""
    from contato import valores_do_objeto
    if not isinstance(textos, (list, tuple)) or not 1 <= len(textos) <= TEXTOS_DA_PESQUISA or not all(isinstance(t, str) and t.strip() for t in textos):
        raise ComplementoInvalido(f"a procura aceita de 1 a {TEXTOS_DA_PESQUISA} textos")
    return {"linhas": [{"orgao": x.orgao, "texto": x.texto} for x in valores_do_objeto.dos_precos(con, [t[:400] for t in textos], date.fromisoformat(db.agora_iso()[:10]))]}


def guardar_objeto(con: db.Conexao, usuario_id: int, processo_id: int, *, pesquisa: Any) -> dict[str, Any]:
    """Grava a pesquisa do objeto. A que volta depois não apaga o que a pessoa respondeu nem troca a sugestão que ela já leu."""
    from contato import pesquisa_do_objeto
    if not isinstance(pesquisa, dict) or not isinstance(pesquisa.get("medidas"), list) or not str(pesquisa.get("origem") or "").strip() or len(json.dumps(pesquisa)) > TAMANHO_DA_PESQUISA:
        raise ComplementoInvalido("a pesquisa do objeto traz as medidas e de onde veio")
    limpa = resposta_sem_cpf(pesquisa)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
            raise ComplementoInvalido(FORA_DO_ALCANCE)
        a.execute("SELECT pg_advisory_xact_lock(hashtext('pesquisa do objeto'), %s)", (processo_id,))
        no_banco = _da_pesquisa(a, processo_id)
        nova = pesquisa_do_objeto.juntar(limpa, no_banco)
        if nova != no_banco:
            _gravar(a, usuario_id, processo_id, "objeto", None, nova, [], str(nova["origem"]), pelo_modelo=True)
    return {"gravada": True}


TRABALHOS = ("preparo", "modelo", "lei")        # o que o sistema faz sozinho, uma rodada por vez: a pesquisa do objeto com os preços, a escolha da compra que serve de modelo, e a consulta à lei


def pegar_a_vez(con: db.Conexao, usuario_id: int, processo_id: int, *, trabalho: str, quem: str, segundos: int = 90) -> dict[str, Any]:
    """Só uma rodada faz o trabalho por vez, e a segunda espera a primeira. Sem isto, quem confirmava logo depois de abrir o pedido pagava duas vezes a mesma pesquisa. Quem já tem a vez a
    renova, e a vez vencida é de quem pedir. `desde` é a hora da primeira vez deste trabalho na compra. A linha fica no assunto 'objeto', que só cresce, e _gravadas não a lê como resposta."""
    if trabalho not in TRABALHOS or not isinstance(quem, str) or not 8 <= len(quem) <= 120 or isinstance(segundos, bool) or not isinstance(segundos, int) or not 0 <= segundos <= 300:
        raise ComplementoInvalido(f"a vez é de um destes trabalhos: {', '.join(TRABALHOS)}, por até 300 segundos")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
            return {"minha": False, "ate": None, "desde": None, "parar": True}          # a compra não existe, ou é de outra secretaria: não há o que esperar
        a.execute("SELECT pg_advisory_xact_lock(hashtext('a vez do pedido'), %s)", (processo_id,))
        linhas = a.execute("SELECT valor, gravado_em FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'objeto' AND valor ->> 'a_vez' = %s ORDER BY id", (processo_id, trabalho)).fetchall()
        agora = datetime.fromisoformat(db.agora_iso())
        desde, atual = linhas[0]["gravado_em"] if linhas else agora.isoformat(), linhas[-1]["valor"] if linhas else None
        if atual and atual["de"] != quem and datetime.fromisoformat(atual["ate"]) > agora:
            return {"minha": False, "ate": atual["ate"], "desde": desde}
        ate = (agora + timedelta(seconds=segundos)).isoformat()
        _gravar(a, usuario_id, processo_id, "objeto", None, {"a_vez": trabalho, "de": quem, "ate": ate}, [], "A vez de uma rodada do sistema.")
    return {"minha": True, "ate": ate, "desde": desde}


def soltar_a_vez(con: db.Conexao, usuario_id: int, processo_id: int, *, trabalho: str, quem: str) -> dict[str, Any]:
    """Devolve a vez de quem a tem. A de outra rodada fica como está."""
    return {"soltou": pegar_a_vez(con, usuario_id, processo_id, trabalho=trabalho, quem=quem, segundos=0)["minha"]}


def ler(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O complemento do pedido. Na primeira vez calcula e grava as sugestões, sem esperar o modelo, e "perguntas" traz o que a tela ainda tem de perguntar a ele."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    ano = ano_da_compra(hoje)
    ditos, texto = {g["assunto"] for g in p["gravadas"]}, texto_do_pedido(p["itens"])
    perguntas: dict[str, dict[str, str]] = {}
    if not {"motivo", "entrega", "plano", "dotacao"} <= ditos or any(not g["pelo_modelo"] and not g["confirmado"] for g in p["gravadas"] if g["assunto"] in ("motivo", "plano", "dotacao")):
        antigas, todas = compras_antigas(con, p["prefeitura"], p["secretaria"])
        antigas, plano = com_peso(texto, antigas, hoje), linhas_do_plano(con, ano)
        ano_da_lei = _do_ano(con, "dotacao_do_orcamento", ano)
        lei = [dict(l) for l in con.execute("SELECT * FROM dotacao_do_orcamento WHERE ano = %s ORDER BY ordem", (ano_da_lei,)).fetchall()
               if orcamento_da_prefeitura.secretaria_da_unidade(l["unidade"]) == p["secretaria"]]
        dotacoes, de_onde = sugerir_dotacao(texto, antigas, lei, OPCOES_DA_DOTACAO, tipo_do_pedido(p["itens"]), p["secretaria"])
        perguntas = {"plano": pergunta_do_plano(p["itens"], plano, p["nome"], p["secretaria"], compras_que_citam(con), tipos_dos_assuntos(con)), "dotacao": pergunta_da_dotacao(texto_para_o_modelo(p["itens"]), dotacoes, antigas, p["nome"]),
                     "motivo": pergunta_do_motivo(p["itens"], antigas, p["nome"])}
        if not ditos - {"objeto"}:                      # a pesquisa das medidas pode terminar antes de a página abrir
            with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
                entrega, outros, de_quem = sugerir_entrega(antigas, todas, bool(_e_servico(p["itens"])))
                _gravar(a, usuario_id, processo_id, "entrega", None, {**entrega, **_e_servico(p["itens"])}, outros, de_quem)
                for i in p["itens"]:
                    if dela := sugerir_variacao(i):
                        _gravar(a, usuario_id, processo_id, "variacao", i["id"], *dela)
                do_plano = sugerir_plano(p["itens"], plano, p["secretaria"], ano)
                _gravar(a, usuario_id, processo_id, "plano", None, *do_plano)
                _gravar(a, usuario_id, processo_id, "motivo", None, *sugerir_motivo(p["itens"], do_plano[0], hoje))
                aviso = f" A lei de {ano} ainda não está no sistema, e o código é o de {ano_da_lei}." if ano_da_lei and ano_da_lei != ano else ""
                _gravar(a, usuario_id, processo_id, "dotacao", None, dotacoes[0] if dotacoes else {"codigo": ""}, dotacoes[1:],
                        (de_onde or "Não há compra antiga nem lei do orçamento para esta secretaria. Escreva o código.") + aviso)
                p["gravadas"] = _gravadas(a, processo_id)
    abertas = {g["assunto"] for g in p["gravadas"] if not g["pelo_modelo"] and not g["confirmado"]}
    return {"itens": p["itens"], "secretaria": p["nome"], "outros_pedidos": p["outros_pedidos"], "pedido": no_formato(p["gravadas"], p["itens"]), "opcoes": {g["assunto"]: _opcoes_da_tela(g) for g in p["gravadas"]},
            "perguntas": {k: t for k, t in perguntas.items() if k in abertas and p["itens"]}, "preco": medidas(con, usuario_id, processo_id)}


def o_modelo_disse(con: db.Conexao, usuario_id: int, processo_id: int, *, respostas: dict[str, str]) -> dict[str, Any]:
    """Grava a escolha do modelo no lugar da primeira sugestão. O que a pessoa já confirmou não muda, e a resposta fora do formato deixa a sugestão como estava."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    abertas = {g["assunto"]: g for g in p["gravadas"] if not g["confirmado"] and not g["pelo_modelo"]}
    novas: list[tuple[str, dict[str, Any], list[Any], str]] = []
    if "plano" in abertas and "plano" in respostas:
        plano, ano = linhas_do_plano(con, ano_da_compra(hoje)), ano_da_compra(hoje)
        if (linhas := linhas_do_modelo(respostas["plano"], plano, p["secretaria"])) is not None:
            classes = _classes_do_pedido(p["itens"])
            exatas = sorted((l for l in plano if l["secretaria_slug"] == p["secretaria"] and _nome_igual(l["classe"]) in classes and l not in linhas), key=lambda l: -(l["valor"] or 0))[:1]
            novas.append(("plano", *arrumar_plano(linhas + exatas, assuntos_que_servem(respostas["plano"], plano), p["itens"], p["secretaria"], ano)))
    if "motivo" in abertas:
        texto, linha = motivo_do_modelo(respostas.get("motivo", ""), p["itens"]), novas[0][1] if novas else next((g["valor"] for g in p["gravadas"] if g["assunto"] == "plano"), {})
        dia, de_onde = data_da_compra(linha, hoje)
        if texto or dia != abertas["motivo"]["valor"]["data"]:
            novas.append(("motivo", {**abertas["motivo"]["valor"], "data": dia, **({"motivo": texto} if texto else {})}, [], ("O sistema escreveu o motivo a partir do pedido. " if texto else "") + de_onde))
    if "dotacao" in abertas and "dotacao" in respostas and (antes := [abertas["dotacao"]["valor"], *abertas["dotacao"]["opcoes"]]):
        ordem = [antes[n - 1] for n in numeros_da_resposta(respostas["dotacao"], "DOTACOES") if 1 <= n <= len(antes)]
        if ordem:
            novas.append(("dotacao", ordem[0], [d for d in [*ordem[1:], *antes] if d not in ordem[:1]][:QUANTAS_OPCOES - 1], origem_da_dotacao(ordem[0])))
    if novas:
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            ja = {g["assunto"] for g in _gravadas(a, processo_id) if g["confirmado"]}            # a pessoa pode ter confirmado enquanto o modelo pensava
            for assunto, valor, opcoes, origem in (n for n in novas if n[0] not in ja):
                _gravar(a, usuario_id, processo_id, assunto, None, valor, opcoes, origem, pelo_modelo=True)
    return ler(con, usuario_id, processo_id)


def _inteiro_de(valor: Any, nome: str, maximo: int) -> int:
    if not re.fullmatch(r"\d{1,4}", str(valor or "").strip()) or not 1 <= int(str(valor)) <= maximo:
        raise ComplementoInvalido(f"{nome} tem de ser um número de 1 a {maximo}")
    return int(str(valor))


def _entrega_conferida(e: dict[str, Any]) -> dict[str, Any]:
    endereco = " ".join(str(e.get("endereco") or "").split())
    if not 8 <= len(endereco) <= 300:
        raise ComplementoInvalido("escreva o endereço da entrega, com a rua e o número")
    partes = _inteiro_de(e.get("partes"), "o número de entregas", MAXIMO_DE_PARTES_DA_ENTREGA)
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


def ainda_muda(etapa: str | None) -> bool:
    """Os dados do pedido mudam até o estudo técnico. Da pesquisa de preços em diante, os documentos já saíram com eles."""
    na_tela = etapas_da_compra.DO_BANCO.get(etapa or "", etapa)
    return etapas_da_compra.ORDEM.get(na_tela or "", 0) < etapas_da_compra.ORDEM["pesquisa-de-precos"]


def _motivo_conferido(m: dict[str, Any], outros: list[dict[str, Any]], hoje: date) -> dict[str, Any]:
    motivo, dia, vinculo = " ".join(str(m.get("motivo") or "").split()), str(m.get("data") or "")[:10], str(m.get("vinculo") or "").strip()
    if not 10 <= len(motivo) <= 1000:
        raise ComplementoInvalido("escreva por que a secretaria precisa desta compra, em até 1.000 letras")
    try:
        cedo = date.fromisoformat(dia) < hoje
    except ValueError:
        raise ComplementoInvalido("escreva o dia em que a contratação precisa estar pronta") from None
    if cedo:
        raise ComplementoInvalido("o dia em que a contratação precisa estar pronta já passou. Escolha outro")
    if m.get("prioridade") not in PRIORIDADES:
        raise ComplementoInvalido("a prioridade é baixa, média ou alta")
    if vinculo and vinculo not in {o["referencia"] for o in outros}:
        raise ComplementoInvalido("o outro pedido não é desta secretaria")
    return {"motivo": motivo, "data": dia, "prioridade": m["prioridade"], "vinculo": vinculo}


def _plano_conferido(con: db.Conexao, plano: dict[str, Any], hoje: date, secretaria: str) -> dict[str, Any]:
    if plano.get("fora_do_plano"):
        return {"fora_do_plano": True}
    linha = next((l for l in linhas_do_plano(con, ano_da_compra(hoje)) if str(l["numero"]) == str(plano.get("numero") or "").strip()), None)
    if linha is None:
        raise ComplementoInvalido("esta linha não está no plano anual. Confira o número")
    if linha["secretaria_slug"] != secretaria and not sem_dona(linha):
        raise ComplementoInvalido(f"a linha {linha['numero']} do plano anual é de outra secretaria. Escolha uma linha da sua" if linha["secretaria_slug"]
                                  else f"a linha {linha['numero']} do plano anual está em nome de {linha['secretaria'].strip()}. Escolha uma linha da sua secretaria")
    return _linha(linha)


def _codigo_conferido(codigo: str, secretaria: str) -> str:
    """O código começa pela unidade do orçamento, e a unidade diz a secretaria. A dotação de outra não é gravada, venha da lista, do campo escrito ou mandada por fora da página.
    Quem não tem unidade na lista, como a Chefia de Gabinete, gasta pela unidade de outro órgão, e o sistema não sabe qual: vale o código que a pessoa escrever, e a CCOAF confirma."""
    if not codigo:
        raise ComplementoInvalido("escreva o código da dotação, ou marque que é registro de preços")
    dona, sem_unidade = orcamento_da_prefeitura.secretaria_da_unidade(codigo), not orcamento_da_prefeitura.tem_unidade(secretaria)
    if not re.match(r"\d{4}\.\d", codigo) if sem_unidade else dona is None:
        raise ComplementoInvalido("o código da dotação começa pelo número da unidade no orçamento, como 1131.10.301. Confira o código")
    if dona != secretaria and not sem_unidade:
        raise ComplementoInvalido("esta dotação é de outra secretaria. Escolha uma da sua")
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


def confirmar_linha(con: db.Conexao, usuario_id: int, processo_id: int, *, plano: dict[str, Any]) -> dict[str, Any]:
    """Só a linha do plano, escolhida na página da compra por quem confirmou o resto antes de ela chegar."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    if not ainda_muda(p["etapa"]):
        raise ComplementoInvalido(NAO_MUDA_MAIS)
    linha = _plano_conferido(con, plano, hoje, p["secretaria"])
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        _gravar_o_conferido(a, usuario_id, processo_id, [("plano", None, linha)])
    return {"feito": True}


def confirmar(con: db.Conexao, usuario_id: int, processo_id: int, *, motivo: dict[str, Any], entrega: dict[str, Any], variacoes: list[dict[str, Any]], plano: dict[str, Any], dotacao: dict[str, Any],
              precos: dict[str, str] | None = None) -> dict[str, Any]:
    """Grava o que a pessoa conferiu, tudo de uma vez. `precos` são as respostas das medidas, pela chave, e o botão confirma todas as que estão na página, como estão escritas. A que ela deixa em branco continua em aberto. O que ela não mudou fica com a origem da sugestão, e o que ela mudou diz que foi ela.
    Com plano = {"depois": True}, a linha do plano ainda não tinha chegado, e fica sem confirmar para a página da compra."""
    p, hoje = _o_pedido(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    if not ainda_muda(p["etapa"]):
        raise ComplementoInvalido(NAO_MUDA_MAIS)
    itens, antes = {i["id"]: i for i in p["itens"]}, {(g["assunto"], g["item_id"]): g for g in p["gravadas"]}
    novos: list[tuple[str, int | None, dict[str, Any]]] = [("motivo", None, _motivo_conferido(motivo, p["outros_pedidos"], hoje)), ("entrega", None, {**_entrega_conferida(entrega), **_e_servico(p["itens"])})]
    for v in variacoes:
        if v.get("item_id") not in itens:
            raise ComplementoInvalido("o item não é deste pedido")
        novos.append(("variacao", v["item_id"], _variacao_conferida(itens[v["item_id"]], v)))
    if not plano.get("depois"):
        novos.append(("plano", None, _plano_conferido(con, plano, hoje, p["secretaria"])))
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:           # a resposta do modelo pode ter chegado ao banco sem chegar à tela, e a pessoa confirma o que ela viu
        da_tela = [d for g in _gravadas(v, processo_id, todas=True) if g["assunto"] == "dotacao" for d in (g["valor"], *g["opcoes"])]
    codigo = "" if dotacao.get("registro_de_precos") else _codigo_conferido(" ".join(str(dotacao.get("codigo") or "").split())[:80], p["secretaria"])
    novos.append(("dotacao", None, {"registro_de_precos": True} if dotacao.get("registro_de_precos") else next((d for d in da_tela if d.get("codigo") == codigo), {"codigo": codigo})))
    if precos and (pesquisa := antes.get(("objeto", None))):
        novos.append(("objeto", None, _pesquisa_respondida(pesquisa["valor"], precos)))        # quem seguiu com as perguntas na tela já as viu, e a página da compra não pergunta de novo
        entregas = re.match(r"\s*(\d{1,2}) entregas", _o_que_mudou(pesquisa["valor"], precos).get("numero_de_entregas", ""))
        if entregas and int(entregas.group(1)) > 1 and novos[1][2].get("partes") == 1:          # a página pergunta a mesma coisa em dois lugares, e a resposta confirmada enche o outro
            novos[1][2].update(partes=int(entregas.group(1)), cada_dias=min((7, 15, 30, 60, 90, 180), key=lambda d: abs(d - 365 / int(entregas.group(1)))))
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        _gravar_o_conferido(a, usuario_id, processo_id, novos)
        aberta = next((g for g in _gravadas(a, processo_id) if g["assunto"] == "plano" and not g["confirmado"] and not g["pelo_modelo"]), None) if plano.get("depois") else None
        if aberta:                                                          # a mesma sugestão, com a hora em que a espera pela linha começa a contar (linha_que_falta)
            _gravar(a, usuario_id, processo_id, "plano", None, aberta["valor"], aberta["opcoes"], aberta["origem"])
        return {"feito": True, "pedido": no_formato(_gravadas(a, processo_id), p["itens"])}


def preparar(con: db.Conexao, *, limite: int) -> dict[str, Any]:
    """Põe no banco o orçamento e lê o que falta das compras antigas. Chama-se depois de publicar, e de novo enquanto "faltam" for maior que zero."""
    from contato import passado_das_compras
    return {**orcamento_da_prefeitura.carregar(con), **passado_das_compras.atualizar(con, limite)}


# ---------------------------------------------------------------------------------------------------------
# O que os documentos leem (compra.ler, na chave "pedido").

def _numero_br(texto: Any) -> str:
    return str(texto).replace(".", ",")


def prazo_do_motivo(valor: dict[str, Any]) -> str:
    return f"A contratação precisa estar pronta até {date.fromisoformat(valor['data']).strftime('%d/%m/%Y')}. A prioridade é {valor['prioridade']}."


def vinculo_do_motivo(valor: dict[str, Any]) -> str:
    return f"Esta compra depende do pedido {valor['vinculo']}." if valor.get("vinculo") else "Esta compra não depende de outro pedido."


def texto_da_pessoa(p: dict[str, Any] | None) -> str:
    """O nome, o cargo, a matrícula e a portaria, como saem no papel. O que falta no cadastro aparece como falta. A portaria só entra quando a pessoa tem uma."""
    p = p or {}
    if not p.get("nome"):
        return "[FALTA: o responsável pelo pedido]"
    falta = [nome for campo, nome in (("cargo", "o cargo"), ("matricula", "a matrícula")) if not p.get(campo)]
    partes = [p["nome"], p.get("cargo"), f"matrícula {p['matricula']}" if p.get("matricula") else "", p.get("portaria")]
    return ", ".join(x for x in partes if x) + (f" [FALTA: {' e '.join(falta)}, na tela Usuários]" if falta else "")


def texto_do_assunto(assunto: str, valor: dict[str, Any], item: dict[str, Any] | None = None, confirmado: bool = True) -> str:
    """A frase pronta para o documento."""
    if assunto == "motivo":
        return " ".join((valor["motivo"], prazo_do_motivo(valor), vinculo_do_motivo(valor)))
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
    if assunto == "plano" and valor.get("fora_do_plano"):
        return FORA_DO_PLANO if confirmado else SEM_LINHA_SUGERIDA
    if assunto == "plano":
        linha = f"{valor['numero']} do plano anual de contratações de {valor['ano']}, {(valor['classe'] or '').capitalize()}, {'da ' + valor['secretaria'] if valor['secretaria'] else SEM_SECRETARIA}"
        return f"A compra está na linha {linha}." if confirmado else f"A linha sugerida pelo sistema para esta compra é a {linha}. A secretaria ainda não confirmou."
    if valor.get("registro_de_precos"):
        return NO_REGISTRO_DE_PRECOS
    nomes = [n for n in (valor.get("nome_da_acao"), valor.get("natureza")) if n]
    if not valor["codigo"]:
        return "A despesa ainda não tem dotação: [FALTA: a dotação orçamentária]."
    dita = valor["codigo"] + (f" ({', '.join(nomes)})" if nomes else "")
    return f"A dotação indicada para a despesa é a {dita}, a confirmar pela CCOAF antes da reserva." if confirmado else f"A dotação sugerida pelo sistema para a despesa é a {dita}. A secretaria ainda não confirmou."


def no_formato(gravadas: list[dict[str, Any]], itens: list[dict[str, Any]]) -> dict[str, Any]:
    por_id, gravadas = {i["id"]: i for i in itens}, [g for g in gravadas if g["assunto"] != "objeto"]        # a pesquisa das medidas sai em compra["objeto"]
    saida: dict[str, Any] = {"motivo": None, "entrega": None, "variacoes": [], "linha_do_plano": None, "dotacao": None}
    for g in gravadas:
        um = {**g["valor"], "texto": texto_do_assunto(g["assunto"], g["valor"], por_id.get(g["item_id"]), g["confirmado"]), "origem": g["origem"], "confirmado": g["confirmado"], "por": g["usuario_id"],
              "em": g["gravado_em"]}
        if g["assunto"] == "variacao":
            saida["variacoes"].append({"item_id": g["item_id"], **um})
        else:
            saida[NO_CONTRATO[g["assunto"]]] = um
    return saida


def do_banco(v: db.Conexao, processo_id: int, itens: list[dict[str, Any]]) -> dict[str, Any]:
    return no_formato(_gravadas(v, processo_id), itens)


def para_o_documento(pedido: dict[str, Any]) -> list[dict[str, str]]:
    """As frases que entram no documento. A que a pessoa ainda não confirmou leva o aviso que a tela pinta."""
    saida = []
    for assunto, uns in (("motivo", [pedido.get("motivo")]), ("entrega", [pedido["entrega"]]), ("variacao", pedido["variacoes"]), ("plano", [pedido["linha_do_plano"]]), ("dotacao", [pedido["dotacao"]])):
        for um in uns:
            if um and um["texto"]:
                saida.append({"assunto": assunto, "texto": um["texto"] + ("" if um["confirmado"] else f" [FALTA: {CONFIRMAR[assunto]}]")})
    return saida
