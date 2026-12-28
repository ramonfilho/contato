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
from typing import Any

from contato import etapas_da_compra as etapas
from contato import nuvem
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.porta_do_cpf import para_o_log
from contato.tela_visual import _e, icone

VARIAVEL_DO_REDATOR = "CONTATO_TELA_FUNCAO_REDATOR"
VARIAVEL_DO_EXEMPLO = "CONTATO_TELA_REDATOR_DE_EXEMPLO"
# {documento: módulo} do que é montado por regra, sem modelo de linguagem, na mesma hora em que a pessoa aperta o botão: o módulo tem escrever(evento, chamar), com a mesma
# ordem de gravações do redator, e volta com o documento pronto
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
    return tipo in MONTADOS_POR_REGRA or bool(os.environ.get(VARIAVEL_DO_REDATOR)) or exemplo_ligado()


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
            return nuvem.disparar(os.environ[VARIAVEL_DO_REDATOR], evento)
        except nuvem.NuvemErro as erro:
            print(para_o_log(f"[tela-do-piloto] redator, tentativa {tentativa}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
    return None


# ---------------------------------------------------------------------------------------------------------
# O texto de uma parte.

def _linha_do_texto(texto: str) -> str:
    return FALTA.sub(lambda m: f'<mark class="falta-dado">Falta {m[1].strip()}</mark>', _e(texto))


def em_paragrafos(texto: str) -> str:
    """Parágrafo separado por linha vazia, e lista com "- ". O dado que falta sai pintado."""
    saida = []
    for bloco in re.split(r"\n\s*\n", (texto or "").strip()):
        linhas = bloco.split("\n")
        if linhas and all(l.startswith("- ") for l in linhas):
            saida.append("<ul>" + "".join(f"<li>{_linha_do_texto(l[2:])}</li>" for l in linhas) + "</ul>")
        elif bloco:
            saida.append("<p>" + "<br>".join(map(_linha_do_texto, linhas)) + "</p>")
    return "".join(saida)


def _quadro(q: dict[str, Any]) -> str:
    cabeca = "".join(f'<th scope="col">{_e(c)}</th>' for c in q["cabeca"])
    # o valor em reais não quebra em duas linhas. No celular a tabela de muitas colunas vira uma lista, e cada dado leva o nome da coluna dele
    celula = lambda nome, c: f"<td{' class=valor' if str(c).startswith('R$ ') else ''} data-coluna=\"{_e(nome)}\">{_e('' if c is None else c)}</td>"      # noqa: E731
    linhas = "".join("<tr>" + "".join(map(celula, q["cabeca"], l)) + "</tr>" for l in q["linhas"])
    return f'<div class="quadro" tabindex="0" role="region" aria-label="{_e(q["titulo"])}"><table class="do-documento{" larga" if len(q["cabeca"]) > 3 else ""}"><caption>{_e(q["titulo"])}</caption><thead><tr>{cabeca}</tr></thead><tbody>{linhas}</tbody></table></div>'


def _parte(p: dict[str, Any], contexto: dict[str, Any]) -> str:
    """Uma parte do documento. `contexto` traz a compra, o tipo, a página de volta e se a pessoa pode mexer."""
    n, pronta = p["ordem"], p["estado"] == "pronta"
    etiqueta = "" if pronta else tc.etiqueta(*PARTES[p["estado"]])
    base, compra, cascata, tipo, de = (contexto[k] for k in ("base", "compra", "cascata", "tipo", "de"))
    ferramentas = formulario = ""
    if pronta and (contexto["pode"] or (contexto.get("pode_na_capa") and p["chave"] == etapas.CAPA_DO_EDITAL)):
        aberta = contexto.get("editando") == n
        escrito, sobre = (contexto["digitado"], contexto["sobre"]) if aberta and contexto.get("digitado") is not None else (p["texto"] or "", p["id"])
        linhas = min(24, 3 + len(escrito) // 95 + escrito.count("\n"))
        abre = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, corrigir=n) + f"#parte-{n}"
        comum = {"tipo": tipo, "ordem": n}
        ferramentas = (f'<a class="br-button secondary small" href="{abre}" data-abre="corrigir-{n}" aria-label="Corrigir a parte {n}">Corrigir</a>'
                       f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="parte_de_novo", **comum)}'
                       f'<button class="br-button small" type="submit" aria-label="Escrever de novo a parte {n}"{"" if contexto["ligado"] else " disabled"}>Escrever de novo</button></form>')
        formulario = (f'<form class="corrigir" id="corrigir-{n}" method="post" action="{_e(base)}{tc.DOCUMENTO}" data-ui-protege{"" if aberta else " hidden"}>'
                      f'{tc.escondidos(cascata, compra, de, acao="corrigir", sobre=sobre, **comum)}<div class="br-textarea"><label for="texto-{n}">Texto da parte {n}</label>'
                      f'<textarea id="texto-{n}" name="texto_da_parte" rows="{linhas}" maxlength="60000" required data-falta="Escreva o texto desta parte.">{_e(escrito)}</textarea></div>'
                      + ('<p class="ajuda">O quadro desta parte é montado pelo sistema e não muda aqui.</p>' if p["quadros"] else "")
                      + f'<div class="acoes-linha"><button class="br-button primary small" type="submit">Salvar</button><button class="br-button secondary small" type="button" data-fecha="corrigir-{n}">Cancelar</button></div></form>')
    quem = f'<p class="por-mim">Corrigida por {_e(p["quem"])}, {tc.quando(p["gravada_em"])}. O sistema só troca este texto se você mandar escrever a parte de novo.</p>' if p["por"] == "pessoa" else ""
    texto = em_paragrafos(p["texto"]) + "".join(map(_quadro, p["quadros"]))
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
            return tc.recado("success", "O parecer e a autorização já saíram.", "O edital está pronto para publicar." if situacao["momento"] == "pronto" else "Faltam só os números, no Pronto para publicar.",
                             "" if situacao["momento"] == "pronto" else tc.botao("Preencher os números", tc.endereco(contexto_base, tc.PUBLICAR, compra["processo"]["id"], de=tipo)))
        return tc.recado("success", f'Aprovado por {tc.quem_fez(compra, ultima["usuario_id"])}, {tc.quando(ultima["feito_em"])}.' if ultima else "Aprovado.", _e(onde))
    if estado == "enviado":
        destino = "Espera o parecer e a autorização" if etapa == "edital" else f"Enviado para {tc.nome_da_vez(compra, situacao)}"
        return tc.recado("info", f'{destino}, {tc.quando(ultima["feito_em"])}, por {tc.quem_fez(compra, ultima["usuario_id"], ultima["por"] == etapas.SECRETARIA)}.' if ultima else f"{destino}.",
                         "O texto não muda enquanto a resposta não chega.")
    if estado == "devolvido":
        from contato import tela_das_liberacoes  # a resposta de fora traz o dia, o número e o arquivo dela
        return tela_das_liberacoes.recado_de_quem_devolveu(contexto_base, compra) or tc.recado("danger", "Este documento foi devolvido para corrigir.", f'Motivo: {_e(situacao["motivo"] or "")}')
    faltas, da_capa = documento["faltas"] - documento.get("faltas_da_capa", 0), documento.get("faltas_da_capa", 0)
    falta = (("Faltam só os números da capa, que o Pronto para publicar pede no fim." if da_capa else "Não falta nenhum dado.") if not faltas else f'{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"} que só a prefeitura sabe. {"Ele está pintado" if faltas == 1 else "Eles estão pintados"} de amarelo no texto.')
    segue = " Confira, corrija o que quiser e envie." if pode else ""
    return tc.recado("warning" if faltas else "success", f'Escrito em {tc.tempo_falado(documento["segundos"])}.', falta + segue, '<a class="br-button secondary small" href="#" data-primeira-falta>Ir para o dado que falta</a>' if faltas else "")


