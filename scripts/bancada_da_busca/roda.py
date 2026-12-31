"""Roda uma versão da busca na cópia da base. É um processo à parte, com o código do commit e o Python da nuvem, e versoes.py é quem o chama.

Para que serve: medir o código do commit como ele é, e não uma imitação dele. A bancada entra pela porta que a prova no ar usa (tela_do_piloto.listar_tres),
e troca só o que sai do programa: a função do banco vira a mesma operação na cópia, a função do vetor vira o vetor calculado no Mac, e a pergunta à API da
Anthropic vai pelo programa do Claude, que usa a assinatura. Votos, prazos, ordem e cartões são os da versão. Porta que mudou de nome para a medida.
Entrada, em JSON pela entrada padrão: "codigo" (a pasta do commit), "banco", "usuario_id", "modo", "pedidos" (sem o gabarito, que nunca chega aqui), "vetores",
"respostas" (a pasta das respostas do modelo), "claude", "ate" (a hora de parar), nos modos do tempo "sabido" (um pedido de resposta sabida, já respondido) e,
no modo espera, "espera" e "chamadas".
O que acontece, por modo:
- ficha e migrar: dizem as migrações e o modelo de vetores que a versão espera, e migram o clone da versão que tem migração nova.
- eventos: anota o que a versão pede à função do vetor, para vetores.py calcular antes.
- acerto: responde cada pedido e devolve as compras dos 3 cartões, a selecionada, o que o modelo disse e a lista que ele leu. A resposta do modelo fica
  guardada pelo resumo da pergunta, e por isso duas versões que fazem a mesma pergunta recebem as mesmas respostas.
- banco: passa os pedidos 3 vezes, um de cada vez e sem espera nenhuma, e mede cada chamada ao banco. Com "sem_modelo" o modelo nem é chamado, e serve para
  medir o banco do commit da calibração.
- espera: repete cada pedido com a resposta que o banco já deu e a espera estimada para cada etapa no ar. O tempo do pedido sai do próprio código da versão,
  com o que ele faz em paralelo.
Nos dois modos do tempo nenhuma pergunta nova é feita. O conteúdo da resposta do modelo não muda a demora, e a que ele deu ao pedido sabido serve para todos.
Saída: uma linha de JSON por pedido. O erro diz o arquivo e a linha, sem o texto do pedido.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import importlib
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

PORTAS = {
    "db": ("contato.db", ("conectar", "conectar_leitura", "listar_migracoes")),
    "nuvem": ("contato.nuvem", ("invocar", "ler_parametro", "cliente", "NuvemErro")),
    "juiz": ("contato.juiz_da_base_de_leitura", ("chamar", "VARIAVEL_DO_PARAMETRO", "TEMPO_DA_CHAMADA_S", "VOTOS", "ErroDoJuiz")),
    "tela": ("contato.tela_do_piloto", ("listar_tres", "Fonte", "vetor_do_pedido", "FonteIndisponivel")),
    "pagina": ("contato.tela_compras_parecidas", ("TAMANHO_DO_TEXTO", "PRAZO_DA_BUSCA_S")),
    "banco": ("contato.lambdas.compras_banco", ("executar", "PASTA")),
    "vetor": ("contato.vetor_de_sentido", ("MODELO", "DIMENSOES")),
}
ORDEM_DAS_CHAMADAS = {f"compras_para_escolher.{op}": n for n, op in enumerate(("preparar", "candidatas", "cartoes"))}      # as outras correm ao lado destas, e vão no fim
VOLTAS_DO_BANCO = 3
TENTATIVAS_DO_MODELO = 6
SO_NA_CHAVE_PAGA = ("inference_geo",)      # o país em que o modelo roda. A assinatura recusa o campo desde 28/12/2026 (erro 400), e ele muda o preço, e não a resposta
TENTATIVA_S = 15                  # a resposta boa chega em 1 a 3 s. A que passa disso está presa na assinatura, e perguntar de novo é mais curto


class ForaDaBancada(Exception):
    """A versão fez algo que a bancada não sabe imitar. A medida para, porque o número sairia errado."""


class SemResposta(Exception):
    """O programa do Claude não respondeu. Não é resposta da versão: o pedido fica para a próxima rodada do mesmo comando."""


class SemTempo(Exception):
    """A hora de parar chegou no meio de uma pergunta. O pedido fica para a próxima chamada."""


# ------------------------------------------------------------------------------------------------------------- o modelo pelo Claude do Mac

def _texto_de(conteudo: Any) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in conteudo):
        return "\n".join(b["text"] for b in conteudo)
    raise ForaDaBancada("a pergunta ao modelo não é só texto")


def perguntar_ao_claude(claude: str, pedido: dict[str, Any], ate: float = float("inf")) -> dict[str, Any]:
    """A pergunta que a versão mandaria à API, pelo programa do Claude: {"corpo": a resposta no formato da API, "ms": o tempo da API}. O programa põe uns
    500 pedaços de palavra a mais em cada pergunta. Ela vai pela entrada padrão, porque a linha de comando aparece para quem lista os programas do Mac. A
    repetição automática dele fica desligada, porque em 24/12/2026 ela segurou nove perguntas por 50 segundos e o tempo da espera saiu como se fosse o da API.
    Quem repete é este laço, e só a tentativa que deu certo conta tempo."""
    mensagens = pedido.get("messages") or []
    if len(mensagens) != 1 or mensagens[0].get("role") != "user":
        raise ForaDaBancada("a pergunta ao modelo tem mais de uma mensagem")
    # sem a chave da API no ambiente, o programa só pode usar a assinatura
    limpo = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "AWS")) and "THINK" not in k and "EFFORT" not in k}
    ambiente = {**limpo, **{f"CLAUDE_CODE_DISABLE_{nome}": "1" for nome in ("AUTO_MEMORY", "CLAUDE_MDS", "ATTACHMENTS", "GIT_INSTRUCTIONS", "THINKING")},
                "CLAUDE_CODE_MAX_RETRIES": "0", "API_TIMEOUT_MS": str(1000 * TENTATIVA_S),
                "CLAUDE_CODE_EXTRA_BODY": json.dumps({k: v for k, v in pedido.items() if k not in ("model", "system", "messages", *SO_NA_CHAVE_PAGA)})}
    comando = [claude, "-p", "--model", pedido["model"], "--output-format", "stream-json", "--verbose",
               "--setting-sources", "project", "--system-prompt", _texto_de(pedido.get("system") or ""), "--tools", "", "--strict-mcp-config",
               "--no-session-persistence", "--disable-slash-commands"]
    for tentativa in range(1, TENTATIVAS_DO_MODELO + 1):
        if time.time() > ate:
            raise SemTempo("a hora de parar chegou")
        fim = None
        with tempfile.TemporaryDirectory() as vazia:
            try:
                p = subprocess.run(comando, input=_texto_de(mensagens[0]["content"]), capture_output=True, text=True, timeout=TENTATIVA_S + 10, cwd=vazia, env=ambiente)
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
        time.sleep(min(2 * tentativa, max(0.0, ate - time.time())))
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

    def __init__(self, pasta: str, claude: str, ate: float):
        self.pasta, self.claude, self.ate = Path(pasta), claude, ate
        self.trava, self.uma_por_vez = threading.Lock(), defaultdict(threading.Lock)

    def _arquivo(self, resumo: str, vez: int) -> Path:
        return self.pasta / resumo[:2] / f"{resumo}_{vez}.json.gz"

    def ja_dita(self, pedido: dict[str, Any]) -> dict[str, Any] | None:
        """O que o modelo já respondeu a esta mesma pergunta, ou None. Nenhuma pergunta sai daqui."""
        arquivo = self._arquivo(resumo_de(pedido), 0)
        return json.loads(gzip.decompress(arquivo.read_bytes()))["corpo"] if arquivo.exists() else None

    def pegar(self, pedido: dict[str, Any], vez: int) -> tuple[str, dict[str, Any], bool]:
        """(o resumo da pergunta, a resposta, se ela foi feita agora)."""
        resumo = resumo_de(pedido)
        arquivo = self._arquivo(resumo, vez)
        with self.trava:                 # a escolha entre uma compra só e a relação dela são a mesma pergunta, feitas ao mesmo tempo
            desta = self.uma_por_vez[arquivo.name]
        with desta:
            return self._pegar(pedido, resumo, arquivo)

    def _pegar(self, pedido: dict[str, Any], resumo: str, arquivo: Path) -> tuple[str, dict[str, Any], bool]:
        if arquivo.exists():
            return resumo, json.loads(gzip.decompress(arquivo.read_bytes())), False
        resposta = perguntar_ao_claude(self.claude, pedido, self.ate)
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


def _na_ordem(chamada: dict[str, Any]) -> int:
    return ORDEM_DAS_CHAMADAS.get(chamada["op"], len(ORDEM_DAS_CHAMADAS))


def quantas_respostas(juiz: Any, sistema: Any) -> int:
    """Quantas respostas a versão pede a cada pergunta: os nomes da coisa e a que diz todas as iguais de Contagem têm mais do que a escolha."""
    de_cada = {getattr(juiz, "SISTEMA_DOS_NOMES", None): getattr(juiz, "VOTOS_DOS_NOMES", 0), getattr(juiz, "SISTEMA_DE_CONTAGEM", None): getattr(juiz, "VOTOS_DE_FORA", 0)}
    return de_cada.get(sistema) or juiz.VOTOS


class Versao:
    def __init__(self, tarefa: dict[str, Any]):
        self.tarefa, self.v = tarefa, abrir_as_portas(tarefa["codigo"])
        self.respostas = Respostas(tarefa["respostas"], tarefa["claude"], tarefa.get("ate", float("inf")) if tarefa["modo"] == "acerto" else float("inf"))
        self.vetores: dict[str, dict[str, Any]] = tarefa.get("vetores") or {}
        self.trava = threading.Lock()
        self.vez: dict[str, int] = defaultdict(int)
        self.eventos: dict[str, dict[str, Any]] = {}
        self.votos: list[dict[str, Any]] = []
        self.espera: dict[str, float] | None = None          # no modo espera, do pedido da vez: {"vetor": ms, "modelo": ms}
        self.ultimas: dict[str, dict[str, Any]] = {}         # de cada pergunta que esta versão faz (a escolha, os nomes da coisa, a relação), a última resposta do modelo
        self.prontas: dict[str, dict[str, Any]] | None = None      # nos modos do tempo, a resposta de cada pergunta, que serve para todo pedido
        nuvem, juiz = self.v.nuvem, self.v.juiz
        nuvem.invocar, nuvem.cliente, nuvem.ler_parametro = self._funcao_do_vetor, self._sem_nuvem, lambda nome, **_: "a bancada nao tem chave"
        juiz.chamar = self._modelo
        os.environ[juiz.VARIAVEL_DO_PARAMETRO] = "bancada"
        if tarefa["modo"] == "acerto":
            # o programa do Claude leva de 2 a 4 s para começar, e a assinatura às vezes espera. Nada disso existe no ar, e por isso o acerto não tem prazo: os
            # limites da versão valem na conta do tempo
            for prazo in ("PRAZO_DA_BUSCA_S", "PRAZO_DA_LISTA_S", "PRAZO_DO_RESTO_S", "PRAZO_DAS_DUAS_S", "PRAZO_SEM_NADA_S"):
                if hasattr(self.v.pagina, prazo):
                    setattr(self.v.pagina, prazo, 3600.0)
            if hasattr(self.v.pagina, "ESPERA_DA_PRIMEIRA_S"):      # a segunda lista sai assim que se sabe que é outra, e o que aparece não depende da pressa do Mac
                self.v.pagina.ESPERA_DA_PRIMEIRA_S = 0.0
        if hasattr(self.v.tela, "adiantar_os_nomes"):
            self.v.tela.adiantar_os_nomes = self._os_nomes(self.v.tela.adiantar_os_nomes, prontos=tarefa["modo"] != "acerto")
        if tarefa.get("sem_modelo") and hasattr(self.v.pagina, "_Rodada"):      # sem o modelo de propósito, só se mede o banco da busca: a lista das mais perto, que entra quando ele cai, fica de fora
            self.v.pagina._Rodada.respondida = lambda *_: True
        self.con = None if tarefa["modo"] in ("eventos", "migrar") else self.v.db.conectar_leitura("compras", tarefa["banco"])

    @staticmethod
    def _os_nomes(de_verdade: Any, prontos: bool = True) -> Any:
        """Desde 27/12/2026 a página mostra a lista em duas partes quando os outros nomes da coisa não chegaram, e o número de chamadas ao banco depende de quem responde primeiro.
        No tempo a bancada mede a lista inteira, que espera os nomes: a mesma busca faz sempre as mesmas chamadas. No acerto a primeira parte sai sempre sem eles (_em_partes)."""
        def adiantar(*a: Any, **mais: Any) -> Any:
            chegaram = de_verdade(*a, **mais)
            if chegaram is not None:
                chegaram.prontos = lambda: prontos
            return chegaram
        return adiantar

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
            time.sleep(self.espera["vetor"] / 1000)
        return copy.deepcopy(self.vetores[resumo]["resposta"])

    def _modelo(self, chave: str, pedido: dict[str, Any], abre: Any = None, tempo: float | None = None) -> dict[str, Any]:
        if self.tarefa.get("sem_modelo"):
            raise self.v.juiz.ErroDoJuiz("a bancada so mede o banco")
        qual = resumo_de({k: v for k, v in pedido.items() if k != "messages"})
        if self.prontas is not None:
            guardada = self.respostas.ja_dita(pedido)          # os nomes da coisa mudam o que o banco procura, e por isso vale a resposta do próprio pedido quando o acerto já a tem
            if guardada is None and qual not in self.prontas:
                raise ForaDaBancada("a versão fez ao modelo uma pergunta que o pedido de resposta sabida não tinha feito")
            if self.espera is not None:
                ms, limite = self.espera["modelo"], 1000 * (tempo or self.v.juiz.TEMPO_DA_CHAMADA_S)
                time.sleep(min(ms, limite) / 1000)
                if ms > limite:                               # no ar a chamada teria parado no limite da versão
                    raise self.v.juiz.ErroDoJuiz("TimeoutError")
            return copy.deepcopy(guardada or self.prontas[qual])
        resumo = resumo_de(pedido)
        with self.trava:
            # as respostas da mesma pergunta se repetem em rodízio. A terceira pode começar com o pedido seguinte já rodando, e a lista é a do pedido dela
            quantas = quantas_respostas(self.v.juiz, pedido.get("system"))
            vez, self.vez[resumo], votos = self.vez[resumo] % quantas, self.vez[resumo] + 1, self.votos
        _, resposta, nova = self.respostas.pegar(pedido, vez)
        uso = resposta["corpo"]["usage"]
        with self.trava:
            self.ultimas[qual] = resposta["corpo"]
            votos.append({"ms": resposta["ms"], "entrada": uso["input_tokens"], "saida": uso["output_tokens"], "nova": nova,
                          "pergunta": qual})
        return copy.deepcopy(resposta["corpo"])

    def _na_copia(self, anotadas: list[dict[str, Any]]) -> Any:
        """A função do banco: a mesma operação, na cópia, com a ida e a volta em JSON."""
        uma_por_vez = threading.Lock()

        def chamar(op: str, argumentos: dict[str, Any], leitura_s: float | None = None) -> Any:
            inicio = time.perf_counter()
            try:
                with uma_por_vez:                # a cópia tem uma conexão só, e a página em duas partes chama o banco de duas linhas ao mesmo tempo
                    resposta = json.loads(json.dumps(self.v.banco.executar(self.con, op, json.loads(json.dumps(argumentos)))))
            except ForaDaBancada:
                raise
            except Exception as erro:  # noqa: BLE001 - no ar toda falha da função volta à tela como recusa
                raise self.v.tela.FonteIndisponivel(f"{op} recusado: {type(erro).__name__}: {erro}"[:300]) from None
            anotadas.append({"op": op, "ms": (time.perf_counter() - inicio) * 1000, "resposta": resposta})
            return resposta
        return chamar

    def _das_gravadas(self, gravadas: list[dict[str, Any]]) -> Any:
        """As respostas gravadas, com o tempo de cada uma. A página lê o que o modelo já respondeu numa linha à parte, e por isso a ordem só vale entre as chamadas da mesma operação."""
        filas: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for g in gravadas:
            filas[g["op"]].append(g)

        def chamar(op: str, argumentos: dict[str, Any], leitura_s: float | None = None) -> Any:
            if argumentos.get("so_as_mais_perto"):       # a lista da busca que passou do prazo não foi gravada: ela é a primeira da mesma busca, com os cartões
                op = "compras_para_escolher.cartoes"
                time.sleep(sum(g["ms"] for g in gravadas if g["op"] in (op, "compras_para_escolher.candidatas")) / 1000)
                return {"candidatas": copy.deepcopy(next(g["resposta"]["candidatas"] for g in gravadas if g["op"] == op))}
            with self.trava:
                gravada = filas[op].pop(0) if filas[op] else None
            if gravada is None:
                raise ForaDaBancada("na repetição, a versão fez ao banco uma chamada que não tinha feito")
            s = gravada["ms"] / 1000
            time.sleep(min(s, leitura_s) if leitura_s else s)
            if leitura_s and s > leitura_s:
                raise self.v.tela.FonteIndisponivel(f"{op}: tempo esgotado")
            return copy.deepcopy(gravada["resposta"])
        return chamar

    # ---- um pedido

    def _em_partes(self, fonte: Any) -> Any:
        """O acerto conta a lista que a pessoa vê: a página a pede em duas partes desde 27/12/2026, a primeira sem os outros nomes da coisa, e a segunda só quando a primeira diz que falta."""
        if self.tarefa["modo"] != "acerto" or not hasattr(self.v.pagina, "PRAZO_DA_LISTA_S"):
            return fonte
        inteira = fonte.tres_compras

        def em_partes(*a: Any, **mais: Any) -> dict[str, Any]:
            parte = inteira(*a, **mais, em_partes=True)
            if not parte.get("falta_completar"):
                return parte
            resto = inteira(*a, **mais, na_tela=[c["chave_compra"] for c in parte["compras"]])
            if parte["compras"]:         # a segunda parte só fala das compras novas. A que já estava na tela continua nela, com a seleção que tinha (tela_compras_parecidas._completar)
                igual = parte["sugerida"] or "igual" in (resto.get("relacoes") or {}).values()
                resto.update(sugerida=parte["sugerida"], modelo_disse="escolheu" if igual else "parecida")
            resto["medida"]["custo_usd"] = round(resto["medida"].get("custo_usd", 0.0) + parte["medida"].get("custo_usd", 0.0), 8)
            return resto
        fonte.tres_compras = em_partes
        return fonte

    def _listar(self, pedido: dict[str, Any], chamar: Any) -> dict[str, Any]:
        """As 3 compras que a página mostraria, com o texto cortado como a página corta. Cada busca da medida é a primeira daquele texto: a versão que guarda o vetor na
        memória da tela (27/12/2026) responderia na hora à segunda, e a espera do vetor sumia da conta (1.505 ms no lugar de 1.800)."""
        getattr(self.v.tela, "_VETORES_FEITOS", {}).clear()
        evento = {"op": "compras_para_escolher.listar", "usuario_id": self.tarefa["usuario_id"], "tipo": pedido["tipo"],
                  "objeto": " ".join(pedido["pedido"].split())[:self.v.pagina.TAMANHO_DO_TEXTO], **{k: pedido[k] for k in ("forma", "secretaria") if pedido.get(k)}}
        resposta = self.v.tela.listar_tres(evento, self._em_partes(self.v.tela.Fonte(chamar)))
        if resposta.get("ok") is not True:
            raise ForaDaBancada(f"a busca recusou o pedido {pedido['n']} ({motivo_sem_o_pedido(resposta.get('erro'))})")
        medida = resposta["resultado"]["medida"]
        if "erro_do_vetor" in medida:
            raise ForaDaBancada("a busca saiu sem o vetor do pedido")
        if self.espera is None and "prazo" in str(medida.get("erro_do_modelo")):
            raise ForaDaBancada("o programa do Claude passou do prazo da página, e isso é do Mac, e não da versão")
        return resposta["resultado"]

    def _pedido(self, pedido: dict[str, Any]) -> dict[str, Any]:
        """O pedido na cópia, com as chamadas ao banco e as respostas do modelo anotadas."""
        self.votos, anotadas = [], []
        resultado = self._listar(pedido, self._na_copia(anotadas))
        return {"resultado": resultado, "chamadas": anotadas, "votos": self.votos}

    # ---- os modos

    def ficha(self) -> None:
        guardado = self.con.execute("SELECT DISTINCT modelo, dimensoes FROM vetor_de_sentido_da_compra ORDER BY 1, 2").fetchall()
        _escreve({"migracoes_do_codigo": [[numero, nome] for numero, nome, _ in self.v.db.listar_migracoes(self.v.banco.PASTA)],
                  "migracoes_do_banco": [list(linha) for linha in self.con.execute("SELECT versao, nome FROM schema_version ORDER BY versao").fetchall()],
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
            except SemTempo:
                break
            _escreve({"n": pedido["n"], **em_cartoes(feito["resultado"], feito["chamadas"]), "votos": feito["votos"], "custo_usd": feito["resultado"]["medida"].get("custo_usd", 0.0)})

    def _aprontar(self) -> list[dict[str, Any]]:
        """A primeira busca, com o pedido de resposta sabida. Devolve as chamadas dela ao banco, que são as mais lentas: a cópia nova da função lê as compras inteiras."""
        chamadas = self._pedido(self.tarefa["sabido"])["chamadas"]
        self.prontas = dict(self.ultimas)
        return chamadas

    def banco(self) -> None:
        pedidos = self.tarefa["pedidos"]
        _escreve({"primeira_busca_ms": round(sum(c["ms"] for c in self._aprontar()), 1)})
        voltas = [[self._pedido(p)["chamadas"] for p in pedidos] for _ in range(VOLTAS_DO_BANCO)]
        for p, *passadas in zip(pedidos, *voltas, strict=True):
            passadas = [sorted(passada, key=_na_ordem) for passada in passadas]      # as que correm juntas acabam ora uma, ora outra na frente
            if len({tuple(c["op"] for c in passada) for passada in passadas}) != 1:
                raise ForaDaBancada("a mesma busca chamou o banco de jeitos diferentes")
            _escreve({"n": p["n"], "chamadas": [[iguais[0]["op"], round(statistics.median(c["ms"] for c in iguais), 1)] for iguais in zip(*passadas, strict=True)]})

    def esperar(self) -> None:
        self._aprontar()
        for p in self.tarefa["pedidos"]:
            gravadas, medidas = sorted(self._pedido(p)["chamadas"], key=_na_ordem), self.tarefa["chamadas"][p["n"]]
            if [c["op"] for c in gravadas] != [op for op, _ in medidas]:
                raise ForaDaBancada("a mesma busca chamou o banco de jeitos diferentes")
            self.espera = self.tarefa["espera"][p["n"]]
            inicio = time.perf_counter()
            medida = self._listar(p, self._das_gravadas([{**c, "ms": ms} for c, (_, ms) in zip(gravadas, medidas, strict=True)]))["medida"]
            _escreve({"n": p["n"], "total": round((time.perf_counter() - inicio) * 1000, 1), **etapas_da_medida(medida)})
            self.espera = None


# a operação da função do banco e o campo da medida da página que tem o tempo dela
CHAMADAS_NA_MEDIDA = {"compras_para_escolher.preparar": "ms_do_preparo", "compras_para_escolher.candidatas": "ms_do_banco", "compras_para_escolher.cartoes": "ms_dos_cartoes"}


def chamadas_da_medida(medida: dict[str, Any]) -> dict[str, float]:
    """{operação: ms}, das chamadas ao banco que a busca fez."""
    return {op: medida[campo] for op, campo in CHAMADAS_NA_MEDIDA.items() if medida.get(campo)}


def etapas_da_medida(medida: dict[str, Any]) -> dict[str, float]:
    """O vetor, o banco (a soma das chamadas a ele) e o modelo, da medida que a página escreve em cada busca. Serve à medida do Mac e à do registro do ar."""
    if not {"ms_do_vetor", "ms_do_banco", "ms_do_modelo"} <= set(medida):
        raise ForaDaBancada("a medida da busca não tem mais o tempo do vetor, do banco e do modelo")
    return {"vetor": medida["ms_do_vetor"], "banco": round(sum(chamadas_da_medida(medida).values()), 1), "modelo": medida["ms_do_modelo"]}


def motivo_sem_o_pedido(erro: Any) -> str:
    """A operação e o nome do erro. O resto da mensagem fica de fora, porque o banco costuma citar o que recebeu, e aí vem o pedido inteiro."""
    achado = re.search(r"[\w.]+ recusado: \w+|^\w+(?=:)", str(erro or ""))
    return achado[0] if achado else "sem o motivo, que pode trazer o pedido"


def em_cartoes(resultado: dict[str, Any], chamadas: list[dict[str, Any]]) -> dict[str, Any]:
    """O que a conta precisa de cada compra mostrada, da selecionada e da lista que o modelo leu: a chave que aparece na tela e, depois dela, as que a versão
    juntou no mesmo cartão. A conta só usa a primeira, e as outras servem para dizer quando a versão junta compras diferentes."""
    linhas = lambda c: [c["chave_compra"], *(k for k in c.get("linhas_da_mesma_compra") or [] if k != c["chave_compra"])]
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
        {"ficha": versao.ficha, "migrar": versao.migrar, "eventos": versao.anotar_eventos, "acerto": versao.acerto, "banco": versao.banco,
         "espera": versao.esperar}[tarefa["modo"]]()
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
