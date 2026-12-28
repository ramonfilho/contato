"""A lista das compras e a página de uma compra, o centro do caminho do pedido até o edital pronto (27/12/2026, Decisão 291: "Tudo dentro da Compra").

Entrada: a compra como compra_em_andamento.ler a devolve, a pessoa que está na tela e a página de onde ela veio.
Processamento: contato/etapas_da_compra.py diz em que ponto a compra está e de quem é a vez, e daqui sai uma página só: as 9 etapas, o próximo passo, os documentos, o
histórico e o que foi pedido. O setor de compras aprova ou devolve por ela. As três liberações que vêm de fora têm a página delas (tela_das_liberacoes.py), e o fim também
(tela_do_publicar.py).
Saída: o HTML. As peças que as outras páginas da compra também usam (a faixa das etapas, a moldura, o caminho de volta, o formulário de devolver) moram aqui.

De onde a pessoa veio (`de`): o endereço de cada página da compra diz a página de antes, e o botão Voltar leva a ela. Sem `de`, volta para a compra.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from contato import etapas_da_compra as etapas
from contato import segue_sozinho
from contato import tela_visual as visual
from contato.tela_visual import _e, icone

COLUNA_DO_VALOR = '<th scope="col" class="num">Valor estimado</th>'
SPAN_DO_TEXTO, LINHA_DE_ACOES = '<span class="message-body"> ', '<div class="acoes-linha">'
LISTA, COMPRA, DOCUMENTO, PRECOS, MODELO = "/compras", "/compra", "/documento", "/precos", "/compras-parecidas"
LIBERACOES, PUBLICAR = "/liberacoes", "/publicar"
FUSO = timezone(timedelta(hours=-3))
JA_ANDOU = "Esta compra já tinha andado. A página mostra como ela está agora."
O_QUE_FOI_FEITO = {"enviou": "Enviado.", "aprovou": "Aprovado.", "devolveu": "Devolvido com o motivo."}
ESTADOS = {"nao": ("mudo", "clock", "Ainda não começou"), "escrevendo": ("info", "refresh", "Escrevendo"), "pronto": ("aviso", "info", "Falta enviar"),
           "enviado": ("info", "clock", "Esperando a resposta"), "devolvido": ("erro", "back", "Devolvido"), "aprovado": ("ok", "check", "Aprovado")}
# as três liberações que vêm de fora: (quem é, o que a página da compra diz quando é a vez dela, como se fala o sim)
AS_APROVACOES = {
    "orcamento": ("CCOAF", f"Ela é {etapas.QUEM_E_A_CCOAF}. O edital começa a ser escrito depois do sim dela.", "Há dinheiro"),
    "juridico": ("Jurídico", "O edital e a minuta do contrato esperam o parecer dele.", "Parecer favorável"),
    "autoridade": ("Autoridade", "O parecer do jurídico já saiu. Depois da autorização, faltam só os números do edital.", "Autorizada")}
EM_NOME_DE = {"orcamento": "da CCOAF", "juridico": "do jurídico", "autoridade": "da autoridade"}
# o que cada resposta de fora quer dizer, no histórico
RESPOSTAS_DE_FORA = {"ha_dinheiro": "a CCOAF disse que há dinheiro", "nao_ha_dinheiro": "a CCOAF disse que não há dinheiro", "favoravel": "o parecer do jurídico é favorável",
                     "com_correcoes": "o jurídico pediu correções", "contrario": "o parecer do jurídico é contrário", "autorizada": "a autoridade autorizou a disputa",
                     "nao_autorizada": "a autoridade não autorizou a disputa"}
# a página de onde a pessoa veio: (como se fala no botão Voltar, o endereço)
VOLTAS = {"compras": ("Voltar para Compras", LISTA), "compra": ("Voltar para a compra", COMPRA), "modelo": ("Voltar para o modelo", MODELO), "precos": ("Voltar para os preços", PRECOS),
          "aprovacoes": ("Voltar para as liberações", LIBERACOES), "publicar": ("Voltar para o Pronto para publicar", PUBLICAR),
          **{tipo: (f"Voltar para {nome}", DOCUMENTO) for tipo, (_, nome) in etapas.NOMES_DOS_DOCUMENTOS.items()}}


# ---------------------------------------------------------------------------------------------------------
# As peças de toda página da compra.

def _se(valor: Any, antes: str, depois: str) -> str:
    """O pedaço só aparece quando há o que mostrar."""
    return f"{antes}{valor}{depois}" if valor else ""


def agora() -> datetime:
    return datetime.now(FUSO)


def dia_falado(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    quantos = (agora().date() - d).days
    return "hoje" if quantos == 0 else "ontem" if quantos == 1 else visual.data_br(d)


def quando(iso: str) -> str:
    """hoje, às 10:12."""
    return f"{dia_falado(iso)}, às {iso[11:16]}"


def tempo_falado(segundos: int) -> str:
    """O tempo que passou no relógio: 1 minuto e 52 segundos."""
    minutos, resto = divmod(max(0, int(segundos)), 60)
    ditos = [f"{n} {nome}{'s' if n != 1 else ''}" for n, nome in ((minutos, "minuto"), (resto, "segundo")) if n]
    return " e ".join(ditos) or "menos de 1 segundo"


def endereco(base: str, rota: str, compra_id: int, **mais: Any) -> str:
    return _e(f"{base}{rota}?{urlencode({'processo': compra_id, **{k: v for k, v in mais.items() if v not in (None, '', 0)}})}")


def etiqueta(classe: str, ic: str, texto: str) -> str:
    return f'<span class="etiqueta-doc {classe}">{icone(ic)}<span>{_e(texto)}</span></span>'


def etiqueta_do_estado(estado: str) -> str:
    return etiqueta(*ESTADOS[estado])


def recado(classe: str, titulo: str, texto: str = "", acoes: str = "") -> str:
    """A faixa de aviso do sistema. `texto` e `acoes` já vêm em HTML."""
    ic = {"success": "check", "warning": "alert", "danger": "x"}.get(classe, "info")
    return (f'<div class="br-message {classe}" role="{"alert" if classe == "danger" else "status"}"><div class="icon">{icone(ic)}</div><div class="content">'
            f'<span class="message-title">{_e(titulo)}</span>{_se(texto, SPAN_DO_TEXTO, "</span>")}{_se(acoes, LINHA_DE_ACOES, "</div>")}</div></div>')


def botao(texto: str, destino: str | None, forte: bool = False, porque: str = "") -> str:
    """O caminho para outra página. Sem destino, o botão fica apagado, com o motivo."""
    classe = f'br-button {"primary" if forte else "secondary"}'
    if destino is None:
        return f'<button class="{classe}" type="button" disabled title="{_e(porque)}">{_e(texto)}</button>'
    return f'<a class="{classe}" href="{destino}">{_e(texto)}</a>'


def escondidos(cascata: dict, compra: dict, de: str, **campos: Any) -> str:
    todos = {"token": cascata["token"], "processo": compra["processo"]["id"], "de": de, **campos}
    return "".join(f'<input type="hidden" name="{k}" value="{_e(v)}">' for k, v in todos.items() if v not in (None, ""))


def pagina_do_documento(base: str, compra: dict, tipo: str, de: str = "") -> str:
    return endereco(base, DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de)


def pagina_da_etapa(base: str, compra: dict, etapa: str, de: str) -> str:
    numero = compra["processo"]["id"]
    if etapa == "modelo":
        return endereco(base, MODELO, numero, de=de)
    if etapa == "pesquisa-de-precos":
        return endereco(base, PRECOS, numero, de=de)
    if etapa in ("aprovacoes", "pronto"):
        return endereco(base, LIBERACOES if etapa == "aprovacoes" else PUBLICAR, numero, de=de)
    return pagina_do_documento(base, compra, "pedido" if etapa == "pedido" else etapas.DOCUMENTOS[etapa][0], de)


def voltar(base: str, compra: dict, de: str) -> tuple[str, str]:
    """(o que o botão diz, para onde ele leva): a página de onde a pessoa veio, ou a da compra."""
    texto, rota = VOLTAS.get(de, VOLTAS["compra"])
    if rota == LISTA:
        return texto, _e(base + rota)
    return texto, endereco(base, rota, compra["processo"]["id"], tipo=de if rota == DOCUMENTO else None)


def botao_de_voltar(base: str, compra: dict, de: str) -> str:
    texto, destino = voltar(base, compra, de)
    return f'<a class="br-button" href="{destino}" data-de-volta>{icone("back")}<span>{_e(texto)}</span></a>'


def nome_da_vez(compra: dict, situacao: dict) -> str:
    """Com quem a compra está: a secretaria, o setor de compras ou o nome de quem foi nomeado para aprovar aquele documento."""
    if situacao["vez"] == etapas.APROVADOR:
        nomes = [a["nome"] for a in etapas.quem_aprova(compra, situacao["etapa"])]
        return " ou ".join([", ".join(nomes[:-1]), nomes[-1]]) if len(nomes) > 1 else nomes[0]
    return "o setor de compras" if situacao["vez"] == etapas.COMPRAS else "a secretaria"


def com_quem(compra: dict, quem: dict, situacao: dict) -> str:
    if situacao["momento"] == "pronto":
        return ""
    return "Está com você" if etapas.e_a_vez_de(quem, compra, situacao) else f"Está com {nome_da_vez(compra, situacao)}"


def nome_curto(titulo: str, cabem: int = 58) -> str:
    """O nome da compra na faixa que acompanha a página, até a última palavra que cabe. O inteiro está na página da compra e na dica do link."""
    return titulo if len(titulo) <= cabem else titulo[:cabem].rsplit(" ", 1)[0].rstrip(",.") + "…"


def faixa_das_etapas(compra: dict, pessoa: dict, base: str, aqui: str) -> str:
    """As 9 etapas no alto de toda página da compra, com a frase de quem está com a vez. A etapa que já passou, e a de agora, abrem a página delas."""
    s = etapas.situar(compra)
    itens = []
    for n, (slug, nome) in enumerate(etapas.ETAPAS, 1):
        feita = n < s["numero"] or s["momento"] == "pronto"
        dentro = f'<i>{icone("check") if feita else n}</i><span>{_e(nome)}</span>'
        classe, atual = "feita" if feita else "agora" if n == s["numero"] else "depois", ' aria-current="step"' if n == s["numero"] else ""
        itens.append(f'<li class="{classe}"{atual}>' + (f'<a href="{pagina_da_etapa(base, compra, slug, aqui)}">{dentro}</a>' if n <= s["numero"] else f"<span>{dentro}</span>") + "</li>")
    quem = com_quem(compra, pessoa, s)
    falta = o_que_falta(compra, s)
    return (f'<nav class="etapas" aria-label="Etapas da compra"><ol>{"".join(itens)}</ol></nav>'
            f'<div class="fita"><a class="nome" title="{_e(compra["processo"]["titulo"])}" href="{endereco(base, COMPRA, compra["processo"]["id"])}">{_e(nome_curto(compra["processo"]["titulo"]))}</a>'
            f'<span class="em-que"><b>Etapa {s["numero"]} de 9:</b> {_e(s["nome"])}</span><span class="com-quem">{_e(f"{quem}. " if quem else "")}{_e(falta)}</span></div>')


def moldura(titulo: str, corpo: str, *, base: str, cascata: dict, compra: dict, aqui: str) -> str:
    """Toda página da compra: o menu, a trilha, as 9 etapas e o corpo. `aqui` é o nome desta página, que vai no `de` dos caminhos das etapas."""
    numero = compra["processo"]["id"]
    trilha: list[tuple[str, str | None]] = [("Compras", f"{base}{LISTA}")]
    trilha += [(compra["processo"]["referencia"], None)] if aqui == "compra" else [(compra["processo"]["referencia"], f"{base}{COMPRA}?processo={numero}"), (titulo, None)]
    return visual.pagina_com_casca(titulo, f'<div class="da-compra">{faixa_das_etapas(compra, cascata["usuario"], base, aqui)}{corpo}</div>', base=base, cascata=cascata, ativo="compras", migalhas=trilha)


def quem_fez(compra: dict, usuario_id: int | None, pela_secretaria: bool = False) -> str:
    """O nome de quem apertou o botão. Quando foi o setor de compras fazendo a parte da secretaria, os dois nomes aparecem."""
    pessoa = compra["pessoas"].get(str(usuario_id))
    if pessoa is None:
        return ""
    if pela_secretaria and pessoa["papel"] == "central":
        return f'{pessoa["nome"]}, do setor de compras, em nome da secretaria ({compra["processo"]["secretaria"]})'
    return pessoa["nome"]


def quem_registrou(compra: dict, a: dict) -> str:
    """Quem apertou o botão e em nome de quem: Carla, do setor de compras, em nome da CCOAF. Vale para todo passo do histórico."""
    pessoa, secretaria = compra["pessoas"].get(str(a["usuario_id"])), compra["processo"]["secretaria"]
    if pessoa is None:
        return ""
    if a["por"] in EM_NOME_DE:
        return f'{pessoa["nome"]}, do setor de compras, em nome {EM_NOME_DE[a["por"]]}'
    if a["por"] == etapas.APROVADOR:
        return f'{pessoa["nome"]}, que aprova este documento em nome da secretaria ({secretaria})'
    if a["por"] == etapas.COMPRAS:
        return f'{pessoa["nome"]}, do setor de compras'
    return quem_fez(compra, a["usuario_id"], True) if pessoa["papel"] == "central" else f'{pessoa["nome"]}, da secretaria ({secretaria})'


def acontecimentos(compra: dict) -> list[dict[str, str]]:
    """O histórico inteiro, do mais novo para o mais velho: {em, oque, quem, motivo}."""
    p = compra["processo"]
    saida = [{"em": p["criado_em"], "oque": "Pedido aberto", "quem": quem_fez(compra, p["aberto_por"], True)}]
    if m := compra["modelo"]:
        saida.append({"em": m["escolhida_em"], "oque": f'Modelo escolhido: {m["objeto"]}' if m["origem"] != "sem_modelo" else "A compra segue sem modelo", "quem": quem_fez(compra, m["usuario_id"], True)})
    for tipo, d in compra["documentos"].items():
        nome = etapas.NOMES_DOS_DOCUMENTOS[tipo][0]
        pela_secretaria = etapas.quem_escreve(tipo) == etapas.SECRETARIA
        versao = f' (versão {d["versao"]})' if d["versao"] > 1 else ""
        if tipo == "requisicao" and d["terminou_em"]:            # montada por regra, na hora em que o termo de referência foi aprovado
            saida.append({"em": d["terminou_em"], "oque": f"{nome}: montada pelo sistema com os dados da compra{versao}", "quem": "Sistema"})
            continue
        saida.append({"em": d["comecou_em"], "oque": f"{nome}: o sistema começou a escrever{versao}", "quem": quem_fez(compra, d["usuario_id"], pela_secretaria)})
        if d["terminou_em"]:
            levou = (datetime.fromisoformat(d["terminou_em"]) - datetime.fromisoformat(d["comecou_em"])).total_seconds()
            saida.append({"em": d["terminou_em"], "oque": f"{nome}: escrito em {tempo_falado(int(levou))}{versao}", "quem": "Sistema"})
    for a in compra["andamentos"]:
        nome = etapas.O_QUE_SE_ESCREVE.get(a["etapa"], "a pesquisa de preços" if a["etapa"] == "pesquisa-de-precos" else "o edital e a minuta")
        if a["por"] in AS_APROVACOES:
            dita = RESPOSTAS_DE_FORA.get(a.get("resposta") or "", f'{AS_APROVACOES[a["por"]][0]}: {"devolveu" if a["acao"] == "devolveu" else AS_APROVACOES[a["por"]][2].lower()}')
            oque = f"Registrou que {dita}" if a.get("resposta") else dita
            oque += (f', número {a["numero"]}' if a.get("numero") else "") + (f', de {visual.data_br(date.fromisoformat(a["dia"]))}' if a.get("dia") else "")
        elif a["etapa"] == etapas.PARA_O_BANCO["pronto"]:
            oque = "Gravou os números do edital. Pronto para publicar"
        else:
            destino = "para o parecer" if a["etapa"] == "edital" else "para aprovação" if a["etapa"] in ("estudo-tecnico", "termo-de-referencia") else "ao setor de compras"
            oque = {"enviou": f"Enviou {nome} {destino}", "aprovou": f"Aprovou {nome}", "devolveu": f"Devolveu {nome}"}[a["acao"]]
        saida.append({"em": a["feito_em"], "oque": oque, "quem": quem_registrou(compra, a), "motivo": a["motivo"] or ""})
    rotulos = {"responsavel": "Responsável", "prazo": "Prazo", "processo_no_sei": "Número do processo no SEI", "numero_do_edital": "Número do edital", "numero_do_processo": "Número do processo",
               "numero_do_pregao": "Número do pregão", "pregoeiro": "Pregoeiro", "dia_da_disputa": "Dia da disputa"}
    for c in compra["campos_gravados"]:
        valor = visual.data_br(date.fromisoformat(c["valor"])) if c["campo"] in ("prazo", "dia_da_disputa") and c["valor"] else c["valor"] or "apagado"
        onde = f' da etapa {etapas.NOMES[c["etapa"]]}' if c["campo"] in ("responsavel", "prazo") else ""
        saida.append({"em": c["gravado_em"], "oque": f'{rotulos.get(c["campo"], c["campo"])}{onde}: {valor}', "quem": quem_fez(compra, c["usuario_id"])})
    # na mesma hora, o que veio depois no caminho fica em cima
    return [x for _, x in sorted(enumerate(saida), key=lambda par: (par[1]["em"], par[0]), reverse=True)]


def formulario_de_devolver(base: str, cascata: dict, compra: dict, *, rota: str, de: str, por: str, aberto: bool, para_quem: str, **campos: Any) -> str:
    """Fica fechado até a pessoa apertar Devolver com o motivo (compra.js). Sem JavaScript, o botão abre a página com ele aberto."""
    return (f'<form class="devolver" id="devolver" method="post" action="{_e(base)}{rota}"{"" if aberto else " hidden"}>{escondidos(cascata, compra, de, acao="devolveu", por=por, etapa=etapas.situar(compra)["etapa"], **campos)}'
            '<div class="br-textarea"><label for="motivo">Por que você está devolvendo?</label><textarea id="motivo" name="motivo" rows="3" maxlength="2000" required '
            f'data-falta="Escreva o que precisa mudar." placeholder="Escreva o que precisa mudar"></textarea></div><div class="acoes-linha"><button class="br-button primary" type="submit">Devolver {_e(para_quem)}</button>'
            '<button class="br-button secondary" type="button" data-fecha="devolver">Cancelar</button></div></form>')


def botoes_de_responder(base: str, cascata: dict, compra: dict, *, rota: str, de: str, por: str, sim: str, abre_devolver: str, na_barra: bool = False, **campos: Any) -> str:
    """Aprovar e Devolver. `na_barra` são os mesmos dois, na barra que acompanha a leitura: o de devolver leva ao formulário, no fim do documento."""
    etapa = etapas.situar(compra)["etapa"]
    pequeno = " small" if na_barra else ""
    return (f'<form method="post" action="{_e(base)}{rota}">{escondidos(cascata, compra, de, acao="aprovou", por=por, etapa=etapa, **campos)}'
            f'<button class="br-button primary{pequeno}" type="submit">{icone("check")}<span>{_e(sim)}</span></button></form>'
            f'<a class="br-button secondary{pequeno}" href="{abre_devolver}" data-abre="devolver">Devolver com o motivo</a>')


# ---------------------------------------------------------------------------------------------------------
# A lista das compras.

def _linha_da_compra(c: dict, base: str, central: bool) -> str:
    s = c["situacao"]
    mini = "".join(f'<i class="{"feita" if n < s["numero"] or s["momento"] == "pronto" else "agora" if n == s["numero"] else ""}"></i>' for n in range(1, 10))
    outro = " ou ".join(c["aprovadores"]) or ("a secretaria" if s["vez"] == etapas.SECRETARIA else "o setor de compras")
    esta = {"minhas": "Está com você", "outras": f"Está com {_e(outro)}", "prontas": "Pronta"}[c["grupo"]]
    minha = c["grupo"] == "minhas"
    return (f'<li class="linha-compra{" minha" if minha else ""}"><div class="nome"><strong>{_e(c["titulo"])}</strong><span>{_e(c["referencia"])}{" · " + _e(c["secretaria"]) if central else ""}</span></div>'
            f'<div class="onde"><span class="mini-etapas" aria-hidden="true">{mini}</span><span>Etapa {s["numero"]} de 9: <b>{_e(s["nome"])}</b></span></div>'
            f'<p class="falta">{esta} desde {quando(c["desde"])}. {_e(s["falta"])}</p>'
            f'<a class="br-button {"primary" if minha else "secondary"} small" href="{endereco(base, COMPRA, c["id"], de="compras")}">Abrir a compra</a></li>')


FILTROS = ("busca", "situacao", "etapa", "secretaria", "tipo", "ordem")       # os de compra_em_andamento.FILTROS_DA_LISTA, com o mesmo nome no endereço
FILTRA_A_PARTIR_DE = 6                     # com menos compras do que isso, todas estão à vista, e os filtros só empurrariam a lista para baixo
ORDENS = [("", "Mudou por último"), ("antigas", "Parada há mais tempo"), ("nome", "Nome, de A a Z"), ("etapa", "Etapa mais adiantada")]


def _filtros(base: str, cascata: dict, lista: dict, p: dict[str, str], nomes: dict[str, str]) -> str:
    quantos = lista["opcoes"]
    escolhas = [("situacao", "Situação", [("", "Todas"), *nomes.items()]), ("etapa", "Etapa", [("", "Todas"), *((e, n) for e, n in etapas.ETAPAS if e in quantos["etapa"])]),
                ("tipo", "Tipo", [("", "Todos"), ("material", "Material"), ("servico", "Serviço")])]
    if cascata["usuario"]["papel"] == "central":
        escolhas.append(("secretaria", "Secretaria", [("", "Todas"), *((s["slug"], s["nome"]) for s in cascata["secretarias"] if s["slug"] in quantos["secretaria"])]))
    return visual.barra_de_filtros(f"{base}{LISTA}", "Filtrar as compras", "Procurar pelo nome ou pelo número", p.get("busca", ""), "".join(
        visual.escolha_do_filtro(f"f-{campo}", campo, rotulo, opcoes, p.get(campo, ""), quantos[campo]) for campo, rotulo, opcoes in escolhas
        if len(quantos[campo]) > 1 or p.get(campo))                                      # com uma opção só, não há o que escolher
        + visual.escolha_do_filtro("f-ordem", "ordem", "Ordem", ORDENS, p.get("ordem", "")))


def pagina_das_compras(*, base: str, cascata: dict, lista: dict, p: dict[str, str] | None = None) -> str:
    """As compras que a pessoa vê, uma página por vez. As que esperam por ela vêm primeiro. `p` é o que ela escolheu nos filtros."""
    central, p = cascata["usuario"]["papel"] == "central", p or {}
    nomes = {"minhas": "Esperam você", "outras": "Estão com outras pessoas", "prontas": "Prontas para publicar"}
    ligados = any(v for k, v in p.items() if k != "ordem")
    filtros = _filtros(base, cascata, lista, p, nomes) if lista["todas"] >= FILTRA_A_PARTIR_DE or (ligados and lista["todas"]) else ""
    blocos = ""
    for grupo, nome in nomes.items():
        linhas = [c for c in lista["compras"] if c["grupo"] == grupo]
        if linhas:
            blocos += (f'<section class="grupo-compras" aria-labelledby="g-{grupo}"><h2 id="g-{grupo}">{nome} ({visual.numero_br(lista["quantas"][grupo])})</h2>'
                       f'<ul>{"".join(_linha_da_compra(c, base, central) for c in linhas)}</ul></section>')
    nova = f'<a class="br-button primary" href="{_e(base)}/pedido">Nova compra</a>'
    if not blocos and lista["todas"]:
        uma = lista["todas"] == 1
        blocos = visual.estado_vazio("Nenhuma compra com estes filtros.", f"Tire um filtro, ou limpe todos para ver {'a compra' if uma else 'as ' + visual.numero_br(lista['todas']) + ' compras'} de novo.",
                                     f'<a class="br-button primary" href="{_e(base)}{LISTA}">Limpar filtros</a>')
    elif not blocos:
        blocos = visual.estado_vazio("Nenhuma compra em andamento.", "Toda compra começa no botão Nova compra.", nova)
    paginas = visual.rodape_da_lista(lista["total"], lista["pagina"], lista["por"],
                                     lambda n: f"{base}{LISTA}?" + urlencode({**{k: v for k, v in p.items() if v}, "pagina": n}), "Páginas de compras")
    corpo = (f'<div class="titulo-pagina"><h1>Compras</h1>{nova}</div><p class="sub">Todas as compras em andamento. Abra uma para ver o próximo passo dela.</p>{filtros}{blocos}{paginas}')
    return visual.pagina_com_casca("Compras", corpo, base=base, cascata=cascata, ativo="compras")


# ---------------------------------------------------------------------------------------------------------
# A página da compra.

def _caixa(titulo: str, texto: str, acao: str = "", falta: str = "") -> str:
    """Um botão principal só, com o nome do que ele faz. `falta` é o que ainda segura a compra, com o link para o lugar certo, ao lado do botão."""
    return (f'<section class="proximo" id="responder" aria-labelledby="h-prox"><div><h2 id="h-prox">{_e(titulo)}</h2><p>{_e(texto)}</p>{falta}</div>'
            f'<div class="acoes-linha">{acao}</div></section>')


def enviar(base: str, cascata: dict, compra: dict, *, rota: str, etapa: str, dito: str, de: str = "", preso: bool = False, classe: str = "", **campos: Any) -> str:
    """O botão que manda a etapa para quem responde por ela, igual na página da compra, na do documento e na dos preços."""
    por = etapas.COMPRAS if etapa == "edital" else etapas.SECRETARIA
    return (f'<form method="post" action="{_e(base)}{rota}">{escondidos(cascata, compra, de, acao="enviou", por=por, etapa=etapa, **campos)}'
            f'<button class="br-button primary{classe}" type="submit"{" disabled" if preso else ""}>{_e(dito)}</button></form>')


def nome_do_envio(compra: dict, etapa: str) -> str:
    return "Mandar para o parecer" if etapa == "edital" else "Enviar para aprovação" if etapas.quem_aprova(compra, etapa) else "Enviar ao setor de compras"


def o_que_falta(compra: dict, s: dict) -> str:
    """A frase da etapa de agora, na faixa do alto e na lista das etapas: o que o sistema já faz sozinho não aparece como falta da pessoa."""
    fazer = segue_sozinho.o_que_fazer(compra)
    return "O sistema está escolhendo o modelo." if fazer == "modelo" else f"O sistema está começando {etapas.O_QUE_SE_ESCREVE[s['etapa']]}." if fazer else s["falta"]


def _andando(base: str, cascata: dict, compra: dict, s: dict, precos_a_fazer: int | None = None) -> str:
    """O que o sistema está fazendo agora, sozinho. A pessoa sai e volta quando quiser. O compra.js pergunta de 3 em 3 segundos o que mudou (pedaco=agora), e com `data-segue` ele manda começar o que ainda não começou."""
    numero, fazer = compra["processo"]["id"], segue_sozinho.o_que_fazer(compra)
    etapa = "estudo-tecnico" if s["etapa"] == "modelo" else s["etapa"]
    linhas = []
    for tipo in etapas.DOCUMENTOS[etapa]:
        d = compra["documentos"].get(tipo) or {"partes": 0, "prontas": 0, "estado": "nao"}
        conta = f'{d["prontas"]} de {d["partes"]} partes prontas' if d["partes"] else "escolhendo a compra que serve de modelo" if fazer == "modelo" else "separando as partes"
        linhas.append((etapas.NOMES_DOS_DOCUMENTOS[tipo][0], "pronto" if d["estado"] == "pronto" else conta))
    if etapa == "estudo-tecnico":
        linhas.append(("Preços", "pesquisando" if precos_a_fazer is None else "todos os itens pesquisados" if precos_a_fazer == 0 else f'falta pesquisar {precos_a_fazer} {"item" if precos_a_fazer == 1 else "itens"}'))
    abertas = etapas.falta_responder(compra) if etapas.SECRETARIA in etapas.faz_a_parte_de(cascata["usuario"], compra) else []
    pedir = (f'<p class="o-que-falta">Enquanto isso, falta confirmar {_e(_em_lista(abertas))}. <a href="{endereco(base, "/completar", numero)}#preco">Confirmar</a></p>') if abertas else ""
    feito = "".join(f"<li><strong>{_e(nome)}</strong>: {_e(texto)}.</li>" for nome, texto in linhas)
    acoes = botao("Ver o texto que já saiu", pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], "compra")) if not fazer else ""
    if not fazer and compra["modelo"] and etapa != "requisicao" and etapas.pode_escolher_o_modelo(cascata["usuario"], compra, etapas.DOCUMENTOS[etapa][0]):
        acoes += botao("Trocar o modelo", endereco(base, MODELO, numero, tipo=etapas.DOCUMENTOS[etapa][0], de="compra", trocar=1))
    # sem JavaScript, ou se a chamada não sair, a pessoa aperta uma vez, e o botão diz o que faz
    segue = (f'<form method="post" action="{_e(base)}{COMPRA}" data-segue>{escondidos(cascata, compra, "", acao="seguir")}<button class="br-button primary" type="submit">Escrever {_e(etapas.O_QUE_SE_ESCREVE[etapa])}</button></form>'
             if fazer else "")
    return (f'<section class="proximo andando" id="responder" aria-labelledby="h-prox" data-acompanha="{endereco(base, COMPRA, numero, pedaco="agora")}" data-momento="{_e(etapa)} {"comecando" if fazer else "escrevendo"}">'
            f'<div><h2 id="h-prox">O sistema está escrevendo {_e(etapas.O_QUE_SE_ESCREVE[etapa])}.</h2><ul class="o-que-anda" role="status">{feito}</ul>'
            f'<p>Você pode sair e voltar. O trabalho continua com a página fechada.</p>{pedir}</div><div class="acoes-linha">{segue}{acoes}</div></section>')


O_QUE_E = {"estudo-tecnico": "É o documento que explica por que comprar. O sistema escreve a partir do pedido e do modelo escolhido.",
           "termo-de-referencia": "É o documento que descreve a compra, já com o valor da pesquisa de preços.",
           "requisicao": "É o pedido formal, com os itens, o valor e de onde sai o dinheiro.",
           "edital": "São as regras da disputa e o rascunho do contrato. O sistema escreve os dois juntos, a partir do termo de referência."}


def _proximo_passo(base: str, cascata: dict, compra: dict, s: dict, minha: bool) -> str:
    """A caixa que diz o que fazer agora. Quem não está com a vez lê com quem a compra está e o que vai acontecer."""
    etapa, momento, numero = s["etapa"], s["momento"], compra["processo"]["id"]
    setor = nome_da_vez(compra, s)
    faltam = etapas.falta_confirmar(compra)
    if etapa == "modelo" and segue_sozinho.o_que_fazer(compra):
        return _andando(base, cascata, compra, s)
    if faltam and etapas.SECRETARIA in etapas.faz_a_parte_de(cascata["usuario"], compra) and s["vez"] == etapas.SECRETARIA:
        return _caixa("Falta confirmar o pedido.", "O sistema já preencheu com a melhor sugestão. Quando você confirmar, ele escreve o estudo técnico e pesquisa os preços sozinho.",
                      botao("Completar o pedido", endereco(base, "/completar", numero), True), f'<p class="o-que-falta">Falta confirmar {_e(_em_lista(faltam))}.</p>')
    if momento == "escrevendo" or segue_sozinho.o_que_fazer(compra):
        return _andando(base, cascata, compra, s)
    if momento == "pronto":
        return _caixa("O edital está pronto para publicar.", "O parecer e a autorização já saíram, e os números estão no edital. O setor de compras o põe na plataforma da disputa e no SEI.",
                      botao("Abrir o Pronto para publicar", endereco(base, PUBLICAR, numero, de="compra"), True))
    if not minha:
        frases = {"escolher": "Ela ainda vai confirmar o pedido. Depois disso, o sistema escreve o estudo técnico sozinho.", "escrever": f'O próximo passo dela é mandar escrever {etapas.O_QUE_SE_ESCREVE.get(etapa, "")}.',
                  "aprovar": "Quando a aprovação ou a devolução for feita, ela aparece aqui.", "corrigir": f'{s["falta"]} Motivo: {s["motivo"]}',
                  "orcamento": f"Agora a CCOAF diz se há dinheiro. {AS_APROVACOES['orcamento'][1]}", "juridico": "Agora o jurídico lê o edital e dá o parecer. A resposta aparece aqui.",
                  "autoridade": "O parecer já saiu. Agora a autoridade decide se a disputa pode abrir.", "numeros": "As três liberações saíram. Ele preenche os números do edital."}
        ver = etapas.DOCUMENTOS.get(etapa)
        abre = botao("Ver o documento", pagina_do_documento(base, compra, ver[0], "compra")) if ver and ver[0] in compra["documentos"] else ""
        return _caixa(f"A compra está com {setor}.", frases.get(momento, s["falta"]), abre)
    if momento == "escolher":
        return _caixa("O próximo passo é escolher o modelo.", "O sistema escreve os documentos seguindo uma compra parecida, com os dados do seu pedido. Você também pode escrever sem modelo.",
                      f'<a class="br-button primary" href="{endereco(base, MODELO, numero, de="compra")}" data-parecidas>Escolher o modelo</a>')
    if etapa == "pesquisa-de-precos":
        return _dos_precos(base, cascata, compra, s)
    if momento in AS_APROVACOES:
        return _caixa(s["falta"], AS_APROVACOES[momento][1], botao(s["botao"], endereco(base, LIBERACOES, numero, de="compra"), True))
    if momento == "numeros":
        return _caixa("As três liberações saíram. Faltam só os números.", "O número do edital, o do processo, o do pregão e o do SEI. Com eles, o edital fica pronto para publicar.",
                      botao(s["botao"], endereco(base, PUBLICAR, numero, de="compra"), True))
    destino = pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], "compra")
    if momento == "escrever":
        return _caixa(f'O próximo passo é {etapas.O_QUE_SE_ESCREVE[etapa]}.', O_QUE_E[etapa], botao(s["botao"], destino, True))
    if momento == "corrigir":
        fora = etapas.devolvida_por_quem_libera(compra)
        dita = RESPOSTAS_DE_FORA.get((fora or {}).get("resposta") or "", "")
        return _caixa(f"{dita[0].upper()}{dita[1:]}. {s['falta']}" if dita else s["falta"], f'Motivo: {s["motivo"]}', botao(f"Corrigir {etapas.O_QUE_SE_ESCREVE[etapa]}", destino, True))
    if abertas := etapas.falta_responder(compra):
        return _caixa(f"{etapas.O_QUE_SE_ESCREVE[etapa][0].upper()}{etapas.O_QUE_SE_ESCREVE[etapa][1:]} está pronto.", "O sistema estimou alguns dados que mexem no preço. Se a estimativa estiver certa, é só confirmar, e o envio aparece aqui.",
                      botao("Confirmar os dados", endereco(base, "/completar", numero) + "#preco", True), f'<p class="o-que-falta">Falta confirmar {_e(_em_lista(abertas))}.</p>')
    # o envio sai daqui mesmo: abrir o documento só para achar o botão não decidia nada
    faltas, oque = sum(etapas.dados_que_faltam(compra, t) for t in etapas.DOCUMENTOS[etapa]), etapas.O_QUE_SE_ESCREVE[etapa]
    com_falta = next((t for t in etapas.DOCUMENTOS[etapa] if etapas.dados_que_faltam(compra, t)), None)
    preso = etapa == "edital" and (faltas > 0 or any((compra["documentos"].get(t) or {}).get("o_termo_diz") for t in etapas.DOCUMENTOS[etapa]))
    ver = pagina_do_documento(base, compra, com_falta, "compra") if com_falta else destino
    falta = (f'<p class="o-que-falta">{"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"} que só a prefeitura sabe. <a href="{ver}">{"Ver qual é" if faltas == 1 else "Ver quais são"}</a></p>') if faltas else ""
    quem = f' Quem aprova é {nome_da_vez(compra, {**s, "vez": etapas.APROVADOR})}.' if etapas.quem_aprova(compra, etapa) else ""
    if preso:
        return _caixa(f"{oque[0].upper()}{oque[1:]} {'estão escritos' if etapa == 'edital' else 'está pronto'}.", "O edital só segue para o parecer com estes dados preenchidos. Os números da capa ficam para o fim.",
                      botao("Preencher o que falta", ver, True), falta)
    return _caixa(s["falta"].split(". ")[0] + ".", ("Dá para enviar assim, e quem recebe vê o que falta." if faltas else "Você pode corrigir qualquer parte antes de enviar.") + quem,
                  enviar(base, cascata, compra, rota=COMPRA, etapa=etapa, dito=nome_do_envio(compra, etapa)) + botao(f"Ler {oque}", destino), falta)


def _em_lista(nomes: list[str], cabem: int = 3) -> str:
    ditos = [*nomes[:cabem], *([f"mais {len(nomes) - cabem}"] if len(nomes) > cabem else [])]
    return ditos[0] if len(ditos) == 1 else f'{", ".join(ditos[:-1])} e {ditos[-1]}'


def _dos_precos(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A etapa dos preços para a secretaria: o sistema pesquisa sozinho, e a pessoa só envia. O item que o portal não resolveu aparece pelo nome, com o caminho para completar."""
    destino, precos = endereco(base, PRECOS, compra["processo"]["id"], de="compra"), compra["precos"] or {"itens": [], "total": None}
    if s["momento"] == "corrigir":
        return _caixa("A pesquisa de preços voltou para corrigir.", f'Motivo: {s["motivo"]}', botao("Corrigir os preços", destino, True))
    nomes = {i["id"]: i["texto"] for i in compra.get("itens") or []}
    faltam = [i for i in precos["itens"] if i["falta"]]
    if not precos["itens"] or any(i["falta"] == "sem_pesquisa" for i in faltam):
        return _caixa("O sistema está pesquisando os preços.", "Você pode sair e voltar. A página dos preços mostra o que já chegou.", botao("Ver os preços", destino, True))
    if faltam:
        quais = _em_lista([nomes.get(i["item_id"], "um item")[:60] for i in faltam])
        return _caixa(f'{"Falta o preço de 1 item" if len(faltam) == 1 else f"Falta o preço de {len(faltam)} itens"}.', "Anote o preço de uma empresa, ou aceite a justificativa que o sistema escreveu.",
                      botao("Completar os preços", destino, True), f'<p class="o-que-falta">{_e(quais[0].upper() + quais[1:])}.</p>')
    return _caixa("Os preços estão prontos.", f'O valor da compra é {visual.reais(visual.Decimal(str(precos["total"])))}. O setor de compras confere e fecha.',
                  enviar(base, cascata, compra, rota=COMPRA, etapa="pesquisa-de-precos", dito="Enviar ao setor de compras") + botao("Ver os preços", destino))


