"""A espera quando a API da Anthropic recusa a pergunta: um lugar só para todas as partes com IA (01/01/2027).

Para que serve: a API recusa com 429 quando a conta passa do limite por minuto ou cresce depressa demais, e com 529 quando o serviço está cheio. As duas passam sozinhas. Antes, a parte
desistia na hora, e a tela ficava com a sugestão do programa. Ramon: "Um aviso de tente novamente é inaceitável".
Entrada: a pergunta a fazer, o modelo, quanto tempo a parte tem ao todo e quanto dele pode ser gasto esperando.
Processamento (https://platform.claude.com/docs/en/api/errors e /rate-limits, lidas em 01/01/2027):
1- Passa sozinho o que a documentação diz que passa: 408, 409, 429 e 500 em diante, e a conexão que caiu. O cabeçalho x-should-retry manda mais do que o número. O teto de gasto do mês também
   vem como 429, não passa esperando e não se repete.
2- A espera é a que o cabeçalho retry-after pede, inteira, porque "earlier retries might fail". Sem ele, vai de 0,5 a 8 segundos, dobrando, como a biblioteca oficial faz.
3- Cada pergunta soma uma diferença sorteada, para as pessoas recusadas juntas não voltarem juntas.
4- Enquanto corre a espera que a API pediu, nenhuma outra pergunta desta cópia vai ao mesmo modelo: ela espera também, ou desiste na hora, sem gastar a chamada. Sem o retry-after,
   quem fecha a porta do modelo são SEGUIDAS recusas sem nenhuma resposta no meio: 5 segundos, depois 10, 20 e 40, até ele responder.
5- Se a espera não cabe no tempo da parte, quem chamou recebe Cheia, com os segundos que faltam. A nuvem congela a cópia quando a página sai, e por isso quem continua tentando é a página:
   ela lê os segundos no cabeçalho CABECALHO e pede de novo sozinha. Recusada outra vez, ela espera o dobro, de 5 até 40 segundos (voltaDaIa, no tela.js), e nunca menos do que a API pediu.
Saída: a resposta, e em Conta o que aconteceu: tentativas, recusas, segundos esperados e os limites da conta que a API disse. `registrar` escreve isso no registro da função.
Quem usa: contato/juiz_da_base_de_leitura.py (item, verba, plano, motivo, compras parecidas e preços) e contato/redator.py com contato/lambdas/redator.py (documentos).
Como se prova: tests/test_espera_da_ia.py."""
from __future__ import annotations

import contextlib
import json
import math
import os
import random
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

RECUA_DE_S, RECUA_ATE_S = 0.5, 8.0                  # sem o retry-after, a espera dobra de um até o outro
SORTEIO, SORTEIO_DE_S, SORTEIO_ATE_S = 0.25, 0.25, 5.0      # a diferença entre as pessoas vai até um quarto da espera, nunca menos do que um quarto de segundo nem mais do que 5
SEGUIDAS, FECHA_POR_S = 6, (5.0, 10.0, 20.0, 40.0)     # sem o retry-after: as recusas seguidas que fecham a porta do modelo, e por quanto tempo, a cada vez que ela abre e ele ainda recusa
COM_A_PESSOA_S = 1.0                                # quanto cada pergunta pode esperar quando a pessoa está olhando a página vazia
RESPONDE_EM_S = 1.0                                 # com menos do que isto depois da espera, a resposta não chegaria, e a parte desiste logo
CABECALHO = "x-volte-em"                            # na resposta da tela: em quantos segundos a página pede de novo
LIMITES = ("requests", "tokens", "input-tokens", "output-tokens")

_livre_em: dict[str, float] = {}      # {modelo: a hora em que a porta dele abre}. Hora do relógio de parede, porque a nuvem congela a cópia entre um pedido e outro
_volta_em: dict[str, float] = {}      # {modelo: a hora em que vale a pena pedir de novo}, de quem desistiu
_recuo: dict[str, tuple[int, int]] = {}      # {modelo: (recusas seguidas sem o retry-after, vezes que elas fecharam a porta)}
_trava = threading.Lock()
_teto_s: float | None = None          # com a pessoa esperando, quanto cada pergunta deste pedido pode esperar
_pagina = threading.local()


