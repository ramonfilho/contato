"""Pensa antes, no Mac, o item do Catálogo Federal de cada texto que a prefeitura já comprou, e deixa a escolha pronta para o banco (item 2.1, 27/12/2026).

Para que serve: quem escrever um texto já pensado vê o item certo na hora, sem modelo e sem custo. Como se prova: tests/test_item_ja_escolhido.py e a rodada de 100 textos de 27/12/2026.
Entrada: uma lista de textos. Processamento: contato/escolha_do_item.pensar_ate_o_fim, sem prazo, com as perguntas ao modelo feitas pelo programa do Claude, que usa a assinatura.
Saída: um arquivo com uma linha por texto {"chave": {"grau": 2, "itens", "a_vista"}, "ms"}, sem o texto. Texto igual a outro (contato/item_ja_escolhido.o_mesmo_texto) é pensado uma vez só.

Os passos, cada um retomável (rodar de novo continua de onde parou, e o que falhou volta para a fila):
1- Os textos da prefeitura:   python3 scripts/pensa_os_itens.py textos --precos postgresql://127.0.0.1:5499/precos_2026_12_27 --cidade Contagem --arquivo textos.txt
   ou os que faltam pensar:   python3 scripts/pensa_os_itens.py pendentes --prefeitura contagem --arquivo textos.txt
2- Pensar, por alguns minutos: python3 scripts/pensa_os_itens.py pensar --arquivo textos.txt --saida pensados.jsonl --banco postgresql://127.0.0.1:5499/<cópia com o catálogo> --minutos 9
3- Carregar:                   python3 scripts/pensa_os_itens.py carregar --prefeitura contagem --saida pensados.jsonl              (na função do banco, pelo perfil da AWS que estiver no ambiente)
                               python3 scripts/pensa_os_itens.py carregar --prefeitura contagem --saida pensados.jsonl --banco ...  (numa cópia no Mac)
A prefeitura é o nome curto dela no cadastro. O número dela entra na chave da resposta guardada, e o que se pensou para uma nunca serve a outra."""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "bancada_da_busca")]

import roda

from contato import (
    compras_por_item,
    db,
    escolha_do_item,
    item_ja_escolhido,
    juiz_da_base_de_leitura,
    nuvem,
)
from contato.lambdas import compras_banco

FUNCAO_DO_BANCO = "carga-mapa-compras-banco"
POR_VEZ = 20                 # o que item_ja_escolhido.guardar aceita
LETRAS_DO_TEXTO = 500        # o que a página aceita numa linha
AO_MESMO_TEMPO = 3


def textos_da_cidade(precos: str, cidade: str) -> list[str]:
    with db.abrir(precos) as con:
        return [l["descricao"] for l in con.execute(
            "SELECT DISTINCT p.descricao FROM preco_de_compra_concluida p JOIN orgao_do_preco o ON o.id = p.orgao_id WHERE upper(o.cidade) = upper(%s) ORDER BY 1", (cidade,)).fetchall()]


def um_de_cada(textos: list[str]) -> dict[str, str]:
    """{chave: o primeiro texto com ela}. Linha vazia e código puro ficam de fora, porque a página não pergunta por eles."""
    limpos = (" ".join(t.split())[:LETRAS_DO_TEXTO] for t in textos)
    return {item_ja_escolhido.chave(t): t for t in reversed([t for t in limpos if t and not t.isdigit()])}


def prontos(saida: Path) -> dict[str, dict[str, Any]]:
    linhas = [json.loads(l) for l in saida.read_text(encoding="utf-8").splitlines()] if saida.exists() else []
    return {chave: l for l in linhas for chave in l if chave != "ms" and chave != "duvida"}


