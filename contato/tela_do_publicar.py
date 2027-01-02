"""A última página da compra, o Pronto para publicar: os documentos juntos, os números que só agora são obrigatórios e a data da disputa (27/12/2026).

Entrada: a compra, o edital e a minuta como a função do banco devolve, e os números que o setor de compras digita.
Processamento: contato/regras_da_publicacao.py diz o que o edital ainda pede e conta a data da disputa de hoje, pelos dias úteis do decreto municipal 973/2023. O número que a pessoa já tinha
escrito na capa, ou na página da compra, vem preenchido. Quem grava é contato/publicacao_da_compra.py, tudo de uma vez.
Saída: o HTML. Depois de gravar, a página mostra os números, o dia da disputa e o que fazer com os arquivos.
"""
from __future__ import annotations

import importlib.util
from datetime import date
from typing import Any

from contato import estudo_dispensado, obra, onde_parou, regras_do_edital
from contato import etapas_da_compra as etapas
from contato import regras_da_publicacao as regras
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.tela_visual import _e, icone

MAXIMO_DE_OUTROS = 30
AVISOS = {"endereco": tc.AVISOS["endereco"], "autorizada": "Autorização registrada. As três liberações saíram.", "pronta": "Números gravados. O edital está pronto para publicar.", "igual": "Nada mudou desde a última vez."}


def tem_pdf() -> bool:
    """O programa que faz o PDF é de outro pacote (contato/documento_em_pdf.py). Enquanto ele não chega, a página só mostra o caminho de abrir."""
    return importlib.util.find_spec("contato.documento_em_pdf") is not None


def _do_edital(fonte: Any, usuario_id: int, numero: int) -> list[dict[str, Any]]:
    partes = []
    for tipo in etapas.DOCUMENTOS["edital"]:
        lido = fonte.documento(usuario_id, numero, tipo)
        partes += lido["partes"] if lido else []
    return partes


def _os_campos(compra: dict, partes: list[dict[str, Any]]) -> tuple[dict[str, str], list[str]]:
    """({campo: o que já se sabe dele}, os outros dados que este edital pede pelo nome)."""
    gravados, faltam = {**compra["campos"].get("pronto", {}), "processo_no_sei": compra["campos"].get("pedido", {}).get("processo_no_sei", "")}, regras.faltas(partes)
    da_capa, pedidos = {"pregoeiro": compra.get("pregoeiro_de_antes", ""), **regras.ja_digitados(partes)}, {regras.campo_da_falta(f) for f in faltam}
    campos = {c: gravados.get(c) or da_capa.get(c, "") for c in regras.CAMPOS if c in regras.obrigatorios(compra) or c in pedidos or gravados.get(c)}
    return campos, [f for f in faltam if regras.campo_da_falta(f) is None][:MAXIMO_DE_OUTROS]


