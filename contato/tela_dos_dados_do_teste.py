"""A página Dados do teste (27/12/2026), só para quem é da Bring: quando o teste acabou, se a prefeitura contratou, o que sairia e o botão que tira as contas e os nomes.

A regra inteira mora em contato/dados_do_teste.py e na função do banco, que confere tudo de novo: contrato assinado, confirmação e prazo."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from contato import tela_visual as visual

ROTA = "/dados-do-teste"
_e = visual._e
PALAVRA = "APAGAR"       # a mesma de contato/dados_do_teste.py, que a tela não importa para não carregar o banco. O teste confere que as duas são iguais


def _dia(texto: str) -> str:
    return visual.data_br(dt.date.fromisoformat(texto))


def _formulario(base: str, token: str, acao: str, dentro: str, botao: str) -> str:
    return (f'<form class="filtros" method="post" action="{_e(base)}{ROTA}" autocomplete="off"><input type="hidden" name="token" value="{_e(token)}">'
            f'<input type="hidden" name="acao" value="{acao}">{dentro}<div class="acoes"><button class="br-button secondary" type="submit">{botao}</button></div></form>')


def _onde_esta(e: dict[str, Any]) -> str:
    if e["apagado_em"]:
        return f'As contas e os nomes saíram em {_dia(e["apagado_em"])}. Foram {e["apagou"]["contas"]} contas e {e["apagou"]["nomes_digitados"]} campos com nome digitado.'
    if e["contratou_em"]:
        return f'A prefeitura assinou o contrato em {_dia(e["contratou_em"])}. Nada sai.'
    if not e["terminou_em"]:
        return "O teste ainda não acabou. Quando acabar, grave aqui o último dia dele."
    quando = (f'O aviso chegou em ramon@bring-data.com em {_dia(e["avisado_em"])}, e as contas podem sair a partir de {_dia(e["sai_em"])}.' if e["avisado_em"] else
              f'O aviso chega em ramon@bring-data.com pela rotina do dia, de {_dia(e["aviso_em"])} em diante. As contas só podem sair sete dias depois dele, e não antes de {_dia(e["sai_em"])}.')
    return f'O teste acabou em {_dia(e["terminou_em"])}. {quando} Nada sai sem a sua confirmação nesta página.'


def _nomes_a_conferir(nomes: list[dict[str, Any]]) -> str:
    """Cada nome já vem marcado para sair, com os trechos embaixo. O campo visto_N diz ao banco que a pessoa teve o nome na frente dela."""
    if not nomes:
        return ""
    itens = "".join(
        f'<div class="br-checkbox"><input id="t-nome-{n}" name="tirar_{n}" type="checkbox" value="{_e(x["nome"])}" checked><label for="t-nome-{n}">{_e(x["nome"])}</label></div>'
        f'<input type="hidden" name="visto_{n}" value="{_e(x["nome"])}"><ul class="ajuda">'
        + "".join(f'<li>Compra {int(t["compra"])}: {_e(t["trecho"])}</li>' for t in x["trechos"])
        + (f'<li>E mais {x["quantos"] - len(x["trechos"])} trechos.</li>' if x["quantos"] > len(x["trechos"]) else "") + "</ul>" for n, x in enumerate(nomes))
    return ('<fieldset class="nomes-a-conferir"><legend>Confira estes nomes antes</legend><p class="ajuda">Eles têm uma palavra só, ou são iguais ao de uma conta que fica, e a mesma palavra '
            f'pode ser outra coisa no texto. O nome marcado sai de todos os trechos dele. Desmarque o que não é nome de pessoa.</p>{itens}</fieldset>')


def pagina(*, base: str, cascata: dict, e: dict[str, Any], erro: str = "") -> str:
    token, aberto = cascata["token"], not e["apagado_em"] and not e["contratou_em"]
    contas = "".join(f"<li>{_e(c['nome'])}, {_e(c['secretaria'])}</li>" for c in e["contas"]) or "<li>Nenhuma conta.</li>"
    resto = "" if not aberto else (
        f'<h2>O que sairia</h2><p>Cada conta desta lista vira o cargo e a secretaria, e {e["nomes_digitados"]} nomes digitados nas compras são retirados. As compras e os documentos ficam, sem nome.</p>'
        f"<ul>{contas}</ul><h2>O que você pode gravar</h2>"
        + _formulario(base, token, "terminou", visual._campo_data("t-fim", "dia", "Último dia do teste", e["terminou_em"] or ""), "Gravar o fim do teste")
        + _formulario(base, token, "contratou", visual._campo_data("t-contrato", "dia", "Dia do contrato assinado", ""), "Gravar o contrato"))
    if aberto and e["ja_pode"]:
        resto += _formulario(base, token, "apagar", _nomes_a_conferir(e.get("a_conferir") or []) + f'<div class="br-input"><label for="t-palavra">Para tirar as contas e os nomes, escreva {PALAVRA}</label>'
                             '<input id="t-palavra" name="palavra" type="text" maxlength="10" autocapitalize="characters" required><p class="ajuda">Não há volta.</p></div>', "Tirar as contas e os nomes")
    corpo = (f'<div class="cabeca"><div><h1>Dados do teste</h1><p class="sub">{_e(e["prefeitura"])}</p></div></div>{visual.faixa_de_erro(erro) if erro else ""}<p>{_e(_onde_esta(e))}</p>{resto}')
    return visual.pagina_com_casca("Dados do teste", corpo, base=base, cascata=cascata, ativo="dados-do-teste", migalhas=[("Início", f"{base}/"), ("Dados do teste", None)])


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    cascata = ler_cascata()
    if cascata["usuario"].get("ve_custo") is not True:
        return tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base, cascata))
    if metodo == "GET":
        return tela._resposta(200, pagina(base=base, cascata=cascata, e=fonte.teste(usuario_id, "estado")))
    acao, dia, r = campos.get("acao", ""), tela._data(campos.get("dia", "")), {"recusado": "o pedido veio incompleto"}
    if acao in ("terminou", "contratou"):
        r = fonte.teste(usuario_id, "marcar", {f"{acao}_em": dia.isoformat()}) if dia else {"recusado": "escreva o dia assim: 31/12/2026"}
    elif acao == "apagar":
        r = fonte.teste(usuario_id, "apagar", {"palavra": campos.get("palavra", "").upper(), **{
            lista: [v for k, v in campos.items() if re.fullmatch(prefixo + r"_\d{1,4}", k)] for lista, prefixo in (("vistos", "visto"), ("tirar", "tirar"))}})
        fonte.esquecer_cascata()
    if "recusado" in r:
        return tela._resposta(400, pagina(base=base, cascata=cascata, e=fonte.teste(usuario_id, "estado"), erro=f'Nada foi gravado: {r["recusado"]}.'))
    return {**tela._redireciona(base, ROTA), "registro": {"detalhe": f"teste-{acao}"}}
