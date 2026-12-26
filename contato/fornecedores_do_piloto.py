"""A leitura da aba de fornecedores do piloto de compras: as empresas que já venderam para a prefeitura, com os contratos de cada uma
(item 4.3 do cartão "Pesquisa de preços", pacote fornecedores-de-contagem, 20/12/2026, parte 1).

Para que serve: ter um cadastro único das empresas, com os contratos públicos que cada uma tem com a prefeitura.
O que consome: as tabelas contrato_do_cliente e copia_do_contrato_do_cliente (a cópia da noite, contato/compras_contratos.py) e o login.
Quem usa: o servidor que faz a cotação (item 4.4) e a guarda dos dados do vencedor (item 11.4).
Como se prova: tests/test_fornecedores_do_piloto.py, e no ar contratos + fora + copias do resumo igual ao total de contrato_do_cliente.

Entrada: o número do usuário logado, o texto da busca (nome da empresa ou pedaço do CNPJ, opcional), a ordem (nome, valor ou
contratos) e a página (25 empresas por página).
Processamento, em quatro passos:
1- Confere que o usuário existe. Todo usuário logado vê todos os contratos públicos de todas as empresas (decisão 1088, 18/12/2026:
   "Quem vê o que na aba de fornecedores pode ser a opção A."). Quem é de secretaria e quem é do setor central recebem a mesma lista.
2- Lê a tabela contrato_do_cliente, sem os contratos absorvidos como cópia de outro, e fica com os que têm fornecedor_cnpj de 14
   dígitos. O contrato sem CNPJ de empresa fica fora da lista e entra só na contagem `fora`. O CPF que vem escrito no nome do
   microempreendedor sai do nome, na leitura e na busca, e o CPF escrito no objeto sai como "[CPF oculto]".
3- Agrupa por CNPJ: uma linha por empresa, com o nome mais usado nos contratos, quantos contratos, a soma dos valores e o dia do
   último contrato assinado.
4- Para as empresas da página, lê os contratos (objeto, secretaria, valor, datas, situação e o link da fonte).
Saída: {"atualizado_em" (a hora da última cópia boa dos contratos, ou nulo), "resumo" (empresas, contratos, valor, fora e copias), "total" (empresas que bateram com a busca), "pagina",
"paginas", "empresas": [...]}. Só lê: nenhuma linha é gravada, e nada aqui chama modelo de IA.

Quando a cópia da noite falha, a tabela fica como estava, porque a cópia grava tudo ou nada: a aba responde com os contratos da última
cópia boa, com a data dela na página, e o contrato novo aparece na próxima que terminar.

A parte 2 do item (Decisão 205, 23/12/2026): empresa() devolve o nome da empresa e os órgãos que a lista daqui já mostra, para a tela pedir
os contratos dela em outros órgãos, que moram no banco da captação (contato/contratos_da_empresa.py).
"""
from __future__ import annotations

import json
import re
from typing import Any

from contato import acesso_do_piloto, busca_do_piloto, compras_contratos, db
from contato.cpf_no_texto import NOME_LIMPO, nomes_limpos, sem_cpf

POR_PAGINA = 25
ORDENS = ("nome", "valor", "contratos")
TAMANHO_MAXIMO_DA_BUSCA = 80
CNPJ_DE_EMPRESA = "^[0-9]{14}$"

