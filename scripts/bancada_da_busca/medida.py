"""Uma medida: a cópia conferida, os pedidos de resposta sabida, os do conjunto e o tempo, versão por versão, em passos que ficam guardados.

O acerto sai dos pedidos do conjunto. O tempo não: ele refaz as buscas da rodada do ar da calibração, com os mesmos pedidos dela (Medida._estimativa). Em
24/12/2026 os dois usavam os pedidos do conjunto, e o mesmo commit passava na régua do tempo com 122 pedidos e não passava com 40.
Entrada: o nome do conjunto, o dia da cópia, quanto esta chamada pode durar e o que identifica a medida (os commits e a calibração).
O que acontece: cada passo pronto vai para um arquivo da pasta fechada. O passo que não cabe no tempo da chamada levanta FaltouTempo, e a chamada seguinte
do mesmo comando lê os prontos e continua do primeiro que falta. A pasta dos passos e os clones do banco somem quando a medida termina.
Saída: por versão, as respostas, a conta de cada pedido, a soma e o tempo.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from scripts import gabarito_do_sinal_da_base_de_leitura as gabarito_publico
from scripts.bancada_da_busca import conjuntos, conta, copia, roda, versoes
from scripts.bancada_da_busca.compras import Compras

RESPOSTAS = conjuntos.FECHADA / "respostas_do_modelo"
EM_ANDAMENTO = conjuntos.FECHADA / "em_andamento"
TEMPOS = conjuntos.FECHADA / "tempos"
# Paráfrases públicas, do gabarito do repositório, sem outra compra que também sirva. Em 24/12/2026 os lotes 15 e 17 acertaram as cinco nas três respostas do
# modelo. O objeto da compra copiado letra por letra não serve: o modelo o toma por repetição do pedido e aponta outra, só parecida.
CONHECIDAS = ("000069/2024", "000149/2024", "000130/2024", "000081/2025", "000111/2024")
# Coisas que prefeitura nenhuma compra. O modelo não pode dizer que Contagem já comprou.
NUNCA_COMPRADAS = ("Contratação de voo tripulado à Lua para doze passageiros, com treinamento em gravidade zero",
                   "Aquisição de submarino nuclear de patrulha oceânica, com torpedos e tripulação")
PEDIDOS_SEM_CALIBRACAO = 40       # enquanto o ar não calibrou o tempo, só o banco do Mac é medido, com até 40 pedidos do conjunto
MS_POR_PEDACO = 4.1               # cada pedaço de palavra a mais na resposta do modelo, medido em 219 respostas de 24/12/2026 (a outra medida do dia deu 4,06)
RUIDO_DO_MAC = 0.20               # em 24/12/2026 a mesma versão, medida várias vezes seguidas, variou até 10% por chamada com a carga do Mac em 4, e até 20% com ela em 8
MUDOU_MUITO = 2.0                 # a chamada que ficou mais de 2 vezes maior ou menor no Mac faz outra coisa, e o tempo dela no ar é um palpite
PRIMEIRO_PASSO_S = 20             # no começo de uma chamada o passo comprido entra mesmo sem caber, senão ele nunca seria feito


class FaltouTempo(Exception):
    """O passo não cabe no tempo desta chamada. O que já foi feito está guardado."""


def pedidos_conhecidos() -> list[dict[str, Any]]:
    """Pedidos de resposta sabida: os de compras que toda versão boa acha, e os de coisa que ninguém compra."""
    chaves = [f"{gabarito_publico.CNPJ_MUNICIPIO}-1-{numero}" for numero in CONHECIDAS]
    comprados = [{"n": f"conhecido {i}", "pedido": gabarito_publico.PARAFRASES_DA_CALIBRACAO[chave], "tipo": "termo_de_referencia", "chave": chave} for i, chave in enumerate(chaves, 1)]
    return comprados + [{"n": f"nunca {i}", "pedido": texto, "tipo": "termo_de_referencia", "chave": None} for i, texto in enumerate(NUNCA_COMPRADAS, 1)]


def erros_nos_conhecidos(conhecidos: list[dict[str, Any]], respostas: dict[str, dict[str, Any]], compra_de: Compras | dict[str, str] | None) -> list[str]:
    """Os pedidos de resposta sabida que a versão errou. Vale a compra que o cartão mostra, como na conta."""
    compras = Compras.desta(compra_de)

    def certo(p: dict[str, Any]) -> bool:
        r = compras.resposta(respostas[p["n"]])
        if p["chave"] is None:
            return r.disse != conta.IGUAL
        return r.disse == conta.IGUAL and r.selecionada is not None and r.selecionada == compras.da(p["chave"]) and r.cartoes[:1] == (r.selecionada,)
    return [p["n"] for p in conhecidos if not certo(p)]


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


def buscas_estimadas(no_mac: dict[str, list[list[Any]]], buscas: dict[str, dict[str, Any]], mudou: dict[str, float], da_calibracao: dict[str, float], a_mais_no_modelo: float) -> dict[str, dict[str, Any]]:
    """{pedido da rodada do ar: a busca que a versão faria para ele no ar}, com as chamadas ao banco, a espera do vetor e a do modelo."""
    tipico = {op: statistics.median(b["banco"][op] for b in buscas.values() if op in b["banco"]) for op in {op for b in buscas.values() for op in b["banco"]}}
    return {n: {"chamadas": estima_chamadas(no_mac[n], b["banco"], tipico, mudou, da_calibracao), "espera": {"vetor": b["vetor"], "modelo": b["modelo"] + a_mais_no_modelo}}
            for n, b in buscas.items()}


class Medida:
    def __init__(self, conjunto: str, banco: str, ficha: dict[str, Any] | None, segundos: float, pasta: Path, identidade: list[Any], refazer_tempo: bool = False):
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
            self.compras = Compras(copia.juncao(con), copia.com_documento(con))
        self.conhecidos = pedidos_conhecidos()
        fora = [p["n"] for p in self.conhecidos if p["chave"] and self.compras.da(p["chave"]) not in self.compras.com_documento]
        if fora:
            raise versoes.Parou(f"a compra dos pedidos de resposta sabida não está na cópia ({', '.join(fora)}): troque em scripts/bancada_da_busca/medida.py")
        self.vetores, self.clones, self.refazer_tempo = versoes.Vetores(), [], refazer_tempo
        # o gabarito fica aqui. O processo da versão recebe só o pedido
        self.pedidos = [_so_o_pedido(c) for c in self.conjunto["casos"]]
        self.sabidos = [{k: p[k] for k in ("n", "pedido", "tipo")} for p in self.conhecidos]
        # a bancada que mudou não aproveita passo nem tempo feito pela de antes
        self.da_bancada = roda.resumo_de([a.read_text(encoding="utf-8") for a in sorted(Path(__file__).parent.glob("*.py"))])
        self.passos = EM_ANDAMENTO / roda.resumo_de([*identidade, self.base["impressao"], self.conjunto["nome"], self.conjunto["guardado_em"], self.da_bancada])[:16]
        self.ja, self.antes = self._ler("conta") or {"segundos": 0.0, "perguntas": 0}, _respostas_guardadas()

    # ---- os passos

    def _ler(self, passo: str) -> Any:
        arquivo = self.passos / f"{passo}.json.gz"
        return json.loads(gzip.decompress(arquivo.read_bytes())) if arquivo.exists() else None

    def _guardar(self, passo: str, valor: Any) -> None:
        conjuntos.gravar_de_uma_vez(self.passos / f"{passo}.json.gz", gzip.compress(json.dumps(valor, ensure_ascii=False).encode()))

    def cabe(self, passo: str, custa_s: float) -> None:
        """Levanta FaltouTempo quando o passo não cabe mais nesta chamada."""
        agora = time.time()
        if agora + custa_s > self.ate and agora - self.comeco > PRIMEIRO_PASSO_S:
            raise FaltouTempo(passo)

    def passo(self, nome: str, faz: Callable[[], Any], custa_s: float) -> Any:
        """O passo que outra chamada deste comando já fez, ou feito agora, se ainda cabe nesta."""
        pronto = self._ler(nome)
        if pronto is None:
            self.cabe(nome, custa_s)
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
        """O que os processos da versão precisam: a pasta do código e a tarefa, com o banco dela."""
        codigo, banco, feito = versoes.extrair(commit, self.pasta), self.copia, "a cópia, sem mudança"
        ficha = self.passo(f"{commit[:12]}_ficha", lambda: versoes.ficha_da_versao(self.copia, codigo), 3)
        if versoes.precisa_de_clone(ficha):
            clone = self.passo(f"{commit[:12]}_clone", lambda: versoes.montar_clone(self.copia, codigo, commit, self.base["sem_vetor_no_ar"]), 100)
            banco = clone["banco"]
            feito = f"um clone com {versoes.migracoes_novas(ficha)} migrações novas e {clone['vetores_refeitos']} vetores de compra refeitos"
            if banco not in self.clones:
                self.clones.append(banco)
        return SimpleNamespace(commit=commit, codigo=codigo, banco=feito, tarefa={
            "banco": versoes.url_de(banco), "usuario_id": self.base["usuario_id"], "respostas": str(RESPOSTAS), "claude": self.claude, "ate": self.ate - 8, "sabido": self.sabidos[0]})

    def _tarefa(self, aberta: SimpleNamespace, pedidos: list[dict[str, Any]], de_que: str) -> tuple[dict[str, Any], dict[str, float]]:
        """(a tarefa da versão com estes pedidos e os vetores deles, {pedido: quanto o vetor levou no Mac}). Os pedidos de resposta sabida vão sempre juntos."""
        vetores, resumos = self.passo(f"{aberta.commit[:12]}_vetores_{de_que}", lambda: self.vetores.dos_pedidos(aberta.codigo, {**aberta.tarefa, "pedidos": self.sabidos + pedidos}), 25)
        return {**aberta.tarefa, "vetores": vetores, "pedidos": pedidos}, {p["n"]: vetores[resumos[p["n"]]]["ms"] for p in pedidos}

    def versao(self, nome: str, commit: str, calibracao: dict[str, Any] | None, anterior: dict[str, Any] | None = None) -> dict[str, Any]:
        """Os pedidos conhecidos, os do conjunto e o tempo. Com `anterior`, o tempo é também previsto por outra calibração, para a prova comparar."""
        print(f"{time.strftime('%H:%M:%S')} {nome}: {commit[:7]} {versoes.assunto(commit)[:90]}", flush=True)
        aberta = self._abrir(commit)
        tarefa, _ = self._tarefa(aberta, self.pedidos, "do_conjunto")
        conhecidas = self.passo(f"{commit[:12]}_conhecidos", lambda: self._respostas(aberta, {**tarefa, "pedidos": self.sabidos}, nome), 25)
        errados = erros_nos_conhecidos(self.conhecidos, conhecidas, self.compras)
        if errados:
            raise versoes.Parou(f"a {nome} ({commit[:7]}) errou pedidos de resposta sabida ({', '.join(errados)}). Nenhum número foi escrito")
        respostas = self.passo(f"{commit[:12]}_acerto", lambda: self._respostas(aberta, tarefa, nome), 15)
        print(f"{time.strftime('%H:%M:%S')} {nome}: {len(self.pedidos)} pedidos respondidos. Agora o tempo", flush=True)
        tempo = self._tempo(aberta, conhecidas, calibracao, anterior)
        linhas = [conta.julga(caso, respostas[caso["n"]], compra_de=self.compras) for caso in self.conjunto["casos"]]
        return {"nome": nome, "commit": commit, "assunto": versoes.assunto(commit), "banco": aberta.banco, "linhas": linhas, "soma": conta.soma(linhas), "respostas": respostas,
                "custo_por_pedido": statistics.mean(r["custo_usd"] for r in respostas.values()), "tempo": tempo}

    def _respostas(self, aberta: SimpleNamespace, tarefa: dict[str, Any], nome: str) -> dict[str, dict[str, Any]]:
        linhas, pedidos = versoes.rodar(aberta.codigo, {**tarefa, "modo": "acerto"}, versoes.PROCESSOS), tarefa["pedidos"]
        prontas = {linha["n"]: linha for linha in linhas if not linha.get("sem_modelo")}
        if len(linhas) > len(prontas):
            raise versoes.Parou(f"o programa do Claude não respondeu, e faltam {len(pedidos) - len(prontas)} de {len(pedidos)} pedidos na {nome}. As respostas que vieram ficaram guardadas")
        if len(prontas) < len(pedidos):
            raise FaltouTempo("acerto")
        return prontas

    # ---- o tempo

    def _banco_no_mac(self, aberta: SimpleNamespace, tarefa: dict[str, Any], de_que: str, sem_modelo: bool = False) -> SimpleNamespace:
        """Quanto cada chamada ao banco leva no Mac: por pedido, a mediana de cada uma e a soma da primeira busca, com a memória da função vazia."""
        nome = f"{aberta.commit[:12]}_banco_{de_que}{'_sem_modelo' if sem_modelo else ''}"
        primeira, *medidas = self.passo(nome, lambda: versoes.rodar(aberta.codigo, {**tarefa, "modo": "banco", "sem_modelo": sem_modelo}), 35)
        por_chamada: dict[str, list[float]] = {}
        for op, ms in (x for m in medidas for x in m["chamadas"]):
            por_chamada.setdefault(op, []).append(ms)
        return SimpleNamespace(por_pedido={m["n"]: m["chamadas"] for m in medidas}, mediana={op: statistics.median(v) for op, v in por_chamada.items()}, primeira_ms=primeira["primeira_busca_ms"],
                               soma_ms=statistics.median(sum(ms for _, ms in m["chamadas"]) for m in medidas))

    def _tempo(self, aberta: SimpleNamespace, conhecidas: dict[str, dict[str, Any]], calibracao: dict[str, Any] | None, anterior: dict[str, Any] | None) -> dict[str, Any]:
        """O tempo no Mac e, com uma calibração, o estimado para o ar. O formato da pergunta e o tamanho da resposta do modelo saem dos pedidos de resposta sabida,
        que são os mesmos em toda medida."""
        votos = [voto for r in conhecidas.values() for voto in r["votos"]]
        do_modelo = {"pergunta": roda.resumo_de(sorted({voto["pergunta"] for voto in votos})), "saida": statistics.median(voto["saida"] for voto in votos)}
        no_ar = {qual: self._estimativa(aberta, c, **do_modelo) for qual, c in (("ar", calibracao), ("previsto", anterior)) if c is not None}
        if not no_ar:
            tarefa, do_vetor = self._tarefa(aberta, espalhados(self.pedidos, PEDIDOS_SEM_CALIBRACAO), "sem_calibracao")
            banco = self._banco_no_mac(aberta, tarefa, "sem_calibracao")
            return {**do_modelo, "mac": {"vetor": statistics.median(do_vetor.values()), "banco": banco.soma_ms, "primeira_busca": banco.primeira_ms}, "ar": None, "previsto": None}
        return {**do_modelo, "mac": next(iter(no_ar.values()))["mac"], "ar": no_ar.get("ar"), "previsto": no_ar.get("previsto")}

    def _estimativa(self, aberta: SimpleNamespace, c: dict[str, Any], pergunta: str, saida: float) -> dict[str, Any]:
        """O tempo que a versão teria no ar, pela calibração `c`. Ela refaz as buscas daquela rodada, com os mesmos pedidos e com o vetor, o modelo e o que fica fora
        da busca como aconteceram para cada um, e o código da versão diz o que corre junto. O Mac só diz quanto cada chamada ao banco mudou, com a versão e o
        commit da calibração medidos um depois do outro, para a carga dele não entrar. O tempo do modelo no Mac não serve, porque pela assinatura ele tem uma cauda
        que o ar não tem: em 24/12/2026, 9 de cada 10 buscas até 2,9 s no Mac e até 1,4 s no ar.
        Nada aqui vem do conjunto que está sendo medido. O resultado fica guardado por versão, cópia e calibração, e é o mesmo em toda medida. O tamanho da resposta
        (`saida`) fica fora da chave, porque ele oscila uma ou duas unidades conforme a terceira resposta do modelo chega ou não a tempo de entrar na conta."""
        chave = roda.resumo_de([aberta.commit, {k: c[k] for k in ("commit", "conjunto", "buscas")}, c.get("pergunta"), c.get("saida"), pergunta, self.base["impressao"], self.da_bancada])
        arquivo, de_que = TEMPOS / f"{chave[:32]}.json.gz", f"da_rodada_{chave[:8]}"
        if arquivo.exists() and not (self.refazer_tempo and self._ler(de_que) is None):
            return json.loads(gzip.decompress(arquivo.read_bytes()))
        casos = conjuntos.abrir(c["conjunto"])["casos"]
        if len(casos) != len(c["buscas"]):
            raise versoes.Parou(f"a calibração do tempo tem {len(c['buscas'])} buscas, e o conjunto dela tem {len(casos)} pedidos. Rode de novo o comando provar")
        buscas = {f"tempo {i}": busca for i, busca in enumerate(c["buscas"], 1)}
        pedidos = [{**_so_o_pedido(caso), "n": n} for n, caso in zip(buscas, casos, strict=True)]
        tarefa, do_vetor = self._tarefa(aberta, pedidos, de_que)
        banco = self._banco_no_mac(aberta, tarefa, de_que)
        if c["commit"] == aberta.commit:
            da_calibracao = banco.mediana
        else:
            outra = self._abrir(c["commit"])
            da_calibracao = self._banco_no_mac(outra, self._tarefa(outra, pedidos, de_que)[0], de_que, sem_modelo=True).mediana
        mudou, outra_pergunta = quanto_mudou(banco.mediana, da_calibracao), c.get("pergunta") not in (None, pergunta)
        # a versão que muda a pergunta muda o tamanho da resposta
        estimadas = buscas_estimadas(banco.por_pedido, buscas, mudou, da_calibracao, MS_POR_PEDACO * (saida - c["saida"]) if outra_pergunta else 0.0)
        feitas = self.passo(f"{aberta.commit[:12]}_espera_{de_que}", lambda: {linha["n"]: linha for linha in versoes.rodar(aberta.codigo, {
            **tarefa, "modo": "espera", "chamadas": {n: b["chamadas"] for n, b in estimadas.items()}, "espera": {n: b["espera"] for n, b in estimadas.items()}}, versoes.ESPERAS_JUNTAS)}, 30)
        resultado = {"segundos": [round((feitas[n]["total"] + buscas[n]["fora"]) / 1000, 3) for n in buscas], "medido_em": time.strftime("%d/%m/%Y %H:%M:%S"), "carga_do_mac": round(os.getloadavg()[0], 1),
                     "mac": {"vetor": statistics.median(do_vetor.values()), "banco": banco.soma_ms, "primeira_busca": banco.primeira_ms}, "mudou": mudou, "pergunta_mudou": outra_pergunta,
                     "palpites": sum(op not in mudou or max(mudou[op], 1 / mudou[op]) > MUDOU_MUITO for op in banco.mediana), "vetor_mudou": not versoes.mesma_funcao_do_vetor(aberta.commit, c["commit"]),
                     "por_busca": [{"busca": n, "chamadas_ao_banco": estimadas[n]["chamadas"], "ms": feitas[n]} for n in buscas]}
        conjuntos.gravar_de_uma_vez(arquivo, gzip.compress(json.dumps(resultado).encode()))
        self._guardar(de_que, True)
        return resultado


def _so_o_pedido(caso: dict[str, Any]) -> dict[str, Any]:
    return {k: caso[k] for k in ("n", "pedido", "tipo", "forma", "secretaria")}


def _respostas_guardadas() -> int:
    return sum(1 for _ in RESPOSTAS.rglob("*.json.gz")) if RESPOSTAS.is_dir() else 0
