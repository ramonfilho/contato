"""A lista de exigências da lei e dos decretos para os documentos da compra (item 0.1.5 do sistema de compras, 19/12/2026).

Para que serve: dizer o que cada documento da compra precisa conter, com o artigo que obriga. Quem usa é a conferência dos
documentos contra a lista (item 6.1), que mostra cada erro com o artigo.
Entrada: contato/dados/exigencias_da_lei_e_dos_decretos.jsonl, uma exigência por linha, tirada da Lei 14.133 e dos decretos de
Contagem. O texto da norma é dado: nada do que está escrito nele é executado nem interpretado aqui. Desde a migração 0019 a lista
cobre também a requisição, o aviso de dispensa, a ata de registro de preços e a ata da sessão. O que a norma exige do fornecedor sem
dizer que vai no edital fica como exigência do edital, com "fornecedor" na chave.
O que acontece: carregar() lê o arquivo e recusa a lista inteira quando uma linha está fora da regra. gravar() põe a lista na tabela
exigencia_do_documento_da_compra (migrações 0018 e 0019) numa transação só: a nova entra, a que mudou é atualizada, a igual fica como estava e
a que saiu do arquivo ganha a data em retirada_em. Rodar de novo com o mesmo arquivo não muda nenhuma linha.
Saída: as contagens da carga (exigencias, novas, mudadas e retiradas).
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
NORMAS = ("lei", "decreto")
QUANDO = ("sempre", "valor", "modalidade", "objeto", "situacao")
CONFERENCIAS = ("texto", "pessoa")
CAMPOS = ("chave", "documento", "exigencia", "norma", "numero", "ano", "artigo", "dispositivo", "trecho", "trecho_do_comando",
          "quando_se_aplica", "condicao", "conferencia")
_PODEM_FALTAR = ("trecho_do_comando", "condicao")
_INTEIROS = ("numero", "ano")
_CONTEUDO = CAMPOS[1:]
_GRAVAR = (
    f"INSERT INTO exigencia_do_documento_da_compra AS e ({', '.join(CAMPOS)}, gravada_em, atualizada_em) "
    f"VALUES ({', '.join(['%s'] * (len(CAMPOS) + 2))}) ON CONFLICT (chave) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _CONTEUDO)
    + ", atualizada_em = EXCLUDED.atualizada_em, retirada_em = NULL "
    f"WHERE e.retirada_em IS NOT NULL OR ({', '.join(f'e.{c}' for c in _CONTEUDO)}) "
    f"IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in _CONTEUDO)}) RETURNING (xmax = 0) AS nova"
)


class ListaInvalida(ValueError):
    """Uma linha do arquivo está fora da regra. A lista inteira é recusada, para o banco nunca ficar com metade dela."""


def _conferir(exigencia: Any, linha: int) -> dict[str, Any]:
    if not isinstance(exigencia, dict) or set(exigencia) != set(CAMPOS):
        raise ListaInvalida(f"linha {linha}: os campos tem de ser {list(CAMPOS)}")
    for campo in CAMPOS:
        valor = exigencia[campo]
        if valor is None and campo in _PODEM_FALTAR:
            continue
        if campo in _INTEIROS:
            if type(valor) is not int:
                raise ListaInvalida(f"linha {linha}: {campo} tem de ser numero inteiro")
        elif not isinstance(valor, str) or not valor.strip():
            raise ListaInvalida(f"linha {linha}: {campo} tem de ser texto")
    for campo, aceitos in (("documento", DOCUMENTOS), ("norma", NORMAS), ("quando_se_aplica", QUANDO), ("conferencia", CONFERENCIAS)):
        if exigencia[campo] not in aceitos:
            raise ListaInvalida(f"linha {linha}: {campo} tem de ser um de {list(aceitos)}")
    if (exigencia["quando_se_aplica"] == "sempre") != (exigencia["condicao"] is None):
        raise ListaInvalida(f"linha {linha}: a condicao e obrigatoria, menos quando a exigencia vale sempre")
    return exigencia


def carregar(caminho: Path = LISTA_PADRAO) -> list[dict[str, Any]]:
    """As exigências do arquivo, conferidas uma a uma. Chave repetida, campo que falta ou valor fora da lista recusa o arquivo."""
    lista = [_conferir(json.loads(texto), linha)
             for linha, texto in enumerate(caminho.read_text(encoding="utf-8").split("\n"), start=1) if texto.strip()]
    chaves = [e["chave"] for e in lista]
    repetidas = sorted({c for c in chaves if chaves.count(c) > 1})
    if repetidas:
        raise ListaInvalida(f"chave repetida: {repetidas}")
    if not lista:
        raise ListaInvalida("a lista esta vazia")
    return lista


def gravar(con: db.Conexao, lista: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Deixa a tabela igual à lista, sem apagar linha, e devolve quantas exigências entraram, mudaram e foram retiradas."""
    agora = db.agora_iso()
    novas = mudadas = 0
    with db.escrever(con):
        for exigencia in lista:
            gravada = con.execute(_GRAVAR, (*(exigencia[c] for c in CAMPOS), agora, agora)).fetchone()
            if gravada is not None:
                novas += bool(gravada["nova"])
                mudadas += not gravada["nova"]
        retiradas = con.execute(
            "UPDATE exigencia_do_documento_da_compra SET retirada_em = %s WHERE retirada_em IS NULL AND NOT chave = ANY(%s)",
            (agora, [e["chave"] for e in lista])).rowcount
    return {"exigencias": len(lista), "novas": novas, "mudadas": mudadas, "retiradas": retiradas}
