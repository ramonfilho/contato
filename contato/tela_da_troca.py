"""O que as páginas mostram da troca do item e do cancelamento do pedido (Decisões 1410, 413 e 414, 01/01/2027).

Entrada: a compra como compra_em_andamento.ler a devolve. Processamento: as regras de quem pode e até quando são de contato/troca_do_item.py. Aqui só se escreve.
Saída: as linhas e os textos da página Novo pedido quando ela troca o item (/pedido?troca=N, contato/tela_visual.py), e os pedaços da página da compra (contato/tela_da_compra.py): o botão de trocar,
o cancelamento, o que mudou e o histórico. Como se prova: tests/test_troca_do_item.py e tests/test_troca_no_navegador.py."""
from __future__ import annotations

from typing import Any

from contato import complemento_do_pedido, estudo_dispensado, troca_do_item
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.tela_visual import _e

pode = troca_do_item.pode_trocar
EDITAR = "Editar pedido"
LEGENDA = "Mude o item, a quantidade ou a unidade, elimine uma linha ou ponha mais uma. A linha em que você não mexe fica como está."
AO_TROCAR = "Mudar a quantidade ou a unidade, ou eliminar uma linha, não muda o resto do pedido. Com um item novo, ou trocado por outro, você responde de novo ao plano anual e escolhe de novo o modelo."
REFAZ = {"modelo": "O modelo saiu, e você escolhe outro.", "estudo": "O estudo técnico que estava escrito sai da compra, com as correções feitas nele, e o sistema escreve outro.",
         "aprovacao": "O envio que esperava aprovação foi retirado.",
         "complemento": "O plano anual é perguntado de novo. O que você escreveu continua lá.",
         "rascunho": "O que você escreveu na página do pedido continua lá, para você conferir.",
         "justificativa": "A frase que você escreveu para seguir sem o estudo técnico continua guardada. Confira se ela ainda vale para o pedido de agora."}


def linhas(compra: dict, da_pessoa: str) -> list[dict]:
    """As linhas do pedido como estão gravadas, com o item de cada uma já escolhido."""
    return [{"n": n, "item_id": i["id"], "texto": i["texto"], "quantidade_digitada": tc.quantidade_falada(i["quantidade"]), "unidade": i["unidade"] or "", "busca": "", "procura": "", "aplicada": i["texto"],
             "item": f'{i["tipo"]}:{i["codigo"]}' if i["codigo"] else visual.SEM_ITEM, "marca": da_pessoa + i["texto"]} for n, i in enumerate(compra["itens"], 1)]


def ate_quando(compra: dict) -> str:
    """O limite da troca nesta compra (Decisão 413). Vale o caminho já gravado do estudo e, sem ele, o que a forma da compra pede agora."""
    caminho = compra["sem_estudo"].get(estudo_dispensado.CAMINHO) or estudo_dispensado.que_caminho(compra)
    return {estudo_dispensado.ESCREVER: "até a aprovação do estudo técnico", estudo_dispensado.SEGUIR: "até a compra passar para os preços"}.get(caminho, "até a justificativa ser aceita")


def _ultima(compra: dict) -> int:
    return compra["trocas"][-1]["id"] if compra.get("trocas") else 0


def dados(base: str, compra: dict, visto: str | None = None) -> dict[str, Any]:
    """O que a página Novo pedido troca quando é de um pedido aberto. O aviso diz, antes do clique, o que vai ser refeito. `visto` é a última troca que a página já mostrava."""
    numero, visto = compra["processo"]["id"], visto if visto and visto.isdigit() else str(_ultima(compra))
    d = compra["documentos"].get("estudo_tecnico")
    avisos = ["O estudo técnico que já está escrito sai da compra, com as correções feitas nele, e o sistema escreve outro para o item novo." if d and d["prontas"] else
              "O estudo técnico que o sistema está escrevendo para, e ele escreve outro para o item novo." if d else "",
              "O envio que espera aprovação é retirado." if tc.etapas.situar(compra)["momento"] in ("aprovar", "justificativa") else "",
              "A frase que você escreveu para seguir sem o estudo técnico fica, e você confere se ela ainda vale." if estudo_dispensado.porque_da_pessoa(compra) else ""]
    do_resto = f'<p class="ajuda">{AO_TROCAR}</p>' if compra["modelo"] or compra.get("pedido_andou") else ""
    leva = f' <a href="{tc.pagina_do_documento(base, compra, "estudo_tecnico", "compra")}">Ver o estudo técnico de agora</a>' if d and d["prontas"] else ""

    def pagina(dentro: str, cascata: dict) -> str:
        corpo = f'<div class="titulo-pagina"><h1>{EDITAR}</h1></div><p class="sub">{_e(compra["processo"]["referencia"])}. O pedido muda {ate_quando(compra)}.</p>\n{dentro}'
        return tc.moldura(EDITAR, corpo, base=base, cascata=cascata, compra=compra, aqui="troca")
    return {"rascunho": f"troca-{numero}-{_ultima(compra)}", "legenda": LEGENDA, "pagina": pagina,
            "campos": f'<input type="hidden" name="troca" value="{numero}"><input type="hidden" name="visto" value="{_e(visto)}">',
            "voltar": f'<a class="br-button secondary" href="{tc.endereco(base, "/completar", numero)}">Voltar sem mudar</a>',
            "aviso": do_resto + (tc.recado("warning", "Se você mudar o pedido, o que dependia dele é refeito.", _e(" ".join(a for a in avisos if a)) + leva) if any(avisos) else "")}


