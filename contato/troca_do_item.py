"""A troca do item depois que o pedido abre, até a aprovação do estudo técnico, e o cancelamento do pedido (Decisões 1410, 413 e 414, 01/01/2027).

Para que serve: "Tem que ter a opção de trocar item depois que o pedido abre. Isso fica aberto até a aprovação do Estudo Técnico." (Ramon). Depois dela, a pessoa cancela o pedido e faz outro.
Entrada: o pedido aberto e as linhas dele como a pessoa as deixou, com o texto, a quantidade, a unidade e o item do Catálogo Federal.
Processamento: a linha que mudou é trocada no mesmo lugar, e a tabela troca_do_item (migração 0077) guarda o que era, o que ficou e o corte: a última linha, nas outras tabelas, que era do item de antes.
Quando só muda a quantidade ou a unidade, ou uma linha sai (`so_ajusta`), o modelo e o que a pessoa preencheu na página do pedido ficam como estavam. Quando entra item novo, ou um item é trocado por outro, o modelo e
o plano anual são perguntados de novo, e o resto volta escrito para ela confirmar. Nos dois casos o estudo técnico, a ficha da compra e o envio que esperava aprovação são refeitos. Os preços já se refazem sozinhos, porque
cada pesquisa guarda o item como ele estava (contato/pesquisa_de_precos.py). Nada é apagado: quem lê só conta o que veio depois do corte. O que a pessoa tinha escrito volta como sugestão (`devolver_o_escrito`).
Saída: {"trocou": quantas linhas}. O pedido cancelado fica no campo `cancelado` de campo_da_compra."""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from contato import estudo_dispensado, etapas_da_compra, forma_da_compra
from contato.falta_no_pedido import SEGUIU

CANCELADO = "cancelado"                              # o campo de campo_da_compra, na etapa pedido
JA_CANCELADO = "Este pedido foi cancelado, e nada muda mais nele"
SO_QUEM_ABRIU = "Só quem abriu o pedido pode cancelar"
DA_PESSOA = "Escrito por quem fez o pedido."         # a origem do que ela escreveu ou mudou (complemento_do_pedido._gravar_o_conferido)
DE_ANTES = "Estava no pedido antes da troca do item. Confira."
CAMPOS = ("tipo", "codigo", "descricao", "texto", "quantidade", "unidade")
ESCRITO = "escrito"                                  # dentro do corte da edição: os textos escritos à mão que o pedido já tinha
CONFERIU = {"motivo": "conferiu_o_motivo", "forma": "conferiu_o_motivo_da_forma"}          # os campos de campo_da_compra que guardam a edição depois da qual ela disse que o texto está certo
TABELAS = {"complemento": "complemento_do_pedido", "modelo": "escolha_da_compra_parecida", "documento": "documento_do_processo", "andamento": "andamento_da_compra", "campo": "campo_da_compra"}


def passou_do_estudo(compra: Mapping[str, Any]) -> bool:
    """O estudo técnico já foi aprovado, ou a compra que segue sem ele já saiu da etapa dele: com a justificativa aceita ou, na emergência, quando passa aos preços (Decisão 413, 01/01/2027).
    Não reabre, mesmo que a compra volte depois."""
    return compra["processo"]["etapa"] not in estudo_dispensado.ATE_O_ESTUDO or any(m["para_etapa"] not in estudo_dispensado.ATE_O_ESTUDO for m in compra["movimentos"])


def outro_item(m: Mapping[str, Any]) -> bool:
    """A linha entrou, saiu ou passou a ser de outra coisa. A que só mudou a quantidade ou a unidade continua a mesma."""
    return not m["antes"] or not m["depois"] or any(m["antes"][c] != m["depois"][c] for c in ("tipo", "codigo", "texto"))


def so_ajusta(t: Mapping[str, Any]) -> bool:
    """A edição só mexeu em quantidade e unidade, ou tirou linha. O que a pessoa preencheu continua valendo (02/01/2027)."""
    return all(m["antes"] and (not m["depois"] or not outro_item(m)) for m in t["mudou"])


