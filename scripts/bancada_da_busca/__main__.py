"""Os comandos da bancada da busca das compras parecidas. O que ela é, e como se usa, está em scripts/bancada_da_busca/__init__.py.

copiar      copia a base do dia para o Postgres do Mac e a confere. Só lê a base do ar.
guardar     guarda um conjunto de pedidos com gabarito na pasta fechada.
usadas      soma compras à lista das que já entraram em algum conjunto.
conjuntos   mostra os conjuntos guardados, só com contagens.
medir       mede um commit ao lado do que está no ar e escreve o arquivo da medida.
provar      mede um commit que o ar já respondeu, compara os dois e calibra a estimativa do tempo.
Tudo roda em primeiro plano. O comando que passa de --segundos para, e chamado de novo continua de onde parou.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.bancada_da_busca import conjuntos, conta, copia, relatorio, roda, versoes  # noqa: E402

RESPOSTAS = conjuntos.FECHADA / "respostas_do_modelo"
MEDIDAS = conjuntos.PASTA / "medidas"
CALIBRACAO = conjuntos.PASTA / "calibracao.json"
CONHECIDOS = 5
PARECIDO_DEMAIS = 0.35            # a compra com outra de objeto parecido não serve de resposta conhecida: o modelo poderia apontar a outra
# Coisas que prefeitura nenhuma compra. O modelo não pode dizer que Contagem já comprou.
NUNCA_COMPRADAS = ("Contratação de voo tripulado à Lua para doze passageiros, com treinamento em gravidade zero",
                   "Aquisição de submarino nuclear de patrulha oceânica, com torpedos e tripulação")
PEDIDOS_DO_TEMPO = 40
CONCORDANCIA_MINIMA = 0.8         # do primeiro cartão contra o do ar. Abaixo disso a prova não calibra nada


# ------------------------------------------------------------------------------------------------------------------------------ a cópia

def nome_da_copia(dia: str | None) -> str:
    dia = dia or time.strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia):
        raise versoes.Parou("o dia da base tem de ser AAAA-MM-DD")
    return f"bancada_{dia.replace('-', '_')}"


def ficha_da_copia(nome: str) -> dict[str, Any] | None:
    """A ficha que copia.py escreveu, ou None quando o banco não existe ou ainda está vazio."""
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
        print(f"O tempo desta chamada acabou com {r['lidas']} compras lidas. Rode de novo o mesmo comando, e ele continua de onde parou.")
        return 4
    for item in r["itens"]:
        print(f"{'bate    ' if item['bate'] else 'NÃO BATE'} {item['o_que']}: no ar {item['no_ar']}, na cópia {item['na_copia']}"
              + (f" (maior diferença da nota: {item['maior_diferenca_da_nota']})" if "maior_diferenca_da_nota" in item else ""))
    if not all(item["bate"] for item in r["itens"]):
        print(f"PAREI: a cópia {nome} não confere, e a bancada não mede nela. Para começar de novo: copiar --refazer", file=sys.stderr)
        return 3
    print(f"A cópia {nome} está pronta e conferida ({r['chamadas']} chamadas só de leitura ao ar).")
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

def escolhe_conhecidos(compras: list[tuple[str, str, list[str]]]) -> list[dict[str, Any]]:
    """Pedidos de resposta sabida: o próprio objeto de compras que não têm outra parecida na base, e coisas que ninguém compra. `compras` é (chave, objeto,
    palavras do objeto), numa ordem que não depende de quem mede."""
    palavras, saida = [frozenset(p) for _, _, p in compras], []
    for i, (chave, objeto, _) in enumerate(compras):
        if len(saida) == CONHECIDOS:
            break
        if 60 <= len(objeto) <= 400 and all(len(palavras[i] & o) <= PARECIDO_DEMAIS * len(palavras[i] | o) for j, o in enumerate(palavras) if j != i):
            saida.append({"n": f"conhecido {len(saida) + 1}", "pedido": objeto, "tipo": "termo_de_referencia", "chave": chave})
    return saida + [{"n": f"nunca {i}", "pedido": texto, "tipo": "termo_de_referencia", "chave": None} for i, texto in enumerate(NUNCA_COMPRADAS, 1)]


def erros_nos_conhecidos(conhecidos: list[dict[str, Any]], respostas: dict[str, dict[str, Any]]) -> list[str]:
    """Os pedidos de resposta sabida que a versão errou."""
    certo = lambda p, r: (r["disse"] == conta.IGUAL and p["chave"] in r["cartoes"][0] and p["chave"] in (r["selecionada"] or [])) if p["chave"] else r["disse"] != conta.IGUAL
    return [p["n"] for p in conhecidos if not certo(p, respostas[p["n"]])]


class Medida:
    """O que as versões de uma mesma medida repartem: a cópia, os pedidos, as respostas do modelo e a estimativa do tempo."""

    def __init__(self, a: argparse.Namespace, pasta: Path):
        import psycopg
        conta.confere_o_conhecido()
        self.inicio, self.ate, self.pasta = time.time(), time.time() + a.segundos, pasta
        self.copia = nome_da_copia(a.base)
        ficha = ficha_da_copia(self.copia)
        if not ficha or "conferida" not in ficha:
            raise versoes.Parou(f"não há cópia conferida da base com o nome {self.copia}. Rode antes: python3 scripts/bancada_da_busca copiar")
        self.base, self.conjunto = ficha["conferida"], conjuntos.abrir(a.conjunto)
        self.claude = shutil.which("claude")
        if not self.claude:
            raise versoes.Parou("não achei o programa do Claude (claude) no Mac")
        self.vetores, self.antes = versoes.Vetores(), self._respostas_guardadas()
        with psycopg.connect(versoes.url_de(self.copia), autocommit=True) as con:
            if copia.impressao(con) != self.base["impressao"]:
                raise versoes.Parou(f"a cópia {self.copia} mudou depois de conferida. Rode de novo: python3 scripts/bancada_da_busca copiar --refazer")
            compras = con.execute(
                "SELECT c.chave_origem, c.objeto, c.palavras_do_objeto FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
                "JOIN bancada_compra_lida l ON l.chave_compra = c.chave_origem AND l.partes > 0 WHERE c.objeto IS NOT NULL ORDER BY md5(c.chave_origem)").fetchall()
        self.na_base, self.conhecidos = {chave for chave, _, _ in compras}, escolhe_conhecidos(compras)

    @staticmethod
    def _respostas_guardadas() -> int:
        return sum(1 for _ in RESPOSTAS.rglob("*.json.gz")) if RESPOSTAS.is_dir() else 0

    def perguntas(self) -> int:
        return self._respostas_guardadas() - self.antes

    def versao(self, nome: str, commit: str, calibracao: dict[str, Any] | None, fatores: dict[str, float] | None = None, anterior: dict[str, Any] | None = None) -> dict[str, Any]:
        """Uma versão inteira: os pedidos conhecidos, os do conjunto e o tempo. `fatores` são os da versão do ar, medidos nesta mesma rodada."""
        print(f"{time.strftime('%H:%M:%S')} {nome}: {commit[:7]} {versoes.assunto(commit)[:90]}", flush=True)
        codigo = versoes.extrair(commit, self.pasta)
        # o gabarito fica aqui. O processo da versão recebe só o pedido
        pedidos = [{k: c[k] for k in ("n", "pedido", "tipo", "forma", "secretaria")} for c in self.conjunto["casos"]]
        conhecidos = [{k: p[k] for k in ("n", "pedido", "tipo")} for p in self.conhecidos]
        with versoes.banco_da_versao(self.copia, codigo, commit) as (banco, feito):
            tarefa = {"banco": banco, "usuario_id": self.base["usuario_id"], "respostas": str(RESPOSTAS), "claude": self.claude, "ate": self.ate}
            vetores, resumos = self.vetores.dos_pedidos(codigo, {**tarefa, "pedidos": conhecidos + pedidos})
            tarefa["vetores"] = vetores
            errados = erros_nos_conhecidos(self.conhecidos, self._respostas(codigo, tarefa, conhecidos, nome))
            if errados:
                raise versoes.Parou(f"a {nome} ({commit[:7]}) errou pedidos de resposta sabida ({', '.join(errados)}). Nenhum número foi escrito")
            respostas = self._respostas(codigo, tarefa, pedidos, nome)
            print(f"{time.strftime('%H:%M:%S')} {nome}: {len(pedidos)} pedidos respondidos. Agora o tempo", flush=True)
            tempo = self._tempo(codigo, tarefa, pedidos, resumos, commit, calibracao, fatores, anterior)
        linhas = [conta.julga(caso, respostas[caso["n"]], self.na_base) for caso in self.conjunto["casos"]]
        return {"nome": nome, "commit": commit, "assunto": versoes.assunto(commit), "banco": feito, "linhas": linhas, "soma": conta.soma(linhas), "respostas": respostas,
                "custo_por_pedido": statistics.mean(r["custo_usd"] for r in respostas.values()), "tempo": tempo}

    def _tempo(self, codigo: Path, tarefa: dict[str, Any], todos: list[dict[str, Any]], resumos: dict[str, str], commit: str, calibracao: dict[str, Any] | None,
               fatores: dict[str, float] | None, anterior: dict[str, Any] | None) -> dict[str, Any]:
        """O tempo de até PEDIDOS_DO_TEMPO pedidos, espalhados pelo conjunto: no Mac e, com uma calibração, estimado para o ar."""
        pedidos = todos[::-(-len(todos) // PEDIDOS_DO_TEMPO)]
        primeira, *medidas = versoes.rodar(codigo, {**tarefa, "modo": "banco", "pedidos": pedidos})
        tarefa = {**tarefa, "modo": "espera", "pedidos": pedidos, "chamadas": {m["n"]: m["chamadas"] for m in medidas}}
        com_espera = lambda espera: {t["n"]: t for t in versoes.rodar(codigo, {**tarefa, "espera": espera}, versoes.ESPERAS_JUNTAS)}
        mac = com_espera({"vetor": {r: v["ms"] for r, v in tarefa["vetores"].items()}, "banco": 1.0, "modelo": 1.0})
        medianas = {etapa: statistics.median(t[etapa] for t in mac.values()) for etapa in ("vetor", "banco", "modelo", "total")}
        usados, no_ar = {}, {}
        for qual, c in (("ar", calibracao), ("previsto", anterior)):
            if c is None:
                continue
            # quantas vezes o ar demora mais que o Mac. No commit da calibração a conta usa o Mac de agora, para a carga dele não entrar na estimativa
            usados[qual] = ({etapa: c["alvo"][etapa] / medianas[etapa] for etapa in ("banco", "modelo")} if c["commit"] == commit else fatores if qual == "ar" and fatores else c["fatores"])
            vistos = {resumos[p["n"]]: c["vetor_ms"][i % len(c["vetor_ms"])] for i, p in enumerate(todos)}
            no_ar[qual] = com_espera({"vetor": vistos, **usados[qual]})
        segundos = lambda qual, c: [round((no_ar[qual][p["n"]]["total"] + c["fora_ms"]) / 1000, 3) for p in pedidos] if qual in no_ar else []
        return {"mac": medianas, "segundos_no_ar": segundos("ar", calibracao), "segundos_previstos": segundos("previsto", anterior), "fatores": usados.get("ar"),
                "primeira_busca_ms": primeira["primeira_busca_ms"], "vetor_mudou": calibracao is not None and not self._mesma_funcao_do_vetor(commit, calibracao["commit"]),
                "por_pedido": [{"n": m["n"], "chamadas_ao_banco": m["chamadas"], "mac_ms": mac[m["n"]], "ar_ms": no_ar.get("ar", {}).get(m["n"])} for m in medidas]}

    def _mesma_funcao_do_vetor(self, a: str, b: str) -> bool:
        return a == b or not versoes._git("diff", "--name-only", a, b, "--", "carga_mapa/sentido", "carga_mapa/terraform/compras_sentido.tf")

    def _respostas(self, codigo: Path, tarefa: dict[str, Any], pedidos: list[dict[str, Any]], nome: str) -> dict[str, dict[str, Any]]:
        linhas = versoes.rodar(codigo, {**tarefa, "modo": "acerto", "pedidos": pedidos}, versoes.PROCESSOS)
        prontas = {linha["n"]: linha for linha in linhas if not linha.get("sem_modelo")}
        faltam = len(pedidos) - len(prontas)
        if faltam:
            porque = "o programa do Claude não respondeu" if len(linhas) > len(prontas) else "o tempo desta chamada acabou"
            raise versoes.Parou(f"faltam {faltam} de {len(pedidos)} pedidos na {nome} ({porque}). "
                                "As respostas que vieram ficaram guardadas. Rode de novo o mesmo comando, e ele continua de onde parou")
        return prontas


def calibracao_guardada() -> dict[str, Any] | None:
    return json.loads(CALIBRACAO.read_text(encoding="utf-8")) if CALIBRACAO.exists() else None


def medir(a: argparse.Namespace) -> int:
    nova, do_ar = versoes.resolver(a.commit), versoes.resolver(a.ar) if a.ar else versoes.no_ar()
    calibracao = calibracao_guardada()
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = Medida(a, Path(pasta))
        feitas = []
        if nova != do_ar:
            feitas.append(m.versao("versão do ar", do_ar, calibracao))
        fatores = feitas[0]["tempo"]["fatores"] if feitas else None
        feitas.append(m.versao("versão medida", nova, calibracao, fatores))
    quando = time.strftime("%d/%m/%Y %H:%M:%S")
    medida = {"feita_em": quando, "conjunto": conjuntos.resumo(m.conjunto), "decide": conjuntos.decide(m.conjunto, nova), "base": {"banco": m.copia, **{
        k: m.base[k] for k in ("quando", "commit_do_ar", "compras_da_prefeitura")}}, "e_o_do_ar": nova == do_ar, "conhecidos": len(m.conhecidos), "calibracao": calibracao,
        "comparacao": conta.compara(feitas[0]["linhas"], feitas[-1]["linhas"]) if len(feitas) > 1 else None, "duracao_s": round(time.time() - m.inicio), "perguntas": m.perguntas(),
        "carga_do_mac": round(os.getloadavg()[0], 1), "versoes": [{k: v for k, v in feita.items() if k != "respostas"} for feita in feitas]}
    escrito = relatorio.texto(medida)
    arquivo = relatorio.gravar(medida, MEDIDAS, relatorio.nome_do_arquivo("medida", quando, nova, m.conjunto["nome"]), escrito)
    conjuntos.anotar_medida(m.conjunto["nome"], nova, arquivo)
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
        pagina, direta, registro = d["pagina"], d["direta"]["resultado"], d["registro"][-1]["medida"]
        saida[str(d["n"])] = {
            "pedido": d["pedido"], "segundos": pagina["segundos"], "total_ms": registro["ms_total"], "etapas": roda.etapas_da_medida(registro),
            "pagina": {"cartoes": [[k] for k in pagina["chaves"]], "selecionada": [pagina["selecionada"]] if pagina["selecionada"] else None, "disse": pagina["veredito"]},
            "direta": roda.em_cartoes(direta, [])}
    return saida


def concordam(a: dict[str, dict[str, Any]], b: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Em quantos pedidos as duas rodadas deram o mesmo primeiro cartão, as mesmas 3 compras e a mesma resposta do modelo."""
    mesma = lambda x, y: bool(set(x) & set(y))
    return {"primeiro_cartao": sum(mesma(a[n]["cartoes"][0], b[n]["cartoes"][0]) for n in a),
            "as_3_compras": sum(all(any(mesma(x, y) for y in b[n]["cartoes"]) for x in a[n]["cartoes"]) for n in a),
            "resposta_do_modelo": sum(a[n]["disse"] == b[n]["disse"] for n in a)}


