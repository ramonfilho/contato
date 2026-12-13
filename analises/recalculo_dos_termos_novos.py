#!/usr/bin/env python3
"""Recálculo das marcas só nas publicações cujo objeto traz um dos 15 termos novos da PR 97 (12/12/2026).

Por que existe: o recálculo inteiro (analises/recalculo_marcas_em_ondas.py) anda a uns 350 publicações por segundo
com o banco dividido com a comparação do Tribunal de Minas, e as 2,22 milhões de publicações pedem quase duas horas.
Os 15 termos novos só marcam publicação cujo objeto traz as palavras deles, porque a marca (contato.marca) compara só
o objeto, sem acento, sem maiúscula e como palavra inteira. Então basta recalcular as publicações que o filtro
largo abaixo encontra, e o resultado é o mesmo que o recálculo inteiro daria para esses termos.

Entrada: o arquivo de estado (JSON), criado na primeira onda.
O que acontece:
1- a busca roda pela consulta.ler da função contato-venda-banco, um pedaço de 3.000 páginas da tabela (ctid) por vez,
   para cada consulta ficar abaixo dos 10 s. O filtro é uma expressão regular larga, sem distinção de maiúscula e com
   as letras acentuadas nas duas formas, então ele pega tudo o que os termos casariam e mais um pouco. Cada publicação
   achada vem com a chave que fica logo antes dela na ordem do banco.
2- cada publicação achada passa pela operação recalcular_marcas da função carga-mapa-migracao, com depois_de igual à
   chave anterior e maximo 1, e a marca é refeita com o catálogo novo, pela mesma regra do recálculo inteiro. Ela só
   conta como feita quando a proxima devolvida é a própria chave.
3- o pedaço cuja consulta falha ou volta cortada em 500 linhas é dividido em dois na onda seguinte, e o pedaço aberto
   do fim da tabela perde 3.000 páginas para um pedaço fechado.

Em 12/12, das 14:47 às 14:53, as consultas e as chamadas passaram a estourar os 15 s da função contato-venda-banco
e os recálculos de seis publicações de Câmara voltaram com LockNotAvailable, e a onda parou para o banco respirar.
Saída: uma linha JSON com as faixas lidas, as publicações achadas e as recalculadas.

Uso: python analises/recalculo_dos_termos_novos.py estado.json [--pistas 3] [--para-em 120]

Um lote por vez (13/12/2026): a opção --pistas só aceita 1, e cada chamada espera a vez na trava de
contato/um_lote_por_vez.py, que vale também entre dois programas abertos no mesmo Mac. Em 12/12/2026 oito cadeias
ao mesmo tempo levaram o banco a 16 conexões e ao reinício das 14:56. O texto acima que fala de vários
trabalhadores, faixas paralelas ou pistas descreve a carga daquele dia, e hoje o programa anda uma chamada por vez.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recalculo_marcas_em_ondas import BANCO, MIGRACAO, invocar, um_lote_por_vez  # noqa: E402

FILTRO = (r"(relacionamento\s+com\s+o|\mcrm\s+(parlamentar|legislativo)|demandas\s+parlamentares|"
          r"reposit[oó]rio\s+(de\s+proposi|legislativo)|banco\s+de\s+(proposi|leis)|acervo\s+legislativo|"
          r"t[eé]cnicas?\s+legislativas?|minutas?\s+de\s+projetos?\s+de\s+leis?|"
          r"elabora[cç][aã]o\s+de\s+projetos?\s+de\s+leis?|assessorias?\s+legislativas?|projetos\s+de\s+leis)")
CONSULTA = ("SELECT p.chave_origem, (SELECT a.chave_origem FROM publicacao a WHERE a.fonte = 'pncp' "
            "AND a.chave_origem < p.chave_origem ORDER BY a.chave_origem DESC LIMIT 1) AS anterior "
            "FROM publicacao p WHERE {faixa} AND p.fonte = 'pncp' AND p.objeto ~* '{filtro}'")
# A faixa é um pedaço contínuo das páginas da tabela (ctid), lido em sequência pelo TID Range Scan do Postgres 16.
# A primeira tentativa, por prefixo da chave, pulava de página em página pelo índice, e 30 das 41 consultas passaram
# dos 10 s em 12/12.
PAGINAS_POR_FAIXA = 3000
PAGINAS_RESERVA = 189_125


def faixas_iniciais(paginas: int) -> list[list]:
    faixas = [[de, de + PAGINAS_POR_FAIXA] for de in range(0, paginas, PAGINAS_POR_FAIXA)]
    return faixas + [[paginas, None]]


def dividir(de: int, ate: int | None) -> list[list]:
    if ate is None:
        return [[de, de + PAGINAS_POR_FAIXA], [de + PAGINAS_POR_FAIXA, None]]
    if ate - de <= 50:
        return [[de, ate]]
    meio = (de + ate) // 2
    return [[de, meio], [meio, ate]]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("estado")
    p.add_argument("--pistas", type=um_lote_por_vez.um_so, default=1)
    p.add_argument("--para-em", type=float, default=120)
    p.add_argument("--perfil", default="agentes")
    args = p.parse_args(argv)
    inicio = time.monotonic()
    caminho = Path(args.estado)
    pasta = Path(tempfile.mkdtemp(prefix="termos_"))
    if caminho.exists():
        estado = json.loads(caminho.read_text(encoding="utf-8"))
    else:
        try:
            paginas = int(invocar(pasta, args.perfil, BANCO, {"op": "consulta.ler", "sql": (
                "SELECT relpages FROM pg_class WHERE relname = 'publicacao'")}, 40)["linhas"][0][0])
        except Exception:  # noqa: BLE001 - segue com o tamanho lido em 12/12
            paginas = PAGINAS_RESERVA
        estado = {"faixas": faixas_iniciais(paginas or PAGINAS_RESERVA), "achadas": {}, "feitas": []}
    trava = threading.Lock()
    soma = {"consultas": 0, "consultas_falhas": 0, "chamadas": 0, "falhas": 0, "marcas": 0}
    erros: list[str] = []
    pendentes = list(estado["faixas"])
    estado["faixas"] = []

    def buscar() -> None:
        while time.monotonic() - inicio < args.para_em:
            with trava:
                if not pendentes:
                    return
                de, ate = pendentes.pop(0)
            faixa = f"p.ctid >= '({int(de)},0)'::tid" + (f" AND p.ctid < '({int(ate)},0)'::tid" if ate is not None else "")
            try:
                r = invocar(pasta, args.perfil, BANCO,
                            {"op": "consulta.ler", "sql": CONSULTA.format(faixa=faixa, filtro=FILTRO)}, 40)
                if r.get("cortada"):
                    raise RuntimeError("cortada em 500 linhas")
            except Exception as erro:  # noqa: BLE001 - divide a faixa na onda seguinte
                with trava:
                    soma["consultas"] += 1
                    soma["consultas_falhas"] += 1
                    estado["faixas"] += dividir(de, ate)
                    if len(erros) < 6:
                        erros.append(f"{de}-{ate}: {erro}"[:160])
                continue
            with trava:
                soma["consultas"] += 1
                for chave, anterior in r["linhas"]:
                    estado["achadas"][str(chave)] = anterior

    grupo = [threading.Thread(target=buscar, daemon=True) for _ in range(max(1, args.pistas))]
    for t in grupo:
        t.start()
    for t in grupo:
        t.join(timeout=max(1.0, args.para_em + 30 - (time.monotonic() - inicio)))
    with trava:
        estado["faixas"] += pendentes
        pendentes.clear()
    feitas = set(estado["feitas"])
    fila = [chave for chave in sorted(estado["achadas"]) if chave not in feitas]

    def recalcular() -> None:
        while time.monotonic() - inicio < args.para_em:
            with trava:
                if not fila:
                    return
                chave = fila.pop(0)
            anterior = estado["achadas"][chave]
            try:
                r = invocar(pasta, args.perfil, MIGRACAO, {"op": "recalcular_marcas", "maximo": 1,
                                                           "depois_de": ["pncp", anterior] if anterior else None}, 120)
            except Exception as erro:  # noqa: BLE001 - fica para a onda seguinte
                with trava:
                    soma["chamadas"] += 1
                    soma["falhas"] += 1
                    if len(erros) < 10:
                        erros.append(f"{chave}: {erro}"[:160])
                time.sleep(2)
                continue
            with trava:
                soma["chamadas"] += 1
                soma["marcas"] += int(r.get("marcas", 0))
                if r.get("proxima") == ["pncp", chave]:
                    feitas.add(chave)
                elif len(erros) < 10:
                    erros.append(f"{chave}: a proxima veio {r.get('proxima')}"[:160])

    grupo = [threading.Thread(target=recalcular, daemon=True) for _ in range(max(1, args.pistas))]
    for t in grupo:
        t.start()
    for t in grupo:
        t.join(timeout=max(1.0, args.para_em + 30 - (time.monotonic() - inicio)))
    estado["feitas"] = sorted(feitas)
    caminho.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"segundos": round(time.monotonic() - inicio, 1), **soma,
                      "faixas_por_ler": len(estado["faixas"]), "achadas": len(estado["achadas"]),
                      "recalculadas": len(feitas), "erros": erros}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
