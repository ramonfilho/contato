"""A lista das compras e a página de uma compra, o centro do caminho do pedido até o edital pronto (27/12/2026, Decisão 291: "Tudo dentro da Compra").

Entrada: a compra como compra_em_andamento.ler a devolve, a pessoa que está na tela e a página de onde ela veio.
Processamento: contato/etapas_da_compra.py diz em que ponto a compra está e de quem é a vez, e daqui sai uma página só: as 9 etapas, o próximo passo, o histórico e o que foi
pedido. Na lista, cada compra tem três botões que abrem um painel embaixo dela: as etapas com o responsável e o prazo, o histórico e os documentos (02/01/2027). O que há em cada
painel só é lido no clique, em GET /compra?processo=N&painel=etapas. O endereço /compras?processo=N&painel=etapas abre a lista já com ele aberto. O setor de compras aprova ou devolve por ela. As três liberações que vêm de fora têm a página delas (tela_das_liberacoes.py), e o fim também
(tela_do_publicar.py).
Saída: o HTML. As peças que as outras páginas da compra também usam (a faixa das etapas, a moldura, o caminho de volta, o formulário de devolver) moram aqui.

De onde a pessoa veio (`de`): o endereço de cada página da compra diz a página de antes, e o botão Voltar leva a ela. Sem `de`, volta para a compra.
"""
from __future__ import annotations

import html
import json
import re
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from contato import avisos_da_compra as avisos
from contato import estudo_dispensado as dispensado
from contato import falta_no_pedido
from contato import etapas_da_compra as etapas
from contato import exigencias_da_compra_inteira as da_inteira
from contato import forma_da_compra as formas
from contato import obra, onde_parou, passos_de_fora, regras_da_publicacao, troca_do_item, verba_da_compra
from contato import tela_visual as visual
from contato.tela_visual import _e, icone

COLUNA_DO_VALOR = '<th scope="col" class="num">Valor estimado</th>'
SPAN_DO_TEXTO, LINHA_DE_ACOES = '<span class="message-body"> ', '<div class="acoes-linha">'
LISTA, COMPRA, DOCUMENTO, PRECOS, MODELO = "/compras", "/compra", "/documento", "/precos", "/compras-parecidas"
LIBERACOES, PUBLICAR = "/liberacoes", "/publicar"
PAINEIS = {"etapas": "Etapas, responsável e prazo", "historico": "Histórico", "documentos": "Documentos"}          # o nome no endereço e o que o botão diz
BAIXAR = "/documento/baixar"
FUSO = timezone(timedelta(hours=-3))
JA_ANDOU = "Esta compra já tinha andado. A página mostra como ela está agora."
O_QUE_FOI_FEITO = {"enviou": "Enviado.", "aprovou": "Aprovado.", "devolveu": "Devolvido com o motivo."}
ESTADOS = {"nao": ("mudo", "clock", "Ainda não começou"), "escrevendo": ("info", "refresh", "Escrevendo"), "pronto": ("mudo", "", "Falta enviar"),
           "enviado": ("info", "clock", "Esperando a resposta"), "devolvido": ("erro", "back", "Devolvido"), "aprovado": ("ok", "check", "Aprovado"), "de_antes": ("ok", "check", "De uma compra anterior"), "sem_estudo": ("ok", "check", "Justificativa aprovada"),
           "dispensavel": ("ok", "check", "Dispensado na emergência")}
# as três liberações que vêm de fora: (quem é, o que a página da compra diz quando é a vez dela, como se fala o sim)
AS_APROVACOES = {
    "orcamento": ("CCOAF", f"Ela é {etapas.QUEM_E_A_CCOAF}. O edital começa a ser escrito depois do sim dela.", "Há dinheiro"),
    "juridico": ("Jurídico", "O edital e a minuta do contrato esperam o parecer dele.", "Parecer favorável"),
    "ressalvas": ("Gerência de Análise de Ressalvas", "O jurídico pediu correções, e elas já foram feitas. Confira se atendem por inteiro ao parecer.", "As correções atendem"),
    "ordenador": ("Ordenador de despesas", "É quem responde pela despesa na secretaria que pediu. Com o atestado dele, a compra não volta ao jurídico.", "Atestou"),
    "autoridade": ("Autoridade", "O jurídico já respondeu. Depois da autorização, falta só o que a última etapa pede.", "Autorizada")}
EM_NOME_DE = {"orcamento": "da CCOAF", "juridico": "do jurídico", "ordenador": "do ordenador de despesas", "autoridade": "da autoridade"}
# o que cada resposta de fora quer dizer, no histórico
RESPOSTAS_DE_FORA = {"ha_dinheiro": "a CCOAF disse que há dinheiro", "nao_ha_dinheiro": "a CCOAF disse que não há dinheiro", "favoravel": "o parecer do jurídico é favorável",
                     "com_correcoes": "o jurídico pediu correções", "contrario": "o parecer do jurídico é contrário", "autorizada": "a autoridade autorizou a disputa",
                     "nao_autorizada": "a autoridade não autorizou a disputa", "atendidas": "as correções atendem ao parecer", "pendentes": "as correções ainda não atendem ao parecer",
                     "atestado": "o ordenador de despesas atestou as correções", "nao_atestado": "o ordenador de despesas não atestou as correções"}
# a página de onde a pessoa veio: (como se fala no botão Voltar, o endereço)
VOLTAS = {"compras": ("Voltar para Compras", LISTA), "compra": ("Voltar para a compra", COMPRA), "modelo": ("Voltar para o modelo", MODELO), "precos": ("Voltar para os preços", PRECOS),
          "documentos": ("Voltar para Compras", LISTA),          # o painel da lista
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
    """hoje, às 10:12. Quando a data falta ou não é uma data, a página abre do mesmo jeito, e a frase diz que ela falta."""
    try:
        return f"{dia_falado(iso)}, às {iso[11:16]}"
    except (TypeError, ValueError):
        return "em data não registrada"


def tempo_falado(segundos: int) -> str:
    """O tempo que passou no relógio: 1 minuto e 52 segundos."""
    minutos, resto = divmod(max(0, int(segundos)), 60)
    ditos = [f"{n} {nome}{'s' if n != 1 else ''}" for n, nome in ((minutos, "minuto"), (resto, "segundo")) if n]
    return " e ".join(ditos) or "menos de 1 segundo"


def endereco(base: str, rota: str, compra_id: int, **mais: Any) -> str:
    return _e(f"{base}{rota}?{urlencode({'processo': compra_id, **{k: v for k, v in mais.items() if v not in (None, '', 0)}})}")


def endereco_do_painel(base: str, compra_id: int, painel: str, etapa: str = "") -> str:
    """A lista com o painel daquela compra aberto. Com `etapa`, o formulário dela também."""
    return f'{endereco(base, LISTA, compra_id, painel=painel, preencher=etapa)}#{f"etapa-{compra_id}-{etapa}" if etapa else f"compra-{compra_id}"}'


def etiqueta(classe: str, ic: str, texto: str) -> str:
    return f'<span class="etiqueta-doc {classe}">{icone(ic) if ic else ""}<span>{_e(texto)}</span></span>'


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


def guarda(formulario: str, versao: Any = "") -> str:
    """O atributo do formulário em que a pessoa escreve: o que ela escreveu e não gravou vai sozinho para o banco (compra.js) e volta ao abrir de novo, em qualquer aparelho. `versao` é o que torna o texto
    velho: a resposta que já foi dada, a parte que já foi corrigida, a forma que já foi confirmada."""
    return f' data-guarda="{_e(formulario)}|{_e(versao)}"'


def da_vez(compra: dict) -> str:
    """A última resposta e a última mudança de etapa: o que se escreve para uma vez da compra não volta na vez seguinte."""
    return f'{max((a["id"] for a in compra.get("andamentos") or []), default=0)}-{compra.get("ultimo_movimento") or 0}'


def com_o_guardado(compra: dict, corpo: str) -> str:
    """Cada formulário da página com o que esta pessoa tinha escrito nele. Quem põe nos campos é o compra.js."""
    def um(f: re.Match) -> str:
        nome, _, versao = html.unescape(f[1]).partition("|")
        tem = (compra.get("guardado") or {}).get(nome)
        return f"{f[0]} data-guardado=\"{_e(json.dumps(tem['campos'], ensure_ascii=False))}\"" if tem and tem["versao"] == versao else f[0]
    return re.sub(r'data-guarda="([^"]*)"', um, corpo) if compra.get("guardado") else corpo


def _guardar_o_escrito(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> dict:
    try:
        pares = json.loads(campos.get("escrito", ""))
    except ValueError:
        return tela._resposta(400, "")
    return tela._resposta(404 if fonte.guardar_tela(usuario_id, numero, campos.get("formulario", ""), pares, int(campos["chegou"])).get("recusado") else 200, "")


def pagina_do_documento(base: str, compra: dict, tipo: str, de: str = "") -> str:
    if tipo == "pedido":          # o documento do pedido é a própria página do pedido
        return pagina_do_pedido(base, compra)
    return endereco(base, DOCUMENTO, compra["processo"]["id"], tipo=tipo, de=de)


def pagina_do_pedido(base: str, compra: dict) -> str:
    return endereco(base, "/completar", compra["processo"]["id"])


def pagina_da_etapa(base: str, compra: dict, etapa: str, de: str) -> str:
    numero = compra["processo"]["id"]
    if etapa == "modelo":
        return endereco(base, MODELO, numero, de=de)
    if etapa == "pesquisa-de-precos":
        return endereco(base, PRECOS, numero, de=de)
    if etapa in ("aprovacoes", "pronto"):
        return endereco(base, LIBERACOES if etapa == "aprovacoes" else PUBLICAR, numero, de=de)
    return pagina_do_pedido(base, compra) if etapa == "pedido" else pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], de)


def voltar(base: str, compra: dict, de: str) -> tuple[str, str]:
    """(o que o botão diz, para onde ele leva): a página de onde a pessoa veio, ou a da compra."""
    texto, rota = VOLTAS.get(de, VOLTAS["compra"])
    if rota == LISTA:
        return texto, endereco_do_painel(base, compra["processo"]["id"], de) if de in PAINEIS else _e(base + rota)
    return texto, endereco(base, rota, compra["processo"]["id"], tipo=de if rota == DOCUMENTO else None)


def botao_de_voltar(base: str, compra: dict, de: str) -> str:
    texto, destino = voltar(base, compra, de)
    return f'<a class="br-button" href="{destino}" data-de-volta>{icone("back")}<span>{_e(texto)}</span></a>'


def se_preenchem_no_pedido(cascata: dict, compra: dict) -> list[str]:
    """Os campos vazios que esta pessoa preenche na página do pedido. A verba, do termo em diante, só se escolhe com quem escreve o documento, e para as outras pessoas ela só se lê."""
    quem = cascata["usuario"]
    if not etapas.pode_mudar_o_endereco(quem, compra):
        return []
    return [c for c in falta_no_pedido.falta(compra) if c != "verba" or etapas.ORDEM[etapas.situar(compra)["etapa"]] < etapas.ORDEM["pesquisa-de-precos"] or etapas.pode_trocar_a_verba(quem, compra)]


def completar_o_pedido(base: str, compra: dict, mais: str = "") -> str:
    """O caminho para o primeiro campo vazio da página do pedido, igual na lista Compras, na página da compra e no lugar do botão de baixar."""
    return f'<a class="br-button secondary small" href="{pagina_do_pedido(base, compra)}#primeiro-vazio"{mais}>Completar o pedido</a>'


def pdf_preso(base: str, compra: dict, tipo: str) -> tuple[str, str] | None:
    """(o que falta, aonde se resolve) quando a dispensa por valor segura o PDF: um item sem preço, ou, na justificativa, o total que já passou do limite antes de o setor de compras o fechar.
    O pedido, a folha da obra e o estudo que alguém escreveu não dependem do valor."""
    if tipo in ("todos", "pedido", obra.FOLHA) or tipo == "estudo_tecnico" and not dispensado.sem_estudo_novo(compra):
        return None
    numero = compra["processo"]["id"]
    if faltam := formas.dispensa_sem_preco(compra):
        return formas.dito_sem_preco(faltam), f"{endereco(base, PRECOS, numero, item=faltam[0][0])}#item-{faltam[0][0]}"
    if tipo == "estudo_tecnico" and formas.gravada(compra) == formas.DISPENSA and not formas.valor_fechado(compra) and formas.acima_do_limite(compra, com_os_fracos=True):
        return "O valor passou do limite da dispensa", endereco(base, PRECOS, numero)
    return None


def botao_de_baixar(base: str, compra: dict, tipo: str, texto: str = "Baixar em PDF", aviso: str = "PDF baixado.", pequeno: bool = False) -> str:
    if preso := pdf_preso(base, compra, tipo):
        return f'<a class="br-button secondary{" small" if pequeno else ""}" href="{preso[1]}">{icone("info")}<span>PDF: {_e(preso[0][0].lower() + preso[0][1:])}</span></a>'
    if compra.get("por_preencher"):          # quem diz é a página do documento (tela_do_documento.pagina): o papel espera o que alguém ainda pode preencher, e o aviso dela mostra o que é
        return f'<a class="br-button secondary{" small" if pequeno else ""}" href="#falta-no-papel">{icone("info")}<span>Preencher antes do PDF</span></a>'
    return (f'<a class="br-button secondary{" small" if pequeno else ""}" href="{endereco(base, BAIXAR, compra["processo"]["id"], tipo=tipo)}" data-ui-baixa="{"zip" if tipo == "todos" else "pdf"}" data-aviso="{_e(aviso)}">'
            f'{icone("download")}<span>{_e(texto)}</span></a>')


def nome_da_vez(compra: dict, situacao: dict) -> str:
    """Com quem a compra está: a secretaria, o setor de compras ou o nome de quem foi nomeado para aprovar aquele documento."""
    if situacao["vez"] == etapas.APROVADOR:
        nomes = [a["nome"] for a in etapas.quem_aprova(compra, situacao["etapa"])]
        return " ou ".join([", ".join(nomes[:-1]), nomes[-1]]) if len(nomes) > 1 else nomes[0]
    return "o setor de compras" if situacao["vez"] == etapas.COMPRAS else "a secretaria"


def com_quem(compra: dict, quem: dict, situacao: dict) -> str:
    if situacao["momento"] in ("pronto", etapas.CANCELADA):
        return ""
    desde = avisos.vez_desde(compra)
    if etapas.e_a_vez_de(quem, compra, situacao):
        return "Está com você" + (avisos.tempo(desde) if avisos.dias(desde) else "")
    return f"Está com {nome_da_vez(compra, situacao)}{avisos.tempo(desde)}"             # quem só acompanha lê sempre desde quando


def do_prazo(prazo: str | None, situacao: dict) -> str:
    """A frase do prazo que passou, em vermelho. Vazia enquanto ele não passa."""
    return _se(_e(avisos.do_prazo(prazo, situacao["nome"])), ' <strong class="passou">', "</strong>")


def nome_curto(titulo: str, cabem: int = 58, itens: Sequence[Mapping[str, Any]] = ()) -> str:
    """O nome da compra na faixa que acompanha a página, até a última palavra que cabe, e o "e mais 1" do fim, que diz que há outros itens. O inteiro está na página da compra e na dica do link.
    Com `itens`, o corte que esconde o segundo item conta todos os outros, também quando o nome inteiro dizia os dois."""
    if len(titulo) <= cabem:
        return titulo
    corta = lambda texto, n: texto[:n].rsplit(" ", 1)[0].rstrip(",.") + "…"  # noqa: E731
    resto = m[0] if (m := re.search(r" e mais \d+$", titulo)) else ""
    curto = corta(titulo.removesuffix(resto), cabem - len(resto))
    if len(itens) > 1:
        um, dois = (" ".join(i["texto"].split()).lower() for i in itens[:2])
        onde = titulo.lower().find(um)
        # o primeiro item termina depois da quantidade e da unidade dele, que vêm entre parênteses
        fim = onde + len(um) + len(re.match(r"(?: \([^()]*\))?", titulo[onde + len(um):])[0]) if onde >= 0 else len(titulo)
        segundo = titulo.lower().find(dois, fim)
        if segundo < 0 or len(curto) - 1 <= segundo:          # nada do segundo item ficou à vista
            outros, primeiro = f" e mais {len(itens) - 1}", titulo.removesuffix(resto)[:fim]
            return (primeiro if len(primeiro) + len(outros) <= cabem else corta(primeiro, cabem - len(outros))) + outros
    return curto + resto