def _responder(base: str, cascata: dict, compra: dict, s: dict, devolvendo: bool) -> str:
    """Só para quem está com a vez de responder: o servidor nomeado para aprovar o documento, ou o setor de compras."""
    etapa, numero = s["etapa"], compra["processo"]["id"]
    abre_devolver = endereco(base, COMPRA, numero, devolver=1) + "#responder"
    enviado = next(a for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["acao"] == "enviou")
    precos = etapa == "pesquisa-de-precos"
    oque = "a pesquisa de preços" if precos else etapas.O_QUE_SE_ESCREVE[etapa]
    faltas = 0 if precos else sum(etapas.dados_que_faltam(compra, t) for t in etapas.DOCUMENTOS[etapa])
    falta = f' {"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"} que só a prefeitura sabe, e {"ele está marcado" if faltas == 1 else "eles estão marcados"} no texto.' if faltas else ""
    destino = endereco(base, PRECOS, numero, de="compra") if precos else pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], "compra")
    total = (compra["precos"] or {}).get("total") if precos else None
    if total is not None:
        falta = f" O valor da compra é {visual.reais(visual.Decimal(str(total)))}."
    responde = (botoes_de_responder(base, cascata, compra, rota=COMPRA, de="", por=s["vez"], sim="Fechar o valor" if precos else "Aprovar", abre_devolver=abre_devolver)
                + botao("Ver os preços" if precos else f"Ler {oque}", destino))
    return (f'<section class="aprovar" id="responder" aria-labelledby="h-resp"><h2 id="h-resp">{_e(oque[0].upper() + oque[1:])} espera a sua resposta</h2>'
            f'<p>Enviado por {_e(quem_fez(compra, enviado["usuario_id"], True))}, {quando(enviado["feito_em"])}.{falta}</p><div class="acoes-linha">{responde}</div>'
            + formulario_de_devolver(base, cascata, compra, rota=COMPRA, de="", por=s["vez"], aberto=devolvendo, para_quem="à secretaria") + "</section>")


