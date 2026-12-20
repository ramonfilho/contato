"""A tentativa de baixa na hora de cada compra e a pausa do portal depois de uma recusa (conferência do item 0.1.13, 20/12/2026).

Para que serve: a tela dispara a baixa na hora (contato/baixa_na_hora.py) sem esperar por ela. Sem esta trava, recarregar a página, ou dois
servidores pedindo o mesmo item, mandava outra invocação ao portal, e o arquivo que não rendeu texto legível voltava ao portal a cada recarga.
O que consome: as tabelas tentativa_de_baixa_na_hora e pausa_do_portal da migração 0036 do banco do piloto.
Quem usa: contato/lambdas/compras_banco.py, nas operações baixa_na_hora.reservar, baixa_na_hora.registrar e baixa_na_hora.pausa, que a tela
(contato/busca_nos_dois_bancos.py) e a baixa (contato/baixa_na_hora.py) chamam.
Como se prova: tests/test_busca_nos_dois_bancos.py, no banco de teste.

Entrada: o tipo do documento e as chaves das compras (reservar), ou o resultado de cada compra e a recusa do portal (registrar).
O que acontece:
1- Reservar pega, numa instrução só, as compras cuja próxima tentativa já pode sair, e as marca em curso por PRAZO_EM_CURSO_S. Duas telas ao
   mesmo tempo não reservam a mesma compra. Com o portal em pausa, nada é reservado.
2- Registrar grava a situação e o motivo de cada compra, com o prazo da próxima tentativa: a que rendeu texto e a que não rendeu texto
   legível esperam PRAZO_SEM_TEXTO_S, a que o portal recusou espera PAUSA_DEPOIS_DA_RECUSA_S, e a que a baixa não chegou a tentar fica livre
   na hora. A recusa do portal (o 429 e as outras: 401, 403, 451, 5xx e a página de verificação) grava a pausa do portal inteiro.
Os prazos e por quê:
- PRAZO_EM_CURSO_S, 120 s: a baixa espera a trava do leitor até 30 s (contato/baixa_na_hora.py, ESPERA_PELA_TRAVA_S) e tem teto de 60 s,
  e sobram 30 s para a invocação assíncrona começar. Se a invocação morrer no meio, a compra fica livre de novo em 2 minutos.
- PRAZO_SEM_TEXTO_S, 7 dias: o arquivo publicado no portal não muda sozinho, então pedir de novo no mesmo dia traz os mesmos bytes ilegíveis.
  Quem tira texto do PDF escaneado é a leitura de imagem da noite. Uma semana deixa entrar a errata ou o arquivo novo que o órgão publicar.
- PAUSA_DEPOIS_DA_RECUSA_S, 30 minutos: o portal não diz a janela do limite e o leitor não lê o Retry-After. A rodada da noite, depois de
  uma recusa, só volta ao portal na chamada seguinte do relógio, 45 minutos depois (03:30 e 04:15). Trinta minutos cobrem as janelas de
  limite por minuto e por quarto de hora e ficam abaixo desse intervalo.
Saída: reservar devolve {"reservadas", "outras": {chave: {situacao, motivo, depois_de}}, "pausa": {ate, motivo} ou nulo}. Registrar devolve
{"registradas", "pausa"}. As horas saem em texto, no horário de Brasília (DD/MM HH:MM).
"""
from __future__ import annotations

import re
from typing import Any

from contato import db

PRAZO_EM_CURSO_S = 120
PRAZO_SEM_TEXTO_S = 7 * 24 * 3600
PAUSA_DEPOIS_DA_RECUSA_S = 30 * 60
PORTAL = "pncp"
MAXIMO_DE_CHAVES = 3
TIPOS = ("estudo_tecnico", "termo_de_referencia", "edital", "contrato")
SITUACOES_DO_RESULTADO = ("com_texto", "sem_texto", "falhou", "nao_tentada")
PRAZO_DA_SITUACAO = {"com_texto": PRAZO_SEM_TEXTO_S, "sem_texto": PRAZO_SEM_TEXTO_S, "falhou": PAUSA_DEPOIS_DA_RECUSA_S, "nao_tentada": 0}
CHAVE = re.compile(r"\d{14}-[12]-\d+/\d{4}")
HORA_DE_BRASILIA = "to_char({} AT TIME ZONE 'America/Sao_Paulo', 'DD/MM HH24:MI')"


class EntradaInvalida(ValueError):
    """Pedido fora do formato."""


