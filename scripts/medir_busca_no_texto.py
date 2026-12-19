"""Mede a busca no texto dos documentos com o volume real do piloto de Contagem (18/12/2026, migração 0013).

Entrada: a pasta da cópia local da leitura (compras.json e arquivos_baixados/, de ~/Desktop/bring_data/leitura_do_piloto_2026-12-18),
e o Postgres de teste (scripts/postgres_teste.sh iniciar). Nenhum dado vai para a nuvem e nenhum modelo é chamado.
O que acontece: cria um esquema novo no banco de teste, aplica as migrações do piloto, grava as compras e o texto de cada arquivo
pelo mesmo caminho do leitor (documentos_da_compra.gravar e gravar_texto), e, se faltarem compras com documento para chegar a
`--compras`, repete os textos reais em compras sem documento (o texto repetido conta como volume, não como dado novo). Depois mede cada
busca (a mediana de 7 rodadas, com o cache do Postgres quente) e o espaço que o texto e os índices ocupam.
Saída: uma tabela no terminal, e o esquema é apagado no fim (use --manter para ficar com ele).

Uso: ~/.venvs/contato/bin/python scripts/medir_busca_no_texto.py [--pasta DIR] [--compras 270]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contato import acesso_do_piloto as acesso  # noqa: E402
from contato import busca_do_piloto, db, documentos_da_compra  # noqa: E402
from contato import referencia_ao_plano as regra  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402

PASTA_PADRAO = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"
URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
NOME_DO_ARQUIVO = re.compile(r"orgaos_(\d{14})_compras_(\d{4})_(\d+)_arquivos_(\d+)\.bin$")
BUSCAS = [
    ("palavra só do edital (exata)", "fotopolimerizavel"),
    ("palavra só do edital, acento e maiúscula", "Fotopolimerizável"),
    ("plural digitado, texto no singular", "extintores"),
    ("singular digitado, texto no plural", "bomba"),
    ("erro de digitação", "cremaleira"),
    ("duas palavras", "tonner impressora"),
    ("sem resultado", "xyzzyqwerty"),
    ("palavra comum (muitos documentos)", "contratacao"),
]


def _texto(caminho: Path):
    try:
        lido = regra.texto_do_arquivo(caminho.read_bytes())
    except Exception:  # noqa: BLE001 - arquivo que a biblioteca não abre fica fora da medição
        return caminho.name, None
    return caminho.name, lido.texto if lido.situacao is None and lido.texto.strip() else None


def main() -> None:
    uso = argparse.ArgumentParser()
    uso.add_argument("--pasta", type=Path, default=PASTA_PADRAO)
    uso.add_argument("--compras", type=int, default=270)
    uso.add_argument("--manter", action="store_true")
    a = uso.parse_args()
    compras = json.loads((a.pasta / "compras.json").read_text())[: a.compras]
    chaves = {c["chave_origem"] for c in compras}
    arquivos = sorted((a.pasta / "arquivos_baixados").glob("*.bin"))
    print(f"{len(compras)} compras, {len(arquivos)} arquivos baixados. Tirando o texto (uns 90 s)...", flush=True)
    t0 = time.time()
    with Pool(4) as pool:
        textos = dict(pool.map(_texto, arquivos))
    print(f"texto tirado em {time.time() - t0:.0f} s", flush=True)

    esquema = f"medida_{int(time.time())}"
    import psycopg
    with psycopg.connect(URL_TESTE, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {esquema}")
    con = db.conectar("compras", f"{URL_TESTE}?options=-c%20search_path%3D{esquema}", pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@medida.invalid", nome="Central", papel="central", senha_clara="x" * 40, ve_custo=True)
    usuario = con.execute("SELECT id FROM usuario WHERE email = 'central@medida.invalid'").fetchone()["id"]
    colunas = [r["column_name"] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'compra_publicada_do_orgao'").fetchall()]
    with db.escrever(con):
        for c in compras:
            usadas = [k for k in c if k in colunas]
            con.execute(f"INSERT INTO compra_publicada_do_orgao ({', '.join(usadas)}) VALUES ({', '.join(['%s'] * len(usadas))})", [c[k] for k in usadas])

    reais = []
    for nome, texto in textos.items():
        achou = NOME_DO_ARQUIVO.search(nome)
        if not achou or texto is None:
            continue
        chave = f"{achou.group(1)}-1-{int(achou.group(3)):06d}/{achou.group(2)}"
        if chave in chaves:
            reais.append((chave, int(achou.group(4)), texto))
    com_documento = {c for c, _, _ in reais}
    sobras = [c["chave_origem"] for c in compras if c["chave_origem"] not in com_documento]
    repetidos = [(chave, 1, reais[i % len(reais)][2]) for i, chave in enumerate(sobras)] if reais else []
    print(f"{len(reais)} documentos reais em {len(com_documento)} compras, mais {len(repetidos)} textos repetidos", flush=True)
    t0 = time.time()
    for chave, sequencial, texto in reais + repetidos:
        documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
            {"sequencial_documento": sequencial, "tipo_id": 2, "tipo_nome": "Edital", "titulo": f"Edital {sequencial}.pdf", "situacao": "nao_citou"}])
        documentos_da_compra.gravar_texto(con, chave_compra=chave, sequencial_documento=sequencial, texto=texto)
    print(f"gravação (texto, índices e palavras): {time.time() - t0:.1f} s", flush=True)
    con.execute("ANALYZE")

    tamanho = con.execute(
        "SELECT count(*) AS docs, sum(caracteres) AS caracteres, pg_size_pretty(pg_total_relation_size('texto_do_documento_da_compra')) AS total, "
        "pg_size_pretty(pg_relation_size('texto_do_documento_da_compra')) AS tabela, "
        "pg_size_pretty(pg_indexes_size('texto_do_documento_da_compra')) AS indices, "
        "(SELECT count(*) FROM palavra_dos_documentos) AS palavras FROM texto_do_documento_da_compra").fetchone()
    print("volume:", dict(tamanho))
    print(f"{'busca':45} {'termo':20} {'mediana ms':>10} {'máx ms':>8} {'docs':>5} {'1º acerto':>10}")
    for rotulo, termo in BUSCAS:
        tempos = []
        for _ in range(7):
            t = time.perf_counter()
            r = busca_do_piloto.buscar(con, usuario, termo)
            tempos.append((time.perf_counter() - t) * 1000)
        docs = next(g for g in r["grupos"] if g["tipo"] == "documento")
        print(f"{rotulo:45} {termo:20} {statistics.median(tempos):10.0f} {max(tempos):8.0f} {docs['total']:5d} "
              f"{(docs['itens'][0]['acerto'] if docs['itens'] else '-'):>10}")
    if not a.manter:
        con.close()
        with psycopg.connect(URL_TESTE, autocommit=True) as c:
            c.execute(f"DROP SCHEMA {esquema} CASCADE")


if __name__ == "__main__":
    main()
