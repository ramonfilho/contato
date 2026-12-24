"""A leitura de cópia do banco do piloto de compras para o Mac (18/12/2026), só leitura.

Para que serve: o Mac não pode ler o portal federal (regra 18 da seção 9 do ESTADO_PILOTO_COMPRAS.md) e não abre o banco da nuvem. Para medir a
ligação do plano com dados reais, ele pede à função do banco, em páginas, o que o piloto já guardou.

Entrada: o nome de um conjunto (CONJUNTOS), o cursor da página anterior (`depois_de`, a chave da última linha) e o tamanho da página.
Processamento: uma transação SOMENTE LEITURA (SET TRANSACTION READ ONLY) com um SELECT de colunas escritas à mão, uma lista fechada por conjunto, paginado
pela chave primária. Nenhum SQL vem de fora. Nenhuma tabela de usuário, senha, sessão, convite ou chamada de IA está na lista.
Saída: {"conjunto", "linhas": [...], "proxima": a chave da última linha, ou None quando acabou}.

O que NÃO sai: usuario, processo, prefeitura, setor, sistema, secretaria (cadastro de acesso), chamada_de_ia e registro_de_prova_da_ligacao. O fornecedor de um
contrato só sai quando o documento dele tem 14 dígitos (CNPJ). Documento de 11 dígitos (CPF de pessoa física) vira nulo, junto com o nome. O piloto não
guarda o texto dos editais: só a citação da linha do plano (até 400 caracteres) e o título do arquivo, que é o que sai (regra 7 da seção 9)."""
from __future__ import annotations

import contextlib
import hashlib
import json
from typing import Any

from contato import db
from contato.cpf_no_texto import nome_sem_cpf, sem_cpf

LIMITE_MAXIMO = 500
LIMITE_PADRAO = 200
BYTES_MAXIMOS_DA_RESPOSTA = 3_500_000  # a Lambda devolve até 6 MB: a página corta antes e devolve o cursor da última linha que coube

_FORNECEDOR_14 = "length(regexp_replace(coalesce(fornecedor_cnpj, ''), '[^0-9]', '', 'g')) = 14"

# conjunto: (colunas ou expressões do SELECT, FROM, chave de ordem e de cursor como [(expressão, tipo do parâmetro)])
CONJUNTOS: dict[str, dict[str, Any]] = {
    "planos": {
        "colunas": "id_pca, cnpj_orgao, ano, unidade_codigo, unidade, publicado_em, atualizado_no_portal_em, total_de_itens, valor_total, lido_em, conferido_em",
        "de": "plano_anual_de_contratacoes", "chave": [("id_pca", "text")],
    },
    "itens_do_plano": {
        "colunas": "i.id_pca, i.numero_item, i.cnpj_orgao, i.ano, i.unidade_requisitante, i.descricao, i.codigo_item, i.categoria, i.classe_codigo, "
                   "i.classe_nome, i.grupo_contratacao, i.grupo_contratacao_codigo, i.quantidade, i.unidade_de_fornecimento, i.valor_unitario, "
                   "i.valor_total, i.data_desejada, i.incluido_em, i.atualizado_no_portal_em, i.lido_em, i.retirado_em, "
                   "s.nome_lido AS secretaria_lida, s.origem AS secretaria_origem, s.como AS secretaria_como",
        "de": "item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item",
        "chave": [("i.id_pca", "text"), ("i.numero_item", "integer")],
    },
    "compras": {
        "colunas": "chave_origem, cnpj_orgao, orgao, unidade_codigo, unidade, ano_da_compra, numero_da_compra, processo, modalidade, modalidade_nome, "
                   "modo_disputa, amparo_legal, registro_preco, objeto, valor_estimado, valor_final, situacao, cancelada, publicada_em, "
                   "atualizada_no_portal_em, link_do_portal, link_do_sistema_de_origem, lido_em, atualizado_em",
        "de": "compra_publicada_do_orgao", "chave": [("chave_origem", "text")],
    },
    "leituras_de_documentos": {
        "colunas": "chave_compra, atualizada_no_portal_em, arquivos_na_lista, lista_lida_em, lista_motivo, situacao",
        "de": "leitura_de_documentos_da_compra", "chave": [("chave_compra", "text")],
    },
    "documentos": {
        "colunas": "chave_compra, sequencial_documento, tipo_id, tipo_nome, titulo, tamanho_bytes, impressao_digital, situacao, motivo, lido_em",
        "de": "documento_da_compra", "chave": [("chave_compra", "text"), ("sequencial_documento", "integer")],
    },
    "citacoes": {
        "colunas": "chave_compra, sequencial_documento, ordem, id_pca, ano_do_plano, itens, grupo_codigo, classe_codigo, linha, vigente, lida_em",
        "de": "referencia_ao_plano_na_compra",
        "chave": [("chave_compra", "text"), ("sequencial_documento", "integer"), ("ordem", "integer")],
    },
    "contratos": {
        "colunas": "fonte, chave_origem, cnpj_orgao, orgao, secretaria_codigo, secretaria, objeto, valor, chave_da_compra, "
                   f"CASE WHEN {_FORNECEDOR_14} THEN fornecedor_cnpj END AS fornecedor_cnpj, CASE WHEN {_FORNECEDOR_14} THEN fornecedor END AS fornecedor, "
                   "assinada_em, vigencia_inicio, vigencia_fim, fim_da_vigencia_corrigido, aditivos, rescindido, rescindido_em, tipo, situacao, "
                   "cancelada, absorvido_por_fonte, absorvido_por_chave, copiado_em, atualizado_em",
        "de": "contrato_do_cliente", "chave": [("fonte", "text"), ("chave_origem", "text")],
    },
    "pagamentos_a_credor": {  # 23/12/2026: compara mês a mês o que o banco guardou com o portal da prefeitura
        "colunas": "ano, mes, credor, pagamentos, valor_centavos, naps, lido_em",
        "de": "pagamento_a_credor", "chave": [("ano", "integer"), ("mes", "integer"), ("credor", "text")],
    },
}


