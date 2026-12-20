"""A publicação de qualquer fonte e o registro de leitura, no banco (migração 0006, 08/12/2026).

Entrada: uma lista de publicações (compra, contrato ou ata de registro de preços), cada uma com os campos de CAMPOS, e
uma lista de leituras, cada uma com os campos de CAMPOS_LEITURA. Na nuvem as duas chegam pelas operações
publicacoes.gravar e leituras.gravar da Lambda banco (contato/lambdas/banco.py), chamadas pelo leitor do PNCP
(carga_mapa/laco.py).
O que acontece:
1- a publicação é conferida (só os campos de CAMPOS, a fonte, a chave e a etapa obrigatórias, e cada campo com o tipo
   dele). O nome do fornecedor só fica quando o CNPJ dele tem a forma de CNPJ, para o nome de pessoa física nunca
   entrar na base. A publicação nova ganha lido_em e atualizado_em com a hora de agora. A que já existe (o mesmo par
   fonte e chave_origem) troca os campos pelos novos e só o atualizado_em, e o lido_em fica o da primeira leitura.
2- a leitura é uma linha do registro de leitura: a fonte, a lista, o pedaço (o dia) e quantas publicações a fonte disse
   ter. Quem conta as gravadas é o banco, na hora de escrever a linha: as publicações daquela fonte, etapa e
   modalidade com publicada_em naquele dia. A primeira_leitura_em fica a da primeira vez, e o lido_em é o de agora.
3- na mesma transação da publicação entra a marca de produto dela (contato/marca.py, migração 0008): uma linha em
   contrato_potencial por produto do catálogo que o objeto cita, com o termo que casou e o tipo de evidência.
Saída: quantas publicações foram gravadas, e as linhas do registro como ficaram, com o total gravado. Um item fora da
regra recusa a lista inteira com PedidoInvalido, e nada entra.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import db, marca

ETAPAS = ("compra", "contrato", "ata")
CAMPOS_CHAVE = ("fonte", "chave_origem", "etapa")
CAMPOS_TEXTO = ("cnpj_orgao", "orgao", "esfera", "poder", "unidade_codigo", "unidade", "uf", "ibge", "municipio",
                "processo", "modalidade_nome", "modo_disputa", "amparo_legal", "objeto", "fornecedor_cnpj", "fornecedor",
                "assinada_em", "vigencia_inicio", "vigencia_fim", "situacao", "publicada_em", "abre_em", "encerra_em",
                "plataforma", "link_origem", "documento_url",
                # as três da migração 0007, que o contrato do PNCP enche e a compra deixa nulas
                "chave_compra", "link_fonte", "tipo",
                # as duas da migração 0030, que só a compra do PNCP enche (o número do órgão e a hora da atualização no portal)
                "numero_da_compra", "atualizada_no_portal_em")
CAMPOS_VALOR = ("valor_estimado", "valor_final")
CAMPOS_MARCA = ("registro_preco", "permite_adesao", "cancelada")  # 0 ou 1, e a cancelada sem valor vale 0
CAMPOS = (*CAMPOS_CHAVE, *CAMPOS_TEXTO, "modalidade", *CAMPOS_VALOR, *CAMPOS_MARCA)
CAMPOS_LEITURA = ("fonte", "lista", "pedaco", "etapa", "modalidade", "dia", "total_fonte")
COLUNAS_LEITURA = (*CAMPOS_LEITURA, "total_gravado", "primeira_leitura_em", "lido_em")
MAXIMO_POR_PEDIDO = 500  # o leitor manda lotes de 100, e o limite segura um pedido grande demais para a Lambda banco
MAXIMO_DE_LEITURAS = 100
_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")  # o CNPJ com letras existe desde julho de 2026
_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")


class PedidoInvalido(ValueError):
    """Publicação ou leitura fora da regra: campo desconhecido, chave vazia ou campo com o tipo errado."""


def _inteiro(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _lista(nome: str, itens: Any, maximo: int) -> Sequence:
    if not isinstance(itens, Sequence) or isinstance(itens, (str, bytes)):
        raise PedidoInvalido(f"{nome} tem de ser uma lista")
    if len(itens) > maximo:
        raise PedidoInvalido(f"no maximo {maximo} itens em {nome} por pedido, e vieram {len(itens)}")
    return itens


def _conferir(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"publicacao {numero}: tem de ser um objeto")
    sobra = sorted(set(item) - set(CAMPOS))
    if sobra:
        raise PedidoInvalido(f"publicacao {numero}: campos desconhecidos {sobra}")
    fonte, chave, etapa = (item.get(campo) for campo in CAMPOS_CHAVE)
    if not isinstance(fonte, str) or not _FONTE.match(fonte):
        raise PedidoInvalido(f"publicacao {numero}: fonte tem de ser texto em minusculas, como pncp")
    if not isinstance(chave, str) or not chave.strip():
        raise PedidoInvalido(f"publicacao {numero}: chave_origem tem de ser texto")
    if etapa not in ETAPAS:
        raise PedidoInvalido(f"publicacao {numero}: etapa tem de ser uma de {list(ETAPAS)}")
    for campo in CAMPOS_TEXTO:
        valor = item.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise PedidoInvalido(f"publicacao {numero}: {campo} tem de ser texto ou nulo")
    modalidade = item.get("modalidade")
    if modalidade is not None and not _inteiro(modalidade):
        raise PedidoInvalido(f"publicacao {numero}: modalidade tem de ser inteiro ou nulo")
    for campo in CAMPOS_VALOR:
        valor = item.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0):
            raise PedidoInvalido(f"publicacao {numero}: {campo} tem de ser numero sem sinal ou nulo")
    for campo in CAMPOS_MARCA:
        valor = item.get(campo)
        if valor is not None and (not _inteiro(valor) or valor not in (0, 1)):
            raise PedidoInvalido(f"publicacao {numero}: {campo} tem de ser 0, 1 ou nulo")
    linha = {campo: item.get(campo) for campo in CAMPOS}
    linha["cancelada"] = linha["cancelada"] or 0
    if not (linha["fornecedor_cnpj"] and _CNPJ.match(linha["fornecedor_cnpj"])):
        linha["fornecedor_cnpj"] = linha["fornecedor"] = None  # sem CNPJ válido, o nome do fornecedor não entra
    return linha


def conferir(publicacoes: Any) -> list[dict]:
    """A lista conferida, ou PedidoInvalido com o número da primeira publicação fora da regra."""
    itens = _lista("publicacoes", publicacoes, MAXIMO_POR_PEDIDO)
    return [_conferir(numero, item) for numero, item in enumerate(itens, start=1)]


_COLUNAS = (*CAMPOS, "lido_em", "atualizado_em")
_GRAVAR = (
    f"INSERT INTO publicacao ({', '.join(_COLUNAS)}) VALUES ({', '.join(['%s'] * len(_COLUNAS))}) "
    "ON CONFLICT (fonte, chave_origem) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS[2:], "atualizado_em"))
)


def gravar(con: db.Conexao, publicacoes: Any) -> int:
    """Grava ou atualiza as publicações e devolve quantas foram gravadas. A marca de produto vai junto, e a falha
    dela não muda o que esta função devolve (gravar_com_marca)."""
    return int(gravar_com_marca(con, publicacoes)["gravadas"])


def gravar_com_marca(con: db.Conexao, publicacoes: Any, marcar: bool = True) -> dict:
    """Grava ou atualiza as publicações e, na mesma transação, a marca de produto de cada uma (migração 0008).

    A lista é conferida inteira antes de qualquer escrita (conferir), e um item fora da regra recusa tudo. A marca roda
    dentro de um SAVEPOINT: quando ela falha (catálogo malformado, tabela que ainda não existe, permissão que falta), o
    banco desfaz só a marca, as publicações são gravadas assim mesmo e o erro volta em erro_marca. Quem cobre a
    publicação que ficou sem marca é o recálculo (contato.marca.recalcular). marcar=False pula a marca: é a chave
    CARGA_GRAVA_MARCA do laço desligada.
    Devolve {"gravadas": n, "marcas": m, "erro_marca": None ou o texto do erro}."""
    linhas = conferir(publicacoes)
    if not linhas:
        return {"gravadas": 0, "marcas": 0, "erro_marca": None}
    agora = db.agora_iso()
    marcas, erro = 0, None
    with db.escrever(con), con.cursor() as cursor:
        cursor.executemany(_GRAVAR, [(*(linha[c] for c in CAMPOS), agora, agora) for linha in linhas])
        if marcar:
            try:
                with db.escrever(con):  # dentro da transação aberta ele vira SAVEPOINT (contato.db.escrever)
                    marcas = marca.gravar(cursor, linhas, agora)
            except Exception as falha:  # noqa: BLE001 - a marca nunca impede a gravação da publicação
                marcas, erro = 0, f"{type(falha).__name__}: {falha}"[:300]
    return {"gravadas": len(linhas), "marcas": marcas, "erro_marca": erro}


def _data(texto: Any) -> dt.date | None:
    if not isinstance(texto, str) or len(texto) != 10:
        return None
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        return None


def _conferir_leitura(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"leitura {numero}: tem de ser um objeto")
    if set(item) != set(CAMPOS_LEITURA):
        raise PedidoInvalido(f"leitura {numero}: os campos sao {list(CAMPOS_LEITURA)}")
    if not isinstance(item["fonte"], str) or not _FONTE.match(item["fonte"]):
        raise PedidoInvalido(f"leitura {numero}: fonte tem de ser texto em minusculas, como pncp")
    for campo in ("lista", "pedaco"):
        if not isinstance(item[campo], str) or not item[campo].strip():
            raise PedidoInvalido(f"leitura {numero}: {campo} tem de ser texto")
    if item["etapa"] not in ETAPAS:
        raise PedidoInvalido(f"leitura {numero}: etapa tem de ser uma de {list(ETAPAS)}")
    if item["modalidade"] is not None and not _inteiro(item["modalidade"]):
        raise PedidoInvalido(f"leitura {numero}: modalidade tem de ser inteiro ou nulo")
    if _data(item["dia"]) is None:
        raise PedidoInvalido(f"leitura {numero}: dia tem de ser uma data AAAA-MM-DD")
    total = item["total_fonte"]
    if total is not None and (not _inteiro(total) or total < 0):
        raise PedidoInvalido(f"leitura {numero}: total_fonte tem de ser inteiro sem sinal ou nulo")
    return {campo: item[campo] for campo in CAMPOS_LEITURA}


# A compra que a migração 0010 copiou da tabela compra e que nenhum leitor regravou ainda. A cópia trouxe só as
# colunas da tabela antiga, e o leitor preenche estas quatro em toda compra que grava. Na medição de 09/12/2026 o
# banco tinha 62.762 compras gravadas pelo leitor, nenhuma com uma das quatro vazia, e 3.261 copiadas, todas com as
# quatro vazias.
COPIADA_SEM_LEITOR = ("etapa = 'compra' AND situacao IS NULL AND modalidade_nome IS NULL AND esfera IS NULL "
                      "AND poder IS NULL")
_CONTAR = ("SELECT COUNT(*) AS total FROM publicacao WHERE fonte = %s AND etapa = %s "
           "AND publicada_em >= %s AND publicada_em < %s")
_GRAVAR_LEITURA = (
    f"INSERT INTO progresso_da_leitura_por_data_e_fonte ({', '.join(COLUNAS_LEITURA)}) VALUES ({', '.join(['%s'] * len(COLUNAS_LEITURA))}) "
    "ON CONFLICT (fonte, lista, pedaco) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in ("etapa", "modalidade", "dia", "total_fonte", "total_gravado", "lido_em"))
    + f" RETURNING {', '.join(COLUNAS_LEITURA)}"
)


def contar_do_dia(con: db.Conexao, fonte: str, etapa: str, modalidade: int | None, dia: str) -> int:
    """Quantas publicações da fonte, da etapa e da modalidade o banco tem com publicada_em naquele dia.

    A compra copiada da tabela antiga que nenhum leitor regravou fica fora da conta (COPIADA_SEM_LEITOR). Com ela na
    conta, o dia copiado parecia inteiro no registro de leitura e a conferência do laço não o relia."""
    seguinte = (dt.date.fromisoformat(dia) + dt.timedelta(days=1)).isoformat()
    sql, valores = _CONTAR, [fonte, etapa, dia, seguinte]
    if etapa == "compra":
        sql += f" AND NOT ({COPIADA_SEM_LEITOR})"
    if modalidade is not None:
        sql += " AND modalidade = %s"
        valores.append(modalidade)
    return int(con.execute(sql, valores).fetchone()["total"])


def gravar_leituras(con: db.Conexao, leituras: Any) -> list[dict]:
    """Escreve cada leitura no registro, com o total gravado contado na hora, e devolve as linhas como ficaram."""
    itens = [_conferir_leitura(numero, item)
             for numero, item in enumerate(_lista("leituras", leituras, MAXIMO_DE_LEITURAS), start=1)]
    gravadas: list[dict] = []
    if not itens:
        return gravadas
    agora = db.agora_iso()
    with db.escrever(con):
        for item in itens:
            total = contar_do_dia(con, item["fonte"], item["etapa"], item["modalidade"], item["dia"])
            linha = con.execute(_GRAVAR_LEITURA, (*(item[c] for c in CAMPOS_LEITURA), total, agora, agora)).fetchone()
            gravadas.append({coluna: linha[coluna] for coluna in COLUNAS_LEITURA})
    return gravadas


def ler_leituras(con: db.Conexao, fonte: Any, lista: Any, desde: Any) -> list[dict]:
    """As linhas do registro de uma fonte e de uma lista, do dia `desde` em diante, da mais antiga para a mais nova."""
    if not isinstance(fonte, str) or not isinstance(lista, str) or _data(desde) is None:
        raise PedidoInvalido("leituras.ler recebe fonte e lista em texto e desde como data AAAA-MM-DD")
    linhas = con.execute(
        f"SELECT {', '.join(COLUNAS_LEITURA)} FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = %s AND lista = %s AND dia >= %s ORDER BY dia",
        (fonte, lista, desde),
    ).fetchall()
    return [{coluna: linha[coluna] for coluna in COLUNAS_LEITURA} for linha in linhas]