def _quadro_das_etapas(base: str, cascata: dict, compra: dict, s: dict, preenchendo: str) -> str:
    """As 9 etapas, com a situação de cada uma, com quem está, o responsável e o prazo. A pessoa preenche os dois aqui mesmo."""
    numero, linhas, hoje = compra["processo"]["id"], "", agora().date().isoformat()
    por_etapa = {"pronto" if a["etapa"] == etapas.PARA_O_BANCO["pronto"] else a["etapa"]: a for a in compra["andamentos"] if a["acao"] in ("aprovou", "enviou")}
    # na etapa que já acabou, o campo que ninguém preencheu some
    dito_ou = lambda rotulo, valor, vazio, feita: "" if feita and not valor else f"<small>{rotulo}</small>{_e(valor) or f'<em>{vazio}</em>'}"
    nomes = sorted({p["nome"] for p in compra["pessoas"].values()} | {cascata["usuario"]["nome"]})
    for n, (slug, nome) in enumerate(etapas.ETAPAS, 1):
        campos, feita, da_vez = compra["campos"].get(slug, {}), n < s["numero"] or s["momento"] == "pronto", n == s["numero"] and s["momento"] != "pronto"
        if slug == "pedido":
            situacao = f'Feito {quando(compra["processo"]["criado_em"])}'
        elif slug == "modelo" and feita and compra["modelo"]:
            situacao = f'Feito {quando(compra["modelo"]["escolhida_em"])}'
        elif feita:
            situacao = f'Feito {quando(por_etapa[slug]["feito_em"])}' if slug in por_etapa else "Feito"
        else:
            situacao = o_que_falta(compra, s) if da_vez else "Ainda não começou"
        dono = "O setor de compras" if slug in ("edital", "aprovacoes", "pronto") else "A secretaria"
        if da_vez:
            dono = "Você" if etapas.e_a_vez_de(cascata["usuario"], compra, s) else nome_da_vez(compra, s)
            dono = dono[0].upper() + dono[1:]
        prazo = campos.get("prazo", "")
        atrasado = da_vez and prazo and prazo < hoje
        dito = f'{visual.data_br(date.fromisoformat(prazo))}{" (passou)" if atrasado else ""}' if prazo else ""
        aberto = preenchendo == slug
        tem = bool(campos.get("responsavel") or prazo)
        # a etapa que já acabou não tem mais o que preencher
        muda = (f'<a class="br-button secondary small" href="{endereco(base, COMPRA, numero, preencher=slug)}#etapa-{slug}" data-abre="campos-{slug}" aria-label="{"Mudar" if tem else "Preencher"} o responsável e o prazo de {_e(nome)}">'
                f'{"Mudar" if tem else "Preencher"}</a>') if not feita else ""
        formulario = (f'<form class="campos-da-etapa" id="campos-{slug}" method="post" action="{_e(base)}{COMPRA}"{"" if aberto else " hidden"}>{escondidos(cascata, compra, "", acao="anotar", etapa=slug)}'
                      f'<div class="br-input"><label for="resp-{slug}">Responsável</label><input id="resp-{slug}" name="responsavel" type="text" maxlength="120" list="nomes-da-compra" value="{_e(campos.get("responsavel", ""))}" autocomplete="off"></div>'
                      f'{visual._campo_data(f"prazo-{slug}", "prazo", "Prazo", prazo)}<div class="acoes-linha"><button class="br-button primary small" type="submit">Salvar</button>'
                      f'<button class="br-button secondary small" type="button" data-fecha="campos-{slug}">Cancelar</button></div></form>') if not feita else ""
        linhas += (f'<li id="etapa-{slug}" class="{"feita" if feita else "agora" if da_vez else "depois"}"><i>{icone("check") if feita else n}</i><strong>{_e(nome)}</strong><span class="sit">{_e(situacao)}</span>'
                   f'<span class="dono">{"" if feita else "<small>Com quem</small>" + _e(dono)}</span><span class="resp">{dito_ou("Responsável", campos.get("responsavel", ""), "Sem nome", feita)}</span>'
                   f'<span class="prazo{" passou" if atrasado else ""}">{dito_ou("Prazo", dito, "Sem prazo", feita)}</span><span class="muda">{muda}</span>{formulario}</li>')
    opcoes = "".join(f'<option value="{_e(x)}"></option>' for x in nomes)
    lista = f'<datalist id="nomes-da-compra">{opcoes}</datalist>'
    return f'<section class="bloco" aria-labelledby="h-etapas"><h2 id="h-etapas">Etapas, responsável e prazo</h2><ol class="lista-etapas">{linhas}</ol>{lista}</section>'


