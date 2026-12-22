"""A aparência da tela do piloto: o HTML de cada página (casca, login, painel, detalhe, busca, estados).

Entrada: o que a rota já decidiu (cascata do usuário, itens já filtrados e ordenados, o estado dos filtros).
Processamento: monta HTML com as classes do pacote @govbr-ds/core 3.7.0 (botão, campo, tabela, etiqueta, aviso, paginação,
trilha) e as folhas `tema-bring.css` (só variáveis) e `tela.css` (leiaute e movimento). Nenhum estilo na linha e nenhum script
na linha, porque a política de conteúdo só aceita arquivos do próprio site (`/static/`).
Saída: texto HTML. Tudo o que vem de fora passa por `_e`.
"""
from __future__ import annotations

import datetime as dt_
import functools
import hashlib
import html
import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from contato import tela_exemplo as ex

VERSAO_ESTATICA = "1"
PASTA_ESTATICA = Path(__file__).parent / "tela_estatica"
# O Plano anual saiu do menu e da página inicial em 20/12/2026 (Ramon: "o plano anual não foi uma feature que conversamos nem ser
# importante?"). O código dele continua inteiro. Para voltar, troque o dicionário abaixo por {"plano-anual": "Plano anual"}: o cartão
# da página inicial, o item do menu e a rota /plano-anual voltam juntos.
SISTEMAS_NA_NAVEGACAO: dict[str, str] = {}
USUARIOS = "usuarios"  # só para o perfil central: cadastrar e listar os usuários da prefeitura
CUSTO_IA = "custo-ia"  # só para o usuário com ve_custo (a Bring Data); não vem da cascata  # só entra no menu o que está pronto: nada de "Em breve"
COMPRAS_PARECIDAS = "compras-parecidas"  # a busca de compra parecida nos dois bancos (item 0.1.13, contato/busca_nos_dois_bancos.py)
CORRENTE = ' aria-current="page"'
SITUACAO_ROTULO = {k: v[0] for k, v in ex.SITUACOES.items()}

_ICONES = {
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16 9.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "alert": '<path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.1"/>',
    "x": '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4m8-4v4"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "download": '<path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M4.5 19.5h15"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "logout": '<path d="M14 4.5H6.5v15H14M10 12h10m-3.5-3.5L20 12l-3.5 3.5"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
    "back": '<path d="M19 12H5m6-6-6 6 6 6"/>',
    "external": '<path d="M14 4.5h5.5V10M19.5 4.5 11 13M17 14v5.5H4.5V7H10"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="9.5" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
    "list": '<path d="M8 7h12M8 12h12M8 17h12M4 7h.1M4 12h.1M4 17h.1"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.1"/>',
    "inbox": '<path d="M3.5 13.5 6 5.5h12l2.5 8v5h-17zM3.5 13.5H9a3 3 0 0 0 6 0h5.5"/>',
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.3-5.4M19.5 4.5v4h-4"/>',
    "sort": '<path d="M8 5v14m0 0-3-3m3 3 3-3M16 19V5m0 0-3 3m3-3 3 3"/>',
}


def _e(texto: Any) -> str:
    return html.escape(str(texto if texto is not None else ""), quote=True)


def icone(nome: str, classe: str = "ic") -> str:
    return (f'<svg class="{classe}" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{_ICONES[nome]}</svg>')


def reais(valor: Decimal) -> str:
    inteiro, _, centavos = f"{valor:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def data_br(d) -> str:
    return d.strftime("%d/%m/%Y")


def numero_br(n: int) -> str:
    return f"{n:,}".replace(",", ".")


@functools.cache
def _resumo_do_arquivo(nome: str) -> str:
    """Oito caracteres do SHA-256 do arquivo estático. Muda quando o arquivo muda, e por isso o endereço com ?v= pode ficar um ano no
    navegador (tela_do_piloto._estatico). Arquivo que não existe cai na versão fixa."""
    try:
        return hashlib.sha256((PASTA_ESTATICA / nome).read_bytes()).hexdigest()[:8]
    except OSError:
        return VERSAO_ESTATICA


def estatico(base: str, nome: str) -> str:
    return f"{_e(base)}/static/{nome}?v={_resumo_do_arquivo(nome)}"


def consulta(parametros: dict, **troca) -> str:
    """A string de consulta (`?a=1&b=2`) com os parâmetros que têm valor, na ordem fixa, trocando os pedidos."""
    mistura = {**parametros, **troca}
    ordem = ("ano", "secretaria", "situacao", "vmin", "vmax", "q", "ordem", "dir", "pagina")
    pares = [(k, str(mistura[k])) for k in ordem if mistura.get(k) not in (None, "")]
    return "?" + urlencode(pares) if pares else ""


# ---------------------------------------------------------------------------------------------------------
# A casca das páginas.

def cabecalho_da_pagina(titulo: str, base: str, corpo_da_pagina: str = "") -> str:
    return ('<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
            f'<title>{_e(titulo)} | Bring Data</title>\n'
            f'<link rel="preload" href="{estatico(base, "sora-400-latin.woff2")}" as="font" type="font/woff2" crossorigin>\n'
            f'<link rel="stylesheet" href="{estatico(base, "govbr.css")}">\n'
            f'<link rel="stylesheet" href="{estatico(base, "tema-bring.css")}">\n'
            f'<link rel="stylesheet" href="{estatico(base, "tela.css")}">\n'
            f'<script src="{estatico(base, "tela.js")}" defer></script>\n</head>\n')


def pagina_com_casca(titulo: str, corpo: str, *, base: str, cascata: dict, ativo: str = "", migalhas: list | None = None,
                     busca: str = "", exemplo: bool = False) -> str:
    u, c = cascata["usuario"], cascata
    central = u["papel"] == "central"
    etiqueta = c["setor"]["nome"] if central else (c["secretarias"][0]["nome"] if c["secretarias"] else "Secretaria")
    itens = "".join(
        f'<li><a href="{_e(base)}/{_e(s["slug"])}"{CORRENTE if s["slug"] == ativo else ""}>{icone("list")}'
        f'<span>{_e(SISTEMAS_NA_NAVEGACAO[s["slug"]])}</span></a></li>'
        for s in c["sistemas"] if s["slug"] in SISTEMAS_NA_NAVEGACAO)
    itens = (f'<li><a href="{_e(base)}/pedido"{CORRENTE if ativo == "pedido" else ""}>{icone("list")}<span>Novo pedido</span></a></li>'
             + f'<li><a href="{_e(base)}/processos"{CORRENTE if ativo == "processos" else ""}>{icone("list")}<span>Processos de compra</span></a></li>'
             + f'<li><a href="{_e(base)}/{COMPRAS_PARECIDAS}"{CORRENTE if ativo == COMPRAS_PARECIDAS else ""}>{icone("search")}'
             '<span>Compras parecidas</span></a></li>'
             + itens)
    if central:
        itens += (f'<li><a href="{_e(base)}/{USUARIOS}"{CORRENTE if ativo == USUARIOS else ""}>{icone("list")}<span>Usuários</span></a></li>')
    if u.get("ve_custo") is True:
        itens += (f'<li><a href="{_e(base)}/{CUSTO_IA}"{CORRENTE if ativo == CUSTO_IA else ""}>{icone("list")}<span>Custo de IA</span></a></li>')
    trilha = ""
    if migalhas:
        partes = []
        for k, (rotulo, destino) in enumerate(migalhas):
            ultimo = k == len(migalhas) - 1
            sep = icone("chevron", "ic sep") if k else ""
            partes.append(f'<li>{sep}<span aria-current="page">{_e(rotulo)}</span></li>' if ultimo or not destino
                          else f'<li>{sep}<a href="{_e(destino)}">{_e(rotulo)}</a></li>')
        trilha = f'<nav class="trilha" aria-label="Trilha"><ol>{"".join(partes)}</ol></nav>'
    aviso = (f'<div class="faixa-exemplo" role="note">{icone("info")}<span>Dados de exemplo, inventados para mostrar a tela. '
             'Nenhum número aqui é do município.</span></div>' if exemplo else "")
    return (cabecalho_da_pagina(titulo, base) +
            '<body class="app">\n<a class="skip" href="#conteudo">Ir para o conteúdo</a>\n'
            '<header class="topo">\n'
            f'<button class="br-button circle menu-botao" type="button" aria-controls="menu-lateral" aria-expanded="false">{icone("menu")}'
            '<span class="sr-only">Menu</span></button>\n'
            f'<a class="logo" href="{_e(base)}/"><img src="{estatico(base, "logo-branca-bring.svg")}" alt="Bring Data" width="79" height="26"></a>\n'
            f'<span class="orgao">{_e(c["prefeitura"]["nome"])}</span>\n'
            f'<form class="busca-geral" role="search" method="get" action="{_e(base)}/busca">'
            f'<label class="sr-only" for="busca-geral">Buscar em tudo que você pode ver</label>'
            f'<input id="busca-geral" name="q" type="search" placeholder="Buscar" value="{_e(busca)}" maxlength="80" autocomplete="off">'
            f'<button type="submit" class="br-button circle" aria-label="Buscar">{icone("search")}</button></form>\n'
            f'<div class="usuario"><span class="nome">{_e(u["nome"])}</span><span class="etiqueta-perfil">{_e(etiqueta)}</span>\n'
            f'<form method="post" action="{_e(base)}/sair"><input type="hidden" name="token" value="{_e(c.get("token", ""))}">'
            f'<button class="br-button secondary small sair" type="submit">{icone("logout")}'
            '<span>Sair</span></button></form></div>\n</header>\n'
            '<div class="corpo">\n'
            f'<nav class="lateral" id="menu-lateral" aria-label="Sistemas de compras">\n<p class="grupo">{_e(c["setor"]["nome"].replace("Setor de compras", "Compras e licitações"))}</p>\n'
            f'<ul>{itens}</ul>\n</nav>\n<div class="veu" hidden></div>\n'
            f'<main id="conteudo" tabindex="-1">\n{aviso}{trilha}\n{corpo}\n</main>\n</div>\n'
            '<div class="avisos" role="status" aria-live="polite"></div>\n</body>\n</html>\n')


