"""Quem assina o edital mais recente de cada prefeitura, e o e-mail de licitação publicado nele (fonte PNCP).

Entrada: as prefeituras do banco da instância (orgao.tipo = 'prefeitura', da carga da Receita) e a API pública do PNCP.
Processamento:
1- a consulta lista as compras publicadas na UF, fatiada por janela de datas. Cada pedido tenta de novo com espera
   crescente quando a conexão cai (em 19/10/2026, 9 das 39 consultas de busca caíram com connection reset), e a janela
   que cai mesmo assim é partida ao meio, até 1 dia. A janela é lida pela mesma função dos leitores da captação
   (laco.ler_novos, 24/12/2026): ela conta as compras que vieram, e a janela com menos que o total do Portal é lida de
   novo. Se a conta não bater outra vez, a janela fica pendente para a rodada seguinte, e o que veio vale.
2- para cada prefeitura, o leitor pega a compra mais recente que tem edital e baixa o arquivo do edital (o título
   com "edital" e sem "anexo"). Em 17/10/2026 o download levou 2,09 s e 2,71 MB por edital, na média de 12.
3- o texto vem do pdftotext (PDF), do word/document.xml (DOCX) ou dos PDFs de dentro do ZIP.
4- a regra lê o bloco depois da linha "Cidade, dd de mês de aaaa": o nome numa linha e o cargo na linha de baixo,
   pulando carimbo de assinatura digital, rodapé e número de página, e lendo coluna por coluna quando duas pessoas
   assinam lado a lado. Sem essa linha, ela tenta o bloco debaixo de uma linha de sublinhado e, por último, as
   linhas logo acima do título do Anexo I. Quando a regra não acha ninguém, a janela de 2 KB em volta da data vai ao
   Haiku 5.5, que devolve JSON. Sem chave, sem o SDK ou com o gestor de limite fechado, a chamada é pulada com aviso
   no log.
5- o e-mail de licitação é o endereço com mais sinal de licitação no texto (licitacao@ no nome, ou "licitação",
   "pregoeiro", "agente de contratação" na mesma linha ou na de cima). O endereço que parece de uma pessoa (tem a
   palavra de um nome lido no bloco ou nas linhas em volta, ou começa com um primeiro nome comum) não entra. O de
   domínio gratuito (gmail, hotmail) só entra com licitação, pregão, compras ou contratos no próprio endereço, e o
   resto só com a forma de caixa de setor (administracao@, prefeitura@). Sem sinal nenhum, não grava e-mail.
Saída: pessoa (fonte pncp, com cnpj_orgao e sem ibge) e a porta de e-mail do órgão com setor licitacao. Rodar de novo
atualiza as linhas sem duplicar, e o órgão cujo edital mais recente já foi lido não é baixado de novo. A porta que o
órgão já tinha por outra origem (a Receita, com setor institucional) fica como estava.
A fila: a prefeitura em que a tentativa não deu pessoa (sem edital, sem assinatura ou com a rede caída) fica com o
dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (pncp_assinatura.tentativa.<cnpj>) e vai para o fim da fila da rodada seguinte, atrás das que
nunca ficaram sem pessoa (comum.fila).
"""
from __future__ import annotations

import html
import http.client
import io
import json
import logging
import math
import random
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from carga_mapa import recusa_do_portal
from contato import db, limite, segredos
from contato.fontes import comum
from contato.fontes.receita import email_da_porta
from contato.fontes.tse import BASE_LEGAL_VENDA

LOG = logging.getLogger("contato.fontes.pncp_assinatura")

FONTE = "pncp"
URL_CONSULTA = "https://www.pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
URL_BUSCA = "https://www.pncp.gov.br/api/search/"
URL_COMPRA = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}"
URL_PAGINA = "https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}"

# A rede: 6 tentativas com espera de 2, 4, 8, 16 e 32 s (teto de 60 s), mais até 25% de sorteio para não bater junto.
TENTATIVAS = 6
ESPERA_BASE_S = 2.0
ESPERA_TETO_S = 60.0
TEMPO_LIMITE_S = 60.0
# A consulta das compras tenta cada pedido 3 vezes, com a mesma espera de 60 s por tentativa. Com 6, a janela que o
# Portal não respondia custava de 7 a 14 minutos, e em 13/12/2026 três delas levaram a tarefa ao teto de 1 hora.
TENTATIVAS_DA_CONSULTA = 3
# O teto da rodada, em segundos, que o job passa a levantar(). O Airflow sem servidor derruba a tarefa com 1 hora, sem
# deixar o job fechar. Com o teto, a rodada para de pedir aos 50 minutos, fecha com sucesso e deixa o resto para a
# rodada seguinte. A consulta das compras pode gastar até 70% dele (35 minutos), e o que sobra é das prefeituras.
TETO_DA_RODADA_S = 50 * 60.0
PARTE_DA_CONSULTA = 0.7
HTTP_DE_NOVO = {408, 425, 500, 502, 503, 504}
# A recusa do Portal: HTTP 403 ou 429, ou uma página HTML no lugar do JSON (bloqueio ou captcha), a mesma lista do
# carga_mapa/prorrogacao.py. A recusa não ganha nova tentativa: o leitor para de pedir na primeira, e o que faltou
# fica para a rodada seguinte. Em 14/12/2026 a consulta das compras recebeu HTTP 429 (Too Many Requests) desde o
# primeiro minuto, o leitor insistiu 3 vezes em cada pedido e partiu cada janela recusada em pedidos menores, e 32
# janelas de 1 dia sumiram da rodada sem ficar registradas em lugar nenhum.
HTTP_DE_RECUSA = {403, 429}
# A pausa entre dois pedidos da consulta das compras, em segundos. Com 0,3 s o Portal recusou pedidos em 11/12, 12/12
# e 14/12/2026. A rodada que recebe recusa dobra a pausa da rodada seguinte, até o teto, e a pausa não volta a cair
# sozinha. O valor que vale fica em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (pncp_assinatura.consulta).
PAUSA_DA_CONSULTA_S = 1.0
PAUSA_DA_CONSULTA_TETO_S = 8.0
# o ssl.SSLError entra porque a conexão TLS pode cair no meio da leitura do corpo (SSLEOFError), depois do urlopen
ERROS_DE_REDE = (ConnectionError, TimeoutError, socket.timeout, urllib.error.URLError, http.client.HTTPException,
                 ssl.SSLError)
TAMANHO_PAGINA = 50
PAGINAS_DA_JANELA = 10_000  # sem teto: quem para a consulta é o prazo da rede (Rede.prazo)
DIAS_DA_PROVA = 7  # a janela vazia é conferida até uma semana depois dela, e nesse tempo toda modalidade lida tem compra em Minas
FATIAS_BUSCA = (50, 25, 5)  # a página de 50 que cai vira 2 de 25, e a de 25 vira 5 de 5
MAXIMO_EDITAL_BYTES = 40 * 1024 * 1024
MAXIMO_ZIP_BYTES = 120 * 1024 * 1024
COMPRAS_POR_ORGAO = 3  # quantas compras recentes o leitor tenta até achar um edital com arquivo

