"""Ponto 5, o tempo de cada tela com 1 pessoa e com 20, 60 e 120 ao mesmo tempo.

Entrada: --pessoas 1 mede no navegador, na cópia ou no ar. --pessoas 1,20,60,120 com --caso usa a imitação da nuvem que mediu os 120 (imita.py, com sobe.sh e restaura.sh, na pasta QA_IMITA).
O que acontece: com muita gente, o programa confere antes a carga do Mac e se o banco imitado está de pé, e põe N pessoas pedindo a mesma tela juntas, uma tela por vez. No ar ele só mede 1 pessoa.
Saída: tempo.jsonl, com a mediana, o tempo de 95 em cada 100 e quantos passaram de 3 segundos, por tela e por quantidade de pessoas."""
from __future__ import annotations

import importlib.util
import os
import statistics
import subprocess
import sys
from pathlib import Path

from comum import REGUA_S, Anota, Pessoa

IMITA = Path(os.environ.get("QA_IMITA", "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/quantas_pessoas_juntas_2026-12-27"))
CARGA_MAXIMA = 6.0          # num Mac de 10 processadores. Acima disso a medida é do Mac, e não do sistema
TELAS = ("/", "/compras", "/pedido", "/busca?q=papel", "/fornecedores", "/usuarios", "/compra?processo={saude:pronto}", "/documento?processo={saude:pronto}&tipo=termo_de_referencia", "/precos?processo={saude:pronto}",
         "/compras-parecidas?processo={saude:estudo-tecnico}")
# o que cada tela pede ao banco, para a imitação. O usuário 1 e a compra saem de QA_COMPRA, porque a base imitada é uma cópia da base do dia
PEDIDOS = {"/compras": ("compra.listar", {}), "linha do pedido": None, "/fornecedores": None, "busca": None, "/usuarios": None, "/compra": ("compra.ler", {"processo_id": 0}), "/precos": ("precos.ler", {"processo_id": 0})}


def uma_pessoa(a, anota: Anota) -> None:
    from lugar import aberto
    with aberto(a) as (lugar, navegador):
        p = Pessoa(navegador, lugar, "central")
        for tela in TELAS:
            for nome, numero in lugar.numeros.items():
                tela = tela.replace("{" + nome + "}", str(numero))
            if "{" in tela:
                continue
            p.tempos = []
            for _ in range(5):
                p.abre(tela)
            v = sorted(s for _, s in p.tempos)
            anota(f"{tela.split('?')[0]}, 1 pessoa", v[-1] <= REGUA_S, f"mediana {statistics.median(v):.2f} s, a pior de 5 {v[-1]:.2f} s", etapa=tela.split("?")[0], pessoas=1)


def muita_gente(a, quantas: list[int], anota: Anota) -> int:
    carga = os.getloadavg()[0]
    falta = [nome for nome in ("imita.py", "base.dump", "codigo") if not (IMITA / nome).exists()]
    de_pe = subprocess.run(["docker", "exec", "carga_imita", "pg_isready", "-q", "-U", "postgres", "-h", "127.0.0.1"], capture_output=True, check=False).returncode == 0
    if a.onde == "ar" or carga > CARGA_MAXIMA or falta or not de_pe or not a.caso:
        print("PAREI, nada foi medido. " + " ".join(filter(None, [
            "A carga com muita gente não roda no ar." if a.onde == "ar" else "", f"O Mac está com carga {carga:.1f}, e o teto é {CARGA_MAXIMA}." if carga > CARGA_MAXIMA else "",
            f"Falta em {IMITA}: {', '.join(falta)} (como criar está em ordem.txt)." if falta else "", "" if de_pe else "O banco imitado não está de pé (sobe.sh e restaura.sh).",
            "" if a.caso else "Falta --caso, por exemplo ajuste:40:15:0:3."])), file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location("imita", IMITA / "imita.py")
    imita = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imita)
    import multiprocessing
    imita.CTX = multiprocessing.get_context("fork")
    antigo, compra = imita.evento, int(os.environ.get("QA_COMPRA", "1"))

    def evento(tela, r):
        novo = PEDIDOS.get(tela)
        return {"op": novo[0], "usuario_id": 1, **{k: compra for k in novo[1]}} if novo else antigo("linha" if tela == "linha do pedido" else tela, r)
    imita.evento = evento
    nome, teto, ficam, juntas, acordadas = a.caso.split(":")
    subprocess.run(["docker", "exec", "-e", "PGPASSWORD=so_no_mac", "carga_imita", "psql", "-q", "-U", "postgres", "-h", "127.0.0.1", "-c", f"ALTER ROLE compras_app CONNECTION LIMIT {int(teto)}"], check=True)
    for n in quantas:
        for tela in PEDIDOS:
            banco = imita.Funcao(int(ficam), juntas == "1", int(acordadas))
            try:
                saiu = imita.rajada(imita.Tela(banco, juntas == "1", int(acordadas)), n, tela)
            finally:
                banco.fim()
            v, falhou = sorted(s for s, _ in saiu), sum(not certo for _, certo in saiu)
            passou_da_regua = sum(s > REGUA_S for s in v)
            anota(f"{tela}, {n} pessoas juntas, ajuste {nome}", passou_da_regua <= 0.05 * n and not falhou,
                  f"mediana {statistics.median(v):.2f} s, 95 em cada 100 até {v[max(0, int(len(v) * .95) - 1)]:.2f} s, {passou_da_regua} acima de 3 s, {falhou} sem resposta. Carga do Mac {os.getloadavg()[0]:.1f}", etapa=tela, pessoas=n)
    return 0


def roda(a) -> int:
    anota, quantas = Anota("tempo", a.saida, a.onde, a.motor), [int(n) for n in a.pessoas.split(",")]
    if 1 in quantas and not a.caso:
        uma_pessoa(a, anota)
    if [n for n in quantas if n > 1] and (parou := muita_gente(a, quantas, anota)):
        return parou
    return anota.resumo()