def _limpo(texto: Any) -> str:
    return " ".join(str(texto or "").split())


def por_conferir(compra: Mapping[str, Any], qual: str, texto: Any, em: str = "") -> int:
    """O número da última edição do pedido, se este texto escrito à mão é de antes dela e a pessoa não mexeu nele nem o confirmou depois. Senão, zero. O sistema não procura adivinhar o que o texto cita.
    `em` é a hora em que o texto foi gravado, e só serve para a edição feita antes de 02/01/2027, às 13h, que não guardava os textos."""
    t = (compra.get("trocas") or [None])[-1]
    if not t or not _limpo(texto) or (compra.get("campos") or {}).get("pedido", {}).get(CONFERIU[qual]) == str(t["id"]):
        return 0
    eram = t["corte"].get(ESCRITO)
    return t["id"] if (_limpo(texto) in eram if eram is not None else str(em or "") <= t["feita_em"]) else 0


def _o_que_estava_escrito(a: Any, processo_id: int, trocas: Sequence[Mapping[str, Any]]) -> list[str]:
    """Os textos do pedido antes desta edição: o motivo, o motivo da forma da compra e o que ela ainda não confirmou. O rascunho de outra pessoa o banco não mostra."""
    linhas = a.execute("SELECT valor->>'motivo' AS um, valor->>'outro' AS dois FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'motivo' "
                       "UNION SELECT valor, NULL FROM campo_da_compra WHERE processo_id = %s AND campo = %s "
                       "UNION SELECT campos->>'motivo', campos->>'outro' FROM rascunho_do_complemento WHERE processo_id = %s", (processo_id, processo_id, forma_da_compra.MOTIVO, processo_id)).fetchall()
    return sorted({*(trocas[-1]["corte"].get(ESCRITO) or [] if trocas else []), *(_limpo(l[k]) for l in linhas for k in ("um", "dois"))} - {""})


def texto_certo(con: Any, usuario_id: int, processo_id: int, *, qual: str, troca: int) -> dict[str, Any]:
    """A pessoa leu o texto escrito à mão depois de o pedido mudar, e ele continua valendo. `troca` é a edição que a página mostrava: a que veio depois dela pede outra conferência."""
    from contato import acesso_do_piloto, compra_em_andamento, db
    if qual not in CONFERIU:
        raise compra_em_andamento.CompraInvalida("este texto não se confirma aqui")
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra, pode = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro), etapas_da_compra.pode_mudar_a_forma if qual == "forma" else etapas_da_compra.pode_mudar_o_endereco
        if not pode({"id": usuario.id, "papel": usuario.papel}, compra) or troca not in {t["id"] for t in compra["trocas"]}:
            raise compra_em_andamento.CompraInvalida("Este texto não muda mais, ou o pedido é outro. Abra a página de novo")
        compra_em_andamento._gravar_campo(a, usuario_id, processo_id, "pedido", CONFERIU[qual], str(troca), db.agora_iso())
    return {"feito": True}


def no_banco(v: Any) -> bool:
    """As migrações 0077 e 0078 já estão neste banco. Antes delas, o Editar pedido não aparece em tela nenhuma."""
    return v.execute("SELECT to_regclass('troca_do_item') IS NOT NULL AND EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('item_do_pedido') AND attname = 'saiu_em' AND NOT attisdropped) AS tem").fetchone()["tem"]


def pode_trocar(quem: Mapping[str, Any], compra: dict[str, Any]) -> bool:
    return bool(compra.get("edita_o_pedido")) and not compra.get("cancelada") and not passou_do_estudo(compra) and etapas_da_compra.SECRETARIA in etapas_da_compra.faz_a_parte_de(dict(quem), compra)


