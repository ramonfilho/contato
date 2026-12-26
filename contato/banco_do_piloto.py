"""A gravação do plano anual e das compras de um órgão no banco do piloto de compras, 18/12/2026.

Entrada: uma conexão aberta no banco do piloto (db.Conexao) com a migração 0003 de contato/migracoes_compras/ aplicada, e os
resultados do leitor do plano anual (contato/plano_anual.py) e da cópia das compras (contato/compras_da_copia.py).
O que acontece:
1- plano: cada plano lido é comparado com os itens que o banco já tem para o mesmo idPcaPncp. Item que não existia
   entra e vira uma linha "novo" em mudanca_do_plano_anual. Item cujo conteúdo mudou (descrição, quantidade, valores,
   unidade requisitante, data desejada, classe) é atualizado e vira "alterado", com o antes e o depois em JSON. Item que
   o portal não traz mais ganha retirado_em e vira "retirado". Quando só a hora de atualização do portal mudou, a linha
   é atualizada sem histórico. A leitura repetida sem mudança grava 0 linhas e devolve sem_mudanca.
2- compras: cada compra entra pela chave número de controle, e só a linha nova ou mudada é escrita.
3- toda leitura do plano grava uma linha em leitura_do_portal_por_orgao com o total de itens que o portal disse ter e o total
   que o banco tem depois.
Tudo roda dentro de db.escrever, uma transação por plano e por pedido da cópia.
Saída: ResultadoDoPlano e, nas compras, um dicionário com as contagens.

Esta peça não abre o banco. As tabelas nascem na migração 0003 do banco do piloto, e a função do banco do piloto
(contato/lambdas/compras_banco.py) abre a conexão que estas funções recebem.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass

from contato import db, orgaos_do_cliente
from contato.codigo_html_no_texto import sem_codigo_html
from contato.plano_anual import PlanoLido

# O que, num item, conta como mudança. A hora de atualização do portal e a de inclusão ficam de fora.
CAMPOS_QUE_MUDAM = ("unidade_requisitante", "descricao", "codigo_item", "categoria", "classe_codigo", "classe_nome",
                    "grupo_contratacao", "quantidade", "unidade_de_fornecimento", "valor_unitario", "valor_total",
                    "data_desejada")
# O código do grupo (pacote 2, 18/12/2026) não está em CAMPOS_QUE_MUDAM: completar as 580 linhas já lidas não é mudança do órgão.
COLUNAS_ITEM = ("numero_item", *CAMPOS_QUE_MUDAM, "grupo_contratacao_codigo", "incluido_em", "atualizado_no_portal_em")
COLUNAS_COMPRA = ("chave_origem", "cnpj_orgao", "orgao", "unidade_codigo", "unidade", "ano_da_compra", "numero_da_compra",
                  "processo", "modalidade", "modalidade_nome", "modo_disputa", "amparo_legal", "registro_preco", "objeto",
                  "valor_estimado", "valor_final", "situacao", "cancelada", "publicada_em", "atualizada_no_portal_em",
                  "link_do_portal", "link_do_sistema_de_origem")


@dataclass
class ResultadoDoPlano:
    id_pca: str
    ano: int
    itens_lidos: int
    valor_total: float
    novos: int = 0
    alterados: int = 0
    retirados: int = 0
    completados: int = 0   # linha que só ganhou o código do grupo, sem mudar nada do que o órgão publicou

    @property
    def sem_mudanca(self) -> bool:
        return not (self.novos or self.alterados or self.retirados or self.completados)


def agora_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mudou(antes: dict, depois: dict) -> bool:
    return any(antes[c] != depois[c] for c in CAMPOS_QUE_MUDAM)


def gravar_plano(con: db.Conexao, plano: PlanoLido, agora: str | None = None) -> ResultadoDoPlano:
    """Grava um plano lido e registra o que mudou contra o que o banco já tinha."""
    agora = agora or agora_iso()
    cab = plano.cabecalho
    resultado = ResultadoDoPlano(plano.id_pca, plano.ano, len(plano.itens), plano.valor_total)
    with db.escrever(con):
        existentes = {
            linha["numero_item"]: dict(zip((*COLUNAS_ITEM, "retirado_em"), tuple(linha)))
            for linha in con.execute(
                f"SELECT {', '.join((*COLUNAS_ITEM, 'retirado_em'))} FROM item_do_plano_anual WHERE id_pca = %s",
                (plano.id_pca,)).fetchall()
        }
        con.execute(
            "INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, unidade_codigo, unidade, publicado_em, "
            "atualizado_no_portal_em, total_de_itens, valor_total, lido_em, conferido_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (id_pca) DO UPDATE SET unidade_codigo = EXCLUDED.unidade_codigo, unidade = EXCLUDED.unidade, "
            "publicado_em = EXCLUDED.publicado_em, atualizado_no_portal_em = EXCLUDED.atualizado_no_portal_em, "
            "total_de_itens = EXCLUDED.total_de_itens, valor_total = EXCLUDED.valor_total, conferido_em = EXCLUDED.conferido_em",
            (plano.id_pca, plano.cnpj_orgao, plano.ano, cab["unidade_codigo"], cab["unidade"], cab["publicado_em"],
             cab["atualizado_no_portal_em"], len(plano.itens), plano.valor_total, agora, agora))
        vistos = set()
        for item in ({c: sem_codigo_html(v) for c, v in lido.items()} for lido in plano.itens):
            numero = item["numero_item"]
            vistos.add(numero)
            antes = existentes.get(numero)
            if antes is None:
                resultado.novos += 1
                _historico(con, plano.id_pca, numero, "novo", None, item, agora)
            elif antes["retirado_em"] is not None or _mudou(antes, item):
                resultado.alterados += 1
                _historico(con, plano.id_pca, numero, "alterado", antes, item, agora)
            if antes is not None and antes["retirado_em"] is None and not _mudou(antes, item) and \
                    antes["grupo_contratacao_codigo"] != item["grupo_contratacao_codigo"]:
                resultado.completados += 1
            if antes is None or antes["retirado_em"] is not None or any(antes[c] != item[c] for c in COLUNAS_ITEM):
                _gravar_item(con, plano, item, agora)  # item igual ao que o banco tem não é regravado (a segunda rodada não muda linha)
        for numero, antes in existentes.items():
            if numero not in vistos and antes["retirado_em"] is None:
                resultado.retirados += 1
                _historico(con, plano.id_pca, numero, "retirado", antes, None, agora)
                con.execute("UPDATE item_do_plano_anual SET retirado_em = %s WHERE id_pca = %s AND numero_item = %s",
                            (agora, plano.id_pca, numero))
        total = con.execute("SELECT count(*) FROM item_do_plano_anual WHERE id_pca = %s AND retirado_em IS NULL",
                            (plano.id_pca,)).fetchone()[0]
        con.execute(
            "INSERT INTO leitura_do_portal_por_orgao (tipo, cnpj_orgao, ano, recorte, total_na_fonte, total_gravado, lido_em) "
            "VALUES ('plano', %s, %s, 'todos', %s, %s, %s) ON CONFLICT (tipo, cnpj_orgao, ano, recorte) DO UPDATE SET "
            "total_na_fonte = EXCLUDED.total_na_fonte, total_gravado = EXCLUDED.total_gravado, lido_em = EXCLUDED.lido_em",
            (plano.cnpj_orgao, plano.ano, len(plano.itens), total, agora))
    return resultado


def _historico(con, id_pca: str, numero: int, tipo: str, antes: dict | None, depois: dict | None, agora: str) -> None:
    def json_de(item: dict | None) -> str | None:
        if item is None:
            return None
        return json.dumps({c: item[c] for c in CAMPOS_QUE_MUDAM}, ensure_ascii=False, sort_keys=True)

    con.execute("INSERT INTO mudanca_do_plano_anual (id_pca, numero_item, tipo, antes, depois, registrada_em) "
                "VALUES (%s, %s, %s, %s, %s, %s)", (id_pca, numero, tipo, json_de(antes), json_de(depois), agora))


def _gravar_item(con, plano: PlanoLido, item: dict, agora: str) -> None:
    colunas = ("id_pca", "cnpj_orgao", "ano", *COLUNAS_ITEM, "lido_em", "retirado_em")
    valores = (plano.id_pca, plano.cnpj_orgao, plano.ano, *(item[c] for c in COLUNAS_ITEM), agora, None)
    atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*COLUNAS_ITEM[1:], "lido_em", "retirado_em"))
    con.execute(
        f"INSERT INTO item_do_plano_anual ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
        f"ON CONFLICT (id_pca, numero_item) DO UPDATE SET {atualiza}", valores)


# ---------- o que a função dos leitores (fora da rede privada) manda pela função do banco ----------

def plano_de_dicionario(dados: dict) -> PlanoLido:
    """O PlanoLido que a função dos leitores mandou como JSON (id_pca, cnpj_orgao, ano, cabecalho e itens). Campo que falta é recusado."""
    if not isinstance(dados, dict) or not {"id_pca", "cnpj_orgao", "ano", "cabecalho", "itens"} <= set(dados):
        raise ValueError("o plano tem de trazer id_pca, cnpj_orgao, ano, cabecalho e itens")
    if not isinstance(dados["itens"], list) or not isinstance(dados["cabecalho"], dict):
        raise ValueError("itens tem de ser lista e cabecalho um objeto")
    for item in dados["itens"]:
        if not isinstance(item, dict) or not set(COLUNAS_ITEM) <= set(item) or not isinstance(item["numero_item"], int):
            raise ValueError("todo item do plano tem de trazer " + ", ".join(COLUNAS_ITEM))
    for campo in ("unidade_codigo", "unidade", "publicado_em", "atualizado_no_portal_em"):
        if campo not in dados["cabecalho"]:
            raise ValueError(f"o cabecalho do plano tem de trazer {campo}")
    if not isinstance(dados["ano"], int) or not isinstance(dados["id_pca"], str) or not isinstance(dados["cnpj_orgao"], str):
        raise ValueError("id_pca e cnpj_orgao sao texto e ano e inteiro")
    return PlanoLido(dados["id_pca"], dados["cnpj_orgao"], dados["ano"], dados["cabecalho"], dados["itens"])


def plano_conferido_por_orgao(con: db.Conexao, ano: int) -> dict[str, str]:
    """Quando cada órgão teve o plano do ano conferido pela última vez (só quem tem plano gravado). A rotina do plano usa isto
    para ler primeiro quem nunca foi lido ou foi lido há mais tempo, e assim a chamada seguinte continua de onde a anterior parou."""
    return {l["cnpj_orgao"]: l["ultima"] for l in con.execute(
        "SELECT cnpj_orgao, max(conferido_em) AS ultima FROM plano_anual_de_contratacoes WHERE ano = %s GROUP BY cnpj_orgao",
        (ano,)).fetchall()}


# O número que o órgão deu à compra e a hora de atualização no portal: a lista da captação só os guarda desde a migração 0030 dela.
# Quando a captação manda um dos dois vazio, a gravação mantém o que o piloto já tinha (a cópia nunca apaga dado).
CAMPOS_QUE_A_CAPTACAO_PODE_NAO_TER = ("numero_da_compra", "atualizada_no_portal_em")


def gravar_compras_da_lista(con: db.Conexao, linhas: list[dict], *, de_fora: list[dict] | None = None, ciclo: str,
                            agora: str | None = None) -> dict:
    """Grava as compras que a cópia noturna trouxe da lista da captação (item 0.1.14), numa transação só, e as compras de órgão
    fora da lista (compra_de_orgao_fora_da_lista). Só escreve a linha que é nova ou mudou, então repetir o pedido grava 0, e nada é
    apagado. Escreve as colunas de COLUNAS_COMPRA. Não mexe em leitura_do_portal_por_orgao, que é a conta do leitor do plano."""
    agora = agora or agora_iso()
    with db.escrever(con):
        fora = orgaos_do_cliente.registrar_compras_de_fora(con, de_fora, ciclo) if de_fora else 0
        existentes = {
            l["chave_origem"]: {c: l[c] for c in COLUNAS_COMPRA}
            for l in con.execute(
                f"SELECT {', '.join(COLUNAS_COMPRA)} FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)",
                ([l["chave_origem"] for l in linhas],)).fetchall()
        }
        novas = mudadas = 0
        colunas = (*COLUNAS_COMPRA, "lido_em", "atualizado_em")
        atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*COLUNAS_COMPRA[1:], "atualizado_em"))
        for linha in linhas:
            antes = existentes.get(linha["chave_origem"])
            nova = {c: sem_codigo_html(linha[c]) for c in COLUNAS_COMPRA}   # a linha que entrou com o código é corrigida na primeira cópia
            if antes is not None:
                for campo in CAMPOS_QUE_A_CAPTACAO_PODE_NAO_TER:
                    if nova[campo] is None:
                        nova[campo] = antes[campo]
            if antes is not None and antes == nova:
                continue
            novas += antes is None
            mudadas += antes is not None
            con.execute(
                f"INSERT INTO compra_publicada_do_orgao ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
                f"ON CONFLICT (chave_origem) DO UPDATE SET {atualiza}", (*(nova[c] for c in COLUNAS_COMPRA), agora, agora))
    return {"novas": novas, "mudadas": mudadas, "iguais": len(linhas) - novas - mudadas, "de_fora_mudadas": fora}


def contar_plano(con: db.Conexao) -> dict:
    """Só lê: quantos planos e quantas linhas ativas o banco tem, e quantas dessas linhas já trazem o código do grupo."""
    l = con.execute(
        "SELECT COUNT(*) AS itens, COUNT(*) FILTER (WHERE grupo_contratacao_codigo IS NOT NULL AND grupo_contratacao_codigo <> '') "
        "AS com_codigo_do_grupo, COUNT(DISTINCT id_pca) AS planos FROM item_do_plano_anual WHERE retirado_em IS NULL").fetchone()
    itens, com = int(l["itens"]), int(l["com_codigo_do_grupo"])
    return {"planos": int(l["planos"]), "itens_ativos": itens, "com_codigo_do_grupo": com, "sem_codigo_do_grupo": itens - com}
