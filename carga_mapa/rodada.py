"""A nova tentativa do erro passageiro e o registro de cada rodada, num lugar só (item 0.1.18 do sistema de compras, 23/12/2026).

Serve para duas coisas. O erro que passa sozinho (a consulta que estoura o tempo do banco, a conexão recusada, o Portal fora do ar) é
tentado de novo, em vez de derrubar a noite. E cada rodada de cada programa agendado deixa uma linha na tabela
historico_de_execucao_dos_programas_com_custo_e_erro do banco da captação, com começo, fim, linhas lidas, linhas gravadas, tentativas e erro.

A nova tentativa (tentar): a chamada que falha com erro passageiro é repetida até 3 vezes, com pausa de 2, 4 e 8 segundos (PAUSAS_S). Erro de
dado ou de programa sobe na primeira vez. Quando a função da nuvem está perto do limite de tempo dela, a repetição não começa, porque a
AWS mataria a função no meio e o motivo se perderia.

O registro (registrada): entra o programa e a função que conta as linhas do resultado dele. A rodada abre a linha como "rodando" (operação
runs.abrir da função do banco da captação) e fecha como ok ou falhou (runs.fechar). O registro que falha vira uma linha no log e nunca
derruba a rodada. tentativas é o maior número de vezes que uma chamada da rodada foi feita: 1 quando nada foi repetido e 2 quando a
primeira estourou o tempo e a segunda passou.

A linha de log {"rodada_aberta": "<programa>"} sai no começo de toda rodada. É ela que o alarme de programa que não rodou conta
(carga_mapa/terraform/programa_que_nao_rodou.tf), nos programas em que a contagem de chamadas da função não serve.

Só a biblioteca padrão: este arquivo vai na imagem dos leitores do Portal, na imagem das fontes e nos zips das funções.
"""
from __future__ import annotations

import collections
import functools
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

PAUSAS_S = (2.0, 4.0, 8.0)  # até 3 repetições: a chamada e mais três
TEMPO_DE_UMA_CHAMADA_S = 35.0  # o que uma chamada à função do banco pode levar (30 s de espera e 5 s de conexão)
TAMANHO_DO_ERRO = 8000  # as até 50 chaves de cada lista da conferência da cópia cabem inteiras
OP_ABRIR = "runs.abrir"
OP_FECHAR = "runs.fechar"

# Só o erro que passa sozinho. O texto vem de três lugares: a mensagem do Postgres que a função do banco devolve, a da AWS quando a função
# morre no limite dela, e a do cliente HTTP.
_PASSAGEIRO = re.compile(
    r"statement timeout|querycanceled"
    r"|timed out|timedout|timeouterror|readtimeout|connecttimeout"
    r"|connection refused|connectionrefused|connection reset|connectionreset|connection aborted|connectionaborted|broken ?pipe"
    r"|remote ?disconnected|remote end closed|endpointconnectionerror|connectionclosederror"
    r"|nao deu para abrir|too many connections|remaining connection slots|server closed the connection"
    r"|terminating connection|the database system is"
    r"|\bhttp (?:429|5\d\d)\b", re.IGNORECASE)
_NUNCA = re.compile(r"password authentication|autentica|does not exist", re.IGNORECASE)  # a conexão que nunca abre

_maior_tentativa = 1
_restante_ms: Callable[[], float] | None = None


def passageiro(motivo: object) -> bool:
    """O motivo é de erro que passa sozinho. Exceção entra com o tipo e a mensagem."""
    texto = f"{type(motivo).__name__}: {motivo}" if isinstance(motivo, BaseException) else str(motivo)
    return bool(_PASSAGEIRO.search(texto)) and not _NUNCA.search(texto)


def anotar(tentativa: int) -> None:
    """A chamada que está na tentativa de número `tentativa` conta na linha da rodada."""
    global _maior_tentativa
    _maior_tentativa = max(_maior_tentativa, tentativa)


def anotar_do_comeco() -> None:
    """Uma rodada nova: nenhuma chamada foi repetida ainda."""
    _repor(1)


