"""A tela do piloto de compras: login e senha, e a navegação em cascata prefeitura, setor de compras e sistema (passo 5).

Entrada: um pedido HTTP no formato do endereço de função da AWS (rawPath, método, cookies, corpo), vindo do site das
prefeituras, que repassa o caminho /prefeituras/compras/ a esta função.
Processamento: a tela não abre o banco. Ela pede tudo à função do banco do piloto, pelas operações acesso.entrar,
acesso.cascata e acesso.processos (contato/lambdas/banco.py), e por isso o que cada pessoa vê é o que a regra de acesso por
secretaria (contato/acesso_do_piloto.py) devolve. A sessão é um cookie assinado (HMAC-SHA256) com o número do usuário e a
validade, só HTTPS, sem acesso por JavaScript. O segredo da assinatura vem da variável CONTATO_TELA_SEGREDO e nunca tem
valor padrão: sem ele a tela responde 503.
Saída: páginas HTML com a aparência da Bring Data (contato/tela_visual.py, folhas e script em contato/tela_estatica/, servidos
pela própria tela em /static/). O plano anual vem do banco, pelas operações painel.plano e painel.detalhe (contato/painel_do_plano.py),
que já devolvem só as linhas que o usuário pode ver. Quem monta a tela de ensaio, sem banco, passa uma fonte de exemplo com
`itens(secretarias)` (contato/tela_exemplo.py), e só então a faixa "Dados de exemplo" aparece.

Rotas, a partir do caminho base (padrão /prefeituras/compras):
  GET  /entrar            formulário de login
  POST /entrar            confere e-mail e senha, abre a sessão e leva à página inicial
  POST /sair              apaga o cookie da sessão
  GET  /                  a cascata do usuário: prefeitura, setor de compras e os quatro sistemas
  GET  /plano-anual       o painel do plano anual por secretaria (resumo, total por secretaria, filtros, tabela), com ?ano, secretaria, situacao,
                          vmin, vmax, q, ordem, dir, pagina
  GET  /plano-anual/<chave>  o detalhe de uma linha do plano, com as compras e contratos ligados (404 igual para o que não existe e para o que é de outra secretaria)
  GET  /plano-anual/exportar  a tabela com o mesmo filtro e a mesma ordem da tela, em planilha (CSV, ou XLSX com ?formato=xlsx), com o total por secretaria
  GET  /busca?q=          a busca geral (plano anual, compras e contratos), só no que o usuário pode ver (busca.buscar da função do banco)
  GET  /custo-ia          o relatório de custo de IA do setor central (chamadas_de_ia.relatorio), com /custo-ia/exportar em planilha
  GET  /static/<arquivo>  folhas, script, fonte e logos (sem login)
O handler da função só atende pedido que traz o cabeçalho x-repasse-bring com o segredo do repasse (CONTATO_TELA_REPASSE), que o site
das prefeituras acrescenta ao repassar o caminho. Sem o cabeçalho, ou com a variável vazia, responde 403.
Tudo o mais responde 404, e página que exige login sem sessão leva a /entrar. Sistema que ainda não está pronto não aparece no menu.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote

from contato import chamadas_de_ia, nuvem
from contato import painel_do_plano as pp
from contato import planilha_xlsx as xlsx
from contato import tela_visual as visual

VARIAVEL_SEGREDO = "CONTATO_TELA_SEGREDO"
VARIAVEL_BASE = "CONTATO_TELA_BASE"
VARIAVEL_FUNCAO = "CONTATO_TELA_FUNCAO_BANCO"
VARIAVEL_REPASSE = "CONTATO_TELA_REPASSE"
CABECALHO_DO_REPASSE = "x-repasse-bring"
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
    "content-security-policy": ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; "
                                "form-action 'self'; frame-ancestors 'none'"),
}
PASTA_ESTATICA = Path(__file__).parent / "tela_estatica"
ESTATICOS = {"govbr.css": "text/css; charset=utf-8", "tema-bring.css": "text/css; charset=utf-8", "tela.css": "text/css; charset=utf-8",
             "tela.js": "text/javascript; charset=utf-8", "sora-400-latin.woff2": "font/woff2", "sora-400-latin-ext.woff2": "font/woff2",
             "logo-branca-bring.svg": "image/svg+xml", "logo-azul-escura-bring.svg": "image/svg+xml"}
LIMITE_DA_BUSCA = 25
CAMBIO_REAIS_POR_DOLAR = Decimal("5.40")  # o mesmo dólar das contas do repositório (O_QUE_EXISTE.md, custo de uma dúvida)
PADRAO_PASSO = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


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

    def plano(self, usuario_id: int) -> dict:
        """As linhas do plano anual que esse usuário pode ver, com situação, atraso e ligações (painel.plano)."""
        return self._chamar("painel.plano", {"usuario_id": usuario_id})

    def detalhe(self, usuario_id: int, chave: str) -> dict | None:
        """Uma linha do plano com a prova de cada ligação (painel.detalhe), ou None quando não existe ou não é dessa pessoa."""
        return self._chamar("painel.detalhe", {"usuario_id": usuario_id, "chave": chave})

    def busca(self, usuario_id: int, q: str) -> dict:
        """O que bate com o texto, já limitado pelo banco ao que esse usuário pode ver."""
        return self._chamar("busca.buscar", {"usuario_id": usuario_id, "q": q})

    def custo(self, filtros: dict) -> dict:
        """O relatório de custo de IA (chamadas_de_ia.relatorio) com os filtros que têm valor."""
        return self._chamar("chamadas_de_ia.relatorio", {k: v for k, v in filtros.items() if v})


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
    from contato.lambdas import compras_banco  # as operações acesso.* moram na função do banco do piloto

    return Fonte(lambda op, argumentos: compras_banco.executar(con, op, argumentos))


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


def _consulta(evento: dict) -> dict[str, str]:
    bruto = evento.get("rawQueryString")
    if bruto is None:
        bruto = "&".join(f"{k}={v}" for k, v in (evento.get("queryStringParameters") or {}).items())
    return {k: v[0] for k, v in parse_qs(str(bruto)[:600], keep_blank_values=False).items() if v}


def _valor(texto: str) -> Decimal | None:
    """Valor em reais digitado como 1.234,56 ou 1234.56. Vazio ou inválido vira None (o filtro some, a tela não quebra)."""
    t = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not t:
        return None
    t = t.replace(".", "").replace(",", ".") if "," in t else t
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return v if v.is_finite() and 0 <= v < Decimal(10) ** 13 else None


def _inteiro(texto: str, padrao: int, minimo: int = 1, maximo: int = 10_000) -> int:
    return int(texto) if texto and texto.isdigit() and minimo <= int(texto) <= maximo else padrao


def parametros_do_painel(consulta: dict[str, str], cascata: dict, avisa_atraso: bool = False) -> dict:
    """Os filtros da URL, já limpos. A secretaria de quem é de secretaria vem sempre do acesso, nunca da URL."""
    secretarias = {s["slug"] for s in cascata["secretarias"]} | {pp.SEM_SECRETARIA}
    central = cascata["usuario"]["papel"] == "central"
    secretaria = consulta.get("secretaria", "") if central and consulta.get("secretaria", "") in secretarias else ""
    situacao = consulta.get("situacao", "") if consulta.get("situacao", "") in pp.situacoes_da(avisa_atraso) else ""
    ordem = consulta.get("ordem", "") if consulta.get("ordem", "") in pp.COLUNAS_DE_ORDEM else ""
    if not central and ordem == "secretaria":
        ordem = ""
    return {"ano": _inteiro(consulta.get("ano", ""), pp.ANO_INICIAL, 1900, 2200), "secretaria": secretaria, "situacao": situacao,
            "vmin": consulta.get("vmin", "")[:20], "vmax": consulta.get("vmax", "")[:20], "q": consulta.get("q", "").strip()[:80],
            "ordem": ordem, "dir": "desc" if consulta.get("dir") == "desc" else ("asc" if ordem else ""),
            "pagina": _inteiro(consulta.get("pagina", ""), 1)}


def _filtrar_do_painel(itens: list, p: dict) -> list:
    achados = pp.filtrar(itens, ano=p["ano"], secretaria=p["secretaria"], situacao=p["situacao"], vmin=_valor(p["vmin"]),
                              vmax=_valor(p["vmax"]), texto=p["q"])
    return pp.ordenar(achados, p["ordem"] or "data", p["dir"] == "desc")


def _csv_seguro(texto: Any) -> str:
    """Célula de planilha sem fórmula: texto que começa com = + - @ ganha uma aspa antes, para o Excel não executar."""
    t = str(texto)
    return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t


COLUNAS_DA_PLANILHA = ["Objeto", "Secretaria", "Valor (R$)", "Situação", "Atrasada", "Data desejada", "Compra", "Contrato", "Link da compra"]
COLUNA_DO_ATRASO = COLUNAS_DA_PLANILHA.index("Atrasada")


def _colunas_dos_totais(avisa_atraso: bool) -> list[str]:
    return ["Secretaria", "Itens", "Valor (R$)"] + [pp.SITUACOES[k][0] for k in pp.situacoes_da(avisa_atraso)]


def _sem_atraso(colunas: list, avisa_atraso: bool) -> list:
    """Tira a coluna "Atrasada" (cabeçalho, formato, largura ou valor) quando o aviso de atraso da prefeitura está desligado."""
    return colunas if avisa_atraso else colunas[:COLUNA_DO_ATRASO] + colunas[COLUNA_DO_ATRASO + 1:]


def _linhas_do_painel(itens: list, central: bool, avisa_atraso: bool = False) -> list[list]:
    """As linhas da planilha: as mesmas da tela, na mesma ordem e com as mesmas colunas (a secretaria só para o setor central), mais o link da compra."""
    saida = []
    for i in itens:
        linha = [_csv_seguro(i.objeto), _csv_seguro(i.secretaria), i.valor, i.situacao_rotulo, "Sim" if i.atrasada else "Não", i.data_prevista,
                 _csv_seguro(" | ".join(pp.texto_da_ligacao(c) for c in i.compras)),
                 _csv_seguro(" | ".join(pp.texto_da_ligacao(c) for c in i.contratos)),
                 _csv_seguro(next((c["link"] for c in i.compras if c.get("link")), ""))]
        linha = _sem_atraso(linha, avisa_atraso)
        saida.append(linha if central else linha[:1] + linha[2:])
    return saida


def _totais_do_painel(itens: list, avisa_atraso: bool = False) -> list[list]:
    """O total por secretaria das linhas dadas (as que passaram pelo filtro e pela regra de acesso) e, no fim, o total geral."""
    grupos = pp.por_secretaria(itens)
    chaves = pp.situacoes_da(avisa_atraso)
    saida = [[_csv_seguro(g["nome"]), g["itens"], g["valor"]] + [g["por_situacao"][k] for k in chaves] for g in grupos]
    geral = pp.resumo(itens)
    saida.append(["Total geral", geral["itens"], geral["valor"]] + [geral["por_situacao"][k] for k in chaves])
    return saida


def _br(n: Any) -> str:
    return f"{Decimal(n):.2f}".replace(".", ",") if isinstance(n, Decimal) else str(n)


def exportar(itens: list, central: bool, avisa_atraso: bool = False) -> str:
    """A planilha do painel em CSV: as linhas, uma linha em branco e o total por secretaria."""
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    colunas = _sem_atraso(COLUNAS_DA_PLANILHA, avisa_atraso)
    cabecalho = colunas if central else colunas[:1] + colunas[2:]
    escritor.writerow(cabecalho)
    for linha in _linhas_do_painel(itens, central, avisa_atraso):
        escritor.writerow([visual.data_br(c) if isinstance(c, date) else _br(c) for c in linha])
    escritor.writerow([])
    escritor.writerow(["Total por secretaria"])
    escritor.writerow(_colunas_dos_totais(avisa_atraso))
    for linha in _totais_do_painel(itens, avisa_atraso):
        escritor.writerow([_br(c) for c in linha])
    return "\ufeff" + saida.getvalue()


def exportar_xlsx(itens: list, central: bool, avisa_atraso: bool = False) -> bytes:
    """A mesma planilha em XLSX: a aba "Itens" com data e valor em formato de data e de número, e a aba "Totais" com o total por secretaria."""
    formatos = [None, None, xlsx.MOEDA, None, None, xlsx.DATA, None, None, None]
    larguras = [60, 38, 18, 24, 11, 15, 22, 22, 50]
    formatos, larguras, cabecalho = (_sem_atraso(x, avisa_atraso) for x in (formatos, larguras, COLUNAS_DA_PLANILHA))
    if not central:
        formatos, larguras, cabecalho = formatos[:1] + formatos[2:], larguras[:1] + larguras[2:], cabecalho[:1] + cabecalho[2:]
    chaves = pp.situacoes_da(avisa_atraso)
    itens_aba = {"nome": "Itens", "cabecalho": cabecalho, "linhas": _linhas_do_painel(itens, central, avisa_atraso), "formatos": formatos, "larguras": larguras}
    totais_aba = {"nome": "Totais", "cabecalho": _colunas_dos_totais(avisa_atraso), "linhas": _totais_do_painel(itens, avisa_atraso),
                  "larguras": [44, 10, 20, 14, 22, 24, 12][:3 + len(chaves)], "formatos": [None, xlsx.INTEIRO, xlsx.MOEDA] + [xlsx.INTEIRO] * len(chaves)}
    return xlsx.escrever([itens_aba, totais_aba])


def _data(texto: str):
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def parametros_do_custo(consulta: dict[str, str]) -> dict:
    """Os filtros da URL do relatório de custo, já limpos. O que não é um dia, um passo, um tipo ou um modelo possível some."""
    de, ate = _data(consulta.get("de", "")), _data(consulta.get("ate", ""))
    passo, modelo = consulta.get("passo", ""), consulta.get("modelo", "")
    return {"de": de.isoformat() if de else "", "ate": ate.isoformat() if ate else "",
            "passo": passo if PADRAO_PASSO.match(passo) else "",
            "tipo": consulta.get("tipo", "") if consulta.get("tipo", "") in chamadas_de_ia.TIPOS else "",
            "modelo": modelo if 0 < len(modelo) <= 100 and modelo.isprintable() else "",
            "pagina": _inteiro(consulta.get("pagina", ""), 1)}


def _quatro_casas(valor: Any) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def linhas_do_custo(relatorio: dict) -> tuple[list[dict], dict, list[dict]]:
    """As linhas do relatório com o custo em US$ e em R$ (quatro casas, porque uma chamada barata custa frações de centavo), o
    total e o custo por tipo. O total é a SOMA das linhas já arredondadas, e por isso o que está no rodapé fecha com a tabela."""
    linhas = [{"passo": l["passo"], "documento": l["documento"], "tipo": l["tipo"], "modelo": l["modelo"], "chamadas": int(l["chamadas"]),
               "falharam": int(l["falharam"]), "usd": _quatro_casas(l["custo_usd"]),
               "brl": _quatro_casas(Decimal(str(l["custo_usd"])) * CAMBIO_REAIS_POR_DOLAR)} for l in relatorio["por_linha"]]
    total = {"chamadas": sum(l["chamadas"] for l in linhas), "falharam": sum(l["falharam"] for l in linhas),
             "usd": sum((l["usd"] for l in linhas), Decimal(0)), "brl": sum((l["brl"] for l in linhas), Decimal(0))}
    por_tipo = []
    for t in sorted({l["tipo"] for l in linhas}, key=lambda t: chamadas_de_ia.TIPOS.index(t)):
        do_tipo = [l for l in linhas if l["tipo"] == t]
        por_tipo.append({"tipo": t, "chamadas": sum(l["chamadas"] for l in do_tipo),
                         "usd": sum((l["usd"] for l in do_tipo), Decimal(0)), "brl": sum((l["brl"] for l in do_tipo), Decimal(0))})
    return linhas, total, por_tipo


def exportar_custo(linhas: list[dict], total: dict) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Passo", "Documento", "Tipo", "Modelo", "Chamadas", "Custo (US$)", "Custo (R$)"])
    for l in linhas:
        escritor.writerow([_csv_seguro(l["passo"]), _csv_seguro(l["documento"]), visual.rotulo_do_tipo(l["tipo"]), _csv_seguro(l["modelo"]),
                           l["chamadas"], f"{l['usd']:.4f}".replace(".", ","), f"{l['brl']:.4f}".replace(".", ",")])
    escritor.writerow(["Total", "", "", "", total["chamadas"], f"{total['usd']:.4f}".replace(".", ","), f"{total['brl']:.4f}".replace(".", ",")])
    return "\ufeff" + saida.getvalue()


def _estatico(nome: str) -> dict:
    tipo = ESTATICOS.get(nome)
    arquivo = PASTA_ESTATICA / nome
    if tipo is None or not arquivo.is_file():
        return _resposta(404, "", extra={"content-type": "text/plain; charset=utf-8"})
    dados = arquivo.read_bytes()
    cabecalhos = {"content-type": tipo, "cache-control": "public, max-age=3600"}
    if tipo.startswith(("font/", "image/")):
        return {"statusCode": 200, "headers": {**CABECALHOS, **cabecalhos}, "body": base64.b64encode(dados).decode(), "isBase64Encoded": True}
    return _resposta(200, dados.decode("utf-8"), extra=cabecalhos)


def _volta(consulta: dict[str, str]) -> str:
    """O `?v=` do detalhe: a string de filtros do painel de onde a pessoa veio, refeita só com os nomes conhecidos."""
    bruto = parse_qs(unquote(consulta.get("v", "")).lstrip("?")[:600])
    return visual.consulta({k: v[0] for k, v in bruto.items() if v and k in ("ano", "secretaria", "situacao", "vmin", "vmax", "q", "ordem", "dir", "pagina")})


def tratar(evento: dict, fonte: Fonte, segredo: str, base: str = BASE_PADRAO, agora: float | None = None, plano: Any = None) -> dict:
    exemplo = plano is not None and getattr(plano, "exemplo", False)  # só a fonte de ensaio leva a faixa de dados inventados
    metodo = (evento.get("requestContext", {}).get("http", {}).get("method") or evento.get("httpMethod") or "GET").upper()
    caminho_pedido = str(evento.get("rawPath") or "/")
    caminho_pedido = caminho_pedido.removeprefix(base)
    rota = "/" + caminho_pedido.strip("/")
    sessao = _cookie_do_pedido(evento)
    usuario_id = usuario_da_sessao(segredo, sessao, agora)

    if rota.startswith("/static/"):
        return _estatico(rota[len("/static/"):]) if metodo == "GET" else _resposta(405, "")
    if rota == "/entrar":
        if metodo == "GET":
            return _resposta(200, visual.pagina_de_entrada(base))
        if metodo != "POST":
            return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Use o formulário de entrada.", base))
        campos = _formulario(evento)
        retorno = fonte.entrar(campos.get("email", ""), campos.get("senha", ""))
        if retorno.get("entrou") is True:
            return _redireciona(base, "/", [_cookie(abrir_sessao(segredo, retorno["usuario"]["id"], agora), base, VALIDADE_SEGUNDOS)])
        aviso = ("Acesso bloqueado por 15 minutos." if retorno.get("motivo") == "bloqueada" else "E-mail ou senha incorretos.")
        return _resposta(401 if retorno.get("motivo") != "bloqueada" else 429, visual.pagina_de_entrada(base, aviso))
    if rota == "/esqueci-a-senha" and metodo == "GET":
        return _resposta(200, visual.pagina_esqueci(base))
    if rota == "/sair":
        if metodo != "POST":
            return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Use o botão Sair.", base))
        return _redireciona(base, "/entrar", [_cookie("", base, 0)])
    if metodo != "GET":
        return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Esta página só abre para leitura.", base))
    partes = rota.strip("/").split("/") if rota != "/" else []
    if rota != "/" and not (PADRAO_SLUG.match(partes[0]) and len(partes) <= 2 and (len(partes) == 1 or partes[0] in ("plano-anual", "custo-ia"))
                            and (len(partes) == 1 or re.fullmatch(r"[a-z0-9-]{1,24}", partes[1]))):
        return _resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base))
    if usuario_id is None:
        return _redireciona(base, "/entrar", [_cookie("", base, 0)] if sessao else None)
    cascata = fonte.cascata(usuario_id)
    consulta = _consulta(evento)
    central = cascata["usuario"]["papel"] == "central"

    def nao_achou(texto: str = "O endereço não leva a nenhuma página.") -> dict:
        return _resposta(404, visual.pagina_de_erro("Página não encontrada", texto, base, cascata))

    if rota == "/":
        return _resposta(200, visual.pagina_inicial(cascata, base))
    if rota == "/busca":
        q = " ".join(consulta.get("q", "").split())[:80]
        if len(q) < 2:
            return _resposta(200, visual.pagina_de_busca(base=base, cascata=cascata, q=q, resultado=None, limite=LIMITE_DA_BUSCA, curto=bool(q)))
        return _resposta(200, visual.pagina_de_busca(base=base, cascata=cascata, q=q, resultado=fonte.busca(usuario_id, q), limite=LIMITE_DA_BUSCA))
    if partes[0] == visual.CUSTO_IA:
        if not central or len(partes) > 2 or (len(partes) == 2 and partes[1] != "exportar"):
            return nao_achou()  # quem não é do setor central recebe o mesmo 404 de página que não existe
        p = parametros_do_custo(consulta)
        relatorio = fonte.custo({"desde": p["de"], "ate": p["ate"], "passo": p["passo"], "tipo": p["tipo"], "modelo": p["modelo"]})
        linhas, total, por_tipo = linhas_do_custo(relatorio)
        if len(partes) == 2:
            return _resposta(200, exportar_custo(linhas, total), extra={"content-type": "text/csv; charset=utf-8",
                             "content-disposition": 'attachment; filename="custo-de-ia.csv"'})
        paginas = max(1, -(-len(linhas) // pp.POR_PAGINA))
        p["pagina"] = min(p["pagina"], paginas)
        inicio = (p["pagina"] - 1) * pp.POR_PAGINA
        filtrado = any(p[k] for k in ("de", "ate", "passo", "tipo", "modelo"))
        return _resposta(200, visual.pagina_custo_ia(
            base=base, cascata=cascata, p=p, opcoes=relatorio["opcoes"], linhas=linhas, pagina_itens=linhas[inicio:inicio + pp.POR_PAGINA],
            total=total, por_tipo=por_tipo, cambio=CAMBIO_REAIS_POR_DOLAR, sem_registro=not linhas and not filtrado))
    if partes[0] != "plano-anual" or not any(s["slug"] == "plano-anual" for s in cascata["sistemas"]):
        return nao_achou("O endereço não leva a nenhum sistema.")
    avisa = bool(getattr(plano, "avisa_atraso", False)) if plano is not None else False  # a chave da prefeitura (painel_do_plano.avisa_atraso)

    def todas_as_linhas() -> list:
        nonlocal avisa
        if plano is not None:
            return [replace(i, atrasada=i.atrasada and avisa) for i in plano.itens(cascata["secretarias"])]
        resposta = fonte.plano(usuario_id)
        avisa = resposta.get("avisa_atraso") is True
        return [pp.item_do_dicionario(d, avisa) for d in resposta["itens"]]

    if len(partes) == 2 and partes[1] != "exportar" and plano is None:
        achado = fonte.detalhe(usuario_id, partes[1])
        if achado is None:
            return nao_achou()
        return _resposta(200, visual.detalhe(base=base, cascata=cascata, item=pp.item_do_dicionario(achado, achado.get("avisa_atraso") is True), voltar=_volta(consulta)))
    try:
        todos = todas_as_linhas()
    except Exception as erro:  # noqa: BLE001 - a fonte do plano caiu: a tela mostra o aviso com "Tentar de novo" e nada do erro vaza
        print(f"[tela-do-piloto] plano anual indisponivel: {type(erro).__name__}", file=sys.stderr, flush=True)
        p = parametros_do_painel(consulta, cascata, avisa)
        return _resposta(502, visual.painel(base=base, cascata=cascata, p=p, filtrados=[], pagina_itens=[], total_sem_filtro=0, total=0,
                                            r=pp.resumo([]), ano_sem_dados=False, erro=True, anos=pp.ANOS, exemplo=exemplo, avisa_atraso=avisa))
    if len(partes) == 2 and partes[1] == "exportar":
        p = parametros_do_painel(consulta, cascata, avisa)
        linhas = _filtrar_do_painel(todos, p)
        if consulta.get("formato") == "xlsx":
            return {"statusCode": 200, "isBase64Encoded": True, "body": base64.b64encode(exportar_xlsx(linhas, central, avisa)).decode(),
                    "headers": {**CABECALHOS, "content-type": xlsx.TIPO, "content-disposition": f'attachment; filename="plano-anual-{p["ano"]}.xlsx"'}}
        return _resposta(200, exportar(linhas, central, avisa), extra={"content-type": "text/csv; charset=utf-8",
                         "content-disposition": f'attachment; filename="plano-anual-{p["ano"]}.csv"'})
    if len(partes) == 2:
        item = next((i for i in todos if str(i.id) == partes[1]), None)
        if item is None:
            return nao_achou()
        return _resposta(200, visual.detalhe(base=base, cascata=cascata, item=item, voltar=_volta(consulta), exemplo=exemplo))
    p = parametros_do_painel(consulta, cascata, avisa)
    filtrados = _filtrar_do_painel(todos, p)
    paginas = max(1, -(-len(filtrados) // pp.POR_PAGINA))
    p["pagina"] = min(p["pagina"], paginas)
    inicio = (p["pagina"] - 1) * pp.POR_PAGINA
    ano_sem_dados = not any(i.ano == p["ano"] for i in todos)
    return _resposta(200, visual.painel(base=base, cascata=cascata, p=p, filtrados=filtrados,
                                        pagina_itens=filtrados[inicio:inicio + pp.POR_PAGINA], total_sem_filtro=len(todos),
                                        total=len(filtrados), r=pp.resumo(filtrados), ano_sem_dados=ano_sem_dados,
                                        anos=sorted(set(pp.ANOS) | {i.ano for i in todos}), exemplo=exemplo,
                                        por_secretaria=pp.por_secretaria(filtrados) if central else None, avisa_atraso=avisa))


def repasse_confere(evento: dict, esperado: str) -> bool:
    """O pedido veio do site, que carrega o segredo do repasse no cabeçalho x-repasse-bring. Sem segredo configurado, nada confere."""
    if len(esperado) < 32:
        return False
    cabecalhos = evento.get("headers")
    recebido = next((str(v) for k, v in cabecalhos.items() if str(k).lower() == CABECALHO_DO_REPASSE), "") if isinstance(cabecalhos, dict) else ""
    return hmac.compare_digest(recebido.encode(), esperado.encode())


def handler(evento: object, contexto: object = None) -> dict:
    base = os.environ.get(VARIAVEL_BASE, BASE_PADRAO)
    segredo = os.environ.get(VARIAVEL_SEGREDO, "")
    funcao = os.environ.get(VARIAVEL_FUNCAO, "")
    if len(segredo) < 32 or not funcao:
        print("[tela-do-piloto] configuracao incompleta", file=sys.stderr, flush=True)
        return _resposta(503, visual.pagina_de_erro("Tela indisponível", "Tente de novo em alguns minutos.", base))
    # O endereço da função abre sem login da AWS. Quem não vem pelo site (sem o cabeçalho combinado) leva 403 antes de qualquer outra coisa.
    if not repasse_confere(evento if isinstance(evento, dict) else {}, os.environ.get(VARIAVEL_REPASSE, "")):
        print("[tela-do-piloto] pedido sem o cabecalho do repasse", file=sys.stderr, flush=True)
        return {"statusCode": 403, "headers": {"content-type": "text/plain; charset=utf-8", "cache-control": "no-store"}, "body": "Acesso negado."}
    try:
        return tratar(evento if isinstance(evento, dict) else {}, fonte_pela_lambda(funcao), segredo, base)
    except FonteIndisponivel as erro:
        print(f"[tela-do-piloto] {str(erro)[:200]}", file=sys.stderr, flush=True)
        return _resposta(502, visual.pagina_de_erro("Tela indisponível", "Tente de novo em alguns minutos.", base))