def _acoes(base: str, cascata: dict, compra: dict, tipo: str, de: str, devolvendo: bool) -> tuple[str, str, str]:
    """(o título do fim do documento, os botões do fim, os mesmos botões na barra). Vazio quando a pessoa não tem o que fazer aqui."""
    s, etapa = etapas.situar(compra), etapas.ETAPA_DO_DOCUMENTO[tipo]
    minha, numero = etapas.e_a_vez_de(cascata["usuario"], compra, s), compra["processo"]["id"]
    abre = tc.endereco(base, tc.DOCUMENTO, numero, tipo=tipo, de=de, devolver=1) + "#fim"
    if minha and {"orcamento": "requisicao", "juridico": "edital", "autoridade": "edital", "numeros": "edital"}.get(s["momento"]) == etapa:      # a resposta de fora é registrada na página dela
        destino = tc.endereco(base, tc.PUBLICAR if s["momento"] == "numeros" else tc.LIBERACOES, numero, de=tipo)
        return s["falta"], f'<div class="acoes-linha">{tc.botao(s["botao"], destino, True)}</div>', f'<a class="br-button primary small" href="{destino}">{_e(s["botao"])}</a>'
    if minha and s["vez"] in (etapas.COMPRAS, etapas.APROVADOR) and s["momento"] == "aprovar" and s["etapa"] == etapa:
        por = s["vez"]
        pega = lambda na_barra: tc.botoes_de_responder(base, cascata, compra, rota=tc.DOCUMENTO, de=de, por=por, sim="Aprovar", abre_devolver=abre, na_barra=na_barra, tipo=tipo)  # noqa: E731
        devolver = tc.formulario_de_devolver(base, cascata, compra, rota=tc.DOCUMENTO, de=de, por=por, aberto=devolvendo, para_quem="à secretaria", tipo=tipo)
        return "Leu tudo? Aprove ou devolva com o motivo.", f'<div class="acoes-linha">{pega(False)}</div>{devolver}', pega(True)
    if minha and s["etapa"] == etapa and s["momento"] in ("conferir", "corrigir"):
        do_edital, faltas, nomeados = etapa == "edital", _faltas(compra, etapa), etapas.quem_aprova(compra, etapa)
        dito = "Mandar para o parecer" if do_edital else "Enviar para aprovação" if nomeados else "Enviar ao setor de compras"
        quem_responde = f' Quem aprova é {tc.nome_da_vez(compra, {**s, "vez": etapas.APROVADOR})}.' if nomeados else ""
        preso = do_edital and faltas > 0
        envio = lambda classe: (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="enviou", por=etapas.quem_escreve(tipo), etapa=etapa, tipo=tipo)}'  # noqa: E731
                                f'<button class="br-button primary{classe}" type="submit"{" disabled" if preso else ""}>{dito}</button></form>')
        texto = ("O edital só segue para o parecer com estes dados preenchidos. Os números da capa ficam para o fim." if preso
                 else f'{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"}. Dá para enviar assim, e quem recebe vê o que falta.' if faltas else "Depois de enviar, o texto não muda até a resposta chegar.")
        return "Pronto? Mande para o parecer." if do_edital else "Pronto? Envie para aprovação.", f'<p>{texto}{_e(quem_responde)}</p><div class="acoes-linha">{envio("")}</div>', envio(" small")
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
    itens = "".join(f'<li class="tab-item{" active is-active" if t == tipo else ""}"><a href="{tc.pagina_do_documento(base, compra, t, de)}"{visual.CORRENTE if t == tipo else ""}>{etapas.NOMES_DOS_DOCUMENTOS[t][0]}</a></li>'
                    for t in etapas.DOCUMENTOS["edital"])
    return f'<nav class="abas-do-edital" aria-label="Edital ou minuta"><ul>{itens}</ul></nav>'


