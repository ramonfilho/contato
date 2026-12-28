"""A gravação da requisição montada por regra (27/12/2026).

Para que serve: a requisição nasce na mesma transação em que o termo de referência é aprovado, em nome de quem aprovou, e o botão de escrever de novo passa pelo mesmo caminho.
Entrada: a compra, o estudo técnico e o termo de referência, lidos na transação. Processamento: contato/requisicao_da_compra.py escreve as partes, e aqui entra só a que mudou. A parte
que a pessoa corrigiu continua como ela escreveu, menos a dotação, que é a da compra (contato/dotacao_da_compra.py). Saída: o documento do tipo requisicao, pronto, pelas mesmas tabelas do redator (contato/documentos_do_processo.py).
"""
from __future__ import annotations

from collections.abc import Collection
from typing import Any

from contato import acesso_do_piloto, compra_em_andamento, db, documentos_do_processo, dotacao_da_compra, troca_do_dado
from contato.compra_em_andamento import CompraInvalida
from contato.requisicao_da_compra import NOME, partes


def montar_em(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any], documento_id: int | None = None, sairam: Collection[str] = ()) -> int:
    """Grava a requisição dentro da transação de quem chama. Sem `documento_id`, ela abre a primeira versão. `sairam` são os códigos de dotação que a pessoa acabou de tirar.
    Volta o número do documento."""
    compra = compra_em_andamento.completar(a, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro))
    lidas = {t: [dict(p) for p in a.execute(documentos_do_processo.PARTES_DE_AGORA, (compra["documentos"][t]["id"],)).fetchall()] if t in compra["documentos"] else []
             for t in ("estudo_tecnico", "termo_de_referencia")}
    novas, agora = partes(compra, lidas["estudo_tecnico"], lidas["termo_de_referencia"]), db.agora_iso()
    if documento_id is None:
        documento_id = a.execute("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, redator, comecou_em, chamado_em) VALUES (%s, 'requisicao', 1, %s, %s, %s, %s) RETURNING id",
                                 (processo_id, usuario_id, NOME, agora, agora)).fetchone()["id"]
    antes = {p["ordem"]: p for p in a.execute(documentos_do_processo.PARTES_DE_AGORA, (documento_id,)).fetchall()}
    for nova in novas:
        atual = antes.get(nova["ordem"])
        dela = bool(atual and atual["estado"] == "pronta" and atual["por"] == "pessoa")
        if dela:
            nova = dotacao_da_compra.na_parte_dela(a, atual, processo_id, sairam)
        if atual and atual["estado"] == "pronta" and (atual["texto"], atual["quadros"]) == (nova["texto"], nova["quadros"]):
            continue
        troca_do_dado.inserir_parte(a, processo_id, documento_id, atual["usuario_id"] if dela else usuario_id, "pessoa" if dela else "sistema", {**nova, "estado": "pronta"})
    a.execute("UPDATE documento_do_processo SET redator = %s, terminou_em = COALESCE(terminou_em, %s) WHERE id = %s", (NOME, agora, documento_id))
    return documento_id


def montar(con: db.Conexao, usuario_id: int, documento_id: int) -> dict[str, Any]:
    """A operação do botão Escrever: preenche a versão que a tela acabou de abrir, ou a parte que a pessoa mandou escrever de novo."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        documento = documentos_do_processo._para_o_redator(v, documento_id)
    if documento["tipo"] != "requisicao":
        raise CompraInvalida("só a requisição é montada por regra")
    if not documento["e_a_ultima"]:
        return {"terminou": False, "parar": True}
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, documento["processo_id"])
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        montar_em(a, usuario_id, documento["processo_id"], cadastro, documento_id)
    return {"terminou": True, "parar": False}
