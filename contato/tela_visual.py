"""A aparência da tela do piloto: o HTML de cada página (casca, login, painel, detalhe, busca, estados).

Entrada: o que a rota já decidiu (cascata do usuário, itens já filtrados e ordenados, o estado dos filtros).
Processamento: monta HTML com as classes do pacote @govbr-ds/core 3.7.0 (botão, campo, tabela, etiqueta, aviso, paginação,
trilha) e as folhas `tema-bring.css` (só variáveis) e `tela.css` (leiaute e movimento). Nenhum estilo na linha e nenhum script
na linha, porque a política de conteúdo só aceita arquivos do próprio site (`/static/`).
Saída: texto HTML. Tudo o que vem de fora passa por `_e`.

COMO UMA TELA NOVA USA O PACOTE DE INTERFACE (interface.js e interface.css, em tela_estatica):
Montada com `pagina_com_casca`, ela já nasce com: botão cinza que não aceita o segundo clique, desenho cinza na troca de página, frase embaixo do campo obrigatório vazio, Mostrar na
senha, escolha por digitação na lista de 12 opções ou mais, aviso de internet caída, aviso do fim da sessão, teclado e letra mínima de 14. O resto se pede assim:
- Gravou: redirecione para `?novo=<id>` e ponha na página `aviso_certo("Pedido 42 aberto.", link_em_html, "novo")`. Ele some sozinho, não volta ao recarregar e apaga o rascunho.
- O servidor recusou um campo: `data-ui-erro="frase"` nesse campo e `faixa_de_erro(frase, no_campo=True)` no alto. Recusa que não é de um campo: `faixa_de_erro(frase)`.
- Botão que chama código da própria página (fetch): `UI.espera(botao, promessa)` no tela.js, ou `UI.prende(botao, "Procurando")` e depois `UI.solta(botao)`.
- Formulário: `data-ui-primeiro-campo` põe o cursor, `data-ui-rascunho="nome"` guarda o que foi escrito, e `data-ui-protege` pergunta antes de sair (um dos dois, nunca os dois).
- Envio que não pode gravar duas vezes: `data-ui-numero="campo"`. O número vai nesse campo, repete no reenvio, e quem grava responde ao repetido com o mesmo acerto.
- Dia: `_campo_data(id, nome, rotulo, iso)` na tela e `tela_do_piloto._data` na rota. Regra própria de um campo: `data-erro="frase"`, com a regra no tela.js.
- Voltar para a lista na mesma página e altura: `data-ui-voltar` no link. A trilha já faz isso. Baixar arquivo: `data-ui-baixa`, com a frase da chegada em `data-aviso`.
- Ação sem volta: `data-ui-pergunta="Excluir?"`, `data-texto` e `data-sim` no botão. Lista que tem código próprio: `data-ui-nativo` no select.
- Lista que cabe na página (até umas 500 linhas): `<table id="nome" data-ui-tabela data-busca="Procurar ...">` com `<caption>`. `data-ui-filtro` no th vira filtro com a conta de cada
  opção, `data-ui-fixa` tira a ordem da coluna, e `data-valor` no td é o que vale na conta.
- Lista que o servidor corta: `barra_de_filtros`, `escolha_do_filtro`, `rodape_da_lista` e `tela_do_piloto._por_pagina`, como em `tela_da_compra.pagina_das_compras`. O filtro fica no endereço.
- Lista vazia: `estado_vazio(título, frase, botão do próximo passo)`, com um texto para a que nunca teve nada e outro para o filtro que não achou.
"""
from __future__ import annotations

import datetime as dt_
import functools
import hashlib
import html
import re
import secrets
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from contato import etapas_da_compra, ia_sem_resposta
from contato import tela_exemplo as ex
from contato.caracteres_dos_campos import SOMEM, VIRAM_ESPACO
from contato.codigo_html_no_texto import sem_codigo_html
from contato.porta_do_cpf import texto_sem_cpf

VERSAO_ESTATICA = "1"
# A regra do e-mail é a de acesso_do_piloto.PADRAO_EMAIL, e tests/test_campos_limpos.py exige que as duas sejam iguais. Ela é escrita aqui porque a
# tela não carrega o acesso_do_piloto, que traz o cliente do banco. O tela.js confere por ela antes de enviar.
REGRA_DO_EMAIL = r"^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$"
SENHAS_DIFERENTES = "As duas senhas não são iguais. Digite a senha de novo nos dois campos."  # a do servidor: os campos voltam vazios
CORRIJA_A_SENHA = "As duas senhas não são iguais. Confira as duas e corrija a que está errada."          # a da página: os campos continuam preenchidos
ESQUECEU_A_SENHA = "Esqueci a senha"      # a ligação da entrada (contato/tela_da_senha_esquecida.py)
SENHA_TROCADA = "A sua senha foi trocada. Entre com a senha nova."
EMAIL_REPETIDO = "Já existe um usuário com este e-mail. Nada foi trocado."
FALTA_A_SECRETARIA = "Usuário de secretaria precisa de uma secretaria."
ESCREVA_O_DIA = "Escreva o dia, o mês e o ano, como 31/12/2026."
AVISO_DO_EMAIL = "Confira o e-mail. Ele precisa do @ e do endereço completo, como nome@contagem.mg.gov.br."
PASTA_ESTATICA = Path(__file__).parent / "tela_estatica"
# O Plano anual saiu do menu e da página inicial em 20/12/2026 (Ramon: "o plano anual não foi uma feature que conversamos nem ser
# importante?"). O código dele continua inteiro. Para voltar, troque o dicionário abaixo por {"plano-anual": "Plano anual"}: o cartão
# da página inicial, o item do menu e a rota /plano-anual voltam juntos.
SISTEMAS_NA_NAVEGACAO: dict[str, str] = {}
USUARIOS = "usuarios"  # para o perfil central e para quem ele autorizou a criar os acessos da secretaria (contato/usuarios_na_tela.py)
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
    "copiar": '<rect x="8.5" y="8.5" width="11" height="11" rx="1.8"/><path d="M15.5 8.5V6A1.5 1.5 0 0 0 14 4.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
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

def cabecalho_da_pagina(titulo: str, base: str, da_compra: bool = False) -> str:
    """`da_compra` traz a aparência e o comportamento das páginas de uma compra. Quem ainda não entrou no sistema não os carrega."""
    aparencia = f'<link rel="stylesheet" href="{estatico(base, "compra.css")}">\n' if da_compra else ""
    script = f'<script src="{estatico(base, "compra.js")}" defer></script>\n' if da_compra else ""
    return ('<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
            f'<title>{_e(titulo)} | Bring Data</title>\n'
            f'<link rel="preload" href="{estatico(base, "sora-400-latin.woff2")}" as="font" type="font/woff2" crossorigin>\n'
            f'<link rel="stylesheet" href="{estatico(base, "govbr.css")}">\n'
            f'<link rel="stylesheet" href="{estatico(base, "tema-bring.css")}">\n'
            f'<link rel="stylesheet" href="{estatico(base, "interface.css")}">\n<link rel="stylesheet" href="{estatico(base, "tela.css")}">\n{aparencia}'
            # o pacote de interface vai sem defer: a página só aparece com ele ligado, e nenhum clique passa antes dele na internet lenta
            f'<script src="{estatico(base, "interface-ajustes.js")}"></script>\n<script src="{estatico(base, "interface.js")}"></script>\n'
            f'<script src="{estatico(base, "tela.js")}" data-somem="{SOMEM}" data-viram-espaco="{VIRAM_ESPACO}" defer></script>\n{script}</head>\n')


def aviso_certo(texto: str, acao: str = "", tira: str = "") -> str:
    """O que acabou de ser gravado, com o caminho até ele. O pacote de interface mostra a frase no canto da tela por 8 segundos, apaga o rascunho do que foi enviado e tira do
    endereço os nomes de `tira`: recarregar a página não repete o aviso. Sem JavaScript, ele fica no lugar em que está escrito (tela.css). `acao` já vem em HTML."""
    return f'<div data-ui-aviso="certo" role="status" data-tira="{_e(tira)}"><span>{_e(texto)}</span> {acao}</div>'