def _documentos(base: str, compra: dict, s: dict) -> str:
    de, numero, linhas = "compra", compra["processo"]["id"], ""

    def linha(nome: str, estado: str, detalhe: str, destino: str | None) -> str:
        abre = f'<a class="br-button secondary small" href="{destino}">Abrir</a>' if destino else '<button class="br-button secondary small" type="button" disabled>Abrir</button>'
        return f"<li><div><strong>{_e(nome)}</strong><p>{_e(detalhe)}</p></div><div class='acoes-linha'>{estado}{abre}</div></li>"

    linhas += linha("Documento do pedido", etiqueta("ok", "check", "Pronto"), f'Saiu do pedido, {quando(compra["processo"]["criado_em"])}.', pagina_do_documento(base, compra, "pedido", de))
    de_onde = {"estudo_tecnico": "Sai do pedido e do modelo escolhido.", "termo_de_referencia": "Sai do estudo técnico e da pesquisa de preços.", "requisicao": "Sai do termo de referência.",
               "edital": "Sai do termo de referência.", "minuta_do_contrato": "Sai do termo de referência, junto com o edital."}
    for tipo, etapa in etapas.ETAPA_DO_DOCUMENTO.items():
        d, estado = compra["documentos"].get(tipo), etapas.estado_do_documento(compra, tipo)
        if d is None:
            detalhe = de_onde[tipo]
        elif d["estado"] == "escrevendo":
            detalhe = f'{d["prontas"]} de {d["partes"]} partes prontas.' if d["partes"] else "O sistema está separando as partes."
        else:
            resposta = next((a for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["por"] in (etapas.SECRETARIA, etapas.COMPRAS, etapas.APROVADOR)), None)
            ditos = {"enviado": "Enviado", "aprovado": "Aprovado", "devolvido": "Devolvido"}
            detalhe = (f'{ditos[estado]} por {quem_fez(compra, resposta["usuario_id"], resposta["por"] == etapas.SECRETARIA)}, {quando(resposta["feito_em"])}.' if estado in ditos and resposta
                       else f'Escrito {quando(d["terminou_em"])}.')
            if d["corrigidas"]:
                detalhe += f' {d["corrigidas"]} {"parte corrigida" if d["corrigidas"] == 1 else "partes corrigidas"} à mão.'
        linhas += linha(etapas.NOMES_DOS_DOCUMENTOS[tipo][0], etiqueta_do_estado(estado), detalhe, pagina_do_documento(base, compra, tipo, de) if d else None)
        if tipo == "estudo_tecnico":            # na ordem das etapas
            aberta = s["numero"] >= etapas.ORDEM["pesquisa-de-precos"] + 1
            precos = compra["precos"] if aberta else None
            fechada = s["numero"] > etapas.ORDEM["pesquisa-de-precos"] + 1
            valor = f'Valor da compra: {visual.reais(visual.Decimal(str(precos["total"])))}.' if precos and precos.get("total") is not None else "O valor da compra sai daqui."
            linhas += linha("Pesquisa de preços", etiqueta("ok", "check", "Fechada") if fechada else etiqueta("info", "clock", "Aberta") if aberta else etiqueta_do_estado("nao"), valor,
                            endereco(base, PRECOS, numero, de=de) if aberta else None)
    return f'<section class="bloco" aria-labelledby="h-docs"><h2 id="h-docs">Documentos</h2><ul class="documentos-da-compra">{linhas}</ul></section>'