def _andamento(documento: dict, partes: list[dict[str, Any]], base: str, cascata: dict, compra: dict, tipo: str, de: str, pode: bool) -> str:
    """O painel da escrita. O compra.js conta os segundos e pergunta o que mudou."""
    prontas, todas = sum(p["estado"] == "pronta" for p in partes), len(partes)
    pergunta = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de, pedaco=1)
    descartar = (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="de_novo", tipo=tipo)}<button class="br-button secondary small" type="submit" '
                 'data-ui-pergunta="Descartar e escrever de novo?" data-texto="O sistema começa este documento do zero. O texto de agora fica guardado." data-sim="Escrever de novo">Descartar e escrever de novo</button></form>'
                 if pode and documento["terminou_em"] is None else "")
    return (f'<section class="escrevendo-agora" data-escrita="{pergunta}" data-segundos="{documento["segundos"]}" data-ultima="{max([p["id"] for p in partes], default=0)}" aria-label="A escrita do documento">'
            f'<div class="linha"><p role="status"><strong>O sistema está escrevendo.</strong> <span data-conta>{f"{prontas} de {todas} partes prontas." if todas else "Separando as partes."}</span></p>'
            f'<span class="relogio" data-relogio>{documento["segundos"] // 60}:{documento["segundos"] % 60:02d}</span>{descartar}</div>'
            f'<progress max="{max(1, todas)}" value="{prontas}" aria-label="Partes prontas"></progress><p class="quieto">A escrita continua mesmo se você fechar esta página ou se a internet cair.</p></section>')


