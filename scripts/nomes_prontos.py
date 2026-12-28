"""Pergunta antes ao modelo os outros nomes de cada coisa que Contagem já comprou, para a busca não esperar por eles (27/12/2026).

Para que serve: a primeira busca por uma palavra esperava os nomes da coisa (contato/nomes_da_coisa.py) por volta de 1 s. Com eles prontos na tabela que já guarda a resposta do
modelo (resposta_guardada_do_modelo), a lista sai inteira de uma vez só.
O que consome: os títulos das compras de Contagem, as palavras dos documentos delas e o catálogo federal de itens, só para ler, numa cópia do banco. Só entra a palavra que começa o
nome de um item do catálogo, que é como ele diz o substantivo, e está num título ou num documento.
O que sai: contato/dados/nomes_da_coisa.jsonl, que vai no pacote. A rotina das 23:50 (contato/lambdas/compras_copia.py) põe na tabela o que está nele.
Quem usa: quem muda o modelo ou a pergunta dos nomes, no Mac, pela assinatura (claude -p), sem chave paga. Ele não roda na nuvem.
Uso: python -m scripts.nomes_prontos --banco URL [--segundos 85] [--quantas 100] [--juntos 8]. Cada resposta vai para o arquivo na hora em que chega, e por isso ele pode parar
e voltar: a palavra que já está no arquivo não é perguntada outra vez. Quando a pergunta muda, ele recomeça do zero.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from contato import db, juiz_da_base_de_leitura as juiz, nomes_da_coisa, palavra_inteira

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


def responder(palavra: str, chamada: Any = pela_assinatura) -> dict[str, Any]:
    """Os nomes da palavra, com a mesma conta da tela: BASTAM respostas, e valem os nomes que mais delas deram."""
    juntos = juiz.juntar_os_nomes([juiz.nomes_da_coisa(palavra, "", chamada) for _ in range(juiz.BASTAM)])
    return {"palavra": palavra, "nomes": juntos["nomes"], "comum": juntos["comum"]}


def gravar(linhas: dict[str, dict[str, Any]], arquivo: Path) -> None:
    """O arquivo inteiro, na ordem do alfabeto, com a marca da pergunta na primeira linha."""
    novo = arquivo.with_suffix(".tmp")
    novo.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in [{"pergunta": nomes_da_coisa.marca_da_pergunta()}, *(linhas[p] for p in sorted(linhas))]), encoding="utf-8")
    novo.replace(arquivo)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--quantas", type=int, default=0)
    p.add_argument("--segundos", type=int, default=0, help="depois destes segundos nenhuma palavra nova é perguntada")
    p.add_argument("--juntos", type=int, default=8)
    p.add_argument("--arquivo", type=Path, default=nomes_da_coisa.PRONTOS)
    o = p.parse_args()
    todas = as_palavras(db.abrir(o.banco))
    linhas = {x["palavra"]: x for x in nomes_da_coisa.linhas_prontas(o.arquivo)}
    gravar(linhas, o.arquivo)
    faltam = [w for w in todas if w not in linhas]
    agora, inicio, caidas = faltam[:o.quantas] if o.quantas else faltam, time.time(), 0

    def uma(palavra: str) -> dict[str, Any] | None:
        if o.segundos and time.time() - inicio > o.segundos:
            return {}
        try:
            return responder(palavra)
        except (juiz.ErroDoJuiz, subprocess.TimeoutExpired, ValueError):
            return None
    with open(o.arquivo, "a", encoding="utf-8") as f, ThreadPoolExecutor(o.juntos) as fila:
        for pronta in as_completed([fila.submit(uma, w) for w in agora]):
            r = pronta.result()
            caidas += r is None
            if r:
                linhas[r["palavra"]] = r
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
    gravar(linhas, o.arquivo)
    levou, feitas = time.time() - inicio, sum(w in linhas for w in agora)
    print(f"{len(todas)} palavras, {len(linhas)} no arquivo, {feitas} feitas agora, {caidas} caíram, {levou:.0f} s. Faltam {len(faltam) - feitas}, "
          f"que levam {(len(faltam) - feitas) * levou / max(feitas, 1) / 60:.0f} minutos neste passo.")


if __name__ == "__main__":
    main()