# O modelo da janela: Haiku 5.5, a US$ 0,10 por milhão de tokens de entrada e US$ 0,50 por milhão de saída.
MODELO = "claude-haiku-5-5"
PRECO_ENTRADA_USD_MTOK = 0.10
PRECO_SAIDA_USD_MTOK = 0.50
JANELA_BYTES = 2048
SEGREDO = "anthropic"
CHAVE_META = "pncp_assinatura"  # o prefixo das chaves deste leitor em identidade_do_banco_e_ponto_de_parada_de_cada_fonte
INSTRUCAO_MODELO = (
    "Você lê um trecho de edital de licitação de uma prefeitura brasileira. Devolva quem assina o edital: o nome de "
    "cada pessoa exatamente como está escrito no trecho e o cargo escrito junto do nome. Ignore carimbo de assinatura "
    "digital, CPF, telefone, endereço, cabeçalho e rodapé da prefeitura. Quando o trecho não tem bloco de assinatura, "
    "devolva a lista vazia. Nunca devolva nome que não esteja escrito no trecho."
)
ESQUEMA_MODELO = {
    "type": "object",
    "properties": {
        "assinaturas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"nome": {"type": "string"}, "cargo": {"type": "string"}},
                "required": ["nome", "cargo"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["assinaturas"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------------------------------------------------
# 1. Rede: pedido com nova tentativa e espera crescente
# ---------------------------------------------------------------------------------------------------------------------


class FalhaDeRede(RuntimeError):
    """O pedido caiu em todas as tentativas. Quem chamou decide se fatia a consulta ou registra a perda."""

    def __init__(self, url: str, tentativas: int, ultimo: BaseException | None):
        self.url, self.tentativas, self.ultimo = url, tentativas, ultimo
        super().__init__(f"{url}: {tentativas} tentativas, a ultima com {type(ultimo).__name__}: {ultimo}")


class ArquivoGrande(RuntimeError):
    """O arquivo passa do teto de bytes e não é baixado."""


class Recusa(RuntimeError):
    """O Portal recusou o pedido (HTTP_DE_RECUSA, ou HTML no lugar do JSON). Nenhuma tentativa nova sai: quem chamou
    para de pedir e deixa o resto para a rodada seguinte. `espera_pedida` é o cabeçalho Retry-After, quando vem."""

    def __init__(self, url: str, codigo: int, espera_pedida: str | None = None):
        self.url, self.codigo, self.espera_pedida = url, codigo, espera_pedida
        super().__init__(f"{url}: o Portal recusou com HTTP {codigo}"
                         + (f" e pediu espera de {espera_pedida}" if espera_pedida else ""))


@dataclass
class Resposta:
    corpo: bytes
    status: int
    tentativas: int
    dado: Any = None


def _abrir(url: str, limite_s: float, maximo_bytes: int | None) -> tuple[int, bytes]:
    pedido = urllib.request.Request(url, headers={"User-Agent": comum.USER_AGENT, "Accept": "application/json, */*"})
    with urllib.request.urlopen(pedido, timeout=limite_s) as resposta:
        tamanho = int(resposta.headers.get("Content-Length") or 0)
        if maximo_bytes and tamanho > maximo_bytes:
            raise ArquivoGrande(f"{url}: {tamanho} bytes, acima do teto de {maximo_bytes}")
        corpo = resposta.read(maximo_bytes + 1) if maximo_bytes else resposta.read()
        if maximo_bytes and len(corpo) > maximo_bytes:
            raise ArquivoGrande(f"{url}: acima do teto de {maximo_bytes} bytes")
        return resposta.status, corpo


def espera(tentativa: int, base_s: float = ESPERA_BASE_S, teto_s: float = ESPERA_TETO_S,
           sorteio: Callable[[], float] = random.random) -> float:
    """A espera depois da tentativa n (1, 2, 3...): base vezes 2 elevado a n-1, mais até 25% de sorteio, com teto."""
    return min(teto_s, base_s * 2 ** (tentativa - 1) * (1 + 0.25 * sorteio()))


def _ler_json(corpo: bytes) -> Any:
    return json.loads(corpo) if corpo.strip() else None


class TetoDeTempo(RuntimeError):
    """O prazo da rede passou (Rede.prazo). Nenhum pedido novo sai, e quem chamou fecha a rodada com o que já tem."""


@dataclass
class Rede:
    """O cliente HTTP do leitor. Nos testes, `abrir` e `dormir` são trocados por funções falsas e nada vai à rede."""

    abrir: Callable[[str, float, int | None], tuple[int, bytes]] = _abrir
    dormir: Callable[[float], None] = time.sleep
    tentativas: int = TENTATIVAS
    espera_base_s: float = ESPERA_BASE_S
    espera_teto_s: float = ESPERA_TETO_S
    limite_s: float = TEMPO_LIMITE_S
    pausa_s: float = 0.0  # cortesia entre um pedido e outro
    sorteio: Callable[[], float] = random.random
    pedidos: int = 0
    tentativas_extra: int = 0
    falhas: int = 0
    recusas: int = 0
    espera_pedida: str | None = None  # o Retry-After da última recusa, para o resumo da rodada
    erros: dict[str, int] = field(default_factory=dict)
    relogio: Callable[[], float] = time.monotonic
    prazo: float | None = None  # o instante do relógio a partir do qual nenhuma tentativa nova sai (TetoDeTempo)
    declarados: Any = None  # o menor e o maior total que o Portal declarou para cada janela (pncp.Declarados)

    def fora_do_prazo(self) -> bool:
        return self.prazo is not None and self.relogio() >= self.prazo

    def pedir(self, url: str, *, maximo_bytes: int | None = None, ler: Callable[[bytes], Any] | None = None,
              tentativas: int | None = None) -> Resposta:
        """Devolve a resposta e quantas tentativas ela levou. Levanta FalhaDeRede quando todas caem. `tentativas` baixa
        o número de tentativas só deste pedido. Com o prazo vencido, levanta TetoDeTempo antes de cada tentativa, então
        o que passa do prazo é no máximo uma tentativa que já estava no ar.

        Tenta de novo em queda de conexão (connection reset, fim de conexão sem resposta, tempo esgotado, corpo cortado,
        TLS que cai no meio do corpo), em HTTP 408, 425 e 5xx, e quando `ler` não consegue ler o corpo (JSON cortado
        no meio). O certificado recusado não ganha nova tentativa, porque não melhora com o tempo. A recusa do Portal
        (HTTP 403 ou 429, ou HTML no lugar do JSON) levanta Recusa na primeira vez, sem nova tentativa."""
        if self.pausa_s and self.pedidos:
            self.dormir(self.pausa_s)
        self.pedidos += 1
        ultimo: BaseException | None = None
        limite = min(self.tentativas, tentativas) if tentativas else self.tentativas
        for n in range(1, limite + 1):
            if self.fora_do_prazo():
                raise TetoDeTempo(url)
            try:
                status, corpo = self.abrir(url, self.limite_s, maximo_bytes)
                if ler and corpo.lstrip()[:1] == b"<":  # pediu JSON e veio página: bloqueio ou captcha
                    raise self._recusa(url, status, None)
                dado = ler(corpo) if ler else None
                self.tentativas_extra += n - 1
                return Resposta(corpo, status, n, dado)
            except urllib.error.HTTPError as erro:
                if erro.code in HTTP_DE_RECUSA:
                    raise self._recusa(url, erro.code, erro.headers.get("Retry-After") if erro.headers else None) from None
                if erro.code not in HTTP_DE_NOVO:
                    raise
                ultimo = erro
            except ssl.SSLCertVerificationError:
                raise
            except ERROS_DE_REDE as erro:
                ultimo = erro
            except ValueError as erro:  # o JSON veio cortado
                ultimo = erro
            nome = type(ultimo).__name__
            self.erros[nome] = self.erros.get(nome, 0) + 1
            if n < limite:
                self.dormir(espera(n, self.espera_base_s, self.espera_teto_s, self.sorteio))
        self.tentativas_extra += limite - 1
        self.falhas += 1
        raise FalhaDeRede(url, limite, ultimo)

    def _recusa(self, url: str, codigo: int, espera_pedida: str | None) -> Recusa:
        self.recusas += 1
        self.espera_pedida = espera_pedida
        nome = f"recusa HTTP {codigo}"
        self.erros[nome] = self.erros.get(nome, 0) + 1
        return Recusa(url, codigo, espera_pedida)

    def json(self, url: str, *, tentativas: int | None = None) -> Resposta:
        return self.pedir(url, ler=_ler_json, tentativas=tentativas)


# ---------------------------------------------------------------------------------------------------------------------
# 2. Consulta das compras, fatiada por janela de datas
# ---------------------------------------------------------------------------------------------------------------------


def url_consulta(inicio: date, fim: date, modalidade: int, uf: str, pagina: int, tamanho: int = TAMANHO_PAGINA) -> str:
    parametros = {
        "dataInicial": inicio.strftime("%Y%m%d"), "dataFinal": fim.strftime("%Y%m%d"),
        "codigoModalidadeContratacao": modalidade, "uf": uf, "pagina": pagina, "tamanhoPagina": tamanho,
    }
    return f"{URL_CONSULTA}?{urllib.parse.urlencode(parametros)}"


Janela = tuple[str, str, int]  # (início, fim, modalidade), as datas em AAAA-MM-DD


@dataclass
class Coleta:
    """O que a consulta trouxe: as compras por numeroControlePNCP, as janelas lidas, as perdidas e as pendentes, que
    são todas as que ficam para a rodada seguinte (a perdida, a recusada, a que o teto de tempo não deixou pedir e a que
    veio com menos compras que o total do Portal)."""

    compras: dict[str, dict] = field(default_factory=dict)
    janelas_lidas: int = 0
    janelas_partidas: int = 0
    janelas_relidas: int = 0  # a conta não bateu na primeira leitura
    vazias_sem_prova: int = 0  # veio vazia, e a pergunta até o fim do período também: não vale como lida, e a rodada seguinte pergunta de novo
    sem_conta: dict[Janela, int] = field(default_factory=dict)  # relida, e ainda assim com menos compras que o total: quantas
    perdas: list[Janela] = field(default_factory=list)  # a janela de 1 dia que caiu em todas as tentativas
    pendentes: list[Janela] = field(default_factory=list)  # tudo que a rodada seguinte pede primeiro, perdas incluídas
    recusados: dict[str, str] = field(default_factory=dict)  # "dia modalidade" que o Portal não entregou, com a marca da regra comum
    recusada: bool = False  # o Portal recusou um pedido, e a consulta parou ali
    parou_no_teto: bool = False  # o prazo da rede venceu, e a consulta parou ali

    @property
    def para_a_proxima(self) -> int:
        return len(self.pendentes)


def janelas(inicio: date, fim: date, dias: int) -> list[tuple[date, date]]:
    """Partes de `dias` dias, do início ao fim, as duas pontas inclusive."""
    saida, atual = [], inicio
    while atual <= fim:
        ate = min(fim, atual + timedelta(days=dias - 1))
        saida.append((atual, ate))
        atual = ate + timedelta(days=1)
    return saida


class _ClienteDaJanela:
    """Uma janela de datas com a cara do cliente que laco.ler_novos usa. Cada página sai pela Rede deste leitor, com as
    tentativas, a pausa, o prazo e a recusa dela. Com ate, é a outra pergunta da janela vazia, do começo dela até essa data:
    ela tem uma tentativa só, e a que cai não prova nada, então vale como vazia."""

    def __init__(self, rede: Rede, inicio: date, fim: date, uf: str) -> None:
        self.rede, self.inicio, self.fim, self.uf = rede, inicio, fim, uf

    def pagina(self, rota: str, dia: str, modalidade: int, numero: int, uf: str | None = None, ate: str | None = None):
        from carga_mapa import pncp

        self.rede.declarados = self.rede.declarados or pncp.Declarados()
        fim = date(int(ate[:4]), int(ate[4:6]), int(ate[6:])) if ate else self.fim
        try:
            dado = self.rede.json(url_consulta(self.inicio, fim, modalidade, self.uf, numero),
                                  tentativas=1 if ate else TENTATIVAS_DA_CONSULTA).dado or {}
        except FalhaDeRede:
            if not ate:
                raise
            dado = {}
        pagina = pncp.Pagina(numero=numero, total_paginas=int(dado.get("totalPaginas") or 0),
                             total_registros=int(dado.get("totalRegistros") or 0), itens=list(dado.get("data") or []))
        return pagina if ate else self.rede.declarados.anota(rota, modalidade, f"{self.inicio} a {self.fim}", pagina)


def _ler_janela(rede: Rede, inicio: date, fim: date, modalidade: int, uf: str, ate_o_fim: date) -> dict:
    """A janela inteira pela função que os leitores da captação usam para dar um dia por lido (laco.ler_novos com fecha).

    A lista anda enquanto é lida, e uma página pode vir vazia por engano. A função conta as compras diferentes que vieram e
    devolve em 'faltam' quantas o Portal declarou a mais. O dia que ela recebe é o último da janela, para a outra pergunta da
    lista vazia ir do começo da janela até DIAS_DA_PROVA depois dela, sem passar do último dia da consulta (ate_o_fim). A
    página vazia no meio da lista, ou a janela vazia de um período que tem compra, é queda do Portal, e sai como FalhaDeRede."""
    # aqui dentro, porque o pacote das funções do piloto de compras usa este arquivo e não leva o laco.py
    from carga_mapa import laco, pncp

    try:
        return laco.ler_novos(_ClienteDaJanela(rede, inicio, fim, uf), "publicacao", fim.strftime("%Y%m%d"), modalidade, None,
                              paginas_max=PAGINAS_DA_JANELA, fecha=min(ate_o_fim, fim + timedelta(days=DIAS_DA_PROVA)))
    except pncp.FonteFora as erro:
        raise FalhaDeRede(url_consulta(inicio, fim, modalidade, uf, 1), 1, erro) from None


def toca(janela: tuple[date, date, int], pendentes: Iterable[Janela]) -> bool:
    """A janela cobre algum dia de uma pendente da mesma modalidade."""
    de, ate, modalidade = janela
    return any(m == modalidade and inicio <= ate.isoformat() and de.isoformat() <= fim for inicio, fim, m in pendentes)


def dias_da_janela(janela: tuple[date, date, int]) -> list[str]:
    """Cada dia da janela com a modalidade. A recusa fica guardada assim, porque o período anda e as janelas de amanhã são outras."""
    de, ate, modalidade = janela
    return [f"{(de + timedelta(days=n)).isoformat()} {modalidade}" for n in range((ate - de).days + 1)]


def ordem_da_consulta(inicio: date, fim: date, modalidades: Iterable[int], fatia_dias: int,
                      primeiro: Iterable[Janela] = (), recusados: Mapping[str, str] | None = None) -> list[tuple[date, date, int]]:
    """As janelas da rodada, de todas as modalidades. As que cobrem um dia pendente da rodada anterior vão na frente,
    para a consulta que para cedo todo dia (recusa ou teto) não deixar sempre os mesmos dias sem leitura. As que cobrem um dia
    que o Portal não entregou vão no fim (25/12/2026), a mais recusada por último, porque elas também são pendentes, e na
    frente parariam a consulta de novo."""
    primeiro, recusados = list(primeiro), recusados or {}
    todas = [(de, ate, int(m)) for m in modalidades for de, ate in janelas(inicio, fim, fatia_dias)]
    # a ordenação mantém a ordem dentro de cada grupo
    return sorted(todas, key=lambda janela: (max(recusa_do_portal.quantas(recusados.get(dia)) for dia in dias_da_janela(janela)),
                                             not toca(janela, primeiro)))


def consultar_janelas(rede: Rede, fila: list[tuple[date, date, int]], uf: str, coleta: Coleta) -> Coleta:
    """Lê as janelas na ordem da fila. A janela que cai depois de todas as tentativas é partida ao meio, até 1 dia, e
    a de 1 dia que cai entra em `perdas` e em `pendentes`. A consulta para de pedir em dois casos, e em nenhum deles
    insiste: quando o Portal recusa um pedido (Recusa) e quando o prazo da rede vence (TetoDeTempo). A janela recusada de
    novo, noutra rodada, não para mais a consulta, pela regra comum de carga_mapa/recusa_do_portal.py, e continua pendente. A janela em que
    parou e as que faltavam entram em `pendentes`, e as compras já lidas continuam valendo. A janela em que vieram menos
    compras que o total do Portal é lida de novo, e a que continua assim também entra em `pendentes`. Vale a regra dos outros
    leitores para a lista vazia: a que o Portal não prova não é dada por lida, e não apaga a falta que a primeira leitura contou."""
    resto = list(reversed(fila))
    ate_o_fim = max((ate for _, ate, _ in fila), default=None)
    marcar = recusa_do_portal.em_dicionario(coleta.recusados, db.agora_iso())
    recusas = recusa_do_portal.Recusas(lambda janela, motivo, seguida: max(
        [marcar(dia, motivo, seguida) for dia in dias_da_janela(janela)], key=lambda marcas: tuple(map(recusa_do_portal.quantas, marcas))))

    def ficam() -> list[Janela]:
        return [(de.isoformat(), ate.isoformat(), m) for de, ate, m in reversed(resto)]

    if coleta.recusada or coleta.parou_no_teto:  # a consulta já parou nesta rodada: nenhum pedido novo sai
        coleta.pendentes += ficam()
        return coleta
    while resto:
        de, ate, modalidade = resto[-1]
        try:
            lida = _ler_janela(rede, de, ate, modalidade, uf, ate_o_fim)
            _guardar(coleta, lida["novos"])
            if lida["faltam"]:
                coleta.janelas_relidas += 1
                outra = _ler_janela(rede, de, ate, modalidade, uf, ate_o_fim)
                _guardar(coleta, outra["novos"])
                lida = lida if outra["vazia"] else outra  # esta janela tem compra: a releitura vazia não apaga a falta
        except TetoDeTempo:
            coleta.parou_no_teto = True
            coleta.pendentes += ficam()
            LOG.warning("PNCP: o teto de tempo parou a consulta da modalidade %s em %s: %s janelas ficam para a proxima "
                        "rodada", modalidade, de, len(resto))
            return coleta
        except Recusa as erro:
            if recusas.recusou((de, ate, modalidade), str(erro), do_robo=erro.codigo != 403):
                resto.pop()
                coleta.pendentes.append((de.isoformat(), ate.isoformat(), modalidade))
                LOG.warning("PNCP: o Portal recusou de novo a janela %s a %s da modalidade %s, e a consulta segue sem ela: %s", de, ate, modalidade, erro)
                continue
            coleta.recusada = True
            coleta.pendentes += ficam()
            LOG.warning("PNCP: o Portal recusou a consulta da modalidade %s em %s, e a consulta parou sem insistir: %s "
                        "janelas ficam para a proxima rodada (%s)", modalidade, de, len(resto), erro)
            return coleta
        except FalhaDeRede as erro:
            resto.pop()
            dias = (ate - de).days + 1
            if dias == 1:
                LOG.warning("PNCP: janela %s de modalidade %s perdida, fica para a proxima rodada: %s", de, modalidade, erro)
                coleta.perdas.append((de.isoformat(), ate.isoformat(), modalidade))
                coleta.pendentes.append((de.isoformat(), ate.isoformat(), modalidade))
                recusas.recusou((de, ate, modalidade), str(erro))  # a consulta segue, e amanhã esta janela vem por último
                continue
            meio = de + timedelta(days=dias // 2 - 1)
            coleta.janelas_partidas += 1
            resto += [(meio + timedelta(days=1), ate, modalidade), (de, meio, modalidade)]
            continue
        resto.pop()
        recusas.leu()
        for dia in dias_da_janela((de, ate, modalidade)):
            coleta.recusados.pop(dia, None)
        if lida["vazia"] == "sem prova":
            coleta.vazias_sem_prova += 1
            LOG.warning("PNCP: a janela %s a %s da modalidade %s veio vazia sem prova, e a proxima rodada pergunta de novo", de, ate, modalidade)
            continue
        coleta.janelas_lidas += 1
        if lida["faltam"]:
            janela = (de.isoformat(), ate.isoformat(), modalidade)
            coleta.sem_conta[janela] = lida["faltam"]
            coleta.pendentes.append(janela)
            LOG.warning("PNCP: a janela %s a %s da modalidade %s veio 2 vezes com menos compras que o total do Portal (faltam %s), "
                        "e fica para a proxima rodada", de, ate, modalidade, lida["faltam"])
    return coleta


def _guardar(coleta: Coleta, itens: list[dict]) -> None:
    for item in itens:
        chave = item.get("numeroControlePNCP") or f"{_cnpj(item)}-{item.get('anoCompra')}-{item.get('sequencialCompra')}"
        coleta.compras[chave] = item


def consultar(rede: Rede, inicio: date, fim: date, modalidade: int, uf: str, *, fatia_dias: int = 7,
              coleta: Coleta | None = None) -> Coleta:
    """Lê as compras de uma modalidade publicadas entre início e fim, pelas regras de consultar_janelas."""
    return consultar_janelas(rede, ordem_da_consulta(inicio, fim, (modalidade,), fatia_dias), uf, coleta or Coleta())


# O que a consulta de uma rodada deixa para a seguinte, numa linha de identidade_do_banco_e_ponto_de_parada_de_cada_fonte
# (pncp_assinatura.consulta, em JSON): as janelas pendentes e a pausa entre pedidos. A linha é trocada a cada rodada e
# nunca apagada, porque o usuário restrito da nuvem não apaga linha.
CHAVE_DA_CONSULTA = "pncp_assinatura.consulta"


def ler_estado_da_consulta(con: db.Conexao) -> tuple[list[Janela], float]:
    """(as janelas pendentes da rodada anterior, a pausa entre pedidos desta). Sem linha, ou com a linha ilegível,
    vale lista vazia e PAUSA_DA_CONSULTA_S."""
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                        (CHAVE_DA_CONSULTA,)).fetchone()
    try:
        estado = json.loads(linha[0]) if linha else {}
        pendentes = [(str(de), str(ate), int(m)) for de, ate, m in estado.get("pendentes") or []]
        pausa = float(estado.get("pausa_s") or PAUSA_DA_CONSULTA_S)
    except (ValueError, TypeError):
        LOG.warning("PNCP: a linha %s nao pode ser lida, e a consulta comeca sem pendentes", CHAVE_DA_CONSULTA)
        return [], PAUSA_DA_CONSULTA_S
    return pendentes, min(PAUSA_DA_CONSULTA_TETO_S, max(PAUSA_DA_CONSULTA_S, pausa))


def ler_recusados_da_consulta(con: db.Conexao, inicio: date) -> dict[str, str]:
    """Os dias do período que o Portal não entregou nas rodadas anteriores, cada um com a marca."""
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                        (CHAVE_DA_CONSULTA,)).fetchone()
    try:
        recusados = dict((json.loads(linha[0]) if linha else {}).get("recusados") or {})
    except (ValueError, TypeError, AttributeError):
        return {}
    return {dia: marca for dia, marca in recusados.items() if dia[:10] >= inicio.isoformat()}


def gravar_estado_da_consulta(con: db.Conexao, coleta: Coleta, pausa_s: float, dia: str) -> None:
    valor = json.dumps({"dia": dia, "pausa_s": pausa_s, "recusada": coleta.recusada, "parou_no_teto": coleta.parou_no_teto,
                        "pendentes": [list(j) for j in coleta.pendentes], "recusados": coleta.recusados}, ensure_ascii=False)
    with db.escrever(con):
        con.execute(
            "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
            "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (CHAVE_DA_CONSULTA, valor))


def _cnpj(compra: dict) -> str:
    return comum.PADRAO_SO_DIGITOS.sub("", str((compra.get("orgaoEntidade") or {}).get("cnpj") or ""))


def mais_recentes(compras: Iterable[dict], cnpjs: set[str]) -> dict[str, list[dict]]:
    """{cnpj: compras do órgão, da publicação mais recente para a mais antiga}, só dos cnpjs pedidos."""
    por_orgao: dict[str, list[dict]] = {}
    for compra in compras:
        cnpj = _cnpj(compra)
        if cnpj in cnpjs and compra.get("anoCompra") and compra.get("sequencialCompra"):
            por_orgao.setdefault(cnpj, []).append(compra)
    for lista in por_orgao.values():
        lista.sort(key=lambda c: (str(c.get("dataPublicacaoPncp") or ""), int(c.get("sequencialCompra") or 0)), reverse=True)
    return por_orgao


# ---------------------------------------------------------------------------------------------------------------------
# 3. Busca por termo (a API de busca das 39 consultas de 19/10), fatiada por tamanho de página
# ---------------------------------------------------------------------------------------------------------------------


def url_busca(termo: str, tipo: str, pagina: int, tamanho: int = TAMANHO_PAGINA) -> str:
    parametros = {"q": termo, "tipos_documento": tipo, "ordenacao": "-data", "tam_pagina": tamanho, "status": "todos",
                  "pagina": pagina}
    return f"{URL_BUSCA}?{urllib.parse.urlencode(parametros)}"


@dataclass
class Busca:
    termo: str
    tipo: str
    total: int | None = None
    itens: list[dict] = field(default_factory=list)
    pedidos: int = 0
    tentativas: int = 0
    maior_tentativa: int = 0
    fatiadas: int = 0
    perdas: list[tuple[int, int]] = field(default_factory=list)  # (primeiro item, quantos) que não vieram


def _bloco_busca(rede: Rede, busca: Busca, inicio: int, tamanho: int) -> list[dict]:
    """Os itens de inicio a inicio+tamanho-1. Quando a página cai, pede o mesmo trecho em páginas menores."""
    try:
        resposta = rede.json(url_busca(busca.termo, busca.tipo, inicio // tamanho + 1, tamanho))
    except FalhaDeRede:
        busca.pedidos += 1
        busca.tentativas += rede.tentativas
        busca.maior_tentativa = max(busca.maior_tentativa, rede.tentativas)
        menores = [t for t in FATIAS_BUSCA if t < tamanho and tamanho % t == 0]
        if not menores:
            busca.perdas.append((inicio, tamanho))
            return []
        busca.fatiadas += 1
        menor = menores[0]
        return [item for parte in range(inicio, inicio + tamanho, menor) for item in _bloco_busca(rede, busca, parte, menor)]
    busca.pedidos += 1
    busca.tentativas += resposta.tentativas
    busca.maior_tentativa = max(busca.maior_tentativa, resposta.tentativas)
    dado = resposta.dado or {}
    if busca.total is None and dado.get("total") is not None:
        busca.total = int(dado["total"])
    return list(dado.get("items") or [])


def buscar(rede: Rede, termo: str, tipo: str, *, paginas_max: int = 20) -> Busca:
    """Lê até `paginas_max` páginas de 50 da busca do PNCP. A página que cai é pedida de novo em pedaços menores."""
    busca = Busca(termo, tipo)
    busca.itens += _bloco_busca(rede, busca, 0, TAMANHO_PAGINA)
    if busca.total is None:
        return busca
    paginas = min(paginas_max, math.ceil(busca.total / TAMANHO_PAGINA))
    for pagina in range(2, paginas + 1):
        busca.itens += _bloco_busca(rede, busca, (pagina - 1) * TAMANHO_PAGINA, TAMANHO_PAGINA)
    return busca


# ---------------------------------------------------------------------------------------------------------------------
# 4. O edital: qual arquivo, download e texto
# ---------------------------------------------------------------------------------------------------------------------

TITULO_NAO_EDITAL = re.compile(r"anexo|termo de refer|estudo|\betp\b|minuta|aviso|errata|impugna|esclarec|planilha|projeto",
                               re.IGNORECASE)


def escolher_edital(arquivos: Iterable[dict]) -> dict | None:
    """O documento do edital: tipo Edital com "edital" no título e sem "anexo", senão o primeiro do tipo Edital."""
    ativos = sorted((a for a in arquivos or [] if a.get("statusAtivo", True)),
                    key=lambda a: int(a.get("sequencialDocumento") or 0))
    do_tipo = [a for a in ativos if "edital" in str(a.get("tipoDocumentoNome") or "").lower()]
    for arquivo in do_tipo:
        titulo = str(arquivo.get("titulo") or "")
        if "edital" in titulo.lower() and not TITULO_NAO_EDITAL.search(titulo):
            return arquivo
    return do_tipo[0] if do_tipo else None


def url_arquivo(cnpj: str, ano: int | str, seq: int | str, documento: int | str) -> str:
    return URL_COMPRA.format(cnpj=cnpj, ano=ano, seq=seq) + f"/arquivos/{documento}"


def _pdftotext() -> str | None:
    return shutil.which("pdftotext") or next(
        (p for p in ("/opt/homebrew/bin/pdftotext", "/usr/local/bin/pdftotext", "/usr/bin/pdftotext") if Path(p).exists()),
        None,
    )


def texto_pdf(corpo: bytes, programa: str | None = None) -> str:
    """O texto do PDF pelo pdftotext -layout, que mantém o nome e o cargo em linhas separadas. Sem o programa, vazio."""
    programa = programa or _pdftotext()
    if not programa:
        LOG.warning("pdftotext nao encontrado: o PDF fica sem texto (instale o poppler)")
        return ""
    with tempfile.TemporaryDirectory(prefix="pncp_") as pasta:
        arquivo = Path(pasta) / "edital.pdf"
        arquivo.write_bytes(corpo)
        try:
            saida = subprocess.run([programa, "-layout", "-enc", "UTF-8", str(arquivo), "-"], capture_output=True,
                                   timeout=180, check=False)
        except subprocess.TimeoutExpired:
            LOG.warning("pdftotext passou de 180 s: o PDF fica sem texto")
            return ""
        except OSError as erro:
            LOG.warning("pdftotext nao rodou (%s): o PDF fica sem texto", erro)
            return ""
    return saida.stdout.decode("utf-8", errors="replace")


def texto_docx(arquivo_zip: zipfile.ZipFile) -> str:
    xml = arquivo_zip.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>|<w:br/>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def texto_do_arquivo(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_pdf) -> str:
    """O texto de um PDF, de um DOCX ou dos PDFs e DOCX de dentro de um ZIP (como o de Itapagipe em 17/10)."""
    if corpo[:4] == b"%PDF":
        return pdf(corpo)
    if corpo[:2] != b"PK":
        return ""
    try:
        arquivo_zip = zipfile.ZipFile(io.BytesIO(corpo))
        if sum(info.file_size for info in arquivo_zip.infolist()) > MAXIMO_ZIP_BYTES:
            LOG.warning("ZIP com mais de %s bytes descompactados: pulado", MAXIMO_ZIP_BYTES)
            return ""
        if "word/document.xml" in arquivo_zip.namelist():
            return texto_docx(arquivo_zip)
        partes = []
        for nome in sorted(arquivo_zip.namelist()):
            if nome.lower().endswith((".pdf", ".docx")):
                partes.append(texto_do_arquivo(arquivo_zip.read(nome), pdf=pdf))
        return "\f".join(p for p in partes if p)
    except (zipfile.BadZipFile, KeyError, OSError) as erro:
        LOG.warning("arquivo compactado ilegivel: %s", erro)
        return ""


# ---------------------------------------------------------------------------------------------------------------------
# 5. O bloco de assinatura pela regra
# ---------------------------------------------------------------------------------------------------------------------

# o PDF às vezes parte o mês com um espaço ("02 de o utubro de 2026", Inimutaba): cada letra aceita um espaço depois
MESES = "|".join(
    r"\s?".join("[cç]" if letra == "ç" else letra for letra in mes)
    for mes in ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
                "novembro", "dezembro")
)
DATA_DO_BLOCO = re.compile(
    r"^\s*(?P<local>(?-i:[A-ZÀ-Ý])[^\d,;:()\[\]]{1,70}?)\s*(?:[/-]\s*MG\b|[/-]\s*Minas Gerais)?\s*,\s*(?:em\s+)?"
    rf"(?P<data>\d{{1,2}}º?\s+de\s+(?:{MESES})\s+de\s+\d{{4}}|\d{{1,2}}/\d{{1,2}}/\d{{4}}|"
    r"data\s+da\s+assinatura(?:\s+(?:eletr[oô]nica|digital))?)\s*[.,]?\s*$",
    re.IGNORECASE,
)
TRACO = "\u2013\u2014"  # meia-risca e travessão do PDF, escritos por código de escape
SO_TRACO = re.compile(rf"^[\s_.\-{TRACO}=*]+$")
FIM_DO_BLOCO = re.compile(r"^\s*(anexo\b|para verificar|termo de refer|estudo t[eé]cnico|minuta\b)", re.IGNORECASE)
RUIDO = re.compile(
    r"\d|@|www\.|https?:|\[cpf\]|\[telefone\]|\boab\b|assinad[oa]|digital(mente)? por|\bdados:|certificado|"
    r"prefeitura|munic[ií]pio de|estado de minas|minas gerais|poder executivo|\bcnpj\b|endere[cç]o|\bcep\b|"
    r"telefone|\bfone\b|e-mail|p[aá]gina|^\s*pra[cç]a\b|^\s*(rua|avenida|av\.)\s|"
    # o carimbo da assinatura digital do Foxit e do ICP-Brasil (Três Pontas)
    r"\b(nd|ou|cn|o|c)=|icp-brasil|raz[aã]o:|localiza[cç][aã]o:|foxit|eu sou o autor|^\s*documento\s*$",
    re.IGNORECASE,
)
CONECTORES = {"de", "da", "do", "das", "dos", "e", "d'", "del", "di", "du"}
NAO_E_NOME = re.compile(
    r"\b(secretaria|prefeitura|munic[ií]pio|municipal|estado|departamento|setor|divis[aã]o|comiss[aã]o|edital|anexo|"
    r"preg[aã]o|processo|contrato|licita\w*|termo|ata|pregoeir[oa]|agente|autoridade|equipe|gabinete|c[aâ]mara|"
    r"atenciosamente|respons[aá]vel|assinatura|representante|empresa|contratante|contratad[oa]|testemunhas?|"
    r"publique-se|cumpra-se|registre-se|homologo|aprovo|ratifico|local|data|nome|cargo|"
    # o nome da pasta quebrado em duas linhas ("Secretaria Municipal de" e "Administração e Finanças", Minduri)
    r"administra[cç][aã]o|finan[cç]as|sa[uú]de|educa[cç][aã]o|obras|servi[cç]os|p[uú]blic[oa]s|cultura|turismo|"
    r"esportes?|lazer|ambiente|assist[eê]ncia|social|planejamento|desenvolvimento|fazenda|governo|gest[aã]o|"
    r"agricultura|transportes?|tr[aâ]nsito|habita[cç][aã]o|infraestrutura|seguran[cç]a|compras|suprimentos|"
    r"patrim[oô]nio|procuradoria|controladoria|jur[ií]dic[oa]|tesouraria|contabilidade|almoxarifado|estradas|"
    # o papel no contrato embaixo do cargo ("Fiscal Administrativa", Ouro Preto)
    r"fiscal|gestor[a]?|administrativ[oa]|t[eé]cnic[oa]|apoio|suplente|membro|titular|requisitante|solicitante|"
    # as pastas que passavam por nome de duas palavras: "Coordenação de Tecnologia" (Presidente Olegário), "Recursos
    # Humanos", "Vigilância Sanitária", "Atenção Básica". O nome de cidade sai em sem_nome_da_cidade, com a lista da UF.
    r"coordena[cç][aã]o|coordenadoria|assessoria|superintend[eê]ncia|ger[eê]ncia|diretoria|recursos|humanos|"
    r"vigil[aâ]ncia|sanit[aá]ria|epidemiol[oó]gica|aten[cç][aã]o|b[aá]sica|tecnologia|inform[aá]tica|"
    r"informa[cç][aã]o|comunica[cç][aã]o|defesa|civil|unidade|n[uú]cleo|centro|hospital|policl[ií]nica|escola|"
    r"creche|conselho|fundo|funda[cç][aã]o|instituto|autarquia|cons[oó]rcio|programa|projetos?|tributos|"
    r"tribut[aá]ri[oa]|arrecada[cç][aã]o|receita|pessoal|urbanismo|mobilidade|ambiental|rural|regional|"
    r"geral|executiv[oa]|especial|permanente|intern[oa]|fam[ií]lia|prote[cç][aã]o|promo[cç][aã]o|juventude|mulher|"
    r"idos[oa]|crian[cç]a|adolescente|"
    # "Seção de Licitações" e "AMM LICITA" passavam por nome perto do e-mail (Andradas e Luisburgo, 22/10)
    r"se[cç][aã]o|se[cç][oõ]es|"
    r"[oó]rg[aã]o)\b|"
    r"\b(?:pref|mun|sec|adm)\.",  # "Pref. Mun. de Itaúna" no cabeçalho da página
    re.IGNORECASE,
)
PALAVRA_DE_NOME = re.compile(r"^(?:[A-ZÀ-Ý][A-Za-zÀ-ÿ'\-]*\.?|[A-ZÀ-Ý]\.)$")

PAPEIS = (
    (re.compile(r"\bvice[\s-]*prefeit", re.IGNORECASE), "vice"),
    (re.compile(r"\bprefeit[oa]\b", re.IGNORECASE), "prefeito"),
    (re.compile(r"\bchefe\s+de\s+gabinete\b", re.IGNORECASE), "chefe_gabinete"),
    # com acento ou no masculino sem acento: "Secretaria Municipal de Saúde" sem acento é a pasta (cargo_depois_do_nome)
    (re.compile(r"\bsecretári[oa]|\bsecretario\b", re.IGNORECASE), "secretario"),
    (re.compile(r"\bcontrolador[a]?\b", re.IGNORECASE), "controlador"),
    (re.compile(r"\bprocurador[a]?\b", re.IGNORECASE), "procurador"),
    (re.compile(r"\bdiretor[a]?\b|\bdiretor\(a\)", re.IGNORECASE), "diretor"),
    (re.compile(r"\bpresidente\s+da\s+c[aâ]mara\b", re.IGNORECASE), "vereador"),
    (re.compile(
        r"\bpregoeir[oa]|\bagente\s+d[eoa]\s|\bautoridade\s+competente|\bcoordenador|\bsuperintendente|"
        r"\bgerente\b|\bassessor[a]?\b|\bgestor[a]?\b|\bordenador[a]?\s+de\s+despesa|\bpresidente\s+da\s+comiss|"
        r"\bchefe\s+d[eoa]\s|\bcontador[a]?\b|\bfiscal\s+d[eo]\s+contrato|\bequipe\s+de\s+apoio|\bassistente\b|"
        r"\brespons[aá]vel\s+(?:por|pel[oa]s?)\s|"  # "Responsável por Editais" (Barbacena)
        r"\b(?:[oó]rg[aã]o|unidade|setor)\s+(?:requisitante|solicitante|demandante)\b",  # Bom Despacho
        re.IGNORECASE), "servidor"),
)


# Logo abaixo de um nome, a pasta também é o cargo de quem assina: "Kelly ... / Secretaria de Desenvolvimento Social"
# (Nova Serrana), "SECRETARIA MUNICIPAL DE MEIO AMBIENTE" em caixa alta sem acento (Formiga), "Gabriela ... / Divisão de
# Licitações e Contratos" (Três Pontas). Sozinha, sem nome em cima, a pasta é cabeçalho de página.
PASTA_COMO_CARGO = re.compile(
    r"^(?:(?P<secretaria>secretaria)|divis[aã]o|departamento|setor|diretoria|coordenadoria|ger[eê]ncia)\s+"
    r"(?:municipal\s+|geral\s+)?d[eoa]s?\s",
    re.IGNORECASE,
)
TITULO = re.compile(r"^(?:adv[ºo°ª]?|dr[ªa]?|eng[ºo°]?|prof[ªa]?)\.?\s+", re.IGNORECASE)  # "Advº CARLOS ALBERTO LEMES"


@dataclass(frozen=True)
class Assinatura:
    nome: str
    cargo: str
    papel: str
    origem: str = "regra"  # regra ou modelo


def papel_do_cargo(cargo: str) -> str | None:
    """O papel público do cargo escrito no edital. "Secretaria" sem acento é o nome da pasta e não conta como cargo."""
    texto = _linha_limpa(str(cargo))
    if not _forma_de_cargo(texto):
        return None
    for padrao, papel in PAPEIS:
        if padrao.search(texto):
            return papel
    return None


def _forma_de_cargo(texto: str) -> bool:
    # cargo começa com maiúscula e é curto: "recorrida até que sobrevenha decisão final da autoridade competente." é prosa
    return bool(texto) and texto[0].isupper() and len(texto.split()) <= 12 and not RUIDO.search(texto)


def cargo_depois_do_nome(linha: str) -> str | None:
    """O papel da linha logo abaixo de um nome: o cargo, ou a pasta (secretaria, divisão, departamento) de quem assina."""
    papel = papel_do_cargo(linha)
    if papel:
        return papel
    texto = _linha_limpa(linha)
    pasta = PASTA_COMO_CARGO.match(texto)
    if not pasta or not _forma_de_cargo(texto):
        return None
    return "secretario" if pasta.group("secretaria") else "servidor"


def eh_nome(linha: str) -> bool:
    """Duas a oito palavras com inicial maiúscula (ou conectivo), sem dígito, e que não é cargo nem nome de órgão."""
    texto = TITULO.sub("", _linha_limpa(linha).strip(" .,"))
    if not texto or len(texto) > 70 or RUIDO.search(texto) or NAO_E_NOME.search(texto) or papel_do_cargo(texto):
        return False
    palavras = texto.split()
    if not 2 <= len(palavras) <= 8:
        return False
    proprias = 0
    for palavra in palavras:
        if palavra.lower() in CONECTORES:
            continue
        if not PALAVRA_DE_NOME.match(palavra):
            return False
        proprias += 1
    return proprias >= 2


def nome_legivel(nome: str) -> str:
    """O nome em caixa alta vira Nome Próprio, com os conectivos em minúscula. O resto fica como o edital escreveu."""
    texto = TITULO.sub("", " ".join(nome.split()).strip(" .,"))
    if texto != texto.upper():
        return texto
    return " ".join(p.lower() if p.lower() in CONECTORES else p.capitalize() for p in texto.split())


INVISIVEIS = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")  # o PDF de Rosário da Limeira põe espaço de largura zero


def _linha_limpa(linha: str) -> str:
    return " ".join(INVISIVEIS.sub("", linha).replace("\f", " ").split())


def _rotulo_e_nome(linha: str) -> str | None:
    """'Assessoramento jurídico - Sérgio Carlos Pereira' devolve o nome depois do traço quando o rótulo não é nome."""
    partes = re.split(rf"\s+[-{TRACO}]\s*|\s*[-{TRACO}]\s+", linha, maxsplit=1)
    if len(partes) == 2 and eh_nome(partes[1]) and not eh_nome(partes[0]):
        return partes[1]
    return None


def _nome_e_cargo(linha: str) -> tuple[str, str] | None:
    """'Fulano de Tal - Prefeito Municipal' numa linha só."""
    partes = re.split(rf"\s+[-{TRACO},]\s*", linha, maxsplit=1)
    if len(partes) == 2 and eh_nome(partes[0]) and papel_do_cargo(partes[1]):
        return partes[0], partes[1]
    return None


COLUNAS = re.compile(r"\s{6,}")  # seis espaços ou mais separam duas assinaturas lado a lado
CONECTOR_NO_FIM = re.compile(r"\s(?:de|da|do|das|dos|e)$", re.IGNORECASE)


# o resto da linha do cargo que tem número ou "Município de": "Pregoeiro designado pela Portaria nº 24.965/2026" (Pará de
# Minas) e "Prefeito do Município de Virginópolis/MG"
RABO_DO_CARGO = re.compile(r"\s+(?:designad[oa]|nomead[oa])\b.*$|\s*[-–,(]?\s*\bportaria\b.*$|\s+do\s+munic[ií]pio\s+de\s.*$",
                           re.IGNORECASE)


def _util(trecho: str) -> str | None:
    texto = _linha_limpa(trecho)
    if RUIDO.search(texto) and (curto := RABO_DO_CARGO.sub("", texto)) != texto and papel_do_cargo(curto):
        texto = curto
    if not texto or SO_TRACO.match(texto) or RUIDO.search(texto):
        return None
    return texto


def _linhas_uteis(linhas: list[str], maximo: int) -> list[str]:
    """As linhas do bloco sem ruído, até ANEXO. Assinaturas lado a lado ("Nome 1      Nome 2" e "Cargo 1      Cargo 2"
    em linhas seguidas, mesmo com linha em branco no meio) viram a coluna da esquerda inteira e depois a da direita, e o
    nome não gruda no do vizinho."""
    uteis: list[str] = []
    corrida: list[list[str]] = []

    def esvaziar() -> None:
        for coluna in range(max((len(trechos) for trechos in corrida), default=0)):
            for trechos in corrida:
                if coluna < len(trechos) and (texto := _util(trechos[coluna])):
                    uteis.append(texto)
        corrida.clear()

    for linha in linhas[:maximo]:
        if FIM_DO_BLOCO.search(linha):
            break
        trechos = [t for t in COLUNAS.split(INVISIVEIS.sub("", linha).replace("\f", " ").strip()) if t]
        if len(trechos) >= 2:
            corrida.append(trechos)
            continue
        if not trechos:  # a linha em branco entre a fileira dos nomes e a dos cargos não fecha as colunas
            continue
        esvaziar()
        if texto := _util(trechos[0]):
            uteis.append(texto)
    esvaziar()
    return uteis


def _ler_bloco(linhas: list[str], maximo: int = 60) -> list[Assinatura]:
    """Lê as linhas depois da data: nome e cargo em linhas seguidas, pulando ruído, até ANEXO ou prosa demais."""
    uteis = _linhas_uteis(linhas, maximo)
    assinaturas: list[Assinatura] = []
    prosa = 0
    i = 0
    while i < len(uteis):
        atual = uteis[i]
        seguinte = uteis[i + 1] if i + 1 < len(uteis) else ""
        depois = uteis[i + 2] if i + 2 < len(uteis) else ""
        papel_atual = papel_do_cargo(atual)
        if papel_atual and atual.endswith(":"):  # "Pregoeira:" e "Equipe de Apoio:" são rótulos dos nomes de baixo
            j = i + 1
            while j < len(uteis) and eh_nome(uteis[j]):
                assinaturas.append(Assinatura(nome_legivel(uteis[j]), atual.rstrip(" :"), papel_atual))
                j += 1
            if j > i + 1:
                i, prosa = j, 0
                continue
        nome = atual if eh_nome(atual) else _rotulo_e_nome(atual)
        if nome and seguinte and not seguinte.endswith(":") and (papel := cargo_depois_do_nome(seguinte)):
            cargo, i = seguinte, i + 2
            # "SECRETÁRIA MUN. DE" e "EDUCAÇÃO" embaixo: o cargo que termina em conectivo continua na linha seguinte
            if CONECTOR_NO_FIM.search(cargo) and i < len(uteis) and not eh_nome(uteis[i]) and not papel_do_cargo(uteis[i]):
                cargo, i = f"{cargo} {uteis[i]}", i + 1
            assinaturas.append(Assinatura(nome_legivel(nome), cargo, papel))
            prosa = 0
            continue
        if papel_atual and seguinte and eh_nome(seguinte) and not cargo_depois_do_nome(depois):  # "Pregoeira" e o nome
            assinaturas.append(Assinatura(nome_legivel(seguinte), atual, papel_atual))
            i += 2
            prosa = 0
            continue
        junto = _nome_e_cargo(atual)
        if junto:
            assinaturas.append(Assinatura(nome_legivel(junto[0]), junto[1], papel_do_cargo(junto[1]) or "servidor"))
            i += 1
            continue
        prosa += 1
        if len(atual) > 100 or (assinaturas and prosa >= 4) or prosa >= 8:
            break
        i += 1
    return assinaturas


def sem_nome_da_cidade(assinaturas: list[Assinatura], cidade: str,
                       cidades_uf: frozenset[str] = frozenset()) -> list[Assinatura]:
    """Tira a "pessoa" que é nome de cidade: a do órgão (o cabeçalho "Rosário da Limeira" em cima de uma linha de prosa)
    e qualquer cidade de `cidades_uf` ("Belo Horizonte" e "Sete Lagoas" têm a forma de nome). `cidades_uf` já vem sem
    acento (comum.sem_acento), montada uma vez por rodada."""
    chaves = cidades_uf | {comum.sem_acento(cidade)}
    return [a for a in assinaturas if comum.sem_acento(a.nome) not in chaves]


def _eh_ancora(linha: str) -> bool:
    """A linha da data, sozinha ou com outra coluna do lado ("Diamantina, 26 de outubro de 2026.      CARLOS AUGUSTO",
    quando o carimbo da assinatura digital cai na mesma linha): vale o primeiro trecho antes de quatro espaços."""
    if DATA_DO_BLOCO.match(_linha_limpa(linha)):
        return True
    primeiro = re.split(r"\s{4,}", INVISIVEIS.sub("", linha).strip(), maxsplit=1)[0]
    return bool(DATA_DO_BLOCO.match(_linha_limpa(primeiro)))


def ancoras(texto: str) -> list[int]:
    """Os índices das linhas "Cidade, dd de mês de aaaa" (ou dd/mm/aaaa), na ordem do texto."""
    return [n for n, linha in enumerate(texto.split("\n")) if _eh_ancora(linha)]


def ler_assinaturas(texto: str) -> list[Assinatura]:
    """As assinaturas do primeiro bloco datado que tem pelo menos uma. Sem bloco datado, o primeiro bloco depois de
    uma linha de sublinhado ou de traço, e por último as linhas curtas antes do título "ANEXO I". Lista vazia quando a
    regra não acha nada (aí entra o modelo)."""
    linhas = texto.split("\n")
    for n in ancoras(texto):
        achadas = _ler_bloco(linhas[n + 1:])
        if achadas:
            return achadas
    for n, linha in enumerate(linhas):
        if re.search(r"_{8,}|-{8,}", linha):  # a linha de assinatura, de sublinhado ou de traço
            achadas = _ler_bloco(linhas[n + 1:], maximo=8)
            if achadas:
                return achadas
    # sem data e sem linha de assinatura: as linhas curtas logo antes do título "ANEXO I" (Ouro Branco)
    titulo = next((n for n, linha in enumerate(linhas)
                   if n > len(linhas) // 5 and re.match(r"^\s*ANEXO\s+I\b(?!I)", linha)), None)
    if titulo is None:
        return []
    inicio, cheias = titulo, 0
    while inicio > 0 and cheias < 12 and len(_linha_limpa(linhas[inicio - 1])) <= 100:
        inicio -= 1
        cheias += bool(linhas[inicio].strip())
    return _ler_bloco(linhas[inicio:titulo], maximo=titulo - inicio)


# ---------------------------------------------------------------------------------------------------------------------
# 6. O e-mail de licitação
# ---------------------------------------------------------------------------------------------------------------------

EMAIL_NO_TEXTO = re.compile(r"(?<![\w.%+\-])[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
DOMINIOS_DE_PLATAFORMA = re.compile(
    r"licitardigital|portaldecompraspublicas|bll\.org|bnc\.org|licitanet|comprasnet|compras\.gov|pncp|"
    r"licitacoes-e|bbmnet|ammlicita|siga|1doc|atende\.net|betha|ipm\.com",
    re.IGNORECASE,
)
SINAL_NO_NOME = (("licit", 5), ("cpl", 3), ("pregao", 3), ("pregoeiro", 3), ("compra", 2), ("contrat", 2))
SINAL_NA_LINHA = (("licita", 2), ("pregoeir", 2), ("agente de contrata", 2), ("impugna", 2), ("esclarecimento", 2),
                  ("comissao de", 1))
SINAL_CONTRA = ("nota fiscal", "pagamento", "foto", "ouvidoria", "protocolo", "faturamento", "fatura")


# O endereço de domínio gratuito só entra com um destes no próprio endereço.
SINAL_FORTE_NO_NOME = ("licit", "cpl", "pregao", "pregoeiro", "compra", "contrat")
DOMINIOS_GRATUITOS = frozenset({
    "gmail", "googlemail", "hotmail", "outlook", "live", "msn", "yahoo", "ymail", "bol", "uol", "terra", "ig",
    "icloud", "me", "globo", "globomail", "r7", "oi", "zipmail", "protonmail", "proton",
})
# Sem sinal de licitação no endereço, ele só entra quando tem a forma de caixa de setor: "administracao@", "pref@".
FORMA_DE_SETOR = (
    "prefeitura", "pref", "secretaria", "setor", "depart", "divisao", "diretoria", "coorden", "gerencia", "adm",
    "gabinete", "contato", "atendimento", "juridic", "procurad", "controlad", "controle", "financ", "fazenda", "tribut",
    "almox", "patrimonio", "suprimento", "planejamento", "obras", "saude", "educacao", "social", "cultura", "projeto",
    "governo", "gestao", "comissao", "camara", "agricultura", "transito", "transporte", "ambiente", "turismo",
    "esporte", "engenharia", "infra", "habitacao", "assistencia",
)
# Primeiros nomes comuns: o endereço que começa com um deles é de uma pessoa ("joaosilva.pregoeiro@"). Fulano e
# beltrano entram porque são o nome de exemplo dos modelos de edital.
PRIMEIROS_NOMES = frozenset(["adriana", "adriano", "alessandra", "alexandre", "aline", "amanda", "ana", "andre", "andrea", "andreia", "angela", "antonio", "beatriz", "bruna", "bruno", "camila", "carla", "carlos", "carolina", "claudia", "claudio", "cristiane", "cristina", "daniel", "daniela", "danilo", "debora", "denise", "diego", "douglas", "edson", "eduardo", "elaine", "eliane", "elisa", "emerson", "erica", "fabiana", "fabio", "felipe", "fernanda", "fernando", "flavia", "flavio", "francisco", "gabriel", "gabriela", "geraldo", "gilberto", "giovana", "gisele", "guilherme", "gustavo", "helena", "henrique", "igor", "isabela", "jessica", "joana", "joao", "jorge", "jose", "josiane", "juliana", "juliano", "julio", "karina", "larissa", "leandro", "leticia", "lucas", "luciana", "luciano", "lucimara", "luis", "luiz", "marcela", "marcelo", "marcia", "marcio", "marco", "marcos", "maria", "mariana", "marina", "mario", "marta", "mateus", "matheus", "mauricio", "michele", "monica", "natalia", "nelson", "patricia", "pedro", "priscila", "rafael", "rafaela", "raquel", "regina", "renata", "renato", "ricardo", "roberta", "roberto", "rodrigo", "rogerio", "ronaldo", "rosana", "rosangela", "samuel", "sandra", "sergio", "silvia", "simone", "sonia", "tatiana", "thiago", "tiago", "valeria", "vanessa", "vinicius", "vitor", "wagner", "wanderson", "wellington", "william", "fulano", "fulana", "beltrano", "ciclano"])
PALAVRA_MAIUSCULA = r"(?:[A-ZÀ-Ý][A-Za-zÀ-ÿ'\-]+|[A-ZÀ-Ý]\.)"
NOME_NA_LINHA = re.compile(rf"{PALAVRA_MAIUSCULA}(?:\s+(?:(?:de|da|do|das|dos|e)\s+)?{PALAVRA_MAIUSCULA})+")


@dataclass
class LeituraEmail:
    """O e-mail escolhido e os endereços com sinal de licitação que ficaram de fora, com o motivo de cada um."""

    endereco: str | None
    pulados: dict[str, str] = field(default_factory=dict)  # endereço: pessoal, gratuito_sem_sinal ou sem_forma_de_setor


def _minusculo(texto: str) -> str:
    return comum.sem_acento(texto).lower()


def _palavras_de_nome(nomes: Iterable[str]) -> set[str]:
    """As palavras de 4 letras ou mais dos nomes de pessoa, sem acento e em minúscula."""
    return {p for nome in nomes for p in re.split(r"[^a-z]+", _minusculo(nome)) if len(p) >= 4}


def _nomes_em_volta(linhas: list[str], n: int) -> list[str]:
    """Os nomes de pessoa das linhas n-2 a n+2, como em "Pregoeira: Maria Souza Lima, e-mail maria.souza@..."."""
    trecho = EMAIL_NO_TEXTO.sub(" ", " \n ".join(linhas[max(0, n - 2):n + 3]))
    return [m.group(0) for m in NOME_NA_LINHA.finditer(trecho) if eh_nome(m.group(0))]


def _tem_sinal_de_setor(palavra: str) -> bool:
    """A palavra tem pedaço de licitação ou de caixa de setor ("licitacoes", "pregoeirospm", "projetospmpc")."""
    return any(s in palavra for s in SINAL_FORTE_NO_NOME + FORMA_DE_SETOR + ("municip", "secao"))


def parece_pessoal(endereco: str, nomes: Iterable[str] = (), cidade: str = "") -> bool:
    """O endereço parece de uma pessoa: um pedaço dele é (ou começa com) palavra de um nome de `nomes`, ou começa com
    um primeiro nome comum, ou, em domínio gratuito, junta um pedaço com sinal de licitação a uma palavra sem sinal de
    setor. O nome do domínio e o da cidade saem do endereço antes ("pmabadia@" não é pessoa), e a palavra de nome que
    tem sinal de setor não conta ("Seção de Licitações" perto do e-mail não faz de licitacoes@ uma pessoa)."""
    local, dominio = endereco.lower().split("@", 1)
    cidade_min = _minusculo(cidade)
    retirar = {dominio.split(".")[0], cidade_min.replace(" ", "")} | set(cidade_min.split())
    for pedaco in sorted((r for r in retirar if len(r) >= 4), key=len, reverse=True):
        local = local.replace(pedaco, " ")
    palavras = {w for w in _palavras_de_nome(nomes) - set(cidade_min.split()) if not _tem_sinal_de_setor(w)}
    pedacos = [p for p in re.split(r"[^a-z]+", local) if len(p) >= 3]
    if dominio.split(".")[0] in DOMINIOS_GRATUITOS:
        # "otavio.licitaabadia@gmail.com": um pedaço tem o sinal de licitação e o outro é uma palavra sem sinal de
        # setor, o desenho de "nome.cargo". A sigla sem vogal ("licitacao.pmsjdr@") não conta.
        longos = [p for p in pedacos if len(p) >= 4]
        if any(_tem_sinal_de_setor(p) for p in longos) and any(
            re.search("[aeiou]", p) and not _tem_sinal_de_setor(p) for p in longos
        ):
            return True
    for pedaco in pedacos:
        if any(pedaco.startswith(w) or (len(w) >= 5 and pedaco.endswith(w)) for w in palavras):
            return True
        if pedaco in PRIMEIROS_NOMES or any(pedaco.startswith(n) for n in PRIMEIROS_NOMES if len(n) >= 4):
            return True
    return False


def ler_email_licitacao(texto: str, *, nomes: Iterable[str] = (), cidade: str = "") -> LeituraEmail:
    """O e-mail do setor de licitação do edital. `nomes` são as pessoas que a regra leu no bloco de assinatura e
    `cidade` é a do órgão. O endereço com sinal de licitação que parece de uma pessoa, o de domínio gratuito sem sinal
    no próprio endereço e o sem forma de caixa de setor ficam em `pulados`, e nenhum deles vira porta do órgão."""
    linhas = texto.split("\n")
    nomes = list(nomes)
    pontos: dict[str, int] = {}
    vezes: dict[str, int] = {}
    ordem: dict[str, int] = {}
    linha_de: dict[str, int] = {}
    for n, linha in enumerate(linhas):
        for achado in EMAIL_NO_TEXTO.finditer(linha):
            endereco = email_da_porta(achado.group(0).rstrip(".-"))
            if not endereco or DOMINIOS_DE_PLATAFORMA.search(endereco.split("@", 1)[1]):
                continue
            local = _minusculo(endereco.split("@", 1)[0])
            contexto = _minusculo(EMAIL_NO_TEXTO.sub(" ", (linhas[n - 1] if n else "") + " " + linha))
            ponto = sum(peso for sinal, peso in SINAL_NO_NOME if sinal in local)
            ponto += sum(peso for sinal, peso in SINAL_NA_LINHA if sinal in contexto)
            if ponto and endereco.endswith(".gov.br"):
                ponto += 1
            if any(sinal in contexto or sinal in local for sinal in SINAL_CONTRA):
                ponto -= 3
            if ponto > pontos.get(endereco, -99):
                pontos[endereco], linha_de[endereco] = ponto, n
            vezes[endereco] = vezes.get(endereco, 0) + 1
            ordem.setdefault(endereco, len(ordem))
    leitura = LeituraEmail(None)
    candidatos = []
    for endereco in (e for e, p in pontos.items() if p >= 3):
        local, dominio = endereco.split("@", 1)
        sinal_no_endereco = any(s in local for s in SINAL_FORTE_NO_NOME)
        if parece_pessoal(endereco, nomes + _nomes_em_volta(linhas, linha_de[endereco]), cidade):
            leitura.pulados[endereco] = "pessoal"
        elif dominio.split(".")[0] in DOMINIOS_GRATUITOS and not sinal_no_endereco:
            leitura.pulados[endereco] = "gratuito_sem_sinal"
        elif not sinal_no_endereco and not any(s in local for s in FORMA_DE_SETOR):
            leitura.pulados[endereco] = "sem_forma_de_setor"
        else:
            candidatos.append(endereco)
    if candidatos:
        leitura.endereco = max(candidatos, key=lambda e: (pontos[e], vezes[e], -ordem[e]))
    return leitura


def email_licitacao(texto: str, *, nomes: Iterable[str] = (), cidade: str = "") -> str | None:
    """O e-mail do setor de licitação do edital, ou None quando nenhum endereço de setor tem sinal de licitação."""
    return ler_email_licitacao(texto, nomes=nomes, cidade=cidade).endereco


# ---------------------------------------------------------------------------------------------------------------------
# 7. A janela de 2 KB e o Haiku 5.5
# ---------------------------------------------------------------------------------------------------------------------

CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
TELEFONE = re.compile(r"\(?\b0?\d{2}\)?[\s.-]*9?\d{4}[\s.-]?\d{4}\b")


def mascarar(texto: str) -> str:
    """Troca CPF e telefone por marcas antes de o trecho sair da máquina."""
    return TELEFONE.sub("[TELEFONE]", CPF.sub("[CPF]", texto))


def _cortar_bytes(texto: str, maximo: int) -> str:
    return texto.encode("utf-8")[:maximo].decode("utf-8", errors="ignore")


def janela_modelo(texto: str, maximo_bytes: int = JANELA_BYTES) -> str:
    """Até 2 KB do texto com espaço compactado: um quarto antes da primeira data de bloco e o resto depois dela.
    Sem data, os 2 KB antes do primeiro título "ANEXO I" que não está no índice, senão o fim do texto."""
    linhas = [re.sub(r"[ \t]+", " ", linha).strip() for linha in texto.replace("\f", "\n").split("\n")]
    compacto = re.sub(r"\n{3,}", "\n\n", "\n".join(linhas))
    linhas_c = compacto.split("\n")
    posicoes = [m.start() for m in re.finditer(r"\n", compacto)]

    def inicio_da_linha(n: int) -> int:
        return 0 if n == 0 else posicoes[n - 1] + 1

    datas = [n for n, linha in enumerate(linhas_c) if DATA_DO_BLOCO.match(linha)]
    if datas:
        centro = inicio_da_linha(datas[0])
        antes = _cortar_bytes(compacto[:centro][::-1], maximo_bytes // 4)[::-1]
        depois = _cortar_bytes(compacto[centro:], maximo_bytes - len(antes.encode("utf-8")))
        return mascarar(antes + depois)
    titulos = [n for n, linha in enumerate(linhas_c) if re.match(r"^ANEXO\s+I\b(?!I)", linha) and n > len(linhas_c) // 5]
    if titulos:
        fim = inicio_da_linha(titulos[0])
        return mascarar(_cortar_bytes(compacto[:fim][::-1], maximo_bytes)[::-1])
    return mascarar(_cortar_bytes(compacto[::-1], maximo_bytes)[::-1])


@dataclass
class UsoModelo:
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    puladas: dict[str, int] = field(default_factory=dict)
    falhas_seguidas: int = 0
    desligado: str | None = None  # o motivo, quando um erro da API desliga o modelo até o fim da rodada

    @property
    def custo_usd(self) -> float:
        return round((self.tokens_entrada * PRECO_ENTRADA_USD_MTOK + self.tokens_saida * PRECO_SAIDA_USD_MTOK) / 1e6, 6)

    def pular(self, motivo: str) -> None:
        self.puladas[motivo] = self.puladas.get(motivo, 0) + 1


# O erro da API que se repetiria em toda janela (pedido inválido, chave recusada, sem crédito, sem permissão, modelo
# que não existe) desliga o modelo até o fim da rodada, e três falhas seguidas de outro tipo (429, 5xx, rede) também.
HTTP_DESLIGA_O_MODELO = frozenset({400, 401, 402, 403, 404})
FALHAS_PARA_DESLIGAR = 3


def _erros_da_api() -> tuple[type[BaseException], ...]:
    """As classes de erro do SDK: APIStatusError (a API respondeu 4xx ou 5xx) e APIConnectionError (a rede caiu antes
    da resposta, tempo esgotado incluído). Sem o SDK instalado, nenhuma."""
    try:
        import anthropic
    except ImportError:
        return ()
    return anthropic.APIStatusError, anthropic.APIConnectionError


def _cliente_anthropic(chave: str):
    import anthropic  # o SDK só é preciso quando a chave existe (docs_pendentes: entra no requirements.txt com ela)

    return anthropic.Anthropic(api_key=chave)


def assinaturas_pelo_modelo(
    janela: str,
    instancia: str,
    variavel: str,
    *,
    uso: UsoModelo | None = None,
    leitor_keychain: Callable[[str, str], str | None] | None = None,
    fabrica_cliente: Callable[[str], Any] = _cliente_anthropic,
    portao: Callable[[str], tuple[bool, str]] = limite.pode_chamar_modelo,
    erros_api: Callable[[], tuple[type[BaseException], ...]] = _erros_da_api,
) -> list[Assinatura]:
    """Manda a janela ao Haiku 5.5 e devolve as assinaturas que ele achou e que estão escritas na janela.

    A chave vem de contato/segredos.py (variável de ambiente, depois o Keychain). Sem chave, sem o SDK anthropic ou com o
    gestor de limite fechado, a chamada é pulada com aviso no log e a lista sai vazia. O valor da chave nunca é impresso.
    O erro da API que sobra das novas tentativas do próprio SDK (400, 401, 429, 5xx, rede) não derruba a rodada: a
    janela fica sem leitura, e 400 a 404 ou três falhas seguidas desligam o modelo até o fim da rodada."""
    uso = uso if uso is not None else UsoModelo()
    if uso.desligado:
        uso.pular("desligado")
        return []
    try:
        chave = segredos.ler(instancia, variavel, SEGREDO, leitor_keychain=leitor_keychain)
    except segredos.SegredoAusente:
        LOG.warning("modelo pulado: a chave %r da instancia %s nao existe (defina %s ou grave no Keychain)",
                    SEGREDO, instancia, variavel)
        uso.pular("sem_chave")
        return []
    pode, motivo = portao(f"pncp_assinatura.{instancia}")
    if not pode:
        LOG.warning("modelo pulado pelo gestor de limite: %s", motivo)
        uso.pular("limite")
        return []
    try:
        cliente = fabrica_cliente(chave)
    except ImportError:
        LOG.warning("modelo pulado: o pacote anthropic nao esta instalado")
        uso.pular("sem_sdk")
        return []
    try:
        resposta = cliente.messages.create(
            model=MODELO,
            max_tokens=600,
            thinking={"type": "disabled"},  # o Haiku 5.5 aceita desligar o raciocínio com effort low
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_MODELO}},
            system=INSTRUCAO_MODELO,
            messages=[{"role": "user", "content": f"<trecho>\n{janela}\n</trecho>"}],
        )
    except erros_api() as erro:
        status = getattr(erro, "status_code", None)
        uso.falhas_seguidas += 1
        uso.pular(f"erro_http_{status}" if status else "erro_conexao")
        LOG.warning("modelo: a chamada caiu com %s%s depois das novas tentativas do SDK", type(erro).__name__,
                    f" (HTTP {status})" if status else "")
        if status in HTTP_DESLIGA_O_MODELO:
            uso.desligado = f"HTTP {status}"
        elif uso.falhas_seguidas >= FALHAS_PARA_DESLIGAR:
            uso.desligado = f"{uso.falhas_seguidas} falhas seguidas"
        if uso.desligado:
            LOG.warning("modelo desligado ate o fim da rodada (%s): os editais seguintes ficam so com a regra",
                        uso.desligado)
        return []
    uso.falhas_seguidas = 0
    uso.chamadas += 1
    uso.tokens_entrada += int(getattr(resposta.usage, "input_tokens", 0) or 0)
    uso.tokens_saida += int(getattr(resposta.usage, "output_tokens", 0) or 0)
    if getattr(resposta, "stop_reason", None) == "refusal":
        LOG.warning("o modelo recusou a janela")
        return []
    texto = next((b.text for b in resposta.content if getattr(b, "type", "") == "text"), "")
    try:
        lista = json.loads(texto).get("assinaturas") or []
    except (ValueError, AttributeError):
        LOG.warning("o modelo devolveu algo que nao e o JSON pedido")
        return []
    janela_comparavel = comum.sem_acento(janela)
    achadas = []
    for item in lista:
        nome, cargo = str(item.get("nome") or "").strip(), " ".join(str(item.get("cargo") or "").split())
        papel = papel_do_cargo(cargo)
        if papel and eh_nome(nome) and comum.sem_acento(nome) in janela_comparavel:
            achadas.append(Assinatura(nome_legivel(nome), cargo, papel, "modelo"))
    return achadas


# ---------------------------------------------------------------------------------------------------------------------
# 8. Banco: pessoa e porta
# ---------------------------------------------------------------------------------------------------------------------


def prefeituras(con: db.Conexao, uf: str) -> dict[str, str]:
    """{cnpj: nome da cidade} das prefeituras do banco na UF."""
    return {
        linha[0]: linha[1]
        for linha in con.execute(
            "SELECT o.cnpj, m.nome FROM orgao o JOIN municipio m ON m.ibge = o.ibge "
            "WHERE o.tipo = 'prefeitura' AND m.uf = %s ORDER BY o.cnpj",
            (uf,),
        )
    }


def ja_lido(con: db.Conexao, cnpj: str, url: str) -> bool:
    """O edital desta URL já deu pessoa deste órgão numa rodada anterior."""
    return con.execute(
        "SELECT 1 FROM pessoa WHERE fonte = %s AND cnpj_orgao = %s AND url_fonte = %s LIMIT 1", (FONTE, cnpj, url)
    ).fetchone() is not None


def gravar(con: db.Conexao, cnpj: str, assinaturas: list[Assinatura], email: str | None, url: str,
           instancia: str = "venda") -> dict[str, int]:
    """Grava as pessoas (com o órgão, sem ibge) e o e-mail de licitação como porta do órgão. Rodar de novo atualiza.
    O endereço que já é porta do órgão por outra origem (a Receita, com setor institucional) fica como estava, com a
    origem, o setor e o fonte_url dela. Ele só ganha o setor licitacao quando não tinha setor nenhum."""
    agora = db.agora_iso()
    base_legal = BASE_LEGAL_VENDA if instancia == "venda" else None
    contagem = {"pessoas": 0, "portas_email": 0, "portas_de_outra_origem": 0}
    with db.escrever(con):
        for a in assinaturas:
            con.execute(
                "INSERT INTO pessoa (cnpj_orgao, ibge, nome, cargo, papel_publico, fonte, id_fonte, url_fonte, base_legal, "
                "lido_em) VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET nome = excluded.nome, "
                "cargo = excluded.cargo, papel_publico = excluded.papel_publico, url_fonte = excluded.url_fonte, "
                "lido_em = excluded.lido_em",
                (cnpj, a.nome, a.cargo, a.papel, FONTE, f"{cnpj}:{comum.sem_acento(a.nome)}", url, base_legal, agora),
            )
            contagem["pessoas"] += 1
        if email:
            existente = con.execute(
                "SELECT id, origem, setor FROM forma_de_contato WHERE cnpj_orgao = %s AND canal = 'email' AND endereco = %s",
                (cnpj, email),
            ).fetchone()
            if existente is None:
                con.execute(
                    "INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) "
                    "VALUES (%s, 'email', %s, 'licitacao', %s, %s, %s)",
                    (cnpj, email, FONTE, url, agora),
                )
                contagem["portas_email"] += 1
            elif existente[1] == FONTE:
                con.execute("UPDATE forma_de_contato SET setor = 'licitacao', fonte_url = %s, lido_em = %s WHERE id = %s",
                            (url, agora, existente[0]))
                contagem["portas_email"] += 1
            else:
                if existente[2] is None:
                    con.execute("UPDATE forma_de_contato SET setor = 'licitacao' WHERE id = %s", (existente[0],))
                contagem["portas_de_outra_origem"] += 1
    return contagem


# ---------------------------------------------------------------------------------------------------------------------
# 9. A rodada inteira
# ---------------------------------------------------------------------------------------------------------------------


@dataclass
class Edital:
    cnpj: str
    ano: int
    seq: int
    url: str  # a página pública do edital, que vai em pessoa.url_fonte e forma_de_contato.fonte_url
    texto: str
    bytes: int = 0
    segundos: float = 0.0


def baixar_edital(rede: Rede, cnpj: str, compras: list[dict], *, ler_texto: Callable[[bytes], str] = texto_do_arquivo,
                  relogio: Callable[[], float] = time.monotonic) -> Edital | None:
    """O texto do edital da compra mais recente que tem arquivo de edital, tentando até COMPRAS_POR_ORGAO compras."""
    for compra in compras[:COMPRAS_POR_ORGAO]:
        ano, seq = int(compra["anoCompra"]), int(compra["sequencialCompra"])
        arquivos = rede.json(URL_COMPRA.format(cnpj=cnpj, ano=ano, seq=seq) + "/arquivos").dado or []
        escolhido = escolher_edital(arquivos)
        if not escolhido:
            continue
        t0 = relogio()
        try:
            corpo = rede.pedir(url_arquivo(cnpj, ano, seq, escolhido["sequencialDocumento"]),
                               maximo_bytes=MAXIMO_EDITAL_BYTES).corpo
        except ArquivoGrande as erro:
            LOG.warning("edital pulado: %s", erro)
            continue
        texto = ler_texto(corpo)
        if texto.strip():
            return Edital(cnpj, ano, seq, URL_PAGINA.format(cnpj=cnpj, ano=ano, seq=seq), texto, len(corpo),
                          relogio() - t0)
    return None


def levantar(
    con: db.Conexao,
    instancia: str,
    variavel_chave: str,
    *,
    uf: str = "MG",
    inicio: date,
    fim: date,
    modalidades: Iterable[int] = (6, 4, 7),
    fatia_dias: int = 7,
    max_orgaos: int = 0,
    usar_modelo: bool = True,
    rede: Rede | None = None,
    uso: UsoModelo | None = None,
    ler_texto: Callable[[bytes], str] = texto_do_arquivo,
    modelo: Callable[..., list[Assinatura]] = assinaturas_pelo_modelo,
    teto_s: float = 0.0,
) -> dict[str, Any]:
    """Consulta as compras da UF, baixa o edital mais recente de cada prefeitura do banco, lê as assinaturas e grava.
    `max_orgaos` conta só as prefeituras baixadas nesta rodada: a já lida numa rodada anterior não gasta a cota. A
    prefeitura que ficou sem pessoa numa rodada anterior é tentada por último (comum.fila), e a que fica sem pessoa
    nesta rodada ganha o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte.

    `teto_s` é o tempo da rodada inteira (0 não põe teto). A consulta das compras para de pedir em PARTE_DA_CONSULTA
    dele, e a leitura das prefeituras no fim dele. Nos dois casos a rodada fecha normalmente, e o resumo diz o que
    ficou para a seguinte (parou_no_teto, janelas_para_a_proxima, prefeituras_para_a_proxima). Nada se perde com o
    corte: cada prefeitura é gravada assim que é lida, a já lida não é baixada de novo (ja_lido), e a consulta das
    compras é refeita todo dia de qualquer jeito, porque é ela que traz as compras novas.

    Nenhuma janela some calada. A que cai em todas as tentativas, a que o Portal recusa, a que o teto não deixa pedir e a
    que vem duas vezes com menos compras que o total do Portal (janelas_sem_conta, compras_que_faltaram) ficam gravadas em
    pncp_assinatura.consulta, e a rodada seguinte começa por elas (janelas_para_a_proxima). A janela vazia que o Portal não prova
    também não é dada por lida (janelas_vazias_sem_prova), e a rodada seguinte pergunta de novo. Ela não pede o e-mail da sobra,
    porque os últimos dias sem pregão presencial, num fim de semana, também saem assim.
    Na primeira recusa do Portal (HTTP 403 ou 429, ou página no lugar do JSON) a rodada para de pedir ao Portal, sem
    nova tentativa, e a janela recusada vai para o fim da consulta seguinte: o resumo sai com portal_recusou, e a recusa na consulta dobra a pausa entre os pedidos da consulta
    da rodada seguinte (pausa_da_proxima_consulta_s), até PAUSA_DA_CONSULTA_TETO_S."""
    rede = rede or Rede(pausa_s=0.3)
    uso = uso if uso is not None else UsoModelo()
    comeco = rede.relogio()
    alvo = prefeituras(con, uf)
    cidades_uf = frozenset(comum.sem_acento(cidade) for cidade in alvo.values())
    coleta = Coleta(recusados=ler_recusados_da_consulta(con, inicio))
    pendentes_de_antes, pausa_da_consulta = ler_estado_da_consulta(con)
    if teto_s:
        rede.prazo = comeco + teto_s * PARTE_DA_CONSULTA
    pausa_dos_editais, rede.pausa_s = rede.pausa_s, max(rede.pausa_s, pausa_da_consulta)
    consultar_janelas(rede, ordem_da_consulta(inicio, fim, modalidades, fatia_dias, pendentes_de_antes, coleta.recusados), uf, coleta)
    rede.pausa_s = pausa_dos_editais
    pausa_da_proxima = min(PAUSA_DA_CONSULTA_TETO_S, pausa_da_consulta * 2) if coleta.recusada else pausa_da_consulta
    gravar_estado_da_consulta(con, coleta, pausa_da_proxima, fim.isoformat())
    if teto_s:
        rede.prazo = comeco + teto_s
    por_orgao = mais_recentes(coleta.compras.values(), set(alvo))
    contagem: dict[str, Any] = {
        "prefeituras_no_banco": len(alvo), "compras_lidas": len(coleta.compras), "prefeituras_com_compra": len(por_orgao),
        "janelas_partidas": coleta.janelas_partidas, "janelas_perdidas": len(coleta.perdas), "orgaos_lidos": 0,
        "janelas_relidas": coleta.janelas_relidas, "janelas_sem_conta": len(coleta.sem_conta),
        "compras_que_faltaram": sum(coleta.sem_conta.values()), "janelas_vazias_sem_prova": coleta.vazias_sem_prova,
        "ja_lidos": 0, "sem_edital": 0, "falha_rede": 0, "por_regra": 0, "pelo_modelo": 0, "sem_assinatura": 0,
        "pessoas": 0, "portas_email": 0, "portas_de_outra_origem": 0, "emails_pulados": {}, "bytes_baixados": 0,
        "do_fim_da_fila": 0, "parou_no_teto": coleta.parou_no_teto,
        "janelas_para_a_proxima": coleta.para_a_proxima, "prefeituras_para_a_proxima": 0,
        "janelas_pendentes_da_rodada_anterior": len(pendentes_de_antes),
        "declarados": {m: rede.declarados.da_lista("publicacao", m) for m in modalidades} if rede.declarados else {},
        "janelas_pendentes_fora_do_periodo": sum(1 for _, ate, _ in pendentes_de_antes if ate < inicio.isoformat()),
        "portal_recusou": coleta.recusada, "pausa_da_consulta_s": pausa_da_consulta,
        "pausa_da_proxima_consulta_s": pausa_da_proxima,
    }
    tentativas = comum.tentativas_sem_pessoa(con, CHAVE_META)
    fila = list(comum.fila(por_orgao, tentativas))

    def para_no_teto(posicao: int) -> None:
        contagem["parou_no_teto"] = True
        contagem["prefeituras_para_a_proxima"] = len(fila) - posicao
        LOG.warning("PNCP: o teto de tempo parou a leitura na prefeitura %s de %s: o resto fica para a proxima rodada",
                    posicao + 1, len(fila))

    for posicao, cnpj in enumerate(fila):
        if max_orgaos and contagem["orgaos_lidos"] >= max_orgaos:
            break
        if rede.fora_do_prazo() and not contagem["portal_recusou"]:
            para_no_teto(posicao)
            break
        compras = por_orgao[cnpj]
        primeira = compras[0]
        if ja_lido(con, cnpj, URL_PAGINA.format(cnpj=cnpj, ano=primeira["anoCompra"], seq=primeira["sequencialCompra"])):
            contagem["ja_lidos"] += 1
            continue
        if contagem["portal_recusou"]:  # depois da recusa nenhum pedido sai: a prefeitura só é contada para a próxima
            contagem["prefeituras_para_a_proxima"] += 1
            continue
        contagem["orgaos_lidos"] += 1
        contagem["do_fim_da_fila"] += cnpj in tentativas
        try:
            edital = baixar_edital(rede, cnpj, compras, ler_texto=ler_texto)
        except TetoDeTempo:  # o prazo venceu no meio desta prefeitura: ela não conta e não ganha motivo de falha
            contagem["orgaos_lidos"] -= 1
            contagem["do_fim_da_fila"] -= cnpj in tentativas
            para_no_teto(posicao)
            break
        except Recusa as erro:  # a prefeitura vai para o fim da fila, e as que faltam são contadas sem pedido nenhum
            contagem["orgaos_lidos"] -= 1
            contagem["do_fim_da_fila"] -= cnpj in tentativas
            contagem["portal_recusou"] = True
            contagem["prefeituras_para_a_proxima"] += 1
            comum.gravar_tentativa(con, CHAVE_META, cnpj, "recusa")
            LOG.warning("PNCP: o Portal recusou o edital de %s (%s), e a rodada parou de pedir sem insistir: %s", alvo[cnpj],
                        cnpj, erro)
            continue
        except (FalhaDeRede, urllib.error.HTTPError) as erro:
            LOG.warning("%s (%s): edital nao veio: %s", alvo[cnpj], cnpj, erro)
            contagem["falha_rede"] += 1
            comum.gravar_tentativa(con, CHAVE_META, cnpj, "falha_rede")
            continue
        if edital is None:
            contagem["sem_edital"] += 1
            comum.gravar_tentativa(con, CHAVE_META, cnpj, "sem_edital")
            continue
        contagem["bytes_baixados"] += edital.bytes
        assinaturas = sem_nome_da_cidade(ler_assinaturas(edital.texto), alvo[cnpj], cidades_uf)
        if assinaturas:
            contagem["por_regra"] += 1
        elif usar_modelo:
            assinaturas = sem_nome_da_cidade(modelo(janela_modelo(edital.texto), instancia, variavel_chave, uso=uso),
                                             alvo[cnpj], cidades_uf)
            contagem["pelo_modelo"] += bool(assinaturas)
        if not assinaturas:
            contagem["sem_assinatura"] += 1
        email = ler_email_licitacao(edital.texto, nomes=[a.nome for a in assinaturas], cidade=alvo[cnpj])
        for motivo in email.pulados.values():
            contagem["emails_pulados"][motivo] = contagem["emails_pulados"].get(motivo, 0) + 1
        gravado = gravar(con, cnpj, assinaturas, email.endereco, edital.url, instancia)
        for chave in ("pessoas", "portas_email", "portas_de_outra_origem"):
            contagem[chave] += gravado[chave]
        if not assinaturas:
            comum.gravar_tentativa(con, CHAVE_META, cnpj, "sem_assinatura")
        elif cnpj in tentativas:
            comum.gravar_tentativa(con, CHAVE_META, cnpj, comum.TENTATIVA_OK)  # deu pessoa: sai do fim da fila
    with db.escrever(con):
        comum.gravar_marca(con, CHAVE_META, fim.isoformat())
        comum.gravar_contagem(con, "pncp_assinatura.prefeituras_com_compra", len(por_orgao))
    contagem.update({
        "pedidos": rede.pedidos, "tentativas_extra": rede.tentativas_extra, "pedidos_perdidos": rede.falhas,
        "recusas": rede.recusas, "portal_pediu_espera": rede.espera_pedida,
        "erros_de_rede": dict(rede.erros), "modelo_chamadas": uso.chamadas, "modelo_puladas": dict(uso.puladas),
        "tokens_entrada": uso.tokens_entrada, "tokens_saida": uso.tokens_saida, "custo_usd": uso.custo_usd,
        "modelo_desligado": uso.desligado,
    })
    return contagem
