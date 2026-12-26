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
import re
import secrets
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from contato import tela_exemplo as ex
from contato.caracteres_dos_campos import SOMEM, VIRAM_ESPACO
from contato.codigo_html_no_texto import sem_codigo_html
from contato.porta_do_cpf import texto_sem_cpf

VERSAO_ESTATICA = "1"
# A regra do e-mail é a de acesso_do_piloto.PADRAO_EMAIL, e tests/test_campos_limpos.py exige que as duas sejam iguais. Ela é escrita aqui porque a
# tela não carrega o acesso_do_piloto, que traz o cliente do banco. O tela.js confere por ela antes de enviar.
REGRA_DO_EMAIL = r"^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$"
SENHAS_DIFERENTES = "As duas senhas não são iguais. Digite a senha inicial de novo nos dois campos."  # a do servidor: os campos voltam vazios
CORRIJA_A_SENHA = "As duas senhas não são iguais. Confira as duas e corrija a que está errada."          # a da página: os campos continuam preenchidos
EMAIL_REPETIDO = "Já existe um usuário com este e-mail. Nada foi trocado."
FALTA_A_SECRETARIA = "Usuário de perfil Secretaria precisa de uma secretaria."
AVISO_DO_EMAIL = "Confira o e-mail. Ele precisa do @ e do endereço completo, como nome@contagem.mg.gov.br."
PASTA_ESTATICA = Path(__file__).parent / "tela_estatica"
# O Plano anual saiu do menu e da página inicial em 20/12/2026 (Ramon: "o plano anual não foi uma feature que conversamos nem ser
# importante?"). O código dele continua inteiro. Para voltar, troque o dicionário abaixo por {"plano-anual": "Plano anual"}: o cartão
# da página inicial, o item do menu e a rota /plano-anual voltam juntos.
SISTEMAS_NA_NAVEGACAO: dict[str, str] = {}
USUARIOS = "usuarios"  # só para o perfil central: cadastrar e listar os usuários da prefeitura
CUSTO_IA = "custo-ia"  # só para o usuário com ve_custo (a Bring Data); não vem da cascata  # só entra no menu o que está pronto: nada de "Em breve"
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
    """Todo texto que a tela mostra passa por aqui. O sinal que a fonte mandou como código (&quot; no lugar das aspas) volta a ser sinal antes do escape:
    sem isso o & dele era escapado, e a pessoa lia o código."""
    return html.escape(sem_codigo_html(str(texto if texto is not None else "")), quote=True)


CONFERE_EMAIL = f'data-email="{_e(REGRA_DO_EMAIL)}" data-erro="{_e(AVISO_DO_EMAIL)}"'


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
            f'<script src="{estatico(base, "tela.js")}" data-somem="{SOMEM}" data-viram-espaco="{VIRAM_ESPACO}" defer></script>\n</head>\n')


def com_rotulos(corpo: str) -> str:
    """Põe em cada célula o nome da coluna dela (data-th). No celular a linha da tabela vira um bloco, e o tela.css mostra esse nome em cima do valor."""
    def tabela_(achado: re.Match) -> str:
        cabeca, resto = achado[0].split("</thead>", 1)
        nomes = [re.sub(r"<[^>]+>", "", th) for th in re.findall(r"<th\b[^>]*>(.*?)</th>", cabeca, re.S)]

        def linha(tr: re.Match) -> str:
            coluna = 0

            def celula(td: re.Match) -> str:
                nonlocal coluna
                nome, vao = nomes[coluna] if coluna < len(nomes) else "", re.search(r'colspan="(\d+)"', td[2])
                coluna += int(vao[1]) if vao else 1
                return td[0] if td[1] == "th" or "data-th" in td[2] else f'<td data-th="{nome}"{td[2]}>'
            return re.sub(r"<(td|th)\b([^>]*)>", celula, tr[0])
        return cabeca + "</thead>" + re.sub(r"<tr\b.*?</tr>", linha, resto, flags=re.S)
    return re.sub(r"<table>.*?</table>", tabela_, corpo, flags=re.S)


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
             + itens)
    if central:
        itens += (f'<li><a href="{_e(base)}/{USUARIOS}"{CORRENTE if ativo == USUARIOS else ""}>{icone("list")}<span>Usuários</span></a></li>')
    if u.get("ve_custo") is True:
        itens += (f'<li><a href="{_e(base)}/{CUSTO_IA}"{CORRENTE if ativo == CUSTO_IA else ""}>{icone("list")}<span>Custo de IA</span></a></li>')
    itens += f'<li><a href="{_e(base)}/fornecedores"{CORRENTE if ativo == "fornecedores" else ""}>{icone("list")}<span>Fornecedores</span></a></li>'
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
            f'<main id="conteudo" tabindex="-1">\n{aviso}{trilha}\n{com_rotulos(corpo)}\n</main>\n</div>\n'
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
            '<input id="email" name="email" type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="username" '
            f'{CONFERE_EMAIL} required></div>\n'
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


