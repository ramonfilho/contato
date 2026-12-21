"""O texto do documento da compra de outro órgão, guardado para o próximo servidor (Decisão 66, 21/12/2026, migração 0036).

Critério do Ramon, 21/12/2026: "Servidor não pode esperar 90 segundos, muito menos 30 minutos, para conseguir uma resposta do nosso sistema,
em hipótese alguma." e "dependendo do pedido do servidor, 3 segundos é até aceitável. 1 é o máximo ideal".

Para que serve: quando a compra parecida de outro órgão ainda não tem arquivo lido, o navegador do servidor baixa a lista de arquivos e o PDF
direto do portal federal, tira o texto e o entrega à tela, que o guarda aqui. O próximo servidor que buscar a mesma compra já recebe o texto,
sem baixar nada. A rodada da noite grava aqui o texto que ela mesma leu, e esse texto vale mais que o do navegador.
O que consome: a tabela texto_da_compra_de_fora (migração 0036) e o cadastro de usuários (tabela usuario).
Quem usa: a tela (contato/tela_do_piloto.py, POST /compras-parecidas/texto, pela operação texto_de_fora.gravar_do_navegador), a rodada da
noite (texto_de_fora.gravar_da_noite e texto_de_fora.quais_tem) e compra_de_fora.estado, que lê o começo do texto.
Como se prova: tests/test_texto_de_fora.py. O contrato entre a tela e a noite está escrito no PR 234.

Entrada: a chave da compra no portal, o número do arquivo na lista do portal, o tipo e o título que o portal deu ao arquivo, o número de
páginas, o tamanho do PDF e o texto, com as páginas separadas por \\f.
O que acontece:
1- O texto passa pela limpeza: sai todo caractere de controle (menos \\n, \\t e \\f), sai o caractere que não existe em UTF-8 e \\r\\n vira
   \\n. O texto que vem do navegador é dado de fora, e nada dele é executado: ele só é guardado e mostrado como texto.
2- O navegador nunca grava por cima de linha nenhuma, e cada usuário grava no máximo LIMITE_POR_HORA textos por hora.
3- A noite grava por cima da linha do navegador sempre, e por cima da própria linha só quando o texto mudou.
Saída: {"gravou": bool, "motivo": nulo ou o porquê}, e em quais_tem, {"tem": {chave: {"origem", "sequenciais"}}}.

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
    """O texto que o navegador de um servidor baixou. Nunca grava por cima de linha nenhuma, e conta o limite por usuário dentro da mesma
    transação, com a trava consultiva do usuário (duas abas do mesmo servidor não passam do limite juntas)."""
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
        recentes = con.execute("SELECT count(*) AS n FROM texto_da_compra_de_fora WHERE enviado_por = %s AND gravado_em > now() - interval '1 hour'",
                               (usuario_id,)).fetchone()["n"]
        if recentes >= LIMITE_POR_HORA:
            return {"gravou": False, "motivo": "limite_do_usuario"}
        linha = con.execute(_INSERIR + "ON CONFLICT (chave_compra, sequencial_documento) DO NOTHING RETURNING 1 AS gravou",
                            _valores(c, "navegador", "pdfjs", usuario_id)).fetchone()
    return {"gravou": True, "motivo": None} if linha else {"gravou": False, "motivo": "ja_tem_texto"}


def gravar_da_noite(con: Any, *, metodo: Any, **dados: Any) -> dict[str, Any]:
    """O texto que a rodada da noite leu. Grava por cima da linha do navegador sempre, e por cima da própria só quando o texto mudou."""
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
            _INSERIR + "ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET tipo_documento_id = EXCLUDED.tipo_documento_id, "
            "tipo_documento_nome = EXCLUDED.tipo_documento_nome, titulo = EXCLUDED.titulo, texto = EXCLUDED.texto, paginas = EXCLUDED.paginas, "
            "bytes_do_arquivo = EXCLUDED.bytes_do_arquivo, origem = 'noite', metodo = EXCLUDED.metodo, enviado_por = NULL, gravado_em = now() "
            "WHERE texto_da_compra_de_fora.origem = 'navegador' OR texto_da_compra_de_fora.texto IS DISTINCT FROM EXCLUDED.texto "
            "RETURNING 1 AS gravou", _valores(c, "noite", metodo, None)).fetchone()
    return {"gravou": True, "motivo": None} if linha else {"gravou": False, "motivo": "igual"}


def quais_tem(con: Any, *, chaves: Any) -> dict[str, Any]:
    """As chaves que já têm texto. A origem é "noite" quando ao menos um arquivo da chave foi lido pela noite, e "navegador" quando todos
    vieram de navegador (a noite usa isso para pular o que já leu e reler o que só o navegador mandou). Chave sem texto não aparece."""
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_DE_CHAVES or not all(isinstance(k, str) and 1 <= len(k) <= 80 for k in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_DE_CHAVES} textos de até 80 caracteres")
    linhas = con.execute(
        "SELECT chave_compra, bool_or(origem = 'noite') AS da_noite, array_agg(sequencial_documento ORDER BY sequencial_documento) AS sequenciais "
        "FROM texto_da_compra_de_fora WHERE chave_compra = ANY(%s) GROUP BY chave_compra", (chaves,)).fetchall()
    return {"tem": {r["chave_compra"]: {"origem": "noite" if r["da_noite"] else "navegador", "sequenciais": list(r["sequenciais"])}
                    for r in linhas}}
