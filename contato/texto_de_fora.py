"""O texto do documento da compra de outro órgão, guardado no banco do piloto (Decisão 66, 21/12/2026, migração 0037).

Critério do Ramon, 21/12/2026: "Servidor não pode esperar 90 segundos, muito menos 30 minutos, para conseguir uma resposta do nosso sistema,
em hipótese alguma." e "dependendo do pedido do servidor, 3 segundos é até aceitável. 1 é o máximo ideal".

Para que serve: quando a compra parecida de outro órgão ainda não tem arquivo lido, o navegador do servidor baixa a lista de arquivos e o PDF
direto do portal federal, tira o texto e o entrega à tela, que o guarda aqui. A rodada da noite grava aqui o texto que ela mesma leu.
O que consome: a tabela texto_da_compra_de_fora (migração 0037) e o cadastro de usuários (tabela usuario).
Quem usa: a tela (contato/tela_do_piloto.py, POST /compras-parecidas/texto, pela operação texto_de_fora.gravar_do_navegador), a rodada da
noite (texto_de_fora.gravar_da_noite e texto_de_fora.quais_tem) e compra_de_fora.estado, que lê o começo do texto para a tela.
Como se prova: tests/test_texto_de_fora.py. O contrato entre a tela e a noite está escrito no PR 234.

Quem lê o quê (conferência de 21/12/2026: um usuário logado pode mandar texto falso, porque o servidor não confere o PDF):
- O texto da noite (origem noite) vale para todos e passa na frente do texto do navegador.
- O texto do navegador (origem navegador) só volta ao usuário que o mandou (chaves_com_texto e trecho_da_tela, com usuario_id). Os outros
  usuários não o recebem, e o navegador deles baixa o arquivo do portal por conta própria.
- A noite nunca confia no texto do navegador: quais_tem só conta como lida a chave com texto da noite, e a chave que só tem texto de
  navegador aparece em "pedidas", para a noite saber que alguém já pediu aquela compra.
- Todo leitor que não é a tela do próprio servidor (o redator e qualquer outro que vier) lê só por texto_conferido, que devolve só o texto
  da noite. Nenhuma outra função deste módulo devolve o texto do navegador a quem não o mandou.

Entrada: a chave da compra no portal, o número do arquivo na lista do portal, o tipo e o título que o portal deu ao arquivo, o número de
páginas, o tamanho do PDF e o texto, com as páginas separadas por \\f.
O que acontece:
1- O texto passa pela limpeza: sai todo caractere de controle (menos \\n, \\t e \\f), sai o caractere que não existe em UTF-8 e \\r\\n vira
   \\n. O texto que vem do navegador é dado de fora, e nada dele é executado: ele só é guardado e mostrado como texto.
2- O navegador grava uma linha por arquivo e por usuário, nunca por cima de linha nenhuma, nunca o arquivo que a noite já leu, e cada
   usuário grava no máximo LIMITE_POR_HORA textos por hora.
3- A noite grava uma linha por arquivo, que vale para todos, e por cima da própria linha só quando o texto mudou. A linha do navegador do
   mesmo arquivo fica guardada, e a da noite passa na frente dela.
Saída: {"gravou": bool, "motivo": nulo ou o porquê}, e em quais_tem, {"tem": {chave: {"origem": "noite", "sequenciais"}}, "pedidas":
{chave: {"usuarios", "sequenciais", "ultimo_envio"}}}.

A validação e a limpeza não usam banco, e a tela as usa sem levar o psycopg (a importação de contato.db fica dentro das funções que gravam).
"""
from __future__ import annotations

import re
from typing import Any

CHAVE_DA_COMPRA = re.compile(r"\d{14}-[12]-\d{6}/\d{4}")
TEXTO_MINIMO = 200
TEXTO_MAXIMO = 2_000_000          # o limite da coluna. A tela aceita menos do navegador (busca_nos_dois_bancos.TEXTO_MAXIMO_DO_NAVEGADOR)
PAGINAS_MAXIMO = 5000
BYTES_MAXIMO = 104_857_600        # 100 MB, o maior PDF que alguém diria ter baixado
TIPO_NOME_MAXIMO, TITULO_MAXIMO, METODO_MAXIMO = 200, 500, 40
LIMITE_POR_HORA = 60
MAXIMO_DE_CHAVES = 200
TRAVA_DO_USUARIO = 66             # a primeira chave da trava consultiva por usuário (a Decisão 66), a segunda é o número do usuário
CAMPOS = ("chave_compra", "sequencial_documento", "tipo_documento_id", "tipo_documento_nome", "titulo", "paginas", "bytes_do_arquivo", "texto")
# Todo caractere de controle sai, menos \t (9), \n (10) e \f (12, a quebra de página). Fica também fora o meio de par UTF-16 sozinho, que o
# JSON deixa passar e o Postgres recusa.
_CONTROLE = re.compile("[\x00-\x08\x0b\x0d-\x1f\x7f-\x9f\ud800-\udfff]")


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def limpar_texto(texto: str) -> str:
    return _CONTROLE.sub("", texto.replace("\r\n", "\n").replace("\r", "\n"))


