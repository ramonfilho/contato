"""A conferência de prorrogação pelo lado do banco: quais contratos reler na fonte e o que a releitura achou (09/12/2026).

O contrato prorrogado não volta à lista por data de publicação que o leitor lê, e a situação do órgão erraria para
"contrato vencido" num contrato que ainda vale. A decisão de 09/12/2026 mandou reler só o contrato marcado com produto
e com o fim da vigência perto ou já vencido, em vez de reler todo dia a lista de contratos alterados.

Entrada e saída das duas operações:
1- a_conferir devolve os contratos que precisam de releitura: marcados com produto, ou dos órgãos do cliente quando o pedido
   traz os CNPJs deles (28/12/2026, porque a aba de fornecedores mostra a data de fim de todos), sem cancelamento, sem rescisão já
   lida, com o fim da vigência até 120 dias à frente (o prazo DIAS_PARA_VENCER, da consulta da situação) ou já passado há no máximo 12 meses, e nunca
   conferidos ou conferidos antes da hora pedida. O fim que conta é o mais distante entre o da publicação e os da
   última conferência, e assim o contrato prorrogado por um ano sai da fila até chegar perto do fim de novo.
   O contrato que o Portal recusou vai para o fim, e a lista dos recusados sai junto (contato/fila_de_releitura.py).
2- gravar guarda o que a releitura achou nas 5 colunas da conferência, na linha do contrato na tabela publicacao
   (migração 0013, de 11/12/2026), e apaga a marca da recusa. A conferência de um contrato que a base não tem é
   contada em sem_publicacao e não entra.

Quem lê a fonte é carga_mapa/prorrogacao.py, que não abre o banco e chama estas duas operações pela Lambda banco. A
gravação do leitor (publicacoes.gravar) atualiza só as colunas que ela lista e não toca nestas 5, e a consulta da
situação (contato/situacao.py) lê as 5 na própria linha da publicacao.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from contato import db, fila_de_releitura
from contato.contrato_potencial import conferir_limite
from contato.publicacao import PedidoInvalido
from contato.situacao import DIAS_PARA_VENCER

LIMITE_PADRAO = 50
LIMITE_MAXIMO = 500
ORGAOS_NO_MAXIMO = 50
DIAS_DEPOIS_DO_VENCIMENTO = 365  # o contrato vencido há mais de 12 meses deixa de ser relido
CAMPOS = ("fonte", "chave_origem", "fim_da_vigencia_no_contrato", "fim_da_vigencia_nos_aditivos", "aditivos",
          "rescindido")
_PADRAO_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")
_PADRAO_CNPJ = re.compile(r"^\d{14}$")
_PADRAO_HORA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}-03:00$")

# vigencia_fim aparece sozinha na primeira condição para o banco usar o índice dela. O contrato sem data de fim nunca
# entra na fila, porque não tem fim para conferir. As duas listas entram por união, e não por OR: medido com 612 mil contratos,
# o OR varre todos os de fim perto (278 ms), e a união vai pelos índices (19 ms) e devolve as mesmas linhas.
_A_CONFERIR = """SELECT p.fonte, p.chave_origem, p.cnpj_orgao, p.vigencia_fim, p.conferida_em, p.recusa_do_portal
  FROM publicacao p
  WHERE p.vigencia_fim <= %(vence_ate)s AND p.fonte = %(fonte)s AND p.etapa = 'contrato' AND p.cancelada = 0
    AND COALESCE(p.rescindido, 0) = 0
    AND GREATEST(p.vigencia_fim, p.fim_da_vigencia_no_contrato, p.fim_da_vigencia_nos_aditivos)
        BETWEEN %(vencido_desde)s AND %(vence_ate)s
    AND (p.conferida_em IS NULL OR p.conferida_em < %(conferidas_antes_de)s)
    AND (p.fonte, p.chave_origem) IN (
        SELECT m.fonte, m.chave_origem FROM contrato_potencial m
        UNION SELECT c.fonte, c.chave_origem FROM publicacao c WHERE c.cnpj_orgao = ANY(CAST(%(orgaos_do_cliente)s AS text[])))"""
_ORDEM = "conferida_em NULLS FIRST, vigencia_fim DESC, chave_origem"
# A conferência grava só as 5 colunas dela e apaga a marca da recusa. O contrato que a base não tem não casa com nenhuma linha (rowcount 0).
_GRAVAR = """UPDATE publicacao
  SET conferida_em = %(agora)s::text, fim_da_vigencia_no_contrato = %(fim_da_vigencia_no_contrato)s::text,
      fim_da_vigencia_nos_aditivos = %(fim_da_vigencia_nos_aditivos)s::text, aditivos = %(aditivos)s::integer,
      rescindido = %(rescindido)s::integer, recusa_do_portal = NULL
  WHERE fonte = %(fonte)s::text AND chave_origem = %(chave_origem)s::text"""


def _fonte(fonte: Any) -> str:
    if not isinstance(fonte, str) or not _PADRAO_FONTE.match(fonte):
        raise PedidoInvalido("fonte tem de ser o nome de uma fonte, em minusculas")
    return fonte


def _orgaos(valor: Any) -> list[str]:
    if valor is None:
        return []
    if not isinstance(valor, list) or len(valor) > ORGAOS_NO_MAXIMO or not all(isinstance(c, str) and _PADRAO_CNPJ.match(c) for c in valor):
        raise PedidoInvalido(f"orgaos_do_cliente tem de ser uma lista de ate {ORGAOS_NO_MAXIMO} CNPJs, cada um com 14 digitos")
    return valor


def _data(valor: Any, nome: str) -> str | None:
    if valor is None:
        return None
    try:
        if not isinstance(valor, str) or dt.date.fromisoformat(valor).isoformat() != valor:
            raise ValueError
    except ValueError:
        raise PedidoInvalido(f"{nome} tem de ser uma data AAAA-MM-DD ou vir sem valor") from None
    return valor


def a_conferir(con: db.Conexao, fonte: Any, conferidas_antes_de: Any = None, limite: Any = None, orgaos_do_cliente: Any = None, *,
               agora: str | None = None) -> dict:
    """Os contratos da fonte que pedem releitura, dos nunca conferidos para os conferidos há mais tempo, com os que o Portal recusou no fim.

    conferidas_antes_de é uma hora no fuso -03:00: o contrato conferido depois dela fica fora. Sem ela vale o começo
    do dia de hoje, e o contrato é relido no máximo uma vez por dia. limite é quantos contratos voltam (50 quando não
    vem, 500 no máximo). orgaos_do_cliente são os CNPJs cujos contratos entram mesmo sem marca de produto. recusados é a
    lista dos que o Portal recusou em dois dias, cada um com a marca."""
    fonte = _fonte(fonte)
    limite = conferir_limite(limite, LIMITE_PADRAO, LIMITE_MAXIMO)
    agora = agora or db.agora_iso()
    hoje = dt.date.fromisoformat(agora[:10])
    if conferidas_antes_de is None:
        conferidas_antes_de = f"{hoje.isoformat()}T00:00:00-03:00"
    elif not isinstance(conferidas_antes_de, str) or not _PADRAO_HORA.match(conferidas_antes_de):
        raise PedidoInvalido("conferidas_antes_de tem de ser uma hora AAAA-MM-DDTHH:MM:SS-03:00")
    vence_ate = (hoje + dt.timedelta(days=DIAS_PARA_VENCER)).isoformat()
    vencido_desde = (hoje - dt.timedelta(days=DIAS_DEPOIS_DO_VENCIMENTO)).isoformat()
    linhas, recusados = fila_de_releitura.fila(
        con, _A_CONFERIR, _ORDEM, {"fonte": fonte, "vence_ate": vence_ate, "vencido_desde": vencido_desde,
                                   "conferidas_antes_de": conferidas_antes_de, "orgaos_do_cliente": _orgaos(orgaos_do_cliente)}, limite, agora)
    return {"hoje": hoje.isoformat(), "vence_ate": vence_ate, "vencido_desde": vencido_desde, "recusados": recusados,
            "contratos": [{campo: linha[campo] for campo in ("fonte", "chave_origem", "cnpj_orgao", "vigencia_fim",
                                                             "conferida_em")} for linha in linhas]}


def _conferida(item: Any) -> dict:
    if not isinstance(item, dict) or not set(item) <= set(CAMPOS) or not {"fonte", "chave_origem"} <= set(item):
        raise PedidoInvalido(f"cada conferencia tem fonte e chave_origem, e so os campos: {', '.join(CAMPOS)}")
    if not isinstance(item["chave_origem"], str) or not item["chave_origem"]:
        raise PedidoInvalido("chave_origem tem de ser um texto nao vazio")
    aditivos = item.get("aditivos", 0)
    if isinstance(aditivos, bool) or not isinstance(aditivos, int) or aditivos < 0:
        raise PedidoInvalido("aditivos tem de ser um numero inteiro de zero para cima")
    rescindido = item.get("rescindido", False)
    if rescindido not in (True, False, 0, 1):
        raise PedidoInvalido("rescindido tem de ser verdadeiro ou falso")
    return {"fonte": _fonte(item["fonte"]), "chave_origem": item["chave_origem"],
            "fim_da_vigencia_no_contrato": _data(item.get("fim_da_vigencia_no_contrato"), "fim_da_vigencia_no_contrato"),
            "fim_da_vigencia_nos_aditivos": _data(item.get("fim_da_vigencia_nos_aditivos"),
                                                  "fim_da_vigencia_nos_aditivos"),
            "aditivos": aditivos, "rescindido": int(bool(rescindido))}


def gravar(con: db.Conexao, conferencias: Any, *, agora: str | None = None) -> dict:
    """Grava o que a releitura achou na linha do contrato, e a segunda conferência do contrato troca a primeira.

    A lista inteira é conferida antes da primeira gravação, e todas entram na mesma transação."""
    if not isinstance(conferencias, list) or len(conferencias) > LIMITE_MAXIMO:
        raise PedidoInvalido(f"conferencias tem de ser uma lista de ate {LIMITE_MAXIMO} itens")
    conferidas = [_conferida(item) for item in conferencias]
    agora = agora or db.agora_iso()
    gravadas = 0
    with db.escrever(con):
        for item in conferidas:
            gravadas += con.execute(_GRAVAR, {**item, "agora": agora}).rowcount
    return {"gravadas": gravadas, "sem_publicacao": len(conferidas) - gravadas}