def faixa_das_etapas(compra: dict, pessoa: dict, base: str, aqui: str) -> str:
    """As 9 etapas no alto de toda página da compra, com a frase de quem está com a vez. A etapa que já passou, e a de agora, abrem a página delas."""
    s = etapas.situar(compra)
    destinos = {n: pagina_da_etapa(base, compra, slug, aqui) for n, (slug, _) in enumerate(etapas.ETAPAS, 1)
                if n <= s["numero"] and not (slug == "modelo" and s["momento"] == etapas.DA_ENGENHARIA)}
    quem = com_quem(compra, pessoa, s)
    falta = s["falta"]
    passou = do_prazo(compra["campos"].get(s["etapa"], {}).get("prazo"), s) if quem and etapas.e_a_vez_de(pessoa, compra, s) else ""      # o prazo que passou só chama quem está com a vez
    return (visual.faixa_das_etapas(len(etapas.ETAPAS) if s["momento"] == "pronto" else s["numero"] - 1, s["numero"], destinos, {1: vazios} if (vazios := falta_no_pedido.seguiu_sem(falta_no_pedido.falta(compra))) and s["momento"] != etapas.NO_PEDIDO else {}) +
            f'<div class="fita"><a class="nome" title="{_e(onde_parou.nome(compra))}" href="{endereco(base, COMPRA, compra["processo"]["id"])}">{_e(nome_curto(onde_parou.nome(compra), itens=compra.get("itens") or ()))}</a>'
            f'<span class="em-que"><b>Etapa {s["numero"]} de 9:</b> {_e(s["nome"])}</span><span class="com-quem">{_e(f"{quem}. " if quem else "")}{_e(falta)}{passou}</span></div>')


def envios_com_o_numero(corpo: str) -> str:
    """A recusa sai no endereço do envio, e é ele que fica no navegador. Com os campos que abrem a página, recarregar ou entrar de novo leva à mesma compra (28/12/2026)."""
    def um(f: re.Match) -> str:
        campos = {k: html.unescape(v) for k, v in re.findall(r'type="hidden" name="(processo|tipo|forma|de)" value="([^"]+)"', f[0])}
        return f[0].replace(f'action="{f[1]}"', f'action="{f[1]}?{_e(urlencode(campos))}"', 1) if "processo" in campos else f[0]
    return re.sub(r'<form\b[^>]*\bmethod="post"[^>]*\baction="([^"?]+)"[^>]*>.*?</form>', um, corpo, flags=re.DOTALL)


def moldura(titulo: str, corpo: str, *, base: str, cascata: dict, compra: dict, aqui: str) -> str:
    """Toda página da compra: o menu, a trilha, as 9 etapas e o corpo. `aqui` é o nome desta página, que vai no `de` dos caminhos das etapas."""
    numero = compra["processo"]["id"]
    trilha: list[tuple[str, str | None]] = [("Compras", f"{base}{LISTA}")]
    trilha += [(compra["processo"]["referencia"], None)] if aqui == "compra" else [(compra["processo"]["referencia"], f"{base}{COMPRA}?processo={numero}"), (titulo, None)]
    return visual.pagina_com_casca(titulo, f'<div class="da-compra" data-guarda-em="{_e(base)}{COMPRA}">{faixa_das_etapas(compra, cascata["usuario"], base, aqui)}{com_o_guardado(compra, envios_com_o_numero(corpo))}</div>', base=base, cascata=cascata, ativo="compras", migalhas=trilha)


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
    if a["por"] in (etapas.COMPRAS, "ressalvas"):
        return f'{pessoa["nome"]}, do setor de compras'
    return quem_fez(compra, a["usuario_id"], True) if pessoa["papel"] == "central" else f'{pessoa["nome"]}, da secretaria ({secretaria})'


def acontecimentos(compra: dict) -> list[dict[str, str]]:
    """O histórico inteiro, do mais novo para o mais velho: {em, oque, quem, motivo}."""
    p = compra["processo"]
    saida = [{"em": p["criado_em"], "oque": "Pedido aberto", "quem": quem_fez(compra, p["aberto_por"], True)}]
    if m := compra["modelo"]:
        saida.append({"em": m["escolhida_em"], "oque": f'Modelo escolhido: {titulo_do_modelo(m["objeto"])}' if m["origem"] != "sem_modelo" else "A compra segue sem modelo", "quem": quem_fez(compra, m["usuario_id"], True)})
    for tipo, d in compra["documentos"].items():
        nome = etapas.nome_do_documento(compra, tipo) if d["estado"] != "nao" else etapas.NOMES_DOS_DOCUMENTOS[tipo][0]          # o que foi escrito para outra forma
        pela_secretaria = etapas.quem_escreve(tipo) == etapas.SECRETARIA
        versao = f' (versão {d["versao"]})' if d["versao"] > 1 else ""
        if tipo == "requisicao" and d["terminou_em"]:            # montada por regra, na hora em que o termo de referência foi aprovado
            saida.append({"em": d["terminou_em"], "oque": f"{nome}: montada pelo sistema com os dados da compra{versao}", "quem": "Sistema"})
            continue
        saida.append({"em": d["comecou_em"], "oque": f"{nome}: o sistema começou a escrever{versao}", "quem": quem_fez(compra, d["usuario_id"], pela_secretaria)})
        if d["terminou_em"]:
            levou = (datetime.fromisoformat(d["terminou_em"]) - datetime.fromisoformat(d["comecou_em"])).total_seconds()
            saida.append({"em": d["terminou_em"], "oque": f"{nome}: escrito em {tempo_falado(int(levou))}{versao}", "quem": "Sistema"})
    for n, a in enumerate(compra["andamentos"]):
        nome = etapas.O_QUE_SE_ESCREVE.get(a["etapa"], "a pesquisa de preços" if a["etapa"] == "pesquisa-de-precos" else "o edital e a minuta")
        if a["por"] in AS_APROVACOES:
            dita = RESPOSTAS_DE_FORA.get(a.get("resposta") or "", f'{AS_APROVACOES[a["por"]][0]}: {"devolveu" if a["acao"] == "devolveu" else AS_APROVACOES[a["por"]][2].lower()}')
            oque = f"Registrou que {dita}" if a.get("resposta") else dita
            oque += (f', número {a["numero"]}' if a.get("numero") else "") + (f', de {visual.data_br(date.fromisoformat(a["dia"]))}' if a.get("dia") else "")
        elif a["etapa"] == etapas.PARA_O_BANCO["pronto"]:
            oque = "Gravou os números do edital. Pronto para publicar"
        else:
            destino = f'para {etapas.para_onde_vai_o_edital({"andamentos": compra["andamentos"][:n]})}' if a["etapa"] == "edital" else "para aprovação" if a["etapa"] in ("estudo-tecnico", "termo-de-referencia") else "ao setor de compras"
            if a["etapa"] == dispensado.ETAPA and a.get("justificativa"):
                nome = "a justificativa de seguir sem um estudo novo"
            oque = {"enviou": f"Enviou {nome} {destino}", "aprovou": f"Aprovou {nome}", "devolveu": f"Devolveu {nome}"}[a["acao"]]
        saida.append({"em": a["feito_em"], "oque": oque, "quem": quem_registrou(compra, a), "motivo": a["motivo"] or ""})
    # o que não tem nome aqui é do sistema, como a última parte aprovada do edital (publicacao_da_compra.APROVADA), e não aparece
    rotulos = {"responsavel": "Responsável", "prazo": "Prazo", "processo_no_sei": "Número do processo no SEI", "numero_do_edital": "Número do edital", "numero_do_processo": "Número do processo",
               "numero_do_pregao": "Número do pregão", "pregoeiro": "Pregoeiro", "dia_da_disputa": "Dia da disputa", f"{falta_no_pedido.QUEM_PEDE}_nome": "Quem pede"}
    if compra.get("de_obra"):
        rotulos |= {"numero_do_pregao": "Número da concorrência ou do pregão", "pregoeiro": "Agente de contratação ou pregoeiro"}
    from contato import tela_da_troca, tela_das_intencoes  # elas abrem este arquivo
    saida += tela_da_troca.historico(compra) + tela_das_intencoes.historico(compra)
    dito = lambda valor: f"“{valor}”" if valor else "sem preencher"  # noqa: E731
    saida += [{"em": x["gravado_em"], "oque": f'Mudou {x["o_que"]}', "quem": quem_fez(compra, x["usuario_id"], True), "motivo": f'Era {dito(x["antes"])}. Ficou {dito(x["depois"])}.'}
              for x in compra.get("trocas_do_pedido", ())]
    for c in compra["campos_gravados"]:
        if c["campo"] == formas.DO_SISTEMA and not c["valor"]:          # saiu com a troca do item, que já está no histórico
            continue
        if c["campo"] == dispensado.CAMPO:
            saida.append({"em": c["gravado_em"], "oque": "O sistema achou um estudo técnico de uma compra anterior" if c["valor"] else "O estudo da compra anterior saiu desta compra", "quem": "Sistema"})
            continue
        if c["campo"] in (formas.MOTIVO, dispensado.CAMINHO):              # o motivo sai junto com a forma, e o caminho do estudo aparece pelas respostas
            continue
        if c["campo"] == dispensado.POR_QUE:
            saida.append({"em": c["gravado_em"], "oque": "Disse por que a compra não precisa de estudo técnico", "quem": quem_fez(compra, c["usuario_id"], True), "motivo": c["valor"] or ""})
            continue
        if c["campo"] in (formas.ESCOLHIDA, formas.DO_SISTEMA):
            da_pessoa = c["campo"] == formas.ESCOLHIDA
            saida.append({"em": c["gravado_em"], "oque": f'Forma da compra: {formas.FORMAS[c["valor"]][0].lower()}{"" if da_pessoa else ", pelo valor"}', "quem": quem_fez(compra, c["usuario_id"], True) if da_pessoa else "Sistema",
                          "motivo": (compra["forma"].get("motivo") or "") if da_pessoa else ""})
            continue
        if c["campo"] in obra.CAMPOS:
            from contato import tela_da_obra  # ela abre este arquivo
            saida.append({"em": c["gravado_em"], "oque": tela_da_obra.historico(c) or "", "quem": quem_fez(compra, c["usuario_id"], True)})
            continue
        if c["campo"] not in rotulos:
            continue
        dia = avisos.dia(c["valor"]) if c["campo"] in ("prazo", "dia_da_disputa") else None
        valor = visual.data_br(dia) if dia else c["valor"] or "apagado"
        onde = f' da etapa {etapas.NOMES[c["etapa"]]}' if c["campo"] in ("responsavel", "prazo") else ""
        saida.append({"em": c["gravado_em"], "oque": f'{rotulos[c["campo"]]}{onde}: {valor}', "quem": quem_fez(compra, c["usuario_id"])})
    # na mesma hora, o que veio depois no caminho fica em cima
    return [x for _, x in sorted(enumerate(saida), key=lambda par: (par[1]["em"] or "", par[0]), reverse=True)]


def formulario_de_devolver(base: str, cascata: dict, compra: dict, *, rota: str, de: str, por: str, aberto: bool, para_quem: str, **campos: Any) -> str:
    """Fica fechado até a pessoa apertar Devolver com o motivo (compra.js). Sem JavaScript, o botão abre a página com ele aberto."""
    return (f'<form class="devolver" id="devolver" method="post" action="{_e(base)}{rota}"{guarda("devolver", da_vez(compra))}{"" if aberto else " hidden"}>{escondidos(cascata, compra, de, acao="devolveu", por=por, etapa=etapas.situar(compra)["etapa"], **campos)}'
            '<div class="br-textarea"><label for="motivo">Por que você está devolvendo?</label><textarea id="motivo" name="motivo" rows="3" maxlength="2000" required '
            f'data-falta="Escreva o que precisa mudar." placeholder="Escreva o que precisa mudar"></textarea></div><div class="acoes-linha"><button class="br-button primary" type="submit">Devolver {_e(para_quem)}</button>'
            '<button class="br-button secondary" type="button" data-fecha="devolver">Cancelar</button></div></form>')


def botoes_de_responder(base: str, cascata: dict, compra: dict, *, rota: str, de: str, por: str, sim: str, abre_devolver: str, na_barra: bool = False, **campos: Any) -> str:
    """Aprovar e Devolver. `na_barra` são os mesmos dois, na barra que acompanha a leitura: o de devolver leva ao formulário, no fim do documento."""
    etapa = etapas.situar(compra)["etapa"]
    pequeno = " small" if na_barra else ""
    if etapa == "termo-de-referencia":           # a justificativa da forma se aprova junto: a que mudar depois de a página abrir não foi lida
        campos["visto"] = formas.vista(compra)
    elif etapas.situar(compra)["momento"] == "justificativa":
        campos["visto"] = dispensado.vista(compra)
    return (f'<form method="post" action="{_e(base)}{rota}">{escondidos(cascata, compra, de, acao="aprovou", por=por, etapa=etapa, **campos)}'
            f'<button class="br-button primary{pequeno}" type="submit">{icone("check")}<span>{_e(sim)}</span></button></form>'
            f'<a class="br-button secondary{pequeno}" href="{abre_devolver}" data-abre="devolver">Devolver com o motivo</a>')


# ---------------------------------------------------------------------------------------------------------
# A lista das compras.

def com_quem_na_lista(c: dict) -> str:
    outro = " ou ".join(c["aprovadores"]) or ("a secretaria" if c["situacao"]["vez"] == etapas.SECRETARIA else "o setor de compras")
    return "Está com você" if c["grupo"] == "minhas" else f"Está com {outro}"


CONTINUAR = "Continuar"                        # o botão da página da compra. O da lista diz de que
CONTINUAR_A_COMPRA, VER_A_COMPRA = "Continuar a compra", "Ver a compra"


def continua_em(base: str, numero: int, s: dict, completar: bool) -> str:
    """A tela em que a pessoa parou: o Complete o pedido enquanto ele não foi confirmado, e depois dele a etapa de agora. O que se responde na própria página da compra (o modelo, a
    justificativa, a aprovação e os papéis da engenharia) abre nela."""
    momento = s["momento"]
    if completar or momento == "completar":
        return endereco(base, "/completar", numero)
    if s["etapa"] == dispensado.ETAPA and momento == "escrever":          # antes do estudo a pessoa confirma a forma e o tipo, na página da compra
        return endereco(base, COMPRA, numero, de="compras")
    if momento in ("escrever", "escrevendo", "conferir", "corrigir"):
        precos = s["etapa"] == "pesquisa-de-precos"
        return endereco(base, PRECOS if precos else DOCUMENTO, numero, tipo=None if precos else etapas.DOCUMENTOS[s["etapa"]][0], de="compras")
    return endereco(base, LIBERACOES if momento in AS_APROVACOES else PUBLICAR if momento == "numeros" else COMPRA, numero, de="compras")


def _falta_na_linha(c: dict) -> str:
    """Com quem a compra está, desde quando e o que falta. O painel troca esta frase quando a pessoa muda o prazo."""
    esta = f'{_e(com_quem_na_lista(c))}{avisos.tempo(c["vez_desde"])}' if c["grupo"] != "prontas" else f'Pronta desde {quando(c["desde"])}' if avisos.dia(c["desde"]) else "Pronta"
    if c["grupo"] == "canceladas":
        return f'<p class="falta">Cancelado {quando(c["desde"])}.</p>'
    passou = ' <strong class="passou">Passou do prazo.</strong>' if c["grupo"] == "minhas" and avisos.atraso(c["prazo"]) else ""      # o dia e a etapa já estão no aviso do alto, e a frase inteira não se repete
    return f'<p class="falta">{esta}. {_e(c["situacao"]["falta"])}{passou}</p>'