def _sei(base: str, cascata: dict, compra: dict, abre: bool) -> str:
    """O processo e a assinatura oficiais ficam no SEI, e aqui fica o número de lá (Decisão 279)."""
    numero = compra["campos"].get("pedido", {}).get("processo_no_sei", "")
    formulario = (f'<form class="campos-da-etapa" id="campos-sei" method="post" action="{_e(base)}{COMPRA}"{"" if abre or not numero else " hidden"}>{escondidos(cascata, compra, "", acao="anotar", etapa="pedido")}'
                  f'<div class="br-input"><label for="c-sei">Número do processo no SEI</label><input id="c-sei" name="processo_no_sei" type="text" maxlength="60" value="{_e(numero)}" autocomplete="off"></div>'
                  '<div class="acoes-linha"><button class="br-button secondary small" type="submit">Salvar</button></div></form>')
    dito = (f'<p><strong>{_e(numero)}</strong> <a class="br-button secondary small" href="{endereco(base, COMPRA, compra["processo"]["id"], preencher="sei")}#sei" data-abre="campos-sei">Mudar</a></p>' if numero else "")
    if etapas.situar(compra)["momento"] == "pronto":          # daqui em diante ele está entre os números do edital, e muda junto com eles
        formulario, dito = "", f'<p><strong>{_e(numero)}</strong></p><p class="quieto">Para mudar, use a página Pronto para publicar.</p>'
    return ('<section class="bloco" id="sei" aria-labelledby="h-sei"><h2 id="h-sei">Processo no SEI</h2><p class="quieto">O processo oficial e as assinaturas ficam no SEI, o sistema de processos da '
            f'prefeitura. Aqui os documentos são preparados.</p>{dito}{formulario}</section>')