def _formulario(base: str, cascata: dict, compra: dict, partes: list[dict[str, Any]], de: str, digitado: dict[str, str], aberto: bool, sugerido: date) -> str:
    campos, outros = _os_campos(compra, partes)
    nomes = regras.nomes_dos_campos(compra)
    sugerido_antes = bool(compra.get("pregoeiro_de_antes")) and campos.get("pregoeiro") == compra["pregoeiro_de_antes"] and "pregoeiro" not in digitado
    entradas = "".join(
        f'<div class="br-input"><label for="p-{c}">{_e(nomes[c][0])}</label><input id="p-{c}" name="{c}" type="text" maxlength="{120 if c == "pregoeiro" else 60}" required '
        f'data-falta="Escreva {_e(nomes[c][1])}." value="{_e(digitado.get(c, valor))}" autocomplete="off"{" placeholder=" + chr(34) + "número/ano" + chr(34) if c.startswith("numero") else ""}{" aria-describedby=de-onde-o-pregoeiro" if c == "pregoeiro" and sugerido_antes else ""}>'
        + ('<p class="ajuda" id="de-onde-o-pregoeiro">O nome veio da última compra. Troque se for outra pessoa.</p>' if c == "pregoeiro" and sugerido_antes else "") + "</div>"
        for c, valor in campos.items())
    entradas += "".join(
        f'<div class="br-input"><label for="p-outro-{n}">{_e(nome[0].upper() + nome[1:])}</label><input type="hidden" name="nome_{n}" value="{_e(nome)}"><input id="p-outro-{n}" name="outro_{n}" type="text" maxlength="300" '
        f'required data-falta="Preencha {_e(nome)}." value="{_e(digitado.get(f"outro_{n}", ""))}" autocomplete="off"></div>' for n, nome in enumerate(outros, 1))
    escolhido = digitado.get("dia_da_disputa") or compra["campos"].get("pronto", {}).get("dia_da_disputa", "")
    dia = escolhido if escolhido > sugerido.isoformat() else sugerido.isoformat()
    o_dia, ajuda = (visual._campo_data("p-dia_da_disputa", "dia_da_disputa", "Dia da disputa", dia), f'<p class="ajuda">{_da_data(compra, partes, sugerido)} Troque só se precisar.</p>') if (
        regras.obrigatorios(compra) == regras.OBRIGATORIOS) else ("", "")          # a compra sem licitação não tem dia de disputa
    cancelar = '<button class="br-button secondary" type="button" data-fecha="numeros">Cancelar</button>' if etapas.numeros_gravados(compra) else ""
    return (f'<form class="numeros" id="numeros" method="post" action="{_e(base)}{tc.PUBLICAR}" data-acende{tc.guarda("numeros", tc.da_vez(compra))}{"" if aberto else " hidden"}>{tc.escondidos(cascata, compra, de, sugerido=sugerido.isoformat())}'
            f'<div class="dois-campos">{entradas}{o_dia}</div>{ajuda}'
            f'<div class="acoes-linha"><button class="br-button primary" type="submit">Gravar e deixar pronto para publicar</button>{cancelar}<span class="quieto" data-o-que-falta role="status"></span></div></form>')


def _da_data(compra: dict, partes: list[dict[str, Any]], disputa: date) -> str:
    c = regras.calendario(compra["itens"], partes, tc.agora().date())
    return (f"O sistema contou {c.dias_uteis} dias úteis a partir da divulgação do edital, prevista para {visual.data_br(c.publicacao)}, como manda o decreto municipal 973/2023, artigo 18. "
            f"O primeiro dia possível é {visual.data_br(disputa)}, às {regras_do_edital.ABERTURA}.")


def _os_documentos(base: str, compra: dict) -> str:
    """Tudo o que foi feito, junto, na ordem das etapas."""
    p, linhas, pdf = compra["processo"], "", tem_pdf()

    def linha(nome: str, detalhe: str, abre: str, baixa: str = "") -> str:
        return (f'<li><div><strong>{_e(nome)}</strong><p>{_e(detalhe)}</p></div><div class="acoes-linha">{baixa}<a class="br-button secondary small" href="{abre}" aria-label="Abrir: {_e(nome)}">Abrir</a></div></li>')

    linhas += linha("Documento do pedido", f'Aberto {tc.quando(p["criado_em"])}.', tc.pagina_do_documento(base, compra, "pedido", "publicar"))
    for tipo in etapas.ETAPA_DO_DOCUMENTO:
        if d := compra["documentos"].get(tipo):
            nome = etapas.nome_do_documento(compra, tipo)
            baixa = (f'<a class="br-button secondary small" href="{tc.endereco(base, "/documento/baixar", p["id"], tipo=tipo)}" data-ui-baixa="pdf" data-aviso="Arquivo baixado." aria-label="Baixar em PDF: {_e(nome)}">'
                     f'{icone("download")}<span>Baixar em PDF</span></a>') if pdf else ""
            linhas += linha(nome, f'Escrito {tc.quando(d["terminou_em"])}.' + (f' {d["corrigidas"]} {"parte corrigida" if d["corrigidas"] == 1 else "partes corrigidas"} à mão.' if d["corrigidas"] else ""),
                            tc.pagina_do_documento(base, compra, tipo, "publicar"), baixa)
        elif tipo == "estudo_tecnico" and estudo_dispensado.sem_estudo_novo(compra):
            linhas += linha(etapas.nome_do_documento(compra, tipo), "Vem de uma compra anterior que pede a mesma coisa." if estudo_dispensado.chave(compra) else "A compra segue sem ele, com a justificativa aprovada.", tc.pagina_do_documento(base, compra, tipo, "publicar"))
        if tipo == "estudo_tecnico":
            total = obra.total(compra)
            linhas += linha("Pesquisa de preços", f"Valor da compra: {visual.reais(visual.Decimal(str(total)))}." if total is not None else "Fechada pelo setor de compras.", tc.endereco(base, tc.PRECOS, p["id"], de="publicar"))
    linhas += linha("As três liberações", "A CCOAF, o jurídico e a autoridade já liberaram.", tc.endereco(base, tc.LIBERACOES, p["id"], de="publicar"))
    return f'<section class="bloco" aria-labelledby="h-reunidos"><h2 id="h-reunidos">Os documentos desta compra</h2><ul class="documentos-da-compra">{linhas}</ul></section>'


