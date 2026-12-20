"""A gravação do plano anual e das compras de um órgão no banco do piloto de compras, 18/12/2026.

Entrada: uma conexão aberta no banco do piloto (db.Conexao) com a migração 0003 de contato/migracoes_compras/ aplicada, e os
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

Esta peça não abre o banco. As tabelas nascem na migração 0003 do banco do piloto, e a função do banco do piloto
(contato/lambdas/compras_banco.py) abre a conexão que estas funções recebem.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from contato import db, orgaos_do_cliente
from contato.compras_do_orgao import CompraLida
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


@dataclass
class ResultadoDasCompras:
    cnpj_orgao: str
    por_modalidade: dict[int, tuple[int, int]] = field(default_factory=dict)  # modalidade: (total na fonte, no banco)

    @property
    def total_no_banco(self) -> int:
        return sum(banco for _, banco in self.por_modalidade.values())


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


# ---------- a leitura por páginas, que a função dos leitores (fora da rede privada) manda pela função do banco ----------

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


def estado_das_compras(con: db.Conexao, cnpj: str, ano: int, ciclo: str) -> dict[int, dict]:
    """Onde a leitura das compras de um órgão e de um ano parou, por modalidade, só no ciclo pedido (o dia em que ela começou)."""
    linhas = con.execute(
        "SELECT modalidade, proxima_pagina, recebidos, total_na_fonte, concluida_em FROM progresso_da_leitura_de_compras "
        "WHERE cnpj_orgao = %s AND ano = %s AND ciclo = %s", (cnpj, ano, ciclo)).fetchall()
    return {int(l["modalidade"]): {"proxima_pagina": int(l["proxima_pagina"]), "recebidos": int(l["recebidos"]),
                                    "total_na_fonte": int(l["total_na_fonte"]), "concluida": l["concluida_em"] is not None}
            for l in linhas}


def gravar_pagina_de_compras(con: db.Conexao, *, cnpj: str, inicio: dt.date, fim: dt.date, ciclo: str, modalidade: int,
                             pagina: int, total_paginas: int, total_na_fonte: int, recebidos_ate_aqui: int,
                             linhas: list[dict], agora: str | None = None, cnpjs: list[str] | None = None,
                             de_fora: list[dict] | None = None) -> dict:
    """Grava as compras de uma página e anota a página seguinte. Só escreve a linha que é nova ou mudou, então repetir a
    página não muda nada. Na última página confere o total que o portal disse ter e fecha a modalidade.

    `cnpj` é o escopo da leitura: o CNPJ de um órgão ou, na leitura do município inteiro (18/12/2026), a chave "ibge:<código>".
    Nesse segundo caso `cnpjs` traz os órgãos do cliente: o no_banco conta só as compras deles, e o total_na_fonte, que é o do
    município inteiro (inclui órgão estadual e federal com unidade na cidade), fica maior que o gravado por construção.

    `de_fora` (18/12/2026) são as compras da mesma página que são de órgão fora da lista do cliente. Elas vão para
    compra_de_orgao_fora_da_lista na mesma transação do progresso, e é daí que a rotina da noite acha o órgão que faltava
    (contato/orgaos_do_cliente.py)."""
    agora = agora or agora_iso()
    ano = inicio.year
    with db.escrever(con):
        if de_fora:
            orgaos_do_cliente.registrar_compras_de_fora(con, de_fora, ciclo)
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
            if antes is not None and all(antes[c] == linha[c] for c in COLUNAS_COMPRA):
                continue
            novas += antes is None
            mudadas += antes is not None
            con.execute(
                f"INSERT INTO compra_publicada_do_orgao ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
                f"ON CONFLICT (chave_origem) DO UPDATE SET {atualiza}", (*(linha[c] for c in COLUNAS_COMPRA), agora, agora))
        ultima = pagina >= total_paginas
        conferiu = recebidos_ate_aqui == total_na_fonte
        resposta = {"modalidade": modalidade, "pagina": pagina, "novas": novas, "mudadas": mudadas,
                    "iguais": len(linhas) - novas - mudadas, "concluida": False, "conferiu": True}
        if not ultima:
            proxima, recebidos, concluida_em = pagina + 1, recebidos_ate_aqui, None
        elif conferiu:
            proxima, recebidos, concluida_em = pagina + 1, recebidos_ate_aqui, agora
            no_banco = con.execute(
                "SELECT count(*) FROM compra_publicada_do_orgao WHERE cnpj_orgao = ANY(%s) AND modalidade = %s "
                "AND substr(publicada_em, 1, 10) BETWEEN %s AND %s",
                (cnpjs if cnpjs is not None else [cnpj], modalidade, inicio.isoformat(), fim.isoformat())).fetchone()[0]
            con.execute(
                "INSERT INTO leitura_do_portal_por_orgao (tipo, cnpj_orgao, ano, recorte, total_na_fonte, total_gravado, lido_em) "
                "VALUES ('compra', %s, %s, %s, %s, %s, %s) ON CONFLICT (tipo, cnpj_orgao, ano, recorte) DO UPDATE SET "
                "total_na_fonte = EXCLUDED.total_na_fonte, total_gravado = EXCLUDED.total_gravado, lido_em = EXCLUDED.lido_em "
                "WHERE (leitura_do_portal_por_orgao.total_na_fonte, leitura_do_portal_por_orgao.total_gravado) "
                "IS DISTINCT FROM (EXCLUDED.total_na_fonte, EXCLUDED.total_gravado)",
                (cnpj, ano, str(modalidade), total_na_fonte, no_banco, agora))
            resposta.update(concluida=True, total_na_fonte=total_na_fonte, no_banco=int(no_banco))
        else:  # o portal disse ter outro número: a modalidade recomeça da página 1 na próxima chamada
            proxima, recebidos, concluida_em = 1, 0, None
            resposta.update(conferiu=False, total_na_fonte=total_na_fonte, recebidos=recebidos_ate_aqui)
        con.execute(
            "INSERT INTO progresso_da_leitura_de_compras (cnpj_orgao, ano, modalidade, ciclo, proxima_pagina, recebidos, "
            "total_na_fonte, concluida_em, atualizada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (cnpj_orgao, ano, modalidade) DO UPDATE SET ciclo = EXCLUDED.ciclo, proxima_pagina = EXCLUDED.proxima_pagina, "
            "recebidos = EXCLUDED.recebidos, total_na_fonte = EXCLUDED.total_na_fonte, concluida_em = EXCLUDED.concluida_em, "
            "atualizada_em = EXCLUDED.atualizada_em",
            (cnpj, ano, modalidade, ciclo, proxima, recebidos, total_na_fonte, concluida_em, agora))
    return resposta


# O número que o órgão deu à compra e a hora de atualização no portal: a lista da captação só os guarda desde a migração 0028 dela.
# Quando a captação manda um dos dois vazio, a gravação mantém o que o piloto já tinha (a cópia nunca apaga dado).
CAMPOS_QUE_A_CAPTACAO_PODE_NAO_TER = ("numero_da_compra", "atualizada_no_portal_em")


def gravar_compras_da_lista(con: db.Conexao, linhas: list[dict], *, de_fora: list[dict] | None = None, ciclo: str,
                            agora: str | None = None) -> dict:
    """Grava as compras que a cópia noturna trouxe da lista da captação (item 0.1.14), numa transação só, e as compras de órgão
    fora da lista (compra_de_orgao_fora_da_lista). Só escreve a linha que é nova ou mudou, então repetir o pedido grava 0, e nada é
    apagado. Escreve as mesmas colunas que gravar_pagina_de_compras (COLUNAS_COMPRA). Não mexe em progresso_da_leitura_de_compras
    nem em leitura_do_portal_por_orgao, que são o estado do leitor do portal e não existem para a cópia."""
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
            nova = {c: linha[c] for c in COLUNAS_COMPRA}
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
