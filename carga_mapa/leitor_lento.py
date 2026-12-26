"""O leitor lento dos contratos antigos do PNCP: de 01/01/2022 até a véspera da janela do leitor de todo dia (14/12/2026).

Por que existe: o leitor de 15 minutos (laco.py) confere a lista de contratos dos últimos 365 dias. O contrato publicado
antes disso não está na base, mesmo quando ainda vale. Este leitor traz esses dias aos poucos, uma vez só, e para.

Entrada: o estado dele no armazém (estado/pncp_leitor_lento_contratos.json), com o primeiro dia (2022-01-01), o último
dia (a véspera do dia em que a janela de 365 dias começava na primeira rodada), o próximo dia a ler, o cursor da página
em que o dia parou, os dias que o Portal não entregou, a pausa entre pedidos e o descanso depois de recusa.
O que acontece, a cada rodada do relógio dele (uma por hora):
1- com a chave desligada (CARGA_LEITOR_LENTO diferente de 1), com o período terminado ou dentro do descanso, a rodada
   não pede nada ao Portal e diz isso no resumo.
2- antes de cada pedido o leitor pergunta se pode pedir (motivo_para_nao_pedir). Ele não pede nas horas paradas (das 6
   às 12 de Brasília, quando rodam o fluxo diário, a reserva e a conferência de prorrogação), não pede enquanto o leitor
   de 15 minutos ou o de hora em hora está lendo, nem a menos de 90 segundos da rodada seguinte de um deles (vez.py), e
   não pede enquanto a leitura diária das assinaturas tem uma linha "rodando" no histórico de execução do banco. Quando
   quem segura a vez é outro leitor da nuvem, ele espera 20 segundos e pergunta de novo, até o tempo da função acabar.
3- ele lê um dia por vez, do mais velho para o mais novo, pela mesma leitura do leitor de todo dia (laco.ler_novos), com
   500 contratos por página e um pedido só por página, sem nova tentativa. Cada lote vai para o arquivo bruto e para a
   tabela publicacao pelo mesmo caminho (laco._despachar_contratos), então o contrato antigo ganha a mesma busca dos
   produtos do catálogo. O dia lido ganha a linha dele no registro de leitura, com o total do Portal e o do banco.
4- recusa é o HTTP 403, o HTTP 429 ou a resposta 200 que não é JSON (a página de bloqueio ou de captcha), a mesma lista
   do prorrogacao.py. Na recusa que para a rodada, a pausa entre pedidos dobra (5, 10, 20, 40 e 60 segundos, sem cair
   sozinha) e, da segunda rodada recusada seguida em diante, o leitor pula rodadas: 1 rodada, depois 3, 7, 15 e no
   máximo 23. A queda de rede e o erro 5xx também param a rodada, sem mexer na pausa.
5- o dia que o Portal não entregou, por recusa, erro ou queda, sai da frente com o cursor dele, pela regra comum de
   carga_mapa/recusa_do_portal.py (25/12/2026). A rodada seguinte lê o dia novo, e ele volta no dia seguinte, depois de um
   dia que o Portal entregou. Recusado outra vez, ele entra na lista dos recusados, a rodada segue, e esta e a seguinte
   terminam com erro, porque o alarme da função pede 2 das últimas 3. Ele volta sozinho a cada 7 dias. Até 25/12/2026 toda
   rodada recomeçava no mesmo dia, e os de trás só seriam lidos quando o Portal entregasse aquele.
6- quando o próximo dia passa do último e nenhum recusado falta, o leitor grava terminou_em e nunca mais pede nada. O relógio dele continua
   chamando a função, que sai em milissegundos, até a variável leitor_lento_contratos_ligado do Terraform ir para false.
Saída: uma linha de JSON no log por rodada, com os dias lidos, os dias que faltam, as recusas, os contratos gravados, os
pedidos feitos, o dia e a página em que parou e o motivo da parada. A Lambda banco que recusa a gravação vira erro da
função, e a rodada aparece como erro na métrica dela. A recusa do Portal só vira erro quando um dia entra na lista dos recusados. Nas outras
a rodada fecha com sucesso, e o resumo diz o que ficou.

A dúvida da classificação do contrato que este leitor traz não vai para o modelo forte. O corte fica em
contato/classificacao_do_contrato.py (PRIMEIRO_DIA_DA_LEITURA_DIARIA), pela data de publicação do contrato.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from carga_mapa import armazem as arm
from carga_mapa import compra, evento, laco, pncp, publicacao, recusa_do_portal, rodada, vez

CHAVE_DO_ESTADO = "estado/pncp_leitor_lento_contratos.json"
PRIMEIRO_DIA = date(2022, 1, 1)
RECUSAS = (403, 429)  # a mesma lista do prorrogacao.py: o Portal recusou o robô ou mandou diminuir o ritmo
PAUSA_S = 5.0  # entre um pedido e o seguinte, acima dos 3 s do leitor de todo dia
PAUSA_MAXIMA_S = 60.0
DESCANSO_MAXIMO_H = 24
FOLGA_S = 90.0  # um pedido espera até 55 s pela resposta, e os 35 s a mais cobrem a conexão e o atraso do relógio
ESPERA_PELA_VEZ_S = 20.0
ESPERAS_MAXIMAS = 45  # 15 minutos, o tempo da função: a rodada local sem relógio da nuvem também para
MARGEM_MS = 90_000  # a função de 900 s para de pedir página 90 s antes do fim, como o robô de histórico
PAGINAS_POR_RODADA = 20
HORAS_PARADAS = (6, 12)  # hora de Brasília: da hora 6 até antes da hora 12 o leitor não pede
JOB_DAS_ASSINATURAS = "carga_pncp_assinatura"
HORAS_DE_UMA_LEITURA_DAS_ASSINATURAS = 3  # a linha "rodando" mais velha que isto é de uma rodada que morreu
RODADAS_DO_AVISO = 2  # o alarme da função só manda e-mail com 2 das últimas 3 rodadas com erro (terraform/leitor_lento.tf)
# Os outros leitores da nuvem que gravam a vez. O de 15 minutos é obrigatório: sem o registro dele o leitor lento não pede.
LEITORES_QUE_SEGURAM = {vez.LEITOR_DE_15_MINUTOS: True, laco.LEITOR_OUTRAS: False}
_ASSINATURAS_RODANDO = (
    "SELECT inicio FROM historico_de_execucao_dos_programas_com_custo_e_erro "
    f"WHERE job = '{JOB_DAS_ASSINATURAS}' AND estado = 'rodando' ORDER BY id DESC LIMIT 5")


class Recusa(pncp.FonteFora):
    """O Portal recusou o pedido (403, 429 ou página no lugar da resposta). A rodada para, sem nova tentativa."""


class SemVez(pncp.FonteFora):
    """Outro leitor está com a vez do Portal, ou a hora é parada. O pedido não saiu."""


@dataclass(frozen=True)
class Opcoes:
    ligado: bool = False  # a chave CARGA_LEITOR_LENTO: desligada, a função não pede nada, nem chamada à mão
    paginas: int = PAGINAS_POR_RODADA  # o teto de páginas por rodada
    horas_paradas: tuple[int, int] | None = HORAS_PARADAS


def opcoes_do_ambiente(ambiente: Mapping[str, str] = os.environ) -> Opcoes:
    paradas = ambiente.get("CARGA_LENTO_HORAS_PARADAS", f"{HORAS_PARADAS[0]}-{HORAS_PARADAS[1]}").strip()
    de, _, ate = paradas.partition("-")
    return Opcoes(
        ligado=ambiente.get("CARGA_LEITOR_LENTO", "") == "1",
        paginas=int(ambiente.get("CARGA_LENTO_PAGINAS", str(PAGINAS_POR_RODADA))),
        horas_paradas=(int(de), int(ate)) if paradas else None,
    )


def hora_parada(opcoes: Opcoes, agora: datetime) -> bool:
    if opcoes.horas_paradas is None:
        return False
    de, ate = opcoes.horas_paradas
    return de <= agora.hour < ate


def leitura_diaria_rodando(banco, agora: datetime) -> bool:
    """A leitura diária das assinaturas tem linha "rodando" no histórico de execução, começada há menos de 3 horas.

    agora vem na hora de Brasília sem fuso (evento.agora_brasilia), e o início do histórico vem com o fuso escrito."""
    com_fuso = agora.replace(tzinfo=evento.BRASILIA)
    for linha in banco.consultar(_ASSINATURAS_RODANDO).get("linhas") or []:
        try:
            comecou = datetime.fromisoformat(str(linha[0]))
        except (ValueError, IndexError):
            return True  # a linha que não dá para ler conta como rodando
        if comecou.tzinfo is None:
            comecou = comecou.replace(tzinfo=evento.BRASILIA)
        if com_fuso - comecou < timedelta(hours=HORAS_DE_UMA_LEITURA_DAS_ASSINATURAS):
            return True
    return False


def motivo_para_nao_pedir(opcoes: Opcoes, armazem, banco, agora: datetime) -> tuple[str, bool] | None:
    """O motivo para não pedir agora e se vale esperar por ele dentro da rodada. None é a vez livre."""
    if hora_parada(opcoes, agora):
        de, ate = opcoes.horas_paradas
        return f"hora parada, das {de} às {ate} de Brasília", False
    segura = vez.quem_segura(armazem, agora, FOLGA_S, LEITORES_QUE_SEGURAM)
    if segura:
        return segura, True
    try:
        if leitura_diaria_rodando(banco, agora):
            return "a leitura diária das assinaturas está rodando", False
    except compra.CompraNaoGravada as erro:
        return f"o banco não disse se a leitura diária das assinaturas está rodando: {erro}", False
    return None


class ClienteLento:
    """Lê páginas da lista de contratos com um pedido por página, a pausa entre pedidos e a pergunta da vez antes de
    cada um. Tem a mesma interface de pncp.Cliente (pagina e pedidos), para a leitura do laço servir aqui.

    Depois de um erro, recusa diz o motivo da recusa do Portal, do_robo diz que ela fala do robô e não do dia pedido, e sem_vez
    diz quem segurava a vez."""

    def __init__(self, buscar: Callable[[str], tuple[int, bytes]] = pncp.buscar_contratos,
                 dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                 pode_pedir: Callable[[], tuple[str, bool] | None] = lambda: None,
                 tem_tempo: Callable[[], bool] = lambda: True, pausa_s: float = PAUSA_S) -> None:
        self._buscar = buscar
        self._dormir = dormir
        self._relogio = relogio
        self._pode_pedir = pode_pedir
        self._tem_tempo = tem_tempo
        self.pausa_s = pausa_s
        self._ultimo: float | None = None
        self.pedidos = 0
        self.declarados = pncp.Declarados()
        self.esperas = 0
        self.recusa: str | None = None
        self.sem_vez: str | None = None

    @property
    def do_robo(self) -> bool:
        return self.recusa not in (None, "HTTP 403")

    def _respeitar_pausa(self) -> None:
        if self._ultimo is not None:
            falta = self.pausa_s - (self._relogio() - self._ultimo)
            if falta > 0:
                self._dormir(falta)

    def _esperar_a_vez(self) -> None:
        while True:
            motivo = self._pode_pedir()
            if motivo is None:
                if not self._tem_tempo():
                    motivo = ("o tempo da rodada acabou", False)
                else:
                    return
            texto, vale_esperar = motivo
            if not (vale_esperar and self._tem_tempo() and self.esperas < ESPERAS_MAXIMAS):
                self.sem_vez = texto
                raise SemVez(texto)
            self.esperas += 1
            self._dormir(ESPERA_PELA_VEZ_S)

    def pagina(self, rota: str, dia: str, modalidade: int, numero: int, uf: str | None = None,
               ate: str | None = None) -> pncp.Pagina:
        url = pncp.montar_url(rota, dia, modalidade, numero, uf, ate=ate)
        onde = f"PNCP {rota} dia {dia} pagina {numero}"
        self._respeitar_pausa()
        self._esperar_a_vez()
        self._ultimo = self._relogio()
        self.pedidos += 1
        try:
            codigo, corpo = self._buscar(url)
        except (OSError, TimeoutError, http.client.HTTPException) as erro:  # sem rede, tempo esgotado, conexão cortada
            raise pncp.FonteFora(f"{onde}: {type(erro).__name__}: {erro}") from erro
        if codigo in RECUSAS:
            self.recusa = f"HTTP {codigo}"
            raise Recusa(f"{onde}: recusa HTTP {codigo}")
        if codigo == 204 or (codigo == 200 and not corpo):
            return pncp.Pagina(numero=numero, total_paginas=0, total_registros=0)
        if codigo != 200:
            raise pncp.FonteFora(f"{onde}: HTTP {codigo}")
        try:
            dados = json.loads(corpo)
            if not isinstance(dados, dict):
                raise ValueError("a resposta não é um objeto")
        except ValueError:
            self.recusa = "HTTP 200 sem JSON"
            raise Recusa(f"{onde}: recusa HTTP 200 sem JSON") from None
        pagina = pncp.Pagina(numero=numero, total_paginas=int(dados.get("totalPaginas") or 0),
                             total_registros=int(dados.get("totalRegistros") or 0),
                             itens=list(dados.get("data") or []), corpo=corpo)
        return pagina if ate else self.declarados.anota(rota, modalidade, dia, pagina)


def ultimo_dia(agora: datetime) -> date:
    """A véspera do dia mais velho que a conferência de 365 dias do leitor de todo dia olha hoje."""
    return agora.date() - timedelta(days=laco.DIAS_CONFERIDOS_CONTRATOS + 1)


def estado_inicial(agora: datetime) -> dict:
    return {"de": PRIMEIRO_DIA.isoformat(), "ate": ultimo_dia(agora).isoformat(), "proximo": PRIMEIRO_DIA.isoformat(),
            "cursor": None, "pausa_s": PAUSA_S, "recusas": 0, "recusas_seguidas": 0, "descansa_ate": None,
            "abaixo": [], "recusados": {}, "cursores": {}, "aviso": None, "contratos_gravados": 0, "comecou_em": agora.isoformat(timespec="seconds"),
            "terminou_em": None}


def descanso(inicio: datetime, recusas_seguidas: int) -> datetime | None:
    """Até quando o leitor pula rodadas depois da recusa. Na primeira ele só volta na rodada seguinte, com a pausa
    dobrada. Da segunda em diante o descanso dobra: 2, 4, 8 e 16 horas contadas do começo da rodada, e no máximo 24."""
    if recusas_seguidas < 2:
        return None
    horas = min(2 ** (recusas_seguidas - 1), DESCANSO_MAXIMO_H)
    return inicio + timedelta(hours=horas) - timedelta(minutes=5)  # os 5 minutos cobrem o atraso do relógio


def rodar(cfg: laco.Config, opcoes: Opcoes, cliente: ClienteLento, armazem, banco, relogio: Callable[[], datetime],
          tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print) -> dict:
    """Uma rodada do leitor lento. Devolve o resumo, que também sai numa linha de log."""
    inicio = relogio()
    guardado = arm.ler_json(armazem, CHAVE_DO_ESTADO)
    estado = {**estado_inicial(inicio), **(guardado or {})}
    # Os dias que o Portal não entregou, cada um com a marca da regra comum. Em cursores fica a página em que parou cada um que
    # já tinha sido lido em parte.
    estado["recusados"], estado["cursores"] = dict(estado["recusados"]), dict(estado["cursores"])
    recusados: dict[str, str] = estado["recusados"]
    agora = inicio.replace(tzinfo=evento.BRASILIA).isoformat(timespec="seconds")
    recusas = recusa_do_portal.Recusas(recusa_do_portal.em_dicionario(recusados, agora))
    desta_rodada: set[str] = set()  # os dias que o Portal já não entregou nela
    de, ate = date.fromisoformat(estado["de"]), date.fromisoformat(estado["ate"])
    proximo = date.fromisoformat(estado["proximo"])
    resumo = {"leitor_lento": publicacao.LISTA_CONTRATOS, "ligado": opcoes.ligado, "dias_lidos": 0, "paginas": 0,
              "contratos_lidos": 0, "publicacoes": 0, "recusas": 0, "parou_por": None, "erros": []}
    descansa_ate = laco._momento(estado.get("descansa_ate")) if estado.get("descansa_ate") else None

    def pode_seguir() -> bool:
        if not opcoes.ligado:
            resumo["parou_por"] = "a chave do leitor lento está desligada"
        elif estado.get("terminou_em") or proximo > ate and not recusados:
            resumo["parou_por"] = "o período terminou"
        elif descansa_ate is not None and inicio < descansa_ate:
            resumo["parou_por"] = f"descanso depois de recusa, até {estado['descansa_ate']}"
        elif hora_parada(opcoes, inicio):
            resumo["parou_por"] = f"hora parada, das {opcoes.horas_paradas[0]} às {opcoes.horas_paradas[1]} de Brasília"
        return resumo["parou_por"] is None

    def anota(declarado: dict) -> None:
        if laco._anotar(estado, "cursor", declarado):
            arm.gravar_json(armazem, CHAVE_DO_ESTADO, estado)

    def dia_da_vez() -> date | None:
        """O dia que ficou pela metade continua primeiro, e depois vem o dia novo. O recusado volta quando a rodada já leu um dia, porque aí o
        Portal está entregando. Quando não há dia novo, o recusado uma vez não descansa, e só o da lista espera os 7 dias."""
        if estado.get("cursor"):
            return datetime.strptime(estado["cursor"]["dia"], "%Y%m%d").date()
        if estado.get("relendo"):
            return date.fromisoformat(estado["relendo"])
        novo = proximo if proximo <= ate else None
        if novo and not resumo["dias_lidos"]:
            return novo
        for iso, marca in sorted(recusados.items(), key=lambda par: recusa_do_portal.quantas(par[1])):
            if iso not in desta_rodada and (not recusa_do_portal.descansa(marca, agora) or not (novo or recusa_do_portal.na_lista(marca))):
                estado["cursor"] = estado["cursores"].pop(iso, None)
                return date.fromisoformat(iso)
        return novo

    def sai_da_frente(dia_lido: date) -> None:
        nonlocal proximo
        if dia_lido == proximo:
            proximo += timedelta(days=1)
            estado["proximo"] = proximo.isoformat()
        estado["cursor"] = None
        estado.pop("relendo", None)

    def o_portal_nao_entregou(dia: date, motivo: str) -> None:
        """O dia vai para os recusados, e a rodada para ou segue pela regra comum. O pedido que nem saiu, sem a vez, só para a rodada."""
        if cliente.sem_vez is None:
            resumo["recusas"] += int(cliente.recusa is not None)
            if estado.get("cursor"):
                estado["cursores"][dia.isoformat()] = estado["cursor"]
            sai_da_frente(dia)
            desta_rodada.add(dia.isoformat())
            if recusas.recusou(dia.isoformat(), motivo, cliente.do_robo):
                cliente.recusa = None
                return
        resumo["parou_por"] = motivo

    if pode_seguir():
        cliente.pausa_s = float(estado.get("pausa_s") or PAUSA_S)
    while resumo["parou_por"] is None:
        data = dia_da_vez()
        if data is None:
            if recusados:
                resumo["parou_por"] = "só faltam dias que o Portal recusou, e eles ainda descansam"
            break
        falta = opcoes.paginas - resumo["paginas"]
        # com o cursor guardado a leitura repete a página dele, e com menos de 2 páginas ela não andaria
        if falta < (2 if estado.get("cursor") else 1):
            resumo["parou_por"] = "o teto de páginas da rodada"
            break
        if not tem_tempo():
            resumo["parou_por"] = "o tempo da rodada"
            break
        dia = data.strftime("%Y%m%d")
        try:
            lido = laco.ler_novos(cliente, pncp.ROTA_CONTRATOS, dia, 0, estado.get("cursor"), uf=cfg.uf,
                                  paginas_max=falta, tem_tempo=tem_tempo, parcial=True, fecha=inicio.date(), anota=anota)
        except pncp.FonteFora as erro:  # a página falhou sem a leitura andar
            o_portal_nao_entregou(data, str(erro))
            continue
        resumo["paginas"] += lido["paginas"]
        resumo["contratos_lidos"] += len(lido["novos"])
        if lido["total"] is None:
            o_portal_nao_entregou(data, f"o Portal devolveu página vazia no dia {data.isoformat()}, que já tinha contrato lido")
            continue
        if not lido["fim"] and not lido["novos"] and not lido["cursor"].get("vistos"):
            resumo["parou_por"] = "o tempo da rodada"  # acabou antes da prova da lista vazia
            break
        if lido["vazia"] == "sem prova":  # nem o mês seguinte trouxe contrato: é o Portal que falhou, e a rodada seguinte pergunta de novo
            o_portal_nao_entregou(data, f"o Portal devolveu página vazia no dia {data.isoformat()} e nos 30 dias seguintes")
            continue
        try:
            laco._despachar_contratos(cfg, dia, lido, armazem, relogio(), banco, resumo)
            linha = banco.gravar_leituras([publicacao.leitura_contratos(dia, None if cfg.uf else lido["total"])])[0]
        except compra.CompraNaoGravada as erro:
            resumo["erros"].append(str(erro))
            resumo["parou_por"] = "o banco recusou a gravação"
            break
        # A conta bate quando a leitura contou tantos contratos quantos o maior total declarado, e o banco tem o total.
        bateu = lido["fim"] and not lido["faltam"] and laco.completo(linha)
        iso = data.isoformat()
        if lido["fim"] and not bateu and estado.get("relendo") != iso:
            estado["cursor"], estado["relendo"] = None, iso  # o dia é relido uma vez, do começo
        elif lido["fim"]:
            if not bateu and iso not in estado["abaixo"]:
                estado["abaixo"].append(iso)  # relido, a conta continua sem bater
            sai_da_frente(data)
            recusados.pop(iso, None)
            resumo["dias_lidos"] += 1
        else:
            estado["cursor"] = lido["cursor"]
        estado["contratos_gravados"] = int(estado.get("contratos_gravados") or 0) + len(lido["novos"])
        if lido["erro"]:
            o_portal_nao_entregou(data, lido["erro"])
        else:
            recusas.leu()
        arm.gravar_json(armazem, CHAVE_DO_ESTADO, estado)  # o ponto de parada fica gravado a cada lote

    estado["recusas"] = int(estado.get("recusas") or 0) + resumo["recusas"]
    if cliente.recusa:
        estado["recusas_seguidas"] = int(estado.get("recusas_seguidas") or 0) + 1
        estado["pausa_s"] = min(float(estado.get("pausa_s") or PAUSA_S) * 2, PAUSA_MAXIMA_S)
        ate_quando = descanso(inicio, estado["recusas_seguidas"])
        estado["descansa_ate"] = ate_quando.isoformat(timespec="seconds") if ate_quando else None
    elif resumo["paginas"]:
        estado["recusas_seguidas"], estado["descansa_ate"] = 0, None  # a rodada que leu sem recusa zera a sequência
    if recusas.entraram_na_lista:
        estado["aviso"] = {"texto": recusa_do_portal.aviso(recusas.entraram_na_lista), "rodadas": RODADAS_DO_AVISO}
    if opcoes.ligado and estado["aviso"]:
        resumo["aviso"] = estado["aviso"]["texto"]
        rodadas = estado["aviso"]["rodadas"] - 1
        estado["aviso"] = {**estado["aviso"], "rodadas": rodadas} if rodadas else None
    if proximo > ate and not recusados and not estado.get("terminou_em"):
        estado["terminou_em"] = relogio().isoformat(timespec="seconds")
    if opcoes.ligado and estado != guardado:  # desligado, o leitor não fixa o período nem grava nada
        arm.gravar_json(armazem, CHAVE_DO_ESTADO, estado)

    if estado.get("cursor"):
        em_leitura = datetime.strptime(estado["cursor"]["dia"], "%Y%m%d").date().isoformat()
    else:
        em_leitura = estado["proximo"] if proximo <= ate else next(iter(recusados), None)
    resumo.update({
        "contratos_gravados": resumo.pop("publicacoes"),
        "pedidos": cliente.pedidos,
        "declarados": cliente.declarados.da_lista(pncp.ROTA_CONTRATOS, 0),
        "esperas_pela_vez": cliente.esperas,
        "dias_que_faltam": max(0, (ate - proximo).days + 1) + len(recusados),
        "dias_recusados": recusados,
        "dias_do_periodo": (ate - de).days + 1,
        "periodo": [estado["de"], estado["ate"]],
        "dia_em_leitura": em_leitura,
        "pagina": (estado.get("cursor") or {}).get("pagina"),
        "pausa_s": estado["pausa_s"],
        "descansa_ate": estado.get("descansa_ate"),
        "recusas_no_total": estado["recusas"],
        "contratos_gravados_no_total": estado.get("contratos_gravados", 0),
        "dias_abaixo_do_total_do_portal": len(estado["abaixo"]),
        "terminou": bool(estado.get("terminou_em")),
    })
    resumo_do_produto = getattr(banco, "resumo_da_marca", None)
    if resumo_do_produto is not None:
        resumo["marca"] = resumo_do_produto()  # a busca dos produtos do catálogo nos contratos gravados nesta rodada
    registrar(json.dumps(resumo, ensure_ascii=False))
    return resumo


@rodada.registrada("carga-mapa-leitor-lento-contratos", lambda r: (r["contratos_lidos"], r["contratos_gravados"]))
def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda do leitor lento, chamada pelo relógio dele uma vez por hora (terraform/leitor_lento.tf)."""
    import boto3  # só existe na nuvem e na imagem

    cfg = laco.config_do_ambiente()
    opcoes = opcoes_do_ambiente()
    if not (cfg.balde and cfg.funcao_banco):
        raise RuntimeError("faltam as variaveis CARGA_BALDE e CARGA_FUNCAO_BANCO")
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    margem = MARGEM_MS if restante is None else min(MARGEM_MS, restante() // 5)

    def tem_tempo() -> bool:
        return True if restante is None else restante() > margem

    armazem = arm.ArmazemS3(cfg.balde)
    banco = publicacao.BancoLambda(boto3.client("lambda"), cfg.funcao_banco, marcar=cfg.grava_marca)
    cliente = ClienteLento(
        pode_pedir=lambda: motivo_para_nao_pedir(opcoes, armazem, banco, evento.agora_brasilia()), tem_tempo=tem_tempo)
    # A rodada do leitor lento fica escrita na vez do Portal, como a dos outros dois leitores. Nenhum leitor espera por
    # ela: o registro existe para a conferência (a rodada dele ao lado das dos outros). Desligado, ele não grava nada.
    registro = (vez.do_leitor(armazem, vez.LEITOR_LENTO, evento.agora_brasilia, laco.limite_da_funcao_s(contexto),
                              laco.intervalo_do_ambiente()) if opcoes.ligado else contextlib.nullcontext())
    with registro:
        resultado = rodar(cfg, opcoes, cliente, armazem, banco, evento.agora_brasilia, tem_tempo)
    if resultado["erros"]:
        print(json.dumps({"leitor_lento": publicacao.LISTA_CONTRATOS, "erros": resultado["erros"]}, ensure_ascii=False),
              file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError("; ".join(resultado["erros"])), resultado)
    if resultado.get("aviso"):
        raise rodada.com_contagens(RuntimeError(resultado["aviso"]), resultado)
    return resultado
