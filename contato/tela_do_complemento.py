"""Complete o pedido: o motivo, a entrega, os tamanhos, o plano anual e a verba, numa página só, que abre logo depois de Abrir pedido (27/12/2026).

Entrada: o que complemento_do_pedido.ler devolve, com cada campo já preenchido pela melhor sugestão. Processamento: a página abre na hora, e o compra.js pede ao modelo, sem
travar a pessoa, a ordem das três opções da verba (acao=modelo), que voltam no lugar das primeiras. O motivo vem só com o que o pedido disse, e a página pergunta o resto.
O plano anual (Decisão 390): a pessoa digita o número da demanda (DFD), e a página acha o item na lista da secretaria, sem modelo e sem ir ao servidor. Quem não tem o número pede ao modelo (acao=plano), e segue preenchendo enquanto ele lê.
A verba é um campo só (31/12/2026): a primeira tem três opções, e as outras a pessoa acha na lista da lei do orçamento, que vem na página e se filtra ali mesmo. Depois do estudo aprovado, só a verba
ainda muda, na mesma rota com so=verba, e todos os documentos leem dali.
Saída: a pessoa confere, troca o que estiver errado e confirma tudo num botão. O campo recusado volta com o que ela digitou e com a frase do que falta.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from contato import demanda_no_plano
from contato import etapas_da_compra as etapas
from contato import fonte_do_dinheiro
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato import verba_da_compra
from contato.complemento_do_pedido import MAXIMO_DE_TAMANHOS, NOMES_DA_VARIACAO, PRIORIDADES, QUANTAS_OPCOES, ainda_muda
from contato.tela_da_compra import CHAVE_DA_MEDIDA, bloco_do_preco
from contato.tela_visual import _e

ROTA = "/completar"
INTERVALOS = (("7", "toda semana"), ("15", "a cada 15 dias"), ("30", "todo mês"), ("60", "a cada 2 meses"), ("90", "a cada 3 meses"), ("180", "a cada 6 meses"))
SUGERIDA = ' <span class="br-tag sit info">Sugerida</span>'
FORA_DA_LEI = "Este código não está na lei do orçamento que o sistema tem. Confira os números e escolha a fonte do dinheiro."
LINHAS_LIVRES = 2                         # linhas vazias depois dos tamanhos sugeridos
# O modelo de cada pergunta se troca na configuração da função, sem mexer no código. O nome tem de estar em contato/precos_modelo.json. A verba passou ao Sonnet 5.6 em 31/12/2026 (Decisão 384).
def modelo_de(variavel: str, padrao: str = "claude-sonnet-5-6") -> str:
    """O modelo que a configuração pede. O nome que não está na tabela de preços não vale, porque a resposta dele quebraria a conta do custo."""
    pedido = os.environ.get(variavel, "")
    return pedido if pedido in json.loads((Path(__file__).parent / "precos_modelo.json").read_text(encoding="utf-8"))["modelos"] else padrao


MODELOS = {"dotacao": modelo_de("COMPLEMENTO_MODELO_DA_VERBA"), "plano": modelo_de("COMPLEMENTO_MODELO_DO_PLANO")}
ESFORCOS = {"dotacao": "medium", "plano": "low"}          # os das medidas
SEM_O_MODELO = "O sistema não conseguiu ler o plano agora. Responda à pergunta."
PERGUNTA_DO_MOTIVO = ('<p class="ajuda" data-falta-o-porque><strong>Para que a secretaria vai usar, e o que aconteceu para precisar agora?</strong> Pode ser algo que quebrou, um contrato que acabou ou uma ordem da '
                      'Justiça. Escreva no fim do texto. Sem isso, o documento do pedido mostra a falta e não sai em PDF.</p>')


def _campo(id_: str, rotulo: str, valor: Any, extra: str = "") -> str:
    return f'<div class="br-input"><label for="{id_}">{_e(rotulo)}</label><input id="{id_}" name="{id_}" type="text" value="{_e("" if valor is None else valor)}"{extra}></div>'


def _de_onde(um: dict | None) -> str:
    return f'<p class="ajuda" data-de-onde>{_e(um["origem"])}</p>' if um else ""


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
            f'placeholder="dd/mm/aaaa" required data-dia data-erro="{_e(visual.ESCREVA_O_DIA)}"></div>')


def _em_iso(dia: str) -> str:
    """31/12/2026 vira 2026-12-31, que é como o banco guarda. O que não é data segue como veio, e a conferência recusa."""
    escrito = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", dia.strip())
    return f"{escrito[3]}-{escrito[2]:0>2}-{escrito[1]:0>2}" if escrito else dia


DA_PAGINA = re.compile(r"motivo|data|prioridade|vinculo|endereco|partes|cada_dias|prazo_dias|prazo_uteis|plano(_item)?|demanda|dotacao(_mais|_outra)?|v\d{1,9}([nq]\d{1,2})?|medida_" + CHAVE_DA_MEDIDA)


DA_VERBA = ("dotacao", "dotacao_mais", "dotacao_outra")          # a opção marcada, as acrescentadas, e o código escrito na página de antes de 31/12/2026
DO_PLANO = ("plano", "demanda", "plano_item")
NOMES_DO_ENVIO = (*DO_PLANO, *DA_VERBA)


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
    c["enviado"] = {k: campos[k] for k in NOMES_DO_ENVIO if k in campos}
    tocou = {"motivo": dela, "entrega": da_entrega, "variacao": por_item, "preco": enviado.get("precos"), "plano": any(k in campos for k in DO_PLANO), "dotacao": any(k in campos for k in DA_VERBA)}
    c["mexeu"] = " ".join(nome for nome, tem in tocou.items() if tem)
    c["perguntas"] = {k: p for k, p in c["perguntas"].items() if not tocou.get(k)}
    return c


def _frase_do_rascunho(c: dict) -> str:
    r = c.get("rascunho") or {}
    if not r.get("campos") or not c.get("mexeu") or c.get("recusada"):
        return ""
    outra = " Outra pessoa confirmou este pedido, e confirmar agora troca o que ela gravou." if any(nome in r.get("de_outra", ()) for nome in c["mexeu"].split()) else ""
    return f'<p class="explica" role="status" data-rascunho>O que você escreveu está de volta, e ainda não foi confirmado.{outra}</p>'


def bloco_do_motivo(c: dict) -> str:
    """O que o documento de formalização da demanda pede além do pedido: o motivo, a data, a prioridade e a ligação com outro pedido."""
    m = c["pedido"]["motivo"] or {"motivo": "", "data": "", "prioridade": PRIORIDADES[1], "vinculo": "", "origem": ""}
    outros = [("", "Não depende"), *((o["referencia"], f'{o["referencia"]}: {o["itens"]}') for o in c.get("outros_pedidos", []))]
    return (f'<fieldset data-assunto="motivo"><legend>Por que e para quando</legend>{_de_onde(m)}{PERGUNTA_DO_MOTIVO if m.get("falta_o_porque") else ""}<div class="br-textarea"><label for="motivo">Por que a secretaria precisa desta compra</label>'
            f'<textarea id="motivo" name="motivo" rows="4" maxlength="1000" required>{_e(m["motivo"])}</textarea></div>{_campo_do_dia(m["data"])}'
            f'{_escolha("prioridade", "Prioridade", [(p, p.capitalize()) for p in PRIORIDADES], m["prioridade"])}'
            f'{_escolha("vinculo", "Esta compra depende de outro pedido", outros, m["vinculo"])}</fieldset>')


def bloco_do_plano(c: dict) -> str:
    """A pergunta que chega respondida. Com o número da demanda ou com o item que o modelo apontou e o programa conferiu, ela diz o item, mostra o texto do plano e o valor, e o sim já vem marcado: a
    pessoa confirma com o botão da página. Sem certeza, a pergunta vem em branco, e nenhum item provável aparece."""
    dito, plano, enviado = c["pedido"].get("linha_do_plano") or {}, c.get("plano") or {}, c.get("enviado") or {}
    demandas, sugerida = plano.get("demandas") or {}, plano.get("sugerida") or {}
    if any(k in enviado for k in DO_PLANO):
        escrita, marcada = enviado.get("demanda", ""), enviado.get("plano", "")
        achada = demanda_no_plano.achar(escrita, demandas, plano.get("ano") or 0)
        do_item = next((v["linhas"] for v in (sugerida, dito) if v.get("linhas") and _item(v["linhas"]) == enviado.get("plano_item")), [])
        linhas = demandas[achada] if achada else [] if escrita.strip() else do_item
        marcada = marcada or ("sim" if achada else "")
    elif dito.get("confirmado"):
        escrita, linhas, marcada = dito.get("demanda") or "", dito.get("linhas") or [], "fora" if dito.get("fora_do_plano") else "sim"
    else:
        escrita, linhas, marcada = "", sugerida.get("linhas") or [], "sim" if sugerida.get("linhas") else ""
    marcada = marcada if marcada in ("", "fora") else "sim"          # o rascunho de antes de 31/12/2026 guardava o número da linha, e quem escolheu uma linha disse que a compra está no plano
    pelo_modelo = bool(linhas) and not escrita.strip()
    recado = (plano.get("recado") or (demanda_no_plano.EM_DUVIDA if plano.get("em_duvida") and not marcada and not escrita.strip() else "")
              or (demanda_no_plano.PELO_MODELO if pelo_modelo and linhas == sugerida.get("linhas") else "") or (_nao_achei(escrita) if escrita.strip() and not linhas else ""))
    na_tela = {d: {"pergunta": demanda_no_plano.pergunta_da_tela(ls), "trecho": demanda_no_plano.trecho(ls)} for d, ls in demandas.items()}
    return (f'<fieldset data-assunto="plano" data-ano="{_e(plano.get("ano") or "")}">{_nome_da_parte("Plano anual de contratações", {"confirmado": False} if pelo_modelo and not dito.get("confirmado") else None)}'
            + _campo("demanda", "Número da demanda (DFD) no plano, como 630/2026", escrita, ' maxlength="20" autocomplete="off"')
            + ('<button class="br-button secondary small" type="button" data-sem-demanda hidden>Não tenho o número</button>' if plano.get("pergunta") else "")
            + f'<p class="ajuda" role="status" data-recado-do-plano>{_e(recado)}</p><div role="radiogroup" aria-labelledby="pergunta-do-plano">'
            f'<p id="pergunta-do-plano" data-pergunta-do-plano data-em-branco="{_e(demanda_no_plano.pergunta_da_tela([]))}"><strong>{_e(demanda_no_plano.pergunta_da_tela(linhas))}</strong></p>'
            f'<div data-trecho-do-plano>{"".join(f"<p>{_e(t)}</p>" for t in demanda_no_plano.trecho(linhas))}</div>'
            + _opcao("plano", "sim", "Sim", marcada == "sim", 1, exige="Diga se a compra está no plano anual.") + _opcao("plano", "fora", "Não", marcada == "fora", 2)
            + f'</div><p class="ajuda" role="status" data-fora-do-plano{"" if marcada == "fora" else " hidden"}>Fora do plano, a compra precisa da aprovação do secretário de Planejamento (Decreto 1.316/2024, artigo 14).</p>'
            f'<input type="text" hidden name="plano_item" value="{_e(_item(linhas) if pelo_modelo else "")}">'
            f'<script type="application/json" data-demandas>{json.dumps(na_tela, ensure_ascii=False).replace("<", chr(92) + "u003c")}</script></fieldset>')


def _item(linhas: list[dict]) -> str:
    """O item do plano como o formulário o devolve, 2026/458. A demanda de dois itens volta pelo número dela."""
    return f'{linhas[0]["ano"]}/{linhas[0]["numero"]}' if len(linhas) == 1 else ""


def _nao_achei(escrita: str) -> str:
    return f"Não achei a demanda {escrita.strip()} entre as da sua secretaria. Confira o número, ou responda à pergunta."


def _codigos_enviados(campos: dict[str, str]) -> list[str]:
    """As verbas que o formulário traz: a opção marcada e as que a pessoa acrescentou, cada uma uma vez."""
    marcada = campos.get("dotacao", "")
    mais = [*re.findall(r"[^|]+", campos.get("dotacao_mais", "")), campos.get("dotacao_outra", "") if marcada == "outra" else ""]
    return [c for c in dict.fromkeys(("" if marcada in ("outra", "registro") else marcada, *mais)) if c]


def _nome_da_verba(v: dict) -> str:
    return ". ".join(p[:1].upper() + p[1:] for p in (str(v.get("nome_da_acao") or ""), str(v.get("natureza") or "")) if p) or "Dotação"


def _verba_na_tela(entrada: str, conhecidas: dict[str, dict], lei: dict[str, dict]) -> dict:
    """A verba que a pessoa escolheu, procurou ou escreveu num texto, como a linha a mostra. A que está inteira na lei do orçamento não pergunta nada. Na outra a fonte é escolhida na lista:
    o número escrito ao lado do código nunca é a fonte, e no máximo deixa marcada a que é igual a ele (contato/fonte_do_dinheiro.py)."""
    escrita, escolhida = fonte_do_dinheiro.separar(entrada)
    sem, fonte, da_lei = verba_da_compra.com_a_fonte(escrita, lei, escolhida)
    codigo = verba_da_compra.inteiro(sem, fonte)
    if not lei or not codigo or codigo in lei:
        return {**conhecidas.get(codigo, {}), "codigo": codigo or escrita}
    nomes = next((v for c, v in lei.items() if c.startswith(f"{sem}.")), conhecidas.get(codigo, {}))
    return {**nomes, "codigo": codigo, "sem": sem, "fonte": fonte, "fontes": da_lei, "pergunta": True}


def _lista_das_fontes(v: dict) -> str:
    """As fontes oficiais, com as que a lei traz para o código no alto. A que já estava marcada e não é de nenhuma das duas listas, como 22600000, também aparece."""
    opcao = lambda f, nome: f'<option value="{f}"{" selected" if f == v.get("fonte") else ""}>{_e(f"{f} {nome}".strip()[:110])}</option>'          # noqa: E731
    da_lei, todas = v.get("fontes") or [], {f for uma in fonte_do_dinheiro.LISTA.values() for f, _ in uma}
    escrita = [f for f in [v.get("fonte")] if f and f not in da_lei and f not in todas]
    grupos = [("Na lei do orçamento, para este código", [(f, fonte_do_dinheiro.nome(f)) for f in da_lei]), ("A que você escreveu", [(f, fonte_do_dinheiro.nome(f)) for f in escrita]), *fonte_do_dinheiro.LISTA.items()]
    return '<option value="">Escolha a fonte</option>' + "".join(f'<optgroup label="{_e(nome)}">{"".join(opcao(f, n) for f, n in uma)}</optgroup>' for nome, uma in grupos if uma)


def _aviso_da_fonte(v: dict) -> str:
    if not v.get("fontes"):
        return FORA_DA_LEI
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


def bloco_da_dotacao(c: dict) -> str:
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
    marcada = "registro" if registro else next((v["codigo"] for v in vistas if v["codigo"] in da_lista), "outra" if ditas or not opcoes or enviado.get("dotacao") == "outra" else "")
    mais = list({v["codigo"]: v for v in vistas if v["codigo"] != marcada}.values())
    falta_a_lei = f' <span data-ano-da-lei>A lei do orçamento de {c["ano_da_compra"]} ainda não está no sistema, e os códigos são os de {c["ano_da_lei"]}.</span>' if c.get("ano_da_lei") and c["ano_da_lei"] != c["ano_da_compra"] else ""
    titulo = _nome_da_parte("Verba da compra (dotação orçamentária)", atual if opcoes or registro else None)
    return (f'<fieldset data-assunto="dotacao" data-da-verba>{titulo}{_de_onde(atual if atual.get("origem") else None)}<p class="ajuda">A CCOAF confirma depois se há dinheiro.{falta_a_lei}</p>'
            + "".join(_opcao("dotacao", d["codigo"], _nome_da_verba(d), d["codigo"] == marcada, n, d["codigo"]) for n, d in enumerate(opcoes))
            + _opcao("dotacao", "outra", "Nenhuma destas. Procurar na lei do orçamento" if opcoes else "Procurar na lei do orçamento", marcada == "outra", 8)
            + _opcao("dotacao", "registro", "É registro de preços, e a dotação fica para cada contrato", marcada == "registro", 9)
            + f'<div class="mais-verbas" data-mais-verbas{" hidden" if marcada == "registro" else ""}><input type="text" hidden name="dotacao_mais" value="{_e("|".join(map(_resposta, mais)))}">'
            f'<ul class="verbas" data-lista-das-verbas aria-label="Outras verbas desta compra">{"".join(map(_na_lista, mais))}</ul>'
            f'<button class="br-button secondary small" type="button" data-procura-a-verba{" hidden" if marcada == "outra" and not mais else ""}>Acrescentar outra verba</button>'
            f'<div data-busca-da-verba{"" if marcada == "outra" and not mais else " hidden"}><div class="br-input"><label for="procura-a-verba">Procure por palavra ou por código</label>'
            f'<input id="procura-a-verba" type="text" autocomplete="off" value="{_e(c.get("procura") or "")}"></div><ul class="verbas" data-achadas role="status"></ul></div>'
            f'<template data-molde-da-verba>{_na_lista({"codigo": "", "sem": "", "fonte": "", "pergunta": True})}</template></div></fieldset>')


def lista_da_lei(c: dict) -> str:
    """As verbas da secretaria na lei do orçamento, para a busca da página. Fica fora do campo, que o modelo troca quando responde. O navegador não executa este bloco, que é só dado."""
    return f'<script type="application/json" data-lei-do-orcamento>{json.dumps(c.get("lei") or [], ensure_ascii=False).replace("<", chr(92) + "u003c")}</script>'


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
             f'{"".join(_bloco_da_variacao(v, itens[v["item_id"]]) for v in c["pedido"]["variacoes"] if v["item_id"] in itens)}{bloco_do_plano(c)}{bloco_da_dotacao(c)}{lista_da_lei(c)}{bloco_do_preco(c["preco"])}'
             '<p class="explica" role="status" data-estado></p><div class="acoes"><button class="br-button primary" type="submit" name="acao" value="confirmar">Confirmar e seguir</button>'
             f'<a class="br-button secondary" href="{tc.endereco(base, tc.COMPRA, numero)}">Deixar para depois</a></div></form>')
    return tc.moldura("Complete o pedido", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def pagina_da_verba(*, base: str, cascata: dict, compra: dict, c: dict, de: str = "", erro: str = "", aviso: str = "") -> str:
    """Só o campo da verba, em qualquer etapa em que a compra está com quem escreve. É o lugar único: nenhum documento guarda o código no texto."""
    numero, visto = compra["processo"]["id"], c.get("visto")
    volta = tc.endereco(base, tc.DOCUMENTO, numero, tipo=de) if de in etapas.NOMES_DOS_DOCUMENTOS else tc.endereco(base, tc.COMPRA, numero)
    ja = tc.recado("warning", "A CCOAF já disse que há dinheiro.", "Trocar a verba leva a compra de volta à requisição, e a CCOAF responde de novo.") if etapas.a_ccoaf_ja_respondeu(compra) else ""
    corpo = (f'{visual.faixa_de_erro(erro) if erro else ""}{tc.recado("info", "Seu texto foi gravado.", aviso) if aviso else ""}<div class="cabeca-compra"><h1>Verba da compra</h1></div>'
             f'<p class="sub">{_e(compra["processo"]["referencia"])}. A verba fica só aqui, e todos os documentos mudam juntos.</p>{ja}'
             f'<form id="verba-{numero}" class="filtros completar" method="post" action="{_e(base)}{ROTA}" autocomplete="off">{tc.escondidos(cascata, compra, de)}<input type="hidden" name="so" value="verba">'
             + ("" if visto is None else f'<input type="hidden" name="visto" value="{_e(visto)}">') + f'{bloco_da_dotacao(c)}{lista_da_lei(c)}'
             f'<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="verba">Guardar a verba</button><a class="br-button secondary" href="{volta}">Voltar sem mudar</a></div></form>')
    return tc.moldura("Verba da compra", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def pagina_fechada(*, base: str, cascata: dict, compra: dict) -> str:
    """Depois do estudo aprovado nada daqui se grava, menos a verba. A página dizia isso só no fim, com o formulário inteiro já preenchido de novo pela pessoa (31/12/2026)."""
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
    plano = campos.get("plano", "")
    do_plano = {nome: dito for nome, campo in (("demanda", "demanda"), ("item", "plano_item")) if (dito := campos.get(campo, "")[:40])}
    precos = {nome[7:]: valor for nome, valor in campos.items() if nome.startswith("medida_") and re.fullmatch(CHAVE_DA_MEDIDA, nome[7:])}
    visto = {"visto": int(campos["visto"])} if re.fullmatch(r"\d{1,12}", campos.get("visto", "")) else {}
    return {**({"precos": precos} if precos else {}), **visto, "motivo": {**{k: campos.get(k, "") for k in ("motivo", "prioridade", "vinculo")}, "data": _em_iso(campos.get("data", ""))}, "entrega": {"endereco": campos.get("endereco", ""), "partes": campos.get("partes", ""), "cada_dias": campos.get("cada_dias", ""), "prazo_dias": campos.get("prazo_dias", ""),
                        "prazo_uteis": campos.get("prazo_uteis") == "1"}, "variacoes": variacoes,
            # a página aberta antes de 31/12/2026 manda o número da linha do plano, e quem escolheu uma linha disse que a compra está no plano
            "plano": {"fora_do_plano": True} if plano == "fora" else {"no_plano": True, **do_plano} if plano else {}, "dotacao": da_verba(campos)}


def da_verba(campos: dict[str, str]) -> dict[str, Any]:
    """{"codigos": as verbas, na ordem} ou {"registro_de_precos": True}."""
    return {"registro_de_precos": True} if campos.get("dotacao") == "registro" else {"codigos": _codigos_enviados(campos)}


def com_o_digitado(c: dict, enviado: dict[str, Any]) -> dict:
    """A página recusada volta com o que a pessoa escreveu e com as opções que ela marcou, e o que o modelo responder depois não troca nada disso (data-mexeu, no compra.js)."""
    c["mexeu"], c["perguntas"] = "motivo dotacao plano", {}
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
    c["recusada"] = True
    com_o_digitado(c, do_formulario(campos))["enviado"] = {k: campos.get(k, "") for k in NOMES_DO_ENVIO}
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
    cascata = ler_cascata()
    compra = fonte.compra(usuario_id, numero) if numero is not None else None
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    if (campos if metodo == "POST" else consulta).get("so") == "verba":
        return _a_verba(tela, metodo, consulta, campos, fonte, usuario_id, cascata, compra, base)
    if metodo == "GET" and not ainda_muda(compra["processo"]["etapa"]):
        return tela._resposta(200, pagina_fechada(base=base, cascata=cascata, compra=compra))
    if metodo == "POST" and campos.get("acao") == "medidas":
        preco = fonte.medidas_do_preco(usuario_id, numero)                   # 202 enquanto a pesquisa do objeto não termina: a página pergunta de novo
        return tela._resposta(200 if preco["prontas"] else 202, bloco_do_preco(preco))
    c, erro = None, ""                                                      # montar as sugestões é a parte cara, e quem confirmou não volta a esta página
    if metodo == "POST" and campos.get("acao") == "modelo":
        c = fonte.complemento(usuario_id, numero)
        if c["perguntas"] and (respostas := tela.perguntar_ao_modelo({k: {**p, "modelo": MODELOS[k], "esforco": ESFORCOS[k]} for k, p in c["perguntas"].items()})):
            c = fonte.o_modelo_disse(usuario_id, numero, respostas)
        return tela._resposta(200, bloco_da_dotacao(c))
    if metodo == "POST" and campos.get("acao") == "plano":                    # a pessoa disse que não tem o número da demanda. O que o modelo já respondeu fica gravado, e ele não é perguntado de novo
        c = fonte.complemento(usuario_id, numero)
        if c["plano"]["pergunta"]:
            respostas = tela.perguntar_ao_modelo({"plano": {**c["plano"]["pergunta"], "modelo": MODELOS["plano"], "esforco": ESFORCOS["plano"]}})
            c = fonte.o_modelo_disse(usuario_id, numero, respostas) if respostas else c
            if not respostas:
                c["plano"]["recado"] = SEM_O_MODELO
        return tela._resposta(200, bloco_do_plano(c))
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
            return tela._redireciona(base, f"{_depois_de_confirmar(cascata, compra, enviado)}?processo={numero}&feito=completo")
        c = fonte.complemento(usuario_id, numero)
        fonte.guardar_rascunho(usuario_id, numero, para_o_rascunho({"prazo_uteis": "0", **campos}),
                               int(campos["chegou"]))                         # a caixa desmarcada não vem no envio, e o rascunho a guarda como desmarcada
        erro, c = "Nada foi gravado: " + retorno["recusado"] + ".", recusado(c, campos)
    if not erro:
        c = com_o_rascunho(fonte.complemento(usuario_id, numero))
    aviso = tc.AVISOS["aberta"].format(compra["processo"]["referencia"]) if consulta.get("feito") == "aberta" and not erro else ""
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, c=c, erro=erro, aviso=aviso))