def _inteiro(valor: Any, nome: str, minimo: int, maximo: int, nulo: bool = False) -> int | None:
    if valor is None and nulo:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
        raise EntradaInvalida(f"{nome} tem de ser um inteiro de {minimo} a {maximo}" + (" ou nulo" if nulo else ""))
    return valor


def _texto_curto(valor: Any, nome: str, maximo: int) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise EntradaInvalida(f"{nome} tem de ser um texto ou nulo")
    limpo = " ".join(limpar_texto(valor).split())[:maximo]
    return limpo or None


def campos_do_texto(dados: dict[str, Any], texto_maximo: int = TEXTO_MAXIMO) -> dict[str, Any]:
    """Os campos do texto conferidos e limpos. Levanta EntradaInvalida no que não segue o formato. O texto curto demais não levanta: ele volta
    limpo, e quem grava responde texto_curto."""
    chave = dados.get("chave_compra")
    if not isinstance(chave, str) or not CHAVE_DA_COMPRA.fullmatch(chave):
        raise EntradaInvalida("chave_compra tem de ser CNPJ-1-SEQUENCIAL/ANO ou CNPJ-2-SEQUENCIAL/ANO, com 14, 6 e 4 dígitos")
    texto = dados.get("texto")
    if not isinstance(texto, str):
        raise EntradaInvalida("texto tem de ser um texto")
    if len(texto) > texto_maximo:
        raise EntradaInvalida(f"texto tem de ter até {texto_maximo} caracteres")
    return {"chave_compra": chave,
            "sequencial_documento": _inteiro(dados.get("sequencial_documento"), "sequencial_documento", 1, 9999),
            "tipo_documento_id": _inteiro(dados.get("tipo_documento_id"), "tipo_documento_id", 1, 9999, nulo=True),
            "tipo_documento_nome": _texto_curto(dados.get("tipo_documento_nome"), "tipo_documento_nome", TIPO_NOME_MAXIMO),
            "titulo": _texto_curto(dados.get("titulo"), "titulo", TITULO_MAXIMO),
            "paginas": _inteiro(dados.get("paginas"), "paginas", 1, PAGINAS_MAXIMO),
            "bytes_do_arquivo": _inteiro(dados.get("bytes_do_arquivo"), "bytes_do_arquivo", 1, BYTES_MAXIMO, nulo=True),
            "texto": limpar_texto(texto)}


def _curto(texto: str) -> bool:
    return len(texto.strip()) < TEXTO_MINIMO


_INSERIR = ("INSERT INTO texto_da_compra_de_fora (chave_compra, sequencial_documento, tipo_documento_id, tipo_documento_nome, titulo, texto, "
            "paginas, bytes_do_arquivo, origem, metodo, enviado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ")


def _valores(c: dict[str, Any], origem: str, metodo: str | None, enviado_por: int | None) -> tuple:
    return (c["chave_compra"], c["sequencial_documento"], c["tipo_documento_id"], c["tipo_documento_nome"], c["titulo"], c["texto"],
            c["paginas"], c["bytes_do_arquivo"], origem, metodo, enviado_por)