def _cancelar_na_lista(c: dict, base: str, token: str) -> str:
    """Só quem abriu o pedido vê (troca_do_item.pode_cancelar), e a pergunta vem antes. O servidor confere de novo."""
    return (f'<form method="post" action="{_e(base)}{COMPRA}"><input type="hidden" name="token" value="{_e(token)}"><input type="hidden" name="processo" value="{c["id"]}"><input type="hidden" name="de" value="compras">'
            '<button class="br-button secondary small" type="submit" name="acao" value="cancelar" data-ui-pergunta="Cancelar este pedido?" data-texto="O pedido cancelado não volta. Os documentos dele ficam guardados." '
            'data-sim="Cancelar este pedido" data-nao="Não cancelar">Cancelar o pedido</button></form>') if c.get("cancela") else ""


def _linha_da_compra(c: dict, base: str, central: bool, token: str, aberto: tuple[str, str] = ("", "")) -> str:
    """Uma compra da lista. `aberto` é o painel que já vem aberto: (o nome, o que há nele)."""
    s = c["situacao"]
    mini = "".join(f'<i class="{"" if n == 1 < s["numero"] and c.get("falta_no_pedido") else "feita" if n < s["numero"] or s["momento"] == "pronto" else "agora" if n == s["numero"] else ""}"></i>' for n in range(1, 10))
    minha = c["grupo"] == "minhas"
    botoes = "".join(f'<a class="br-button secondary small" href="{endereco_do_painel(base, c["id"], nome)}" data-painel="{nome}" aria-expanded="{"true" if nome == aberto[0] else "false"}">{texto}</a>'
                     for nome, texto in PAINEIS.items())
    return (f'<li class="linha-compra{" minha" if minha else ""}" id="compra-{c["id"]}"><div class="nome"><strong>{_e(c["titulo"])}</strong><span>{_e(c["referencia"])}{" · " + _e(c["secretaria"]) if central else ""}</span></div>'
            f'<div class="onde"><span class="mini-etapas" aria-hidden="true">{mini}</span><span>Etapa {s["numero"]} de 9: <b>{_e(s["nome"])}</b></span></div>'
            f'{_falta_na_linha(c)}'
            f'<a class="br-button {"primary" if minha else "secondary"} small" href="{continua_em(base, c["id"], s, c.get("completar", False)) if minha else endereco(base, COMPRA, c["id"], de="compras")}">{CONTINUAR_A_COMPRA if minha else VER_A_COMPRA}</a>'
            f'<div class="botoes-da-compra">{botoes}{_cancelar_na_lista(c, base, token)}</div>{aberto[1]}</li>')


FILTROS = ("busca", "situacao", "etapa", "secretaria", "tipo", "ordem")       # os de compra_em_andamento.FILTROS_DA_LISTA, com o mesmo nome no endereço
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


# os pedidos que a pessoa começou e não abriu. Eles ficam guardados no computador dela, e quem os mostra é o compra.js (02/01/2027)
PELA_METADE = '<section class="grupo-compras pela-metade" data-pela-metade="{base}/pedido" aria-labelledby="g-metade" hidden><h2 id="g-metade">Pedidos pela metade</h2><ul></ul></section>'


def pagina_das_compras(*, base: str, cascata: dict, lista: dict, p: dict[str, str] | None = None, alto: int = 0, aberta: dict | None = None, consulta: dict[str, str] | None = None, erro: str = "",
                       digitado: dict[str, str] | None = None) -> str:
    """As compras que a pessoa vê, uma página por vez. As que esperam por ela vêm primeiro. `p` é o que ela escolheu nos filtros, e `alto`, a compra que o endereço pôs no alto. `aberta` é a compra do painel que o endereço pede
    (`consulta`), e a que não está nesta página da lista aparece antes das outras."""
    central, p = cascata["usuario"]["papel"] == "central", p or {}
    nomes = {"minhas": "Esperam você", "outras": "Estão com outras pessoas", "prontas": "Prontas para publicar", **({"canceladas": "Cancelados"} if "canceladas" in lista["opcoes"]["situacao"] else {})}
    filtros = _filtros(base, cascata, lista, p, nomes)          # a busca e os avisos aparecem sempre, com poucas compras também (Ramon, 02/01/2027)
    consulta = consulta or {}
    aberto = (consulta["painel"], painel_da_compra(base, cascata, aberta, consulta["painel"], consulta.get("preencher", ""), digitado)) if aberta else ("", "")
    uma = lambda c: _linha_da_compra(c, base, central, cascata["token"], aberto if aberta and c["id"] == aberta["processo"]["id"] else ("", ""))  # noqa: E731
    bloco = lambda nome, titulo, linhas: f'<section class="grupo-compras" aria-labelledby="g-{nome}"><h2 id="g-{nome}">{titulo}</h2><ul>{"".join(map(uma, linhas))}</ul></section>'  # noqa: E731
    blocos = bloco("link", "A compra deste link", [_na_lista(cascata, aberta)]) if aberta and all(c["id"] != aberta["processo"]["id"] for c in lista["compras"]) else ""
    blocos += "".join(bloco("ultima", "Sua última compra", [c]) for c in lista["compras"] if c.get("no_alto"))
    for grupo, nome in nomes.items():
        linhas = [c for c in lista["compras"] if c["grupo"] == grupo and not c.get("no_alto")]
        if linhas:
            blocos += bloco(grupo, f'{nome} ({visual.numero_br(lista["quantas"][grupo])})', linhas)
    nova = f'<a class="br-button primary" href="{_e(base)}/pedido">Novo pedido</a>'
    if not blocos and lista["todas"]:
        uma = lista["todas"] == 1
        blocos = visual.estado_vazio("Nenhuma compra com estes filtros.", f"Tire um filtro, ou limpe todos para ver {'a compra' if uma else 'as ' + visual.numero_br(lista['todas']) + ' compras'} de novo.",
                                     f'<a class="br-button primary" href="{_e(base)}{LISTA}">Limpar filtros</a>')
    elif not blocos:
        blocos = visual.estado_vazio("Nenhuma compra em andamento.", "Toda compra começa no botão Novo pedido.", nova)
    paginas = visual.rodape_da_lista(lista["total"], lista["pagina"], lista["por"],
                                     lambda n: f"{base}{LISTA}?" + urlencode({**{k: v for k, v in p.items() if v}, **({"alto": alto} if alto else {}), "pagina": n}), "Páginas de compras")
    os_avisos = avisos.bloco(lista.get("avisos", []), lista.get("espera"), **_dos_avisos(base))
    feito = AVISOS.get(consulta.get("feito", ""), "")
    corpo = (f'{visual.aviso_certo(feito, tira="feito") if aberta and feito else visual.aviso_certo("Pedido cancelado.", tira="feito") if consulta.get("feito") == "cancelou" else ""}{visual.faixa_de_erro(erro) if erro else ""}'
             f'<div class="titulo-pagina"><h1>Compras</h1>{nova}</div><p class="sub">Todas as compras em andamento.</p>{os_avisos}{filtros}{PELA_METADE.format(base=_e(base))}{blocos}{paginas}')
    return visual.pagina_com_casca("Compras", corpo, base=base, cascata=cascata, ativo="compras")


def _dos_avisos(base: str) -> dict[str, Any]:
    return {"abre": lambda c: continua_em(base, c["id"], c["situacao"], c.get("completar", False)), "etiqueta": etiqueta, "e": _e}


def _na_lista(cascata: dict, compra: dict) -> dict:
    return onde_parou.na_lista(compra, cascata["usuario"], prazo=compra["campos"].get(etapas.situar(compra)["etapa"], {}).get("prazo"), desde=compra["desde"])


def continuar_a_compra(base: str, cascata: dict, compra: dict) -> str:
    """Para onde leva o Continuar a compra da página do pedido: o mesmo lugar do botão da lista. A compra que está com outra pessoa, e a que só espera pelo próprio pedido, abrem na página da compra."""
    c, numero = _na_lista(cascata, compra), compra["processo"]["id"]
    da_compra = endereco(base, COMPRA, numero, de="compras")
    destino = continua_em(base, numero, c["situacao"], c.get("completar", False)) if c["grupo"] == "minhas" else da_compra
    return da_compra if destino == pagina_do_pedido(base, compra) else destino


def painel_da_compra(base: str, cascata: dict, compra: dict, nome: str, preenchendo: str = "", digitado: dict[str, str] | None = None) -> str:
    """O que um dos três botões abre embaixo da compra, na própria lista."""
    numero, s = compra["processo"]["id"], etapas.situar(compra)
    dentro = (_quadro_das_etapas(base, cascata, compra, s, preenchendo, digitado or {}) if nome == "etapas" else _lista_do_historico(compra) if nome == "historico" else _documentos(base, cascata, compra, s))
    return (f'<div class="painel da-compra" id="painel-{nome}-{numero}" role="region" aria-label="{PAINEIS[nome]} de {_e(onde_parou.nome(compra))}">{dentro}'
            f'<p class="fecha-o-painel"><a class="br-button small" href="{_e(base)}{LISTA}#compra-{numero}" data-fecha-o-painel>Fechar</a></p></div>')


def o_que_mudou_na_lista(base: str, cascata: dict, compra: dict, etapa: str, digitado: dict[str, str] | None = None, erro: str = "") -> dict[str, str]:
    """O que o compra.js troca na lista depois de gravar, sem ler as outras compras: a etapa, a frase da compra e o aviso dela no alto. Sem nada a avisar, a compra que ainda espera pela pessoa
    volta para a frase da espera."""
    c = _na_lista(cascata, compra)
    do_alto, ajuda = avisos.da_lista([c]), _dos_avisos(base)
    return {"etapa": _as_etapas(base, cascata, compra, etapas.situar(compra), etapa if erro else "", digitado or {}, erro)[etapa], "falta": _falta_na_linha(c),
            "no_alto": avisos.linha(do_alto["avisos"][0], **ajuda) if do_alto["avisos"] else avisos.da_espera(do_alto["espera"], abre=ajuda["abre"], e=ajuda["e"]) if do_alto["espera"] else ""}


# ---------------------------------------------------------------------------------------------------------
# A página da compra.

def _caixa(titulo: str, texto: str, acao: str = "") -> str:
    return f'<section class="proximo" id="responder" aria-labelledby="h-prox"><div><h2 id="h-prox">{_e(titulo)}</h2><p>{_e(texto)}</p></div><div class="acoes-linha">{acao}</div></section>'


O_QUE_E = {"estudo-tecnico": "É o documento que explica por que comprar. O sistema escreve a partir do pedido e do modelo escolhido.",
           "termo-de-referencia": "É o documento que descreve a compra, já com o valor da pesquisa de preços.",
           "requisicao": "É o pedido formal, com os itens, o valor e de onde sai o dinheiro.",
           "edital": "São as regras da disputa e o rascunho do contrato. O sistema escreve os dois juntos, a partir do termo de referência."}


def _proximo_passo(base: str, cascata: dict, compra: dict, s: dict, minha: bool) -> str:
    """A caixa que diz o que fazer agora. Quem não está com a vez lê com quem a compra está e o que vai acontecer."""
    etapa, momento, numero = s["etapa"], s["momento"], compra["processo"]["id"]
    setor = nome_da_vez(compra, s)
    if momento == etapas.CANCELADA:
        c = compra["cancelada"]
        return _caixa(s["falta"], f'{quem_fez(compra, c["usuario_id"])} cancelou, {quando(c["gravado_em"])}. Os documentos ficam guardados, e nada muda mais aqui.', botao("Novo pedido", f"{_e(base)}/pedido"))
    if momento == "pronto":
        return _caixa(s["falta"], "O parecer e a autorização já saíram, e os números estão gravados. O setor de compras põe os documentos no SEI." if formas.sem_disputa(formas.gravada(compra)) else "O parecer e a autorização já saíram, e os números estão no edital. O setor de compras o põe na plataforma da disputa e no SEI.",
                      botao("Abrir o Pronto para publicar", endereco(base, PUBLICAR, numero, de="compra"), True))
    if not minha:
        frases = {etapas.NO_PEDIDO: "Ela ainda está preenchendo o pedido.", "escolher": "Ela escolhe a compra que serve de modelo para os documentos.", etapas.TROCAR_A_FORMA: f'{s["falta"]} {s["motivo"] or ""}', "escrever": f'O próximo passo dela é mandar escrever {etapas.O_QUE_SE_ESCREVE.get(etapa, "")}.',
                  "justificativa": "O sistema preparou o texto com os dados da compra. A resposta aparece aqui.", "justificar": s["falta"] + (f' Motivo: {s["motivo"]}' if s["motivo"] else ""),
                  "escrevendo": s["falta"], etapas.FORA_DO_SISTEMA: s["falta"], "aprovar": "Quando a aprovação ou a devolução for feita, ela aparece aqui.", "corrigir": f'{s["falta"]} Motivo: {s["motivo"]}',
                  "orcamento": f"Agora a CCOAF diz se há dinheiro. {AS_APROVACOES['orcamento'][1]}", "juridico": "Agora o jurídico lê o edital e dá o parecer. A resposta aparece aqui.",
                  "ressalvas": "Ele confere se as correções atendem ao parecer do jurídico.", "ordenador": "O ordenador de despesas da secretaria que pediu atesta as correções. O texto para assinar está nas liberações.",
                  "autoridade": "O parecer já saiu. Agora a autoridade decide se a disputa pode abrir.", "numeros": "As três liberações saíram. Ele preenche o que a última etapa pede."}
        ver = etapas.DOCUMENTOS.get(etapa)
        abre = botao("Ver o documento", pagina_do_documento(base, compra, ver[0], "compra")) if ver and momento != etapas.FORA_DO_SISTEMA and (ver[0] in compra["documentos"] or momento == "justificativa") else botao("Ver as liberações", endereco(base, LIBERACOES, numero, de="compra")) if momento == "ordenador" else ""
        return _caixa(f"A compra está com {setor}.", frases.get(momento, s["falta"]), abre)
    if momento == etapas.NO_PEDIDO:
        return _caixa(s["falta"], "O pedido está salvo. Preencha o que falta nele, e a compra segue.", botao(CONTINUAR, pagina_do_pedido(base, compra), True))
    if momento == "escolher":
        return _escolher_o_modelo(base, cascata, compra, s)
    if momento == "completar":
        return _caixa(s["falta"], "Na emergência a compra não tem estudo técnico. Com o motivo confirmado, ela segue direto para os preços.", botao(CONTINUAR, endereco(base, "/completar", numero), True))
    if momento == "justificar":
        return _justificar(base, cascata, compra, s)
    if etapa == "pesquisa-de-precos":
        return _caixa("O próximo passo é a pesquisa de preços." if momento != "corrigir" else "A pesquisa de preços voltou para corrigir.",
                      f'Motivo: {s["motivo"]}' if momento == "corrigir" else "O sistema junta os preços de cada item. Você confere e envia ao setor de compras, que fecha o valor.",
                      botao(CONTINUAR, endereco(base, PRECOS, numero, de="compra"), True))
    if momento in AS_APROVACOES:
        return _caixa(s["falta"], AS_APROVACOES[momento][1], botao(CONTINUAR, endereco(base, LIBERACOES, numero, de="compra"), True))
    if momento == "numeros":
        return _caixa(f"As três liberações saíram. {regras_da_publicacao.o_que_falta(compra)}", "O número do processo e o do SEI. Com eles, a compra fica pronta para publicar." if formas.sem_disputa(formas.gravada(compra)) else "Os números são o do edital, o do processo, o do pregão e o do SEI. Com tudo preenchido, o edital fica pronto para publicar.",
                      botao(CONTINUAR, endereco(base, PUBLICAR, numero, de="compra"), True))
    if momento == etapas.TROCAR_A_FORMA:
        return _caixa(s["falta"], s["motivo"] or "")
    destino = pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], "compra")
    if momento == "escrever":
        return _caixa(f'O próximo passo é {etapas.O_QUE_SE_ESCREVE[etapa]}.', O_QUE_E[etapa], botao(CONTINUAR, destino, True))
    fora = etapas.devolvida_por_quem_libera(compra)
    dita = RESPOSTAS_DE_FORA.get((fora or {}).get("resposta") or "", "") if momento == "corrigir" else ""
    return _caixa(f"{dita[0].upper()}{dita[1:]}. {s['falta']}" if dita else s["falta"], f'Motivo: {s["motivo"]}' if momento == "corrigir" else "A escrita continua mesmo com esta página fechada." if momento == "escrevendo" else "Você pode corrigir qualquer parte antes.",
                  botao(CONTINUAR, destino, True))