class Passageira(Exception):
    """Uma recusa ou uma queda que passa sozinha. `pedida` é o retry-after, em segundos, e None quando ele não veio. `repete` é falso quando
    a pergunta já foi lida e paga: quem chamou desiste, e só a página pede outra vez."""

    def __init__(self, motivo: str, tipo: str, pedida: float | None = None, repete: bool = True):
        super().__init__(motivo)
        self.tipo, self.pedida, self.repete = tipo, pedida, repete


class Cheia(Exception):
    """A espera não cabe no tempo da parte. `volte_em` diz em quantos segundos vale a pena pedir de novo."""

    def __init__(self, motivo: str, volte_em: float):
        super().__init__(motivo)
        self.volte_em = volte_em


@dataclass
class Conta:
    """O que aconteceu numa pergunta, para o registro."""
    tentativas: int = 0
    recusas: list[str] = field(default_factory=list)      # "429", "529", "conexao"
    esperou_s: float = 0.0
    limites: dict[str, list[int | None]] = field(default_factory=dict)

    def ler(self, cabecalhos: Any) -> None:
        self.limites = limites(cabecalhos) or self.limites


def passa_sozinha(status: int, cabecalhos: Mapping[str, str] | None, dito: Mapping[str, Any] | None) -> bool:
    from contato import gasto_da_chave  # só aqui: a partida da tela não paga a importação
    if gasto_da_chave.motivo_da_chave(status, dito):      # sem crédito, no teto do mês ou com a chave recusada
        return False
    manda = str((cabecalhos or {}).get("x-should-retry") or "").lower()
    return manda == "true" if manda in ("true", "false") else status in (408, 409, 429) or status >= 500


def pedida(cabecalhos: Mapping[str, str] | None) -> float | None:
    try:
        segundos = float((cabecalhos or {}).get("retry-after") or "")
    except ValueError:
        return None
    return segundos if math.isfinite(segundos) and segundos >= 0 else None


def pausa(a_pedida: float | None, vez: int) -> float:
    """Quanto esperar depois da recusa de número `vez`: nunca menos do que a API pediu."""
    base = a_pedida or min(RECUA_ATE_S, RECUA_DE_S * 2 ** min(vez - 1, 10))      # o zero não diz quanto esperar
    return base + random.uniform(0, min(SORTEIO_ATE_S, max(SORTEIO_DE_S, base * SORTEIO)))


def limites(cabecalhos: Any) -> dict[str, list[int | None]]:
    """{"input-tokens": [o limite por minuto, quanto resta], ...} dos cabeçalhos anthropic-ratelimit. É por ele que o nível da conta aparece no nosso registro."""
    def numero(nome: str) -> int | None:
        dito = str((cabecalhos or {}).get(nome) or "")
        return int(dito) if dito.isdigit() else None
    lidos = {qual: [numero(f"anthropic-ratelimit-{qual}-limit"), numero(f"anthropic-ratelimit-{qual}-remaining")] for qual in LIMITES}
    return {qual: par for qual, par in lidos.items() if par != [None, None]}


def _falta(quando: dict[str, float], modelo: str) -> float:
    return max(0.0, quando.get(modelo, 0.0) - time.time())


def _recusou(modelo: str, a_pedida: float | None, saiu: float) -> None:
    """Fecha a porta do modelo pelo tempo pedido ou, sem ele, depois de SEGUIDAS recusas. A pergunta que `saiu` antes de a porta fechar não conta outra vez."""
    with _trava:
        if not a_pedida:
            if saiu < _livre_em.get(modelo, 0.0):
                return
            seguidas, vezes = _recuo.get(modelo, (0, 0))
            fecha = seguidas + 1 >= SEGUIDAS
            _recuo[modelo] = (seguidas + 1, vezes + fecha)
            if not fecha:
                return
            a_pedida = FECHA_POR_S[min(vezes, len(FECHA_POR_S) - 1)]
        _livre_em[modelo] = max(_livre_em.get(modelo, 0.0), time.time() + a_pedida)


