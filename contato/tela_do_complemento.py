"""Complete o pedido: a entrega, os tamanhos, a linha do plano anual e a dotação, numa página só, que abre logo depois de Abrir pedido (27/12/2026).

Entrada: o que complemento_do_pedido.ler devolve, com cada campo já preenchido pela melhor sugestão. Processamento: a página abre na hora, e o compra.js pede ao modelo, sem
travar a pessoa, a linha do plano e a dotação (acao=modelo), que voltam no lugar das primeiras. Sem JavaScript, fica a sugestão da hora. Saída: a pessoa confere, troca o que
estiver errado e confirma tudo num botão. O campo recusado volta com o que ela digitou e com a frase do que falta.
"""
from __future__ import annotations

import re
from typing import Any

from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.complemento_do_pedido import MAXIMO_DE_TAMANHOS, NOMES_DA_VARIACAO, PRIORIDADES
from contato.tela_visual import _e

ROTA = "/completar"
INTERVALOS = (("7", "toda semana"), ("15", "a cada 15 dias"), ("30", "todo mês"), ("60", "a cada 2 meses"), ("90", "a cada 3 meses"), ("180", "a cada 6 meses"))
SUGERIDA = ' <span class="br-tag sit info">Sugerida</span>'
CHAVE_DA_MEDIDA = r"[a-z0-9_]{1,80}"
LINHAS_LIVRES = 2                         # linhas vazias depois dos tamanhos sugeridos
# Medido em 27/12/2026. A linha do plano, em 35 compras de 2026: a certa em primeiro em 34 e entre as 3 em 35, por 0,7 centavo de dólar e 1,5 s. A pergunta com o plano inteiro custava 4,3.
# A dotação, em 70 compras e seis rodadas: em primeiro de 31 a 34 e entre as 3 de 44 a 47 com o modelo pequeno, por 0,06 centavo. O maior dava 34 e 45, por 0,43, e o pedido passava de 1 centavo.
MODELOS = {"plano": "claude-sonnet-5-6", "dotacao": "claude-haiku-5-5", "motivo": "claude-haiku-5-5"}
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


def bloco_do_motivo(c: dict) -> str:
    """O que o documento de formalização da demanda pede além do pedido: o motivo, a data, a prioridade e a ligação com outro pedido."""
    m = c["pedido"]["motivo"] or {"motivo": "", "data": "", "prioridade": PRIORIDADES[1], "vinculo": "", "origem": ""}
    outros = [("", "Não depende"), *((o["referencia"], f'{o["referencia"]}: {o["itens"]}') for o in c.get("outros_pedidos", []))]
    return (f'<fieldset data-assunto="motivo"><legend>Por que e para quando</legend>{_de_onde(m)}<div class="br-textarea"><label for="motivo">Por que a secretaria precisa desta compra</label>'
            f'<textarea id="motivo" name="motivo" rows="4" maxlength="1000" required>{_e(m["motivo"])}</textarea></div><div class="br-input"><label for="data">Dia em que a contratação precisa estar pronta</label>'
            f'<input id="data" name="data" type="date" value="{_e(m["data"])}" required></div>{_escolha("prioridade", "Prioridade", [(p, p.capitalize()) for p in PRIORIDADES], m["prioridade"])}'
            f'{_escolha("vinculo", "Esta compra depende de outro pedido", outros, m["vinculo"])}</fieldset>')


def bloco_do_plano(c: dict) -> str:
    atual = c["pedido"]["linha_do_plano"] or {"fora_do_plano": True, "origem": "", "texto": ""}
    linhas = ([] if atual.get("fora_do_plano") else [atual]) + c["opcoes"].get("plano", [])
    dita = lambda l: f'Linha {l["numero"]}: {(l["classe"] or "").capitalize()}. {l["secretaria"] or ""}'
    opcoes = "".join(_opcao("plano", str(l["numero"]), dita(l), n == 0 and not atual.get("fora_do_plano"), n) for n, l in enumerate(linhas))
    fora = _opcao("plano", "fora", "A compra não está no plano, e falta a aprovação do secretário de Planejamento", bool(atual.get("fora_do_plano")), 9)
    antes, depois = (fora, "") if atual.get("fora_do_plano") else ("", fora)       # a sugestão é sempre a primeira da lista, e a linha de outra secretaria nunca toma o lugar dela
    return (f'<fieldset data-assunto="plano">{_nome_da_parte("Linha do plano anual de contratações", c["pedido"]["linha_do_plano"])}{_de_onde(atual)}{antes}{opcoes}'
            f'{_opcao("plano", "outra", "Outra linha do plano", False, 8)}{_campo("plano_outra", "Número da outra linha", "", " inputmode=numeric size=6")}{depois}</fieldset>')


