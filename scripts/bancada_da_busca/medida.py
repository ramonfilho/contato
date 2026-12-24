"""Uma medida: a cópia conferida, os pedidos de resposta sabida, os do conjunto e o tempo, versão por versão, em passos que ficam guardados.

Entrada: o nome do conjunto, o dia da cópia, quanto esta chamada pode durar e o que identifica a medida (os commits e a calibração).
O que acontece: cada passo pronto vai para um arquivo da pasta fechada. O passo que não cabe no tempo da chamada levanta FaltouTempo, e a chamada seguinte
do mesmo comando lê os prontos e continua do primeiro que falta. A pasta dos passos e os clones do banco somem quando a medida termina.
Saída: por versão, as respostas, a conta de cada pedido, a soma e o tempo.
"""
from __future__ import annotations

import gzip
import json
import shutil
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from scripts import gabarito_do_sinal_da_base_de_leitura as gabarito_publico
from scripts.bancada_da_busca import conjuntos, conta, copia, roda, versoes

RESPOSTAS = conjuntos.FECHADA / "respostas_do_modelo"
EM_ANDAMENTO = conjuntos.FECHADA / "em_andamento"
# Paráfrases públicas, do gabarito do repositório, sem outra compra que também sirva. Em 24/12/2026 os lotes 15 e 17 acertaram as cinco nas três respostas do
# modelo. O objeto da compra copiado letra por letra não serve: o modelo o toma por repetição do pedido e aponta outra, só parecida.
CONHECIDAS = ("000069/2024", "000149/2024", "000130/2024", "000081/2025", "000111/2024")
# Coisas que prefeitura nenhuma compra. O modelo não pode dizer que Contagem já comprou.
NUNCA_COMPRADAS = ("Contratação de voo tripulado à Lua para doze passageiros, com treinamento em gravidade zero",
                   "Aquisição de submarino nuclear de patrulha oceânica, com torpedos e tripulação")
PEDIDOS_DO_TEMPO = 40
MS_POR_PEDACO = 4.1               # cada pedaço de palavra a mais na resposta do modelo, medido em 219 respostas de 24/12/2026 (a outra medida do dia deu 4,06)
PRIMEIRO_PASSO_S = 20             # no começo de uma chamada o passo comprido entra mesmo sem caber, senão ele nunca seria feito


class FaltouTempo(Exception):
    """O passo não cabe no tempo desta chamada. O que já foi feito está guardado."""


def pedidos_conhecidos() -> list[dict[str, Any]]:
    """Pedidos de resposta sabida: os de compras que toda versão boa acha, e os de coisa que ninguém compra."""
    chaves = [f"{gabarito_publico.CNPJ_MUNICIPIO}-1-{numero}" for numero in CONHECIDAS]
    comprados = [{"n": f"conhecido {i}", "pedido": gabarito_publico.PARAFRASES_DA_CALIBRACAO[chave], "tipo": "termo_de_referencia", "chave": chave} for i, chave in enumerate(chaves, 1)]
    return comprados + [{"n": f"nunca {i}", "pedido": texto, "tipo": "termo_de_referencia", "chave": None} for i, texto in enumerate(NUNCA_COMPRADAS, 1)]


def erros_nos_conhecidos(conhecidos: list[dict[str, Any]], respostas: dict[str, dict[str, Any]]) -> list[str]:
    """Os pedidos de resposta sabida que a versão errou."""
    def certo(p: dict[str, Any], r: dict[str, Any]) -> bool:
        if p["chave"] is None:
            return r["disse"] != conta.IGUAL
        return r["disse"] == conta.IGUAL and p["chave"] in r["cartoes"][0] and p["chave"] in (r["selecionada"] or [])
    return [p["n"] for p in conhecidos if not certo(p, respostas[p["n"]])]