def provar(a: argparse.Namespace) -> int:
    commit, ar, anterior = versoes.resolver(a.commit), respostas_do_ar(a.saidas), calibracao_guardada()
    with tempfile.TemporaryDirectory(prefix="bancada_") as pasta:
        m = Medida(a, Path(pasta))
        casos = m.conjunto["casos"]
        if {c["n"]: c["pedido"] for c in casos} != {n: r["pedido"] for n, r in ar.items()}:
            raise versoes.Parou("os pedidos do conjunto não são os da rodada no ar")
        mediana = lambda valores: statistics.median(list(valores))
        provisoria = {"commit": commit, "vetor_ms": [ar[c["n"]]["etapas"]["vetor"] for c in casos], "fora_ms": mediana(1000 * r["segundos"] - r["total_ms"] for r in ar.values()),
                      "alvo": {etapa: mediana(r["etapas"][etapa] for r in ar.values()) for etapa in ("banco", "modelo")}}
        feita = m.versao("bancada", commit, provisoria, anterior=anterior if anterior and anterior["commit"] != commit else None)
    quando = time.strftime("%d/%m/%Y %H:%M:%S")
    lados = {"bancada": feita["respostas"], "página no ar": {n: r["pagina"] for n, r in ar.items()}, "chamada direta no ar": {n: r["direta"] for n, r in ar.items()}}
    prova = {"feita_em": quando, "commit": commit, "assunto": feita["assunto"], "conjunto": conjuntos.resumo(m.conjunto), "saidas": str(a.saidas), "base": {"banco": m.copia, "quando": m.base["quando"]},
             "somas": {nome: conta.soma([conta.julga(c, r[c["n"]], m.na_base) for c in casos]) for nome, r in lados.items()},
             "concordam": {f"{x} e {y}": concordam(lados[x], lados[y]) for x, y in (("bancada", "página no ar"), ("bancada", "chamada direta no ar"), ("página no ar", "chamada direta no ar"))},
             "tempo": {**feita["tempo"], "medidos_no_ar": [ar[c["n"]]["segundos"] for c in casos]}, "anterior": anterior and {k: anterior[k] for k in ("commit", "quando")},
             "duracao_s": round(time.time() - m.inicio), "perguntas": m.perguntas(), "custo_por_pedido": feita["custo_por_pedido"]}
    passou = prova["concordam"]["bancada e página no ar"]["primeiro_cartao"] >= CONCORDANCIA_MINIMA * len(casos)
    if passou:
        conjuntos._gravar(CALIBRACAO, json.dumps({**provisoria, "quando": quando, "pedidos": len(casos), "conjunto": m.conjunto["nome"], "fatores": feita["tempo"]["fatores"]}, indent=1).encode())
    escrito = relatorio.texto_da_prova(prova, passou)
    arquivo = relatorio.gravar(prova, MEDIDAS, relatorio.nome_do_arquivo("prova", quando, commit, m.conjunto["nome"]), escrito)
    print("\n" + escrito)
    print(f"Arquivo da prova: {arquivo}")
    return 0 if passou else 3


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
            # o que falta depois da leitura (os vetores e a conferência, ou o tempo e o relatório) leva perto de 2 minutos
            c.add_argument("--segundos", type=float, default=420.0, help="até quando esta chamada começa leitura ou pergunta nova. O padrão deixa tudo abaixo de 10 minutos")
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
        return 3


if __name__ == "__main__":
    sys.exit(main())