def gravar_do_navegador(con: Any, *, usuario_id: int, **dados: Any) -> dict[str, Any]:
    """O texto que o navegador de um servidor baixou. Fica como linha dele (só ele volta a recebê-la), nunca grava por cima de linha nenhuma,
    não grava o arquivo que a noite já leu, e conta o limite por usuário dentro da mesma transação, com a trava consultiva do usuário (duas
    abas do mesmo servidor não passam do limite juntas)."""
    from contato import acesso_do_piloto, db

    if set(dados) != set(CAMPOS):
        raise EntradaInvalida(f"texto_de_fora.gravar_do_navegador recebe usuario_id e {', '.join(CAMPOS)}")
    if isinstance(usuario_id, bool) or not isinstance(usuario_id, int) or acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise EntradaInvalida("usuario fora do cadastro")
    c = campos_do_texto(dados)
    if _curto(c["texto"]):
        return {"gravou": False, "motivo": "texto_curto"}
    with db.escrever(con):
        con.execute("SELECT pg_advisory_xact_lock(%s, %s)", (TRAVA_DO_USUARIO, usuario_id))
        if con.execute("SELECT 1 FROM texto_da_compra_de_fora WHERE chave_compra = %s AND sequencial_documento = %s AND origem = 'noite'",
                       (c["chave_compra"], c["sequencial_documento"])).fetchone():
            return {"gravou": False, "motivo": "lido_pela_noite"}
        recentes = con.execute("SELECT count(*) AS n FROM texto_da_compra_de_fora WHERE enviado_por = %s AND gravado_em > now() - interval '1 hour'",
                               (usuario_id,)).fetchone()["n"]
        if recentes >= LIMITE_POR_HORA:
            return {"gravou": False, "motivo": "limite_do_usuario"}
        linha = con.execute(_INSERIR + "ON CONFLICT (chave_compra, sequencial_documento, enviado_por) WHERE origem = 'navegador' DO NOTHING "
                            "RETURNING 1 AS gravou", _valores(c, "navegador", "pdfjs", usuario_id)).fetchone()
    return {"gravou": True, "motivo": None} if linha else {"gravou": False, "motivo": "ja_tem_texto"}


def gravar_da_noite(con: Any, *, metodo: Any, **dados: Any) -> dict[str, Any]:
    """O texto que a rodada da noite leu. Vale para todos, passa na frente do texto do navegador e grava por cima da própria linha só
    quando o texto mudou."""
    from contato import db

    if set(dados) != set(CAMPOS):
        raise EntradaInvalida(f"texto_de_fora.gravar_da_noite recebe metodo e {', '.join(CAMPOS)}")
    if not isinstance(metodo, str) or not 1 <= len(metodo) <= METODO_MAXIMO:
        raise EntradaInvalida(f"metodo tem de ser um texto de 1 a {METODO_MAXIMO} caracteres")
    c = campos_do_texto(dados)
    if _curto(c["texto"]):
        raise EntradaInvalida(f"texto tem de ter ao menos {TEXTO_MINIMO} caracteres depois da limpeza")
    with db.escrever(con):
        linha = con.execute(
            _INSERIR + "ON CONFLICT (chave_compra, sequencial_documento) WHERE origem = 'noite' DO UPDATE SET "
            "tipo_documento_id = EXCLUDED.tipo_documento_id, tipo_documento_nome = EXCLUDED.tipo_documento_nome, titulo = EXCLUDED.titulo, "
            "texto = EXCLUDED.texto, paginas = EXCLUDED.paginas, bytes_do_arquivo = EXCLUDED.bytes_do_arquivo, metodo = EXCLUDED.metodo, "
            "gravado_em = now() WHERE texto_da_compra_de_fora.texto IS DISTINCT FROM EXCLUDED.texto "
            "RETURNING 1 AS gravou", _valores(c, "noite", metodo, None)).fetchone()
    return {"gravou": True, "motivo": None} if linha else {"gravou": False, "motivo": "igual"}


def _chaves_validas(chaves: Any) -> list[str]:
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_DE_CHAVES or not all(isinstance(k, str) and 1 <= len(k) <= 80 for k in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_DE_CHAVES} textos de até 80 caracteres")
    return chaves


