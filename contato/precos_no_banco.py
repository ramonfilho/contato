"""Grava a base de preços no banco, em lotes (27/12/2026, migração 0058).

Entrada: linhas de Preco (contato/precos_do_tribunal.py). Na nuvem elas chegam num texto só, comprimido, porque o banco do ar só recebe pela função dele.
O que acontece: cada lote vai para uma tabela de passagem, o órgão e a empresa novos ganham linha, e o preço entra ou é trocado pela chave dele. Mandar o mesmo lote de novo
não repete nada. `contar_palavras` refaz a contagem que dá peso às palavras, numa amostra de 1 em 20 descrições.
Saída: {"recebidas": n, "gravadas": n}.
"""
from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
from collections.abc import Iterable
from typing import Any

from contato import db
from contato.busca_de_precos import VETOR
from contato.precos_do_tribunal import Preco

LOTE = 25_000      # linhas por pedido: comprimidas dão uns 1,5 MB, dentro dos 6 MB que a função recebe


def numero_da_chave(fonte: str, chave: str) -> int:
    """Do Tribunal vale o número do item lá. Do Portal, um número negativo tirado da chave, para os dois nunca se encontrarem."""
    return int(chave) if fonte == "tribunal" else -(int.from_bytes(hashlib.blake2b(chave.encode(), digest_size=7).digest()) + 1)


def empacotar(precos: Iterable[Preco]) -> str:
    texto = io.StringIO()
    csv.writer(texto).writerows((numero_da_chave(p.fonte, p.chave), *p[2:]) for p in precos)
    return base64.b64encode(gzip.compress(texto.getvalue().encode("utf-8"), 6)).decode("ascii")


def gravar(con: db.Conexao, pacote: str) -> dict[str, Any]:
    with db.escrever(con), con.cursor() as cur:
        # o índice das palavras guarda o que chega numa lista de espera de até 4 MB, e toda procura relê a lista inteira: com ela cheia a compra com 10 itens levou 10 vezes mais. Aqui ela fica em 64 kB
        cur.execute("SET LOCAL gin_pending_list_limit = 64")
        cur.execute("CREATE TEMP TABLE passagem (id bigint, dia date, orgao text, cidade text, uf text, cnpj text, empresa text, compra text, descricao text, unidade text, "
                    "quantidade real, preco numeric) ON COMMIT DROP")
        with cur.copy("COPY passagem FROM STDIN (FORMAT csv)") as copia:
            copia.write(gzip.decompress(base64.b64decode(pacote)))
        cur.execute("INSERT INTO orgao_do_preco (nome, cidade, uf) SELECT DISTINCT orgao, cidade, uf FROM passagem ON CONFLICT DO NOTHING")
        cur.execute("INSERT INTO empresa_do_preco (cnpj, nome) SELECT cnpj, max(empresa) FROM passagem WHERE cnpj IS NOT NULL AND empresa IS NOT NULL GROUP BY cnpj ON CONFLICT DO NOTHING")
        cur.execute("""
            INSERT INTO preco_de_compra_concluida (id, orgao_id, empresa_id, dia, quantidade, preco, unidade, compra, descricao)
            SELECT DISTINCT ON (p.id) p.id, o.id, e.id, p.dia, p.quantidade, round(p.preco, 4), p.unidade, p.compra, p.descricao
            FROM passagem p JOIN orgao_do_preco o ON (o.nome, o.cidade, o.uf) = (p.orgao, p.cidade, p.uf) LEFT JOIN empresa_do_preco e ON e.cnpj = p.cnpj
            WHERE round(p.preco, 4) > 0 AND p.preco < 1e9
            ON CONFLICT (id) DO UPDATE SET orgao_id = EXCLUDED.orgao_id, empresa_id = EXCLUDED.empresa_id, dia = EXCLUDED.dia, quantidade = EXCLUDED.quantidade,
              preco = EXCLUDED.preco, unidade = EXCLUDED.unidade, compra = EXCLUDED.compra, descricao = EXCLUDED.descricao""")
        gravadas = cur.rowcount
        cur.execute("SELECT count(*) AS n FROM passagem")
        return {"recebidas": cur.fetchone()["n"], "gravadas": gravadas}


def contar_palavras(con: db.Conexao, parte: float = 5) -> dict[str, Any]:
    """Refaz palavra_dos_precos numa amostra. Roda uma vez no fim da carga. O usuário do ar grava e troca, mas não apaga linha: a palavra que saiu da amostra
    fica com 1, que é o que a busca já dá à palavra que ela não acha na tabela (contato/busca_de_precos.py, palavras)."""
    with db.escrever(con), con.cursor() as cur:
        cur.execute("""
            WITH contadas AS MATERIALIZED (SELECT word AS palavra, ceil(ndoc * %s)::int AS vezes FROM ts_stat(%s) WHERE ndoc >= %s),
              sairam AS (UPDATE palavra_dos_precos p SET vezes = 1 WHERE p.vezes > 1 AND NOT EXISTS (SELECT 1 FROM contadas c WHERE c.palavra = p.palavra))
            INSERT INTO palavra_dos_precos (palavra, vezes) SELECT palavra, vezes FROM contadas
            ON CONFLICT (palavra) DO UPDATE SET vezes = EXCLUDED.vezes""", (
            100 / parte, f"SELECT {VETOR.format('descricao')} FROM preco_de_compra_concluida TABLESAMPLE BERNOULLI ({float(parte)}) REPEATABLE (7)", 2 if parte < 100 else 1))
        return {"palavras": cur.rowcount}
