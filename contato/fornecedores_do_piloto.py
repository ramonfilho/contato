"""A leitura da aba de fornecedores do piloto de compras: as empresas que já venderam para a prefeitura, com os contratos de cada uma
(item 4.3 do cartão "Pesquisa de preços", pacote fornecedores-de-contagem, 20/12/2026).

Entrada: o número do usuário logado, o texto da busca (nome da empresa ou pedaço do CNPJ, opcional), a ordem (nome, valor ou
contratos) e a página (25 empresas por página).
Processamento, em quatro passos:
1- Descobre o que o usuário pode ver com a mesma regra da busca geral (contato/busca_do_piloto.py): dentro de
   `acesso_do_piloto.visao_do_usuario` lê as secretarias dele (todas para o setor central, só a dele para quem é de secretaria).
2- Lê a tabela contrato_do_cliente, sem os contratos absorvidos como cópia de outro, e fica com os que têm fornecedor_cnpj de 14
   dígitos (CPF de pessoa física nunca entra). O setor central lê tudo. A secretaria lê só os contratos cujo nome de secretaria o
   cadastro reconhece como dela, e por isso o contrato sem secretaria ou com nome que o cadastro não reconhece só o central vê.
3- Agrupa por CNPJ: uma linha por empresa, com o nome mais usado nos contratos, quantos contratos, a soma dos valores e o dia do
   último contrato assinado. A soma e a contagem são só dos contratos que esse usuário vê.
4- Para as empresas da página, lê os contratos (objeto, secretaria, valor, datas, situação e o link da fonte).
Saída: {"central", "resumo" (empresas, contratos e valor do que o usuário vê), "total" (empresas que bateram com a busca), "pagina",
"paginas", "empresas": [...]}. Só lê: nenhuma linha é gravada, e nada aqui chama modelo de IA.

Fora desta peça (espera a tela com os dois bancos, item 0.1.13): os contratos da mesma empresa em outros órgãos, que moram no banco
da captação.
"""
from __future__ import annotations

import re
from typing import Any

from contato import busca_do_piloto, db

POR_PAGINA = 25
ORDENS = ("nome", "valor", "contratos")
TAMANHO_MAXIMO_DA_BUSCA = 80
CNPJ_DE_EMPRESA = "^[0-9]{14}$"

# Contratos de uma empresa que o usuário pode ver: a base, mais a regra da secretaria (vazia para o setor central).
_BASE = "k.absorvido_por_fonte IS NULL AND k.fornecedor_cnpj ~ '" + CNPJ_DE_EMPRESA + "'"
_VISIVEL_DA_SECRETARIA = " AND k.secretaria = ANY(%(nomes)s::text[])"
_ORDEM = {"nome": "lower(mode() WITHIN GROUP (ORDER BY k.fornecedor)), k.fornecedor_cnpj",
          "valor": "COALESCE(sum(k.valor), 0) DESC, lower(mode() WITHIN GROUP (ORDER BY k.fornecedor)), k.fornecedor_cnpj",
          "contratos": "count(*) DESC, lower(mode() WITHIN GROUP (ORDER BY k.fornecedor)), k.fornecedor_cnpj"}


class PedidoInvalido(ValueError):
    """O pedido veio fora da regra (ordem, página ou texto)."""


def conferir(q: Any, ordem: Any, pagina: Any) -> tuple[str, str, int]:
    texto = " ".join(q.split()) if isinstance(q, str) else ""
    if q is not None and not isinstance(q, str):
        raise PedidoInvalido("q tem de ser um texto")
    if len(texto) > TAMANHO_MAXIMO_DA_BUSCA:
        raise PedidoInvalido(f"q tem de ter até {TAMANHO_MAXIMO_DA_BUSCA} caracteres")
    if ordem is None:
        ordem = "nome"
    if ordem not in ORDENS:
        raise PedidoInvalido(f"ordem tem de ser uma entre {', '.join(ORDENS)}")
    if pagina is None:
        pagina = 1
    if isinstance(pagina, bool) or not isinstance(pagina, int) or not 1 <= pagina <= 100_000:
        raise PedidoInvalido("pagina tem de ser um inteiro a partir de 1")
    return texto, ordem, pagina


def _so_http(url: Any) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def _primeiro_link(links: Any) -> str | None:
    for parte in str(links or "").split(" | "):
        if _so_http(parte.strip()):
            return parte.strip()
    return None


