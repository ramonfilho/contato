"""A tela do piloto de compras: login e senha, e a navegação em cascata prefeitura, setor de compras e sistema (passo 5).

Entrada: um pedido HTTP no formato do endereço de função da AWS (rawPath, método, cookies, corpo), vindo do site das
prefeituras, que repassa o caminho /prefeituras/compras/ a esta função.
Processamento: a tela não abre o banco. Ela pede tudo à função do banco do piloto, pelas operações acesso.entrar,
acesso.cascata e acesso.processos (contato/lambdas/banco.py), e por isso o que cada pessoa vê é o que a regra de acesso por
secretaria (contato/acesso_do_piloto.py) devolve. A sessão é um cookie assinado (HMAC-SHA256) com o número do usuário e a
validade, só HTTPS, sem acesso por JavaScript. O segredo da assinatura vem da variável CONTATO_TELA_SEGREDO e nunca tem
valor padrão: sem ele a tela responde 503.
Saída: páginas HTML só de estrutura (títulos, caminho de navegação, listas, formulário). A aparência (identidade visual,
componentes e leiaute) é a camada seguinte e espera a especificação da interface.

Rotas, a partir do caminho base (padrão /prefeituras/compras):
  GET  /entrar            formulário de login
  POST /entrar            confere e-mail e senha, abre a sessão e leva à página inicial
  POST /sair              apaga o cookie da sessão
  GET  /                  a cascata do usuário: prefeitura, setor de compras e os quatro sistemas
  GET  /<sistema>         a página inicial de um sistema, com os processos que o usuário pode ver
Tudo o mais responde 404, e página que exige login sem sessão leva a /entrar.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import sys
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

from contato import nuvem

VARIAVEL_SEGREDO = "CONTATO_TELA_SEGREDO"
VARIAVEL_BASE = "CONTATO_TELA_BASE"
VARIAVEL_FUNCAO = "CONTATO_TELA_FUNCAO_BANCO"
BASE_PADRAO = "/prefeituras/compras"
COOKIE = "sessao_compras"
VALIDADE_SEGUNDOS = 8 * 3600
TAMANHO_MAXIMO_DO_CORPO = 4096
PADRAO_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,59}$")
CABECALHOS = {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-store",
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "content-security-policy": "default-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'",
}


class FonteIndisponivel(RuntimeError):
    """A função do banco do piloto não respondeu, ou respondeu recusando."""


class Fonte:
    """Quem responde às três operações. `chamar(op, argumentos)` devolve o resultado da operação da função do banco."""

    def __init__(self, chamar: Callable[[str, dict], Any]):
        self._chamar = chamar

    def entrar(self, email: str, chave: str) -> dict:
        return self._chamar("acesso.entrar", {"email": email, "chave": chave})

    def cascata(self, usuario_id: int) -> dict:
        return self._chamar("acesso.cascata", {"usuario_id": usuario_id})

    def processos(self, usuario_id: int, sistema: str) -> dict | None:
        return self._chamar("acesso.processos", {"usuario_id": usuario_id, "sistema": sistema})


def fonte_pela_lambda(funcao: str, api: Any = None) -> Fonte:
    def chamar(op: str, argumentos: dict) -> Any:
        try:
            dados = nuvem.invocar(funcao, {"op": op, **argumentos}, api=api)
        except nuvem.NuvemErro as erro:
            raise FonteIndisponivel(str(erro)) from None
        if not isinstance(dados, dict) or dados.get("ok") is not True:
            motivo = dados.get("erro") if isinstance(dados, dict) else dados
            raise FonteIndisponivel(f"{op} recusado: {str(motivo)[:200]}")
        return dados.get("resultado")
    return Fonte(chamar)


def fonte_direta(con: Any) -> Fonte:
    """A mesma fonte, chamando a operação no banco de uma conexão aberta (para teste e para o ensaio local)."""
    from contato.lambdas import banco

    return Fonte(lambda op, argumentos: banco.executar(con, op, argumentos))


# ---------------------------------------------------------------------------------------------------------
# Sessão: cookie assinado.

def _assinar(segredo: str, corpo: str) -> str:
    return hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).hexdigest()


def abrir_sessao(segredo: str, usuario_id: int, agora: float | None = None) -> str:
    corpo = base64.urlsafe_b64encode(json.dumps({"u": usuario_id, "ate": int((agora or time.time()) + VALIDADE_SEGUNDOS)},
                                               separators=(",", ":")).encode()).decode()
    return f"{corpo}.{_assinar(segredo, corpo)}"

def usuario_da_sessao(segredo: str, valor: str | None, agora: float | None = None) -> int | None:
    """O número do usuário do cookie, ou None quando a assinatura não confere, o cookie venceu ou está malformado."""
    if not valor or valor.count(".") != 1:
        return None
    corpo, assinatura = valor.split(".")
    if not hmac.compare_digest(assinatura, _assinar(segredo, corpo)):
        return None
    try:
        dados = json.loads(base64.urlsafe_b64decode(corpo.encode()))
        usuario, ate = dados["u"], dados["ate"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(usuario, int) or isinstance(usuario, bool) or not isinstance(ate, int) or ate < (agora or time.time()):
        return None
    return usuario


def _cookie(valor: str, base: str, segundos: int) -> str:
    return f"{COOKIE}={valor}; Max-Age={segundos}; Path={base}; HttpOnly; Secure; SameSite=Lax"


# ---------------------------------------------------------------------------------------------------------
# Páginas: só estrutura.

def _e(texto: Any) -> str:
    return html.escape(str(texto if texto is not None else ""), quote=True)


def pagina(titulo: str, corpo: str, base: str, *, sair: bool = False) -> str:
    saida = (f'<form method="post" action="{_e(base)}/sair"><button type="submit">Sair</button></form>' if sair else "")
    return ('<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{_e(titulo)}</title>\n</head>\n<body>\n<header>{saida}</header>\n<main>\n{corpo}\n</main>\n</body>\n</html>\n')


def pagina_de_entrada(base: str, aviso: str | None = None) -> str:
    erro = f'<p role="alert">{_e(aviso)}</p>' if aviso else ""
    return pagina("Entrar", (
        f'<h1>Entrar</h1>\n{erro}\n<form method="post" action="{_e(base)}/entrar">\n'
        '<label for="email">E-mail</label>\n<input id="email" name="email" type="email" autocomplete="username" required>\n'
        '<label for="senha">Senha</label>\n<input id="senha" name="senha" type="password" autocomplete="current-password" required>\n'
        '<button type="submit">Entrar</button>\n</form>'), base)


def caminho(c: dict, base: str, sistema: dict | None = None) -> str:
    itens = [f'<li><a href="{_e(base)}/">{_e(c["prefeitura"]["nome"])}</a></li>', f'<li>{_e(c["setor"]["nome"])}</li>']
    if sistema is not None:
        itens[1] = f'<li><a href="{_e(base)}/">{_e(c["setor"]["nome"])}</a></li>'
        itens.append(f'<li aria-current="page">{_e(sistema["nome"])}</li>')
    return f'<nav aria-label="Caminho"><ol>{"".join(itens)}</ol></nav>'


def pagina_inicial(c: dict, usuario_nome: str, base: str) -> str:
    sistemas = "\n".join(
        f'<li><a href="{_e(base)}/{_e(s["slug"])}">{_e(s["nome"])}</a> ({_e(s["processos"])} processos)'
        f'<p>{_e(s["descricao"])}</p></li>' for s in c["sistemas"])
    secretarias = "\n".join(f'<li>{_e(s["nome"])}</li>' for s in c["secretarias"])
    rotulo = "Secretarias" if len(c["secretarias"]) != 1 else "Secretaria"
    corpo = (f'{caminho(c, base)}\n<h1>{_e(c["setor"]["nome"])}</h1>\n<p>{_e(usuario_nome)}</p>\n'
             f'<h2>Sistemas</h2>\n<ul>\n{sistemas}\n</ul>\n<h2>{rotulo}</h2>\n<ul>\n{secretarias}\n</ul>')
    return pagina(c["setor"]["nome"], corpo, base, sair=True)


def pagina_do_sistema(c: dict, r: dict, base: str) -> str:
    s = r["sistema"]
    if r["processos"]:
        linhas = "\n".join(
            f'<tr><td>{_e(p["referencia"])}</td><td>{_e(p["titulo"])}</td><td>{_e(p["secretaria"])}</td>'
            f'<td>{_e(p["situacao"])}</td></tr>' for p in r["processos"])
        lista = ('<table>\n<thead><tr><th>Referência</th><th>Título</th><th>Secretaria</th><th>Situação</th></tr></thead>\n'
                 f'<tbody>\n{linhas}\n</tbody>\n</table>')
    else:
        lista = "<p>Sem processos neste sistema.</p>"
    corpo = (f'{caminho(c, base, s)}\n<h1>{_e(s["nome"])}</h1>\n<p>{_e(s["descricao"])}</p>\n<h2>Processos</h2>\n{lista}')
    return pagina(s["nome"], corpo, base, sair=True)


def pagina_de_erro(titulo: str, texto: str, base: str) -> str:
    return pagina(titulo, f'<h1>{_e(titulo)}</h1>\n<p>{_e(texto)}</p>\n<p><a href="{_e(base)}/">Voltar ao início</a></p>', base)


# ---------------------------------------------------------------------------------------------------------
# O pedido.

def _resposta(codigo: int, corpo: str, cookies: list[str] | None = None, extra: dict | None = None) -> dict:
    r: dict[str, Any] = {"statusCode": codigo, "headers": {**CABECALHOS, **(extra or {})}, "body": corpo}
    if cookies:
        r["cookies"] = cookies
    return r


def _redireciona(base: str, destino: str, cookies: list[str] | None = None) -> dict:
    return _resposta(303, "", cookies, {"location": f"{base}{destino}"})


def _cookie_do_pedido(evento: dict) -> str | None:
    for item in evento.get("cookies") or []:
        nome, _, valor = str(item).partition("=")
        if nome.strip() == COOKIE:
            return valor.strip()
    return None


def _formulario(evento: dict) -> dict[str, str]:
    corpo = evento.get("body") or ""
    if evento.get("isBase64Encoded"):
        corpo = base64.b64decode(corpo).decode("utf-8", errors="replace")
    if len(corpo) > TAMANHO_MAXIMO_DO_CORPO:
        return {}
    return {k: v[0] for k, v in parse_qs(corpo, keep_blank_values=True).items() if v}


def tratar(evento: dict, fonte: Fonte, segredo: str, base: str = BASE_PADRAO, agora: float | None = None) -> dict:
    metodo = (evento.get("requestContext", {}).get("http", {}).get("method") or evento.get("httpMethod") or "GET").upper()
    caminho_pedido = str(evento.get("rawPath") or "/")
    if caminho_pedido.startswith(base):
        caminho_pedido = caminho_pedido[len(base):]
    rota = "/" + caminho_pedido.strip("/")
    sessao = _cookie_do_pedido(evento)
    usuario_id = usuario_da_sessao(segredo, sessao, agora)

    if rota == "/entrar":
        if metodo == "GET":
            return _resposta(200, pagina_de_entrada(base))
        if metodo != "POST":
            return _resposta(405, pagina_de_erro("Pedido não aceito", "Use o formulário de entrada.", base))
        campos = _formulario(evento)
        retorno = fonte.entrar(campos.get("email", ""), campos.get("senha", ""))
        if retorno.get("entrou") is True:
            return _redireciona(base, "/", [_cookie(abrir_sessao(segredo, retorno["usuario"]["id"], agora), base, VALIDADE_SEGUNDOS)])
        aviso = ("Acesso bloqueado por alguns minutos depois de erros seguidos de senha."
                 if retorno.get("motivo") == "bloqueada" else "E-mail ou senha incorretos.")
        return _resposta(401 if retorno.get("motivo") != "bloqueada" else 429, pagina_de_entrada(base, aviso))
    if rota == "/sair":
        if metodo != "POST":
            return _resposta(405, pagina_de_erro("Pedido não aceito", "Use o botão Sair.", base))
        return _redireciona(base, "/entrar", [_cookie("", base, 0)])
    if metodo != "GET":
        return _resposta(405, pagina_de_erro("Pedido não aceito", "Esta página só abre para leitura.", base))
    if rota != "/" and not PADRAO_SLUG.match(rota[1:]):
        return _resposta(404, pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base))
    if usuario_id is None:
        return _redireciona(base, "/entrar", [_cookie("", base, 0)] if sessao else None)
    cascata = fonte.cascata(usuario_id)
    if rota == "/":
        return _resposta(200, pagina_inicial(cascata, cascata["usuario"]["nome"], base))
    r = fonte.processos(usuario_id, rota[1:])
    if r is None:
        return _resposta(404, pagina_de_erro("Página não encontrada", "O endereço não leva a nenhum sistema.", base))
    return _resposta(200, pagina_do_sistema(cascata, r, base))


def handler(evento: object, contexto: object = None) -> dict:
    base = os.environ.get(VARIAVEL_BASE, BASE_PADRAO)
    segredo = os.environ.get(VARIAVEL_SEGREDO, "")
    funcao = os.environ.get(VARIAVEL_FUNCAO, "")
    if len(segredo) < 32 or not funcao:
        print("[tela-do-piloto] configuracao incompleta", file=sys.stderr, flush=True)
        return _resposta(503, pagina_de_erro("Tela indisponível", "Tente de novo em alguns minutos.", base))
    try:
        return tratar(evento if isinstance(evento, dict) else {}, fonte_pela_lambda(funcao), segredo, base)
    except FonteIndisponivel as erro:
        print(f"[tela-do-piloto] {str(erro)[:200]}", file=sys.stderr, flush=True)
        return _resposta(502, pagina_de_erro("Tela indisponível", "Tente de novo em alguns minutos.", base))
