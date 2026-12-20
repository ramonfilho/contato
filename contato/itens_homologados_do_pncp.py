"""Os preços unitários homologados de cada item de compra, lidos da API de dados abertos do governo federal (20/12/2026).

Para que serve: guardar, por item de compra que já teve vencedor, o que o órgão pagou por unidade (a pesquisa de preços do piloto de
compras precisa de 3 preços ou mais por item, com data, órgão e fornecedor). Até aqui o Portal Nacional de Contratações Públicas (PNCP)
só era lido no nível da compra e do contrato.

Entrada: um dia (AAAA-MM-DD) e a conexão com o banco da captação (tabela item_homologado_do_pncp, migração 0032).
O que acontece, em duas leituras:
1- Os resultados do dia. Uma consulta por página (500 resultados) em
   https://dadosabertos.compras.gov.br/modulo-contratacoes/3_consultarResultadoItensContratacoes_PNCP_14133, que traz o preço unitário
   homologado, a quantidade, o fornecedor, o órgão e a UF. A consulta NÃO traz descrição, unidade de medida nem código do catálogo.
2- Os detalhes de cada compra. Uma consulta por compra em .../2.1_consultarItensContratacoes_PNCP_14133_Id (tipo=idCompra), que traz a
   descrição, a unidade de medida, o tipo (material ou serviço) e o código do catálogo federal de cada item. Cada compra tem em média
   uns 10 itens (51 compras em 500 resultados, medido em 17/12/2026), e a consulta leva 1 s. O dia de 17/12/2026 tem 10.164 resultados e
   perto de mil compras, que a 3 s por pedido são uns 50 minutos: por isso a segunda leitura tem um teto de compras por rodada
   (`--detalhes`), as compras de Minas vêm primeiro, e a rodada seguinte continua de onde parou (a fila é a coluna detalhes_lidos_em vazia).
Saída: as linhas na tabela (ler o mesmo dia de novo atualiza a linha, nunca cria outra, e a segunda leitura não apaga o detalhe já
gravado) e um Resumo com a contagem do que a API disse, do que entrou e do que ficou de fora.

Regras da fonte de fora (as mesmas do cliente das compras, carga_mapa/pncp.py): um pedido por vez, 3 segundos entre um pedido e o
seguinte, nada em paralelo, a verificação de TLS sempre ligada (urllib padrão) e parada no PRIMEIRO HTTP 429 (o Cliente roda com uma
tentativa só, então qualquer recusa levanta FonteFora e a leitura termina com o que já gravou, e a rodada seguinte retoma).

Dado pessoal: fornecedor que é pessoa física entra sem CPF e sem nome (tipo_do_fornecedor = pessoa_fisica).

Linha de comando (no Mac, contra o banco local, nunca contra o do ar):
    python -m contato.itens_homologados_do_pncp carregar --dia 2026-12-17 --banco URL [--detalhes 80] [--instancia venda]
    python -m contato.itens_homologados_do_pncp contar --dia 2026-12-17 --banco URL
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field

from carga_mapa import pncp
from contato import db

BASE = "https://dadosabertos.compras.gov.br/modulo-contratacoes/"
ROTA_RESULTADOS = "3_consultarResultadoItensContratacoes_PNCP_14133"
ROTA_ITENS_DA_COMPRA = "2.1_consultarItensContratacoes_PNCP_14133_Id"
TAMANHO_PAGINA = 500  # o máximo da consulta de resultados (o mínimo é 10)
TABELA = "item_homologado_do_pncp"
_TIPO_DO_FORNECEDOR = {"PJ": "empresa", "PF": "pessoa_fisica", "PE": "estrangeiro"}
_TIPO_DO_ITEM = {"M": "material", "S": "servico"}


class ResultadoInvalido(ValueError):
    """O resultado não tem o que a tabela exige (chave ou preço unitário). A linha não entra e a contagem diz quantas foram."""


def montar_url_resultados(dia: str, pagina: int, tamanho: int = TAMANHO_PAGINA) -> str:
    """O endereço dos resultados de itens de um dia (AAAA-MM-DD), a página e o tamanho dados."""
    return BASE + ROTA_RESULTADOS + "?" + urllib.parse.urlencode(
        {"pagina": pagina, "tamanhoPagina": tamanho, "dataResultadoPncpInicial": dia, "dataResultadoPncpFinal": dia})


def montar_url_itens_da_compra(id_compra: str, pagina: int = 1) -> str:
    """O endereço dos itens de uma compra pelo idCompra."""
    parametros: dict[str, str | int] = {"tipo": "idCompra", "codigo": id_compra}
    if pagina > 1:
        parametros["pagina"] = pagina
    return BASE + ROTA_ITENS_DA_COMPRA + "?" + urllib.parse.urlencode(parametros)


def cliente_de_uma_tentativa() -> pncp.Cliente:
    """O cliente do PNCP com a pausa de 3 s e UMA tentativa por pedido: o primeiro 429 (ou qualquer recusa) levanta FonteFora."""
    return pncp.Cliente(tentativas=1)


def _documento(valor: object) -> str | None:
    texto = "".join(ch for ch in str(valor or "") if ch.isalnum()).upper()
    return texto if len(texto) == 14 else None


def linha_do_resultado(resultado: dict, agora: str) -> dict:
    """Uma linha da tabela a partir de um resultado da consulta. Levanta ResultadoInvalido sem chave ou sem preço unitário."""
    item = str(resultado.get("idCompraItem") or "")
    compra = str(resultado.get("idCompra") or "")
    controle = str(resultado.get("numeroControlePNCPCompra") or "")
    preco = resultado.get("valorUnitarioHomologado")
    if not (item.isdigit() and compra.isdigit() and controle):
        raise ResultadoInvalido(f"sem chave do item ou da compra: {item!r} {compra!r}")
    if preco is None or float(preco) < 0:
        raise ResultadoInvalido(f"sem preço unitário homologado no item {item}")
    tipo = _TIPO_DO_FORNECEDOR.get(str(resultado.get("tipoPessoa") or ""), "nao_informado")
    empresa = tipo == "empresa"
    cnpj_do_fornecedor = _documento(resultado.get("niFornecedor")) if empresa else None
    dia = str(resultado.get("dataResultadoPncp") or "")[:10]
    uf = str(resultado.get("unidadeOrgaoUfSigla") or "").upper() or None
    return {
        "id_do_item_no_portal": item,
        "sequencial_do_resultado": int(resultado.get("sequencialResultado") or 1),
        "id_da_compra_no_portal": compra,
        "numero_de_controle_da_compra": controle,
        "numero_do_item": resultado.get("numeroItemPncp"),
        "cnpj_do_orgao": _documento(resultado.get("orgaoEntidadeCnpj")),
        "codigo_da_unidade_do_orgao": resultado.get("unidadeOrgaoCodigoUnidade"),
        "uf_do_orgao": uf if uf and len(uf) == 2 else None,
        "quantidade_homologada": resultado.get("quantidadeHomologada"),
        "preco_unitario_homologado": float(preco),
        "valor_total_homologado": resultado.get("valorTotalHomologado"),
        "tipo_do_fornecedor": tipo,
        "cnpj_do_fornecedor": cnpj_do_fornecedor,
        "nome_do_fornecedor": resultado.get("nomeRazaoSocialFornecedor") if empresa and cnpj_do_fornecedor else None,
        "situacao_do_resultado": resultado.get("situacaoCompraItemResultadoNome"),
        "em_moeda_estrangeira": resultado.get("moedaEstrangeiraId") is not None,
        "resultado_em": dia,
        "lido_em": agora,
        "atualizado_em": agora,
    }


COLUNAS_DO_RESULTADO = ("id_do_item_no_portal", "sequencial_do_resultado", "id_da_compra_no_portal", "numero_de_controle_da_compra",
                        "numero_do_item", "cnpj_do_orgao", "codigo_da_unidade_do_orgao", "uf_do_orgao", "quantidade_homologada",
                        "preco_unitario_homologado", "valor_total_homologado", "tipo_do_fornecedor", "cnpj_do_fornecedor",
                        "nome_do_fornecedor", "situacao_do_resultado", "em_moeda_estrangeira", "resultado_em", "lido_em", "atualizado_em")
_ATUALIZAVEIS = tuple(c for c in COLUNAS_DO_RESULTADO
                      if c not in ("id_do_item_no_portal", "sequencial_do_resultado", "lido_em"))


def gravar(con, linhas: list[dict]) -> int:
    """Grava as linhas (INSERT, e ATUALIZA a linha que já existe). Não toca a descrição, a unidade nem o código do catálogo."""
    if not linhas:
        return 0
    colunas = ", ".join(COLUNAS_DO_RESULTADO)
    marcas = ", ".join(f"%({c})s" for c in COLUNAS_DO_RESULTADO)
    atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in _ATUALIZAVEIS)
    comando = (f"INSERT INTO {TABELA} ({colunas}) VALUES ({marcas}) "
               f"ON CONFLICT (id_do_item_no_portal, sequencial_do_resultado) DO UPDATE SET {atualiza}")
    with db.escrever(con), con.cursor() as cur:
        cur.executemany(comando, linhas)
    return len(linhas)


def aplicar_detalhes(con, id_compra: str, itens: list[dict], agora: str) -> int:
    """Preenche descrição, unidade, tipo e código do catálogo nas linhas da compra e marca a compra como lida. Devolve quantos
    itens da resposta casaram com uma linha. Item da compra sem resultado nosso é ignorado."""
    casaram = 0
    with db.escrever(con):
        with con.cursor() as cur:
            for item in itens:
                codigo = item.get("codItemCatalogo")
                cur.execute(
                    f"UPDATE {TABELA} SET descricao_do_item = %s, codigo_do_item_no_catalogo_federal = %s, tipo_do_item = %s, "
                    "unidade_de_medida = %s, detalhes_lidos_em = %s, atualizado_em = %s WHERE id_do_item_no_portal = %s",
                    (item.get("descricaoResumida"), int(codigo) if codigo else None,
                     _TIPO_DO_ITEM.get(str(item.get("materialOuServico") or "")), item.get("unidadeMedida"), agora, agora,
                     str(item.get("idCompraItem") or "")))
                casaram += cur.rowcount
            # a compra inteira sai da fila, mesmo que a resposta não traga algum item dela (senão ela voltaria a cada rodada)
            cur.execute(f"UPDATE {TABELA} SET detalhes_lidos_em = %s WHERE id_da_compra_no_portal = %s AND detalhes_lidos_em IS NULL",
                        (agora, id_compra))
    return casaram


def compras_sem_detalhe(con, dia: str, limite: int) -> list[str]:
    """As compras do dia que ainda não tiveram a segunda leitura, as de Minas primeiro."""
    linhas = con.execute(
        f"SELECT id_da_compra_no_portal FROM {TABELA} WHERE resultado_em = %s AND detalhes_lidos_em IS NULL "
        "GROUP BY id_da_compra_no_portal ORDER BY bool_or(uf_do_orgao = 'MG') DESC, id_da_compra_no_portal LIMIT %s",
        (dia, limite)).fetchall()
    return [linha[0] for linha in linhas]


@dataclass
class Resumo:
    dia: str
    total_na_api: int = 0
    paginas_lidas: int = 0
    resultados_lidos: int = 0
    gravados: int = 0
    recusados: list[str] = field(default_factory=list)
    compras_com_detalhe: int = 0
    pedidos: int = 0
    parou_por: str | None = None  # a mensagem do FonteFora (HTTP 429 incluído), vazia quando a leitura terminou

    def dito(self) -> str:
        return json.dumps({k: v for k, v in self.__dict__.items() if k != "recusados"} | {"recusados": len(self.recusados)},
                          ensure_ascii=False)


def _resultados_da_pagina(pagina: pncp.Pagina) -> list[dict]:
    """O Cliente do PNCP lê a chave data, e a API de dados abertos escreve resultado: a lista sai do corpo cru."""
    if not pagina.corpo:
        return []
    return list(json.loads(pagina.corpo).get("resultado") or [])


def ler_resultados_do_dia(con, cliente: pncp.Cliente, dia: str, resumo: Resumo, agora: Callable[[], str] = db.agora_iso) -> None:
    """A primeira leitura: todas as páginas do dia, gravando página a página (o que foi lido fica, mesmo se a fonte cair)."""
    numero = 1
    while True:
        pagina = cliente.ler_url(montar_url_resultados(dia, numero), numero, f"resultados de itens dia {dia} pagina {numero}")
        resumo.total_na_api = pagina.total_registros
        resumo.paginas_lidas += 1
        linhas = []
        for resultado in _resultados_da_pagina(pagina):
            resumo.resultados_lidos += 1
            try:
                linhas.append(linha_do_resultado(resultado, agora()))
            except ResultadoInvalido as erro:
                resumo.recusados.append(str(erro))
        resumo.gravados += gravar(con, linhas)
        if numero >= pagina.total_paginas:
            return
        numero += 1


def ler_detalhes(con, cliente: pncp.Cliente, dia: str, maximo_de_compras: int, resumo: Resumo,
                 agora: Callable[[], str] = db.agora_iso) -> None:
    """A segunda leitura: os itens de cada compra do dia que ainda não tem detalhe, até o teto de compras da rodada."""
    for id_compra in compras_sem_detalhe(con, dia, maximo_de_compras):
        itens: list[dict] = []
        numero = 1
        while True:
            pagina = cliente.ler_url(montar_url_itens_da_compra(id_compra, numero), numero, f"itens da compra {id_compra}")
            itens += _resultados_da_pagina(pagina)
            if numero >= pagina.total_paginas:
                break
            numero += 1
        aplicar_detalhes(con, id_compra, itens, agora())
        resumo.compras_com_detalhe += 1


def carregar_dia(con, dia: str, *, maximo_de_compras: int = 0, cliente: pncp.Cliente | None = None) -> Resumo:
    """Lê o dia inteiro e, com maximo_de_compras maior que zero, os detalhes de até esse número de compras. Para no primeiro
    FonteFora (429, 5xx, queda) com o que já gravou e diz o motivo no Resumo."""
    cliente = cliente or cliente_de_uma_tentativa()
    resumo = Resumo(dia=dia)
    try:
        ler_resultados_do_dia(con, cliente, dia, resumo)
        if maximo_de_compras > 0:
            ler_detalhes(con, cliente, dia, maximo_de_compras, resumo)
    except pncp.FonteFora as erro:
        resumo.parou_por = str(erro)
    resumo.pedidos = cliente.pedidos
    return resumo


def contar(con, dia: str) -> dict:
    """O que a tabela tem do dia: linhas, as com preço, as com detalhe, as com código do catálogo, as de Minas."""
    linha = con.execute(
        f"SELECT COUNT(*), COUNT(preco_unitario_homologado), COUNT(detalhes_lidos_em), "
        f"COUNT(codigo_do_item_no_catalogo_federal), COUNT(*) FILTER (WHERE uf_do_orgao = 'MG'), "
        f"COUNT(DISTINCT id_da_compra_no_portal), COUNT(*) FILTER (WHERE uf_do_orgao = 'MG' AND detalhes_lidos_em IS NOT NULL) "
        f"FROM {TABELA} WHERE resultado_em = %s", (dia,)).fetchone()
    nomes = ("linhas", "com_preco_unitario", "com_detalhe_lido", "com_codigo_do_catalogo", "de_minas", "compras", "de_minas_com_detalhe")
    return dict(zip(nomes, (int(x) for x in linha), strict=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.itens_homologados_do_pncp", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    p1 = sub.add_parser("carregar", help="lê um dia dos resultados e, com --detalhes, os itens das compras")
    p2 = sub.add_parser("contar", help="conta o que a tabela tem de um dia")
    for p in (p1, p2):
        p.add_argument("--dia", required=True, help="AAAA-MM-DD")
        p.add_argument("--banco", required=True, help="a URL do banco (o local, nunca o do ar)")
        p.add_argument("--instancia", default="venda", choices=("venda", "partido", "compras"))
    p1.add_argument("--detalhes", type=int, default=0, help="até quantas compras ganham a segunda leitura nesta rodada")
    args = parser.parse_args(argv)
    con = db.conectar(args.instancia, args.banco)
    try:
        if args.comando == "carregar":
            print(carregar_dia(con, args.dia, maximo_de_compras=args.detalhes).dito())
        print(json.dumps(contar(con, args.dia), ensure_ascii=False))
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