def pagina(*, base: str, cascata: dict, compra: dict, partes: list[dict[str, Any]], de: str, digitado: dict[str, str], aviso: str = "", erro: str = "", mudando: bool = False) -> str:
    p, s = compra["processo"], etapas.situar(compra)
    central, faixas = etapas.COMPRAS in etapas.faz_a_parte_de(cascata["usuario"], compra), (visual.aviso_certo(aviso, tira="feito") if aviso else "") + (visual.faixa_de_erro(erro) if erro else "")
    alto = f'{faixas}<div class="cabeca-compra"><h1>Pronto para publicar</h1>{tc.etiqueta("ok", "check", "Pronto") if s["momento"] == "pronto" else ""}</div><p class="sub">{_e(p["referencia"])} · {_e(onde_parou.nome(compra))}</p>'
    if s["etapa"] != "pronto":
        meio = (f'<section class="vazio">{icone("clock", "ic grande")}<h2>Esta é a última etapa.</h2><p>Ela abre quando a autoridade autoriza a disputa. {_e(s["falta"])}</p></section>')
        return tc.moldura("Pronto para publicar", f'{alto}{meio}<div class="acoes-linha">{tc.botao_de_voltar(base, compra, de)}</div>{tc.historico_no_fim(compra)}', base=base, cascata=cascata, compra=compra, aqui="publicar")
    sugerido, campos = regras.calendario(compra["itens"], partes, tc.agora().date()).disputa, compra["campos"].get("pronto", {})
    if s["momento"] == "numeros":
        pedidos, outros = _os_campos(compra, partes)
        meio = (f'<section class="aprovar" aria-labelledby="h-num"><h2 id="h-num">As três liberações saíram. {_e(regras.o_que_falta(compra, "pregoeiro" in pedidos, bool(outros)))}</h2>'
                '<p>Cada um entra no lugar dele no edital e na minuta, e o edital fica pronto.</p>')
        meio += _formulario(base, cascata, compra, partes, de, digitado, True, sugerido) if central else "<p>Quem preenche é o setor de compras.</p>"
        meio += "</section>"
    else:
        dia, curta = campos.get("dia_da_disputa", ""), bool(campos.get("dia_da_disputa")) and campos["dia_da_disputa"] < sugerido.isoformat()
        numeros = "".join(f"<div><dt>{_e(regras.nomes_dos_campos(compra)[c][0])}</dt><dd>{_e(v)}</dd></div>" for c, v in _os_campos(compra, [])[0].items() if v)
        disputa = f"<div><dt>Dia da disputa</dt><dd>{visual.data_br(date.fromisoformat(dia))}, às {regras_do_edital.ABERTURA}</dd></div>" if dia else ""
        refaz = ""
        if curta and central:
            refaz = tc.recado("warning", "O dia da disputa precisa ser refeito.", f"O edital ainda não saiu no dia previsto. Contando de hoje, a disputa só pode abrir em {visual.data_br(sugerido)}.",
                              f'<form method="post" action="{_e(base)}{tc.PUBLICAR}">{tc.escondidos(cascata, compra, de, sugerido=sugerido.isoformat(), refazer=1)}<button class="br-button primary small" type="submit">Refazer a data</button></form>')
        o_que_faz = ("Abra o edital e a minuta, ponha os dois na plataforma da disputa, e o processo inteiro no SEI." if central else "O setor de compras põe o edital na plataforma da disputa e no SEI.")
        meio = (f'{refaz}<section class="aprovar pronto-fim" aria-labelledby="h-fim"><h2 id="h-fim">{icone("check")}<span>O edital está pronto para publicar.</span></h2><p>{o_que_faz}</p><dl class="numeros-da-compra">{numeros}{disputa}</dl>'
                + (f'<div class="acoes-linha">{tc.botao("Abrir o edital", tc.pagina_do_documento(base, compra, "edital", "publicar"), True)}{tc.botao("Abrir a minuta", tc.pagina_do_documento(base, compra, "minuta_do_contrato", "publicar"))}'
                   f'<a class="br-button" href="{tc.endereco(base, tc.PUBLICAR, p["id"], de=de, mudar=1)}#numeros" data-abre="numeros">Mudar os números ou a data</a></div>{_formulario(base, cascata, compra, partes, de, digitado, mudando or bool(erro), sugerido)}' if central else "")
                + "</section>")
    corpo = f'{alto}{meio}{_os_documentos(base, compra)}<div class="acoes-linha fim-da-pagina">{tc.botao_de_voltar(base, compra, de)}</div>{tc.historico_no_fim(compra)}'
    return tc.moldura("Pronto para publicar", corpo, base=base, cascata=cascata, compra=compra, aqui="publicar")


