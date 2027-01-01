"""Pergunta ao modelo médio, pela assinatura do Mac, os outros nomes de cada variedade de material do Catálogo Federal, e grava contato/dados/nomes_das_variedades.txt.

Para que serve: a lista das famílias (scripts/nomes_das_familias.py) tem de 3 a 8 nomes para cada uma, e numa família larga, como MUDA DE PLANTA, não cabe o nome de cada planta.
Quais entram: a regra é de conta, e nunca de pedido. Entra toda variedade que ORGAOS órgãos ou mais compraram, e as das famílias largas, com FAMILIA_LARGA variedades ou mais, são perguntadas primeiro.
Variedade é o nome com o tipo, a espécie, o modelo e a aplicação. Os ITENS_DE_CADA itens mais comprados dela levam os nomes. O nome que serve a mais de DE_QUANTAS
variedades não diz qual delas é, e fica fora. O nome só de números também.
Uso: python3 scripts/nomes_das_variedades.py <endereço do banco> <pasta das respostas>. Ele para em TEMPO_S e continua de onde parou quando roda de novo, porque a resposta que já está na pasta não se pergunta
outra vez. Quem usa o arquivo: contato/nomes_das_familias.py (das_variedades)."""
from __future__ import annotations

import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "bancada_da_busca")]
import roda

from contato import compras_por_item, db, nomes_das_familias

MODELO, POR_PERGUNTA, AO_MESMO_TEMPO, TEMPO_S = "claude-sonnet-5-6", 40, 12, 200
FAMILIA_LARGA, ORGAOS, ITENS_DE_CADA, DE_QUANTAS = 20, 3, 3, 5
SISTEMA = """Você conhece como os servidores de prefeitura de todo o Brasil escrevem pedidos de compra e como o Catálogo Federal, a lista oficial de materiais do governo, dá nome às coisas. O nome do Catálogo é técnico, e quem pede usa o nome do dia a dia.

Cada linha traz um número e um item do Catálogo. Escreva os outros nomes com que um servidor pediria essa mesma coisa: o nome popular, os nomes regionais, o nome técnico ou científico, a grafia alternativa, o apelido, a marca que virou nome e a sigla.

Regras:
- De 2 a 10 nomes por linha, de 1 a 4 palavras cada um, em minúsculas e no singular.
- Só nomes que são mesmo essa coisa, nessa variedade. Não repita o que já está na linha.
- Sem medida, cor nem quantidade. Quando não há outro nome, escreva um traço.
- Uma linha por número, na mesma ordem, e nada mais: o número, dois pontos e os nomes separados por vírgula."""
_DA_VARIEDADE = re.compile(r"(?:tipo|esp[ée]cie|modelo|aplica[çc][ãa]o)[ *0-9]*: *([^,]*)")
Variedade = tuple[str, str, list[int], str]


def variedades(con: db.Conexao) -> list[Variedade]:
    """[(a família, a variedade, os códigos dos itens mais comprados, a descrição do primeiro)], as famílias largas antes e, em cada parte, em ordem de nome."""
    achadas: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for l in con.execute("SELECT codigo, orgaos, texto FROM compra_do_item WHERE do_catalogo AND NOT servico AND orgaos > 0 ORDER BY orgaos DESC, codigo").fetchall():
        achadas[l["texto"].partition(",")[0].strip(), " ".join(v.strip() for v in _DA_VARIEDADE.findall(l["texto"])[:3])].append(l)
    da_familia = Counter(familia for familia, _ in achadas)
    return [(familia, qual, [l["codigo"] for l in itens[:ITENS_DE_CADA]], itens[0]["texto"]) for (familia, qual), itens in sorted(achadas.items(), key=lambda v: (da_familia[v[0][0]] < FAMILIA_LARGA, v[0]))
            if sum(l["orgaos"] for l in itens) >= ORGAOS]


def pergunta(lote: list[Variedade]) -> dict:
    return {"model": MODELO, "max_tokens": 6000, "system": [{"type": "text", "text": SISTEMA}], "output_config": {"effort": "low"},
            "messages": [{"role": "user", "content": "\n".join(f"{n}. {' '.join(texto.upper().split())[:170]}" for n, (*_, texto) in enumerate(lote, 1))}]}


def nomes_de_cada(lote: list[Variedade], resposta: str) -> list[tuple[list[int], list[str]]]:
    """[(os códigos dos itens, os outros nomes da variedade, sem acento e no singular)], na ordem do lote. O nome que só repete palavras do Catálogo fica fora, porque a busca já as tem."""
    ditos = {int(m[1]): m[2] for m in re.finditer(r"(?m)^\s*(\d+)\s*[.:]\s*(.*)$", resposta)}
    saida = []
    for n, (familia, qual, codigos, _) in enumerate(lote, 1):
        do_catalogo = set(compras_por_item.palavras(f"{familia} {qual}"))
        ditas = (dict.fromkeys(compras_por_item.palavras(d)) for d in ditos.get(n, "").split(","))
        saida.append((codigos, list(dict.fromkeys(" ".join(d) for d in ditas if set(d) - do_catalogo))))
    return saida


def linhas_do_arquivo(todas: list[tuple[list[int], list[str]]]) -> list[str]:
    """Uma linha por variedade que tem outro nome só dela, ou de poucas: os códigos e os nomes, separados por barra."""
    de_quantas = Counter(nome for _, nomes in todas for nome in nomes)
    proprios = ((codigos, [n for n in nomes if de_quantas[n] <= DE_QUANTAS and not re.fullmatch(r"[\d.,/ ]+", n)]) for codigos, nomes in todas)
    return ["|".join([" ".join(map(str, codigos)), *nomes]) for codigos, nomes in proprios if nomes]


def main() -> int:
    respostas = roda.Respostas(sys.argv[2], "claude", time.time() + TEMPO_S)
    todas = variedades(db.abrir(sys.argv[1]))
    lotes = [todas[i:i + POR_PERGUNTA] for i in range(0, len(todas), POR_PERGUNTA)]

    def perguntar(lote: list[Variedade]) -> str | None:
        try:
            return "".join(b.get("text", "") for b in respostas.pegar(pergunta(lote), 1)[1]["corpo"]["content"])
        except (roda.SemTempo, roda.SemResposta):
            return None
    with ThreadPoolExecutor(AO_MESMO_TEMPO) as fila:
        textos = list(fila.map(perguntar, lotes))
    print(len(todas), "variedades,", len(lotes), "perguntas,", textos.count(None), "sem resposta")
    if None in textos:
        return 1
    linhas = linhas_do_arquivo([uma for lote, texto in zip(lotes, textos, strict=True) for uma in nomes_de_cada(lote, texto)])
    nomes_das_familias.ARQUIVO_DAS_VARIEDADES.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(len(linhas), "linhas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