def pensar(textos: dict[str, str], banco: str, saida: Path, ate: float, ao_mesmo_tempo: int = AO_MESMO_TEMPO, perguntar: Any = None, claude: str = "claude",
           conferir: bool = False) -> dict[str, int]:
    local, trava, feitos = threading.local(), threading.Lock(), prontos(saida)
    falta, conta = [(c, t) for c, t in textos.items() if c not in feitos], {"pensados": 0, "sem item": 0, "sem resposta": 0}
    pergunta = perguntar or (lambda corpo: juiz_da_base_de_leitura._texto_da_resposta(roda.perguntar_ao_claude(claude, corpo, ate)["corpo"]))

    def um(par: tuple[str, str]) -> None:
        if time.time() > ate:
            return
        if not hasattr(local, "con"):
            local.con = db.abrir(banco)
        _, texto = par
        inicio = time.perf_counter()
        try:
            escolha = escolha_do_item.pensar_ate_o_fim(texto, lambda nomes: compras_por_item.finalistas(local.con, texto, nomes), pergunta, conferir)
        except (roda.SemTempo, roda.SemResposta, juiz_da_base_de_leitura.ErroDoJuiz):      # volta para a fila na próxima rodada
            conta["sem resposta"] += 1
            return
        except escolha_do_item.EscolhaIndisponivel:
            conta["sem item"] += 1
            return
        linha = {**item_ja_escolhido.resposta(texto, escolha), "duvida": escolha["duvida"], "ms": round(1000 * (time.perf_counter() - inicio))}
        with trava, saida.open("a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
            conta["pensados"] += 1
    with ThreadPoolExecutor(ao_mesmo_tempo) as fila:
        list(fila.map(um, falta))
    return {**conta, "faltam": len(falta) - conta["pensados"]}


def carregar(saida: Path, prefeitura: str, chamar: Any) -> int:
    respostas = [(c, l[c]) for c, l in prontos(saida).items()]
    return sum(chamar("item_ja_escolhido.guardar", {"prefeitura": prefeitura, "respostas": dict(respostas[i:i + POR_VEZ])})["guardadas"] for i in range(0, len(respostas), POR_VEZ))


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("passo", choices=("textos", "pendentes", "pensar", "carregar"))
    for nome in ("--precos", "--cidade", "--prefeitura", "--banco", "--claude"):
        a.add_argument(nome)
    a.add_argument("--arquivo", type=Path)
    a.add_argument("--saida", type=Path)
    a.add_argument("--minutos", type=float, default=9)
    a.add_argument("--ao-mesmo-tempo", type=int, default=AO_MESMO_TEMPO)
    a.add_argument("--conferir", action="store_true", help="liga a conferência de comprador, que espera o Ramon dizer o que conta como certo")
    a.add_argument("--sorteio", type=int, default=0, help="só tantos textos, sorteados sempre do mesmo jeito")
    o = a.parse_args()
    if o.passo in ("pendentes", "carregar") and not o.prefeitura:
        a.error("falta --prefeitura, o nome curto do cadastro, como contagem")
    if o.passo in ("textos", "pendentes"):
        textos = textos_da_cidade(o.precos, o.cidade) if o.passo == "textos" else nuvem.invocar(FUNCAO_DO_BANCO, {"op": "item_ja_escolhido.por_pensar", "prefeitura": o.prefeitura, "quantos": 1000})["textos"]
        diferentes = list(um_de_cada(textos).values())
        o.arquivo.write_text("\n".join(diferentes) + "\n", encoding="utf-8")
        print(f"{len(textos)} textos, {len(diferentes)} diferentes")
        return 0
    if o.passo == "carregar":
        con = db.abrir(o.banco) if o.banco else None
        print("guardadas", carregar(o.saida, o.prefeitura, lambda op, args: compras_banco.executar(con, op, args) if con else nuvem.invocar(FUNCAO_DO_BANCO, {"op": op, **args})))
        return 0
    textos = um_de_cada(o.arquivo.read_text(encoding="utf-8").splitlines())
    if o.sorteio:
        textos = dict(random.Random(27122026).sample(sorted(textos.items()), min(o.sorteio, len(textos))))
    print(pensar(textos, o.banco, o.saida, time.time() + 60 * o.minutos, o.ao_mesmo_tempo, claude=o.claude or "claude", conferir=o.conferir))
    ms = sorted(l["ms"] for c, l in prontos(o.saida).items() if c in textos)
    if ms:
        print(f"{len(ms)} de {len(textos)} prontos, {sum(prontos(o.saida)[c]['duvida'] for c in textos if c in prontos(o.saida))} com dúvida, "
              f"{statistics.median(ms) / 1000:.1f} s no meio, {ms[int(len(ms) * .9)] / 1000:.1f} s em 90%, {ms[-1] / 1000:.1f} s no pior")
    return 0


if __name__ == "__main__":
    sys.exit(main())