class PedidoInvalido(ValueError):
    pass


@contextlib.contextmanager
def transacao_so_leitura(con: db.Conexao):
    """Abre uma transação em que qualquer escrita falha no próprio banco (ReadOnlySqlTransaction)."""
    with con.transaction():
        con.execute("SET TRANSACTION READ ONLY")
        yield


def _cursor(conjunto: str, depois_de: Any) -> list[Any] | None:
    chave = CONJUNTOS[conjunto]["chave"]
    if depois_de is None:
        return None
    if not isinstance(depois_de, list) or len(depois_de) != len(chave):
        raise PedidoInvalido(f"depois_de tem de ser uma lista de {len(chave)} valores, a chave da ultima linha lida")
    for valor, (_, tipo) in zip(depois_de, chave):
        if tipo == "integer" and (isinstance(valor, bool) or not isinstance(valor, int)):
            raise PedidoInvalido("depois_de tem um valor que deveria ser inteiro")
        if tipo == "text" and not isinstance(valor, str):
            raise PedidoInvalido("depois_de tem um valor que deveria ser texto")
    return depois_de


def _cnpj(cnpj: Any) -> str | None:
    if cnpj is None:
        return None
    if not isinstance(cnpj, str) or not (cnpj.isdigit() and len(cnpj) == 14):
        raise PedidoInvalido("cnpj tem de ter 14 digitos")
    return cnpj


CREDORES = "pagamentos_a_credor"
_MARCA_DO_CREDOR = "md5:"


def _marca_do_credor(credor: str) -> str:
    """O nome com CPF não sai nem no cursor: no lugar dele vai a impressão digital do nome como o portal o escreveu."""
    return _MARCA_DO_CREDOR + hashlib.md5(credor.encode(), usedforsecurity=False).hexdigest()


def _credor_do_cursor(con: db.Conexao, marca: list[Any]) -> list[Any]:
    if not marca[2].startswith(_MARCA_DO_CREDOR):
        return marca
    linha = con.execute("SELECT credor FROM pagamento_a_credor WHERE ano = %s AND mes = %s AND md5(credor) = %s",
                        (marca[0], marca[1], marca[2].removeprefix(_MARCA_DO_CREDOR))).fetchone()
    if linha is None:
        raise PedidoInvalido("depois_de aponta um credor que nao esta nesse mes")
    return [marca[0], marca[1], linha["credor"]]


def pagina(con: db.Conexao, conjunto: str, depois_de: Any = None, limite: Any = LIMITE_PADRAO, cnpj: Any = None) -> dict:
    """Uma página do conjunto, em ordem de chave. `cnpj` filtra pelo órgão nos conjuntos que têm essa coluna."""
    if conjunto not in CONJUNTOS:
        raise PedidoInvalido(f"conjunto desconhecido: {conjunto!r}. Os que existem: {sorted(CONJUNTOS)}")
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    marca, orgao = _cursor(conjunto, depois_de), _cnpj(cnpj)
    if conjunto == CREDORES and marca is not None:
        marca = _credor_do_cursor(con, marca)
    definicao = CONJUNTOS[conjunto]
    chave = definicao["chave"]
    prefixo = "i." if conjunto == "itens_do_plano" else ""
    ordem = ", ".join(c for c, _ in chave)
    condicoes, params = [], []
    if marca is not None:
        condicoes.append("(" + ", ".join(c for c, _ in chave) + ") > (" + ", ".join(f"%s::{t}" for _, t in chave) + ")")
        params += marca
    if orgao is not None and conjunto not in ("documentos", "leituras_de_documentos", "citacoes", "pagamentos_a_credor"):
        condicoes.append(f"{prefixo}cnpj_orgao = %s")
        params.append(orgao)
    onde = (" WHERE " + " AND ".join(condicoes)) if condicoes else ""
    sql = f"SELECT {definicao['colunas']} FROM {definicao['de']}{onde} ORDER BY {ordem} LIMIT %s"
    with transacao_so_leitura(con):
        linhas = con.execute(sql, (*params, limite + 1)).fetchall()
    saida: list[dict] = []
    tamanho = 0
    for linha in linhas[:limite]:
        registro = {nome: (list(linha[nome]) if isinstance(linha[nome], (list, tuple)) else linha[nome]) for nome in linha.keys()}
        for campo, limpa in (("objeto", sem_cpf), ("fornecedor", nome_sem_cpf)):
            if campo in registro:
                registro[campo] = limpa(registro[campo])
        if conjunto == CREDORES and sem_cpf(registro["credor"]) != registro["credor"]:
            registro["chave_do_credor"] = _marca_do_credor(registro["credor"])   # dois nomes diferentes nunca viram uma linha só na conta
            registro["credor"] = sem_cpf(registro["credor"])
        tamanho += len(json.dumps(registro, default=str))
        if saida and tamanho > BYTES_MAXIMOS_DA_RESPOSTA:
            break
        saida.append(registro)
    acabou = len(saida) == len(linhas)
    nomes = [c.split(".")[-1] for c, _ in chave]
    return {"conjunto": conjunto, "linhas": saida, "proxima": None if acabou else [saida[-1].get("chave_do_credor", saida[-1][n]) if n == "credor" else saida[-1][n] for n in nomes]}
