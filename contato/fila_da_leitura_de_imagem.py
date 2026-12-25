"""O lado do banco da fila da leitura de imagem dos documentos das compras (19/12/2026, migração 0023).

Entrada: a conexão do banco do piloto (a função carga-mapa-compras-banco abre) e, conforme a operação, o arquivo que entra na fila ou o
resultado da leitura de imagem (contato/leitura_de_imagem.py, que roda no Fargate e chama esta função pela carga-mapa-compras-banco).
O que acontece:
1- enfileirar: o arquivo que a função dos leitores não lê entra na fila com o motivo (escaneado, grande_demais, formato_nao_lido,
   fonte_quebrada, ilegivel ou vazio). Quem chama é o próprio banco (documentos_da_compra.gravar e gravar_texto), nunca o leitor.
   O arquivo misto (páginas de texto e páginas escaneadas) entra como escaneado, e o texto dele já está guardado (23/12/2026).
   Repetir não duplica: o arquivo que já tem linha fica como está.
2- pendentes: o que a leitura de imagem tem a fazer, do mais antigo para o mais novo. Entra o que está esperando e o que falhou há
   mais de um dia, até a terceira tentativa. Junto vai o tipo, o título e o tamanho que o leitor anotou. O arquivo que o portal já recusou
   vem por último, para nunca segurar os outros, e o da lista dos recusados só volta depois de ESPERA_DOS_RECUSADOS_DIAS.
3- concluir: grava o que a leitura de imagem achou (lido, ilegivel, sem_leitor ou falhou), com o método, a legibilidade, as páginas,
   as páginas que passaram pelo OCR e os segundos. A tentativa conta mais uma.
3.1- anotar_recusa (25/12/2026): conta mais uma recusa do portal neste arquivo, no próprio resultado (contato/recusa_do_portal.py). O arquivo continua
   esperando, porque o portal não o entregou, e as três tentativas dele não são gastas. Com duas recusas ele entra na lista dos recusados. A
   segunda leitura dos números também passa por aqui: o arquivo dela já está lido, então o resultado da leitura fica guardado atrás da conta, e
   esquecer_recusa o traz de volta quando o portal entrega o arquivo.
4- contar: só lê. A fila por situação e por motivo, e as páginas e os segundos já gastos, que são a medida do custo. Desde 25/12/2026 traz
   também recusados_pelo_portal, a lista dos arquivos que o portal recusou duas vezes ou mais, com o motivo e a situação de cada um.
5- saidas (19/12/2026): só lê. Cada arquivo que a leitura de imagem já pediu, inclusive o recusado, com o motivo de entrada, a situação, o resultado (o
   motivo da saída), as páginas lidas, as que passaram pelo OCR, se ele já saiu da fila, e o md5, os caracteres e o método do texto que
   ficou no banco. É a prova que a conferência independente lê sem o CloudWatch. desde (data e hora ISO) filtra pela última tentativa.
Saída: dicionários simples, que a função do banco devolve como JSON.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from contato import db, recusa_do_portal
from contato.porta_do_cpf import para_o_log

MOTIVOS = ("escaneado", "grande_demais", "formato_nao_lido", "fonte_quebrada", "ilegivel", "vazio")
SITUACOES_FINAIS = ("lido", "ilegivel", "sem_leitor", "falhou")
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 200
MAXIMO_DE_TENTATIVAS = 3
ESPERA_DEPOIS_DA_FALHA_DIAS = 1
ESPERA_DOS_RECUSADOS_DIAS = 7     # a mesma da lista de arquivos que o portal recusou (documentos_da_compra.ESPERA_PADRAO_DA_LISTA_DIAS)
MAXIMO_DO_RESULTADO = 300
LIMITE_DAS_SAIDAS_PADRAO = 100
LIMITE_DAS_SAIDAS_MAXIMO = 500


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


RECUSADO = recusa_do_portal.recusado("f.resultado")
_NA_LISTA_DOS_RECUSADOS = f"({RECUSADO} AND NOT {recusa_do_portal.recusado_uma_vez('f.resultado')})"
NA_ESPERA_DA_RECUSA = f"({_NA_LISTA_DOS_RECUSADOS} AND f.tentada_em > %s)"
_A_FAZER = (f"((f.situacao = 'esperando' AND NOT {NA_ESPERA_DA_RECUSA}) "
            "OR (f.situacao = 'falhou' AND f.tentativas < %s AND f.tentada_em <= %s))")
_ANTES_DA_RECUSA = " | antes: "   # separa a conta da recusa do resultado da leitura, no arquivo que já estava lido


def corte_dos_recusados() -> str:
    """O instante antes do qual um arquivo da lista dos recusados pode ser pedido de novo."""
    return _corte(ESPERA_DOS_RECUSADOS_DIAS)


def pendentes(con: db.Conexao, limite: int = LIMITE_PADRAO) -> dict:
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    valores = (corte_dos_recusados(), MAXIMO_DE_TENTATIVAS, _corte(ESPERA_DEPOIS_DA_FALHA_DIAS))
    linhas = con.execute(
        "SELECT f.chave_compra, f.sequencial_documento, f.motivo, f.situacao, f.tentativas, d.tipo_id, d.tipo_nome, d.titulo, "
        "d.tamanho_bytes FROM leitura_de_imagem_do_documento f JOIN documento_da_compra d ON d.chave_compra = f.chave_compra "
        "AND d.sequencial_documento = f.sequencial_documento WHERE " + _A_FAZER + f" ORDER BY {RECUSADO}, f.entrou_em, f.chave_compra, "
        "f.sequencial_documento LIMIT %s", (*valores, limite)).fetchall()
    total = con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento f WHERE " + _A_FAZER, valores).fetchone()["n"]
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


def _conferir_o_arquivo(chave_compra: Any, sequencial_documento: Any) -> None:
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(sequencial_documento, bool) or not isinstance(sequencial_documento, int):
        raise EntradaInvalida("sequencial_documento tem de ser um inteiro")


def concluir(con: db.Conexao, *, chave_compra: str, sequencial_documento: int, situacao: str, resultado: str | None = None,
             metodo: str | None = None, legibilidade: float | None = None, paginas: int | None = None,
             paginas_com_ocr: int | None = None, segundos: float | None = None) -> dict:
    _conferir_o_arquivo(chave_compra, sequencial_documento)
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
            (situacao, None if resultado is None else para_o_log(resultado)[:MAXIMO_DO_RESULTADO], None if metodo is None else metodo[:60],
             _numero_ou_nulo(legibilidade, "legibilidade", False), _numero_ou_nulo(paginas, "paginas", True),
             _numero_ou_nulo(paginas_com_ocr, "paginas_com_ocr", True), _numero_ou_nulo(segundos, "segundos", False),
             db.agora_iso(), chave_compra, sequencial_documento)).fetchone()
        if linha is None:
            raise EntradaInvalida("o arquivo nao esta na fila da leitura de imagem")
    return {"chave_compra": chave_compra, "sequencial_documento": sequencial_documento, "situacao": situacao,
            "tentativas": int(linha["tentativas"])}


def anotar_recusa(con: db.Conexao, *, chave_compra: str, sequencial_documento: int, motivo: str) -> dict:
    """Conta mais uma recusa do portal neste arquivo e guarda o motivo. Devolve quantas foram e se o arquivo está na lista dos recusados."""
    _conferir_o_arquivo(chave_compra, sequencial_documento)
    if not isinstance(motivo, str) or not 1 <= len(motivo) <= recusa_do_portal.MAXIMO_DO_MOTIVO:
        raise EntradaInvalida(f"motivo tem de ser um texto de 1 a {recusa_do_portal.MAXIMO_DO_MOTIVO} caracteres")
    with db.escrever(con):
        linha = con.execute("SELECT situacao, resultado FROM leitura_de_imagem_do_documento WHERE chave_compra = %s AND sequencial_documento = %s "
                            "FOR UPDATE", (chave_compra, sequencial_documento)).fetchone()
        if linha is None:
            raise EntradaInvalida("o arquivo nao esta na fila da leitura de imagem")
        vezes = 1 + recusa_do_portal.quantas(linha["resultado"])
        antes = (linha["resultado"] or "").partition(_ANTES_DA_RECUSA)[2] if vezes > 1 else linha["resultado"]
        resultado = recusa_do_portal.com_a_conta(vezes, para_o_log(motivo))
        if linha["situacao"] not in ("esperando", "falhou") and antes:
            resultado += _ANTES_DA_RECUSA + antes
        con.execute("UPDATE leitura_de_imagem_do_documento SET situacao = CASE WHEN situacao = 'falhou' THEN 'esperando' ELSE situacao END, "
                    "resultado = %s, tentada_em = %s WHERE chave_compra = %s AND sequencial_documento = %s",
                    (resultado, db.agora_iso(), chave_compra, sequencial_documento))
    return {"chave_compra": chave_compra, "sequencial_documento": sequencial_documento, "recusas": vezes,
            "na_lista": vezes >= recusa_do_portal.PARA_A_LISTA}


def esquecer_recusa(con: db.Conexao, chave_compra: str, sequencial_documento: int) -> None:
    """O portal entregou o arquivo: a conta sai, e o resultado da leitura volta. Roda dentro da transação de quem chama."""
    con.execute("UPDATE leitura_de_imagem_do_documento f SET resultado = NULLIF(split_part(f.resultado, %s, 2), '') "
                f"WHERE f.chave_compra = %s AND f.sequencial_documento = %s AND {RECUSADO}", (_ANTES_DA_RECUSA, chave_compra, sequencial_documento))


def contar(con: db.Conexao) -> dict:
    por = con.execute("SELECT situacao, motivo, count(*) AS n, COALESCE(sum(paginas), 0) AS paginas, "
                      "COALESCE(sum(paginas_com_ocr), 0) AS com_ocr, COALESCE(sum(segundos), 0) AS segundos "
                      "FROM leitura_de_imagem_do_documento GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
    situacoes: dict[str, int] = {}
    motivos: dict[str, int] = {}
    for l in por:
        situacoes[l["situacao"]] = situacoes.get(l["situacao"], 0) + int(l["n"])
        motivos[l["motivo"]] = motivos.get(l["motivo"], 0) + int(l["n"])
    recusados = con.execute(
        "SELECT f.chave_compra, f.sequencial_documento, f.situacao, f.resultado, f.tentada_em, count(*) OVER () AS total "
        f"FROM leitura_de_imagem_do_documento f WHERE {_NA_LISTA_DOS_RECUSADOS} ORDER BY f.tentada_em DESC, f.chave_compra, f.sequencial_documento "
        "LIMIT %s", (recusa_do_portal.LIMITE_DA_LISTA,)).fetchall()
    return {"documentos": sum(situacoes.values()), "por_situacao": situacoes, "por_motivo": motivos,
            "paginas_lidas": sum(int(l["paginas"]) for l in por), "paginas_com_ocr": sum(int(l["com_ocr"]) for l in por),
            "segundos": round(sum(float(l["segundos"]) for l in por), 1),
            "recusados_pelo_portal": {"total": int(recusados[0]["total"]) if recusados else 0, "arquivos": [
                {"chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]), "situacao": l["situacao"],
                 "motivo": l["resultado"].partition(_ANTES_DA_RECUSA)[0], "recusado_em": l["tentada_em"]} for l in recusados]}}


def _desde(desde: Any) -> str | None:
    """A data e hora ISO do pedido no formato de db.agora_iso (fuso de Brasília, até o segundo), para comparar com tentada_em."""
    if desde is None:
        return None
    if not isinstance(desde, str):
        raise EntradaInvalida("desde tem de ser uma data e hora ISO, como 2026-12-20T06:30:00-03:00")
    try:
        momento = dt.datetime.fromisoformat(desde)
    except ValueError:
        raise EntradaInvalida("desde tem de ser uma data e hora ISO, como 2026-12-20T06:30:00-03:00") from None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=db.FUSO)
    return momento.astimezone(db.FUSO).isoformat(timespec="seconds")


def _saiu(situacao: str, tentativas: int) -> bool:
    return situacao in ("lido", "ilegivel", "sem_leitor") or (situacao == "falhou" and tentativas >= MAXIMO_DE_TENTATIVAS)


def saidas(con: db.Conexao, desde: Any = None, limite: int = LIMITE_DAS_SAIDAS_PADRAO) -> dict:
    """Só lê: os arquivos que a leitura de imagem já pediu, do pedido mais antigo para o mais novo, com o md5 do texto guardado.

    O md5 é o do Postgres sobre o texto como o banco o guarda, o mesmo que documentos_da_compra.gravar_medidas confere. Arquivo sem
    texto no banco (ilegível, sem leitor, falhou) vem com o texto nulo. total conta tudo o que o filtro pega, além do limite."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_DAS_SAIDAS_MAXIMO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_DAS_SAIDAS_MAXIMO}")
    corte = _desde(desde)
    filtro = "f.tentada_em IS NOT NULL AND (%s::text IS NULL OR f.tentada_em >= %s::text)"
    linhas = con.execute(
        "SELECT f.chave_compra, f.sequencial_documento, d.titulo, f.motivo, f.situacao, f.resultado, f.metodo, f.legibilidade, "
        "f.paginas, f.paginas_com_ocr, f.segundos, f.tentativas, f.entrou_em, f.tentada_em, md5(t.texto) AS md5_do_texto, "
        "t.caracteres AS caracteres_do_texto, t.metodo AS metodo_do_texto, t.gravado_em AS texto_gravado_em "
        "FROM leitura_de_imagem_do_documento f JOIN documento_da_compra d ON d.chave_compra = f.chave_compra "
        "AND d.sequencial_documento = f.sequencial_documento LEFT JOIN texto_do_documento_da_compra t "
        "ON t.chave_compra = f.chave_compra AND t.sequencial_documento = f.sequencial_documento WHERE " + filtro +
        " ORDER BY f.tentada_em, f.chave_compra, f.sequencial_documento LIMIT %s", (corte, corte, limite)).fetchall()
    total = con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento f WHERE " + filtro, (corte, corte)).fetchone()["n"]
    documentos = []
    for l in linhas:
        texto = None if l["md5_do_texto"] is None else {
            "md5": l["md5_do_texto"], "caracteres": l["caracteres_do_texto"], "metodo": l["metodo_do_texto"],
            "gravado_em": l["texto_gravado_em"]}
        documentos.append({
            "chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]), "titulo": l["titulo"],
            "motivo_de_entrada": l["motivo"], "situacao": l["situacao"], "saiu_da_fila": _saiu(l["situacao"], int(l["tentativas"])),
            "motivo_da_saida": l["resultado"], "metodo": l["metodo"], "legibilidade": l["legibilidade"], "paginas": l["paginas"],
            "paginas_com_ocr": l["paginas_com_ocr"], "segundos": l["segundos"], "tentativas": int(l["tentativas"]),
            "entrou_em": l["entrou_em"], "tentada_em": l["tentada_em"], "texto": texto})
    return {"desde": corte, "total": int(total), "documentos": documentos}
