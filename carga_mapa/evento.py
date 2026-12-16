"""O evento compra.aberta: o aviso que o laço do PNCP põe no barramento do EventBridge quando uma compra nova aceita proposta.

Entrada: os itens novos que o laço leu do PNCP e a hora de agora em Brasília.
O que acontece: a compra conta como aberta quando tem dataEncerramentoProposta e essa hora ainda não passou. A dispensa
sem disputa chega do PNCP sem essa data (o fornecedor já foi escolhido por cotação antes da publicação), então ela vai
para o arquivo bruto e não vira evento. Cada compra aberta vira uma entrada do PutEvents, em lotes de 10, que é o
máximo da chamada.
Saída: quantos eventos entraram e quantos o barramento recusou. O detalhe do evento leva a chave (número de controle
mais a hora), e quem ouve usa essa chave para não agir duas vezes, porque o laço entrega pelo menos uma vez.

O casamento da compra com o catálogo de produtos fica com quem ouve o evento (o alerta da tarefa 16), que tem o banco.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

FONTE = "bringdata.carga_mapa"
TIPO = "compra.aberta"
TIPO_LEITURA_INCOMPLETA = "leitura.incompleta"  # o dia que a releitura não fechou, que vira e-mail pelo tópico de alerta
TIPO_ARQUIVO_ATRASADO = "arquivo.atrasado"  # o arquivo do mês de uma fonte fechada que não chegou, que vira um e-mail
LOTE = 10
BRASILIA = timezone(timedelta(hours=-3))  # o Brasil não tem horário de verão desde 2019, e o PNCP grava a hora de Brasília sem fuso


def agora_brasilia() -> datetime:
    """A hora de Brasília sem fuso, no mesmo formato das datas do PNCP."""
    return datetime.now(BRASILIA).replace(tzinfo=None)


def _hora(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto[:19])
    except ValueError:
        return None


def aberta(item: dict, agora: datetime) -> bool:
    encerra = _hora(item.get("dataEncerramentoProposta"))
    return encerra is not None and encerra > agora


def detalhe(item: dict, campo_hora: str) -> dict:
    orgao = item.get("orgaoEntidade") or {}
    unidade = item.get("unidadeOrgao") or {}
    numero = item.get("numeroControlePNCP")
    return {
        "chave": f"{numero}|{item.get(campo_hora)}",
        "numero_controle": numero,
        "cnpj_orgao": orgao.get("cnpj"),
        "orgao": orgao.get("razaoSocial"),
        "uf": unidade.get("ufSigla"),
        "ibge": unidade.get("codigoIbge"),
        "municipio": unidade.get("municipioNome"),
        "modalidade": item.get("modalidadeId"),
        "modo_disputa": item.get("modoDisputaNome"),
        "objeto": item.get("objetoCompra"),
        "valor_estimado": item.get("valorTotalEstimado"),
        "publicada_em": item.get("dataPublicacaoPncp"),
        "abre_em": item.get("dataAberturaProposta"),
        "encerra_em": item.get("dataEncerramentoProposta"),
        "link_origem": item.get("linkSistemaOrigem"),
    }


def entradas(itens: list[dict], barramento: str, agora: datetime, campo_hora: str) -> list[dict]:
    """As entradas do PutEvents, uma por compra aberta."""
    return [
        {
            "EventBusName": barramento,
            "Source": FONTE,
            "DetailType": TIPO,
            "Detail": json.dumps(detalhe(item, campo_hora), ensure_ascii=False),
        }
        for item in itens
        if aberta(item, agora)
    ]


class PublicadorMemoria:
    """O publicador do teste: guarda as entradas numa lista."""

    def __init__(self) -> None:
        self.entradas: list[dict] = []

    def put_events(self, Entries: list[dict]) -> dict:  # o nome do argumento é o do boto3
        self.entradas.extend(Entries)
        return {"FailedEntryCount": 0, "Entries": [{"EventId": str(i)} for i in range(len(Entries))]}


def publicar(cliente_eventos, lista: list[dict]) -> dict:
    """Manda as entradas em lotes de 10 e devolve {'enviados': n, 'falhas': n}."""
    enviados = falhas = 0
    for inicio in range(0, len(lista), LOTE):
        lote = lista[inicio:inicio + LOTE]
        resposta = cliente_eventos.put_events(Entries=lote)
        recusados = int(resposta.get("FailedEntryCount") or 0)
        falhas += recusados
        enviados += len(lote) - recusados
    return {"enviados": enviados, "falhas": falhas}


def _entrada_do_alerta(barramento: str, tipo: str, detalhe_do_alerta: dict) -> dict:
    """A entrada do PutEvents de um alerta. A regra do barramento com este tipo manda o texto ao tópico de alerta."""
    return {
        "EventBusName": barramento,
        "Source": FONTE,
        "DetailType": tipo,
        "Detail": json.dumps(detalhe_do_alerta, ensure_ascii=False),
    }


def entrada_leitura_incompleta(barramento: str, detalhe_do_alerta: dict) -> dict:
    """O alerta do dia do Portal que continua incompleto no banco."""
    return _entrada_do_alerta(barramento, TIPO_LEITURA_INCOMPLETA, detalhe_do_alerta)


def entrada_arquivo_atrasado(barramento: str, detalhe_do_alerta: dict) -> dict:
    """O alerta do arquivo do mês de uma fonte fechada que não chegou ao S3 (contato/jobs/carga_fonte_fechada.py)."""
    return _entrada_do_alerta(barramento, TIPO_ARQUIVO_ATRASADO, detalhe_do_alerta)
