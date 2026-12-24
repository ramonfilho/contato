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
from types import SimpleNamespace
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
PEDIDOS_DO_TEMPO = 40             # quantos pedidos do conjunto dizem quanto cada chamada ao banco demora no Mac
MS_POR_PEDACO = 4.1               # cada pedaço de palavra a mais na resposta do modelo, medido em 219 respostas de 24/12/2026 (a outra medida do dia deu 4,06)
RUIDO_DO_MAC = 0.15               # em 24/12/2026 a mesma versão, medida 8 vezes seguidas, variou até 10% por chamada com a carga em 4, e até 14% com ela em 8
MUDOU_MUITO = 2.0                 # a chamada que ficou mais de 2 vezes maior ou menor no Mac faz outra coisa, e o tempo dela no ar é um palpite
PRIMEIRO_PASSO_S = 20             # no começo de uma chamada o passo comprido entra mesmo sem caber, senão ele nunca seria feito


class FaltouTempo(Exception):
    """O passo não cabe no tempo desta chamada. O que já foi feito está guardado."""


def pedidos_conhecidos() -> list[dict[str, Any]]:
    """Pedidos de resposta sabida: os de compras que toda versão boa acha, e os de coisa que ninguém compra."""
    chaves = [f"{gabarito_publico.CNPJ_MUNICIPIO}-1-{numero}" for numero in CONHECIDAS]
    comprados = [{"n": f"conhecido {i}", "pedido": gabarito_publico.PARAFRASES_DA_CALIBRACAO[chave], "tipo": "termo_de_referencia", "chave": chave} for i, chave in enumerate(chaves, 1)]
    return comprados + [{"n": f"nunca {i}", "pedido": texto, "tipo": "termo_de_referencia", "chave": None} for i, texto in enumerate(NUNCA_COMPRADAS, 1)]


def erros_nos_conhecidos(conhecidos: list[dict[str, Any]], respostas: dict[str, dict[str, Any]], compra_de: dict[str, str]) -> list[str]:
    """Os pedidos de resposta sabida que a versão errou. Vale a compra que o cartão mostra, pela junção da base do dia, como na conta."""
    def certo(p: dict[str, Any], r: dict[str, Any]) -> bool:
        if p["chave"] is None:
            return r["disse"] != conta.IGUAL
        return r["disse"] == conta.IGUAL and conta.mesma([p["chave"]], r["cartoes"][0], compra_de) and conta.mesma([p["chave"]], r["selecionada"] or [], compra_de)
    return [p["n"] for p in conhecidos if not certo(p, respostas[p["n"]])]