def _gravar(tela: Any, fonte: Any, usuario_id: int, compra: dict, partes: list[dict[str, Any]], campos: dict[str, str]) -> tuple[str, str]:
    """(o nome do aviso, a frase do erro). O dia que a pessoa não mudou não vai, e o banco conta de novo: a página pode ter ficado aberta de um dia para o outro."""
    if campos.get("refazer"):
        valores, outros = {c: v for c, v in _os_campos(compra, partes)[0].items() if v}, {}
    else:
        valores = {c: campos.get(c, "") for c in regras.CAMPOS if c in campos}
        outros = {campos[f"nome_{n}"]: campos.get(f"outro_{n}", "") for n in range(1, MAXIMO_DE_OUTROS + 1) if campos.get(f"nome_{n}")}
        if campos.get("dia_da_disputa"):
            dia = tela._data(campos["dia_da_disputa"])
            if dia is None:
                return "", visual.ESCREVA_O_DIA
            if dia.isoformat() != campos.get("sugerido"):
                valores["dia_da_disputa"] = dia.isoformat()
    r = fonte.deixar_pronta(usuario_id, compra["processo"]["id"], valores, outros)
    if "recusado" in r:
        return "", f'Nada foi gravado: {r["recusado"]}.'
    return "pronta" if r["feito"] else "igual", ""


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra os documentos, os números e o dia da disputa. POST grava os números, ou refaz só a data. O token já foi conferido por quem chama."""
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, de = tc.numero_da_compra(entrada), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != "publicar" else "compra"
    compra = fonte.compra(usuario_id, numero) if numero is not None else None
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    partes, erro = _do_edital(fonte, usuario_id, numero) if etapas.situar(compra)["etapa"] == "pronto" else [], ""
    if metodo == "POST":
        feito, erro = _gravar(tela, fonte, usuario_id, compra, partes, campos)
        if not erro:
            return tela._redireciona(base, f"{tc.PUBLICAR}?processo={numero}&de={de}&feito={feito}")
    digitado = {}
    if erro:
        dia = tela._data(campos.get("dia_da_disputa", ""))
        digitado = {**{k: v for k, v in campos.items() if k in regras.CAMPOS or k.startswith("outro_")}, "dia_da_disputa": dia.isoformat() if dia else ""}
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, partes=partes, de=de, digitado=digitado, erro=erro, mudando=consulta.get("mudar") == "1",
                                                       aviso=AVISOS.get(consulta.get("feito", ""), "")))
