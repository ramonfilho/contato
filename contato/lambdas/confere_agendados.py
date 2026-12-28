"""A Lambda carga-mapa-confere-agendados: a conferência diária dos programas agendados, FORA da rede privada (Decisão 231, 24/12/2026).

Entrada: o relógio das 12:10 chama com {}. O disparo à mão é o mesmo, e aceita {"agora": "2026-12-26T12:10:00-03:00"} para simular outra hora: a
conferência olha só as rodadas até ela, e o assunto do e-mail começa com PROVA.
O que acontece: a lista dos programas vem no pacote (contato/agendados.py). Para cada um, esta função busca as rodadas:
1- no registro de rodada do banco da captação, pela consulta.ler da função dele, quando o programa grava rodada;
2- na métrica da AWS (chamadas e erros da função), quando ele não grava;
3- na lista de execuções do Airflow sem servidor, quando ele é um fluxo.
A AWS diz também quando cada relógio nasceu e se ele está ligado. contato/agendados.py dá o veredito e escreve o e-mail.
A permissão da AWS alcança a função do banco da captação inteira, e ela também tem operações de gravar. Daqui só sai a consulta.ler, que roda
numa transação só de leitura: so_de_leitura recusa qualquer outra antes de o pedido sair.
Uma leitura que falha não derruba as outras: os programas dela saem no e-mail como sem conferir.
Saída: um e-mail só pelo tópico do alerta, quando há o que avisar, e uma linha de log com a situação de cada programa. Nada é gravado em banco
nenhum. O erro que impede a conferência inteira sobe, e o alarme desta função avisa.
Como se prova: tests/test_confere_agendados.py.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import os
import re
import sys
from collections.abc import Callable, Iterator
from typing import Any

from carga_mapa import rodada
from contato import agendados, dados_do_teste, db, gasto_da_chave, nuvem
from contato.agendados import Relogio, Rodada
from contato.guarda import sem_senha
from contato.lambdas import EventoInvalido, ok
from contato.nova_tentativa import registro_na_captacao

VARIAVEL_DO_TOPICO = "CONTATO_TOPICO_DO_ALERTA"
INSTANCIA = "compras"
VARIAVEL_DO_PILOTO = "CONTATO_FUNCAO_DO_BANCO_DO_PILOTO"      # a função do banco do sistema de compras. Sem ela a parte do dia não roda
LEITURA = "consulta.ler"
TABELA = "historico_de_execucao_dos_programas_com_custo_e_erro"
ULTIMAS = 400                 # rodadas lidas de cada programa: cabem nas 500 linhas da consulta.ler
DIAS_DA_METRICA = 14          # quanto para trás se procura a última rodada certa do programa que não grava rodada
_PROGRAMA = re.compile(r"[\w .-]+")
_ESTADO_DO_FLUXO = {"SUCCESS": "ok", "FAILED": "falhou", "TIMEOUT": "falhou", "STOPPED": "falhou"}


def _cliente(servico: str, tentativas: int = 3) -> Any:
    """O cliente do boto3 de um serviço. As leituras são tentadas até 3 vezes pelo próprio boto3, e o e-mail uma vez só, para não sair dois."""
    import boto3  # só existe na nuvem
    from botocore.config import Config

    return boto3.client(servico, config=Config(connect_timeout=nuvem.TEMPO_CONEXAO_S, read_timeout=nuvem.TEMPO_LEITURA_S,
                                               retries={"total_max_attempts": tentativas, "mode": "standard"}))


def so_de_leitura(pedir: Callable[[dict], Any]) -> Callable[[dict], Any]:
    """O mesmo caminho até a função do banco da captação, que recusa toda operação que não seja a de leitura."""
    def pedir_a_leitura(pedido: dict) -> Any:
        if pedido.get("op") != LEITURA:
            raise PermissionError(f"a conferencia so pede {LEITURA}, e nao {pedido.get('op')!r}")
        return pedir(pedido)
    return pedir_a_leitura


class Leituras:
    """O que a conferência lê da nuvem. `cliente` dá o cliente do boto3 de um serviço, e `pedir` chama a função do banco da captação."""

    def __init__(self, cliente: Callable[[str], Any], pedir: Callable[[dict], Any]):
        self.cliente, self.pedir = functools.cache(cliente), so_de_leitura(pedir)
        self.relogios = functools.cache(self._relogios)
        self.fluxos = functools.cache(self._fluxos)
        self._caidas: dict[str, Exception] = {}

    def _ler(self, servico: str, chamar: Callable[[], Any]) -> Any:
        """Uma leitura. O serviço que falhou uma vez, já com as novas tentativas, não é chamado de novo nesta conferência: esperar por ele em
        cada programa passaria do tempo da função. Os programas que dependem dele saem como sem conferir."""
        if servico in self._caidas:
            raise self._caidas[servico]
        try:
            return chamar()
        except Exception as erro:
            self._caidas[servico] = erro
            raise

    def _tudo(self, servico: str, operacao: str, campo: str, **pedido: Any) -> Iterator[dict]:
        """Todos os itens de uma listagem da AWS, página por página."""
        while True:
            pagina = self._ler(servico, lambda: getattr(self.cliente(servico), operacao)(**pedido))
            yield from pagina.get(campo, [])
            if not pagina.get("NextToken"):
                return
            pedido["NextToken"] = pagina["NextToken"]

    def _relogios(self) -> dict[str, Relogio]:
        """Quando cada relógio nasceu e se está ligado, pelo nome."""
        return {r["Name"]: Relogio(r["CreationDate"], r["State"] == "ENABLED") for r in self._tudo("scheduler", "list_schedules", "Schedules")}

    def _fluxos(self) -> dict[str, dict]:
        return {f["Name"]: f for f in self._tudo("mwaa-serverless", "list_workflows", "Workflows")}

    def estado(self, a: dict) -> Relogio | None:
        """O estado do relógio do programa na nuvem, ou None quando ele não existe lá."""
        if "chama" in a:
            fluxo = self.fluxos().get(a["nome"])
            relogio = fluxo and Relogio(fluxo["CreatedAt"], fluxo["WorkflowStatus"] == "READY")
        else:
            relogio = self.relogios().get(a["nome"])
        if relogio and agendados.NOMES_NOVOS.intersection(agendados.programas_que_julgam(a)):
            propria = self.relogios().get(agendados.PROPRIA)   # antes de esta conferência nascer, a rodada dele foi gravada com outro nome
            return relogio._replace(nasceu=max(relogio.nasceu, propria.nasceu)) if propria else relogio
        return relogio

    def do_fluxo(self, nome: str) -> list[Rodada]:
        """As execuções de um fluxo. A AWS as devolve por versão do fluxo, fora da ordem do tempo, e por isso vêm todas."""
        fluxo = self.fluxos().get(nome)
        execucoes = self._tudo("mwaa-serverless", "list_workflow_runs", "WorkflowRuns", WorkflowArn=fluxo["WorkflowArn"]) if fluxo else ()
        return [Rodada(e.get("StartedAt") or e["CreatedOn"], _ESTADO_DO_FLUXO.get(e["Status"], "rodando"))
                for e in (execucao["RunDetailSummary"] for execucao in execucoes)]

    def do_registro(self, programa: str) -> list[Rodada]:
        """As últimas rodadas do programa e a última que terminou certa, que pode ser mais velha."""
        if not _PROGRAMA.fullmatch(programa):
            raise ValueError(f"nome de programa fora da regra: {programa!r}")
        do_programa = f"SELECT id, inicio, estado FROM {TABELA} WHERE job = '{programa}'"
        sql = (f"WITH ultimas AS ({do_programa} ORDER BY id DESC LIMIT {ULTIMAS}), certa AS ({do_programa} AND estado = 'ok' ORDER BY id DESC LIMIT 1) "
               "SELECT inicio, estado FROM ultimas UNION SELECT inicio, estado FROM certa")
        resposta = self._ler("banco da captação", lambda: rodada.tentar(lambda: self.pedir({"op": LEITURA, "sql": sql}), LEITURA))
        return [Rodada(dt.datetime.fromisoformat(inicio), estado, programa) for inicio, estado in resposta["linhas"]]

    def da_metrica(self, funcao: str, desde: dt.datetime, agora: dt.datetime) -> list[Rodada]:
        """Uma rodada por janela de 5 minutos em que a função foi chamada, certa quando alguma chamada dela terminou sem erro. A AWS guarda as
        janelas de 5 minutos por 63 dias, e o programa mais raro que isso é lido por hora."""
        desde = min(desde - agendados.MARGEM, agora - dt.timedelta(days=DIAS_DA_METRICA))
        minutos = agendados.JANELA_DA_METRICA.seconds // 60 if agora - desde < dt.timedelta(days=60) else 60
        desde = desde.replace(minute=desde.minute // minutos * minutos, second=0, microsecond=0)
        consultas = [{"Id": nome.lower(), "MetricStat": {"Metric": {"Namespace": "AWS/Lambda", "MetricName": nome, "Dimensions": [
            {"Name": "FunctionName", "Value": funcao}]}, "Period": 60 * minutos, "Stat": "Sum"}} for nome in ("Invocations", "Errors")]
        somas: dict[str, dict[dt.datetime, float]] = {"invocations": {}, "errors": {}}
        for serie in self._tudo("cloudwatch", "get_metric_data", "MetricDataResults", MetricDataQueries=consultas, StartTime=desde, EndTime=agora):
            somas[serie["Id"]].update(zip(serie["Timestamps"], serie["Values"]))
        return [Rodada(hora, "ok" if chamadas > somas["errors"].get(hora, 0) else "falhou")
                for hora, chamadas in somas["invocations"].items() if chamadas]


def rodadas_de(a: dict, leituras: Leituras, agora: dt.datetime) -> list[Rodada]:
    """As rodadas que contam para um programa."""
    julgam = agendados.programas_que_julgam(a)
    achadas = [r for programa in julgam for r in leituras.do_registro(programa)]
    if "chama" in a:
        # O fluxo que não espera o contêiner termina certo assim que o contêiner sobe. O fim de verdade é a linha do programa no registro.
        achadas += [r._replace(estado="rodando") if julgam and r.estado == "ok" else r for r in leituras.do_fluxo(a["nome"])]
    elif not julgam:
        achadas = leituras.da_metrica(a["funcao"], agendados.janela(a, agora)[1] or agora, agora)
    return achadas


def conferir(lista: list[dict], leituras: Leituras, agora: dt.datetime) -> tuple[list[tuple[dict, agendados.Veredito]], list[dict]]:
    """O veredito de cada programa, e os que não deu para conferir."""
    vereditos, sem_conferir = [], []
    for a in lista:
        try:
            vereditos.append((a, agendados.julgar(a, rodadas_de(a, leituras, agora), leituras.estado(a), agora)))
        except Exception as erro:  # noqa: BLE001 - uma leitura que falha não pode esconder os outros programas
            print(f"[confere-agendados] {a['nome']}: {type(erro).__name__}: {sem_senha(str(erro))[:300]}", file=sys.stderr, flush=True)
            sem_conferir.append(a)
    return vereditos, sem_conferir


def _agora(evento: object) -> tuple[dt.datetime, bool]:
    """A hora da conferência, e se ela é simulada."""
    if evento in (None, {}):
        return dt.datetime.now(db.FUSO), False
    if not isinstance(evento, dict) or set(evento) != {"agora"}:
        raise EventoInvalido("a conferencia recebe um evento vazio, ou so o campo agora")
    hora = dt.datetime.fromisoformat(evento["agora"])
    if hora.tzinfo is None:
        raise EventoInvalido("o campo agora precisa do fuso, como em 2026-12-26T12:10:00-03:00")
    return hora, True


def do_dia_do_piloto(funcao: str, publicar: Callable[[str, str], Any], invocar: Callable[..., Any] | None = None) -> dict:
    """O que o sistema de compras precisa uma vez por dia: tirar do registro de acesso o que passou de 6 meses e avisar, sete dias antes, que as contas de um teste sem
    contrato podem sair. Nada sai aqui: só na página Dados do teste, com a confirmação. O e-mail vai antes da anotação, e assim a falha no meio repete o aviso no
    dia seguinte em vez de o perder. O erro sobe, e o alarme desta função avisa."""
    def pedir(op: str, **argumentos: Any) -> Any:
        r = (invocar or nuvem.invocar)(funcao, {"op": op, **argumentos})
        if not isinstance(r, dict) or r.get("ok") is not True:
            raise RuntimeError(f"{op} falhou: {sem_senha(str(r.get('erro') if isinstance(r, dict) else r))[:200]}")
        return r["resultado"]
    dia = pedir("teste.do_dia")
    for e in dia["avisar"]:
        saiu = publicar(*dados_do_teste.aviso(e))
        if not isinstance(saiu, dict) or not saiu.get("MessageId"):
            raise RuntimeError("o servico de e-mail nao devolveu o numero do aviso, e ele nao foi anotado")
        pedir("teste.avisado", prefeitura_id=e["prefeitura_id"], terminou_em=e["terminou_em"], codigo=e["codigo"], mensagem=saiu["MessageId"])
    return {"sairam_do_registro": dia["sairam_do_registro"], "avisos_do_teste": len(dia["avisar"])}


def _conferir_o_gasto() -> dict:
    """O crédito da chave da Anthropic (contato/gasto_da_chave.py). O erro sobe, e o alarme desta função avisa."""
    r = gasto_da_chave.conferir(_cliente, os.environ[VARIAVEL_DO_TOPICO], os.environ[gasto_da_chave.VARIAVEL_DO_PARAMETRO],
                                os.environ[gasto_da_chave.VARIAVEL_DO_GRUPO], dt.datetime.now(db.FUSO))
    print(json.dumps({"gasto_da_chave": r}), flush=True)
    return r


def handler(evento: object = None, contexto: object = None) -> dict:
    os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
    agora, prova = _agora(evento)
    pedir = registro_na_captacao(INSTANCIA)
    if pedir is None:
        raise RuntimeError("a conferencia so roda na nuvem")
    leituras = Leituras(_cliente, pedir)
    vereditos, sem_conferir = conferir(agendados.lista(), leituras, agora)
    mensagem = agendados.email(vereditos, sem_conferir, agora, prova=prova)
    if mensagem:
        # O erro daqui sobe, e o alarme desta função avisa.
        _cliente("sns", tentativas=1).publish(TopicArn=os.environ[VARIAVEL_DO_TOPICO], Subject=mensagem[0], Message=mensagem[1])
    piloto = None
    if os.environ.get(VARIAVEL_DO_PILOTO) and not prova:
        piloto = do_dia_do_piloto(os.environ[VARIAVEL_DO_PILOTO], lambda assunto, corpo: _cliente("sns", tentativas=1).publish(
            TopicArn=os.environ[VARIAVEL_DO_TOPICO], Subject=assunto, Message=corpo))
    situacoes = {a["nome"]: v.situacao for a, v in vereditos} | {a["nome"]: "sem_conferir" for a in sem_conferir}
    resultado = {"agora": agora.isoformat(timespec="seconds"), "programas": len(situacoes), "email": mensagem[0] if mensagem else None, **({"piloto": piloto} if piloto else {}),
                 "situacoes": situacoes}
    print(json.dumps({"confere_agendados": resultado}, ensure_ascii=False), flush=True)
    if not prova and os.environ.get(gasto_da_chave.VARIAVEL_DO_PARAMETRO):
        resultado["gasto_da_chave"] = _conferir_o_gasto()
    return ok("conferir", {**resultado, "corpo": mensagem[1] if mensagem else None})
