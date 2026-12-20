"""Prova da busca de compra parecida dentro do banco da captação (item 0.1.12): o tempo nos 9 casos do gabarito da busca de fora, numa base de
teste com o volume da publicacao, e o tamanho e o tempo de montagem do índice da migração 0028 (20/12/2026).

O que é medido e o que é montado:
- MEDIDO: o tempo de cada etapa dentro de compra_parecida_na_captacao.buscar (campo tempos_ms da resposta), o tempo de montagem do índice
  (a migração 0028 inteira, com o índice concorrente, sobre a base já carregada) e o tamanho dele (pg_relation_size), tudo no Postgres local
  de teste (scripts/postgres_teste.sh iniciar), num esquema novo que some no fim.
- MONTADO: a base. O banco da captação do ar não é copiado. A tabela sintética tem --linhas linhas (padrão 3.390.000, as 3,39 milhões do
  ar em 20/12/2026) com a mistura de fonte, etapa, esfera e UF da amostra real e as palavras sorteadas na frequência das palavras da amostra
  real (a amostra são objetos de publicações reais lidos no ar, só leitura, pelo perfil agentes). Mais as linhas da amostra, tal como vieram,
  e as linhas reais das duas compras do gabarito que o verificador achou no ar (chafariz de Jataí e vigilância da UFMT). Palavras sorteadas
  não têm o agrupamento que o texto real tem (palavras raras que aparecem juntas), então o tempo da consulta é uma boa medida, e o que a
  consulta acha em objeto de verdade só se confere no ar, depois da migração.
Uso: ~/.venvs/contato/bin/python scripts/prova_da_busca_na_captacao.py [--amostra amostra.jsonl] [--linhas N] [--repeticoes 3]
Sem --amostra, lê 12.000 objetos no ar (24 chamadas de leitura, perfil agentes, função contato-venda-banco, operação consulta.ler).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import psycopg  # noqa: E402

import gabarito_da_busca_fora_de_contagem as gabarito  # noqa: E402

from contato import compra_parecida_na_captacao as busca  # noqa: E402
from contato import db  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
FUNCAO, REGIAO = "contato-venda-banco", "us-east-1"
COMPRAS_DO_GABARITO = ("33004540000100-1-000126/2026", "01165729000180-1-000397/2026")
HORA = "2026-12-20T10:00:00-03:00"
MEDIA_DE_PALAVRAS = (6, 26)


def ler_no_ar(sql: str, perfil: str) -> list[list]:
    carga = json.dumps({"op": "consulta.ler", "sql": sql})
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", REGIAO, "--function-name", FUNCAO, "--cli-binary-format",
                        "raw-in-base64-out", "--cli-read-timeout", "30", "--payload", carga, "/dev/stdout"], capture_output=True, text=True, check=False)
    inicio = r.stdout.find('{"ok"')
    resposta = json.JSONDecoder().raw_decode(r.stdout[inicio:])[0] if inicio >= 0 else {}
    if resposta.get("ok") is not True:
        raise SystemExit(f"a leitura no ar falhou: {str(resposta)[:200]}")
    return resposta["resultado"]["linhas"]


def amostra_do_ar(perfil: str) -> list[list]:
    linhas = []
    for _ in range(24):
        linhas += ler_no_ar("SELECT fonte, etapa, esfera, uf, objeto FROM publicacao TABLESAMPLE SYSTEM (0.03) WHERE objeto IS NOT NULL LIMIT 500", perfil)
    return linhas


def compras_do_gabarito_no_ar(perfil: str) -> list[list]:
    colunas = ("fonte, etapa, chave_origem, chave_compra, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
               "publicada_em, assinada_em, situacao")
    achadas = ler_no_ar(f"SELECT {colunas} FROM publicacao WHERE fonte = 'pncp' AND chave_origem IN ({', '.join(repr(c) for c in COMPRAS_DO_GABARITO)})", perfil)
    achadas += ler_no_ar(f"SELECT {colunas} FROM publicacao WHERE cnpj_orgao IN ('01165729000180') AND chave_compra IN ({', '.join(repr(c) for c in COMPRAS_DO_GABARITO)})", perfil)
    return achadas


def montar_a_base(con: db.Conexao, amostra: list[list], reais: list[list], linhas: int) -> None:
    """A tabela sintética: mistura e palavras da amostra, mais a amostra e as linhas reais do gabarito."""
    palavras = [p for l in amostra for p in re.findall(r"[^\W\d_]{3,}", l[4].lower())]
    sorteio = random.Random(20122026)
    tipos = [(f, e, es, uf) for f, e, es, uf, _ in amostra]
    inicio = time.time()
    with con.cursor() as cur, cur.copy(
            "COPY publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
            "assinada_em, publicada_em, chave_compra, lido_em, atualizado_em) FROM STDIN") as copia:
        for g in range(1, linhas + 1):
            f, e, es, uf = sorteio.choice(tipos)
            quantas = sorteio.randint(*MEDIA_DE_PALAVRAS)
            dia = (dt.date(2022, 1, 1) + dt.timedelta(days=sorteio.randrange(1800))).isoformat()
            cnpj = f"{g % 99999999:014d}"
            copia.write_row((f, f"sint-{g}", e, cnpj, f"Orgao {g % 5000}", es, uf, f"Cidade {g % 3000}", " ".join(sorteio.choices(palavras, k=quantas)),
                             1000 + g % 100000, 900 + g % 90000, dia if e == "contrato" else None,
                             None if (e == "contrato" and f == "tce_mg") else f"{dia}T10:00:00-03:00",
                             f"{cnpj}-1-{g % 9000}/2025" if (f == "pncp" and e == "contrato") else None, HORA, HORA))
    print(f"linhas sintéticas: {linhas} em {time.time() - inicio:.0f} s", flush=True)
    for n, (f, e, es, uf, objeto) in enumerate(amostra):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, esfera, uf, objeto, publicada_em, lido_em, atualizado_em) VALUES "
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (f, f"real-{n}", e, es, uf, objeto, "2025-06-01T10:00:00-03:00" if f != "tce_mg" else None, HORA, HORA))
    for l in reais:
        (fonte, etapa, chave, chave_compra, cnpj, orgao, esfera, uf, municipio, objeto, v_est, v_fin, pub, ass, sit) = l
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, chave_compra, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, "
                    "valor_final, publicada_em, assinada_em, situacao, lido_em, atualizado_em) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING", (fonte, chave, etapa, chave_compra, cnpj, orgao, esfera, uf, municipio, objeto, v_est, v_fin, pub, ass, sit, HORA, HORA))
    con.execute("ANALYZE publicacao")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--amostra", type=Path, default=None)
    ap.add_argument("--linhas", type=int, default=3_390_000)
    ap.add_argument("--repeticoes", type=int, default=3)
    ap.add_argument("--perfil", default="agentes")
    ap.add_argument("--manter", action="store_true")
    a = ap.parse_args()
    if a.amostra and a.amostra.exists():
        amostra = [json.loads(l) for l in a.amostra.read_text().splitlines() if l.strip()]
    else:
        amostra = amostra_do_ar(a.perfil)
        if a.amostra:
            a.amostra.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in amostra))
    reais = compras_do_gabarito_no_ar(a.perfil)
    print(f"amostra real: {len(amostra)} objetos. Linhas reais do gabarito: {len(reais)}", flush=True)
    esquema = f"captacao_indice_{int(time.time())}"
    with psycopg.connect(URL_TESTE, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {esquema}")
    url = f"{URL_TESTE}?options=-c%20search_path%3D{esquema}"
    antes = Path(tempfile.mkdtemp())
    ultima = max(int(p.name[:4]) for p in db.PASTA_MIGRACOES.glob("*.sql"))
    for p in db.PASTA_MIGRACOES.glob("*.sql"):
        if int(p.name[:4]) < ultima:
            shutil.copy(p, antes / p.name)
    con = db.conectar("venda", url, pasta_migracoes=antes)
    try:
        montar_a_base(con, amostra, reais, a.linhas)
        tabela = con.execute("SELECT pg_size_pretty(pg_table_size('publicacao')) AS t, count(*) AS n FROM publicacao").fetchone()
        print(f"publicacao: {tabela['n']} linhas, tabela {tabela['t']}", flush=True)
        t = time.time()
        aplicadas = db.migrar(con, db.PASTA_MIGRACOES)
        montagem = time.time() - t
        indice = con.execute("SELECT pg_relation_size('idx_publicacao_palavras_do_objeto') AS b, pg_size_pretty(pg_relation_size('idx_publicacao_palavras_do_objeto')) AS t, "
                             "i.indisvalid AS ok FROM pg_index i WHERE i.indexrelid = 'idx_publicacao_palavras_do_objeto'::regclass").fetchone()
        print(f"migração {aplicadas} (índice concorrente incluído) em {montagem:.0f} s. Índice: {indice['t']} ({indice['b']} bytes), válido: {indice['ok']}. "
              f"Por linha: {indice['b'] / tabela['n']:.1f} bytes. Estimativa para 3,39 milhões de linhas do ar: "
              f"{indice['b'] / tabela['n'] * 3_390_000 / 1e6:.0f} MB", flush=True)
        todos = []
        for numero, caso in enumerate(gabarito.CASOS, start=1):
            melhor, resposta = None, None
            for _ in range(a.repeticoes):
                resposta = busca.buscar(con, objeto=caso["objeto"])
                melhor = resposta if melhor is None or resposta["tempos_ms"]["total"] < melhor["tempos_ms"]["total"] else melhor
            todos.append(melhor["tempos_ms"]["total"])
            por_grupo = {g: [c for c in melhor["compras"] if c["grupo"] == g] for g in busca.GRUPOS}
            topo = {g: (f"{l[0]['semelhanca']:.3f} {l[0]['baixar']['compra']['chave'] if l[0]['baixar'] and l[0]['baixar']['compra'] else l[0]['chave_origem']}"
                        if l else "-") for g, l in por_grupo.items()}
            print(f"caso {numero} ({caso['nome'][:40]}): {melhor['tempos_ms']} candidatas {melhor['candidatas_lidas']}, achadas "
                  f"{ {g: len(l) for g, l in por_grupo.items()} }, topo {topo}", flush=True)
        print(f"total por caso (ms): mediana {statistics.median(todos):.0f}, pior {max(todos):.0f}. Teto: 500 ms")
        for chave in COMPRAS_DO_GABARITO:
            print("a compra do gabarito", chave, "foi achada pelo caso", [
                n for n, caso in enumerate(gabarito.CASOS, start=1)
                if any((c["baixar"] or {}).get("compra", {}) and c["baixar"]["compra"]["chave"] == chave for c in busca.buscar(con, objeto=caso["objeto"])["compras"])])
    finally:
        con.close()
        if not a.manter:
            with psycopg.connect(URL_TESTE, autocommit=True) as c:
                c.execute(f"DROP SCHEMA {esquema} CASCADE")
        else:
            print("esquema mantido:", esquema)


if __name__ == "__main__":
    main()