# ---------------------------------------------------------------------------------------------------------
# Páginas sem casca: login e erro.

def pagina_de_entrada(base: str, aviso: str | None = None) -> str:
    erro = (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
            f'<span class="message-title">{_e(aviso)}</span></div></div>' if aviso else "")
    return (cabecalho_da_pagina("Entrar", base) +
            '<body class="entrada">\n<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>\n'
            '<main id="conteudo" class="cartao-entrada">\n'
            f'<img class="logo-entrada" src="{estatico(base, "logo-azul-escura-bring.svg")}" alt="Bring Data" width="133" height="44">\n'
            f'<h1>Entrar</h1>\n{erro}\n<form method="post" action="{_e(base)}/entrar">\n'
            '<div class="br-input"><label for="email">E-mail</label>'
            '<input id="email" name="email" type="email" autocomplete="username" required></div>\n'
            '<div class="br-input"><label for="senha">Senha</label>'
            '<input id="senha" name="senha" type="password" autocomplete="current-password" required></div>\n'
            '<button class="br-button primary block" type="submit">Entrar</button>\n</form>\n'
            f'<a class="esqueci" href="{_e(base)}/esqueci-a-senha">Esqueci a senha</a>\n</main>\n</body>\n</html>\n')


def pagina_esqueci(base: str) -> str:
    return (cabecalho_da_pagina("Esqueci a senha", base) +
            '<body class="entrada">\n<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>\n'
            '<main id="conteudo" class="cartao-entrada">\n'
            f'<img class="logo-entrada" src="{estatico(base, "logo-azul-escura-bring.svg")}" alt="Bring Data" width="133" height="44">\n'
            '<h1>Esqueci a senha</h1>\n<p>A senha é trocada pela equipe da Bring Data que acompanha o piloto. '
            'Peça a troca a quem cadastrou o seu acesso.</p>\n'
            f'<a class="br-button secondary block" href="{_e(base)}/entrar">Voltar para entrar</a>\n</main>\n</body>\n</html>\n')


def pagina_de_erro(titulo: str, texto: str, base: str, cascata: dict | None = None) -> str:
    corpo = (f'<section class="vazio" aria-labelledby="h-erro">{icone("alert", "ic grande")}<h1 id="h-erro">{_e(titulo)}</h1>'
             f'<p>{_e(texto)}</p><a class="br-button primary" href="{_e(base)}/">Voltar ao início</a></section>')
    if cascata:
        return pagina_com_casca(titulo, corpo, base=base, cascata=cascata)
    return (cabecalho_da_pagina(titulo, base) + f'<body class="entrada">\n<main id="conteudo" class="cartao-entrada">{corpo}</main>\n'
            '</body>\n</html>\n')


# ---------------------------------------------------------------------------------------------------------
# Início (a cascata).

def sistemas_para_abrir_processo(c: dict) -> list[dict]:
    """Os sistemas em que o usuário pode abrir processo: os da cascata, menos os que saíram da navegação (o Plano anual)."""
    return [s for s in c["sistemas"] if s["slug"] != "plano-anual" or "plano-anual" in SISTEMAS_NA_NAVEGACAO]


def tabela_de_processos(processos: list, central: bool) -> str:
    linhas = "".join(
        f'<tr><td>{_e(p["referencia"])}</td><td>{_e(p["titulo"])}</td><td>{_e(p["sistema"])}</td>'
        + (f'<td>{_e(p["secretaria"])}</td>' if central else "")
        + f'<td>{_e(p["etapa_nome"])}</td></tr>' for p in processos)
    return ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Processos de compra">'
            '<table><caption>Processos de compra</caption><thead><tr><th scope="col">Referência</th><th scope="col">Título</th>'
            '<th scope="col">Sistema</th>' + ('<th scope="col">Secretaria</th>' if central else "")
            + f'<th scope="col">Etapa</th></tr></thead><tbody>{linhas}</tbody></table></div></div>')


def pagina_inicial(c: dict, base: str, processos: list | None = None) -> str:
    central = c["usuario"]["papel"] == "central"
    prontos = [s for s in c["sistemas"] if s["slug"] in SISTEMAS_NA_NAVEGACAO]
    cartoes = "".join(
        f'<a class="br-card sistema" href="{_e(base)}/{_e(s["slug"])}"><div class="card-content"><h2>{_e(SISTEMAS_NA_NAVEGACAO[s["slug"]])}</h2>'
        f'<p>{_e(s["descricao"])}</p></div><span class="ir">Abrir{icone("chevron")}</span></a>' for s in prontos)
    lista = processos or []
    if lista:
        area = tabela_de_processos(lista[:10], central)
    else:
        area = estado_vazio("Nenhum processo de compra aberto.", "Abra o primeiro em Processos de compra.")
    acao = f'<a class="br-button primary small" href="{_e(base)}/processos">Abrir processo</a>'
    secretarias = "".join(f"<li>{_e(s['nome'])}</li>" for s in c["secretarias"])
    rotulo = "Secretarias" if len(c["secretarias"]) != 1 else "Secretaria"
    corpo = (f'<h1>{_e(c["setor"]["nome"])}</h1>\n<p class="sub">{_e(c["prefeitura"]["nome"])}</p>\n'
             + (f'<section aria-labelledby="h-sis"><h2 id="h-sis" class="sr-only">Sistemas</h2><div class="grade-sistemas">{cartoes}</div></section>\n' if cartoes else "")
             + f'<section class="area-tabela" aria-labelledby="h-proc"><div class="barra-tabela"><h2 id="h-proc">Processos de compra</h2>{acao}</div>{area}</section>\n'
             f'<section aria-labelledby="h-sec"><h2 id="h-sec" class="h-mini">{rotulo}</h2><ul class="lista-simples">{secretarias}</ul></section>')
    return pagina_com_casca(c["setor"]["nome"], corpo, base=base, cascata=c,
                            migalhas=[(c["prefeitura"]["nome"], None), (c["setor"]["nome"], None)])


LINHAS_DO_PEDIDO = 5


