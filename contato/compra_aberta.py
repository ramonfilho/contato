"""A conferência das compras abertas pelo lado do banco: a fila a reler e a gravação da situação (10/12/2026).

O leitor do Portal Nacional grava a situação da compra no dia em que a lê (colunas situacao e cancelada de publicacao).
A compra que o órgão suspende, revoga ou anula depois dessa leitura continuava contando como aberta, porque a janela
do leitor não volta nela todo dia. A conferência diária (carga_mapa/prorrogacao.py) relê no Portal as compras que
ainda estão abertas e têm marca de produto, que são poucas (18 em 10/12/2026), e grava a situação que mudou.

Entrada, processamento e saída:
1- a_conferir só lê, sem trava de escrita: devolve as compras da fonte com marca de produto, não canceladas e com o
   prazo de proposta ainda aberto. A compra suspensa continua na fila, porque o órgão pode retomar, e a revogada ou
   anulada sai (cancelada = 1). A que o Portal recusou vai para o fim, e a lista dos recusados sai junto
   (contato/fila_de_releitura.py).
2- gravar_situacao recebe o que o Portal respondeu, troca só as colunas situacao, cancelada e atualizado_em da linha
   da compra e apaga a marca da recusa, numa transação curta. Nenhuma linha é apagada nem criada, e a chave que não
   existe é contada à parte.

O rodízio. A rodada diária não cobre a fila inteira: em 10/12/2026 ela releu 21 das 53 compras, porque o Portal levou
perto de 18 segundos por pedido nessa rota. Por isso a fila sai da compra gravada há mais tempo para a gravada há menos
(coluna atualizado_em), e a conferência grava toda compra que releu, mesmo a que não mudou. A compra relida vai para o
fim da fila, e a rodada seguinte continua de onde a anterior parou. O atualizado_em é a hora da última gravação da
linha a partir do Portal, pelo leitor ou pela conferência, e as duas contam como situação lida de novo. Nenhuma coluna
nova foi criada, e o tempo e os pedidos da rodada são os mesmos.
"""
from __future__ import annotations

from typing import Any

from contato import db, fila_de_releitura
from contato.contrato_potencial import conferir_limite
from contato.criterio_da_classificacao import SQL_MODALIDADE_FORA_DA_VENDA
from contato.publicacao import PedidoInvalido

LIMITE_PADRAO = 200
LIMITE_MAXIMO = 500
CAMPOS_DA_SITUACAO = ("fonte", "chave_origem", "situacao", "cancelada")
CAMPOS_DA_FILA = ("fonte", "chave_origem", "cnpj_orgao", "situacao", "cancelada", "encerra_em", "atualizado_em")

# A consulta procura cada marca, em ordem de chave, no índice das compras em aberto (migração 0038, 31/12/2026), que só tem
# compra não cancelada e guarda o fim do prazo. Assim o banco só abre na tabela a linha da compra que ainda está aberta.
# Antes ele abria a linha de todas as marcas da fonte, contrato e compra, e levava de 11 a 12 segundos.
_FILA = f"""
SELECT a.fonte, a.chave_origem, a.cnpj_orgao, a.situacao, a.cancelada, a.encerra_em, COUNT(*) OVER () AS total,
       a.atualizado_em, a.recusa_do_portal
  FROM (SELECT DISTINCT m.chave_origem FROM contrato_potencial m WHERE m.fonte = %(fonte)s ORDER BY m.chave_origem) k
 CROSS JOIN LATERAL (
   SELECT p.fonte, p.chave_origem, p.cnpj_orgao, p.situacao, p.cancelada, p.encerra_em, p.atualizado_em, p.recusa_do_portal
     FROM publicacao p
    WHERE p.fonte = %(fonte)s
      AND p.chave_origem = k.chave_origem
      AND p.etapa = 'compra'
      AND p.cancelada = 0
      AND NOT {SQL_MODALIDADE_FORA_DA_VENDA}
      AND p.encerra_em > %(agora)s
    LIMIT 1) a
"""
_ORDEM = "atualizado_em, encerra_em, chave_origem"

_GRAVAR = """
UPDATE publicacao
   SET situacao = %(situacao)s, cancelada = %(cancelada)s, atualizado_em = %(agora)s, recusa_do_portal = NULL
 WHERE fonte = %(fonte)s AND chave_origem = %(chave_origem)s AND etapa = 'compra'
"""


def a_conferir(con: db.Conexao, fonte: Any, limite: Any = None, *, agora: str | None = None) -> dict:
    """As compras abertas com marca de produto, para a conferência reler no Portal, com as que ele recusou no fim. Só lê."""
    if not isinstance(fonte, str) or not fonte:
        raise PedidoInvalido("fonte tem de ser um texto")
    limite = conferir_limite(limite, LIMITE_PADRAO, LIMITE_MAXIMO)
    agora = agora or db.agora_iso()
    linhas, recusados = fila_de_releitura.fila(con, _FILA, _ORDEM, {"fonte": fonte, "agora": agora}, limite, agora)
    compras = [{campo: linha[campo] for campo in CAMPOS_DA_FILA} for linha in linhas]
    return {"compras": compras, "total": linhas[0]["total"] if linhas else 0, "recusados": recusados}


def _situacao(item: Any) -> dict:
    if not isinstance(item, dict) or set(item) != set(CAMPOS_DA_SITUACAO):
        raise PedidoInvalido("cada situacao tem so os campos " + ", ".join(CAMPOS_DA_SITUACAO))
    for campo in ("fonte", "chave_origem"):
        if not isinstance(item[campo], str) or not item[campo]:
            raise PedidoInvalido(f"{campo} tem de ser um texto")
    situacao = item["situacao"]
    if situacao is not None and (not isinstance(situacao, str) or not situacao.strip() or len(situacao) > 80):
        raise PedidoInvalido("situacao tem de ser um texto de ate 80 letras, ou nulo")
    if isinstance(item["cancelada"], bool) or item["cancelada"] not in (0, 1):
        raise PedidoInvalido("cancelada tem de ser 0 ou 1")
    return {**item, "situacao": situacao.strip() if situacao else None}


def gravar_situacao(con: db.Conexao, situacoes: Any, *, agora: str | None = None) -> dict:
    """Grava a situação das compras relidas, mudada ou não, e a hora da gravação manda a compra para o fim da fila.
    A lista inteira é conferida antes da primeira gravação."""
    if not isinstance(situacoes, list) or len(situacoes) > LIMITE_MAXIMO:
        raise PedidoInvalido(f"situacoes tem de ser uma lista de ate {LIMITE_MAXIMO} itens")
    conferidas = [_situacao(item) for item in situacoes]
    agora = agora or db.agora_iso()
    atualizadas = 0
    with db.escrever(con):
        for item in conferidas:
            atualizadas += con.execute(_GRAVAR, {**item, "agora": agora}).rowcount
    return {"atualizadas": atualizadas, "sem_publicacao": len(conferidas) - atualizadas}
