"""A prova de que o filtro da Receita no Spark grava o mesmo que o filtro Python, numa amostra real de até 50 mil linhas.

    CONTATO_RECEITA_COMPARTILHAMENTO=<identificador do link público> \\
        python analises/receita_spark_prova.py <pasta de trabalho fora do repositório> [--mes 2026-10] [--manter]

Entrada: os zips do cadastro de CNPJ no servidor da Receita, lidos em fluxo e só em parte. Dos Estabelecimentos 1, 2 e 3
o script lê os primeiros MB (pedido com Range), e das Empresas 1 e 2 lê o arquivo inteiro em fluxo, sem gravar, porque o
CNPJ básico de um órgão só aparece num dos dez arquivos. Nada é carregado inteiro na memória, e a pasta
dados/sistemas/cnpj do Escritório não é lida.
O que acontece:
1- a amostra: de cada fluxo de Estabelecimentos ficam todas as linhas com o CNAE 8411600 (qualquer UF e situação) e uma
   linha a cada 20 das outras. Das Empresas ficam as linhas dos CNPJ básicos daqueles estabelecimentos e uma linha a cada
   2.000 das outras. As linhas, sem mudança nenhuma de byte, viram dez zips de cada tipo, e o total fica em até 50 mil.
2- o filtro Python (`contato.fontes.receita.preparar`) roda para as 27 UFs, uma de cada vez, como roda hoje.
3- os zips viram pedaços UTF-8 de 1.500 linhas (`carga_mapa.receita_nuvem.extrair`), e o Spark local, com 1 GB de heap e
   teto de 2 GB, roda o job do Glue (`carga_mapa.receita_spark`) para as 27 UFs numa passada. Uma linha de execução à parte
   soma, de 200 em 200 ms, a memória residente deste processo e de todos os processos filhos (o Java e os trabalhadores
   Python do Spark) e guarda o pico.
4- os arquivos das duas saídas são comparados byte a byte.
Saída: uma linha de JSON só com contagens, tempos, memória e o resumo SHA-256 de cada saída, sem nenhum dado da Receita. A
amostra é apagada no fim, salvo com --manter.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from carga_mapa import receita_nuvem, receita_spark, spark_local  # noqa: E402
from contato.fontes import receita  # noqa: E402

TETO_LINHAS = 50_000
TETO_ESTAB = 38_000
TETO_EMPRESAS = 11_000
MARCA_ALVO = b';"8411600";'


def fluxo_de_linhas(url: str, bytes_max: int | None):
    """As linhas inteiras do primeiro arquivo de um zip remoto, inflado em fluxo. Com bytes_max, só o começo (Range)."""
    cabecalhos = {**receita.cabecalho_autorizacao(), "User-Agent": "Mozilla/5.0"}
    if bytes_max:
        cabecalhos["Range"] = f"bytes=0-{bytes_max - 1}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=cabecalhos), timeout=120) as resposta:
        cab = resposta.read(30)
        assinatura, _, _, metodo, *_, n_nome, n_extra = struct.unpack("<IHHHHHIIIHH", cab)
        if assinatura != 0x04034B50 or metodo != 8:
            raise ValueError(f"zip inesperado em {url.rsplit('/', 1)[-1]}")
        resposta.read(n_nome + n_extra)
        inflador = zlib.decompressobj(-15)
        resto = b""
        while not inflador.eof:
            bloco = resposta.read(1 << 16)
            if not bloco:
                break
            *inteiras, resto = (resto + inflador.decompress(bloco)).split(b"\n")
            for linha in inteiras:
                yield linha + b"\n"
        if inflador.eof and resto:
            yield resto  # o último registro do arquivo inteiro, sem \n; no Range ele está cortado e fica de fora


def montar_amostra(pasta: Path, mes: str, mb_estab: int, partes_estab: tuple[int, ...], partes_empresas: tuple[int, ...]) -> dict:
    url = receita.URL_BASE.format(mes=mes, nome="{nome}")
    estab: list[bytes] = []
    alvos: set[bytes] = set()
    lidas_estab = 0
    for n in partes_estab:
        outras = 0
        for linha in fluxo_de_linhas(url.format(nome=f"Estabelecimentos{n}"), mb_estab * 1024 * 1024):
            lidas_estab += 1
            if MARCA_ALVO in linha:
                estab.append(linha)
                alvos.add(linha[1:9])
            else:
                outras += 1
                if outras % 20 == 0:
                    estab.append(linha)
            if len(estab) >= TETO_ESTAB:
                break
    empresas: list[bytes] = []
    lidas_empresas = casadas = 0
    for n in partes_empresas:
        for linha in fluxo_de_linhas(url.format(nome=f"Empresas{n}"), None):
            lidas_empresas += 1
            if linha[1:9] in alvos and linha[:1] == b'"':
                empresas.append(linha)
                casadas += 1
            elif lidas_empresas % 2000 == 0 and len(empresas) < TETO_EMPRESAS - len(alvos):
                empresas.append(linha)
    total = len(estab) + len(empresas)
    if total > TETO_LINHAS:
        raise ValueError(f"a amostra passou de {TETO_LINHAS} linhas: {total}")
    for tipo, linhas, interno in (("Estabelecimentos", estab, "ESTABELE"), ("Empresas", empresas, "EMPRECSV")):
        fatia = -(-len(linhas) // 10)
        for n in receita.PARTES:
            with zipfile.ZipFile(pasta / "receita" / f"{tipo}{n}.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(f"AMOSTRA{n}.{interno}", b"".join(linhas[n * fatia:(n + 1) * fatia]))
    return {"linhas_lidas_estab": lidas_estab, "linhas_lidas_empresas": lidas_empresas, "amostra_estab": len(estab),
            "amostra_empresas": len(empresas), "amostra_total": total, "estab_cnae_8411600": len(alvos),
            "empresas_casadas": casadas}


class Medidor(threading.Thread):
    """O pico da soma da memória residente deste processo e de todos os descendentes, lida pelo ps a cada 200 ms."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.pico_kb = 0
        self.parar = threading.Event()

    def run(self) -> None:
        raiz = str(os.getpid())
        while not self.parar.is_set():
            saida = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True, check=False).stdout
            filhos: dict[str, list[tuple[str, int]]] = {}
            for linha in saida.splitlines():
                partes = linha.split()
                if len(partes) == 3:
                    filhos.setdefault(partes[1], []).append((partes[0], int(partes[2])))
            rss = {p: r for lista in filhos.values() for p, r in lista}
            soma, fila = rss.get(raiz, 0), [raiz]
            while fila:
                for pid, r in filhos.get(fila.pop(), []):
                    soma += r
                    fila.append(pid)
            self.pico_kb = max(self.pico_kb, soma)
            self.parar.wait(0.2)


