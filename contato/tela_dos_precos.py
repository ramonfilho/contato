"""A página da pesquisa de preços de uma compra (27/12/2026). Este arquivo é do pacote da pesquisa de preços: aqui está o encaixe, com os itens, o valor que a pesquisa devolve
(contato/pesquisa_de_precos.py) e os botões de enviar, fechar o valor e devolver, que já andam com a compra.

Enquanto a pesquisa não devolve preço nenhum, os botões ficam apagados e a página diz por quê.
"""
from __future__ import annotations

from typing import Any

from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.tela_visual import _e

SEM_PRECOS = "A pesquisa de preços ainda não trouxe os preços desta compra."


def pagina(*, base: str, cascata: dict, compra: dict, de: str, devolvendo: bool, erro: str = "") -> str:
    s, papel, numero = etapas.situar(compra), cascata["usuario"]["papel"], compra["processo"]["id"]
    precos, da_vez = compra["precos"], s["etapa"] == "pesquisa-de-precos"
    minha, passou = da_vez and etapas.e_a_vez_de(papel, compra, s), etapas.ORDEM[s["etapa"]] > etapas.ORDEM["pesquisa-de-precos"]
    por_item = {i["item_id"]: i for i in (precos or {}).get("itens", [])}
    dinheiro = lambda v: "" if v is None else visual.reais(visual.Decimal(str(v)))  # noqa: E731
    linhas = "".join(
        f'<tr><td>{_e(i["texto"])}</td><td class="num">{_e(visual.Decimal(str(i["quantidade"])).normalize().__format__("f").replace(".", ","))}</td><td>{_e(i["unidade"] or "")}</td>'
        f'<td class="num">{por_item.get(i["id"], {}).get("precos", 0)}</td><td class="num">{dinheiro(por_item.get(i["id"], {}).get("unitario"))}</td><td class="num">{dinheiro(por_item.get(i["id"], {}).get("total"))}</td></tr>'
        for i in compra["itens"])
    if passou:
        alto = tc.recado("success", "A pesquisa de preços está fechada.", f'A compra está na etapa {s["numero"]} de 9: {_e(s["nome"])}.')
    elif not da_vez:
        alto = tc.recado("info", "A pesquisa de preços ainda não começou.", "Ela começa depois da aprovação do estudo técnico.")
    elif precos is None:
        alto = tc.recado("warning", SEM_PRECOS)
    elif s["momento"] == "corrigir":
        alto = tc.recado("danger", "A pesquisa de preços foi devolvida para corrigir.", f'Motivo: {_e(s["motivo"])}')
    else:
        alto = tc.recado("info", s["falta"], "" if minha else _e(tc.com_quem(compra, papel, s)) + ".")
    botoes = devolver = ""
    comum = {"etapa": "pesquisa-de-precos"}
    preso = "" if precos else " disabled"
    if minha and s["momento"] in ("conferir", "corrigir"):
        botoes = (f'<form method="post" action="{_e(base)}{tc.PRECOS}">{tc.escondidos(cascata, compra, de, acao="enviou", por=etapas.SECRETARIA, **comum)}'
                  f'<button class="br-button primary" type="submit"{preso}>Enviar ao setor de compras</button></form>')
    elif minha and s["momento"] == "aprovar":
        abre = tc.endereco(base, tc.PRECOS, numero, de=de, devolver=1) + "#fim"
        botoes = tc.botoes_de_responder(base, cascata, compra, rota=tc.PRECOS, de=de, por=etapas.COMPRAS, sim="Fechar o valor", abre_devolver=abre)
        devolver = tc.formulario_de_devolver(base, cascata, compra, rota=tc.PRECOS, de=de, por=etapas.COMPRAS, aberto=devolvendo, para_quem="à secretaria")
    total = f'<p class="valor-da-compra">Valor da compra: <strong>{dinheiro(precos["total"])}</strong></p>' if precos and precos.get("total") is not None else ""
    estado = tc.etiqueta("ok", "check", "Fechada") if passou else tc.etiqueta("info", "clock", "Aberta") if da_vez else tc.etiqueta_do_estado("nao")
    corpo = (f'{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>Pesquisa de preços</h1>{estado}</div><p class="sub">{_e(compra["processo"]["referencia"])}</p>{alto}'
             f'<section class="area-tabela" aria-labelledby="h-precos"><div class="barra-tabela"><h2 id="h-precos">Itens ({len(compra["itens"])})</h2></div><div class="br-table tabela-plano"><div class="responsive" tabindex="0" '
             'role="region" aria-label="Preços dos itens"><table><thead><tr><th scope="col">Item</th><th scope="col" class="num">Quantidade</th><th scope="col">Unidade</th><th scope="col" class="num">Preços achados</th>'
             f'<th scope="col" class="num">Preço de cada um</th><th scope="col" class="num">Total</th></tr></thead><tbody>{linhas}</tbody></table></div></div></section>'
             f'<section class="fim-do-documento" id="fim">{total}<div class="acoes-linha">{botoes}{tc.botao_de_voltar(base, compra, de)}</div>{devolver}</section>')
    return tc.moldura("Pesquisa de preços", corpo, base=base, cascata=cascata, compra=compra, aqui="precos")


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, de = tc.numero_da_compra(entrada), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != "precos" else "compra"
    if numero is None:
        return tc.nao_achou(tela, base, cascata)
    erro = ""
    if metodo == "POST":
        feito, erro = tc.responder(tela, fonte, usuario_id, numero, campos)
        if not erro:
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito={feito}")
    compra = fonte.compra(usuario_id, numero)
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, de=de, devolvendo=consulta.get("devolver") == "1" or bool(erro and campos.get("acao") == "devolveu"), erro=erro))
