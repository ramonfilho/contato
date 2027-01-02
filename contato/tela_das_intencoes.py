"""O que a página diz da consulta às intenções de registro de preços, e a pergunta Entrar ou Não entrar (Decisão 424, 02/01/2027).

Entrada: compra["intencoes"], que contato/intencoes_de_registro.py monta. Saída: HTML. Aparece em três lugares:
1- `no_quadro`: no que se confirma antes do estudo técnico. A resposta vai no mesmo envio, sem clique a mais, e com a entrega só em outro estado ela já vem em Não entrar;
2- `caixa`: no alto da página do estudo, com a resposta gravada e um botão para trocar, enquanto o estudo está com a secretaria;
3- `na_compra`: na página da compra, com o caminho para responder. Depois do estudo ela só fica para quem vai entrar, até o dia de pedir.
Sem ninguém comprando o mesmo item, sai uma frase, e nenhuma pergunta. Sem as migrações 0081 e 0082, a frase é a de que a consulta ainda não foi feita.
Quando a lista mudou depois da resposta, as três dizem o que mudou e pedem a resposta de novo. `historico` leva cada resposta ao histórico da compra.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from contato import etapas_da_compra as etapas
from contato import frases_das_intencoes as intencoes
from contato import tela_da_compra as tc
from contato.tela_visual import _e

CAMPO, LISTA_VISTA, ACAO = "intencoes", "lista_vista", "responder_as_intencoes"
FALTA = "Escolha se a secretaria entra na compra do outro órgão."
ESPERA = "A secretaria ainda não respondeu se entra junto."
PERGUNTA_DO_ENVIO = "Campo Compra de outro órgão não preenchido, deseja seguir sem preencher?"          # como a do Avançar da página do pedido
POR_QUE_NAO = "O sistema sugere Não entrar, porque a entrega é só em outro estado."


def separar(valor: str) -> tuple[str | None, str | None]:
    """'nao' ou 'entrar:925040-2026-32'. Vazio quando a pessoa não respondeu."""
    resposta, _, qual = valor.partition(":")
    return resposta or None, qual or None


def _valor(a: Mapping[str, Any]) -> str:
    return f'{intencoes.ENTRAR}:{a["qual"]}'


def _venceu(a: Mapping[str, Any]) -> bool:
    return intencoes.venceu(a, tc.agora().date())


def _da_para_entrar(a: Mapping[str, Any], n: Mapping[str, Any]) -> bool:
    return intencoes.pode_entrar(a, n, tc.agora().date()) and a["qual"] != n["qual"]


def _quem_compra(n: Mapping[str, Any], com_botao: str = "") -> str:
    """Uma linha por órgão, com o que ele compra, onde entrega e até que dia aceita. `com_botao` traz {valor} no lugar da intenção."""
    linhas = ""
    for a in n["achadas"]:
        entra = com_botao.replace("{valor}", _e(_valor(a))).replace("Entrar nesta", "Manter a entrada nesta" if _venceu(a) else "Entrar nesta") if com_botao and _da_para_entrar(a, n) else ""
        prazo = intencoes.o_prazo_terminou(a) if _venceu(a) else f'Dá para pedir para entrar até {intencoes.dia(a["fim_em"])}.'
        linhas += (f'<li><strong>{_e(a["orgao"])}</strong> está abrindo registro de preços. {_e(intencoes.o_que_compra(a)).replace("R$ ", "R$&nbsp;")}. {_e(intencoes.onde_entrega(a))}. '
                   f'{_e(prazo)}{_e(intencoes.de_quando(a))}{entra}</li>')
    falta = " ".join(x for x in (intencoes.sem_leitura(n), intencoes.sem_procura(n)) if x)
    return f"<ul>{linhas}</ul>" + (f"<p>{_e(falta)}</p>" if falta else "")


def _o_que_mudou(n: Mapping[str, Any], compra: dict) -> str:
    """O que mudou desde a última resposta, ou desde a consulta que não tinha achado ninguém, e qual era a resposta."""
    if not n["mudou"]:
        return ""
    antes = n["antes"]
    era = f'<p>A resposta era: {_e(intencoes.a_decisao(antes))}. {_e(_quem_respondeu(compra, antes))}{" Responda de novo." if n["achadas"] else ""}</p>' if antes else ""
    return f'<div class="mudou"><p><strong>Mudou depois da {"resposta" if antes else "última consulta"}:</strong></p><ul>{"".join(f"<li>{_e(x)}</li>" for x in n["mudou"])}</ul>{era}</div>'


def _quem_respondeu(compra: dict, dita: Mapping[str, Any]) -> str:
    return f'Respondido por {tc.quem_fez(compra, dita["usuario_id"], True)}, {tc.quando(dita["gravada_em"])}.'


def falta_responder(compra: Mapping[str, Any]) -> bool:
    n = compra.get("intencoes")
    return bool(n and n["achadas"] and not n["resposta"])


def pergunta_do_envio(compra: Mapping[str, Any]) -> str:
    """No botão que envia o estudo, ou a justificativa de seguir sem ele. A resposta que falta é citada como os campos vazios da página do pedido, e não segura o envio."""
    return f' data-ui-pergunta="{PERGUNTA_DO_ENVIO}" data-sim="Sim, seguir" data-nao="Não, preencher" data-perigo="nao"' if falta_responder(compra) else ""


def _titulo(n: Mapping[str, Any]) -> str:
    return "Outro órgão está comprando o mesmo item" if len(n["achadas"]) == 1 else f'{len(n["achadas"])} órgãos estão comprando o mesmo item'


_NORMA = f'<span class="norma">({intencoes.NORMA})</span>'


def _sem_a_consulta(onde: str = "div") -> str:
    return f'<{onde} class="lembrete-de-fora das-intencoes"><p>{_e(intencoes.SEM_A_CONSULTA)} {_NORMA}</p></{onde}>'


def no_quadro(compra: Mapping[str, Any], digitado: str | None = None) -> str:
    n = compra.get("intencoes")
    if n is None:
        return _sem_a_consulta()
    if not n["achadas"]:
        return f'<div class="lembrete-de-fora das-intencoes">{_o_que_mudou(n, compra)}<p>{_e(intencoes.ninguem(n))} {_NORMA}</p></div>'
    marcado = digitado or (_valor({"qual": n["qual"]}) if n["resposta"] == intencoes.ENTRAR else n["resposta"] or n["sugestao"] or "")
    uma = len(n["achadas"]) == 1

    def opcao(numero: int, valor: str, texto: str, ajuda: str = "") -> str:
        return (f'<div class="br-radio"><input id="intencao-{numero}" type="radio" name="{CAMPO}" value="{_e(valor)}"{" checked" if valor == marcado else ""} required data-falta="{FALTA}">'
                f'<label for="intencao-{numero}">{texto}</label></div>{ajuda}')
    entra = "".join(opcao(k, _valor(a), "Entrar" if uma else f'Entrar na de {_e(a["orgao"])}, {_e(a["numero"])}', "" if _venceu(a) else f'<p class="ajuda como-entrar">{_e(intencoes.como_entrar(a))}</p>') for k, a in enumerate(n["achadas"], 1))
    return (f'<div class="lembrete-de-fora das-intencoes" role="radiogroup" aria-labelledby="h-intencoes"><h3 id="h-intencoes">{_titulo(n)}. A secretaria entra junto?</h3>{_o_que_mudou(n, compra)}{_quem_compra(n)}'
            f'<input type="hidden" name="{LISTA_VISTA}" value="{intencoes.vista(n)}">{entra}{opcao(0, intencoes.NAO, "Não entrar" if uma else "Não entrar em nenhuma")}'
            f'<p class="quieto">{_e(POR_QUE_NAO) + " " if n["sugestao"] else ""}{_e(intencoes.quando_consultou(n))} A resposta fica escrita no estudo técnico. {_NORMA}</p></div>')


def _resposta(compra: dict, n: Mapping[str, Any], com_o_fim: bool = True) -> str:
    """Não entrar, respondido por Fulana hoje, às 10:12. Em Entrar, também o que fazer e até que dia, ou que o prazo terminou, quando a linha do órgão não está logo acima para dizer."""
    quem = _quem_respondeu(compra, n)
    fica = intencoes.a_escolhida(n)
    depois = "" if not fica else intencoes.como_entrar(fica) if not _venceu(fica) else intencoes.o_prazo_terminou(fica) if com_o_fim else ""
    return f'Resposta: <strong>entrar na compra de {_e(fica["orgao"])}</strong>. {_e(quem)}{"<br>" if depois else ""}{_e(depois)}' if fica else f"Resposta: <strong>não entrar</strong>. {_e(quem)}"


def caixa(base: str, cascata: dict, compra: dict, de: str) -> str:
    """Na página do estudo. Cada botão já grava, e o quadro do estudo muda junto."""
    n = compra.get("intencoes")
    if not (n and n["gravada"]) and (compra.get("cancelada") or etapas.situar(compra)["etapa"] != "estudo-tecnico"):          # a compra que passou do estudo antes desta consulta existir
        return ""
    if n is None:
        return _sem_a_consulta("section")
    if not n["achadas"]:
        return f'<section class="lembrete-de-fora das-intencoes" id="intencoes">{_o_que_mudou(n, compra)}<p>{_e(intencoes.ninguem(n))} {_NORMA}</p></section>'
    pode = etapas.pode_responder_as_intencoes(cascata["usuario"], compra)
    botao = f'<button class="br-button secondary small" type="submit" name="{CAMPO}" value="{{valor}}">{"Entrar" if len(n["achadas"]) == 1 else "Entrar nesta"}</button>'
    nao = (f'<button class="br-button {"primary" if n["sugestao"] else "secondary"} small" type="submit" name="{CAMPO}" value="{intencoes.NAO}">{"Não entrar" if len(n["achadas"]) == 1 else "Não entrar em nenhuma"}</button>'
           if n["resposta"] != intencoes.NAO else "")
    dita = f"<p>{_resposta(compra, n, com_o_fim=False)}</p>" if n["resposta"] else f'<p>{_e(POR_QUE_NAO) if n["sugestao"] else FALTA if pode else ESPERA}</p>'
    if pode and len(n["achadas"]) == 1:          # com um órgão só, os dois botões ficam lado a lado
        a = n["achadas"][0]
        nao, botao = (botao.replace("{valor}", _e(_valor(a))) if _da_para_entrar(a, n) else "") + nao, ""
    dentro = (f'<h2>{_titulo(n)}</h2>{_o_que_mudou(n, compra)}{_quem_compra(n, botao if pode else "")}{dita}{_se_pode(pode, nao)}<p class="quieto">{_e(intencoes.quando_consultou(n))} {_NORMA}</p>')
    if not pode:
        return f'<section class="lembrete-de-fora das-intencoes" id="intencoes">{dentro}</section>'
    return (f'<form class="lembrete-de-fora das-intencoes" id="intencoes" method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao=ACAO, tipo="estudo_tecnico", **{LISTA_VISTA: intencoes.vista(n)})}{dentro}</form>')


def _se_pode(pode: bool, botao: str) -> str:
    return f'<div class="acoes-linha">{botao}</div>' if pode and botao else ""


def na_compra(base: str, cascata: dict, compra: dict) -> str:
    """Na página da compra: enquanto ela está no estudo, o que há e o caminho para responder. Depois dele, só a que entra na compra do outro órgão vê até que dia dá para pedir."""
    n = compra.get("intencoes")
    if compra.get("cancelada"):
        return ""
    if n is None:
        return _sem_a_consulta("section") if etapas.situar(compra)["etapa"] == "estudo-tecnico" else ""
    fica = intencoes.a_escolhida(n)
    if etapas.situar(compra)["etapa"] != "estudo-tecnico" and not (fica and date.fromisoformat(fica["fim_em"]) >= tc.agora().date()):
        return ""
    if not n["achadas"]:
        dentro = f"{_o_que_mudou(n, compra)}<p>{_e(intencoes.ninguem(n))} {_NORMA}</p>"
    elif n["resposta"]:
        dentro = f"<p>{_resposta(compra, n)} {_NORMA}</p>"
    else:
        vai = f'<p><a class="br-button secondary" href="{tc.pagina_do_documento(base, compra, "estudo_tecnico", "compra")}#intencoes">Ver e responder</a></p>' if etapas.pode_responder_as_intencoes(cascata["usuario"], compra) else ""
        dentro = f"{_o_que_mudou(n, compra)}<p>{_titulo(n)}. {FALTA if vai else ESPERA} {_NORMA}</p>{vai}"
    return f'<section class="lembrete-de-fora das-intencoes" aria-label="Registro de preços de outro órgão">{dentro}</section>'


def historico(compra: Mapping[str, Any]) -> list[dict[str, str]]:
    return [{"em": r["gravada_em"], "oque": f"Compra de outro órgão: {intencoes.a_decisao(r)}", "quem": tc.quem_fez(compra, r["usuario_id"], True)} for r in (compra.get("intencoes") or {}).get("respostas", ())]


def gravar(fonte: Any, usuario_id: int, numero: int, compra: Mapping[str, Any], campos: Mapping[str, str]) -> str:
    """Grava a resposta do quadro de antes do estudo, ou só a consulta quando não há ninguém. Volta a frase do erro, ou vazio. Quem surgiu depois de a página abrir não segura o envio:
    a pergunta aparece na página do estudo."""
    n = compra.get("intencoes")
    if n is None or n["copiada_em"] is None:
        return ""
    resposta, qual = separar(campos.get(CAMPO, ""))
    if n["achadas"] and resposta is None:
        return f"{FALTA} Nada foi gravado ainda." if campos.get(LISTA_VISTA) else ""
    if not n["achadas"] and resposta == intencoes.NAO:          # a intenção que a pessoa viu acabou enquanto a página estava aberta. Em Entrar a gravação recusa, e diz que o prazo terminou
        resposta = qual = None
    r = fonte.responder_as_intencoes(usuario_id, numero, resposta, qual, campos.get(LISTA_VISTA, ""))
    return tc.a_recusa(r["recusado"]) if "recusado" in r else ""
