"""A busca geral do piloto de compras (item 12 do cartão do sistema 1), 18/12/2026.

Entrada: o número do usuário que está logado e o texto digitado (de 2 a 80 caracteres).
Processamento, em três passos:
1- Dentro de `acesso_do_piloto.visao_do_usuario` (papel compras_acesso, com a regra de acesso por linha), lê as secretarias que
   esse usuário enxerga: todas para o setor central, só a dele para quem é de secretaria. Esse é o único lugar onde a permissão
   é decidida, e ela vem do banco, não da tela.
2- Procura o texto, sem acento e sem maiúscula, em três lugares: o plano anual (descrição do item, secretaria e número do plano),
   as compras publicadas (objeto, número da compra com o ano, processo, número no portal e unidade) e os contratos (objeto,
   fornecedor, CNPJ do fornecedor, secretaria e chave). Cada busca leva dentro do WHERE a lista de secretarias do passo 1, então
   linha de outra secretaria nem sai do banco. O setor central não leva a lista e acha tudo, inclusive o que ainda não tem
   secretaria.
3- A secretaria de cada coisa vem de onde o banco a guarda: o plano usa a secretaria lida do PDF (secretaria_do_item_do_plano),
   a compra usa a unidade que a publicou ou a ligação certa a uma linha do plano daquela secretaria, e o contrato usa o nome de
   secretaria da cópia noturna. Nome que o cadastro não reconhece (nem pelos apelidos) não pertence a nenhuma secretaria, e por
   isso só o setor central o vê.
Saída: {"termo", "grupos": [{"tipo", "rotulo", "total", "itens": [...]}]}, com até `LIMITE_POR_GRUPO` itens em cada grupo e o
total real de cada um. Nada aqui chama modelo de IA, e nada conhece a cidade: o órgão é dado das tabelas.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from contato import acesso_do_piloto, db, plano_pdf

LIMITE_POR_GRUPO = 25
TAMANHO_MINIMO = 2
TAMANHO_MAXIMO = 80
NUMERO_E_ANO = "c.numero_da_compra || '/' || c.ano_da_compra::text"
ROTULOS = {"plano": "Plano anual", "compra": "Compras publicadas", "contrato": "Contratos"}
_COM_ACENTO = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç"
_SEM_ACENTO = "aaaaaeeeeiiiiooooouuuuc" * 2


def chave_do_item(id_pca: str, numero_item: int) -> str:
    """O endereço curto de uma linha do plano no painel (/plano-anual/<chave>): oito caracteres do identificador do plano, que tem
    barra e não cabe na URL, e o número do item. Quem a escreve é esta função e quem a lê é o painel (contato/painel_do_plano.py)."""
    return f"{hashlib.sha1(id_pca.encode()).hexdigest()[:8]}-{int(numero_item)}"


class TermoInvalido(ValueError):
    """O texto da busca é curto ou longo demais."""


def _plano(coluna: str) -> str:
    """A coluna sem acento e em minúscula, para comparar com o texto já limpo."""
    return f"lower(translate(COALESCE({coluna}, ''), '{_COM_ACENTO}', '{_SEM_ACENTO}'))"


def limpar(texto: Any) -> str:
    termo = " ".join(texto.split()) if isinstance(texto, str) else ""
    if not TAMANHO_MINIMO <= len(termo) <= TAMANHO_MAXIMO:
        raise TermoInvalido(f"o texto da busca tem de ter de {TAMANHO_MINIMO} a {TAMANHO_MAXIMO} caracteres")
    return termo


def _padrao(termo: str) -> str:
    chao = termo.translate(str.maketrans(_COM_ACENTO, _SEM_ACENTO)).lower()
    return "%" + re.sub(r"([\\%_])", r"\\\1", chao) + "%"


def secretarias_visiveis(con: db.Conexao, usuario_id: int) -> tuple[bool, list[dict]]:
    quem = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if quem is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        lista = [dict(l) for l in v.execute("SELECT id, slug, nome, apelidos FROM secretaria ORDER BY nome").fetchall()]
    return quem.papel == "central", [{"id": int(s["id"]), "slug": s["slug"], "nome": s["nome"],
                                      "apelidos": json.loads(s["apelidos"] or "[]")} for s in lista]


def _nomes_da_secretaria(nomes: list[str | None], secretarias: list[dict]) -> list[str]:
    """Os textos de `nomes` (unidade da compra ou secretaria do contrato) que o cadastro reconhece como alguma destas secretarias."""
    return sorted({n for n in nomes if n and plano_pdf.no_cadastro(n, secretarias) is not None})


def _nome_no_cadastro(texto: str | None, secretarias: list[dict]) -> str | None:
    """O nome de cadastro da secretaria a que o texto se refere, ou o próprio texto quando o cadastro não o reconhece."""
    achada = plano_pdf.no_cadastro(texto, secretarias) if texto else None
    return achada["nome"] if achada is not None else texto


def _ids_pelo_nome(termo: str, secretarias: list[dict]) -> list[int]:
    """As secretarias cujo nome ou apelido tem o texto buscado, para achar o plano pela secretaria sem juntar com a tabela dela."""
    alvo = plano_pdf.normalizar(termo)
    return [s["id"] for s in secretarias if alvo and any(alvo in plano_pdf.normalizar(n) for n in [s["nome"], *s["apelidos"]])]


def _grupo(tipo: str, linhas: list[dict], itens: list[dict]) -> dict:
    return {"tipo": tipo, "rotulo": ROTULOS[tipo], "total": int(linhas[0]["total"]) if linhas else 0, "itens": itens}


def buscar(con: db.Conexao, usuario_id: int, texto: Any, limite: int = LIMITE_POR_GRUPO) -> dict:
    termo = limpar(texto)
    central, secretarias = secretarias_visiveis(con, usuario_id)
    por_id = {s["id"]: s for s in secretarias}
    ids = sorted(por_id)
    padrao = _padrao(termo)
    digitos = re.sub(r"\D", "", termo)
    parametros: dict[str, Any] = {"p": padrao, "ids": ids, "limite": limite, "do_nome": _ids_pelo_nome(termo, secretarias)}

    # --- plano anual
    onde = (f"({_plano('i.descricao')} LIKE %(p)s ESCAPE '\\' OR {_plano('i.id_pca')} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano('i.categoria')} LIKE %(p)s ESCAPE '\\' OR {_plano('i.classe_nome')} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano('s.nome_lido')} LIKE %(p)s ESCAPE '\\' OR s.secretaria_id = ANY(%(do_nome)s::int[]))")
    visivel = "" if central else " AND s.secretaria_id = ANY(%(ids)s::int[])"
    plano = [dict(l) for l in con.execute(
        "SELECT i.id_pca, i.numero_item, i.descricao, i.valor_total, i.data_desejada, s.secretaria_id, s.nome_lido, "
        "count(*) OVER () AS total FROM item_do_plano_anual i "
        "LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item "
        f"WHERE i.retirado_em IS NULL AND {onde}{visivel} "
        "ORDER BY i.valor_total DESC NULLS LAST, i.id_pca, i.numero_item LIMIT %(limite)s", parametros).fetchall()]

    # --- compras publicadas
    unidades = [l["unidade"] for l in con.execute("SELECT DISTINCT unidade FROM compra_publicada_do_orgao").fetchall()]
    parametros["unidades"] = _nomes_da_secretaria(unidades, secretarias)
    onde = (f"({_plano('c.objeto')} LIKE %(p)s ESCAPE '\\' OR {_plano('c.numero_da_compra')} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano(NUMERO_E_ANO)} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano('c.processo')} LIKE %(p)s ESCAPE '\\' OR {_plano('c.chave_origem')} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano('c.unidade')} LIKE %(p)s ESCAPE '\\')")
    visivel = "" if central else (
        " AND (c.unidade = ANY(%(unidades)s::text[]) OR c.chave_origem IN ("
        "SELECT l.chave_alvo FROM ligacao_do_plano_anual l JOIN secretaria_do_item_do_plano s "
        "ON s.id_pca = l.id_pca AND s.numero_item = l.numero_item "
        "WHERE l.tipo_alvo = 'compra' AND l.situacao = 'certa' AND s.secretaria_id = ANY(%(ids)s::int[])))")
    compras = [dict(l) for l in con.execute(
        "SELECT c.chave_origem, c.objeto, c.numero_da_compra, c.ano_da_compra, c.processo, c.unidade, c.modalidade_nome, "
        "c.valor_estimado, c.valor_final, c.situacao, c.publicada_em, c.link_do_portal, count(*) OVER () AS total "
        f"FROM compra_publicada_do_orgao c WHERE {onde}{visivel} "
        "ORDER BY c.publicada_em DESC NULLS LAST, c.chave_origem LIMIT %(limite)s", parametros).fetchall()]

    # --- contratos
    nomes = [l["secretaria"] for l in con.execute("SELECT DISTINCT secretaria FROM contrato_do_cliente_sem_duplicado").fetchall()]
    parametros["nomes"] = _nomes_da_secretaria(nomes, secretarias)
    parametros["d"] = f"%{digitos}%"
    onde = (f"({_plano('k.objeto')} LIKE %(p)s ESCAPE '\\' OR {_plano('k.fornecedor')} LIKE %(p)s ESCAPE '\\' "
            f"OR {_plano('k.secretaria')} LIKE %(p)s ESCAPE '\\' OR {_plano('k.chave_origem')} LIKE %(p)s ESCAPE '\\'"
            + (" OR regexp_replace(COALESCE(k.fornecedor_cnpj, ''), '[^0-9]', '', 'g') LIKE %(d)s" if len(digitos) >= 4 else "") + ")")
    visivel = "" if central else " AND k.secretaria = ANY(%(nomes)s::text[])"
    contratos = [dict(l) for l in con.execute(
        "SELECT k.fonte, k.chave_origem, k.objeto, k.valor, k.fornecedor, k.fornecedor_cnpj, k.secretaria, k.assinada_em, "
        "k.vigencia_fim, k.situacao, k.links, count(*) OVER () AS total "
        f"FROM contrato_do_cliente_sem_duplicado k WHERE {onde}{visivel} "
        "ORDER BY k.assinada_em DESC NULLS LAST, k.fonte, k.chave_origem LIMIT %(limite)s", parametros).fetchall()]

    itens_plano = [{"tipo": "plano", "titulo": l["descricao"] or "(sem descrição)", "secretaria": _nome_do_plano(l, por_id),
                    "valor": l["valor_total"], "numero": f"{l['id_pca']}, item {l['numero_item']}", "data": l["data_desejada"],
                    "link": None, "painel": chave_do_item(l["id_pca"], l["numero_item"])} for l in plano]
    itens_compra = [{"tipo": "compra", "titulo": l["objeto"] or "(sem objeto)",
                     "secretaria": _nome_no_cadastro(l["unidade"], secretarias),
                     "valor": l["valor_final"] if l["valor_final"] is not None else l["valor_estimado"],
                     "numero": _numero_da_compra(l), "modalidade": l["modalidade_nome"], "situacao": l["situacao"],
                     "data": l["publicada_em"], "link": _so_http(l["link_do_portal"])} for l in compras]
    itens_contrato = [{"tipo": "contrato", "titulo": l["objeto"] or "(sem objeto)",
                       "secretaria": _nome_no_cadastro(l["secretaria"], secretarias),
                       "valor": l["valor"], "numero": l["chave_origem"], "fornecedor": l["fornecedor"],
                       "fornecedor_cnpj": l["fornecedor_cnpj"], "situacao": l["situacao"], "data": l["assinada_em"],
                       "vigencia_fim": l["vigencia_fim"], "link": _primeiro_link(l["links"])} for l in contratos]
    return {"termo": termo, "central": central,
            "grupos": [_grupo("plano", plano, itens_plano), _grupo("compra", compras, itens_compra),
                       _grupo("contrato", contratos, itens_contrato)]}


def _nome_do_plano(linha: dict, por_id: dict[int, dict]) -> str | None:
    if linha["secretaria_id"] is not None and linha["secretaria_id"] in por_id:
        return por_id[linha["secretaria_id"]]["nome"]
    return None


def _numero_da_compra(l: dict) -> str:
    numero = l["numero_da_compra"] or l["chave_origem"]
    return f"{numero}/{l['ano_da_compra']}" if l["numero_da_compra"] and l["ano_da_compra"] else str(numero)


def _so_http(url: Any) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def _primeiro_link(links: Any) -> str | None:
    for parte in str(links or "").split(" | "):
        if _so_http(parte.strip()):
            return parte.strip()
    return None
