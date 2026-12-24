"""Roda uma versão da busca na cópia da base. É um processo à parte, com o código do commit e o Python da nuvem, e versoes.py é quem o chama.

Para que serve: medir o código do commit como ele é, e não uma imitação dele. A bancada entra pela porta que a prova no ar usa (tela_do_piloto.listar_tres),
e troca só o que sai do programa: a função do banco vira a mesma operação na cópia, a função do vetor vira o vetor calculado no Mac, e a pergunta à API da
Anthropic vai pelo programa do Claude, que usa a assinatura. Votos, prazos, ordem e cartões são os da versão. Porta que mudou de nome para a medida.
Entrada, em JSON pela entrada padrão: "codigo" (a pasta do commit), "banco", "usuario_id", "modo", "pedidos" (sem o gabarito, que nunca chega aqui), "vetores",
"respostas" (a pasta das respostas do modelo), "claude", "ate" (a hora de parar) e, no modo tempo, "esperas".
O que acontece, por modo:
- ficha e migrar: dizem as migrações e o modelo de vetores que a versão espera, e migram o clone da versão que tem migração nova.
- eventos: anota o que a versão pede à função do vetor, para vetores.py calcular antes.
- acerto: responde cada pedido e devolve as compras dos 3 cartões, a selecionada, o que o modelo disse e a lista que ele leu. A resposta do modelo fica
  guardada pelo resumo da pergunta, e por isso duas versões que fazem a mesma pergunta recebem as mesmas respostas.
- tempo: passa os pedidos 3 vezes sem espera e mede cada chamada ao banco. Depois repete todos com as respostas gravadas e a espera de cada etapa (as do Mac
  e as estimadas para o ar), e o tempo do pedido sai do próprio código da versão, com o que ele faz em paralelo.
Saída: uma linha de JSON por pedido. O erro diz o arquivo e a linha, sem o texto do pedido.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import importlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

PORTAS = {
    "db": ("contato.db", ("conectar", "conectar_leitura", "listar_migracoes", "versao_atual")),
    "nuvem": ("contato.nuvem", ("invocar", "ler_parametro", "cliente", "NuvemErro")),
    "juiz": ("contato.juiz_da_base_de_leitura", ("chamar", "VARIAVEL_DO_PARAMETRO", "TEMPO_DA_CHAMADA_S", "ErroDoJuiz")),
    "tela": ("contato.tela_do_piloto", ("listar_tres", "Fonte", "vetor_do_pedido", "FonteIndisponivel")),
    "pagina": ("contato.tela_compras_parecidas", ("TAMANHO_DO_TEXTO", "PRAZO_DA_BUSCA_S")),
    "banco": ("contato.lambdas.compras_banco", ("executar", "PASTA")),
    "vetor": ("contato.vetor_de_sentido", ("MODELO", "DIMENSOES")),
}
VOLTAS_DO_TEMPO = 3
TENTATIVAS_DO_MODELO = 3
JUNTOS_NA_ESPERA = 40


class ForaDaBancada(Exception):
    """A versão fez algo que a bancada não sabe imitar. A medida para, porque o número sairia errado."""


class SemResposta(Exception):
    """O programa do Claude não respondeu. Não é resposta da versão: o pedido fica para a próxima rodada do mesmo comando."""


# ------------------------------------------------------------------------------------------------------------- o modelo pelo Claude do Mac

def _texto_de(conteudo: Any) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in conteudo):
        return "\n".join(b["text"] for b in conteudo)
    raise ForaDaBancada("a pergunta ao modelo não é só texto")


def perguntar_ao_claude(claude: str, pedido: dict[str, Any]) -> dict[str, Any]:
    """A pergunta que a versão mandaria à API, pelo programa do Claude: {"corpo": a resposta no formato da API, "ms": o tempo da API}. O programa põe uns
    500 pedaços de palavra a mais em cada pergunta."""
    mensagens = pedido.get("messages") or []
    if len(mensagens) != 1 or mensagens[0].get("role") != "user":
        raise ForaDaBancada("a pergunta ao modelo tem mais de uma mensagem")
    # sem a chave da API no ambiente, o programa só pode usar a assinatura
    limpo = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "AWS")) and "THINK" not in k and "EFFORT" not in k}
    ambiente = {**limpo, **{f"CLAUDE_CODE_DISABLE_{nome}": "1" for nome in ("AUTO_MEMORY", "CLAUDE_MDS", "ATTACHMENTS", "GIT_INSTRUCTIONS", "THINKING")},
                "CLAUDE_CODE_EXTRA_BODY": json.dumps({k: v for k, v in pedido.items() if k not in ("model", "system", "messages")})}
    comando = [claude, "-p", _texto_de(mensagens[0]["content"]), "--model", pedido["model"], "--output-format", "stream-json", "--verbose",
               "--setting-sources", "project", "--system-prompt", _texto_de(pedido.get("system") or ""), "--tools", "", "--strict-mcp-config",
               "--no-session-persistence", "--disable-slash-commands"]
    for tentativa in range(1, TENTATIVAS_DO_MODELO + 1):
        fim = None
        with tempfile.TemporaryDirectory() as vazia:
            try:
                p = subprocess.run(comando, capture_output=True, text=True, timeout=90, cwd=vazia, env=ambiente, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                p = None
        for linha in p.stdout.splitlines() if p else []:
            try:
                dado = json.loads(linha)
            except ValueError:
                continue
            fim = dado if isinstance(dado, dict) and dado.get("type") == "result" else fim
        if fim and not fim.get("is_error") and fim.get("result") is not None:
            break
        if tentativa == TENTATIVAS_DO_MODELO:
            raise SemResposta("o programa do Claude não respondeu")
        time.sleep(2 * tentativa)
    if set(fim.get("modelUsage") or {pedido["model"]: 0}) != {pedido["model"]}:
        raise ForaDaBancada(f"o programa do Claude respondeu com outro modelo, e a versão pede {pedido['model']}")
    uso = fim["usage"]
    if (pedido.get("thinking") or {}).get("type") == "disabled" and (uso.get("output_tokens_details") or {}).get("thinking_tokens"):
        raise ForaDaBancada("o modelo pensou antes de responder, e no ar o pensamento está desligado")
    entrada = sum(uso.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    cortada = uso["output_tokens"] >= pedido.get("max_tokens", float("inf"))
    return {"ms": fim["duration_api_ms"], "corpo": {
        "model": pedido["model"], "stop_reason": "max_tokens" if cortada else fim.get("stop_reason") or "end_turn", "content": [{"type": "text", "text": fim["result"]}],
        "usage": {"input_tokens": entrada, "output_tokens": uso["output_tokens"]}}}


class Respostas:
    """As respostas do modelo, uma por arquivo: o resumo da pergunta inteira e a vez em que ela foi feita."""

    def __init__(self, pasta: str, claude: str):
        self.pasta, self.claude = Path(pasta), claude

    def pegar(self, pedido: dict[str, Any], vez: int) -> tuple[str, dict[str, Any], bool]:
        """(o resumo da pergunta, a resposta, se ela foi feita agora)."""
        resumo = resumo_de(pedido)
        arquivo = self.pasta / resumo[:2] / f"{resumo}_{vez}.json.gz"
        if arquivo.exists():
            return resumo, json.loads(gzip.decompress(arquivo.read_bytes())), False
        resposta = perguntar_ao_claude(self.claude, pedido)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        provisorio = arquivo.with_name(f".{arquivo.name}.{os.getpid()}.{threading.get_ident()}")
        provisorio.write_bytes(gzip.compress(json.dumps(resposta, ensure_ascii=False).encode()))
        provisorio.replace(arquivo)
        return resumo, resposta, True


def resumo_de(dado: Any) -> str:
    return hashlib.sha256(json.dumps(dado, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ----------------------------------------------------------------------------------------------------------------------------- a versão

def abrir_as_portas(codigo: str) -> SimpleNamespace:
    sys.path.insert(0, codigo)
    abertas = SimpleNamespace()
    for nome, (modulo, precisa) in PORTAS.items():
        try:
            aberta = importlib.import_module(modulo)
        except ImportError as erro:
            raise ForaDaBancada(f"não consegui abrir {modulo} na pasta da versão ({type(erro).__name__})") from None
        if not Path(aberta.__file__ or "").resolve().is_relative_to(Path(codigo).resolve()):
            raise ForaDaBancada(f"o módulo {modulo} veio de fora da pasta da versão")
        faltam = [x for x in precisa if not hasattr(aberta, x)]
        if faltam:
            raise ForaDaBancada(f"{modulo} não tem mais {', '.join(faltam)}: ajuste scripts/bancada_da_busca/roda.py à versão")
        setattr(abertas, nome, aberta)
    return abertas


class Versao:
    def __init__(self, tarefa: dict[str, Any]):
        self.tarefa, self.v = tarefa, abrir_as_portas(tarefa["codigo"])
        self.respostas = Respostas(tarefa["respostas"], tarefa["claude"])
        self.vetores: dict[str, dict[str, Any]] = tarefa.get("vetores") or {}
        self.trava = threading.Lock()
        self.vez: dict[str, int] = defaultdict(int)
        self.eventos: dict[str, dict[str, Any]] = {}
        self.votos: list[dict[str, Any]] = []
        self.espera: dict[str, Any] | None = None            # no modo tempo: quanto cada etapa demora
        nuvem, juiz = self.v.nuvem, self.v.juiz
        nuvem.invocar, nuvem.cliente, nuvem.ler_parametro = self._funcao_do_vetor, self._sem_nuvem, lambda nome, **_: "a bancada nao tem chave"
        juiz.chamar = self._modelo
        os.environ[juiz.VARIAVEL_DO_PARAMETRO] = "bancada"
        if tarefa["modo"] == "acerto":
            # o programa do Claude leva de 2 a 4 s para começar, o que não existe no ar. O limite de cada resposta continua valendo, pelo tempo da API
            self.v.pagina.PRAZO_DA_BUSCA_S = 3600.0
        self.con = None if tarefa["modo"] in ("eventos", "migrar") else self.v.db.conectar_leitura("compras", tarefa["banco"])

    # ---- o que sai do programa

    def _sem_nuvem(self, *_: Any, **__: Any) -> Any:
        raise ForaDaBancada("a versão tentou chamar a nuvem por um caminho que a bancada não imita")

    def _funcao_do_vetor(self, funcao: str, evento: Any, **_: Any) -> Any:
        if not isinstance(evento, dict) or evento.get("op") != "vetores":
            raise ForaDaBancada(f"a versão chamou a função {funcao}, que a bancada não imita")
        resumo = resumo_de(evento)
        if self.tarefa["modo"] == "eventos":
            self.eventos[resumo] = evento
            raise self.v.nuvem.NuvemErro("a bancada so anotou o pedido do vetor")
        if resumo not in self.vetores:
            raise ForaDaBancada("a versão pediu um vetor que não foi calculado antes")
        if self.espera is not None:
            time.sleep(self.espera["vetor"][resumo] / 1000)
        return copy.deepcopy(self.vetores[resumo]["resposta"])

    def _modelo(self, chave: str, pedido: dict[str, Any], abre: Any = None, tempo: float | None = None) -> dict[str, Any]:
        resumo = resumo_de(pedido)
        with self.trava:                                      # a terceira resposta pode chegar com o pedido seguinte já rodando, e a lista é a do pedido dela
            vez, self.vez[resumo], votos = self.vez[resumo], self.vez[resumo] + 1, self.votos
        _, resposta, nova = self.respostas.pegar(pedido, vez)
        ms, limite = resposta["ms"] * (self.espera["modelo"] if self.espera is not None else 1.0), 1000 * (tempo or self.v.juiz.TEMPO_DA_CHAMADA_S)
        uso = resposta["corpo"]["usage"]
        with self.trava:
            votos.append({"ms": resposta["ms"], "entrada": uso["input_tokens"], "saida": uso["output_tokens"], "nova": nova})
        if self.espera is not None:
            time.sleep(min(ms, limite) / 1000)
        if ms > limite:                                       # no ar a chamada teria parado no limite da versão
            raise self.v.juiz.ErroDoJuiz("TimeoutError")
        return copy.deepcopy(resposta["corpo"])

    def _na_copia(self, anotadas: list[dict[str, Any]]) -> Any:
        """A função do banco: a mesma operação, na cópia, com a ida e a volta em JSON."""
        def chamar(op: str, argumentos: dict[str, Any], leitura_s: float | None = None) -> Any:
            inicio = time.perf_counter()
            try:
                resposta = json.loads(json.dumps(self.v.banco.executar(self.con, op, json.loads(json.dumps(argumentos)))))
            except ForaDaBancada:
                raise
            except Exception as erro:  # noqa: BLE001 - no ar toda falha da função volta à tela como recusa
                raise self.v.tela.FonteIndisponivel(f"{op} recusado: {type(erro).__name__}: {erro}"[:300]) from None
            anotadas.append({"op": op, "ms": (time.perf_counter() - inicio) * 1000, "resposta": resposta})
            return resposta
        return chamar

    def _das_gravadas(self, gravadas: list[dict[str, Any]]) -> Any:
        fila = iter(gravadas)

        def chamar(op: str, argumentos: dict[str, Any], leitura_s: float | None = None) -> Any:
            gravada = next(fila, None)
            if gravada is None or gravada["op"] != op:
                raise ForaDaBancada("na repetição, a versão chamou o banco em outra ordem")
            s = gravada["ms"] * self.espera["banco"] / 1000
            time.sleep(min(s, leitura_s) if leitura_s else s)
            if leitura_s and s > leitura_s:
                raise self.v.tela.FonteIndisponivel(f"{op}: tempo esgotado")
            return copy.deepcopy(gravada["resposta"])
        return chamar

    # ---- um pedido

    def _listar(self, pedido: dict[str, Any], chamar: Any) -> dict[str, Any]:
        """As 3 compras que a página mostraria, com o texto cortado como a página corta."""
        evento = {"op": "compras_para_escolher.listar", "usuario_id": self.tarefa["usuario_id"], "tipo": pedido["tipo"],
                  "objeto": " ".join(pedido["pedido"].split())[:self.v.pagina.TAMANHO_DO_TEXTO], **{k: pedido[k] for k in ("forma", "secretaria") if pedido.get(k)}}
        resposta = self.v.tela.listar_tres(evento, self.v.tela.Fonte(chamar))
        if resposta.get("ok") is not True:
            raise ForaDaBancada(f"a busca recusou o pedido {pedido['n']}: {str(resposta.get('erro'))[:160]}")
        medida = resposta["resultado"]["medida"]
        if "erro_do_vetor" in medida:
            raise ForaDaBancada("a busca saiu sem o vetor do pedido")
        if self.espera is None and "prazo" in str(medida.get("erro_do_modelo")):
            raise ForaDaBancada("o programa do Claude passou do prazo da página, e isso é do Mac, e não da versão")
        return resposta["resultado"]

    def _pedido(self, pedido: dict[str, Any]) -> dict[str, Any]:
        """O pedido na cópia, com as chamadas ao banco e as respostas do modelo anotadas."""
        self.vez.clear()
        self.votos, anotadas = [], []
        resultado = self._listar(pedido, self._na_copia(anotadas))
        return {"resultado": resultado, "chamadas": anotadas, "votos": self.votos}

    # ---- os modos

    def ficha(self) -> None:
        guardado = self.con.execute("SELECT DISTINCT modelo, dimensoes FROM vetor_de_sentido_da_compra ORDER BY 1, 2").fetchall()
        _escreve({"migracoes_do_codigo": max(numero for numero, *_ in self.v.db.listar_migracoes(self.v.banco.PASTA)), "migracoes_do_banco": self.v.db.versao_atual(self.con),
                  "modelo_do_codigo": f"{self.v.vetor.MODELO} {self.v.vetor.DIMENSOES}", "modelo_do_banco": ", ".join(f"{m} {d}" for m, d in guardado) or None})

    def migrar(self) -> None:
        self.v.db.conectar("compras", self.tarefa["banco"], pasta_migracoes=self.v.banco.PASTA).close()

    def anotar_eventos(self) -> None:
        for pedido in self.tarefa["pedidos"]:
            self.eventos.clear()
            self.v.tela.vetor_do_pedido(" ".join(pedido["pedido"].split())[:self.v.pagina.TAMANHO_DO_TEXTO])
            if len(self.eventos) != 1:
                raise ForaDaBancada(f"a versão pediu {len(self.eventos)} vetores para um pedido, e a bancada espera um")
            resumo, evento = next(iter(self.eventos.items()))
            _escreve({"n": pedido["n"], "resumo": resumo, "evento": evento})

    def acerto(self) -> None:
        for pedido in self.tarefa["pedidos"]:
            if time.time() > self.tarefa["ate"]:
                break
            try:
                feito = self._pedido(pedido)
            except SemResposta:                               # a assinatura chegou ao limite, ou a rede caiu: insistir nos outros só gasta tempo
                _escreve({"n": pedido["n"], "sem_modelo": True})
                break
            _escreve({"n": pedido["n"], **em_cartoes(feito["resultado"], feito["chamadas"]), "votos": feito["votos"], "custo_usd": feito["resultado"]["medida"].get("custo_usd", 0.0)})

    def tempo(self) -> None:
        pedidos, esperas = self.tarefa["pedidos"], self.tarefa["esperas"]
        primeira = self._pedido(pedidos[0])["chamadas"]       # a cópia nova da função do banco lê as compras inteiras
        voltas = [{p["n"]: self._pedido(p) for p in pedidos} for _ in range(VOLTAS_DO_TEMPO)]
        gravadas = {}
        for p in pedidos:
            passadas = [v[p["n"]]["chamadas"] for v in voltas]
            if len({tuple(c["op"] for c in passada) for passada in passadas}) != 1:
                raise ForaDaBancada("a mesma busca chamou o banco de jeitos diferentes")
            gravadas[p["n"]] = [{**iguais[0], "ms": statistics.median(c["ms"] for c in iguais)} for iguais in zip(*passadas, strict=True)]
        com_espera, fatores = {}, {}
        for nome, espera in esperas.items():                  # "mac" vem primeiro
            if "alvo" in espera:                              # os tempos do ar deste mesmo commit: quantas vezes o do Mac, medido agora
                espera = {**espera, **{etapa: espera["alvo"][etapa] / statistics.median(f[etapa] for f in com_espera["mac"].values()) for etapa in ("banco", "modelo")}}
            self.espera, fatores[nome] = espera, {etapa: espera[etapa] for etapa in ("banco", "modelo")}
            self.vez.clear()
            with ThreadPoolExecutor(min(JUNTOS_NA_ESPERA, len(pedidos))) as fila:
                com_espera[nome] = dict(zip((p["n"] for p in pedidos), fila.map(lambda p: self._cronometra(p, gravadas[p["n"]]), pedidos), strict=True))
        self.espera = None
        _escreve({"primeira_busca_ms": sum(c["ms"] for c in primeira), "fatores": fatores})
        for p in pedidos:
            _escreve({"n": p["n"], "chamadas_ao_banco": [[c["op"].rsplit(".", 1)[-1], round(c["ms"], 1)] for c in gravadas[p["n"]]],
                      **{nome: feitos[p["n"]] for nome, feitos in com_espera.items()}})

    def _cronometra(self, pedido: dict[str, Any], gravadas: list[dict[str, Any]]) -> dict[str, float]:
        inicio = time.perf_counter()
        medida = self._listar(pedido, self._das_gravadas(gravadas))["medida"]
        return {"total": round((time.perf_counter() - inicio) * 1000, 1), **etapas_da_medida(medida)}


def etapas_da_medida(medida: dict[str, Any]) -> dict[str, float]:
    """O vetor, o banco (a soma das chamadas a ele) e o modelo, da medida que a página escreve em cada busca. Serve à medida do Mac e à do registro do ar."""
    if not {"ms_do_vetor", "ms_do_banco", "ms_do_modelo"} <= set(medida):
        raise ForaDaBancada("a medida da busca não tem mais o tempo do vetor, do banco e do modelo")
    return {"vetor": medida["ms_do_vetor"], "banco": round(sum(medida.get(k, 0.0) for k in ("ms_do_preparo", "ms_do_banco", "ms_dos_cartoes")), 1), "modelo": medida["ms_do_modelo"]}


def em_cartoes(resultado: dict[str, Any], chamadas: list[dict[str, Any]]) -> dict[str, Any]:
    """O que a conta precisa: as chaves de todas as publicações de cada compra mostrada, da selecionada e da lista que o modelo leu."""
    linhas = lambda c: c.get("linhas_da_mesma_compra") or [c["chave_compra"]]
    compras, sugerida = resultado["compras"][:3], resultado["sugerida"]
    listas = [c["resposta"]["candidatas"] for c in chamadas if isinstance(c["resposta"], dict) and isinstance(c["resposta"].get("candidatas"), list)]
    return {"cartoes": [linhas(c) for c in compras], "selecionada": next((linhas(c) for c in compras if c["chave_compra"] == sugerida), [sugerida]) if sugerida else None,
            "disse": resultado["modelo_disse"], "lista": [linhas(c) for c in listas[-1]] if listas else []}


def _escreve(linha: dict[str, Any]) -> None:
    print(json.dumps(linha, ensure_ascii=False), flush=True)


def main() -> int:
    tarefa = json.load(sys.stdin)
    try:
        versao = Versao(tarefa)
        {"ficha": versao.ficha, "migrar": versao.migrar, "eventos": versao.anotar_eventos, "acerto": versao.acerto, "tempo": versao.tempo}[tarefa["modo"]]()
    except ForaDaBancada as erro:
        print(f"PAREI: {erro}", file=sys.stderr)
        return 3
    except Exception as erro:  # noqa: BLE001 - a mensagem de um erro qualquer pode trazer o pedido, e por isso só sai o lugar dele
        lugares = [f"{Path(q.filename).name}:{q.lineno}" for q in traceback.extract_tb(erro.__traceback__)]
        print(f"PAREI: {type(erro).__name__} em {' > '.join(lugares[-4:])}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