def botao_de_trocar(base: str, cascata: dict, compra: dict) -> str:
    return f'<a class="br-button secondary small" href="{_e(base)}/pedido?troca={compra["processo"]["id"]}">{EDITAR}</a>' if pode(cascata["usuario"], compra) else ""


def trocar_ou_cancelar(base: str, cascata: dict, compra: dict, aberto: bool) -> str:
    """Por que o item não muda mais, e o cancelamento, que só a conta que abriu o pedido vê."""
    quem, numero, fechado = cascata["usuario"], compra["processo"]["id"], troca_do_item.passou_do_estudo(compra) and not compra.get("cancelada")
    if not compra.get("edita_o_pedido"):
        return ""
    cancela, dito = troca_do_item.pode_cancelar(quem, compra), ""
    if fechado and troca_do_item.ainda_cancela(compra) and (cancela or tc.etapas.SECRETARIA in tc.etapas.faz_a_parte_de(quem, compra)):
        porque = "O estudo técnico já foi aprovado" if estudo_dispensado.aprovado(compra) else "A compra já passou do estudo técnico"
        quem_pode = "cancele este pedido e faça outro" if cancela else f'o pedido precisa ser cancelado por quem o abriu, {tc.quem_fez(compra, compra["processo"]["aberto_por"])}, e outro é feito do zero'
        dito = f'<p class="quieto">{_e(porque)}, e o item não muda mais. Para comprar outro item, {_e(quem_pode)}.</p>'
    if not cancela:
        return dito
    return (f'{dito}<p><a class="br-button secondary small" href="{tc.endereco(base, "/completar", numero, cancelar=1)}#cancelar" data-abre="cancelar">Cancelar o pedido</a></p>'
            f'<form class="devolver" id="cancelar" method="post" action="{_e(base)}{tc.COMPRA}"{"" if aberto else " hidden"}>{tc.escondidos(cascata, compra, "", acao="cancelar")}'
            '<p>O pedido cancelado não volta. Ele continua na lista de compras, e os documentos dele ficam guardados.</p><div class="acoes-linha">'
            '<button class="br-button primary" type="submit">Cancelar este pedido</button><button class="br-button secondary" type="button" data-fecha="cancelar">Não cancelar</button></div></form>')


def corrigido_antes(compra: dict) -> str:
    """O que uma pessoa escreveu no estudo do item de antes, com o texto inteiro, enquanto o item ainda pode mudar."""
    partes = compra.get("corrigido_antes") or []
    if not partes or troca_do_item.passou_do_estudo(compra):
        return ""
    return ('<details class="corrigido-antes"><summary>O que foi corrigido no estudo técnico do item de antes</summary><p class="ajuda">O estudo do item novo não leva estes textos. Copie o que ainda servir.</p>'
            + "".join(f'<p><strong>{_e(p["titulo"])}</strong></p><p>{_e(p["texto"]).replace(chr(10), "<br>")}</p>' for p in partes) + "</details>")


def _dito(lado: dict) -> str:
    unidade = complemento_do_pedido.quantos(lado["quantidade"], lado["unidade"]).partition(" ")[2]
    return f'{tc.quantidade_falada(lado["quantidade"])} {unidade} de {lado["texto"]}' + (f' (item {lado["codigo"]}: {lado["descricao"]})' if lado["codigo"] else "")


def _a_mudanca(m: dict) -> str:
    if not m["antes"]:
        return f"Entrou {_dito(m['depois'])}."
    return f"Era {_dito(m['antes'])}. Agora é {_dito(m['depois'])}." if m["depois"] else f"Saiu {_dito(m['antes'])}."


def o_que_mudou(compra: dict) -> str:
    """Logo depois da troca: o que era, o que ficou e o que é refeito."""
    if not compra.get("trocas"):
        return ""
    t = compra["trocas"][-1]
    itens = "".join(f"<li>{_e(_a_mudanca(m))}</li>" for m in t["mudou"]) + "".join(f"<li>{_e(REFAZ[r])}</li>" for r in t["refaz"] if r not in ("modelo", "complemento", "rascunho"))          # estes três saem em por_que_de_novo
    return tc.recado("info", "O pedido foi mudado. Veja o que mudou.", f"<ul>{itens}</ul>")


def por_que_de_novo(compra: dict) -> str:
    """Uma frase, enquanto a pessoa não responde de novo ao que era do item de antes."""
    refez = {r for t in compra.get("trocas") or () if not troca_do_item.so_ajusta(t) for r in t["refaz"]}
    if not refez or troca_do_item.passou_do_estudo(compra):
        return ""
    do_plano = ("complemento" in refez or "rascunho" in refez) and "plano" in (compra.get("falta_no_pedido") or ())
    do_modelo = "modelo" in refez and compra["modelo"] is None and not compra.get("de_obra")
    faltam = ["responda de novo ao plano anual"] * do_plano + ["escolha de novo a compra que serve de modelo"] * do_modelo
    return f'<p class="explica" data-item-novo>Um item deste pedido é novo ou foi trocado por outro. Por isso, {" e ".join(faltam)}.</p>' if faltam else ""


def historico(compra: dict) -> list[dict[str, str]]:
    saida = [{"em": t["feita_em"], "oque": "Editou o pedido", "quem": tc.quem_fez(compra, t["usuario_id"], True),
              "motivo": " ".join([*map(_a_mudanca, t["mudou"]), *(REFAZ[r] for r in t["refaz"] if r not in ("complemento", "rascunho", "justificativa"))])} for t in compra.get("trocas", ())]
    if c := compra.get("cancelada"):
        saida.append({"em": c["gravado_em"], "oque": "Cancelou o pedido", "quem": tc.quem_fez(compra, c["usuario_id"])})
    return saida
