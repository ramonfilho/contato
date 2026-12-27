"""A saída das contas e dos nomes do teste de uma prefeitura (migração 0060, Decisão 302 de 27/12/2026).

Entra: o dia em que o teste acabou, dito por quem é da Bring. Processa: a rotina do dia avisa em ramon@bring-data.com sete dias antes de as contas poderem sair, com a
lista do que sairia, e a saída só acontece com a confirmação de quem é da Bring. Sai: cada conta vira o cargo e a secretaria, e o nome digitado numa compra é retirado.
As compras e os documentos ficam, sem nome. Com contrato assinado, sem o aviso ou com menos de sete dias dele nada sai, e quem garante isso é a própria função do banco."""
from __future__ import annotations

import datetime as dt
from typing import Any

from contato import acesso_do_piloto, db

DIAS_ATE_SAIR, DIAS_DE_AVISO = 30, 7
PALAVRA = "APAGAR"
TRECHOS_POR_NOME = 20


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
    with acesso_do_piloto.leitura_do_sistema(con, "fim_do_teste", prefeitura_id) as v:
        return _ler_o_estado(v, prefeitura_id)


def _ler_o_estado(con: db.Conexao, prefeitura_id: int) -> dict[str, Any]:
    linha = con.execute("SELECT terminou_em, contratou_em, avisado_em, confirmado_em, apagado_em, apagou FROM fim_do_teste WHERE prefeitura_id = %s", (prefeitura_id,)).fetchone()
    fim = dict(linha) if linha else dict.fromkeys(("terminou_em", "contratou_em", "avisado_em", "confirmado_em", "apagado_em", "apagou"))
    dia = lambda d: d.astimezone(db.FUSO).date().isoformat() if isinstance(d, dt.datetime) else d.isoformat() if d else None  # noqa: E731
    aviso_em, sai, hoje = None, None, _hoje()
    if fim["terminou_em"]:      # os 30 dias contam do fim do teste, e os 7, do dia em que o aviso saiu. O que ainda não saiu não sai antes de hoje
        aviso_em = fim["avisado_em"].astimezone(db.FUSO).date() if fim["avisado_em"] else max(fim["terminou_em"] + dt.timedelta(days=DIAS_ATE_SAIR - DIAS_DE_AVISO), hoje)
        sai = max(fim["terminou_em"] + dt.timedelta(days=DIAS_ATE_SAIR), aviso_em + dt.timedelta(days=DIAS_DE_AVISO))
    return {"prefeitura": con.execute("SELECT nome FROM prefeitura WHERE id = %s", (prefeitura_id,)).fetchone()["nome"], "terminou_em": dia(fim["terminou_em"]),
            "contratou_em": dia(fim["contratou_em"]), "avisado_em": dia(fim["avisado_em"]), "apagado_em": dia(fim["apagado_em"]), "apagou": fim["apagou"],
            "aviso_em": dia(aviso_em), "sai_em": dia(sai), "ja_pode": bool(fim["avisado_em"] and sai and hoje >= sai),
            "contas": [dict(l) for l in con.execute("SELECT u.nome, COALESCE(s.nome, 'Setor de compras') AS secretaria FROM usuario u LEFT JOIN secretaria s ON s.id = u.secretaria_id "
                                                    "WHERE u.prefeitura_id = %s AND NOT u.ve_custo AND u.apagada_em IS NULL ORDER BY 1", (prefeitura_id,)).fetchall()],
            "nomes_digitados": 0 if fim["apagado_em"] else con.execute("SELECT count(DISTINCT btrim(valor)) AS n FROM nome_digitado_na_compra WHERE prefeitura_id = %s", (prefeitura_id,)).fetchone()["n"]}


def estado(con: db.Conexao, usuario_id: int) -> dict[str, Any]:
    """Em que pé está a saída, e o que sairia hoje. No dia em que as contas já podem sair vêm também os nomes que alguém precisa conferir antes (a_conferir)."""
    e = _estado(con, _quem_e_da_bring(con, usuario_id).prefeitura_id)
    return {**e, "a_conferir": a_conferir(con, usuario_id) if e["ja_pode"] and not e["contratou_em"] and not e["apagado_em"] else []}


def a_conferir(con: db.Conexao, usuario_id: int) -> list[dict[str, Any]]:
    """Os nomes que a saída não tira sozinha dos textos, porque têm uma palavra só ou são iguais ao da conta que fica, cada um com os trechos em que aparece."""
    nomes: dict[str, dict[str, Any]] = {}
    for l in con.execute("SELECT nome, compra, trecho FROM nomes_a_conferir(%s)", (_quem_e_da_bring(con, usuario_id).prefeitura_id,)).fetchall():
        nome = nomes.setdefault(l["nome"], {"nome": l["nome"], "trechos": [], "quantos": 0})
        nome["quantos"] += 1
        if len(nome["trechos"]) < TRECHOS_POR_NOME:
            nome["trechos"].append({"compra": l["compra"], "trecho": l["trecho"]})
    return list(nomes.values())