def quais_tem(con: Any, *, chaves: Any) -> dict[str, Any]:
    """Para a rodada da noite: as chaves que já têm texto lido pela noite ("tem"), e as que só têm texto de navegador ("pedidas", com
    quantos usuários mandaram, os arquivos e a hora do último envio). A chave em "pedidas" conta como ainda sem texto conferido: a noite a
    lê de novo, e pode pô-la na frente porque alguém já a pediu. Chave sem texto nenhum não aparece."""
    chaves = _chaves_validas(chaves)
    linhas = con.execute(
        "SELECT chave_compra, bool_or(origem = 'noite') AS da_noite, "
        "array_agg(DISTINCT sequencial_documento ORDER BY sequencial_documento) FILTER (WHERE origem = 'noite') AS da_noite_seq, "
        "array_agg(DISTINCT sequencial_documento ORDER BY sequencial_documento) FILTER (WHERE origem = 'navegador') AS do_navegador_seq, "
        "count(DISTINCT enviado_por) AS usuarios, max(gravado_em) FILTER (WHERE origem = 'navegador') AS ultimo_envio "
        "FROM texto_da_compra_de_fora WHERE chave_compra = ANY(%s) GROUP BY chave_compra", (chaves,)).fetchall()
    tem = {r["chave_compra"]: {"origem": "noite", "sequenciais": list(r["da_noite_seq"])} for r in linhas if r["da_noite"]}
    pedidas = {r["chave_compra"]: {"usuarios": r["usuarios"], "sequenciais": list(r["do_navegador_seq"]),
                                   "ultimo_envio": r["ultimo_envio"].isoformat()} for r in linhas if not r["da_noite"]}
    return {"tem": tem, "pedidas": pedidas}


# ------------------------------------------------------------------------------------------------------------- a leitura

def _usuario_ou_nada(usuario_id: Any) -> int | None:
    if usuario_id is not None and (isinstance(usuario_id, bool) or not isinstance(usuario_id, int)):
        raise EntradaInvalida("usuario_id tem de ser um inteiro ou nulo")
    return usuario_id


def chaves_com_texto(con: Any, *, chaves: list[str], usuario_id: int | None) -> set[str]:
    """Para a tela: as chaves que têm texto que este usuário pode ver, o da noite ou o que o navegador dele mesmo mandou. Sem usuario_id,
    só o da noite."""
    usuario_id = _usuario_ou_nada(usuario_id)
    if not chaves:
        return set()
    return {r["chave_compra"] for r in con.execute(
        "SELECT DISTINCT chave_compra FROM texto_da_compra_de_fora WHERE chave_compra = ANY(%s) "
        "AND (origem = 'noite' OR (origem = 'navegador' AND enviado_por = %s))", (chaves, usuario_id)).fetchall()}


def trecho_da_tela(con: Any, *, chave_compra: str, usuario_id: int | None, tamanho: int) -> dict[str, Any] | None:
    """Para a tela: o começo do texto da compra que este usuário pode ver. O da noite passa na frente, e depois o primeiro arquivo da lista
    do portal. O texto de navegador só sai para quem o mandou."""
    usuario_id = _usuario_ou_nada(usuario_id)
    linha = con.execute(
        "SELECT chave_compra, tipo_documento_nome, titulo, paginas, origem, left(texto, %s) AS texto FROM texto_da_compra_de_fora "
        "WHERE chave_compra = %s AND (origem = 'noite' OR (origem = 'navegador' AND enviado_por = %s)) "
        "ORDER BY (origem = 'noite') DESC, sequencial_documento LIMIT 1", (tamanho, chave_compra, usuario_id)).fetchone()
    if linha is None:
        return None
    return {"chave_compra": linha["chave_compra"], "tipo": None,
            "titulo": " · ".join(x for x in (linha["tipo_documento_nome"], linha["titulo"]) if x) or None,
            "paginas": None, "paginas_do_arquivo": linha["paginas"], "texto": " ".join((linha["texto"] or "").split()),
            "origem": linha["origem"]}


def texto_conferido(con: Any, *, chave_compra: Any) -> list[dict[str, Any]]:
    """A única leitura para quem usa o texto fora da tela do próprio servidor (o redator e qualquer leitor futuro): devolve só o texto que a
    rodada da noite leu, um item por arquivo, na ordem da lista do portal. O texto que veio de navegador nunca sai por aqui."""
    if not isinstance(chave_compra, str) or not CHAVE_DA_COMPRA.fullmatch(chave_compra):
        raise EntradaInvalida("chave_compra tem de ser CNPJ-1-SEQUENCIAL/ANO ou CNPJ-2-SEQUENCIAL/ANO, com 14, 6 e 4 dígitos")
    return [dict(r) for r in con.execute(
        "SELECT sequencial_documento, tipo_documento_id, tipo_documento_nome, titulo, texto, paginas, metodo, gravado_em "
        "FROM texto_da_compra_de_fora WHERE chave_compra = %s AND origem = 'noite' ORDER BY sequencial_documento", (chave_compra,)).fetchall()]