def quantidade_falada(valor: Any) -> str:
    """1.000 e 3,5, como se escreve aqui."""
    inteiro, _, resto = f"{visual.Decimal(str(valor)).normalize():f}".partition(".")
    return visual.numero_br(int(inteiro)) + (f",{resto}" if resto else "")


def _o_que_foi_pedido(base: str, compra: dict, s: dict) -> str:
    # o valor só aparece quando a compra chega na pesquisa de preços
    precos = {i["item_id"]: i for i in (compra["precos"] or {}).get("itens", [])} if s["numero"] > etapas.ORDEM["pesquisa-de-precos"] else {}
    linhas = ""
    for i in compra["itens"]:
        catalogo = f'{"Material" if i["tipo"] == "material" else "Serviço"} {i["codigo"]}: {i["descricao"]}' if i["codigo"] else "Sem item no Catálogo Federal"
        total = precos.get(i["id"], {}).get("total")
        linhas += (f'<tr><td>{_e(i["texto"])}</td><td class="num">{quantidade_falada(i["quantidade"])}</td><td>{_e(i["unidade"] or "")}</td><td>{_e(catalogo)}</td>'
                   + (f'<td class="num">{visual.reais(visual.Decimal(str(total))) if total is not None else ""}</td>' if precos else "") + "</tr>")
    m = compra["modelo"]
    modelo = ('Ainda não foi escolhido.' if m is None else "Nenhum. O sistema escreve só com o pedido e a lei." if m["origem"] == "sem_modelo" else f'{m["objeto"]}, {m["orgao"]}.')
    return (f'<section class="area-tabela" aria-labelledby="h-itens"><div class="barra-tabela"><h2 id="h-itens">O que foi pedido ({len(compra["itens"])})</h2></div>'
            f'<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Itens do pedido"><table><thead><tr><th scope="col">Item</th><th scope="col" class="num">Quantidade</th>'
            f'<th scope="col">Unidade</th><th scope="col">Catálogo Federal</th>{COLUNA_DO_VALOR if precos else ""}</tr></thead><tbody>{linhas}</tbody></table></div></div>'
            f'<p class="modelo-da-compra"><strong>Modelo:</strong> {_e(modelo)}</p></section>')