def _sem_documento(base: str, cascata: dict, compra: dict, tipo: str, de: str, ligado: bool) -> str:
    """Antes de o documento existir: o botão de escrever para quem é a vez, ou o que falta acontecer antes."""
    s, etapa = etapas.situar(compra), etapas.ETAPA_DO_DOCUMENTO[tipo]
    oque = etapas.O_QUE_SE_ESCREVE[etapa]
    if s["etapa"] == etapa and etapas.quem_escreve(tipo) in etapas.faz_a_parte_de(cascata["usuario"], compra):
        if not ligado:
            pedido = tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo="pedido", de=tipo)
            return (f'<section class="proximo"><div><h2>O que você pode fazer agora</h2><p>{SEM_REDATOR.format(oque=oque)}</p></div>'
                    f'<a class="br-button primary" href="{pedido}">Conferir o pedido</a></section><div class="acoes">{tc.botao_de_voltar(base, compra, de)}</div>')
        m = compra["modelo"]
        segue = "o pedido e as exigências da lei, porque esta compra segue sem modelo" if m and m["origem"] == "sem_modelo" else "o pedido e a compra escolhida como modelo"
        return (f'<section class="proximo"><div><h2>O sistema escreve {oque} sozinho.</h2><p>Ele usa {segue}. Você vê cada parte aparecer, e corrige o que quiser.</p></div>'
                f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="escrever", tipo=tipo)}'
                f'<button class="br-button primary" type="submit">Escrever {oque}</button></form></section>'
                f'<div class="acoes">{tc.botao_de_voltar(base, compra, de)}</div>')
    espera = (f'Ele começa depois {DEPOIS_DE[etapa]}.' if etapas.ORDEM[s["etapa"]] < etapas.ORDEM[etapa]
              else f'Quem manda escrever é {"o setor de compras" if etapas.quem_escreve(tipo) == etapas.COMPRAS else "a secretaria"}.')
    return f'<section class="vazio">{icone("clock", "ic grande")}<h2>Este documento ainda não começou.</h2><p>{espera}</p>{tc.botao_de_voltar(base, compra, de)}</section>'


def _do_pedido(compra: dict) -> list[dict[str, Any]]:
    """O documento do pedido sai do que já está gravado. Ninguém escreve nem envia: ele fica pronto quando o pedido é aberto."""
    p, m = compra["processo"], compra["modelo"]
    linhas = [[i["texto"], tc.quantidade_falada(i["quantidade"]), i["unidade"] or "", f'{i["codigo"]}: {i["descricao"]}' if i["codigo"] else "Sem item no Catálogo Federal"]
              for i in compra["itens"]]
    modelo = "O modelo ainda não foi escolhido." if m is None else "A compra segue sem modelo." if m["origem"] == "sem_modelo" else f'{m["objeto"]}\n{m["orgao"]}'
    comum = {"estado": "pronta", "avisos": [], "exigencias": [], "por": "sistema", "quem": "", "gravada_em": p["criado_em"], "id": 0}
    return [{**comum, "ordem": 1, "titulo": "Quem pede", "texto": f'{p["secretaria"]}\n\nPedido {p["referencia"]}, aberto {tc.quando(p["criado_em"])} por {tc.quem_fez(compra, p["aberto_por"], True)}.', "quadros": []},
            {**comum, "ordem": 2, "titulo": "O que foi pedido", "texto": "", "quadros": [{"titulo": "Itens do pedido", "cabeca": ["Item", "Quantidade", "Unidade", "Catálogo Federal"], "linhas": linhas}]},
            {**comum, "ordem": 3, "titulo": "Modelo dos documentos", "texto": modelo, "quadros": []}]


