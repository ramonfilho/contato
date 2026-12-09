"""O contrato potencial: a publicação que cita um produto do catálogo, lida junto com os dados dela (09/12/2026).

Entrada: o produto (opcional), a chave em que a página anterior parou (opcional) e o tamanho da página (opcional). Na
nuvem eles chegam pelas operações contratos_potenciais.listar e contratos_potenciais.contar da Lambda banco
(contato/lambdas/banco.py).
O que acontece:
1- listar junta a marca de produto (a tabela publicacao_produto, migração 0008) com a publicação dela (a tabela
   publicacao) e devolve uma linha por publicação e produto: o produto, o termo que marcou, o órgão, o objeto, o valor
   e a vigência. A página anda pela chave da marca (fonte, chave_origem e produto), então a leitura seguinte continua
   de onde a anterior parou mesmo com marca nova entrando no meio.
2- contar devolve quantas publicações a base tem por etapa (compra, contrato ou ata) e por tipo de documento (contrato,
   empenho, carta contrato), e quantos contratos potenciais há por produto, com a quebra por etapa e por tipo de
   evidência.
As duas só leem. Nenhuma linha é gravada, e a publicação sem marca não aparece em listar.
Saída: {"linhas": [...], "proxima": chave ou None} em listar, e os totais em contar.
"""
from __future__ import annotations

from typing import Any

from contato import config, db
from contato.publicacao import PedidoInvalido

LIMITE_PADRAO = 100
LIMITE_MAXIMO = 500  # 500 linhas com o objeto inteiro ficam bem abaixo do limite de resposta da Lambda
CHAVE = ("fonte", "chave_origem", "produto")
# O nome de cada campo da resposta e a coluna de onde ele sai. m é a marca (publicacao_produto) e p é a publicação.
CAMPOS = (
    ("fonte", "m.fonte"), ("chave_origem", "m.chave_origem"),
    ("produto", "m.produto"), ("termo", "m.termo"), ("evidencia", "m.evidencia"),
    ("etapa", "p.etapa"), ("tipo_do_documento", "p.tipo"),
    ("cnpj_orgao", "p.cnpj_orgao"), ("orgao", "p.orgao"), ("unidade", "p.unidade"),
    ("uf", "p.uf"), ("ibge", "p.ibge"), ("municipio", "p.municipio"),
    ("objeto", "p.objeto"), ("valor_estimado", "p.valor_estimado"), ("valor_final", "p.valor_final"),
    ("assinada_em", "p.assinada_em"), ("vigencia_inicio", "p.vigencia_inicio"), ("vigencia_fim", "p.vigencia_fim"),
    ("cancelada", "p.cancelada"), ("encerra_em", "p.encerra_em"), ("link_fonte", "p.link_fonte"),
)
_JUNCAO = "publicacao_produto m JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem"
_LISTAR = (
    f"SELECT {', '.join(f'{coluna} AS {campo}' for campo, coluna in CAMPOS)} FROM {_JUNCAO} "
    "WHERE (m.fonte, m.chave_origem, m.produto) > (%s, %s, %s){filtro} "
    "ORDER BY m.fonte, m.chave_origem, m.produto LIMIT %s"
)
_POR_TIPO = "SELECT etapa, tipo, COUNT(*) AS total FROM publicacao GROUP BY etapa, tipo ORDER BY etapa, tipo"
_POR_PRODUTO = (
    f"SELECT m.produto, p.etapa, m.evidencia, COUNT(*) AS total FROM {_JUNCAO} "
    "GROUP BY m.produto, p.etapa, m.evidencia ORDER BY m.produto, p.etapa, m.evidencia"
)


def conferir_produto(produto: Any) -> str | None:
    """O identificador do produto no padrão do catálogo, ou None quando o pedido não filtra por produto."""
    if produto is None:
        return None
    if not isinstance(produto, str) or not config.PADRAO_PRODUTO.match(produto):
        raise PedidoInvalido("produto tem de ser o identificador do catalogo, como ouvidoria")
    return produto


def conferir_limite(limite: Any, padrao: int, maximo: int) -> int:
    if limite is None:
        return padrao
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= maximo:
        raise PedidoInvalido(f"limite tem de ser um numero inteiro de 1 a {maximo}")
    return limite


