"""Cliente de leitura da API de consulta do PNCP (o portal nacional das compras públicas), só com a biblioteca padrão.

Entrada: a rota (publicacao ou atualizacao), o dia AAAAMMDD, o código da modalidade (8 é dispensa) e o número da página.
O que acontece: um GET em https://www.pncp.gov.br/api/consulta/v1/contratacoes/<rota>, com 50 itens por página (o máximo
da rota). O cliente espera 3 segundos entre um pedido e o seguinte, porque a medição do projeto em 17/10/2026 passou
com 1 pedido a cada 3 segundos e levou HTTP 429 em rajada, e tenta de novo com espera crescente em 429, em erro 5xx e
em queda de conexão. A API não tem webhook, fila nem assinatura (as 12 rotas da especificação lida em 13/11/2026 são
GET), então a leitura é sempre consulta.
Saída: uma Pagina com os itens, o total de páginas e o total de registros. HTTP 204 (sem conteúdo) vira página vazia.

A ordem medida em 13/11/2026: a rota publicacao devolve os itens em ordem crescente de dataPublicacaoPncp, e a rota
atualizacao em ordem crescente de dataAtualizacaoGlobal. O laço (laco.py) depende dessa ordem para ler só o fim da lista.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from carga_mapa import rodada

BASE = "https://www.pncp.gov.br/api/consulta/v1/contratacoes/"
# A lista de contratos por data de publicação (medida em 08/12/2026). Ela não separa por modalidade nem por UF, aceita
# até 500 itens por página (501 devolve HTTP 400) e vem em ordem crescente de dataPublicacaoPncp, como a de compras.
# Um pedido levou de 17 a 43 s, com 10 ou com 500 itens, então a página é a maior e o pedido espera 55 s em vez de 30.
BASE_CONTRATOS = "https://www.pncp.gov.br/api/consulta/v1/contratos"
ROTA_CONTRATOS = "contratos"
CAMPO_HORA = {"publicacao": "dataPublicacaoPncp", "atualizacao": "dataAtualizacaoGlobal",
              ROTA_CONTRATOS: "dataPublicacaoPncp"}
TAMANHO_PAGINA = 50
TAMANHO_PAGINA_CONTRATOS = 500
LIMITE_CONTRATOS_S = 55.0
# O tempo de uma página, com as repetições dentro (23/12/2026, item 0.1.18). O erro rápido (429, 503, conexão recusada) é repetido até 3 vezes,
# com pausa de 2, 4 e 8 s (carga_mapa/rodada.py). A repetição que passaria deste teto não começa, porque as margens das
# funções foram feitas para ele: três pedidos de 30 s que esgotam o tempo, ou dois de 55 s na lista de contratos.
LIMITE_S = 30.0
TETO_DA_PAGINA_S = 108.0
TETO_DA_PAGINA_CONTRATOS_S = 119.0
ESPERA_ENTRE_PEDIDOS_S = 3.0
USER_AGENT = "carga-mapa/1.0"


class FonteFora(RuntimeError):
    """O PNCP não respondeu depois de todas as tentativas. O laço para sem mexer no cursor e a rodada seguinte retoma."""


@dataclass(frozen=True)
class Pagina:
    numero: int
    total_paginas: int
    total_registros: int
    itens: list[dict] = field(default_factory=list)
    corpo: bytes = b""


def montar_url(rota: str, dia: str, modalidade: int, pagina: int, uf: str | None = None,
               tamanho: int | None = None, ate: str | None = None) -> str:
    """O endereço da consulta. O dia entra como início e fim, e a UF só entra quando a carga não é o Brasil inteiro. Com ate, o
    fim é outro dia, e a lista dos dias vem junta, em ordem de hora.

    Na rota contratos a modalidade e a UF não entram, porque a lista de contratos do PNCP não tem esses dois filtros."""
    if rota not in CAMPO_HORA:
        raise ValueError(f"rota desconhecida: {rota}")
    if rota == ROTA_CONTRATOS:
        return BASE_CONTRATOS + "?" + urllib.parse.urlencode(
            {"dataInicial": dia, "dataFinal": ate or dia, "pagina": pagina, "tamanhoPagina": tamanho or TAMANHO_PAGINA_CONTRATOS})
    tamanho = tamanho or TAMANHO_PAGINA
    parametros: dict[str, str | int] = {
        "dataInicial": dia,
        "dataFinal": ate or dia,
        "codigoModalidadeContratacao": modalidade,
        "pagina": pagina,
        "tamanhoPagina": tamanho,
    }
    if uf:
        parametros["uf"] = uf
    return BASE + rota + "?" + urllib.parse.urlencode(parametros)


BASE_PCA = "https://www.pncp.gov.br/api/consulta/v1/pca/atualizacao"
TAMANHO_PAGINA_PCA = 500
# A consulta do plano anual recusa janela de mais de 365 dias (HTTP 422, medido em 18/12/2026).
JANELA_MAXIMA_DIAS = 365


def montar_url_pca(cnpj: str, inicio: str, fim: str, pagina: int, tamanho: int = TAMANHO_PAGINA_PCA) -> str:
    """O endereço do plano anual de um órgão pela data de atualização (AAAAMMDD), em itens por página."""
    return BASE_PCA + "?" + urllib.parse.urlencode(
        {"dataInicio": inicio, "dataFim": fim, "cnpj": cnpj, "pagina": pagina, "tamanhoPagina": tamanho})


def montar_url_compras_do_orgao(cnpj: str, inicio: str, fim: str, modalidade: int, pagina: int,
                                tamanho: int = TAMANHO_PAGINA) -> str:
    """O endereço das compras que um órgão publicou entre duas datas (AAAAMMDD), de uma modalidade."""
    return BASE + "publicacao?" + urllib.parse.urlencode(
        {"dataInicial": inicio, "dataFinal": fim, "codigoModalidadeContratacao": modalidade, "cnpj": cnpj,
         "pagina": pagina, "tamanhoPagina": tamanho})


def montar_url_compras_do_municipio(ibge: str, inicio: str, fim: str, modalidade: int, pagina: int,
                                    tamanho: int = TAMANHO_PAGINA) -> str:
    """O endereço das compras que todos os órgãos de um município publicaram entre duas datas (AAAAMMDD), de uma modalidade.

    O parâmetro codigoMunicipioIbge é opcional e filtra pelo município da unidade administrativa do órgão (Manual das APIs de
    Consultas do PNCP, versão 1.0, seção 6.3, serviço Consultar Contratações por Data de Publicação)."""
    return BASE + "publicacao?" + urllib.parse.urlencode(
        {"dataInicial": inicio, "dataFinal": fim, "codigoModalidadeContratacao": modalidade, "codigoMunicipioIbge": ibge,
         "pagina": pagina, "tamanhoPagina": tamanho})


def buscar_http(url: str, limite_s: float = LIMITE_S) -> tuple[int, bytes]:
    """Um GET. Devolve o código HTTP e o corpo, e o erro HTTP vira código em vez de exceção."""
    pedido = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(pedido, timeout=limite_s) as resposta:
            return resposta.status, resposta.read()
    except urllib.error.HTTPError as erro:
        return erro.code, b""


def buscar_contratos(url: str) -> tuple[int, bytes]:
    """O GET da lista de contratos, que espera 55 s pela resposta."""
    return buscar_http(url, LIMITE_CONTRATOS_S)


def cliente_contratos() -> Cliente:
    """O cliente da lista de contratos: o mesmo intervalo entre pedidos e a espera maior por resposta."""
    return Cliente(buscar=buscar_contratos, limite_s=LIMITE_CONTRATOS_S, teto_da_pagina_s=TETO_DA_PAGINA_CONTRATOS_S)


class Cliente:
    """Lê páginas do PNCP respeitando o intervalo entre pedidos. buscar, dormir e relogio são trocados no teste."""

    def __init__(self, buscar: Callable[[str], tuple[int, bytes]] = buscar_http,
                 dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                 espera_s: float = ESPERA_ENTRE_PEDIDOS_S, tentativas: int = 1 + len(rodada.PAUSAS_S),
                 limite_s: float = LIMITE_S, teto_da_pagina_s: float = TETO_DA_PAGINA_S) -> None:
        self._buscar = buscar
        self._dormir = dormir
        self._relogio = relogio
        self._espera_s = espera_s
        self._tentativas = tentativas
        self._limite_s = limite_s
        self._teto_da_pagina_s = teto_da_pagina_s
        self._ultimo: float | None = None
        self.pedidos = 0

    def _respeitar_intervalo(self) -> None:
        if self._ultimo is not None:
            falta = self._espera_s - (self._relogio() - self._ultimo)
            if falta > 0:
                self._dormir(falta)
        self._ultimo = self._relogio()

    def pausar(self, segundos: float) -> None:
        """A pausa de quem chama o cliente antes de tentar de novo a página que falhou (a reserva e o robô usam)."""
        self._dormir(segundos)

    def pagina(self, rota: str, dia: str, modalidade: int, numero: int, uf: str | None = None, ate: str | None = None) -> Pagina:
        url = montar_url(rota, dia, modalidade, numero, uf, ate=ate)
        return self.ler_url(url, numero, f"{rota} dia {dia} modalidade {modalidade} pagina {numero}")

    def ler_url(self, url: str, numero: int, rotulo: str) -> Pagina:
        """O mesmo GET com intervalo, novas tentativas e página vazia em 204, para qualquer endereço de consulta do PNCP.

        O rotulo diz o que se lia e entra na mensagem do FonteFora, sem a URL."""
        motivo = "sem tentativa"
        comeco = self._relogio()
        for tentativa in range(self._tentativas):
            if tentativa:
                pausa = rodada.PAUSAS_S[tentativa - 1]
                if self._relogio() - comeco + pausa + self._limite_s > self._teto_da_pagina_s:
                    break
                self._dormir(pausa)
                rodada.anotar(tentativa + 1)
            self._respeitar_intervalo()
            self.pedidos += 1
            try:
                codigo, corpo = self._buscar(url)
            except (OSError, TimeoutError) as erro:  # queda de conexão, DNS, tempo esgotado
                motivo = f"{type(erro).__name__}: {erro}"
                continue
            if codigo == 204 or (codigo == 200 and not corpo):
                return Pagina(numero=numero, total_paginas=0, total_registros=0)
            if codigo == 200:
                dados = json.loads(corpo)
                return Pagina(
                    numero=numero,
                    total_paginas=int(dados.get("totalPaginas") or 0),
                    total_registros=int(dados.get("totalRegistros") or 0),
                    itens=list(dados.get("data") or []),
                    corpo=corpo,
                )
            motivo = f"HTTP {codigo}"
            if codigo != 429 and codigo < 500:
                break  # 400, 404 e 422 não mudam com outra tentativa
        raise FonteFora(f"PNCP {rotulo}: {motivo}")