def bloco_da_dotacao(c: dict) -> str:
    atual = c["pedido"]["dotacao"] or {"codigo": "", "origem": ""}
    linhas = ([atual] if atual.get("codigo") else []) + c["opcoes"].get("dotacao", [])
    dita = lambda d: ". ".join(p[:1].upper() + p[1:] for p in (d.get("nome_da_acao"), d.get("natureza")) if p) or "Dotação"
    opcoes = "".join(_opcao("dotacao", d["codigo"], dita(d), n == 0 and bool(atual.get("codigo")), n, d["codigo"]) for n, d in enumerate(linhas))
    return (f'<fieldset data-assunto="dotacao">{_nome_da_parte("Dotação orçamentária", c["pedido"]["dotacao"])}{_de_onde(atual)}<p class="ajuda">A CCOAF confirma depois se há dinheiro.</p>{opcoes}'
            f'{_opcao("dotacao", "outra", "Outra dotação", not linhas and not atual.get("registro_de_precos"), 8)}{_campo("dotacao_outra", "Código da outra dotação", "", " maxlength=80")}'
            f'{_opcao("dotacao", "registro", "É registro de preços, e a dotação fica para cada contrato", bool(atual.get("registro_de_precos")), 9)}</fieldset>')


def bloco_do_preco(preco: dict) -> str:
    """As perguntas que só a secretaria sabe responder, no máximo três, e a lista do que o sistema já preencheu. Tudo vem com a resposta sugerida e de onde ela veio, e o botão da página confirma tudo."""
    def uma(q: dict, rotulo: str) -> str:
        nome, porque = f'medida_{q["chave"]}', " ".join(p for p in (q["por_que"], f'De onde veio: {q["origem"].rstrip(".")}.' if q["origem"] else "") if p)
        return (f'<div class="br-input"><label for="{nome}">{_e(rotulo)}</label><input id="{nome}" name="{nome}" type="text" maxlength="200" value="{_e(q["resposta"] or q["sugestao"])}" '
                f'aria-describedby="{nome}-ajuda"><p class="ajuda" id="{nome}-ajuda">{_e(porque)}</p></div>')
    tres, resto = ([q for q in preco.get(k) or [] if re.fullmatch(CHAVE_DA_MEDIDA, q["chave"])] for k in ("perguntas", "resto"))
    blocos = ""
    if tres:
        blocos += ('<fieldset data-assunto="preco"><legend>O que só a secretaria sabe</legend><p class="ajuda">Se a sugestão estiver certa, não mude nada. O que ficar em branco segura o envio do documento.</p>'
                   f'{"".join(uma(q, q["pergunta"]) for q in tres)}</fieldset>')
    if resto:
        blocos += ('<fieldset data-assunto="resto"><legend>O que o sistema já preencheu</legend><p class="ajuda">Confira a lista. O botão Confirmar e seguir aceita todas de uma vez.</p>'
                   f'{"".join(uma(q, q["nome"][:1].upper() + q["nome"][1:]) for q in resto)}</fieldset>')
    return blocos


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
    numero = compra["processo"]["id"]
    corpo = (f'{visual.aviso_certo(aviso, tira="feito") if aviso else ""}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>Complete o pedido</h1></div>'
             '<p class="sub">O sistema já preencheu tudo com a melhor sugestão. Confira, troque o que estiver errado e confirme.</p>'
             f'<form class="filtros completar" method="post" action="{_e(base)}{ROTA}" autocomplete="off" data-completar{" data-perguntar" if c["perguntas"] else ""}{"" if c["preco"]["prontas"] else " data-medidas"}>'
             f'{tc.escondidos(cascata, compra, "")}{bloco_do_motivo(c)}{_bloco_da_entrega(c["pedido"]["entrega"], c["opcoes"].get("entrega", []))}'
             f'{"".join(_bloco_da_variacao(v, itens[v["item_id"]]) for v in c["pedido"]["variacoes"] if v["item_id"] in itens)}{bloco_do_plano(c)}{bloco_da_dotacao(c)}{bloco_do_preco(c["preco"])}'
             '<p class="explica" role="status" data-estado></p><div class="acoes"><button class="br-button primary" type="submit" name="acao" value="confirmar">Confirmar e seguir</button>'
             f'<a class="br-button secondary" href="{tc.endereco(base, tc.COMPRA, numero)}">Deixar para depois</a></div></form>')
    return tc.moldura("Complete o pedido", corpo, base=base, cascata=cascata, compra=compra, aqui="completar")


