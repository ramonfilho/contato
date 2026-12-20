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
   pedido por vez (a trava "na_hora" no banco do piloto faz duas baixas esperarem uma pela outra), 3 s entre a resposta anterior e o pedido
   seguinte, parada no primeiro 401, 403, 429, 451 ou 5xx e na primeira página de verificação, sem tentar de novo, e a conferência do
   certificado ligada (urllib com o contexto padrão).
2- O teto de tempo: TETO_S segundos para a baixa inteira. Cada pedido tem como limite o que falta do teto, e a compra seguinte só começa se
   sobra MARGEM_DA_COMPRA_S.
3- A compra que o banco já guarda não é baixada de novo.
4- Um arquivo por compra (ARQUIVOS_POR_COMPRA), gravado antes da compra seguinte: a lista, 3 s e o arquivo, e o texto da primeira compra já
   está no banco do piloto, onde a tela o procura a cada segundo.
Saída: {"baixadas": [{"chave_compra", "serviu"}], "ja_tinha": [...], "parou": motivo ou nulo, "pedidos_ao_portal", "segundos"}.
"""
from __future__ import annotations

import re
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
NOME_DA_TRAVA = "na_hora"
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
    resultado: dict[str, Any] = {"baixadas": [], "ja_tinha": [], "parou": None}
    for compra in compras[:MAXIMO_DE_COMPRAS]:
        chave = compra["chave_origem"]
        if chave in guardadas:
            resultado["ja_tinha"].append(chave)
            continue
        if teto.restante() < MARGEM_DA_COMPRA_S:
            resultado["parou"] = f"o teto de {TETO_S:.0f} s da baixa acabou antes de {chave}"
            break
        try:
            serviu = busca._baixar_e_gravar(ctx, compra, tipo, ARQUIVOS_POR_COMPRA)
        except (leitor.FonteRecusou, busca.PortalFora, TetoEstourado) as erro:
            resultado["parou"] = str(erro)
            break
        resultado["baixadas"].append({"chave_compra": chave, "serviu": serviu})
    resultado["pedidos_ao_portal"] = ctx.pedidos
    resultado["segundos"] = round(time.monotonic() - inicio, 1)
    return resultado


def rodar(argumentos: dict[str, Any], pedir: Callable[[str, dict], Any], *, dono: str, dormir: Callable[[float], None] = time.sleep,
          relogio: Callable[[], float] = time.monotonic, buscar: Callable[..., tuple[int, bytes, bool]] = leitor.buscar_do_portal,
          ler_texto: Callable[[bytes], str] | None = None) -> dict[str, Any]:
    """A baixa inteira, com a trava. `pedir` chama a função do banco do piloto. Nunca levanta pela recusa do portal: o motivo vem em `parou`."""
    tipo, compras = validar(argumentos)
    teto = Teto(TETO_S, relogio)
    espera_ate = relogio() + ESPERA_PELA_TRAVA_S
    while not pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": dono, "segundos": int(TETO_S) + 15})["pegou"]:
        if relogio() >= espera_ate:
            return {"baixadas": [], "ja_tinha": [], "parou": f"outra baixa na hora segurou a trava por mais de {ESPERA_PELA_TRAVA_S:.0f} s",
                    "pedidos_ao_portal": 0, "segundos": 0.0}
        dormir(INTERVALO_DA_TRAVA_S)
    try:
        extra = {"ler_texto": ler_texto} if ler_texto else {}
        ctx = busca.Contexto(banco=pedir, baixar=baixar_com_teto(teto, buscar), ritmo=leitor.Ritmo(dormir, relogio), **extra)
        return baixar(ctx, tipo=tipo, compras=compras, teto=teto)
    finally:
        try:
            pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": dono})
        except Exception:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
            pass
