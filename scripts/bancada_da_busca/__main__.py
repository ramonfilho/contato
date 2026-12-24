"""Os comandos da bancada da busca das compras parecidas. O que ela é, e como se usa, está em scripts/bancada_da_busca/__init__.py.

copiar      copia a base do dia para o Postgres do Mac e a confere. Só lê a base do ar.
guardar     guarda um conjunto de pedidos com gabarito na pasta fechada.
usadas      soma compras à lista das que já entraram em algum conjunto.
conjuntos   mostra os conjuntos guardados, só com contagens.
medir       mede um commit ao lado do que está no ar e escreve o arquivo da medida.
provar      mede um commit que o ar já respondeu, compara os dois e calibra a estimativa do tempo.
Saída: 0 pronto, 3 parou (o motivo está na frase), 4 faltou tempo nesta chamada (chame de novo o mesmo comando, que ele continua de onde parou).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.bancada_da_busca import conjuntos, conta, medida, relatorio, roda, versoes  # noqa: E402

MEDIDAS = conjuntos.PASTA / "medidas"
CALIBRACAO = conjuntos.PASTA / "calibracao.json"
CONCORDANCIA_MINIMA = 0.8         # do primeiro cartão contra o do ar. Abaixo disso a prova não calibra nada
PARADO, FALTOU_TEMPO = 3, 4
DE_NOVO = "O tempo desta chamada acabou {onde}. Chame de novo o mesmo comando, e ele continua de onde parou."


# ------------------------------------------------------------------------------------------------------------------------------ a cópia

def nome_da_copia(dia: str | None) -> str:
    dia = dia or time.strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia):
        raise versoes.Parou("o dia da base tem de ser AAAA-MM-DD")
    return f"bancada_{dia.replace('-', '_')}"


def ficha_da_copia(nome: str) -> dict[str, Any] | None:
    """A ficha que copia.py escreveu, vazia quando a cópia mal começou, ou None quando o banco não existe."""
    import psycopg
    with versoes.administrador() as con:
        if con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone() is None:
            return None
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        if con.execute("SELECT to_regclass('bancada_ficha')").fetchone()[0] is None:
            return {}
        return dict(con.execute("SELECT chave, valor FROM bancada_ficha").fetchall())


def copiar(a: argparse.Namespace) -> int:
    nome = nome_da_copia(None)
    if a.refazer:
        versoes.apagar(nome)
    ficha = ficha_da_copia(nome)
    if ficha and "conferida" in ficha:
        print(f"A cópia {nome} já existe e foi conferida em {ficha['conferida']['quando']}. Para refazer: --refazer")
        return 0
    commit = versoes.no_ar()
    if ficha is None:
        with versoes.administrador() as con:
            con.execute(f'CREATE DATABASE "{nome}"')
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        codigo = versoes.extrair(commit, Path(pasta))
        r = versoes.processo(sys.executable, "copia.py", {"codigo": str(codigo), "banco": versoes.url_de(nome), "commit": commit, "segundos": a.segundos}, codigo, mostra=True)[-1]
    if not r["acabou"]:
        print(DE_NOVO.format(onde=f"com {r['lidas']} de {r['de']} compras lidas e {r['vetores']} vetores calculados"))
        return FALTOU_TEMPO
    for item in r["itens"]:
        print(f"{'bate    ' if item['bate'] else 'NÃO BATE'} {item['o_que']}: no ar {item['no_ar']}, na cópia {item['na_copia']}"
              + (f" (maior diferença da nota: {item['maior_diferenca_da_nota']})" if "maior_diferenca_da_nota" in item else ""))
    if not all(item["bate"] for item in r["itens"]):
        print(f"PAREI: a cópia {nome} não confere, e a bancada não mede nela. Para começar de novo: copiar --refazer", file=sys.stderr)
        return PARADO
    print(f"A cópia {nome} está pronta e conferida.")
    return 0


# ------------------------------------------------------------------------------------------------------------------------- os conjuntos

def guardar(a: argparse.Namespace) -> int:
    print(json.dumps(conjuntos.guardar(a.nome, a.tipo, a.pedidos, a.gabarito, a.secretaria), ensure_ascii=False, indent=1))
    return 0


def usadas(a: argparse.Namespace) -> int:
    for arquivo in a.somar:
        chaves = set(conta.CHAVE.findall(arquivo.read_text(encoding="utf-8")))
        print(f"{arquivo.name}: {len(chaves)} compras, {conjuntos.somar_usadas(chaves, a.fonte or arquivo.name)} novas na lista")
    print(f"A lista das compras usadas tem {len(conjuntos.usadas())}.")
    return 0


def listar(_: argparse.Namespace) -> int:
    for nome in conjuntos.nomes():
        print(json.dumps(conjuntos.resumo(conjuntos.abrir(nome)), ensure_ascii=False))
    return 0


# ----------------------------------------------------------------------------------------------------------------------------- a medida

def _comecar(a: argparse.Namespace, pasta: str, identidade: list[Any]) -> medida.Medida:
    banco = nome_da_copia(a.base)
    return medida.Medida(a.conjunto, banco, ficha_da_copia(banco), a.segundos, Path(pasta), [a.comando, *identidade])


def calibracao_guardada() -> dict[str, Any] | None:
    return json.loads(CALIBRACAO.read_text(encoding="utf-8")) if CALIBRACAO.exists() else None


def medir(a: argparse.Namespace) -> int:
    nova, do_ar, calibracao = versoes.resolver(a.commit), versoes.resolver(a.ar) if a.ar else versoes.no_ar(), calibracao_guardada()
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = _comecar(a, pasta, [do_ar, nova, calibracao and calibracao["quando"]])
        try:
            feitas = [m.versao("versão do ar", do_ar, calibracao)] if nova != do_ar else []
            feitas.append(m.versao("versão medida", nova, calibracao, feitas[0]["tempo"]["banco_do_mac"] if feitas and calibracao and calibracao["commit"] == do_ar else None))
        except medida.FaltouTempo as passo:
            m.pausar()
            print(DE_NOVO.format(onde=f"no passo {passo}"))
            return FALTOU_TEMPO
    quando, gasto = time.strftime("%d/%m/%Y %H:%M:%S"), m.gasto()
    feita = {"feita_em": quando, "conjunto": conjuntos.resumo(m.conjunto), "decide": conjuntos.decide(m.conjunto, nova), "base": {"banco": m.copia, **{
        k: m.base[k] for k in ("quando", "commit_do_ar", "compras_da_prefeitura")}}, "e_o_do_ar": nova == do_ar, "conhecidos": len(m.conhecidos), "calibracao": calibracao,
        "comparacao": conta.compara(feitas[0]["linhas"], feitas[-1]["linhas"]) if len(feitas) > 1 else None, "duracao_s": gasto["segundos"], "perguntas": gasto["perguntas"],
        "carga_do_mac": round(os.getloadavg()[0], 1), "versoes": [{k: v for k, v in f.items() if k != "respostas"} for f in feitas]}
    escrito = relatorio.texto(feita)
    arquivo = relatorio.gravar(feita, MEDIDAS, relatorio.nome_do_arquivo("medida", quando, nova, m.conjunto["nome"]), escrito)
    conjuntos.anotar_medida(m.conjunto["nome"], nova, arquivo)
    m.terminar()
    print("\n" + escrito)
    print(f"Arquivo da medida: {arquivo}")
    if a.lote:
        print(f"Linha no vereditos_do_lote_{a.lote}.txt: {relatorio.apontar(conjuntos.DADOS / f'vereditos_do_lote_{a.lote}.txt', a.pacote, nova, arquivo)}")
    return 0


# ------------------------------------------------------------------------------------------------------------------------------ a prova

def respostas_do_ar(arquivo: Path) -> dict[str, dict[str, Any]]:
    """O que o ar respondeu a cada pedido de uma rodada, pela página e pela chamada direta, com a medida que a função escreveu no registro."""
    saida = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if not linha.strip():
            continue
        d = json.loads(linha)
        pagina, direta, registro = d["pagina"], d["direta"]["resultado"], d["registro"]
        registro = registro[-1]["medida"] if isinstance(registro, list) else registro       # as rodadas de 24/12/2026 escreveram dos dois jeitos
        saida[str(d["n"])] = {
            "pedido": d["pedido"], "segundos": pagina["segundos"], "total_ms": registro["ms_total"], "etapas": roda.etapas_da_medida(registro), "banco": roda.chamadas_da_medida(registro),
            "pagina": {"cartoes": [[k] for k in pagina["chaves"]], "selecionada": [pagina["selecionada"]] if pagina["selecionada"] else None, "disse": pagina["veredito"]},
            "direta": roda.em_cartoes(direta, [])}
    return saida


def concordam(a: dict[str, dict[str, Any]], b: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Em quantos pedidos as duas rodadas deram o mesmo primeiro cartão, as mesmas 3 compras e a mesma resposta do modelo."""
    def mesma(x: list[str], y: list[str]) -> bool:
        return not set(x).isdisjoint(y)
    return {"primeiro_cartao": sum(mesma(a[n]["cartoes"][0], b[n]["cartoes"][0]) for n in a),
            "as_3_compras": sum(all(any(mesma(x, y) for y in b[n]["cartoes"]) for x in a[n]["cartoes"]) for n in a),
            "resposta_do_modelo": sum(a[n]["disse"] == b[n]["disse"] for n in a)}


