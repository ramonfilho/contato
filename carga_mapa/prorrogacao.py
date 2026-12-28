"""A conferência de prorrogação pelo lado da fonte: relê no Portal Nacional o contrato e os aditivos dele (09/12/2026).

Entrada: a fila que a operação prorrogacoes.a_conferir da Lambda banco devolve, com os contratos marcados com produto
que estão perto do fim da vigência ou já venceram. Para cada um a rodada faz dois pedidos ao Portal: a página do
contrato e a lista de termos dele (aditivo, apostilamento e rescisão). Saída: o fim de vigência que a página mostra, o
fim mais distante entre os termos, quantos termos existem e se algum é rescisão, gravados pela operação
prorrogacoes.gravar. Este programa não abre o banco.

O que foi conferido no Portal em 09/12/2026 e o que não foi:
1- a página do contrato responde em .../orgaos/{cnpj}/contratos/{ano}/{sequencial} com o campo dataVigenciaFim.
2- a lista de termos responde em .../termos, com o código 204 e sem corpo quando o contrato não tem termo.
3- a lista de termos de um contrato com termo foi vista em 09/12/2026, no contrato 51501484000193-2-000005/2025: ela
   vem como lista solta, e o termo traz dataVigenciaFim e tipoTermoContratoNome ("Termo Aditivo"), sem o campo
   tipoTermoContratoId que o manual do Portal cita. Como o identificador não vem, a rescisão só pode ser
   reconhecida pelo nome do tipo, e nenhum termo de rescisão apareceu ainda numa resposta. O leitor aceita a lista
   solta e a lista dentro de "data", e o termo sem esses campos só entra na contagem de aditivos.

O contrato que o Portal não respondeu fica para a rodada seguinte, no fim da fila. O contrato que o Portal diz não
existir (404 ou 410) e a chave fora do formato do Portal ganham a conferência vazia, para não voltarem à frente da fila
todo dia. Na nuvem a entrada handler é a função carga-mapa-conferencia-prorrogacao, chamada uma vez por dia pelo
relógio dela (carga_mapa/terraform/prorrogacao.tf). A rodada para no teto de pedidos ao Portal da variável
CARGA_PEDIDOS_PRORROGACAO, e o resto da fila fica para o dia seguinte. A variável CARGA_ORGAOS_DO_CLIENTE traz os CNPJs dos
órgãos do cliente, e os contratos deles entram na fila mesmo sem marca de produto (28/12/2026).

A segunda tentativa e o registro da falha (13/12/2026). A rodada de 12/12/2026 deixou 18 contratos sem resposta e a de
13/12/2026 conferiu 0 de 60, com o Portal fora de madrugada, e o log não dizia o código da resposta nem o contrato.
Desde então o pedido que cai por rede ou por erro do Portal (5xx) ganha uma segunda tentativa, e só uma, 6 s depois. A
recusa (403 ou 429) e a resposta 200 que não é JSON (a página de bloqueio ou de captcha) não ganham segunda tentativa.
A linha de log da rodada traz, em falhas, a chave de cada contrato sem resposta, o pedido que falhou (contrato ou
termos), o código da última resposta (0 é rede fora) e as tentativas feitas.

O item que o Portal não entrega (25/12/2026). A recusa não deixava nada no banco, e a rodada do dia seguinte começava
pelo mesmo item e parava nele outra vez. Desde então as duas filas, a dos contratos e a das compras abertas, seguem a
regra comum de carga_mapa/recusa_do_portal.py. A primeira recusa para a rodada, e o item volta no dia seguinte, no fim da
fila. Na segunda ele vai para a lista dos recusados, que a linha de log mostra, a rodada segue no próximo e termina com
erro, para o alarme da função avisar. O item da lista volta sozinho a cada 7 dias. O erro do Portal e a rede fora não
param a rodada, como antes, mas também marcam o item, e ele segue o mesmo caminho.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from typing import Callable

from carga_mapa import armazem, duvidas, evento, orgaos_com_potencial, pncp, publicacao, recusa_do_portal, rodada

ROTA_CONTRATO = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{sequencial}"
PADRAO_CHAVE = re.compile(r"^([0-9A-Z]{14})-2-(\d+)/(\d{4})$")  # CNPJ-2-sequencial/ano, a chave do contrato no Portal
TERMO_DE_RESCISAO = 1  # o código do tipo de termo no manual do Portal: 1 rescisão, 2 aditivo, 3 apostilamento
DIAS_ENTRE_CONFERENCIAS = 7  # o contrato conferido volta à fila uma semana depois, enquanto estiver perto do fim
CONTRATOS_POR_RODADA = 200
PEDIDOS_POR_CONTRATO = 2  # a página do contrato e a lista de termos dele
PEDIDOS_POR_RODADA = 120  # o teto de pedidos ao Portal quando a variável CARGA_PEDIDOS_PRORROGACAO não vem
EXEMPLOS_NO_RESUMO = 5  # quantas chaves de contrato com termo a linha de log da rodada mostra
LOTE = 20  # a rodada grava a cada 20 contratos, para a função que acaba no meio não perder o que já leu
# A conferência das compras abertas (10/12/2026): um pedido por compra, na rota de uma compra só do Portal, conferida em
# 10/12/2026 (situacaoCompraId 1 divulgada, 2 revogada, 3 anulada e 4 suspensa, com o nome em situacaoCompraNome).
ROTA_COMPRA = "https://www.pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}"
PADRAO_CHAVE_COMPRA = re.compile(r"^([0-9A-Z]{14})-1-(\d+)/(\d{4})$")
COMPRAS_POR_RODADA = 60
MARGEM_COMPRAS_MS = 510_000  # dos 900 s da função, as compras param de pedir quando faltam 510 s, que ficam para a prorrogação
# Um contrato são dois pedidos de até 30 s, cada um com até duas tentativas e 6 s entre elas, mais os 3 s de intervalo:
# 135 s no pior caso, e sobram 30 s para gravar. Até 13/12/2026 eram 90 s, com uma tentativa por pedido.
MARGEM_MS = 165_000
RECUSAS = (403, 429)  # o Portal recusou o robô ou mandou diminuir o ritmo: sem segunda tentativa
FORA_DO_PORTAL = (404, 410)  # o Portal respondeu que o item não está mais lá: ele conta como relido
O_QUE_FOI_PEDIDO = {"contrato": "a página do contrato", "termos": "a lista de termos do contrato"}
ESPERA_DA_SEGUNDA_TENTATIVA_S = 6.0  # a pausa antes da segunda tentativa, o dobro do intervalo entre dois pedidos
VAZIA = {"fim_da_vigencia_no_contrato": None, "fim_da_vigencia_nos_aditivos": None, "aditivos": 0, "rescindido": False}


class Portal:
    """Faz os pedidos ao Portal com o intervalo do leitor entre um e outro. buscar, dormir e relogio são trocados no
    teste. pedir devolve o código HTTP e o JSON lido, e o código 0 quando a rede falhou.

    A regra do robô (13/12/2026): todo pedido sai com a identificação do leitor (pncp.USER_AGENT) e com o intervalo de
    3 s do pedido anterior. O pedido que cai por rede ou por erro do Portal (5xx) ganha uma segunda tentativa, e só
    uma, depois de 6 s. A recusa (403 ou 429) e a resposta 200 que não é JSON (a página de bloqueio ou de captcha)
    não ganham segunda tentativa: o motivo fica em recusa, e quem chama decide se segue.

    pedidos conta toda tentativa feita, segundas_tentativas conta só as segundas, e tentativas diz quantas o último
    pedir fez."""

    def __init__(self, buscar: Callable[[str], tuple[int, bytes]] = pncp.buscar_http,
                 dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                 espera_s: float = pncp.ESPERA_ENTRE_PEDIDOS_S,
                 espera_da_segunda_s: float = ESPERA_DA_SEGUNDA_TENTATIVA_S) -> None:
        self._buscar = buscar
        self._dormir = dormir
        self._relogio = relogio
        self._espera_s = espera_s
        self._espera_da_segunda_s = espera_da_segunda_s
        self._ultimo: float | None = None
        self.pedidos = 0
        self.segundas_tentativas = 0
        self.tentativas = 0
        self.recusa: str | None = None

    def _uma_tentativa(self, url: str) -> tuple[int, object]:
        if self._ultimo is not None:
            falta = self._espera_s - (self._relogio() - self._ultimo)
            if falta > 0:
                self._dormir(falta)
        self._ultimo = self._relogio()
        self.pedidos += 1
        try:
            codigo, corpo = self._buscar(url)
        except (OSError, http.client.HTTPException):  # sem rede, tempo esgotado, conexão recusada ou cortada no meio
            return 0, None
        if codigo in RECUSAS:
            self.recusa = f"HTTP {codigo}"
            return codigo, None
        try:
            return codigo, json.loads(corpo) if corpo else None
        except ValueError:
            if codigo == 200:
                self.recusa = "HTTP 200 sem JSON"
            return codigo, None

    def pedir(self, url: str) -> tuple[int, object]:
        codigo, dado = self._uma_tentativa(url)
        self.tentativas = 1
        if self.recusa is None and (codigo == 0 or codigo >= 500):
            self._dormir(self._espera_da_segunda_s)
            self.segundas_tentativas += 1
            self.tentativas = 2
            codigo, dado = self._uma_tentativa(url)
        return codigo, dado

    @property
    def do_robo(self) -> bool:
        """A recusa fala do robô, e não do item pedido: o 429 e a página no lugar do JSON."""
        return self.recusa not in (None, "HTTP 403")

    def motivo(self, codigo: int, pedido: str) -> str:
        """O motivo que fica guardado ao lado do item que o Portal não entregou."""
        return f"{self.recusa or (f'HTTP {codigo}' if codigo else 'sem resposta')} ao pedir {pedido}"


def endereco(chave: str) -> str | None:
    """O endereço da página do contrato no Portal, tirado da chave. None quando a chave não é de contrato do Portal."""
    casou = PADRAO_CHAVE.match(chave or "")
    if not casou:
        return None
    cnpj, sequencial, ano = casou.groups()
    return ROTA_CONTRATO.format(cnpj=cnpj, ano=ano, sequencial=int(sequencial))


def _data(valor: object) -> str | None:
    """A data AAAA-MM-DD de um campo do Portal, que vem como data ou como data e hora. None quando não é data."""
    try:
        return date.fromisoformat(str(valor)[:10]).isoformat()
    except ValueError:
        return None


def _termos(dado: object) -> list[dict]:
    if isinstance(dado, dict):
        dado = dado.get("data")
    return [termo for termo in dado if isinstance(termo, dict)] if isinstance(dado, list) else []


def _rescisao(termo: dict) -> bool:
    nome = unicodedata.normalize("NFKD", str(termo.get("tipoTermoContratoNome") or "")).lower()
    return termo.get("tipoTermoContratoId") == TERMO_DE_RESCISAO or "rescis" in nome


def ler_com_falha(portal: Portal, chave: str) -> tuple[dict | None, dict | None]:
    """O que o Portal diz hoje do contrato e, quando ele não respondeu, a falha. A falha diz o pedido que ficou sem
    resposta (contrato ou termos), o código da última resposta (0 é rede fora) e quantas tentativas foram feitas."""
    url = endereco(chave)
    if url is None:
        return dict(VAZIA), None
    codigo, contrato = portal.pedir(url)
    if codigo in FORA_DO_PORTAL:
        return dict(VAZIA), None
    if codigo != 200 or not isinstance(contrato, dict):
        return None, {"pedido": "contrato", "codigo": codigo, "tentativas": portal.tentativas}
    codigo, dado = portal.pedir(url + "/termos")
    if codigo not in (200, 204) or portal.recusa is not None:
        return None, {"pedido": "termos", "codigo": codigo, "tentativas": portal.tentativas}
    termos = _termos(dado)
    fins = [fim for fim in (_data(termo.get("dataVigenciaFim")) for termo in termos) if fim]
    return {"fim_da_vigencia_no_contrato": _data(contrato.get("dataVigenciaFim")),
            "fim_da_vigencia_nos_aditivos": max(fins) if fins else None, "aditivos": len(termos),
            "rescindido": any(_rescisao(termo) for termo in termos)}, None


def ler_contrato(portal: Portal, chave: str) -> dict | None:
    """O que o Portal diz hoje do contrato. None quando ele não respondeu, e o contrato fica para a rodada seguinte."""
    return ler_com_falha(portal, chave)[0]


def _anotador(pedir: Callable[[dict], dict], resumo: dict) -> recusa_do_portal.Anotar:
    """Quem guarda a marca da recusa na linha da publicação. O banco que não guarda não joga fora o que a rodada já leu: ela para nesta recusa,
    como na primeira vez, e o erro sobe no fim."""
    def anotar(chave: str, motivo: str, seguida: bool) -> tuple[str | None, str]:
        try:
            marcas = pedir({"op": "publicacoes.anotar_recusa", "fonte": publicacao.FONTE, "chave_origem": chave, "motivo": motivo, "seguida": seguida})
            return marcas["antes"], marcas["recusa"]
        except publicacao.PublicacaoNaoGravada as erro:
            resumo["recusa_sem_marca"] = str(erro)[:300]
            return None, ""
    return anotar


def _prorrogado(contrato: dict, achado: dict) -> bool:
    fins = [fim for fim in (achado["fim_da_vigencia_no_contrato"], achado["fim_da_vigencia_nos_aditivos"]) if fim]
    return bool(fins and contrato.get("vigencia_fim") and max(fins) > contrato["vigencia_fim"])


def conferir(pedir: Callable[[dict], dict], portal: Portal, agora: datetime,
             tem_tempo: Callable[[], bool] = lambda: True, limite: int = CONTRATOS_POR_RODADA,
             dias: int = DIAS_ENTRE_CONFERENCIAS, teto_de_pedidos: int | None = None, recusou_o_anterior: bool = False,
             do_cliente: list[str] | None = None) -> dict:
    """Uma rodada: pede a fila à Lambda banco, relê cada contrato no Portal enquanto há tempo e grava em lotes.

    teto_de_pedidos é o máximo de pedidos ao Portal da rodada. O contrato que não cabe nele fica para a rodada
    seguinte, e o resumo sai com parou_no_teto verdadeiro. O resumo conta também os contratos que tinham termo
    (aditivo, apostilamento ou rescisão), quantos desses traziam fim de vigência no termo e as primeiras chaves.

    O contrato sem resposta entra em falhas, com a chave dele, o pedido que falhou, o código da última resposta e as
    tentativas, e vai para o fim da fila. A segunda tentativa conta em pedidos_ao_portal, e o contrato que precisou dela
    pode levar a rodada até 2 pedidos acima do teto. Na recusa do Portal quem decide se a rodada segue é
    carga_mapa/recusa_do_portal.py, e recusa_do_portal no resumo diz o motivo da que parou. foram_para_a_lista traz os
    contratos que entraram na lista dos recusados nesta rodada, e recusados, os que já estavam nela.
    recusou_o_anterior diz que o último item da fila das compras também foi recusado. do_cliente são os CNPJs dos órgãos
    do cliente, que vão no pedido da fila só quando existem.

    pedir recebe o pedido de uma operação da Lambda banco e devolve o resultado dela. agora é a hora de Brasília sem
    fuso, como o resto do leitor usa."""
    antes_de = (agora - timedelta(days=dias)).replace(tzinfo=None).isoformat(timespec="seconds") + "-03:00"
    resposta = pedir({"op": "prorrogacoes.a_conferir", "fonte": publicacao.FONTE, "conferidas_antes_de": antes_de, "limite": limite,
                      **({"orgaos_do_cliente": do_cliente} if do_cliente else {})})
    fila = resposta["contratos"]
    resumo: dict = {"na_fila": len(fila), "conferidos": 0, "gravados": 0, "sem_resposta": 0, "prorrogados": 0,
                    "rescindidos": 0, "com_termo": 0, "com_fim_nos_termos": 0, "parou_no_teto": False,
                    "contratos_com_termo": [], "falhas": [], "recusados": resposta.get("recusados") or []}
    recusas = recusa_do_portal.Recusas(_anotador(pedir, resumo), recusou_o_anterior)
    lote: list[dict] = []

    def gravar_o_lote() -> None:
        if lote:
            resumo["gravados"] += int(pedir({"op": "prorrogacoes.gravar", "conferencias": list(lote)})["gravadas"])
            lote.clear()

    for contrato in fila:
        if portal.recusa is not None or not tem_tempo():
            break
        if teto_de_pedidos is not None and portal.pedidos + PEDIDOS_POR_CONTRATO > teto_de_pedidos:
            resumo["parou_no_teto"] = True
            break
        achado, falha = ler_com_falha(portal, contrato["chave_origem"])
        if achado is None:
            resumo["sem_resposta"] += 1
            resumo["falhas"].append({"chave_origem": contrato["chave_origem"], **(falha or {})})
            motivo = portal.motivo(falha["codigo"], O_QUE_FOI_PEDIDO[falha["pedido"]])
            segue = recusas.recusou(contrato["chave_origem"], motivo, portal.do_robo)
            if portal.recusa is not None and not segue:
                break
            portal.recusa = None
            continue
        recusas.leu()
        resumo["conferidos"] += 1
        resumo["prorrogados"] += int(_prorrogado(contrato, achado))
        resumo["rescindidos"] += int(achado["rescindido"])
        if achado["aditivos"]:
            resumo["com_termo"] += 1
            resumo["com_fim_nos_termos"] += int(achado["fim_da_vigencia_nos_aditivos"] is not None)
            if len(resumo["contratos_com_termo"]) < EXEMPLOS_NO_RESUMO:
                resumo["contratos_com_termo"].append(contrato["chave_origem"])
        lote.append({"fonte": contrato["fonte"], "chave_origem": contrato["chave_origem"], **achado})
        if len(lote) >= LOTE:
            gravar_o_lote()
    gravar_o_lote()
    return {**resumo, "foram_para_a_lista": recusas.entraram_na_lista, "pedidos_ao_portal": portal.pedidos,
            "segundas_tentativas": portal.segundas_tentativas, "recusa_do_portal": portal.recusa}


def teto_do_ambiente() -> int:
    """O teto de pedidos ao Portal por rodada, da variável CARGA_PEDIDOS_PRORROGACAO. Sem ela, ou com valor que não é
    número inteiro de 2 para cima, vale o padrão PEDIDOS_POR_RODADA."""
    try:
        teto = int(os.environ.get("CARGA_PEDIDOS_PRORROGACAO", ""))
    except ValueError:
        return PEDIDOS_POR_RODADA
    return teto if teto >= PEDIDOS_POR_CONTRATO else PEDIDOS_POR_RODADA


def orgaos_do_cliente() -> list[str]:
    """Os CNPJs dos órgãos do cliente, separados por vírgula na variável CARGA_ORGAOS_DO_CLIENTE. Sem ela, só o contrato marcado com produto é relido."""
    return [cnpj.strip() for cnpj in os.environ.get("CARGA_ORGAOS_DO_CLIENTE", "").split(",") if cnpj.strip()]


def endereco_da_compra(chave: str) -> str | None:
    """O endereço da página da compra no Portal, pela chave dela (CNPJ-1-sequencial/ano). Chave fora do padrão: None."""
    casou = PADRAO_CHAVE_COMPRA.match(chave or "")
    if not casou:
        return None
    cnpj, sequencial, ano = casou.groups()
    return ROTA_COMPRA.format(cnpj=cnpj, ano=ano, sequencial=int(sequencial))


def conferir_compras_abertas(pedir: Callable[[dict], dict], portal: Portal,
                             tem_tempo: Callable[[], bool] = lambda: True, limite: int = COMPRAS_POR_RODADA) -> dict:
    """Relê no Portal a situação das compras abertas com marca de produto e grava a que mudou (10/12/2026).

    O leitor grava a situação no dia em que lê a compra. A que o órgão suspende, revoga ou anula depois continuava
    contando como aberta. Aqui cada compra da fila (operação compras_abertas.a_conferir) custa um pedido ao Portal.
    Toda compra relida vai para compras_abertas.gravar_situacao, mudada ou não: a gravação renova a hora da linha, a
    fila sai da gravada há mais tempo, e assim a rodada seguinte continua de onde esta parou (o rodízio). A compra que o
    Portal diz não ter mais (404 ou 410) fica com a situação que tinha e também vai para o fim da fila, com a chave dela
    em fora. Até 25/12/2026 ela voltava à frente todo dia. Nenhuma linha é apagada. O pedido sem resposta entra em falhas,
    com a chave da compra, o código da última resposta e as tentativas, e a compra vai para o fim da fila. A recusa do
    Portal (403, 429 ou resposta 200 que não é JSON) segue a regra de conferir."""
    fila = pedir({"op": "compras_abertas.a_conferir", "fonte": publicacao.FONTE, "limite": limite})
    resumo: dict = {"na_fila": len(fila["compras"]), "abertas_com_produto": fila["total"], "conferidas": 0,
                    "sem_resposta": 0, "fora_do_portal": 0, "chave_fora_do_padrao": 0, "gravadas": 0, "mudaram": [],
                    "falhas": [], "fora": [], "recusados": fila.get("recusados") or []}
    recusas = recusa_do_portal.Recusas(_anotador(pedir, resumo))
    relidas: list[dict] = []

    def como_estava(compra: dict) -> dict:
        return {"fonte": compra["fonte"], "chave_origem": compra["chave_origem"], "situacao": compra.get("situacao"),
                "cancelada": compra.get("cancelada") or 0}

    for compra in fila["compras"]:
        if portal.recusa is not None or not tem_tempo():
            break
        url = endereco_da_compra(compra["chave_origem"])
        if url is None:
            resumo["chave_fora_do_padrao"] += 1
            relidas.append(como_estava(compra))
            continue
        codigo, corpo = portal.pedir(url)
        if codigo in FORA_DO_PORTAL:
            recusas.leu()
            resumo["fora_do_portal"] += 1
            resumo["fora"].append({"chave_origem": compra["chave_origem"], "codigo": codigo})
            relidas.append(como_estava(compra))
            continue
        if codigo != 200 or not isinstance(corpo, dict) or corpo.get("situacaoCompraId") is None:
            resumo["sem_resposta"] += 1
            resumo["falhas"].append({"chave_origem": compra["chave_origem"], "codigo": codigo,
                                     "tentativas": portal.tentativas})
            segue = recusas.recusou(compra["chave_origem"], portal.motivo(codigo, "a compra"), portal.do_robo)
            if portal.recusa is not None and not segue:
                break
            portal.recusa = None
            continue
        recusas.leu()
        resumo["conferidas"] += 1
        nome = str(corpo.get("situacaoCompraNome") or "").strip() or None
        cancelada = 1 if corpo.get("situacaoCompraId") in publicacao.SITUACOES_CANCELADAS else 0
        relidas.append({"fonte": compra["fonte"], "chave_origem": compra["chave_origem"], "situacao": nome,
                        "cancelada": cancelada})
        if nome != compra.get("situacao") or cancelada != (compra.get("cancelada") or 0):
            resumo["mudaram"].append({"chave_origem": compra["chave_origem"], "de": compra.get("situacao"), "para": nome})
    if relidas:
        resumo["gravadas"] = pedir({"op": "compras_abertas.gravar_situacao", "situacoes": relidas})["atualizadas"]
    resumo["foram_para_a_lista"], resumo["recusou_a_ultima"] = recusas.entraram_na_lista, recusas.recusou_o_anterior
    resumo["pedidos_ao_portal"] = portal.pedidos
    resumo["segundas_tentativas"] = portal.segundas_tentativas
    resumo["recusa_do_portal"] = portal.recusa
    return resumo


def _linhas(resultado: dict) -> tuple[int, int]:
    """Lidos são os contratos e as compras que o Portal respondeu, e gravados os que o banco confirmou."""
    compras = resultado.get("compras_abertas") or {}
    return (rodada.soma(resultado, "conferidos") + rodada.soma(compras, "conferidas"),
            rodada.soma(resultado, "gravados") + rodada.soma(compras, "gravadas"))


def _avisos(*resumos: dict) -> list[str]:
    """O que a rodada tem a dizer a alguém: os itens que entraram na lista dos recusados e a marca que o banco não guardou."""
    entraram = {chave: marca for resumo in resumos for chave, marca in (resumo.get("foram_para_a_lista") or {}).items()}
    sem_marca = [f"o banco não guardou a recusa: {resumo['recusa_sem_marca']}" for resumo in resumos if resumo.get("recusa_sem_marca")]
    return ([recusa_do_portal.aviso(entraram)] if entraram else []) + sem_marca


@rodada.registrada("carga-mapa-conferencia-prorrogacao", _linhas)
def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda da conferência. Ela precisa da variável CARGA_FUNCAO_BANCO, com o nome da Lambda banco, e lê
    na CARGA_PEDIDOS_PRORROGACAO o teto de pedidos ao Portal da rodada."""
    import boto3  # só existe na nuvem e na imagem

    funcao = os.environ.get("CARGA_FUNCAO_BANCO", "")
    if not funcao:
        raise RuntimeError("falta a variavel CARGA_FUNCAO_BANCO com o nome da Lambda banco")
    restante = getattr(contexto, "get_remaining_time_in_millis", None)

    def tem_tempo() -> bool:
        return True if restante is None else restante() > MARGEM_MS

    banco = publicacao.BancoLambda(boto3.client("lambda"), funcao)
    teto = teto_do_ambiente()
    # As dúvidas da classificação (13/12/2026) andam de carona nesta função, antes das compras, só com a chave
    # CARGA_DUVIDAS_LIGADAS em 1, e usam no máximo os primeiros 120 s. A falha delas não impede as outras duas
    # conferências: o erro sobe no fim, depois do resumo no log, e conta no alarme da função.
    falha_das_duvidas: Exception | None = None
    duvidas_do_dia: dict | None = None
    so = evento_aws.get("op") if isinstance(evento_aws, dict) else None
    if duvidas.ligada() and so != "orgaos":
        try:
            duvidas_do_dia = duvidas.rodar(
                banco._pedir, armazem.ArmazemS3(os.environ["CARGA_BALDE"]),  # noqa: SLF001
                duvidas.agora_em_texto(evento.agora_brasilia()),
                lambda: True if restante is None else restante() > duvidas.MARGEM_MS, duvidas.avisador(),
                **duvidas.planilha_do_ambiente(boto3.client))
            duvidas.conferir_recusas(duvidas_do_dia)
        except Exception as erro:  # noqa: BLE001 - as conferências rodam mesmo assim, e o erro sobe no fim
            falha_das_duvidas = erro
            duvidas_do_dia = {**(duvidas_do_dia or {}), "erro": f"{type(erro).__name__}: {erro}"[:300]}
    # O evento {"op": "duvidas"} (14/12/2026) roda só a parte das dúvidas, sem pedido nenhum ao Portal: serve para a
    # resposta digitada na planilha entrar no banco na hora, sem esperar a rodada das 08:45.
    if so == "duvidas":
        print(json.dumps({"conferencia": "so_as_duvidas", "duvidas_da_classificacao": duvidas_do_dia},
                         ensure_ascii=False), flush=True)
        if falha_das_duvidas is not None:
            raise falha_das_duvidas
        return {"duvidas_da_classificacao": duvidas_do_dia}
    # A aba "Órgãos com potencial" da planilha (14/12/2026, carga_mapa/orgaos_com_potencial.py) é reescrita depois das
    # dúvidas, num bloco separado, só com a chave CARGA_ORGAOS_COM_POTENCIAL_LIGADOS em 1, e usa no máximo até o
    # segundo 270 da função. A falha dela não mexe no resultado das dúvidas nem impede as conferências: o erro entra
    # no resumo e sobe no fim, depois do resumo no log, e conta no alarme da função.
    falha_dos_orgaos: Exception | None = None
    orgaos_do_dia: dict | None = None
    if orgaos_com_potencial.ligada():
        try:
            orgaos_do_dia = orgaos_com_potencial.rodar(
                banco._pedir, **duvidas.planilha_do_ambiente(boto3.client),  # noqa: SLF001
                tem_tempo=lambda: True if restante is None else restante() > orgaos_com_potencial.MARGEM_MS,
                so_com_contrato_ou_compra=orgaos_com_potencial.com_o_corte())
            orgaos_com_potencial.conferir(orgaos_do_dia)
        except Exception as erro:  # noqa: BLE001 - as conferências rodam mesmo assim, e o erro sobe no fim
            falha_dos_orgaos = erro
            orgaos_do_dia = {**(orgaos_do_dia or {}), "erro": f"{type(erro).__name__}: {erro}"[:300]}
    # O evento {"op": "orgaos"} reescreve só a aba dos órgãos, sem as dúvidas e sem pedido nenhum ao Portal: serve
    # para provar a aba na nuvem sem esperar a rodada das 08:45.
    if so == "orgaos":
        print(json.dumps({"conferencia": "so_os_orgaos", "orgaos_com_potencial": orgaos_do_dia},
                         ensure_ascii=False), flush=True)
        if falha_dos_orgaos is not None:
            raise falha_dos_orgaos
        return {"orgaos_com_potencial": orgaos_do_dia}
    # As compras abertas vêm primeiro e são poucas (18 em 10/12/2026). Elas só usam o tempo acima de MARGEM_COMPRAS_MS,
    # para a conferência de prorrogação ficar com o resto, e a falha delas não impede a prorrogação: o erro sobe no fim,
    # depois do resumo no log, e conta no alarme da função.
    falha_das_compras: Exception | None = None
    portal_das_compras = Portal()
    try:
        compras = conferir_compras_abertas(
            banco._pedir, portal_das_compras,  # noqa: SLF001
            lambda: True if restante is None else restante() > MARGEM_COMPRAS_MS)
    except Exception as erro:  # noqa: BLE001 - a prorrogação roda mesmo assim, e o erro sobe no fim
        falha_das_compras = erro
        compras = {"erro": f"{type(erro).__name__}: {erro}"[:300]}
    portal = Portal()
    portal.recusa = portal_das_compras.recusa  # a recusa que parou as compras segura também os pedidos da prorrogação
    resultado = conferir(banco._pedir, portal, evento.agora_brasilia(), tem_tempo,  # noqa: SLF001
                         limite=min(CONTRATOS_POR_RODADA, teto // PEDIDOS_POR_CONTRATO), teto_de_pedidos=teto,
                         recusou_o_anterior=bool(compras.get("recusou_a_ultima")), do_cliente=orgaos_do_cliente())
    print(json.dumps({"conferencia": "prorrogacao", "teto_de_pedidos": teto, **resultado, "compras_abertas": compras,
                      "duvidas_da_classificacao": duvidas_do_dia, "orgaos_com_potencial": orgaos_do_dia},
                     ensure_ascii=False), flush=True)
    falhas = [falha for falha in (falha_das_compras, falha_das_duvidas, falha_dos_orgaos) if falha is not None]
    falhas += [RuntimeError(texto) for texto in _avisos(compras, resultado)]
    if falhas:
        falha = falhas[0] if len(falhas) == 1 else RuntimeError(" | ".join(f"{type(erro).__name__}: {erro}" for erro in falhas))
        raise rodada.com_contagens(falha, {**resultado, "compras_abertas": compras})
    return {**resultado, "compras_abertas": compras, "duvidas_da_classificacao": duvidas_do_dia,
            "orgaos_com_potencial": orgaos_do_dia}