def _escolher_o_modelo(base: str, cascata: dict, compra: dict, s: dict, escolhida: str = "") -> str:
    """As três compras parecidas aqui mesmo, com a melhor já escolhida, para quem não as confirmou no Complete o pedido (contato/modelo_em_tres.py). O botão leva direto ao passo seguinte."""
    from contato import modelo_em_tres  # aqui dentro, porque a página das compras parecidas abre este arquivo
    return (f'<section class="aprovar" id="responder" aria-labelledby="h-prox"><h2 id="h-prox">{_e(s["falta"])}</h2><p>O sistema escreve os documentos a partir dela.</p>'
            f'<form class="filtros completar" method="post" action="{_e(base)}{COMPRA}" autocomplete="off">{escondidos(cascata, compra, "", acao="escolher_o_modelo")}'
            f'{modelo_em_tres.lugar(base, compra["processo"]["id"], escolhida=escolhida, obriga=True)}<div class="acoes"><button class="br-button primary" type="submit" data-com-as-tres hidden>Continuar</button>'
            f'<noscript><a class="br-button primary" href="{endereco(base, MODELO, compra["processo"]["id"], de="compra")}">Escolher o modelo</a></noscript></div></form></section>')


def _justificar(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A secretaria diz por que a compra não precisa de estudo, ou manda escrever um. Na licitação e na compra por ata só cabe o estudo."""
    from contato import tela_das_intencoes  # ela abre este arquivo
    escrever = botao("Escrever o estudo técnico", pagina_do_documento(base, compra, "estudo_tecnico", "compra"), not (direta := formas.pula_o_estudo(formas.gravada(compra))))
    motivo = f'<p>Motivo: {_e(s["motivo"])}</p>' if s["motivo"] else ""
    confira = ""
    if compra.get("porque_de_antes"):
        confira = f'<p class="ajuda" data-confira-o-texto="porque">{CONFIRA_O_TEXTO}</p>'          # Mandar para aprovação é o clique que confirma
    if not direta:
        return f'<section class="proximo" id="responder" aria-labelledby="h-prox"><div><h2 id="h-prox">{_e(s["falta"])}</h2>{motivo}</div><div class="acoes-linha">{escrever}</div></section>'
    return (f'<section class="aprovar" id="responder" aria-labelledby="h-prox"><h2 id="h-prox">{_e(s["falta"])}</h2>{motivo}'
            f'<form method="post" action="{_e(base)}{COMPRA}"{guarda("justificar", da_vez(compra))}>{escondidos(cascata, compra, "", acao="justificar")}<div class="br-textarea"><label for="porque">Por que esta compra não precisa de um estudo técnico?</label>'
            f'<textarea id="porque" name="porque" rows="3" maxlength="{dispensado.TAMANHO_DO_PORQUE[1]}" required data-falta="{dispensado.FALTA_O_PORQUE}">{_e(dispensado.porque_da_pessoa(compra))}</textarea>{confira}</div>'
            f'<div class="acoes-linha"><button class="br-button primary" type="submit"{tela_das_intencoes.pergunta_do_envio(compra)}>Mandar para aprovação</button>{escrever}</div></form></section>')


QUEM_DECIDE = "O sistema só achou o estudo da mesma secretaria e do mesmo item. Quem decide se ele atende por inteiro a este pedido é você, que aprova o estudo."


def responder_a_justificativa(base: str, cascata: dict, compra: dict, *, rota: str, devolvendo: bool, de: str = "", so_os_botoes: bool = False, **campos: Any) -> str:
    """Quem aprova o estudo aprova a justificativa de seguir sem um novo, com o texto inteiro à vista e num clique. No estudo de uma compra anterior, o caminho para ele e a conta da quantidade
    vêm antes, e quem decide que ele atende por inteiro é essa pessoa."""
    s, numero, titulo, antes = etapas.situar(compra), compra["processo"]["id"], "A compra pode seguir sem estudo técnico?", ""
    if dispensado.chave(compra):
        from contato.tela_do_documento import o_estudo_apontado  # aqui dentro, porque ele abre este arquivo
        titulo, antes = "O estudo de uma compra anterior serve para esta?", f"<p>{QUEM_DECIDE}</p>" + ("" if so_os_botoes else o_estudo_apontado(compra))
    abre = endereco(base, rota, numero, devolver=1, **{k: v for k, v in campos.items() if k == "tipo"}) + "#responder"
    sim = "Confirmar que serve e aprovar" if dispensado.chave(compra) else "Aprovar"
    responde = botoes_de_responder(base, cascata, compra, rota=rota, de=de, por=s["vez"], sim=sim, abre_devolver=abre, **campos)
    impede = formas.por_que_nao_aprova(compra) if dispensado.motivo_confirmado(compra) else ""
    if not dispensado.motivo_confirmado(compra):
        responde = f'<p class="quieto">{dispensado.FALTA_O_MOTIVO}</p><a class="br-button secondary" href="{abre}" data-abre="devolver">Devolver com o motivo</a>'
    elif impede:          # o botão acende sozinho quando o valor sai (trocaOQueMudou, no compra.js)
        responde = (f'<button class="br-button primary" type="button" disabled aria-describedby="por-que-nao-aprova">{icone("check")}<span>{sim}</span></button>'
                    f'<a class="br-button secondary" href="{abre}" data-abre="devolver">Devolver com o motivo</a>')
    texto = "" if so_os_botoes else "".join(f"<p>{_e(p)}</p>" for p in dispensado.justificativa(compra).split("\n\n"))
    texto += f'<p id="por-que-nao-aprova"><strong>{impede}</strong></p>' if impede else ""
    if not impede and (faltam := formas.dispensa_sem_preco(compra)):          # o preço só se põe na etapa seguinte, e por isso a aprovação não espera por ele
        texto += f"<p>{_e(formas.dito_sem_preco(faltam))}. Ele entra na etapa seguinte, e o PDF só sai depois.</p>"
    return (f'<section class="aprovar" id="responder" aria-labelledby="h-resp"><h2 id="h-resp">{"A sua resposta" if so_os_botoes else titulo}</h2>{antes}{texto}<div class="acoes-linha">{responde}</div>'
            + formulario_de_devolver(base, cascata, compra, rota=rota, de=de, por=s["vez"], aberto=devolvendo, para_quem="à secretaria", **campos) + "</section>")


def _responder(base: str, cascata: dict, compra: dict, s: dict, devolvendo: bool) -> str:
    """Só para quem está com a vez de responder: o servidor nomeado para aprovar o documento, ou o setor de compras."""
    if s["momento"] == "justificativa":
        return responder_a_justificativa(base, cascata, compra, rota=COMPRA, devolvendo=devolvendo)
    etapa, numero = s["etapa"], compra["processo"]["id"]
    abre_devolver = endereco(base, COMPRA, numero, devolver=1) + "#responder"
    enviado = next(a for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["acao"] == "enviou")
    precos = etapa == "pesquisa-de-precos"
    oque = "a pesquisa de preços" if precos else etapas.O_QUE_SE_ESCREVE[etapa]
    faltas = 0 if precos else sum((compra["documentos"].get(t) or {"faltas": 0})["faltas"] for t in etapas.DOCUMENTOS[etapa])
    # a requisição repete o mesmo dado em duas partes, e quantos dados diferentes são só a página dela sabe, com a lista
    falta = "" if not faltas else " Há dado que só a prefeitura sabe por preencher, marcado no texto." if etapa == "requisicao" else f' {"Falta 1 dado" if faltas == 1 else f"Faltam {faltas} dados"} que só a prefeitura sabe, e {"ele está marcado" if faltas == 1 else "eles estão marcados"} no texto.'
    destino = endereco(base, PRECOS, numero, de="compra") if precos else pagina_do_documento(base, compra, etapas.DOCUMENTOS[etapa][0], "compra")
    responde = botao("Conferir e fechar o valor", destino, True) if precos else (
        botoes_de_responder(base, cascata, compra, rota=COMPRA, de="", por=s["vez"], sim="Aprovar", abre_devolver=abre_devolver) + botao(f"Ler {oque}", destino))
    return (f'<section class="aprovar" id="responder" aria-labelledby="h-resp"><h2 id="h-resp">{_e(oque[0].upper() + oque[1:])} espera a sua resposta</h2>'
            f'<p>Enviado por {_e(quem_fez(compra, enviado["usuario_id"], True))}, {quando(enviado["feito_em"])}.{falta}</p><div class="acoes-linha">{responde}</div>'
            + ("" if precos else formulario_de_devolver(base, cascata, compra, rota=COMPRA, de="", por=s["vez"], aberto=devolvendo, para_quem="à secretaria")) + "</section>")


def ao_salvar(compra: dict, digitado: dict[str, str]) -> str:
    """A linha que ela tinha na tela volta junto do que ela escreveu (compra_em_andamento.anotar). Fica depois das caixas, porque o cursor vai para o primeiro campo. O envio recusado continua com a de antes."""
    return f'<input type="text" hidden name="sobre" value="{_e(digitado.get("sobre", "0") if digitado else compra.get("sobre", 0))}">'


def _erro_do_campo(digitado: dict[str, str], campo: str) -> str:
    frase = digitado.get(f"errado_{campo}", "")
    return f' data-ui-erro="{_e(frase)}"' if frase else ""


def _as_etapas(base: str, cascata: dict, compra: dict, s: dict, preenchendo: str, digitado: dict[str, str], erro: str = "") -> dict[str, str]:
    """{etapa: a linha dela}, com a situação, com quem está, o responsável e o prazo. A pessoa preenche os dois aqui mesmo. `digitado` é o envio que foi recusado, e volta na etapa dele. O número da
    compra vai em todo id, porque a lista pode ter o painel de várias aberto."""
    numero, linhas, minha = compra["processo"]["id"], {}, etapas.e_a_vez_de(cascata["usuario"], compra, s)
    por_etapa = {"pronto" if a["etapa"] == etapas.PARA_O_BANCO["pronto"] else a["etapa"]: a for a in compra["andamentos"] if a["acao"] in ("aprovou", "enviou")}
    # na etapa que já acabou, o campo que ninguém preencheu some
    dito_ou = lambda rotulo, valor, vazio, feita: "" if feita and not valor else f"<small>{rotulo}</small>{_e(valor) or f'<em>{vazio}</em>'}"
    for n, (slug, nome) in enumerate(etapas.ETAPAS, 1):
        desta = f"{numero}-{slug}"
        campos, feita, da_vez = compra["campos"].get(slug, {}), n < s["numero"] or s["momento"] == "pronto", n == s["numero"] and s["momento"] != "pronto"
        verde = feita and not (slug == "pedido" and falta_no_pedido.falta(compra))          # o pedido só fica verde completo (Ramon, 02/01/2027)
        if slug == "pedido":
            situacao = s["falta"] if da_vez else falta_no_pedido.seguiu_sem(falta_no_pedido.falta(compra)) if not verde else f'Feito {quando(compra["processo"]["criado_em"])}'
        elif slug == "modelo" and feita and compra["modelo"]:
            situacao = f'Feito {quando(compra["modelo"]["escolhida_em"])}'
        elif slug == "modelo" and s["momento"] == etapas.DA_ENGENHARIA:
            situacao = "Não se usa na obra"
        elif slug == dispensado.ETAPA and feita and dispensado.dispensavel(compra):
            situacao = "Dispensado na emergência"
        elif slug == dispensado.ETAPA and feita and dispensado.sem_estudo_novo(compra) and dispensado.chave(compra):
            situacao = f'O de uma compra anterior, aprovado {quando(por_etapa[slug]["feito_em"])}'
        elif slug == dispensado.ETAPA and feita and dispensado.sem_estudo_novo(compra):
            situacao = f'A justificativa foi aprovada {quando(por_etapa[slug]["feito_em"])}'
        elif feita:
            situacao = f'Feito {quando(por_etapa[slug]["feito_em"])}' if slug in por_etapa else "Feito"
        else:
            situacao = onde_parou.o_que_falta(compra, s) if da_vez else "Ainda não começou"
        dono = "O setor de compras" if slug in ("edital", "aprovacoes", "pronto") else "A secretaria"
        if da_vez:
            dono = "Você" if minha else nome_da_vez(compra, s)
            dono = "Ninguém" if compra.get("cancelada") else dono[0].upper() + dono[1:]
        dia_do_prazo = avisos.dia(campos.get("prazo"))      # o que está gravado e não é um dia não vira prazo
        prazo = dia_do_prazo.isoformat() if dia_do_prazo else ""
        atrasado = da_vez and minha and avisos.atraso(prazo)
        dito = f'{visual.data_br(dia_do_prazo)}{" (passou)" if atrasado else ""}' if dia_do_prazo else ""
        aberto = preenchendo == slug
        dela = digitado if aberto else {}
        # a etapa que já acabou não tem mais o que preencher, e o nome que está no documento aprovado não muda: o servidor recusa os dois (compra_em_andamento.anotar)
        quem_pede = campos.get(f"{falta_no_pedido.QUEM_PEDE}_nome") if slug == "pedido" else ""          # escolhido na página do pedido, e é lá que ele muda
        campos = {**campos, "responsavel": quem_pede} if quem_pede else campos
        fixo = bool(quem_pede) or "responsavel" in etapas.o_que_ja_nao_muda(compra, slug)
        tem, quais = bool(prazo or not fixo and campos.get("responsavel")), "o prazo" if fixo else "o responsável e o prazo"
        muda = (f'<a class="br-button secondary small" href="{endereco_do_painel(base, numero, "etapas", slug)}" data-abre="campos-{desta}" aria-label="{"Mudar" if tem else "Preencher"} {quais} de {_e(nome)}">'
                f'{"Mudar" if tem else "Preencher"}</a>') if not feita and not compra.get("cancelada") else ""
        if slug == "pedido" and feita and not verde and se_preenchem_no_pedido(cascata, compra):
            muda = completar_o_pedido(base, compra)
        formulario = (f'<form class="campos-da-etapa" id="campos-{desta}" method="post" action="{endereco(base, COMPRA, numero, preencher=slug)}" autocomplete="off" {visual.FICA_NA_PAGINA}{"" if aberto else " hidden"}>'
                      f'{escondidos(cascata, compra, "", acao="anotar", etapa=slug)}{visual.faixa_de_erro(erro) if aberto and erro else ""}'
                      + ("" if fixo else f'<div class="br-input"><label for="resp-{desta}">Responsável</label><input id="resp-{desta}" name="responsavel" type="text" maxlength="120" list="nomes-{numero}" value="{_e(dela.get("responsavel", campos.get("responsavel", "")))}" autocomplete="off"{_erro_do_campo(dela, "responsavel")}></div>') +
                      f'{visual._campo_data(f"prazo-{desta}", "prazo", "Prazo", prazo, dela.get("prazo"), dela.get("errado_prazo", ""))}{ao_salvar(compra, dela)}<div class="acoes-linha"><button class="br-button primary small" type="submit">Salvar</button>'
                      f'<button class="br-button secondary small" type="button" data-fecha="campos-{desta}">Cancelar</button></div></form>') if not feita and not compra.get("cancelada") else ""
        linhas[slug] = (f'<li id="etapa-{desta}" class="{"feita" if verde else "agora" if da_vez else "depois"}"><i>{icone("check") if verde else n}</i><strong>{_e(nome)}</strong><span class="sit">{_e(situacao)}</span>'
                   f'<span class="dono">{"" if feita else "<small>Com quem</small>" + _e(dono)}</span><span class="resp">{dito_ou("Responsável", campos.get("responsavel", ""), "Sem nome", feita)}</span>'
                   f'<span class="prazo{" passou" if atrasado else ""}">{dito_ou("Prazo", dito, "Sem prazo", feita)}</span><span class="muda">{muda}</span>{formulario}</li>')
    return linhas


def _quadro_das_etapas(base: str, cascata: dict, compra: dict, s: dict, preenchendo: str, digitado: dict[str, str]) -> str:
    nomes = sorted({p["nome"] for p in compra["pessoas"].values()} | {cascata["usuario"]["nome"]})
    opcoes = "".join(f'<option value="{_e(x)}"></option>' for x in nomes)
    return f'<ol class="lista-etapas">{"".join(_as_etapas(base, cascata, compra, s, preenchendo, digitado).values())}</ol><datalist id="nomes-{compra["processo"]["id"]}">{opcoes}</datalist>'


def _documentos(base: str, cascata: dict, compra: dict, s: dict) -> str:
    de, numero, linhas = "documentos", compra["processo"]["id"], ""

    def linha(nome: str, estado: str, detalhe: str, destino: str | None) -> str:
        abre = f'<a class="br-button secondary small" href="{destino}">Abrir</a>' if destino else '<button class="br-button secondary small" type="button" disabled>Abrir</button>'
        return f"<li><div><strong>{_e(nome)}</strong><p>{_e(detalhe)}</p></div><div class='acoes-linha'>{estado}{abre}</div></li>"

    linhas += linha("Documento do pedido", etiqueta("mudo", "", "Falta preencher") if falta_no_pedido.falta(compra) else etiqueta("ok", "check", "Pronto"), f'Saiu do pedido, {quando(compra["processo"]["criado_em"])}.', pagina_do_documento(base, compra, "pedido", de))
    from contato import tela_da_obra  # ela abre este arquivo
    if compra.get("de_obra"):
        linhas += tela_da_obra.linha_do_documento(base, compra)
    de_onde = {"estudo_tecnico": "Sai do pedido e do modelo escolhido.", "termo_de_referencia": "Sai do estudo técnico e da pesquisa de preços.", "requisicao": "Sai do termo de referência.",
               "edital": "Sai do termo de referência.", "minuta_do_contrato": "Sai do termo de referência, junto com o edital."}
    for tipo, etapa in etapas.ETAPA_DO_DOCUMENTO.items():
        d, estado = compra["documentos"].get(tipo), etapas.estado_do_documento(compra, tipo)
        if estado == "de_antes":
            detalhe = "Quem aprova confirmou que o estudo de uma compra anterior serve para esta."
        elif estado == "dispensavel":
            detalhe = "Na emergência o decreto dispensa o estudo, e ninguém precisa aprovar isso. O motivo vai na requisição."
        elif estado == "sem_estudo":
            detalhe = f'A compra segue sem ele, com a justificativa aprovada.{" O que já foi escrito dele fica guardado." if d else ""}'
        elif tipo == "estudo_tecnico" and dispensado.no_lugar_do_estudo(compra):
            detalhe = "No lugar dele há uma justificativa, e quem aprova ainda vai responder." if estado == "enviado" else "Falta dizer por que esta compra não precisa dele."
        elif d is None or "nao" in (d["estado"], estado):
            detalhe = "Vem depois do projeto e da planilha da engenharia." if s["momento"] == etapas.DA_ENGENHARIA else de_onde[tipo] if obra.o_sistema_escreve(compra, tipo) else etapas.feito_fora(compra, etapa)
        elif d["estado"] == "escrevendo":
            detalhe = f'{d["prontas"]} de {d["partes"]} partes prontas.' if d["partes"] else "O sistema está separando as partes."
        else:
            resposta = next((a for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["por"] in (etapas.SECRETARIA, etapas.COMPRAS, etapas.APROVADOR)), None)
            ditos = {"enviado": "Enviado", "aprovado": "Aprovado", "devolvido": "Devolvido"}
            detalhe = (f'{ditos[estado]} por {quem_fez(compra, resposta["usuario_id"], resposta["por"] == etapas.SECRETARIA)}, {quando(resposta["feito_em"])}.' if estado in ditos and resposta
                       else f'Escrito {quando(d["terminou_em"])}.')
            if d["corrigidas"]:
                detalhe += f' {d["corrigidas"]} {"parte corrigida" if d["corrigidas"] == 1 else "partes corrigidas"} à mão.'
        linhas += linha(etapas.nome_do_documento(compra, tipo), etiqueta_do_estado(estado), detalhe, pagina_do_documento(base, compra, tipo, de) if d and "nao" not in (d["estado"], estado) or estado in ("de_antes", "sem_estudo", "dispensavel") or tipo == "estudo_tecnico" and dispensado.no_lugar_do_estudo(compra) else None)
        if tipo == "estudo_tecnico":            # na ordem das etapas
            aberta = s["numero"] >= etapas.ORDEM["pesquisa-de-precos"] + 1
            precos = compra["precos"] if aberta else None
            fechada = s["numero"] > etapas.ORDEM["pesquisa-de-precos"] + 1
            valor = "O valor vem da planilha da engenharia." if compra.get("de_obra") and obra.valor(compra) is not None else f"{formas.dito_sem_preco(faltam)}." if precos and (faltam := formas.sem_preco(compra)) else f'Valor da compra: {visual.reais(visual.Decimal(str(precos["total"])))}.' if precos and precos.get("total") is not None else "O valor da compra sai daqui." if s["momento"] != etapas.DA_ENGENHARIA else "O valor vem da planilha da engenharia."
            linhas += linha("Pesquisa de preços", etiqueta("ok", "check", "Fechada") if fechada else etiqueta("info", "clock", "Aberta") if aberta else etiqueta_do_estado("nao"), valor,
                            endereco(base, PRECOS, numero, de=de) if aberta else None)
    from contato import baixar_documentos  # aqui dentro, porque ele abre este arquivo
    return f'<ul class="documentos-da-compra">{linhas}</ul>{baixar_documentos.bloco_de_baixar(base, compra, de, cascata)}'


def numero_do_sei(base: str, cascata: dict, compra: dict, de: str, digitado: dict[str, str]) -> str:
    """O número do processo no SEI, pedido na página da requisição, sem obrigar. Ele entra no texto dela e no PDF, e só o Pronto para publicar o exige (Ramon, 02/01/2027, ponto 73.11)."""
    numero = digitado.get("processo_no_sei", compra["campos"].get("pedido", {}).get("processo_no_sei", ""))
    return (f'<section class="bloco" id="sei" aria-labelledby="h-sei"><h2 id="h-sei">Número do processo no SEI</h2><form class="campos-da-etapa" method="post" action="{_e(base)}{DOCUMENTO}" autocomplete="off"{guarda("sei", da_vez(compra))}>'
            f'{escondidos(cascata, compra, de, acao="anotar_o_sei", tipo="requisicao", etapa="pedido")}<div class="br-input"><label for="c-sei">Número, se você já tiver</label>'
            f'<input id="c-sei" name="processo_no_sei" type="text" maxlength="60" value="{_e(numero)}" autocomplete="off" aria-describedby="ajuda-do-sei"{_erro_do_campo(digitado, "processo_no_sei")}>'
            '<p class="ajuda" id="ajuda-do-sei">Não é obrigatório agora. O SEI é o sistema de processos da prefeitura. Salvo aqui, o número entra no texto da requisição.</p></div>'
            f'{ao_salvar(compra, digitado)}<div class="acoes-linha"><button class="br-button secondary small" type="submit">Salvar</button></div></form></section>')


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
    # o total mora só aqui nesta página. Enquanto falta o preço de algum item, a soma não é o valor da compra, e não aparece
    valor = formas.valor_da_compra(compra) if s["numero"] > etapas.ORDEM["pesquisa-de-precos"] else None
    total_ = f'<p class="total-da-compra">Valor da compra: <strong>{visual.reais(valor)}</strong></p>' if valor is not None else ""
    etiqueta_ = etiqueta("ok", "check", "Pronto para publicar") if s["momento"] == "pronto" else etiqueta("info", "clock", s["nome"])
    return (f'<section class="area-tabela" aria-labelledby="h-itens"><div class="barra-tabela"><h1 id="h-itens">O que foi pedido ({len(compra["itens"])})</h1>{total_}{etiqueta("mudo", "x", "Cancelado") if compra.get("cancelada") else etiqueta_}</div>'
            f'<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Itens do pedido"><table><thead><tr><th scope="col">Item</th><th scope="col" class="num">Quantidade</th>'
            f'<th scope="col">Unidade</th><th scope="col">Catálogo Federal</th>{COLUNA_DO_VALOR if precos else ""}</tr></thead><tbody>{linhas}</tbody></table></div></div></section>')


# ---- o nome curto da compra que serve de modelo. O nome publicado começa pelo portal, pela modalidade e por "contratação de empresa para", e termina pelo porquê. Aqui fica só o que foi comprado (02/01/2027)
_ANTES_DO_NOME = re.compile(r"""^[\W_]*(?:
      \[[^\]]*\] | \d[ºª]?\s*chamada\b | processo\s+n\b.{0,120}?\bobjeto\b | constitui\s+(?:o\s+)?objeto\s+d[a-z]+\s+(?:contrato\s+de\s+gestão|[a-z]+) | torna-se\s+público\b(?:\s+que)?
    | (?:meio\s+de\s+)?processo\s+de\s+(?:inexigibii?lidade|dispensa)(?:\s+de\s+licitaç[ãa]o)? | (?:sob\s+a|na)\s+forma\s+de\s+adesão | credenciamento\b(?=\s+para\s+(?:a\s+)?contratação) | prestadora\b
    | (?:objeto|trata-se|o?\s*presente\s+(?:dispensa(?:\s+emergencial)?(?:\s+de\s+licitação)?|termo|contrato|processo|licitação|inexigibilidade|contratação)(?:\s+(?:tem|visa)\b(?:,[^,]*,)?)?)\b(?:\s+(?:tem\s+)?(?:por|como)\s+(?:objeto|objetivo|finalidade))?
    | (?:ades[ãa]o\s+)?(?:(?:à|a|á|de)s?\s+)?(?:atas?|arp)\s+de\s+registro\b.{0,420}?(?=\blicenças?\b|\bobjeto\b|\baquisi|\bcontrata|\bfornecimento|\bpresta[çc]|\bloca[çc])
    | (?:dispensa|inexigibilidade|concorr[êe]ncia|preg[ãa]o|chamamento|credenciamento)(?:\s+(?:eletr[ôo]nic[ao]|presencial|p[úu]blic[ao]|emergencial|de\s+licitaç[ãa]o|por\s+valor))*\s*(?:n[º°o.]*\s*)?\d+\s*[/-]\s*\d{2,4}
    | por\s+(?:meio\s+de\s+)?(?:dispensa|inexigibilidade|adesão)(?:\s+eletr[ôo]nica)?(?:\s+de\s+licitaç[ãa]o)?(?:\s+em\s+razão\s+do\s+valor)?\b | via\s+(?:dispensa|inexigibilidade)(?:\s+de\s+licitaç[ãa]o)?\b
    | (?:sistema\s+de\s+)?registros?\s+de\s+preços? | processo\s+(?:licitatório|administrativo|de\s+contratação)\b
    | (?:futur[ao]s?|eventua(?:l|is)|possíve(?:l|is)|parcelad[ao]s?|fracionad[ao]s?|emergencia(?:l|is)|direta|imediat[ao]|exclusiv[ao]|sob\s+demanda|de\s+forma\s+(?:contínua|parcelada|eventual))\b
    | (?:re)?contratação(?:\s+(?:emergencial|direta))?\b | aquisiç(?:ão|ões)\b | compras?\b(?!\s+de\s+ve[íi]culos) | fornecimento\b | prestação\b | execução\b | realização\b | escolha\s+da\s+proposta\s+mais\s+vantajosa\b | seleção\b(?=\s+d[ea]\s+(?:empresa|proposta|melhor))
    | (?:empresas?|pessoas?\s+(?:jurídicas?|físicas?)|firmas?|instituição|entidade)\b(?:\s+(?:especializad[ao]s?|habilitad[ao]s?|qualificad[ao]s?|(?:do|no)\s+ramo|autorizad[ao]s?))?(?:\s+(?:em|n[ao]s?|para|de|com)\b)?
    | especializad[ao]s?\b(?=\s+(?:em|n[ao]s?|para|de)\b) | serviços?(?=\s+(?:de\s+(?:empresa|pessoa|engenharia\s+para|natureza)|continuad|comu[mn]|técnicos?\b(?:\s+(?:especializad|profissiona)[a-zãõéíç]*)?\s+(?:de|para|em)\b|especializad))
    | (?:técnic[ao]s?|comu[mn]s?|continuad[ao]s?|contínu[ao]s?|especializad[ao]s?|profissiona(?:l|is)|essenciais)(?=\s+(?:de|para|em|e|d[ao]s?)\b) | natureza\s+(?:continuada|contínua)
    | visando | objetivando | tendo | destinad[ao]s?\s+à | referente\s+à?s? | bens?\s+(?:de\s+consumo|comuns?)(?=\s*[-–—:,]) | gêneros?\s+alimentícios?(?=\s*[-–—:]) | quantitativos?\s+de
    | \d[\d.,]*\s*(?:\([^)]*\))? (?:\s*(?:unidades?|un|itens|kits?(?=\s+de)|pacotes?|caixas?|sacos?|frascos?|litros?|quilos?|kg)\b(?:\s+d[eo]\b)?)?(?=\s) | \([^)]*\)
    | para | de | do | da | dos | das | a | à | ao | aos | as | às | os? | e/?(?:ou)? | em | na | nas | no | nos | por | com | um | uma | tem | visa | como
    )(?=[\W_]|$)""", re.IGNORECASE | re.VERBOSE)
_DEPOIS_DO_NOME = re.compile(r"""\s*(?:[,;:.]\s*|[-–—]\s+|\(\s*)?\b(?:
      (?:com\s+(?:vistas?|objetivo|finalidade|a\s+finalidade|o\s+objetivo)|a\s+fim|afim|no\s+intuito|em\s+(?:atendimento|conformidade|caráter|regime)|de\s+acordo|conforme|segundo|nos\s+termos|visando|objetivando|destinad[ao]s?|destinando-se
        |para\s+(?:o\s+)?(?:atend|suprir|compor|uso|utilização|fins|ser(?:em)?\b|cumpri|as?\s+(?:secretaria|unidade|rede|demanda|necessidade|manutenção\s+das\s+atividades)|os?\s+(?:município|fundo|centro|bpm|batalhão)|complementar|garantir|abrigar|reposi|todas|todos|diversas|distribui|doação|a?\s*implanta)
        |(?:[àa]s?|aos?)\s+(?:demandas?|necessidades?|atendimento)|(?:incluindo|incluso|inclusive|compreendendo|contemplando|contendo|originári|oriund|pertencent|solicitad|requisitad|especificad|descrit|constantes?|relacionad)
        |(?:por|pelo)\s+(?:um\s+)?(?:período|prazo|meio|dispensa|intermédio|demanda)|sob\s+(?:demanda|a\s+forma|regime|o\s+regime|responsabilidade)|sem\s+(?:dedicação|condutor)|com\s+(?:fornecimento|recursos|entrega|dedicação|capacidade|execução|especificaç)
        |n[oa]s?\s+(?:município|munic[íi]pio|âmbito|secretaria|sede|dependências|quantidades?)|d[oa]\s+(?:município|secretaria|prefeitura|rede\s+(?:sus|municipal))|situad[ao]|localizad[ao]|que\s+|quando\s+|realizad[ao]|lote\s+\d|bem\s+como|utilizad[ao]s?|exigênci|especificaç|especificaco|condições
        |para\s+(?:a\s+)?(?:prestação|realização|fornecimento|execução|aplicação)|visto\s+que|proveniente|decorrente|a\s+ser(?:em)?\b))""", re.IGNORECASE | re.VERBOSE)
_SIGLA = re.compile(r"^(?:[^aeiouáéíóúâêôãõà]{2,5}|sus|ti|epi'?s?|epis?|led|gnss|samu|upa|ubs|aee|caps|cemei|ce?mig|btus?|gps|iptu|apae|pvc|mdf|usb|cnh|cpap|glp|uti|agerh|esri|sebrae|inep|daa?e|vmware|pcd|rpm|bpm|abm|epc)$", re.IGNORECASE)


def _em_minusculas(nome: str) -> str:
    """O nome publicado todo em maiúsculas fica como se escreve uma frase, e a sigla continua sigla."""
    letras = [c for c in nome if c.isalpha()]
    if not letras or sum(c.isupper() for c in letras) < 0.6 * len(letras):
        return nome
    return re.sub(r"[^\W\d_]+(?:'s)?", lambda m: m[0] if _SIGLA.match(m[0]) and m[0].isupper() else m[0].lower(), nome)


def titulo_do_modelo(objeto: str) -> str:
    """O que a compra antiga comprou, em poucas palavras: sai o nome do portal, a modalidade, "Registro de Preços para futura aquisição de" e "contratação de empresa para", no começo, e o porquê, no fim."""
    inteiro = re.sub(r"\((?:s|a|as|os|es)\)", "", " ".join(html.unescape(str(objeto or "")).split()), flags=re.IGNORECASE)
    resto = inteiro
    while (m := _ANTES_DO_NOME.match(resto)) and m.end() < len(resto):
        resto = resto[m.end():]
    resto = re.sub(r"^[\W_]+", "", resto) or re.sub(r"^\s*\[[^\]]*\]\s*-?\s*", "", inteiro)
    fim = next((m.start() for m in _DEPOIS_DO_NOME.finditer(resto) if m.start() >= 8), len(resto))
    resto = re.sub(r"\s*\([^)]{0,80}\)", "", resto[:fim]).rstrip(" ,;:.-–—(/") or resto
    resto = _em_minusculas(resto)
    resto = resto[:1].upper() + resto[1:]
    if len(resto) <= 70:
        return resto
    return resto[:70].rsplit(",", 1)[0] if "," in resto[20:70] else re.sub(r"(?:\s+(?:de|do|da|dos|das|e|em|no|na|para|com|a|o|à|ao|por))+…$", "…", nome_curto(resto, 70))


def _compra_modelo(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A compra que serve de modelo, num bloco só dela. Antes de ela ser escolhida, e na obra, que não usa modelo, o bloco não aparece. Na compra que segue sem modelo, o bloco diz quem escolheu assim,
    e as três parecidas ficam nele, com o botão de escolher, até o estudo começar a ser escrito (contato/modelo_em_tres.py)."""
    from contato import modelo_em_tres  # aqui dentro, porque a página das compras parecidas abre este arquivo
    m = compra["modelo"]
    if m is None or s["momento"] in (etapas.DA_ENGENHARIA, etapas.FORA_DO_SISTEMA):
        return ""
    if modelo_em_tres.ainda_sem(cascata, compra):
        dentro = (f'<form class="filtros completar" method="post" action="{_e(base)}{COMPRA}" autocomplete="off">{escondidos(cascata, compra, "", acao="escolher_o_modelo")}'
                  f'{modelo_em_tres.lugar(base, compra["processo"]["id"], escolhida=modelo_em_tres.SEM)}<div class="acoes"><button class="br-button primary" type="submit" data-com-as-tres hidden>Usar a compra marcada como modelo</button></div></form>')
        return f'<section class="bloco" id="modelo-da-compra" aria-label="Compra que serve de modelo">{dentro}</section>'          # o título já vem com as três
    if m["origem"] == "sem_modelo":
        dentro = f'<p>{_e(modelo_em_tres.por_que_sem(cascata["usuario"]["id"], compra))} O sistema escreve só com o pedido e a lei.</p>'
    else:
        dentro = (f'<p><strong>{_e(titulo_do_modelo(m["objeto"]))}</strong></p><p class="quieto">É uma compra antiga, de {_e(m["orgao"])}. O sistema usa os documentos dela como exemplo.</p>'
                  f'<details><summary>Ver o nome inteiro dela</summary><p>{_e(m["objeto"])}</p></details>')
    return f'<section class="bloco" id="modelo-da-compra" aria-labelledby="h-modelo"><h2 id="h-modelo">Compra que serve de modelo</h2>{dentro}</section>'


CORRIJA_NO_DOCUMENTO = "Algum dado está errado? Corrija no texto do documento, enquanto ele estiver com você."          # só enquanto ainda há documento por corrigir


def _dos_de_antes(compra: dict, assunto: str) -> str:
    """Debaixo do endereço ou do motivo que mudou: cada documento que foi enviado quando o dado era outro, e o que valia."""
    o_que = {"entrega": "o endereço", "motivo": "o motivo"}[assunto]
    return "".join(f'<p class="nao-mudou"><strong>{_e(etapas.nome_do_documento(compra, d["tipo"]))}:</strong> {"já foi aprovado" if d["estado"] == "aprovado" else "está com quem aprova"} e não mudou sozinho. '
                   f'Ele foi enviado quando {o_que} era “{_e(d["antes"])}”.</p>' for d in (compra.get("de_antes") or {}).get(assunto, ()))


def _o_que_completa(base: str, cascata: dict, compra: dict, s: dict) -> str:
    """A entrega, os tamanhos, o plano anual e a verba, como saem nos documentos, e o caminho para confirmar ou mudar enquanto a compra não chegou aos preços."""
    pedido = compra.get("pedido") or {"variacoes": []}
    uns = [("Motivo e prazo", pedido.get("motivo")), ("Onde e quando" if (pedido.get("entrega") or {}).get("servico") else "Entrega", pedido.get("entrega")), *((f"Quantos de cada {v['nome']}", v) for v in pedido["variacoes"]), ("Plano anual de contratações", pedido.get("linha_do_plano")),
           ("Dotação orçamentária", pedido.get("dotacao"))]
    ditos = [(nome, um) for nome, um in uns if um and um["texto"]]
    falta = len(ditos) < 3 or any(not um["confirmado"] for _, um in ditos)
    from contato.tela_do_documento import _linha_do_texto as com_a_falta  # a falta sai pintada, como no documento
    # a verba é um campo só: enquanto a compra está com quem escreve, ela muda aqui, em qualquer etapa
    troca = (f'<a class="troca-a-verba" href="{endereco(base, "/completar", compra["processo"]["id"], so="verba")}">Trocar a verba</a>'
             if s["numero"] > etapas.ORDEM["pesquisa-de-precos"] and etapas.pode_trocar_a_verba(cascata["usuario"], compra) else "")
    # só falta confirmar o que ainda se confirma: o pedido até os preços, e a verba enquanto ela se troca. Depois disso os documentos já foram aprovados com o dado
    no_pedido = s["numero"] <= etapas.ORDEM["pesquisa-de-precos"]
    falta_confirmar = lambda um: not um["confirmado"] and bool(no_pedido or troca and um is pedido.get("dotacao"))  # noqa: E731
    linhas = "".join(f'<dt>{nome}{etiqueta("mudo", "", "Falta confirmar") if falta_confirmar(um) else ""}</dt><dd>{com_a_falta(um["texto"].replace(verba_da_compra.A_CONFIRMAR, "").replace("" if falta_confirmar(um) else verba_da_compra.SEM_O_SIM, ""))}{_se(troca if um is pedido.get("dotacao") else "", " ", "")}{_dos_de_antes(compra, "motivo") if um is pedido.get("motivo") else _dos_de_antes(compra, "entrega") if um is pedido.get("entrega") else ""}</dd>' for nome, um in ditos)
    sem = ", ".join(falta_no_pedido.NOMES[c][0].lower() + falta_no_pedido.NOMES[c][1:] for c in falta_no_pedido.falta(compra))          # o modelo não entra: quem segue sem ele tem o pedido completo
    muda_os_dois = etapas.pode_mudar_o_endereco(cascata["usuario"], compra)
    leva = (f'<p><a class="br-button {"primary" if falta else "secondary"}" href="{endereco(base, "/completar", compra["processo"]["id"])}">{"Completar o pedido" if falta else "Mudar estes dados"}</a></p>'
            if s["numero"] <= etapas.ORDEM["pesquisa-de-precos"] else (f"<p>{troca}</p>" if troca and not any(um is pedido.get("dotacao") for _, um in ditos) else "") + (f'<p class="quieto">{CORRIJA_NO_DOCUMENTO}</p>' if etapas.ainda_ha_o_que_corrigir(cascata["usuario"], compra) else "")
            + (f'<p><a class="br-button secondary" href="{endereco(base, "/completar", compra["processo"]["id"])}">Mudar o endereço ou o motivo</a></p>' if muda_os_dois else "")) if not compra.get("cancelada") else ""
    vazio = '<p class="quieto">O sistema sugere a entrega, os tamanhos e a verba, e você confirma.</p>' if not ditos and no_pedido else f'<p class="quieto">O pedido seguiu sem estes dados: {_e(sem)}.</p>' if not no_pedido and sem else ""
    return f'<section class="bloco" id="completa" aria-labelledby="h-completa"><h2 id="h-completa">O que completa o pedido</h2>{vazio}<dl class="o-que-completa">{linhas}</dl>{leva}</section>'


def _o_que_o_sistema_diz(compra: dict, vale: dict) -> str:
    """Ao lado da forma que a pessoa escolheu, uma frase só: o valor que ainda não saiu, ou a outra forma que o sistema sugere."""
    if formas.espera_o_valor(compra):
        return formas.ESPERA_O_VALOR
    return f'O sistema sugere {formas.FORMAS[vale["sugestao"]][0].lower()}. {vale["porque"]}' if formas.sugere_outra(vale) else ""


def _corrija_o_preco(base: str, compra: dict) -> str:
    """O caminho de quem acha que o valor acima do limite está errado (Ramon, 02/01/2027). Na obra o valor vem da planilha da engenharia, e não dos preços."""
    if not formas.por_que_nao_cabe(compra) or obra.e_de_engenharia(compra):
        return ""
    return f' Se o preço estiver errado, corrija em <a href="{endereco(base, PRECOS, compra["processo"]["id"])}">Preços</a> para poder escolher esta opção.'


def _forma_da_compra(base: str, cascata: dict, compra: dict, aberto: bool, digitado: dict[str, str]) -> str:
    """A forma que vale, de onde ela veio, e o botão de mudar aqui mesmo. Quem não mexe segue com a sugestão, sem clique nenhum."""
    vale, pode = formas.da_compra(compra), etapas.pode_mudar_a_forma(cascata["usuario"], compra)
    escolha, ligada = vale["escolha"], digitado.get("forma") or vale["forma"]
    if escolha:
        de_onde = f'Escolhida por {_e(quem_fez(compra, escolha["usuario_id"], True))}, {quando(escolha["gravado_em"])}.' + (f' {_e(vale["motivo"])}' if vale["motivo"] else "")
        if etapas.situar(compra)["numero"] <= etapas.ORDEM["pesquisa-de-precos"] + 1:          # com o valor fechado, a escolha da pessoa vale sozinha
            de_onde += f' {_e(_o_que_o_sistema_diz(compra, vale))}'
    elif not vale["tem_base"]:
        de_onde = _e(vale["porque"])
    elif vale["forma"] == vale["sugestao"]:
        de_onde = f'Sugestão do sistema. {_e(vale["porque"])}'
    else:                                             # a compra de antes desta mudança, que já passou dos preços
        de_onde = f'O sistema sugere {_e(formas.FORMAS[vale["sugestao"]][0].lower())}. {_e(vale["porque"])}'
    nao_cabe, impede = formas.por_que_nao_cabe(compra), formas.por_que_nao_escolhe(compra)
    apagada = lambda f: f == formas.DISPENSA and bool(impede)  # noqa: E731
    opcoes = "".join(f'<div class="br-radio{" apagada" if apagada(f) else ""}"><input id="forma-{f}" type="radio" name="forma" value="{f}"{" disabled" if apagada(f) else " checked" if f == ligada else ""}><label for="forma-{f}"><strong>{nome}.</strong> {(f"Não pode ser escolhida. {nao_cabe}{_corrija_o_preco(base, compra)}" if nao_cabe else DISPENSA_ESPERA) if apagada(f) else dica}</label></div>'
                     for f, (nome, dica) in formas.formas_de(compra).items())
    formulario = (f'<form class="campos-da-etapa mudar-a-forma" id="campos-forma" method="post" action="{_e(base)}{COMPRA}"{guarda("mudar-a-forma", _forma_confirmada(compra))}{"" if aberto else " hidden"}>{escondidos(cascata, compra, "", acao="mudar_a_forma", visto=formas.vista(compra))}'
                  f'<fieldset><legend>Como esta compra vai ser feita?</legend>{opcoes}</fieldset><div class="br-textarea motivo-da-forma"><label for="motivo-da-forma">O motivo, em uma frase</label>'
                  f'<textarea id="motivo-da-forma" name="motivo_da_forma" rows="2" maxlength="{formas.TAMANHO_DO_MOTIVO}" aria-describedby="ajuda-da-forma">{_e(digitado.get("motivo_da_forma", vale["motivo"]))}</textarea>'
                  '<p class="ajuda" id="ajuda-da-forma">Fornecedor único e emergência precisam do motivo. Na compra por ata, escreva o número dela e o órgão.</p></div>'
                  '<div class="acoes-linha"><button class="br-button primary small" type="submit">Salvar</button><button class="br-button secondary small" type="button" data-fecha="campos-forma">Cancelar</button></div></form>') if pode else ""
    muda = f'<a class="br-button secondary small" href="{endereco(base, COMPRA, compra["processo"]["id"], preencher="forma")}#forma" data-abre="campos-forma" aria-label="Mudar a forma da compra">Mudar</a>' if pode else ""
    return (f'<section class="bloco" id="forma" aria-labelledby="h-forma"><h2 id="h-forma">Forma da compra</h2>{recado("warning", "Esta compra não pode seguir como dispensa por valor.", f"{nao_cabe} Troque a forma.") if nao_cabe and vale["forma"] == formas.DISPENSA else ""}'
            f'<p><strong>{formas.FORMAS[vale["forma"]][0]}</strong> {muda}</p><p class="quieto">{de_onde}</p>{_confira_a_forma(compra) if pode else ""}{formulario}</section>')


def _escolha(nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str, vazia: str, falta: str, apagada: str = "") -> str:
    primeira = "" if atual else f'<option value="" selected>{vazia}</option>'
    ditas = "".join(f'<option value="{v}"{" selected" if v == atual else ""}{" disabled" if v == apagada else ""}>{_e(t)}</option>' for v, t in opcoes)
    return f'<div class="br-select-nativo"><label for="{nome}">{rotulo}</label><select id="{nome}" name="{nome}" required data-ui-nativo data-falta="{falta}">{primeira}{ditas}</select></div>'


def _confirma_antes(cascata: dict, compra: dict, s: dict) -> bool:
    """A compra espera o estudo, e quem está na tela pode dizer a forma e o tipo dela."""
    return (s["etapa"] == dispensado.ETAPA and s["momento"] in ("escrever", etapas.TROCAR_A_FORMA) and not onde_parou.falta_completar(compra, s) and etapas.e_a_vez_de(cascata["usuario"], compra, s)
            and etapas.pode_mudar_a_forma(cascata["usuario"], compra) and etapas.pode_mexer_na_obra(cascata["usuario"], compra))


def estudo_por_confirmar(cascata: dict, compra: dict) -> bool:
    """O estudo ainda não começou, e a forma e o tipo se confirmam na página da compra antes dele. Depois de a pessoa dizer a forma, a página do estudo abre, mesmo sem o estudo começado.
    A dispensa em que o total passou do limite espera outra forma."""
    return (not (compra.get("forma") or {}).get("escolha") or _voltou_pelo_limite(compra)) and _confirma_antes(cascata, compra, etapas.situar(compra))


def _voltou_pelo_limite(compra: dict) -> bool:
    return dispensado.caminho(compra) == dispensado.TROCAR


CONFIRA_O_TEXTO = "O pedido mudou. Confira se este texto ainda está certo."


def confira_o_texto(compra: dict, qual: str, campo: str, texto: Any, em: str = "") -> str:
    """A linha cinza embaixo do texto escrito à mão, depois que o pedido muda. Ela some quando a pessoa mexe no texto ou diz que ele está certo (compra.js). Sem JavaScript o botão não aparece, e a linha some quando o texto muda."""
    troca = troca_do_item.por_conferir(compra, qual, texto, em)
    return f'<p class="ajuda" data-confira-o-texto="{campo}">{CONFIRA_O_TEXTO} <button class="abre" type="button" data-texto-certo="{qual}" data-troca="{troca}">Está certo</button></p>' if troca else ""


def _confira_a_forma(compra: dict) -> str:
    em = next((l["gravado_em"] for l in compra.get("campos_gravados") or () if l["campo"] == formas.MOTIVO), "")
    return confira_o_texto(compra, "forma", "motivo_da_forma", formas.da_compra(compra)["motivo"], em)


def _motivo_da_forma(texto: str, confira: str = "") -> str:
    return (f'<div class="br-textarea motivo-da-forma"><label for="motivo-da-forma">O motivo, em uma frase</label><textarea id="motivo-da-forma" name="motivo_da_forma" rows="2" maxlength="{formas.TAMANHO_DO_MOTIVO}" aria-describedby="ajuda-da-forma">'
            f'{_e(texto)}</textarea>{confira}<p class="ajuda" id="ajuda-da-forma">Fornecedor único e emergência precisam do motivo. Na compra por ata, escreva o número dela e o órgão.</p></div>')


def _forma_confirmada(compra: dict) -> int:
    """A última forma que alguém confirmou: a forma, o tipo e o motivo escritos antes dela não voltam por cima."""
    return ((compra.get("forma") or {}).get("escolha") or {}).get("id") or 0


def _trocar_a_forma(base: str, cascata: dict, compra: dict, digitado: dict[str, str]) -> str:
    """O total passou do limite da dispensa por valor: a pessoa vê os dois valores e escolhe outra forma. A dispensa fica apagada na lista (Decisão 418)."""
    vale, passou = formas.da_compra(compra), formas.acima_do_limite(compra)
    valores = (f'<p>Total da compra: <strong>{visual.reais(passou[0])}</strong>. A dispensa por valor só vai até menos de <strong>{visual.reais(passou[1])}</strong>, e por isso não pode ser escolhida.{_corrija_o_preco(base, compra)}</p>' if passou else "")
    return (f'<section class="aprovar confirma-antes" id="responder" aria-labelledby="h-prox"><h2 id="h-prox">O valor passou do limite da dispensa. Escolha outra forma para a compra</h2>{valores}'
            f'<form class="filtros completar" method="post" action="{_e(base)}{COMPRA}" autocomplete="off"{guarda("forma", _forma_confirmada(compra))}>{escondidos(cascata, compra, "", acao="confirmar_e_escrever", visto=formas.vista(compra))}'
            f'<div>{_lista_das_formas(compra, digitado.get("forma_da_compra") or (vale["sugestao"] if vale["tem_base"] else ""))}'
            f'<p class="quieto">Os preços e o que já foi escrito continuam guardados.</p></div>{_motivo_da_forma(digitado.get("motivo_da_forma", vale["motivo"]), _confira_a_forma(compra))}'
            '<div class="acoes"><button class="br-button primary" type="submit">Confirmar e continuar</button></div></form></section>')


DISPENSA_APAGADA, DISPENSA_ESPERA = "Não pode ser escolhida, porque o total passou do limite.", "Só pode ser escolhida quando o valor da compra sair."


def _lista_das_formas(compra: dict, ligada: str) -> str:
    """A lista das formas, só com o nome. Com o total acima do limite, ou enquanto ele não sai, a dispensa por valor aparece apagada, com o porquê."""
    passou = bool(formas.acima_do_limite(compra))
    apagada = passou or formas.espera_o_valor(compra)
    opcoes = [(f, f"{nome}. {DISPENSA_APAGADA if passou else DISPENSA_ESPERA}" if apagada and f == formas.DISPENSA else nome) for f, (nome, _) in formas.formas_de(compra).items()]          # a apagada nunca fica no campo fechado, onde o texto era cortado
    return _escolha("forma_da_compra", "Forma da compra", opcoes, "" if apagada and ligada == formas.DISPENSA else ligada, "Escolha a forma da compra", "Escolha a forma da compra.", formas.DISPENSA if apagada else "")


def _confirmar_e_escrever(base: str, cascata: dict, compra: dict, digitado: dict[str, str]) -> str:
    """O que a pessoa confirma antes do estudo, num envio só: a forma e o tipo da compra, já com a sugestão quando ela tem base, e o lembrete do que se vê fora daqui (Ramon, 02/01/2027, às 09:01:17)."""
    vale, escolha = formas.da_compra(compra), formas.da_compra(compra)["escolha"]
    ligada = digitado.get("forma_da_compra", escolha["valor"] if escolha else vale["sugestao"] if vale["tem_base"] else "")
    if escolha:
        de_onde = f'Escolhida por {quem_fez(compra, escolha["usuario_id"], True)}, {quando(escolha["gravado_em"])}.' + f" {_o_que_o_sistema_diz(compra, vale)}"
    else:
        de_onde = f'Sugestão do sistema. {vale["porque"]}' if vale["tem_base"] else f'{formas.por_que_sem_valor(compra)}{"" if formas.espera_o_valor(compra) else " Escolha na lista."}'
    if (nao_cabe := formas.por_que_nao_cabe(compra)) and (escolha or not vale["tem_base"]):          # a sugestão com base já diz o valor e o limite
        de_onde = f"{de_onde.strip()} {nao_cabe}"
    dito, tipo = (compra.get("obra") or {}).get("escolha"), digitado.get("tipo_da_compra") or obra.tipo(compra)
    do_tipo = f'Escolhido por {quem_fez(compra, dito["usuario_id"], True)}, {quando(dito["gravado_em"])}.' if dito else "Sugestão do sistema, pelo que foi pedido."
    avisos_ = "".join(f'<p>{_e(p["texto"])} <span class="norma">({_e(p["norma"])})</span></p>' for p in passos_de_fora.lembretes(compra))
    lembra = f'<div class="lembrete-de-fora"><h3>{"Lembrete" if avisos_.count("<p>") == 1 else "Lembretes"}</h3>{avisos_}</div>' if avisos_ else ""
    from contato import tela_das_intencoes  # ela abre este arquivo
    return (f'<section class="aprovar confirma-antes" id="responder" aria-labelledby="h-prox"><h2 id="h-prox">Antes de escrever o estudo técnico, confirme</h2>'
            f'<form class="filtros completar" method="post" action="{_e(base)}{COMPRA}" autocomplete="off"{guarda("forma", _forma_confirmada(compra))}>{escondidos(cascata, compra, "", acao="confirmar_e_escrever", visto=formas.vista(compra))}'
            f'<div>{_lista_das_formas(compra, ligada)}<p class="quieto">{_e(de_onde)}{_corrija_o_preco(base, compra)}</p></div>'
            f'<div>{_escolha("tipo_da_compra", "Tipo", [(obra.COMUM, obra.TIPOS[obra.COMUM][0]), (obra.OBRA, obra.TIPOS[obra.OBRA][0]), (obra.ENGENHARIA, obra.TIPOS[obra.ENGENHARIA][0])], tipo, "Escolha o tipo", "Escolha o tipo da compra.")}<p class="quieto">{_e(do_tipo)}</p></div>'
            f'{_motivo_da_forma(digitado.get("motivo_da_forma", vale["motivo"]), _confira_a_forma(compra))}'
            f'{tela_das_intencoes.no_quadro(compra, digitado.get(tela_das_intencoes.CAMPO))}{lembra}'
            '<p class="quieto segue-sem-estudo">Com esta escolha o sistema não escreve o estudo técnico, e a tela seguinte mostra o próximo passo.</p>'
            '<div class="acoes"><button class="br-button primary" type="submit"><span class="com-estudo">Confirmar e escrever o estudo técnico</span><span class="segue-sem-estudo">Confirmar e seguir sem o estudo técnico</span></button></div></form></section>')


def _confirmar(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> tuple[str, str]:
    """Grava o tipo e a forma e manda escrever o estudo. Volta (o endereço que a página abre, a frase do erro). O que falta é visto antes de gravar, para o tipo não ficar gravado sem a forma."""
    forma, tipo, motivo = campos.get("forma_da_compra", ""), campos.get("tipo_da_compra", ""), campos.get("motivo_da_forma", "")[:formas.TAMANHO_DO_MOTIVO]
    if forma not in formas.FORMAS:
        return "", "Escolha a forma da compra. Nada foi gravado ainda."
    ja_andou, compra = f"{COMPRA}?processo={numero}&feito=andou#conteudo", fonte.compra(usuario_id, numero)
    so_a_forma = compra is not None and _voltou_pelo_limite(compra)          # o tipo já foi confirmado antes, e não está neste quadro
    if tipo not in obra.TIPOS and not so_a_forma:
        return "", "Escolha o tipo da compra. Nada foi gravado ainda."
    if forma in formas.PEDEM_MOTIVO and not formas.motivo_limpo(motivo):
        return "", a_recusa(formas.PEDEM_MOTIVO[forma])
    if compra is None or etapas.situar(compra)["momento"] not in ("escrever", etapas.TROCAR_A_FORMA) or campos.get("visto", "") != formas.vista(compra):
        return ja_andou, ""
    if forma == formas.DISPENSA and (impede := formas.por_que_nao_escolhe(compra)):          # antes de o tipo ser gravado. A gravação recusa de novo
        return "", a_recusa(f"{impede} Escolha outra forma.")
    from contato import tela_das_intencoes  # ela abre este arquivo
    if not so_a_forma and (erro := tela_das_intencoes.gravar(fonte, usuario_id, numero, compra, campos)):          # antes da forma, que pode tirar a compra desta etapa
        return "", erro
    for r in (*([] if so_a_forma else [fonte.mudar_o_tipo(usuario_id, numero, tipo, False)]), fonte.mudar_a_forma(usuario_id, numero, forma, motivo, None)):
        if "recusado" in r:
            return "", a_recusa(r["recusado"])
    s = etapas.situar(fonte.compra(usuario_id, numero))
    if s["etapa"] != dispensado.ETAPA or s["momento"] != "escrever":          # a obra, e a forma que não pede estudo, seguem o caminho delas
        return f"{COMPRA}?processo={numero}&feito=confirmou#conteudo", ""
    from contato import tela_do_documento as documento  # ele abre este arquivo
    if documento.redator_ligado("estudo_tecnico"):
        r = fonte.comecar_documento(usuario_id, numero, "estudo_tecnico", False, None)
        if "recusado" in r:
            return "", a_recusa(r["recusado"])
        if r.get("chamar"):
            documento.chamar_o_redator(fonte, usuario_id, numero, r)
    return f"{DOCUMENTO}?processo={numero}&tipo=estudo_tecnico&de=compra", ""


def vai_a_ccoaf(s: dict) -> str:
    """O aviso de quando a requisição acaba de ser aprovada. Sem prazo escrito: o dos 3 dias úteis citava o decreto errado, e a prefeitura ainda não o confirmou (Ramon, 02/01/2027, ponto 73.10)."""
    return recado("info", "A requisição foi aprovada. Agora ela vai à CCOAF.", "A CCOAF é a câmara que diz se há dinheiro. Mande a requisição preenchida por completo e assinada, com os documentos que vão junto (Decreto 361/2021, artigo 2º)."
                  ) if s["momento"] == "orcamento" else ""


def _lista_do_historico(compra: dict) -> str:
    cabem, todos = 8, acontecimentos(compra)

    def linha(h: dict[str, str]) -> str:
        return (f'<li><time>{quando(h["em"])}</time><span>{_e(h["oque"])}</span>' + _se(_e(h["quem"]), '<span class="quem">', "</span>")
                + _se(_e(h.get("motivo", "")), '<span class="motivo">', "</span>") + "</li>")
    resto = f'<details><summary>Ver o histórico inteiro ({len(todos)})</summary><ol class="historico-da-compra">{"".join(map(linha, todos[cabem:]))}</ol></details>' if len(todos) > cabem else ""
    return f'<ol class="historico-da-compra">{"".join(map(linha, todos[:cabem]))}</ol>{resto}'


def _historico(compra: dict) -> str:
    return f'<section class="bloco" aria-labelledby="h-hist"><h2 id="h-hist">Histórico</h2>{_lista_do_historico(compra)}</section>'


def historico_no_fim(compra: dict) -> str:
    """O histórico no fim de toda página da compra, também nas de redação. Não sai na impressão (Ramon, 02/01/2027, às 09:01:17)."""
    return f'<div class="historico-no-fim">{_historico(compra)}</div>'


def _fora_do_sistema(compra: dict) -> str:
    """Os passos que a prefeitura faz fora daqui. Cada um só aparece quando a compra precisa dele, e nenhum segura nada (Decisão 277)."""
    linhas = "".join(f'<li>{_e(p["texto"])} <span class="norma">({_e(p["norma"])})</span></li>' for p in passos_de_fora.lembretes(compra))
    return f'<section class="bloco passos-de-fora" aria-labelledby="h-fora"><h2 id="h-fora">Lembretes do que é feito fora do sistema</h2><ul>{linhas}</ul></section>' if linhas else ""


def _da_compra_inteira(base: str, compra: dict, aplicadas: list[dict[str, str]] | None) -> str:
    """O botão das exigências da compra inteira. Fechado por padrão, e aberto mostra só as aplicadas (Decisão 270)."""
    if aplicadas is None:
        ha = any(d["estado"] == "pronto" for d in compra["documentos"].values())
        return f'<p class="abre-as-exigencias"><a class="br-button secondary" href="{endereco(base, COMPRA, compra["processo"]["id"], exigencias=1)}#h-exigencias">Ver as exigências da lei já aplicadas</a></p>' if ha else ""
    linhas = "".join(f'<li>{_e(x["texto"])} <span class="norma">{_e(x["norma"])}. {_e(x["onde"])}.</span></li>' for x in aplicadas)
    dentro = f"<ul>{linhas}</ul>" if linhas else "<p>Nenhuma ainda. Elas aparecem aqui conforme os documentos ficam prontos.</p>"
    return (f'<section class="bloco da-compra-inteira" aria-labelledby="h-exigencias"><h2 id="h-exigencias" tabindex="-1">Exigências da lei aplicadas na compra inteira</h2>{dentro}'
            f'<p><a class="br-button secondary small" href="{endereco(base, COMPRA, compra["processo"]["id"])}">Fechar</a></p></section>')


def pagina(*, base: str, cascata: dict, compra: dict, consulta: dict[str, str], aviso: str = "", erro: str = "", exigencias: list[dict[str, str]] | None = None, digitado: dict[str, str] | None = None) -> str:
    p, s = compra["processo"], etapas.situar(compra)
    minha = etapas.e_a_vez_de(cascata["usuario"], compra, s)
    responde = minha and s["vez"] in (etapas.COMPRAS, etapas.APROVADOR) and s["momento"] in ("aprovar", "justificativa")
    from contato import tela_da_obra, tela_das_intencoes  # elas abrem este arquivo
    espera, fora = s["momento"] == etapas.DA_ENGENHARIA, s["falta"] if minha and s["momento"] == etapas.FORA_DO_SISTEMA else ""
    agora_ = tela_da_obra.caixa(base, cascata, compra, consulta, fora) if espera or fora else _responder(base, cascata, compra, s, consulta.get("devolver") == "1") if responde else _proximo_passo(base, cascata, compra, s, minha)
    preenchendo = consulta.get("preencher", "")
    do_tipo, da_forma = tela_da_obra.do_tipo(base, cascata, compra), _forma_da_compra(base, cascata, compra, preenchendo == "forma", consulta)
    confirma = _confirma_antes(cascata, compra, s)
    if confirma:
        agora_ = (_trocar_a_forma if _voltou_pelo_limite(compra) else _confirmar_e_escrever)(base, cascata, compra, digitado or {})
    do_tipo_e_da_forma = (do_tipo if _voltou_pelo_limite(compra) else "") if confirma else f"{do_tipo}{tela_da_obra.papeis(base, cascata, compra, consulta)}{da_forma}" if compra.get("de_obra") else f"{da_forma}{do_tipo}"
    certo = visual.aviso_certo(aviso.format(p["referencia"]), tira="feito") if aviso else ""
    if certo and (espera or fora):          # na obra ele fica no alto da página: no canto da janela, no celular, cobria o botão do recado
        certo = '<div class="lugar-do-aviso" data-lugar-do-aviso>' + certo.replace("<div ", '<div data-tempo="86400000" ', 1) + "</div>"
    corpo = (f'{certo}{visual.faixa_de_erro(erro) if erro else ""}'
             f'{_o_que_foi_pedido(base, compra, s)}'
             f'<p class="sub">{_e(p["referencia"])} · {_e(p["secretaria"])} · Aberta {quando(p["criado_em"])} por {_e(quem_fez(compra, p["aberto_por"], True))}</p>'
             f'{vai_a_ccoaf(s)}{agora_}{do_tipo_e_da_forma}{"" if confirma else tela_das_intencoes.na_compra(base, cascata, compra) + _fora_do_sistema(compra)}'
             f'<div class="coluna">{_compra_modelo(base, cascata, compra, s)}{_da_compra_inteira(base, compra, exigencias)}{_o_que_completa(base, cascata, compra, s)}{_historico(compra)}</div>')
    # os preços começam a ser procurados assim que o pedido vira compra: o compra.js manda preparar, e ninguém espera por isso (contato/preparo_dos_precos.py)
    adianta = f'<span hidden data-adianta-os-precos="{endereco(base, PRECOS, p["id"], prepara=1)}"></span>' if etapas.ORDEM[s["etapa"]] <= etapas.ORDEM["pesquisa-de-precos"] and not espera and not compra.get("cancelada") else ""
    return moldura(onde_parou.nome(compra), corpo + adianta + MOLDE_DO_MODELO(), base=base, cascata=cascata, compra=compra, aqui="compra")


def MOLDE_DO_MODELO() -> str:
    from contato.tela_compras_parecidas import (
        MOLDE_DA_ESPERA,  # o que entra na página assim que a pessoa clica em Escolher o modelo
    )
    return MOLDE_DA_ESPERA


AVISOS = {"aberta": "Pedido {} aberto.", "precos": "Respostas do pedido {} guardadas. Os documentos já saem com elas.", "completo": "Pedido {} completo. Os documentos já saem com estes dados.",
          "endereco": "Endereço e motivo guardados. Documento já aprovado não muda sozinho, e o nome de cada um está em O que completa o pedido.",
          "verba": "Verba guardada. Todos os documentos já saem com ela.",
          "modelo": "Modelo escolhido.", "enviou": "Enviado.", "aprovou": "Aprovado.", "devolveu": "Devolvido, com o motivo.", "anotou": "Gravado.",
          "anotou_de_duas": "Gravado. O que mudou nesta compra enquanto você escrevia também está aqui.",
          "andou": JA_ANDOU, "ha_dinheiro": "Resposta registrada: há dinheiro. O edital já pode ser escrito.", "sem_dinheiro": "Resposta registrada. A requisição voltou para a secretaria, com o motivo.",
          "tipo": "Tipo da compra gravado.", "obra": "Papéis gravados. A folha já está com eles.",
          "obra_de_duas": "Papéis gravados. O que mudou nesta compra enquanto você escrevia também está aqui.",
          "voltou": "Resposta registrada. A compra voltou ao edital, com o motivo.",
          "dotacao_mudou": "A dotação mudou, e a compra voltou para a requisição. A CCOAF responde de novo para a dotação nova.",
           "trocou": "Pedido mudado.", "sem_troca": "Nada mudou no pedido.", "cancelou": "Pedido {} cancelado.",
          "forma": "Forma da compra gravada.", "confirmou": "Forma e tipo da compra confirmados.", "justificou": "Enviado para aprovação."}


OUTRA_PESSOA = "Nada foi gravado. Outra pessoa mudou o mesmo campo enquanto você escrevia. O que você escreveu está na caixa. Confira e salve de novo."


def o_que_a_outra_fez(agora: str) -> str:
    """A frase junto do campo que as duas pessoas mudaram, com o que está gravado nele."""
    return f"Enquanto você escrevia, outra pessoa gravou {agora}. Confira qual vale e salve." if agora else "Enquanto você escrevia, outra pessoa apagou este campo. Confira e salve."


def anotar(tela: Any, fonte: Any, usuario_id: int, numero: int, campos: dict[str, str]) -> tuple[str, str]:
    """Grava o responsável e o prazo de uma etapa, ou o número do SEI. Volta (o nome do aviso, a frase do erro). Quando as duas pessoas mudaram o mesmo campo, `campos` fica com o que ela escreveu, com o que
    a outra gravou nos campos em que ela não mexeu, e com a frase de cada campo que bateu."""
    valores: dict[str, str] = {k: campos[k] for k in ("responsavel", "processo_no_sei") if k in campos}
    if "prazo" in campos:
        dia = tela._data(campos["prazo"]) if campos["prazo"] else None
        if campos["prazo"] and dia is None:
            return "", visual.ESCREVA_O_DIA
        valores["prazo"] = dia.isoformat() if dia else ""
    r = fonte.anotar(usuario_id, numero, campos.get("etapa", ""), valores, tela._inteiro(campos.get("sobre", ""), 0, 0, 10 ** 15))          # a página que não diz a linha manda 0, e nada do que já estava gravado se apaga
    if "recusado" in r:
        return "", f'Nada foi gravado: {r["recusado"]}.'
    if r.get("gravada", True):
        return "anotou_de_duas" if r.get("de_outra") else "anotou", ""

    def na_tela(campo: str, valor: str | None) -> str:
        dia = avisos.dia(valor) if campo == "prazo" and valor else None
        return visual.data_br(dia) if dia else valor or ""
    campos.update({c: na_tela(c, v) for c, v in r["escrito"].items()}, sobre=str(r["sobre"]))
    campos.update({f"errado_{c}": o_que_a_outra_fez(na_tela(c, agora)) for c, agora in r["batem"].items()})
    return "", OUTRA_PESSOA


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
    r = fonte.andar(usuario_id, numero, campos["etapa"], acao, por, motivo[:2000] if acao == "devolveu" else None, visto=campos.get("visto") if acao == "aprovou" else None)
    if "recusado" in r:
        return "", a_recusa(r["recusado"])
    return acao if r["feito"] else "andou", ""


def _anotar_no_painel(tela: Any, base: str, cascata: dict, campos: dict[str, str], fonte: Any, usuario_id: int, numero: int) -> dict:
    """Grava o responsável e o prazo de uma etapa. Quem está na lista continua nela: só aquela etapa, a frase da compra e o aviso do alto são trocados. Sem JavaScript, a lista abre de novo no painel."""
    etapa, campos = campos.get("etapa", ""), {k: v for k, v in campos.items() if not k.startswith("errado_")}
    feito, erro = anotar(tela, fonte, usuario_id, numero, campos)
    sem_sair, conferir = bool(campos.get(tela.SEM_SAIR)), erro == OUTRA_PESSOA
    if erro and (sem_sair and not conferir or etapa not in etapas.ORDEM):          # o que a pessoa escreveu continua no formulário dela
        do_dia = {"erros": {"prazo": erro}} if erro == visual.ESCREVA_O_DIA else {"aviso": erro}
        return tela._em_json(400, do_dia) if sem_sair else tela._resposta(400, visual.pagina_de_erro("Nada foi gravado", erro, base, cascata))
    if not erro and not sem_sair:
        return tela._redireciona(base, f"{LISTA}?processo={numero}&painel=etapas&feito={feito}#etapa-{numero}-{etapa}")
    compra = fonte.compra(usuario_id, numero)
    if compra is None:
        return nao_achou(tela, base, cascata)
    if sem_sair:
        mudou = o_que_mudou_na_lista(base, cascata, compra, etapa, campos if erro else None, erro)
        return {**tela._em_json(200, {**mudou, **({} if erro else {"aviso": AVISOS[feito]})}), "registro": {"o_que": "recusado" if erro else "mudou", "detalhe": f"anotar-{etapa}"}}
    return tela._resposta(400, pagina_das_compras(base=base, cascata=cascata, lista=fonte.compras(usuario_id), aberta=compra, consulta={"painel": "etapas", "preencher": etapa}, erro=erro, digitado=campos))


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra a compra, ou um painel dela para a lista. POST: enviou, aprovou e devolveu andam com ela, anotar guarda o responsável e o prazo, e confirmar_e_escrever grava a forma e o tipo. O token já foi conferido por
    quem chama."""
    chegou_em = time.monotonic()
    cascata, numero = ler_cascata(), numero_da_compra(campos if metodo == "POST" else consulta)
    if numero is None:
        return nao_achou(tela, base, cascata)
    if metodo == "POST" and campos.get("acao") == "rascunho":
        return _guardar_o_escrito(tela, fonte, usuario_id, numero, campos)
    if metodo == "POST" and campos.get("acao") == "as_tres":          # 202 enquanto a busca não respondeu: a página pede de novo sozinha
        from contato import modelo_em_tres
        tres = modelo_em_tres.pedaco(tela, fonte, cascata, numero, segredo, base, chegou_em=chegou_em, escolhida=campos.get("escolhida", ""), obriga=campos.get("obriga") == "1")
        return tela._resposta(202 if tres is None else 200, tres or "")
    if metodo == "GET" and consulta.get("preencher") in etapas.ORDEM:          # o endereço de quando as etapas ficavam nesta página
        return tela._redireciona(base, f'{LISTA}?processo={numero}&painel=etapas&preencher={consulta["preencher"]}#etapa-{numero}-{consulta["preencher"]}')
    if metodo == "GET" and consulta.get("painel") in PAINEIS:
        compra = fonte.compra(usuario_id, numero)
        return nao_achou(tela, base, cascata) if compra is None else tela._resposta(200, painel_da_compra(base, cascata, compra, consulta["painel"]))
    if metodo == "POST" and campos.get("acao") == "anotar":
        return _anotar_no_painel(tela, base, cascata, campos, fonte, usuario_id, numero)
    erro = ""
    if metodo == "POST":
        if campos.get("acao") in ("mudar_o_tipo", "obra"):
            from contato import tela_da_obra  # ela abre este arquivo
            volta_para, erro = tela_da_obra.gravar(tela, fonte, usuario_id, numero, campos)
            if not erro:
                return tela._redireciona(base, f"{COMPRA}?processo={numero}&{volta_para}")
            feito, onde = "andou", "conteudo"
        elif campos.get("acao") == "mudar_a_forma":
            espera = campos.get("forma") == formas.DISPENSA and (agora := fonte.compra(usuario_id, numero)) is not None and formas.espera_o_valor(agora)          # a página aberta antes de a quantidade mudar
            r = {"recusado": formas.ESPERA_O_VALOR} if espera else fonte.mudar_a_forma(usuario_id, numero, campos.get("forma", ""), campos.get("motivo_da_forma", "")[:formas.TAMANHO_DO_MOTIVO], campos.get("visto"))
            erro = a_recusa(r["recusado"]) if "recusado" in r else ""
            feito, onde = "forma" if r.get("mudou") else "andou", "conteudo"
        elif campos.get("acao") == "confirmar_e_escrever":
            vai, erro = _confirmar(tela, fonte, usuario_id, numero, campos)
            if not erro:
                return tela._redireciona(base, vai)
            feito, onde = "andou", "conteudo"
        elif campos.get("acao") == "texto_certo":          # o compra.js manda, e só precisa saber se gravou
            return tela._resposta(200 if fonte.texto_certo(usuario_id, numero, campos).get("feito") else 404, "")
        elif campos.get("acao") == "cancelar":
            r = fonte.cancelar_o_pedido(usuario_id, numero)
            erro = a_recusa(r["recusado"]) if "recusado" in r else ""
            if not erro and campos.get("de") == "compras":
                return tela._redireciona(base, LISTA + ("?feito=cancelou" if r.get("feito") else ""))
            feito, onde = "cancelou" if r.get("feito") else "andou", "conteudo"
        elif campos.get("acao") == "justificar":
            r = fonte.justificar(usuario_id, numero, campos.get("porque", ""))
            erro = a_recusa(r["recusado"]) if "recusado" in r else ""
            feito, onde = "justificou" if r.get("feito") else "andou", "conteudo"
        elif campos.get("acao") == "escolher_o_modelo":
            from contato import modelo_em_tres
            gravou = modelo_em_tres.gravar(fonte, usuario_id, numero, campos, segredo)
            agora_ = fonte.compra(usuario_id, numero)
            if agora_ is None:
                return nao_achou(tela, base, cascata)
            momento = etapas.situar(agora_)["momento"]
            erro = modelo_em_tres.FALTA_ESCOLHER if not gravou and momento == "escolher" else ""
            feito, onde = "modelo" if gravou else "andou", "conteudo"
        else:
            feito, erro = responder(tela, fonte, usuario_id, numero, campos)
            onde = "conteudo"
        if not erro:
            return tela._redireciona(base, f"{COMPRA}?processo={numero}&feito={feito}#{onde}")
    compra = fonte.compra(usuario_id, numero)
    if compra is None:
        return nao_achou(tela, base, cascata)
    volta = {"devolver": "1"} if campos.get("acao") == "devolveu" else campos if campos.get("acao") in ("mudar_o_tipo", "obra") else {"preencher": "forma", "forma": campos.get("forma", ""), "motivo_da_forma": campos.get("motivo_da_forma", "")} if campos.get("acao") == "mudar_a_forma" else {} if campos.get("acao") in ("escolher_o_modelo", "confirmar_e_escrever") else {}
    exigencias = None
    if metodo == "GET" and consulta.get("exigencias") == "1":
        with ThreadPoolExecutor(3) as fila:
            tipos = [tipo for tipo in da_inteira.QUAIS if tipo in compra["documentos"]]
            exigencias = da_inteira.aplicadas(dict(zip(tipos, fila.map(lambda tipo: fonte.documento(usuario_id, numero, tipo), tipos), strict=True)))
    return tela._resposta(400 if erro else 200, pagina(base=base, cascata=cascata, compra=compra, consulta={**consulta, **volta}, aviso=AVISOS.get(consulta.get("feito", ""), ""), erro=erro,
                                                       exigencias=exigencias, digitado=campos if campos.get("acao") == "confirmar_e_escrever" else None))