CHAVE_DA_MEDIDA = r"[a-z0-9_]{1,80}"
GUARDAR = "Guardar as respostas"


def bloco_do_preco(preco: dict, botao: str = "Confirmar e seguir") -> str:
    """As perguntas que só a secretaria sabe responder, no máximo três, e a lista do que o sistema já preencheu. Tudo vem com a resposta sugerida e de onde ela veio, e o `botao` da página confirma tudo."""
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
        blocos += (f'<fieldset data-assunto="resto"><legend>O que o sistema já preencheu</legend><p class="ajuda">Confira a lista. O botão {_e(botao)} aceita todas de uma vez.</p>'
                   f'{"".join(uma(q, q["nome"][:1].upper() + q["nome"][1:]) for q in resto)}</fieldset>')
    return blocos


def _perguntas_que_chegaram_depois(base: str, cascata: dict, compra: dict) -> str:
    """As perguntas do preço de quem confirmou o pedido antes de elas chegarem, ou a espera por elas, que acaba sozinha e não muda a altura da página."""
    preco = compra.get("preco") or {"prontas": True, "perguntas": [], "vistas": False}
    ha = bool(preco["perguntas"] or preco.get("resto"))
    if preco["vistas"] or (preco["prontas"] and not ha):
        return ""
    dentro = (f'{bloco_do_preco(preco, GUARDAR)}<div class="acoes"><button class="br-button secondary" type="submit" name="acao" value="precos">{GUARDAR}</button></div>' if ha
              else '<p class="explica" role="status" data-estado>O sistema está vendo se alguma medida muda o preço.</p>')
    return f'<form class="filtros completar" method="post" action="{_e(base)}/completar" autocomplete="off"{"" if ha else " data-medidas-da-compra"}>{escondidos(cascata, compra, "")}{dentro}</form>'


def linha_escolhida(compra: dict) -> str:
    """A linha do plano já sugerida, as outras que servem e a frase que diz se ela chegou."""
    from contato.tela_do_complemento import bloco_do_plano
    falta = compra["plano"]
    como, frase = (("dela", "Confirme a linha que você escolheu, ou escolha outra.") if falta.get("enviado")
                   else ("chegou", "O sistema preencheu a linha do plano. Confira e confirme.") if falta["chegou"]
                   else ("espera", "O sistema ainda está comparando o pedido com o plano anual. Se achar uma linha melhor, ela entra aqui sozinha. Você já pode escolher.") if falta["esperando"]
                   else ("falta", "O sistema não conseguiu comparar o pedido com o plano anual. Escolha você a linha."))
    return (f'<p class="explica" role="status" data-estado="{como}">{frase}</p>'
            f'{bloco_do_plano({"pedido": {"linha_do_plano": falta["linha"]}, "opcoes": {"plano": falta["opcoes"]}, "enviado": falta.get("enviado")})}')


