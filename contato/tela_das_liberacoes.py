"""A página das três liberações que vêm de fora do setor de compras: a CCOAF, o jurídico e a autoridade (27/12/2026).

Entrada: a compra como compra_em_andamento.ler a devolve, e o que a pessoa digitou do papel que chegou: a resposta, o dia, o número, o texto e o arquivo.
Processamento: contato/etapas_da_compra.py diz qual das três é a da vez. Só ela tem formulário, e só para o setor de compras, que no teste registra as três em nome de cada um. A regra de
cada resposta é conferida pelo banco (contato/liberacoes_da_compra.py), e a frase da recusa volta para a página com o que a pessoa já tinha escrito.
Saída: o HTML, ou o arquivo que veio com a resposta. Depois do sim a pessoa cai na página onde está o próximo passo.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from contato import estudo_dispensado, obra
from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.tela_dos_precos import ARQUIVO_MAXIMO
from contato.tela_visual import _e, icone

# as três, na ordem: o título, quem é, e as respostas: (valor, como se fala, o que o botão diz, o que precisa vir junto, o rótulo da caixa de texto)
AS_TRES: dict[str, dict[str, Any]] = {
    "orcamento": {"titulo": "Se há dinheiro, com a CCOAF", "quem": f"É {etapas.QUEM_E_A_CCOAF}. O edital só começa depois do sim dela.", "pergunta": "O que a CCOAF respondeu?", "dia": "Dia da resposta",
                  "numero": "Número da resposta", "arquivo": None, "respostas": (
                      ("ha_dinheiro", "Há dinheiro", "Registrar que há dinheiro", "numero", None),
                      ("nao_ha_dinheiro", "Não há dinheiro", "Registrar que não há dinheiro", "texto", "O que a CCOAF respondeu"))},
    "juridico": {"titulo": "O parecer do jurídico", "quem": "Ele lê o edital, a minuta e os documentos de antes, e dá o parecer.", "pergunta": "Como é o parecer?", "dia": "Dia do parecer",
                 "numero": "Número do parecer, se tiver", "arquivo": "O parecer, em PDF, PNG ou JPG, de até 4 MB", "respostas": (
                     ("favoravel", "Favorável", "Registrar o parecer favorável", "texto|arquivo", "O texto do parecer, se você não tiver o arquivo"),
                     ("com_correcoes", "Com correções", "Registrar e voltar ao edital", "texto", "O que o jurídico pediu para corrigir"),
                     ("contrario", "Contrário", "Registrar e voltar ao edital", "texto", "Por que o parecer é contrário"))},
    "ressalvas": {"titulo": "A conferência das correções", "quem": "É da Gerência de Análise de Ressalvas, do setor de compras. Ela confere se as correções atendem por inteiro ao parecer.",
                  "pergunta": "As correções atendem ao parecer?", "dia": "Dia da conferência", "numero": "Número da manifestação, se tiver", "arquivo": None, "respostas": (
                      ("atendidas", "Atendem por inteiro", "Registrar que atendem", "", None),
                      ("pendentes", "Falta corrigir", "Registrar e voltar ao edital", "texto", "O que ainda falta corrigir"))},
    "ordenador": {"titulo": "O atestado do ordenador de despesas", "quem": "Quem atesta é o ordenador de despesas da secretaria que pediu a compra. O setor de compras só registra aqui.",
                  "pergunta": "O que o ordenador de despesas respondeu?", "dia": "Dia do atestado", "numero": "Número do atestado no SEI, se tiver", "arquivo": "O atestado assinado, em PDF, PNG ou JPG, de até 4 MB",
                  "falta": "Anexe o atestado ou escreva quem assinou.", "respostas": (
                      ("atestado", "Atestou as correções", "Registrar o atestado", "texto|arquivo", "Quem assinou: nome e cargo"),
                      ("nao_atestado", "Não atestou", "Registrar e voltar ao edital", "texto", "O que o ordenador de despesas pediu"))},
    "autoridade": {"titulo": "A autorização da autoridade", "quem": "Ela autoriza abrir a disputa entre as empresas.", "pergunta": "O que a autoridade decidiu?", "dia": "Dia da autorização",
                   "numero": "Número do despacho, se tiver", "arquivo": None, "respostas": (
                       ("autorizada", "Autorizada", "Registrar a autorização", "", None),
                       ("nao_autorizada", "Não autorizada", "Registrar e voltar ao edital", "texto", "O que a autoridade pediu"))}}
ACAO = {r[0]: "aprovou" if n == 0 else "devolveu" for t in AS_TRES.values() for n, r in enumerate(t["respostas"])}
FEITO = {"ha_dinheiro": "ha_dinheiro", "nao_ha_dinheiro": "sem_dinheiro", "favoravel": "favoravel", "com_correcoes": "voltou", "contrario": "voltou", "autorizada": "autorizada", "nao_autorizada": "voltou",
         "atendidas": "atendidas", "pendentes": "voltou", "atestado": "atestado", "nao_atestado": "voltou"}
TIPOS_DO_ARQUIVO = ".pdf,.png,.jpg,.jpeg"
O_QUE_FALTA = {"numero": "Escreva o número da resposta.", "texto": "Escreva o que veio na resposta.", "texto|arquivo": "Anexe o parecer ou cole o texto dele."}
O_QUE_ENTRA = ("Os documentos desta compra já foram aprovados, cada um na sua etapa. Aqui entram as três liberações que vêm de fora: se há dinheiro, o parecer do jurídico e a autorização da "
               "autoridade.")
COM_RESSALVA = " O parecer pediu correções. Por isso entram também a conferência delas e o atestado do ordenador de despesas, no lugar de um segundo parecer."
AVISOS = {"endereco": tc.AVISOS["endereco"], "favoravel": "Parecer registrado. Falta só a autorização da autoridade.", "atendidas": "Conferência registrada. Falta o atestado do ordenador de despesas.",
          "atestado": "Atestado registrado. Falta só a autorização da autoridade."}


def como_foi(compra: dict, a: dict) -> str:
    """Há dinheiro. Resposta 77/2026, de 20/12/2026."""
    dita = next((r[1] for r in AS_TRES[a["por"]]["respostas"] if r[0] == a["resposta"]), tc.AS_APROVACOES[a["por"]][2])
    papel = " ".join(x for x in (f'Número {a["numero"]},' if a.get("numero") else "", f'de {visual.data_br(visual.dt_.date.fromisoformat(a["dia"]))}.' if a.get("dia") else "") if x)
    return f"{dita}. {papel}" if a.get("numero") else f"{dita}, {papel}" if papel else f"{dita}."


def link_do_arquivo(base: str, compra: dict, a: dict) -> str:
    nome = (compra.get("papeis", {}).get(str(a["id"])) or {}).get("arquivo")
    if not nome:
        return ""
    return f'<a class="br-button secondary small" href="{tc.endereco(base, tc.LIBERACOES, compra["processo"]["id"], arquivo=a["id"])}" data-ui-baixa data-aviso="Arquivo baixado.">{icone("download")}<span>Baixar {_e(nome)}</span></a>'


def _campo_do_arquivo(id_: str, rotulo: str) -> str:
    """A escolha do arquivo. O campo do navegador fala a língua do computador, e por isso quem aparece é o botão. O compra.js mostra o nome e deixa tirar."""
    return (f'<div class="campo-do-arquivo" data-arquivo data-limite="{ARQUIVO_MAXIMO}" data-grande="O arquivo tem {{tamanho}}, e o limite é de {ARQUIVO_MAXIMO // 1_000_000} MB. Escolha um menor." data-outro-tipo="Escolha um PDF ou uma foto em PNG ou JPG."><span class="rotulo" id="{id_}-rotulo">'
            f'{_e(rotulo)}</span><input class="sr-only" id="{id_}" name="arquivo" type="file" accept="{TIPOS_DO_ARQUIVO}" aria-labelledby="{id_}-rotulo"><div class="acoes-linha">'
            f'<label class="br-button secondary" for="{id_}">Escolher o arquivo</label><span data-nome role="status">Nenhum arquivo escolhido.</span>'
            '<button class="br-button small" type="button" data-tira-arquivo hidden>Tirar o arquivo</button></div></div>')


def _formulario(base: str, cascata: dict, compra: dict, qual: str, de: str, digitado: dict[str, str]) -> str:
    t = AS_TRES[qual]
    escolhida = digitado.get("resposta") if digitado.get("resposta") in {r[0] for r in t["respostas"]} else t["respostas"][0][0]
    opcoes, botao, rotulo, pede = "", "", "", ""
    for valor, dito, no_botao, precisa, na_caixa in t["respostas"]:
        if valor == escolhida:
            botao, rotulo, pede = no_botao, na_caixa or "", precisa
        opcoes += (f'<label class="opcao"><input type="radio" name="resposta" value="{valor}" data-botao="{_e(no_botao)}" data-pede="{precisa}" data-dica="{_e(t["falta"] if "falta" in t and "|" in precisa else O_QUE_FALTA.get(precisa, ""))}" data-rotulo="{_e(na_caixa or "")}"'
                   f'{" checked" if valor == escolhida else ""}><span>{_e(dito)}</span></label>')
    # sem JavaScript a caixa de texto fica à vista, com o rótulo de quem não disse sim
    caixa = rotulo or next(r[4] for r in reversed(t["respostas"]) if r[4])
    dia = digitado.get("dia", "")
    return (f'<form class="liberar" id="liberar" method="post" action="{_e(base)}{tc.LIBERACOES}" enctype="multipart/form-data" data-liberar{tc.guarda(f"liberacao-{qual}", tc.da_vez(compra))}>{tc.escondidos(cascata, compra, de, por=qual)}'
            f'<fieldset class="opcoes"><legend>{_e(t["pergunta"])}</legend>{opcoes}</fieldset>'
            f'<div class="dois-campos">{visual._campo_data("dia-da-liberacao", "dia", t["dia"], dia or tc.agora().date().isoformat())}'
            f'<div class="br-input"><label for="numero-da-liberacao">{_e(t["numero"])}</label><input id="numero-da-liberacao" name="numero" type="text" maxlength="60" value="{_e(digitado.get("numero", ""))}" autocomplete="off"></div></div>'
            + (_campo_do_arquivo("arquivo-da-liberacao", t["arquivo"]) if t["arquivo"] else "")
            + f'<div class="br-textarea" data-caixa-do-texto{"" if rotulo or digitado.get("texto_da_liberacao") else " data-so-no-nao"}><label for="texto-da-liberacao">{_e(caixa)}</label>'
              f'<textarea id="texto-da-liberacao" name="texto_da_liberacao" rows="4" maxlength="60000">{_e(digitado.get("texto_da_liberacao", ""))}</textarea></div>'
              f'<div class="acoes-linha"><button class="br-button primary" type="submit">{_e(botao)}</button><span class="quieto" data-o-que-falta role="status" data-pede-agora="{pede}"></span></div></form>')


def _para_abrir(base: str, compra: dict, qual: str) -> str:
    """Os documentos que quem responde precisa ler, já com o caminho de volta para cá."""
    tipos = ("requisicao", "termo_de_referencia") if qual == "orcamento" else ("edital", "minuta_do_contrato", "termo_de_referencia", "estudo_tecnico")
    links = [(etapas.nome_do_documento(compra, t), tc.pagina_do_documento(base, compra, t, "aprovacoes")) for t in tipos if t in compra["documentos"] or t == "estudo_tecnico" and estudo_dispensado.sem_estudo_novo(compra)]
    links.append(("Pesquisa de preços", tc.endereco(base, tc.PRECOS, compra["processo"]["id"], de="aprovacoes")))
    return '<div class="acoes-linha para-abrir">' + "".join(f'<a class="br-button secondary small" href="{d}">{_e(n)}</a>' for n, d in links) + "</div>"


def _para_assinar(compra: dict) -> str:
    """O atestado no texto do decreto, para o ordenador de despesas assinar no SEI. O compra.js copia."""
    texto = etapas.atestado(compra, etapas.ressalva_do_juridico(compra) or {})
    return (f'<p class="texto-do-papel">{_e(texto)}</p><textarea class="sr-only" id="texto-do-atestado" readonly tabindex="-1" aria-hidden="true">{_e(texto)}</textarea><div class="acoes-linha">'
            f'<button class="br-button secondary small" type="button" data-copia="texto-do-atestado" data-copiado="Atestado copiado. Agora é só colar no SEI.">{icone("copiar")}<span>Copiar o atestado</span></button>'
            '<span class="quieto" role="status"></span></div>')


def _cartao(base: str, cascata: dict, compra: dict, s: dict, qual: str, n: int, de: str, digitado: dict[str, str]) -> str:
    valem, t = {**etapas.liberacoes(compra), **etapas.da_ressalva(compra)}, AS_TRES[qual]
    a, da_vez = valem.get(qual) or (etapas.ressalva_do_juridico(compra) if qual == "juridico" else None), s["momento"] == qual
    if a:
        marca = tc.etiqueta("ok", "check", "Registrada")
        texto = compra.get("papeis", {}).get(str(a["id"]), {}).get("texto")
        miolo = (f'<p><strong>{_e(como_foi(compra, a))}</strong></p><p class="quieto">Registrada por {_e(tc.quem_registrou(compra, a))}, {tc.quando(a["feito_em"])}.</p>'
                 + (f'<details><summary>Ver o {"atestado" if qual == "ordenador" else "texto do parecer" if qual == "juridico" else "texto"}</summary><p class="texto-do-papel">{_e(texto)}</p></details>' if texto else "")
                 + tc._se(link_do_arquivo(base, compra, a), '<div class="acoes-linha">', "</div>"))
    elif da_vez:
        marca = tc.etiqueta("info", "clock", "Esperando")
        central = etapas.COMPRAS in etapas.faz_a_parte_de(cascata["usuario"], compra)
        miolo = (f'<p>{_e(t["quem"])}</p>' + (_para_assinar(compra) if qual == "ordenador" else "") + _para_abrir(base, compra, qual)
                 + (_formulario(base, cascata, compra, qual, de, digitado) if central else '<p class="quieto">Quem registra a resposta é o setor de compras.</p>'))
    else:
        ressalva = etapas.ressalva_do_juridico(compra)
        depois = ("Vem depois da requisição aprovada" if qual == "orcamento" else "Vem depois do edital" if s["numero"] < etapas.ORDEM["aprovacoes"] + 1 else "Vem depois da conferência" if qual == "ordenador"
                  else "Vem depois do atestado" if ressalva else "Vem depois do parecer")
        marca, miolo = tc.etiqueta("mudo", "clock", depois), f'<p>{_e(t["quem"])}</p>'
    return f'<li class="{"feita" if a else "vez" if da_vez else "depois"}" id="{qual}"><header><h2>{n}. {_e(t["titulo"])}</h2>{marca}</header>{miolo}</li>'


def recado_de_quem_devolveu(base: str, compra: dict) -> str:
    """O motivo à vista, enquanto a compra não foi mandada de novo: quem respondeu, o dia, o número, o que pediu e o arquivo."""
    a = etapas.devolvida_por_quem_libera(compra)
    if a is None:
        return ""
    titulo = {"nao_ha_dinheiro": "A CCOAF respondeu que não há dinheiro.", "com_correcoes": "O jurídico pediu correções.", "contrario": "O parecer do jurídico foi contrário.",
              "nao_autorizada": "A autoridade não autorizou.", "pendentes": "As correções ainda não atendem ao parecer.", "nao_atestado": "O ordenador de despesas não atestou."}.get(a["resposta"], f'{tc.AS_APROVACOES[a["por"]][0]}: devolveu.')
    papel = " ".join(x for x in (f'Número {_e(a["numero"])}.' if a.get("numero") else "", f'Dia {visual.data_br(visual.dt_.date.fromisoformat(a["dia"]))}.' if a.get("dia") else "") if x)
    return tc.recado("danger", titulo, f'Motivo: {_e(a["motivo"])}' + tc._se(papel, "<br>", ""), link_do_arquivo(base, compra, a))


def pagina(*, base: str, cascata: dict, compra: dict, de: str, digitado: dict[str, str], aviso: str = "", erro: str = "") -> str:
    p, s = compra["processo"], etapas.situar(compra)
    total = obra.total(compra)
    segue = ""
    if s["etapa"] == "pronto":
        segue = tc.recado("success", "As três liberações saíram.", "Falta só o que a última etapa pede." if s["momento"] == "numeros" else "O edital está pronto para publicar.",
                          tc.botao("Abrir o Pronto para publicar", tc.endereco(base, tc.PUBLICAR, p["id"]), True))
    elif s["momento"] not in AS_TRES:
        segue = recado_de_quem_devolveu(base, compra) or tc.recado("info", "Nenhuma liberação é esperada agora.", _e(s["falta"]))
    ressalva = etapas.ressalva_do_juridico(compra)
    quais = ("orcamento", "juridico", *(etapas.DA_RESSALVA if ressalva else ()), "autoridade")
    cartoes = "".join(_cartao(base, cascata, compra, s, qual, n, de, digitado) for n, qual in enumerate(quais, 1))
    corpo = (f'{visual.aviso_certo(aviso, tira="feito") if aviso else ""}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>As três liberações que vêm de fora</h1></div>'
             f'<p class="sub">{_e(p["referencia"])}{f" · {visual.reais(visual.Decimal(str(total)))}" if total is not None else ""}</p><p class="o-que-entra">{O_QUE_ENTRA}{COM_RESSALVA if ressalva else ""}</p>'
             f'{segue}<ol class="liberacoes">{cartoes}</ol><p class="quieto">O registro daqui é a conferência de cada resposta. A assinatura que vale é a do SEI.</p>'
             f'<div class="acoes-linha">{tc.botao_de_voltar(base, compra, de)}</div>{tc.historico_no_fim(compra)}')
    return tc.moldura("As três liberações", corpo, base=base, cascata=cascata, compra=compra, aqui="aprovacoes")


def para_baixar(tela: Any, nome: str, tipo: str, em_base64: str) -> dict:
    """Um arquivo como resposta. O nome vai duas vezes no cabeçalho, porque só a segunda forma aceita acento."""
    simples = re.sub(r'[^A-Za-z0-9._ -]', "_", nome)
    r = tela._resposta(200, em_base64, extra={"content-type": tipo, "content-disposition": f"attachment; filename=\"{simples}\"; filename*=UTF-8''{quote(nome)}"})
    return {**r, "isBase64Encoded": True}


def _registrar(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> tuple[str, str]:
    """(o nome do aviso, a frase do erro) de um registro. O dia chega como a pessoa escreve, 31/12/2026."""
    por, resposta = campos.get("por", ""), campos.get("resposta", "")
    if por not in AS_TRES or resposta not in {r[0] for r in AS_TRES[por]["respostas"]}:
        return "", "O pedido veio incompleto, e nada foi gravado."
    dia, texto, acao = tela._data(campos.get("dia", "")), campos.get("texto_da_liberacao", ""), ACAO[resposta]
    if dia is None:
        return "", visual.ESCREVA_O_DIA
    if campos.get("arquivo_grande"):
        return "", "O arquivo passa de 4 MB. Escolha um menor. Nada foi gravado ainda."
    if acao == "devolveu" and not texto:
        return "", f"{O_QUE_FALTA['texto']} Nada foi gravado ainda."
    liberacao: dict[str, Any] = {"resposta": resposta, "dia": dia.isoformat(), "numero": campos.get("numero") or None, "texto": texto or None}
    if campos.get("arquivo_base64"):
        liberacao["arquivo"] = {"nome": campos.get("arquivo_nome", ""), "base64": campos["arquivo_base64"]}
    r = fonte.andar(usuario_id, numero, "requisicao" if por == "orcamento" else "aprovacoes", acao, por, motivo_do_texto(texto) if acao == "devolveu" else None, liberacao)
    if "recusado" in r:
        return "", f'Nada foi gravado: {r["recusado"]}.' + (" Escolha o arquivo de novo." if "arquivo" in liberacao else "")
    return FEITO[resposta] if r["feito"] else "andou", ""


def motivo_do_texto(texto: str, cabem: int = 2000) -> str:
    """O motivo que as páginas mostram vai até a última frase que cabe. O texto inteiro fica guardado ao lado."""
    if len(texto) <= cabem:
        return texto
    pedaco = texto[:cabem]
    return pedaco[:max(pedaco.rfind(". ") + 1, pedaco.rfind("\n"))].strip() or pedaco.strip()


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra as três, e com arquivo=<número> baixa o que veio na resposta. POST registra a da vez. O token já foi conferido por quem chama."""
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, de = tc.numero_da_compra(entrada), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != "aprovacoes" else "compra"
    if numero is None:
        return tc.nao_achou(tela, base, cascata)
    if metodo == "GET" and consulta.get("arquivo"):
        qual = tela._inteiro(consulta["arquivo"], 0, 1, 10 ** 9)
        arquivo = fonte.arquivo_da_liberacao(usuario_id, numero, qual) if qual else None
        return para_baixar(tela, arquivo["nome"], arquivo["tipo"], arquivo["base64"]) if arquivo else tc.nao_achou(tela, base, cascata)
    erro, digitado = "", {}
    if metodo == "POST":
        feito, erro = _registrar(tela, fonte, usuario_id, numero, campos)
        if not erro:
            destino = {**{f: f"{tc.LIBERACOES}?processo={numero}&de={de}&feito={feito}#{segue}" for f, segue in (("favoravel", "autoridade"), ("atendidas", "ordenador"), ("atestado", "autoridade"))}, "autorizada": f"{tc.PUBLICAR}?processo={numero}&feito={feito}"}
            volta = tela._redireciona(base, destino.get(feito) or f"{tc.COMPRA}?processo={numero}&feito={feito}")
            # o Registro de acesso diz quem respondeu, e se liberou ou devolveu. Quando outra pessoa registrou antes, nada foi gravado aqui
            return volta if feito == "andou" else {**volta, "registro": {"o_que": ACAO[campos["resposta"]], "detalhe": campos["por"]}}
        dia = tela._data(campos.get("dia", ""))
        digitado = {**{k: campos.get(k, "") for k in ("resposta", "numero", "texto_da_liberacao")}, "dia": dia.isoformat() if dia else ""}
    compra = fonte.compra(usuario_id, numero)
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, de=de, digitado=digitado, aviso=AVISOS.get(consulta.get("feito", ""), ""), erro=erro))