def provar(a: argparse.Namespace) -> int:
    commit, ar, anterior = versoes.resolver(a.commit), respostas_do_ar(a.saidas), calibracao_guardada()
    if anterior and anterior["commit"] == commit:
        anterior = None
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = _comecar(a, pasta, [commit, roda.resumo_de(ar), anterior and anterior["quando"]])
        casos = m.conjunto["casos"]
        if {c["n"]: c["pedido"] for c in casos} != {n: r["pedido"] for n, r in ar.items()}:
            raise versoes.Parou("os pedidos do conjunto não são os da rodada no ar")
        provisoria = {"commit": commit, "buscas": [{"vetor": r["etapas"]["vetor"], "modelo": r["etapas"]["modelo"], "banco": r["banco"], "fora": round(1000 * r["segundos"] - r["total_ms"], 1)}
                                                   for r in (ar[c["n"]] for c in casos)]}
        try:
            feita = m.versao("bancada", commit, provisoria, anterior=anterior)
        except medida.FaltouTempo as passo:
            m.pausar()
            print(DE_NOVO.format(onde=f"no passo {passo}"))
            return FALTOU_TEMPO
    quando, gasto = time.strftime("%d/%m/%Y %H:%M:%S"), m.gasto()
    lados = {"bancada": feita["respostas"], "página no ar": {n: r["pagina"] for n, r in ar.items()}, "chamada direta no ar": {n: r["direta"] for n, r in ar.items()}}
    prova = {"feita_em": quando, "commit": commit, "assunto": feita["assunto"], "conjunto": conjuntos.resumo(m.conjunto), "saidas": str(a.saidas), "base": {"banco": m.copia, "quando": m.base["quando"]},
             "somas": {nome: conta.soma([conta.julga(c, r[c["n"]], m.na_base) for c in casos]) for nome, r in lados.items()},
             "concordam": {f"{x} e {y}": concordam(lados[x], lados[y]) for x, y in (("bancada", "página no ar"), ("bancada", "chamada direta no ar"), ("página no ar", "chamada direta no ar"))},
             "tempo": {**feita["tempo"], "medidos_no_ar": [ar[c["n"]]["segundos"] for c in casos]}, "anterior": anterior and {
                 "commit": anterior["commit"], "quando": anterior["quando"], "vetor_mudou": not versoes.mesma_funcao_do_vetor(commit, anterior["commit"])},
             "duracao_s": gasto["segundos"], "perguntas": gasto["perguntas"], "custo_por_pedido": feita["custo_por_pedido"]}
    passou = prova["concordam"]["bancada e página no ar"]["primeiro_cartao"] >= CONCORDANCIA_MINIMA * len(casos)
    if passou:
        conjuntos.gravar_de_uma_vez(CALIBRACAO, json.dumps({**provisoria, "quando": quando, "pedidos": len(casos), "conjunto": m.conjunto["nome"], **{
            k: feita["tempo"][k] for k in ("banco_do_mac", "pergunta", "saida")}}, indent=1).encode())
    escrito = relatorio.texto_da_prova(prova, passou)
    arquivo = relatorio.gravar(prova, MEDIDAS, relatorio.nome_do_arquivo("prova", quando, commit, m.conjunto["nome"]), escrito)
    m.terminar()
    print("\n" + escrito)
    print(f"Arquivo da prova: {arquivo}")
    return 0 if passou else PARADO