class Medida:
    def __init__(self, conjunto: str, banco: str, ficha: dict[str, Any] | None, segundos: float, pasta: Path, identidade: list[Any]):
        import psycopg
        conta.confere_o_conhecido()
        self.comeco, self.ate, self.pasta, self.copia = time.time(), time.time() + segundos, pasta, banco
        if not ficha or "conferida" not in ficha:
            raise versoes.Parou(f"não há cópia conferida da base com o nome {banco}. Rode antes: python3 scripts/bancada_da_busca copiar")
        self.base, self.conjunto = ficha["conferida"], conjuntos.abrir(conjunto)
        self.claude = shutil.which("claude")
        if not self.claude:
            raise versoes.Parou("não achei o programa do Claude (claude) no Mac")
        with psycopg.connect(versoes.url_de(banco), autocommit=True) as con:
            if copia.impressao(con) != self.base["impressao"]:
                raise versoes.Parou(f"a cópia {banco} mudou depois de conferida. Rode de novo: python3 scripts/bancada_da_busca copiar --refazer")
            self.na_base = {linha[0] for linha in con.execute(
                "SELECT c.chave_origem FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
                "JOIN bancada_compra_lida l ON l.chave_compra = c.chave_origem AND l.partes > 0").fetchall()}
        self.conhecidos = pedidos_conhecidos()
        fora = [p["n"] for p in self.conhecidos if p["chave"] and p["chave"] not in self.na_base]
        if fora:
            raise versoes.Parou(f"a compra dos pedidos de resposta sabida não está na cópia ({', '.join(fora)}): troque em scripts/bancada_da_busca/medida.py")
        self.vetores, self.clones = versoes.Vetores(), []
        # a bancada que mudou não aproveita passo feito pela de antes
        da_bancada = [a.read_text(encoding="utf-8") for a in sorted(Path(__file__).parent.glob("*.py"))]
        self.passos = EM_ANDAMENTO / roda.resumo_de([*identidade, self.base["impressao"], self.conjunto["nome"], self.conjunto["guardado_em"], da_bancada])[:16]
        self.ja, self.antes = self._ler("conta") or {"segundos": 0.0, "perguntas": 0}, _respostas_guardadas()

    # ---- os passos

    def _ler(self, passo: str) -> Any:
        arquivo = self.passos / f"{passo}.json.gz"
        return json.loads(gzip.decompress(arquivo.read_bytes())) if arquivo.exists() else None

    def _guardar(self, passo: str, valor: Any) -> None:
        conjuntos.gravar_de_uma_vez(self.passos / f"{passo}.json.gz", gzip.compress(json.dumps(valor, ensure_ascii=False).encode()))

    def passo(self, nome: str, faz: Callable[[], Any], custa_s: float) -> Any:
        """O passo que outra chamada deste comando já fez, ou feito agora, se ainda cabe nesta."""
        pronto = self._ler(nome)
        if pronto is None:
            agora = time.time()
            if agora + custa_s > self.ate and agora - self.comeco > PRIMEIRO_PASSO_S:
                raise FaltouTempo(nome)
            pronto = faz()
            self._guardar(nome, pronto)
        return pronto

    def gasto(self) -> dict[str, Any]:
        """Quanto a medida já levou e quantas perguntas novas fez, somando as chamadas."""
        return {"segundos": round(self.ja["segundos"] + time.time() - self.comeco, 1), "perguntas": self.ja["perguntas"] + _respostas_guardadas() - self.antes}

    def pausar(self) -> None:
        self._guardar("conta", self.gasto())

    def terminar(self) -> None:
        for clone in self.clones:
            versoes.apagar(clone)
        shutil.rmtree(self.passos, ignore_errors=True)

    # ---- uma versão

    def versao(self, nome: str, commit: str, calibracao: dict[str, Any] | None, banco_do_ar: dict[str, float] | None = None, anterior: dict[str, Any] | None = None) -> dict[str, Any]:
        """Os pedidos conhecidos, os do conjunto e o tempo. `banco_do_ar` é quanto cada chamada ao banco levou no Mac no commit da calibração, nesta mesma medida."""
        print(f"{time.strftime('%H:%M:%S')} {nome}: {commit[:7]} {versoes.assunto(commit)[:90]}", flush=True)
        codigo = versoes.extrair(commit, self.pasta)

        def passo(qual: str, faz: Callable[[], Any], custa_s: float) -> Any:
            return self.passo(f"{commit[:12]}_{qual}", faz, custa_s)
        banco, feito = self.copia, "a cópia, sem mudança"
        ficha = passo("ficha", lambda: versoes.ficha_da_versao(self.copia, codigo), 3)
        if versoes.precisa_de_clone(ficha):
            clone = passo("clone", lambda: versoes.montar_clone(self.copia, codigo, commit), 100)
            banco = clone["banco"]
            feito = f"um clone com {ficha['migracoes_do_codigo'] - ficha['migracoes_do_banco']} migrações novas e {clone['vetores_refeitos']} vetores de compra refeitos"
            self.clones.append(banco)
        # o gabarito fica aqui. O processo da versão recebe só o pedido
        pedidos = [{k: c[k] for k in ("n", "pedido", "tipo", "forma", "secretaria")} for c in self.conjunto["casos"]]
        conhecidos = [{k: p[k] for k in ("n", "pedido", "tipo")} for p in self.conhecidos]
        tarefa = {"banco": versoes.url_de(banco), "usuario_id": self.base["usuario_id"], "respostas": str(RESPOSTAS), "claude": self.claude, "ate": self.ate - 8}
        tarefa["vetores"], resumos = passo("vetores", lambda: self.vetores.dos_pedidos(codigo, {**tarefa, "pedidos": conhecidos + pedidos}), 25)
        errados = erros_nos_conhecidos(self.conhecidos, passo("conhecidos", lambda: self._respostas(codigo, tarefa, conhecidos, nome), 25))
        if errados:
            raise versoes.Parou(f"a {nome} ({commit[:7]}) errou pedidos de resposta sabida ({', '.join(errados)}). Nenhum número foi escrito")
        respostas = passo("acerto", lambda: self._respostas(codigo, tarefa, pedidos, nome), 15)
        print(f"{time.strftime('%H:%M:%S')} {nome}: {len(pedidos)} pedidos respondidos. Agora o tempo", flush=True)
        tempo = self._tempo(passo, codigo, tarefa, pedidos, resumos, commit, respostas, calibracao, banco_do_ar, anterior)
        linhas = [conta.julga(caso, respostas[caso["n"]], self.na_base) for caso in self.conjunto["casos"]]
        return {"nome": nome, "commit": commit, "assunto": versoes.assunto(commit), "banco": feito, "linhas": linhas, "soma": conta.soma(linhas), "respostas": respostas,
                "custo_por_pedido": statistics.mean(r["custo_usd"] for r in respostas.values()), "tempo": tempo}

    def _respostas(self, codigo: Path, tarefa: dict[str, Any], pedidos: list[dict[str, Any]], nome: str) -> dict[str, dict[str, Any]]:
        linhas = versoes.rodar(codigo, {**tarefa, "modo": "acerto", "pedidos": pedidos}, versoes.PROCESSOS)
        prontas = {linha["n"]: linha for linha in linhas if not linha.get("sem_modelo")}
        if len(linhas) > len(prontas):
            raise versoes.Parou(f"o programa do Claude não respondeu, e faltam {len(pedidos) - len(prontas)} de {len(pedidos)} pedidos na {nome}. As respostas que vieram ficaram guardadas")
        if len(prontas) < len(pedidos):
            raise FaltouTempo("acerto")
        return prontas

    def _tempo(self, passo: Callable[[str, Callable[[], Any], float], Any], codigo: Path, tarefa: dict[str, Any], todos: list[dict[str, Any]], resumos: dict[str, str], commit: str,
               respostas: dict[str, dict[str, Any]], calibracao: dict[str, Any] | None, banco_do_ar: dict[str, float] | None, anterior: dict[str, Any] | None) -> dict[str, Any]:
        """O tempo de até PEDIDOS_DO_TEMPO pedidos, espalhados pelo conjunto: no Mac e, com uma calibração, estimado para o ar.
        A estimativa repete buscas que o ar já fez, com o vetor, cada chamada ao banco, o modelo e o que fica fora da busca juntos como aconteceram, e o código da
        versão diz o que corre junto. O Mac só diz quanto cada chamada ao banco mudou de uma versão para a outra. O tempo do modelo no Mac não serve, porque pela
        assinatura ele tem uma cauda que o ar não tem: em 24/12/2026, 9 de cada 10 buscas até 2,9 s no Mac e até 1,4 s no ar."""
        pedidos = todos[::-(-len(todos) // PEDIDOS_DO_TEMPO)]
        primeira, *medidas = passo("tempo_banco", lambda: versoes.rodar(codigo, {**tarefa, "modo": "banco", "pedidos": pedidos}), 35)
        no_mac = {m["n"]: m["chamadas"] for m in medidas}
        por_chamada: dict[str, list[float]] = {}
        for op, ms in (x for chamadas in no_mac.values() for x in chamadas):
            por_chamada.setdefault(op, []).append(ms)
        banco_do_mac = {op: statistics.median(v) for op, v in por_chamada.items()}

        def com_espera(qual: str, chamadas: dict[str, list], espera: dict[str, Any]) -> dict[str, dict[str, float]]:
            return passo(f"tempo_{qual}", lambda: {t["n"]: t for t in versoes.rodar(
                codigo, {**tarefa, "modo": "espera", "pedidos": pedidos, "chamadas": chamadas, "espera": espera}, versoes.ESPERAS_JUNTAS)}, 30)
        mac = com_espera("mac", no_mac, {"vetor": {r: v["ms"] for r, v in tarefa["vetores"].items()}})
        votos = [voto for r in respostas.values() for voto in r["votos"]]
        pergunta, saida = roda.resumo_de(sorted({voto["pergunta"] for voto in votos})), statistics.median(voto["saida"] for voto in votos)
        no_ar, segundos, novas = {}, {}, {}
        for qual, c in (("ar", calibracao), ("previsto", anterior)):
            if c is None:
                continue
            # no commit da calibração a conta usa o Mac de agora, para a carga dele não entrar na estimativa
            da_calibracao = banco_do_mac if c["commit"] == commit else banco_do_ar if qual == "ar" and banco_do_ar else c["banco_do_mac"]
            tipico = {op: statistics.median(b["banco"][op] for b in c["buscas"] if op in b["banco"]) for op in {op for b in c["buscas"] for op in b["banco"]}}
            novas[qual] = len(set(banco_do_mac) - set(tipico))
            a_mais = MS_POR_PEDACO * (saida - c["saida"]) if c.get("pergunta") not in (None, pergunta) else 0.0      # a versão que muda a pergunta muda o tamanho da resposta
            buscas = {p["n"]: c["buscas"][i % len(c["buscas"])] for i, p in enumerate(todos)}
            no_ar[qual] = com_espera(qual, {n: estima_chamadas(chamadas, buscas[n]["banco"], tipico, banco_do_mac, da_calibracao) for n, chamadas in no_mac.items()}, {
                "vetor": {resumos[n]: b["vetor"] for n, b in buscas.items()}, "modelo_ms": {n: b["modelo"] + a_mais for n, b in buscas.items()}})
            segundos[qual] = [round((no_ar[qual][p["n"]]["total"] + buscas[p["n"]]["fora"]) / 1000, 3) for p in pedidos]
        return {"mac": {etapa: statistics.median(t[etapa] for t in mac.values()) for etapa in ("vetor", "banco", "modelo", "total")}, "banco_do_mac": banco_do_mac,
                "segundos_no_ar": segundos.get("ar", []), "segundos_previstos": segundos.get("previsto", []), "pergunta": pergunta, "saida": saida,
                "pergunta_mudou": calibracao is not None and calibracao.get("pergunta") not in (None, pergunta), "primeira_busca_ms": primeira["primeira_busca_ms"],
                "chamadas_novas": novas.get("ar", 0), "chamadas_novas_na_previsao": novas.get("previsto", 0),
                "vetor_mudou": calibracao is not None and not versoes.mesma_funcao_do_vetor(commit, calibracao["commit"]),
                "por_pedido": [{"n": n, "chamadas_ao_banco": chamadas, "mac_ms": mac[n], "ar_ms": no_ar.get("ar", {}).get(n)} for n, chamadas in no_mac.items()]}


def estima_chamadas(no_mac: list[list[Any]], da_busca: dict[str, float], tipico: dict[str, float], mediana: dict[str, float], da_calibracao: dict[str, float]) -> list[list[Any]]:
    """Cada chamada ao banco com o tempo que ela levaria no ar. A que o ar já fez leva o tempo que teve naquela busca, e o tempo típico dela cresce ou encolhe no
    tanto que a chamada mudou no Mac. O atraso daquela busca fica como foi, porque a fila e a função fria não crescem com o trabalho da chamada. Multiplicar tudo
    levava uma busca de 3,3 s a 6,6 s na volta do lote 17 para o 15. A chamada que o ar nunca fez leva o tempo do Mac vezes o quanto o banco inteiro demora a mais
    no ar, e é um palpite: em 24/12/2026 ele deu 365 ms onde o ar levou 533."""
    vezes = sum(tipico.values()) / sum(da_calibracao[op] for op in tipico)

    def no_ar(op: str, ms: float) -> float:
        if op not in da_busca:
            return ms * vezes
        mudou = mediana[op] / da_calibracao[op]
        return max(da_busca[op] + tipico[op] * (mudou - 1), da_busca[op] * min(1.0, mudou))
    return [[op, no_ar(op, ms)] for op, ms in no_mac]


def _respostas_guardadas() -> int:
    return sum(1 for _ in RESPOSTAS.rglob("*.json.gz")) if RESPOSTAS.is_dir() else 0