ABRINDO = "Estamos abrindo esta página."
FORA_DO_AR = "O sistema está fora do ar. Esta página volta sozinha."      # o tela.js troca a frase depois de 1 minuto
ENVIO_SEM_CONFIRMACAO = "O seu envio não foi confirmado. Quando o sistema voltar, esta página mostra o que ficou gravado."


def bloco_que_volta(destino: str, verifica: str | None = None, envio: bool = False, fora: bool = False) -> str:
    """O que a tela mostra quando o banco não responde. O tela.js pergunta sozinho por `verifica` (ou pelo próprio destino) e abre o destino quando
    ele responde. Nada aqui pede para a pessoa tentar de novo (Ramon, 23/12/2026: "Um aviso de tente novamente é inaceitável"). `envio` diz que
    o pedido que caiu era uma gravação: ela não é refeita, porque pode ter sido gravada antes de a resposta se perder."""
    return (f'<section class="volta" data-volta="{_e(destino)}" data-verifica="{_e(verifica or destino)}" data-fora="{_e(FORA_DO_AR)}" aria-busy="true">'
            f'<p class="espera" role="status">{icone("refresh")}<span>{_e(FORA_DO_AR if fora else ABRINDO)}</span></p>'
            f'{f"<p>{_e(ENVIO_SEM_CONFIRMACAO)}</p>" if envio else ""}'
            '<div class="barras-da-volta" aria-hidden="true"><i></i><i></i><i></i></div></section>')


def pagina_que_volta(base: str, destino: str, verifica: str | None = None, envio: bool = False, fora: bool = False) -> str:
    """A página inteira do bloco acima. Sem JavaScript, o navegador abre o destino de 10 em 10 segundos."""
    cabeca = cabecalho_da_pagina("Abrindo", base).replace(
        "</head>", f'<noscript><meta http-equiv="refresh" content="10;url={_e(destino)}"></noscript>\n</head>')
    return (cabeca + f'<body class="entrada">\n<main id="conteudo" class="cartao-entrada">{bloco_que_volta(destino, verifica, envio, fora)}</main>\n'
            '</body>\n</html>\n')


def pagina_de_erro(titulo: str, texto: str, base: str, cascata: dict | None = None) -> str:
    corpo = (f'<section class="vazio" aria-labelledby="h-erro">{icone("alert", "ic grande")}<h1 id="h-erro">{_e(titulo)}</h1>'
             f'<p>{_e(texto)}</p><a class="br-button primary" href="{_e(base)}/">Voltar ao início</a></section>')
    if cascata:
        return pagina_com_casca(titulo, corpo, base=base, cascata=cascata)
    return (cabecalho_da_pagina(titulo, base) + f'<body class="entrada">\n<main id="conteudo" class="cartao-entrada">{corpo}</main>\n'
            '</body>\n</html>\n')


# ---------------------------------------------------------------------------------------------------------
# Início (a cascata).