def pode_cancelar(quem: Mapping[str, Any], compra: dict[str, Any]) -> bool:
    """Só a conta que abriu o pedido ("414: quem abriu.", Ramon, 01/01/2027), até o Pronto para publicar. As duas regras moram só aqui. Não depende da migração 0077: ele grava só em campo_da_compra."""
    return not compra.get("cancelada") and ainda_cancela(compra) and quem["id"] == compra["processo"]["aberto_por"]


def ainda_cancela(compra: dict[str, Any]) -> bool:
    return etapas_da_compra.etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None) != "pronto"


def ler_trocas(v: Any, processos: Iterable[int]) -> dict[int, list[dict[str, Any]]]:
    """{compra: as trocas dela, da mais velha para a mais nova}. Nos minutos da publicação o código novo encontra o banco sem a migração 0077, e nenhuma compra tem troca."""
    if not no_banco(v):
        return {}
    saida: dict[int, list[dict[str, Any]]] = {}
    for l in v.execute("SELECT id, processo_id, mudou, refaz, corte, usuario_id, feita_em FROM troca_do_item WHERE processo_id = ANY(%s) ORDER BY id", (list(processos),)).fetchall():
        saida.setdefault(l["processo_id"], []).append(dict(l))
    return saida


# o que se põe no WHERE de quem lê uma das TABELAS, com `do_corte` nos dois valores dela
SO_DEPOIS_DA_TROCA = "NOT EXISTS (SELECT 1 FROM unnest(%s::int[], %s::int[]) AS corte (compra, ate) WHERE compra = processo_id AND id <= ate)"


def do_corte(trocas: Mapping[int, Sequence[Mapping[str, Any]]], qual: str) -> tuple[list[int], list[int]]:
    return list(trocas), [int(t[-1]["corte"][qual]) for t in trocas.values()]


def corte(v: Any, processo_id: int, qual: str) -> int:
    """A última linha daquela tabela que era do item de antes, ou zero no pedido sem troca."""
    trocas = ler_trocas(v, [processo_id]).get(processo_id)
    return int(trocas[-1]["corte"][qual]) if trocas else 0


def parou(a: Any, processo_id: int, documento_id: int) -> bool:
    """O documento é do item de antes da troca, ou o pedido foi cancelado: o redator não escreve mais nele."""
    return documento_id <= corte(a, processo_id, "documento") or cancelado(a, processo_id)


def recusar_o_cancelado(con: Any, usuario_id: int, processo_id: int) -> None:
    """Antes de cada gravação da tela (contato/lambdas/compras_banco.py). A compra que a pessoa não vê segue, e a própria operação a recusa."""
    from contato import acesso_do_piloto, compra_em_andamento
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        ja = cancelado(v, processo_id)
    if ja:
        raise compra_em_andamento.CompraInvalida(JA_CANCELADO)


def cancelado(v: Any, processo_id: int) -> bool:
    return v.execute("SELECT 1 FROM campo_da_compra WHERE processo_id = %s AND etapa = 'pedido' AND campo = %s LIMIT 1", (processo_id, CANCELADO)).fetchone() is not None


def _lado(linha: Mapping[str, Any]) -> dict[str, Any]:
    return {**{c: linha[c] for c in CAMPOS}, "quantidade": f"{Decimal(str(linha['quantidade'])).normalize():f}", "unidade": linha["unidade"] or "unidade"}


