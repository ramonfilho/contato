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
   vem por último, e com a fila cheia um lugar em cada seis é deles. O que descansa não vem (25/12/2026, contato/recusas_no_banco.py).
3- concluir: grava o que a leitura de imagem achou (lido, ilegivel, sem_leitor ou falhou), com o método, a legibilidade, as páginas,
   as páginas que passaram pelo OCR e os segundos. A tentativa conta mais uma, a não ser quando quem chama diz que o portal nem respondeu
   (conta falso, 25/12/2026): três noites de queda da rede tiravam da fila, para sempre, o arquivo que nunca chegou a ser lido.
4- contar: só lê. A fila por situação e por motivo, e as páginas e os segundos já gastos, que são a medida do custo.
5- saidas (19/12/2026): só lê. Cada arquivo que a leitura de imagem já tentou, com o motivo de entrada, a situação, o resultado (o
   motivo da saída), as páginas lidas, as que passaram pelo OCR, se ele já saiu da fila, e o md5, os caracteres e o método do texto que
   ficou no banco. É a prova que a conferência independente lê sem o CloudWatch. desde (data e hora ISO) filtra pela última tentativa.
Saída: dicionários simples, que a função do banco devolve como JSON.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from carga_mapa import recusa_do_portal as regra
from contato import db
from contato.porta_do_cpf import para_o_log

MOTIVOS = ("escaneado", "grande_demais", "formato_nao_lido", "fonte_quebrada", "ilegivel", "vazio")
SITUACOES_FINAIS = ("lido", "ilegivel", "sem_leitor", "falhou")
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 200
MAXIMO_DE_TENTATIVAS = 3
ESPERA_DEPOIS_DA_FALHA_DIAS = 1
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


_A_FAZER = ("(f.situacao = 'esperando' OR (f.situacao = 'falhou' AND f.tentativas < %s AND f.tentada_em <= %s))")


# a marca que a recusa do portal deixou no arquivo f, com o nome que a leitura de imagem dá a ele: a chave da compra e o número do arquivo
COM_A_MARCA = ("LEFT JOIN item_recusado_pelo_portal x ON x.fila = 'leitura_de_imagem' AND x.marca IS NOT NULL "
               "AND x.item = f.chave_compra || '#' || f.sequencial_documento")


def pendentes(con: db.Conexao, limite: int = LIMITE_PADRAO) -> dict:
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    fila = f"{COM_A_MARCA} WHERE {_A_FAZER} AND NOT {regra.descansa_no_banco('x.marca', db.agora_iso())}"
    valores = (MAXIMO_DE_TENTATIVAS, _corte(ESPERA_DEPOIS_DA_FALHA_DIAS))
    novos, voltam = (con.execute(
        "SELECT f.chave_compra, f.sequencial_documento, f.motivo, f.situacao, f.tentativas, d.tipo_id, d.tipo_nome, d.titulo, "
        "d.tamanho_bytes FROM leitura_de_imagem_do_documento f JOIN documento_da_compra d ON d.chave_compra = f.chave_compra "
        f"AND d.sequencial_documento = f.sequencial_documento {fila} AND {quais} "
        "ORDER BY f.entrou_em, f.chave_compra, f.sequencial_documento LIMIT %s", (*valores, limite)).fetchall() for quais in ("x.item IS NULL", "x.item IS NOT NULL"))
    linhas = regra.com_os_que_voltam(novos, voltam, limite)
    total = con.execute(f"SELECT count(*) AS n FROM leitura_de_imagem_do_documento f {fila}", valores).fetchone()["n"]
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
             paginas_com_ocr: int | None = None, segundos: float | None = None, conta: bool = True) -> dict:
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(sequencial_documento, bool) or not isinstance(sequencial_documento, int):
        raise EntradaInvalida("sequencial_documento tem de ser um inteiro")
    if situacao not in SITUACOES_FINAIS:
        raise EntradaInvalida(f"situacao tem de ser uma de {list(SITUACOES_FINAIS)}")
    if not isinstance(conta, bool):
        raise EntradaInvalida("conta tem de ser verdadeiro ou falso")
    for nome, valor in (("resultado", resultado), ("metodo", metodo)):
        if valor is not None and not isinstance(valor, str):
            raise EntradaInvalida(f"{nome} tem de ser um texto")
    with db.escrever(con):
        linha = con.execute(
            "UPDATE leitura_de_imagem_do_documento SET situacao = %s, resultado = %s, metodo = COALESCE(%s, metodo), "
            "legibilidade = COALESCE(%s, legibilidade), paginas = COALESCE(%s, paginas), paginas_com_ocr = COALESCE(%s, paginas_com_ocr), "
            "segundos = COALESCE(%s, segundos), tentativas = tentativas + %s, tentada_em = %s "
            "WHERE chave_compra = %s AND sequencial_documento = %s RETURNING tentativas",
            (situacao, None if resultado is None else para_o_log(resultado)[:MAXIMO_DO_RESULTADO], None if metodo is None else metodo[:60],
             _numero_ou_nulo(legibilidade, "legibilidade", False), _numero_ou_nulo(paginas, "paginas", True),
             _numero_ou_nulo(paginas_com_ocr, "paginas_com_ocr", True), _numero_ou_nulo(segundos, "segundos", False),
             int(conta), db.agora_iso(), chave_compra, sequencial_documento)).fetchone()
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
    """Só lê: os arquivos que a leitura de imagem já tentou, da tentativa mais antiga para a mais nova, com o md5 do texto guardado.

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