def tabela_de_processos(processos: list, central: bool, base: str | None = None) -> str:
    """Com `base`, cada linha ganha o caminho para a página das compras parecidas do processo."""
    linhas = "".join(
        f'<tr><td>{_e(p["referencia"])}</td><td>{_e(p["titulo"])}</td><td>{_e(p["sistema"])}</td>'
        + (f'<td>{_e(p["secretaria"])}</td>' if central else "")
        + f'<td>{_e(p["etapa_nome"])}</td>'
        + (f'<td><a href="{_e(base)}/compras-parecidas?processo={int(p["id"])}">Compras parecidas</a></td>' if base is not None else "")
        + "</tr>" for p in processos)
    return ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Processos de compra">'
            '<table><caption>Processos de compra</caption><thead><tr><th scope="col">Referência</th><th scope="col">Título</th>'
            '<th scope="col">Sistema</th>' + ('<th scope="col">Secretaria</th>' if central else "")
            + '<th scope="col">Etapa</th>' + ('<th scope="col">Modelo</th>' if base is not None else "")
            + f'</tr></thead><tbody>{linhas}</tbody></table></div></div>')


SEM_PROCESSO = ("Nenhum processo de compra aberto.", "Abra o primeiro em Novo pedido.")


def _novo_pedido(base: str) -> str:
    """Toda compra começa no pedido (Decisão 259), e por isso a lista das compras aponta para ele."""
    return f'<a class="br-button primary small" href="{_e(base)}/pedido">Novo pedido</a>'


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
        area = estado_vazio(*SEM_PROCESSO)
    corpo = (f'<h1>{_e(c["setor"]["nome"])}</h1>\n<p class="sub">{_e(c["prefeitura"]["nome"])}</p>\n'
             + (f'<section aria-labelledby="h-sis"><h2 id="h-sis" class="sr-only">Sistemas</h2><div class="grade-sistemas">{cartoes}</div></section>\n' if cartoes else "")
             + f'<section class="area-tabela" aria-labelledby="h-proc"><div class="barra-tabela"><h2 id="h-proc">Processos de compra</h2>{_novo_pedido(base)}</div>{area}</section>')
    return pagina_com_casca(c["setor"]["nome"], corpo, base=base, cascata=c,
                            migalhas=[(c["prefeitura"]["nome"], None), (c["setor"]["nome"], None)])


LINHAS_DO_PEDIDO = 50                    # o teto de linhas da tela (Decisão 267), num lugar só. O banco aceita até processo_da_compra.MAXIMO_DE_ITENS_DO_PEDIDO
LINHAS_QUE_ABREM = 5                     # quantas a página já traz. As outras nascem no botão Mais uma linha
CONSULTAS_JUNTAS_DO_PEDIDO = 2           # quantas linhas a página consulta ao mesmo tempo. Cada consulta usa uma conexão do banco
# as 8 da imitação das telas (Decisão 258) e outras 21 que aparecem nos termos e editais de Contagem. A primeira já vem escolhida. O banco guarda qualquer texto de até
# processo_da_compra.TAMANHO_DA_UNIDADE letras: para mudar a lista, basta mudar aqui
UNIDADES_DO_PEDIDO = ("unidade", "ampola", "bisnaga", "bloco", "caixa", "cápsula", "comprimido", "conjunto", "diária", "envelope", "frasco", "galão", "hora", "kit", "lata", "litro",
                      "mês", "metro", "metro cúbico", "metro quadrado", "pacote", "par", "peça", "quilo", "quilômetro", "rolo", "saco", "serviço", "tubo")