def tentativas() -> int:
    return _maior_tentativa


def cabe(segundos: float) -> bool:
    """A função da nuvem ainda tem este tempo. Fora de uma rodada com limite, sempre cabe."""
    return _restante_ms is None or _restante_ms() / 1000 > segundos


def repetir_depois(tentativa: int, motivo: object, rotulo: str, dormir: Callable[[float], None] | None = None) -> bool:
    """Depois da falha da tentativa de número `tentativa` (a primeira é 1): espera a pausa e devolve True quando é para repetir."""
    if tentativa > len(PAUSAS_S) or not passageiro(motivo):
        return False
    pausa = PAUSAS_S[tentativa - 1]
    if not cabe(pausa + TEMPO_DE_UMA_CHAMADA_S):
        return False
    print(json.dumps({"tentou_de_novo": rotulo, "tentativa": tentativa + 1, "pausa_s": pausa, "motivo": str(motivo)[:200]},
                     ensure_ascii=False), file=sys.stderr, flush=True)
    (dormir or time.sleep)(pausa)
    anotar(tentativa + 1)
    return True


def tentar(chamar: Callable[[], Any], rotulo: str, *, so_se: Callable[[BaseException], bool] | None = None,
           dormir: Callable[[float], None] | None = None) -> Any:
    """Faz a chamada, e de novo quando o erro é passageiro. so_se recusa a repetição de um erro que a chamada não pode repetir."""
    tentativa = 1
    while True:
        try:
            return chamar()
        except Exception as erro:  # noqa: BLE001 - o que não é passageiro sobe igual
            if (so_se is not None and not so_se(erro)) or not repetir_depois(tentativa, erro, rotulo, dormir):
                raise
        tentativa += 1


class TentaMaisTarde(RuntimeError):
    """A rodada não leu tudo, e o relógio dela ainda chama outra vez no mesmo dia (26/12/2026). A linha fecha como falhou, com o motivo, e a função
    devolve a resposta em vez do erro, para o alarme só tocar quando a última do dia falhar."""

    def __init__(self, mensagem: str, resposta: object = None) -> None:
        super().__init__(mensagem)
        self.resposta = resposta


def com_contagens(erro: Exception, resultado: object) -> Exception:
    """Prende no erro o que a rodada já tinha feito, para a linha da rodada que falhou sair com as contagens."""
    erro.resultado_da_rodada = resultado  # type: ignore[attr-defined]
    return erro


def _pelo_ambiente() -> Callable[[dict], Any] | None:
    """O pedido à função do banco da captação, pelo boto3, com o nome da variável CARGA_FUNCAO_BANCO. Sem ela não há registro."""
    funcao = os.environ.get("CARGA_FUNCAO_BANCO", "")
    if not funcao:
        return None
    import boto3  # só existe na nuvem e na imagem

    cliente = boto3.client("lambda")

    def pedir(pedido: dict) -> Any:
        resposta = cliente.invoke(FunctionName=funcao, InvocationType="RequestResponse", Payload=json.dumps(pedido).encode("utf-8"))
        dado = json.loads(resposta["Payload"].read())
        if resposta.get("FunctionError") or not isinstance(dado, dict) or not dado.get("ok"):
            raise RuntimeError(str((dado.get("erro") or dado.get("errorMessage")) if isinstance(dado, dict) else dado)[:300])
        return dado["resultado"]
    return pedir


def _registrar(pedir: Callable[[dict], Any] | None, pedido: dict) -> None:
    """Uma gravação do registro. As duas operações podem repetir: abrir não duplica o run_id, e fechar regrava o mesmo valor."""
    if pedir is None:
        return
    maior = _maior_tentativa
    try:
        tentar(lambda: pedir(pedido), pedido["op"])
    except Exception as erro:  # noqa: BLE001 - o registro nunca derruba a rodada
        print(json.dumps({"registro_da_rodada": "falhou", "op": pedido["op"], "programa": pedido.get("programa"), "run_id": pedido["run_id"],
                          "erro": f"{type(erro).__name__}: {erro}"[:300]}, ensure_ascii=False), file=sys.stderr, flush=True)
    finally:
        _repor(maior)  # a repetição do próprio registro não é da rodada


