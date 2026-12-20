"""A baixa na hora: os arquivos das 3 compras de fora mais parecidas, quando a mais parecida ainda não tem arquivo lido (item 0.1.13).

Critério do Ramon, 20/12/2026: "Antes baixar na hora o mais parecido, ou o topk mais parecido." e "alguma mensagem de que o texto está
sendo baixado com justificativa deve aparecer na tela do usuário."
Para que serve: a tela de busca (contato/busca_nos_dois_bancos.py) acha a compra parecida no banco da captação, que guarda o objeto, o órgão
e a chave de cada compra do portal, mas não o texto dos arquivos. Quando a compra de fora mais parecida não tem arquivo lido no banco do
piloto, a tela dispara esta baixa sem esperar por ela e mostra o aviso. A busca ao vivo no portal (/api/search/) não roda aqui: o portal só é
chamado para a lista de arquivos e para o arquivo de cada uma das 3 compras.
O que consome: o evento que a tela manda à função carga-mapa-compras-leitor (fora da rede privada), a lista de arquivos e o arquivo no portal
(contato/busca_fora_de_contagem.py, _baixar_e_gravar, o mesmo caminho da busca fora de Contagem) e as operações do banco do piloto que gravam a
compra, o documento, o texto e as partes.
Quem usa: contato/lambdas/compras_leitor.py, pela operação compras.baixar_na_hora.
Como se prova: tests/test_busca_nos_dois_bancos.py, com o portal gravado e sem rede.

Entrada: {"tipo": o documento pedido, "compras": até 3 compras no formato de compra_de_fora.gravar}.
O que acontece:
1- As regras do portal, as mesmas do leitor dos documentos: só o host www.pncp.gov.br (endereço de outro host é recusado antes de sair), um
   pedido por vez (a baixa pega a mesma trava "leitor" das rodadas da noite, então só uma invocação fala com o portal por vez, contando a
   noite, e duas baixas esperam uma pela outra), 3 s entre a resposta anterior e o pedido
   seguinte, parada no primeiro 401, 403, 429, 451 ou 5xx e na primeira página de verificação, sem tentar de novo, e a conferência do
   certificado ligada (urllib com o contexto padrão).
2- O teto de tempo: TETO_S segundos para a baixa inteira. Cada pedido tem como limite o que falta do teto, e a compra seguinte só começa se
   sobra MARGEM_DA_COMPRA_S.
3- A compra que o banco já guarda não é baixada de novo.
4- Um arquivo por compra (ARQUIVOS_POR_COMPRA), gravado antes da compra seguinte: a lista, 3 s e o arquivo, e o texto da primeira compra já
   está no banco do piloto, onde a tela o procura a cada segundo.
5- A trava de disparo (conferência de 20/12/2026, contato/tentativa_de_baixa.py): a tela reserva as compras antes de disparar, e a baixa,
   com a trava na mão, confere a pausa do portal (nada sai enquanto ela vale) e, no fim, grava o resultado de cada compra (com_texto,
   sem_texto, falhou ou nao_tentada, com o motivo) e a recusa do portal, que pausa as baixas seguintes por 30 minutos.
Saída: {"baixadas": [{"chave_compra", "serviu"}], "ja_tinha": [...], "parou": motivo ou nulo, "recusa": motivo da recusa do portal ou
nulo, "pedidos_ao_portal", "segundos"}.
"""
from __future__ import annotations

import re
import sys
import time
import urllib.parse
from collections.abc import Callable
from typing import Any

from contato import busca_fora_de_contagem as busca
from contato import documentos_da_compra_leitor as leitor
from contato import partes_do_documento_da_compra as partes

OP = "compras.baixar_na_hora"
MAXIMO_DE_COMPRAS = 3
TETO_S = 60.0                # a baixa inteira, das 3 compras
MARGEM_DA_COMPRA_S = 8.0     # a lista e um arquivo, com a espera de 3 s entre eles
ARQUIVOS_POR_COMPRA = 1      # o primeiro da ordem (o do tipo pedido, ou o edital, que quase sempre o traz dentro): o texto chega em segundos
HOST_DO_PORTAL = "www.pncp.gov.br"
NOME_DA_TRAVA = "leitor"     # a mesma das rodadas da noite (contato/lambdas/compras_leitor.py)
DONO_DA_BAIXA = "na_hora:"   # o começo do dono: a rodada da noite que acha a trava com a baixa espera em vez de desistir
ESPERA_PELA_TRAVA_S = 30.0   # quanto uma baixa espera a outra terminar antes de desistir
INTERVALO_DA_TRAVA_S = 1.0
TIPOS = (partes.ESTUDO_TECNICO, partes.TERMO_DE_REFERENCIA, partes.EDITAL, partes.CONTRATO)
CHAVE = re.compile(r"\d{14}-[12]-\d+/\d{4}")


