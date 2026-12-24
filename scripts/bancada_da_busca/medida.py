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

from scripts.bancada_da_busca import conjuntos, conta, copia, roda, versoes

RESPOSTAS = conjuntos.FECHADA / "respostas_do_modelo"
EM_ANDAMENTO = conjuntos.FECHADA / "em_andamento"
CONHECIDOS = 5
PARECIDO_DEMAIS = 0.35            # a compra com outra de objeto parecido não serve de resposta conhecida: o modelo poderia apontar a outra
# Coisas que prefeitura nenhuma compra. O modelo não pode dizer que Contagem já comprou.
NUNCA_COMPRADAS = ("Contratação de voo tripulado à Lua para doze passageiros, com treinamento em gravidade zero",
                   "Aquisição de submarino nuclear de patrulha oceânica, com torpedos e tripulação")
PEDIDOS_DO_TEMPO = 40
PRIMEIRO_PASSO_S = 20             # no começo de uma chamada o passo comprido entra mesmo sem caber, senão ele nunca seria feito


class FaltouTempo(Exception):
    """O passo não cabe no tempo desta chamada. O que já foi feito está guardado."""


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
            compras = con.execute(
                "SELECT c.chave_origem, c.objeto, c.palavras_do_objeto FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
                "JOIN bancada_compra_lida l ON l.chave_compra = c.chave_origem AND l.partes > 0 WHERE c.objeto IS NOT NULL ORDER BY md5(c.chave_origem)").fetchall()
        self.na_base, self.conhecidos = {chave for chave, _, _ in compras}, escolhe_conhecidos(compras)
        self.vetores, self.clones = versoes.Vetores(), []
        self.passos = EM_ANDAMENTO / roda.resumo_de([*identidade, self.base["impressao"], self.conjunto["nome"], self.conjunto["guardado_em"]])[:16]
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

    def versao(self, nome: str, commit: str, calibracao: dict[str, Any] | None, fatores: dict[str, float] | None = None, anterior: dict[str, Any] | None = None) -> dict[str, Any]:
        """Os pedidos conhecidos, os do conjunto e o tempo. `fatores` são os da versão do ar, medidos nesta mesma medida."""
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
        tempo = self._tempo(passo, codigo, tarefa, pedidos, resumos, commit, calibracao, fatores, anterior)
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
               calibracao: dict[str, Any] | None, fatores: dict[str, float] | None, anterior: dict[str, Any] | None) -> dict[str, Any]:
        """O tempo de até PEDIDOS_DO_TEMPO pedidos, espalhados pelo conjunto: no Mac e, com uma calibração, estimado para o ar."""
        pedidos = todos[::-(-len(todos) // PEDIDOS_DO_TEMPO)]
        primeira, *medidas = passo("tempo_banco", lambda: versoes.rodar(codigo, {**tarefa, "modo": "banco", "pedidos": pedidos}), 35)
        tarefa = {**tarefa, "modo": "espera", "pedidos": pedidos, "chamadas": {m["n"]: m["chamadas"] for m in medidas}}

        def com_espera(qual: str, espera: dict[str, Any]) -> dict[str, dict[str, float]]:
            return passo(f"tempo_{qual}", lambda: {t["n"]: t for t in versoes.rodar(codigo, {**tarefa, "espera": espera}, versoes.ESPERAS_JUNTAS)}, 30)
        mac = com_espera("mac", {"vetor": {r: v["ms"] for r, v in tarefa["vetores"].items()}, "banco": 1.0, "modelo": 1.0})
        medianas = {etapa: statistics.median(t[etapa] for t in mac.values()) for etapa in ("vetor", "banco", "modelo", "total")}
        usados, no_ar = {}, {}
        for qual, c in (("ar", calibracao), ("previsto", anterior)):
            if c is None:
                continue
            # quantas vezes o ar demora mais que o Mac. No commit da calibração a conta usa o Mac de agora, para a carga dele não entrar na estimativa
            usados[qual] = ({etapa: c["alvo"][etapa] / medianas[etapa] for etapa in ("banco", "modelo")} if c["commit"] == commit else fatores if qual == "ar" and fatores else c["fatores"])
            vistos = {resumos[p["n"]]: c["vetor_ms"][i % len(c["vetor_ms"])] for i, p in enumerate(todos)}
            no_ar[qual] = com_espera(qual, {"vetor": vistos, **usados[qual]})
        segundos = {qual: [round((no_ar[qual][p["n"]]["total"] + c["fora_ms"]) / 1000, 3) for p in pedidos] for qual, c in (("ar", calibracao), ("previsto", anterior)) if c is not None}
        return {"mac": medianas, "segundos_no_ar": segundos.get("ar", []), "segundos_previstos": segundos.get("previsto", []), "fatores": usados.get("ar"),
                "primeira_busca_ms": primeira["primeira_busca_ms"], "vetor_mudou": calibracao is not None and not versoes.mesma_funcao_do_vetor(commit, calibracao["commit"]),
                "por_pedido": [{"n": m["n"], "chamadas_ao_banco": m["chamadas"], "mac_ms": mac[m["n"]], "ar_ms": no_ar.get("ar", {}).get(m["n"])} for m in medidas]}


def _respostas_guardadas() -> int:
    return sum(1 for _ in RESPOSTAS.rglob("*.json.gz")) if RESPOSTAS.is_dir() else 0