def _repor(maior: int) -> None:
    global _maior_tentativa
    _maior_tentativa = maior


def _contagens(contar: Callable[[Any], tuple[int | None, int | None]], resultado: object) -> dict:
    try:
        lidas, gravadas = contar(resultado) if resultado is not None else (None, None)
    except Exception as erro:  # noqa: BLE001 - um resultado de outra forma fica sem contagem, e a rodada segue
        print(f"[rodada] as contagens nao sairam: {type(erro).__name__}: {erro}", file=sys.stderr, flush=True)
        lidas, gravadas = None, None
    return {"lidas": lidas, "gravadas": gravadas}


def rodar(programa: str, corpo: Callable[[], Any], contar: Callable[[Any], tuple[int | None, int | None]],
          banco: Callable[[], Callable[[dict], Any] | None] = _pelo_ambiente,
          restante_ms: Callable[[], float] | None = None) -> Any:
    """Uma rodada do programa, com a linha dela no banco da captação. Devolve o que o corpo devolveu, ou levanta o erro dele. TentaMaisTarde não sobe."""
    global _restante_ms
    _repor(1)
    _restante_ms = restante_ms
    print(json.dumps({"rodada_aberta": programa}, ensure_ascii=False), flush=True)
    run_id = uuid.uuid4().hex
    try:
        try:
            pedir = banco()
        except Exception as erro:  # noqa: BLE001 - sem o caminho do registro, a rodada segue sem a linha
            print(f"[rodada] sem registro: {type(erro).__name__}: {erro}", file=sys.stderr, flush=True)
            pedir = None
        _registrar(pedir, {"op": OP_ABRIR, "programa": programa, "run_id": run_id})
        try:
            resultado = corpo()
        except Exception as erro:
            _registrar(pedir, {"op": OP_FECHAR, "run_id": run_id, "estado": "falhou", "tentativas": _maior_tentativa,
                               "erro": f"{type(erro).__name__}: {erro}"[:TAMANHO_DO_ERRO],
                               **_contagens(contar, getattr(erro, "resultado_da_rodada", None))})
            if isinstance(erro, TentaMaisTarde):
                return erro.resposta
            raise
        _registrar(pedir, {"op": OP_FECHAR, "run_id": run_id, "estado": "ok", "tentativas": _maior_tentativa, "erro": None,
                           **_contagens(contar, resultado)})
        return resultado
    finally:
        _restante_ms = None


def registrada(programa: str | Callable[[object], str | None], contar: Callable[[Any], tuple[int | None, int | None]],
               banco: Callable[[], Callable[[dict], Any] | None] | None = None) -> Callable:
    """Põe o registro na entrada de uma função da nuvem. programa é o nome, ou a função que diz o nome pelo evento (None não registra)."""
    def envolve(handler: Callable) -> Callable:
        @functools.wraps(handler)
        def entrada(evento: object = None, contexto: object = None) -> Any:
            nome = programa(evento) if callable(programa) else programa
            if nome is None:
                return handler(evento, contexto)
            restante = getattr(contexto, "get_remaining_time_in_millis", None)
            return rodar(nome, lambda: handler(evento, contexto), contar, banco or _pelo_ambiente,
                         restante if callable(restante) else None)
        return entrada
    return envolve


def soma(resultado: Mapping, *campos: str) -> int:
    """A soma dos campos inteiros de um resultado. O campo que não veio conta zero."""
    return sum(int(resultado.get(campo) or 0) for campo in campos)


ESPACO_DO_GASTO, GASTO, CHAVE_DO_GASTO = "carga-mapa", "GastoNaChaveUSD", "anthropic"


