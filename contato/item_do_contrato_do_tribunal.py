"""O item de cada contrato do Tribunal de Contas de Minas, com a quantidade, a unidade e o preço unitário (migração 0031).

Para que serve: o sistema não tinha preço por item. O arquivo itemContrato do pacote do Tribunal traz uma linha por item de
cada contrato, e o vlr_item é o preço de uma unidade: a soma de quantidade vezes preço fecha com o valor do contrato em 1%
em 254 dos 270 contratos de Contagem de 2025. Quem vai ler esta tabela é a busca de preços da pesquisa de preços (item 4.1.2
do sistema de compras) e o "quem já vendeu" da cotação (4.4).

Entrada: os itens que contato/tce_mg.py monta de cada cidade e ano (montar_itens), com os campos de CAMPOS.
O que acontece:
1- gravar confere o pedido e grava ou troca cada item na tabela item_do_contrato_do_tribunal, pela chave do item no
   Tribunal (seq_item_contrato). Carregar o mesmo arquivo de novo atualiza as linhas e não repete nenhuma. O item entra com
   ou sem o contrato dele na tabela dos contratos: não há chave estrangeira.
2- que_mudaram só lê: dos itens de uma cidade num ano, os que ainda não estão na tabela ou que estão diferentes, para a
   carga da nuvem mandar só o que é novo (a regra do Ramon de 18/12/2026: a carga completa roda no Mac, e a nuvem recebe só
   o que é novo).
3- contar só lê: quantos itens e quantos contratos com item a cidade (e o ano) tem, e em quantos desses contratos a soma de
   quantidade vezes preço unitário fica a menos de 1% do valor do contrato. É a prova de que o vlr_item é preço unitário.
Saída: {"gravados": n} no gravar, a lista dos itens que mudaram no que_mudaram e as quatro contagens no contar.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from contato import db

TABELA = "item_do_contrato_do_tribunal"
TABELA_DOS_CONTRATOS = "contrato_do_tribunal_de_contas_de_minas"
MAXIMO_POR_PEDIDO = 500   # o teto que a função do banco aceita num pedido (o mesmo dos contratos)
TOLERANCIA_DA_SOMA = 0.01  # a soma de quantidade vezes preço fecha com o contrato quando a diferença é de até 1%

CAMPOS = ("numero_sequencial_do_item_no_tribunal", "numero_sequencial_no_tribunal", "ano_do_exercicio",
          "codigo_ibge_da_cidade", "data_do_arquivo", "descricao", "numero_sequencial_do_orgao", "codigo_do_item",
          "unidade_de_medida", "quantidade", "preco_unitario", "origem_do_codigo", "codigo_sinapi", "codigo_sicro")
CAMPOS_OBRIGATORIOS = CAMPOS[:6]
CAMPOS_TEXTO = ("numero_sequencial_do_orgao", "codigo_do_item", "unidade_de_medida", "origem_do_codigo",
                "codigo_sinapi", "codigo_sicro")
CAMPOS_NUMERO = ("quantidade", "preco_unitario")
# O que a comparação olha: tudo menos a data do download, que muda a cada pasta (como nos contratos).
_COMPARADOS = tuple(campo for campo in CAMPOS if campo != "data_do_arquivo")

_NUMERO = re.compile(r"^[0-9]+$")
_IBGE = re.compile(r"^[0-9]{7}$")


class PedidoInvalido(ValueError):
    """Item fora da regra: campo desconhecido, chave vazia ou campo com o tipo errado."""


def _data_iso(texto: Any) -> bool:
    if not isinstance(texto, str) or len(texto) != 10:
        return False
    try:
        dt.date.fromisoformat(texto)
    except ValueError:
        return False
    return True


def _conferir(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"item {numero}: tem de ser um objeto")
    sobra = sorted(set(item) - set(CAMPOS))
    if sobra:
        raise PedidoInvalido(f"item {numero}: campos desconhecidos {sobra}")
    for campo in ("numero_sequencial_do_item_no_tribunal", "numero_sequencial_no_tribunal"):
        if not isinstance(item.get(campo), str) or not _NUMERO.match(item[campo]):
            raise PedidoInvalido(f"item {numero}: {campo} tem de ser texto so com digitos")
    ano = item.get("ano_do_exercicio")
    if isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= 2100:
        raise PedidoInvalido(f"item {numero}: ano_do_exercicio tem de ser um ano entre 2000 e 2100")
    if not isinstance(item.get("codigo_ibge_da_cidade"), str) or not _IBGE.match(item["codigo_ibge_da_cidade"]):
        raise PedidoInvalido(f"item {numero}: codigo_ibge_da_cidade tem de ser o IBGE de 7 digitos")
    if not _data_iso(item.get("data_do_arquivo")):
        raise PedidoInvalido(f"item {numero}: data_do_arquivo tem de ser uma data AAAA-MM-DD")
    if not isinstance(item.get("descricao"), str) or not item["descricao"].strip():
        raise PedidoInvalido(f"item {numero}: descricao tem de ser texto")
    for campo in CAMPOS_TEXTO:
        if item.get(campo) is not None and not isinstance(item[campo], str):
            raise PedidoInvalido(f"item {numero}: {campo} tem de ser texto ou nulo")
    for campo in CAMPOS_NUMERO:
        valor = item.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0):
            raise PedidoInvalido(f"item {numero}: {campo} tem de ser numero sem sinal ou nulo")
    return {campo: item.get(campo) for campo in CAMPOS}


def conferir(itens: Any) -> list[dict]:
    """Os itens conferidos, na ordem em que vieram. Pedido com mais que MAXIMO_POR_PEDIDO itens é recusado."""
    if not isinstance(itens, Sequence) or isinstance(itens, (str, bytes)):
        raise PedidoInvalido("itens tem de ser uma lista")
    if len(itens) > MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"no maximo {MAXIMO_POR_PEDIDO} itens por pedido, e vieram {len(itens)}")
    return [_conferir(numero, item) for numero, item in enumerate(itens, start=1)]


def _decimal(valor: Any) -> Decimal | None:
    """O número do arquivo como decimal exato: o float do JSON volta ao texto mais curto que o representa (56737.03)."""
    return None if valor is None else Decimal(repr(valor))


def _para_o_banco(linha: Mapping) -> tuple:
    return tuple(_decimal(linha[campo]) if campo in CAMPOS_NUMERO else linha[campo] for campo in CAMPOS)


_GRAVAR = (
    f"INSERT INTO {TABELA} ({', '.join(CAMPOS)}, lido_em, atualizado_em) VALUES ({', '.join(['%s'] * (len(CAMPOS) + 2))}) "
    f"ON CONFLICT (numero_sequencial_do_item_no_tribunal) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS[1:], "atualizado_em"))
)


def gravar(con: db.Conexao, itens: Any) -> dict:
    """Grava ou atualiza os itens numa transação. Devolve {"gravados": n}."""
    linhas = conferir(itens)
    if not linhas:
        return {"gravados": 0}
    agora = db.agora_iso()
    with db.escrever(con), con.cursor() as cursor:
        cursor.executemany(_GRAVAR, [(*_para_o_banco(linha), agora, agora) for linha in linhas])
    return {"gravados": len(linhas)}


_DA_CIDADE = (f"SELECT {', '.join(_COMPARADOS)} FROM {TABELA} "
              "WHERE codigo_ibge_da_cidade = %s AND ano_do_exercicio = %s")


def que_mudaram(con: db.Conexao, ibge: str, ano: int, itens: Sequence[Mapping], conta: dict | None = None) -> list[Mapping]:
    """Só lê: dos itens de uma cidade num ano, os que ainda não estão na tabela ou que estão diferentes nela, na ordem em
    que vieram. Com conta, soma em itens_novos o que ainda não estava na tabela e em itens_mudados o resto."""
    gravados = {linha["numero_sequencial_do_item_no_tribunal"]: linha for linha in con.execute(_DA_CIDADE, (ibge, ano)).fetchall()}
    saida = []
    for numero, item in enumerate(itens, start=1):
        novo = _conferir(numero, item)
        gravado = gravados.get(novo["numero_sequencial_do_item_no_tribunal"])
        if gravado is None or any(
                (_decimal(novo[campo]) != gravado[campo]) if campo in CAMPOS_NUMERO else (novo[campo] != gravado[campo])
                for campo in _COMPARADOS):
            saida.append(item)
            if conta is not None:
                conta["itens_novos" if gravado is None else "itens_mudados"] += 1
    return saida


_CONTAR = f"""
WITH soma AS (
  SELECT numero_sequencial_no_tribunal AS contrato, COUNT(*) AS itens, SUM(quantidade * preco_unitario) AS total
  FROM {TABELA}
  WHERE (%(ibge)s::text IS NULL OR codigo_ibge_da_cidade = %(ibge)s) AND (%(ano)s::int IS NULL OR ano_do_exercicio = %(ano)s)
  GROUP BY numero_sequencial_no_tribunal
)
SELECT COALESCE(SUM(s.itens), 0)::bigint AS itens,
       COUNT(*) AS contratos_com_item,
       COUNT(*) FILTER (WHERE c.numero_sequencial_no_tribunal IS NULL) AS contratos_fora_da_tabela,
       COUNT(*) FILTER (WHERE c.valor_do_contrato > 0
                        AND ABS(s.total - c.valor_do_contrato::numeric) <= %(tolerancia)s * c.valor_do_contrato::numeric)
         AS contratos_que_fecham