def faixa_de_erro(texto: str, no_campo: bool = False) -> str:
    """A faixa vermelha do alto. Com `no_campo`, a mesma frase já sai embaixo do campo errado (data-ui-erro), e a faixa só aparece para quem está sem JavaScript."""
    return (f'<div class="br-message danger" role="alert"{" data-so-sem-js" if no_campo else ""}><div class="icon">{icone("x")}</div><div class="content">'
            f'<span class="message-title">{_e(texto)}</span></div></div>')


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


def faixa_das_etapas(feitas: int, atual: int, destinos: dict[int, str], pendentes: dict[int, str] | None = None) -> str:
    """As 9 etapas no alto do Novo pedido e de toda página da compra aberta: quantas já foram feitas, a de agora e o endereço das que abrem. Sem endereço, a etapa não tem clique. As
    `pendentes` ficaram para trás com campo sem preencher, e não ficam verdes: {etapa: a frase que diz quais}."""
    itens, pendentes = "", pendentes or {}
    for n, (_, nome) in enumerate(etapas_da_compra.ETAPAS, 1):
        verde = n <= feitas and n not in pendentes
        classe, corrente = "feita" if verde else "agora" if n == atual else "depois", ' aria-current="step"' if n == atual else ""
        dentro = f'<i>{icone("check") if verde else n}</i><span>{_e(nome)}</span>'
        if n in pendentes:
            corrente, dentro = f'{corrente} title="{_e(pendentes[n])}"', f'{dentro}<span class="sr-only">. {_e(pendentes[n])}</span>'
        itens += f'<li class="{classe}"{corrente}>' + (f'<a href="{destinos[n]}">{dentro}</a>' if n in destinos else f"<span>{dentro}</span>") + "</li>"
    return f'<nav class="etapas" aria-label="Etapas da compra"><ol>{itens}</ol></nav>'


def pagina_com_casca(titulo: str, corpo: str, *, base: str, cascata: dict, ativo: str = "", migalhas: list | None = None,
                     busca: str = "", exemplo: bool = False) -> str:
    u, c = cascata["usuario"], cascata
    central = u["papel"] == "central"
    etiqueta = c["setor"]["nome"] if central else (c["secretarias"][0]["nome"] if c["secretarias"] else "Secretaria")
    itens = "".join(
        f'<li><a href="{_e(base)}/{_e(s["slug"])}"{CORRENTE if s["slug"] == ativo else ""}>{icone("list")}'
        f'<span>{_e(SISTEMAS_NA_NAVEGACAO[s["slug"]])}</span></a></li>'
        for s in c["sistemas"] if s["slug"] in SISTEMAS_NA_NAVEGACAO)
    # "Tudo dentro da Compra" (Decisão 291): o menu tem um lugar só para as compras, e a compra nova começa lá
    itens = f'<li><a href="{_e(base)}/compras"{CORRENTE if ativo in ("compras", "pedido") else ""}>{icone("list")}<span>Compras</span></a></li>' + itens
    if central or u.get("cria_acessos") is True:
        itens += (f'<li><a href="{_e(base)}/{USUARIOS}"{CORRENTE if ativo == USUARIOS else ""}>{icone("list")}<span>Usuários</span></a></li>')
        itens += (f'<li><a href="{_e(base)}/acessos"{CORRENTE if ativo == "acessos" else ""}>{icone("list")}<span>Registro de acesso</span></a></li>')
    if u.get("ve_custo") is True:
        itens += (f'<li><a href="{_e(base)}/{CUSTO_IA}"{CORRENTE if ativo == CUSTO_IA else ""}>{icone("list")}<span>Custo de IA</span></a></li>')
        itens += (f'<li><a href="{_e(base)}/dados-do-teste"{CORRENTE if ativo == "dados-do-teste" else ""}>{icone("list")}<span>Dados do teste</span></a></li>')
    itens += f'<li><a href="{_e(base)}/fornecedores"{CORRENTE if ativo == "fornecedores" else ""}>{icone("list")}<span>Fornecedores</span></a></li>'
    itens += f'<li><a href="{_e(base)}/minha-senha"{CORRENTE if ativo == "minha-senha" else ""}>{icone("lock")}<span>Minha senha</span></a></li>'
    trilha = ""
    if migalhas:
        partes = []
        for k, (rotulo, destino) in enumerate(migalhas):
            ultimo = k == len(migalhas) - 1
            sep = icone("chevron", "ic sep") if k else ""
            partes.append(f'<li>{sep}<span aria-current="page">{_e(rotulo)}</span></li>' if ultimo or not destino
                          else f'<li>{sep}<a href="{_e(destino)}" data-ui-voltar>{_e(rotulo)}</a></li>')
        trilha = f'<nav class="trilha" aria-label="Trilha"><ol>{"".join(partes)}</ol></nav>'
    aviso = (f'<div class="faixa-exemplo" role="note">{icone("info")}<span>Dados de exemplo, inventados para mostrar a tela. '
             'Nenhum número aqui é do município.</span></div>' if exemplo else "")
    # quantos segundos a sessão ainda dura, para o pacote de interface avisar um minuto antes do fim e oferecer mais tempo
    sessao = f' data-ui-sessao="{int(c["sessao_segundos"])}" data-renova="{_e(base)}/renovar"' if c.get("sessao_segundos") else ""
    return (cabecalho_da_pagina(titulo, base, da_compra=True) +
            f'<body class="app" data-ui-usuario="{_e(u.get("id"))}" data-entrar="{_e(base)}/entrar" data-ui-falha="{_e(base)}/arquivo-que-nao-veio"{sessao}>\n<a class="skip" href="#conteudo">Ir para o conteúdo</a>\n'
            '<header class="topo">\n'
            f'<button class="br-button circle menu-botao" type="button" aria-controls="menu-lateral" aria-expanded="false">{icone("menu")}'
            '<span class="sr-only">Menu</span></button>\n'
            f'<a class="logo" href="{_e(base)}/"><img src="{estatico(base, "logo-branca-bring.svg")}" alt="Bring Data" width="79" height="26"></a>\n'
            f'<span class="orgao">{_e(c["prefeitura"]["nome"])}</span>\n'
            f'<form class="busca-geral" role="search" method="get" action="{_e(base)}/busca">'
            f'<label for="busca-geral">Buscar<span class="sr-only"> em tudo que você pode ver</span></label>'
            f'<input id="busca-geral" name="q" type="search" placeholder="Ex.: oxigênio" value="{_e(busca)}" maxlength="80" autocomplete="off">'
            f'<button type="submit" class="br-button circle" aria-label="Buscar">{icone("search")}</button></form>\n'
            f'<div class="usuario"><span class="nome">{_e(u["nome"])}</span><span class="etiqueta-perfil">{_e(etiqueta)}</span>\n'
            f'<form method="post" action="{_e(base)}/sair" data-ui-sair><input type="hidden" name="token" value="{_e(c.get("token", ""))}">'
            f'<button class="br-button secondary small sair" type="submit">{icone("logout")}'
            '<span>Sair</span></button></form></div>\n</header>\n'
            '<div class="corpo">\n'
            f'<nav class="lateral" id="menu-lateral" aria-label="Sistemas de compras">\n<p class="grupo">{_e(c["setor"]["nome"].replace("Setor de compras", "Compras e licitações"))}</p>\n'
            f'<ul>{itens}</ul>\n</nav>\n<div class="veu" hidden></div>\n'
            f'<main id="conteudo" tabindex="-1">\n{aviso}{trilha}\n{com_rotulos(corpo)}\n<footer class="rodape-da-tela"><a class="ligacao-da-privacidade" href="{_e(base)}/privacidade">Aviso de privacidade</a></footer>\n</main>\n</div>\n'
            '</body>\n</html>\n')


# ---------------------------------------------------------------------------------------------------------
# Páginas sem casca: login e erro.