CHAMADAS_POR_IDA, BYTES_POR_IDA = 100, 200_000       # o pedido sem espera aceita 256 KB. A linha tem uns 400 caracteres, e com o rastro até algumas dezenas de milhares
LETRAS_DO_RASTRO = 40_000          # de cada texto. O maior de hoje, a lista das compras de outros órgãos, tem perto de 25 mil
TEXTOS_NA_ESPERA = 500             # daí em diante a linha espera sem os textos, para não encher a memória de quem nunca grava
_chamadas: collections.deque[dict] = collections.deque(maxlen=5000)       # o que já foi pago e ainda não foi ao banco. O teto é para o programa que roda no Mac e nunca grava
_trava_das_chamadas = threading.Lock()


def _o_texto(conteudo: Any) -> str:
    """O texto de um campo da Messages API, que vem solto ou em blocos."""
    if isinstance(conteudo, str):
        return conteudo
    return "\n".join(b["text"] for b in conteudo or [] if isinstance(b, Mapping) and isinstance(b.get("text"), str))


def _resumo(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8", "replace")).hexdigest()[:16]


def _cortado(texto: str) -> str:
    return texto if len(texto) <= LETRAS_DO_RASTRO else f"{texto[:LETRAS_DO_RASTRO]}\n[cortado: eram {len(texto)} letras]"


_de_quem: tuple[str, str | None] | None = None      # (a parte do sistema, a compra) do pedido que esta cópia da função atende agora
_do_rastro = threading.local()     # o que a chamada deste fio já disse. anotar_gasto_da_chave o junta à linha dela, no mesmo fio, e limpa


def atende_agora(passo: str = "", documento: str | None = None) -> None:
    """Quem atende o pedido diz de quem ele é antes de perguntar, e chama sem nada no fim. A pergunta que termina depois da página é gravada com o pedido seguinte, e sem isto levaria o nome e a compra dele."""
    global _de_quem
    _de_quem = (passo, documento) if passo else None


def rastro_do_que_recebeu(pedido: Mapping[str, Any]) -> None:
    """O que a IA recebeu, para quem confere depois (02/01/2027, passo 3 dos nove passos). Quem chama o modelo passa aqui, logo antes, o corpo que vai para a rede, já sem CPF.
    Fica o modelo pedido, a versão da instrução (o resumo do texto dela, que está no código), o resumo do que foi perguntado e a pergunta com a lista, letra por letra.
    Nunca levanta: sem o rastro, a chamada e a linha do custo seguem iguais."""
    _do_rastro.agora, _do_rastro.de_quem = {}, _de_quem
    try:
        recebeu = "\n\n".join(_o_texto(m.get("content")) for m in pedido.get("messages") or [])
        _do_rastro.agora = {"modelo": str(pedido.get("model") or ""), "instrucao": _resumo(_o_texto(pedido.get("system"))), "pergunta": _resumo(recebeu), "recebeu": _cortado(recebeu)}
    except Exception:  # noqa: BLE001
        pass


def rastro_do_que_respondeu(dado: Mapping[str, Any]) -> None:
    """A resposta, logo depois que ela chega. A chamada que falhou não passa aqui, e fica sem ela. Também nunca levanta."""
    try:
        if _do_rastro.agora:
            _do_rastro.agora["respondeu"] = _cortado(_o_texto(dado.get("content")))
    except Exception:  # noqa: BLE001
        pass


def _sem_textos(linha: dict) -> dict:
    return {**linha, "rastro": {k: v for k, v in linha["rastro"].items() if k in ("instrucao", "pergunta")}} if linha.get("rastro") else linha


def _em_idas(linhas: list[dict]) -> list[list[dict]]:
    """As linhas em grupos que cabem num pedido. As respostas à mesma pergunta levam o texto dela uma vez só, na primeira: as outras levam o resumo."""
    idas, peso, ja = [], 0, set()
    for linha in linhas:
        do_rastro = linha.get("rastro") or {}
        if do_rastro.get("recebeu") and do_rastro["pergunta"] in ja:
            linha = {**linha, "rastro": {k: v for k, v in do_rastro.items() if k != "recebeu"}}
        ja.add(do_rastro.get("pergunta"))
        bytes_dela = len(json.dumps(linha))
        if bytes_dela > BYTES_POR_IDA:
            linha = _sem_textos(linha)
            bytes_dela = len(json.dumps(linha))
        if not idas or len(idas[-1]) >= CHAMADAS_POR_IDA or peso + bytes_dela > BYTES_POR_IDA:
            idas.append([])
            peso = 0
        idas[-1].append(linha)
        peso += bytes_dela
    return idas


def anotar_gasto_da_chave(usd: float, quem: str, chamada: Mapping[str, Any] | None) -> None:
    """O ponto único por onde passa toda chamada paga na chave da Anthropic (tests/test_toda_chamada_paga_e_anotada.py). Está aqui porque este arquivo entra em todos os pacotes
    e na imagem dos leitores. Faz duas coisas:
    1- uma linha no registro da função, que a própria AWS transforma em métrica (Embedded Metric Format). Quem soma e avisa do crédito é contato/gasto_da_chave.py. Fora da nuvem não escreve;
    2- a linha da tabela chamada_de_ia, que a tela Custo de IA lê. `chamada` traz tarefa, tipo, modelo, uso (os tokens) e inicio, e na que falhou também estado e erro. O que a IA recebeu e respondeu entra
    junto, e o modelo da linha é o que foi pedido à rede, e não o nome que quem chama escreve. Ela espera aqui, e quem atendeu o pedido chama gravar_chamadas no fim. É None só em quem guarda o custo em outro banco, com o motivo escrito no teste."""
    if usd > 0 and os.environ.get("AWS_EXECUTION_ENV"):
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": ESPACO_DO_GASTO, "Dimensions": [["chave"]],
                                                                                                "Metrics": [{"Name": GASTO, "Unit": "None"}]}]},
                          "chave": CHAVE_DO_GASTO, GASTO: usd, "quem": quem}), flush=True)
    if chamada is not None:
        linha = {"custo": float(usd), "lote": False, "itens": 0 if chamada.get("estado") == "falhou" else 1, "novo_run_id": uuid.uuid4().hex, **chamada}
        if do_rastro := getattr(_do_rastro, "agora", None):
            _do_rastro.agora = {}
            if _do_rastro.de_quem:
                linha = {**linha, "passo": _do_rastro.de_quem[0], "documento": _do_rastro.de_quem[1]}
            linha = {**linha, "modelo": do_rastro.get("modelo") or linha["modelo"], "rastro": {k: v for k, v in do_rastro.items() if k != "modelo"}}
        with _trava_das_chamadas:
            _chamadas.append(linha if len(_chamadas) < TEXTOS_NA_ESPERA else _sem_textos(linha))


def gravar_chamadas(enviar: Callable[[dict], Any], passo: str, documento: str | None = None) -> int:
    """Manda ao banco, numa ida só quando cabe, o que anotar_gasto_da_chave juntou. `enviar` recebe o pedido da operação chamadas_de_ia.gravar_varias, e `passo` é a parte do sistema que pediu.
    O número de cada linha nasce na anotação, e por isso mandar de novo não soma duas vezes. A falha nunca derruba quem pediu: as linhas voltam para a espera e vão no próximo pedido."""
    with _trava_das_chamadas:
        linhas = [{"passo": passo, "documento": documento, **l} for l in _chamadas]
        _chamadas.clear()
    foram, idas = 0, _em_idas(linhas)
    for i, ida in enumerate(idas):
        try:
            enviar({"op": "chamadas_de_ia.gravar_varias", "linhas": ida})
        except Exception as erro:  # noqa: BLE001 - o texto pago não se perde porque a linha do custo não entrou
            with _trava_das_chamadas:
                _chamadas.extendleft(reversed([l for resto in idas[i:] for l in resto]))
            print(json.dumps({"custo_sem_registro": len(linhas) - foram, "passo": passo, "motivo": type(erro).__name__}), flush=True)
            break
        foram += len(ida)
    return foram
