"""A carga semanal do catálogo federal, que roda FORA da rede privada, numa Lambda de 256 MB e 900 s (19/12/2026).

Critério do Ramon, 19/12/2026 ("15- sim"): o catálogo se recarrega sozinho toda semana. A fonte troca o catmat.csv (uns 130 MB) e o catser.csv
(uns 0,5 MB) inteiros todo sábado às 6h (contato/catalogo_federal_fonte.py tem o endereço e a conferência), e o banco do piloto só é alcançado pela
função carga-mapa-compras-banco, que aceita pedidos de até uns 5 MB e 30 s cada.
Entrada: o relógio de sábado e domingo (compras_catalogo.tf) chama contato/lambdas/compras_catalogo.py, que chama rotina().
O que acontece, uma vez para cada tipo (serviço primeiro, que é pequeno, e depois material):
1- um HEAD na fonte devolve a versão do arquivo (ETag e Last-Modified), e a operação catalogo.abrir diz se essa versão já foi carregada. Se foi,
   o tipo termina aqui, sem baixar nada. Foi assim que o relógio pode tocar quatro vezes no fim de semana.
2- um GET lê o arquivo em fluxo. Cada linha é convertida (contato/catalogo_federal_fonte.py) e confere o formato de item da carga
   (contato/catalogo_federal.py). A memória guarda só o lote em montagem (até 4 MB, o que dá uns 10.500 itens) e o conjunto dos códigos vistos.
3- cada lote cheio vai por catalogo.gravar. O lote que o banco já tem (carga retomada) é lido e não é mandado de novo.
4- antes de cada chamada, a rotina confere o tempo que a Lambda ainda tem. Com menos de 90 s, ela para e devolve parcial: nada é fechado, e a
   próxima passada do relógio abre a mesma carga, pula os lotes já gravados e continua.
5- no fim do arquivo, confere que os bytes lidos são o Content-Length e que a versão da fonte não mudou durante a leitura, e só então chama
   catalogo.fechar, que é quem marca o que a fonte deixou de trazer. A impressão sha256 que vai no fechamento é a do CSV convertido, a mesma que
   a carga pela linha de comando grava.
Saída: {"servico": {...}, "material": {...}}, cada um com situacao (carregada, ja_carregada ou parcial) e as contagens.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any

from contato import catalogo_federal as cf
from contato import catalogo_federal_em_lotes as lotes
from contato import catalogo_federal_fonte as fonte
from contato import config, nuvem
from contato.nova_tentativa import com_nova_tentativa

BYTES_POR_LOTE = 4_000_000   # o pedido é JSON com os acentos escapados, e a Lambda aceita 6 MB por chamada síncrona
RESERVA_DE_TEMPO_S = 90      # uma gravação (30 s) mais o fechamento (30 s) e a folga
ARQUIVOS = (("servico", fonte.URL_SERVICOS), ("material", fonte.URL_MATERIAIS))


class CargaFalhou(RuntimeError):
    """A carga não terminou, e o motivo vem na mensagem (sem segredo)."""


Pedir = Callable[[str, dict], Any]


def pedir_ao_piloto(funcao: str) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos})
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise CargaFalhou(f"a funcao do banco do piloto recusou {op}: {str(erro)[:300]}")
        return resposta["resultado"]
    return com_nova_tentativa(pedir)


class _Sha:
    """Destino de texto que só calcula a impressão do que o csv.writer escreve, sem guardar nada."""

    def __init__(self):
        self.sha = hashlib.sha256()

    def write(self, texto: str) -> int:
        self.sha.update(texto.encode("utf-8"))
        return len(texto)


def _carregar_um(tipo: str, url: str, pedir: Pedir, abrir_url: Callable, restante_s: Callable[[], float], agora: dt.datetime,
                 reserva_s: float, bytes_por_lote: int, opcoes_de_faixa: dict | None = None) -> dict:
    opcoes_de_faixa = opcoes_de_faixa or {}
    nome = url.rsplit("/", 1)[-1]
    with fonte.abrir_endereco(url, "HEAD", abrir_url) as cabeca:
        etag = cabeca.headers.get("ETag")
        modificado = fonte.data_do_cabecalho(cabeca.headers.get("Last-Modified"))
        cabecalhos_da_cabeca = dict(cabeca.headers)
    fonte.registrar(f"{nome}: HEAD ETag {etag}, {cabecalhos_da_cabeca.get('Content-Length')} bytes, Accept-Ranges {cabecalhos_da_cabeca.get('Accept-Ranges')!r}, "
                    f"Server {cabecalhos_da_cabeca.get('Server')!r}, Via {cabecalhos_da_cabeca.get('Via')!r}")
    if not etag:
        raise CargaFalhou(f"{url}: a fonte nao devolveu ETag, e sem ela nao ha como saber se o arquivo ja foi carregado")
    aviso = fonte.aviso_de_atraso(modificado, agora)
    dia = agora.astimezone(fonte.FUSO_BRASILIA).date().isoformat()
    aberta = pedir("catalogo.abrir", {"tipo": tipo, "arquivo": nome, "dia": dia, "fonte_etag": etag,
                                       "fonte_modificada_em": modificado.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if modificado else None})
    if aberta["ja_carregada"]:
        return {"situacao": "ja_carregada", "carga_id": aberta["carga_id"], "aviso": aviso}
    carga_id, ja_gravados = aberta["carga_id"], set(aberta["lotes_gravados"])

    sha = _Sha()
    escritor = csv.writer(sha)
    escritor.writerow(fonte.COLUNAS[tipo])
    buffer: list[list] = []
    tamanho = 0
    numero_do_lote = 0
    linhas = 0
    mandados = pulados = 0
    vistos: set[int] = set()

    def descarrega() -> bool:
        """Manda o lote em montagem. Devolve falso quando o tempo acabou e a rotina tem de parar."""
        nonlocal buffer, tamanho, numero_do_lote, mandados, pulados
        numero_do_lote += 1
        if numero_do_lote in ja_gravados:
            pulados += 1
        else:
            if restante_s() < reserva_s:
                return False
            pedir("catalogo.gravar", {"carga_id": carga_id, "lote": numero_do_lote, "itens": buffer})
            mandados += 1
        buffer, tamanho = [], 0
        return True

    with fonte.abrir_fonte(url, cabecalhos_da_cabeca, abrir_url, **opcoes_de_faixa) as resposta:
        esperado = resposta.headers.get("Content-Length")
        if resposta.headers.get("ETag") not in (None, etag):
            raise fonte.DownloadIncompleto(f"{url}: a fonte trocou o arquivo entre o HEAD e o GET")
        contador = fonte.ContadorDeBytes(resposta)
        try:
            for nova in fonte.linhas_convertidas(fonte.texto_do_fluxo(contador), tipo, nome):
                escritor.writerow(nova)
                item = cf.item_da_linha(tipo, dict(zip(fonte.COLUNAS[tipo], nova)), linhas + 2, nome, vistos)
                dados = list(item[1:])
                linhas += 1
                buffer.append(dados)
                tamanho += len(json.dumps(dados)) + 2
                if tamanho >= bytes_por_lote and not descarrega():
                    return {"situacao": "parcial", "carga_id": carga_id, "lotes_mandados": mandados, "lotes_pulados": pulados,
                            "motivo": "o tempo da funcao esta acabando: a proxima passada continua", "aviso": aviso}
        except fonte.DownloadIncompleto:
            raise
        except (fonte.FonteInvalida, csv.Error, UnicodeDecodeError) as erro:
            if esperado is not None and int(esperado) != contador.lidos:
                raise fonte.DownloadIncompleto(f"{url}: veio cortado, {contador.lidos} bytes de {esperado}") from None
            raise CargaFalhou(f"{url}: {erro}") from None
        if esperado is not None and int(esperado) != contador.lidos:
            raise fonte.DownloadIncompleto(f"{url}: veio cortado, {contador.lidos} bytes de {esperado}")
        if isinstance(resposta, fonte.LeitorPorFaixas):
            fonte.registrar(resposta.resumo())
    if buffer and not descarrega():
        return {"situacao": "parcial", "carga_id": carga_id, "lotes_mandados": mandados, "lotes_pulados": pulados,
                "motivo": "o tempo da funcao esta acabando: a proxima passada continua", "aviso": aviso}
    with fonte.abrir_endereco(url, "HEAD", abrir_url) as depois:
        if depois.headers.get("ETag") != etag:
            raise fonte.DownloadIncompleto(f"{url}: a fonte trocou o arquivo durante a leitura ({etag} / {depois.headers.get('ETag')}): nada foi fechado")
    fechada = pedir("catalogo.fechar", {"carga_id": carga_id, "lotes": numero_do_lote, "linhas_no_arquivo": linhas, "sha256": sha.sha.hexdigest()})
    return {"situacao": "carregada", "lotes_mandados": mandados, "lotes_pulados": pulados, "bytes_lidos": contador.lidos, "aviso": aviso, **fechada}


def rotina(pedir: Pedir | None = None, abrir_url: Callable = None, restante_s: Callable[[], float] | None = None,
           agora: dt.datetime | None = None, reserva_s: float = RESERVA_DE_TEMPO_S, bytes_por_lote: int = BYTES_POR_LOTE,
           instancia: str = "compras", enderecos: tuple = ARQUIVOS, opcoes_de_faixa: dict | None = None, origem: str = "manual") -> dict:
    """Carrega o catálogo de serviços e o de materiais. Um tipo que falha não impede o outro, e a falha sobe no fim, com o motivo."""
    if pedir is None:
        funcao = (config.carregar(instancia).dados.get("piloto") or {}).get("funcao_do_banco")
        if not funcao:
            raise CargaFalhou(f"a configuracao da instancia {instancia} nao tem [piloto].funcao_do_banco")
        pedir = pedir_ao_piloto(funcao)
        try:      # os nomes do dia a dia das famílias vêm no pacote, e o banco só grava quando o arquivo mudou (contato/compras_por_item.py). A falha não segura o Catálogo
            fonte.registrar(f"nomes das familias: {pedir('compras_por_item.nomes', {})}")
        except Exception as erro:  # noqa: BLE001
            fonte.registrar(f"nomes das familias: {type(erro).__name__}")
    if abrir_url is None:
        import urllib.request
        abrir_url = urllib.request.urlopen
    inicio = time.monotonic()
    restante_s = restante_s or (lambda: 900 - (time.monotonic() - inicio))
    agora = agora or dt.datetime.now(dt.timezone.utc)
    resultados: dict[str, dict] = {}
    falhas: list[str] = []
    for tipo, url in enderecos:
        try:
            try:
                resultados[tipo] = _carregar_um(tipo, url, pedir, abrir_url, restante_s, agora, reserva_s, bytes_por_lote, opcoes_de_faixa)
            except fonte.FonteMudou as mudou:
                # o arquivo trocou no meio da leitura: o que veio é de outra versão. Recomeça uma vez, com o ETag novo (a carga aberta da
                # versão velha é marcada abandonada pelo catalogo.abrir)
                fonte.registrar(f"{tipo}: {mudou}. Recomecando a leitura com a versao nova")
                resultados[tipo] = _carregar_um(tipo, url, pedir, abrir_url, restante_s, agora, reserva_s, bytes_por_lote, opcoes_de_faixa)
        except Exception as erro:  # noqa: BLE001 - uma falha nao impede o outro catalogo
            resultados[tipo] = {"situacao": "falhou", "erro": f"{type(erro).__name__}: {erro}"[:400]}
            falhas.append(tipo)
            print(f"[compras-catalogo] {tipo}: {resultados[tipo]['erro']}", file=sys.stderr, flush=True)
        try:   # a conferência fica no banco (migração 0021) para o catalogo.estado mostrar quando e de onde veio o disparo
            pedir("catalogo.conferir", {"tipo": tipo, "origem": origem, "situacao": resultados[tipo]["situacao"]})
        except Exception as erro:  # noqa: BLE001 - não conseguir anotar não pode derrubar a carga
            print(f"[compras-catalogo] {tipo}: nao anotei a conferencia: {type(erro).__name__}: {str(erro)[:200]}", file=sys.stderr, flush=True)
        if resultados[tipo].get("aviso"):
            print(f"[compras-catalogo] AVISO {tipo}: {resultados[tipo]['aviso']}", file=sys.stderr, flush=True)
    if falhas:
        estado = json.dumps({t: resultados[t].get("situacao") for t, _ in enderecos if t in resultados}, ensure_ascii=False)
        raise CargaFalhou(f"catalogos que falharam: {', '.join(falhas)}: " + "; ".join(resultados[t]["erro"] for t in falhas)
                          + f". Estado de cada um: {estado}. Detalhe: {json.dumps(resultados, ensure_ascii=False, default=str)[:1200]}")
    return resultados
