"""O lado do banco da leitura dos documentos das compras (pacote 1 da ligação do plano, 18/12/2026, migração 0009).

Entrada: a conexão do banco do piloto (a função carga-mapa-compras-banco abre) e o que a função dos leitores (fora da rede
privada, contato/documentos_da_compra_leitor.py) leu do portal: a lista de arquivos de uma compra e, de cada arquivo lido, a
situação e as citações da linha do plano anual (contato/referencia_ao_plano.py).
O que acontece:
1- pendentes: devolve as compras que ainda precisam de leitura, sem lista de arquivos nenhuma de outra compra. Precisa de
   leitura a compra sem linha em leitura_de_documentos_da_compra, a que ficou em 'pendente' ou 'erro' e a que o portal
   atualizou depois da última lista lida. Junto vai, de cada uma, o que já foi lido (sequencial e situação de cada arquivo), para
   o leitor não baixar de novo um arquivo de situação final.
2- gravar: uma compra por chamada, repetir não duplica. Grava a lista, o estado de cada arquivo e as citações dele, e calcula a
   situação da compra pelos arquivos que o banco tem.
3- contar e citacoes: só leem. A contagem mostra as compras por situação e as citações, e a lista mostra as citações de um item
   ou de um plano, com o número e a modalidade da compra (a prova dos itens 208, 125 e 549 de Contagem).
Saída: dicionários simples, que a função do banco devolve como JSON. Do edital fica só a citação e as frases dela.
"""
from __future__ import annotations

from typing import Any

from contato import db
from contato.referencia_ao_plano import (CITOU, ESCANEADO, FALHOU, FORMATO_NAO_LIDO, GRANDE_DEMAIS, NAO_CITOU,
                                         SITUACOES_DO_ARQUIVO)

LIMITE_DE_PENDENTES = 500
LIMITE_DAS_CITACOES = 100
MAXIMO_DO_TITULO = 120
MAXIMO_DO_MOTIVO = 300
MAXIMO_DE_ARQUIVOS = 200
MAXIMO_DE_CITACOES_POR_ARQUIVO = 50
SITUACOES_DA_COMPRA = ("citou", "nao_citou", "escaneado", "sem_arquivo", "nao_lido", "erro", "pendente")


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def pendentes(con: db.Conexao, limite: int, cnpj: str | None = None) -> dict:
    linhas = con.execute(
        "SELECT c.chave_origem, c.cnpj_orgao, c.atualizada_no_portal_em FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem "
        "WHERE (%s::text IS NULL OR c.cnpj_orgao = %s) AND (l.chave_compra IS NULL OR l.situacao IN ('pendente', 'erro') "
        "OR l.atualizada_no_portal_em IS DISTINCT FROM c.atualizada_no_portal_em) "
        "ORDER BY c.chave_origem LIMIT %s", (cnpj, cnpj, limite)).fetchall()
    chaves = [l["chave_origem"] for l in linhas]
    lidos: dict[str, list[dict]] = {k: [] for k in chaves}
    for d in con.execute(
            "SELECT chave_compra, sequencial_documento, situacao FROM documento_da_compra WHERE chave_compra = ANY(%s) "
            "AND situacao <> %s ORDER BY chave_compra, sequencial_documento", (chaves, FALHOU)).fetchall():
        lidos[d["chave_compra"]].append({"sequencial_documento": int(d["sequencial_documento"]), "situacao": d["situacao"]})
    total = con.execute(
        "SELECT COUNT(*) AS n FROM compra_publicada_do_orgao c LEFT JOIN leitura_de_documentos_da_compra l "
        "ON l.chave_compra = c.chave_origem WHERE (%s::text IS NULL OR c.cnpj_orgao = %s) AND (l.chave_compra IS NULL "
        "OR l.situacao IN ('pendente', 'erro') OR l.atualizada_no_portal_em IS DISTINCT FROM c.atualizada_no_portal_em)",
        (cnpj, cnpj)).fetchone()["n"]
    return {"total_pendentes": int(total), "compras": [
        {"chave_compra": l["chave_origem"], "atualizada_no_portal_em": l["atualizada_no_portal_em"], "arquivos_lidos": lidos[l["chave_origem"]]}
        for l in linhas]}