SEM_ITEM = "nenhum"                      # o que o campo i_n leva quando a linha segue sem item do catálogo (Decisão 69)
NAO_ACHAMOS = "Não achamos este item no Catálogo Federal. O pedido segue com o texto que você escreveu."
NENHUM_DESTES = "Nenhum destes. Seguir com o texto que eu escrevi"
SEGUE_COM_O_TEXTO = "O pedido segue com o texto que você escreveu, sem item do Catálogo Federal."
PROCURAR_OUTRO, PROCURAR_DE_NOVO = "Não é este item? Procurar outro", "Procurar com outro nome"
COMO_PROCURAR = "Escreva outro nome para procurar na lista oficial do governo. O texto do seu pedido não muda."
ITEM_TROCADO = "Item trocado. O texto do seu pedido não mudou."
MESMO_ITEM = "A procura trouxe este mesmo item. Veja os outros na lista."
TROCA_SEM_ITEM = "Não achamos “{}” na lista oficial do governo. O item de antes continua."
TROCA_SEM_RESPOSTA = "A troca aparece quando você clicar em Abrir pedido."
PEDIDO_COM_CPF = ("Este pedido tem um CPF. Tire o número antes de continuar.", "Você pode seguir mesmo assim.")      # Decisão 264
LINHA_COM_CPF = "Esta linha tem um CPF."
ESPERA_DA_LINHA = "Procurando o item no catálogo."
LINHA_SEM_RESPOSTA = "O item desta linha aparece quando você clicar em Abrir pedido."
ESPERA_DO_PEDIDO = "Estamos terminando de achar os itens. Nada foi gravado ainda."
CONFIRA_O_PEDIDO = "Confira o item que acabou de aparecer e clique em Abrir pedido."
VARIAS_SECRETARIAS, NENHUMA_SECRETARIA = "Mais de uma secretaria tem esse nome. Escolha uma na lista.", "Nenhuma secretaria tem esse nome."
FALTA_ESCOLHER_A_SECRETARIA = "Escolha na lista a secretaria que pede."
FALTA_A_QUANTIDADE, FALTA_O_TEXTO = "Escreva nesta linha uma quantidade maior que zero, em números.", "Escreva nesta linha o que você precisa."


def tem_cpf(texto: str) -> bool:
    """A regra é a que esconde o CPF em todas as saídas do sistema (contato/porta_do_cpf.py)."""
    return texto_sem_cpf(texto) != texto


def item_da_linha(n: int, linha: dict) -> str:
    """O que vai na coluna do item: a lista com o item encaixado e as alternativas, o caminho para procurar outro e, em a_n, o texto que gerou a lista. Quando o catálogo não tem o
    que a linha pede, o aviso de que o pedido segue com o texto dela. Antes da consulta, só o item que a pessoa já tinha escolhido, para a consulta o manter."""
    e, cpf = linha.get("encaixe"), f'<p class="ajuda" data-tem-cpf>{_e(LINHA_COM_CPF)}</p>' if tem_cpf(linha.get("texto", "")) else ""
    if e is None:
        return f'<input type="hidden" name="i_{n}" value="{_e(linha.get("item", ""))}">{cpf}'
    escondido = lambda sim: "" if sim else " hidden"  # noqa: E731
    sem_item, nada = e["escolhido"] == SEM_ITEM, linha.get("nada", "")
    if e["opcoes"]:
        opcoes = ""
        for o in e["opcoes"]:
            valor, rotulo = f'{o["tipo"]}:{o["codigo"]}', "Material" if o["tipo"] == "material" else "Serviço"
            opcoes += f'<option value="{_e(valor)}"{" selected" if valor == e["escolhido"] else ""}>{rotulo} {o["codigo"]} - {_e(o["descricao"])}</option>'
        item = (f'<label class="sr-only" for="i_{n}">Item do catálogo da linha {n}</label><select id="i_{n}" name="i_{n}" data-em-lista>{opcoes}'
                f'<option value="{SEM_ITEM}"{" selected" if sem_item else ""}>{_e(NENHUM_DESTES)}</option></select>'
                f'<p class="ajuda" data-segue-com-o-texto{escondido(sem_item)}>{_e(SEGUE_COM_O_TEXTO)}</p>')
    else:
        item = f'<p class="ajuda">{_e(NAO_ACHAMOS)}</p><input type="hidden" name="i_{n}" value="{SEM_ITEM}">'
    trocou = "antes" in linha
    confirmacao = (f'<p class="trocou" role="status" data-trocou{escondido(trocou)}>{icone("check", "ic mini")}'
                   f'<span>{_e(MESMO_ITEM if trocou and linha["antes"] == e["escolhido"] else ITEM_TROCADO)}</span></p>' if e["opcoes"] else "")
    outro = (f'<details class="outro-item"{" open" if nada else ""}><summary>{_e(PROCURAR_OUTRO if e["opcoes"] else PROCURAR_DE_NOVO)}</summary><div>'
             f'<label for="p_{n}">{_e(COMO_PROCURAR)}</label><div class="campo-e-botao"><input id="p_{n}" name="p_{n}" type="text" maxlength="500" value="{_e(nada)}" data-procurado="{_e(nada)}">'
             '<button class="br-button secondary small" type="submit" name="acao" value="encaixar" data-procurar>Procurar</button></div>'
             f'<p role="status" data-recado>{_e(TROCA_SEM_ITEM.format(nada)) if nada else ""}</p></div></details>')
    return f'{item}{confirmacao}{cpf}{outro}<input type="hidden" name="a_{n}" value="{_e(linha.get("aplicada", ""))}">'