def listar(con: db.Conexao, usuario_id: int, q: Any = None, ordem: Any = None, pagina: Any = None) -> dict:
    """Uma página das empresas que o usuário vê, com os contratos de cada uma. Só lê."""
    texto, ordem, pagina = conferir(q, ordem, pagina)
    # a mesma regra de visão da busca geral: uma só definição de quem vê qual secretaria
    central, secretarias = busca_do_piloto._secretarias_visiveis(con, usuario_id)
    parametros: dict[str, Any] = {}
    if central:
        visivel = ""
    else:
        nomes = [l["secretaria"] for l in con.execute(
            "SELECT DISTINCT secretaria FROM contrato_do_cliente WHERE absorvido_por_fonte IS NULL").fetchall()]
        parametros["nomes"] = busca_do_piloto._nomes_da_secretaria(nomes, secretarias)
        visivel = _VISIVEL_DA_SECRETARIA
    base = _BASE + visivel
    r = con.execute(
        f"SELECT count(DISTINCT k.fornecedor_cnpj) AS empresas, count(*) AS contratos, COALESCE(sum(k.valor), 0) AS valor "
        f"FROM contrato_do_cliente k WHERE {base}", parametros).fetchone()
    resumo = {"empresas": int(r["empresas"]), "contratos": int(r["contratos"]), "valor": float(r["valor"])}

    tem = ""   # a empresa entra quando algum contrato dela casa com o texto (nome em qualquer forma, ou pedaço do CNPJ)
    if texto:
        digitos = re.sub(r"\D", "", texto)
        casa = f"{busca_do_piloto._plano('k.fornecedor')} LIKE %(p)s ESCAPE '\\'"
        parametros["p"] = busca_do_piloto._padrao(texto)
        if len(digitos) >= 4:
            casa += " OR k.fornecedor_cnpj LIKE %(d)s"
            parametros["d"] = f"%{digitos}%"
        tem = f" HAVING bool_or({casa})"
    if texto:
        total = int(con.execute(f"SELECT count(*) AS n FROM (SELECT 1 FROM contrato_do_cliente k WHERE {base} "
                                f"GROUP BY k.fornecedor_cnpj{tem}) e", parametros).fetchone()["n"])
    else:
        total = resumo["empresas"]
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(pagina, paginas)
    linhas = con.execute(
        "SELECT k.fornecedor_cnpj AS cnpj, mode() WITHIN GROUP (ORDER BY k.fornecedor) AS nome, count(*) AS contratos, "
        "COALESCE(sum(k.valor), 0) AS valor, max(k.assinada_em) AS ultimo "
        f"FROM contrato_do_cliente k WHERE {base} GROUP BY k.fornecedor_cnpj{tem} ORDER BY {_ORDEM[ordem]} "
        "LIMIT %(limite)s OFFSET %(depois)s",
        {**parametros, "limite": POR_PAGINA, "depois": (pagina - 1) * POR_PAGINA}).fetchall()
    empresas = [{"cnpj": l["cnpj"], "nome": " ".join((l["nome"] or "").split()) or "(sem nome)", "contratos": int(l["contratos"]),
                 "valor": float(l["valor"]), "ultimo": l["ultimo"], "itens": []} for l in linhas]
    por_cnpj = {e["cnpj"]: e for e in empresas}
    if por_cnpj:
        contratos = con.execute(
            "SELECT k.fornecedor_cnpj, k.fonte, k.chave_origem, k.objeto, k.secretaria, k.valor, k.assinada_em, k.vigencia_fim, "
            "k.fim_da_vigencia_corrigido, k.situacao, k.cancelada, k.rescindido, k.aditivos, "
            "(SELECT string_agg(c.link, ' | ' ORDER BY c.fonte, c.chave_origem) FROM copia_do_contrato_do_cliente c "
            " WHERE c.contrato_fonte = k.fonte AND c.contrato_chave = k.chave_origem AND c.link IS NOT NULL) AS links "
            f"FROM contrato_do_cliente k WHERE {base} AND k.fornecedor_cnpj = ANY(%(cnpjs)s::text[]) "
            "ORDER BY k.fornecedor_cnpj, k.assinada_em DESC NULLS LAST, k.fonte, k.chave_origem",
            {**({"nomes": parametros["nomes"]} if "nomes" in parametros else {}), "cnpjs": list(por_cnpj)}).fetchall()
        for c in contratos:
            por_cnpj[c["fornecedor_cnpj"]]["itens"].append({
                "numero": c["chave_origem"], "fonte": c["fonte"], "objeto": c["objeto"] or "(sem objeto)",
                "secretaria": busca_do_piloto._nome_no_cadastro(" ".join((c["secretaria"] or "").split()) or None, secretarias),
                "valor": c["valor"], "assinado_em": c["assinada_em"],
                "vigencia_fim": c["fim_da_vigencia_corrigido"] or c["vigencia_fim"], "situacao": c["situacao"],
                "cancelada": bool(c["cancelada"]), "rescindido": bool(c["rescindido"]), "aditivos": c["aditivos"],
                "link": _primeiro_link(c["links"])})
    return {"central": central, "resumo": resumo, "total": total, "pagina": pagina, "paginas": paginas, "empresas": empresas}
