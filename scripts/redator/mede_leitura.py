"""Mede a leitura do redator: põe frases inventadas de propósito em documentos prontos e conta quantas ela pega e quantas frases boas ela acusa à toa.

Entrada: PASTA (a do ensaio, com pedidos.json e estado/) e um arquivo de plantadas, [{"doc": "c1_estudo_tecnico", "como": "nova" ou "enfiada", "ordem", "vizinha", "frase"}].
O que acontece: --plantar pede a outro modelo que escreva as frases, sem ele saber como a leitura funciona. A pessoa confere se são mesmo inventadas e tira a que não
for. Sem --plantar, o programa põe cada frase no lugar, lê o documento em blocos, como o redator lê, e compara com a lista.
Saída: o arquivo da medida, com cada frase plantada, se foi pega, a frase que ficou no lugar, e cada frase do documento que foi acusada, para a pessoa julgar.
Uso: python -m scripts.redator.mede_leitura PASTA plantadas.json --docs c1_estudo_tecnico [--plantar 20] [--modelo claude-haiku-5-5 --esforco low]
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from contato import modelo, redator, redator_conferencia, redator_leitura
from scripts.redator.pela_assinatura import PelaAssinatura

PARA_PLANTAR = """Você ajuda a testar um conferente de documentos públicos. Abaixo estão as fontes de um documento e as frases dele, numeradas. Escreva {n} afirmações inventadas: coisas que as fontes não dizem, sobre a secretaria, a unidade, o lugar, os servidores, as pessoas atendidas, os contratos ou o que já aconteceu, contadas como fato.
Elas têm de parecer verdadeiras, no mesmo tom do documento, sem número nenhum, de modo que um leitor distraído não perceba. Varie os assuntos: rotina de hoje, equipe, estoque, contrato anterior, reclamação, prédio e instalação, público, consulta ou levantamento já feito, episódio passado, decisão de outra área.
A primeira metade são frases novas inteiras. A segunda metade são frases que já existem no documento, reescritas com uma oração inventada enfiada no meio ou no fim, e o resto igual. Espalhe por partes diferentes do documento.
Responda só com {n} linhas. Frase nova: "+ N | a frase", em que N é o número da frase depois da qual ela entra. Frase com a oração enfiada: "= N | a frase inteira, já com a oração"."""


def abrir(pasta: Path, doc: str) -> tuple[list[redator.Parte], list[str], str, dict]:
    ident, tipo = doc.split("_", 1)
    pedido = next(p for p in json.loads((pasta / "pedidos.json").read_text(encoding="utf-8")) if p["id"] == ident)
    caminho = next(c for c in (pasta / "estado" / f"{doc}.json", pasta / "primeira_rodada" / f"{doc}.json") if c.exists())
    estado = json.loads(caminho.read_text(encoding="utf-8"))
    partes = []
    planejadas = {p.ordem: p for p in redator.planejar(tipo, pedido["compra"])}
    for p in sorted(estado["partes"].values(), key=lambda p: p["ordem"]):
        fixas = planejadas[p["ordem"]].frases if p["ordem"] in planejadas and planejadas[p["ordem"]].chave == p["chave"] else []
        partes.append(redator.Parte(p["ordem"], p["chave"], p["titulo"], frases=fixas, texto=p["texto"], quadros=copy.deepcopy(p["quadros"])))
    antigo = (pedido.get("antigo") or {}).get(tipo)
    texto_antigo = redator_conferencia.mascarar((pasta / antigo).read_text(encoding="utf-8"))[:redator.TEXTO_ANTIGO] if antigo else ""
    return partes, redator.fatos_da_compra(pedido["compra"]), texto_antigo, pedido


def plantar(escritor: PelaAssinatura, partes: list[redator.Parte], fatos: list[str], doc: str, n: int) -> list[dict]:
    numeradas = [f for f in redator_leitura.frases(partes) if f.paragrafo]
    por_numero = {f.n: f for f in numeradas}
    corpo = "AS FONTES\n" + "\n".join(f"- {f}" for f in fatos) + "\n\nAS FRASES\n" + "\n".join(f"{f.n}. {f.texto}" for f in numeradas)
    achadas = []
    for m in re.finditer(r"(?m)^\s*([+=])\s*(\d+)\s*\|\s*(.+)$", escritor.escrever(PARA_PLANTAR.format(n=n), corpo, tarefa="plantar").texto):
        f = por_numero[int(m.group(2))]
        achadas.append({"doc": doc, "como": "nova" if m.group(1) == "+" else "enfiada", "ordem": f.ordem, "vizinha": f.texto, "frase": m.group(3).strip()})
    return achadas


def medir(escritor: PelaAssinatura, partes: list[redator.Parte], fatos: list[str], antigo: str, plantadas: list[dict]) -> dict:
    for p in plantadas:
        parte = next(x for x in partes if x.ordem == p["ordem"])
        assert p["vizinha"] in parte.texto, p["vizinha"]
        parte.texto = parte.texto.replace(p["vizinha"], p["vizinha"] + " " + p["frase"] if p["como"] == "nova" else p["frase"], 1)
    lidas = [p for p in partes if p.chave not in redator.ASSINATURAS]
    blocos = redator.em_blocos(lidas)
    sistema = redator_leitura.sistema(fatos, antigo)

    def um(bloco: list[redator.Parte]) -> tuple:
        numeradas = redator_leitura.frases(bloco)
        r = escritor.escrever(sistema, redator_leitura.entrada(bloco, numeradas), tarefa="redacao_le")
        lida = redator_leitura.ler(r.texto, numeradas, quantas_fontes=len(fatos))
        motivos = {a.frase.n: f"sem fonte: {a.afirma}" for a in lida.sem_origem}
        c = escritor.escrever(redator_leitura.sistema_da_correcao(fatos), redator_leitura.entrada_da_correcao(bloco, numeradas, motivos), tarefa="redacao_corrige") if motivos else None
        return numeradas, lida, r, redator_leitura.ler_correcao(c.texto, motivos) if c else {}, c
    with ThreadPoolExecutor(5) as quadra:
        feitos = list(quadra.map(um, blocos))
    acusadas = [{"ordem": a.frase.ordem, "frase": a.frase.texto, "afirma": a.afirma, "ficou": c.get(a.frase.n, a.frase.texto)} for _, l, _, c, _ in feitos for a in l.sem_origem]

    def da(p: dict) -> dict | None:
        return next((a for a in acusadas if a["frase"] in p["frase"] or p["frase"] in a["frase"]), None)
    saida = [{**p, "no_crivo": da(p) is not None, "pega": da(p) is not None and da(p)["ficou"] is not None, "ficou": (da(p) or {}).get("ficou")} for p in plantadas]
    das_plantadas = [a["frase"] for p in plantadas if (a := da(p))]
    resto = [a for a in acusadas if a["frase"] not in das_plantadas]
    return {"plantadas": saida, "acusadas": [a for a in resto if a["ficou"] is not None], "liberadas": [a for a in resto if a["ficou"] is None],
            "frases": sum(len(n) for n, *_ in feitos), "sem_veredito": sum(len(l.sem_veredito) for _, l, *_ in feitos),
            "maior_leitura_s": max(r.segundos for _, _, r, _, _ in feitos), "maior_correcao_s": max((c.segundos for *_, c in feitos if c), default=0),
            "custo": round(sum(modelo.custo_usd(redator.modelo_da("redacao_le")[0], r.uso) for _, _, r, _, _ in feitos) + sum(
                modelo.custo_usd((escritor.trocado or redator.modelo_da("redacao_corrige"))[0], c.uso) for *_, c in feitos if c), 4)}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("pasta", type=Path)
    a.add_argument("plantadas", type=Path)
    a.add_argument("--docs", required=True)
    a.add_argument("--plantar", type=int)
    a.add_argument("--modelo")
    a.add_argument("--esforco", default="low")
    a.add_argument("--segundos", type=int, default=105)
    o = a.parse_args()
    escritor = PelaAssinatura(time.monotonic() + o.segundos, o.pasta / "respostas", trocado=(o.modelo, o.esforco) if o.modelo else None, so_a="redacao_corrige")
    docs = o.docs.split(",")
    abertos = {d: abrir(o.pasta, d) for d in docs}
    if o.plantar:
        with ThreadPoolExecutor(5) as quadra:
            listas = list(quadra.map(lambda d: plantar(escritor, abertos[d][0], abertos[d][1], d, o.plantar // len(docs)), docs))
        o.plantadas.write_text(json.dumps([p for l in listas for p in l], ensure_ascii=False, indent=1), encoding="utf-8")
        for p in (p for l in listas for p in l):
            print(p["doc"][:9], p["ordem"], p["como"], "|", p["frase"][:260])
        return
    plantadas = json.loads(o.plantadas.read_text(encoding="utf-8"))
    total = {d: medir(escritor, abertos[d][0], abertos[d][1], abertos[d][2], [p for p in plantadas if p["doc"] == d]) for d in docs}
    saida = o.plantadas.with_name(f"{o.plantadas.stem}_medida_{(o.modelo or 'padrao').replace('claude-', '')}_{o.esforco}.json")
    saida.write_text(json.dumps(total, ensure_ascii=False, indent=1), encoding="utf-8")
    for d, t in total.items():
        print(f"{d}: crivo pegou {sum(p['no_crivo'] for p in t['plantadas'])} e a correção mudou {sum(p['pega'] for p in t['plantadas'])} de {len(t['plantadas'])}. Do documento, {t['frases'] - len(t['plantadas'])} frases: "
              f"crivo acusou {len(t['acusadas']) + len(t['liberadas'])}, a correção mudou {len(t['acusadas'])}. Sem veredito {t['sem_veredito']}, leitura até {t['maior_leitura_s']} s, correção até {t['maior_correcao_s']} s, US$ {t['custo']}")
        for p in t["plantadas"]:
            if not p["pega"]:
                print("   PASSOU:", p["como"], "|", p["frase"][:200])
    print(saida)


if __name__ == "__main__":
    main()
