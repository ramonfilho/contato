"""Complete o pedido: a entrega, os tamanhos, a linha do plano anual e a dotação, numa página só, que abre logo depois de Abrir pedido (27/12/2026).

Entrada: o que complemento_do_pedido.ler devolve, com cada campo já preenchido pela melhor sugestão. Processamento: a página abre na hora, e o compra.js pede ao modelo, sem
travar a pessoa, a linha do plano e a dotação (acao=modelo), que voltam no lugar das primeiras. O motivo não passa por modelo: vem só com o que o pedido disse, e a página pergunta o resto. Quem confirma antes de a linha chegar segue na hora, e ela entra na página da compra
(tela_da_compra.linha_que_falta). Sem JavaScript, fica a sugestão da hora. Saída: a pessoa confere, troca o que
estiver errado e confirma tudo num botão. O campo recusado volta com o que ela digitou e com a frase do que falta.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.complemento_do_pedido import MAXIMO_DE_TAMANHOS, NOMES_DA_VARIACAO, PRIORIDADES, SEM_SECRETARIA, ainda_muda
from contato.tela_da_compra import CHAVE_DA_MEDIDA, bloco_do_preco
from contato.tela_visual import _e

ROTA = "/completar"
INTERVALOS = (("7", "toda semana"), ("15", "a cada 15 dias"), ("30", "todo mês"), ("60", "a cada 2 meses"), ("90", "a cada 3 meses"), ("180", "a cada 6 meses"))
SUGERIDA = ' <span class="br-tag sit info">Sugerida</span>'
LINHAS_LIVRES = 2                         # linhas vazias depois dos tamanhos sugeridos
# Medido em 27/12/2026. A linha do plano, em 35 compras de 2026: a certa em primeiro em 34 e entre as 3 em 35, por 0,7 centavo de dólar e 1,5 s. A pergunta com o plano inteiro custava 4,3.
# A dotação, em 70 compras e seis rodadas: em primeiro de 31 a 34 e entre as 3 de 44 a 47 com o modelo pequeno, por 0,06 centavo. O maior dava 34 e 45, por 0,43, e o pedido passava de 1 centavo.
MODELOS = {"plano": "claude-sonnet-5-6", "dotacao": "claude-haiku-5-5"}
ESFORCOS = {"plano": "low"}               # nas 66 compras da medida, o esforço baixo acerta o mesmo que o médio, em 1,5 segundo no lugar de 2,1, e custa menos


def _campo(id_: str, rotulo: str, valor: Any, extra: str = "") -> str:
    return f'<div class="br-input"><label for="{id_}">{_e(rotulo)}</label><input id="{id_}" name="{id_}" type="text" value="{_e("" if valor is None else valor)}"{extra}></div>'


def _de_onde(um: dict | None) -> str:
    return f'<p class="ajuda" data-de-onde>{_e(um["origem"])}</p>' if um else ""


def _nome_da_parte(nome: str, um: dict | None) -> str:
    """O título da parte, com a palavra sugerida ao lado até alguém confirmar."""
    return f"<legend>{_e(nome)}{'' if not um or um.get('confirmado') else SUGERIDA}</legend>"


def _opcao(nome: str, valor: str, rotulo: str, marcada: bool, n: int, codigo: str = "") -> str:
    em_baixo = f'<span class="codigo">{_e(codigo)}</span>' if codigo else ""
    return (f'<div class="br-radio"><input id="{nome}-{n}" name="{nome}" type="radio" value="{_e(valor)}"{" checked" if marcada else ""}>'
            f'<label for="{nome}-{n}">{_e(rotulo)}{em_baixo}</label></div>')


def _escolha(nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str) -> str:
    ditas = "".join(f'<option value="{_e(v)}"{" selected" if v == atual else ""}>{_e(r)}</option>' for v, r in opcoes)
    return f'<div class="br-select-nativo"><label for="{nome}">{rotulo}</label><select id="{nome}" name="{nome}">{ditas}</select></div>'


def _campo_do_dia(dia: str) -> str:
    """O dia como se escreve aqui, 31/12/2026, em qualquer computador. O campo de data do Chrome segue a língua da máquina, e na de inglês mostrava 03/27/2027. A tela.js põe as barras."""
    br = re.sub(r"^(\d{4})-(\d{2})-(\d{2})$", r"\3/\2/\1", dia)
    return (f'<div class="br-input"><label for="data">Dia em que a contratação precisa estar pronta</label><input id="data" name="data" type="text" value="{_e(br)}" inputmode="numeric" maxlength="10" '
            f'placeholder="dd/mm/aaaa" required data-dia data-erro="{_e(visual.ESCREVA_O_DIA)}"></div>')


def _em_iso(dia: str) -> str:
    """31/12/2026 vira 2026-12-31, que é como o banco guarda. O que não é data segue como veio, e a conferência recusa."""
    escrito = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", dia.strip())
    return f"{escrito[3]}-{escrito[2]:0>2}-{escrito[1]:0>2}" if escrito else dia


DA_PAGINA = re.compile(r"motivo|data|prioridade|vinculo|endereco|partes|cada_dias|prazo_dias|prazo_uteis|(plano|dotacao)(_outra)?|v\d{1,9}([nq]\d{1,2})?|medida_" + CHAVE_DA_MEDIDA)


def para_o_rascunho(campos: dict[str, str]) -> dict[str, str]:
    """Só os campos desta página. O token, a ação e o que alguém mandar por fora dela não entram no rascunho."""
    return {k: v for k, v in campos.items() if DA_PAGINA.fullmatch(k)}


def com_o_rascunho(c: dict) -> dict:
    """O que a pessoa escreveu e não confirmou volta por cima da sugestão, campo a campo. A parte que ela não tocou segue com a sugestão, e o modelo ainda a troca."""
    campos = (c.get("rascunho") or {}).get("campos") or {}
    if not campos:
        return c
    enviado = do_formulario(campos)
    dela = {k: enviado["motivo"][k] for k in ("motivo", "data", "prioridade", "vinculo") if k in campos}
    if dela:
        c["pedido"]["motivo"] = {"motivo": "", "data": "", "prioridade": PRIORIDADES[1], "vinculo": "", "origem": "", **(c["pedido"]["motivo"] or {}), **dela}
    da_entrega = {k: v for k, v in enviado["entrega"].items() if k in campos}
    c["pedido"]["entrega"].update(da_entrega)
    por_item = {v["item_id"]: v["partes"] for v in enviado["variacoes"]}
    for v in c["pedido"]["variacoes"]:
        v["partes"] = por_item.get(v["item_id"], v["partes"])
    com_as_respostas(c, enviado)
    c["enviado"] = {k: campos[k] for k in ("plano", "plano_outra", "dotacao", "dotacao_outra") if k in campos}
    tocou = {"motivo": dela, "entrega": da_entrega, "variacao": por_item, "preco": enviado.get("precos"), **{n: n in campos or f"{n}_outra" in campos for n in ("plano", "dotacao")}}
    c["mexeu"] = " ".join(nome for nome, tem in tocou.items() if tem)
    c["perguntas"] = {k: p for k, p in c["perguntas"].items() if not tocou.get(k)}
    return c


def _frase_do_rascunho(c: dict) -> str:
    r = c.get("rascunho") or {}
    if not r.get("campos") or not c.get("mexeu") or c.get("recusada"):
        return ""
    outra = " Outra pessoa confirmou este pedido, e confirmar agora troca o que ela gravou." if any(nome in r.get("de_outra", ()) for nome in c["mexeu"].split()) else ""
    return f'<p class="explica" role="status" data-rascunho>O que você escreveu está de volta, e ainda não foi confirmado.{outra}</p>'


PERGUNTA_DO_MOTIVO = ('<p class="ajuda" data-falta-o-porque><strong>Para que a secretaria vai usar, e o que aconteceu para precisar agora?</strong> Pode ser algo que quebrou, um contrato que acabou ou uma ordem da '
                      'Justiça. Escreva no fim do texto. Sem isso, o documento do pedido mostra a falta e não sai em PDF.</p>')


def bloco_do_motivo(c: dict) -> str:
    """O que o documento de formalização da demanda pede além do pedido: o motivo, a data, a prioridade e a ligação com outro pedido."""
    m = c["pedido"]["motivo"] or {"motivo": "", "data": "", "prioridade": PRIORIDADES[1], "vinculo": "", "origem": ""}
    outros = [("", "Não depende"), *((o["referencia"], f'{o["referencia"]}: {o["itens"]}') for o in c.get("outros_pedidos", []))]
    return (f'<fieldset data-assunto="motivo"><legend>Por que e para quando</legend>{_de_onde(m)}{PERGUNTA_DO_MOTIVO if m.get("falta_o_porque") else ""}<div class="br-textarea"><label for="motivo">Por que a secretaria precisa desta compra</label>'
            f'<textarea id="motivo" name="motivo" rows="4" maxlength="1000" required>{_e(m["motivo"])}</textarea></div>{_campo_do_dia(m["data"])}'
            f'{_escolha("prioridade", "Prioridade", [(p, p.capitalize()) for p in PRIORIDADES], m["prioridade"])}'
            f'{_escolha("vinculo", "Esta compra depende de outro pedido", outros, m["vinculo"])}</fieldset>')


def _da_pessoa(c: dict, nome: str, sugerida: str) -> tuple[str, str]:
    """A opção marcada e o que está escrito no campo "outra": a sugestão, ou o que a pessoa enviou quando a página foi recusada."""
    enviado = c.get("enviado") or {}
    return enviado.get(nome) or sugerida, enviado.get(f"{nome}_outra", "")


def _ainda_na_lista(qual: str, escrito: str, da_lista: list[str]) -> tuple[str, str]:
    """A lista pode ter mudado entre a página que a pessoa viu e a que volta recusada. A escolha dela que saiu da lista fica no campo "outra", em vez de sumir."""
    return (qual, escrito) if qual in ("", "outra", *da_lista) else ("outra", qual)


def _valor_e_dia(l: dict) -> str:
    """O que separa duas linhas com o mesmo nome, e o aviso na de outra secretaria."""
    dia = str(l.get("data") or "")[:10]
    ditos = ", ".join(p for p in (visual.reais(Decimal(str(l["valor"]))) if l.get("valor") else "", f"para {visual.data_br(date.fromisoformat(dia))}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia) else "") if p)
    return ". ".join(p for p in ("Esta linha é de outra secretaria" if l.get("de_outra") else "", ditos) if p)


def bloco_do_plano(c: dict) -> str:
    atual = c["pedido"]["linha_do_plano"] or {"fora_do_plano": True, "origem": "", "texto": ""}
    sem_linha = bool(atual.get("fora_do_plano") or atual.get("a_escolher"))
    linhas = list({l["numero"]: l for l in ([] if sem_linha else [atual]) + c["opcoes"].get("plano", [])}.values())      # a que a pessoa escolheu na lista não aparece duas vezes
    sugerida = "" if atual.get("a_escolher") else "fora" if sem_linha else str(atual["numero"])
    qual, escrito = _ainda_na_lista(*_da_pessoa(c, "plano", sugerida), ["fora", *(str(l["numero"]) for l in linhas)])
    dita = lambda l: f'Linha {l["numero"]}: {(l["classe"] or "").capitalize()}. {l["secretaria"] or SEM_SECRETARIA.capitalize()}'
    opcoes = "".join(_opcao("plano", str(l["numero"]), dita(l), str(l["numero"]) == qual, n if n < 8 else n + 2, _valor_e_dia(l)) for n, l in enumerate(linhas))      # o 8 e o 9 são da outra linha e da compra fora do plano
    fora = _opcao("plano", "fora", "A compra não está no plano, e falta a aprovação do secretário de Planejamento", qual == "fora", 9)
    antes, depois = (fora, "") if atual.get("fora_do_plano") or atual.get("de_outra") and atual.get("a_escolher") else ("", fora)       # a linha de outra secretaria nunca é a primeira da lista
    return (f'<fieldset data-assunto="plano">{_nome_da_parte("Linha do plano anual de contratações", None if atual.get("a_escolher") else c["pedido"]["linha_do_plano"])}{_de_onde(atual)}{antes}{opcoes}'
            f'{_opcao("plano", "outra", "Outra linha do plano", qual == "outra", 8)}{_campo("plano_outra", "Número da outra linha", escrito, " inputmode=numeric size=6")}{depois}</fieldset>')


def bloco_da_dotacao(c: dict) -> str:
    atual = c["pedido"]["dotacao"] or {"codigo": "", "origem": ""}
    linhas = ([atual] if atual.get("codigo") else []) + c["opcoes"].get("dotacao", [])
    sugerida = "registro" if atual.get("registro_de_precos") else atual.get("codigo") or ("" if linhas else "outra")
    qual, escrito = _ainda_na_lista(*_da_pessoa(c, "dotacao", sugerida), ["registro", *(d["codigo"] for d in linhas)])
    dita = lambda d: ". ".join(p[:1].upper() + p[1:] for p in (d.get("nome_da_acao"), d.get("natureza")) if p) or "Dotação"
    opcoes = "".join(_opcao("dotacao", d["codigo"], dita(d), d["codigo"] == qual, n, d["codigo"]) for n, d in enumerate(linhas))
    return (f'<fieldset data-assunto="dotacao">{_nome_da_parte("Dotação orçamentária", atual if linhas or atual.get("registro_de_precos") else None)}{_de_onde(atual)}<p class="ajuda">A CCOAF confirma depois se há dinheiro.</p>{opcoes}'
            f'{_opcao("dotacao", "outra", "Outra dotação", qual == "outra", 8)}{_campo("dotacao_outra", "Código da outra dotação", escrito, " maxlength=200")}'
            f'{_opcao("dotacao", "registro", "É registro de preços, e a dotação fica para cada contrato", qual == "registro", 9)}</fieldset>')


def _bloco_da_entrega(e: dict, opcoes: list[str]) -> str:
    nomes = (("Onde e quando o serviço será feito", "Endereço do serviço", "Em quantas etapas (1 é de uma vez)", "Prazo para começar cada etapa, em dias") if e.get("servico")
             else ("Entrega", "Endereço da entrega", "Em quantas entregas (1 é de uma vez)", "Prazo de cada entrega, em dias"))
    lista = ('<div class="enderecos" data-enderecos hidden><p class="ajuda">Outros endereços desta secretaria:</p>' + "".join(f'<button class="br-button" type="button" data-endereco>{_e(o)}</button>' for o in opcoes) + "</div>"
             if opcoes else "")
    intervalos = "".join(f'<option value="{v}"{" selected" if str(e.get("cada_dias") or "30") == v else ""}>{_e(r)}</option>' for v, r in INTERVALOS)
    return (f'<fieldset data-assunto="entrega"><legend>{nomes[0]}</legend>{_de_onde(e)}<div class="br-textarea"><label for="endereco">{nomes[1]}</label>'
            f'<textarea id="endereco" name="endereco" rows="3" maxlength="300" required>{_e(e["endereco"])}</textarea></div>{lista}{_campo("partes", nomes[2], e["partes"], " inputmode=numeric size=4 required")}'
            f'<div class="br-select-nativo"><label for="cada_dias">Se for mais de uma, de quanto em quanto tempo</label><select id="cada_dias" name="cada_dias">{intervalos}</select></div>'
            f'{_campo("prazo_dias", nomes[3], e["prazo_dias"], " inputmode=numeric size=4 required")}'
            f'<div class="br-checkbox"><input id="prazo_uteis" name="prazo_uteis" type="checkbox" value="1"{" checked" if e.get("prazo_uteis") else ""}>'
            '<label for="prazo_uteis">Contar só os dias úteis</label></div></fieldset>')


def _bloco_da_variacao(v: dict, item: dict) -> str:
    total = visual_numero(item["quantidade"])
    linhas = "".join(
        f'<tr><td><label class="sr-only" for="v{v["item_id"]}n{k}">Nome {k + 1}</label><input id="v{v["item_id"]}n{k}" name="v{v["item_id"]}n{k}" type="text" maxlength="40" value="{_e(p["nome"])}"></td>'
        f'<td><label class="sr-only" for="v{v["item_id"]}q{k}">Quantidade {k + 1}</label><input id="v{v["item_id"]}q{k}" name="v{v["item_id"]}q{k}" type="text" inputmode="decimal" size="8" '
        f'value="{_e(str(p["quantidade"]).replace(".", ","))}" data-parte></td></tr>'
        for k, p in enumerate((v["partes"] + [{"nome": "", "quantidade": ""}] * LINHAS_LIVRES)[:MAXIMO_DE_TAMANHOS]))
    return (f'<fieldset data-assunto="variacao" data-total="{_e(total)}"><legend>{_e(item["texto"][:1].upper() + item["texto"][1:80])}: quantos de cada {_e(v["nome"])}</legend>{_de_onde(v)}'
            f'<input type="hidden" name="v{v["item_id"]}" value="{_e(v["nome"])}"><table><thead><tr><th scope="col">{_e(v["nome"].capitalize())}</th><th scope="col">Quantidade</th></tr></thead>'
            f'<tbody>{linhas}</tbody></table><p class="ajuda" role="status" data-soma>O total tem de dar {_e(total)}. Se este item não varia, deixe as quantidades em branco.</p></fieldset>')


def visual_numero(quantidade: Any) -> str:
    texto = str(quantidade)
    return (texto.rstrip("0").rstrip(".") if "." in texto else texto).replace(".", ",")


def pagina(*, base: str, cascata: dict, compra: dict, c: dict, erro: str = "", aviso: str = "") -> str:
    itens = {i["id"]: i for i in c["itens"]}
    numero, perguntar = compra["processo"]["id"], tc._se(" ".join(c["perguntas"]), ' data-perguntar="', '"') + tc._se(c.get("mexeu", ""), ' data-mexeu="', '"')
    # o aviso fica no alto, antes dos campos, até a pessoa fechar: no canto da janela ele cobria um campo (compra.js e compra.css)
    no_alto = '<div class="lugar-do-aviso" data-lugar-do-aviso>' + visual.aviso_certo(aviso, tira="feito").replace("<div ", '<div data-tempo="86400000" ', 1) + "</div>" if aviso else ""
    recusada, de_quem = tc._se("sim" if c.get("recusada") else "", ' data-recusada="', '"'), cascata["usuario"].get("id") or ""
    frase, visto = _frase_do_rascunho(c), c.get("visto")
    # a última linha gravada que ela viu volta junto do que ela escreveu. O pacote de interface não guarda campo do tipo hidden, e por isso este é de texto, escondido.
    # Quando a frase do alto já avisou da colega, vale o número novo, e o aviso é um só
    viu = "" if visto is None else f'<input type="{"hidden" if "Outra pessoa" in frase else "text"}" hidden name="visto" value="{_e(visto)}">'
    corpo = (f'{no_alto}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>Complete o pedido</h1></div>'
             '<p class="sub">O sistema já preencheu o que pôde com a melhor sugestão. Confira, troque o que estiver errado e confirme.</p>'
             f'{frase}<form id="completar-{numero}" class="filtros completar" data-de-quem="{_e(de_quem)}"{recusada} method="post" action="{_e(base)}{ROTA}" autocomplete="off" data-completar{perguntar}{"" if c["preco"]["prontas"] else " data-medidas"}>'
             f'{tc.escondidos(cascata, compra, "")}{viu}{bloco_do_motivo(c)}{_bloco_da_entrega(c["pedido"]["entrega"], c["opcoes"].get("entrega", []))}'
             f'{"".join(_bloco_da_variacao(v, itens[v["item_id"]]) for v in c["pedido"]["variacoes"] if v["item_id"] in itens)}{bloco_do_plano(c)}{bloco_da_dotacao(c)}{bloco_do_preco(c["preco"])}'
             '<p class="explica" role="status" data-estado></p><div class="acoes"><button class="br-button primary" type="submit" name="acao" value="confirmar">Confirmar e seguir</button>'
             f'<a class="br-button secondary" href="{tc.endereco(base, tc.COMPRA, numero)}">Deixar para depois</a></div></form>')
    return tc.moldura("Complete o pedido", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def pagina_fechada(*, base: str, cascata: dict, compra: dict) -> str:
    """Depois do estudo aprovado nada daqui se grava. A página dizia isso só no fim, com o formulário inteiro já preenchido de novo pela pessoa (31/12/2026)."""
    s, numero = tc.etapas.situar(compra), compra["processo"]["id"]
    corpo = ('<div class="cabeca-compra"><h1>Complete o pedido</h1></div>' + tc.recado("info", "Os dados deste pedido não mudam mais.", f'A compra está na etapa {s["numero"]} de 9: {_e(s["nome"])}.')
             + tc._o_que_completa(base, cascata, compra, s) + f'<div class="acoes"><a class="br-button primary" href="{tc.endereco(base, tc.COMPRA, numero)}">Voltar para a compra</a>'
             f'<a class="br-button secondary" href="{tc.endereco(base, tc.DOCUMENTO, numero, tipo="pedido")}">Ver o documento do pedido</a></div>')
    return tc.moldura("Complete o pedido", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def do_formulario(campos: dict[str, str]) -> dict[str, Any]:
    """O que a pessoa enviou, no formato de complemento_do_pedido.confirmar."""
    variacoes = []
    for nome, valor in campos.items():
        if (achado := re.fullmatch(r"v(\d{1,9})", nome)) and valor in NOMES_DA_VARIACAO:
            partes = [{"nome": campos.get(f"{nome}n{k}", ""), "quantidade": campos.get(f"{nome}q{k}", "")} for k in range(MAXIMO_DE_TAMANHOS)]
            variacoes.append({"item_id": int(achado.group(1)), "nome": valor, "partes": [p for p in partes if p["nome"] or p["quantidade"]]})
    plano, dotacao = campos.get("plano", ""), campos.get("dotacao", "")
    precos = {nome[7:]: valor for nome, valor in campos.items() if nome.startswith("medida_") and re.fullmatch(CHAVE_DA_MEDIDA, nome[7:])}
    visto = {"visto": int(campos["visto"])} if re.fullmatch(r"\d{1,12}", campos.get("visto", "")) else {}
    return {**({"precos": precos} if precos else {}), **visto, "motivo": {**{k: campos.get(k, "") for k in ("motivo", "prioridade", "vinculo")}, "data": _em_iso(campos.get("data", ""))}, "entrega": {"endereco": campos.get("endereco", ""), "partes": campos.get("partes", ""), "cada_dias": campos.get("cada_dias", ""), "prazo_dias": campos.get("prazo_dias", ""),
                        "prazo_uteis": campos.get("prazo_uteis") == "1"}, "variacoes": variacoes,
            "plano": {"depois": True} if campos.get("plano_depois") == "1" or not plano else {"fora_do_plano": True} if plano == "fora" else {"numero": campos.get("plano_outra", "") if plano == "outra" else plano},
            "dotacao": {"registro_de_precos": True} if dotacao == "registro" else {"codigo": campos.get("dotacao_outra", "") if dotacao == "outra" else dotacao}}


def com_o_digitado(c: dict, enviado: dict[str, Any]) -> dict:
    """A página recusada volta com o que a pessoa escreveu e com as opções que ela marcou, e o que o modelo responder depois não troca nada disso (data-mexeu, no compra.js).
    Só a linha do plano que ela ainda não tinha visto continua chegando."""
    depois = bool(enviado["plano"].get("depois"))
    c["mexeu"], c["perguntas"] = "motivo dotacao" + ("" if depois else " plano"), {k: p for k, p in c["perguntas"].items() if k == "plano" and depois}
    if c["pedido"]["motivo"]:
        c["pedido"]["motivo"].update(enviado["motivo"])
    c["pedido"]["entrega"].update(enviado["entrega"])
    com_as_respostas(c, enviado)
    por_item = {v["item_id"]: v["partes"] for v in enviado["variacoes"]}
    for v in c["pedido"]["variacoes"]:
        v["partes"] = por_item.get(v["item_id"], v["partes"])
    return c


def recusado(c: dict, campos: dict[str, str]) -> dict:
    """O complemento para a página que volta recusada, com o que a pessoa enviou no formulário."""
    enviado = do_formulario(campos)
    c["recusada"] = True
    com_o_digitado(c, enviado)["enviado"] = {k: campos.get(k, "") for k in (*(() if enviado["plano"].get("depois") else ("plano", "plano_outra")), "dotacao", "dotacao_outra")}
    return c


def com_as_respostas(c: dict, enviado: dict[str, Any]) -> None:
    for q in c["preco"]["perguntas"]:
        q["resposta"] = enviado.get("precos", {}).get(q["chave"], q["resposta"])


def _depois_de_confirmar(cascata: dict, compra: dict, enviado: dict[str, Any]) -> str:
    """Sem pergunta do preço à espera de resposta, quem confirma vai direto escolher o modelo (27/12/2026). Quem confirma antes de a pesquisa das medidas terminar também vai na hora: a pergunta
    que ela trouxer fica na página da compra. Param nela quem tem pergunta que não estava na tela e quem voltou só para mudar um dado, com o modelo já escolhido."""
    preco, s = compra.get("preco") or {"prontas": True, "perguntas": [], "vistas": False}, etapas.situar(compra)
    sem_pergunta = not preco["perguntas"] or preco["vistas"] or bool(enviado.get("precos"))
    return tc.MODELO if sem_pergunta and s["momento"] == "escolher" and etapas.e_a_vez_de(cascata["usuario"], compra, s) else tc.COMPRA


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    numero = tc.numero_da_compra(campos if metodo == "POST" else consulta)
    if metodo == "POST" and campos.get("acao") == "rascunho":                 # uma chamada só ao banco: a página grava sozinha enquanto a pessoa escreve
        guardou = numero is not None and not fonte.guardar_rascunho(usuario_id, numero, para_o_rascunho(campos), int(campos["chegou"])).get("recusado")
        return tela._resposta(200 if guardou else 404, "")
    cascata = ler_cascata()
    compra = fonte.compra(usuario_id, numero) if numero is not None else None
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    if metodo == "GET" and not ainda_muda(compra["processo"]["etapa"]):
        return tela._resposta(200, pagina_fechada(base=base, cascata=cascata, compra=compra))
    if metodo == "POST" and campos.get("acao") == "medidas":
        preco = fonte.medidas_do_preco(usuario_id, numero)                   # 202 enquanto a pesquisa do objeto não termina: a página pergunta de novo
        return tela._resposta(200 if preco["prontas"] else 202, bloco_do_preco(preco))
    if metodo == "POST" and campos.get("acao") == "linha":                    # 202 enquanto o modelo pode responder: a página da compra pergunta de novo
        falta = compra.get("plano")
        return tela._resposta(202 if falta and falta["esperando"] else 200, tc.linha_escolhida(compra) if falta else "")
    if metodo == "POST" and campos.get("acao") == "plano":
        retorno = fonte.confirmar_linha(usuario_id, numero, do_formulario(campos)["plano"])
        if not retorno.get("recusado"):
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=plano")
        if compra.get("plano"):
            compra["plano"]["enviado"] = {k: campos.get(k, "") for k in ("plano", "plano_outra")}
        return tela._resposta(400, tc.pagina(base=base, cascata=cascata, compra=compra, consulta={}, erro="Nada foi gravado: " + retorno["recusado"] + "."))
    c, erro = None, ""                                                      # montar as sugestões é a parte cara, e quem confirmou não volta a esta página
    if metodo == "POST" and campos.get("acao") == "modelo":
        c = fonte.complemento(usuario_id, numero)
        if c["perguntas"] and (respostas := tela.perguntar_ao_modelo({k: {**p, "modelo": MODELOS[k], "esforco": ESFORCOS.get(k, "medium")} for k, p in c["perguntas"].items()})):
            c = fonte.o_modelo_disse(usuario_id, numero, respostas)
        return tela._resposta(200, bloco_do_motivo(c) + bloco_do_plano(c) + bloco_da_dotacao(c))
    if metodo == "POST" and campos.get("acao") == "precos":                   # as perguntas que chegaram depois, respondidas na página da compra
        enviado = do_formulario(campos)
        retorno = fonte.responder_medidas(usuario_id, numero, enviado.get("precos", {}))
        if not retorno.get("recusado"):
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=precos")
        erro = "Nada foi gravado: " + retorno["recusado"] + "."
        com_as_respostas(c := fonte.complemento(usuario_id, numero), enviado)
    elif metodo == "POST":
        enviado = do_formulario(campos)
        retorno = fonte.confirmar_complemento(usuario_id, numero, enviado)
        if not retorno.get("recusado"):
            feito = "guardado" if enviado["plano"].get("depois") else "completo"
            return tela._redireciona(base, f"{_depois_de_confirmar(cascata, compra, enviado)}?processo={numero}&feito={feito}")
        c = fonte.complemento(usuario_id, numero)
        fonte.guardar_rascunho(usuario_id, numero, {k: v for k, v in para_o_rascunho({"prazo_uteis": "0", **campos}).items() if not (enviado["plano"].get("depois") and k.startswith("plano"))},
                               int(campos["chegou"]))                         # a caixa desmarcada não vem no envio, e o rascunho a guarda como desmarcada
        erro, c = "Nada foi gravado: " + retorno["recusado"] + ".", recusado(c, campos)
    if not erro:
        c = com_o_rascunho(fonte.complemento(usuario_id, numero))
    aviso = tc.AVISOS["aberta"].format(compra["processo"]["referencia"]) if consulta.get("feito") == "aberta" and not erro else ""
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, c=c, erro=erro, aviso=aviso))
