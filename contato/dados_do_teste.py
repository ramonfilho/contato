"""A saída dos dados do teste de uma prefeitura (migração 0060, 27/12/2026).

Entra: o dia em que o teste acabou, dito por quem é da Bring. Processa: a rotina do dia avisa em ramon@bring-data.com sete dias antes de os dados poderem sair, com a
lista do que sairia, e a saída só acontece com a confirmação de quem é da Bring. Sai: as compras, os documentos e as contas daquela prefeitura fora do banco, com a
quantidade de cada um guardada. Com contrato assinado nada sai, e quem garante isso é a própria função do banco."""
from __future__ import annotations

import datetime as dt
from typing import Any

from contato import acesso_do_piloto, db

DIAS_ATE_SAIR, DIAS_DE_AVISO = 30, 7
PALAVRA = "APAGAR"
# como cada tabela aparece para quem lê. A tabela que não está aqui aparece com o próprio nome, para nada sair sem ser dito
O_QUE_E = {"processo": "compras", "item_do_pedido": "itens dos pedidos", "movimento_do_processo": "mudanças de etapa", "andamento_da_compra": "envios, aprovações e devoluções",
           "campo_da_compra": "campos preenchidos", "documento_do_processo": "documentos escritos", "parte_do_documento": "partes dos documentos",
           "escolha_da_compra_parecida": "escolhas de compra parecida", "compra_publicada_do_processo": "ligações com compra publicada", "usuario": "contas de pessoas"}


class SaidaRecusada(ValueError):
    """O que foi pedido não pode ser feito agora. A frase diz por quê, e a tela mostra."""


def _quem_e_da_bring(con: db.Conexao, usuario_id: int) -> acesso_do_piloto.Usuario:
    quem = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if quem is None or not quem.ve_custo:
        raise acesso_do_piloto.AcessoNegado("so quem e da Bring cuida da saida dos dados do teste")
    return quem


def _hoje() -> dt.date:
    return dt.datetime.now(db.FUSO).date()


def _estado(con: db.Conexao, prefeitura_id: int) -> dict[str, Any]:
    linha = con.execute("SELECT terminou_em, contratou_em, avisado_em, confirmado_em, apagado_em, apagou FROM fim_do_teste WHERE prefeitura_id = %s", (prefeitura_id,)).fetchone()
    fim = dict(linha) if linha else dict.fromkeys(("terminou_em", "contratou_em", "avisado_em", "confirmado_em", "apagado_em", "apagou"))
    sai = fim["terminou_em"] + dt.timedelta(days=DIAS_ATE_SAIR) if fim["terminou_em"] else None
    dia = lambda d: d.astimezone(db.FUSO).date().isoformat() if isinstance(d, dt.datetime) else d.isoformat() if d else None  # noqa: E731
    return {"prefeitura": con.execute("SELECT nome FROM prefeitura WHERE id = %s", (prefeitura_id,)).fetchone()["nome"], "terminou_em": dia(fim["terminou_em"]),
            "contratou_em": dia(fim["contratou_em"]), "avisado_em": dia(fim["avisado_em"]), "apagado_em": dia(fim["apagado_em"]), "apagou": fim["apagou"],
            "aviso_em": dia(sai - dt.timedelta(days=DIAS_DE_AVISO)) if sai else None, "sai_em": dia(sai), "ja_pode": bool(sai and _hoje() >= sai),
            "sairia": con.execute("SELECT o_que_sai_do_teste(%s) AS s", (prefeitura_id,)).fetchone()["s"]}


def estado(con: db.Conexao, usuario_id: int) -> dict[str, Any]:
    """Em que pé está a saída dos dados, e o que sairia hoje."""
    return _estado(con, _quem_e_da_bring(con, usuario_id).prefeitura_id)


def marcar(con: db.Conexao, usuario_id: int, *, terminou_em: dt.date | None = None, contratou_em: dt.date | None = None) -> dict[str, Any]:
    """Grava o último dia do teste ou o dia do contrato. Mudar o fim do teste faz o aviso sair de novo na data certa."""
    prefeitura = _quem_e_da_bring(con, usuario_id).prefeitura_id
    if (terminou_em is None) == (contratou_em is None):
        raise SaidaRecusada("diga o dia do fim do teste ou o dia do contrato")
    with db.escrever(con):
        saiu = con.execute("SELECT apagado_em FROM fim_do_teste WHERE prefeitura_id = %s FOR UPDATE", (prefeitura,)).fetchone()
        if saiu and saiu["apagado_em"]:
            raise SaidaRecusada("os dados do teste já saíram")
        if terminou_em is not None:
            con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em) VALUES (%s, %s) ON CONFLICT (prefeitura_id) DO UPDATE "
                        "SET terminou_em = EXCLUDED.terminou_em, avisado_em = NULL", (prefeitura, terminou_em))
        elif saiu is None:      # contratou no meio do teste: o teste acabou no dia do contrato
            con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em, contratou_em) VALUES (%s, %s, %s)", (prefeitura, contratou_em, contratou_em))
        else:
            con.execute("UPDATE fim_do_teste SET contratou_em = %s WHERE prefeitura_id = %s", (contratou_em, prefeitura))
    return _estado(con, prefeitura)


def apagar(con: db.Conexao, usuario_id: int, *, palavra: str) -> dict[str, Any]:
    """Tira os dados do teste, com a palavra digitada e do trigésimo dia em diante. A confirmação e a saída são uma gravação só: se a saída falha, nada fica pela metade."""
    quem = _quem_e_da_bring(con, usuario_id)
    antes = _estado(con, quem.prefeitura_id)
    if palavra != PALAVRA:
        raise SaidaRecusada(f"escreva {PALAVRA} para confirmar")
    if antes["contratou_em"]:
        raise SaidaRecusada("a prefeitura assinou contrato, e nada sai")
    if antes["apagado_em"]:
        raise SaidaRecusada("os dados do teste já saíram")
    if not antes["ja_pode"]:
        raise SaidaRecusada("ainda não chegou o dia em que os dados podem sair")
    with db.escrever(con):
        con.execute("UPDATE fim_do_teste SET confirmado_por = %s, confirmado_em = now() WHERE prefeitura_id = %s", (quem.id, quem.prefeitura_id))
        con.execute("SELECT apagar_dados_do_teste(%s, %s)", (quem.prefeitura_id, db.agora_iso()))
    return _estado(con, quem.prefeitura_id)


def a_avisar(con: db.Conexao) -> list[dict[str, Any]]:
    """As prefeituras cujo aviso é para hoje ou já passou da hora, sem contrato, sem aviso ainda e com os dados no banco."""
    linhas = con.execute("SELECT prefeitura_id FROM fim_do_teste WHERE contratou_em IS NULL AND avisado_em IS NULL AND apagado_em IS NULL AND terminou_em + %s <= %s ORDER BY 1",
                         (DIAS_ATE_SAIR - DIAS_DE_AVISO, _hoje())).fetchall()
    return [{"prefeitura_id": l["prefeitura_id"], **_estado(con, l["prefeitura_id"])} for l in linhas]


def avisado(con: db.Conexao, prefeitura_id: int) -> dict[str, bool]:
    """O e-mail saiu: o aviso não se repete, a não ser que o fim do teste mude."""
    return {"marcou": con.execute("UPDATE fim_do_teste SET avisado_em = now() WHERE prefeitura_id = %s AND avisado_em IS NULL", (prefeitura_id,)).rowcount == 1}