@contextlib.contextmanager
def a_pessoa_espera(sim: bool = True) -> Iterator[None]:
    """As perguntas feitas aqui dentro quase não esperam: a página mostra o que já sabe e continua sozinha. Uma cópia atende um pedido por vez, e por isso o teto é um só (como em contato/nuvem.py)."""
    global _teto_s
    _teto_s = COM_A_PESSOA_S if sim else None
    try:
        yield
    finally:
        _teto_s = None


def insistir(perguntar: Callable[[float], Any], *, modelo: str, tempo_s: float, espera_s: float | None = None, conta: Conta | None = None) -> Any:
    """A resposta de `perguntar(segundos que ela tem)`, com as recusas que passam sozinhas esperadas aqui. `tempo_s` é o tempo da parte inteira, e `espera_s`, quanto dele pode ser espera
    (sem ele, todo). `perguntar` levanta Passageira no que passa sozinho, e qualquer outro erro sobe como veio."""
    conta, fim, motivo = conta or Conta(), time.monotonic() + tempo_s, "a API pediu para esperar"
    repete, pode = True, min(x for x in (tempo_s, espera_s, _teto_s) if x is not None)
    while True:
        fechada = _falta(_livre_em, modelo)
        if fechada:
            quanto = pausa(fechada, 1)
        else:
            conta.tentativas += 1
            saiu = time.time()
            try:
                resposta = perguntar(tempo_s if conta.tentativas == 1 and not conta.esperou_s else max(0.1, fim - time.monotonic()))
                _recuo.pop(modelo, None)
                return resposta
            except Passageira as recusa:
                conta.recusas.append(recusa.tipo)
                motivo, quanto, repete = str(recusa), pausa(recusa.pedida, len(conta.recusas)), recusa.repete
                _recusou(modelo, recusa.pedida, saiu)
                if fechada := _falta(_livre_em, modelo):
                    quanto = max(quanto, pausa(fechada, 1))
        if not repete or conta.esperou_s + quanto > pode or time.monotonic() + quanto + RESPONDE_EM_S > fim:
            volte_em = max(quanto, FECHA_POR_S[0])
            _volta_em[modelo] = time.time() + volte_em
            raise Cheia(f"{motivo} (tentativas: {conta.tentativas}, esperou {conta.esperou_s:.1f} s)", volte_em)
        time.sleep(quanto)
        conta.esperou_s += quanto


def falta_para_voltar() -> float:
    """Em quantos segundos vale a pena pedir de novo a quem desistiu nesta cópia, e zero quando ninguém desistiu."""
    return max([0.0, *(_falta(_volta_em, m) for m in list(_volta_em))])


# ---------- o recado para a página ----------

def avisar_a_pagina(segundos: float | None) -> None:
    """A resposta deste pedido sai sem o que a IA diria, e a página volta a pedir sozinha daqui a `segundos`."""
    if segundos:
        _pagina.volte_em = max(getattr(_pagina, "volte_em", 0), math.ceil(segundos))


def com_o_recado(atender: Callable[[], dict]) -> dict:
    """A resposta de `atender`, com o CABECALHO quando alguma parte dela avisou."""
    _pagina.volte_em = 0
    resposta = atender()
    if _pagina.volte_em:
        resposta["headers"] = {**resposta["headers"], CABECALHO: str(_pagina.volte_em)}
    return resposta


# ---------- o registro ----------

def registrar(tarefa: str, modelo: str, conta: Conta, falhou: bool = False) -> None:
    """Uma linha por pergunta no registro da função. Nunca o texto da pergunta. Fora da nuvem não escreve."""
    if os.environ.get("AWS_EXECUTION_ENV"):
        print(json.dumps({"evento": "pergunta-a-ia", "tarefa": tarefa, "modelo": modelo, "tentativas": conta.tentativas, "recusas": conta.recusas, "esperou_s": round(conta.esperou_s, 1),
                          "limites": conta.limites, **({"falhou": True} if falhou else {})}), flush=True)


def esquecer() -> None:
    """Para os testes: nenhum herda a espera de outro."""
    _livre_em.clear()
    _recuo.clear()
    _volta_em.clear()
