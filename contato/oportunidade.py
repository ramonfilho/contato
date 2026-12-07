"""A oportunidade de negócio (docs/banco_de_dados.md, ficha de oportunidade): quem grava passa por aqui.

Na venda a oportunidade é de um órgão e um produto (palavras dele de 23/10: "Oportunidade de venda é por
órgão e produto"), e no partido é de uma cidade. O banco confere o formato do produto, a nulidade dos
alvos e que a etapa é da família certa. Esta função confere o resto, que o SQL não alcança:
1- a instância do banco (meta.instancia): a venda grava órgão e produto, o partido grava só a cidade;
2- o produto existe no catálogo instancias/produtos.toml (config.produtos());
3- o tipo do órgão está em quem_compra do produto (o produto saae não entra numa câmara);
4- produto com no_roadmap = false não entra pela fila automática (origem 'fila'). O único com essa marca é a
   transitolandia, que desde 07/12/2026 está com ativo = false no catálogo e é recusada antes, na conferência 2.
Sai o id da oportunidade, ou ValueError com o motivo.
"""
from __future__ import annotations


from contato import config, db

ETAPAS_VENDA = ("fila", "contato", "interesse", "pediu_orcamento", "reuniao", "cotacao_enviada", "dispensa_aberta",
                "proposta_enviada", "ganhou", "empenhado", "perdeu", "fora")
ETAPAS_PARTIDO = ("fila", "sem_orgao", "conversa", "documentos", "designada", "anotada_sgip", "perdeu", "fora")


class OportunidadeRecusada(ValueError):
    """A oportunidade não cabe na instância, no catálogo ou no órgão."""


def criar(
    con: db.Conexao,
    *,
    cnpj_orgao: str | None = None,
    ibge: str | None = None,
    produto: str | None = None,
    etapa: str = "fila",
    origem: str = "fila",
    catalogo: dict[str, dict] | None = None,
) -> int:
    """Grava a oportunidade e devolve o id. origem 'fila' é o job fila (6.0), 'pessoa' é a gestora."""
    instancia = db.instancia_do_banco(con)
    if instancia == "venda":
        if cnpj_orgao is None or produto is None or ibge is not None:
            raise OportunidadeRecusada("na venda a oportunidade e de um orgao e um produto, sem cidade")
        if etapa not in ETAPAS_VENDA:
            raise OportunidadeRecusada(f"etapa {etapa!r} nao e da venda")
        itens = catalogo if catalogo is not None else config.produtos()
        if produto not in itens:
            raise OportunidadeRecusada(f"produto {produto!r} fora do catalogo instancias/produtos.toml")
        if origem == "fila" and itens[produto].get("no_roadmap") is False:
            raise OportunidadeRecusada(f"produto {produto!r} tem no_roadmap = false e nao entra pela fila")
        orgao = con.execute("SELECT tipo FROM orgao WHERE cnpj = %s", (cnpj_orgao,)).fetchone()
        if orgao is None:
            raise LookupError(f"orgao {cnpj_orgao} nao existe")
        quem = itens[produto].get("quem_compra", [])
        if orgao["tipo"] not in quem:
            raise OportunidadeRecusada(f"o produto {produto} e comprado por {', '.join(quem)}, e o orgao e {orgao['tipo']}")
    elif instancia == "partido":
        if ibge is None or cnpj_orgao is not None or produto is not None:
            raise OportunidadeRecusada("no partido a oportunidade e de uma cidade, sem orgao e sem produto")
        if etapa not in ETAPAS_PARTIDO:
            raise OportunidadeRecusada(f"etapa {etapa!r} nao e do partido")
    else:
        raise db.BancoErrado("banco sem instancia em meta: abra pelo db.conectar")
    with db.escrever(con):
        linha = con.execute(
            "INSERT INTO oportunidade (cnpj_orgao, ibge, produto, etapa, criada_em) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (cnpj_orgao, ibge, produto, etapa, db.agora_iso()),
        ).fetchone()
    return int(linha[0])
