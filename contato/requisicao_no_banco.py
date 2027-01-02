"""A gravação da requisição montada por regra (27/12/2026).

Para que serve: a requisição nasce na mesma transação em que o termo de referência é aprovado, em nome de quem aprovou, e o botão de escrever de novo passa pelo mesmo caminho.
Entrada: a compra, o estudo técnico e o termo de referência, lidos na transação. Processamento: contato/requisicao_da_compra.py escreve as partes, e aqui entra só a que mudou. A parte
que a pessoa corrigiu continua como ela escreveu, e só o que ela diz da forma da compra muda, quando a forma mudou. A verba não fica no texto: ele guarda uma marca, e o código da compra entra na hora de mostrar (contato/verba_da_compra.py). Saída: o documento do tipo requisicao, pronto, pelas mesmas tabelas do redator (contato/documentos_do_processo.py).
"""
from __future__ import annotations

from typing import Any

from contato import acesso_do_piloto, complemento_do_pedido, compra_em_andamento, db, documentos_do_processo, forma_da_compra, troca_do_dado
from contato.compra_em_andamento import CompraInvalida
from contato.requisicao_da_compra import NOME, com_a_forma_de_agora, partes

A_FORMA_MUDOU = {"trecho": "A forma da compra", "porque": "A forma mudou depois que alguém corrigiu esta parte. O sistema trocou só o que ela diz da forma. Confira o resto."}


def montar_em(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any], documento_id: int | None = None, *, termo_novo: bool = False) -> int:
    """Grava a requisição dentro da transação de quem chama. Sem `documento_id`, ela abre a primeira versão. Volta o número do documento. `termo_novo` diz que o termo acabou de ser aprovado."""
    compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
    if compra.get("dispensa_barrada"):
        raise CompraInvalida(forma_da_compra.por_que_nao_cabe(compra))
    complemento_do_pedido.dos_documentos_para_o_campo(a, usuario_id, processo_id, compra["processo"]["secretaria_slug"], [])
    compra = compra_em_andamento.completar(a, compra)
    lidas = {t: [dict(p) for p in a.execute(documentos_do_processo.PARTES_DE_AGORA, (compra["documentos"][t]["id"],)).fetchall()] if t in compra["documentos"] else []
             for t in ("estudo_tecnico", "termo_de_referencia")}
    novas, agora = partes(compra, lidas["estudo_tecnico"], lidas["termo_de_referencia"]), db.agora_iso()
    if documento_id is None:
        documento_id = a.execute("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, redator, comecou_em, chamado_em) VALUES (%s, 'requisicao', 1, %s, %s, %s, %s) RETURNING id",
                                 (processo_id, usuario_id, NOME, agora, agora)).fetchone()["id"]
    antes = {p["ordem"]: p for p in a.execute(documentos_do_processo.PARTES_DE_AGORA, (documento_id,)).fetchall()}
    for nova in novas:
        atual = antes.get(nova["ordem"])
        if termo_novo and atual and atual["por"] == "pessoa" and nova["chave"] == "motivo" and (texto := com_a_forma_de_agora(compra, atual["texto"] or "")) and texto != atual["texto"]:
            troca_do_dado.inserir_parte(a, processo_id, documento_id, usuario_id, "pessoa", {**atual, "texto": texto, "avisos": [A_FORMA_MUDOU]})
            continue
        if atual and atual["estado"] == "pronta" and (atual["por"] == "pessoa" or (atual["texto"], atual["quadros"]) == (nova["texto"], nova["quadros"])):
            continue
        troca_do_dado.inserir_parte(a, processo_id, documento_id, usuario_id, "sistema", {**nova, "estado": "pronta"})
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
