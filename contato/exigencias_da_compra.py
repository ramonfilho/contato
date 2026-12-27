"""A lista de exigências da lei e dos decretos para os documentos da compra (item 0.1.5 do sistema de compras, 19/12/2026).

Para que serve: dizer o que cada documento da compra precisa conter, com o artigo que obriga. Quem usa é a conferência dos
documentos contra a lista (item 6.1), que mostra cada erro com o artigo.
Entrada: contato/dados/exigencias_da_lei_e_dos_decretos.jsonl, uma exigência por linha, tirada da Lei 14.133 e dos decretos de
Contagem. O texto da norma é dado: nada do que está escrito nele é executado nem interpretado aqui. Desde a migração 0020 a lista
cobre também a requisição, o aviso de dispensa, a ata de registro de preços e a ata da sessão. O que a norma exige do fornecedor sem
dizer que vai no edital fica como exigência do edital, com "fornecedor" na chave.
O que acontece: carregar() lê o arquivo e recusa a lista inteira quando uma linha está fora da regra. gravar() põe a lista na tabela
exigencia_do_documento_da_compra (migrações 0019 e 0020) numa transação só: a nova entra, a que mudou é atualizada, a igual fica como estava e
a que saiu do arquivo ganha a data em retirada_em. Rodar de novo com o mesmo arquivo não muda nenhuma linha.
Saída: as contagens da carga (exigencias, novas, mudadas e retiradas).
Desde a migração 0030, carregar_decisoes() lê também contato/dados/exigencias_das_decisoes.jsonl, com uma exigência por
decisão de tribunal de contas com a causa dada por modelo (norma "decisao_tce_mg" ou "decisao_tcu", com tribunal e link). gravar() só retira
as linhas da origem da lista que recebeu: carregar a segunda lista nunca retira as 444 da primeira.
Como se prova: tests/test_exigencias_da_compra.py confere que cada trecho existe no dispositivo citado e que cada inciso obrigatório
dos artigos 6 (XXIII), 18, 23, 25 e 92 da Lei 14.133 tem a sua exigência.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from contato import db

LISTA_PADRAO = Path(__file__).parent / "dados" / "exigencias_da_lei_e_dos_decretos.jsonl"
DOCUMENTOS = ("estudo_tecnico", "termo_de_referencia", "pesquisa_de_precos", "edital", "contrato", "processo", "requisicao",
              "aviso_de_dispensa", "ata_de_registro_de_precos", "ata_da_sessao")
DECISOES_PADRAO = Path(__file__).parent / "dados" / "exigencias_das_decisoes.jsonl"
NORMAS = ("lei", "decreto")
NORMAS_DAS_DECISOES = ("decisao_tce_mg", "decisao_tcu")
TRIBUNAL_DA_NORMA = {"decisao_tce_mg": "TCE-MG", "decisao_tcu": "TCU"}
QUANDO = ("sempre", "valor", "modalidade", "objeto", "situacao")
CONFERENCIAS = ("texto", "pessoa")
CAMPOS = ("chave", "documento", "exigencia", "norma", "numero", "ano", "artigo", "dispositivo", "trecho", "trecho_do_comando",
          "quando_se_aplica", "condicao", "conferencia")
CAMPOS_DECISAO = CAMPOS + ("link", "tribunal")
_PODEM_FALTAR = ("trecho_do_comando", "condicao")
_INTEIROS = ("numero", "ano")


def _sql_de_gravar(campos: Sequence[str]) -> str:
    conteudo = campos[1:]
    return (
        f"INSERT INTO exigencia_do_documento_da_compra AS e ({', '.join(campos)}, gravada_em, atualizada_em) "
        f"VALUES ({', '.join(['%s'] * (len(campos) + 2))}) ON CONFLICT (chave) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in conteudo)
        + ", atualizada_em = EXCLUDED.atualizada_em, retirada_em = NULL "
        f"WHERE e.retirada_em IS NOT NULL OR ({', '.join(f'e.{c}' for c in conteudo)}) "
        f"IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in conteudo)}) RETURNING (xmax = 0) AS nova"
    )


_GRAVAR = _sql_de_gravar(CAMPOS)
_GRAVAR_DECISAO = _sql_de_gravar(CAMPOS_DECISAO)


class ListaInvalida(ValueError):
    """Uma linha do arquivo está fora da regra. A lista inteira é recusada, para o banco nunca ficar com metade dela."""


def _conferir(exigencia: Any, linha: int, campos: Sequence[str] = CAMPOS,
              normas: Sequence[str] = NORMAS) -> dict[str, Any]:
    if not isinstance(exigencia, dict) or set(exigencia) != set(campos):
        raise ListaInvalida(f"linha {linha}: os campos tem de ser {list(campos)}")
    for campo in campos:
        valor = exigencia[campo]
        if valor is None and campo in _PODEM_FALTAR:
            continue
        if campo in _INTEIROS:
            if type(valor) is not int:
                raise ListaInvalida(f"linha {linha}: {campo} tem de ser numero inteiro")
        elif not isinstance(valor, str) or not valor.strip():
            raise ListaInvalida(f"linha {linha}: {campo} tem de ser texto")
    for campo, aceitos in (("documento", DOCUMENTOS), ("norma", normas), ("quando_se_aplica", QUANDO), ("conferencia", CONFERENCIAS)):
        if exigencia[campo] not in aceitos:
            raise ListaInvalida(f"linha {linha}: {campo} tem de ser um de {list(aceitos)}")
    if (exigencia["quando_se_aplica"] == "sempre") != (exigencia["condicao"] is None):
        raise ListaInvalida(f"linha {linha}: a condicao e obrigatoria, menos quando a exigencia vale sempre")
    if "tribunal" in campos and exigencia["tribunal"] != TRIBUNAL_DA_NORMA[exigencia["norma"]]:
        raise ListaInvalida(f"linha {linha}: o tribunal tem de ser o da norma {exigencia['norma']}")
    return exigencia


def carregar(caminho: Path = LISTA_PADRAO) -> list[dict[str, Any]]:
    """As exigências do arquivo, conferidas uma a uma. Chave repetida, campo que falta ou valor fora da lista recusa o arquivo."""
    return _ler(caminho, CAMPOS, NORMAS)


def carregar_decisoes(caminho: Path = DECISOES_PADRAO) -> list[dict[str, Any]]:
    """As exigências vindas de decisões de tribunal, conferidas como as outras, com link e tribunal a mais em cada linha."""
    return _ler(caminho, CAMPOS_DECISAO, NORMAS_DAS_DECISOES)


def _ler(caminho: Path, campos: Sequence[str], normas: Sequence[str]) -> list[dict[str, Any]]:
    lista = [_conferir(json.loads(texto), linha, campos, normas)
             for linha, texto in enumerate(caminho.read_text(encoding="utf-8").split("\n"), start=1) if texto.strip()]
    chaves = [e["chave"] for e in lista]
    repetidas = sorted({c for c in chaves if chaves.count(c) > 1})
    if repetidas:
        raise ListaInvalida(f"chave repetida: {repetidas}")
    if not lista:
        raise ListaInvalida("a lista esta vazia")
    return lista


def gravar(con: db.Conexao, lista: Sequence[Mapping[str, Any]], campos: Sequence[str] = CAMPOS,
           normas: Sequence[str] = NORMAS) -> dict[str, int]:
    """Deixa a tabela igual à lista, sem apagar linha, e devolve quantas exigências entraram, mudaram e foram retiradas.

    Só as linhas das normas desta lista podem ser retiradas: a carga das decisões não mexe nas 444 da lei e dos decretos, e
    a carga da lei e dos decretos não mexe nas das decisões."""
    agora = db.agora_iso()
    novas = mudadas = 0
    sql = _GRAVAR if tuple(campos) == CAMPOS else _GRAVAR_DECISAO
    with db.escrever(con):
        for exigencia in lista:
            gravada = con.execute(sql, (*(exigencia[c] for c in campos), agora, agora)).fetchone()
            if gravada is not None:
                novas += bool(gravada["nova"])
                mudadas += not gravada["nova"]
        retiradas = con.execute(
            "UPDATE exigencia_do_documento_da_compra SET retirada_em = %s "
            "WHERE retirada_em IS NULL AND norma = ANY(%s) AND NOT chave = ANY(%s)",
            (agora, list(normas), [e["chave"] for e in lista])).rowcount
    return {"exigencias": len(lista), "novas": novas, "mudadas": mudadas, "retiradas": retiradas}


def contar(con: db.Conexao) -> dict[str, Any]:
    """Só lê e só conta, sem devolver nenhum texto de exigência: as exigências em vigor (retirada_em vazia), a soma por tribunal
    (a lei e os decretos não têm tribunal e entram em sem_tribunal, então a soma fecha com o total), por documento e por norma
    (lei, decreto, decisao_tce_mg, decisao_tcu), mais quantas já saíram do arquivo."""
    def agrupar(coluna: str, vazio: str | None = None) -> dict[str, int]:
        expressao = coluna if vazio is None else f"COALESCE({coluna}, '{vazio}')"
        linhas = con.execute(f"SELECT {expressao} AS chave, COUNT(*) AS n FROM exigencia_do_documento_da_compra "  # noqa: S608
                             "WHERE retirada_em IS NULL GROUP BY 1 ORDER BY 1").fetchall()
        return {linha["chave"]: int(linha["n"]) for linha in linhas}
    por_tribunal = agrupar("tribunal", "sem_tribunal")
    retiradas = con.execute("SELECT COUNT(*) AS n FROM exigencia_do_documento_da_compra WHERE retirada_em IS NOT NULL").fetchone()
    return {"total": sum(por_tribunal.values()), "retiradas": int(retiradas["n"]), "por_tribunal": por_tribunal,
            "por_documento": agrupar("documento"), "por_norma": agrupar("norma")}


def textos(con: db.Conexao) -> dict[str, Any]:
    """Só lê: cada exigência em vigor (retirada_em vazia) com todos os campos do arquivo, na ordem da chave. As da lei e dos decretos
    vêm com link e tribunal vazios. São 620 linhas e perto de 0,5 MB em 23/12/2026, dentro do teto de 6 MB da resposta da função."""
    linhas = con.execute(f"SELECT {', '.join(CAMPOS_DECISAO)} FROM exigencia_do_documento_da_compra "  # noqa: S608
                         "WHERE retirada_em IS NULL ORDER BY chave").fetchall()
    return {"total": len(linhas), "exigencias": [{campo: linha[campo] for campo in CAMPOS_DECISAO} for linha in linhas]}
