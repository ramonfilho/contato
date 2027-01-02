"""A parte da página da compra que é só da obra e do serviço de engenharia: o recado para a engenharia, os papéis que chegaram e a troca do tipo (31/12/2026).

Para que serve: a pessoa pede a obra, copia o recado e baixa os papéis num clique. Quando a engenharia manda o que falta, ela aperta Chegou tudo, ou só o que chegou, e a folha sai no mesmo clique de salvar.
Entrada: a compra como compra_em_andamento.ler a devolve. O tipo, os papéis e as frases vêm de contato/obra.py.
Processamento: a página da compra (contato/tela_da_compra.py) chama `caixa` no lugar do próximo passo, `papeis` logo abaixo e `do_tipo` em toda compra. `gravar` atende os dois envios desta parte.
Saída: o HTML, e a página de volta com a folha já baixando (compra.js, data-baixa-sozinho).
A meta é de até cinco cliques por visita. Quem conta é tests/test_obra_no_navegador.py."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from contato import baixar_documentos, obra, regras_do_edital
from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato.documento_em_pdf import nome_da_secretaria
from contato.tela_visual import _e, icone

AVISO_DA_FOLHA = ' data-aviso="Folha baixada."'          # a que baixa sozinha não avisa de novo: a página já diz que os papéis foram gravados
MUDAR, ANOTAR = "mudar_o_tipo", "obra"          # os dois envios desta parte
CAMPOS_DA_TELA = {"valor_da_planilha": obra.VALOR, "data_base": obra.DATA_BASE, "prazo_da_obra": obra.PRAZO, "sei_da_obra": obra.SEI}


def pode(cascata: dict, compra: dict) -> bool:
    return etapas.pode_mexer_na_obra(cascata["usuario"], compra)


def _botao_do_recado(base: str, cascata: dict, compra: dict, texto: str) -> str:
    """Um clique faz as duas coisas: o recado vai para a área de copiar, e os PDFs prontos descem juntos."""
    recado = obra.recado(compra, secretaria=nome_da_secretaria(compra["processo"]["secretaria"]), quem=cascata["usuario"]["nome"])
    destino = tc.endereco(base, tc.BAIXAR, compra["processo"]["id"], tipo=baixar_documentos.TODOS)
    return (f'<textarea class="sr-only" id="recado-da-obra" readonly tabindex="-1" aria-hidden="true">{_e(recado)}</textarea>'
            f'<a class="br-button primary" href="{destino}" data-ui-baixa="zip" data-copia="recado-da-obra" data-copiado="Recado copiado. Cole na mensagem para a engenharia.">{icone("copiar")}<span>{_e(texto)}</span></a>'
            f'<span class="copiou" role="status"></span></div><details class="ver-o-recado"><summary>Ver o recado</summary><pre>{_e(recado)}</pre></details>')


def botao_da_folha(base: str, compra: dict, forte: bool = False, sozinha: bool = False) -> str:
    destino = tc.endereco(base, tc.BAIXAR, compra["processo"]["id"], tipo=obra.FOLHA)
    return (f'<a class="br-button {"primary" if forte else "secondary"}" href="{destino}" data-ui-baixa="pdf"{" data-baixa-sozinho" if sozinha else AVISO_DA_FOLHA}>'
            f'{icone("download")}<span>Baixar a folha</span></a>')


def caixa(base: str, cascata: dict, compra: dict, consulta: dict[str, str], fora: str = "") -> str:
    """O alto da página, no lugar do próximo passo. Vale enquanto a compra espera a engenharia, e na obra que já tem estudo e chegou a um documento feito fora do sistema. `fora` diz qual é ele."""
    tem, falta = obra.chegaram(compra), obra.faltam(compra)
    titulo = fora or ("Nesta compra, a engenharia traz o projeto e a planilha." if not tem else obra.frase_da_vez(compra))
    if not pode(cascata, compra):
        return tc._caixa(titulo, "Quem acompanha os papéis é a secretaria.")
    sozinha = consulta.get("baixar") == "1"
    if not tem:
        texto, acoes = f"O recado para {'a engenharia' if fora else 'ela'} está pronto. Copie e mande. Quando os papéis chegarem, volte aqui.", _botao_do_recado(base, cascata, compra, "Copiar o recado e baixar os PDFs")
    elif falta:
        nomes = [obra.PAPEIS[p][0] for p in falta]
        texto, acoes = f'Falta chegar: {", ".join(nomes)}.', f'{botao_da_folha(base, compra, sozinha=sozinha)}{_botao_do_recado(base, cascata, compra, "Copiar o recado do que falta")}'
    else:
        texto, acoes = f"{'Os papéis da engenharia chegaram. ' if fora else ''}A folha está pronta. Ponha no processo do SEI, junto dos papéis.", f"{botao_da_folha(base, compra, True, sozinha)}</div>"
    return f'<section class="proximo da-obra" id="responder" aria-labelledby="h-prox"><div><h2 id="h-prox">{_e(titulo)}</h2><p>{_e(texto)}</p></div><div class="acoes-linha">{acoes}</section>'


def _na_tela(campo: str, valor: str | None) -> str:
    """O que está gravado, como a pessoa o lê na caixa."""
    return regras_do_edital.reais(float(valor)).removeprefix("R$ ") if campo == obra.VALOR and valor else valor or ""


def _campo(nome: str, rotulo: str, valor: str, exemplo: str, largo: int, erro: str = "") -> str:
    do_erro = f' data-ui-erro="{_e(erro)}"' if erro else ""
    return (f'<div class="br-input"><label for="{nome}">{rotulo}</label><input id="{nome}" name="{nome}" type="text" maxlength="{largo}" value="{_e(valor)}" placeholder="{_e(exemplo)}" autocomplete="off"'
            f'{" inputmode=decimal" if nome == "valor_da_planilha" else ""}{do_erro}></div>')


def _papeis_gravados(dita: dict[str, Any]) -> str:
    """A versão do que a pessoa escreveu e não gravou. Ela só muda quando um destes campos muda no banco: a troca do tipo da compra não apaga o texto."""
    return hashlib.sha256(json.dumps([dita.get(c) for c in ("chegaram", "sei", "valor", "data_base", "prazo")], default=str).encode()).hexdigest()[:16]


def papeis(base: str, cascata: dict, compra: dict, consulta: dict[str, str]) -> str:
    """O que a pessoa informa quando os papéis chegam. `consulta` traz de volta o que ela escreveu quando o envio foi recusado."""
    dita, tem = compra.get("obra") or {}, obra.chegaram(compra)
    if not pode(cascata, compra):
        return ""
    recusado = consulta.get("acao") == ANOTAR
    if recusado:
        tem = [p for p in obra.PAPEIS if consulta.get(f"chegou_{p}") == "1"]
    v = {k: consulta.get(k, "") if recusado else _na_tela(CAMPOS_DA_TELA[k], dita.get(onde))
         for k, onde in (("valor_da_planilha", "valor"), ("data_base", "data_base"), ("prazo_da_obra", "prazo"), ("sei_da_obra", "sei"))}
    erros = {k: consulta.get(f"errado_{k}", "") if recusado else "" for k in v}
    # a linha que ela tinha na tela, como na correção de uma parte do documento (contato/tela_do_documento.py). A página recusada continua com a de antes, porque o que está nas caixas é de antes
    sobre = consulta.get("sobre", "0") if recusado else dita.get("sobre", 0)

    def linha(nome: str, rotulo: str, detalhe: str, sim: bool, mais: str = "") -> str:
        ajuda = f"<small>{_e(detalhe)}</small>" if detalhe else ""
        return f'<div class="br-checkbox"><input id="{nome}" name="{nome}" type="checkbox" value="1"{" checked" if sim else ""}{mais}><label for="{nome}"><strong>{_e(rotulo)}</strong>{ajuda}</label></div>'
    linhas = "".join(linha(f"chegou_{p}", nome, vem, p in tem, " data-um-papel") for p, (nome, vem, _) in obra.PAPEIS.items())
    # sem o autocomplete, o Voltar do navegador devolvia as caixas de antes junto da linha de agora, e salvar apagava o que outra pessoa marcou
    # vazio de propósito no começo: a folha é um papel do processo, e quem diz que chegou é a pessoa
    return (f'<section class="bloco papeis-da-obra" id="obra" aria-labelledby="h-obra"><h2 id="h-obra">Os papéis chegaram?</h2>'
            f'<form method="post" action="{_e(base)}{tc.COMPRA}" autocomplete="off"{tc.guarda("papeis-da-obra", _papeis_gravados(dita))}>{tc.escondidos(cascata, compra, "", acao=ANOTAR)}'
            f'<fieldset><legend>O que a engenharia mandou</legend>{linha("chegou_tudo", "Chegou tudo", "", len(tem) == len(obra.PAPEIS), " data-todos-os-papeis")}{linhas}</fieldset>'
            f'<div class="campos-da-obra">{_campo("sei_da_obra", "Número do processo no SEI", v["sei_da_obra"], "", 60, erros["sei_da_obra"])}{_campo("valor_da_planilha", "Valor total da planilha, em reais", v["valor_da_planilha"], "195.500,00", 24, erros["valor_da_planilha"])}'
            f'{_campo("data_base", "Data-base da planilha, mês e ano", v["data_base"], "10/2026", 40, erros["data_base"])}{_campo("prazo_da_obra", "Prazo da obra", v["prazo_da_obra"], "180 dias", 40, erros["prazo_da_obra"])}</div><input type="text" hidden name="sobre" value="{_e(sobre)}">'
            f'<div class="acoes-linha"><button class="br-button primary" type="submit">Salvar e baixar a folha</button></div>'
            '<p class="quieto">O sistema não confere o conteúdo dos papéis, e a folha diz isso.</p></form></section>')


def do_tipo(base: str, cascata: dict, compra: dict) -> str:
    """O tipo que vale, com um botão para cada um dos outros. Trocar é um clique, e quem não mexe segue com a sugestão."""
    vale, escolha = obra.tipo(compra), (compra.get("obra") or {}).get("escolha")
    if not pode(cascata, compra):
        return ""
    de_onde = f'Quem escolheu foi {_e(tc.quem_fez(compra, escolha["usuario_id"], True))}, {tc.quando(escolha["gravado_em"])}.' if escolha else "O sistema escolheu pelo pedido." if vale != obra.COMUM else ""
    # a compra que passou do estudo sem ter um volta para ele, e a pessoa confirma antes. A que fica no lugar troca com um clique
    volta = {t: etapas.o_tipo_faz_voltar(compra, t) for t in obra.TIPOS}
    pergunta = (f' data-ui-pergunta="A compra volta para o estudo técnico. Mudar mesmo assim?" data-sim="Mudar o tipo" data-texto="Ela está em {_e(etapas.situar(compra)["nome"])} e passa a esperar a engenharia. '
                'Se você desfizer depois, o que já foi aprovado precisa ser aprovado de novo. Os textos e os preços ficam guardados."')
    botoes = "".join(f'<form method="post" action="{_e(base)}{tc.COMPRA}">{tc.escondidos(cascata, compra, "", acao=MUDAR, tipo_da_compra=t, ciente="1" if volta[t] else "")}'
                     f'<button class="br-button secondary small" type="submit"{pergunta if volta[t] else ""}>{diz}</button></form>'
                     for t, (_, _, diz) in obra.TIPOS.items() if t != vale)
    return (f'<section class="tipo-da-compra" id="tipo" aria-label="Tipo da compra"><p>Tipo da compra: <strong>{obra.TIPOS[vale][0]}</strong>. <span class="quieto">{de_onde}</span></p>'
            f'<div class="acoes-linha"><span class="quieto">Não é isso?</span>{botoes}</div></section>')


def linha_do_documento(base: str, compra: dict) -> str:
    """A folha na lista de documentos da compra."""
    falta = obra.quantos_faltam(compra)
    estado = tc.etiqueta("mudo", "", "Falta papel") if falta else tc.etiqueta("ok", "check", "Completa")
    return (f"<li><div><strong>Folha dos papéis da engenharia</strong><p>{falta or 'Todos os papéis chegaram.'}</p></div><div class='acoes-linha'>{estado}"
            f'{tc.botao_de_baixar(base, compra, obra.FOLHA, "Baixar", "Folha baixada.", True)}</div></li>')


def no_documento(base: str, compra: dict, tipo: str, de: str) -> str:
    """O que a página do estudo, do termo, do edital e da minuta mostra na obra: onde ver o que falta, sem botão de escrever."""
    espera = etapas.situar(compra)["momento"] == etapas.DA_ENGENHARIA
    titulo = "Nesta compra, a engenharia traz o projeto e a planilha." if espera else etapas.feito_fora(compra, etapas.ETAPA_DO_DOCUMENTO[tipo])
    return (f'<section class="proximo"><div><h2>{_e(titulo)}</h2><p>{_e(obra.frase_da_vez(compra))} Veja na página da compra o que chegou.</p></div>'
            f'<a class="br-button primary" href="{tc.endereco(base, tc.COMPRA, compra["processo"]["id"])}#obra">{"Ver o que falta" if obra.faltam(compra) else "Abrir a compra"}</a></section><div class="acoes">{tc.botao_de_voltar(base, compra, de)}</div>')


def historico(campo: dict[str, Any]) -> str | None:
    """A frase de um campo da obra no histórico da compra, ou nada quando ele não é daqui."""
    nome, valor = campo["campo"], campo["valor"]
    if nome == obra.TIPO:
        return f"Tipo da compra: {obra.TIPOS[valor][0].lower()}"
    if nome == obra.CHEGARAM:
        ditos = [obra.PAPEIS[p][0] for p in (valor or "").split(",") if p in obra.PAPEIS]
        return "Papéis da engenharia: todos chegaram" if len(ditos) == len(obra.PAPEIS) else f'Papéis da engenharia que chegaram: {", ".join(ditos) or "nenhum"}'
    if nome == obra.VALOR:
        return f'Valor da planilha: {regras_do_edital.reais(float(valor)) if valor else "apagado"}'
    rotulo = {obra.DATA_BASE: "Data-base da planilha", obra.PRAZO: "Prazo da obra"}.get(nome)
    return f'{rotulo}: {valor or "apagado"}' if rotulo else None


def gravar(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> tuple[str, str]:
    """Atende os dois envios desta parte. Volta (o que pôr no endereço da compra, a frase do erro)."""
    if campos["acao"] == MUDAR:
        r = fonte.mudar_o_tipo(usuario_id, numero, campos.get("tipo_da_compra", ""), campos.get("ciente") == "1")
        return "feito=tipo#conteudo", tc.a_recusa(r["recusado"]) if "recusado" in r else ""
    ditos: dict[str, Any] = {no_banco: campos[na_tela] for na_tela, no_banco in CAMPOS_DA_TELA.items() if na_tela in campos}
    if ditos.get(obra.VALOR):
        lido = tela._valor(ditos[obra.VALOR])
        ditos[obra.VALOR] = str(lido) if lido is not None else ditos[obra.VALOR]
    ditos[obra.CHEGARAM] = [p for p in obra.PAPEIS if campos.get("chegou_tudo") == "1" or campos.get(f"chegou_{p}") == "1"]
    r = fonte.anotar_a_obra(usuario_id, numero, ditos, tela._inteiro(campos.get("sobre", ""), 0, 0, 10 ** 15))          # a página que não diz a linha manda 0, e nada do que já estava gravado se apaga
    na_tela = {no_banco: nome for nome, no_banco in CAMPOS_DA_TELA.items()}
    if "recusado" in r:          # a frase vai também para junto do campo que precisa mudar
        if errado := next((na_tela[c] for c, frase in obra.ESCREVA.items() if frase.rstrip(".") in r["recusado"]), None):
            campos[f"errado_{errado}"] = r["recusado"]
        return "", tc.a_recusa(r["recusado"])
    if r.get("gravada", True):
        return f"feito={'obra_de_duas' if r.get('de_outra') else 'obra'}&baixar=1#conteudo", ""
    # as duas mudaram o mesmo campo. A página volta com o que ela escreveu, o que a outra gravou nos campos em que ela não mexeu, e em cada campo que bateu o que está gravado agora
    for campo, nome in na_tela.items():
        if campo not in r["batem"] and campo in r["escrito"]:
            campos[nome] = _na_tela(campo, r["escrito"][campo])
    tem = (r["escrito"].get(obra.CHEGARAM) or "").split(",")
    campos.update({f"chegou_{p}": "1" if p in tem else "" for p in obra.PAPEIS}, sobre=str(r["sobre"]))
    campos.update({f"errado_{na_tela[c]}": tc.o_que_a_outra_fez(_na_tela(c, agora)) for c, agora in r["batem"].items()})
    return "", tc.OUTRA_PESSOA
