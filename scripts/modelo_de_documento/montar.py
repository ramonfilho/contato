"""Refaz o modelo de documento de Contagem a partir dos documentos, num comando só, sem IA.

    ~/.venvs/contato/bin/python -m scripts.modelo_de_documento.montar \\
        --textos <pasta da leitura do piloto>/textos_dos_documentos_com_legibilidade_2026-12-19.jsonl \\
        --portfolio <pasta do portfólio de prefeituras> \\
        --nomes <arquivo de nomes de servidor, fora do git> \\
        --trabalho <pasta de trabalho> \\
        --saida contato/dados/modelo_de_documento_de_contagem.json

Entram só os documentos publicados no CNPJ da prefeitura (decisão de 20/12/2026). Para pôr de volta a TransCon e a FUNEC,
o mesmo comando leva --incluir-orgaos 08435854000102 16694465000120.

Entrada (tudo fora do repositório, menos o revisado_a_mao.json):
- o JSONL dos textos do piloto (os 376 textos de 19/12/2026), com as pastas arquivos_baixados e
  arquivos_baixados_completos ao lado (os originais que o piloto baixou do portal federal) e os textos_para_a_nuvem_*.jsonl
  (o tipo do portal e o arquivo de origem de cada documento). O documento sem original nessas pastas fica com o texto
  do JSONL;
- a pasta do portfólio, com modelos_contagem/leitura_modelos.json (os 19 documentos já lidos) e estudos_tecnicos_contagem/;
- o arquivo de nomes de servidor, um JSON fora do git, porque o repositório não guarda nome de servidor;
- revisado_a_mao.json, ao lado deste programa: o que foi decidido lendo os documentos, separado da regra.
O que acontece, na ordem:
1- leitura: texto por página (pdftotext, ou tesseract local no escaneado), com as páginas deitadas desviradas;
2- classifica: tipo, secretaria e modalidade lidos do texto;
3- repetidos: o mesmo documento nas duas fontes conta uma vez, o documento de órgão que não entra fica fora, e 5 termos
   sorteados ficam de reserva para a prova;
4- secoes: seções de nível 1 de cada documento, e o termo embutido no edital vira termo à parte;
5- modelo: por estrutura, a ordem das seções, as frases fixas e os campos que mudam;
6- final: tira dado pessoal e grava o arquivo de dados.
Saída: o arquivo de dados em --saida, e na pasta de trabalho docs.json, pares.json, secoes.json, txt/ e ocr/. A leitura
do OCR fica na pasta de trabalho, e a segunda rodada só lê a página que faltou. Com --prazo-da-leitura o OCR para no
prazo, o programa sai com código 3 e a mesma linha de comando continua de onde parou.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.modelo_de_documento import classifica, estruturas, final, leitura, modelo, repetidos, secoes  # noqa: E402

_SECOES = None


def _carrega_secoes(trabalho):
    global _SECOES
    _SECOES = estruturas.carrega(trabalho)


def _monta_uma(e):
    E = estruturas.estruturas(_SECOES)
    return e, modelo.monta(_SECOES, {i: (x if x == e else None) for i, x in E.items()})[e]


def _grava(caminho, dado):
    Path(caminho).write_text(json.dumps(dado, ensure_ascii=False, indent=1))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--textos", required=True, type=Path)
    a.add_argument("--portfolio", required=True, type=Path)
    a.add_argument("--nomes", required=True, type=Path)
    a.add_argument("--trabalho", required=True, type=Path)
    a.add_argument("--saida", type=Path)
    a.add_argument("--versao", default="2026-12-19")
    a.add_argument("--prazo-da-leitura", type=float, help="segundos de OCR nesta rodada")
    a.add_argument("--processos", type=int, default=9)
    a.add_argument("--grupos", action="store_true", help="mostra os grupos que a regra propõe e para")
    a.add_argument("--incluir-orgaos", nargs="+", default=[], metavar="CNPJ",
                   help="CNPJ que entra além do da prefeitura (a TransCon é 08435854000102 e a FUNEC 16694465000120)")
    x = a.parse_args(argv)
    if not x.grupos and not x.saida:
        a.error("--saida é obrigatório, menos com --grupos")
    t0 = time.time()
    revisado = json.loads(estruturas.REVISADO.read_text())
    T = x.trabalho
    T.mkdir(parents=True, exist_ok=True)
    final.Nomes(x.nomes)  # o arquivo de nomes é conferido antes da leitura longa

    docs = leitura.manifesto(x.textos, x.portfolio)
    falta = leitura.extrai(docs, x.portfolio, T, revisado, x.prazo_da_leitura, x.processos)
    if falta:
        print(f"faltam {falta} páginas de OCR: rode o mesmo comando de novo para continuar")
        return 3
    leitura.gira(docs, T, revisado, x.processos)
    leitura.junta(docs, x.textos, T)
    classifica.classifica(docs, T / "txt")
    pares = repetidos.pares(docs, T / "txt")
    _grava(T / "pares.json", pares)
    repetidos.numeros(docs, T / "txt")
    repetidos.unicos(docs, pares)
    entram = repetidos.ORGAOS_QUE_ENTRAM + tuple(x.incluir_orgaos)
    fora = repetidos.por_orgao(docs, entram)
    reserva = repetidos.reserva(docs, revisado)
    _grava(T / "docs.json", docs)
    print(f"documentos: {len(docs)}, únicos {sum(not d['repetido_de'] for d in docs)}, fora por órgão {fora} "
          f"(entram {', '.join(entram)}), reserva {reserva}", flush=True)

    docs = json.loads((T / "docs.json").read_text())
    (T / "secoes.json").write_text(json.dumps(secoes.monta(docs, T / "txt"), ensure_ascii=False))
    todos = estruturas.carrega(T)
    if x.grupos:
        print(json.dumps(estruturas.propostas(todos), ensure_ascii=False, indent=1))
        return 0
    E = estruturas.estruturas(todos)
    nomes_das_estruturas = sorted({e for e in E.values() if e}, key=lambda e: -sum(v == e for v in E.values()))
    R = {}
    with ProcessPoolExecutor(x.processos, initializer=_carrega_secoes, initargs=(T,)) as ex:
        for e, r in ex.map(_monta_uma, nomes_das_estruturas):
            R[e] = r
    print(f"modelo: {len(R)} estruturas em {round(time.time() - t0)} s", flush=True)
    J, cont = final.escreve(
        R,
        todos,
        {d["id"]: d for d in docs},
        final.Nomes(x.nomes),
        x.versao,
    )
    x.saida.write_text(json.dumps(J, ensure_ascii=False, indent=1) + "\n")
    frases = sum(len(s["frases"]) for m in J["modelos"] for s in m["secoes"])
    print(
        f"gravado {x.saida}: {J['documentos_por_tipo']}, {len(J['modelos'])} modelos, "
        f"{len(J['estrutura_propria'])} com estrutura própria, {len(J['fora_por_orgao'])} fora por órgão, {frases} frases, "
        f"{dict(cont)}, "
        f"{round(time.time() - t0)} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
