"""A gravação do plano anual e das compras de um órgão no banco do piloto de compras, 18/12/2026.

Entrada: uma conexão aberta no banco do piloto (db.Conexao) com o esquema de contato/esquema_do_piloto/ aplicado, e os
resultados dos leitores (contato/plano_anual.py e contato/compras_do_orgao.py).
O que acontece:
1- plano: cada plano lido é comparado com os itens que o banco já tem para o mesmo idPcaPncp. Item que não existia
   entra e vira uma linha "novo" em mudanca_do_plano_anual. Item cujo conteúdo mudou (descrição, quantidade, valores,
   unidade requisitante, data desejada, classe) é atualizado e vira "alterado", com o antes e o depois em JSON. Item que
   o portal não traz mais ganha retirado_em e vira "retirado". Quando só a hora de atualização do portal mudou, a linha
   é atualizada sem histórico. A leitura repetida sem mudança grava 0 linhas e devolve sem_mudanca.
2- compras: cada compra entra pela chave número de controle, e repetir a leitura troca os campos pelos novos sem duplicar.
3- toda leitura grava uma linha em leitura_do_portal_por_orgao com o total que o portal disse ter e o total que o banco
   tem depois (o plano conta itens do plano, a compra conta compras da modalidade no período).
Tudo roda dentro de db.escrever, uma transação por plano e por modalidade.
Saída: ResultadoDoPlano e ResultadoDasCompras, com as contagens.

Esta peça não abre o banco. Ligar o banco do piloto às funções da nuvem é o passo 2, que ainda não existe, e por isso nenhuma
função daqui roda na nuvem hoje: a nuvem vai chamar estas funções por uma operação da função do banco do piloto.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from contato import db
from contato.compras_do_orgao import CompraLida
from contato.plano_anual import PlanoLido

ESQUEMA = Path(__file__).resolve().parent / "esquema_do_piloto" / "plano_anual_e_compras_do_orgao.sql"
# O que, num item, conta como mudança. A hora de atualização do portal e a de inclusão ficam de fora.
CAMPOS_QUE_MUDAM = ("unidade_requisitante", "descricao", "codigo_item", "categoria", "classe_codigo", "classe_nome",
                    "grupo_contratacao", "quantidade", "unidade_de_fornecimento", "valor_unitario", "valor_total",
                    "data_desejada")
COLUNAS_ITEM = ("numero_item", *CAMPOS_QUE_MUDAM, "incluido_em", "atualizado_no_portal_em")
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

    @property
    def sem_mudanca(self) -> bool:
        return not (self.novos or self.alterados or self.retirados)


@dataclass
class ResultadoDasCompras:
    cnpj_orgao: str
    por_modalidade: dict[int, tuple[int, int]] = field(default_factory=dict)  # modalidade: (total na fonte, no banco)

    @property
    def total_no_banco(self) -> int:
        return sum(banco for _, banco in self.por_modalidade.values())


def aplicar_esquema(con: db.Conexao) -> None:
    """Cria as tabelas no banco do piloto (usado pelo teste, e pela primeira migração do piloto quando ela existir)."""
    for declaracao in db.declaracoes(ESQUEMA.read_text(encoding="utf-8")):
        con.execute(declaracao)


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
            linha["numero_item"]: dict(zip(("numero_item", *CAMPOS_QUE_MUDAM, "retirado_em"), tuple(linha)))
            for linha in con.execute(
                f"SELECT {', '.join(('numero_item', *CAMPOS_QUE_MUDAM, 'retirado_em'))} FROM item_do_plano_anual WHERE id_pca = %s",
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
        for item in plano.itens:
            numero = item["numero_item"]
            vistos.add(numero)
            antes = existentes.get(numero)
            if antes is None:
                resultado.novos += 1
                _historico(con, plano.id_pca, numero, "novo", None, item, agora)
            elif antes["retirado_em"] is not None or _mudou(antes, item):
                resultado.alterados += 1
                _historico(con, plano.id_pca, numero, "alterado", antes, item, agora)
            _gravar_item(con, plano, item, agora)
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


def gravar_compras(con: db.Conexao, cnpj: str, inicio: dt.date, fim: dt.date, lidas: list[CompraLida],
                   agora: str | None = None) -> ResultadoDasCompras:
    """Grava as compras de um órgão e a conferência de cada modalidade contra o total que o portal informou."""
    agora = agora or agora_iso()
    resultado = ResultadoDasCompras(cnpj)
    colunas = (*COLUNAS_COMPRA, "lido_em", "atualizado_em")
    atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*COLUNAS_COMPRA[1:], "atualizado_em"))
    for lida in lidas:
        with db.escrever(con):
            for linha in lida.linhas:
                con.execute(
                    f"INSERT INTO compra_publicada_do_orgao ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
                    f"ON CONFLICT (chave_origem) DO UPDATE SET {atualiza}",
                    (*(linha[c] for c in COLUNAS_COMPRA), agora, agora))
            no_banco = con.execute(
                "SELECT count(*) FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s AND modalidade = %s "
                "AND substr(publicada_em, 1, 10) BETWEEN %s AND %s",
                (cnpj, lida.modalidade, inicio.isoformat(), fim.isoformat())).fetchone()[0]
            con.execute(
                "INSERT INTO leitura_do_portal_por_orgao (tipo, cnpj_orgao, ano, recorte, total_na_fonte, total_gravado, lido_em) "
                "VALUES ('compra', %s, %s, %s, %s, %s, %s) ON CONFLICT (tipo, cnpj_orgao, ano, recorte) DO UPDATE SET "
                "total_na_fonte = EXCLUDED.total_na_fonte, total_gravado = EXCLUDED.total_gravado, lido_em = EXCLUDED.lido_em",
                (cnpj, inicio.year, str(lida.modalidade), lida.total_na_fonte, no_banco, agora))
        resultado.por_modalidade[lida.modalidade] = (lida.total_na_fonte, no_banco)
    return resultado