def pagina_de_entrada(base: str, aviso: str | None = None, email: str = "", volta: str = "", caiu: bool = False, senha_trocada: bool = False) -> str:
    """`email` é o que a pessoa escreveu e volta depois da senha errada, e `volta` é a página em que ela estava quando a sessão acabou (já conferida pela rota).
    `caiu` separa a sessão que acabou de quem abriu um link, e o interface.js o acerta pelo que a aba sabe."""
    erro = faixa_de_erro(aviso) if aviso else aviso_certo(SENHA_TROCADA, "", "feito") if senha_trocada else ""
    onde = f'<input type="hidden" name="volta" value="{_e(volta)}"><input type="hidden" name="caiu" value="{"1" if caiu else ""}">' if volta else ""
    return (cabecalho_da_pagina("Entrar", base) +
            '<body class="entrada">\n<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>\n'
            '<main id="conteudo" class="cartao-entrada">\n'
            f'<img class="logo-entrada" src="{estatico(base, "logo-azul-escura-bring.svg")}" alt="Bring Data" width="133" height="44">\n'
            f'<h1>Entrar</h1>\n{erro}\n<form method="post" action="{_e(base)}/entrar" data-ui-login data-ui-primeiro-campo>{onde}\n'
            '<div class="br-input"><label for="email">E-mail</label>'
            f'<input id="email" name="email" type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="username" value="{_e(email)}" '
            f'{CONFERE_EMAIL} required></div>\n'
            '<div class="br-input"><label for="senha">Senha</label>'
            '<input id="senha" name="senha" type="password" autocomplete="current-password" required></div>\n'
            '<button class="br-button primary block" type="submit">Entrar</button>\n</form>\n'
            f'<p class="esqueci"><a href="{_e(base)}/esqueci-a-senha">{_e(ESQUECEU_A_SENHA)}</a></p>\n<a class="ligacao-da-privacidade" href="{_e(base)}/privacidade">Aviso de privacidade</a>\n</main>\n</body>\n</html>\n')


ABRINDO = "Estamos abrindo esta página."
FORA_DO_AR = "O sistema está fora do ar. Esta página volta sozinha."      # o tela.js troca a frase depois de 1 minuto
ENVIO_SEM_CONFIRMACAO = "O seu envio não foi confirmado. Quando o sistema voltar, esta página mostra o que ficou gravado."
ENVIO_GUARDADO = "O sistema demorou a responder. O que você escreveu está guardado nesta página, e ela envia sozinha assim que ele responder. Deixe a página aberta."
ENVIO_COM_O_SISTEMA_FORA = "O sistema está fora do ar. O que você escreveu continua guardado nesta página, e ela envia sozinha quando ele voltar. Deixe a página aberta."
ENVIANDO = "Estamos enviando o que você escreveu."
# no formulário que envia sem sair da página (data-ui-envia). O tela.js reconhece a primeira frase por data-sai-sozinho, e manda de novo
SAI_SOZINHO = "O sistema demorou a responder. O que você escreveu continua aqui, e sai sozinho assim que ele responder."
NAO_CONFIRMOU = "O sistema não confirmou o envio. O que você escreveu continua na tela."
FICA_NA_PAGINA = f'data-ui-envia data-sai-sozinho="{SAI_SOZINHO}"'


def bloco_que_volta(destino: str, verifica: str | None = None, envio: dict | None = None, fora: bool = False) -> str:
    """O que a tela mostra quando o banco não responde. O tela.js pergunta sozinho por `verifica` (ou pelo próprio destino) e abre o destino quando
    ele responde. Nada aqui pede para a pessoa tentar de novo (Ramon, 23/12/2026: "Um aviso de tente novamente é inaceitável"). `envio` é a gravação
    que caiu: com os campos, ela fica guardada aqui, e o tela.js a manda de novo. O banco grava o mesmo envio uma vez só (contato/envio_unico.py)."""
    campos = envio["campos"] if envio else None
    guardado = (f'<form id="reenvio" method="post" action="{_e(envio["para"])}" data-enviando="{_e(ENVIANDO)}">'
                + "".join(f'<input type="hidden" name="{_e(k)}" value="{_e(v)}">' for k, v in campos)
                + '<noscript><button class="br-button primary" type="submit">Enviar</button></noscript></form>') if campos else ""
    return (f'<section class="volta" data-volta="{_e(destino)}" data-verifica="{_e(verifica or destino)}" data-fora="{_e(ENVIO_COM_O_SISTEMA_FORA if campos else FORA_DO_AR)}" '
            f'aria-busy="true"{" data-sem-confirmacao" if envio and not campos else ""}><p class="espera" role="status">{icone("refresh")}<span>{_e(FORA_DO_AR if fora else ENVIO_GUARDADO if campos else ABRINDO)}</span></p>'
            f'{f"<p>{_e(ENVIO_SEM_CONFIRMACAO)}</p>" if envio and not campos else ""}{guardado}'
            '<div class="barras-da-volta" aria-hidden="true"><i></i><i></i><i></i></div></section>')


def pagina_que_volta(base: str, destino: str, verifica: str | None = None, envio: dict | None = None, fora: bool = False) -> str:
    """A página inteira do bloco acima. Sem JavaScript, o navegador abre o destino de 10 em 10 segundos, e a página que guarda um envio traz o botão que o manda."""
    guarda = bool(envio and envio["campos"])
    cabeca = cabecalho_da_pagina("Enviando" if guarda else "Abrindo", base)
    if not guarda:
        cabeca = cabeca.replace("</head>", f'<noscript><meta http-equiv="refresh" content="10;url={_e(destino)}"></noscript>\n</head>')
    return (cabeca + f'<body class="entrada">\n<main id="conteudo" class="cartao-entrada">{bloco_que_volta(destino, verifica, envio, fora)}</main>\n'
            '</body>\n</html>\n')


def pagina_de_erro(titulo: str, texto: str, base: str, cascata: dict | None = None, marca: str = "") -> str:
    corpo = (f'<section class="vazio" aria-labelledby="h-erro"{marca}>{icone("alert", "ic grande")}<h1 id="h-erro">{_e(titulo)}</h1>'
             f'<p>{_e(texto)}</p><a class="br-button primary" href="{_e(base)}/">Voltar ao início</a></section>')
    if cascata:
        return pagina_com_casca(titulo, corpo, base=base, cascata=cascata)
    return (cabecalho_da_pagina(titulo, base) + f'<body class="entrada">\n<main id="conteudo" class="cartao-entrada">{corpo}</main>\n'
            '</body>\n</html>\n')


# ---------------------------------------------------------------------------------------------------------
# Início (a cascata).

LINHAS_DO_PEDIDO = 50                    # o teto de linhas da tela (Decisão 267), num lugar só. O banco aceita até processo_da_compra.MAXIMO_DE_ITENS_DO_PEDIDO
LINHAS_QUE_ABREM = 5                     # quantas a página já traz. As outras nascem no botão Mais uma linha
CONSULTAS_JUNTAS_DO_PEDIDO = 2           # quantas linhas a página consulta ao mesmo tempo. Cada consulta usa uma conexão do banco
# as 8 da imitação das telas (Decisão 258) e outras 21 que aparecem nos termos e editais de Contagem. A primeira já vem escolhida. O banco guarda qualquer texto de até
# processo_da_compra.TAMANHO_DA_UNIDADE letras: para mudar a lista, basta mudar aqui
UNIDADES_DO_PEDIDO = ("unidade", "ampola", "bisnaga", "bloco", "caixa", "cápsula", "comprimido", "conjunto", "diária", "envelope", "frasco", "galão", "hora", "kit", "lata", "litro",
                      "mês", "metro", "metro cúbico", "metro quadrado", "pacote", "par", "peça", "quilo", "quilômetro", "rolo", "saco", "serviço", "tubo")
