"""Complete o pedido: o motivo, a entrega, os tamanhos, o plano anual e a verba, numa página só, que abre logo depois de Abrir pedido (27/12/2026).

Entrada: o que complemento_do_pedido.ler devolve, com cada campo já preenchido pela melhor sugestão. Processamento: a página abre na hora, e o compra.js pede ao modelo, sem
travar a pessoa, a ordem das três opções da verba (acao=modelo), que voltam no lugar das primeiras. O motivo é um clique no que aconteceu, e o programa escreve a frase dos documentos, que a pessoa pode mudar (01/01/2027). O plano anual é uma pergunta de sim ou não.
A verba é um campo só (31/12/2026): a primeira tem três opções, e as outras a pessoa acha na lista da lei do orçamento, que vem na página e se filtra ali mesmo. Depois do estudo aprovado, a verba
ainda muda, na mesma rota com so=verba, e todos os documentos leem dali. O endereço da entrega e o motivo mudam até a compra ficar pronta para publicar (contato/endereco_e_motivo.py), e o que ninguém preencheu continua aberto. O plano anual chega com o número do item: a página procura a demanda que a pessoa digita (acao=demanda) ou mostra os lugares possíveis (contato/demanda_no_plano.py).
Saída: a pessoa confere, troca o que estiver errado e confirma tudo num botão. O campo recusado volta com o que ela digitou e com a frase do que falta.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any

from contato import etapas_da_compra as etapas
from contato import complemento_do_pedido, demanda_no_plano, falta_no_pedido, fonte_do_dinheiro, modelo_em_tres, tela_de_quem_pede, verba_da_compra
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.complemento_do_pedido import (
    ACONTECEU,
    LETRAS_DO_MOTIVO,
    LETRAS_DO_OUTRO,
    MAXIMO_DE_TAMANHOS,
    NOMES_DA_VARIACAO,
    PRIORIDADES,
    QUANTAS_OPCOES,
    SEM_IA,
    ainda_muda,
    frases_prontas,
    motivo_da_pessoa,
)
from contato.tela_visual import _e

ROTA = "/completar"
FRASES_DE_ANTES = re.compile(r"^A ação da lei do orçamento fala do mesmo assunto do pedido\.| A lei de \d{4} ainda não está no sistema, e o código é o de \d{4}\.|^O texto diz só o que está no pedido\. ")          # estão gravadas na origem da sugestão e não aparecem: a primeira desde 02/01/2027 (Decisão 416), e as outras desde 01/01/2027
INTERVALOS = (("7", "toda semana"), ("15", "a cada 15 dias"), ("30", "todo mês"), ("60", "a cada 2 meses"), ("90", "a cada 3 meses"), ("180", "a cada 6 meses"))
SUGERIDA = ' <span class="br-tag sit info">Sugestão</span>'
FORA_DA_LEI = "Este código não está na lei do orçamento que o sistema tem. Confira os números e escolha a fonte do dinheiro."
LINHAS_LIVRES = 2                         # linhas vazias depois dos tamanhos sugeridos
# A dotação, em 70 compras e seis rodadas: em primeiro de 31 a 34 e entre as 3 de 44 a 47 com o modelo pequeno, por 0,06 centavo. O maior dava 34 e 45, por 0,43, e o pedido passava de 1 centavo.
MODELOS = {"dotacao": "claude-haiku-5-5"}
CHAVE_DA_MEDIDA = r"[a-z0-9_]{1,80}"          # a resposta das perguntas do preço, que só chega da página aberta antes de 01/01/2027


def _campo(id_: str, rotulo: str, valor: Any, extra: str = "") -> str:
    return f'<div class="br-input"><label for="{id_}">{_e(rotulo)}</label><input id="{id_}" name="{id_}" type="text" value="{_e("" if valor is None else valor)}"{extra}></div>'


def _de_onde(um: dict | None) -> str:
    return tc._se(_e(FRASES_DE_ANTES.sub("", um["origem"]).split(SEM_IA)[0].strip()), '<p class="ajuda" data-de-onde>', "</p>") + _do_orcamento(um) if um else ""


def _do_orcamento(um: dict) -> str:
    """Na parte da dotação, o que dizer do orçamento de onde o código saiu, refeito a cada abertura: o que fica gravado é o código, e a lei pode ter saído depois. A segunda frase só aparece quando a
    pessoa escreve um código que é da lei anterior (data-de-antes, no compra.js)."""
    if not {"codigo", "registro_de_precos"} & um.keys():
        return ""
    from datetime import date

    from contato import db, orcamento_da_prefeitura
    ano = complemento_do_pedido.ano_da_compra(date.fromisoformat(db.agora_iso()[:10]))
    dito, saiu = orcamento_da_prefeitura.aviso_da_verba([v.get("codigo") or "" for v in um.get("verbas") or [um]], ano), " ".join(sorted(orcamento_da_prefeitura.so_de_antes(ano)[1]))
    return (tc._se(_e(dito), '<p class="ajuda" data-do-orcamento>', "</p>")
            + tc._se(saiu, f'<span class="ajuda" role="status" data-frase="{_e(orcamento_da_prefeitura.frase_do_antigo(ano) if saiu else "")}" data-de-antes="', '"></span>'))


def _nome_da_parte(nome: str, um: dict | None) -> str:
    """O título da parte, com a palavra sugerida ao lado até alguém confirmar."""
    return f"<legend>{_e(nome)}{'' if not um or um.get('confirmado') else SUGERIDA}</legend>"


def _opcao(nome: str, valor: str, rotulo: str, marcada: bool, n: int, codigo: str = "", exige: str = "") -> str:
    em_baixo = f'<span class="codigo">{_e(codigo)}</span>' if codigo else ""
    pede = f' required data-falta="{_e(exige)}"' if exige else ""
    return (f'<div class="br-radio"><input id="{nome}-{n}" name="{nome}" type="radio" value="{_e(valor)}"{" checked" if marcada else ""}{pede}>'
            f'<label for="{nome}-{n}">{_e(rotulo)}{em_baixo}</label></div>')


def _escolha(nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str) -> str:
    ditas = "".join(f'<option value="{_e(v)}"{" selected" if v == atual else ""}>{_e(r)}</option>' for v, r in opcoes)
    return f'<div class="br-select-nativo"><label for="{nome}">{rotulo}</label><select id="{nome}" name="{nome}">{ditas}</select></div>'


def _campo_do_dia(dia: str) -> str:
    """O dia como se escreve aqui, 31/12/2026, em qualquer computador. O campo de data do Chrome segue a língua da máquina, e na de inglês mostrava 03/27/2027. A tela.js põe as barras."""
    br = re.sub(r"^(\d{4})-(\d{2})-(\d{2})$", r"\3/\2/\1", dia)
    return (f'<div class="br-input"><label for="data">Dia em que a contratação precisa estar pronta</label><input id="data" name="data" type="text" value="{_e(br)}" inputmode="numeric" maxlength="10" '
            f'placeholder="dd/mm/aaaa" data-dia data-erro="{_e(visual.ESCREVA_O_DIA)}"></div>')


def _em_iso(dia: str) -> str:
    """31/12/2026 vira 2026-12-31, que é como o banco guarda. O que não é data segue como veio, e a conferência recusa."""
    escrito = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", dia.strip())
    return f"{escrito[3]}-{escrito[2]:0>2}-{escrito[1]:0>2}" if escrito else dia


DO_MOTIVO = ("motivo", "aconteceu", "outro", "data", "prioridade", "vinculo")
DA_PAGINA = re.compile("|".join(DO_MOTIVO) + r"|quem_pede(_nome|_cargo|_matricula)?|endereco|partes|cada_dias|prazo_dias|prazo_uteis|plano|demanda|dotacao(_mais|_outra)?|modelo_da_compra|v\d{1,9}(ok|pede|[nq]\d{1,2})?")


DA_VERBA = ("dotacao", "dotacao_mais", "dotacao_outra")          # a opção marcada, as acrescentadas, e o código escrito na página de antes de 31/12/2026
NOMES_DO_ENVIO = ("plano", "demanda", *DA_VERBA, *tela_de_quem_pede.DO_ENVIO)


def para_o_rascunho(campos: dict[str, str]) -> dict[str, str]:
    """Só os campos desta página. O token, a ação e o que alguém mandar por fora dela não entram no rascunho."""
    return {k: v for k, v in campos.items() if DA_PAGINA.fullmatch(k)}


def _a_entrega(c: dict) -> dict:
    """A entrega do pedido, para ler e para mudar. Vazia quando ninguém a gravou ainda, como na compra que recebeu a verba antes de a página do pedido abrir."""
    c["pedido"]["entrega"] = c["pedido"]["entrega"] or {"endereco": "", "partes": "", "prazo_dias": "", "prazo_uteis": True, "origem": ""}
    return c["pedido"]["entrega"]


def com_o_rascunho(c: dict) -> dict:
    """O que a pessoa escreveu e não confirmou volta por cima da sugestão, campo a campo. A parte que ela não tocou segue com a sugestão, e o modelo ainda a troca."""
    campos = (c.get("rascunho") or {}).get("campos") or {}
    if not campos:
        return c
    enviado = do_formulario(campos)
    dela = {k: enviado["motivo"][k] for k in DO_MOTIVO if k in campos}
    if dela:
        com_o_motivo_dela(c, dela)
    da_entrega = {k: v for k, v in enviado["entrega"].items() if k in campos}
    _a_entrega(c).update(da_entrega)
    por_item = _com_os_tamanhos_dela(c, enviado)
    c["enviado"] = {k: campos[k] for k in NOMES_DO_ENVIO if k in campos}
    tocou = {"motivo": dela, "entrega": da_entrega, "variacao": por_item, "plano": "plano" in campos or "demanda" in campos, "dotacao": any(k in campos for k in DA_VERBA), "quem-pede": any(k in campos for k in tela_de_quem_pede.DO_ENVIO), "modelo-da-compra": campos.get(modelo_em_tres.CAMPO)}
    c["modelo_marcado"] = campos.get(modelo_em_tres.CAMPO, "")
    c["mexeu"] = " ".join(nome for nome, tem in tocou.items() if tem)
    c["perguntas"] = {k: p for k, p in c["perguntas"].items() if not tocou.get(k)}
    return c


def _frase_do_rascunho(c: dict) -> str:
    r = c.get("rascunho") or {}
    if not r.get("campos") or not c.get("mexeu") or c.get("recusada"):
        return ""
    outra = " Outra pessoa confirmou este pedido, e confirmar agora troca o que ela gravou." if any(nome in r.get("de_outra", ()) for nome in c["mexeu"].split()) else ""
    return f'<p class="explica" role="status" data-rascunho>O que você escreveu está de volta, e ainda não foi confirmado.{outra}</p>'


def _com_os_tamanhos_dela(c: dict, enviado: dict[str, Any]) -> dict[int, dict]:
    """Os tamanhos e o clique que os confirma, com o que a pessoa enviou ou deixou no rascunho."""
    por_item = {v["item_id"]: v for v in enviado["variacoes"]}
    for v in c["pedido"]["variacoes"]:
        if dela := por_item.get(v["item_id"]):
            v["partes"], v["marcado"] = dela["partes"], dela.get("confirmado", v["confirmado"])
    return por_item


def com_o_motivo_dela(c: dict, dela: dict[str, Any]) -> None:
    """O motivo com o que a pessoa enviou ou deixou no rascunho, por cima do que está gravado."""
    c["pedido"]["motivo"] = {"data": "", "origem": "", **(c["pedido"]["motivo"] or {}), **dela}


def _do_item_de_antes(c: dict, por_que: str) -> str:
    """Por que a página pergunta de novo, e o que ela escreveu para o item de antes e não volta nos campos, com o texto inteiro."""
    ditos = c.get("do_item_de_antes") or []
    lista = "".join(f'<li><strong>{_e(d["nome"])}:</strong> {_e(d["texto"])}</li>' for d in ditos)
    return por_que + (f'<div class="explica">O que você tinha escrito para o item de antes:<ul>{lista}</ul></div>' if lista else "")


def bloco_do_motivo(c: dict, com_o_dia: bool = True, faltam: list[str] | None = None, tambem: str = "", compra: dict | None = None) -> str:
    """O que o documento de formalização da demanda pede além do pedido: o motivo e a data. O clique escreve a frase, e ela aparece pronta para quem quiser mudar. O pedido de antes de 01/01/2027 já abre com o texto dele.
    A prioridade e a ligação com outro pedido só aparecem com PARA_O_GOVPLAN ligado."""
    m = c["pedido"]["motivo"] or {"data": "", "origem": ""}
    aconteceu, outro, frases = m.get("aconteceu") if m.get("aconteceu") in ACONTECEU else "", m.get("outro") or "", frases_prontas(c["secretaria"], c["itens"])
    texto = motivo_da_pessoa(m, c["secretaria"], c["itens"])
    cliques = "".join(_opcao("aconteceu", v, nome, v == aconteceu, n) for n, (v, (nome, _)) in enumerate(ACONTECEU.items(), 1))
    do_govplan = ""
    if complemento_do_pedido.PARA_O_GOVPLAN:
        outros = [("", "Não depende"), *((o["referencia"], f'{o["referencia"]}: {o["itens"]}') for o in c.get("outros_pedidos", []))]
        do_govplan = (_escolha("prioridade", "Prioridade", [(p, p.capitalize()) for p in PRIORIDADES], m.get("prioridade") or PRIORIDADES[1])
                      + _escolha("vinculo", "Esta compra depende de outro pedido", outros, m.get("vinculo") or ""))
    confira = lambda campo, escrito: tc.confira_o_texto(compra or {}, "motivo", campo, escrito, m.get("em") if m.get("confirmado") else "")          # noqa: E731
    some = lambda sim: "" if sim else " hidden"          # noqa: E731
    faltam = faltam or []
    vale = None if com_o_dia else ((compra or {}).get("pedido") or {}).get("motivo")          # o que está gravado, na página em que o motivo não pode mais ficar vazio
    gravado = {"aconteceu": vale.get("aconteceu") or "", "outro": vale.get("outro") or "", "motivo": motivo_da_pessoa(vale, c["secretaria"], c["itens"]) or frases.get(vale.get("aconteceu") or "", "")} if vale else None
    do_motivo = (f'<div class="o-que-aconteceu" role="radiogroup" aria-labelledby="o-que-aconteceu" data-frases="{_e(json.dumps(frases, ensure_ascii=False))}"><p id="o-que-aconteceu">O que aconteceu para a secretaria precisar desta compra?</p>{cliques}</div>'
                 f'<div class="br-textarea" data-a-frase{some(aconteceu in frases or (texto and not aconteceu))}><label for="motivo">A frase que vai para os documentos</label>'
                 f'<textarea id="motivo" name="motivo" rows="3" maxlength="{LETRAS_DO_MOTIVO}" aria-describedby="motivo-ajuda">{_e(texto or frases.get(aconteceu, ""))}</textarea>{confira("motivo", texto)}<p class="ajuda" role="status" data-voltou-a-frase hidden>O campo ficou vazio, e a frase pronta voltou. Confira antes de avançar.</p>'
                 '<p class="ajuda" id="motivo-ajuda">Se quiser, mude o texto. <button class="abre" type="button" data-frase-pronta hidden>Usar a frase pronta</button></p></div>'
                 f'<div class="br-input" data-o-outro{some(aconteceu == "outro")}><label for="outro">Qual é o motivo?</label><input id="outro" name="outro" type="text" value="{_e(outro)}" maxlength="{LETRAS_DO_OUTRO}">{confira("outro", outro)}</div>'
                 + (f'<div data-motivo-gravado="{_e(json.dumps(gravado, ensure_ascii=False))}">{_voltou("motivo", "o motivo de antes")}</div>' if gravado else ""))
    do_dia = f'{_campo_obrigatorio("data", _campo_do_dia(m["data"]) + ("" if m.get("confirmado") else _de_onde(m)), "data" in faltam)}{do_govplan}' if com_o_dia else tc._se(_e(tambem), "<p>", "</p>")
    return f'<fieldset data-assunto="motivo"><legend>Por que a secretaria precisa</legend>{_campo_obrigatorio("motivo", do_motivo, "motivo" in faltam)}{do_dia}</fieldset>'


def bloco_do_plano(c: dict, faltam: list[str] | None = None) -> str:
    """A pergunta chega com o item. A demanda que a pessoa digita e que é da secretaria dela é a única certeza: a pergunta diz o item, cita o plano, e o sim vem marcado. Sem ela, os lugares possíveis são opções, e
    nenhuma vem marcada. Sem lugar nenhum, a página diz que não encontrou. Nada disto usa IA."""
    plano, dito, enviado = c.get("plano") or {}, c["pedido"].get("linha_do_plano") or {}, c.get("enviado") or {}
    linhas, gravadas = plano.get("linhas") or [], dito.get("linhas") or []
    lugares = [] if linhas else [*(plano.get("possiveis") or [])]
    if gravadas and not linhas:          # o lugar que ela já confirmou continua à vista, mesmo se a busca de hoje não o traz
        lugares += [l for l in gravadas if demanda_no_plano.qual(l) not in map(demanda_no_plano.qual, lugares)]
    da_gravada = "" if not dito.get("confirmado") else "fora" if dito.get("fora_do_plano") else demanda_no_plano.qual(gravadas[0]) if gravadas and not linhas else "sim"
    marcada = enviado["plano"] if enviado.get("plano") else "sim" if linhas and "demanda" in enviado else da_gravada or ("sim" if linhas else "")
    if marcada not in ("", "fora", *map(demanda_no_plano.qual, lugares)):          # o rascunho de antes de 31/12/2026 guardava o número da linha, e quem escolheu uma linha disse que a compra está no plano
        marcada = "sim"
    opcoes = [*((demanda_no_plano.qual(l), f"Sim, no item {l['numero']}{'' if l['ano'] == plano.get('ano_do_plano') else ' do plano de ' + str(l['ano'])}: {demanda_no_plano.citacao(l)}") for l in lugares),
              ("sim", "Sim, em outro item" if lugares else "Sim"), ("fora", "Não")]
    pergunta = _e(demanda_no_plano.pergunta_da_tela(linhas))
    return ('<fieldset data-assunto="plano"><legend>Plano anual de contratações</legend>'
            + _campo("demanda", "Número da demanda (DFD) no plano, se você tiver", plano.get("escrita") or "", ' maxlength="40" autocomplete="off" placeholder="como 630/2027"')
            + f'<div class="do-plano" data-resposta-do-plano><p class="ajuda" role="status" data-recado-do-plano>{_e(demanda_no_plano.recado(plano)) if plano else ""}</p>'
            f'<div class="do-plano obrigatorio{" sem-preencher" if "plano" in (faltam or []) else ""}" data-obrigatorio="plano" data-nome="{falta_no_pedido.NOMES["plano"]}" role="radiogroup" aria-labelledby="pergunta-do-plano"><p id="pergunta-do-plano"><strong>{pergunta}</strong></p>'
            + "".join(f'<p class="citacao">{_e(demanda_no_plano.citacao(l))}</p>' for l in linhas)
            + "".join(_opcao("plano", valor, rotulo, marcada == valor, n) for n, (valor, rotulo) in enumerate(opcoes, 1))
            + '<p class="falta-aqui">Preencha este campo.</p></div></div><p class="ajuda">Fora do plano, a compra precisa da aprovação do secretário de Planejamento (Decreto 1.316/2024, artigo 14).</p></fieldset>')


def _codigos_enviados(campos: dict[str, str]) -> list[str]:
    """As verbas que o formulário traz: a opção marcada e as que a pessoa acrescentou, cada uma uma vez."""
    marcada = campos.get("dotacao", "")
    mais = [*re.findall(r"[^|]+", campos.get("dotacao_mais", "")), campos.get("dotacao_outra", "") if marcada == "outra" else ""]
    return [c for c in dict.fromkeys(("" if marcada in ("outra", "registro") else marcada, *mais)) if c]


def _nome_da_verba(v: dict) -> str:
    return verba_da_compra.nome(v) or "Dotação"


def _verba_na_tela(entrada: str, conhecidas: dict[str, dict], lei: dict[str, dict]) -> dict:
    """A verba que a pessoa escolheu, procurou ou escreveu num texto, como a linha a mostra. A que está inteira na lei do orçamento não pergunta nada. Na outra a fonte é escolhida na lista:
    o número escrito ao lado do código só vem marcado quando a lei o traz para aquele código. O outro, que pode ser fonte, aparece na lista sem marca (contato/fonte_do_dinheiro.py)."""
    escrita, escolhida = fonte_do_dinheiro.separar(entrada)
    sem, fonte, da_lei = verba_da_compra.com_a_fonte(escrita, lei, escolhida)
    outra = verba_da_compra.a_conferir(escrita, da_lei) if escolhida is None else ""
    fonte = da_lei[0] if outra and len(da_lei) == 1 else fonte          # a única da lei fica marcada à vista, com o número escrito ao lado dela na lista
    codigo = verba_da_compra.inteiro(sem, fonte)
    if not codigo or not outra and (not lei or codigo in lei):
        return {**conhecidas.get(codigo, {}), "codigo": codigo or escrita}
    nomes = next((v for c, v in lei.items() if c.startswith(f"{sem}.")), conhecidas.get(codigo, {}))
    return {**nomes, "codigo": codigo, "sem": sem, "fonte": fonte, "fontes": da_lei, "escrita": outra, "pergunta": True}


def _lista_das_fontes(v: dict) -> str:
    """As fontes oficiais, com as que a lei traz para o código no alto. A que já estava marcada e não é de nenhuma das duas listas, como 22600000, e o número que a pessoa escreveu também aparecem."""
    opcao = lambda f, nome: f'<option value="{f}"{" selected" if f == v.get("fonte") else ""}>{_e(f"{f} {nome}".strip()[:110])}</option>'          # noqa: E731
    da_lei, todas = v.get("fontes") or [], {f for uma in fonte_do_dinheiro.LISTA.values() for f, _ in uma}
    escrita = [f for f in dict.fromkeys((v.get("fonte"), v.get("escrita"))) if f and f not in da_lei and f not in todas]
    grupos = [("Na lei do orçamento, para este código", [(f, fonte_do_dinheiro.nome(f)) for f in da_lei]), ("A que você escreveu", [(f, fonte_do_dinheiro.nome(f)) for f in escrita]), *fonte_do_dinheiro.LISTA.items()]
    return '<option value="">Escolha a fonte</option>' + "".join(f'<optgroup label="{_e(nome)}">{"".join(opcao(f, n) for f, n in uma)}</optgroup>' for nome, uma in grupos if uma)


def _aviso_da_fonte(v: dict) -> str:
    if not v.get("fontes"):
        return FORA_DA_LEI
    if v.get("escrita"):
        return f"O número {v['escrita']} não está na lei do orçamento para este código. " + ("A fonte marcada é a da lei." if v["fonte"] else "Escolha a fonte na lista.")
    return "" if v["fonte"] in v["fontes"] else "Esta fonte não está na lei do orçamento para este código. Confira antes de guardar." if v["fonte"] else f"A lei do orçamento tem {len(v['fontes'])} fontes para este código."


def _resposta(v: dict) -> str:
    """O que a página manda por esta verba: o código e, na que pergunta, a fonte escolhida depois do sinal."""
    return v["sem"] + fonte_do_dinheiro.ESCOLHIDA + v["fonte"] if v.get("pergunta") else v["codigo"]


def _na_lista(v: dict) -> str:
    """Uma verba que a pessoa acrescentou, com o clique que a tira. O compra.js monta a mesma linha a partir do molde."""
    entrada, a_vista = _resposta(v), v["sem"] if v.get("pergunta") else v["codigo"]
    fonte = (f'<span class="da-fonte" data-da-fonte><span class="ajuda" data-aviso-da-fonte>{_e(_aviso_da_fonte(v))}</span><label class="br-select-nativo">Fonte do dinheiro'
             f'<select data-fonte>{_lista_das_fontes(v)}</select></label></span>') if v.get("pergunta") else ""
    return (f'<li data-verba="{_e(entrada)}"><span><span data-nome>{_e(_nome_da_verba(v))}</span><span class="codigo" data-codigo>{_e(a_vista)}</span>{fonte}</span>'
            f'<button class="br-button small" type="button" data-tira-a-verba aria-label="Tirar a verba {_e(v["codigo"])}">Tirar</button></li>')


# por que a IA não respondeu, nas palavras que o Ramon aceitou em 01/01/2027. O que não é excesso nem demora conta como serviço fora do ar, e o detalhe fica gravado no pedido
MUITA_GENTE, FORA_DO_AR, DEMOROU = "muitas pessoas usaram o sistema no mesmo minuto", "o serviço de IA está fora do ar", "a IA passou de 20 segundos sem responder"
ESPERA_FIXA_S = 30          # quando a resposta da IA não diz em quanto tempo tentar de novo


def porque_da_falha(erro: str) -> tuple[str, str]:
    """(o motivo que a pessoa lê, o motivo com o detalhe, que fica gravado no pedido)."""
    motivo = MUITA_GENTE if "HTTP 429" in erro else DEMOROU if re.search("timeout", erro, re.IGNORECASE) else FORA_DO_AR
    codigo = re.search(r"HTTP \d{3}", erro)
    detalhe = codigo[0] if codigo else "" if motivo == DEMOROU else "sem a chave" if "chave" in erro else "a resposta veio sem a ordem das verbas" if not erro else "a chamada falhou"
    return motivo, motivo + (f" ({detalhe})" if detalhe else "")


def _ha_o_que_ordenar(c: dict) -> bool:
    """Sem verba sugerida a IA não tem o que ordenar, a página já abre a busca, e a falta dela não é notícia."""
    return bool((c["pedido"].get("dotacao") or {}).get("verbas") or c["opcoes"].get("dotacao"))


def aviso_sem_ia(motivo: str = FORA_DO_AR, espera_s: int | None = None) -> str:
    """O aviso em destaque de quando a IA não ordena as verbas: a justificativa, a orientação e o botão que tenta de novo (Ramon, 01/01/2027, entrada 1409). O relógio é do compra.js."""
    espera = espera_s or ESPERA_FIXA_S
    texto = (f'Motivo: {_e(motivo)}.</span><span class="message-body"><span data-do-programa>O programa escolheu a verba que já está selecionada. Confira se é ela e siga,</span>'
             f'<span data-da-pessoa hidden>A verba que você escolheu continua selecionada. Siga,</span> ou tente de novo <span data-quando aria-live="off">em {espera} segundo{"s" if espera != 1 else ""}</span>.')
    return ('<div data-sem-ia>' + tc.recado("warning", "A IA não respondeu agora.", texto, f'<button class="br-button secondary small" type="button" data-tenta-de-novo="{espera}">Tentar de novo</button>') + "</div>")


def bloco_da_dotacao(c: dict, faltam: list[str] | None = None) -> str:
    """A verba da compra. Quem usa uma só não clica em nada: ela já vem marcada. A busca corre na lista da lei do orçamento, que está na própria página."""
    atual = c["pedido"].get("dotacao") or {}
    da_lei = {l[0]: {"codigo": l[0], "nome_da_acao": l[1], "natureza": l[2]} for l in c.get("lei") or []}
    gravadas = atual.get("verbas") or []
    conhecidas = {**da_lei, **{v["codigo"]: v for v in gravadas}}
    ja = [v for v in (_verba_na_tela(v["codigo"] if not v.get("fonte") or v["codigo"] in da_lei else f'{v["codigo"]}{fonte_do_dinheiro.ESCOLHIDA}{v["fonte"]}', conhecidas, da_lei) for v in gravadas[:1]) if not v.get("pergunta") or v["fonte"]]
    opcoes = list({verba_da_compra.escrito(d): {**d, "codigo": verba_da_compra.escrito(d)} for d in (*ja, *c["opcoes"].get("dotacao", [])) if verba_da_compra.escrito(d)}.values())[:QUANTAS_OPCOES]
    da_lista = [d["codigo"] for d in opcoes]
    enviado = c.get("enviado") or {}
    if any(k in enviado for k in DA_VERBA):
        ditas, registro = _codigos_enviados(enviado), enviado.get("dotacao") == "registro"
    else:
        ditas, registro = [f'{v["codigo"]}{fonte_do_dinheiro.ESCOLHIDA}{v["fonte"]}' if v.get("fonte") and v["codigo"] not in da_lei else v["codigo"] for v in gravadas], bool(atual.get("registro_de_precos"))
    conhecidas.update({d["codigo"]: d for d in opcoes})
    vistas = [_verba_na_tela(d, conhecidas, da_lei) for d in ditas]
    # a primeira fica marcada entre as opções, e o resto vai para a lista de baixo
    marcada = "registro" if registro else next((v["codigo"] for v in vistas if v["codigo"] in da_lista), "outra" if ditas or not opcoes or enviado.get("dotacao") == "outra" or atual.get("seguiu") else da_lista[0] if c.get("sem_ia") else "")
    mais = list({v["codigo"]: v for v in vistas if v["codigo"] != marcada}.values())
    falta_a_lei = f'<p class="ajuda" data-ano-da-lei>A lei do orçamento de {c["ano_da_compra"]} ainda não está no sistema, e os códigos são os de {c["ano_da_lei"]}.</p>' if c.get("ano_da_lei") and c["ano_da_lei"] != c["ano_da_compra"] else ""
    titulo = _nome_da_parte("Verba da compra (dotação orçamentária)", atual if (opcoes or registro) and not atual.get("seguiu") else None)
    return (f'<fieldset data-assunto="dotacao" data-da-verba>{titulo}{_de_onde(atual if atual.get("origem") and not atual.get("seguiu") else None)}{falta_a_lei}'
            f'<div class="obrigatorio{" sem-preencher" if "verba" in (faltam or []) else ""}" data-obrigatorio="verba" data-nome="{falta_no_pedido.NOMES["verba"]}">' + "".join(_opcao("dotacao", d["codigo"], _nome_da_verba(d), d["codigo"] == marcada, n, d["codigo"]) for n, d in enumerate(opcoes))
            + _opcao("dotacao", "outra", "Nenhuma destas. Procurar na lei do orçamento" if opcoes else "Procurar na lei do orçamento", marcada == "outra", 8)
            # a opção saiu da tela (Ramon, 02/01/2027, Decisão 415). Só a compra que já a tinha marcada continua a mostrá-la, para não perder a resposta
            + (_opcao("dotacao", "registro", "É registro de preços, e a dotação fica para cada contrato", marcada == "registro", 9) if registro or atual.get("registro_de_precos") else "")
            + f'<div class="mais-verbas" data-mais-verbas{" hidden" if marcada == "registro" else ""}><input type="text" hidden name="dotacao_mais" value="{_e("|".join(map(_resposta, mais)))}">'
            f'<ul class="verbas" data-lista-das-verbas aria-label="Outras verbas desta compra">{"".join(map(_na_lista, mais))}</ul>'
            f'<button class="br-button secondary small" type="button" data-procura-a-verba{" hidden" if marcada == "outra" and not mais else ""}>Acrescentar outra verba</button>'
            f'<div data-busca-da-verba{"" if marcada == "outra" and not mais else " hidden"}><div class="br-input"><label for="procura-a-verba">Procure por palavra ou por código</label>'
            f'<input id="procura-a-verba" type="text" autocomplete="off" value="{_e(c.get("procura") or "")}"></div><ul class="verbas" data-achadas role="status"></ul></div>'
            f'<template data-molde-da-verba>{_na_lista({"codigo": "", "sem": "", "fonte": "", "pergunta": True})}</template></div><p class="falta-aqui">Preencha este campo.</p></div></fieldset>')


def lista_da_lei(c: dict) -> str:
    """As verbas da secretaria na lei do orçamento, para a busca da página. Fica fora do campo, que o modelo troca quando responde. O navegador não executa este bloco, que é só dado."""
    return f'<script type="application/json" data-lei-do-orcamento>{json.dumps(c.get("lei") or [], ensure_ascii=False).replace("<", chr(92) + "u003c")}</script>'


def _voltou(de: str, dito: str) -> str:
    return f'<p class="ajuda" role="status" data-voltou-de="{de}" hidden>O campo ficou vazio, e {dito} voltou. Confira antes de continuar.</p>'


def _campo_do_endereco(rotulo: str, e: dict, opcoes: list[str], gravado: str = "") -> str:
    """`gravado` é o endereço que vale, na página em que ele não pode mais ficar vazio. Quem o apaga vê o de antes voltar, como no motivo (compra.js)."""
    lista = ('<div class="enderecos" data-enderecos hidden><p class="ajuda">Outros endereços desta secretaria:</p>' + "".join(f'<button class="br-button" type="button" data-endereco>{_e(o)}</button>' for o in opcoes) + "</div>"
             if opcoes else "")
    vale = tc._se(_e(gravado), ' data-gravado="', '"')
    return f'<div class="br-textarea"><label for="endereco">{rotulo}</label><textarea id="endereco" name="endereco" rows="3" maxlength="300"{vale}>{_e(e["endereco"])}</textarea>{_voltou("endereco", "o endereço de antes") if gravado else ""}</div>{lista}'


def _bloco_da_entrega(e: dict, opcoes: list[str], faltam: list[str] | None = None) -> str:
    nomes = (("Onde e quando o serviço será feito", "Endereço do serviço", "Em quantas etapas (1 é de uma vez)", "Prazo para começar cada etapa") if e.get("servico")
             else ("Entrega", "Endereço da entrega", "Em quantas entregas (1 é de uma vez)", "Prazo de cada entrega"))
    intervalos = "".join(f'<option value="{v}"{" selected" if str(e.get("cada_dias") or "30") == v else ""}>{_e(r)}</option>' for v, r in INTERVALOS)
    uma = not re.fullmatch(r"0*([2-9]|[1-9]\d+)", str(e["partes"]).strip())          # o campo apagado não é enviado: quem está sem JavaScript e pede várias responde na página que volta
    contados = "".join(f'<option value="{v}"{" selected" if bool(e.get("prazo_uteis")) == (v == "1") else ""}>{nome}</option>' for v, nome in (("0", "dias"), ("1", "dias úteis")))
    faltam, sugestao = faltam or [], "" if e.get("confirmado") or e.get("seguiu") or not (e["partes"] and e["prazo_dias"]) else (
        f'<p class="ajuda" data-de-onde>Sugestão do sistema: {e["partes"]} {("etapa" if e.get("servico") else "entrega") + ("" if str(e["partes"]) == "1" else "s")}, em {e["prazo_dias"]} {"dias úteis" if e.get("prazo_uteis") else "dias"}. Mude se for outra.</p>')
    quando = (f'{sugestao}{_campo("partes", nomes[2], e["partes"], " inputmode=numeric size=4")}'
              f'<div class="br-select-nativo" data-intervalo{" hidden" if uma else ""}><label for="cada_dias">De quanto em quanto tempo</label><select id="cada_dias" name="cada_dias"{" disabled" if uma else ""}>{intervalos}</select></div>'
              f'<div class="br-input o-prazo"><label for="prazo_dias">{nomes[3]}</label><div><input id="prazo_dias" name="prazo_dias" type="text" value="{_e("" if e["prazo_dias"] is None else e["prazo_dias"])}" inputmode="numeric" size="4">'
              f'<select id="prazo_uteis" name="prazo_uteis" aria-label="O prazo conta em dias ou em dias úteis">{contados}</select></div></div>')
    return (f'<fieldset data-assunto="entrega">{_nome_da_parte(nomes[0], e if sugestao else None)}{_campo_obrigatorio("endereco", _campo_do_endereco(nomes[1], e, opcoes), "endereco" in faltam)}'
            f'{_campo_obrigatorio("entrega", quando, "entrega" in faltam)}</fieldset>')


CONFIRMO = {"tamanho": "Confirmo estes tamanhos", "cor": "Confirmo estas cores", "modelo": "Confirmo estes modelos"}


def _bloco_da_variacao(v: dict, item: dict, falta: bool = False) -> str:
    total = visual_numero(item["quantidade"])
    linhas = "".join(
        f'<tr><td><label class="sr-only" for="v{v["item_id"]}n{k}">Nome {k + 1}</label><input id="v{v["item_id"]}n{k}" name="v{v["item_id"]}n{k}" type="text" maxlength="40" value="{_e(p["nome"])}"></td>'
        f'<td><label class="sr-only" for="v{v["item_id"]}q{k}">Quantidade {k + 1}</label><input id="v{v["item_id"]}q{k}" name="v{v["item_id"]}q{k}" type="text" inputmode="decimal" size="8" '
        f'value="{_e(str(p["quantidade"]).replace(".", ","))}" data-parte></td></tr>'
        for k, p in enumerate((v["partes"] + [{"nome": "", "quantidade": ""}] * LINHAS_LIVRES)[:MAXIMO_DE_TAMANHOS]))
    n = v["item_id"]
    confirmo = (f'<input type="hidden" name="v{n}pede" value="1"><div class="br-checkbox"><input id="v{n}ok" name="v{n}ok" type="checkbox" value="1"{" checked" if v.get("marcado", v["confirmado"]) else ""}>'
                f'<label for="v{n}ok">{CONFIRMO[v["nome"]]}</label></div>')
    return (f'<fieldset data-assunto="variacao" data-total="{_e(total)}"><legend>{_e(item["texto"][:1].upper() + item["texto"][1:80])}: quantos de cada {_e(v["nome"])}</legend>{_de_onde(v)}'
            f'<input type="hidden" name="v{v["item_id"]}" value="{_e(v["nome"])}"><table><thead><tr><th scope="col">{_e(v["nome"].capitalize())}</th><th scope="col">Quantidade</th></tr></thead>'
            f'<tbody>{linhas}</tbody></table><p class="ajuda" role="status" data-soma>O total tem de dar {_e(total)}. Se este item não varia, deixe as quantidades em branco.</p>{_campo_obrigatorio("tamanhos", confirmo, falta and not v.get("marcado", v["confirmado"]))}</fieldset>')


def visual_numero(quantidade: Any) -> str:
    texto = str(quantidade)
    return (texto.rstrip("0").rstrip(".") if "." in texto else texto).replace(".", ",")


TITULO = "Documento do pedido"
ATENCAO = "Atenção, preencha as partes abaixo para completar o pedido."


def _campo_obrigatorio(campo: str, dentro: str, falta: bool, tem: bool | None = None) -> str:
    """O lugar de um campo obrigatório. O compra.js pergunta a cada um se está preenchido e pinta de vermelho o que não está. `tem` é a resposta do que não se preenche nesta página."""
    dito = "" if tem is None else f' data-tem="{"sim" if tem else ""}"'
    return f'<div class="obrigatorio{" sem-preencher" if falta else ""}" data-obrigatorio="{campo}" data-nome="{_e(falta_no_pedido.NOMES[campo])}"{dito}>{dentro}<p class="falta-aqui">Preencha este campo.</p></div>'


def bloco_de_quem_pede(cascata: dict, base: str, compra: dict, c: dict, falta: bool) -> str:
    """Quem responde pelo pedido. O campo de escolher a pessoa é de contato/tela_de_quem_pede.py, e a regra de quem é o responsável fica em contato/falta_no_pedido.py (`responsavel`).
    Nos segundos da publicação em que a função do banco ainda é a de antes, a lista não vem, e o nome só se lê."""
    if c.get("quem_pede"):
        return (f'<fieldset data-assunto="quem-pede"><legend>Quem pede</legend><p>{_e(compra["processo"]["secretaria"])}</p>'
                f'{_campo_obrigatorio("responsavel", tela_de_quem_pede.miolo(base, compra, c["quem_pede"], c.get("enviado") or {}), falta)}</fieldset>')
    p, quem = falta_no_pedido.responsavel(compra), cascata["usuario"]
    sem = [nome for c, nome in (("cargo", "cargo"), ("matricula", "matrícula")) if not p.get(c)]
    onde = f'<a href="{_e(base)}/{visual.USUARIOS}">tela Usuários</a>' if quem["papel"] == "central" or quem.get("cria_acessos") is True else "tela Usuários, por quem cuida dos acessos"
    dados = ", ".join(x for x in (p.get("nome"), p.get("cargo"), f'matrícula {p["matricula"]}' if p.get("matricula") else "", p.get("portaria")) if x)
    falta_dele = "O cargo e a matrícula se preenchem" if len(sem) > 1 else "O cargo se preenche" if sem == ["cargo"] else "A matrícula se preenche"
    texto = f'<p><strong>{_e(dados or "Sem responsável")}</strong></p>' + (f'<p class="ajuda">{falta_dele} na {onde}.</p>' if sem else "")
    return (f'<fieldset data-assunto="quem-pede"><legend>Quem pede</legend><p>{_e(compra["processo"]["secretaria"])}</p>'
            f'{_campo_obrigatorio("responsavel", texto, falta, not falta_no_pedido.falta_no_responsavel(p))}</fieldset>')


def bloco_do_pedido(compra: dict) -> str:
    """O que foi pedido e quanto deve custar, só para ler. Quem muda é o Editar pedido."""
    from contato.tela_do_documento import _quanto_custa  # ele abre este arquivo
    linhas = "".join(f'<tr><td>{_e(i["texto"])}</td><td class="num" data-coluna="Quantidade">{tc.quantidade_falada(i["quantidade"])}</td><td data-coluna="Unidade">{_e(i["unidade"] or "")}</td><td data-coluna="Catálogo Federal">{_e(f"""{i["codigo"]}: {i["descricao"]}""" if i["codigo"] else "Sem item no Catálogo Federal")}</td></tr>' for i in compra["itens"])
    return (f'<fieldset class="so-para-ler" data-assunto="itens"><legend>O que foi pedido</legend><div class="responsive" tabindex="0" role="region" aria-label="Itens do pedido"><table><thead><tr><th scope="col">Item</th><th scope="col">Quantidade</th>'
            f'<th scope="col">Unidade</th><th scope="col">Catálogo Federal</th></tr></thead><tbody>{linhas}</tbody></table></div></fieldset>'
            f'<fieldset class="so-para-ler" data-assunto="custo"><legend>Quanto deve custar</legend><p>{_e(_quanto_custa(compra))}</p></fieldset>')


def bloco_do_modelo(base: str, cascata: dict, compra: dict, marcado: str) -> str:
    """O último campo. A escolha é a mesma da etapa 2, e quem escolhe aqui pula a página dela."""
    m, numero = compra["modelo"], compra["processo"]["id"]
    if modelo_em_tres.cabe(cascata, compra) and not compra.get("de_obra"):
        return modelo_em_tres.lugar(base, numero, escolhida=marcado)
    if modelo_em_tres.ainda_sem(cascata, compra):
        return modelo_em_tres.lugar(base, numero, escolhida=marcado or modelo_em_tres.SEM)
    if m is None:
        dito = "A obra não usa modelo." if compra.get("de_obra") else "Quem escolhe é a secretaria que fez o pedido."
    else:
        dito = modelo_em_tres.por_que_sem(cascata["usuario"]["id"], compra) if m["origem"] == modelo_em_tres.SEM else f'{m["objeto"]}, {m["orgao"]}'
    troca = f'<p><a href="{tc.endereco(base, tc.MODELO, numero, de="compra")}">Trocar o modelo</a></p>' if m is not None and etapas.pode_escolher_o_modelo(cascata["usuario"], compra, "estudo_tecnico") else ""
    return f'<fieldset class="so-para-ler" data-assunto="modelo-da-compra"><legend>Compra que serve de modelo</legend><p>{_e(dito)}</p>{troca}</fieldset>'


def editar_o_pedido(base: str, cascata: dict, compra: dict) -> str:
    """O botão da esquerda do pé. Ele abre os itens e as quantidades do pedido (contato/tela_da_troca.py), e quem muda a tela muda só este endereço."""
    from contato import tela_da_troca, troca_do_item  # ela abre a moldura da compra
    if tela_da_troca.pode(cascata["usuario"], compra):
        return tc.botao("Editar pedido", f'{_e(base)}/pedido?troca={compra["processo"]["id"]}')
    if not compra.get("edita_o_pedido"):          # o banco ainda não tem onde guardar a edição
        return ""
    return tc.botao("Editar pedido", None, porque="O estudo técnico já foi aprovado, e o pedido não muda mais." if troca_do_item.passou_do_estudo(compra) else "Quem edita é a secretaria que fez o pedido.")


def _pergunta_do_que_falta(faltam: list[str]) -> str:
    """Sem JavaScript, a pergunta vem na página que volta. Com ele, o compra.js abre a mesma pergunta antes de enviar."""
    if not faltam:
        return ""
    return (f'<div class="pergunta-do-que-falta" data-pergunta-do-que-falta role="alert"><p><strong>{_e(falta_no_pedido.pergunta(faltam))}</strong></p><div class="acoes-linha">'
            f'<button class="br-button primary" type="submit" name="acao" value="seguir">Sim, seguir</button><a class="br-button secondary" href="#campo-{faltam[0]}" data-nao-preencher>Não, preencher</a></div></div>')


def para_onde_avanca(base: str, compra: dict, cascata: dict) -> str:
    """Quem acabou de sair da etapa 1 vai à página da etapa em que a compra está agora. A que se responde na página da compra abre nela."""
    s, numero = etapas.situar(compra), compra["processo"]["id"]
    if not etapas.e_a_vez_de(cascata["usuario"], compra, s) or s["momento"] in ("justificar", "completar", etapas.DA_ENGENHARIA, etapas.FORA_DO_SISTEMA, etapas.NO_PEDIDO):
        return html.unescape(tc.endereco("", tc.COMPRA, numero))
    if tc.estudo_por_confirmar(cascata, compra):          # a forma e o tipo se confirmam antes do estudo, com o redator ligado ou não
        return html.unescape(tc.endereco("", tc.COMPRA, numero))
    return html.unescape(tc.pagina_da_etapa("", compra, s["etapa"], ""))


def _depois_de_guardar(base: str, antes: dict, compra: dict, cascata: dict) -> str:
    """O Avançar da etapa 1 leva à etapa seguinte. Depois dela o botão é o Continuar a compra, e leva aonde o da lista leva (Ramon, 02/01/2027)."""
    return html.unescape(tc.continuar_a_compra("", cascata, compra)) if etapas.situar(antes)["numero"] > 1 else para_onde_avanca(base, compra, cascata)


def _so_lido(assunto: str, nome: str, texto: str, mais: str = "") -> str:
    from contato.tela_do_documento import em_paragrafos  # ele abre este arquivo
    return f'<fieldset class="so-para-ler" data-assunto="{assunto}"><legend>{_e(nome)}</legend>{em_paragrafos(texto)}{mais}</fieldset>'


def _os_campos(base: str, cascata: dict, compra: dict, c: dict, faltam: list[str]) -> str:
    """Até o estudo técnico, tudo se preenche."""
    itens = {i["id"]: i for i in c["itens"]}
    return (f'{bloco_do_motivo(c, faltam=faltam, compra=compra)}{bloco_do_pedido(compra)}{_bloco_da_entrega(_a_entrega(c), c["opcoes"].get("entrega", []), faltam)}'
            f'{"".join(_bloco_da_variacao(v, itens[v["item_id"]], "tamanhos" in faltam) for v in c["pedido"]["variacoes"] if v["item_id"] in itens)}{bloco_do_plano(c, faltam)}{bloco_da_dotacao(c, faltam)}{lista_da_lei(c)}')


def _a_ccoaf_responde_de_novo(compra: dict) -> str:
    return tc.recado("warning", "A CCOAF já disse que há dinheiro.", "Trocar a verba leva a compra de volta à requisição, e a CCOAF responde de novo.") if etapas.a_ccoaf_ja_respondeu(compra) else ""


def _os_que_ainda_mudam(base: str, cascata: dict, compra: dict, c: dict, faltam: list[str]) -> str:
    """Da pesquisa de preços em diante: o endereço e o motivo mudam, e o que nunca foi preenchido continua aberto. O resto só se lê, porque os documentos já saíram com ele."""
    pedido, numero, abertos = c["pedido"], compra["processo"]["id"], compra.get("falta_no_pedido") or []
    m, e = pedido.get("motivo"), pedido.get("entrega")
    o_dia = not m or "motivo" in abertos or "data" in abertos          # com o campo do dia aberto a frase não aparece, e o que ela escreveu nele pode não ser uma data
    motivo = bloco_do_motivo(c, com_o_dia=o_dia, faltam=faltam, tambem="" if o_dia or not m.get("data") else complemento_do_pedido.prazo_do_motivo(m), compra=compra)
    if not e or "endereco" in abertos or "entrega" in abertos:
        entrega = _bloco_da_entrega(_a_entrega(c), c["opcoes"].get("entrega", []), faltam)
    else:
        prazo = f'{"Uma vez só" if str(e["partes"]) == "1" else f"""Em {e["partes"]} vezes, uma a cada {e["cada_dias"]} dias"""}, em até {e["prazo_dias"]} {"dias úteis" if e.get("prazo_uteis") else "dias"}.'
        entrega = (f'<fieldset data-assunto="entrega"><legend>{"Onde o serviço será feito" if e.get("servico") else "Entrega"}</legend>'
                   f'{_campo_obrigatorio("endereco", _campo_do_endereco("Endereço do serviço" if e.get("servico") else "Endereço da entrega", e, c["opcoes"].get("entrega", []), ((compra.get("pedido") or {}).get("entrega") or {}).get("endereco") or ""), "endereco" in faltam)}<p>{_e(prazo)}</p></fieldset>')
    variacoes = "".join(_so_lido("variacao", f'Quantos de cada {v["nome"]}', dito) for v in pedido["variacoes"] if (dito := complemento_do_pedido.tamanhos_no_papel(v)))
    plano = bloco_do_plano(c, faltam) if "plano" in abertos else _so_lido("plano", "Plano anual de contratações", pedido["linha_do_plano"]["texto"])
    sem_verba, muda_a_verba = "verba" in abertos, etapas.pode_trocar_a_verba(cascata["usuario"], compra)
    troca = f'<p><a href="{tc.endereco(base, ROTA, numero, so="verba")}">Trocar a verba</a></p>' if muda_a_verba else ""
    nome = "Verba da compra (dotação orçamentária)"
    verba = (_a_ccoaf_responde_de_novo(compra) + bloco_da_dotacao(c, faltam) + lista_da_lei(c) if sem_verba and muda_a_verba          # a que ninguém escolheu vem aberta aqui mesmo (02/01/2027)
             else f'<fieldset data-assunto="dotacao"><legend>{nome}</legend>{_campo_obrigatorio("verba", "<p>A verba se escolhe quando a compra está com quem escreve o documento.</p>", "verba" in faltam, False)}</fieldset>' if sem_verba
             else _so_lido("dotacao", nome, pedido["dotacao"]["texto"], troca))
    return f'{motivo}{bloco_do_pedido(compra)}{entrega}{variacoes}{plano}{verba}'


def pagina(*, base: str, cascata: dict, compra: dict, c: dict, erro: str = "", faltam: list[str] | None = None, editou: str = "", cancelando: bool = False) -> str:
    """A página do pedido, a etapa 1: tudo o que o documento do pedido leva, com os campos abertos. Ela aparece quando o pedido abre e quando a pessoa clica na etapa 1, em qualquer ponto da compra."""
    from contato import tela_da_troca  # ela abre a moldura da compra
    faltam, muda_tudo = faltam or [], ainda_muda(compra["processo"]["etapa"])
    numero, perguntar = compra["processo"]["id"], tc._se(" ".join(c["perguntas"]) if muda_tudo else "", ' data-perguntar="', '"') + tc._se(c.get("mexeu", ""), ' data-mexeu="', '"')
    recusada, de_quem = tc._se("sim" if c.get("recusada") else "", ' data-recusada="', '"'), cascata["usuario"].get("id") or ""
    frase, visto = _frase_do_rascunho(c), c.get("visto")
    # a última linha gravada que ela viu volta junto do que ela escreveu. O pacote de interface não guarda campo do tipo hidden, e por isso este é de texto, escondido.
    # Quando a frase do alto já avisou da colega, vale o número novo, e o aviso é um só
    viu = "" if visto is None else f'<input type="{"hidden" if "Outra pessoa" in frase else "text"}" hidden name="visto" value="{_e(visto)}">'
    anda = "Avançar para a próxima etapa" if etapas.situar(compra)["numero"] == 1 else tc.CONTINUAR_A_COMPRA
    os_campos = (_os_campos if muda_tudo else _os_que_ainda_mudam)(base, cascata, compra, c, faltam)
    corpo = (f'{visual.faixa_de_erro(erro) if erro else ""}{_o_alto(base, compra, cascata)}{editou}<p class="atencao" data-atencao{"" if tc.se_preenchem_no_pedido(cascata, compra) else " hidden"}>{ATENCAO}</p>'
             f'{frase}{_do_item_de_antes(c, tela_da_troca.por_que_de_novo(compra))}{tela_da_troca.corrigido_antes(compra)}<form id="completar-{numero}" class="filtros completar do-pedido" data-de-quem="{_e(de_quem)}"{recusada} method="post" action="{_e(base)}{ROTA}" autocomplete="off" data-completar{perguntar}{"" if muda_tudo else " data-sem-rascunho" + tc.guarda("endereco-e-motivo", visto or 0)}>'
             f'{tc.escondidos(cascata, compra, "")}{viu}{_pergunta_do_que_falta(faltam)}{bloco_de_quem_pede(cascata, base, compra, c, "responsavel" in faltam)}{os_campos}{bloco_do_modelo(base, cascata, compra, c.get("modelo_marcado", ""))}'
             f'<p class="explica" role="status" data-estado></p>{f"<template data-molde-sem-ia>{aviso_sem_ia()}</template>" if muda_tudo and c["perguntas"] and _ha_o_que_ordenar(c) else ""}'
             f'<div class="acoes pe-do-pedido">{editar_o_pedido(base, cascata, compra)}<button class="br-button primary" type="submit" name="acao" value="confirmar">{anda}</button></div></form>{tela_da_troca.trocar_ou_cancelar(base, cascata, compra, cancelando)}{tc._historico(compra)}')
    return tc.moldura(TITULO, corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def _o_alto(base: str, compra: dict, cascata: dict | None = None) -> str:
    """O nome da página e o botão de baixar. Com campo vazio não há botão de baixar: o lugar dele é do caminho até o primeiro vazio, e quem não tem o que preencher aqui vê o que falta (Ramon, 02/01/2027). Sem `cascata`, a página é só de leitura.
    O campo esvaziado com a página aberta troca um pelo outro na hora (contato/tela_estatica/compra.js)."""
    from contato import baixar_documentos  # ele abre este arquivo
    if falta := baixar_documentos.falta_no_papel_do_pedido(compra):
        papel = tc.completar_o_pedido(base, compra) if cascata and baixar_documentos.tem_o_que_completar(cascata, compra) else f'<p class="quieto">O PDF ainda não sai. Falta preencher: {_e(", ".join(falta))}.</p>'
    else:
        papel = tc.botao_de_baixar(base, compra, "pedido", pequeno=True) + (tc.completar_o_pedido(base, compra, " hidden") if cascata else "")
    return (f'<div class="cabeca-compra"><h1>{TITULO}</h1>{papel}</div><p class="sub">{_e(compra["processo"]["referencia"])}, aberto {_e(tc.quando(compra["processo"]["criado_em"]))}</p>')


def pagina_da_verba(*, base: str, cascata: dict, compra: dict, c: dict, de: str = "", erro: str = "", aviso: str = "") -> str:
    """Só o campo da verba, em qualquer etapa em que a compra está com quem escreve. É o lugar único: nenhum documento guarda o código no texto."""
    numero, visto = compra["processo"]["id"], c.get("visto")
    volta = tc.endereco(base, tc.DOCUMENTO, numero, tipo=de) if de in etapas.NOMES_DOS_DOCUMENTOS else tc.endereco(base, tc.COMPRA, numero)
    ja, vazia = _a_ccoaf_responde_de_novo(compra), bool(erro) and not any(da_verba(c.get("enviado") or {}).values())          # Preencha este campo só aparece para quem tentou guardar sem verba
    corpo = (f'{visual.faixa_de_erro(erro) if erro else ""}{tc.recado("info", "Seu texto foi gravado.", aviso) if aviso else ""}<div class="cabeca-compra"><h1>Verba da compra</h1></div>'
             f'<p class="sub">{_e(compra["processo"]["referencia"])}. A verba fica só aqui, e todos os documentos mudam juntos.</p>{ja}'
             f'<form id="verba-{numero}" class="filtros completar" method="post" action="{_e(base)}{ROTA}" autocomplete="off">{tc.escondidos(cascata, compra, de)}<input type="hidden" name="so" value="verba">'
             + ("" if visto is None else f'<input type="hidden" name="visto" value="{_e(visto)}">') + f'{bloco_da_dotacao(c, ["verba"] if vazia else [])}{lista_da_lei(c)}'
             f'<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="verba">Guardar a verba</button><a class="br-button secondary" href="{volta}">Voltar sem mudar</a></div></form>{tc.historico_no_fim(compra)}')
    return tc.moldura("Verba da compra", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def _tamanhos_escritos(partes: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(" ".join(str(p["nome"]).split()), quantos) for p in partes if (quantos := str(p["quantidade"]).strip().replace(".", ","))]


def _que_nao_mudam_mais(campos: dict[str, str], enviado: dict[str, Any], c: dict, compra: dict, grava: set[str]) -> list[tuple[str, str]]:
    """[(campo, o que a pessoa escreveu)]: o que a página aberta antes dos preços enviou diferente do que vale e que não se grava mais ali. `grava` são os assuntos que ainda entram."""
    p, saem = c["pedido"], []
    motivo, e, plano, verba = (p.get(k) or {} for k in ("motivo", "entrega", "linha_do_plano", "dotacao"))
    if "data" not in grava and campos.get("data", "").strip() and enviado["motivo"]["data"] != (motivo.get("data") or ""):
        saem.append(("Data", campos["data"]))
    if "entrega" not in grava:
        servico, n, prazo = e.get("servico"), campos.get("partes", "").strip(), campos.get("prazo_dias", "").strip()
        varias = n not in ("", "1") and "cada_dias" in campos
        if n and (n != str(e.get("partes") or "") or varias and campos["cada_dias"] != str(e.get("cada_dias") or "")):
            saem.append(("Número de etapas" if servico else "Número de entregas", n + (f", {dict(INTERVALOS).get(campos['cada_dias'], '')}" if varias else "")))
        uteis = enviado["entrega"]["prazo_uteis"]
        if prazo and (prazo, uteis) != (str(e.get("prazo_dias") or ""), bool(e.get("prazo_uteis"))):
            saem.append(("Prazo para começar cada etapa" if servico else "Prazo de cada entrega", f"{prazo} {'dias úteis' if uteis else 'dias'}"))
    gravados, itens = {v["item_id"]: v for v in p["variacoes"]}, {i["id"]: i["texto"] for i in c["itens"]}
    for v in enviado["variacoes"]:
        vale, dela = gravados.get(v["item_id"]) or {"partes": [], "confirmado": False}, _tamanhos_escritos(v["partes"])
        if dela != _tamanhos_escritos(vale["partes"]) or v.get("confirmado") and not vale["confirmado"]:
            saem.append((f"Quantos de cada {v['nome']}" + tc._se(itens.get(v["item_id"], ""), " de ", ""), ", ".join(f"{nome}: {quantos}" for nome, quantos in dela) or "em branco"))
    if "plano" not in grava:
        dito, demanda = campos.get("plano", ""), " ".join(campos.get("demanda", "").split())
        linhas, outra = [demanda_no_plano.qual(l) for l in plano.get("linhas") or []], demanda != (plano.get("demanda") or "")
        igual = plano.get("confirmado") and (bool(plano.get("fora_do_plano")) if dito == "fora" else not plano.get("fora_do_plano") and (dito in linhas if "/" in dito else not (linhas and outra)))
        if dito and not igual or demanda and outra:
            resposta = {"": "", "fora": "Não", "sim": "Sim"}.get(dito, f"Sim, no item {dito}")
            saem.append(("Plano anual", ", ".join(x for x in (resposta, f"demanda {demanda}" if demanda else "") if x)))
    if "verba" not in grava:
        da_lei = {l[0]: {"codigo": l[0], "nome_da_acao": l[1], "natureza": l[2]} for l in c.get("lei") or []}
        codigos = [_verba_na_tela(x, {}, da_lei)["codigo"] for x in _codigos_enviados(campos)]
        if campos.get("dotacao") == "registro":
            saem += [] if verba.get("registro_de_precos") else [("Verba", "registro de preços")]
        elif codigos and codigos != [v["codigo"] for v in verba.get("verbas") or []]:
            saem.append(("Verba", ", ".join(codigos)))
    modelo, vale = campos.get(modelo_em_tres.CAMPO, ""), compra.get("modelo") or {}
    if modelo and modelo != (modelo_em_tres.SEM if vale.get("origem") == modelo_em_tres.SEM else vale.get("chave_compra")):
        saem.append(("Compra que serve de modelo", "seguir sem modelo" if modelo == modelo_em_tres.SEM else "a que você marcou"))
    return saem


def _aviso_do_que_nao_mudou(perdidos: list[tuple[str, str]], gravou: bool, mais: str = "") -> str:
    linhas = "".join(f"<br><strong>{_e(campo)}:</strong> {_e(escrito)}" for campo, escrito in perdidos)
    return tc.recado("warning", "Parte do que você escreveu não foi gravada.", f"A compra já chegou aos preços, e estes campos não mudam mais aqui. Você escreveu:{linhas}{'<br>O resto foi gravado.' if gravou else ''}{tc._se(_e(mais), ' ', '')}") if perdidos else ""


def _depois_dos_precos(tela: Any, campos: dict[str, str], fonte: Any, usuario_id: int, cascata: dict, compra: dict, base: str, cadastrada: str = "") -> dict:
    """A mesma página depois que a compra chegou aos preços. O formulário inteiro, da página aberta antes disso, também volta aqui com o que a pessoa escreveu."""
    numero, erro, faltam, enviado, aviso = compra["processo"]["id"], "", [], do_formulario(campos), ""
    if not etapas.pode_mudar_o_endereco(cascata["usuario"], compra):
        return tela._resposta(200, pagina_fechada(base=base, cascata=cascata, compra=compra))
    c = tela_de_quem_pede.com_a_cadastrada(fonte.complemento(usuario_id, numero), "" if campos else cadastrada)
    if campos:
        abertos = compra.get("falta_no_pedido") or []
        motivo = {k: enviado["motivo"][k] for k in DO_MOTIVO if k in ("motivo", "aconteceu", "outro") or k == "data" and ("motivo" in abertos or "data" in abertos)}
        mais = {**({"entrega": enviado["entrega"]} if "endereco" in abertos or "entrega" in abertos else {}), **({"plano": enviado["plano"]} if "plano" in abertos else {}), **tela_de_quem_pede.do_envio(campos), "seguir": campos.get("acao") == "seguir" or campos.get("seguir") == "1"}
        # a verba aberta nesta página é gravada antes, pela mesma operação da página dela
        respondeu = "verba" in abertos and etapas.pode_trocar_a_verba(cascata["usuario"], compra) and any(enviado["dotacao"].values())
        perdidos = _que_nao_mudam_mais(campos, enviado, c, compra, {*mais, *motivo, *(["verba"] if respondeu else [])})
        da_dotacao = fonte.trocar_verba(usuario_id, numero, enviado["dotacao"], enviado.get("visto")) if respondeu else {}
        gravou_a_verba = respondeu and not da_dotacao.get("recusado")
        retorno = da_dotacao if da_dotacao.get("recusado") else fonte.trocar_endereco(usuario_id, numero, enviado["entrega"]["endereco"], motivo, enviado.get("visto"), **mais)
        faltam = retorno.get("faltam") or []
        if gravou_a_verba:
            compra = fonte.compra(usuario_id, numero) or compra
        if perdidos and not retorno.get("recusado") and not faltam:          # gravou o que podia, e a página volta dizendo o que ficou de fora
            compra = fonte.compra(usuario_id, numero) or compra
            aviso = _aviso_do_que_nao_mudou(perdidos, True, tc.AVISOS["dotacao_mudou"] if da_dotacao.get("voltou") else "")
            return tela._resposta(200, pagina(base=base, cascata=cascata, compra=compra, c=fonte.complemento(usuario_id, numero), editou=aviso))
        if not retorno.get("recusado") and not faltam:
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=dotacao_mudou" if da_dotacao.get("voltou") else _depois_de_guardar(base, compra, compra, cascata) + ("&feito=endereco" if retorno.get("mudou") else ""))          # a página aonde o Continuar leva diz o que foi guardado
        erro = "" if faltam else f"{'A verba foi gravada, e o resto não' if gravou_a_verba else 'Nada foi gravado'}: {retorno['recusado']}."
        if gravou_a_verba:
            c = fonte.complemento(usuario_id, numero)
        com_o_motivo_dela(c, motivo)
        if c["pedido"]["entrega"]:
            c["pedido"]["entrega"].update(enviado["entrega"] if "entrega" in mais else {"endereco": enviado["entrega"]["endereco"]})
        elif "entrega" in mais:
            c["pedido"]["entrega"] = {"origem": "", "confirmado": True, **enviado["entrega"]}
        c["enviado"], c["recusada"] = {k: campos.get(k, "") for k in NOMES_DO_ENVIO if k in campos}, True
        aviso = _aviso_do_que_nao_mudou(perdidos, False)
    return tela._resposta(400 if erro or faltam else 200, pagina(base=base, cascata=cascata, compra=compra, c=c, erro=erro, faltam=faltam, editou=aviso))


def pagina_fechada(*, base: str, cascata: dict, compra: dict) -> str:
    """Com a compra pronta para publicar, ou para quem não muda o pedido, a página é só de leitura, com as partes que o papel leva."""
    from contato.tela_do_documento import _do_pedido, _quadro, em_paragrafos  # ele abre este arquivo
    partes = "".join(f'<fieldset class="so-para-ler"><legend>{_e(p["titulo"])}</legend>{em_paragrafos(p["texto"])}{"".join(map(_quadro, p["quadros"]))}</fieldset>' for p in _do_pedido(compra))
    corpo = (_o_alto(base, compra) + tc.recado("info", "Os dados deste pedido não mudam mais.") + f'<div class="filtros completar do-pedido">{partes}</div>'
             f'<div class="acoes"><a class="br-button primary" href="{tc.endereco(base, tc.COMPRA, compra["processo"]["id"])}">Voltar para a compra</a></div>{tc._historico(compra)}')
    return tc.moldura(TITULO, corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def do_formulario(campos: dict[str, str]) -> dict[str, Any]:
    """O que a pessoa enviou, no formato de complemento_do_pedido.confirmar."""
    variacoes = []
    for nome, valor in campos.items():
        if (achado := re.fullmatch(r"v(\d{1,9})", nome)) and valor in NOMES_DA_VARIACAO:
            partes = [{"nome": campos.get(f"{nome}n{k}", ""), "quantidade": campos.get(f"{nome}q{k}", "")} for k in range(MAXIMO_DE_TAMANHOS)]
            variacoes.append({"item_id": int(achado.group(1)), "nome": valor, "partes": [p for p in partes if p["nome"] or p["quantidade"]],
                              **({"confirmado": campos.get(f"{nome}ok") == "1"} if f"{nome}pede" in campos else {})})
    plano = campos.get("plano", "")
    precos = {nome[7:]: valor for nome, valor in campos.items() if nome.startswith("medida_") and re.fullmatch(CHAVE_DA_MEDIDA, nome[7:])}
    visto = {"visto": int(campos["visto"])} if re.fullmatch(r"\d{1,12}", campos.get("visto", "")) else {}
    return {**({"precos": precos} if precos else {}), **visto, **tela_de_quem_pede.do_envio(campos), "motivo": {**{k: campos.get(k, "") for k in DO_MOTIVO}, "data": _em_iso(campos.get("data", ""))}, "entrega": {"endereco": campos.get("endereco", ""), "partes": campos.get("partes", ""), "cada_dias": campos.get("cada_dias", ""), "prazo_dias": campos.get("prazo_dias", ""),
                        "prazo_uteis": campos.get("prazo_uteis") == "1"}, "variacoes": variacoes,
            # a página aberta antes de 31/12/2026 manda o número da linha do plano, e quem escolheu uma linha disse que a compra está no plano
            "plano": {"fora_do_plano": True} if plano == "fora" else {"demanda": campos["demanda"][:40]} if not plano and campos.get("demanda") else {"no_plano": True, **({"item": plano} if re.fullmatch(r"\d{4}/\d{1,5}", plano) else {}),
                                                                     **({"demanda": campos["demanda"][:40]} if campos.get("demanda") else {})} if plano else {}, "dotacao": da_verba(campos)}


def da_verba(campos: dict[str, str]) -> dict[str, Any]:
    """{"codigos": as verbas, na ordem} ou {"registro_de_precos": True}."""
    return {"registro_de_precos": True} if campos.get("dotacao") == "registro" else {"codigos": _codigos_enviados(campos)}


def com_o_digitado(c: dict, enviado: dict[str, Any]) -> dict:
    """A página recusada volta com o que a pessoa escreveu e com as opções que ela marcou, e o que o modelo responder depois não troca nada disso (data-mexeu, no compra.js)."""
    c["mexeu"], c["perguntas"] = "motivo dotacao plano", {}
    if c["pedido"]["motivo"]:
        com_o_motivo_dela(c, enviado["motivo"])
    _a_entrega(c).update(enviado["entrega"])
    _com_os_tamanhos_dela(c, enviado)
    return c


def recusado(c: dict, campos: dict[str, str]) -> dict:
    """O complemento para a página que volta recusada, com o que a pessoa enviou no formulário."""
    c["recusada"] = True
    com_o_digitado(c, do_formulario(campos))["enviado"] = {k: campos.get(k, "") for k in NOMES_DO_ENVIO if k in campos or k not in tela_de_quem_pede.DO_ENVIO}
    return c


def _a_verba(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, cascata: dict, compra: dict, base: str) -> dict:
    """A página do campo único. `procura` traz o código que a pessoa escreveu no texto de um documento, já marcado. A fonte entra sozinha quando a lei só tem uma para ele, e nos outros casos a pessoa escolhe."""
    numero, entrada, erro = compra["processo"]["id"], campos if metodo == "POST" else consulta, ""
    de = entrada.get("de", "") if entrada.get("de") in etapas.NOMES_DOS_DOCUMENTOS else ""
    if not etapas.pode_trocar_a_verba(cascata["usuario"], compra):
        return tela._resposta(200, pagina_fechada(base=base, cascata=cascata, compra=compra))
    if metodo == "POST":
        retorno = fonte.trocar_verba(usuario_id, numero, da_verba(campos), int(campos["visto"]) if re.fullmatch(r"\d{1,12}", campos.get("visto", "")) else None)
        if not retorno.get("recusado"):
            if retorno.get("voltou"):
                return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=dotacao_mudou")
            return tela._redireciona(base, f"{tc.DOCUMENTO}?processo={numero}&tipo={de}&feito=verba" if de else f"{tc.COMPRA}?processo={numero}&feito=verba")
        erro = f"Nada foi gravado: {retorno['recusado']}."
    c, aviso = fonte.complemento(usuario_id, numero), ""
    if erro:
        c["enviado"] = {k: campos.get(k, "") for k in DA_VERBA}
    elif escritos := re.findall(r"[^|]+", consulta.get("procura", ""))[:12]:
        c["enviado"] = {"dotacao": "outra", "dotacao_mais": "|".join(escritos)}
        aviso = "O código que você escreveu nele está marcado aqui embaixo. Guarde a verba, e ela muda em todos os documentos."
    return tela._resposta(400 if erro else 200, pagina_da_verba(base=base, cascata=cascata, compra=compra, c=c, de=de, erro=erro, aviso=aviso))


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    numero = tc.numero_da_compra(campos if metodo == "POST" else consulta)
    if metodo == "POST" and campos.get("acao") == "rascunho":                 # uma chamada só ao banco: a página grava sozinha enquanto a pessoa escreve
        guardou = numero is not None and not fonte.guardar_rascunho(usuario_id, numero, para_o_rascunho(campos), int(campos["chegou"])).get("recusado")
        return tela._resposta(200 if guardou else 404, "")
    if metodo == "POST" and campos.get("acao") == "texto_certo":
        return tela._resposta(200 if numero is not None and fonte.texto_certo(usuario_id, numero, campos).get("feito") else 404, "")
    cascata = ler_cascata()
    compra = fonte.compra(usuario_id, numero) if numero is not None else None
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    if (campos if metodo == "POST" else consulta).get("so") == "verba":
        return _a_verba(tela, metodo, consulta, campos, fonte, usuario_id, cascata, compra, base)
    if compra.get("cancelada"):
        return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}")
    if not ainda_muda(compra["processo"]["etapa"]) and (metodo == "GET" or campos.get("acao", "") in ("", "endereco", "confirmar", "seguir")):          # o envio sem o nome do botão é o do Continuar a compra
        return _depois_dos_precos(tela, campos if metodo == "POST" else {}, fonte, usuario_id, cascata, compra, base, cadastrada=consulta.get(tela_de_quem_pede.CADASTRADA, ""))
    if metodo == "POST" and campos.get("acao") == "medidas":
        return tela._resposta(200, "")          # a página aberta antes de 01/01/2027 ainda procura as perguntas do preço, e a resposta vazia encerra a procura
    if metodo == "POST" and campos.get("acao") == "demanda":                  # o número da demanda que a pessoa acabou de digitar. Quem procura é o programa, no banco
        c = fonte.complemento(usuario_id, numero, campos.get("demanda", ""))
        c["enviado"] = {"demanda": campos.get("demanda", ""), "plano": "" if (c.get("plano") or {}).get("linhas") else campos.get("plano", "")}
        return tela._resposta(200, bloco_do_plano(c))
    c, erro, faltam = None, "", []                                                      # montar as sugestões é a parte cara, e quem confirmou não volta a esta página
    if metodo == "POST" and campos.get("acao") == "modelo":
        c = fonte.complemento(usuario_id, numero)
        falhas: dict[str, dict] = {}
        if c["perguntas"] and (respostas := tela.perguntar_ao_modelo({k: {**p, "modelo": MODELOS[k], "esforco": "medium"} for k, p in c["perguntas"].items()}, falhas)):
            c = fonte.o_modelo_disse(usuario_id, numero, respostas)
        if "dotacao" not in c["perguntas"] or not _ha_o_que_ordenar(c):
            return tela._resposta(200, bloco_da_dotacao(c))
        # a pergunta segue aberta: a IA não respondeu, ou respondeu fora do formato
        falha = falhas.get("dotacao") or {"erro": "", "espera_s": None}
        motivo, gravado = porque_da_falha(falha["erro"])
        c = fonte.o_modelo_disse(usuario_id, numero, {}, gravado)
        return tela._resposta(200, bloco_da_dotacao({**c, "sem_ia": True}) + (aviso_sem_ia(motivo, falha["espera_s"]) if "dotacao" in c["perguntas"] else ""))
    if metodo == "POST" and campos.get("acao") == "precos":                   # as perguntas do preço, da página da compra aberta antes de 01/01/2027
        enviado = do_formulario(campos)
        retorno = fonte.responder_medidas(usuario_id, numero, enviado.get("precos", {}))
        if not retorno.get("recusado"):
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=precos")
        erro, c = "Nada foi gravado: " + retorno["recusado"] + ".", fonte.complemento(usuario_id, numero)
    elif metodo == "POST":
        enviado = do_formulario(campos)
        retorno = fonte.confirmar_complemento(usuario_id, numero, {**enviado, "seguir": campos.get("acao") == "seguir" or campos.get("seguir") == "1"})
        faltam = retorno.get("faltam") or []
        if not retorno.get("recusado") and not faltam:
            if modelo_em_tres.cabe(cascata, compra) or modelo_em_tres.ainda_sem(cascata, compra) and campos.get(modelo_em_tres.CAMPO) != modelo_em_tres.SEM:          # as três estavam na página, e o mesmo clique confirma a compra que serve de modelo. Sem elas, a página da compra pergunta
                modelo_em_tres.gravar(fonte, usuario_id, numero, campos, segredo)
            elif tc.etapas.situar(compra)["momento"] == "completar":          # a emergência só esperava por isto para seguir aos preços
                fonte.seguir_a_sugestao(usuario_id, numero)
            return tela._redireciona(base, _depois_de_guardar(base, compra, fonte.compra(usuario_id, numero) or compra, cascata))
        c = fonte.complemento(usuario_id, numero, campos.get("demanda"))
        fonte.guardar_rascunho(usuario_id, numero, para_o_rascunho(campos), int(campos["chegou"]))
        erro, c = "" if faltam else "Nada foi gravado: " + retorno["recusado"] + ".", recusado(c, campos)
        c["modelo_marcado"] = campos.get(modelo_em_tres.CAMPO, "")
    if not erro and not faltam:
        c = tela_de_quem_pede.com_a_cadastrada(com_o_rascunho(fonte.complemento(usuario_id, numero)), consulta.get(tela_de_quem_pede.CADASTRADA, "") if metodo == "GET" else "")
    from contato import tela_da_troca  # ela abre a moldura da compra
    editou = tela_da_troca.o_que_mudou(compra) if metodo == "GET" and consulta.get("feito") == "trocou" else ""
    return tela._resposta(400 if erro or faltam else 200, pagina(base=base, cascata=cascata, compra=compra, c=c, erro=erro, faltam=faltam, editou=editou, cancelando=consulta.get("cancelar") == "1"))
