"""O lado do banco da fila da leitura de imagem dos documentos das compras (19/12/2026, migração 0023).

Entrada: a conexão do banco do piloto (a função carga-mapa-compras-banco abre) e, conforme a operação, o arquivo que entra na fila ou o
resultado da leitura de imagem (contato/leitura_de_imagem.py, que roda no Fargate e chama esta função pela carga-mapa-compras-banco).
O que acontece:
1- enfileirar: o arquivo que a função dos leitores não lê entra na fila com o motivo (escaneado, grande_demais, formato_nao_lido,
   fonte_quebrada, ilegivel ou vazio). Quem chama é o próprio banco (documentos_da_compra.gravar e gravar_texto), nunca o leitor.
   Repetir não duplica: o arquivo que já tem linha fica como está.
2- pendentes: o que a leitura de imagem tem a fazer, do mais antigo para o mais novo. Entra o que está esperando e o que falhou há
   mais de um dia, até a terceira tentativa. Junto vai o tipo, o título e o tamanho que o leitor anotou.
3- concluir: grava o que a leitura de imagem achou (lido, ilegivel, sem_leitor ou falhou), com o método, a legibilidade, as páginas,
   as páginas que passaram pelo OCR e os segundos. A tentativa conta mais uma.
4- contar: só lê. A fila por situação e por motivo, e as páginas e os segundos já gastos, que são a medida do custo.
Saída: dicionários simples, que a função do banco devolve como JSON.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from contato import db

MOTIVOS = ("escaneado", "grande_demais", "formato_nao_lido", "fonte_quebrada", "ilegivel", "vazio")
SITUACOES_FINAIS = ("lido", "ilegivel", "sem_leitor", "falhou")
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 200
MAXIMO_DE_TENTATIVAS = 3
ESPERA_DEPOIS_DA_FALHA_DIAS = 1
MAXIMO_DO_RESULTADO = 300


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def enfileirar(con: db.Conexao, chave_compra: str, sequencial_documento: int, motivo: str) -> bool:
    """Põe o arquivo na fila, dentro da transação de quem chama. Devolve True quando a linha nasceu agora."""
    if motivo not in MOTIVOS:
        raise EntradaInvalida(f"motivo fora de {list(MOTIVOS)}")
    linha = con.execute(
        "INSERT INTO leitura_de_imagem_do_documento (chave_compra, sequencial_documento, motivo, situacao, entrou_em) "
        "VALUES (%s, %s, %s, 'esperando', %s) ON CONFLICT (chave_compra, sequencial_documento) DO NOTHING RETURNING chave_compra",
        (chave_compra, sequencial_documento, motivo, db.agora_iso())).fetchone()
    return linha is not None


def _corte(dias: int) -> str:
    return (dt.datetime.now(db.FUSO) - dt.timedelta(days=dias)).isoformat(timespec="seconds")


_A_FAZER = ("(f.situacao = 'esperando' OR (f.situacao = 'falhou' AND f.tentativas < %s AND f.tentada_em <= %s))")


def pendentes(con: db.Conexao, limite: int = LIMITE_PADRAO) -> dict:
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    corte = _corte(ESPERA_DEPOIS_DA_FALHA_DIAS)
    linhas = con.execute(
        "SELECT f.chave_compra, f.sequencial_documento, f.motivo, f.situacao, f.tentativas, d.tipo_id, d.tipo_nome, d.titulo, "
        "d.tamanho_bytes FROM leitura_de_imagem_do_documento f JOIN documento_da_compra d ON d.chave_compra = f.chave_compra "
        "AND d.sequencial_documento = f.sequencial_documento WHERE " + _A_FAZER + " ORDER BY f.entrou_em, f.chave_compra, "
        "f.sequencial_documento LIMIT %s", (MAXIMO_DE_TENTATIVAS, corte, limite)).fetchall()
    total = con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento f WHERE " + _A_FAZER,
                        (MAXIMO_DE_TENTATIVAS, corte)).fetchone()["n"]
    return {"total_pendentes": int(total), "documentos": [
        {"chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]), "motivo": l["motivo"],
         "tentativas": int(l["tentativas"]), "tipo_id": l["tipo_id"], "tipo_nome": l["tipo_nome"], "titulo": l["titulo"],
         "tamanho_bytes": l["tamanho_bytes"]} for l in linhas]}


def _numero_ou_nulo(valor: Any, nome: str, inteiro: bool) -> Any:
    if valor is None:
        return None
    tipos = (int,) if inteiro else (int, float)
    if isinstance(valor, bool) or not isinstance(valor, tipos) or valor < 0:
        raise EntradaInvalida(f"{nome} tem de ser um numero a partir de 0")
    return valor


def concluir(con: db.Conexao, *, chave_compra: str, sequencial_documento: int, situacao: str, resultado: str | None = None,
             metodo: str | None = None, legibilidade: float | None = None, paginas: int | None = None,
             paginas_com_ocr: int | None = None, segundos: float | None = None) -> dict:
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(sequencial_documento, bool) or not isinstance(sequencial_documento, int):
        raise EntradaInvalida("sequencial_documento tem de ser um inteiro")
    if situacao not in SITUACOES_FINAIS:
        raise EntradaInvalida(f"situacao tem de ser uma de {list(SITUACOES_FINAIS)}")
    for nome, valor in (("resultado", resultado), ("metodo", metodo)):
        if valor is not None and not isinstance(valor, str):
            raise EntradaInvalida(f"{nome} tem de ser um texto")
    with db.escrever(con):
        linha = con.execute(
            "UPDATE leitura_de_imagem_do_documento SET situacao = %s, resultado = %s, metodo = COALESCE(%s, metodo), "
            "legibilidade = COALESCE(%s, legibilidade), paginas = COALESCE(%s, paginas), paginas_com_ocr = COALESCE(%s, paginas_com_ocr), "
            "segundos = COALESCE(%s, segundos), tentativas = tentativas + 1, tentada_em = %s "
            "WHERE chave_compra = %s AND sequencial_documento = %s RETURNING tentativas",
            (situacao, None if resultado is None else resultado[:MAXIMO_DO_RESULTADO], None if metodo is None else metodo[:60],
             _numero_ou_nulo(legibilidade, "legibilidade", False), _numero_ou_nulo(paginas, "paginas", True),
             _numero_ou_nulo(paginas_com_ocr, "paginas_com_ocr", True), _numero_ou_nulo(segundos, "segundos", False),
             db.agora_iso(), chave_compra, sequencial_documento)).fetchone()
        if linha is None:
            raise EntradaInvalida("o arquivo nao esta na fila da leitura de imagem")
    return {"chave_compra": chave_compra, "sequencial_documento": sequencial_documento, "situacao": situacao,
            "tentativas": int(linha["tentativas"])}


def contar(con: db.Conexao) -> dict:
    por = con.execute("SELECT situacao, motivo, count(*) AS n, COALESCE(sum(paginas), 0) AS paginas, "
                      "COALESCE(sum(paginas_com_ocr), 0) AS com_ocr, COALESCE(sum(segundos), 0) AS segundos "
                      "FROM leitura_de_imagem_do_documento GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
    situacoes: dict[str, int] = {}
    motivos: dict[str, int] = {}
    for l in por:
        situacoes[l["situacao"]] = situacoes.get(l["situacao"], 0) + int(l["n"])
        motivos[l["motivo"]] = motivos.get(l["motivo"], 0) + int(l["n"])
    return {"documentos": sum(situacoes.values()), "por_situacao": situacoes, "por_motivo": motivos,
            "paginas_lidas": sum(int(l["paginas"]) for l in por), "paginas_com_ocr": sum(int(l["com_ocr"]) for l in por),
            "segundos": round(sum(float(l["segundos"]) for l in por), 1)}