_BASE = "k.absorvido_por_fonte IS NULL AND k.fornecedor_cnpj ~ '" + CNPJ_DE_EMPRESA + "'"
# O nome da empresa sem o CPF do dono (contato/cpf_no_texto.py).
_NOME = NOME_LIMPO
_NOME_MAIS_USADO = f"mode() WITHIN GROUP (ORDER BY {_NOME})"
_ORDEM = {"nome": f"lower({_NOME_MAIS_USADO}), k.fornecedor_cnpj",
          "valor": f"COALESCE(sum(k.valor), 0) DESC, lower({_NOME_MAIS_USADO}), k.fornecedor_cnpj",
          "contratos": f"count(*) DESC, lower({_NOME_MAIS_USADO}), k.fornecedor_cnpj"}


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
    """Uma página das empresas, com os contratos de cada uma, igual para todo usuário do cadastro. Só lê."""
    texto, ordem, pagina = conferir(q, ordem, pagina)
    if acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    # o cadastro inteiro, para o nome da secretaria sair igual para todo usuário
    secretarias = [{"nome": s["nome"], "apelidos": json.loads(s["apelidos"] or "[]")}
                   for s in con.execute("SELECT nome, apelidos FROM secretaria ORDER BY nome").fetchall()]
    parametros: dict[str, Any] = {"nomes_limpos": nomes_limpos(con)}
    r = con.execute(
        f"SELECT count(DISTINCT k.fornecedor_cnpj) FILTER (WHERE {_BASE}) AS empresas, count(*) FILTER (WHERE {_BASE}) AS contratos, "
        f"COALESCE(sum(k.valor) FILTER (WHERE {_BASE}), 0) AS valor, count(*) FILTER (WHERE k.absorvido_por_fonte IS NOT NULL) AS copias, "
        "count(*) AS linhas FROM contrato_do_cliente k").fetchone()
    resumo = {"empresas": int(r["empresas"]), "contratos": int(r["contratos"]), "valor": float(r["valor"]),
              "fora": int(r["linhas"]) - int(r["copias"]) - int(r["contratos"]), "copias": int(r["copias"])}

    tem = ""   # a empresa entra quando algum contrato dela casa com o texto (nome em qualquer forma, ou pedaço do CNPJ)
    if texto:
        digitos = re.sub(r"\D", "", texto)
        casa = f"{busca_do_piloto._plano(_NOME)} LIKE %(p)s ESCAPE '\\'"
        parametros["p"] = busca_do_piloto._padrao(texto)
        if len(digitos) >= 4:
            casa += " OR k.fornecedor_cnpj LIKE %(d)s"
            parametros["d"] = f"%{digitos}%"
        tem = f" HAVING bool_or({casa})"
    if texto:
        total = int(con.execute(f"SELECT count(*) AS n FROM (SELECT 1 FROM contrato_do_cliente k WHERE {_BASE} "
                                f"GROUP BY k.fornecedor_cnpj{tem}) e", parametros).fetchone()["n"])
    else:
        total = resumo["empresas"]
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(pagina, paginas)
    linhas = con.execute(
        f"SELECT k.fornecedor_cnpj AS cnpj, {_NOME_MAIS_USADO} AS nome, count(*) AS contratos, "
        "COALESCE(sum(k.valor), 0) AS valor, max(k.assinada_em) AS ultimo "
        f"FROM contrato_do_cliente k WHERE {_BASE} GROUP BY k.fornecedor_cnpj{tem} ORDER BY {_ORDEM[ordem]} "
        "LIMIT %(limite)s OFFSET %(depois)s",
        {**parametros, "limite": POR_PAGINA, "depois": (pagina - 1) * POR_PAGINA}).fetchall()
    empresas = [{"cnpj": l["cnpj"], "nome": " ".join((l["nome"] or "").split()) or "(sem nome)", "contratos": int(l["contratos"]),
                 "valor": float(l["valor"]), "ultimo": l["ultimo"], "itens": []} for l in linhas]
    por_cnpj = {e["cnpj"]: e for e in empresas}
    if por_cnpj:
        contratos = con.execute(
            "SELECT k.fornecedor_cnpj, k.fonte, k.chave_origem, k.objeto, k.secretaria, k.valor, k.assinada_em, k.vigencia_fim, "
            "k.fim_da_vigencia_corrigido, k.situacao, k.cancelada, k.rescindido, k.rescindido_em, k.aditivos, "
            "(SELECT string_agg(c.link, ' | ' ORDER BY c.fonte, c.chave_origem) FROM copia_do_contrato_do_cliente c "
            " WHERE c.contrato_fonte = k.fonte AND c.contrato_chave = k.chave_origem AND c.link IS NOT NULL) AS links "
            f"FROM contrato_do_cliente k WHERE {_BASE} AND k.fornecedor_cnpj = ANY(%(cnpjs)s::text[]) "
            "ORDER BY k.fornecedor_cnpj, k.assinada_em DESC NULLS LAST, k.fonte, k.chave_origem",
            {"cnpjs": list(por_cnpj)}).fetchall()
        for c in contratos:
            por_cnpj[c["fornecedor_cnpj"]]["itens"].append({
                "numero": c["chave_origem"], "fonte": c["fonte"], "objeto": sem_cpf(c["objeto"] or "(sem objeto)"),
                "secretaria": busca_do_piloto._nome_no_cadastro(" ".join((c["secretaria"] or "").split()) or None, secretarias),
                "valor": c["valor"], "assinado_em": c["assinada_em"],
                "vigencia_fim": c["fim_da_vigencia_corrigido"] or c["vigencia_fim"], "situacao": c["situacao"],
                "cancelada": bool(c["cancelada"]), "rescindido": bool(c["rescindido"]), "rescindido_em": c["rescindido_em"], "aditivos": c["aditivos"],
                "link": _primeiro_link(c["links"])})
    return {"atualizado_em": compras_contratos.ultima_copia(con), "resumo": resumo, "total": total, "pagina": pagina, "paginas": paginas, "empresas": empresas}


def empresa(con: db.Conexao, usuario_id: int, cnpj: Any, ibge: str) -> dict:
    """O que a tela precisa para pedir os contratos da empresa em outros órgãos: o nome e os órgãos que ficam fora do pedido, porque os
    contratos deles já estão na lista daqui. Só responde por empresa que está na aba. Só lê."""
    if not isinstance(cnpj, str) or not re.fullmatch(CNPJ_DE_EMPRESA, cnpj):
        raise PedidoInvalido("cnpj tem de ser um texto de 14 dígitos")
    if acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    linha = con.execute(f"SELECT {_NOME_MAIS_USADO} AS nome, count(*) AS contratos FROM contrato_do_cliente k "
                        f"WHERE {_BASE} AND k.fornecedor_cnpj = %(cnpj)s", {"cnpj": cnpj, "nomes_limpos": nomes_limpos(con)}).fetchone()
    if not linha["contratos"]:
        return {"achou": False}
    orgaos = [o["cnpj"] for o in con.execute(
        "SELECT DISTINCT cnpj_orgao AS cnpj FROM contrato_do_cliente WHERE cnpj_orgao ~ '^[0-9]{14}$' "
        "UNION SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido' ORDER BY 1").fetchall()]
    return {"achou": True, "cnpj": cnpj, "nome": " ".join((linha["nome"] or "").split()) or "(sem nome)", "orgaos": orgaos, "ibge": ibge}
