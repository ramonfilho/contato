"""Os comandos da bancada da busca das compras parecidas. O que ela é, e como se usa, está em scripts/bancada_da_busca/__init__.py.

copiar      copia a base do dia para o Postgres do Mac e a confere. Só lê a base do ar.
guardar     guarda um conjunto de pedidos com gabarito na pasta fechada.
usadas      soma compras à lista das que já foram a resposta certa de algum pedido.
ineditas    conta as compras que ainda servem para um conjunto inédito e, com --gravar, põe a lista delas na pasta fechada, para quem escreve o conjunto.
conjuntos   mostra os conjuntos guardados, só com contagens.
medir       mede um commit ao lado do que está no ar e escreve o arquivo da medida.
provar      mede um commit que o ar já respondeu, compara os dois e calibra a estimativa do tempo.
Saída: 0 pronto, 3 parou (o motivo está na frase), 4 faltou tempo nesta chamada (chame de novo o mesmo comando, que ele continua de onde parou).
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.bancada_da_busca import conjuntos, conta, copia, medida, relatorio, roda, versoes  # noqa: E402
from scripts.bancada_da_busca.compras import CHAVE, Compras, GabaritoEstranho  # noqa: E402

MEDIDAS = conjuntos.PASTA / "medidas"
CALIBRACAO = conjuntos.PASTA / "calibracao.json"
CONCORDANCIA_MINIMA = 0.8         # do primeiro cartão contra o do ar. Abaixo disso a prova não calibra nada
PARADO, FALTOU_TEMPO = 3, 4
CONFERE_O_INEDITO_S = 45          # procurar os textos do conjunto em todos os JSON da pasta de dados. Em 24/12/2026 eram 829 MB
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
        antiga = ficha["conferida"].get("formato") != copia.FORMATO
        print(f"A cópia {nome} {'foi feita por uma bancada mais antiga, e esta não mede nela' if antiga else 'já existe e foi conferida em ' + ficha['conferida']['quando']}. Para refazer: --refazer")
        return PARADO if antiga else 0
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

def _base_do_dia(dia: str | None) -> Compras:
    """As compras da cópia conferida."""
    import psycopg
    nome = nome_da_copia(dia)
    if ((ficha_da_copia(nome) or {}).get("conferida") or {}).get("formato") != copia.FORMATO:
        raise versoes.Parou(f"não há cópia conferida da base com o nome {nome}. Rode antes: python3 scripts/bancada_da_busca copiar")
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        return Compras(copia.juncao(con), copia.com_documento(con))


def guardar(a: argparse.Namespace) -> int:
    print(json.dumps(conjuntos.guardar(a.nome, a.tipo, a.pedidos, a.gabarito, a.secretaria, _base_do_dia(a.base), a.aviso), ensure_ascii=False, indent=1))
    if a.tipo == conjuntos.INEDITO:
        print(f"ATENÇÃO: o pedido e o gabarito continuam em texto aberto, e uma procura de texto os mostra a quem constrói. Apague {a.pedidos.resolve()} e {a.gabarito.resolve()}, "
              "e o que mais houver na pasta deles sobre este conjunto. Enquanto eles existirem, a medida não deixa o conjunto decidir.")
    return 0


def ineditas(a: argparse.Namespace) -> int:
    """Quantas compras com documento lido nunca foram a certa, a que vale nem a parecida de um pedido. Só mostra contagens, e a lista vai para a pasta fechada."""
    base = _base_do_dia(a.base)
    visto = conjuntos.ja_visto(base)
    livres = {compra: publicacoes for compra, publicacoes in base.publicacoes().items() if compra not in visto.compras}
    print(f"Na cópia {nome_da_copia(a.base)}, das {len(base.com_documento)} compras com documento lido, {len(livres)} nunca foram a resposta de um pedido "
          f"({sum(map(len, livres.values()))} publicações).")
    print(f"Elas dão {len(livres) // a.tamanho} conjuntos inéditos de {a.tamanho} pedidos de compra real, e cada conjunto decide uma versão só. As parecidas dos pedidos de coisa nunca comprada "
          "também têm de sair delas.")
    if a.gravar:
        arquivo = conjuntos.FECHADA / "para_quem_escreve" / f"ineditas_{nome_da_copia(a.base).removeprefix('bancada_')}.json.gz"
        conjuntos.gravar_de_uma_vez(arquivo, gzip.compress(json.dumps(list(livres.values())).encode(), mtime=0))
        print(f"A lista está em {arquivo}. Ela é de quem escreve o conjunto, e quem constrói a busca não abre.")
    return 0


def usadas(a: argparse.Namespace) -> int:
    for arquivo in a.somar:
        chaves = set(CHAVE.findall(arquivo.read_text(encoding="utf-8")))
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
    return medida.Medida(a.conjunto, banco, ficha_da_copia(banco), a.segundos, Path(pasta), [a.comando, *identidade], a.refazer_tempo)


def calibracao_guardada() -> dict[str, Any] | None:
    return json.loads(CALIBRACAO.read_text(encoding="utf-8")) if CALIBRACAO.exists() else None


def _avisos(m: medida.Medida, nova: str, do_ar: str) -> list[str]:
    """O que quem lê o resultado precisa saber antes de decidir por ele."""
    faltam, hoje = versoes.faltam_nele(nova, do_ar), nome_da_copia(None)
    return [*([f"a base é a da cópia {m.copia}, e não a de hoje."] if m.copia != hoje else []),
            *([f"o commit medido não tem {faltam} commit{'s' if faltam != 1 else ''} da versão com que é comparado. O que sobe é o pacote junto com eles, e a diferença medida aqui pode não ser do "
               "pacote. Junte a linha principal ao ramo e meça de novo."] if faltam else []),
            *([m.conjunto["aviso"]] if m.conjunto.get("aviso") else [])]


def medir(a: argparse.Namespace) -> int:
    nova, do_ar, calibracao = versoes.resolver(a.commit), versoes.resolver(a.ar) if a.ar else versoes.no_ar(), calibracao_guardada()
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = _comecar(a, pasta, [do_ar, nova, calibracao and calibracao["quando"]])
        tipos, pedidos = conta.tipos(m.conjunto["casos"], m.compras), len(m.conjunto["casos"])
        if tipos["fora_da_base"] + tipos["sem_gabarito"] == pedidos:
            raise versoes.Parou(f"nenhum pedido do conjunto {m.conjunto['nome']} entra na conta: em {tipos['fora_da_base']} de {pedidos} a cópia não tem a compra que o gabarito espera, e em "
                                f"{tipos['sem_gabarito']} o gabarito não diz se há parecida. A medida não tem resultado, e nada foi escrito")
        try:
            feitas = [m.versao("versão comparada" if a.ar else "versão do ar", do_ar, calibracao)] if nova != do_ar else []
            feitas.append(m.versao("versão medida", nova, calibracao))
            if m.conjunto["tipo"] == conjuntos.INEDITO:
                m.cabe("que confere se o conjunto ainda é inédito", CONFERE_O_INEDITO_S)
        except medida.FaltouTempo as passo:
            m.pausar()
            print(DE_NOVO.format(onde=f"no passo {passo}"))
            return FALTOU_TEMPO
    quando, gasto = time.strftime("%d/%m/%Y %H:%M:%S"), m.gasto()
    # o que já foi visto é olhado agora, no fim, e não quando o conjunto foi guardado nem quando a medida começou
    veredito = conta.resultado(feitas, not a.ar, conjuntos.por_que_nao_decide(conjuntos.abrir(m.conjunto["nome"]), nova, m.compras), m.conjunto["tipo"] == conjuntos.INEDITO)
    feita = {"feita_em": quando, "resultado": veredito, "bancada": versoes.da_bancada(), "conjunto": conjuntos.resumo(m.conjunto), "base": {"banco": m.copia, **{
        k: m.base[k] for k in ("quando", "commit_do_ar", "compras_da_prefeitura")}}, "e_o_do_ar": nova == do_ar and not a.ar, "escolhido_a_mao": bool(a.ar), "avisos": _avisos(m, nova, do_ar),
        "conhecidos": len(m.conhecidos), "calibracao": calibracao,
        "comparacao": conta.compara(feitas[0]["linhas"], feitas[-1]["linhas"]) if len(feitas) > 1 else None, "duracao_s": gasto["segundos"], "perguntas": gasto["perguntas"], "versoes": [{k: v for k, v in f.items() if k != "respostas"} for f in feitas]}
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

def espera_da_pessoa(pagina: dict[str, Any], n: Any) -> float:
    """Os segundos do pedido até a lista, somando a tentativa que falhou antes. Cada rodada de 24/12/2026 deu um nome ao campo, e "segundos" é só a última tentativa."""
    for campo in ("segundos_somados_ate_a_resposta", "segundos_somados_ate_responder"):
        if isinstance(pagina.get(campo), (int, float)):
            return pagina[campo]
    if len(pagina.get("tentativas") or [1]) > 1:
        raise versoes.Parou(f"o pedido {n} da rodada do ar teve mais de uma tentativa, e a rodada não diz quanto a pessoa esperou no total")
    return pagina["segundos"]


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
            "pedido": d["pedido"], "segundos": espera_da_pessoa(pagina, d["n"]), "total_ms": registro["ms_total"], "etapas": roda.etapas_da_medida(registro), "banco": roda.chamadas_da_medida(registro),
            "pagina": {"cartoes": [[k] for k in pagina["chaves"]], "selecionada": [pagina["selecionada"]] if pagina["selecionada"] else None, "disse": pagina["veredito"]},
            "direta": roda.em_cartoes(direta, [])}
    return saida


def hora_da_rodada(arquivo: Path) -> str:
    """Quando o ar respondeu ao último pedido: "2026-12-24 16:38:24". Vazia quando a rodada não anotou a hora."""
    return max(str(json.loads(linha).get("hora") or "")[:19].replace("T", " ") for linha in arquivo.read_text(encoding="utf-8").splitlines() if linha.strip())


def mais_nova_que_a_guardada(guardada: dict[str, Any] | None, rodada_em: str) -> bool:
    """Se a rodada pode trocar a calibração. Refazer a prova de um lote antigo não pode trocar os tempos do ar de hoje pelos dele."""
    return guardada is None or rodada_em >= guardada.get("rodada_em", "")


def concordam(a: dict[str, dict[str, Any]], b: dict[str, dict[str, Any]], compra_de: Compras | dict[str, str] | None) -> dict[str, int]:
    """Em quantos pedidos as duas rodadas mostraram a mesma primeira compra e as mesmas 3, e deram a mesma resposta do modelo."""
    compras = Compras.desta(compra_de)
    pares = [(compras.resposta(a[n]), compras.resposta(b[n])) for n in a]
    return {"primeiro_cartao": sum(x.cartoes[:1] == y.cartoes[:1] for x, y in pares), "as_3_compras": sum(set(x.cartoes) == set(y.cartoes) for x, y in pares),
            "resposta_do_modelo": sum(x.disse == y.disse for x, y in pares)}


def provar(a: argparse.Namespace) -> int:
    commit, ar, guardada, rodada_em = versoes.resolver(a.commit), respostas_do_ar(a.saidas), calibracao_guardada(), hora_da_rodada(a.saidas)
    anterior = None if guardada and guardada["commit"] == commit else guardada
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = _comecar(a, pasta, [commit, roda.resumo_de(ar), anterior and anterior["quando"]])
        casos = m.conjunto["casos"]
        if {c["n"]: c["pedido"] for c in casos} != {n: r["pedido"] for n, r in ar.items()}:
            raise versoes.Parou("os pedidos do conjunto não são os da rodada no ar")
        provisoria = {"commit": commit, "conjunto": m.conjunto["nome"], "buscas": [{"vetor": r["etapas"]["vetor"], "modelo": r["etapas"]["modelo"], "banco": r["banco"], "fora": round(1000 * r["segundos"] - r["total_ms"], 1)}
                                                   for r in (ar[c["n"]] for c in casos)]}
        try:
            feita = m.versao("bancada", commit, provisoria, anterior=anterior)
        except medida.FaltouTempo as passo:
            m.pausar()
            print(DE_NOVO.format(onde=f"no passo {passo}"))
            return FALTOU_TEMPO
    quando, gasto = time.strftime("%d/%m/%Y %H:%M:%S"), m.gasto()
    lados = {"bancada": feita["respostas"], "página no ar": {n: r["pagina"] for n, r in ar.items()}, "chamada direta no ar": {n: r["direta"] for n, r in ar.items()}}
    prova = {"feita_em": quando, "bancada": versoes.da_bancada(), "commit": commit, "assunto": feita["assunto"], "conjunto": conjuntos.resumo(m.conjunto), "saidas": str(a.saidas), "base": {"banco": m.copia, "quando": m.base["quando"]},
             "somas": {nome: conta.soma([conta.julga(c, r[c["n"]], compra_de=m.compras) for c in casos]) for nome, r in lados.items()},
             "concordam": {f"{x} e {y}": concordam(lados[x], lados[y], m.compras) for x, y in (("bancada", "página no ar"), ("bancada", "chamada direta no ar"), ("página no ar", "chamada direta no ar"))},
             "tempo": {**feita["tempo"], "medidos_no_ar": [ar[c["n"]]["segundos"] for c in casos]}, "anterior": anterior and {k: anterior[k] for k in ("commit", "quando")},
             "duracao_s": gasto["segundos"], "perguntas": gasto["perguntas"], "custo_por_pedido": feita["custo_por_pedido"]}
    passou = prova["concordam"]["bancada e página no ar"]["primeiro_cartao"] >= CONCORDANCIA_MINIMA * len(casos)
    prova["calibrou"] = passou and mais_nova_que_a_guardada(guardada, rodada_em)
    if prova["calibrou"]:
        conjuntos.gravar_de_uma_vez(CALIBRACAO, json.dumps({**provisoria, "quando": quando, "rodada_em": rodada_em, "pedidos": len(casos), **{
            k: feita["tempo"][k] for k in ("pergunta", "saida")}}, indent=1).encode())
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
            c.add_argument("--refazer-tempo", action="store_true", help="mede de novo o tempo das versões, em vez de usar o que já foi medido nesta cópia")
        if com_medida or nome in ("guardar", "ineditas"):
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
    g.add_argument("--aviso", help="uma frase que sai em toda medida feita com o conjunto")
    u = comando("usadas", usadas)
    u.add_argument("--somar", type=Path, nargs="+", default=[])
    u.add_argument("--fonte")
    i = comando("ineditas", ineditas)
    i.add_argument("--gravar", action="store_true", help="põe a lista das compras na pasta fechada, para quem escreve o conjunto")
    i.add_argument("--tamanho", type=int, default=30, help="quantos pedidos de compra real tem um conjunto. As provas de dezembro de 2026 tinham 30")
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
    except (versoes.Parou, conjuntos.ConjuntoRecusado, GabaritoEstranho) as erro:
        print(f"PAREI: {erro}.", file=sys.stderr)
        return PARADO


if __name__ == "__main__":
    sys.exit(main())