def _chave(depois_de: Any) -> tuple[str, str, str]:
    if depois_de is None:
        return ("", "", "")
    if (not isinstance(depois_de, (list, tuple)) or len(depois_de) != len(CHAVE)
            or not all(isinstance(parte, str) for parte in depois_de)):
        raise PedidoInvalido("depois_de tem de ser a lista [fonte, chave_origem, produto] que a pagina anterior devolveu")
    return (depois_de[0], depois_de[1], depois_de[2])


def listar(con: db.Conexao, produto: Any = None, depois_de: Any = None, limite: Any = None) -> dict:
    """Uma página dos contratos potenciais, na ordem da chave, e a chave para pedir a página seguinte.

    produto filtra por um produto do catálogo. depois_de é o campo proxima da página anterior, e sem ele a leitura
    começa do início. limite é o tamanho da página (100 quando não vem, 500 no máximo). proxima vem None na última
    página."""
    produto = conferir_produto(produto)
    limite = conferir_limite(limite, LIMITE_PADRAO, LIMITE_MAXIMO)
    valores: list[Any] = [*_chave(depois_de)]
    filtro = ""
    if produto is not None:
        filtro = " AND m.produto = %s"
        valores.append(produto)
    valores.append(limite + 1)  # uma linha a mais só para saber se existe página seguinte
    lidas = con.execute(_LISTAR.format(filtro=filtro), valores).fetchall()
    linhas = [{campo: linha[campo] for campo, _ in CAMPOS} for linha in lidas[:limite]]
    proxima = [linhas[-1][campo] for campo in CHAVE] if len(lidas) > limite else None
    return {"linhas": linhas, "proxima": proxima}


def contar(con: db.Conexao) -> dict:
    """Quantas publicações a base tem por etapa e tipo de documento, e quantos contratos potenciais por produto."""
    por_tipo = [{"etapa": linha["etapa"], "tipo_do_documento": linha["tipo"], "total": int(linha["total"])}
                for linha in con.execute(_POR_TIPO).fetchall()]
    por_produto: dict[str, dict] = {}
    for linha in con.execute(_POR_PRODUTO).fetchall():
        total = int(linha["total"])
        item = por_produto.setdefault(linha["produto"], {"produto": linha["produto"], "total": 0, "por_etapa": {},
                                                         "por_evidencia": {}})
        item["total"] += total
        item["por_etapa"][linha["etapa"]] = item["por_etapa"].get(linha["etapa"], 0) + total
        item["por_evidencia"][linha["evidencia"]] = item["por_evidencia"].get(linha["evidencia"], 0) + total
    return {
        "publicacoes": sum(item["total"] for item in por_tipo),
        "publicacoes_por_tipo": por_tipo,
        "contratos_potenciais": sum(item["total"] for item in por_produto.values()),
        "contratos_potenciais_por_produto": list(por_produto.values()),
    }


# A mesma compra do Portal é gravada em duas tabelas desde 08/12/2026: a compra (migração 0003) e a publicacao
# (migração 0006), que tem as mesmas colunas e mais as do contrato. A chave é a mesma, o número de controle do Portal.
_COMPRA_E_PUBLICACAO = """SELECT
  (SELECT COUNT(*) FROM compra) AS na_compra,
  (SELECT COUNT(*) FROM publicacao WHERE fonte = 'pncp' AND etapa = 'compra') AS na_publicacao,
  (SELECT COUNT(*) FROM compra c
     JOIN publicacao p ON p.fonte = 'pncp' AND p.chave_origem = c.numero_controle AND p.etapa = 'compra') AS nas_duas"""


def comparar_compra_com_publicacao(con: db.Conexao) -> dict:
    """Quantas compras do Portal estão na tabela compra, quantas na publicacao, quantas nas duas e quantas só em cada
    uma, pela chave da compra no Portal (numero_controle numa, chave_origem na outra). Só lê."""
    linha = con.execute(_COMPRA_E_PUBLICACAO).fetchone()
    na_compra, na_publicacao, nas_duas = int(linha["na_compra"]), int(linha["na_publicacao"]), int(linha["nas_duas"])
    return {"na_tabela_compra": na_compra, "na_tabela_publicacao": na_publicacao, "nas_duas": nas_duas,
            "so_na_tabela_compra": na_compra - nas_duas, "so_na_tabela_publicacao": na_publicacao - nas_duas}
