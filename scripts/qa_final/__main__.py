"""A bateria final do sistema de compras, antes de os servidores usarem (plano em qa_antes_da_liberacao_2026-12-27.txt). Cada ponto é um programa.

Entrada: python scripts/qa_final <percurso|paginas|falhas|quem_ve|tempo|folha> [--onde copia|ar] [--motor webkit|chromium] [--codigo pasta do código] [--base cópia da base do dia] [--saida pasta]
O que acontece: `--onde copia` (o padrão) sobe o sistema da pasta --codigo neste Mac (copia.py). `--onde ar` usa o endereço de verdade com contas de teste, apagadas no fim (ar.py).
Saída: <pasta>/<ponto>.jsonl e as imagens. O programa sai com 1 quando alguma conferência falhou. A ordem de rodar e os tempos estão em ordem.txt."""
from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PONTOS = ("percurso", "paginas", "falhas", "quem_ve", "tempo", "folha")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ponto", choices=PONTOS)
    p.add_argument("--onde", choices=("copia", "ar"), default="copia")
    p.add_argument("--motor", choices=("webkit", "chromium"), default="webkit")
    p.add_argument("--codigo", default=str(AQUI.parents[1]), help="a pasta do repositório cujo sistema a cópia sobe")
    p.add_argument("--base", default="", help="o nome de uma cópia da base do dia no Postgres de teste. Sem ele, o banco é inventado")
    p.add_argument("--saida", default="", help="a pasta dos resultados")
    p.add_argument("--so", default="", help="só o que começa com este nome: a compra, a tela, a falha ou o teste")
    p.add_argument("--largura", type=int, default=0)
    p.add_argument("--pessoas", default="1", help="tempo: quantas pessoas ao mesmo tempo, separadas por vírgula")
    p.add_argument("--caso", default="", help="tempo: o ajuste a medir, no formato do imita.py (nome:teto:ficam:juntas:acordadas)")
    a = p.parse_args()
    codigo = Path(a.codigo).resolve()
    a.saida = Path(a.saida or codigo / "qa_resultados").resolve()
    a.saida.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("CONTATO_TESTE_BANCO_URL", "postgresql://127.0.0.1:5499/contato_teste")
    sys.path[:0] = [str(AQUI), str(codigo), str(codigo / "scripts" / "prova_das_telas")]
    return importlib.import_module(a.ponto).roda(a)


if __name__ == "__main__":
    sys.exit(main())