def pagina(*, base: str, cascata: dict, lido: dict, tipo: str, de: str, consulta: dict[str, str], erro: str = "", digitado: str | None = None) -> str:
    compra, documento, partes = lido["compra"], lido["documento"], lido["partes"]
    nome, ligado = etapas.NOMES_DOS_DOCUMENTOS[tipo][0], redator_ligado(tipo)
    s = etapas.situar(compra)
    contexto = {"base": base, "cascata": cascata, "compra": compra, "tipo": tipo, "de": de, "ligado": ligado, "pode": False}
    aviso = visual.aviso_certo(tc.AVISOS_DO_DOCUMENTO[consulta["feito"]], tira="feito") if consulta.get("feito") in tc.AVISOS_DO_DOCUMENTO else ""
    alto, fim, barra, corpo, estado = "", "", "", "", "aprovado"
    if tipo == "pedido":
        partes = _do_pedido(compra)
        alto = tc.recado("success", f'O pedido está pronto desde que foi aberto, {tc.quando(compra["processo"]["criado_em"])}.', f'A compra está na etapa {s["numero"]} de 9: {_e(s["nome"])}.')
        marca = tc.etiqueta("ok", "check", "Pronto")
    else:
        estado = etapas.estado_do_documento(compra, tipo)
        marca = tc.etiqueta_do_estado(estado)
        if documento is None:
            corpo = _sem_documento(base, cascata, compra, tipo, de, ligado)
        else:
            pode = etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo)
            contexto["pode"] = pode and documento["estado"] == "pronto"
            contexto["pode_na_capa"] = documento["estado"] == "pronto" and etapas.pode_mexer_no_texto(cascata["usuario"], compra, tipo, etapas.CAPA_DO_EDITAL)
            if erro and consulta.get("corrigir", "").isdigit():
                contexto.update(editando=int(consulta["corrigir"]), digitado=digitado, sobre=next((p["id"] for p in partes if str(p["ordem"]) == consulta["corrigir"]), 0))
            elif consulta.get("corrigir", "").isdigit():
                contexto["editando"] = int(consulta["corrigir"])
            if documento["estado"] == "escrevendo":
                alto = _andamento(documento, partes, base, cascata, compra, tipo, de, pode)
            else:
                alto = _aviso_do_documento(base, compra, tipo, documento, estado, contexto["pode"]) + (_para_o_sigma(partes) if tipo == "requisicao" else "")
                titulo, botoes, barra = _acoes(base, cascata, compra, tipo, de, consulta.get("devolver") == "1")
                de_novo = (f'<form method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="de_novo", tipo=tipo)}<button class="br-button" type="submit"{"" if ligado else " disabled"} '
                           'data-ui-pergunta="Escrever tudo de novo?" data-texto="O sistema começa este documento do zero. O texto de agora, com as suas correções, fica guardado." data-sim="Escrever de novo">Escrever tudo de novo</button></form>'
                           if contexto["pode"] else "")
                fim = (f'<section class="fim-do-documento" id="fim">{f"<h2>{_e(titulo)}</h2>" if titulo else ""}{botoes}<div class="acoes-linha">{de_novo}{tc.botao_de_voltar(base, compra, de)}</div></section>'
                       + _relatorio(partes))
    if partes:
        corpo = f'<div class="folha"><article class="texto">{"".join(_parte(p, contexto) for p in partes)}</article>{_indice(partes)}</div>'
    # a barra que acompanha a leitura: some quando o fim do documento, com os mesmos botões, aparece na tela
    acompanha = (f'<div class="barra-da-leitura" data-barra><span class="qual"><strong>{_e(nome)}</strong> {marca}</span><div class="acoes-linha">{barra}{tc.botao_de_voltar(base, compra, de)}</div></div>'
                 if partes and (documento is None or documento["estado"] == "pronto") else "")
    escrito = ""
    if documento is not None and documento["redator"]:
        escrito = f' · {_e(documento["redator"])}{", versão " + str(documento["versao"]) if documento["versao"] > 1 else ""}'
    miolo = (f'{aviso}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>{_e(nome)}</h1>{marca}</div>'
             f'<p class="sub">{_e(compra["processo"]["referencia"])}{escrito}</p>{alto}{_abas(base, compra, tipo, de)}{corpo}{acompanha}{fim}')
    if tipo == "pedido":
        miolo += f'<section class="fim-do-documento" id="fim"><div class="acoes-linha">{tc.botao_de_voltar(base, compra, de)}</div></section>'
    return tc.moldura(nome, miolo, base=base, cascata=cascata, compra=compra, aqui=tipo)