class TetoEstourado(RuntimeError):
    """O teto de tempo da baixa acabou antes do pedido."""


class Teto:
    def __init__(self, segundos: float, relogio: Callable[[], float] = time.monotonic) -> None:
        self._relogio, self._fim = relogio, relogio() + segundos

    def restante(self) -> float:
        return self._fim - self._relogio()


def baixar_com_teto(teto: Teto, buscar: Callable[..., tuple[int, bytes, bool]] = leitor.buscar_do_portal) -> busca.Baixar:
    """O GET do portal só no host com www, por https, e com o limite do pedido cortado pelo que falta do teto."""
    def baixar(url: str, maximo: int) -> tuple[int, bytes, bool]:
        partes_da_url = urllib.parse.urlsplit(url)
        if partes_da_url.scheme != "https" or partes_da_url.hostname != HOST_DO_PORTAL:
            raise ValueError(f"so o portal em https://{HOST_DO_PORTAL}: {partes_da_url.scheme}://{partes_da_url.hostname}")
        falta = teto.restante()
        if falta <= 1.0:
            raise TetoEstourado(f"o teto de {TETO_S:.0f} s da baixa acabou")
        return buscar(url, maximo, limite_s=min(leitor.LIMITE_DO_PEDIDO_S, falta))
    return baixar