def espalhados(pedidos: list[Any], quantos: int) -> list[Any]:
    """Até `quantos` pedidos, tirados do conjunto inteiro na mesma distância uns dos outros."""
    return pedidos if len(pedidos) <= quantos else [pedidos[i * len(pedidos) // quantos] for i in range(quantos)]


def quanto_mudou(mediana: dict[str, float], da_calibracao: dict[str, float]) -> dict[str, float]:
    """{chamada ao banco: quantas vezes o tempo dela mudou no Mac desde o commit da calibração}. Mudança do tamanho do ruído do Mac conta como nenhuma, senão a
    versão que não mexeu no banco ganharia ou perderia pedidos por sorte."""
    mudou = {op: mediana[op] / da_calibracao[op] for op in mediana.keys() & da_calibracao.keys()}
    return {op: 1.0 if max(x, 1 / x) <= 1 + RUIDO_DO_MAC else x for op, x in mudou.items()}


def estima_chamadas(no_mac: list[list[Any]], da_busca: dict[str, float], tipico: dict[str, float], mudou: dict[str, float], da_calibracao: dict[str, float]) -> list[list[Any]]:
    """Cada chamada ao banco com o tempo que ela levaria no ar. A que o ar já fez leva o tempo que teve naquela busca, e o tempo típico dela cresce ou encolhe no
    tanto que a chamada mudou no Mac. O atraso daquela busca fica como foi, porque a fila e a função fria não crescem com o trabalho da chamada. Multiplicar tudo
    levava uma busca de 3,3 s a 6,6 s na volta do lote 17 para o 15. A chamada que o ar nunca fez leva o tempo do Mac vezes o quanto o banco inteiro demora a mais
    no ar, e é um palpite: em 24/12/2026 ele deu 365 ms onde o ar levou 533."""
    vezes = sum(tipico.values()) / sum(da_calibracao[op] for op in tipico)

    def no_ar(op: str, ms: float) -> float:
        if op not in da_busca:
            return ms * vezes
        return max(da_busca[op] + tipico[op] * (mudou[op] - 1), da_busca[op] * min(1.0, mudou[op]))
    return [[op, no_ar(op, ms)] for op, ms in no_mac]


def buscas_estimadas(pedidos: list[dict[str, Any]], no_mac: dict[str, list[list[Any]]], calibracao: dict[str, Any], mudou: dict[str, float], da_calibracao: dict[str, float],
                     a_mais_no_modelo: float) -> list[dict[str, Any]]:
    """As buscas que a versão faria no ar: uma para cada busca que o ar fez na rodada da calibração, todas elas e uma vez só cada uma, com os pedidos do conjunto
    em rodízio. Por isso o resultado não muda com o tamanho do conjunto. Em 24/12/2026 ele mudava: o conjunto de 122 pedidos só usava 10 das 40 buscas do ar, sem
    a mais lenta delas, e uma versão 0,88 s mais lenta em toda busca passaria."""
    buscas = calibracao["buscas"]
    tipico = {op: statistics.median(b["banco"][op] for b in buscas if op in b["banco"]) for op in {op for b in buscas for op in b["banco"]}}
    saida = []
    for i, busca in enumerate(buscas):
        pedido = pedidos[i % len(pedidos)]
        saida.append({"pedido": {**pedido, "n": str(i)}, "do_conjunto": pedido["n"], "fora": busca["fora"], "chamadas": estima_chamadas(no_mac[pedido["n"]], busca["banco"], tipico, mudou, da_calibracao),
                      "espera": {"vetor": busca["vetor"], "modelo": busca["modelo"] + a_mais_no_modelo}})
    return saida


class Medida:
    def __init__(self, conjunto: str, banco: str, ficha: dict[str, Any] | None, segundos: float, pasta: Path, identidade: list[Any]):
        import psycopg
        conta.confere_o_conhecido()
        self.comeco, self.ate, self.pasta, self.copia = time.time(), time.time() + segundos, pasta, banco
        if (ficha or {}).get("conferida", {}).get("formato") != copia.FORMATO:
            raise versoes.Parou(f"não há cópia conferida da base com o nome {banco}. Rode antes: python3 scripts/bancada_da_busca copiar")
        self.base, self.conjunto = ficha["conferida"], conjuntos.abrir(conjunto)
        self.claude = shutil.which("claude")
        if not self.claude:
            raise versoes.Parou("não achei o programa do Claude (claude) no Mac")
        with psycopg.connect(versoes.url_de(banco), autocommit=True) as con:
            if copia.impressao(con) != self.base["impressao"]:
                raise versoes.Parou(f"a cópia {banco} mudou depois de conferida. Rode de novo: python3 scripts/bancada_da_busca copiar --refazer")
            self.na_base, self.compra_de = copia.com_documento(con), copia.juncao(con)
        self.conhecidos = pedidos_conhecidos()
        fora = [p["n"] for p in self.conhecidos if p["chave"] and p["chave"] not in self.na_base]
        if fora:
            raise versoes.Parou(f"a compra dos pedidos de resposta sabida não está na cópia ({', '.join(fora)}): troque em scripts/bancada_da_busca/medida.py")
        self.vetores, self.clones = versoes.Vetores(), []
        self.bancos: dict[str, dict[str, float]] = {}        # por commit, quanto cada chamada ao banco levou no Mac nesta medida
        # o gabarito fica aqui. O processo da versão recebe só o pedido
        self.pedidos = [{k: c[k] for k in ("n", "pedido", "tipo", "forma", "secretaria")} for c in self.conjunto["casos"]]
        self.do_tempo = espalhados(self.pedidos, PEDIDOS_DO_TEMPO)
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

    def _abrir(self, commit: str) -> SimpleNamespace:
        """O que os processos da versão precisam: a pasta do código, a tarefa, com o banco e os vetores dos pedidos, e {pedido: resumo do vetor dele}."""
        codigo, banco, feito = versoes.extrair(commit, self.pasta), self.copia, "a cópia, sem mudança"
        ficha = self.passo(f"{commit[:12]}_ficha", lambda: versoes.ficha_da_versao(self.copia, codigo), 3)
        if versoes.precisa_de_clone(ficha):
            clone = self.passo(f"{commit[:12]}_clone", lambda: versoes.montar_clone(self.copia, codigo, commit, self.base["sem_vetor_no_ar"]), 100)
            banco = clone["banco"]
            feito = f"um clone com {versoes.migracoes_novas(ficha)} migrações novas e {clone['vetores_refeitos']} vetores de compra refeitos"
            if banco not in self.clones:
                self.clones.append(banco)
        conhecidos = [{k: p[k] for k in ("n", "pedido", "tipo")} for p in self.conhecidos]
        tarefa = {"banco": versoes.url_de(banco), "usuario_id": self.base["usuario_id"], "respostas": str(RESPOSTAS), "claude": self.claude, "ate": self.ate - 8}
        tarefa["vetores"], resumos = self.passo(f"{commit[:12]}_vetores", lambda: self.vetores.dos_pedidos(codigo, {**tarefa, "pedidos": conhecidos + self.pedidos}), 25)
        return SimpleNamespace(commit=commit, codigo=codigo, tarefa=tarefa, resumos=resumos, banco=feito)

    def versao(self, nome: str, commit: str, calibracao: dict[str, Any] | None, anterior: dict[str, Any] | None = None) -> dict[str, Any]:
        """Os pedidos conhecidos, os do conjunto e o tempo. Com `anterior`, o tempo é também previsto por outra calibração, para a prova comparar."""
        print(f"{time.strftime('%H:%M:%S')} {nome}: {commit[:7]} {versoes.assunto(commit)[:90]}", flush=True)
        aberta = self._abrir(commit)
        conhecidos = [{k: p[k] for k in ("n", "pedido", "tipo")} for p in self.conhecidos]
        errados = erros_nos_conhecidos(self.conhecidos, self.passo(f"{commit[:12]}_conhecidos", lambda: self._respostas(aberta, conhecidos, nome), 25), self.compra_de)
        if errados:
            raise versoes.Parou(f"a {nome} ({commit[:7]}) errou pedidos de resposta sabida ({', '.join(errados)}). Nenhum número foi escrito")
        respostas = self.passo(f"{commit[:12]}_acerto", lambda: self._respostas(aberta, self.pedidos, nome), 15)
        print(f"{time.strftime('%H:%M:%S')} {nome}: {len(self.pedidos)} pedidos respondidos. Agora o tempo", flush=True)
        tempo = self._tempo(aberta, respostas, calibracao, anterior)
        linhas = [conta.julga(caso, respostas[caso["n"]], self.na_base, self.compra_de) for caso in self.conjunto["casos"]]
        return {"nome": nome, "commit": commit, "assunto": versoes.assunto(commit), "banco": aberta.banco, "linhas": linhas, "soma": conta.soma(linhas), "respostas": respostas,
                "custo_por_pedido": statistics.mean(r["custo_usd"] for r in respostas.values()), "tempo": tempo}

    def _respostas(self, aberta: SimpleNamespace, pedidos: list[dict[str, Any]], nome: str) -> dict[str, dict[str, Any]]:
        linhas = versoes.rodar(aberta.codigo, {**aberta.tarefa, "modo": "acerto", "pedidos": pedidos}, versoes.PROCESSOS)
        prontas = {linha["n"]: linha for linha in linhas if not linha.get("sem_modelo")}
        if len(linhas) > len(prontas):
            raise versoes.Parou(f"o programa do Claude não respondeu, e faltam {len(pedidos) - len(prontas)} de {len(pedidos)} pedidos na {nome}. As respostas que vieram ficaram guardadas")
        if len(prontas) < len(pedidos):
            raise FaltouTempo("acerto")
        return prontas

    # ---- o tempo

    def _banco_no_mac(self, aberta: SimpleNamespace, sem_modelo: bool = False) -> tuple[dict[str, list[list[Any]]], float]:
        """({pedido: cada chamada ao banco com os ms dela}, os ms da primeira busca). A mediana por chamada fica em self.bancos."""
        nome = f"{aberta.commit[:12]}_tempo_banco{'_sem_modelo' if sem_modelo else ''}"
        primeira, *medidas = self.passo(nome, lambda: versoes.rodar(aberta.codigo, {**aberta.tarefa, "modo": "banco", "sem_modelo": sem_modelo, "pedidos": self.do_tempo}), 35)
        por_chamada: dict[str, list[float]] = {}
        for op, ms in (x for m in medidas for x in m["chamadas"]):
            por_chamada.setdefault(op, []).append(ms)
        self.bancos[aberta.commit] = {op: statistics.median(v) for op, v in por_chamada.items()}
        return {m["n"]: m["chamadas"] for m in medidas}, primeira["primeira_busca_ms"]

    def _referencia(self, commit: str) -> dict[str, float]:
        """Quanto cada chamada ao banco leva no Mac com o commit da calibração, medido nesta mesma medida. O tempo guardado no dia da calibração não serve: com o
        Mac mais carregado do que naquela hora, a versão que não mudou nada pareceria mais lenta."""
        if commit not in self.bancos:
            self._banco_no_mac(self._abrir(commit), sem_modelo=True)
        return self.bancos[commit]

    def _tempo(self, aberta: SimpleNamespace, respostas: dict[str, dict[str, Any]], calibracao: dict[str, Any] | None, anterior: dict[str, Any] | None) -> dict[str, Any]:
        """O tempo no Mac e, com uma calibração, o estimado para o ar.
        A estimativa repete as buscas que o ar já fez, com o vetor, cada chamada ao banco, o modelo e o que fica fora da busca juntos como aconteceram, e o código
        da versão diz o que corre junto. O Mac só diz quanto cada chamada ao banco mudou de uma versão para a outra. O tempo do modelo no Mac não serve, porque pela
        assinatura ele tem uma cauda que o ar não tem: em 24/12/2026, 9 de cada 10 buscas até 2,9 s no Mac e até 1,4 s no ar."""
        commit, (no_mac, primeira_ms) = aberta.commit, self._banco_no_mac(aberta)

        def com_espera(qual: str, buscas: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
            return self.passo(f"{commit[:12]}_tempo_{qual}", lambda: {t["n"]: t for t in versoes.rodar(aberta.codigo, {
                **aberta.tarefa, "modo": "espera", "pedidos": [b["pedido"] for b in buscas], "chamadas": {b["pedido"]["n"]: b["chamadas"] for b in buscas},
                "espera": {b["pedido"]["n"]: b["espera"] for b in buscas}}, versoes.ESPERAS_JUNTAS)}, 30)
        do_vetor = lambda p: aberta.tarefa["vetores"][aberta.resumos[p["n"]]]["ms"]
        mac = com_espera("mac", [{"pedido": p, "chamadas": no_mac[p["n"]], "espera": {"vetor": do_vetor(p), "modelo": None}} for p in self.do_tempo])
        votos = [voto for r in respostas.values() for voto in r["votos"]]
        pergunta, saida = roda.resumo_de(sorted({voto["pergunta"] for voto in votos})), statistics.median(voto["saida"] for voto in votos)
        no_ar: dict[str, dict[str, Any]] = {}
        for qual, c in (("ar", calibracao), ("previsto", anterior)):
            if c is None:
                continue
            a_mais = MS_POR_PEDACO * (saida - c["saida"]) if c.get("pergunta") not in (None, pergunta) else 0.0      # a versão que muda a pergunta muda o tamanho da resposta
            da_calibracao = self._referencia(c["commit"])
            mudou = quanto_mudou(self.bancos[commit], da_calibracao)
            buscas = buscas_estimadas(self.do_tempo, no_mac, c, mudou, da_calibracao, a_mais)
            feitas = com_espera(qual, buscas)
            no_ar[qual] = {"segundos": [round((feitas[b["pedido"]["n"]]["total"] + b["fora"]) / 1000, 3) for b in buscas],
                           "palpites": sum(op not in mudou or max(mudou[op], 1 / mudou[op]) > MUDOU_MUITO for op in self.bancos[commit]), "mudou": mudou,
                           "vetor_mudou": not versoes.mesma_funcao_do_vetor(commit, c["commit"]), "pergunta_mudou": c.get("pergunta") not in (None, pergunta),
                           "por_busca": [{"pedido": b["do_conjunto"], "chamadas_ao_banco": b["chamadas"], "ms": feitas[b["pedido"]["n"]]} for b in buscas]}
        return {"mac": {etapa: statistics.median(t[etapa] for t in mac.values()) for etapa in ("vetor", "banco", "modelo", "total")}, "banco_do_mac": self.bancos[commit],
                "primeira_busca_ms": primeira_ms, "pergunta": pergunta, "saida": saida, "ar": no_ar.get("ar"), "previsto": no_ar.get("previsto"),
                "por_pedido": [{"n": p["n"], "chamadas_ao_banco": no_mac[p["n"]], "ms": mac[p["n"]]} for p in self.do_tempo]}


def _respostas_guardadas() -> int:
    return sum(1 for _ in RESPOSTAS.rglob("*.json.gz")) if RESPOSTAS.is_dir() else 0