def linha_que_falta(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A linha do plano anual de quem confirmou o pedido antes de ela chegar (27/12/2026). Ninguém espera por ela: a pessoa já pode escolher, e a que o sistema acha entra sozinha."""
    falta = compra.get("plano")
    if not falta or s["numero"] > etapas.ORDEM["pesquisa-de-precos"]:
        return ""
    sozinho = s["momento"] == "escrevendo" or segue_sozinho.o_que_fazer(compra)          # com o sistema andando, este é o único botão principal da página
    return (f'<section class="bloco" id="linha-do-plano" aria-labelledby="h-linha"><h2 id="h-linha">Falta confirmar a linha do plano anual</h2><form class="filtros completar" method="post" '
            f'action="{_e(base)}/completar" autocomplete="off"{" data-linha-da-compra" if falta["esperando"] and not falta.get("enviado") else ""}>{escondidos(cascata, compra, "")}{linha_escolhida(compra)}'
            '<div class="acoes"><button class="br-button ' + ("primary" if sozinho else "secondary") + '" type="submit" name="acao" value="plano">Confirmar a linha</button></div></form></section>')


def _o_que_completa(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A entrega, os tamanhos, a linha do plano e a dotação, como saem nos documentos, e o caminho para confirmar ou mudar enquanto o termo não foi aprovado."""
    ditos = [(nome, um) for nome, _, um in etapas.o_que_completa(compra)]
    falta = bool(etapas.falta_confirmar(compra))
    linhas = "".join(f'<dt>{nome}{"" if um["confirmado"] else etiqueta("aviso", "clock", "Falta confirmar")}</dt><dd>{_e(um["texto"])}</dd>' for nome, um in ditos)
    leva = (f'<p><a class="br-button secondary" href="{endereco(base, "/completar", compra["processo"]["id"])}">Mudar estes dados</a></p>'
            if s["numero"] <= etapas.ORDEM["pesquisa-de-precos"] and not falta else "")          # enquanto falta confirmar, o botão é um só, no alto da página
    vazio = '<p class="quieto">O sistema sugere a entrega, os tamanhos, a linha do plano e a dotação, e você confirma.</p>' if not ditos else ""
    return f'<section class="bloco" id="completa" aria-labelledby="h-completa"><h2 id="h-completa">O que completa o pedido</h2>{vazio}<dl class="o-que-completa">{linhas}</dl>{leva}{"" if falta or not leva else _perguntas_que_chegaram_depois(base, cascata, compra)}</section>'


def _historico(compra: dict) -> str:
    cabem, todos = 8, acontecimentos(compra)

    def linha(h: dict[str, str]) -> str:
        return (f'<li><time>{quando(h["em"])}</time><span>{_e(h["oque"])}</span>' + _se(_e(h["quem"]), '<span class="quem">', "</span>")
                + _se(_e(h.get("motivo", "")), '<span class="motivo">', "</span>") + "</li>")
    resto = f'<details><summary>Ver o histórico inteiro ({len(todos)})</summary><ol class="historico-da-compra">{"".join(map(linha, todos[cabem:]))}</ol></details>' if len(todos) > cabem else ""
    return f'<section class="bloco" aria-labelledby="h-hist"><h2 id="h-hist">Histórico</h2><ol class="historico-da-compra">{"".join(map(linha, todos[:cabem]))}</ol>{resto}</section>'


def pagina(*, base: str, cascata: dict, compra: dict, consulta: dict[str, str], aviso: str = "", erro: str = "") -> str:
    p, s = compra["processo"], etapas.situar(compra)
    minha = etapas.e_a_vez_de(cascata["usuario"], compra, s)
    responde = minha and s["vez"] in (etapas.COMPRAS, etapas.APROVADOR) and s["momento"] == "aprovar"
    agora_ = _responder(base, cascata, compra, s, consulta.get("devolver") == "1") if responde else _proximo_passo(base, cascata, compra, s, minha)
    preenchendo = consulta.get("preencher", "")
    corpo = (f'{visual.aviso_certo(aviso.format(p["referencia"]), tira="feito") if aviso else ""}{visual.faixa_de_erro(erro) if erro else ""}'
             f'<div class="cabeca-compra"><h1>{_e(p["titulo"])}</h1>{etiqueta("ok", "check", "Pronto para publicar") if s["momento"] == "pronto" else etiqueta("info", "clock", s["nome"])}</div>'
             f'<p class="sub">{_e(p["referencia"])} · {_e(p["secretaria"])} · Aberta {quando(p["criado_em"])} por {_e(quem_fez(compra, p["aberto_por"], True))}</p>'
             f'{agora_}{linha_que_falta(base, cascata, compra, s)}{_quadro_das_etapas(base, cascata, compra, s, preenchendo)}'
             f'<div class="duas"><div class="coluna">{_documentos(base, compra, s)}{_o_que_foi_pedido(base, compra, s)}{_o_que_completa(base, cascata, compra, s)}</div>'
             f'<div class="coluna">{_sei(base, cascata, compra, preenchendo == "sei")}{_historico(compra)}</div></div>')
    # os preços começam a ser procurados assim que o pedido vira compra: o compra.js manda preparar, e ninguém espera por isso (contato/preparo_dos_precos.py)
    adianta = f'<span hidden data-adianta-os-precos="{endereco(base, PRECOS, p["id"], prepara=1)}"></span>' if etapas.ORDEM[s["etapa"]] <= etapas.ORDEM["pesquisa-de-precos"] else ""
    return moldura(p["titulo"], corpo + adianta + MOLDE_DO_MODELO(), base=base, cascata=cascata, compra=compra, aqui="compra")


def MOLDE_DO_MODELO() -> str:
    from contato.tela_compras_parecidas import (
        MOLDE_DA_ESPERA,  # o que entra na página assim que a pessoa clica em Escolher o modelo
    )
    return MOLDE_DA_ESPERA


AVISOS = {"aberta": "Pedido {} aberto.", "precos": "Respostas do pedido {} guardadas. Os documentos já saem com elas.", "completo": "Pedido {} confirmado. O sistema já está trabalhando nele.",
           "guardado": "Pedido {} confirmado. O sistema já está trabalhando nele. Falta só confirmar a linha do plano anual, nesta página.", "plano": "Linha do plano anual confirmada. Os documentos já saem com ela.",
          "linha": "Linha do plano anual confirmada. O estudo técnico já escrito não muda sozinho. Confira nele a parte do plano anual.",
          "modelo": "Modelo escolhido.", "refez": "Modelo trocado. O sistema está escrevendo tudo com ele.",
          "mantido": "Modelo trocado. O texto ficou como estava, porque há partes corrigidas à mão. Para escrever com o modelo novo, use Escrever tudo de novo na página do documento.", "enviou": "Enviado.", "aprovou": "Aprovado.", "devolveu": "Devolvido, com o motivo.", "anotou": "Gravado.",
          "andou": JA_ANDOU, "ha_dinheiro": "Resposta registrada: há dinheiro. A próxima etapa é o edital.", "sem_dinheiro": "Resposta registrada. A requisição voltou para a secretaria, com o motivo.",
           "voltou": "Resposta registrada. A compra voltou ao edital, com o motivo."}


def numero_da_compra(entrada: dict[str, str]) -> int | None:
    n = entrada.get("processo", "")
    return int(n) if re.fullmatch(r"[1-9]\d{0,8}", n) else None


def nao_achou(tela: Any, base: str, cascata: dict) -> dict:
    return tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma compra que você possa ver.", base, cascata))


def a_recusa(frase: str) -> str:
    """O que segurou o envio, dito inteiro. Umas regras do banco escrevem a frase pronta, com maiúscula e ponto, e outras só o pedaço que vem depois dos dois-pontos."""
    frase = frase.strip().rstrip(".")
    return f"Nada foi gravado{'.' if frase[:1].isupper() else ':'} {frase}."


def responder(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> tuple[str, str]:
    """Envia, aprova ou devolve, a partir de qualquer página da compra. Volta (o nome do aviso, a frase do erro)."""
    acao, por, motivo = campos.get("acao", ""), campos.get("por", ""), campos.get("motivo", "")
    if acao not in O_QUE_FOI_FEITO or campos.get("etapa", "") not in etapas.ORDEM:
        return "", "O pedido veio incompleto, e nada foi gravado."
    if acao == "devolveu" and not motivo:
        return "", "Escreva o que precisa mudar. Nada foi devolvido ainda."
    r = fonte.andar(usuario_id, numero, campos["etapa"], acao, por, motivo[:2000] if acao == "devolveu" else None)
    if "recusado" in r:
        return "", a_recusa(r["recusado"])
    if r["feito"] and r["situacao"]["momento"] == "escrever":
        segue_sozinho.seguir(fonte, usuario_id, numero)          # a etapa seguinte começa a ser escrita agora, sem esperar quem escreve abrir a página
    return acao if r["feito"] else "andou", ""


def _agora(tela: Any, fonte: Any, usuario_id: int, compra: dict, base: str, cascata: dict) -> dict:
    """Só a caixa do que o sistema está fazendo, para a página que ficou aberta. A escrita que parou no meio recomeça aqui, como na página do documento."""
    s, numero = etapas.situar(compra), compra["processo"]["id"]
    if s["momento"] != "escrevendo" and not segue_sozinho.o_que_fazer(compra):
        return tela._em_json(200, {"momento": f'{s["etapa"]} {s["momento"]}', "html": ""})          # acabou: a página abre de novo, com o botão da vez
    if s["momento"] == "escrevendo":
        from contato import tela_do_documento
        for tipo in etapas.DOCUMENTOS[s["etapa"]]:
            if (compra["documentos"].get(tipo) or {}).get("estado") == "escrevendo" and tela_do_documento.redator_ligado(tipo):
                r = fonte.retomar_documento(usuario_id, numero, tipo)
                if r.get("chamar"):
                    tela_do_documento.chamar_o_redator(fonte, usuario_id, numero, r)
    faltam = fonte.precos_a_preparar(usuario_id, numero) if s["etapa"] in ("modelo", "estudo-tecnico") else 0
    comecando = "estudo-tecnico" if s["etapa"] == "modelo" else s["etapa"]
    return tela._em_json(200, {"momento": f'{comecando} {"comecando" if segue_sozinho.o_que_fazer(compra) else "escrevendo"}', "html": _andando(base, cascata, compra, s, faltam)})


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra a compra. POST: seguir (o que o sistema faz sozinho, contato/segue_sozinho.py), enviou, aprovou e devolveu andam com ela, e anotar guarda o responsável, o prazo ou o número do SEI. O token já foi conferido por quem chama."""
    cascata, numero = ler_cascata(), numero_da_compra(campos if metodo == "POST" else consulta)
    if numero is None:
        return nao_achou(tela, base, cascata)
    erro = ""
    if metodo == "POST":
        etapa = campos.get("etapa", "")
        if campos.get("acao") == "seguir":            # o compra.js, ou o botão, manda o sistema fazer o que ele faz sozinho
            onde_parou = segue_sozinho.seguir(fonte, usuario_id, numero, prazo_s=segue_sozinho.PRAZO_DA_PAGINA_S, com_calma=True)
            return tela._em_json(200, {"parou": onde_parou}) if campos.get("pedaco") == "1" else tela._redireciona(base, f"{COMPRA}?processo={numero}")
        if campos.get("acao") == "anotar":
            valores: dict[str, str] = {k: campos[k] for k in ("responsavel", "processo_no_sei") if k in campos}
            if "prazo" in campos:
                dia = tela._data(campos["prazo"]) if campos["prazo"] else None
                erro = visual.ESCREVA_O_DIA if campos["prazo"] and dia is None else ""
                valores["prazo"] = dia.isoformat() if dia else ""
            if not erro:
                r = fonte.anotar(usuario_id, numero, etapa, valores)
                erro = f'Nada foi gravado: {r["recusado"]}.' if "recusado" in r else ""
            feito, onde = "anotou", "sei" if "processo_no_sei" in campos else f"etapa-{etapa}"
        else:
            feito, erro = responder(tela, fonte, usuario_id, numero, campos)
            onde = "conteudo"
        if not erro:
            return tela._redireciona(base, f"{COMPRA}?processo={numero}&feito={feito}#{onde}")
    compra = fonte.compra(usuario_id, numero)
    if compra is None:
        return nao_achou(tela, base, cascata)
    if metodo == "GET" and consulta.get("pedaco") == "agora":
        return _agora(tela, fonte, usuario_id, compra, base, cascata)
    volta = {"devolver": "1"} if campos.get("acao") == "devolveu" else {"preencher": "sei" if "processo_no_sei" in campos else campos.get("etapa", "")} if campos else {}
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, consulta={**consulta, **volta}, aviso=AVISOS.get(consulta.get("feito", ""), ""), erro=erro))
