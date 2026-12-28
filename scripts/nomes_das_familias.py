"""Pergunta ao modelo médio, pela assinatura do Mac, os nomes do dia a dia de cada família do Catálogo Federal que algum órgão já comprou, e grava contato/dados/nomes_das_familias.txt.

Uso: python3 scripts/nomes_das_familias.py <endereço do banco> <pasta das respostas>. Em 27/12/2026 foram 300 perguntas de 40 famílias em 7 minutos. Resposta que já está na pasta não se pergunta de novo.
Quem usa o arquivo: contato/nomes_das_familias.py."""
from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "bancada_da_busca")]
import roda

from contato import compras_por_item, db, nomes_das_familias

MODELO, POR_PERGUNTA, AO_MESMO_TEMPO = "claude-sonnet-5-6", 40, 8
SISTEMA = """Você conhece como os servidores de prefeitura escrevem pedidos de compra e como o Catálogo Federal, a lista oficial de materiais e serviços do governo, dá nome às coisas. O nome do Catálogo é técnico, e quem pede usa o nome do dia a dia.

Para cada linha, que traz um número, o nome do Catálogo e, entre parênteses, um item dele, escreva os outros nomes com que um servidor pediria essa mesma coisa: o nome popular, o nome do comércio, a marca que virou nome, a sigla e, quando o nome é largo, as coisas que mais se pedem dentro dele.

Regras:
- De 3 a 8 nomes por linha, de 1 a 4 palavras cada um, em minúsculas e no singular, do mais comum para o menos comum.
- Só nomes que são mesmo essa coisa. Um nome que serve melhor a outra coisa fica fora.
- Não repita o nome do Catálogo. Quando ele já é o nome do dia a dia, escreva só os sinônimos de verdade, e quando não há nenhum escreva um traço.
- Sem medida, cor nem quantidade.
- Uma linha por número, na mesma ordem, e nada mais: o número, dois pontos e os nomes separados por vírgula.

Exemplos:
FITA ADESIVA: durex, fita durex, fita transparente, fita de empacotamento
PROJETOR MULTIMÍDIA: datashow, data show, retroprojetor, projetor de imagem
SERVICO TRANSPORTE DE PASSAGEIROS / ESCOLAR: transporte escolar, van escolar, ônibus escolar, transporte de alunos"""


def familias(con: db.Conexao) -> list[tuple[bool, str, str]]:
    """[(é serviço, o nome, a descrição do item mais comprado)], da mais comprada para a menos."""
    soma: dict[tuple[bool, str], list] = {}
    for l in con.execute("SELECT servico, orgaos, texto FROM compra_do_item WHERE do_catalogo AND orgaos > 0 ORDER BY orgaos DESC").fetchall():
        nome = (l["texto"] if l["servico"] else l["texto"].partition(",")[0]).strip().upper()
        soma.setdefault((l["servico"], nome), [0, l["texto"]])[0] += l["orgaos"]
    return [(s, n, texto) for (s, n), (_, texto) in sorted(soma.items(), key=lambda x: -x[1][0])]


def pergunta(lote: list[tuple[bool, str, str]]) -> dict:
    linhas = [f"{n}. {'SERVIÇO: ' if s else ''}{nome[:90]}{'' if s else ' (' + texto[len(nome) + 1:len(nome) + 95].strip(' ,') + ')'}" for n, (s, nome, texto) in enumerate(lote, 1)]
    return {"model": MODELO, "max_tokens": 6000, "system": [{"type": "text", "text": SISTEMA}], "messages": [{"role": "user", "content": "\n".join(linhas)}], "output_config": {"effort": "low"}}


def linhas_do_arquivo(lote: list[tuple[bool, str, str]], resposta: str) -> list[str]:
    """Uma linha por família: M ou S, o nome do Catálogo e os outros nomes, já sem acento e no singular."""
    ditos = {int(m[1]): m[2].split(",") for m in re.finditer(r"(?m)^\s*(\d+)\s*[.:]\s*(.*)$", resposta)}
    saida = []
    for n, (servico, nome, _) in enumerate(lote, 1):
        do_nome = compras_por_item.palavras(nome)
        nomes = [do_nome if len(do_nome) <= 4 else [], *(compras_por_item.palavras(d.split(":")[-1]) for d in ditos.get(n, [])[:8])]
        limpos = dict.fromkeys(" ".join(dict.fromkeys(p)) for p in nomes if p)
        if limpos:
            saida.append("|".join(["S" if servico else "M", nome.replace("|", "/"), *limpos]))
    return saida


def main() -> None:
    respostas = roda.Respostas(sys.argv[2], "claude", time.time() + 3600)
    todas = familias(db.abrir(sys.argv[1]))
    lotes = [todas[i:i + POR_PERGUNTA] for i in range(0, len(todas), POR_PERGUNTA)]
    with ThreadPoolExecutor(AO_MESMO_TEMPO) as fila:
        textos = fila.map(lambda lote: "".join(b.get("text", "") for b in respostas.pegar(pergunta(lote), 1)[1]["corpo"]["content"]), lotes)
        linhas = [linha for lote, texto in zip(lotes, textos, strict=True) for linha in linhas_do_arquivo(lote, texto)]
    nomes_das_familias.ARQUIVO.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(len(linhas), "famílias")


if __name__ == "__main__":
    main()