def do_formulario(campos: dict[str, str]) -> dict[str, Any]:
    """O que a pessoa enviou, no formato de complemento_do_pedido.confirmar."""
    variacoes = []
    for nome, valor in campos.items():
        if (achado := re.fullmatch(r"v(\d{1,9})", nome)) and valor in NOMES_DA_VARIACAO:
            partes = [{"nome": campos.get(f"{nome}n{k}", ""), "quantidade": campos.get(f"{nome}q{k}", "")} for k in range(MAXIMO_DE_TAMANHOS)]
            variacoes.append({"item_id": int(achado.group(1)), "nome": valor, "partes": [p for p in partes if p["quantidade"]]})
    plano, dotacao = campos.get("plano", ""), campos.get("dotacao", "")
    precos = {nome[7:]: valor for nome, valor in campos.items() if nome.startswith("medida_") and re.fullmatch(CHAVE_DA_MEDIDA, nome[7:])}
    return {**({"precos": precos} if precos else {}), "motivo": {k: campos.get(k, "") for k in ("motivo", "data", "prioridade", "vinculo")}, "entrega": {"endereco": campos.get("endereco", ""), "partes": campos.get("partes", ""), "cada_dias": campos.get("cada_dias", ""), "prazo_dias": campos.get("prazo_dias", ""),
                        "prazo_uteis": campos.get("prazo_uteis") == "1"}, "variacoes": variacoes,
            "plano": {"fora_do_plano": True} if plano == "fora" else {"numero": campos.get("plano_outra", "") if plano == "outra" else plano},
            "dotacao": {"registro_de_precos": True} if dotacao == "registro" else {"codigo": campos.get("dotacao_outra", "") if dotacao == "outra" else dotacao}}


def com_o_digitado(c: dict, enviado: dict[str, Any]) -> dict:
    """A página recusada volta com o que a pessoa escreveu no motivo, na entrega e nos tamanhos."""
    if c["pedido"]["motivo"]:
        c["pedido"]["motivo"].update(enviado["motivo"])
    c["pedido"]["entrega"].update(enviado["entrega"])
    for q in [*c["preco"]["perguntas"], *c["preco"].get("resto", [])]:
        q["resposta"] = enviado.get("precos", {}).get(q["chave"], q["resposta"])
    por_item = {v["item_id"]: v["partes"] for v in enviado["variacoes"]}
    for v in c["pedido"]["variacoes"]:
        v["partes"] = por_item.get(v["item_id"], v["partes"])
    return c


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    cascata = ler_cascata()
    numero = tc.numero_da_compra(campos if metodo == "POST" else consulta)
    compra = fonte.compra(usuario_id, numero) if numero is not None else None
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    if metodo == "POST" and campos.get("acao") == "medidas":
        preco = fonte.medidas_do_preco(usuario_id, numero)                   # 202 enquanto a pesquisa do objeto não termina: a página pergunta de novo
        return tela._resposta(200 if preco["prontas"] else 202, bloco_do_preco(preco))
    c, erro = fonte.complemento(usuario_id, numero), ""
    if metodo == "POST" and campos.get("acao") == "modelo":
        if c["perguntas"] and (respostas := tela.perguntar_ao_modelo({k: {**p, "modelo": MODELOS[k], "esforco": ESFORCOS.get(k, "medium")} for k, p in c["perguntas"].items()})):
            c = fonte.o_modelo_disse(usuario_id, numero, respostas)
        return tela._resposta(200, bloco_do_motivo(c) + bloco_do_plano(c) + bloco_da_dotacao(c))
    if metodo == "POST":
        enviado = do_formulario(campos)
        retorno = fonte.confirmar_complemento(usuario_id, numero, enviado)
        if not retorno.get("recusado"):
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=completo")
        erro, c = "Nada foi gravado: " + retorno["recusado"] + ".", com_o_digitado(c, enviado)
    aviso = tc.AVISOS["aberta"].format(compra["processo"]["referencia"]) if consulta.get("feito") == "aberta" and not erro else ""
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, c=c, erro=erro, aviso=aviso))