SEM_ITEM = "nenhum"                      # o que o campo i_n leva quando a linha segue sem item do catálogo (Decisão 69)
NAO_ACHAMOS, SEGUE_SOZINHO = "Não achamos este item no Catálogo Federal.", "O pedido segue com o texto que você escreveu."
# A linha segue com o texto da pessoa, sem número do catálogo. O botão fica sempre à vista (Ramon, 01/01/2027, às 14:36), e o nome dele diz o que acontece (Ramon, 02/01/2027:
# "Tinha que ser \"Continuar mesmo assim\"."). O primeiro é da linha que o catálogo não achou, e o segundo, da que tem item e a pessoa não quer. Depois do clique ele vira o terceiro.
CONTINUAR_MESMO_ASSIM, CONTINUAR_SEM_ESTE, VOLTAR_ATRAS = "Continuar mesmo assim", "Continuar sem este item", "Voltar atrás"
TROCAR = "Guardar as mudanças"          # o botão da mesma página, no Editar pedido de um pedido aberto
VER_OUTROS, ESCOLHA_NA_LISTA = "Ver outros itens", "Escolha o item"
SEGUE_COM_O_TEXTO = "Escolha aceita. O pedido segue com o texto que você escreveu, sem item do Catálogo Federal."
PROCURAR_OUTRO = "Procurar outro termo"
COMO_PROCURAR = "Escreva outro termo para procurar na lista oficial do governo. O texto do seu pedido não muda."
ITEM_TROCADO = "Item trocado. O texto do seu pedido não mudou."
MESMO_ITEM = "A procura trouxe este mesmo item. Veja os outros na lista."
TROCA_SEM_ITEM = "Não achamos “{}” na lista oficial do governo. O item de antes continua."
# depois de três tentativas sozinho, o sistema diz ali mesmo o que houve e o que ficou guardado, sem pedir nada à pessoa (27/12/2026)
TROCA_SEM_RESPOSTA = "O catálogo não respondeu em 3 tentativas. O item de antes continua."
PEDIDO_COM_CPF = ("Este pedido tem um CPF. Tire o número antes de continuar.", "Você pode seguir mesmo assim.")      # Decisão 264
LINHA_COM_CPF = "Esta linha tem um CPF."
ESPERA_DA_LINHA = "Procurando o item no catálogo."
LINHA_SEM_RESPOSTA = "O catálogo não respondeu em 3 tentativas. O seu texto está guardado."
ITEM_CONTINUA = "O item que você escolheu continua nesta linha: {item}."      # a consulta não respondeu, e a descrição dele não está na página
# no lugar de Abrir pedido, enquanto falta alguma coisa numa linha. O botão não aceita o clique, e abre no primeiro quando não falta nada (Ramon, 01/01/2027, às 14:36)
NO_BOTAO = {"secretaria": "Escolha a secretaria", "texto": "Falta procurar a linha {n}", "procura": "Procurando o item da linha {n}", "escolha": "Escolha o item da linha {n}", "termo": "Falta procurar o termo da linha {n}"}
ITEM_REPETIDO = "Este item já está na linha {n}. Cada item do Catálogo Federal entra uma vez só no pedido."
TEXTO_REPETIDO = "Este texto já está na linha {n}. Cada item entra uma vez só no pedido."
TEXTO_MUDOU = "Confira o item desta linha, porque o texto mudou depois da sua escolha."      # o modelo não respondeu para o texto novo, e o item dela ficou (28/12/2026)
VARIAS_SECRETARIAS, NENHUMA_SECRETARIA = "Mais de uma secretaria tem esse nome. Escolha uma na lista.", "Nenhuma secretaria tem esse nome."
FALTA_ESCOLHER_A_SECRETARIA = "Escolha na lista a secretaria que pede."
FALTA_A_QUANTIDADE, FALTA_O_TEXTO = "Escreva na linha {n} um número maior que zero.", "Escreva na linha {n} o que você precisa."
FALTA_TUDO = "Escreva o que você precisa e a quantidade em pelo menos uma linha."
LINHA_ELIMINADA = "A linha {n} foi eliminada."      # só para quem ouve a tela


def tem_cpf(texto: str) -> bool:
    """A regra é a que esconde o CPF em todas as saídas do sistema (contato/porta_do_cpf.py)."""
    return texto_sem_cpf(texto) != texto


QUAL_DESTES = "Qual destes é o que você precisa?"


def _opcoes_da_linha(n: int, itens: list[tuple[dict, str]], escolhido: str, pergunta: str, classe: str = "") -> str:
    """Os itens à vista na linha, cada um com um botão de marcar, e o escolhido já marcado."""
    radios = ""
    for o, dito in itens:
        valor = f'{o["tipo"]}:{o["codigo"]}'
        radios += f'<label><input type="radio" name="v_{n}" value="{_e(valor)}"{" checked" if valor == escolhido else ""}> {_e(dito)}</label>'
    return f'<fieldset class="a-vista{classe}" data-a-vista><legend>{_e(pergunta)}</legend>{radios}</fieldset>'


def _acoes_da_linha(n: int | str, nada: str = "", abertas: bool = False, achou: bool = False, aceita: bool = False) -> str:
    """O que a pessoa pode fazer em toda linha com resultado, e também quando nada foi achado: procurar outro termo, ou seguir com o texto dela, sem número do catálogo. Depois que ela
    segue com o texto, a linha diz que a escolha foi aceita, e o mesmo botão volta atrás (refletir e voltarAtras no tela.js)."""
    return (f'<p class="trocou" role="status" data-segue-com-o-texto{"" if aceita else " hidden"}>{icone("check", "ic mini")}<span>{_e(SEGUE_COM_O_TEXTO)}</span></p>'
            f'<div class="acoes-da-linha"><details class="outro-item"{" open" if nada or abertas else ""}><summary class="br-button secondary small">{_e(PROCURAR_OUTRO)}</summary><div>'
            f'<label for="p_{n}">{_e(COMO_PROCURAR)}</label><div class="campo-e-botao"><input id="p_{n}" name="p_{n}" type="text" maxlength="500" value="{_e(nada)}" data-procurado="{_e(nada)}">'
            '<button class="br-button secondary small" type="submit" name="acao" value="encaixar" data-procurar>Procurar</button></div>'
            f'<p role="status" data-recado>{_e(TROCA_SEM_ITEM.format(nada)) if nada else ""}</p></div></details>'
            f'<button class="br-button secondary small" type="button" data-outro-item hidden>{_e(CONTINUAR_SEM_ESTE if achou else CONTINUAR_MESMO_ASSIM)}</button></div>')


def aviso_sem_ia(sem_ia: dict) -> str:
    """O aviso em destaque de quando a IA não respondeu: o motivo, o que fazer e o botão que tenta de novo (Decisão 1409). O relógio é do tela.js, que refaz a frase de em_quanto a cada segundo.
    A linha avisa quem ouve a tela quando muda, e por isso os segundos que passam ficam fora desse aviso."""
    return (f'<div class="br-message warning sem-ia" data-sem-ia="{_e(sem_ia["motivo"])}"><div class="icon">{icone("alert")}</div><div class="content"><span class="message-title">{_e(ia_sem_resposta.TITULO)}</span>'
            f'<span class="message-body"> Motivo: {_e(ia_sem_resposta.porque(sem_ia))}.</span><span class="message-body">O programa escolheu o item que já está selecionado. Confira se é ele e siga, ou tente de novo '
            f'<span data-em-quanto aria-live="off">{ia_sem_resposta.em_quanto(sem_ia["volte_em"])}</span>.</span>'
            f'<button class="br-button secondary small" type="button" data-tenta-de-novo="{sem_ia["volte_em"]}">{_e(ia_sem_resposta.TENTAR)}</button></div></div>')