def resumo_sha(pasta: Path, nomes: list[str]) -> str:
    h = hashlib.sha256()
    for nome in nomes:
        h.update(nome.encode() + b"\0" + hashlib.sha256((pasta / nome).read_bytes()).digest())
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pasta")
    parser.add_argument("--mes", default="2026-10")
    parser.add_argument("--mb-estab", type=int, default=12)
    parser.add_argument("--manter", action="store_true")
    args = parser.parse_args(argv)
    pasta = Path(args.pasta) / "prova_receita_spark"
    if pasta.exists():
        shutil.rmtree(pasta)
    (pasta / "receita").mkdir(parents=True)
    tempos: dict[str, float] = {}
    relogio = time.monotonic()
    try:
        amostra = montar_amostra(pasta, args.mes, args.mb_estab, (1, 2, 3), (1, 2))
        tempos["amostra_s"] = round(time.monotonic() - relogio, 1)

        relogio = time.monotonic()
        for uf in receita_spark.UFS:
            receita.preparar(pasta, uf)
        tempos["filtro_python_s"] = round(time.monotonic() - relogio, 1)

        relogio = time.monotonic()
        receita_nuvem.extrair(pasta / "receita", pasta / "entrada", linhas_por_pedaco=1500)
        tempos["extracao_s"] = round(time.monotonic() - relogio, 1)

        medidor = Medidor()
        medidor.start()
        relogio = time.monotonic()
        spark = spark_local.sessao(memoria="1g", nucleos=2, nome="prova_receita_spark")
        heap_max = spark.sparkContext._jvm.java.lang.Runtime.getRuntime().maxMemory()
        resultado = receita_spark.filtrar(spark, str(pasta / "entrada"))
        receita_spark.gravar(resultado, pasta / "saida_spark")
        spark.stop()
        tempos["spark_s"] = round(time.monotonic() - relogio, 1)
        medidor.parar.set()
        medidor.join()

        python = pasta / "receita" / "filtrado"
        nomes = sorted(p.name for p in python.iterdir() if not p.name.endswith(".parcial"))
        spark_nomes = sorted(p.name for p in (pasta / "saida_spark").iterdir() if p.name != "diagnostico_spark.json")
        diferentes = [n for n in nomes if (pasta / "saida_spark" / n).read_bytes() != (python / n).read_bytes()]
        alvo_por_uf = {uf: sum(json.loads((python / f"resumo_{uf}.json").read_text(encoding="utf-8"))["estabelecimentos"][str(n)]["alvo"]
                               for n in receita.PARTES) for uf in receita_spark.UFS}
        saida = {
            "mes": args.mes,
            "amostra": amostra,
            "arquivos_python": len(nomes),
            "arquivos_spark": len(spark_nomes),
            "mesmos_nomes": nomes == spark_nomes,
            "arquivos_iguais": len(nomes) - len(diferentes),
            "arquivos_diferentes": diferentes,
            "sha256_python": resumo_sha(python, nomes),
            "sha256_spark": resumo_sha(pasta / "saida_spark", nomes),
            "alvo_total": sum(alvo_por_uf.values()),
            "ufs_com_alvo": sum(1 for v in alvo_por_uf.values() if v),
            "empresas_achadas": len(resultado["empresas"]),
            "diagnostico_spark": resultado["diagnostico"],
            "heap_max_java_mb": round(heap_max / 2**20),
            "pico_memoria_mb": round(medidor.pico_kb / 1024),
            "tempos": tempos,
        }
        print(json.dumps(saida, ensure_ascii=False), flush=True)
        return 0 if not diferentes and nomes == spark_nomes else 1
    finally:
        if not args.manter:
            shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