def _tipo_e_chaves(tipo: Any, chaves: Any) -> tuple[str, list[str]]:
    if tipo not in TIPOS:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS)}")
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_DE_CHAVES or not all(
            isinstance(c, str) and CHAVE.fullmatch(c) for c in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_DE_CHAVES} chaves de compra do portal")
    return tipo, list(dict.fromkeys(chaves))


def pausa(con: Any) -> dict[str, Any] | None:
    linha = con.execute(f"SELECT {HORA_DE_BRASILIA.format('ate')} AS ate, motivo FROM pausa_do_portal WHERE portal = %s AND ate > now()",
                        (PORTAL,)).fetchone()
    return {"ate": linha["ate"], "motivo": linha["motivo"]} if linha else None


def reservar(con: Any, *, tipo: Any, chaves: Any) -> dict[str, Any]:
    tipo, chaves = _tipo_e_chaves(tipo, chaves)
    parada = pausa(con)
    reservadas: list[str] = []
    if parada is None:
        with db.escrever(con):
            reservadas = [r["chave_compra"] for r in con.execute(
                "INSERT INTO tentativa_de_baixa_na_hora (chave_compra, tipo, situacao, nova_tentativa_depois_de) "
                "SELECT chave, %s, 'em_curso', now() + make_interval(secs => %s) FROM unnest(%s::text[]) AS chave "
                "ON CONFLICT (chave_compra, tipo) DO UPDATE SET situacao = 'em_curso', motivo = NULL, comecou_em = now(), terminou_em = NULL, "
                "tentativas = tentativa_de_baixa_na_hora.tentativas + 1, nova_tentativa_depois_de = EXCLUDED.nova_tentativa_depois_de "
                "WHERE tentativa_de_baixa_na_hora.nova_tentativa_depois_de <= now() RETURNING chave_compra",
                (tipo, PRAZO_EM_CURSO_S, chaves)).fetchall()]
    outras = {r["chave_compra"]: {"situacao": r["situacao"], "motivo": r["motivo"], "depois_de": r["depois_de"]} for r in con.execute(
        f"SELECT chave_compra, situacao, motivo, {HORA_DE_BRASILIA.format('nova_tentativa_depois_de')} AS depois_de "
        "FROM tentativa_de_baixa_na_hora WHERE tipo = %s AND chave_compra = ANY(%s) AND NOT (chave_compra = ANY(%s))",
        (tipo, chaves, reservadas)).fetchall()}
    return {"reservadas": [c for c in chaves if c in reservadas], "outras": outras, "pausa": parada}


def registrar(con: Any, *, tipo: Any, resultados: Any, recusa: Any = None) -> dict[str, Any]:
    if not isinstance(resultados, list) or not all(
            isinstance(r, dict) and set(r) == {"chave", "situacao", "motivo"} and r["situacao"] in SITUACOES_DO_RESULTADO
            and (r["motivo"] is None or isinstance(r["motivo"], str)) for r in resultados):
        raise EntradaInvalida(f"resultados tem de ser uma lista de {{chave, situacao, motivo}}, com situacao em {list(SITUACOES_DO_RESULTADO)}")
    if recusa is not None and not (isinstance(recusa, str) and recusa.strip()):
        raise EntradaInvalida("recusa é o motivo da recusa do portal, em texto, ou nulo")
    if resultados:
        tipo, _ = _tipo_e_chaves(tipo, [r["chave"] for r in resultados])
    with db.escrever(con):
        for r in resultados:
            con.execute(
                "INSERT INTO tentativa_de_baixa_na_hora (chave_compra, tipo, situacao, motivo, terminou_em, nova_tentativa_depois_de) "
                "VALUES (%s, %s, %s, %s, now(), now() + make_interval(secs => %s)) "
                "ON CONFLICT (chave_compra, tipo) DO UPDATE SET situacao = EXCLUDED.situacao, motivo = EXCLUDED.motivo, terminou_em = now(), "
                "nova_tentativa_depois_de = EXCLUDED.nova_tentativa_depois_de",
                (r["chave"], tipo, r["situacao"], (r["motivo"] or None) and r["motivo"][:500], PRAZO_DA_SITUACAO[r["situacao"]]))
        if recusa is not None:
            con.execute("INSERT INTO pausa_do_portal (portal, ate, motivo) VALUES (%s, now() + make_interval(secs => %s), %s) "
                        "ON CONFLICT (portal) DO UPDATE SET ate = EXCLUDED.ate, motivo = EXCLUDED.motivo, visto_em = now()",
                        (PORTAL, PAUSA_DEPOIS_DA_RECUSA_S, recusa.strip()[:500]))
    return {"registradas": len(resultados), "pausa": pausa(con)}