def _pedaco(tela: Any, fonte: Any, usuario_id: int, lido: dict, tipo: str, de: str, base: str, cascata: dict) -> dict:
    """O que mudou desde a última pergunta. Se a escrita parou no meio, chama o redator de novo aqui mesmo."""
    documento, compra = lido["documento"], lido["compra"]
    if documento and documento["parado"] and redator_ligado(tipo):
        r = fonte.retomar_documento(usuario_id, compra["processo"]["id"], tipo)
        if r.get("chamar"):
            chamar_o_redator(fonte, usuario_id, compra["processo"]["id"], r)
    contexto = {"base": base, "cascata": cascata, "compra": compra, "tipo": tipo, "de": de, "ligado": True, "pode": False}
    dados = {"terminou": documento is None or documento["estado"] == "pronto", "segundos": documento["segundos"] if documento else 0, "prontas": documento["prontas"] if documento else 0,
             "todas": documento["partes"] if documento else 0, "ultima": max([p["id"] for p in lido["partes"]], default=0),
             "partes": [{"ordem": p["ordem"], "html": _parte(p, contexto)} for p in lido["partes"]]}
    return tela._resposta(200, json.dumps(dados, ensure_ascii=False), extra={"content-type": "application/json; charset=utf-8"})


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra o documento, e com pedaco=1 só o que mudou depois da parte `depois_de`. POST: escrever, de_novo, corrigir, parte_de_novo, enviou, aprovou e devolveu."""
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, tipo, de = tc.numero_da_compra(entrada), entrada.get("tipo", ""), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != tipo else "compra"
    if numero is None or tipo not in etapas.NOMES_DOS_DOCUMENTOS:
        return tc.nao_achou(tela, base, cascata)
    aqui = f"{tc.DOCUMENTO}?processo={numero}&tipo={tipo}&de={de}"
    erro, digitado, extra = "", None, {}
    if metodo == "POST":
        acao, ordem = campos.get("acao", ""), campos.get("ordem", "")
        if acao in tc.O_QUE_FOI_FEITO:
            feito, erro = tc.responder(tela, fonte, usuario_id, numero, campos)
            if not erro:
                return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito={feito}")
            extra = {"devolver": "1"} if acao == "devolveu" else {}
        elif acao in ("escrever", "de_novo") and tipo in etapas.ETAPA_DO_DOCUMENTO and redator_ligado(tipo):
            # o edital e a minuta nascem juntos, e cada um é escrito por uma chamada
            for t in etapas.DOCUMENTOS[etapas.ETAPA_DO_DOCUMENTO[tipo]] if acao == "escrever" else (tipo,):
                r = fonte.comecar_documento(usuario_id, numero, t, acao == "de_novo")
                if "recusado" in r:
                    erro = "Este documento não pode ser escrito agora. A página mostra como a compra está."
                elif r["chamar"]:
                    chamar_o_redator(fonte, usuario_id, numero, r)
            if not erro:
                return tela._redireciona(base, aqui)
        elif acao == "corrigir" and ordem.isdigit():
            digitado, extra = campos.get("texto_da_parte", ""), {"corrigir": ordem}
            r = fonte.corrigir_parte(usuario_id, numero, tipo, int(ordem), digitado, tela._inteiro(campos.get("sobre", ""), 0, 0, 10 ** 9)) if digitado else {"recusado": "a parte precisa de um texto"}
            if r.get("gravada"):
                return tela._redireciona(base, f"{aqui}&feito=corrigiu#parte-{ordem}")
            erro = (f'Nada foi gravado: {r["recusado"]}.' if "recusado" in r else "Outra pessoa mudou esta parte enquanto você escrevia. O seu texto está na caixa. Confira e salve de novo.")
            print(para_o_log(f"[tela-do-piloto] correcao recusada: {para_o_log(erro)[:160]}"), file=sys.stderr, flush=True)
        elif acao == "parte_de_novo" and ordem.isdigit() and redator_ligado(tipo):
            r = fonte.parte_de_novo(usuario_id, numero, tipo, int(ordem))
            if "recusado" not in r:
                if r["chamar"]:
                    chamar_o_redator(fonte, usuario_id, numero, r)
                return tela._redireciona(base, f"{aqui}#parte-{ordem}")
            erro = "Esta parte não pode ser escrita de novo agora. A página mostra como a compra está."
        else:
            erro = "O pedido veio incompleto, e nada foi gravado."
    depois_de = tela._inteiro(consulta.get("depois_de", ""), 0, 0, 10 ** 9) if consulta.get("pedaco") == "1" else 0
    lido = fonte.documento(usuario_id, numero, tipo if tipo != "pedido" else "estudo_tecnico", depois_de)
    if lido is None:
        return tc.nao_achou(tela, base, cascata)
    if consulta.get("pedaco") == "1" and tipo != "pedido":
        return _pedaco(tela, fonte, usuario_id, lido, tipo, de, base, cascata)
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, lido=lido, tipo=tipo, de=de, consulta={**consulta, **extra}, erro=erro, digitado=digitado))
