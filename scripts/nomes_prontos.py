"""Pergunta antes ao modelo os outros nomes de cada coisa que Contagem já comprou, para a busca não esperar por eles (27/12/2026).

Para que serve: a primeira busca por uma palavra esperava os nomes da coisa (contato/nomes_da_coisa.py) por volta de 1 s. Com eles prontos na tabela que já guarda a resposta do
modelo (resposta_guardada_do_modelo), a lista sai inteira de uma vez só.
O que consome: os títulos das compras de Contagem, as palavras dos documentos delas e o catálogo federal de itens. Só entra a palavra que começa o nome de um item do catálogo, que é
como ele diz o substantivo, e está num título ou num documento. Quem usa: quem publica, no Mac, pela assinatura (claude -p), sem chave paga. Ele não roda na nuvem.
Uso: python -m scripts.nomes_prontos --banco URL [--quantas 100] [--juntos 8] [--saida nomes.json]. O que já está guardado não é perguntado outra vez, e por isso ele pode parar e voltar.
Com --saida, as respostas vão também para um arquivo, no formato da operação respostas_guardadas.guardar da função do banco.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import db, juiz_da_base_de_leitura as juiz, palavra_inteira, respostas_guardadas

CNPJ_DE_CONTAGEM = "18715508000131"
AS_PALAVRAS = """
WITH do_catalogo AS (SELECT split_part(normaliza_busca(nome), ' ', 1) AS palavra, count(*) AS itens FROM nome_do_item_no_catalogo GROUP BY 1),
     dos_titulos AS (SELECT DISTINCT unnest(regexp_split_to_array(normaliza_busca(objeto), '[^a-z]+')) AS palavra FROM compra_publicada_do_orgao WHERE cnpj_orgao = %(cnpj)s),
     dos_documentos AS (SELECT word AS palavra, ndoc FROM ts_stat(format('SELECT palavras FROM texto_do_documento_da_compra WHERE chave_compra LIKE %%L', %(cnpj)s || '%%')))
SELECT c.palavra, t.palavra IS NOT NULL AS no_titulo, coalesce(d.ndoc, 0) AS documentos
FROM do_catalogo c LEFT JOIN dos_titulos t USING (palavra) LEFT JOIN dos_documentos d USING (palavra)
WHERE c.palavra ~ '^[a-z]{4,}$' AND (t.palavra IS NOT NULL OR d.ndoc >= 2) ORDER BY no_titulo DESC, documentos DESC, c.palavra"""


def as_palavras(con: db.Conexao) -> list[str]:
    """Os substantivos do que Contagem já comprou, os dos títulos primeiro. O singular e o plural são a mesma pergunta."""
    vistas: dict[str, None] = {}
    for l in con.execute(AS_PALAVRAS, {"cnpj": CNPJ_DE_CONTAGEM}).fetchall():
        if not any(palavra_inteira.sem_acento(f) in vistas for f in palavra_inteira.formas_escritas(l["palavra"])):
            vistas[l["palavra"]] = None
    return list(vistas)


def pela_assinatura(_chave: str, corpo: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as vazia:
        saida = subprocess.run(["claude", "-p", "--model", corpo["model"], "--effort", "medium", "--thinking", "disabled", "--output-format", "json", "--setting-sources", "project", "--system-prompt",
                                corpo["system"], "--tools", "", "--strict-mcp-config", "--no-session-persistence"], input=corpo["messages"][0]["content"], capture_output=True, text=True,
                               timeout=90, cwd=vazia, env={**os.environ, "CLAUDE_CODE_EXTRA_BODY": json.dumps({"thinking": {"type": "disabled"}, "context_management": {"edits": []},
                                                                                                              "max_tokens": corpo["max_tokens"]})}).stdout
    dito = json.loads(saida or "{}")
    if dito.get("is_error") or "result" not in dito:
        raise juiz.ErroDoJuiz("a assinatura nao respondeu")
    return {"content": [{"type": "text", "text": dito["result"]}], "stop_reason": "end_turn", "usage": {}}


def responder(palavra: str, chamada: Any = pela_assinatura) -> dict[str, dict]:
    """{chave: resposta} da palavra, no singular e no plural, com a mesma conta da tela: BASTAM respostas, e valem os nomes que mais delas deram."""
    respostas = [juiz.nomes_da_coisa(palavra, "", chamada) for _ in range(juiz.BASTAM)]
    juntos = {**juiz.juntar_os_nomes(respostas), "custo_usd": 0.0}
    return {juiz.chave_dos_nomes(forma): juntos for forma in dict.fromkeys([palavra, *palavra_inteira.formas_escritas(palavra)])}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--quantas", type=int, default=0)
    p.add_argument("--juntos", type=int, default=8)
    p.add_argument("--saida")
    o = p.parse_args()
    con = db.abrir(o.banco)
    todas = as_palavras(con)
    chaves = {w: juiz.chave_dos_nomes(w) for w in todas}
    prontas = set()
    for i in range(0, len(todas), 20):
        prontas |= set(respostas_guardadas.ler(con, [chaves[w] for w in todas[i:i + 20]]))
    faltam = [w for w in todas if chaves[w] not in prontas]
    agora, inicio, feitas, caidas, guardadas = faltam[:o.quantas] if o.quantas else faltam, time.time(), 0, 0, {}

    def uma(palavra: str) -> dict[str, dict]:
        try:
            return responder(palavra)
        except (juiz.ErroDoJuiz, subprocess.TimeoutExpired, ValueError):
            return {}
    with ThreadPoolExecutor(o.juntos) as fila:
        for r in fila.map(uma, agora):
            if r:
                respostas_guardadas.guardar(con, r)
                con.commit()
                guardadas.update(r)
            feitas, caidas = feitas + bool(r), caidas + (not r)
    if o.saida and guardadas:
        with open(o.saida, "w", encoding="utf-8") as f:
            json.dump({"op": "respostas_guardadas.guardar", "respostas": guardadas}, f, ensure_ascii=False)
    levou = time.time() - inicio
    print(f"{len(todas)} palavras, {len(prontas)} já prontas, {feitas} feitas agora, {caidas} caíram, {levou:.0f} s. Faltam {len(faltam) - feitas}, "
          f"que levam {(len(faltam) - feitas) * levou / max(feitas, 1) / 60:.0f} minutos neste passo.")


if __name__ == "__main__":
    main()
