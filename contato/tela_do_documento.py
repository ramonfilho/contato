"""A página de um documento da compra, por partes: ler, corrigir, escrever de novo, enviar, aprovar e devolver com o motivo (27/12/2026).

Entrada: a compra e o documento como documentos_do_processo.ler os devolve, e de que página a pessoa veio.
Processamento: a página mostra as partes na ordem. Enquanto o sistema escreve, o compra.js pergunta de 2 em 2 segundos o que mudou (pedaco=1) e troca só aquelas partes. O
tempo mostrado é o que passou no relógio, contado pelo servidor. Quem pode mexer no texto, enviar ou aprovar sai de contato/etapas_da_compra.py.
Saída: o HTML, ou o JSON das partes que mudaram.

Mandar escrever: a tela grava o documento e chama o redator na hora, sem fila e sem esperar por ele (CONTATO_TELA_FUNCAO_REDATOR). Quando a escrita para no meio, a própria
pergunta de 2 em 2 segundos chama o redator de novo, e ninguém precisa apertar nada. Sem redator ligado, o botão fica apagado e diz por quê.
CONTATO_TELA_REDATOR_DE_EXEMPLO=1 só vale fora da nuvem: põe um texto de exemplo no lugar do redator (contato/redator_de_exemplo.py).
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from contato import documento_em_pdf, escrita_da_compra, estudo_dispensado, forma_da_compra, nuvem, obra
from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato import tela_das_respostas as respostas
from contato import tela_visual as visual
from contato.avisos_da_compra import dia as dia_gravado
from contato.documento_em_pdf import blocos, pedacos
from contato.porta_do_cpf import para_o_log
from contato.tela_visual import _e, icone

VARIAVEL_DO_REDATOR = "CONTATO_TELA_FUNCAO_REDATOR"
VARIAVEL_DO_EXEMPLO = "CONTATO_TELA_REDATOR_DE_EXEMPLO"
VARIAVEL_DA_ESCRITA = "CONTATO_TELA_FUNCAO_DA_ESCRITA"      # a mesma função do redator. Ela existe sozinha porque a versão sem IA funciona com o redator desligado, que é pago
# {documento: módulo} do que é montado por regra, sem modelo de linguagem, na mesma hora em que a pessoa aperta o botão: o módulo tem escrever(evento, chamar), com a mesma
# ordem de gravações do redator, e volta com o documento pronto
A_VERBA_NO_CAMPO = "O código da verba não muda neste texto. Ele fica num campo só, e todos os documentos leem dali."
MONTADOS_POR_REGRA: dict[str, str] = {"requisicao": "contato.requisicao_da_compra"}
# enquanto a escrita não está ligada, a página não mostra botão apagado: ela diz o que já dá para fazer
SEM_REDATOR = "O sistema ainda não escreve {oque}. Enquanto isso, confira o pedido e a compra escolhida como modelo. Na página da compra você já pode preencher o responsável e o prazo de cada etapa."
FALTA = re.compile(r"\[FALTA:\s*([^\]]+)\]")
PARTES = {"fila": ("mudo", "clock", "Na espera"), "escrevendo": ("info", "refresh", "Escrevendo"), "conferindo": ("aviso", "search", "Conferindo"),
          "corrigindo": ("aviso", "refresh", "Corrigindo")}
DEPOIS_DE = {"estudo-tecnico": "da escolha do modelo", "termo-de-referencia": "da pesquisa de preços", "requisicao": "do termo de referência", "edital": "de a CCOAF dizer que há dinheiro"}


def exemplo_ligado() -> bool:
    """O texto de exemplo nunca vale na nuvem, mesmo que alguém ponha a variável lá."""
    return os.environ.get(VARIAVEL_DO_EXEMPLO) == "1" and not os.environ.get("AWS_LAMBDA_FUNCTION_NAME")


def redator_ligado(tipo: str = "") -> bool:
    return tipo in MONTADOS_POR_REGRA or bool(_funcao_que_escreve(tipo)) or exemplo_ligado()


def _funcao_que_escreve(tipo: str) -> str:
    return (os.environ.get(VARIAVEL_DA_ESCRITA) if _da_escrita_nova(tipo) else "") or os.environ.get(VARIAVEL_DO_REDATOR) or ""


def chamar_o_redator(fonte: Any, usuario_id: int, compra_id: int, pedido: dict[str, Any]) -> None:
    """Chama e volta. Se a chamada não sai, o documento fica à espera, e a pergunta da página chama de novo."""
    evento = {"op": "redator.escrever", "usuario_id": usuario_id, "processo_id": compra_id, "documento_id": pedido["documento_id"], "tipo": pedido["tipo"]}
    if pedido["tipo"] in MONTADOS_POR_REGRA:
        importlib.import_module(MONTADOS_POR_REGRA[pedido["tipo"]]).escrever(evento, fonte.chamar)
        return
    if exemplo_ligado():
        from contato import redator_de_exemplo
        redator_de_exemplo.escrever_sem_esperar(evento)
        return
    for tentativa in (1, 2):
        try:
            return nuvem.disparar(_funcao_que_escreve(pedido["tipo"]), {**evento, **({"voltas": pedido["voltas"]} if pedido.get("voltas") else {})})
        except nuvem.NuvemErro as erro:
            print(para_o_log(f"[tela-do-piloto] redator, tentativa {tentativa}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
    return None


# ---------------------------------------------------------------------------------------------------------
# O texto de uma parte.

def _linha_do_texto(texto: str) -> str:
    return FALTA.sub(lambda m: f'<mark class="falta-dado">Falta {m[1].strip()}</mark>', _e(texto))


def em_paragrafos(texto: str, linha: Callable[[str], str] = _linha_do_texto) -> str:
    """Os parágrafos e as listas, lidos do mesmo jeito que no PDF. O dado que falta sai pintado."""
    return "".join("<ul>" + "".join(f"<li>{linha(l)}</li>" for l in linhas) + "</ul>" if lista else "<p>" + "<br>".join(map(linha, linhas)) + "</p>"
                   for lista, linhas in blocos(texto))


def _quadro(q: dict[str, Any], linha: Callable[[str], str] = _linha_do_texto) -> str:
    cabeca = "".join(f'<th scope="col">{_e(c)}</th>' for c in q["cabeca"])
    # o valor em reais não quebra em duas linhas. No celular a tabela de muitas colunas vira uma lista, e cada dado leva o nome da coluna dele
    celula = lambda nome, c: f"<td{' class=valor' if str(c).startswith('R$ ') else ''} data-coluna=\"{_e(nome)}\">{linha('' if c is None else str(c))}</td>"      # noqa: E731
    linhas = "".join("<tr>" + "".join(map(celula, q["cabeca"], l)) + "</tr>" for l in q["linhas"])
    nome = f'<caption>{_e(q["titulo"])}</caption>' if q["titulo"] else ""
    return f'<div class="quadro" tabindex="0" role="region" aria-label="{_e(q["titulo"] or "Tabela")}"><table class="do-documento{" larga" if len(q["cabeca"]) > 3 else ""}">{nome}<thead><tr>{cabeca}</tr></thead><tbody>{linhas}</tbody></table></div>'


def _miolo(p: dict[str, Any], contexto: dict[str, Any]) -> str:
    """O texto e as tabelas da parte, na ordem do PDF. No documento da escrita nova, com a origem de cada sugestão e o campo de cada lugar que falta."""
    escrita, linha = contexto.get("escrita"), _linha_do_texto
    if escrita:
        p = {**p, **escrita["partes"].get(str(p["ordem"]), {})} if contexto["pode"] else p          # o que a pessoa escreveu no lugar aberto continua num campo, para ela poder mudar
        linha = respostas.Texto(p["ordem"], escrita, contexto["pode"], contexto.get("com_origem", True), contexto.get("mudando", "")).linha
    return "".join(em_paragrafos(x, linha) if isinstance(x, str) else _quadro(x, linha) for x in pedacos(p["texto"] or "", p["quadros"]))


def _parte(p: dict[str, Any], contexto: dict[str, Any]) -> str:
    """Uma parte do documento. `contexto` traz a compra, o tipo, a página de volta e se a pessoa pode mexer."""
    n, pronta = p["ordem"], p["estado"] == "pronta"
    etiqueta = "" if pronta else tc.etiqueta(*PARTES[p["estado"]])
    base, compra, cascata, tipo, de = (contexto[k] for k in ("base", "compra", "cascata", "tipo", "de"))
    ferramentas = formulario = ""
    if pronta and not str(p.get("chave") or "").startswith(etapas.ANEXO_I) and (contexto["pode"] or (contexto.get("pode_na_capa") and p["chave"] == etapas.CAPA_DO_EDITAL)):
        aberta = contexto.get("editando") == n
        escrito, sobre = (contexto["digitado"], contexto["sobre"]) if aberta and contexto.get("digitado") is not None else (p["texto"] or "", p["id"])
        linhas = min(24, 3 + len(escrito) // 95 + escrito.count("\n"))
        abre = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, corrigir=n) + f"#parte-{n}"
        comum = {"tipo": tipo, "ordem": n}
        ferramentas = (f'<a class="br-button secondary small" href="{abre}" data-abre="corrigir-{n}" aria-label="Corrigir a parte {n}">Corrigir</a>'
                       # o papel da compra sem licitação é colado do modelo da prefeitura, e o agente redator não sabe escrevê-lo
                       + ("" if contexto.get("na_obra") or contexto.get("colado") or contexto.get("escrita") else f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="parte_de_novo", sobre=p["id"], **comum)}'
                       f'<button class="br-button small" type="submit" aria-label="Escrever de novo a parte {n}"{"" if contexto["ligado"] else " disabled"}>Escrever de novo</button></form>'))
        # a verba não se corrige no texto: o caminho do campo dela fica à vista na parte que a diz
        troca = tc.endereco(base, "/completar", compra["processo"]["id"], so="verba", de=tipo) if (p.get("diz_a_verba") or aberta and contexto.get("na_verba")) and etapas.pode_trocar_a_verba(cascata["usuario"], compra) else ""
        ferramentas = tc._se(troca, '<a class="br-button secondary small" href="', '">Trocar a verba</a>') + ferramentas
        formulario = (f'<form class="corrigir" id="corrigir-{n}" method="post" action="{_e(base)}{tc.DOCUMENTO}" data-ui-protege{"" if aberta else " hidden"}>'
                      f'{tc.escondidos(cascata, compra, de, acao="corrigir", **comum)}<div class="br-textarea"><label for="texto-{n}">Texto da parte {n}</label>'
                      f'<textarea id="texto-{n}" name="texto_da_parte" rows="{linhas}" maxlength="60000" required data-falta="Escreva o texto desta parte.">{_e(escrito)}</textarea></div>'
                      # a linha que ela tinha na tela volta junto do texto dela, e o pacote de interface não guarda campo do tipo hidden. Fica depois da caixa, que recebe o cursor por ser o primeiro campo
                      f'<input type="text" hidden name="sobre" value="{_e(sobre)}">'
                      + (f'<p class="ajuda">{A_VERBA_NO_CAMPO} <a href="{troca}">Trocar a verba</a></p>' if troca else
                       '<p class="ajuda">Esta caixa não muda as tabelas. O dado que falta numa tabela se escreve nela mesma.</p>' if p["quadros"] and contexto.get("escrita") else
                         '<p class="ajuda">O quadro desta parte é montado pelo sistema e não muda aqui.</p>' if p["quadros"] else "")
                      + f'<div class="acoes-linha"><button class="br-button primary small" type="submit">Salvar</button><button class="br-button secondary small" type="button" data-fecha="corrigir-{n}">Cancelar</button></div></form>')
    quem = f'<p class="por-mim">Corrigida por {_e(p["quem"])}, {tc.quando(p["gravada_em"])}.{"" if contexto.get("colado") else " O sistema não troca este texto." if contexto.get("escrita") else " O sistema só troca este texto se você mandar escrever a parte de novo."}</p>' if p["por"] == "pessoa" else ""
    texto = _miolo(p, contexto)
    if not texto:
        texto = '<div class="por-vir" aria-hidden="true"><i></i><i></i><i></i></div>'
    return (f'<section class="parte {p["estado"]}" id="parte-{n}" data-parte="{p["id"]}"><header><h2>{n}. {_e(p["titulo"])}</h2><div class="ferramentas">{etiqueta}{ferramentas}</div></header>'
            f'{formulario}{quem}<div class="miolo"{" hidden" if formulario and contexto.get("editando") == n else ""}>{texto}</div></section>')


def _indice(partes: list[dict[str, Any]]) -> str:
    itens = "".join(f'<li class="{p["estado"]}"><a href="#parte-{p["ordem"]}">{icone("check" if p["estado"] == "pronta" else "clock")}<span>{_e(p["titulo"])}</span></a></li>' for p in partes)
    return f'<nav class="indice" aria-label="Partes do documento"><h2>Partes</h2><ol>{itens}</ol></nav>'


def _relatorio(partes: list[dict[str, Any]]) -> str:
    """O que o sistema corrigiu sozinho e as exigências que ele aplicou. Os dois ficam fechados: ninguém é obrigado a ler."""
    avisos = [(p["ordem"], a) for p in partes for a in p["avisos"]]
    vistas: dict[str, dict[str, Any]] = {}
    for p in partes:
        for x in p["exigencias"]:
            vistas.setdefault(x["id"], {**x, "partes": []})["partes"].append(p["ordem"])
    saida = ""
    if avisos:
        linhas = "".join(f'<li><strong>Parte {n}.</strong> {_e(a["trecho"])}<p>{_e(a["porque"])}</p></li>' for n, a in avisos)
        saida += f'<details class="bloco"><summary>O que o sistema corrigiu sozinho ({len(avisos)})</summary><ul class="relatorio">{linhas}</ul></details>'
    if vistas:
        linhas = "".join(f'<li>{_e(x["texto"])}<p>{_e(x["fonte"])}. Está na parte {_e(", ".join(map(str, sorted(set(x["partes"])))))}.</p></li>' for x in vistas.values())
        saida += f'<details class="bloco"><summary>Exigências aplicadas ({len(vistas)})</summary><ul class="relatorio">{linhas}</ul></details>'
    return saida


# ---------------------------------------------------------------------------------------------------------
# O aviso do alto e as ações: os dois seguem a etapa em que a compra está agora.

def _da_escrita_nova(tipo: str) -> bool:
    return bool(escrita_da_compra.versao()) and tipo in escrita_da_compra.NA_ORDEM


def _faltas(compra: dict, etapa: str) -> int:
    """Os dados que ainda faltam. Os números da capa do edital não entram: eles só são obrigatórios no Pronto para publicar."""
    return sum(d["faltas"] - d.get("faltas_da_capa", 0) for t in etapas.DOCUMENTOS[etapa] if (d := compra["documentos"].get(t)))


def _aviso_do_documento(contexto_base: str, compra: dict, tipo: str, documento: dict, estado: str, pode: bool) -> str:
    etapa, situacao = etapas.ETAPA_DO_DOCUMENTO[tipo], etapas.situar(compra)
    respostas = [a for a in compra["andamentos"] if a["etapa"] == etapa and a["por"] in (etapas.SECRETARIA, etapas.COMPRAS, etapas.APROVADOR)]
    ultima = respostas[-1] if respostas else None
    onde = f'A compra está na etapa {situacao["numero"]} de 9: {situacao["nome"]}.'
    if estado == "aprovado":
        if etapa == "edital":
            return tc.recado("success", "O parecer e a autorização já saíram.", situacao["falta"] if situacao["momento"] == "pronto" else "Faltam só os números, no Pronto para publicar.",
                             "" if situacao["momento"] == "pronto" else tc.botao("Preencher os números", tc.endereco(contexto_base, tc.PUBLICAR, compra["processo"]["id"], de=tipo)))
        return tc.recado("success", f'Aprovado por {tc.quem_fez(compra, ultima["usuario_id"])}, {tc.quando(ultima["feito_em"])}.' if ultima else "Aprovado.", _e(onde))
    if estado == "enviado":
        destino = f'Espera {"a conferência das correções" if etapas.ressalva_do_juridico(compra) else "o parecer"} e a autorização' if etapa == "edital" else f"Enviado para {tc.nome_da_vez(compra, situacao)}"
        return tc.recado("info", f'{destino}, {tc.quando(ultima["feito_em"])}, por {tc.quem_fez(compra, ultima["usuario_id"], ultima["por"] == etapas.SECRETARIA)}.' if ultima else f"{destino}.",
                         "O texto não muda enquanto a resposta não chega.")
    if estado == "devolvido":
        from contato import tela_das_liberacoes  # a resposta de fora traz o dia, o número e o arquivo dela
        return tela_das_liberacoes.recado_de_quem_devolveu(contexto_base, compra) or tc.recado("danger", "Este documento foi devolvido para corrigir.", f'Motivo: {_e(situacao["motivo"] or "")}')
    if tipo == "requisicao" and situacao["numero"] <= etapas.ORDEM[etapa] and not etapas.a_requisicao_ainda_serve(compra):          # o texto ainda pode dizer a forma ou o valor de antes
        return tc.recado("warning", "Esta requisição é de antes de a compra voltar.", "O sistema a refaz quando o termo de referência for aprovado de novo.")
    faltas, da_capa = documento["faltas"] - documento.get("faltas_da_capa", 0), documento.get("faltas_da_capa", 0)
    falta = (("Faltam só os números da capa, que o Pronto para publicar pede no fim." if da_capa else "Não falta nenhum dado.") if not faltas else f'{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"} que só a prefeitura sabe. {"Ele está pintado" if faltas == 1 else "Eles estão pintados"} de amarelo no texto.')
    segue = " Confira, corrija o que quiser e envie." if pode else ""
    if documento.get("escrita"):
        if pode and any(not p["respondida"] for p in documento["escrita"]["perguntas"]):          # as perguntas já dizem o que fazer
            return ""
        segue = (" Você pode escrever cada um no próprio texto." if faltas else "") + segue if pode else ""
    return tc.recado("warning" if faltas else "success", f'Escrito em {tc.tempo_falado(documento["segundos"])}.', falta + segue, '<a class="br-button secondary small" href="#" data-primeira-falta>Ir para o dado que falta</a>' if faltas else "")


def _reescrito(documento: dict, partes: list[dict], estado: str) -> str:
    """O sistema escreveu de novo porque um dado mudou. A parte corrigida à mão que a versão nova não tem mais fica aqui, para a pessoa aproveitar o que quiser. No documento que voltou, o motivo já
    está no aviso da volta."""
    foi = documento.get("reescrito") or {}
    if not foi or estado == "devolvido" and not foi["fora"]:
        return ""
    sairam = "".join(f'<li><strong>{_e(x["titulo"])}</strong>{em_paragrafos(x["texto"] or "")}</li>' for x in foi["fora"])
    return tc.recado("info", f'O sistema escreveu este documento de novo, porque {foi["porque"]}.', ("O que foi corrigido à mão continua como a pessoa deixou." if any(p["por"] == "pessoa" for p in partes) else "") if not sairam else
                     "O texto novo não tem mais uma parte que alguém corrigiu à mão. O que estava nela:" if len(foi["fora"]) == 1 else f'O texto novo não tem mais {len(foi["fora"])} partes que alguém corrigiu à mão. O que estava nelas:',
                     f'<ul class="relatorio">{sairam}</ul>' if sairam else "")


def _mudado(d: dict) -> str:
    return f'mudado por {_e(d["quem"])} n{_e(etapas.NOMES_DOS_DOCUMENTOS[d["onde"]][1])}, {tc.quando(d["quando"])}' if d["quem"] else f'que mudou n{_e(etapas.NOMES_DOS_DOCUMENTOS[d["onde"]][1])}, {tc.quando(d["quando"])}'


def _o_que_ficou_diferente(documento: dict, estado: str) -> str:
    """Para quem não pode mudar o texto agora: o que este documento ainda diz do jeito antigo."""
    ditos = [f'<b>{_e(d["nome"])}</b>: aqui está “{_e(d["aqui"])}”, {_lista(d["partes"])}. Agora vale “{_e(d["agora"])}”, {_mudado(d)}.' for d in documento.get("diferente") or []]
    fecho = {"aprovado": "O documento aprovado não muda.", "enviado": "O documento enviado não muda."}.get(estado, "")
    return tc.recado("warning", "Um dado ficou diferente neste documento." if len(ditos) == 1 else f"{len(ditos)} dados ficaram diferentes neste documento.", "<br>".join([*ditos, fecho])) if ditos else ""


def _a_frase(x: dict, onde: str) -> str:
    """Uma frase com o valor de antes marcado. Na tabela, o começo da linha diz do que ela fala."""
    tabela = f', tabela, {_e(x["tabela"])}' if x["tabela"] else ""
    return f'{onde}{tabela}: “{_e(x["antes"])}<mark>{_e(x["valor"])}</mark>{_e(x["depois"])}”'


def _as_frases_a_trocar(documento: dict, contexto: dict) -> str:
    """O texto não muda sozinho: a página mostra cada frase com o valor antigo, as certas já escolhidas, e um clique resolve. As duas respostas ficam gravadas com o nome da pessoa."""
    lista, por_dado = documento.get("a_trocar") or {}, {}
    for x in lista.get("frases") or []:
        por_dado.setdefault(x["chave"], []).append(x)
    if not por_dado:
        return ""
    def linha(x: dict) -> str:
        onde = f'{etapas.NOMES_DOS_DOCUMENTOS[x["tipo"]][0] + ", parte" if x["tipo"] != contexto["tipo"] else "Parte"} {x["ordem"]}'
        if not x["muda"]:
            return f'<p>{onde}: aqui está “{_e(x["valor"])}”. Para mudar, use Escrever de novo nessa parte.</p>'
        n = x["n"]
        return (f'<div class="br-checkbox trecho"><input id="frase-{n}" name="frase_{n}" type="checkbox" value="1"{" checked" if x["certo"] else ""}>'
                f'<label for="frase-{n}">{_a_frase(x, onde)}</label></div>')
    blocos = []
    for xs in por_dado.values():
        quantas = sum(x["muda"] for x in xs)
        conta = f' Este dado aparece em {quantas} {"frase" if quantas == 1 else "frases"}.' if quantas else ""
        blocos.append(f'<fieldset class="dado-a-trocar"><legend><b>{_e(xs[0]["nome"])}</b>: agora vale “{_e(xs[0]["agora"])}”, {_mudado(xs[0])}.{conta}</legend>{"".join(map(linha, xs))}</fieldset>')
    muda = any(x["muda"] for xs in por_dado.values() for x in xs)
    outra = "A frase sem escolha pode ser de outro assunto. " if any(x["muda"] and not x["certo"] for xs in por_dado.values() for x in xs) else ""
    trocar = '<button class="br-button primary small" type="submit" name="acao" value="trocar_dado">Trocar as escolhidas</button>' if muda else ""
    form = (f'<form method="post" action="{_e(contexto["base"])}{tc.DOCUMENTO}">{tc.escondidos(contexto["cascata"], contexto["compra"], contexto["de"], tipo=contexto["tipo"], visto=lista["visto"])}{"".join(blocos)}'
            f'{f"<p>{outra}O que você não escolher fica como está.</p>" if muda else ""}'
            f'<div class="acoes-linha">{trocar}<button class="br-button secondary small" type="submit" name="acao" value="esta_certo">Está certo assim</button></div></form>')
    return tc.recado("warning", "Um dado da compra mudou." if len(por_dado) == 1 else f"{len(por_dado)} dados da compra mudaram.", form)


def _lista(ns: list[int], pagina: str = "") -> str:
    links = [f'<a href="{_e(pagina)}#parte-{n}">{n}</a>' for n in ns]
    return f"na parte {links[0]}" if len(links) == 1 else f'nas partes {", ".join(links[:-1])} e {links[-1]}'


def _o_que_o_sistema_trocou(documento: dict, base: str, cascata: dict, compra: dict, tipo: str, de: str) -> str:
    """Uma faixa por clique, com o clique que desfaz. O que foi dito do termo aprovado aparece aqui também, porque ele seguraria este documento."""
    faixas = []
    for t in documento.get("trocou") or []:
        do_termo = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo="termo_de_referencia", de=de) if t.get("no_termo") else ""
        rotulo = ' aria-label="Desfazer, no termo de referência"' if do_termo else ""
        ditos = [f'<b>{_e(d["nome"])}</b>: ' + " ".join([*([f'“{_e(d["antes"])}” virou “{_e(d["agora"])}” {_lista(d["partes"])}.' if d["antes"] else f'“{_e(d["agora"])}” entrou {_lista(d["partes"])}.'] if d["partes"] else []),
                                                       *([f'{_e(t["quem"])} {"deixou como estava" if d["partes"] else "disse que está certo assim"} {_lista(d["certas"], do_termo)}{" do termo de referência" if do_termo else ""}.'] if d["certas"] else [])]) for d in t["dados"]]
        desfaz = (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="desfazer", tipo=tipo, troca=t["troca"])}'
                  f'<button class="br-button secondary small" type="submit"{rotulo}>Desfazer</button></form>')
        faixas.append(tc.recado("info", f'{"O termo de referência aprovado fica como está" if t.get("no_termo") else "O dado foi trocado neste documento" if any(d["partes"] for d in t["dados"]) else "Nada mudou neste documento"}, {tc.quando(t["quando"])}.', "<br>".join(ditos), desfaz))
    return "".join(faixas)


def _o_termo_precisa_voltar(documento: dict, base: str, cascata: dict, compra: dict, tipo: str, de: str) -> str:
    """O dado mudou depois da aprovação do termo. Quem está com a vez lê as frases dele e resolve com um clique: devolve o termo, com o motivo pronto, ou diz que está certo assim."""
    diz, verba = documento.get("o_termo_diz") or [], documento.get("a_verba_do_termo")
    if not (diz or verba) or etapas.situar(compra)["etapa"] not in ("requisicao", "edital"):
        return ""
    linhas = [f'<b>{_e(d["nome"])}</b>: o termo diz “{_e(d["aqui"])}”, e agora vale “{_e(d["agora"])}”, {"mudado por " + _e(d["quem"]) if d["quem"] else "que mudou"} n{_e(etapas.NOMES_DOS_DOCUMENTOS[d["onde"]][1])}, {tc.quando(d["quando"])}.'
              + "".join(f'<p class="trecho">{_a_frase(x, "Parte " + str(x["ordem"]))}</p>' if x["antes"] or x["depois"] else "" for x in d.get("frases") or []) for d in diz]
    if verba:          # o texto do termo já diz a verba nova, e a aprovação foi dada para a de antes
        linhas.insert(0, f'<b>Dotação orçamentária</b>: o termo foi aprovado com {_e(verba["antes"] or "a verba em branco")}, e agora vale {_e(verba["agora"])}, trocada por {_e(verba["quem"])}, {tc.quando(verba["quando"])}. '
                         "O texto dele já diz a nova, e falta aprovar de novo.")
    if etapas.quem_devolve_o_termo(cascata["usuario"], compra):
        linhas.append(("O Anexo I do edital é o termo aprovado, e ele não muda sozinho. Devolvido, o termo chega à secretaria com estas frases, e ela escolhe as que mudam. " if diz else "")
                      + ("A secretaria só confere e envia, sem escrever nada." if verba and not diz else "" if verba else "Se o termo está certo, o edital segue com ele como está."))
        certo = ('<button class="br-button secondary small" type="submit" name="acao" value="esta_certo" aria-label="Está certo assim, no termo de referência">Está certo assim</button>'
                 if not verba else "")
        volta = (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, tipo=tipo, visto=documento.get("o_termo_visto") or "")}'
                 '<button class="br-button primary small" type="submit" name="acao" value="devolver_o_termo">Devolver o termo de referência</button>'
                 f'{certo}</form>')
    else:
        linhas.append(f"Quem devolve o termo é {_e(tc.nome_da_vez(compra, etapas.situar(compra)))}, que está com a compra agora.")
        volta = ""
    return tc.recado("warning", "O termo de referência aprovado diz outra coisa." if diz else "O termo de referência precisa ser aprovado de novo.", "<br>".join(linhas), volta)


def _aviso_da_correcao(consulta: dict[str, str]) -> str:
    """Depois de salvar: a correção foi gravada e, quando ela tocou um dado da compra, os documentos seguintes já saem com ele."""
    nomes = {**etapas.NOMES_DOS_DADOS, etapas.MEDIDA: etapas.NOME_DA_MEDIDA}
    dados = [nomes[k] for k in re.findall(r"\w+", consulta.get("dados", "")) if k in nomes]
    return "Correção gravada." + (f' Os próximos documentos já saem com o que você mudou ({", ".join(d[:1].lower() + d[1:] for d in dados)}).' if dados else "")


ANTES_DE_ENVIAR = "Antes de enviar, responda o aviso no alto da página: uma parte corrigida à mão ainda diz a resposta de antes."


def _o_que_falta(faltas: int) -> str:
    return f'{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"}. Dá para enviar assim, e quem recebe vê o que falta.' if faltas else "Depois de enviar, o texto não muda até a resposta chegar."


def _o_que_segura(a_trocar: Any, trava: list[int]) -> str:
    """Por que o documento da escrita nova ainda não pode ser enviado, ou vazio."""
    return ANTES_DE_ENVIAR if a_trocar else f"Antes de enviar, {escrita_da_compra.falta_o_motivo(trava)}." if trava else ""


def _acoes(base: str, cascata: dict, compra: dict, tipo: str, de: str, devolvendo: bool, sobre: int | None = None, segura: str = "") -> tuple[str, str, str]:
    """(o título do fim do documento, os botões do fim, os mesmos botões na barra). Vazio quando a pessoa não tem o que fazer aqui. `sobre` é a linha mais nova que estava na tela de quem
    envia um documento da escrita nova, e `segura` diz por que ele ainda não pode ir (_o_que_segura)."""
    s, etapa = etapas.situar(compra), etapas.ETAPA_DO_DOCUMENTO[tipo]
    minha, numero = etapas.e_a_vez_de(cascata["usuario"], compra, s), compra["processo"]["id"]
    abre = tc.endereco(base, tc.DOCUMENTO, numero, tipo=tipo, de=de, devolver=1) + "#fim"
    if minha and {"orcamento": "requisicao", "juridico": "edital", "ressalvas": "edital", "ordenador": "edital", "autoridade": "edital", "numeros": "edital"}.get(s["momento"]) == etapa:      # a resposta de fora é registrada na página dela
        destino = tc.endereco(base, tc.PUBLICAR if s["momento"] == "numeros" else tc.LIBERACOES, numero, de=tipo)
        return s["falta"], f'<div class="acoes-linha">{tc.botao(s["botao"], destino, True)}</div>', f'<a class="br-button primary small" href="{destino}">{_e(s["botao"])}</a>'
    if minha and s["vez"] in (etapas.COMPRAS, etapas.APROVADOR) and s["momento"] == "aprovar" and s["etapa"] == etapa:
        por = s["vez"]
        pega = lambda na_barra: tc.botoes_de_responder(base, cascata, compra, rota=tc.DOCUMENTO, de=de, por=por, sim="Aprovar", abre_devolver=abre, na_barra=na_barra, tipo=tipo)  # noqa: E731
        devolver = tc.formulario_de_devolver(base, cascata, compra, rota=tc.DOCUMENTO, de=de, por=por, aberto=devolvendo, para_quem="à secretaria", tipo=tipo)
        return "Leu tudo? Aprove ou devolva com o motivo.", f'<div class="acoes-linha">{pega(False)}</div>{devolver}', pega(True)
    if minha and s["etapa"] == etapa and s["momento"] in ("conferir", "corrigir"):
        do_edital, faltas, nomeados = etapa == "edital", _faltas(compra, etapa), etapas.quem_aprova(compra, etapa)
        dito = f"Mandar para {etapas.para_onde_vai_o_edital(compra)}" if do_edital else "Enviar para aprovação" if nomeados else "Enviar ao setor de compras"
        quem_responde = f' Quem aprova é {tc.nome_da_vez(compra, {**s, "vez": etapas.APROVADOR})}.' if nomeados else ""
        volta_o_termo = do_edital and bool((compra["documentos"].get(tipo) or {}).get("o_termo_diz"))
        preso = do_edital and (faltas > 0 or volta_o_termo) or bool(segura)
        envio = lambda classe: (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="enviou", por=etapas.quem_escreve(tipo), etapa=etapa, tipo=tipo, sobre=sobre)}'
                                f'<button class="br-button primary{classe}" type="submit"{" disabled" if preso else ""}{" data-envia" if sobre is not None else ""}>{dito}</button></form>')
        texto = ("Antes de seguir, o termo de referência precisa dizer o mesmo que o edital. O aviso no alto da página mostra o que ficou diferente e devolve o termo." if volta_o_termo
                 else f"<span data-o-que-falta>{segura or _o_que_falta(faltas)}</span>" if sobre is not None
                 else f"O edital só segue para {etapas.para_onde_vai_o_edital(compra)} com estes dados preenchidos. Os números da capa ficam para o fim." if preso
                 else f'{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"}. Dá para enviar assim, e quem recebe vê o que falta. O PDF da requisição só sai com tudo preenchido. Depois da aprovação o texto não muda mais, e ele sai com a falta marcada.' if faltas and tipo == "requisicao"
                 else _o_que_falta(faltas))
        return f"Pronto? Mande para {etapas.para_onde_vai_o_edital(compra)}." if do_edital else "Pronto? Envie para aprovação.", f'<p>{texto}{_e(quem_responde)}</p><div class="acoes-linha">{envio("")}</div>', envio(" small")
    return "", "", ""


def _para_o_sigma(partes: list[dict[str, Any]]) -> str:
    """A requisição e a previsão de recursos, cada uma num texto só, com o botão de copiar. O texto fica na página, fora da vista, e é o compra.js quem copia."""
    from contato import requisicao_da_compra
    def copiar(id_: str, texto: str, botao: str, copiado: str) -> str:
        return (f'<textarea class="sr-only" id="{id_}" readonly tabindex="-1" aria-hidden="true">{_e(texto)}</textarea><div class="acoes-linha"><button class="br-button secondary" type="button" '
                f'data-copia="{id_}" data-copiado="{copiado}">{icone("copiar")}<span>{botao}</span></button><span class="quieto" role="status"></span></div>')
    previsao = requisicao_da_compra.previsao_corrida(partes)
    return ('<div class="para-copiar"><div><p>A requisição oficial é feita no Sigma, o sistema da prefeitura. Copie este texto e cole lá.</p>'
            + copiar("texto-do-sigma", requisicao_da_compra.texto_corrido(partes), "Copiar o texto", "Texto copiado. Agora é só colar no Sigma.")
            + ("</div><div><p>A previsão de recursos, na parte 7, vai assinada junto com ela.</p>" + copiar("texto-da-previsao", previsao, "Copiar a previsão de recursos", "Previsão copiada. Agora é só colar no SEI.") if previsao else "")
            + "</div></div>")


def _abas(base: str, compra: dict, tipo: str, de: str) -> str:
    """O edital e a minuta são escritos juntos, e cada um tem a página dele."""
    if etapas.ETAPA_DO_DOCUMENTO.get(tipo) != "edital":
        return ""
    itens = "".join(f'<li class="tab-item{" active is-active" if t == tipo else ""}"><a href="{tc.pagina_do_documento(base, compra, t, de)}"{visual.CORRENTE if t == tipo else ""}>{etapas.nome_do_documento(compra, t)}</a></li>'
                    for t in etapas.DOCUMENTOS["edital"])
    return f'<nav class="abas-do-edital" aria-label="Os dois documentos do fim"><ul>{itens}</ul></nav>'


NO_TETO = ("O serviço que escreve voltou 6 vezes sem uma resposta que sirva, e o sistema não insiste mais hoje, para não gastar à toa. As partes prontas estão guardadas, e a equipe que cuida do "
           "sistema já recebeu o aviso. Amanhã, com esta página aberta, a escrita continua sozinha da parte em que parou.")


DE_NOVO_SO_AMANHA = "O sistema já fez hoje todas as tentativas que podia neste documento. Nada mudou, e as partes prontas continuam aqui. Amanhã ele pode ser escrito de novo."


# medido no Mac em 31/12/2026: 84 segundos no meio e 117 no pior, em 129 documentos
SO_NO_FIM = "O texto aparece inteiro, em perto de 2 minutos."


def _andamento(documento: dict, partes: list[dict[str, Any]], base: str, cascata: dict, compra: dict, tipo: str, de: str, pode: bool) -> str:
    """O painel da escrita. O compra.js conta os segundos e pergunta o que mudou."""
    prontas, todas = sum(p["estado"] == "pronta" for p in partes), len(partes)
    pergunta = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, pedaco=1)
    com, sem = (" hidden", "") if documento.get("falhas_que_restam", 1) else ("", " hidden")          # o teto do dia (documentos_do_processo.TETO_DE_FALHAS)
    descartar = (f'<form method="post" data-sem-teto{sem} action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="de_novo", tipo=tipo, sobre=max([p["id"] for p in partes], default=0))}<button class="br-button secondary small" type="submit" '
                 'data-ui-pergunta="Descartar e escrever de novo?" data-texto="O sistema começa este documento do zero. O texto de agora fica guardado." data-sim="Escrever de novo">Descartar e escrever de novo</button></form>'
                 if pode and documento["terminou_em"] is None else "")
    return (f'<section class="escrevendo-agora" data-escrita="{pergunta}" data-segundos="{documento["segundos"]}" data-ultima="{max([p["id"] for p in partes], default=0)}" aria-label="A escrita do documento">'
            f'<div class="linha"><p role="status"><strong data-sem-teto{sem}>O sistema está escrevendo.</strong><strong data-teto{com}>A escrita continua amanhã.</strong> <span data-conta>{f"{prontas} de {todas} partes prontas." if todas else SO_NO_FIM if _da_escrita_nova(tipo) and escrita_da_compra.versao() == "agente_redator" else "Separando as partes."}</span></p>'
            f'<span class="relogio" data-relogio>{documento["segundos"] // 60}:{documento["segundos"] % 60:02d}</span>{descartar}</div>'
            f'<progress max="{max(1, todas)}" value="{prontas}" aria-label="Partes prontas"></progress><p class="quieto" data-demora{"" if documento["voltas_sem_parte"] and not sem else " hidden"}>Está demorando mais do que o normal. O documento sai sozinho quando terminar, e você pode fechar esta página.</p>'
            f'<p class="quieto" data-teto{com}>{NO_TETO}</p><p class="quieto" data-sem-teto{sem}>A escrita continua mesmo se você fechar esta página ou se a internet cair.</p></section>')


def _estudo_de_antes(compra: dict) -> str:
    return "" if not estudo_dispensado.chave(compra) else f'<a class="br-button secondary small" href="{_e(estudo_dispensado.no_portal(compra))}" target="_blank" rel="noopener noreferrer">Abrir o estudo no portal nacional</a>'


def o_estudo_apontado(compra: dict) -> str:
    """Onde está o estudo anterior, e a quantidade dele ao lado da deste pedido. O sistema aponta, e quem diz se serve é a pessoa."""
    m, dito = compra["modelo"], compra.get("estudo_anterior") or {}
    lugar = f' O estudo começa na página {dito["pagina"]} do arquivo {dito["arquivo"]}.' if dito.get("pagina") else ""
    qual = f'“{m["objeto"]}”, de {m["orgao"]}.' if m.get("objeto") else f"Compra {estudo_dispensado.chave(compra)}."
    linhas = [["Este pedido", forma_da_compra.itens_ditos(compra.get("itens") or [])], ["Estudo anterior", dito.get("quantidades") or "O sistema não achou. Veja no arquivo."]]
    return (tc.recado("info", "O sistema achou o estudo técnico de uma compra anterior.", f"{_e(qual)}{_e(lugar)}", _estudo_de_antes(compra))
            + _quadro({"titulo": "A conta da quantidade", "cabeca": ["De onde", "Quantidade"], "linhas": linhas}))


def _sem_documento(base: str, cascata: dict, compra: dict, tipo: str, de: str, ligado: bool, devolvendo: bool = False) -> str:
    """Antes de o documento existir: o botão de escrever para quem é a vez, ou o que falta acontecer antes."""
    s, etapa = etapas.situar(compra), etapas.ETAPA_DO_DOCUMENTO[tipo]
    oque = etapas.O_QUE_SE_ESCREVE[etapa]
    if tipo == "estudo_tecnico" and s["momento"] != "justificar" and estudo_dispensado.no_lugar_do_estudo(compra):
        pendente = not estudo_dispensado.sem_estudo_novo(compra)
        aponta = pendente and bool(estudo_dispensado.chave(compra))
        titulo = "O que quem aprova confirma" if aponta else "A justificativa de seguir sem estudo técnico" if pendente else estudo_dispensado.titulo(compra)
        responde = tc.responder_a_justificativa(base, cascata, compra, rota=tc.DOCUMENTO, devolvendo=devolvendo, de=de, so_os_botoes=True, tipo=tipo) if s["momento"] == "justificativa" and etapas.e_a_vez_de(cascata["usuario"], compra, s) else ""
        return ((o_estudo_apontado(compra) if aponta else "") + tc.recado("info", titulo, _linha_do_texto(estudo_dispensado.justificativa(compra)).replace("\n\n", "<br><br>"), "" if aponta else _estudo_de_antes(compra)) + responde
                + f'<div class="acoes">{"" if pendente else tc.botao_de_baixar(base, compra, tipo)}{tc.botao_de_voltar(base, compra, de)}</div>')
    if s["etapa"] == etapa and etapas.quem_escreve(tipo) in etapas.faz_a_parte_de(cascata["usuario"], compra):
        if not ligado:
            pedido = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo="pedido", de=tipo)
            return (f'<section class="proximo"><div><h2>O que você pode fazer agora</h2><p>{SEM_REDATOR.format(oque=oque)}</p></div>'
                    f'<a class="br-button primary" href="{pedido}">Conferir o pedido</a></section><div class="acoes">{tc.botao_de_voltar(base, compra, de)}</div>')
        m = compra["modelo"]
        segue = "o pedido e as exigências da lei, porque esta compra segue sem modelo" if m and m["origem"] == "sem_modelo" else "o pedido e a compra escolhida como modelo"
        # o estudo nasce quando os preços acabam. A página pergunta até lá, e abre de novo com ele
        espera = f' data-espera-o-texto="{tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, pedaco=1)}"' if _da_escrita_nova(tipo) else ""
        return (f'<section class="proximo"{espera}><div><h2>O sistema escreve {oque} sozinho.</h2><p>Ele usa {segue}. Você vê cada parte aparecer, e corrige o que quiser.</p></div>'
                f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="escrever", tipo=tipo)}'
                f'<button class="br-button primary" type="submit">Escrever {oque}</button></form></section>'
                f'<div class="acoes">{tc.botao_de_voltar(base, compra, de)}</div>')
    espera = (f'Ele começa depois {DEPOIS_DE[etapa]}.' if etapas.ORDEM[s["etapa"]] < etapas.ORDEM[etapa]
              else f'Quem manda escrever é {"o setor de compras" if etapas.quem_escreve(tipo) == etapas.COMPRAS else "a secretaria"}.')
    return f'<section class="vazio">{icone("clock", "ic grande")}<h2>Este documento ainda não começou.</h2><p>{espera}</p>{tc.botao_de_voltar(base, compra, de)}</section>'


def _quanto_custa(compra: dict) -> str:
    """O valor da pesquisa de preços, depois que o setor de compras a fechou. Antes disso ele ainda pode mudar, e o papel só diz de onde ele vai sair."""
    total = (compra.get("precos") or {}).get("total")
    fechada = total is not None and etapas.situar(compra)["numero"] > etapas.ORDEM["pesquisa-de-precos"] + 1
    da_compra = f"O valor estimado da compra é {visual.reais(Decimal(str(total)))}, pela pesquisa de preços que o setor de compras fechou." if fechada else "O valor da compra sai da pesquisa de preços."
    if compra.get("de_obra") and (not fechada or obra.valor(compra)):          # na obra o valor é o da planilha da engenharia
        valor, mes = obra.valor(compra), (compra.get("obra") or {}).get("data_base")
        da_compra = (f"O valor é {visual.reais(valor)}, pela planilha da engenharia{f', com data-base de {mes}' if mes else ''}." if valor else "O valor sai da planilha da engenharia.")
    return da_compra


def _do_pedido(compra: dict) -> list[dict[str, Any]]:
    """O documento de formalização da demanda, o primeiro papel do processo (Decisão 252). Traz o que pede o artigo 7 do Decreto Municipal 1.316/2024, e sai do que já está gravado.
    Ninguém escreve nem envia: ele fica pronto quando o pedido é aberto, e o que falta confirmar aparece marcado."""
    from contato import complemento_do_pedido as cp
    pedido = {**cp.no_formato([], []), **(compra.get("pedido") or {})}
    motivo = pedido["motivo"]
    falta = "" if motivo and motivo["confirmado"] else f" [FALTA: {cp.CONFIRMAR['motivo']}]"
    resto = [t["texto"] for t in cp.para_o_documento({**pedido, "motivo": None})]
    p, m = compra["processo"], compra["modelo"]
    linhas = [[i["texto"], tc.quantidade_falada(i["quantidade"]), i["unidade"] or "", f'{i["codigo"]}: {i["descricao"]}' if i["codigo"] else "Sem item no Catálogo Federal"]
              for i in compra["itens"]]
    modelo = "A obra não usa modelo." if etapas.situar(compra)["momento"] in (etapas.DA_ENGENHARIA, etapas.FORA_DO_SISTEMA) else "O modelo ainda não foi escolhido." if m is None else "A compra segue sem modelo." if m["origem"] == "sem_modelo" else f'{m["objeto"]}\n{m["orgao"]}'
    comum = {"estado": "pronta", "avisos": [], "exigencias": [], "por": "sistema", "quem": "", "gravada_em": p["criado_em"], "id": 0}
    aberto = dia_gravado(p["criado_em"])
    quando = f'{visual.data_br(aberto)}, às {p["criado_em"][11:16]}' if aberto else "[FALTA: a data em que o pedido foi aberto]"
    return [{**comum, "ordem": 1, "titulo": "Quem pede", "texto": "Documento de formalização da demanda, com o que pede o artigo 7 do Decreto Municipal 1.316/2024.\n\n"
             f'{p["secretaria"]}\n\nResponsável: {cp.texto_da_pessoa(compra["pessoas"].get(str(p["aberto_por"])))}\n\nPedido {p["referencia"]}, aberto em {quando}, por {tc.quem_fez(compra, p["aberto_por"], True)}.', "quadros": []},
            {**comum, "ordem": 2, "titulo": "Por que a secretaria precisa", "texto": (motivo["motivo"] + cp.falta_no_motivo(motivo) if motivo else "") + falta, "quadros": []},
            {**comum, "ordem": 3, "titulo": "O que foi pedido", "texto": "", "quadros": [{"titulo": "Itens do pedido", "cabeca": ["Item", "Quantidade", "Unidade", "Catálogo Federal"], "linhas": linhas}]},
            {**comum, "ordem": 4, "titulo": "Quanto deve custar", "texto": _quanto_custa(compra), "quadros": []},
            {**comum, "ordem": 5, "titulo": "Até quando e com que prioridade", "texto": cp.prazo_do_motivo(motivo) + falta if motivo else falta.strip(), "quadros": []},
            {**comum, "ordem": 6, "titulo": "Ligação com outro pedido", "texto": cp.vinculo_do_motivo(motivo) + falta if motivo else falta.strip(), "quadros": []},
            {**comum, "ordem": 7, "titulo": "Entrega, plano anual e dotação", "texto": "\n\n".join(resto) or "[FALTA: completar o pedido]", "quadros": []},
            {**comum, "ordem": 8, "titulo": "Modelo dos documentos", "texto": modelo, "quadros": []}]


def _o_que_falta_no_papel(base: str, compra: dict, tipo: str, partes: list[dict[str, Any]], pode: bool = False) -> str:
    """O aviso antes de gerar o PDF, com cada dado que falta e o lugar de responder. Enquanto alguém ainda pode preencher, o botão de baixar traz a pessoa para cá, porque o papel não sai com
    campo em aberto. O que já não muda sai marcado no papel, e o aviso diz isso."""
    compra["por_preencher"] = seguram = documento_em_pdf.o_que_segura(compra, tipo, partes)
    faltam = documento_em_pdf.por_preencher([p for p in partes if p["titulo"] != documento_em_pdf.SO_DO_SISTEMA]) if tipo in documento_em_pdf.SO_COMPLETO else []
    if not faltam:
        return ""
    em_lista = lambda quais: "<ul>" + "".join(f'<li><a href="#parte-{ordem}">Parte {ordem}</a>: {_e(dito)}</li>' for ordem, dito in quais) + "</ul>"  # noqa: E731
    marcadas = [f for f in faltam if f not in seguram]
    s, por_que = etapas.situar(compra), "O pedido não muda depois da pesquisa de preços" if tipo == "pedido" else "A requisição já foi aprovada, e o texto dela não muda mais"
    if not seguram:
        return ('<div id="falta-no-papel">' + tc.recado("warning", "O PDF sai com a falta marcada:", f"{em_lista(marcadas)}{por_que}.") + "</div>")
    completa, linhas = tipo == "pedido" and documento_em_pdf.ainda_se_preenche(compra, tipo), em_lista(seguram)
    if completa:
        onde = "Responda no Complete o pedido, e o PDF sai na hora."
    elif tipo == "pedido":
        onde = "Quem cuida dos acessos preenche na tela Usuários, e o PDF sai na hora." + (f" {por_que}, e isto sai marcado no papel:{em_lista(marcadas)}" if marcadas else "")
    elif pode:
        onde = "Corrija a parte de cada um, e o PDF sai na hora."
    elif s["etapa"] == etapas.ETAPA_DO_DOCUMENTO[tipo] and s["momento"] == "aprovar":
        onde = "O setor de compras devolve com o motivo, a secretaria preenche, e o PDF sai na hora."
    else:
        onde = "Quem preenche é a secretaria, enquanto o documento está com ela."
    return ('<div id="falta-no-papel">' + tc.recado("warning", "O PDF ainda não sai, porque falta preencher:", f"{linhas}{onde}",
                                                      f'<a class="br-button primary small" href="{tc.endereco(base, "/completar", compra["processo"]["id"])}">Completar o pedido</a>' if completa else "") + "</div>")


def pagina(*, base: str, cascata: dict, lido: dict, tipo: str, de: str, consulta: dict[str, str], erro: str = "", digitado: str | None = None) -> str:
    compra, documento, partes = lido["compra"], lido["documento"], lido["partes"]
    # na obra o sistema não escreve o estudo, o termo nem o edital, com o redator ligado ou não, e a página não mostra botão de escrever
    na_obra = not obra.o_sistema_escreve(compra, tipo)
    nome, ligado = etapas.nome_do_documento(compra, tipo), redator_ligado(tipo) and not na_obra
    s = etapas.situar(compra)
    if na_obra and (s["momento"] == etapas.DA_ENGENHARIA or s["momento"] == etapas.FORA_DO_SISTEMA and s["etapa"] == etapas.ETAPA_DO_DOCUMENTO[tipo]):
        documento, partes = None, []
    contexto = {"base": base, "cascata": cascata, "compra": compra, "tipo": tipo, "de": de, "ligado": ligado, "na_obra": na_obra, "pode": False}
    aviso = visual.aviso_certo(_aviso_da_correcao(consulta), tira="feito") if consulta.get("feito") == "corrigiu" else visual.aviso_certo("O texto de antes voltou.", tira="feito") if consulta.get("feito") == "desfez" else visual.aviso_certo("Pronto. As frases que você escolheu já dizem o valor de agora.", tira="feito") if consulta.get("feito") == "trocou" else visual.aviso_certo("Ficou gravado que está certo assim.", tira="feito") if consulta.get("feito") == "certo" else visual.aviso_certo(tc.AVISOS["verba"], tira="feito") if consulta.get("feito") == "verba" else ""
    alto, fim, barra, corpo, estado = "", "", "", "", "aprovado"
    if tipo == "pedido":
        partes = _do_pedido(compra)
        alto = tc.recado("success", f'O pedido está pronto desde que foi aberto, {tc.quando(compra["processo"]["criado_em"])}.', f'A compra está na etapa {s["numero"]} de 9: {_e(s["nome"])}.')
        alto += _o_que_falta_no_papel(base, compra, tipo, partes)
        marca = tc.etiqueta("ok", "check", "Pronto")
    else:
        estado = etapas.estado_do_documento(compra, tipo)
        marca = tc.etiqueta_do_estado(estado)
        if documento is None or tipo == "estudo_tecnico" and estudo_dispensado.no_lugar_do_estudo(compra):          # o estudo que já existia fica guardado
            from contato import tela_da_obra  # ela abre os arquivos da compra
            corpo = tela_da_obra.no_documento(base, compra, tipo, de) if na_obra else _sem_documento(base, cascata, compra, tipo, de, ligado, consulta.get("devolver") == "1")
            documento, partes = None, []
        else:
            pode = etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo)
            contexto["pode"] = pode and documento["estado"] == "pronto"
            if escrita := documento.get("escrita"):
                contexto.update(escrita=escrita, com_origem=estado != "aprovado", mudando=consulta.get("mudar", ""))
                documento["faltas"] = escrita["faltam"]
            contexto["colado"] = forma_da_compra.colado_pela_pessoa(documento["redator"])
            contexto["pode_na_capa"] = documento["estado"] == "pronto" and etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo, etapas.CAPA_DO_EDITAL)
            if erro and consulta.get("corrigir", "").isdigit():
                contexto.update(editando=int(consulta["corrigir"]), na_verba=consulta.get("na_verba"), digitado=digitado, sobre=next((p["id"] for p in partes if str(p["ordem"]) == consulta["corrigir"]), 0))
            elif consulta.get("corrigir", "").isdigit():
                contexto["editando"] = int(consulta["corrigir"])
            if documento["estado"] == "escrevendo":
                alto = _andamento(documento, partes, base, cascata, compra, tipo, de, pode) + (f'<div data-guardadas>{respostas.guardadas(documento) if pode else ""}</div>' if _da_escrita_nova(tipo) else "")
            else:
                desfaz = {**documento, "trocou": [t for t in documento.get("trocou") or [] if (contexto["pode"] if not t.get("no_termo") else etapas.quem_devolve_o_termo(cascata["usuario"], compra))]}
                do_dado = (respostas.diferente_do_estudo(documento) + _o_termo_precisa_voltar(documento, base, cascata, compra, tipo, de) + _o_que_o_sistema_trocou(desfaz, base, cascata, compra, tipo, de)
                           + (_as_frases_a_trocar(documento, contexto) if contexto["pode"] else _o_que_ficou_diferente(documento, estado)))
                falta_no_papel = _o_que_falta_no_papel(base, compra, tipo, partes, contexto["pode"])          # antes dos botões, que olham o que ela achou
                sem_licitacao = estudo_dispensado.sem_licitacao(compra) if tipo == "termo_de_referencia" else ""
                alto = (_aviso_do_documento(base, compra, tipo, documento, estado, contexto["pode"]) + (_reescrito(documento, partes, estado) + respostas.ficaram_fora(documento) if contexto["pode"] else "")
                        + (tc.recado("info", "Por que esta compra segue sem licitação", f"{_linha_do_texto(sem_licitacao)} Quem aprova o termo de referência aprova também este motivo.") if sem_licitacao else "") + falta_no_papel + (_para_o_sigma(partes) if tipo == "requisicao" else "")
                        + (f'<div id="o-dado-mudou">{do_dado}</div>' if do_dado or escrita else "") + (respostas.bloco(base, cascata, compra, tipo, de, escrita, max(p["id"] for p in partes)) if escrita and contexto["pode"] else ""))
                compra["documentos"][tipo] = {**(compra["documentos"].get(tipo) or {}), "o_termo_diz": documento.get("o_termo_diz") or documento.get("a_verba_do_termo"), **({"faltas": documento["faltas"]} if escrita else {})}
                titulo, botoes, barra = _acoes(base, cascata, compra, tipo, de, consulta.get("devolver") == "1", *((max(p["id"] for p in partes), _o_que_segura(documento.get("a_trocar"), escrita["trava"])) if escrita else ()))
                de_novo = (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="de_novo", tipo=tipo, sobre=max([p["id"] for p in partes], default=0))}<button class="br-button" type="submit"{"" if ligado else " disabled"} '
                           'data-ui-pergunta="Escrever tudo de novo?" data-texto="O sistema começa este documento do zero. O texto de agora, com as suas correções, fica guardado." data-sim="Escrever de novo">Escrever tudo de novo</button></form>'
                           if contexto["pode"] and not na_obra and not contexto["colado"] and not escrita else "")
                fim = (f'<section class="fim-do-documento" id="fim">{f"<h2>{_e(titulo)}</h2>" if titulo else ""}{botoes}<div class="acoes-linha">{tc.botao_de_baixar(base, compra, tipo)}{de_novo}{tc.botao_de_voltar(base, compra, de)}</div></section>'
                       + _relatorio(partes))
    if partes:
        corpo = f'<div class="folha"><article class="texto">{"".join(_parte(p, contexto) for p in partes)}</article>{_indice(partes)}</div>'
        if contexto.get("escrita"):
            corpo = respostas.com_o_endereco(corpo, lambda qual: tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, mudar=qual))
    # a barra que acompanha a leitura: some quando o fim do documento, com os mesmos botões, aparece na tela
    acompanha = (f'<div class="barra-da-leitura" data-barra><span class="qual"><strong>{_e(nome)}</strong> {marca}</span><div class="acoes-linha">{barra}{tc.botao_de_baixar(base, compra, tipo, pequeno=True)}{tc.botao_de_voltar(base, compra, de)}</div></div>'
                 if partes and (documento is None or documento["estado"] == "pronto") else "")
    escrito = ""
    if documento is not None and documento["redator"]:
        escrito = f' · {_e(documento["redator"])}{", versão " + str(documento["versao"]) if documento["versao"] > 1 else ""}'
    miolo = (f'{aviso}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>{_e(nome)}</h1>{marca}</div>'
             f'<p class="sub">{_e(compra["processo"]["referencia"])}{escrito}</p>{alto}{_abas(base, compra, tipo, de)}{corpo}{acompanha}{fim}')
    if tipo == "pedido":
        miolo += f'<section class="fim-do-documento" id="fim"><div class="acoes-linha">{tc.botao_de_baixar(base, compra, tipo)}{tc.botao_de_voltar(base, compra, de)}</div></section>'
    return tc.moldura(nome, miolo, base=base, cascata=cascata, compra=compra, aqui=tipo)


def _pedaco(tela: Any, fonte: Any, usuario_id: int, lido: dict, tipo: str, de: str, base: str, cascata: dict) -> dict:
    """O que mudou desde a última pergunta. Se a escrita parou no meio, chama o redator de novo aqui mesmo."""
    documento, compra = lido["documento"], lido["compra"]
    if documento and documento["parado"] and redator_ligado(tipo) and obra.o_sistema_escreve(compra, tipo):
        r = fonte.retomar_documento(usuario_id, compra["processo"]["id"], tipo)
        if r.get("chamar"):
            chamar_o_redator(fonte, usuario_id, compra["processo"]["id"], r)
    contexto = {"base": base, "cascata": cascata, "compra": compra, "tipo": tipo, "de": de, "ligado": True, "pode": False}
    dados = {"terminou": documento is None or documento["estado"] == "pronto", "segundos": documento["segundos"] if documento else 0, "prontas": documento["prontas"] if documento else 0,
             "todas": documento["partes"] if documento else 0, "demora": bool(documento and documento["voltas_sem_parte"]), "teto": bool(documento and not documento.get("falhas_que_restam", 1)), "ultima": max([p["id"] for p in lido["partes"]], default=0),
             "partes": [{"ordem": p["ordem"], "html": _parte(p, contexto)} for p in lido["partes"]]}
    if _da_escrita_nova(tipo):
        pode = etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo)
        dados |= {"existe": documento is not None, "guardadas": respostas.guardadas(documento) if documento and pode else ""}
    return tela._resposta(200, json.dumps(dados, ensure_ascii=False), extra={"content-type": "application/json; charset=utf-8"})


def _depois_da_resposta(tela: Any, lido: dict, tipo: str, de: str, base: str, cascata: dict, aviso: str, r: dict) -> dict:
    """O que o compra.js troca na página depois de uma resposta: as partes que mudaram, as perguntas, o que falta e o aviso da parte corrigida à mão. Com um aviso, o envio que esperava a resposta
    não sai. `r` é o que a gravação respondeu. Na recusa nada mudou, e o que a pessoa escreveu continua no campo."""
    documento, compra, partes = lido["documento"], lido["compra"], lido["partes"]
    escrita = (documento or {}).get("escrita")
    # o documento foi enviado, ou o sistema o escreve ou escreveu de novo: a página abre outra vez
    if "recusado" in r and (documento or {}).get("estado") == "escrevendo" and etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo):
        return tela._em_json(200, {"aviso": aviso})          # a resposta nem chegou a ser guardada, e o texto dela continua no campo
    if r.get("espera") or not escrita or not etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo) or r.get("tambem_mudou") == "o texto todo":
        return tela._em_json(200, {"abre": True})
    if "recusado" in r:
        return tela._em_json(200, {"aviso": aviso})
    contexto = {"base": base, "cascata": cascata, "compra": compra, "tipo": tipo, "de": de, "ligado": False, "pode": True, "escrita": escrita}
    segura = _o_que_segura(documento.get("a_trocar"), escrita["trava"])
    onde = lambda qual: tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, mudar=qual)  # noqa: E731
    return tela._em_json(200, {
        "aviso": aviso, "vistos": respostas.vistos(escrita), "quantas": respostas.quantas_faltam(escrita), "perguntas": {p["id"]: respostas._pergunta(p) for p in escrita["perguntas"]},
        "partes": [{"ordem": p["ordem"], "html": respostas.com_o_endereco(_parte(p, contexto), onde)} for p in partes], "ultima": max((p["id"] for p in partes), default=0),
        "falta": segura or _o_que_falta(escrita["faltam"]), "preso": bool(segura), "do_dado": respostas.diferente_do_estudo(documento) + _as_frases_a_trocar(documento, contexto)})


def _mudou_desde_que_ela_abriu(lido: dict) -> str:
    """Por que o envio não leva um texto que a pessoa não leu. `lido` traz só as partes gravadas depois da página dela."""
    if (lido.get("documento") or {}).get("estado") == "escrevendo":
        return respostas.ESCREVENDO
    return "Outra pessoa mudou este documento depois que você abriu a página. Confira o texto de agora e envie." if lido.get("partes") else ""


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra o documento, e com pedaco=1 só o que mudou depois da parte `depois_de`. POST: escrever, de_novo, corrigir, parte_de_novo, enviou, aprovou e devolveu."""
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, tipo, de = tc.numero_da_compra(entrada), entrada.get("tipo", ""), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != tipo else "compra"
    if numero is None or tipo not in etapas.NOMES_DOS_DOCUMENTOS:
        return tc.nao_achou(tela, base, cascata)
    aqui = f"{tc.DOCUMENTO}?processo={numero}&tipo={tipo}&de={de}"
    sobre = tela._inteiro(campos.get("sobre", ""), 0, 0, 10 ** 9)          # a linha que a pessoa tinha na tela. Página aberta antes de o campo existir manda 0, e nada é trocado
    erro, digitado, extra = "", None, {}
    if metodo == "POST":
        acao, ordem = campos.get("acao", ""), campos.get("ordem", "")
        if acao == "responder" and tipo in escrita_da_compra.NA_ORDEM and escrita_da_compra.versao():
            dadas = respostas.do_formulario(campos)
            r = fonte.responder(usuario_id, numero, tipo, dadas, sobre if "sobre" in campos else None) if dadas else {"recusado": "falta a resposta"}
            erro = tc.a_recusa(r["recusado"]) if "recusado" in r else respostas.sairam(r["sairam"]) if r.get("sairam") else respostas.MUDOU if r.get("mudou") else respostas.MUDOU_TAMBEM if r.get("tambem_mudou") else ""
            if campos.get(tela.SEM_SAIR):
                lido = fonte.documento(usuario_id, numero, tipo, sobre)
                return tela._em_json(404, {}) if lido is None else _depois_da_resposta(tela, lido, tipo, de, base, cascata, erro, r)
            if not erro:
                return tela._redireciona(base, f"{aqui}#perguntas")
        elif acao == "enviou" and "sobre" in campos and (mudou := _mudou_desde_que_ela_abriu(fonte.documento(usuario_id, numero, tipo, sobre) or {})):
            erro = mudou
        elif acao in tc.O_QUE_FOI_FEITO:
            feito, erro = tc.responder(tela, fonte, usuario_id, numero, campos)
            if not erro:
                return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito={feito}")
            extra = {"devolver": "1"} if acao == "devolveu" else {}
        elif acao in ("escrever", "de_novo") and tipo in etapas.ETAPA_DO_DOCUMENTO and redator_ligado(tipo):
            # o edital e a minuta nascem juntos, e cada um é escrito por uma chamada
            for t in etapas.DOCUMENTOS[etapas.ETAPA_DO_DOCUMENTO[tipo]] if acao == "escrever" else (tipo,):
                r = fonte.comecar_documento(usuario_id, numero, t, acao == "de_novo", sobre if acao == "de_novo" else None)
                if r.get("mudou"):
                    erro = "Este documento foi corrigido depois que você abriu a página. Nada foi escrito de novo, e o texto de agora está aqui."
                elif r.get("teto"):
                    erro = DE_NOVO_SO_AMANHA
                elif "recusado" in r:
                    erro = "Este documento não pode ser escrito agora. A página mostra como a compra está."
                elif r["chamar"]:
                    chamar_o_redator(fonte, usuario_id, numero, r)
            if not erro:
                return tela._redireciona(base, aqui)
        elif acao == "corrigir" and ordem.isdigit():
            digitado, extra = campos.get("texto_da_parte", ""), {"corrigir": ordem}
            r = fonte.corrigir_parte(usuario_id, numero, tipo, int(ordem), digitado, sobre) if digitado else {"recusado": "a parte precisa de um texto"}
            if r.get("verba"):          # ela escreveu um código no texto: a parte ficou com a verba da compra, e a página leva ao campo, com o código já marcado
                return tela._redireciona(base, f"/completar?processo={numero}&so=verba&de={tipo}&procura={quote('|'.join(r['verba']))}")
            if r.get("gravada"):
                # o nome do dado viaja pela chave dele, e a medida do quadro de requisitos, que tem nome livre, vai como "medida"
                dados = ",".join(dict.fromkeys(m["chave"] if m["chave"] in etapas.NOMES_DOS_DADOS else etapas.MEDIDA for m in r.get("mudou_na_ficha") or []))
                return tela._redireciona(base, f"{aqui}&feito=corrigiu{'&dados=' + dados if dados else ''}#{'o-dado-mudou' if r.get('trocou') else f'parte-{ordem}'}")
            erro = (f'Nada foi gravado: {r["recusado"]}.' if "recusado" in r else "Você mudou esta parte depois de abrir esta caixa. O seu texto está na caixa. Confira e salve de novo." if r.get("dela") else "Outra pessoa mudou esta parte enquanto você escrevia. O seu texto está na caixa. Confira e salve de novo.")
            extra["na_verba"] = "1" if r.get("na_verba") else ""
            print(para_o_log(f"[tela-do-piloto] correcao recusada: {para_o_log(erro)[:160]}"), file=sys.stderr, flush=True)
        elif acao in ("trocar_dado", "esta_certo"):
            escolhidas = sorted(int(k[6:]) for k in campos if re.fullmatch(r"frase_\d{1,4}", k)) if acao == "trocar_dado" else []
            if acao == "trocar_dado" and not escolhidas:
                erro = "Nenhuma frase está escolhida, e nada mudou. Escolha as que mudam, ou use Está certo assim."
            elif (r := fonte.trocar_dado(usuario_id, numero, tipo, campos.get("visto", ""), escolhidas)).get("feito"):
                return tela._redireciona(base, f"{aqui}&feito={'trocou' if escolhidas else 'certo'}#o-dado-mudou")
            else:
                erro = f'Nada foi gravado: {r["recusado"]}.' if "recusado" in r else "Este documento mudou depois que você abriu a página, e nada foi trocado. As frases de agora estão aqui."
        elif acao == "desfazer":
            if fonte.desfazer_troca(usuario_id, numero, tipo, tela._inteiro(campos.get("troca", ""), 0, 0, 10 ** 9)).get("desfez"):
                return tela._redireciona(base, f"{aqui}&feito=desfez#o-dado-mudou")
            erro = "Estas partes já mudaram depois da troca, e nada foi desfeito. O texto de agora está aqui."
        elif acao == "devolver_o_termo":
            if fonte.devolver_o_termo(usuario_id, numero).get("feito"):
                return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito=devolveu")
            erro = "O termo não precisa mais voltar, ou a compra já está com outra pessoa. A página mostra como a compra está."
        elif acao == "parte_de_novo" and ordem.isdigit() and redator_ligado(tipo):
            r = fonte.parte_de_novo(usuario_id, numero, tipo, int(ordem), sobre)
            if not r.get("mudou") and "recusado" not in r and not r.get("teto"):
                if r["chamar"]:
                    chamar_o_redator(fonte, usuario_id, numero, r)
                return tela._redireciona(base, f"{aqui}#parte-{ordem}")
            erro = (DE_NOVO_SO_AMANHA if r.get("teto") else "Esta parte mudou depois que você abriu a página. Nada foi escrito de novo, e o texto de agora está aqui." if r.get("mudou")
                    else "Esta parte não pode ser escrita de novo agora. A página mostra como a compra está.")
        else:
            erro = "O pedido veio incompleto, e nada foi gravado."
    depois_de = tela._inteiro(consulta.get("depois_de", ""), 0, 0, 10 ** 9) if consulta.get("pedaco") == "1" else 0
    lido = fonte.documento(usuario_id, numero, tipo if tipo != "pedido" else "estudo_tecnico", depois_de)
    if lido is None:
        return tc.nao_achou(tela, base, cascata)
    if consulta.get("pedaco") == "1" and tipo != "pedido":
        return _pedaco(tela, fonte, usuario_id, lido, tipo, de, base, cascata)
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, lido=lido, tipo=tipo, de=de, consulta={**consulta, **extra}, erro=erro, digitado=digitado))