def pagina_pedido(*, base: str, cascata: dict, token: str, linhas: list, valores: dict, erro: str = "", encaixado: bool = False) -> str:
    """O pedido em texto livre. Passo 1: as linhas de texto e quantidade. Passo 2 (encaixado): cada texto aparece com o item do catálogo em
    que se encaixou (código e descrição), uma lista com as alternativas e um campo para buscar outro item, que é como se troca. O texto
    que a pessoa escreveu nunca muda de lugar: ele volta em campo escondido e é gravado junto do item escolhido."""
    central = cascata["usuario"]["papel"] == "central"
    aviso = (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
             f'<span class="message-title">{_e(erro)}</span></div></div>' if erro else "")
    por_n = {l["n"]: l for l in linhas}
    corpos = ""
    for n in range(1, LINHAS_DO_PEDIDO + 1):
        l = por_n.get(n)
        if encaixado and l is not None:
            e = l["encaixe"]
            if e["opcoes"]:
                opcoes = ""
                for o in e["opcoes"]:
                    valor = o["tipo"] + ":" + str(o["codigo"])
                    marca = " selected" if valor == e["escolhido"] else ""
                    rotulo = "Material" if o["tipo"] == "material" else "Serviço"
                    opcoes += f'<option value="{_e(valor)}"{marca}>{rotulo} {o["codigo"]} - {_e(o["descricao"])}</option>'
                achado = (f'<label class="sr-only" for="i_{n}">Item do catálogo da linha {n}</label>'
                          f'<select id="i_{n}" name="i_{n}">{opcoes}</select>')
            else:
                achado = '<p class="ajuda">Nenhum item do catálogo se encaixou neste texto. Tente outras palavras em "outro item".</p>'
            corpos += (f'<tr><td>{_e(l["texto"])}<input type="hidden" name="t_{n}" value="{_e(l["texto"])}"></td>'
                       f'<td class="num">{_e(l["quantidade_digitada"])}<input type="hidden" name="n_{n}" value="{_e(l["quantidade_digitada"])}"></td>'
                       f'<td>{achado}</td>'
                       f'<td><label class="sr-only" for="b_{n}">Buscar outro item para a linha {n}</label>'
                       f'<input id="b_{n}" name="b_{n}" type="text" maxlength="500" value="{_e(l.get("busca", ""))}" placeholder="nome ou código">'
                       f'<input type="hidden" name="a_{n}" value="{_e(l.get("aplicada", ""))}"></td></tr>')
        elif not encaixado:
            texto, qtd = (l["texto"], l["quantidade_digitada"]) if l else ("", "")
            corpos += (f'<tr><td><label class="sr-only" for="t_{n}">O que você precisa, linha {n}</label>'
                       f'<input id="t_{n}" name="t_{n}" type="text" maxlength="500" value="{_e(texto)}" placeholder="Ex.: resma de papel sulfite A4"></td>'
                       f'<td><label class="sr-only" for="n_{n}">Quantidade, linha {n}</label>'
                       f'<input id="n_{n}" name="n_{n}" type="text" inputmode="decimal" size="8" value="{_e(qtd)}"></td></tr>')
    if encaixado:
        cabeca = ('<th scope="col">O que você escreveu</th><th scope="col" class="num">Quantidade</th>'
                  '<th scope="col">Item do catálogo federal</th><th scope="col">Trocar por outro item</th>')
        botoes = ('<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="abrir">Abrir pedido</button>'
                  '<button class="br-button secondary" type="submit" name="acao" value="encaixar">Atualizar itens</button>'
                  '<button class="br-button secondary" type="submit" name="acao" value="editar">Corrigir o texto</button></div>')
        legenda = "Confira o item de cada linha. Para trocar, escolha outro na lista ou escreva o nome ou o código em Trocar por outro item e clique em Atualizar itens."
    else:
        cabeca = '<th scope="col">O que você precisa (escreva do seu jeito)</th><th scope="col">Quantidade</th>'
        botoes = '<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="encaixar">Encontrar no catálogo</button></div>'
        legenda = "Escreva o que você precisa e a quantidade. O sistema encontra o item no catálogo federal e mostra para você conferir."
    secretaria = ""
    if central:
        secretaria = _campo_select("pd-secretaria", "secretaria", "Secretaria que pede", [("", "Escolha a secretaria")]
                                   + [(s["slug"], s["nome"]) for s in cascata["secretarias"]], valores.get("secretaria", ""))
    form = (f'<form class="filtros" method="post" action="{_e(base)}/pedido" aria-label="Pedido" autocomplete="off">'
            f'<input type="hidden" name="token" value="{_e(token)}">{secretaria}'
            '<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Linhas do pedido">'
            f'<table><caption>{_e(legenda)}</caption><thead><tr>{cabeca}</tr></thead><tbody>{corpos}</tbody></table></div></div>{botoes}</form>')
    corpo = ('<div class="titulo-pagina"><h1>Novo pedido</h1></div>\n'
             '<p class="sub">O pedido aberto aparece em Processos de compra.</p>\n'
             f'{aviso}\n<section class="area-tabela" aria-label="Pedido">{form}</section>')
    return pagina_com_casca("Novo pedido", corpo, base=base, cascata=cascata, ativo="pedido",
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Novo pedido", None)])


def pagina_processos(*, base: str, cascata: dict, processos: list, valores: dict | None = None, erro: str = "", aberto: bool = False,
                     token: str = "") -> str:
    """Os processos que o usuário vê e o formulário Abrir processo. A secretaria só abre na dela (campo travado), o central escolhe."""
    central = cascata["usuario"]["papel"] == "central"
    v = valores or {}
    aviso = ""
    if erro:
        aviso = (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
                 f'<span class="message-title">{_e(erro)}</span></div></div>')
    elif aberto:
        aviso = (f'<div class="br-message success" role="status"><div class="icon">{icone("check")}</div><div class="content">'
                 '<span class="message-title">Processo aberto na etapa do pedido.</span></div></div>')
    sistemas = [("", "Escolha o sistema")] + [(s["slug"], s["nome"]) for s in sistemas_para_abrir_processo(cascata)]
    campo_secretaria = (_campo_select("p-secretaria", "secretaria", "Secretaria", [("", "Escolha a secretaria")]
                                      + [(s["slug"], s["nome"]) for s in cascata["secretarias"]], v.get("secretaria", ""))
                        if central else
                        f'<div class="br-input"><label for="p-secretaria">Secretaria</label><input id="p-secretaria" type="text" '
                        f'value="{_e(cascata["secretarias"][0]["nome"] if cascata["secretarias"] else "")}" disabled>'
                        f'<p class="ajuda">{icone("lock", "ic mini")} Fixo pelo seu acesso.</p></div>')
    form = (f'<form class="filtros" method="post" action="{_e(base)}/processos" aria-label="Abrir processo" autocomplete="off">'
            f'<input type="hidden" name="token" value="{_e(token)}">'
            + _campo_select("p-sistema", "sistema", "Sistema", sistemas, v.get("sistema", ""))
            + campo_secretaria
            + f'<div class="br-input"><label for="p-ref">Referência (número do pedido)</label><input id="p-ref" name="referencia" type="text" '
              f'maxlength="80" value="{_e(v.get("referencia", ""))}" required></div>'
              f'<div class="br-input"><label for="p-titulo">Título (o que será comprado)</label><input id="p-titulo" name="titulo" type="text" '
              f'maxlength="300" value="{_e(v.get("titulo", ""))}" required></div>'
              '<div class="acoes"><button class="br-button primary" type="submit">Abrir processo</button></div></form>')
    area = tabela_de_processos(processos, central) if processos else estado_vazio("Nenhum processo de compra aberto.", "Use o formulário acima para abrir o primeiro.")
    corpo = (f'<div class="titulo-pagina"><h1>Processos de compra</h1></div>\n'
             f'<p class="sub">{"Todos os processos da prefeitura." if central else "Os processos da sua secretaria."}</p>\n{aviso}\n'
             f'<section aria-labelledby="h-abrir"><h2 id="h-abrir" class="h-mini">Abrir processo</h2>{form}</section>\n'
             f'<section class="area-tabela" aria-labelledby="h-lista"><div class="barra-tabela"><h2 id="h-lista">Abertos ({numero_br(len(processos))})</h2></div>{area}</section>')
    return pagina_com_casca("Processos de compra", corpo, base=base, cascata=cascata, ativo="processos",
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Processos de compra", None)])


# ---------------------------------------------------------------------------------------------------------
# Painel do plano anual.

def etiqueta_situacao(codigo: str) -> str:
    rotulo, classe, ic = ex.SITUACOES[codigo]
    return f'<span class="br-tag sit {classe}">{icone(ic, "ic mini")}<span>{_e(rotulo)}</span></span>'


def _campo_select(id_: str, nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str, travado: bool = False) -> str:
    itens = "".join(f'<option value="{_e(v)}"{" selected" if v == atual else ""}>{_e(t)}</option>' for v, t in opcoes)
    extra = f'<p class="ajuda">{icone("lock", "ic mini")} Fixo pelo seu acesso.</p>' if travado else ""
    return (f'<div class="br-input campo-select"><label for="{id_}">{_e(rotulo)}</label>'
            f'<select id="{id_}" name="{nome}"{" disabled" if travado else ""}>{itens}</select>{extra}</div>')


def cartoes_de_resumo(r: dict, central: bool) -> str:
    situ = "".join(f'<li>{etiqueta_situacao(k)}<span class="n">{numero_br(r["por_situacao"][k])}</span></li>' for k in ex.SITUACOES)
    sec = (f'<div class="resumo"><p class="rotulo">Secretarias</p><p class="grande" data-count="{r["secretarias"]}">{r["secretarias"]}</p></div>'
           if central else "")
    return ('<section class="resumos" aria-label="Resumo do que está filtrado">'
            f'<div class="resumo"><p class="rotulo">Itens</p><p class="grande" data-count="{r["itens"]}">{numero_br(r["itens"])}</p></div>'
            f'<div class="resumo"><p class="rotulo">Valor total</p><p class="grande valor" data-moeda="{int(r["valor"] * 100)}">{reais(r["valor"])}</p></div>'
            f'<div class="resumo situacoes"><p class="rotulo">Itens por situação</p><ul>{situ}</ul></div>{sec}</section>')


def _cabecalho_da_coluna(rotulo: str, chave: str, p: dict, base: str, classe: str = "") -> str:
    ativa = p.get("ordem") == chave
    decresc = p.get("dir") == "desc"
    proximo = "desc" if ativa and not decresc else "asc"
    aria = (' aria-sort="descending"' if decresc else ' aria-sort="ascending"') if ativa else ""
    seta = f' <span class="seta">{icone("sort", "ic mini")}</span>'
    return (f'<th scope="col" class="{classe}"{aria}><a href="{_e(base)}/plano-anual{_e(consulta(p, ordem=chave, dir=proximo, pagina=""))}"'
            f' data-carrega>{_e(rotulo)}{seta}</a></th>')


def tabela(itens_da_pagina: list, p: dict, base: str, central: bool) -> str:
    cab = ("<tr>" + _cabecalho_da_coluna("Objeto", "objeto", p, base) +
           (_cabecalho_da_coluna("Secretaria", "secretaria", p, base) if central else "") +
           _cabecalho_da_coluna("Valor (R$)", "valor", p, base, "num") + _cabecalho_da_coluna("Situação", "situacao", p, base) +
           _cabecalho_da_coluna("Data prevista", "data", p, base) + '<th scope="col">Fonte</th></tr>')
    linhas, cartoes = [], []
    for k, i in enumerate(itens_da_pagina):
        voltar = quote(consulta(p, pagina=p.get("pagina") or ""), safe="")
        detalhe = f'{_e(base)}/plano-anual/{i.id}?v={voltar}'
        fonte = f'<a href="{_e(i.fonte_url)}" rel="noopener" target="_blank">Ver no portal federal{icone("external", "ic mini")}</a>'
        linhas.append(f'<tr data-i="{k}"><td class="objeto"><a href="{detalhe}">{_e(i.objeto)}</a></td>' +
                      (f"<td>{_e(i.secretaria)}</td>" if central else "") +
                      f'<td class="num">{reais(i.valor)}</td><td>{etiqueta_situacao(i.situacao)}</td><td>{data_br(i.data_prevista)}</td>'
                      f'<td>{fonte}</td></tr>')
        cartoes.append(f'<li class="br-card item"><a class="titulo" href="{detalhe}">{_e(i.objeto)}</a>'
                       + (f'<p class="sec">{_e(i.secretaria)}</p>' if central else "") +
                       f'<p class="valor">{reais(i.valor)}</p><p>{etiqueta_situacao(i.situacao)}</p>'
                       f'<p class="data">Previsto para {data_br(i.data_prevista)}</p>{fonte}</li>')
    corpo_t = "".join(linhas)
    return ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Tabela do plano anual">'
            f'<table><caption>Itens do plano anual de contratações</caption><thead>{cab}</thead><tbody>{corpo_t}</tbody></table></div></div>'
            f'<ul class="cartoes-celular">{"".join(cartoes)}</ul>')


def paginacao(total: int, pagina: int, p: dict, base: str) -> str:
    por = ex.POR_PAGINA
    paginas = max(1, -(-total // por))
    de, ate = (pagina - 1) * por + 1, min(total, pagina * por)
    def alvo(n: int) -> str:
        return f'{_e(base)}/plano-anual{_e(consulta(p, pagina=n if n > 1 else ""))}'
    def botao(n: int, rotulo: str, ic: str, desligado: bool) -> str:
        if desligado:
            return f'<li><button type="button" class="br-button circle desligado" disabled aria-label="{rotulo}">{icone(ic)}</button></li>'
        return f'<li><a class="br-button circle" href="{alvo(n)}" aria-label="{rotulo}" data-carrega>{icone(ic)}</a></li>'
    janela = sorted({1, paginas, *range(max(1, pagina - 2), min(paginas, pagina + 2) + 1)})
    numeros, anterior = [], 0
    for n in janela:
        if n - anterior > 1:
            numeros.append('<li class="reticencias" aria-hidden="true">…</li>')
        atual = n == pagina
        numeros.append(f'<li><a class="page{" active" if atual else ""}" href="{alvo(n)}" aria-label="Página {n}"'
                       f'{CORRENTE if atual else ""} data-carrega>{n}</a></li>')
        anterior = n
    return (f'<div class="rodape-tabela"><p class="contagem" aria-live="polite">{numero_br(de)} a {numero_br(ate)} de {numero_br(total)}</p>'
            f'<nav class="br-pagination" aria-label="Paginação"><ul>{botao(pagina - 1, "Página anterior", "back", pagina <= 1)}'
            f'{"".join(numeros)}{botao(pagina + 1, "Próxima página", "chevron", pagina >= paginas)}</ul></nav></div>')


def esqueleto() -> str:
    linhas = "".join('<div class="linha-esq"><i class="a"></i><i class="b"></i><i class="c"></i><i class="d"></i></div>' for _ in range(6))
    return f'<div class="esqueleto" aria-hidden="true">{linhas}</div>'


def estado_vazio(titulo: str, texto: str, acao: str = "") -> str:
    return f'<section class="vazio" aria-label="Sem resultados">{icone("inbox", "ic grande")}<h2>{_e(titulo)}</h2><p>{_e(texto)}</p>{acao}</section>'


def estado_de_erro(base: str, p: dict) -> str:
    return (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
            f'<span class="message-title">Não foi possível carregar o plano anual.</span>'
            f'<span class="message-body"> Tente de novo em alguns instantes.</span></div>'
            f'<div class="acao"><a class="br-button secondary small" href="{_e(base)}/plano-anual{_e(consulta(p))}">{icone("refresh")}Tentar de novo</a></div></div>')


def painel(*, base: str, cascata: dict, p: dict, filtrados: list, pagina_itens: list, total_sem_filtro: int, total: int,
           r: dict, ano_sem_dados: bool, erro: bool = False) -> str:
    central = cascata["usuario"]["papel"] == "central"
    secs = [("", "Todas")] + [(s["slug"], s["nome"]) for s in cascata["secretarias"]]
    travado = not central
    sec_atual = cascata["secretarias"][0]["slug"] if travado and cascata["secretarias"] else p.get("secretaria", "")
    filtros = ('<form class="filtros" method="get" action="' + _e(base) + '/plano-anual" aria-label="Filtros" id="filtros">'
               + _campo_select("f-ano", "ano", "Ano", [(str(a), str(a)) for a in ex.ANOS], str(p["ano"]))
               + _campo_select("f-sec", "secretaria", "Secretaria", secs if central else secs[1:], sec_atual, travado)
               + _campo_select("f-sit", "situacao", "Situação", [("", "Todas")] + [(k, v[0]) for k, v in ex.SITUACOES.items()], p.get("situacao", ""))
               + f'<div class="br-input"><label for="f-vmin">Valor de (R$)</label><input id="f-vmin" name="vmin" inputmode="decimal" value="{_e(p.get("vmin", ""))}" placeholder="0,00"></div>'
               + f'<div class="br-input"><label for="f-vmax">Valor até (R$)</label><input id="f-vmax" name="vmax" inputmode="decimal" value="{_e(p.get("vmax", ""))}" placeholder="sem limite"></div>'
               + f'<div class="br-input campo-texto"><label for="f-q">Buscar no objeto</label><input id="f-q" name="q" value="{_e(p.get("q", ""))}" maxlength="80" placeholder="Ex.: medicamentos"></div>'
               + f'<div class="acoes"><button class="br-button primary" type="submit">Filtrar</button>'
               f'<a class="br-button secondary" href="{_e(base)}/plano-anual?ano={p["ano"]}">Limpar filtros</a></div></form>')
    limpar = f'<a class="br-button secondary" href="{_e(base)}/plano-anual?ano={p["ano"]}">Limpar filtros</a>'
    if erro:
        area = estado_de_erro(base, p)
    elif ano_sem_dados:
        area = estado_vazio("Nenhum item neste ano ainda.", "Escolha outro ano. Os itens aparecem aqui assim que o plano daquele ano for lido da fonte.")
    elif not filtrados:
        area = estado_vazio("Nada encontrado com esses filtros.", "Afrouxe um filtro ou volte a ver tudo.", limpar)
    else:
        area = tabela(pagina_itens, p, base, central) + paginacao(total, p["pagina"], p, base)
    exportar = ""
    if filtrados and not erro:
        exportar = (f'<a class="br-button secondary small exportar" href="{_e(base)}/plano-anual/exportar{_e(consulta(p, pagina="", ordem=p.get("ordem", ""), dir=p.get("dir", "")))}"'
                    f' data-aviso="Planilha gerada com {numero_br(len(filtrados))} linhas." download>{icone("download")}Exportar para planilha</a>')
    corpo = ('<div class="titulo-pagina"><h1>Plano anual de contratações</h1>'
             f'<span class="ano-selo">{p["ano"]}</span></div>\n'
             + (cartoes_de_resumo(r, central) if not erro else "") + "\n"
             + filtros +
             f'\n<section class="area-tabela" id="area" aria-labelledby="h-tab" aria-busy="false"><div class="barra-tabela"><h2 id="h-tab">Itens do plano</h2>{exportar}</div>\n'
             f'{esqueleto()}<div class="conteudo-tabela">{area}</div></section>')
    return pagina_com_casca("Plano anual de contratações", corpo, base=base, cascata=cascata, ativo="plano-anual", exemplo=True,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Compras e licitações", f"{base}/"), ("Plano anual", None)])


def detalhe(*, base: str, cascata: dict, item, voltar: str) -> str:
    hist = "".join(f'<li><time datetime="{d.isoformat()}">{data_br(d)}</time><span>{_e(t)}</span></li>' for d, t in item.historico)
    corpo = (f'<h1>{_e(item.objeto)}</h1>\n<p><a class="br-button secondary small" href="{_e(base)}/plano-anual{_e(voltar)}">{icone("back")}Voltar ao painel</a></p>\n'
             '<div class="blocos"><section class="br-card bloco" aria-labelledby="b1"><h2 id="b1">Resumo</h2><dl>'
             f'<dt>Valor</dt><dd class="valor">{reais(item.valor)}</dd><dt>Secretaria</dt><dd>{_e(item.secretaria)}</dd>'
             f'<dt>Situação</dt><dd>{etiqueta_situacao(item.situacao)}</dd><dt>Data prevista</dt><dd>{data_br(item.data_prevista)}</dd></dl></section>\n'
             '<section class="br-card bloco" aria-labelledby="b2"><h2 id="b2">Origem</h2><dl>'
             f'<dt>Fonte</dt><dd>{_e(item.fonte_nome)}</dd><dt>Última leitura</dt><dd>{data_br(item.ultima_leitura)}</dd>'
             f'<dt>Link</dt><dd><a href="{_e(item.fonte_url)}" rel="noopener" target="_blank">Ver no portal federal{icone("external", "ic mini")}</a></dd></dl></section>\n'
             f'<section class="br-card bloco largo" aria-labelledby="b3"><h2 id="b3">Histórico</h2><ol class="historico">{hist}</ol></section></div>')
    return pagina_com_casca(item.objeto, corpo, base=base, cascata=cascata, ativo="plano-anual", exemplo=True,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Compras e licitações", f"{base}/"),
                                      ("Plano anual", f"{base}/plano-anual{voltar}"), (item.objeto, None)])


def _linha_do_resultado(i: dict) -> str:
    """Um resultado da busca: título (com link para a fonte quando há), e embaixo secretaria, valor, número e fornecedor."""
    titulo = (f'<a class="titulo" href="{_e(i["link"])}" rel="noopener" target="_blank">{_e(i["titulo"])}{icone("external", "ic mini")}</a>'
              if i.get("link") else f'<span class="titulo">{_e(i["titulo"])}</span>')
    partes = [i["secretaria"] or "Sem secretaria identificada"]
    if i.get("valor") is not None:
        partes.append(reais(Decimal(str(i["valor"]))))
    if i.get("numero"):
        partes.append(("Compra " if i["tipo"] in ("compra", "documento") else "Contrato " if i["tipo"] == "contrato" else "Plano ") + str(i["numero"]))
    if i.get("fornecedor"):
        partes.append("Fornecedor: " + i["fornecedor"])
    extra = " · ".join(x for x in (i.get("modalidade"), i.get("situacao"), ("achou em: " + i["campo"]) if i.get("campo") else None,
                                   "parecido com o que você digitou" if i.get("acerto") == "aproximado" else None) if x)
    mais = ""
    if i.get("compra"):   # resultado do texto de um documento: a compra e o trecho, com a palavra em destaque
        mais += f'<p>Compra: {_e(i["compra"])}</p>'
    if i.get("trecho"):
        t, d = i["trecho"], i.get("destaque")
        corpo = f'{_e(t[:d[0]])}<mark>{_e(t[d[0]:d[1]])}</mark>{_e(t[d[1]:])}' if d else _e(t)
        mais += f'<p class="trecho">{corpo}</p>'
    return (f'<li class="br-card resultado">{titulo}<p>{_e(" · ".join(partes))}</p>'
            + (f'<p>{_e(extra)}</p>' if extra else "") + mais + '</li>')


def pagina_de_busca(*, base: str, cascata: dict, q: str, resultado: dict | None, limite: int, curto: bool = False) -> str:
    """A busca geral: o que bate com o texto no plano anual, nas compras, nos contratos e nos documentos das compras, em grupos, só do que a pessoa pode ver."""
    if curto:
        area = estado_vazio("Digite ao menos 2 letras.", "A busca olha o objeto, a secretaria, o fornecedor, o número da compra e o texto dos editais.")
    elif resultado is None:
        area = estado_vazio("Digite o que procura.", "A busca olha o objeto, a secretaria, o fornecedor, o número da compra e o texto dos editais de tudo que você pode ver.")
    elif not any(g["total"] for g in resultado["grupos"]):
        area = estado_vazio("Nada encontrado.", f"Nada bate com “{q}” no que você pode ver.")
    else:
        total = sum(g["total"] for g in resultado["grupos"])
        area = f'<p class="sub" aria-live="polite">{numero_br(total)} resultado(s) para “{_e(q)}”.</p>'
        for g in resultado["grupos"]:
            if not g["total"]:
                continue
            mais = (f'<p class="sub">Mostrando os {limite} primeiros de {numero_br(g["total"])}. Refine a busca para ver o resto.</p>'
                    if g["total"] > len(g["itens"]) else "")
            area += (f'<section aria-labelledby="g-{_e(g["tipo"])}"><h2 id="g-{_e(g["tipo"])}">{_e(g["rotulo"])} ({numero_br(g["total"])})</h2>'
                     f'<ul class="resultados">{"".join(_linha_do_resultado(i) for i in g["itens"])}</ul>{mais}</section>')
    corpo = f'<h1>Busca</h1>\n{area}'
    return pagina_com_casca("Busca", corpo, base=base, cascata=cascata, busca=q,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Busca", None)])


def dolares(valor: Decimal, casas: int = 2) -> str:
    inteiro, _, resto = f"{valor:,.{casas}f}".partition(".")
    return f"US$ {inteiro.replace(',', '.')},{resto}" if casas else f"US$ {inteiro.replace(',', '.')}"


def reais_com_casas(valor: Decimal, casas: int = 2) -> str:
    inteiro, _, resto = f"{valor:,.{casas}f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{resto}"


def pagina_custo_ia(*, base: str, cascata: dict, p: dict, opcoes: dict, linhas: list, pagina_itens: list, total: dict,
                    por_tipo: list, cotacoes: dict, sem_registro: bool) -> str:
    """Relatório de custo de IA (só o perfil central): por passo, documento, tipo (leitura ou redação) e modelo.
    `linhas` já vêm somadas por passo, documento, tipo e modelo, e o total é a soma delas."""
    def op(valores: list[str], rotulo=lambda v: v) -> list[tuple[str, str]]:
        return [("", "Todos")] + [(v, rotulo(v)) for v in valores]
    filtros = ('<form class="filtros" method="get" action="' + _e(base) + '/custo-ia" aria-label="Filtros">'
               f'<div class="br-input"><label for="c-de">De</label><input id="c-de" name="de" type="date" value="{_e(p["de"])}"></div>'
               f'<div class="br-input"><label for="c-ate">Até</label><input id="c-ate" name="ate" type="date" value="{_e(p["ate"])}"></div>'
               + _campo_select("c-passo", "passo", "Passo", op(opcoes["passos"], rotulo_do_passo), p["passo"])
               + _campo_select("c-tipo", "tipo", "Tipo", op(opcoes["tipos"], rotulo_do_tipo), p["tipo"])
               + _campo_select("c-modelo", "modelo", "Modelo", op(opcoes["modelos"]), p["modelo"])
               + f'<div class="acoes"><button class="br-button primary" type="submit">Filtrar</button>'
               f'<a class="br-button secondary" href="{_e(base)}/custo-ia">Limpar filtros</a></div></form>')
    if sem_registro:
        area = estado_vazio("Ainda não há chamadas de IA registradas.", "Quando o sistema usar o modelo de IA, cada chamada aparece aqui.")
        exportar = ""
    elif not linhas:
        area = estado_vazio("Nada encontrado com esses filtros.", "Afrouxe um filtro ou volte a ver tudo.",
                            f'<a class="br-button secondary" href="{_e(base)}/custo-ia">Limpar filtros</a>')
        exportar = ""
    else:
        corpo = "".join(f'<tr><td>{_e(rotulo_do_passo(l["passo"]))}</td><td>{_e(l["documento"])}</td><td>{_e(rotulo_do_tipo(l["tipo"]))}</td>'
                        f'<td>{_e(l["modelo"])}</td><td class="num">{numero_br(l["chamadas"])}</td>'
                        f'<td class="num">{dolares(l["usd"], 4)}</td><td class="num">{reais_com_casas(l["brl"], 4)}</td></tr>' for l in pagina_itens)
        area = ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Tabela de custo de IA">'
                '<table><caption>Custo de IA por passo, documento, tipo e modelo</caption><thead><tr><th scope="col">Passo</th>'
                '<th scope="col">Documento</th><th scope="col">Tipo</th><th scope="col">Modelo</th><th scope="col" class="num">Chamadas</th>'
                '<th scope="col" class="num">Custo (US$)</th>'
                f'<th scope="col" class="num">Custo (R$)</th></tr></thead><tbody>{corpo}</tbody>'
                f'<tfoot><tr><th scope="row" colspan="4">Total do período</th><td class="num">{numero_br(total["chamadas"])}</td>'
                f'<td class="num">{dolares(total["usd"], 4)}</td><td class="num">{reais_com_casas(total["brl"], 4)}</td></tr></tfoot></table></div></div>')
        area += paginacao_simples(len(linhas), p["pagina"], p, base, CUSTO_IA)
        exportar = (f'<a class="br-button secondary small exportar" href="{_e(base)}/{CUSTO_IA}/exportar{_e(consulta_custo(p))}" '
                    f'data-aviso="Planilha gerada com {numero_br(len(linhas))} linhas." download>{icone("download")}Exportar para planilha</a>')
    cartoes = (f'<div class="resumo"><p class="rotulo">Total em R$</p><p class="grande valor">{reais_com_casas(total["brl"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Total em US$</p><p class="grande valor">{dolares(total["usd"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Chamadas</p><p class="grande">{numero_br(total["chamadas"])}</p>'
               f'<p class="ajuda">{numero_br(total["falharam"])} falharam, com custo zero.</p></div>'
               + "".join(f'<div class="resumo"><p class="rotulo">{_e(rotulo_do_tipo(t["tipo"]))}</p><p class="grande valor">{reais_com_casas(t["brl"])}</p>'
                         f'<p class="ajuda">{numero_br(t["chamadas"])} chamadas</p></div>' for t in por_tipo))
    corpo = ('<div class="titulo-pagina"><h1>Custo de IA</h1></div>\n'
             f'<section class="resumos" aria-label="Total do período">{cartoes}</section>\n'
             f'<p class="sub">{_e(nota_do_dolar(cotacoes))} Chamada que falhou entra com custo zero.</p>\n'
             f'{filtros}\n<section class="area-tabela" aria-labelledby="h-c"><div class="barra-tabela"><h2 id="h-c">Chamadas</h2>{exportar}</div>{area}</section>')
    return pagina_com_casca("Custo de IA", corpo, base=base, cascata=cascata, ativo=CUSTO_IA,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Custo de IA", None)])


PERFIL_ROTULO = {"central": "Central de compras", "secretaria": "Secretaria"}


def pagina_usuarios(*, base: str, cascata: dict, usuarios: list, valores: dict | None = None, erro: str = "", criado: bool = False,
                    token: str = "") -> str:
    """Os usuários da prefeitura e o formulário de cadastro (só o perfil central). A senha nunca volta para o formulário nem para a lista."""
    v = valores or {}
    aviso = ""
    if erro:
        aviso = (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
                 f'<span class="message-title">{_e(erro)}</span></div></div>')
    elif criado:
        aviso = (f'<div class="br-message success" role="status"><div class="icon">{icone("check")}</div><div class="content">'
                 '<span class="message-title">Usuário cadastrado. Ele já pode entrar com a senha inicial que você digitou.</span></div></div>')
    perfis = [(k, r) for k, r in PERFIL_ROTULO.items()]
    secretarias = [("", "Escolha a secretaria")] + [(s["slug"], s["nome"]) for s in cascata["secretarias"]]
    form = (f'<form class="filtros" method="post" action="{_e(base)}/{USUARIOS}" aria-label="Novo usuário" autocomplete="off">'
            f'<input type="hidden" name="token" value="{_e(token)}">'
            f'<div class="br-input"><label for="u-nome">Nome</label><input id="u-nome" name="nome" type="text" maxlength="120" '
            f'value="{_e(v.get("nome", ""))}" required></div>'
            f'<div class="br-input"><label for="u-email">E-mail</label><input id="u-email" name="email" type="email" maxlength="200" '
            f'value="{_e(v.get("email", ""))}" required></div>'
            + _campo_select("u-papel", "papel", "Perfil", perfis, v.get("papel", "secretaria"))
            + _campo_select("u-secretaria", "secretaria", "Secretaria (só para o perfil Secretaria)", secretarias, v.get("secretaria", ""))
            + '<div class="br-input"><label for="u-senha">Senha inicial (mínimo 10 caracteres)</label>'
              '<input id="u-senha" name="senha" type="password" autocomplete="new-password" minlength="10" required></div>'
              '<div class="br-input"><label for="u-senha2">Repita a senha inicial</label>'
              '<input id="u-senha2" name="senha2" type="password" autocomplete="new-password" minlength="10" required></div>'
              '<div class="acoes"><button class="br-button primary" type="submit">Cadastrar usuário</button></div></form>')
    linhas = "".join(
        f'<tr><td>{_e(u["nome"])}</td><td>{_e(u["email"])}</td><td>{_e(PERFIL_ROTULO.get(u["papel"], u["papel"]))}</td>'
        f'<td>{_e(u["secretaria"] or "Todas")}</td></tr>' for u in usuarios)
    tabela = ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Usuários da prefeitura">'
              '<table><caption>Usuários da prefeitura</caption><thead><tr><th scope="col">Nome</th><th scope="col">E-mail</th>'
              f'<th scope="col">Perfil</th><th scope="col">Secretaria</th></tr></thead><tbody>{linhas}</tbody></table></div></div>')
    corpo = (f'<div class="titulo-pagina"><h1>Usuários</h1></div>\n<p class="sub">Quem entra neste sistema pela {_e(cascata["prefeitura"]["nome"])}. '
             'O usuário de secretaria vê só a secretaria dele, e o de perfil Central de compras vê todas.</p>\n'
             f'{aviso}\n<section aria-labelledby="h-novo"><h2 id="h-novo" class="h-mini">Novo usuário</h2>{form}</section>\n'
             f'<section class="area-tabela" aria-labelledby="h-lista"><div class="barra-tabela"><h2 id="h-lista">Cadastrados ({numero_br(len(usuarios))})</h2></div>{tabela}</section>')
    return pagina_com_casca("Usuários", corpo, base=base, cascata=cascata, ativo=USUARIOS,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Usuários", None)])


TIPO_ROTULO = {"leitura": "Leitura", "redacao": "Redação", "conferencia": "Conferência"}


def rotulo_do_tipo(tipo: str) -> str:
    return TIPO_ROTULO.get(tipo, tipo)


def rotulo_do_passo(passo: str) -> str:
    """O nome do passo como gente lê: ler_plano vira "Ler plano"."""
    texto = passo.replace("_", " ")
    return texto[:1].upper() + texto[1:]


def nota_do_dolar(cotacoes: dict) -> str:
    """Diz de onde vem o dólar: a PTAX de venda do Banco Central do dia de cada chamada, e os dias em que valeu outra data."""
    texto = "Dólar pela cotação de venda (PTAX) do Banco Central no dia de cada chamada."
    diferentes = [(d, c) for d, c in sorted(cotacoes.items()) if c["publicada"] is not None and c["publicada"] != d]
    if diferentes:
        texto += " Sem cotação publicada em " + ", ".join(
            f"{data_br(dt_.date.fromisoformat(d))} (valeu a de {data_br(dt_.date.fromisoformat(c['publicada']))})" for d, c in diferentes[:6]) + (
            " e outros dias." if len(diferentes) > 6 else ".")
    sem = [d for d, c in sorted(cotacoes.items()) if c["publicada"] is None]
    if sem:
        texto += f" Sem nenhuma cotação disponível em {len(sem)} dia(s): valeu o dólar fixo de R$ 5,40."
    return texto


def consulta_custo(p: dict, **troca) -> str:
    mistura = {**p, **troca}
    pares = [(k, str(mistura[k])) for k in ("de", "ate", "passo", "tipo", "modelo", "pagina") if mistura.get(k) not in (None, "")]
    return "?" + urlencode(pares) if pares else ""


def paginacao_simples(total: int, pagina: int, p: dict, base: str, rota: str) -> str:
    paginas = max(1, -(-total // ex.POR_PAGINA))
    de, ate = (pagina - 1) * ex.POR_PAGINA + 1, min(total, pagina * ex.POR_PAGINA)
    def alvo(n: int) -> str:
        return f'{_e(base)}/{rota}{_e(consulta_custo(p, pagina=n if n > 1 else ""))}'
    ant = (f'<li><a class="br-button circle" href="{alvo(pagina - 1)}" aria-label="Página anterior" data-carrega>{icone("back")}</a></li>'
           if pagina > 1 else f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Página anterior">{icone("back")}</button></li>')
    prox = (f'<li><a class="br-button circle" href="{alvo(pagina + 1)}" aria-label="Próxima página" data-carrega>{icone("chevron")}</a></li>'
            if pagina < paginas else f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Próxima página">{icone("chevron")}</button></li>')
    return (f'<div class="rodape-tabela"><p class="contagem" aria-live="polite">{numero_br(de)} a {numero_br(ate)} de {numero_br(total)}</p>'
            f'<nav class="br-pagination" aria-label="Paginação"><ul>{ant}<li><span class="page active" aria-current="page">{pagina}</span></li>{prox}</ul></nav></div>')


# ---------------------------------------------------------------------------------------------------------
# A busca de compra parecida nos dois bancos (item 0.1.13, 20/12/2026): Contagem e o país inteiro ao mesmo tempo.

TIPOS_DO_DOCUMENTO = (("termo_de_referencia", "Termo de referência"), ("estudo_tecnico", "Estudo técnico preliminar"), ("edital", "Edital"),
                      ("contrato", "Contrato (só de órgão federal)"))
SEM_ARQUIVO_NO_PORTAL = ("Contrato do Tribunal de Contas de Minas: o arquivo dele não está no portal federal, então não há download na hora.")
DO_NAVEGADOR = "Texto que o seu navegador baixou do portal. Só você o vê, até a leitura da noite conferir o arquivo."


def _data_iso_br(texto: Any) -> str | None:
    t = str(texto or "")
    return f"{t[8:10]}/{t[5:7]}/{t[:4]}" if len(t) >= 10 and t[4] == "-" else None


def _linha_da_compra_parecida(c: dict, de_contagem: bool) -> str:
    """Uma compra parecida: o objeto (com o link do portal quando há), e embaixo o órgão, a cidade, o valor, a data, a nota e o arquivo."""
    titulo = (f'<a class="titulo" href="{_e(c["link"])}" rel="noopener" target="_blank">{_e(c["objeto"])}{icone("external", "ic mini")}</a>'
              if c.get("link") else f'<span class="titulo">{_e(c["objeto"])}</span>')
    cidade = c.get("cidade")
    partes = [c.get("orgao") or "Órgão sem nome", f"{cidade}/{c['uf']}" if cidade and c.get("uf") else (cidade or c.get("uf"))]
    if c.get("valor") is not None:
        try:
            partes.append(reais(Decimal(str(c["valor"]))))
        except ArithmeticError:
            pass
    partes.append(_data_iso_br(c.get("data")))
    if c.get("numero"):
        partes.append("Compra " + str(c["numero"]))
    partes.append(f"nota de parecença {str(c['semelhanca']).replace('.', ',')}")
    if de_contagem:
        arquivo = ("Tem o documento pedido." if c.get("tem_documento_do_tipo") else "Ainda não tem o documento pedido no sistema.")
    elif c.get("sem_arquivo_no_portal"):
        arquivo = SEM_ARQUIVO_NO_PORTAL
    elif c.get("baixando"):
        arquivo = "O seu navegador está baixando o arquivo do portal federal."
    elif c.get("arquivo_lido"):
        arquivo = "Arquivo já lido no sistema."
    else:
        arquivo = "Arquivo ainda não lido no sistema."
    sem_link = "" if c.get("link") or de_contagem else '<p class="sub">Sem link do portal federal.</p>'
    # a linha da baixa leva a marca que o script da tela apaga junto com o aviso, quando o texto chega (contato/tela_estatica/tela.js)
    marca = " baixando-a-compra" if not de_contagem and not c.get("sem_arquivo_no_portal") and c.get("baixando") else ""
    return (f'<li class="br-card resultado">{titulo}<p>{_e(" · ".join(x for x in partes if x))}</p>'
            f'<p class="sub{marca}">{_e(arquivo)}</p>{sem_link}</li>')


def _compras_de_contagem(dentro: dict) -> str:
    if not dentro["veio"]:
        return (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
                f'<span class="message-title">As compras de Contagem não vieram: {_e(dentro["motivo"])}.</span>'
                '<span>As compras de outras cidades abaixo continuam valendo. Busque de novo para tentar outra vez.</span></div></div>')
    compras = dentro["dados"]["compras_parecidas"]
    if not compras:
        return '<p class="sub">Contagem não tem compra parecida com essa.</p>'
    linhas = "".join(_linha_da_compra_parecida({**c, "cidade": c.get("municipio") or "Contagem", "uf": c.get("uf") or "MG",
                                                "link": c.get("link_do_portal"), "numero": c.get("numero_da_compra")}, True) for c in compras)
    return f'<ul class="resultados">{linhas}</ul>'


def aviso_da_baixa(base: str, baixando: dict) -> str:
    """O aviso enquanto o navegador do servidor baixa o arquivo do portal (Decisão 66, 21/12/2026). O script da tela lê os alvos (data-alvos:
    a chave, a lista de arquivos no portal, os tipos aceitos e os bilhetes dos arquivos de cada compra), baixa a lista e o PDF, tira o texto
    com o pdf.js,
    põe o começo dele no lugar do aviso e manda o texto à rota do envio (data-envio). O aviso nasce escondido: sem o script, nada é baixado
    e as compras seguem com o link do portal."""
    alvos = json.dumps([{k: a.get(k) for k in ("chave", "lista", "tipos", "contrato", "bilhetes")} for a in baixando["alvos"]],
                       ensure_ascii=False, separators=(",", ":"))
    return (f'<div class="baixando" role="status" aria-live="polite" hidden data-alvos="{_e(alvos)}" '
            f'data-envio="{_e(base)}/{COMPRAS_PARECIDAS}/texto" data-pdfjs="{estatico(base, "pdf.min.mjs")}" '
            f'data-pdfjs-worker="{estatico(base, "pdf.worker.min.mjs")}">'
            f'{icone("info")}<p class="texto-do-aviso">{_e(baixando["aviso"])}</p>'
            '<button class="br-button secondary small tentar-de-novo" type="button" hidden>Tentar de novo</button></div>'
            '<section class="texto-de-fora" aria-label="Texto baixado" hidden></section>')


def trecho_guardado(trecho: dict) -> str:
    """O começo do texto da compra mais parecida que já tem arquivo lido no sistema, na página, sem baixar nada."""
    paginas = trecho.get("paginas") or [None, None]
    if trecho.get("paginas_do_arquivo"):
        onde = f"{trecho['paginas_do_arquivo']} página{'s' if trecho['paginas_do_arquivo'] != 1 else ''}"
    elif paginas[0] and paginas[1] and paginas[0] != paginas[1]:
        onde = f"páginas {paginas[0]} a {paginas[1]}"
    else:
        onde = f"página {paginas[0]}" if paginas[0] else ""
    titulo = " · ".join(x for x in (trecho.get("titulo"), onde) if x)
    origem = f'<p class="sub">{_e(DO_NAVEGADOR)}</p>' if trecho.get("origem") == "navegador" else ""
    return (f'<section class="texto-de-fora" aria-label="Texto guardado"><h3>Começo do documento da compra mais parecida</h3>'
            f'<p class="sub">{_e(titulo)}</p>{origem}<p class="trecho">{_e(trecho["texto"])}</p></section>')


def bloco_de_fora(base: str, tipo: str, resultado: dict) -> str:
    """A parte das compras de outras cidades: a lista, o aviso da baixa e a fila da noite. Vai na página ou, quando chega depois, pela rota
    /compras-parecidas/de-fora, que o script da tela põe no lugar."""
    fora = resultado["fora"]
    if not fora["veio"]:
        return (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
                f'<span class="message-title">As compras de outras cidades não vieram: {_e(fora["motivo"])}.</span>'
                '<span>As compras de Contagem acima continuam valendo. Busque de novo para tentar outra vez.</span></div></div>')
    compras = fora["dados"]["compras"]
    html_ = aviso_da_baixa(base, resultado["baixando"]) if resultado.get("baixando") else ""
    if resultado.get("trecho"):
        html_ += trecho_guardado(resultado["trecho"])
    if compras:
        html_ += f'<ul class="resultados">{"".join(_linha_da_compra_parecida(c, False) for c in compras)}</ul>'
    else:
        html_ += '<p class="sub">Nenhuma compra de outra cidade se parece com essa.</p>'
    if resultado.get("fila_da_noite"):
        html_ += ('<p class="sub" role="status">Nenhum dos dois bancos tem compra parecida. O pedido ficou na fila da noite, e o sistema '
                  'procura o documento fora do horário de uso.</p>')
    for falta in (resultado.get("sem_estado"), resultado.get("sem_fila")):
        if falta:
            html_ += f'<p class="sub" role="status">{_e(falta[0].upper() + falta[1:])}.</p>'
    return html_


def pagina_compras_parecidas(*, base: str, cascata: dict, q: str, tipo: str, resultado: dict | None, erro: str = "") -> str:
    """A busca de compra parecida: o formulário e, com a busca feita, as compras de Contagem e as de outras cidades, cada parte com o que
    chegou e o que faltou."""
    opcoes = "".join(f'<option value="{v}"{" selected" if v == tipo else ""}>{_e(r)}</option>' for v, r in TIPOS_DO_DOCUMENTO)
    formulario = (f'<form class="filtros" method="get" action="{_e(base)}/{COMPRAS_PARECIDAS}" aria-label="Buscar compra parecida">'
                  f'<div class="br-input"><label for="cp-q">O que você vai comprar</label><input id="cp-q" name="q" type="search" '
                  f'value="{_e(q)}" maxlength="300" required></div>'
                  f'<div class="br-input"><label for="cp-tipo">Documento que você vai escrever</label><select id="cp-tipo" name="tipo">{opcoes}</select></div>'
                  '<div class="acoes"><button class="br-button primary" type="submit">Buscar</button></div></form>')
    aviso = (f'<div class="br-message danger" role="alert"><div class="icon">{icone("x")}</div><div class="content">'
             f'<span class="message-title">{_e(erro)}</span></div></div>' if erro else "")
    area = ""
    if resultado is not None:
        fora = resultado["fora"]
        if fora.get("vindo"):
            alvo = _e(f"{base}/{COMPRAS_PARECIDAS}/de-fora?" + urlencode(
                {"q": resultado["objeto"], "tipo": tipo, "dentro_vazio": "1" if resultado["dentro_vazio"] else "0"}))
            sem_script = _e(f"{base}/{COMPRAS_PARECIDAS}?" + urlencode({"q": resultado["objeto"], "tipo": tipo, "esperar": "1"}))
            de_fora = (f'<div class="de-fora" data-de-fora="{alvo}" aria-busy="true" role="status" aria-live="polite">'
                       '<p class="sub">A busca nas compras de outras cidades ainda está vindo. As compras de Contagem acima já estão completas.</p>'
                       f'<noscript><p><a href="{sem_script}">Ver as compras de outras cidades</a></p></noscript></div>')
        else:
            de_fora = f'<div class="de-fora">{bloco_de_fora(base, tipo, resultado)}</div>'
        area = (f'<section aria-labelledby="cp-contagem"><h2 id="cp-contagem">Compras de Contagem</h2>{_compras_de_contagem(resultado["dentro"])}</section>'
                f'<section aria-labelledby="cp-fora"><h2 id="cp-fora">Compras de outras cidades</h2>{de_fora}</section>')
    corpo = (f'<h1>Compras parecidas</h1><p class="sub">A busca olha as compras de Contagem e as compras do país inteiro publicadas no portal '
             f'federal, de 2024 em diante.</p>{aviso}{formulario}{area}')
    return pagina_com_casca("Compras parecidas", corpo, base=base, cascata=cascata, ativo=COMPRAS_PARECIDAS,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Compras parecidas", None)])