def marcar(con: db.Conexao, usuario_id: int, *, terminou_em: dt.date | None = None, contratou_em: dt.date | None = None) -> dict[str, Any]:
    """Grava o último dia do teste ou o dia do contrato. Mudar o fim do teste faz o aviso sair de novo na data certa, e quem desfaz o velho é o banco."""
    prefeitura = _quem_e_da_bring(con, usuario_id).prefeitura_id
    if (terminou_em is None) == (contratou_em is None):
        raise SaidaRecusada("diga o dia do fim do teste ou o dia do contrato")
    with db.escrever(con):
        saiu = con.execute("SELECT apagado_em FROM fim_do_teste WHERE prefeitura_id = %s FOR UPDATE", (prefeitura,)).fetchone()
        if saiu and saiu["apagado_em"]:
            raise SaidaRecusada("as contas e os nomes do teste já saíram")
        if terminou_em is not None:
            con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em) VALUES (%s, %s) ON CONFLICT (prefeitura_id) DO UPDATE "
                        "SET terminou_em = EXCLUDED.terminou_em", (prefeitura, terminou_em))
        elif saiu is None:      # contratou no meio do teste: o teste acabou no dia do contrato
            con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em, contratou_em) VALUES (%s, %s, %s)", (prefeitura, contratou_em, contratou_em))
        else:
            con.execute("UPDATE fim_do_teste SET contratou_em = %s WHERE prefeitura_id = %s", (contratou_em, prefeitura))
    return _estado(con, prefeitura)


def apagar(con: db.Conexao, usuario_id: int, *, palavra: str, vistos: list[str] | None = None, tirar: list[str] | None = None) -> dict[str, Any]:
    """Tira as contas e os nomes do teste, com a palavra digitada, do trigésimo dia em diante e com sete dias do aviso. A confirmação e a saída são uma gravação só: se a saída falha, nada fica pela metade.
    `vistos` são os nomes que a pessoa conferiu na página, e `tirar`, os que ela deixou marcados. Sem ver todos, nada sai."""
    quem = _quem_e_da_bring(con, usuario_id)
    antes = _estado(con, quem.prefeitura_id)
    if palavra != PALAVRA:
        raise SaidaRecusada(f"escreva {PALAVRA} para confirmar")
    if antes["contratou_em"]:
        raise SaidaRecusada("a prefeitura assinou contrato, e nada sai")
    if antes["apagado_em"]:
        raise SaidaRecusada("as contas e os nomes do teste já saíram")
    if antes["terminou_em"] and not antes["avisado_em"]:
        raise SaidaRecusada("o aviso dos sete dias ainda não saiu, e sem ele nada sai")
    if not antes["ja_pode"]:
        raise SaidaRecusada("ainda não chegou o dia em que as contas podem sair")
    if {n["nome"] for n in a_conferir(con, usuario_id)} - set(vistos or []):
        raise SaidaRecusada("falta conferir os nomes da lista desta página")
    with db.escrever(con):      # a função do banco escreve quem confirmou, confere tudo de novo e tira
        con.execute("SELECT apagar_dados_do_teste(%s, %s, %s, %s)", (quem.prefeitura_id, quem.id, db.agora_iso(), [n for n in tirar or [] if n in (vistos or [])]))
    return _estado(con, quem.prefeitura_id)


def a_avisar(con: db.Conexao) -> list[dict[str, Any]]:
    """As prefeituras cujo aviso é para hoje ou já passou da hora, sem contrato, sem aviso ainda e com as contas no banco. Cada uma vem com o código do envio, que só vale
    para esta rodada: sem ele ninguém anota o aviso."""
    linhas = con.execute("SELECT prefeitura_id FROM fim_do_teste WHERE contratou_em IS NULL AND avisado_em IS NULL AND apagado_em IS NULL AND terminou_em + %s <= %s ORDER BY 1",
                         (DIAS_ATE_SAIR - DIAS_DE_AVISO, _hoje())).fetchall()
    with db.escrever(con):
        codigos = {l["prefeitura_id"]: con.execute("SELECT abrir_aviso_do_teste(%s) AS codigo", (l["prefeitura_id"],)).fetchone()["codigo"] for l in linhas}
    return [{"prefeitura_id": p, "codigo": codigo, **_estado(con, p)} for p, codigo in codigos.items() if codigo]


def avisado(con: db.Conexao, prefeitura_id: int, terminou_em: dt.date, *, codigo: str, mensagem: str) -> dict[str, bool]:
    """O e-mail saiu: `codigo` é o que a rodada recebeu em a_avisar, e `mensagem`, o número que o serviço de e-mail devolveu. O aviso não se repete, a não ser que o fim do
    teste mude. Se ele mudou enquanto o e-mail saía, o aviso era do dia velho e não conta."""
    with db.escrever(con):
        return {"marcou": con.execute("SELECT anotar_aviso_do_teste(%s, %s, %s, %s) AS marcou", (prefeitura_id, terminou_em, codigo, mensagem)).fetchone()["marcou"]}


def aviso(e: dict[str, Any]) -> tuple[str, str]:
    """O e-mail dos sete dias: quando sai, o que sai, o que fica e o que fazer. `e` é uma linha de a_avisar."""
    br = lambda d: dt.date.fromisoformat(d).strftime("%d/%m/%Y")  # noqa: E731
    contas = "\n".join(f"- {c['nome']}, {c['secretaria']}" for c in e["contas"]) or "- nenhuma conta"
    return (f"Teste acabou: contas podem sair em {br(e['sai_em'])}",
            f"O teste com {e['prefeitura']} acabou em {br(e['terminou_em'])}, e não há contrato gravado.\n\n"
            f"A partir de {br(e['sai_em'])} estas contas podem sair do sistema, e no lugar de cada nome ficam o cargo e a secretaria:\n{contas}\n\n"
            f"Também saem {e['nomes_digitados']} nomes digitados nas compras. As compras e os documentos ficam, sem nome.\n\n"
            "Nada sai sozinho. Para tirar, entre no sistema, abra Dados do teste e escreva APAGAR.\n"
            "Se a prefeitura assinou o contrato, grave o dia dele na mesma página, e nada sai.\n")