def item_da_linha(n: int, linha: dict) -> str:
    """O que vai na coluna do item: as opções à vista, quando há dúvida, a lista com os outros itens, as duas saídas (_acoes_da_linha) e, em a_n, o texto que gerou a lista. Com mais de uma
    opção à vista, nenhuma vem escolhida, e i_n fica vazio até a pessoa escolher. O que está à vista não se repete na lista (data-ja-a-vista, que o tela.js lê). Antes da consulta, só o
    item que a pessoa já tinha escolhido, para a consulta o manter. Em c_n vai quem escolheu o item. Enquanto a escolha do modelo não chega, as opções da busca vão guardadas num molde,
    que o tela.js põe à vista se ela não chega (28/12/2026)."""
    e, cpf = linha.get("encaixe"), f'<p class="ajuda" data-tem-cpf>{_e(LINHA_COM_CPF)}</p>' if tem_cpf(linha.get("texto", "")) else ""
    if e is None:
        return f'<input type="hidden" name="i_{n}" value="{_e(linha.get("item", ""))}"><input type="hidden" name="c_{n}" value="{_e(linha.get("marca", ""))}">{cpf}'
    escondido = lambda sim: "" if sim else " hidden"  # noqa: E731
    sem_item, nada = e["escolhido"] == SEM_ITEM, linha.get("nada", "")
    if medida := linha.get("medida"):
        from contato import medida_que_falta  # só aqui: a página que não pergunta medida não paga a importação
    # falta informação no pedido: até três itens diferentes ficam à vista, ou uma pergunta curta com as medidas do catálogo
    a_vista = [(o, o["descricao"]) for o in linha.get("a_vista") or []] or [(o, medida_que_falta.valor(o, medida["rotulo"])) for o in (medida or {}).get("itens", [])]
    escolha = ""
    if a_vista:
        curta = not linha.get("a_vista")
        escolha = _opcoes_da_linha(n, a_vista, e["escolhido"], medida_que_falta.pergunta(medida["rotulo"]) if curta else QUAL_DESTES, " medidas" if curta else "")
    elif len(por_confirmar := linha.get("por_confirmar") or []) > 1:
        escolha = _opcoes_da_linha(n, [(o, o["descricao"]) for o in por_confirmar], e["escolhido"] if linha.get("mostra") else "", QUAL_DESTES)
        if linha.get("mostra"):
            a_vista = [(o, "") for o in por_confirmar]
        else:
            escolha = f"<template data-por-confirmar>{escolha}</template>"
    if e["opcoes"]:
        ja_a_vista, opcoes = {(o["tipo"], o["codigo"]) for o, _ in a_vista}, ""
        for o in e["opcoes"]:
            valor, rotulo = f'{o["tipo"]}:{o["codigo"]}', "Material" if o["tipo"] == "material" else "Serviço"
            opcoes += (f'<option value="{_e(valor)}"{" selected" if valor == e["escolhido"] else ""}{" data-ja-a-vista" if (o["tipo"], o["codigo"]) in ja_a_vista else ""}>'
                       f'{rotulo} {o["codigo"]} - {_e(o["descricao"])}</option>')
        # a primeira e a última opção só aparecem sem JavaScript: com ele, a pessoa usa as opções à vista e o botão do outro item
        item = (f'<label class="sr-only" for="i_{n}">Item do catálogo da linha {n}</label><select id="i_{n}" name="i_{n}" data-em-lista data-vazio="{_e(VER_OUTROS)}">'
                f'<option value=""{"" if e["escolhido"] else " selected"}>{_e(ESCOLHA_NA_LISTA)}</option>{opcoes}'
                f'<option value="{SEM_ITEM}"{" selected" if sem_item else ""} data-ja-a-vista>{_e(CONTINUAR_SEM_ESTE)}</option></select>')
    else:
        item = f'<p class="ajuda">{_e(NAO_ACHAMOS)} <span data-segue-sozinho>{_e(SEGUE_SOZINHO)}</span></p><input type="hidden" name="i_{n}" value="{SEM_ITEM}">'
    trocou = "antes" in linha and e["escolhido"]
    confirmacao = (f'<p class="trocou" role="status" data-trocou{escondido(trocou)}>{icone("check", "ic mini")}'
                   f'<span>{_e(MESMO_ITEM if trocou and linha["antes"] == e["escolhido"] else ITEM_TROCADO)}</span></p>' if e["opcoes"] else "")
    sem_ia = linha.get("sem_ia")
    return (f'{aviso_sem_ia(sem_ia) if sem_ia else ""}{escolha}{item}{confirmacao}{cpf}{_acoes_da_linha(n, nada, achou=bool(e["opcoes"]), aceita=bool(e["opcoes"]) and sem_item)}<input type="hidden" name="f_{n}" value="{_e(sem_ia["motivo"] if sem_ia else linha.get("motivo_sem_ia", ""))}">'
            f'<input type="hidden" name="a_{n}" value="{_e(linha.get("aplicada", ""))}">'
            f'<input type="hidden" name="c_{n}" value="{_e(linha.get("marca", ""))}">')


def _linha_sem_resposta() -> str:
    """O molde da linha que o catálogo não respondeu: as mesmas duas saídas, com o campo da procura aberto. O tela.js põe o número."""
    return ('<template data-sem-resposta><p class="ajuda"><span class="sr-only">Linha {n}: </span>' + _e(LINHA_SEM_RESPOSTA) + '</p><p class="ajuda" data-item-continua hidden></p>'
            + _acoes_da_linha("{n}", abertas=True) + '<input type="hidden" name="i_{n}" value=""><input type="hidden" name="a_{n}" value=""><input type="hidden" name="c_{n}" value=""></template>')


def _linha_do_pedido(n: int | str, linha: dict, editando: bool = False) -> str:
    """Uma linha da tabela do pedido. No molde da linha nova, n é {n}, e o tela.js põe o número."""
    unidade = linha.get("unidade") or UNIDADES_DO_PEDIDO[0]
    unidades = "".join(f'<option value="{_e(u)}"{" selected" if u == unidade else ""}>{_e(u)}</option>' for u in (*([unidade] if editando and unidade not in UNIDADES_DO_PEDIDO else []), *UNIDADES_DO_PEDIDO))          # a gravada que não está na lista continua marcada: sem ela, o navegador mandava a primeira
    return (f'<tr data-linha="{n}"><td><label class="sr-only" for="t_{n}">O que você precisa, linha {n}</label>'
            f'<textarea id="t_{n}" name="t_{n}" rows="1" maxlength="500" placeholder="Ex.: papel sulfite A4">{_e(linha.get("texto", ""))}</textarea>'
            f'<input type="hidden" name="b_{n}" value="{_e(linha.get("busca", ""))}">'
            # a linha que já estava no pedido. De texto, escondido: o pacote de interface não guarda no rascunho o campo do tipo hidden
            + (f'<input type="text" hidden name="d_{n}" value="{_e(linha.get("item_id") or "")}">' if editando else "") + '</td>'
            f'<td><label class="sr-only" for="n_{n}">Quantidade, linha {n}</label>'
            f'<input id="n_{n}" name="n_{n}" type="text" inputmode="decimal" size="8" value="{_e(linha.get("quantidade_digitada", ""))}"></td>'
            f'<td><label class="sr-only" for="u_{n}">Unidade, linha {n}</label><select id="u_{n}" name="u_{n}">{unidades}</select></td>'
            f'<td data-item aria-live="polite">{item_da_linha(n, linha) if linha else ""}</td>'
            # quem mostra o botão é o tela.js, só na linha em que há algo escrito
            f'<td data-th=""><button type="button" class="br-button secondary small" data-eliminar hidden>Eliminar<span class="sr-only"> a linha {n}</span></button></td></tr>')