def _linha_do_pedido(n: int | str, linha: dict) -> str:
    """Uma linha da tabela do pedido. No molde da linha nova, n é {n}, e o tela.js põe o número."""
    unidade = linha.get("unidade") or UNIDADES_DO_PEDIDO[0]
    unidades = "".join(f'<option value="{_e(u)}"{" selected" if u == unidade else ""}>{_e(u)}</option>' for u in UNIDADES_DO_PEDIDO)
    return (f'<tr data-linha="{n}"><td><label class="sr-only" for="t_{n}">O que você precisa, linha {n}</label>'
            f'<textarea id="t_{n}" name="t_{n}" rows="1" maxlength="500" placeholder="Ex.: papel sulfite A4">{_e(linha.get("texto", ""))}</textarea>'
            f'<input type="hidden" name="b_{n}" value="{_e(linha.get("busca", ""))}"></td>'
            f'<td><label class="sr-only" for="n_{n}">Quantidade, linha {n}</label>'
            f'<input id="n_{n}" name="n_{n}" type="text" inputmode="decimal" size="8" value="{_e(linha.get("quantidade_digitada", ""))}"></td>'
            f'<td><label class="sr-only" for="u_{n}">Unidade, linha {n}</label><select id="u_{n}" name="u_{n}">{unidades}</select></td>'
            f'<td data-item aria-live="polite">{item_da_linha(n, linha) if linha else ""}</td></tr>')