def validar(argumentos: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if set(argumentos) - {"tipo", "compras", "pedido_em"} or not {"tipo", "compras"} <= set(argumentos):
        raise ValueError(f"{OP} recebe tipo e compras e, se quiser, pedido_em")
    tipo, compras = argumentos["tipo"], argumentos["compras"]
    if tipo not in TIPOS:
        raise ValueError(f"tipo tem de ser um de {list(TIPOS)}")
    if not isinstance(compras, list) or not 1 <= len(compras) <= MAXIMO_DE_COMPRAS or not all(
            isinstance(c, dict) and isinstance(c.get("chave_origem"), str) and CHAVE.fullmatch(c["chave_origem"])
            for c in compras):
        raise ValueError(f"compras tem de ser uma lista de 1 a {MAXIMO_DE_COMPRAS} compras com chave_origem do portal")
    if any(("-2-" in c["chave_origem"]) != (tipo == partes.CONTRATO) for c in compras):
        raise ValueError("o contrato vem com a chave do contrato (CNPJ-2-...), e os outros tipos com a chave da compra (CNPJ-1-...)")
    return tipo, compras


def baixar(ctx: busca.Contexto, *, tipo: str, compras: list[dict[str, Any]], teto: Teto) -> dict[str, Any]:
    inicio = time.monotonic()
    guardadas = ctx.banco(busca.OP_GUARDADAS, {"chaves": [c["chave_origem"] for c in compras]})["guardadas"]
    resultado: dict[str, Any] = {"baixadas": [], "ja_tinha": [], "parou": None, "recusa": None}
    tentativas: dict[str, tuple[str, str | None]] = {}
    for compra in compras[:MAXIMO_DE_COMPRAS]:
        chave = compra["chave_origem"]
        if resultado["parou"]:
            tentativas[chave] = ("nao_tentada", f"a baixa parou antes: {resultado['parou']}"[:500])
            continue
        if chave in guardadas:
            resultado["ja_tinha"].append(chave)
            tentativas[chave] = ("com_texto", "o banco do piloto já guardava a compra")
            continue
        if teto.restante() < MARGEM_DA_COMPRA_S:
            resultado["parou"] = f"o teto de {TETO_S:.0f} s da baixa acabou antes de {chave}"
            tentativas[chave] = ("nao_tentada", resultado["parou"])
            continue
        try:
            serviu = busca._baixar_e_gravar(ctx, compra, tipo, ARQUIVOS_POR_COMPRA)
        except leitor.FonteRecusou as erro:
            resultado["parou"] = resultado["recusa"] = str(erro)[:500]
            tentativas[chave] = ("falhou", resultado["parou"])
            continue
        except busca.PortalFora as erro:
            resultado["parou"] = str(erro)[:500]
            tentativas[chave] = ("falhou", resultado["parou"])
            continue
        except TetoEstourado as erro:
            resultado["parou"] = str(erro)
            tentativas[chave] = ("nao_tentada", resultado["parou"])
            continue
        resultado["baixadas"].append({"chave_compra": chave, "serviu": serviu})
        tentativas[chave] = ("", None)
    baixadas = [b["chave_compra"] for b in resultado["baixadas"]]
    if baixadas:   # a compra só é gravada quando algum arquivo rendeu texto legível (busca._baixar_e_gravar)
        gravadas = ctx.banco(busca.OP_GUARDADAS, {"chaves": baixadas})["guardadas"]
        for chave in baixadas:
            tentativas[chave] = (("com_texto", None) if chave in gravadas else
                                 ("sem_texto", "nenhum arquivo do tipo pedido rendeu texto legível"))
    resultado["tentativas"] = [{"chave": k, "situacao": s, "motivo": m} for k, (s, m) in tentativas.items()]
    resultado["pedidos_ao_portal"] = ctx.pedidos
    resultado["segundos"] = round(time.monotonic() - inicio, 1)
    return resultado


def rodar(argumentos: dict[str, Any], pedir: Callable[[str, dict], Any], *, dono: str, dormir: Callable[[float], None] = time.sleep,
          relogio: Callable[[], float] = time.monotonic, buscar: Callable[..., tuple[int, bytes, bool]] = leitor.buscar_do_portal,
          ler_texto: Callable[[bytes], str] | None = None) -> dict[str, Any]:
    """A baixa inteira, com a trava. `pedir` chama a função do banco do piloto. Nunca levanta pela recusa do portal: o motivo vem em `parou`."""
    tipo, compras = validar(argumentos)
    chaves = [c["chave_origem"] for c in compras]
    dono = dono if dono.startswith(DONO_DA_BAIXA) else DONO_DA_BAIXA + dono
    teto = Teto(TETO_S, relogio)
    espera_ate = relogio() + ESPERA_PELA_TRAVA_S
    while not pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": dono, "segundos": int(TETO_S) + 15})["pegou"]:
        if relogio() >= espera_ate:
            parou = f"outra leitura do portal segurou a trava por mais de {ESPERA_PELA_TRAVA_S:.0f} s"
            _registrar(pedir, tipo, [{"chave": c, "situacao": "nao_tentada", "motivo": parou} for c in chaves], None)
            return {"baixadas": [], "ja_tinha": [], "parou": parou, "recusa": None, "pedidos_ao_portal": 0, "segundos": 0.0}
        dormir(INTERVALO_DA_TRAVA_S)
    resultado: dict[str, Any] | None = None
    try:
        pausa = pedir("baixa_na_hora.pausa", {})["pausa"]
        if pausa:
            parou = f"o portal federal está em pausa até {pausa['ate']} (horário de Brasília): {pausa['motivo']}"[:500]
            resultado = {"baixadas": [], "ja_tinha": [], "parou": parou, "recusa": None, "pedidos_ao_portal": 0, "segundos": 0.0,
                         "tentativas": [{"chave": c, "situacao": "nao_tentada", "motivo": parou} for c in chaves]}
            return resultado
        extra = {"ler_texto": ler_texto} if ler_texto else {}
        ctx = busca.Contexto(banco=pedir, baixar=baixar_com_teto(teto, buscar), ritmo=leitor.Ritmo(dormir, relogio), **extra)
        resultado = baixar(ctx, tipo=tipo, compras=compras, teto=teto)
        return resultado
    finally:
        if resultado is not None:
            _registrar(pedir, tipo, resultado.pop("tentativas", []), resultado.get("recusa"))
        try:
            pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": dono})
        except Exception:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
            pass


def _registrar(pedir: Callable[[str, dict], Any], tipo: str, tentativas: list[dict[str, Any]], recusa: str | None) -> None:
    """O resultado de cada compra e a recusa do portal (contato/tentativa_de_baixa.py). Sem o registro, a reserva da tela vence sozinha."""
    if not tentativas and recusa is None:
        return
    try:
        pedir("baixa_na_hora.registrar", {"tipo": tipo, "resultados": tentativas, "recusa": recusa})
    except Exception as erro:  # noqa: BLE001 - o registro não pode esconder o resultado da baixa
        print(f"[compras-leitor] {OP}: o resultado nao foi registrado ({type(erro).__name__})", file=sys.stderr, flush=True)