def pagina_pedido(*, base: str, cascata: dict, token: str, linhas: list, valores: dict, erro: str = "", aviso: str = "", troca: dict | None = None) -> str:
    """O pedido em texto livre, numa tabela só. Com `troca` (contato/tela_da_troca.py), as linhas são as de um pedido já aberto, e o botão guarda o que mudou nele. O tela.js consulta cada linha sozinha quando a pessoa sai do campo, e o item aparece na linha dela. Para trocar, a pessoa escolhe outro
    na lista ou procura outro nome, e o texto do pedido não muda. Sem JavaScript, os botões Encontrar no catálogo, Procurar e Mais uma linha enviam a página."""
    central = cascata["usuario"]["papel"] == "central" and not troca
    # data-ui-erro na faixa: o formulário voltou do servidor sem ser gravado, e o rascunho não passa por cima do item que ele acabou de achar
    aviso = faixa_de_erro(erro) if erro else (f'<div class="br-message info" role="status" data-ui-erro><div class="icon">{icone("info")}</div><div class="content">'
                                              f'<span class="message-title">{_e(aviso)}</span></div></div>' if aviso else "")
    # role="status", e não "alert": o pacote de interface lê o alerta como recusa do servidor, e o rascunho voltaria pela metade
    cpf = (f'<div class="br-message warning" role="status" data-aviso-do-cpf{"" if any(tem_cpf(l["texto"]) for l in linhas) else " hidden"}><div class="icon">{icone("alert")}</div>'
           f'<div class="content"><span class="message-title">{_e(PEDIDO_COM_CPF[0])}</span><span>{_e(PEDIDO_COM_CPF[1])}</span></div></div>')
    por_n = {l["n"]: l for l in linhas}
    quantas = max(1 if troca else LINHAS_QUE_ABREM, valores.get("linhas", 0), *por_n)
    corpos = "".join(_linha_do_pedido(n, por_n.get(n, {}), bool(troca)) for n in range(1, quantas + 1))
    # no teto de linhas o molde vem do mesmo jeito, e o botão vem escondido: quem elimina uma linha pode pôr outra
    molde = f'<template data-molde>{_linha_do_pedido("{n}", {}, bool(troca))}</template>'
    mais = (f'<button class="br-button secondary small" type="submit" name="acao" value="mais" formnovalidate data-mais-uma{"" if quantas < LINHAS_DO_PEDIDO else " hidden"}>'
            'Mais uma linha</button>')
    cabeca = ('<th scope="col">O que você precisa (escreva do seu jeito)</th><th scope="col">Quantidade</th>'
              '<th scope="col">Unidade</th><th scope="col">Item do Catálogo Federal</th><th scope="col"><span class="sr-only">Eliminar</span></th>')
    legenda = ("Escreva o que você precisa, a quantidade e a unidade. O sistema procura o item no Catálogo Federal, a lista oficial do governo, e mostra o que achou na mesma linha, para "
               "você conferir.")
    secretaria = ""
    if central:
        secretaria = _campo_select("pd-secretaria", "secretaria", "Secretaria que pede", [("", "Escolha a secretaria")]
                                   + [(s["slug"], s["nome"]) for s in cascata["secretarias"]], valores.get("secretaria", ""),
                                   atributos=f' required data-em-lista data-digita="Digite o nome ou escolha na lista" data-varias="{_e(VARIAS_SECRETARIAS)}" '
                                             f'data-nenhuma="{_e(NENHUMA_SECRETARIA)}" data-falta="{_e(FALTA_ESCOLHER_A_SECRETARIA)}"')
    no_botao = " ".join(f'data-botao-{k}="{_e(v)}"' for k, v in NO_BOTAO.items())
    # o número da página (pagina) é o do pacote de interface: o mesmo pedido enviado de novo, depois de uma queda, leva o mesmo número, e o banco devolve o processo já gravado
    # sem JavaScript, o Enter aciona o primeiro botão do formulário: ele procura os itens, e nunca abre o pedido
    form = (f'<form class="filtros" method="post" action="{_e(base)}/pedido" aria-label="Pedido" autocomplete="off" data-ui-primeiro-campo{"" if troca else " data-ui-abre-vazio"} data-ui-rascunho="{_e(troca["rascunho"]) if troca else "pedido"}" data-ui-numero="pagina" data-pedido="{CONSULTAS_JUNTAS_DO_PEDIDO}" data-teto="{LINHAS_DO_PEDIDO}" data-corte-da-ia="{ia_sem_resposta.CORTE_DA_TELA_S}" '
            f'data-espera="{_e(ESPERA_DA_LINHA)}" data-item-continua="{_e(ITEM_CONTINUA)}" data-sugere="Para este texto, o sistema sugere" data-sugere-trocar="Trocar por este item" data-ficar="Ficar com o item da linha" data-texto-mudou="{_e(TEXTO_MUDOU)}" data-troca-sem-resposta="{_e(TROCA_SEM_RESPOSTA)}" '
            f'data-item-repetido="{_e(ITEM_REPETIDO)}" data-texto-repetido="{_e(TEXTO_REPETIDO)}" {no_botao} data-trocado="{_e(ITEM_TROCADO)}" data-mesmo-assim="{_e(CONTINUAR_MESMO_ASSIM)}" data-sem-este="{_e(CONTINUAR_SEM_ESTE)}" data-voltar-atras="{_e(VOLTAR_ATRAS)}" data-falta-n="{_e(FALTA_A_QUANTIDADE)}" data-falta-t="{_e(FALTA_O_TEXTO)}" data-falta-tudo="{_e(FALTA_TUDO)}" data-eliminada="{_e(LINHA_ELIMINADA)}">'
            '<button type="submit" name="acao" value="encaixar" hidden formnovalidate>Encontrar no catálogo</button>'
            f'<input type="hidden" name="token" value="{_e(token)}"><noscript><input type="hidden" name="pagina" value="{secrets.token_hex(8)}"></noscript><input type="hidden" name="linhas" value="{quantas}">'
            + "".join(f'<template data-molde-sem-ia="{m}">{aviso_sem_ia({**ia_sem_resposta.falha(None), "motivo": m})}</template>' for m in ("erro", "sem_resposta")) +
            f'{troca["campos"] if troca else ""}{secretaria}<p class="explica">{_e(troca["legenda"] if troca else legenda)}</p>'
            '<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Linhas do pedido">'
            f'<table><thead><tr>{cabeca}</tr></thead><tbody>{corpos}{molde}</tbody></table></div></div>{_linha_sem_resposta()}'
            f'<div class="mais-linhas">{mais}<span>Cabem até {LINHAS_DO_PEDIDO} itens num pedido.</span></div>'
            f'<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="abrir">{TROCAR if troca else "Abrir pedido"}</button>{troca["voltar"] if troca else ""}'
            '<noscript><button class="br-button secondary" type="submit" name="acao" value="encaixar" formnovalidate>Encontrar no catálogo</button></noscript></div></form>')
    if troca:
        return troca["pagina"](f'{aviso}{troca["aviso"]}{cpf}\n<section class="area-tabela" aria-label="Pedido">{form}</section>', cascata)
    # as 9 etapas, como nas páginas da compra aberta. O pedido é a primeira, e nenhuma tem para onde ir antes de ele abrir
    corpo = (f'{faixa_das_etapas(0, 1, {})}<div class="fita parada"><span class="em-que"><b>Etapa 1 de {len(etapas_da_compra.ETAPAS)}:</b> {_e(etapas_da_compra.ETAPAS[0][1])}</span></div>'
             '<div class="titulo-pagina"><h1>Novo pedido</h1></div>\n'
             '<p class="sub">O pedido aberto aparece em Compras.</p>\n'
             f'{aviso}{cpf}\n<section class="area-tabela" aria-label="Pedido">{form}</section>')
    return pagina_com_casca("Novo pedido", corpo, base=base, cascata=cascata, ativo="pedido",
                            migalhas=[("Compras", f"{base}/compras"), ("Novo pedido", None)])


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


def _campo_data(id_: str, nome: str, rotulo: str, dia: str, escrito: str | None = None, erro: str = "") -> str:
    """O dia escrito como se escreve aqui, 31/12/2026. O campo de data do navegador segue a língua do computador, e num em inglês mostrava o mês antes do dia. `dia` vem em ISO.
    `escrito` é o que a pessoa digitou, quando o envio foi recusado, e `erro` é a frase que fica junto do campo."""
    valor = escrito if escrito is not None else data_br(dt_.date.fromisoformat(dia)) if dia else ""
    do_erro = f' data-ui-erro="{_e(erro)}"' if erro else ""
    return (f'<div class="br-input"><label for="{id_}">{_e(rotulo)}</label><input id="{id_}" name="{nome}" type="text" inputmode="numeric" maxlength="10" placeholder="dd/mm/aaaa" '
            f'value="{_e(valor)}" data-dia data-erro="{_e(ESCREVA_O_DIA)}"{do_erro}></div>')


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
            f'>{_e(rotulo)}{seta}</a></th>')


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