def trocar_item(con: Any, usuario_id: int, processo_id: int, *, itens: Any, visto: int = 0) -> dict[str, Any]:
    """`itens` traz o pedido como a pessoa o deixou, no formato de pedido.abrir. A linha que já existia vem com o item_id dela, a nova vem sem ele, e a que falta saiu do pedido. `visto` é a última troca que a página mostrava: se outra pessoa trocou depois, nada é gravado."""
    from psycopg.types.json import Jsonb

    from contato import acesso_do_piloto, complemento_do_pedido, compra_em_andamento, db, processo_da_compra
    recusa = compra_em_andamento.CompraInvalida
    if not isinstance(itens, list) or not all(isinstance(i, dict) and type(i.get("item_id")) in (int, type(None)) for i in itens):
        raise recusa("o número do item do pedido não é um número")
    if not itens:
        raise recusa("O pedido precisa de pelo menos uma linha")
    linhas = processo_da_compra.conferir_itens(con, usuario_id, [{k: x for k, x in i.items() if k != "item_id"} for i in itens])
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if compra.get("cancelada"):
            raise recusa(JA_CANCELADO)
        if passou_do_estudo(compra):
            raise recusa("O estudo técnico já passou, e o item não muda mais. Para comprar outro, cancele este pedido e faça outro")
        if not pode_trocar({"id": usuario.id, "papel": usuario.papel}, compra):
            raise recusa(compra_em_andamento.SO_QUEM_FAZ)
        if compra["trocas"] and compra["trocas"][-1]["id"] > visto:
            raise recusa("Outra pessoa trocou um item deste pedido enquanto você escrevia. Abra a troca de novo e confira")
        antes = {l["id"]: _lado(l) for l in a.execute("SELECT id, tipo, codigo, descricao, texto, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()}
        ficam = [i["item_id"] for i in itens if i.get("item_id") is not None]
        if len(set(ficam)) != len(ficam) or not set(ficam) <= set(antes):
            raise recusa("Uma das linhas não é deste pedido. Abra a página de novo e confira")
        como_ficou = [{**_lado(dict(zip(("tipo", "codigo", "descricao", "quantidade", "texto", "unidade"), l, strict=True))), **({"sem_ia": i["sem_ia"]} if i.get("sem_ia") else {})} for i, l in zip(itens, linhas, strict=True)]
        depois = {i["item_id"]: d for i, d in zip(itens, como_ficou, strict=True) if i.get("item_id") is not None}
        mudou = [{"item_id": n, "antes": antes[n], "depois": depois.get(n)} for n in antes if n not in depois or any(antes[n][c] != depois[n][c] for c in CAMPOS if c != "descricao")]
        novas = [d for i, d in zip(itens, como_ficou, strict=True) if i.get("item_id") is None]
        if not mudou and not novas:
            return {"trocou": 0}
        for d in novas:
            posta = a.execute("INSERT INTO item_do_pedido (processo_id, tipo, codigo, descricao, texto, quantidade, unidade) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id", (processo_id, *(d[c] for c in CAMPOS))).fetchone()
            mudou.append({"item_id": posta["id"], "antes": None, "depois": d})
        agora, ponto, ajusta = db.agora_iso(), etapas_da_compra.situar(compra), so_ajusta({"mudou": mudou})
        refaz = [nome for nome, havia in (("modelo", compra["modelo"] is not None and not ajusta), ("estudo", "estudo_tecnico" in compra["documentos"]),
                                          ("aprovacao", ponto["etapa"] == estudo_dispensado.ETAPA and ponto["momento"] in ("aprovar", "justificativa")),
                                          ("complemento", not ajusta and a.execute("SELECT 1 FROM complemento_do_pedido WHERE processo_id = %s AND confirmado LIMIT 1", (processo_id,)).fetchone() is not None)) if havia]
        do_estudo = a.execute("SELECT valor FROM campo_da_compra WHERE processo_id = %s AND campo = %s ORDER BY id DESC LIMIT 1", (processo_id, estudo_dispensado.POR_QUE)).fetchone()
        if do_estudo and do_estudo["valor"]:          # a frase dela fica, e espera ser conferida (estudo_dispensado.que_caminho)
            refaz.append("justificativa")
        if not ajusta and "complemento" not in refaz and complemento_do_pedido.tem_rascunho(a, usuario_id, processo_id):
            refaz.append("rascunho")
        cortes = {nome: a.execute(f"SELECT COALESCE(max(id), 0) AS n FROM {tabela} WHERE processo_id = %s", (processo_id,)).fetchone()["n"] for nome, tabela in TABELAS.items()}
        if ajusta:          # o modelo e o que ela preencheu continuam valendo: o corte deles fica onde estava
            cortes.update({nome: int(compra["trocas"][-1]["corte"][nome]) if compra["trocas"] else 0 for nome in ("modelo", "complemento")})
        cortes[ESCRITO] = _o_que_estava_escrito(a, processo_id, compra["trocas"])
        titulo = processo_da_compra._titulo_do_pedido([(l["tipo"], l["codigo"], l["descricao"], Decimal(l["quantidade"]), l["texto"], l["unidade"]) for l in [*(depois[n] for n in antes if n in depois), *novas]])
        a.execute("INSERT INTO troca_do_item (processo_id, mudou, refaz, corte, titulo, usuario_id, feita_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, Jsonb(mudou), Jsonb(refaz), Jsonb(cortes), titulo, usuario_id, agora))
        for etapa, campo, tem in ((forma_da_compra.ETAPA, forma_da_compra.DO_SISTEMA, compra["forma"].get("do_sistema")), (estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, compra["sem_estudo"].get(estudo_dispensado.CAMINHO)),
                                  (estudo_dispensado.ETAPA, estudo_dispensado.CAMPO, not ajusta and estudo_dispensado.chave(compra))):
            if tem:          # o que o sistema concluiu do item de antes e mora em campo_da_compra. O que a pessoa escreveu fica
                compra_em_andamento._gravar_campo(a, usuario_id, processo_id, etapa, campo, None, agora)
        if compra["processo"]["etapa"] != "pedido":
            processo_da_compra._mover_em(a, usuario_id, processo_id, "devolucao", "pedido", "O item do pedido foi trocado.")
        if ajusta:
            _acertar_as_quantidades(a, usuario_id, processo_id, mudou, antes)
    if ajusta and compra["modelo"] is not None:          # quem diz o caminho do estudo é a escolha do modelo, que aqui não se repete
        cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            compra_em_andamento.decidir_o_caminho(a, usuario_id, processo_id, cadastro)
    return {"trocou": len(mudou)}


def _acertar_as_quantidades(a: Any, usuario_id: int, processo_id: int, mudou: Sequence[Mapping[str, Any]], antes: Mapping[int, Mapping[str, Any]]) -> None:
    """Depois de um ajuste, só o que repete a quantidade muda. A frase pronta do motivo sai com os números de agora, e a divisão em tamanhos que já não fecha com o total espera ser conferida, com o que ela escreveu."""
    from contato import complemento_do_pedido as complemento
    quem = a.execute("SELECT s.nome FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE p.id = %s", (processo_id,)).fetchone()["nome"]
    itens = [dict(l) for l in a.execute("SELECT id, tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]
    outra_conta = {m["item_id"] for m in mudou if m["depois"] and m["antes"]["quantidade"] != m["depois"]["quantidade"]}
    for g in complemento._gravadas(a, processo_id):
        v = g["valor"]
        if g["assunto"] == "motivo" and not complemento.motivo_da_pessoa(v, quem, list(antes.values())):
            novo = {**{k: x for k, x in v.items() if k != "falta_o_porque"}, **complemento._dito_do_motivo(quem, itens, v.get("aconteceu") or "", v.get("outro") or "")}
            if novo != v:
                complemento._gravar(a, usuario_id, processo_id, "motivo", None, novo, g["opcoes"], g["origem"], pelo_modelo=g["pelo_modelo"], confirmado=g["confirmado"])
        elif g["assunto"] == "variacao" and g["item_id"] in outra_conta and v.get("partes"):
            item = next(i for i in itens if i["id"] == g["item_id"])
            if complemento.e_a_sugestao(item, v):          # a sugestão se refaz para a quantidade nova, e a pessoa confirma com um clique
                complemento._gravar(a, usuario_id, processo_id, "variacao", g["item_id"], *(complemento.sugerir_variacao(item) or ({"nome": v["nome"], "partes": []}, [], g["origem"])))
            elif g["confirmado"]:          # os números são dela: ficam como estão, e a página pede que ela acerte a soma
                complemento._gravar(a, usuario_id, processo_id, "variacao", g["item_id"], v, g["opcoes"], DE_ANTES)


def itens_de_antes(itens: Iterable[Mapping[str, Any]], trocas: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Os itens como estavam antes destas trocas, que vêm da mais velha para a mais nova."""
    eram = {i["id"]: dict(i) for i in itens}
    for m in (m for t in reversed(list(trocas)) for m in t["mudou"]):
        if m["antes"] is None:
            eram.pop(m["item_id"], None)
        else:
            eram[m["item_id"]] = {"id": m["item_id"], **m["antes"]}
    return [eram[n] for n in sorted(eram)]


def devolver_o_escrito(a: Any, usuario_id: int, processo_id: int, gravadas: Sequence[Mapping[str, Any]], e_servico: Mapping[str, bool], gravar: Any, itens: Sequence[Mapping[str, Any]], quem: str) -> None:
    """Depois da troca o pedido ganha sugestões novas, e por cima delas volta, para a pessoa confirmar de novo, o que ela já tinha confirmado e ainda serve: a entrega, a verba, os tamanhos da linha que não
    mudou e o motivo que ela escreveu, mesmo o que cita o item de antes. A frase do programa sai de novo com os itens de agora."""
    from contato import complemento_do_pedido as complemento
    trocas = ler_trocas(a, [processo_id]).get(processo_id)
    if not trocas:
        return
    sugeridas = {(g["assunto"], g["item_id"]): g for g in gravadas}
    for g in a.execute("SELECT DISTINCT ON (assunto, item_id) id, assunto, item_id, valor, origem FROM complemento_do_pedido WHERE processo_id = %s "
                       "AND (confirmado OR assunto IN ('entrega', 'dotacao') AND valor->>'seguiu' IS NOT NULL) AND id <= %s ORDER BY assunto, item_id, id DESC",
                       (processo_id, trocas[-1]["corte"]["complemento"])).fetchall():
        mudou = [m for t in trocas if t["corte"]["complemento"] >= g["id"] for m in t["mudou"]]
        nova, valor, origem, opcoes = sugeridas.get((g["assunto"], g["item_id"])), g["valor"], DE_ANTES, []
        if g["assunto"] == "motivo":
            if g["origem"] not in (DA_PESSOA, DE_ANTES) or nova is None:          # o que ela já tinha conferido depois de outra troca também é dela
                continue
            if not complemento.motivo_da_pessoa(valor, quem, itens_de_antes(itens, [t for t in trocas if t["corte"]["complemento"] >= g["id"]])):
                valor = {**{k: x for k, x in valor.items() if k != "falta_o_porque"}, **complemento._dito_do_motivo(quem, list(itens), valor.get("aconteceu") or "", valor.get("outro") or "")}
        elif g["assunto"] == "entrega":
            valor = {**{k: x for k, x in valor.items() if k != "servico"}, **e_servico}
        elif g["assunto"] == "dotacao":
            valor = {SEGUIU: True} if valor.get(SEGUIU) else valor          # a que ela deixou vazia continua vazia
            opcoes = [o for o in ([nova["valor"], *nova["opcoes"]] if nova else []) if o.get("codigo") and o != valor]
        elif g["assunto"] != "variacao" or g["item_id"] in {m["item_id"] for m in mudou if outro_item(m)}:          # o plano anual é do item, e a pessoa responde de novo
            continue
        gravar(a, usuario_id, processo_id, g["assunto"], g["item_id"], json.loads(json.dumps(valor)), opcoes, origem, pelo_modelo=g["assunto"] == "dotacao")


def o_que_era_do_item(v: Any, processo_id: int, rascunho: Mapping[str, Any] | None, itens: Sequence[Mapping[str, Any]], quem: str) -> list[dict[str, str]]:
    """O que a pessoa escreveu para o item de antes e não volta nos campos: os tamanhos do item que mudou e a resposta do plano anual, confirmados ou só no rascunho. O motivo só entra aqui se não está no campo.
    A página mostra o texto inteiro, para ela aproveitar o que servir, até confirmar de novo."""
    from contato import complemento_do_pedido as complemento
    trocas, do_rascunho = ler_trocas(v, [processo_id]).get(processo_id), list((rascunho or {}).get("do_item", ()))
    if not trocas or v.execute("SELECT 1 FROM complemento_do_pedido WHERE processo_id = %s AND id > %s AND assunto = 'motivo' AND confirmado LIMIT 1", (processo_id, trocas[-1]["corte"]["complemento"])).fetchone():
        return do_rascunho
    no_campo = v.execute("SELECT valor->>'motivo' AS motivo FROM complemento_do_pedido WHERE processo_id = %s AND id > %s AND assunto = 'motivo' ORDER BY id DESC LIMIT 1",
                         (processo_id, trocas[-1]["corte"]["complemento"])).fetchone()
    saida = []
    for g in v.execute("SELECT DISTINCT ON (assunto, item_id) id, assunto, item_id, valor, origem FROM complemento_do_pedido WHERE processo_id = %s AND confirmado AND id <= %s AND assunto IN ('motivo', 'variacao', 'plano') "
                       "ORDER BY assunto, item_id, id DESC", (processo_id, trocas[-1]["corte"]["complemento"])).fetchall():
        mudou = [m for t in trocas if t["corte"]["complemento"] >= g["id"] for m in t["mudou"]]
        era = next((m["antes"] for m in mudou if m["item_id"] == g["item_id"] and outro_item(m)), None)
        if g["assunto"] == "motivo" and (no_campo is None or no_campo["motivo"] != g["valor"].get("motivo")) and g["origem"] in (DA_PESSOA, DE_ANTES) and complemento.motivo_da_pessoa(
                g["valor"], quem, itens_de_antes(itens, [t for t in trocas if t["corte"]["complemento"] >= g["id"]])):
            saida.append({"nome": "Motivo", "texto": g["valor"]["motivo"]})
        elif g["assunto"] == "variacao" and era:
            nome = g["valor"]["nome"]
            saida.append({"nome": f'{nome[:1].upper()}{nome[1:]} de {era["texto"]}', "texto": complemento.texto_do_assunto("variacao", g["valor"], era)})
        elif g["assunto"] == "plano":
            saida.append({"nome": "Plano anual", "texto": complemento.texto_do_assunto("plano", g["valor"])})
    return saida + do_rascunho


def o_que_corrigiu(v: Any, compra: Mapping[str, Any]) -> list[dict[str, str]]:
    """As partes do estudo do item de antes que uma pessoa corrigiu, com o texto inteiro. O estudo saiu da compra, e a página mostra o que ela escreveu nele."""
    if not compra.get("trocas"):
        return []
    return [dict(l) for l in v.execute(
        "SELECT titulo, texto FROM (SELECT DISTINCT ON (documento_id, ordem) documento_id, ordem, titulo, texto, por FROM parte_do_documento WHERE processo_id = %s AND documento_id <= %s ORDER BY documento_id, ordem, id DESC) p "
        "WHERE por = 'pessoa' AND texto <> '' ORDER BY documento_id DESC, ordem", (compra["processo"]["id"], compra["trocas"][-1]["corte"]["documento"])).fetchall()]


def cancelar(con: Any, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O pedido cancelado não volta. Ele continua na lista, com quem o cancelou e quando."""
    from contato import acesso_do_piloto, compra_em_andamento, db
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if compra.get("cancelada"):
            return {"feito": False}
        if not pode_cancelar({"id": usuario.id, "papel": usuario.papel}, compra):
            raise compra_em_andamento.CompraInvalida(SO_QUEM_ABRIU if ainda_cancela(compra) else "A compra já está pronta para publicar, e o pedido não pode mais ser cancelado")
        compra_em_andamento._gravar_campo(a, usuario_id, processo_id, "pedido", CANCELADO, "sim", db.agora_iso())
    return {"feito": True}