# --------------------------------------------------------------------------------------------------------------------------- o comando

def _argumentos() -> argparse.Namespace:
    leitor = argparse.ArgumentParser(prog="python3 scripts/bancada_da_busca", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    comandos = leitor.add_subparsers(dest="comando", required=True)

    def comando(nome: str, funcao: Any, com_medida: bool = False) -> argparse.ArgumentParser:
        c = comandos.add_parser(nome)
        c.set_defaults(funcao=funcao)
        if com_medida:
            c.add_argument("--commit", required=True, help="o commit a medir")
            c.add_argument("--conjunto", required=True, help="o nome de um conjunto guardado")
            c.add_argument("--base", help="o dia da cópia (AAAA-MM-DD). O padrão é a de hoje")
        if com_medida or nome == "copiar":
            c.add_argument("--segundos", type=float, default=150.0, help="quanto esta chamada pode durar. O Claude Code passa para segundo plano o comando que chega a 180 s")
        return c
    comando("copiar", copiar).add_argument("--refazer", action="store_true", help="apaga a cópia de hoje e começa de novo")
    g = comando("guardar", guardar)
    g.add_argument("--nome", required=True)
    g.add_argument("--tipo", required=True, choices=(conjuntos.FIXO, conjuntos.INEDITO))
    g.add_argument("--pedidos", type=Path, required=True)
    g.add_argument("--gabarito", type=Path, required=True)
    g.add_argument("--secretaria", help="a secretaria de quem pede, quando o pedido não diz (ela muda a ordem dos cartões)")
    u = comando("usadas", usadas)
    u.add_argument("--somar", type=Path, nargs="+", default=[])
    u.add_argument("--fonte")
    comando("conjuntos", listar)
    m = comando("medir", medir, True)
    m.add_argument("--ar", help="o commit do ar. O padrão é o da última publicação verde")
    m.add_argument("--lote", help="o número do lote, para a medida entrar em vereditos_do_lote_<N>.txt")
    m.add_argument("--pacote", help="o número do pacote medido, junto com --lote")
    comando("provar", provar, True).add_argument("--saidas", type=Path, required=True, help="o saidas.jsonl da rodada no ar")
    a = leitor.parse_args()
    if bool(getattr(a, "lote", None)) != bool(getattr(a, "pacote", None)):
        leitor.error("--lote e --pacote andam juntos")
    return a


def main() -> int:
    a = _argumentos()
    try:
        versoes.no_python_da_nuvem()
        return a.funcao(a)
    except (versoes.Parou, conjuntos.ConjuntoRecusado, conta.GabaritoEstranho) as erro:
        print(f"PAREI: {erro}.", file=sys.stderr)
        return PARADO


if __name__ == "__main__":
    sys.exit(main())