POR_PAGINA, ESCOLHAS_POR_PAGINA = 25, (25, 50, 100)      # as mesmas do interface.js


def escolha_do_filtro(id_: str, nome: str, rotulo: str, opcoes: list[tuple[str, str]], atual: str, quantos: dict[str, int] | None = None) -> str:
    """Uma escolha do filtro de uma lista, com o número de itens de cada opção (`quantos`) escrito ao lado dela pelo interface.js. A opção que daria uma lista vazia não se escolhe."""
    def opcao(valor: str, texto: str) -> str:
        conta = "" if quantos is None or not valor else f' data-quantos="{quantos.get(valor, 0)}"' + (" disabled" if not quantos.get(valor) and valor != atual else "")
        return f'<option value="{_e(valor)}"{" selected" if valor == atual else ""}{conta}>{_e(texto)}</option>'
    return (f'<div class="br-input campo-select"><label for="{id_}">{_e(rotulo)}</label><select id="{id_}" name="{nome}" data-ui-nativo>'
            f'{"".join(opcao(v, t) for v, t in opcoes)}</select></div>')


def barra_de_filtros(endereco: str, rotulo: str, busca: str, escrito: str, escolhas: str, botao: str = "Filtrar", nome: str = "busca") -> str:
    """Os filtros de uma lista que o servidor corta em páginas: a busca (campo `nome`) e as escolhas. O que está ligado sai embaixo, em etiquetas com X e com o Limpar filtros
    (interface.js), e fica no endereço: por isso ele continua lá quando a pessoa abre um item e volta."""
    return (f'<form class="filtros da-lista" method="get" action="{_e(endereco)}" role="search" aria-label="{_e(rotulo)}" data-ui-filtros>'
            f'<div class="br-input campo-texto"><label for="f-{nome}">{_e(busca)}</label><input id="f-{nome}" name="{nome}" type="search" maxlength="80" value="{_e(escrito)}" autocomplete="off"></div>'
            f'{escolhas}<div class="acoes"><button class="br-button primary" type="submit">{_e(botao)}</button></div></form>')


def rodape_da_lista(total: int, pagina: int, por: int, alvo: Callable[[int], str], rotulo: str, fixo: bool = False) -> str:
    """O pé de uma lista que o servidor corta: quantos itens esta página mostra, os números das páginas e a escolha de quantos por página, que o interface.js desenha.
    Sem ele, ficam os números de `paginas_numeradas`. A lista que cabe na menor escolha não tem pé, e em `fixo` a quantidade por página não muda."""
    if total <= ESCOLHAS_POR_PAGINA[0]:
        return ""
    return (f'<div class="pe-da-lista" data-ui-paginas data-total="{total}" data-pagina="{pagina}" data-por="{por}" aria-label="{_e(rotulo)}"{" data-por-fixo" if fixo else ""}>'
            f'{paginas_numeradas(total, pagina, por, alvo, rotulo)}</div>')