def pagina_pedido(*, base: str, cascata: dict, token: str, linhas: list, valores: dict, erro: str = "", aviso: str = "") -> str:
    """O pedido em texto livre, numa tabela só. O tela.js consulta cada linha sozinha quando a pessoa sai do campo, e o item aparece na linha dela. Para trocar, a pessoa escolhe outro
    na lista ou procura outro nome, e o texto do pedido não muda. Sem JavaScript, os botões Encontrar no catálogo, Procurar e Mais uma linha enviam a página."""
    central = cascata["usuario"]["papel"] == "central"
    classe, papel, ic = ("danger", "alert", "x") if erro else ("info", "status", "info")
    aviso = (f'<div class="br-message {classe}" role="{papel}"><div class="icon">{icone(ic)}</div><div class="content">'
             f'<span class="message-title">{_e(erro or aviso)}</span></div></div>' if erro or aviso else "")
    cpf = (f'<div class="br-message warning" role="alert" data-aviso-do-cpf{"" if any(tem_cpf(l["texto"]) for l in linhas) else " hidden"}><div class="icon">{icone("alert")}</div>'
           f'<div class="content"><span class="message-title">{_e(PEDIDO_COM_CPF[0])}</span><span>{_e(PEDIDO_COM_CPF[1])}</span></div></div>')
    por_n = {l["n"]: l for l in linhas}
    quantas = max(LINHAS_QUE_ABREM, valores.get("linhas", 0), *por_n)
    corpos = "".join(_linha_do_pedido(n, por_n.get(n, {})) for n in range(1, quantas + 1))
    molde = f'<template data-molde>{_linha_do_pedido("{n}", {})}</template>' if quantas < LINHAS_DO_PEDIDO else ""
    mais = ('<button class="br-button secondary small" type="submit" name="acao" value="mais" formnovalidate data-mais-uma>Mais uma linha</button>' if molde else "")
    cabeca = ('<th scope="col">O que você precisa (escreva do seu jeito)</th><th scope="col">Quantidade</th>'
              '<th scope="col">Unidade</th><th scope="col">Item do Catálogo Federal</th>')
    legenda = ("Escreva o que você precisa, a quantidade e a unidade. O sistema procura o item no Catálogo Federal, a lista oficial do governo, e mostra o que achou na mesma linha, para "
               "você conferir.")
    secretaria = ""
    if central:
        secretaria = _campo_select("pd-secretaria", "secretaria", "Secretaria que pede", [("", "Escolha a secretaria")]
                                   + [(s["slug"], s["nome"]) for s in cascata["secretarias"]], valores.get("secretaria", ""),
                                   atributos=f' required data-em-lista data-digita="Digite o nome ou escolha na lista" data-varias="{_e(VARIAS_SECRETARIAS)}" '
                                             f'data-nenhuma="{_e(NENHUMA_SECRETARIA)}" data-falta="{_e(FALTA_ESCOLHER_A_SECRETARIA)}"')
    # sem JavaScript, o Enter aciona o primeiro botão do formulário: ele procura os itens, e nunca abre o pedido
    form = (f'<form class="filtros" method="post" action="{_e(base)}/pedido" aria-label="Pedido" autocomplete="off" data-pedido="{CONSULTAS_JUNTAS_DO_PEDIDO}" data-teto="{LINHAS_DO_PEDIDO}" '
            f'data-espera="{_e(ESPERA_DA_LINHA)}" data-sem-resposta="{_e(LINHA_SEM_RESPOSTA)}" data-troca-sem-resposta="{_e(TROCA_SEM_RESPOSTA)}" '
            f'data-terminando="{_e(ESPERA_DO_PEDIDO)}" data-confira="{_e(CONFIRA_O_PEDIDO)}" data-trocado="{_e(ITEM_TROCADO)}" data-falta-n="{_e(FALTA_A_QUANTIDADE)}" data-falta-t="{_e(FALTA_O_TEXTO)}">'
            '<button type="submit" name="acao" value="encaixar" hidden formnovalidate>Encontrar no catálogo</button>'
            f'<input type="hidden" name="token" value="{_e(token)}"><input type="hidden" name="pagina" value="{secrets.token_hex(8)}"><input type="hidden" name="linhas" value="{quantas}">'
            f'{secretaria}<p class="explica">{_e(legenda)}</p>'
            '<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Linhas do pedido">'
            f'<table><thead><tr>{cabeca}</tr></thead><tbody>{corpos}{molde}</tbody></table></div></div>'
            f'<div class="mais-linhas">{mais}<span>Cabem até {LINHAS_DO_PEDIDO} itens num pedido.</span></div>'
            '<p class="explica" role="status" data-estado></p>'
            '<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="abrir">Abrir pedido</button>'
            '<noscript><button class="br-button secondary" type="submit" name="acao" value="encaixar" formnovalidate>Encontrar no catálogo</button></noscript></div></form>')
    corpo = ('<div class="titulo-pagina"><h1>Novo pedido</h1></div>\n'
             '<p class="sub">O pedido aberto aparece em Processos de compra.</p>\n'
             f'{aviso}{cpf}\n<section class="area-tabela" aria-label="Pedido">{form}</section>')
    return pagina_com_casca("Novo pedido", corpo, base=base, cascata=cascata, ativo="pedido",
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Novo pedido", None)])


def pagina_processos(*, base: str, cascata: dict, processos: list, aberto: bool = False, molde: str = "") -> str:
    """Os processos que o usuário vê. `molde` é o <template> da espera, que o tela.js mostra no clique em Compras parecidas (contato/tela_compras_parecidas.py, MOLDE_DA_ESPERA)."""
    central = cascata["usuario"]["papel"] == "central"
    aviso = (f'<div class="br-message success" role="status"><div class="icon">{icone("check")}</div><div class="content">'
             '<span class="message-title">Processo aberto na etapa do pedido.</span></div></div>' if aberto else "")
    area = tabela_de_processos(processos, central, base) if processos else estado_vazio(*SEM_PROCESSO)
    corpo = (f'<div class="titulo-pagina"><h1>Processos de compra</h1></div>\n'
             f'<p class="sub">{"Todos os processos da prefeitura." if central else "Os processos da sua secretaria."}</p>\n{aviso}\n'
             f'<section class="area-tabela" aria-labelledby="h-lista"><div class="barra-tabela"><h2 id="h-lista">Abertos ({numero_br(len(processos))})</h2>{_novo_pedido(base)}</div>{area}</section>{molde if processos else ""}')
    return pagina_com_casca("Processos de compra", corpo, base=base, cascata=cascata, ativo="processos",
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Processos de compra", None)])


# ---------------------------------------------------------------------------------------------------------
# Painel do plano anual.

def etiqueta_situacao(codigo: str) -> str:
    rotulo, classe, ic = ex.SITUACOES[codigo]
    return f'<span class="br-tag sit {classe}">{icone(ic, "ic mini")}<span>{_e(rotulo)}</span></span>'


def _campo_select(id_: str, nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str, travado: bool = False, atributos: str = "") -> str:
    itens = "".join(f'<option value="{_e(v)}"{" selected" if v == atual else ""}>{_e(t)}</option>' for v, t in opcoes)
    extra = f'<p class="ajuda">{icone("lock", "ic mini")} Fixo pelo seu acesso.</p>' if travado else ""
    return (f'<div class="br-input campo-select"><label for="{id_}">{_e(rotulo)}</label>'
            f'<select id="{id_}" name="{nome}"{" disabled" if travado else ""}{atributos}>{itens}</select>{extra}</div>')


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
    return bloco_que_volta(f"{base}/plano-anual{consulta(p)}")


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
            f'<div class="br-input"><label for="u-email">E-mail</label><input id="u-email" name="email" type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false" maxlength="200" '
            f'value="{_e(v.get("email", ""))}" {CONFERE_EMAIL} data-email-repetido="{_e(EMAIL_REPETIDO)}" required></div>'
            + _campo_select("u-papel", "papel", "Perfil", perfis, v.get("papel", "secretaria"))
            + _campo_select("u-secretaria", "secretaria", "Secretaria (só para o perfil Secretaria)", secretarias, v.get("secretaria", ""),
                            atributos=f' data-exigida-por="secretaria" data-erro="{_e(FALTA_A_SECRETARIA)}"')
            + '<div class="br-input"><label for="u-senha">Senha inicial (mínimo 10 caracteres)</label>'
              '<input id="u-senha" name="senha" type="password" autocomplete="new-password" minlength="10" required></div>'
              '<div class="br-input"><label for="u-senha2">Repita a senha inicial</label>'
              '<input id="u-senha2" name="senha2" type="password" autocomplete="new-password" minlength="10" '
              f'data-igual-a="senha" data-erro="{_e(CORRIJA_A_SENHA)}" required></div>'
              '<div class="acoes"><button class="br-button primary" type="submit">Cadastrar usuário</button></div></form>')
    linhas = "".join(
        f'<tr><td>{_e(u["nome"])}</td><td data-email-cadastrado>{_e(u["email"])}</td><td>{_e(PERFIL_ROTULO.get(u["papel"], u["papel"]))}</td>'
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
