"""A página da pesquisa de preços de uma compra (27/12/2026): cada item com o preço que o sistema achou, e o que falta resolver nele.

Entrada: a compra (contato/compra_em_andamento.py), a pesquisa de cada item (contato/pesquisa_de_precos.py) e a pessoa que está na tela.
Processamento: a lista mostra o preço de cada item, o total e quantos preços valem. O item abre no lugar, com os preços achados e o que a pessoa pode fazer. Cada ação é um
envio que volta para o mesmo item. A regra do que falta e a conta do valor são da pesquisa, e esta página não refaz nenhuma das duas.
Saída: o HTML. Enviar ao setor de compras, fechar o valor e devolver andam com a compra pelo mesmo caminho dos documentos (tela_da_compra.responder).

Só o item aberto vem com os preços dentro. Os outros trazem o endereço deles, e o compra.js busca quando a pessoa clica: com 50 itens a página inteira chegava a 5,4 MB, e a AWS
corta em 6 MB. Sem JavaScript, o endereço abre a página com aquele item aberto.

A pesquisa que ainda não foi feita demora mais do que uma página comum. Por isso a abertura mostra a moldura na hora, e o compra.js prepara os preços em seguida
(contato/preparo_dos_precos.py). Enquanto o modelo confere, a linha mostra o preço que o banco já achou, escrito como provisório, e ele não fica guardado: a conferência o troca.
Se uma chamada cai, o compra.js chama de novo sozinho, e nada é pedido à pessoa.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP
from typing import Any
from urllib.parse import quote, urlencode

from contato import preparo_dos_precos
from contato import etapas_da_compra as etapas
from contato import tabela_dos_precos as tabela_dos_precos_do_processo
from contato import tela_da_compra as tc
from contato import tela_visual as visual
from contato.busca_de_precos import fora_do_total
from contato.documento_em_pdf import MAPA
from contato.fornecedores_na_tela import _cnpj as cnpj_escrito
from contato.pesquisa_de_precos import cnpj_fecha, mesma_empresa
from contato.tela_visual import _e, icone

MINIMO = 3          # preços que o decreto 826/2023 pede (art. 6º). Com menos, o item pede a justificativa
PROCURANDO = "Estamos procurando os preços desta compra."
DEMORANDO = "A pesquisa está demorando mais do que o comum. Os preços aparecem na lista sozinhos."
AINDA_PROCURA = "Os preços deste item aparecem aqui quando ficarem prontos."
POR_CHEGAR = '<span class="por-chegar" aria-hidden="true"></span>'       # o lugar de um número que ainda não chegou
ARQUIVO_MAXIMO = 4_000_000      # bytes: o maior arquivo que o banco guarda (pesquisa_de_precos.ANEXO_MAXIMO). Em base64 ele tem 5,3 MB e cabe nos 6 MB de cada chamada da AWS
TIPOS_DO_ARQUIVO = (".pdf", ".png", ".jpg", ".jpeg")
ESCREVA_A_EMPRESA = "Escreva o nome da empresa."
OUTRA = "-"         # na lista de quem respondeu, a escolha de escrever o nome de outra empresa
COMPLETA_DEPOIS_MS = 60_000      # de quanto em quanto tempo a página aberta com preço provisório pergunta se o modelo voltou. O intervalo dobra a cada tentativa, até 10 minutos
DA_OBRA = ("O valor vem da planilha orçamentária do projeto, assinada por profissional habilitado, com os custos do Sinapi, ou os do Sicro na obra de transporte (Lei 14.133/2021, artigo 23, § 2º, e "
           "Decreto Municipal 902/2023, artigos 3º, 4º e 11). Outra fonte só entra quando as tabelas não servem, com o motivo escrito e a concordância do ordenador de despesa (artigo 8º, § 1º). "
           "O sistema ainda não lê essas tabelas. Peça a planilha a quem fez o projeto e ponha no processo.")
NAO_E_A_VEZ = "Esta pesquisa de preços não está com você agora, e nada foi gravado."


@dataclass(frozen=True)
class Pagina:
    """O que toda peça de dentro do item usa. `pode` diz se a pessoa muda os preços agora, `escrito` é o que ela mandou e o servidor recusou, e `procura` são os itens cujo preço ainda não chegou."""
    base: str
    cascata: dict
    compra: dict
    de: str
    pode: bool
    escrito: dict[str, str]
    abre: int | None = None
    empresa: str = ""
    procura: frozenset[int] = frozenset()
    confere: bool = False       # há um modelo para conferir as compras, e por isso a pessoa pode pedir uma pesquisa nova

    def do_item(self, item: dict, acao: str) -> dict[str, str]:
        """O que a pessoa escreveu neste item e o servidor recusou, para o campo voltar preenchido."""
        return self.escrito if self.escrito.get("acao") == acao and self.escrito.get("item") == str(item["item_id"]) else {}


def inteiro(texto: str | None) -> int | None:
    return int(texto) if texto and texto.isascii() and texto.isdecimal() and len(texto) < 19 else None


# ---------------------------------------------------------------------------------------------------------
# A lista dos itens.

def dinheiro(valor: Any) -> str:
    """O preço em reais. O de menos de um real, como o da folha de papel, mostra as quatro casas que entram na conta."""
    if valor is None:
        return ""
    valor = visual.Decimal(str(valor))
    casas = 4 if 0 < valor < 1 and valor != round(valor, 2) else 2
    return visual.reais_com_casas(valor.quantize(visual.Decimal(1).scaleb(-casas), ROUND_HALF_UP), casas)      # a metade para cima, como na conta


def quantos(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def pede_atencao(item: dict) -> bool:
    """O que o filtro mostra: o item que segura o envio, o que segue com menos de três preços, o de valor incerto e o que tem outra medida para escolher. Os três últimos não seguram nada."""
    return bool(item["falta"] or item.get("incerto") or pode_trocar_a_medida(item)) or item["valem"] < MINIMO


def medidas(item: dict) -> list[dict]:
    """As medidas que a pessoa pode escolher, da mais barata à mais cara. Com uma só não há o que escolher."""
    faixas = (item.get("escolha") or {}).get("faixas", [])
    return faixas if len(faixas) > 1 else []


def falta_a_medida(item: dict) -> bool:
    """O item espera a pessoa dizer a medida, e até lá nenhuma compra pública está no valor."""
    return bool((item.get("escolha") or {}).get("pendente"))


def pode_trocar_a_medida(item: dict) -> bool:
    """O item segue com a medida mais provável, que o pedido não diz, e ninguém olhou ainda. Quando o pedido diz, não há o que olhar."""
    return bool(medidas(item)) and not item["escolha"]["da_pessoa"] and not item["escolha"].get("o_pedido_diz")


def etiqueta_do_item(item: dict) -> str:
    if item["falta"] == "medida":
        return tc.etiqueta("aviso", "alert", "Escolha a medida")
    if item["falta"] == "sem_preco" and item.get("sem_comparacao"):
        return tc.etiqueta("aviso", "alert", "Peça às empresas")
    if item["falta"] == "sem_preco" and item.get("a_cotar"):
        return tc.etiqueta("aviso", "alert", "A cotar")
    if item["falta"] in ("sem_preco", "sem_pesquisa"):
        return tc.etiqueta("erro", "alert", "Sem preço")
    if item["falta"]:
        return tc.etiqueta("aviso", "alert", "Falta justificar")
    if espera_completar(item):
        return tc.etiqueta("info", "clock", "Provisório")
    if item.get("incerto"):
        return tc.etiqueta("aviso", "alert", "Valor incerto")
    if pode_trocar_a_medida(item):
        return tc.etiqueta("info", "info", "Medida provável")
    if item["valem"] < MINIMO:
        return tc.etiqueta("info", "info", "Com justificativa")
    return tc.etiqueta("ok", "check", "Resolvido")


def quantidade(item: dict) -> str:
    unidade = item["unidade"] or ""
    return f'{tc.quantidade_falada(item["quantidade"])} {"unidades" if unidade == "unidade" and float(item["quantidade"]) > 1 else unidade}'.strip()


def linha_do_item(pg: Pagina, item: dict, aberto: bool) -> str:
    """A linha do item e o que há dentro dele. O item cujo preço ainda se procura tem a mesma linha, com o lugar dos números marcado, e o compra.js troca só ela quando o preço chega."""
    chega = item["item_id"] in pg.procura
    # o item que já tem preço continua com ele na lista enquanto a conferência ou a pesquisa nova não termina
    valem, unitario, total = (POR_CHEGAR,) * 3 if item["falta"] == "sem_pesquisa" and chega else (
        str(item["valem"]), (dinheiro(item["unitario"]) or "Sem preço") + nota_do_preco(item), dinheiro(item["total"]) or "Sem preço")
    situacao = tc.etiqueta("info", "clock", "Procurando") if chega else etiqueta_do_item(item)
    colunas = (("num", "Quantidade", _e(quantidade(item))), ("num", "Preços que valem", valem), ("num", "Preço de cada um", unitario), ("num forte", "Total", total), ("", "Situação", situacao))
    dentro = (f'<div class="dentro-do-item"><p class="ainda-procura">{AINDA_PROCURA}</p></div>' if chega
              else f'<div class="dentro-do-item">{dentro_do_item(pg, item)}</div>' if "precos" in item else por_abrir(pg, item))
    return (f'<details class="item-preco" id="item-{item["item_id"]}"{" data-procurando" if chega else " data-atencao" if pede_atencao(item) else ""}{" data-provisorio" if espera_completar(item) and not chega else ""}{" open" if aberto else ""}>'
            f'<summary>{icone("chevron", "ic seta")}<span class="nome">{_e(item["texto"])}</span>'
            + "".join(f'<span class="celula {classe}" data-rotulo="{rotulo}">{valor}</span>' for classe, rotulo, valor in colunas)
            + f'</summary>{dentro}</details>')


def marcar_os_provisorios(itens: list[dict], confere: bool) -> None:
    """O preço que o modelo ainda não conferiu é provisório, e sai escrito assim na lista, dentro do item, na tabela e na planilha. Sem um modelo no ambiente, a pesquisa do banco é a que há."""
    for i in itens:
        i["provisorio"] = confere and not i["conferido"] and i["falta"] != "sem_pesquisa"


def preco_provisorio(item: dict) -> bool:
    return item["provisorio"] and item["unitario"] is not None


def espera_completar(item: dict) -> bool:
    """O provisório que se completa sozinho quando o modelo volta. O item em que a pessoa já mexeu não muda mais sem ela pedir."""
    return item["provisorio"] and item["espera"]


def mudou_de_valor(item: dict) -> bool:
    return bool(item["mudou"]) and (item["mudou"]["antes"] != item["mudou"]["agora"] or bool(item["mudou"]["entraram"] or item["mudou"]["sairam"]))


def nota_do_preco(item: dict) -> str:
    """O que vai embaixo do preço de cada um: que ele é provisório, ou quanto era antes da última pesquisa."""
    if item["provisorio"]:
        return f'<small class="nota-do-preco">{"provisório" if preco_provisorio(item) else "por enquanto"}</small>'
    if item.get("incerto"):
        return '<small class="nota-do-preco">valor incerto</small>'
    m = item["mudou"]
    return f'<small class="nota-do-preco">antes {dinheiro(m["antes"]) or "sem preço"}</small>' if m and m["antes"] != m["agora"] == item["unitario"] else ""


def quando(iso: str) -> str:
    return f"{dia_br(iso)}, às {iso[11:16]}"


def noticia(pg: Pagina, itens: list[dict]) -> str:
    """O que aconteceu com os preços desde a última vez: a pesquisa nova que não terminou, o que ainda é provisório e o que mudou, com o valor da compra antes e depois."""
    if pg.procura:
        return ""
    saida, provisorios, novos = "", [i for i in itens if i["provisorio"]], [i for i in itens if i["mudou"]]
    if any(i["pedida"] for i in itens):
        saida += tc.recado("warning", "A pesquisa nova não terminou.", "A conferência das compras não respondeu. Valem os preços de antes. Quando ela voltar, a pesquisa termina sozinha, e esta página "
                           "mostra o que mudou.")
    if provisorios:
        completa = "Quando ela voltar, o preço se completa sozinho, uma vez só, e esta página avisa." if any(map(espera_completar, provisorios)) else ""
        parado = "O item em que você já mexeu só muda se você pedir uma pesquisa nova." if pg.confere and pg.pode and not all(map(espera_completar, provisorios)) else ""
        com_preco = sum(map(preco_provisorio, provisorios))
        titulo = quantos(com_preco, "item está com o preço provisório", "itens estão com o preço provisório") if com_preco else quantos(
            len(provisorios), "item ainda espera a conferência das compras", "itens ainda esperam a conferência das compras")
        saida += tc.recado("warning", f"{titulo}.",
                           " ".join(x for x in ("A conferência das compras não respondeu.", completa, parado) if x))
    if novos:
        mudaram, ultima = [i for i in novos if mudou_de_valor(i)], max(i["mudou"]["em"] for i in novos)
        antes, agora = (sum((visual.Decimal(str(v)) for i in itens if (v := i["mudou"][k] if i["mudou"] else i["total"]) is not None), visual.Decimal(0)) for k in ("total_antes", "total_agora"))
        oque = "A pesquisa nova terminou" if any(i["mudou"]["a_pedido"] for i in novos) else f'{"O preço provisório se completou" if len(novos) == 1 else "Os preços provisórios se completaram"}'
        valor = f"O valor da compra foi de {dinheiro(antes)} para {dinheiro(agora)}." if antes != agora else "O valor da compra é o mesmo."
        saida += tc.recado("info", f"{oque} em {quando(ultima)}.", f'{quantos(len(mudaram), "item mudou", "itens mudaram")}. {valor} Abra o item para ver o que entrou e o que saiu.'
                           if mudaram else "Nenhum preço mudou.")
    return f'<div class="noticia-dos-precos">{saida}</div>' if saida else ""


def pedir_pesquisa_nova(pg: Pagina) -> str:
    """O botão que pede uma pesquisa nova. O preço conferido só muda por ele."""
    if not (pg.pode and pg.confere):
        return ""
    return (f'<form method="post" action="{_e(pg.base)}{tc.PRECOS}">{tc.escondidos(pg.cascata, pg.compra, pg.de, acao="pediu_de_novo")}'
            '<button class="br-button secondary small" type="submit" title="Procura de novo em todas as compras públicas. O que você tirou, pôs ou justificou continua valendo.">Pesquisar os preços de novo</button></form>')


def por_abrir(pg: Pagina, item: dict) -> str:
    """O lugar dos preços do item fechado, com o endereço deles."""
    numero = pg.compra["processo"]["id"]
    return (f'<div class="dentro-do-item" data-dentro="{tc.endereco(pg.base, tc.PRECOS, numero, de=pg.de, dentro=item["item_id"])}" data-o-que="Os preços deste item" data-frase="Abrindo os preços deste item.">'
            f'<noscript><a class="br-button secondary small" href="{tc.endereco(pg.base, tc.PRECOS, numero, de=pg.de, item=item["item_id"])}#item-{item["item_id"]}">Ver os preços deste item</a></noscript></div>')


def filtro(base: str, compra: dict, de: str, itens: list[dict], so_atencao: bool) -> str:
    """O botão que deixa na lista só o que pede atenção. O compra.js filtra no lugar, e sem ele o endereço faz a mesma coisa."""
    n = sum(1 for i in itens if pede_atencao(i))
    if not n:
        return '<button class="br-button secondary small" type="button" disabled title="Nenhum item pede atenção.">Só o que pede atenção (0)</button>'
    destino = tc.endereco(base, tc.PRECOS, compra["processo"]["id"], de=de, atencao=None if so_atencao else 1)
    return (f'<a class="br-button secondary small" href="{destino}#h-precos" role="button" aria-pressed="{"true" if so_atencao else "false"}" data-so-atencao="lista-dos-precos">'
            f'<span data-ligado>Mostrar todos os itens</span><span data-desligado>Só o que pede atenção ({n})</span></a>')


def quantos_ja(pg: Pagina, itens: list[dict], ja: int | None = None) -> str:
    """A frase ao lado da roda, que anda com os preços que chegam. O algarismo que falta vira um espaço da largura dele, e o lugar da frase é o da maior delas (`data-cabe`), porque esse espaço não tem
    a largura exata em toda letra: ao passar de 9 para 10 itens prontos, a frase andava um ponto para o lado."""
    ja = len(itens) - len(pg.procura) if ja is None else ja
    numero = str(ja).rjust(len(str(len(itens))), "\u2007")
    return f'Procurando os preços. {numero} de {"1 item" if len(itens) == 1 else f"{len(itens)} itens"} {"já está pronto" if ja == 1 else "já estão prontos"}.'


def barra(pg: Pagina, itens: list[dict], so_atencao: bool) -> str:
    """O alto da lista. Enquanto há preço por chegar, no lugar dos botões fica quantos itens já estão prontos."""
    numero = pg.compra["processo"]["id"]
    if pg.procura:
        botoes = (f'<p class="procurando-os-precos"><span class="roda" aria-hidden="true"></span><span role="status" data-muda="conta" data-demora="{_e(DEMORANDO)}" data-cabe="{quantos_ja(pg, itens, 0)}\u2007">{quantos_ja(pg, itens)}</span></p>'
                  f'<noscript><a class="br-button secondary small" href="{tc.endereco(pg.base, tc.PRECOS, numero, de=pg.de, procura=1)}">Ver os preços</a></noscript>')
    else:
        botoes = f'{filtro(pg.base, pg.compra, pg.de, itens, so_atencao)}<a class="br-button secondary small" href="{tc.endereco(pg.base, tc.PRECOS, numero, de=pg.de, tabela=1)}">Tabela para o processo</a>{pedir_pesquisa_nova(pg)}'
    return f'<div class="barra-tabela"><h2 id="h-precos" tabindex="-1">Itens ({len(itens)})</h2><div class="acoes-linha">{botoes}</div></div>{noticia(pg, itens)}{usar_todas(pg, itens)}'


def o_primeiro_que_falta(itens: list[dict]) -> int | None:
    return next((i["item_id"] for i in itens if i["falta"]), None)


def lista(pg: Pagina, pesquisa: dict, *, abre: int | None, so_atencao: bool) -> str:
    itens = pesquisa["itens"]
    # enquanto algum preço se procura, nenhum item abre sozinho: a lista cresceria debaixo de quem já está nela
    primeiro = abre if abre is not None or pg.procura else o_primeiro_que_falta(itens)
    linhas = "".join(linha_do_item(pg, i, i["item_id"] == primeiro) for i in itens)
    cabeca = "".join(f"<span>{t}</span>" for t in ("Item", "Quantidade", "Preços que valem", "Preço de cada um", "Total", "Situação"))
    numero = pg.compra["processo"]["id"]
    # com preço por chegar a página começa a preparar na hora. Só com preço provisório, ela tenta mais tarde
    chegando = (f' data-{"prepara" if pg.procura else "completa"}="{tc.endereco(pg.base, tc.PRECOS, numero, prepara=1)}" data-completa-em="{COMPLETA_DEPOIS_MS}" '
                f'data-chegaram="{tc.endereco(pg.base, tc.PRECOS, numero, de=pg.de, atencao=1 if so_atencao else None, chegaram=1)}"' if pg.procura or any(map(espera_completar, itens)) else "")
    return (f'<section class="area-tabela" aria-labelledby="h-precos"{chegando}><div data-muda="barra">{barra(pg, itens, so_atencao)}</div>'
            f'<div class="lista-precos{" so-atencao" if so_atencao else ""}" id="lista-dos-precos"><div class="cabeca-precos" aria-hidden="true">{cabeca}</div>{linhas}</div></section>')


# ---------------------------------------------------------------------------------------------------------
# Dentro do item: os preços achados.

def dia_br(iso: str) -> str:
    return visual.data_br(date.fromisoformat(iso[:10]))


def formulario(pg: Pagina, item: dict, acao: str, dentro: str, classe: str = "", extra: str = "", **campos: Any) -> str:
    """Um envio que muda este item. Ele volta para o mesmo item, e leva a página de onde a pessoa veio."""
    return (f'<form method="post" action="{_e(pg.base)}{tc.PRECOS}"{classe and f" class={classe}"}{extra}>'
            f'{tc.escondidos(pg.cascata, pg.compra, pg.de, acao=acao, item=item["item_id"], **campos)}{dentro}</form>')


def _origem(base: str, compra: dict, p: dict) -> str:
    """De que compra veio o preço: o produto como foi vendido, quem comprou, o número da compra e a quantidade."""
    if "anexo" in p:
        destino = tc.endereco(base, tc.PRECOS, compra["processo"]["id"], anexo=p["id"])
        arquivo = f'<a href="{destino}" data-ui-baixa data-aviso="Arquivo baixado.">{icone("download")}<span>{_e(p["anexo"])}</span></a>' if p["anexo"] else ""
        return f'<strong>Resposta ao pedido de preço da prefeitura</strong>{arquivo}<span>Fonte: {_e(p["fonte"])}</span>'
    onde = ", ".join(x for x in (p.get("cidade"), p.get("uf")) if x)
    linhas = [f'{p.get("orgao") or "Órgão sem nome na base"}{f" ({onde})" if onde else ""}', p.get("compra") or ""]
    if p.get("quantidade"):
        linhas.append(f'Comprou {tc.quantidade_falada(p["quantidade"])} {p.get("unidade") or ""}'.strip())
    linhas.append(f'Fonte: {p["fonte"]}')
    onde_ver, link = tabela_dos_precos_do_processo.onde_conferir(p), ""
    if onde_ver.startswith("https://"):
        link = f'<a href="{_e(onde_ver)}" target="_blank" rel="noopener noreferrer">{icone("external")}<span>Abrir a compra no portal nacional</span></a>'
    elif onde_ver:
        linhas.append(f"Onde consultar: {onde_ver}")
    return f'<strong>{_e(p["descricao"])}</strong>' + "".join(f"<span>{_e(x)}</span>" for x in linhas if x) + link


def _na_conta(p: dict) -> str:
    """Vale ou não vale, e por quê. O preço de mais de um ano diz que está fora do prazo."""
    if p["usa"]:
        return tc.etiqueta("ok", "check", "Vale") + (f"<span>{tabela_dos_precos_do_processo.FORA_DO_PRAZO}</span>" if p.get("antigo") else "") + (f'<span>{_e(p["motivo"])}</span>' if p["motivo"] else "")
    return tc.etiqueta("mudo", "x", "Não vale") + f'<span>{_e(p["motivo"] or "Este preço ficou de fora da conta.")}</span>'


def _valor(p: dict) -> str:
    """O preço da compra e, quando ele mudou para entrar na conta, para quanto foi e por quê: a unidade era outra, ou a compra tem mais de um ano."""
    conta, conversao, mudou = p.get("conta"), p.get("conversao"), []
    if conversao and p.get("vale"):
        mudou.append(f'Vale {dinheiro(p["vale"])} na unidade deste item: {conversao["conta"].rstrip(".")}')
    if conta and p.get("vale"):
        mudou.append(f'{"Com a correção do IPCA" if mudou else "Corrigido pelo IPCA para " + dinheiro(p["vale"])}, de {mes_br(conta["de"])} a {mes_br(conta["ate"])}')
    return f'<strong>{dinheiro(p["preco"])}</strong>' + "".join(f"<span>{_e(x)}</span>" for x in mudou)


def mes_br(mes: Any) -> str:
    """O mês do índice, que a base guarda como 2025-07, escrito como 07/2025."""
    m = re.match(r"(\d{4})-?(\d{2})", str(mes))
    return f"{m[2]}/{m[1]}" if m else str(mes)


def _acao_do_preco(pg: Pagina, item: dict, p: dict) -> str:
    if "anexo" in p:
        return formulario(pg, item, "desfez_a_cotacao", '<button class="br-button secondary small" type="submit">Desfazer</button>', preco_id=p["id"])
    if not p["usa"]:
        return formulario(pg, item, "pos", '<button class="br-button secondary small" type="submit">Pôr na conta</button>', preco_id=p["id"])
    campo = f'motivo-{item["item_id"]}-{p["id"]}'
    return ('<details class="tirar"><summary class="br-button secondary small">Tirar da conta</summary>' + formulario(
        pg, item, "tirou", f'<div class="br-input"><label for="{campo}">Por que este preço sai?</label><input id="{campo}" name="texto" type="text" maxlength="2000" required '
        'data-falta="Escreva por que este preço sai da conta."></div><button class="br-button primary small" type="submit">Tirar</button>', preco_id=p["id"]) + "</details>")


def tabela_dos_precos(pg: Pagina, item: dict, precos: list[dict], nome: str) -> str:
    linhas = "".join(
        f'<tr{"" if p["usa"] else " class=fora"}><td class="origem">{_origem(pg.base, pg.compra, p)}</td><td>{_e(p.get("empresa") or "Sem o nome na base")}<span>{_e(cnpj_escrito(p.get("cnpj") or ""))}</span></td>'
        f'<td>{dia_br(p["dia"])}</td><td class="num">{_valor(p)}</td><td>{_na_conta(p)}{_acao_do_preco(pg, item, p) if pg.pode else ""}</td></tr>'
        for p in precos)
    colunas = "".join(f'<th scope="col"{" class=num" if c == "Preço" else ""}>{c}</th>' for c in ("Compra de origem", "Empresa que vendeu", "Data", "Preço", "Na conta"))
    return (f'<div class="br-table tabela-dos-precos"><div class="responsive" tabindex="0" role="region" aria-label="{_e(nome)}: {_e(item["texto"])}"><table><thead><tr>{colunas}</tr></thead>'
            f"<tbody>{linhas}</tbody></table></div></div>")


def escolha_da_medida(pg: Pagina, item: dict) -> str:
    """Os preços achados são de medidas diferentes. O valor já sai com a que o pedido diz ou, quando ele não diz, com a mais provável, e quem não mexe em nada segue com ela. Só na compra enviada com a
    conta 2 (pesquisa_de_precos.CONTA) o item podia ficar sem valor à espera da pessoa."""
    if not (escolha := item.get("escolha")):
        return ""
    escolhida, faixas, a_cotar, pendente = escolha["escolhida"], medidas(item), bool(item.get("a_cotar")), falta_a_medida(item)
    if a_cotar and not (faixas and pg.pode):       # nenhuma medida deu um valor que sirva, e o motivo vem logo abaixo
        return ""
    if not faixas or not pg.pode:
        usa = "Ninguém escolheu ainda, e por isso as compras achadas não estão no valor." if pendente else f"O valor usa: <b>{_e(escolhida)}</b>."
        return f'<p class="sem-comparacao medida-usada">{icone("info")}<span>{_e(escolha["frase"])} {usa}</span></p>'

    def uma(f: dict) -> str:
        dentro = f'<b>{_e(f["nome"])}</b><span>{dinheiro(f["meio"])}</span><small>{quantos(f["quantos"], "compra", "compras")}</small>'
        if f["nome"] == escolhida and pendente:
            dentro += f'<small class="marca">{icone("check")}Mais provável</small>'
        elif f["nome"] == escolhida and not a_cotar:
            return f'<div class="medida escolhida" aria-current="true">{dentro}<small class="marca">{icone("check")}No valor</small></div>'
        return formulario(pg, item, "escolheu", f'<button class="medida" type="submit" aria-label="Usar {_e(f["nome"])}, {dinheiro(f["meio"])}">{dentro}</button>', texto=f["nome"])
    como = (f"Qual é a deste item? {'Sem a resposta ele fica sem valor, e a etapa não segue.' if item['falta'] == 'medida' else 'Sem a resposta as compras achadas não entram no valor.'} "
            "Se não for nenhuma destas, peça o preço às empresas." if pendente else "Nenhuma está no valor. Se for uma destas, escolha." if a_cotar else "Você escolheu a marcada." if escolha["da_pessoa"]
            else "O valor já é o de uma. Só troque se a compra for de outra forma." if escolha.get("o_pedido_diz")
            else f"A marcada é a mais {'provável' if escolha.get('provavel') else 'comprada'}, e já está no valor. Se for ela, siga em frente.")
    titulo = "Escolha a medida" if pendente or a_cotar else "Medida usada no valor"
    return (f'<section class="parte-do-item escolha-da-medida"><h3>{titulo}</h3><p>{_e(escolha["frase"])} {como}</p>'
            f'<div class="medidas">{"".join(uma(f) for f in faixas)}</div></section>')


def aviso_de_valor_incerto(item: dict) -> str:
    return f'<p class="sem-comparacao valor-incerto">{icone("alert")}<span>{_e(item["incerto"]["frase"])}</span></p>' if item.get("incerto") else ""


def precos_achados(pg: Pagina, item: dict) -> str:
    # o que fazer é instrução para quem está com a pesquisa. Ela não entra na planilha nem na tabela do processo
    faca = f'<p class="o-que-fazer">{icone("alert")}<span>{_e(item["o_que_fazer"])}</span></p>' if item["o_que_fazer"] and pg.pode else ""
    novos = sorted([*item["precos"], *item["cotacoes"]], key=lambda p: p["dia"], reverse=True)
    dentro, fora = [p for p in novos if p["usa"]], [p for p in novos if not p["usa"]]
    if item.get("sem_comparacao"):      # o serviço feito para um contrato só: a frase fica no lugar da lista, e abaixo dela só entram as respostas das empresas
        return (f'<p class="sem-comparacao">{icone("info")}<span>{_e(item["sem_comparacao"])}</span></p>{faca}'
                + (f'<h3>{quantos(len(novos), "resposta de empresa", "respostas de empresas")}</h3>{tabela_dos_precos(pg, item, novos, "Respostas das empresas")}' if novos else ""))
    if not novos:
        return f"<p>Nenhuma compra pública parecida apareceu na base.</p>{faca}"
    longe = f'<p class="sem-comparacao valor-incerto">{icone("alert")}<span>{_e(item["a_cotar"])}</span></p>' if item.get("a_cotar") else ""
    saida = f'{longe}{faca}<h3>{quantos(len(dentro), "preço que vale", "preços que valem")}</h3>'
    saida += tabela_dos_precos(pg, item, dentro, "Preços que valem") if dentro else ""
    if fora:
        saida += (f'<details class="mais-precos"{"" if dentro else " open"}><summary>{quantos(len(fora), "preço ficou", "preços ficaram")} de fora da conta. Veja o motivo de cada um.</summary>'
                  f'{tabela_dos_precos(pg, item, fora, "Preços de fora da conta")}</details>')
    return saida


def justificativa(pg: Pagina, item: dict) -> str:
    """O item com um ou dois preços segue com a justificativa (decreto 826/2023, art. 6º, § 6º). Ela já vem escrita, e a pessoa usa como está ou muda. Sem preço nenhum, justificar não resolve."""
    escrita = item["justificativa"] or item["justificativa_do_sistema"]
    if not item["valem"] or (item["valem"] >= MINIMO and not escrita):
        return ""
    if not pg.pode or item["valem"] >= MINIMO:
        return f'<section class="parte-do-item"><h3>Justificativa</h3><p class="justificativa">{_e(escrita or "A secretaria ainda não justificou este item.")}</p></section>'
    gravada, escrita = escrita, pg.do_item(item, "justificou").get("texto", escrita)
    campo = f'justificativa-{item["item_id"]}'
    explica = "Esta justificativa já está gravada. Você pode mudar o texto." if item["justificativa"] else "O texto já vem pronto. Use como está ou mude o que quiser."
    return ('<section class="parte-do-item"><h3>Justificativa de menos de três preços</h3>' + formulario(
        pg, item, "justificou", f'<div class="br-textarea"><label for="{campo}">{explica}</label><textarea id="{campo}" name="texto" rows="4" maxlength="2000" required '
        f'data-falta="Escreva a justificativa.">{_e(escrita)}</textarea></div><div class="acoes-linha"><button class="br-button {"secondary" if item["justificativa"] else "primary"}" type="submit">'
        f'{"Gravar a mudança" if item["justificativa"] else "Usar esta justificativa"}</button></div>', classe="justificar",
        extra=' data-so-se-mudar="Mude o texto para gravar."' if item["justificativa"] and escrita == gravada else "") + "</section>")


def prontas(itens: list[dict]) -> list[dict]:
    """Os itens que só esperam a justificativa, com o texto do sistema já escrito."""
    return [i for i in itens if i["falta"] == "justificativa" and i["justificativa_do_sistema"]]


def usar_todas(pg: Pagina, itens: list[dict]) -> str:
    """Um botão só para as justificativas que já estão escritas. Com uma, o botão de dentro do item basta."""
    n = len(prontas(itens))
    if not pg.pode or pg.procura or n < 2:
        return ""
    return (f'<form class="usar-todas" method="post" action="{_e(pg.base)}{tc.PRECOS}">{tc.escondidos(pg.cascata, pg.compra, pg.de, acao="justificou_todas")}'
            f'<p>{n} itens têm menos de três preços e já estão com a justificativa escrita. Você pode ler cada uma dentro do item.</p>'
            f'<button class="br-button primary" type="submit">Usar as {n} justificativas</button></form>')


# ---------------------------------------------------------------------------------------------------------
# Dentro do item: o pedido de preço às empresas.

PRAZO_DA_RESPOSTA = 5       # dias úteis que o pedido já vem dando à empresa. O decreto pede prazo compatível com o que se compra e não diz o número (art. 5º, § 2º, I): a pessoa troca o dia


FERIADOS = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)}      # os nacionais de dia fixo. Os de Contagem entram com o pacote do edital (regras_do_edital.py)


def dia_util_depois(hoje: date, dias: int) -> date:
    while dias:
        hoje += timedelta(days=1)
        dias -= hoje.weekday() < 5 and (hoje.month, hoje.day) not in FERIADOS
    return hoje


def nome_da_prefeitura(cascata: dict) -> str:
    nome = cascata["prefeitura"]["nome"]
    return nome if nome.lower().startswith("prefeitura") else f"Prefeitura de {nome}"


def ultimo_dia_da_resposta() -> str:
    return visual.data_br(dia_util_depois(tc.agora().date(), PRAZO_DA_RESPOSTA))


def e_servico(compra: dict, item: dict) -> bool:
    """O item de serviço no Catálogo Federal, e o que está fora dele mas a pesquisa disse que é trabalho feito para um contrato só."""
    return bool(item.get("sem_comparacao")) or any(i["id"] == item["item_id"] and i["tipo"] == "servico" for i in compra["itens"])


def texto_do_pedido(pg: Pagina, item: dict) -> str:
    """O pedido pronto para mandar, com o que o decreto 826/2023 exige na resposta (art. 5º, § 2º, II) e o que a empresa precisa saber para dar o preço (art. 4º)."""
    prefeitura, secretaria = nome_da_prefeitura(pg.cascata), pg.compra["processo"]["secretaria"]
    descricao = f'Descrição: {item["descricao"]}\n' if item["descricao"] and item["descricao"] != item["texto"] else ""
    servico, depende = e_servico(pg.compra, item), preparo_dos_precos.do_que_depende(item.get("sem_comparacao"))
    entrega = (pg.compra.get("pedido") or {}).get("entrega") or {}
    cidade = f"{prefeitura.removeprefix('Prefeitura de ')}, Minas Gerais"
    onde = entrega["texto"] + ("" if cidade.split(",")[0].lower() in entrega["endereco"].lower() else f" A cidade é {cidade}.") if entrega.get("endereco") and entrega.get("confirmado") else f'{"Local do serviço" if servico else "Local de entrega"}: {cidade}'
    muda = f"O preço depende do tamanho do trabalho: {depende}. Escreva na proposta a medida que você considerou em cada um.\n" if depende else ""
    pede = (("A descrição do serviço, o preço de uma unidade e o preço total, com todos os custos e os impostos.", "O prazo para começar e para terminar, a garantia e a forma de pagamento.") if servico
            else ("A descrição do item, o preço de uma unidade e o preço total, com o frete e os impostos.", "O prazo de entrega, a garantia e a forma de pagamento."))
    return (f'Assunto: Pedido de preço de {item["texto"]}\n\nPrezados,\n\nA {prefeitura}, pela {secretaria}, está pesquisando preços para uma compra e pede a sua proposta para este item.\n\n'
            f'Item: {item["texto"]}\n{descricao}Quantidade: {quantidade(item)}\n{onde}\n{muda}\nEscreva na proposta:\n'
            f"1. {pede[0]}\n2. {pede[1]}\n"
            "3. O CNPJ ou o CPF, o endereço, o e-mail e o telefone.\n4. A data da proposta.\n5. O nome completo e o cargo de quem assina.\n\n"
            f"Mande a proposta em PDF, em resposta a esta mensagem, até {ultimo_dia_da_resposta()}.\n\n"
            "Esta pesquisa serve para calcular o valor estimado da compra e não obriga a prefeitura a comprar.\n\n"
            f'Atenciosamente,\n{pg.cascata["usuario"]["nome"]}\n{secretaria}\n{prefeitura}')


def _nome_da_empresa(e: dict) -> str:
    return f'{_e(e["empresa"])}{tc._se(_e(cnpj_escrito(e.get("cnpj") or "")), "<span>", "</span>")}'


PELO_CNPJ = " | CNPJ "


def na_lista(item: dict, e: dict) -> str:
    """O nome que escolhe a empresa na lista das consultadas. Quando outra da lista tem o mesmo nome, ele leva o CNPJ junto."""
    repete = sum(x["empresa"] == e["empresa"] for x in item["consultadas"]) > 1
    return e["empresa"] + (PELO_CNPJ + cnpj_escrito(e["cnpj"]) if repete and e["cnpj"] else "")


def quem_ja_vendeu(pg: Pagina, item: dict) -> str:
    """As empresas que já venderam o item a uma prefeitura, para a pessoa saber a quem pedir."""
    if not item["quem_vendeu"]:
        return '<p>Nenhuma empresa que já vendeu este item apareceu na base. Peça o preço a empresas da região.</p>'

    def acao(e: dict) -> str:
        if any(mesma_empresa(e, x) for x in item["consultadas"]):
            return tc.etiqueta("info", "check", "Consultada")
        # o CNPJ que a fonte escreveu errado (4 das 268.957 empresas da base) não segura o botão: a empresa entra na lista pelo nome
        return formulario(pg, item, "consultou", '<button class="br-button secondary small" type="submit">Mandei o pedido hoje</button>', empresa=e["empresa"], cnpj=e["cnpj"] if cnpj_fecha(e["cnpj"] or "") else "",
                          dia=visual.data_br(tc.agora().date()))

    linhas = "".join(f'<tr><td>{_nome_da_empresa(e)}</td><td>{_e(e.get("cidade") or "")}</td><td>{dia_br(e["dia"])}</td><td class="num">{dinheiro(e["preco"])}</td><td>{acao(e)}</td></tr>'
                     for e in item["quem_vendeu"] if e["empresa"])
    return _tabela("Empresas que já venderam este item", item, (("Empresa", ""), ("Cidade que comprou", ""), ("Última venda", ""), ("Preço", "num"), ("Pedido", "")), linhas)


def _tabela(nome: str, item: dict, colunas: tuple[tuple[str, str], ...], linhas: str) -> str:
    cabeca = "".join(f'<th scope="col"{classe and f" class={classe}"}>{c}</th>' for c, classe in colunas)
    return (f'<h4>{nome}</h4><div class="br-table tabela-das-empresas"><div class="responsive" tabindex="0" role="region" aria-label="{nome}: {_e(item["texto"])}"><table><thead><tr>{cabeca}</tr></thead>'
            f"<tbody>{linhas}</tbody></table></div></div>")


def empresas_consultadas(pg: Pagina, item: dict) -> str:
    """Quem recebeu o pedido, com a data, e se respondeu. O decreto 826/2023 pede no processo a relação de quem não respondeu (art. 5º, § 2º, IV)."""
    if not item["consultadas"]:
        return "<h4>Empresas consultadas</h4><p>Nenhuma empresa foi consultada para este item.</p>"

    def linha(e: dict) -> str:
        resposta = tc.etiqueta("ok", "check", "Respondeu") + f'<span>em {dia_br(e["respondeu_em"])}</span>' if e["respondeu_em"] else tc.etiqueta("aviso", "clock", "Não respondeu")
        botoes = ""
        if pg.pode and not e["respondeu_em"]:
            destino = tc.endereco(pg.base, tc.PRECOS, pg.compra["processo"]["id"], de=pg.de, item=item["item_id"], empresa=na_lista(item, e))
            botoes = (f'<div class="acoes-linha"><a class="br-button secondary small" href="{destino}#resposta-{item["item_id"]}" data-responde="{_e(na_lista(item, e))}" data-onde="resposta-{item["item_id"]}">Anotar a resposta</a>'
                      + formulario(pg, item, "desfez_a_consulta", '<button class="br-button small" type="submit">Tirar da lista</button>', consulta_id=e["id"]) + "</div>")
        return (f'<tr><td>{_nome_da_empresa(e)}</td><td>{dia_br(e["pedido_em"]) if e["pedido_em"] else "Dia não anotado"}</td><td>{resposta}</td>{f"<td>{botoes}</td>" if pg.pode else ""}</tr>')

    return _tabela(f'Empresas consultadas ({len(item["consultadas"])})', item, (("Empresa", ""), ("Pedido mandado em", ""), ("Resposta", ""), *((("Mudar", ""),) if pg.pode else ())),
                   "".join(linha(e) for e in item["consultadas"]))


def _campo(id_: str, nome: str, rotulo: str, valor: str = "", falta: str = "", mais: str = "") -> str:
    obrigatorio = f' required data-falta="{_e(falta)}"' if falta else ""
    return f'<div class="br-input"><label for="{id_}">{_e(rotulo)}</label><input id="{id_}" name="{nome}" type="text" value="{_e(valor)}"{obrigatorio}{mais}></div>'


def _campo_do_dia(id_: str, rotulo: str, escrito: str, falta: str) -> str:
    campo = visual._campo_data(id_, "dia", rotulo, "")
    return campo.replace('value=""', f'value="{_e(escrito)}" required data-falta="{_e(falta)}"')


def _campo_do_prazo(n: int) -> str:
    """O último dia para a empresa responder. O compra.js troca o dia no texto do pedido quando a pessoa muda este."""
    dia = ultimo_dia_da_resposta()
    return visual._campo_data(f"prazo-{n}", "prazo", "Último dia para a empresa responder", "").replace('value=""', f'value="{dia}" data-prazo-do-pedido="pedido-{n}" data-no-texto="{dia}"')


def outra_empresa(pg: Pagina, item: dict) -> str:
    n, escrito = item["item_id"], pg.do_item(item, "consultou")
    campos = (_campo(f"consultada-{n}", "empresa", "Empresa", escrito.get("empresa", ""), ESCREVA_A_EMPRESA, ' maxlength="160"')
              + _campo(f"cnpj-{n}", "cnpj", "CNPJ, se souber", escrito.get("cnpj", ""), mais=' maxlength="24" autocapitalize="characters"')
              + _campo_do_dia(f"pedido-em-{n}", "Dia em que o pedido foi mandado", escrito.get("dia", ""), "Escreva o dia do pedido."))
    return (f'<details class="mais-precos"{" open" if escrito else ""}><summary>Anotar outra empresa que recebeu o pedido</summary>'
            + formulario(pg, item, "consultou", f'{campos}<button class="br-button secondary" type="submit">Pôr na lista</button>', classe="campos-em-linha") + "</details>")


def _campo_do_arquivo(id_: str) -> str:
    """A escolha do arquivo. O campo do navegador fala a língua do computador, e por isso quem aparece é o botão. O compra.js mostra o nome, deixa tirar e avisa do tamanho antes do envio.
    O arquivo é obrigatório porque o decreto 826/2023 pede proposta formal (art. 5º, § 2º, II) e os documentos que dão suporte ao valor (art. 3º, VII)."""
    return (f'<div class="campo-do-arquivo" data-arquivo data-limite="{ARQUIVO_MAXIMO}" data-grande="O arquivo tem {{tamanho}}, e o limite é de {ARQUIVO_MAXIMO // 1_000_000} MB. Escolha um menor." '
            f'data-outro-tipo="Escolha um PDF ou uma foto em PNG ou JPG."><span class="rotulo" id="{id_}-rotulo">Proposta da empresa, em PDF, PNG ou JPG, de até {ARQUIVO_MAXIMO // 1_000_000} MB. '
            f'O decreto 826/2023 pede este arquivo no processo (art. 3º, VII).</span><input class="sr-only" id="{id_}" name="arquivo" type="file" accept="{",".join(TIPOS_DO_ARQUIVO)}" required '
            f'data-falta="Anexe a proposta da empresa." aria-labelledby="{id_}-rotulo"><div class="acoes-linha"><label class="br-button secondary" for="{id_}">Escolher o arquivo</label>'
            '<span data-nome role="status">Nenhum arquivo escolhido.</span><button class="br-button small" type="button" data-tira-arquivo hidden>Tirar o arquivo</button></div></div>')


def quem_respondeu(pg: Pagina, item: dict, escrito: dict[str, str]) -> str:
    """De que empresa é a resposta. Quem recebeu o pedido se escolhe na lista, e assim o nome escrito de outro jeito não deixa a empresa como quem não respondeu. Só outra empresa se escreve."""
    n, esperam, ja = item["item_id"], [], []
    for e in item["consultadas"]:
        (ja if e["respondeu_em"] else esperam).append((na_lista(item, e), na_lista(item, e) + (", que já respondeu" if e["respondeu_em"] else "")))
    conhecidas = [nome for nome, _ in (*esperam, *ja)]
    veio = escrito.get("empresa", "") or (pg.empresa if pg.abre == n else "")
    da_lista = escrito.get("da_lista") or (veio if veio in conhecidas else OUTRA if veio else esperam[0][0] if len(esperam) == 1 else "")
    nomes = dict.fromkeys(e["empresa"] for e in item["quem_vendeu"] if e["empresa"] and e["empresa"] not in conhecidas)
    sugestoes = f'<datalist id="empresas-{n}">{"".join(f"<option value={chr(34)}{_e(x)}{chr(34)}></option>" for x in nomes)}</datalist>' if nomes else ""
    lista, some = "", conhecidas and da_lista != OUTRA
    if conhecidas:
        lista = visual._campo_select(f"quem-{n}", "da_lista", "Empresa que respondeu", [("", "Escolha a empresa"), *esperam, *ja, (OUTRA, "Outra empresa")], da_lista,
                                     atributos=' required data-falta="Escolha a empresa que respondeu." data-quem-respondeu')
    campo = _campo(f"empresa-{n}", "empresa", "Nome da outra empresa" if conhecidas else "Empresa", "" if some else veio, "" if some else ESCREVA_A_EMPRESA,
                   f' maxlength="160"{f" list=empresas-{n}" if nomes else ""}{" data-falta=" + chr(34) + ESCREVA_A_EMPRESA + chr(34) if some else ""}')
    return f'<div class="quem-respondeu">{lista}<div data-so-outra{" hidden" if some else ""}>{campo}{sugestoes}</div></div>'


def resposta(pg: Pagina, item: dict) -> str:
    """O lugar de anotar o preço que a empresa mandou. A resposta entra na mesma tabela dos preços achados.
    O envio sai sem trocar de página (data-ui-envia): recusado, ou com o sistema fora do ar, o arquivo continua escolhido e o que a pessoa escreveu continua no lugar."""
    n, escrito = item["item_id"], pg.do_item(item, "cotou")
    campos = (quem_respondeu(pg, item, escrito)
              + _campo(f"cnpj-da-resposta-{n}", "cnpj", "CNPJ, se tiver", escrito.get("cnpj", ""), mais=' maxlength="24" autocapitalize="characters"')
              + _campo(f"valor-{n}", "valor", "Preço de uma unidade, em reais", escrito.get("valor", ""), "Escreva o preço de uma unidade.", ' maxlength="20" inputmode="decimal" placeholder="0,00"')
              + _campo_do_dia(f"dia-{n}", "Data da proposta", escrito.get("dia", ""), "Escreva a data da proposta."))
    return (f'<h4 id="resposta-{n}">Anotar a resposta de uma empresa</h4>' + formulario(
        pg, item, "cotou", f'{campos}{_campo_do_arquivo(f"arquivo-{n}")}<button class="br-button primary" type="submit">Anotar a resposta</button>', classe="campos-em-linha",
        extra=f' enctype="multipart/form-data" {visual.FICA_NA_PAGINA}'))


def pedir(pg: Pagina, item: dict) -> str:
    """O caminho de quem não tem três preços: o texto pronto, a quem mandar, quem já foi consultado e o que a empresa respondeu."""
    if not pg.pode:
        return f'<section class="parte-do-item">{empresas_consultadas(pg, item)}</section>'
    n = item["item_id"]
    texto = texto_do_pedido(pg, item)
    depende = preparo_dos_precos.do_que_depende(item.get("sem_comparacao"))
    completa = f'<p class="o-que-fazer">{icone("alert")}<span>Se você já sabe a medida de cada um destes, escreva no texto antes de copiar, porque o preço depende dela: {_e(depende)}.</span></p>' if depende else ""
    dentro = (f'<p>Mande o pedido por e-mail ou por ofício a pelo menos três empresas. O texto está pronto, e você pode mudar antes de copiar.</p>{completa}'
              f'{_campo_do_prazo(n)}<div class="br-textarea"><label for="pedido-{n}">Texto do pedido</label><textarea id="pedido-{n}" class="texto-do-pedido" rows="{texto.count(chr(10)) + 2}" data-ui-nao-guarda>{_e(texto)}</textarea></div>'
              f'<div class="acoes-linha"><button class="br-button secondary" type="button" data-copia="pedido-{n}" data-copiado="Pedido copiado.">Copiar o pedido</button><span class="copiou" role="status"></span></div>'
              f'{quem_ja_vendeu(pg, item)}{empresas_consultadas(pg, item)}{outra_empresa(pg, item)}{resposta(pg, item)}')
    aberto = item["valem"] < MINIMO or bool(item["consultadas"]) or bool(pg.escrito and pg.escrito.get("item") == str(n))
    return f'<section class="parte-do-item"><details class="mais-precos pedir"{" open" if aberto else ""}><summary>Pedir o preço às empresas</summary><div class="pedir-dentro">{dentro}</div></details></section>'


def o_que_mudou(pg: Pagina, item: dict) -> str:
    """O que a última pesquisa trocou neste item: o valor antes e depois, os preços que entraram e os que saíram, com a compra de cada um e o porquê."""
    m, listas = item["mudou"], item["mudancas"]
    if not mudou_de_valor(item):
        return ""
    antes, agora = (dinheiro(m[k]) or "sem preço" for k in ("antes", "agora"))
    valor = f"O preço de cada um foi de <strong>{antes}</strong> para <strong>{agora}</strong>." if antes != agora else f"O preço de cada um continua em <strong>{agora}</strong>."

    def lista_de(precos: list[dict], um: str, varios: str) -> str:
        linhas = "".join(f'<li><strong>{dinheiro(p["vale"])}</strong><div>{_origem(pg.base, pg.compra, p)}<span>{dia_br(p["dia"])}</span>' + (f'<span>{_e(p["motivo"])}</span>' if p["motivo"] else "") + "</div></li>"
                         for p in precos)
        return f'<h4>{quantos(len(precos), um, varios)}</h4><ul class="precos-que-mudaram">{linhas}</ul>' if precos else ""
    titulo = f'O que mudou na pesquisa nova de {quando(m["em"])}' if m["a_pedido"] else f'O preço provisório se completou em {quando(m["em"])}'
    return (f'<section class="parte-do-item o-que-mudou"><h3>{titulo}</h3><p>{valor}</p>{lista_de(listas["entrou"], "preço entrou na conta", "preços entraram na conta")}'
            f'{lista_de(listas["saiu"], "preço saiu da conta", "preços saíram da conta")}</section>')


def aviso_do_provisorio(pg: Pagina, item: dict) -> str:
    if not item["provisorio"]:
        return ""
    depois = ("Quando ela voltar, o preço se completa sozinho, uma vez só, e a página avisa." if item["espera"]
              else "Você já mexeu neste item, e por isso ele não muda sozinho. Para completar, peça uma pesquisa nova no alto da lista." if pg.pode else "")
    como = ("Este preço é provisório: a conferência das compras não respondeu, e pode haver compra de outro produto na conta." if preco_provisorio(item)
            else "A conferência das compras não respondeu, e a busca sozinha não achou preço que valha para este item.")
    return f'<p class="sem-comparacao preco-provisorio">{icone("alert")}<span>{como} {depois}</span></p>'


def dentro_do_item(pg: Pagina, item: dict) -> str:
    descricao = f'<p class="descricao">{_e(item["descricao"])}</p>' if item["descricao"] and item["descricao"] != item["texto"] else ""
    return f'{descricao}{aviso_do_provisorio(pg, item)}{o_que_mudou(pg, item)}{escolha_da_medida(pg, item)}{aviso_de_valor_incerto(item)}<section class="parte-do-item">{precos_achados(pg, item)}</section>{justificativa(pg, item)}{pedir(pg, item)}'


# ---------------------------------------------------------------------------------------------------------
# O que a pessoa faz num item.

FEITOS = {"tirou": "Preço tirado da conta.", "pos": "Preço de volta na conta.", "justificou": "Justificativa gravada.", "justificou_todas": "Justificativas gravadas.",
          "cotou": "Resposta da empresa anotada.", "desfez_a_cotacao": "Resposta desfeita.", "consultou": "Empresa anotada na lista das consultadas.", "desfez_a_consulta": "Empresa tirada da lista.",
          "pediu_de_novo": "Pesquisa nova pedida.", "escolheu": "Medida trocada, e o valor já mudou."}


def anotar(tela: Any, fonte: Any, usuario_id: int, compra: dict, quem: dict, campos: dict[str, str]) -> str:
    """Grava o que a pessoa fez num item. Devolve a frase do erro, ou nada quando gravou. Fora da vez dela, nada muda: o preço que o setor de compras confere não pode mexer."""
    if not etapas.pode_mexer_nos_precos(quem, compra):
        return NAO_E_A_VEZ
    acao, item, numero = campos["acao"], inteiro(campos.get("item")), compra["processo"]["id"]
    if acao == "justificou_todas":
        return fonte.justificar_todas(usuario_id, numero).get("recusado", "")
    if acao == "pediu_de_novo":
        return fonte.pesquisar_de_novo(usuario_id, numero).get("recusado", "")
    if item is None:
        return "O pedido veio incompleto, e nada foi gravado."
    mais: dict[str, Any] = {}
    if acao == "cotou":
        if not (da_lista := campos.get("da_lista", OUTRA)):
            return "Escolha a empresa que respondeu. Nada foi gravado ainda."
        nome, _, cnpj = da_lista.partition(PELO_CNPJ)
        campos = {**campos, "empresa": campos.get("empresa", "") if da_lista == OUTRA else nome, "cnpj": campos.get("cnpj") or cnpj}
    if acao in ("cotou", "consultou"):
        dia = tela._data(campos.get("dia", ""))
        if dia is None:
            return visual.ESCREVA_O_DIA + " Nada foi gravado ainda."
        mais = {"empresa": campos.get("empresa", ""), "dia": dia.isoformat()}
    if acao == "consultou":
        return fonte.anotar_consulta(usuario_id, numero, item, acao, **mais, cnpj=campos.get("cnpj", "")).get("recusado", "")
    if acao == "desfez_a_consulta":
        return fonte.anotar_consulta(usuario_id, numero, item, "desfez", consulta_id=inteiro(campos.get("consulta_id")) or 0).get("recusado", "")
    if acao == "cotou":
        valor = tela._valor(campos.get("valor", ""))
        if not valor:
            return "Escreva o preço de uma unidade, como 1.234,56. Nada foi gravado ainda."
        mais |= {"valor": str(valor), **({"cnpj": campos["cnpj"]} if campos["cnpj"] else {})}
        if campos.get("arquivo_grande"):
            return f"O arquivo passa de {ARQUIVO_MAXIMO // 1_000_000} MB. Mande um menor. Nada foi gravado ainda."
        if not campos.get("arquivo_base64"):
            return "Anexe a proposta da empresa, em PDF, PNG ou JPG. Nada foi gravado ainda."
        mais["anexo"] = {"nome": campos["arquivo_nome"], "base64": campos["arquivo_base64"]}
    if acao in ("tirou", "pos", "desfez_a_cotacao"):
        mais["preco_id"] = inteiro(campos.get("preco_id", "").removeprefix("-"))
        if mais["preco_id"] is None:
            return "O pedido veio incompleto, e nada foi gravado."
        mais["preco_id"] *= -1 if campos["preco_id"].startswith("-") else 1       # o preço do Portal Nacional tem número negativo
    if acao in ("tirou", "justificou", "escolheu"):
        mais["texto"] = campos.get("texto", "")
        if acao == "justificou" and not mais["texto"]:
            return "Escreva a justificativa. Nada foi gravado ainda."
    r = fonte.anotar_preco(usuario_id, numero, item, acao, **mais)
    return r.get("recusado", "")


# ---------------------------------------------------------------------------------------------------------
# A página.

def aviso_do_alto(compra: dict, quem: dict, s: dict, minha: bool, pesquisa: dict | None, procura: bool = False) -> str:
    """O aviso segue a etapa: o que já passou, o que ainda não começou, o motivo da devolução ou o que falta agora."""
    if etapas.ORDEM[s["etapa"]] > etapas.ORDEM["pesquisa-de-precos"]:
        return tc.recado("success", "A pesquisa de preços está fechada.", f'A compra está na etapa {s["numero"]} de 9: {_e(s["nome"])}.')
    if s["etapa"] != "pesquisa-de-precos":
        return tc.recado("info", "A pesquisa de preços ainda não começou.", "Ela começa depois da aprovação do estudo técnico.")
    if s["momento"] == "corrigir":
        return tc.recado("danger", "A pesquisa de preços foi devolvida para corrigir.", f'Motivo: {_e(s["motivo"])}')
    if not minha:
        return tc.recado("info", s["falta"], _e(tc.com_quem(compra, quem, s)) + ".")
    if procura and pesquisa and any(i["pedida"] for i in pesquisa["itens"]):
        return tc.recado("info", "Estamos fazendo a pesquisa nova.", "Os preços de antes valem até ela terminar. O que mudar aparece na lista sozinho.")
    if procura or pesquisa is None:
        return tc.recado("info", PROCURANDO, "Eles aparecem na lista sozinhos. Você já pode abrir os itens que estão prontos.")
    faltam = pesquisa["faltam"]
    if s["momento"] == "aprovar":
        return tc.recado("info", "A secretaria mandou a pesquisa de preços.", "Confira o preço de cada item. Depois feche o valor ou devolva com o motivo.")
    if faltam:
        return tc.recado("warning", f'{"Falta resolver 1 item" if faltam == 1 else f"Faltam resolver {faltam} itens"} para enviar.', "Cada item precisa de três preços ou da justificativa."
                         + (" O serviço feito só para este contrato precisa do preço de empresas." if any(i["falta"] == "sem_preco" and i.get("sem_comparacao") for i in pesquisa["itens"]) else ""))
    return tc.recado("info", "Todos os itens têm preço.", "Confira e envie ao setor de compras.")


def fim(base: str, cascata: dict, compra: dict, pesquisa: dict | None, s: dict, de: str, minha: bool, devolvendo: bool, procura: bool = False) -> str:
    """O total e os botões que andam com a compra. Enviar só acende quando nenhum item segura o envio, e o total só aparece com todos os preços."""
    botoes = devolver = ""
    numero, faltam = compra["processo"]["id"], [i for i in (pesquisa or {}).get("itens", []) if i["falta"]]
    if minha and s["momento"] in ("conferir", "corrigir"):
        porque = PROCURANDO if procura or not faltam else "Falta resolver: " + ", ".join(i["texto"][:60] for i in faltam[:3]) + "."
        preso = f' disabled title="{_e(porque)}"' if faltam or not pesquisa else ""
        botoes = (f'<form method="post" action="{_e(base)}{tc.PRECOS}">{tc.escondidos(cascata, compra, de, acao="enviou", por=etapas.SECRETARIA, etapa="pesquisa-de-precos")}'
                  f'<button class="br-button primary" type="submit"{preso}>Enviar ao setor de compras</button></form>')
    elif minha and s["momento"] == "aprovar":
        abre = tc.endereco(base, tc.PRECOS, numero, de=de, devolver=1) + "#fim"
        botoes = tc.botoes_de_responder(base, cascata, compra, rota=tc.PRECOS, de=de, por=etapas.COMPRAS, sim="Fechar o valor", abre_devolver=abre)
        devolver = tc.formulario_de_devolver(base, cascata, compra, rota=tc.PRECOS, de=de, por=etapas.COMPRAS, aberto=devolvendo, para_quem="à secretaria")
    quantos_provisorios = 0 if procura or not pesquisa else sum(map(preco_provisorio, pesquisa["itens"]))
    provisorios = f' <small class="nota-do-preco">com {quantos(quantos_provisorios, "preço provisório", "preços provisórios")}</small>' if quantos_provisorios else ""
    fora = f' <small class="nota-do-preco embaixo">{_e(fora_do_total(pesquisa["itens"]))}</small>' if pesquisa and not procura and any(i["total"] is None for i in pesquisa["itens"]) else ""
    total = f'<p class="valor-da-compra">Valor da compra: <strong>{"procurando os preços" if procura else dinheiro(pesquisa["total"])}</strong>{provisorios}{fora}</p>' if pesquisa else ""
    mapa = tc.botao_de_baixar(base, compra, MAPA) if pesquisa and not procura else ""  # com preço ainda chegando, o mapa sairia pela metade
    return f'<section class="fim-do-documento" id="fim">{total}<div class="acoes-linha">{botoes}{mapa}{tc.botao_de_voltar(base, compra, de)}</div>{devolver}</section>'


def por_chegar(situacao: dict, pesquisa: dict, confere: bool) -> frozenset[int]:
    """Os itens cujo preço ainda se procura: o que ninguém pesquisou e, quando há um modelo que confere as compras achadas, o que espera por ele: o provisório e o que a pessoa
    pediu de novo."""
    if not etapas.ainda_procura_precos(situacao):
        return frozenset()
    return frozenset(i["item_id"] for i in pesquisa["itens"] if i["falta"] == "sem_pesquisa" or (confere and i["espera"]))


def _itens_do_endereco(texto: str) -> list[int]:
    """Os números dos itens que a página põe no endereço, separados por traço."""
    return [n for n in map(inteiro, texto.split("-")) if n]


def chegada(pg: Pagina, pesquisa: dict, esperam: str, so_atencao: bool) -> dict:
    """O que o compra.js põe na página aberta, sem ela abrir de novo: a linha de cada item que ele ainda esperava e já está pronto, e o que muda em volta da lista.
    Enquanto falta preço só a contagem anda. Com o último entram o aviso do alto, os botões da lista, o total, o envio e qual item abre para quem só esperou."""
    s, quem, pedidos = etapas.situar(pg.compra), pg.cascata["usuario"], set(_itens_do_endereco(esperam))
    minha = s["etapa"] == "pesquisa-de-precos" and etapas.e_a_vez_de(quem, pg.compra, s)
    volta = {"conta": quantos_ja(pg, pesquisa["itens"])} if pg.procura else {
        "alto": aviso_do_alto(pg.compra, quem, s, minha, pesquisa), "barra": barra(pg, pesquisa["itens"], so_atencao), "fim": fim(pg.base, pg.cascata, pg.compra, pesquisa, s, pg.de, minha, False)}
    return {"itens": [linha_do_item(pg, i, False) for i in pesquisa["itens"] if i["item_id"] in pedidos - pg.procura], "partes": volta, "faltam": len(pg.procura),
            # o preço que o banco achou sozinho entra só na linha, como provisório. O item continua esperando a conferência, e o que há dentro dele também
            **({"mostrados": mostrados, "provisorios": [linha_do_item(pg, i, False) for i in pesquisa["itens"] if i["item_id"] in pg.procura.intersection(mostrados) and preco_provisorio(i)]}
               if (mostrados := pesquisa.get("mostrados")) else {}),
            **({} if pg.procura else {"abre": o_primeiro_que_falta(pesquisa["itens"])})}


def pagina(*, base: str, cascata: dict, compra: dict, pesquisa: dict | None, de: str, devolvendo: bool = False, abre: int | None = None, so_atencao: bool = False,
           aviso: str = "", erro: str = "", escrito: dict[str, str] | None = None, empresa: str = "", procura: frozenset[int] = frozenset(), confere: bool = False) -> str:
    s, quem = etapas.situar(compra), cascata["usuario"]
    da_vez = s["etapa"] == "pesquisa-de-precos"
    minha, passou = da_vez and etapas.e_a_vez_de(quem, compra, s), etapas.ORDEM[s["etapa"]] > etapas.ORDEM["pesquisa-de-precos"]
    estado = tc.etiqueta("ok", "check", "Fechada") if passou else tc.etiqueta("info", "clock", "Aberta") if da_vez else tc.etiqueta_do_estado("nao")
    pg = Pagina(base, cascata, compra, de, etapas.pode_mexer_nos_precos(quem, compra), escrito or {}, abre, empresa, procura, confere)
    meio = lista(pg, pesquisa, abre=abre, so_atencao=so_atencao) if pesquisa else ""
    da_obra = tc.recado("info", "Obra e serviço de engenharia têm regra própria de preço.", DA_OBRA, tc.botao("Anotar a planilha na página da compra", f'{tc.endereco(base, tc.COMPRA, compra["processo"]["id"])}#obra')) if compra.get("de_obra") and not passou else ""
    corpo = (f'{visual.aviso_certo(aviso, tira="feito") if aviso else ""}{visual.faixa_de_erro(erro) if erro else ""}<div class="cabeca-compra"><h1>Pesquisa de preços</h1>{estado}</div>'
             f'<p class="sub">{_e(compra["processo"]["referencia"])}</p><div data-muda="alto">{aviso_do_alto(compra, quem, s, minha, pesquisa, bool(procura))}</div>{da_obra}{meio}'
             f'<div data-muda="fim">{fim(base, cascata, compra, pesquisa, s, de, minha, devolvendo, bool(procura))}</div>')
    return tc.moldura("Pesquisa de preços", corpo, base=base, cascata=cascata, compra=compra, aqui="precos")


# ---------------------------------------------------------------------------------------------------------
# A tabela para o processo, em planilha e em texto para colar.

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def quem_pesquisou(cascata: dict, compra: dict) -> str:
    """Quem enviou a pesquisa por último. Enquanto ninguém enviou, é quem está com ela aberta."""
    enviou = [a for a in compra["andamentos"] if a["etapa"] == "pesquisa-de-precos" and a["acao"] == "enviou"]
    return (tc.quem_fez(compra, enviou[-1]["usuario_id"], True) if enviou else "") or cascata["usuario"]["nome"]


def tabela_do_processo(cascata: dict, compra: dict, pesquisa: dict) -> dict:
    return tabela_dos_precos_do_processo.documento(compra, pesquisa, quem_pesquisou(cascata, compra), nome_da_prefeitura(cascata))


def pagina_da_tabela(*, base: str, cascata: dict, compra: dict, pesquisa: dict, de: str) -> str:
    """O documento da pesquisa, pronto para copiar. O botão Voltar leva aos preços, e eles continuam sabendo de onde a pessoa veio."""
    numero = compra["processo"]["id"]
    botoes = ('<button class="br-button primary" type="button" data-copia-a-tabela="tabela-do-processo" data-copiado="Tabela copiada. Cole no processo.">Copiar a tabela</button>'
              f'<a class="br-button secondary" href="{tc.endereco(base, tc.PRECOS, numero, planilha=1)}" data-ui-baixa data-aviso="Planilha baixada.">{icone("download")}<span>Baixar a planilha</span></a>'
              f'{tc.botao_de_baixar(base, compra, MAPA)}'
              f'<a class="br-button" href="{tc.endereco(base, tc.PRECOS, numero, de=de)}" data-de-volta>{icone("back")}<span>Voltar para os preços</span></a><span class="copiou" role="status"></span>')
    corpo = (f'<div class="cabeca-compra"><h1>Tabela para o processo</h1></div><p class="sub">{_e(compra["processo"]["referencia"])}</p>'
             + (tc.recado("warning", f'{quantos(pesquisa["faltam"], "item ainda não está resolvido", "itens ainda não estão resolvidos")}.', "A tabela mostra o que há até agora.") if pesquisa["faltam"] else "")
             + (tc.recado("warning", f'{quantos(n, "item está com o preço provisório", "itens estão com o preço provisório")}.', "A tabela diz quais são.") if (n := sum(map(preco_provisorio, pesquisa["itens"]))) else "")
             + f'<div class="acoes-linha acoes-da-tabela">{botoes}</div><section class="tabela-do-processo" id="tabela-do-processo" tabindex="0" aria-label="Pesquisa de preços para o processo">'
             f'{tabela_dos_precos_do_processo.em_html(tabela_do_processo(cascata, compra, pesquisa))}</section>')
    return tc.moldura("Tabela para o processo", corpo, base=base, cascata=cascata, compra=compra, aqui="precos")


def para_baixar(tela: Any, nome: str, tipo: str, em_base64: str) -> dict:
    """Um arquivo como resposta. O nome vai duas vezes no cabeçalho, porque só a segunda forma aceita acento."""
    simples = re.sub(r'[^A-Za-z0-9._ -]', "_", nome)
    r = tela._resposta(200, em_base64, extra={"content-type": tipo, "content-disposition": f"attachment; filename*=UTF-8''{quote(nome)}; filename=\"{simples}\""})
    return {**r, "isBase64Encoded": True}


def baixar_a_proposta(tela: Any, anexo: dict | None) -> dict | None:
    return para_baixar(tela, anexo["nome"], anexo["tipo"], anexo["base64"]) if anexo else None


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    cascata, entrada = ler_cascata(), campos if metodo == "POST" else consulta
    numero, de = tc.numero_da_compra(entrada), entrada.get("de", "")
    de = de if de in tc.VOLTAS and de != "precos" else "compra"
    if numero is None:
        return tc.nao_achou(tela, base, cascata)
    erro, compra = "", None
    if metodo == "POST" and campos.get("acao") in FEITOS:
        compra = fonte.compra(usuario_id, numero)
        if compra is None:
            return tc.nao_achou(tela, base, cascata)
        if not (erro := anotar(tela, fonte, usuario_id, compra, cascata["usuario"], campos)):
            volta = {"processo": numero, "de": de, "item": inteiro(campos.get("item")), "feito": campos["acao"], **{k: 1 for k in ("atencao", "procura") if campos.get(k) == "1" and (k, campos["acao"]) != ("procura", "pediu_de_novo")}}      # a pesquisa nova espera pelo modelo
            onde = f'item-{volta["item"]}' if volta["item"] else "h-precos"
            destino = f"{tc.PRECOS}?{urlencode({k: v for k, v in volta.items() if v})}#{onde}"
            return tela._redireciona(base, destino)
        if campos.get(tela.SEM_SAIR):
            return tela._em_json(400, {"aviso": erro})
    elif metodo == "POST":
        feito, erro = tc.responder(tela, fonte, usuario_id, numero, campos)
        if not erro:
            return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}&feito={feito}")
    if metodo == "GET" and consulta.get("prepara") == "1":
        return tela._em_json(200, fonte.preparar_precos(usuario_id, numero))
    if metodo == "GET" and (qual := inteiro(consulta.get("anexo"))):
        return baixar_a_proposta(tela, fonte.anexo_da_cotacao(usuario_id, numero, qual)) or tc.nao_achou(tela, base, cascata)
    compra = compra or fonte.compra(usuario_id, numero)
    if compra is None:
        return tc.nao_achou(tela, base, cascata)
    s = etapas.situar(compra)
    comecou = etapas.ORDEM[s["etapa"]] >= etapas.ORDEM["pesquisa-de-precos"]
    confere = fonte.confere_os_precos()
    if metodo == "GET" and (dentro := inteiro(consulta.get("dentro"))):
        achado = fonte.precos_do_item(usuario_id, numero, dentro) if comecou else None
        marcar_os_provisorios([achado] if achado else [], confere)
        pg = Pagina(base, cascata, compra, de, etapas.pode_mexer_nos_precos(cascata["usuario"], compra), {}, dentro)
        return tela._resposta(200, dentro_do_item(pg, achado)) if achado else tc.nao_achou(tela, base, cascata)
    para_o_processo = metodo == "GET" and "1" in (consulta.get("planilha"), consulta.get("tabela"))
    # a página abre na hora com o que já está pronto, e o resto chega nela. Com procura=1, que é o fim da espera e o caminho de quem está sem JavaScript, o banco pesquisa o que falta e nada mais se espera
    inteira, abre, so_atencao = para_o_processo or entrada.get("procura") == "1", inteiro(entrada.get("item")), entrada.get("atencao") == "1"
    # sem um modelo que confira, ou com a etapa já passada, não há o que mostrar antes: o preço é o que está guardado
    mostra = _itens_do_endereco(consulta.get("mostra", "")) if consulta.get("chegaram") == "1" and confere and not inteira and etapas.ainda_procura_precos(s) else []
    pesquisa = fonte.precos(usuario_id, numero, so_item=None if para_o_processo else abre or 0, procura=inteira, **({"mostra": mostra} if mostra else {})) if comecou else None
    for _ in range(10):      # a planilha e a folha que vão para o processo precisam da lista inteira
        if not (para_o_processo and pesquisa and any(i["falta"] == "sem_pesquisa" for i in pesquisa["itens"])):
            break
        pesquisa = fonte.precos(usuario_id, numero, so_item=None)
    marcar_os_provisorios(pesquisa["itens"] if pesquisa else [], confere)
    # com procura=1 o banco pesquisa o que cabe em 2 segundos, e o resto segue chegando na página
    procura = por_chegar(s, pesquisa, confere and not inteira) if pesquisa and not para_o_processo else frozenset()
    if metodo == "GET" and pesquisa and consulta.get("chegaram") == "1":
        pg = Pagina(base, cascata, compra, de, etapas.pode_mexer_nos_precos(cascata["usuario"], compra), {}, procura=procura, confere=confere)
        return tela._em_json(200, chegada(pg, pesquisa, consulta.get("esperam", ""), so_atencao))
    if metodo == "GET" and pesquisa and consulta.get("planilha") == "1":
        planilha = tabela_dos_precos_do_processo.em_planilha(tabela_do_processo(cascata, compra, pesquisa))
        return para_baixar(tela, f'Pesquisa de preços {compra["processo"]["referencia"]}.xlsx'.replace("/", "-"), XLSX, base64.b64encode(planilha).decode("ascii"))
    if metodo == "GET" and pesquisa and consulta.get("tabela") == "1":
        return tela._resposta(200, pagina_da_tabela(base=base, cascata=cascata, compra=compra, pesquisa=pesquisa, de=de))
    return tela._resposta(400 if erro else 200, pagina(
        base=base, cascata=cascata, compra=compra, pesquisa=pesquisa, de=de, devolvendo=consulta.get("devolver") == "1" or bool(erro and campos.get("acao") == "devolveu"),
        abre=abre, so_atencao=so_atencao, procura=procura, confere=confere, aviso=FEITOS.get(consulta.get("feito", ""), ""), erro=erro, escrito=campos if erro else None,
        empresa=consulta.get("empresa", "")[:160]))