def _texto(valor: Any, maximo: int) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise EntradaInvalida("campo de texto com outro tipo")
    return valor[:maximo]


def _inteiro_ou_nulo(valor: Any) -> int | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise EntradaInvalida("campo inteiro com outro tipo")
    return valor


def situacao_da_compra(situacoes: list[str], arquivos_na_lista: int, completa: bool) -> str:
    """A situação da compra pelos arquivos que o banco tem. Erro vence citou, que vence escaneado, que vence nao_lido, que vence nao_citou."""
    if not completa:
        return "pendente"
    if FALHOU in situacoes:
        return "erro"
    if CITOU in situacoes:
        return "citou"
    if arquivos_na_lista == 0 and not situacoes:
        return "sem_arquivo"
    if ESCANEADO in situacoes:
        return "escaneado"
    if FORMATO_NAO_LIDO in situacoes or GRANDE_DEMAIS in situacoes:
        return "nao_lido"
    if NAO_CITOU in situacoes:
        return "nao_citou"
    return "pendente"  # a lista tinha arquivo e nenhum foi lido: a compra volta na próxima rodada


def gravar(con: db.Conexao, *, chave_compra: str, atualizada_no_portal_em: str | None, arquivos_na_lista: int, completa: bool,
           arquivos: list[dict]) -> dict:
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(arquivos_na_lista, bool) or not isinstance(arquivos_na_lista, int) or arquivos_na_lista < 0:
        raise EntradaInvalida("arquivos_na_lista tem de ser um inteiro a partir de 0")
    if not isinstance(arquivos, list) or len(arquivos) > MAXIMO_DE_ARQUIVOS:
        raise EntradaInvalida(f"arquivos tem de ser uma lista de ate {MAXIMO_DE_ARQUIVOS}")
    limpos = []
    for a in arquivos:
        if not isinstance(a, dict) or a.get("situacao") not in SITUACOES_DO_ARQUIVO or isinstance(a.get("sequencial_documento"), bool) \
                or not isinstance(a.get("sequencial_documento"), int):
            raise EntradaInvalida("todo arquivo traz sequencial_documento (inteiro) e situacao (uma das seis)")
        referencias = a.get("referencias") or []
        if not isinstance(referencias, list) or len(referencias) > MAXIMO_DE_CITACOES_POR_ARQUIVO:
            raise EntradaInvalida("referencias tem de ser uma lista curta")
        for r in referencias:
            if not isinstance(r, dict) or not isinstance(r.get("linha"), str) or not isinstance(r.get("itens", []), list) \
                    or not all(isinstance(i, int) and not isinstance(i, bool) for i in r.get("itens", [])):
                raise EntradaInvalida("toda referencia traz linha (texto) e itens (lista de inteiros)")
        limpos.append({**a, "referencias": referencias})
    agora = db.agora_iso()
    with db.escrever(con):
        if con.execute("SELECT 1 FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave_compra,)).fetchone() is None:
            raise EntradaInvalida("a compra nao esta em compra_publicada_do_orgao")
        con.execute(
            "INSERT INTO leitura_de_documentos_da_compra (chave_compra, atualizada_no_portal_em, arquivos_na_lista, lista_lida_em, situacao) "
            "VALUES (%s, %s, %s, %s, 'pendente') ON CONFLICT (chave_compra) DO UPDATE SET "
            "atualizada_no_portal_em = EXCLUDED.atualizada_no_portal_em, arquivos_na_lista = EXCLUDED.arquivos_na_lista, "
            "lista_lida_em = EXCLUDED.lista_lida_em", (chave_compra, atualizada_no_portal_em, arquivos_na_lista, agora))
        for a in limpos:
            con.execute(
                "INSERT INTO documento_da_compra (chave_compra, sequencial_documento, tipo_id, tipo_nome, titulo, tamanho_bytes, "
                "impressao_digital, situacao, motivo, lido_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET tipo_id = EXCLUDED.tipo_id, tipo_nome = EXCLUDED.tipo_nome, "
                "titulo = EXCLUDED.titulo, tamanho_bytes = EXCLUDED.tamanho_bytes, impressao_digital = EXCLUDED.impressao_digital, "
                "situacao = EXCLUDED.situacao, motivo = EXCLUDED.motivo, lido_em = EXCLUDED.lido_em",
                (chave_compra, a["sequencial_documento"], _inteiro_ou_nulo(a.get("tipo_id")), _texto(a.get("tipo_nome"), 80),
                 _texto(a.get("titulo"), MAXIMO_DO_TITULO), _inteiro_ou_nulo(a.get("tamanho_bytes")),
                 _texto(a.get("impressao_digital"), 64), a["situacao"], _texto(a.get("motivo"), MAXIMO_DO_MOTIVO), agora))
            con.execute("DELETE FROM referencia_ao_plano_na_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                        (chave_compra, a["sequencial_documento"]))
            for ordem, r in enumerate(a["referencias"], 1):
                con.execute(
                    "INSERT INTO referencia_ao_plano_na_compra (chave_compra, sequencial_documento, ordem, id_pca, ano_do_plano, itens, "
                    "grupo_codigo, classe_codigo, linha, lida_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (chave_compra, a["sequencial_documento"], ordem, _texto(r.get("id_pca"), 60), _inteiro_ou_nulo(r.get("ano_do_plano")),
                     list(r.get("itens", [])), _texto(r.get("grupo_codigo"), 40), _texto(r.get("classe_codigo"), 40), r["linha"][:400], agora))
        situacoes = [l["situacao"] for l in con.execute(
            "SELECT situacao FROM documento_da_compra WHERE chave_compra = %s", (chave_compra,)).fetchall()]
        situacao = situacao_da_compra(situacoes, arquivos_na_lista, completa)
        con.execute("UPDATE leitura_de_documentos_da_compra SET situacao = %s WHERE chave_compra = %s", (situacao, chave_compra))
    return {"chave_compra": chave_compra, "situacao": situacao, "arquivos_gravados": len(limpos)}


def contar(con: db.Conexao) -> dict:
    """Só lê: as compras por situação (as que ainda não têm linha contam como sem_leitura), os arquivos por situação e as citações."""
    compras = con.execute(
        "SELECT COALESCE(l.situacao, 'sem_leitura') AS situacao, COUNT(*) AS n FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem GROUP BY 1 ORDER BY 1").fetchall()
    arquivos = con.execute("SELECT situacao, COUNT(*) AS n FROM documento_da_compra GROUP BY 1 ORDER BY 1").fetchall()
    c = con.execute("SELECT COUNT(*) AS citacoes, COUNT(DISTINCT chave_compra) AS compras FROM referencia_ao_plano_na_compra").fetchone()
    return {"compras": sum(int(l["n"]) for l in compras), "compras_por_situacao": {l["situacao"]: int(l["n"]) for l in compras},
            "arquivos_por_situacao": {l["situacao"]: int(l["n"]) for l in arquivos},
            "citacoes": int(c["citacoes"]), "compras_que_citam": int(c["compras"])}


def citacoes(con: db.Conexao, *, item: int | None = None, id_pca: str | None = None, limite: int = 20) -> dict:
    """As citações guardadas, com o número e a modalidade da compra. `item` filtra pelo número de item citado, `id_pca` pelo plano."""
    linhas = con.execute(
        "SELECT r.chave_compra, c.numero_da_compra, c.modalidade_nome, c.ano_da_compra, left(c.objeto, 120) AS objeto, r.sequencial_documento, "
        "r.id_pca, r.ano_do_plano, r.itens, r.grupo_codigo, r.classe_codigo, r.linha FROM referencia_ao_plano_na_compra r "
        "JOIN compra_publicada_do_orgao c ON c.chave_origem = r.chave_compra "
        "WHERE (%s::integer IS NULL OR %s = ANY(r.itens)) AND (%s::text IS NULL OR r.id_pca = %s) "
        "ORDER BY r.chave_compra, r.sequencial_documento, r.ordem LIMIT %s", (item, item, id_pca, id_pca, limite)).fetchall()
    return {"citacoes": [{**{k: l[k] for k in ("chave_compra", "numero_da_compra", "modalidade_nome", "ano_da_compra", "objeto",
                                                "id_pca", "ano_do_plano", "grupo_codigo", "classe_codigo", "linha")},
                          "sequencial_documento": int(l["sequencial_documento"]), "itens": list(l["itens"])} for l in linhas]}