FROM soma s LEFT JOIN {TABELA_DOS_CONTRATOS} c ON c.numero_sequencial_no_tribunal = s.contrato
"""


def contar(con: db.Conexao, ibge: Any = None, ano: Any = None) -> dict:
    """Só lê: {"itens": n, "contratos_com_item": c, "contratos_fora_da_tabela": f, "contratos_que_fecham": k}. Um contrato
    fecha quando a soma de quantidade vezes preço dos itens dele fica a até 1% do valor_do_contrato. Sem ibge conta o
    estado inteiro (só para a prova no Mac), e a função do banco exige o ibge."""
    if ibge is not None and (not isinstance(ibge, str) or not _IBGE.match(ibge)):
        raise PedidoInvalido("ibge tem de ser o IBGE de 7 digitos")
    if ano is not None and (isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= 2100):
        raise PedidoInvalido("ano tem de ser um ano entre 2000 e 2100")
    linha = con.execute(_CONTAR, {"ibge": ibge, "ano": ano, "tolerancia": TOLERANCIA_DA_SOMA}).fetchone()
    return {"itens": int(linha["itens"]), "contratos_com_item": int(linha["contratos_com_item"]),
            "contratos_fora_da_tabela": int(linha["contratos_fora_da_tabela"]),
            "contratos_que_fecham": int(linha["contratos_que_fecham"])}
