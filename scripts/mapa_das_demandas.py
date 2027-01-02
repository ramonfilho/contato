"""Faz contato/dados/demandas_do_plano.json: em que item do plano anual está cada demanda (DFD), lido do PDF do plano que a prefeitura entregou (31/12/2026).

Uso: python scripts/mapa_das_demandas.py 18715508000131-0-000001/2026=plano_2026.pdf 18715508000131-0-000001/2027=plano_2027.pdf
Entrada: o identificador de cada plano no portal (idPcaPncp) e o PDF dele. Processamento: contato/plano_pdf.py lê cada linha de demanda, com o número do item e o valor.
Saída: só números (demanda, item e valor). Nome nenhum sai do PDF para o repositório. Sem rede, sem banco e sem modelo. Nenhum programa baixa o PDF: o portal da prefeitura não deixa (docs/mudancas/plano-pelo-portal-nacional.md), e o arquivo vem da mão de alguém.
Rode de novo quando a prefeitura atualizar o plano.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contato import demanda_no_plano, plano_pdf  # noqa: E402


def do_pdf(linhas: list[plano_pdf.LinhaDoPdf]) -> dict[str, list[list[float]]]:
    saem: dict[str, list[list[float]]] = {}
    for l in linhas:
        if l.numero_pdf is not None:
            numero, _, ano = l.dfd.partition("/")
            saem.setdefault(f"{int(numero)}/{ano}", []).append([l.numero_pdf, l.valor_total])
    return dict(sorted(saem.items(), key=lambda d: int(d[0].partition("/")[0])))


def main(pares: list[str]) -> int:
    planos = {}
    for par in pares:
        id_pca, _, arquivo = par.partition("=")
        linhas = plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(arquivo))
        planos[id_pca] = do_pdf(linhas)
        print(f"{id_pca}: {len(linhas)} itens, {len(planos[id_pca])} demandas, {sum(len(v) == 1 for v in planos[id_pca].values())} com um item só")
    o_que_e = "Em que item do plano anual está cada demanda (DFD), com o valor previsto. Feito por scripts/mapa_das_demandas.py a partir do PDF publicado pela prefeitura."
    demanda_no_plano.ARQUIVO.write_text(json.dumps({"o_que_e": o_que_e, "planos": planos}, ensure_ascii=False, separators=(",", ":")).replace('"planos":{', '"planos":{\n').replace("]},", "]},\n") + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