def paginas_numeradas(total: int, pagina: int, por: int, alvo: Callable[[int], str], rotulo: str = "Paginação") -> str:
    """Quantos itens esta página mostra, de quantos, e os números das páginas: a primeira, a última e as duas de cada lado da atual. `alvo` dá o endereço de cada uma."""
    paginas = max(1, -(-total // por))
    de, ate = (pagina - 1) * por + 1, min(total, pagina * por)

    def botao(n: int, nome: str, ic: str, desligado: bool) -> str:
        if desligado:
            return f'<li><button type="button" class="br-button circle desligado" disabled aria-label="{nome}">{icone(ic)}</button></li>'
        return f'<li><a class="br-button circle" href="{_e(alvo(n))}" aria-label="{nome}">{icone(ic)}</a></li>'
    janela = sorted({1, paginas, *range(max(1, pagina - 2), min(paginas, pagina + 2) + 1)})
    numeros, anterior = [], 0
    for n in janela:
        if n - anterior > 1:
            numeros.append('<li class="reticencias" aria-hidden="true">…</li>')
        atual = n == pagina
        numeros.append(f'<li><a class="page{" active" if atual else ""}" href="{_e(alvo(n))}" aria-label="Página {n}"'
                       f'{CORRENTE if atual else ""}>{numero_br(n)}</a></li>')
        anterior = n
    return (f'<div class="rodape-tabela"><p class="contagem" aria-live="polite">{numero_br(de)} a {numero_br(ate)} de {numero_br(total)}</p>'
            f'<nav class="br-pagination" aria-label="{_e(rotulo)}"><ul>{botao(pagina - 1, "Página anterior", "back", pagina <= 1)}'
            f'{"".join(numeros)}{botao(pagina + 1, "Próxima página", "chevron", pagina >= paginas)}</ul></nav></div>')


def paginacao(total: int, pagina: int, p: dict, base: str) -> str:
    return paginas_numeradas(total, pagina, ex.POR_PAGINA, lambda n: f"{base}/plano-anual{consulta(p, pagina=n if n > 1 else '')}")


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
                    f' data-ui-baixa data-aviso="Planilha gerada com {numero_br(len(filtrados))} linhas.">{icone("download")}Exportar para planilha</a>')
    corpo = ('<div class="titulo-pagina"><h1>Plano anual de contratações</h1>'
             f'<span class="ano-selo">{p["ano"]}</span></div>\n'
             + (cartoes_de_resumo(r, central) if not erro else "") + "\n"
             + filtros +
             f'\n<section class="area-tabela" id="area" aria-labelledby="h-tab"><div class="barra-tabela"><h2 id="h-tab">Itens do plano</h2>{exportar}</div>\n'
             f'<div class="conteudo-tabela">{area}</div></section>')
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


def dolares(valor: Decimal, casas: int = 2) -> str:
    inteiro, _, resto = f"{valor:,.{casas}f}".partition(".")
    return f"US$ {inteiro.replace(',', '.')},{resto}" if casas else f"US$ {inteiro.replace(',', '.')}"


def reais_com_casas(valor: Decimal, casas: int = 2) -> str:
    inteiro, _, resto = f"{valor:,.{casas}f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{resto}"


def pagina_custo_ia(*, base: str, cascata: dict, p: dict, opcoes: dict, linhas: list, pagina_itens: list, total: dict,
                    por_tipo: list, cotacoes: dict, sem_registro: bool, por_dia: list | None = None, credito: dict | None = None) -> str:
    """Relatório de custo de IA (só o perfil central): por passo, documento, tipo (leitura ou redação) e modelo.
    `linhas` já vêm somadas por passo, documento, tipo e modelo, e o total é a soma delas."""
    def op(valores: list[str], rotulo=lambda v: v) -> list[tuple[str, str]]:
        return [("", "Todos")] + [(v, rotulo(v)) for v in valores]
    filtros = ('<form class="filtros" method="get" action="' + _e(base) + '/custo-ia" aria-label="Filtros">'
               + _campo_data("c-de", "de", "De", p["de"]) + _campo_data("c-ate", "ate", "Até", p["ate"])
               + _campo_select("c-passo", "passo", "Passo", op(opcoes["passos"], rotulo_do_passo), p["passo"])
               + _campo_select("c-tipo", "tipo", "Tipo", op(opcoes["tipos"], rotulo_do_tipo), p["tipo"])
               + _campo_select("c-modelo", "modelo", "Modelo", op(opcoes["modelos"], rotulo_do_modelo), p["modelo"])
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
                        f'<td>{_e(rotulo_do_modelo(l["modelo"]))}</td><td class="num">{numero_br(l["chamadas"])}</td><td class="num">{numero_br(l["sem_pagar"])}</td>'
                        f'<td class="num">{dolares(l["usd"], 4)}</td><td class="num">{reais_com_casas(l["brl"], 4)}</td></tr>' for l in pagina_itens)
        area = ('<div class="br-table tabela-plano tabela-do-custo"><div class="responsive" tabindex="0" role="region" aria-label="Tabela de custo de IA">'
                '<table><caption>Custo de IA por passo, documento, tipo e modelo</caption><thead><tr><th scope="col">Passo</th>'
                '<th scope="col">Documento</th><th scope="col">Tipo</th><th scope="col">Modelo</th><th scope="col" class="num">Chamadas</th><th scope="col" class="num">Sem pagar</th>'
                '<th scope="col" class="num">Custo (US$)</th>'
                f'<th scope="col" class="num">Custo (R$)</th></tr></thead><tbody>{corpo}</tbody>'
                f'<tfoot><tr><th scope="row" colspan="4">Total do período</th><td class="num">{numero_br(total["chamadas"])}</td><td class="num">{numero_br(total["sem_pagar"])}</td>'
                f'<td class="num">{dolares(total["usd"], 4)}</td><td class="num">{reais_com_casas(total["brl"], 4)}</td></tr></tfoot></table></div></div>')
        area += paginacao_simples(len(linhas), p["pagina"], p, base, CUSTO_IA)
        exportar = (f'<a class="br-button secondary small exportar" href="{_e(base)}/{CUSTO_IA}/exportar{_e(consulta_custo(p))}" '
                    f'data-ui-baixa data-aviso="Planilha gerada com {numero_br(len(linhas))} linhas.">{icone("download")}Exportar para planilha</a>')
    if credito is None:
        do_credito = '<div class="resumo"><p class="rotulo">Sobra do crédito</p><p class="grande">Sem leitura agora</p><p class="ajuda">O gasto de cada dia continua na tabela abaixo.</p></div>'
    else:
        do_credito = (f'<div class="resumo"><p class="rotulo">Sobra do crédito</p><p class="grande valor">{dolares(max(0.0, credito["falta_usd"]))}</p>'
                      f'<p class="ajuda">Gastos {dolares(credito["gasto_usd"])} de {dolares(credito["credito_usd"])}, com a leitura dos contratos do mercado, que usa a mesma chave.</p></div>')
    cartoes = do_credito + (f'<div class="resumo"><p class="rotulo">Total em R$</p><p class="grande valor">{reais_com_casas(total["brl"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Total em US$</p><p class="grande valor">{dolares(total["usd"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Chamadas</p><p class="grande">{numero_br(total["chamadas"])}</p>'
               f'<p class="ajuda">{numero_br(total["falharam"])} {"falhou" if total["falharam"] == 1 else "falharam"}.</p></div>'
               f'<div class="resumo"><p class="rotulo">Respondidas sem pagar</p><p class="grande">{numero_br(total["sem_pagar"])}</p>'
               '<p class="ajuda">perguntas repetidas, com a resposta que já estava guardada.</p></div>'
               + "".join(f'<div class="resumo"><p class="rotulo">{_e(rotulo_do_tipo(t["tipo"]))}</p><p class="grande valor">{reais_com_casas(t["brl"])}</p>'
                         f'<p class="ajuda">{numero_br(t["chamadas"])} chamadas</p></div>' for t in por_tipo))
    corpo = ('<div class="titulo-pagina"><h1>Custo de IA</h1></div>\n'
             f'<section class="resumos" aria-label="Total do período">{cartoes}</section>\n'
             f'<p class="sub">{_e(nota_do_dolar(cotacoes))} A chamada que falhou entra com o que gastou até ali, que pode ser zero.</p>\n'
             f'{filtros}\n{_gasto_por_dia(por_dia or [])}<section class="area-tabela" aria-labelledby="h-c"><div class="barra-tabela"><h2 id="h-c">Chamadas</h2>{exportar}</div>{area}</section>')
    return pagina_com_casca("Custo de IA", corpo, base=base, cascata=cascata, ativo=CUSTO_IA,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Custo de IA", None)])


DIAS_NA_TABELA = 31


def _gasto_por_dia(dias: list[dict]) -> str:
    """O gasto de cada dia, com uma coluna por tipo de uso. Mais de 31 dias: ficam os últimos, e a frase embaixo diz que os filtros De e Até mostram os outros."""
    if not dias:
        return ""
    tipos = [t for t in TIPO_ROTULO if any(t in d["tipos"] for d in dias)]
    corpo = "".join(f'<tr><th scope="row">{data_br(dt_.date.fromisoformat(d["dia"]))}</th>' + "".join(f'<td class="num">{dolares(d["tipos"].get(t, 0), 4)}</td>' for t in tipos)
                    + f'<td class="num">{dolares(d["usd"], 4)}</td><td class="num">{reais_com_casas(d["brl"], 2)}</td></tr>' for d in dias[:DIAS_NA_TABELA])
    resto = f'<p class="ajuda">São os últimos {DIAS_NA_TABELA} dias com uso. Os outros aparecem com os filtros De e Até.</p>' if len(dias) > DIAS_NA_TABELA else ""
    return ('<section class="area-tabela" aria-labelledby="h-d"><div class="barra-tabela"><h2 id="h-d">Gasto por dia</h2></div>'
            '<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Tabela do gasto por dia"><table><caption>Custo de IA por dia e por tipo</caption>'
            '<thead><tr><th scope="col">Dia</th>' + "".join(f'<th scope="col" class="num">{_e(rotulo_do_tipo(t))} (US$)</th>' for t in tipos)
            + f'<th scope="col" class="num">Total (US$)</th><th scope="col" class="num">Total (R$)</th></tr></thead><tbody>{corpo}</tbody></table></div></div>{resto}</section>\n')


PASSO_ROTULO = {"compras_parecidas": "Compras parecidas", "compras_de_outros_orgaos": "Compras parecidas de outros órgãos", "novo_pedido": "Novo pedido",
                "pesquisa_de_precos": "Pesquisa de preços", "leitura_da_noite": "Leitura das 00:30", "obrigacoes_da_lei": "Obrigações da lei", "escolha_do_item": "Escolha do item", "conferencia_da_chave": "Conferência da chave"}
TIPO_ROTULO = {"leitura": "Leitura", "redacao": "Redação", "conferencia": "Conferência"}


def rotulo_do_tipo(tipo: str) -> str:
    return TIPO_ROTULO.get(tipo, tipo)


def rotulo_do_modelo(modelo: str) -> str:
    """A linha das perguntas respondidas sem pagar não tem modelo, e diz de onde a resposta veio."""
    return "Já guardada" if modelo == "resposta_guardada" else modelo


def rotulo_do_passo(passo: str) -> str:
    """O nome do passo como gente lê: o redator grava o tipo do documento, que tem nome próprio (Estudo técnico), e ler_plano vira "Ler plano"."""
    if passo in etapas_da_compra.NOMES_DOS_DOCUMENTOS:
        return etapas_da_compra.NOMES_DOS_DOCUMENTOS[passo][0]
    if passo in PASSO_ROTULO:
        return PASSO_ROTULO[passo]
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
    ant = (f'<li><a class="br-button circle" href="{alvo(pagina - 1)}" aria-label="Página anterior">{icone("back")}</a></li>'
           if pagina > 1 else f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Página anterior">{icone("back")}</button></li>')
    prox = (f'<li><a class="br-button circle" href="{alvo(pagina + 1)}" aria-label="Próxima página">{icone("chevron")}</a></li>'
            if pagina < paginas else f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Próxima página">{icone("chevron")}</button></li>')
    return (f'<div class="rodape-tabela"><p class="contagem" aria-live="polite">{numero_br(de)} a {numero_br(ate)} de {numero_br(total)}</p>'
            f'<nav class="br-pagination" aria-label="Paginação"><ul>{ant}<li><span class="page active" aria-current="page">{pagina}</span></li>{prox}</ul></nav></div>')
