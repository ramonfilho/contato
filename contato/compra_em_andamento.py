"""A compra em andamento, do pedido até o edital pronto para publicar: o que a página da compra lê e o que ela grava (27/12/2026).

Entrada: o usuário que age, a compra (o id do processo) e o que ele faz com ela: envia, aprova, devolve com o motivo, preenche o responsável, o prazo e o número do SEI.
Processamento: em que ponto a compra está, e de quem é a vez, sai de contato/etapas_da_compra.py, a mesma conta da tela. A ação que não cabe naquele ponto não grava nada,
e por isso o segundo clique, ou o de outra pessoa no mesmo documento, não aprova duas vezes. A ação e a mudança de etapa entram na mesma transação.
Saída: a compra inteira para a página (`ler`), a lista das compras com o ponto de cada uma (`listar`), e o que foi gravado.

Toda leitura e toda escrita acontecem em nome do usuário, com a regra de acesso por linha do banco (acesso_do_piloto.py): a compra de outra secretaria responde igual à
que não existe. As tabelas são das migrações 0014, 0035, 0044 e 0057, e as operações compra.* ficam na função do banco (contato/lambdas/compras_banco.py).
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from contato import (
    acesso_do_piloto,
    avisos_da_compra,
    complemento_do_pedido,
    db,
    estudo_dispensado,
    etapas_da_compra,
    falta_no_pedido,
    forma_da_compra,
    intencoes_de_registro,
    liberacoes_da_compra,
    obra,
    onde_parou,
    pesquisa_de_precos,
    regras_do_edital,
    troca_do_dado,
    troca_do_item,
    verba_da_compra,
)
from contato.cpf_no_texto import sem_cpf
from contato.processo_da_compra import FORA_DO_ALCANCE, TAMANHO_DO_MOTIVO, _mover_em

GRUPOS = ("minhas", "outras", "prontas", "canceladas")          # os da lista, na ordem dela
LIMITE_DA_LISTA = 2000                  # as compras que uma leitura da lista considera. A página mostra POR_PAGINA por vez
POR_PAGINA, MAIS_POR_PAGINA = 25, 100
FILTROS_DA_LISTA = ("busca", "situacao", "etapa", "secretaria", "tipo", "ordem")       # o que a pessoa pode pedir na lista. O que ela não escolheu vem vazio
TAMANHO_DOS_CAMPOS = {"responsavel": 120, "prazo": 10, "processo_no_sei": 60}
# os que só são obrigatórios no Pronto para publicar, gravados juntos por contato/publicacao_da_compra.py
CAMPOS_DO_FIM = {"numero_do_edital": 60, "numero_do_processo": 60, "numero_do_pregao": 60, "pregoeiro": 120, "dia_da_disputa": 10}
# o começo do nome dos grupos de obra e de serviço de engenharia no Catálogo Federal. O de instalação diz "à exceção da construção", e o de engenharia de software não é obra
GRUPOS_DE_OBRA = "^\\s*(tipos especiais de servi[çc]os de constru|servi[çc]os gerais de constru|servi[çc]os? de prepara[çc][ãa]o do local da constru|montagem e instala[çc][ãa]o de constru|servi[çc]os de engenharia)"
NAO_E_OBRA, OBRA_DE_OUTRO_GRUPO = [4030, 10170, 13200, 13692, 14265], [30315]      # o catálogo pôs a coleta de lixo, a recauchutagem de pneu, o móvel de madeira, a rede de computador e o aluguel de máquina no grupo da construção, e a reforma de quadra fora dele
FALTA = "[FALTA:"                       # no texto de uma parte, o dado que só a prefeitura sabe: [FALTA: a dotação orçamentária]
SO_O_CENTRAL = "so o setor de compras fecha o valor e registra as aprovacoes"
SO_QUEM_APROVA = "só quem foi nomeado para aprovar este documento aprova ou devolve"
SO_QUEM_FAZ = "esta parte da compra é de outro setor"
# (momento, ação, de quem é): o que cabe em cada ponto. O resto não grava nada
CABE = {("conferir", "enviou", "secretaria"), ("corrigir", "enviou", "secretaria"), ("aprovar", "aprovou", "compras"), ("aprovar", "devolveu", "compras"),
        ("aprovar", "aprovou", "aprovador"), ("aprovar", "devolveu", "aprovador"),
        *(("justificativa", acao, por) for acao in ("aprovou", "devolveu") for por in ("compras", "aprovador")),
        ("orcamento", "aprovou", "orcamento"), ("orcamento", "devolveu", "orcamento"), ("juridico", "aprovou", "juridico"), ("juridico", "devolveu", "juridico"),
        *((por, acao, por) for por in etapas_da_compra.DA_RESSALVA for acao in ("aprovou", "devolveu")),
        ("autoridade", "aprovou", "autoridade"), ("autoridade", "devolveu", "autoridade")}
CABE_NO_EDITAL = {("conferir", "enviou", "compras"), ("corrigir", "enviou", "compras")}


# de que forma é cada versão do edital e da minuta: vazio nas da licitação, e o nome de quem as montou nas da compra sem disputa (forma_da_compra.montado)
PARA_QUE_FORMA = f"CASE WHEN starts_with(redator, '{forma_da_compra.MONTADO}') THEN redator ELSE '' END"


class CompraInvalida(ValueError):
    """Pedido que a regra da compra recusa: fora do alcance, sem o motivo, ou de quem não faz aquela parte."""


def _das_compras(v: db.Conexao, ids: list[int] | None) -> dict[int, dict[str, Any]]:
    """As compras que o usuário vê, com o que é preciso para dizer o ponto de cada uma. Sem `ids`, as LIMITE_DA_LISTA mais novas."""
    onde, valores = ("WHERE p.id = ANY(%s)", (ids,)) if ids is not None else ("", ())
    compras: dict[int, dict[str, Any]] = {l["id"]: {
        "processo": dict(l), "movimentos": [], "ultimo_movimento": 0, "andamentos": [], "modelo": None, "forma": {}, "sem_estudo": {}, "documentos": {}, "precos": None, "obra": {}, "de_servico": []} for l in v.execute(
        f"SELECT {acesso_do_piloto.COLUNAS_DO_PROCESSO}, p.aberto_por, p.secretaria_id FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} {onde} "
        "ORDER BY p.criado_em DESC, p.id DESC LIMIT %s", (*valores, LIMITE_DA_LISTA)).fetchall()}
    if not compras:
        return compras
    onde_parou.anotar(v, compras)
    todas = (list(compras),)
    trocas = troca_do_item.ler_trocas(v, compras)          # o modelo, os documentos e os envios do item de antes ficam guardados, e não contam mais
    edita = troca_do_item.no_banco(v)
    for i, compra in compras.items():
        compra["trocas"], compra["cancelada"], compra["edita_o_pedido"] = trocas.get(i, []), None, edita
    for l in v.execute("SELECT id, processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em FROM movimento_do_processo WHERE processo_id = ANY(%s) ORDER BY id",
                       todas).fetchall():
        compra = compras[l["processo_id"]]
        compra["movimentos"].append(dict(l))
        compra["ultimo_movimento"] = l["id"]
    for l in v.execute("SELECT id, processo_id, etapa, acao, por, motivo, resposta, dia, numero, CASE WHEN etapa IN ('estudo-tecnico', 'termo-de-referencia') THEN texto END AS justificativa, depois_do_movimento, usuario_id, feito_em FROM andamento_da_compra "
                       "WHERE processo_id = ANY(%s) ORDER BY id", todas).fetchall():
        compras[l["processo_id"]]["andamentos"].append(dict(l))
        if (t := trocas.get(l["processo_id"])) and l["id"] <= t[-1]["corte"]["andamento"]:          # não é da volta de agora, mesmo sem a compra ter mudado de etapa
            compras[l["processo_id"]]["andamentos"][-1]["depois_do_movimento"] = -1
    # a escolha que vale é a mais nova para a compra inteira. A de um documento só não troca o modelo da compra
    for l in v.execute("SELECT DISTINCT ON (processo_id) processo_id, id, origem, chave_compra, linhas_da_mesma_compra AS linhas, objeto, orgao, usuario_id, escolhida_em FROM escolha_da_compra_parecida "
                       f"WHERE processo_id = ANY(%s) AND {troca_do_item.SO_DEPOIS_DA_TROCA} ORDER BY processo_id, (vale_para = 'compra') DESC, id DESC", (*todas, *troca_do_item.do_corte(trocas, "modelo"))).fetchall():
        compras[l["processo_id"]]["modelo"] = dict(l)
    da_obra = {obra.TIPO: "escolha", obra.VALOR: "valor", obra.DATA_BASE: "data_base", obra.PRAZO: "prazo", obra.CHEGARAM: "chegaram", obra.SEI: "sei"}
    for l in v.execute("SELECT DISTINCT ON (processo_id, campo) processo_id, id, campo, valor, usuario_id, gravado_em FROM campo_da_compra WHERE processo_id = ANY(%s) AND etapa = %s AND campo = ANY(%s) "
                       "ORDER BY processo_id, campo, id DESC", (*todas, obra.ETAPA, list(da_obra))).fetchall():
        nome, dela = da_obra[l["campo"]], compras[l["processo_id"]]["obra"]
        dela[nome] = {k: l[k] for k in ("valor", "usuario_id", "gravado_em")} if nome == "escolha" else l["valor"]
        dela["sobre"] = max(l["id"], dela.get("sobre", 0))          # a última linha do que a página mostra, lida junto com ele: é o que ela manda de volta ao salvar
    # o que diz se a compra é de obra (contato/obra.py). O material nunca é
    for l in v.execute("SELECT processo_id, tipo, codigo, texto FROM item_do_pedido WHERE processo_id = ANY(%s) AND tipo IS DISTINCT FROM 'material' ORDER BY id", todas).fetchall():
        compras[l["processo_id"]]["de_servico"].append({k: l[k] for k in ("tipo", "codigo", "texto")})
    for l in v.execute("SELECT DISTINCT ON (processo_id, campo) processo_id, id, campo, valor, usuario_id, gravado_em FROM campo_da_compra WHERE processo_id = ANY(%s) AND campo = ANY(%s) "
                       "ORDER BY processo_id, campo, id DESC", (*todas, [*forma_da_compra.CAMPOS, *estudo_dispensado.CAMPOS, troca_do_item.CANCELADO])).fetchall():
        if l["campo"] == troca_do_item.CANCELADO:
            compras[l["processo_id"]]["cancelada"] = {k: l[k] for k in ("usuario_id", "gravado_em")}
            continue
        if l["campo"] in estudo_dispensado.CAMPOS:
            compras[l["processo_id"]]["sem_estudo"][l["campo"]] = l["valor"]
            continue
        nome = {forma_da_compra.ESCOLHIDA: "escolha", forma_da_compra.MOTIVO: "motivo", forma_da_compra.DO_SISTEMA: "do_sistema"}[l["campo"]]
        compras[l["processo_id"]]["forma"][nome] = {k: l[k] for k in ("id", "valor", "usuario_id", "gravado_em")} if nome == "escolha" else l["valor"]
    # a compra que muda de forma e volta encontra o edital, ou o que foi colado, como estava: vale a última versão escrita para a forma de agora, e só sem nenhuma a última de todas
    documentos = {}
    versoes = v.execute(f"SELECT DISTINCT ON (processo_id, tipo, {PARA_QUE_FORMA}) id, processo_id, tipo, versao, redator, usuario_id, comecou_em, terminou_em, chamado_em, voltas_sem_parte FROM documento_do_processo "
                        f"WHERE processo_id = ANY(%s) AND {troca_do_item.SO_DEPOIS_DA_TROCA} ORDER BY processo_id, tipo, {PARA_QUE_FORMA}, versao DESC", (*todas, *troca_do_item.do_corte(trocas, "documento"))).fetchall()
    serve = lambda l: l["tipo"] not in etapas_da_compra.DOCUMENTOS["edital"] or forma_da_compra.escrito_para(l["redator"], forma_da_compra.gravada(compras[l["processo_id"]]))  # noqa: E731
    for l in {(l["processo_id"], l["tipo"]): l for l in sorted(versoes, key=lambda l: (serve(l), l["versao"]))}.values():
        documentos[l["id"]] = {**l, "partes": 0, "prontas": 0, "faltas": 0, "faltas_da_capa": 0, "corrigidas": 0}
    # a lista só precisa das partes do documento da etapa de agora: contar as de todos os documentos levava meio segundo com mil compras
    etapa_de = {i: etapas_da_compra.etapa_na_tela(c["processo"]["etapa"], c["modelo"] is not None) for i, c in compras.items()}
    a_contar = [i for i, d in documentos.items() if ids is not None or etapas_da_compra.ETAPA_DO_DOCUMENTO[d["tipo"]] == etapa_de[d["processo_id"]]]
    for l in v.execute(
            "SELECT documento_id, count(*) AS partes, count(*) FILTER (WHERE estado = 'pronta') AS prontas, "
            "COALESCE(sum((length(texto) - length(replace(texto, %s, ''))) / %s), 0) AS faltas, "
            "COALESCE(sum((length(texto) - length(replace(texto, %s, ''))) / %s) FILTER (WHERE chave = %s), 0) AS faltas_da_capa, count(*) FILTER (WHERE por = 'pessoa') AS corrigidas, max(id) AS ultima, "
            "COALESCE(sum((length(texto) - length(replace(texto, %s, ''))) / %s), 0) AS marcas, COALESCE(sum((length(texto) - length(replace(texto, %s, ''))) / %s), 0) AS frases "
            "FROM (SELECT DISTINCT ON (documento_id, ordem) id, documento_id, chave, estado, texto, por FROM parte_do_documento WHERE documento_id = ANY(%s) "
            "ORDER BY documento_id, ordem, id DESC) p GROUP BY documento_id", (FALTA, len(FALTA), FALTA, len(FALTA), etapas_da_compra.CAPA_DO_EDITAL, verba_da_compra.COMECO, len(verba_da_compra.COMECO), verba_da_compra.FRASE,
                                                                                      len(verba_da_compra.FRASE), a_contar)).fetchall():
        documentos[l["documento_id"]].update({k: int(l[k]) for k in ("partes", "prontas", "faltas", "faltas_da_capa", "corrigidas", "ultima", "marcas", "frases")})
    falta_no_pedido.anotar(v, compras, trocas)
    _contar_a_verba_que_falta(v, documentos, trocas)
    for d in documentos.values():
        d["estado"] = "escrevendo" if d["terminou_em"] is None or d["prontas"] < d["partes"] else "pronto"
        compra = compras[d["processo_id"]]
        if not serve(d):          # ele fica guardado, e o desta forma se escreve em outra versão
            d["estado"] = "nao"
        compra["documentos"][d["tipo"]] = d
    return compras


def _contar_a_verba_que_falta(v: db.Conexao, documentos: dict[int, dict[str, Any]], trocas: dict[int, list[dict[str, Any]]]) -> None:
    """O documento guarda uma marca no lugar da verba da compra. Enquanto ninguém a escolheu ou confirmou, a marca aparece como um dado que falta, e conta junto dos outros."""
    com_a_marca = [d for d in documentos.values() if d.get("marcas")]
    campo = {l["processo_id"]: l for l in v.execute(
        f"SELECT DISTINCT ON (processo_id) processo_id, valor, confirmado FROM complemento_do_pedido WHERE processo_id = ANY(%s) AND assunto = 'dotacao' AND {troca_do_item.SO_DEPOIS_DA_TROCA} ORDER BY processo_id, id DESC",
        ([d["processo_id"] for d in com_a_marca], *troca_do_item.do_corte(trocas, "complemento"))).fetchall()} if com_a_marca else {}
    for d in com_a_marca:
        um = campo.get(d["processo_id"])
        tem = bool(um and (um["valor"].get("registro_de_precos") or verba_da_compra.lista(um["valor"])))
        d["faltas"] += d["marcas"] if not tem else 0 if um["confirmado"] else d["frases"]
    for d in documentos.values():
        d.pop("marcas", None), d.pop("frases", None)


def _reconhece_a_obra(con: db.Conexao, compras: dict[int, dict[str, Any]]) -> None:
    """Diz de cada compra se ela é de obra ou de serviço de engenharia. É lido fora da visão do usuário, porque o papel dela não lê o Catálogo Federal, que é público."""
    codigos = sorted({int(i["codigo"]) for c in compras.values() for i in c["de_servico"] if i["codigo"] is not None})
    de_obra = {l["codigo"] for l in con.execute("SELECT codigo FROM item_do_catalogo_federal WHERE tipo = 'servico' AND codigo = ANY(%s) AND (grupo_nome ~* %s AND codigo <> ALL(%s) OR codigo = ANY(%s))",
                                                (codigos, GRUPOS_DE_OBRA, NAO_E_OBRA, OBRA_DE_OUTRO_GRUPO)).fetchall()} if codigos else set()
    for c in compras.values():
        c["obra_no_catalogo"] = obra.reconhece(c["de_servico"], de_obra)
        c["so_obra"] = bool(c["de_servico"]) and all(obra.reconhece([i], de_obra) for i in c["de_servico"])
        c["de_obra"] = obra.e_de_engenharia(c)


def _quem_abriu(con: db.Conexao, compras: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Os nomes de quem mexeu, lidos depois da visão do usuário: o papel que a regra de acesso usa não lê o cadastro. Só entram os números que ela deixou passar."""
    ids = {c["processo"]["aberto_por"] for c in compras.values()}
    for c in compras.values():
        ids |= {x["usuario_id"] for x in (*c["movimentos"], *c["andamentos"], *c["documentos"].values(), *c.get("campos_gravados", ()), *c.get("trocas_do_pedido", ()), *c["trocas"], *(x for x in (c["modelo"], c["cancelada"]) if x), *(c.get("intencoes") or {}).get("respostas", ()))}
        ids |= {int(x["valor"]) for x in c.get("campos_gravados", ()) if x["campo"] == falta_no_pedido.QUEM_PEDE and (x["valor"] or "").isdigit()}          # quem pede, escolhido na página do pedido
    # o responsável é um nome escrito na etapa: quando ele é de alguém que entra no sistema, o cargo e a matrícula vêm junto
    nomes = sorted({x["valor"].strip().lower() for c in compras.values() for x in c.get("campos_gravados", ()) if x["campo"] == "responsavel" and x["valor"]})
    pessoas = {l["id"]: {**{k: l[k] for k in ("nome", "papel", "cargo", "matricula", "portaria")}, **({"apagada": True} if l["apagada"] else {})} for l in con.execute(
        "SELECT id, nome, papel, cargo, matricula, portaria, apagada_em IS NOT NULL AS apagada FROM usuario WHERE id = ANY(%(ids)s) OR lower(nome) = ANY(%(nomes)s) AND prefeitura_id IN (SELECT prefeitura_id FROM usuario WHERE id = ANY(%(ids)s))",
        {"ids": [i for i in ids if i is not None], "nomes": nomes}).fetchall()}
    nomeados = aprovadores(con, [c["processo"]["secretaria_id"] for c in compras.values()])
    for c in compras.values():
        c["processo"]["aberta_pelo_central"] = pessoas.get(c["processo"]["aberto_por"], {}).get("papel") == "central"
        c["aprovadores"] = nomeados.get(c["processo"]["secretaria_id"], {})
    return pessoas


def aprovadores(con: db.Conexao, secretarias: list[int]) -> dict[int, dict[str, list[dict[str, Any]]]]:
    """{secretaria: {documento: [{id, nome}]}} de quem foi nomeado e ainda entra no sistema. Quem está bloqueado não segura a compra: ela volta ao setor de compras."""
    saida: dict[int, dict[str, list[dict[str, Any]]]] = {}
    for l in con.execute(f"SELECT a.secretaria_id, a.tipo, a.usuario_id AS id, usuario.nome FROM aprovador_do_documento a JOIN usuario ON usuario.id = a.usuario_id "
                         f"WHERE a.secretaria_id = ANY(%s) AND a.retirado_em IS NULL AND {acesso_do_piloto.BLOQUEADO_EM} IS NULL ORDER BY usuario.nome, a.usuario_id", (secretarias,)).fetchall():
        saida.setdefault(l["secretaria_id"], {}).setdefault(l["tipo"], []).append({"id": l["id"], "nome": l["nome"]})
    return saida


def _mudou_em(compra: dict[str, Any]) -> str:
    """A hora do último acontecimento, para a lista dizer desde quando a compra está com quem está."""
    return max([compra["processo"]["criado_em"], *(m["feito_em"] for m in compra["movimentos"]), *(a["feito_em"] for a in compra["andamentos"]),
                *(d["terminou_em"] or d["comecou_em"] for d in compra["documentos"].values()), *([compra["modelo"]["escolhida_em"]] if compra["modelo"] else []),
                *(t["feita_em"] for t in compra["trocas"]), *([compra["cancelada"]["gravado_em"]] if compra["cancelada"] else [])])


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


# onde fica escrito o que uma pessoa fez numa compra, e a hora. O que o sistema grava sozinho não conta
O_QUE_A_PESSOA_FEZ = (("movimento_do_processo", "feito_em", ""), ("andamento_da_compra", "feito_em", ""), ("campo_da_compra", "gravado_em", ""), ("escolha_da_compra_parecida", "escolhida_em", ""),
                      ("documento_do_processo", "comecou_em", ""), ("parte_do_documento", "gravada_em", " AND por = 'pessoa'"), ("acao_na_pesquisa_de_precos", "feita_em", ""),
                      ("complemento_do_pedido", "gravado_em", " AND confirmado"), ("rascunho_do_complemento", "gravado_em", ""))


def _mexeu_em(v: db.Conexao, usuario_id: int, compras: dict[int, dict[str, Any]]) -> dict[int, str]:
    """{compra: a última hora em que esta pessoa mexeu nela}. Abrir o pedido também é mexer. A compra em que ela nunca mexeu não aparece."""
    saida = {i: max([*([c["processo"]["criado_em"]] if c["processo"]["aberto_por"] == usuario_id else []), *(t["feita_em"] for t in c["trocas"] if t["usuario_id"] == usuario_id)], default="") for i, c in compras.items()}
    todas = " UNION ALL ".join(f"SELECT processo_id, max({hora}) AS em FROM {tabela} WHERE usuario_id = %(eu)s AND processo_id = ANY(%(quais)s){so} GROUP BY processo_id" for tabela, hora, so in O_QUE_A_PESSOA_FEZ)
    for l in v.execute(todas, {"eu": usuario_id, "quais": list(compras)}).fetchall():
        saida[l["processo_id"]] = max(saida[l["processo_id"]], l["em"])
    return {i: em for i, em in saida.items() if em}


def listar(con: db.Conexao, usuario_id: int, *, pagina: int = 1, por: int = POR_PAGINA, filtro: dict[str, str] | None = None, alto: int = 0) -> dict[str, Any]:
    """As compras que o usuário vê, com o ponto de cada uma: primeiro as que esperam por ele, depois as que estão com outro setor, e no fim as prontas para publicar.
    Dentro de cada grupo, a que mudou por último vem na frente, ou a ordem que a pessoa pediu.

    `filtro` traz os campos de FILTROS_DA_LISTA. A busca acha cada palavra no nome, no número e na secretaria, sem ligar para acento nem maiúscula. `opcoes` diz, em cada
    filtro, quantas compras a pessoa verá se escolher aquela opção, com os outros filtros como estão, e `todas` é o total sem filtro nenhum.
    Sem filtro, a primeira é a compra `alto`, em que a pessoa estava quando a sessão acabou. Sem ela, ou se a pessoa não a vê, é a última em que a pessoa mexeu."""
    filtro = {k: v for k, v in (filtro or {}).items() if v}
    por = min(max(1, por), MAIS_POR_PAGINA)
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        compras = _das_compras(v, None)
        prazos = {(l["processo_id"], l["etapa"]): l["valor"] for l in v.execute(
            "SELECT DISTINCT ON (processo_id, etapa) processo_id, etapa, valor FROM campo_da_compra WHERE campo = 'prazo' AND processo_id = ANY(%s) ORDER BY processo_id, etapa, id DESC",
            (list(compras),)).fetchall()}
        tipos: dict[int, list[str]] = {}
        for l in v.execute("SELECT DISTINCT processo_id, tipo FROM item_do_pedido WHERE processo_id = ANY(%s) AND tipo IS NOT NULL ORDER BY processo_id, tipo", (list(compras),)).fetchall():
            tipos.setdefault(l["processo_id"], []).append(l["tipo"])
        # quem pede: sem o cargo ou a matrícula, a etapa 1 da lista não fica verde
        for l in v.execute("SELECT DISTINCT ON (processo_id, campo) processo_id, campo, valor, usuario_id FROM campo_da_compra WHERE etapa = 'pedido' AND starts_with(campo, %s) AND processo_id = ANY(%s) "
                           "ORDER BY processo_id, campo, id DESC", (falta_no_pedido.QUEM_PEDE, list(compras))).fetchall():
            compras[l["processo_id"]].setdefault("campos_gravados", []).append(dict(l))
        mexeu = _mexeu_em(v, usuario_id, compras)
    pessoas = {str(i): p for i, p in _quem_abriu(con, compras).items()}
    for c in compras.values():
        c["pessoas"], c["campos"] = pessoas, {"pedido": {l["campo"]: l["valor"] for l in c.get("campos_gravados", ()) if l["valor"] is not None}}
    _reconhece_a_obra(con, compras)
    todas = []
    for c in compras.values():
        numero = c["processo"]["id"]
        todas.append({**onde_parou.na_lista(c, _quem(usuario), prazo=prazos.get((numero, etapas_da_compra.situar(c)["etapa"])), desde=_mudou_em(c)), "tipos": tipos.get(numero, [])})
    dos_avisos = avisos_da_compra.da_lista(todas)       # de todas as que a pessoa vê: o filtro escolhe o que a lista mostra, e o prazo que passou continua avisado
    vale = {"situacao": lambda c: [c["grupo"]], "etapa": lambda c: [c["situacao"]["etapa"]], "secretaria": lambda c: [c["secretaria_slug"]], "tipo": lambda c: c["tipos"]}
    palavras = _sem_acento(filtro.get("busca", "")).split()
    achadas = [c for c in todas if all(p in _sem_acento(f"{c['titulo']} {c['no_catalogo']} {c['referencia']} {c['secretaria']}") for p in palavras)]

    def passa(c: dict[str, Any], menos: str = "") -> bool:
        return all(k == menos or not filtro.get(k) or filtro[k] in valores(c) for k, valores in vale.items())
    opcoes = {k: {**dict.fromkeys((v for c in todas for v in valores(c)), 0), **Counter(v for c in achadas if passa(c, k) for v in valores(c))} for k, valores in vale.items()}
    sem_filtro, todas = len(todas), [c for c in achadas if passa(c)]
    todas.sort(key=lambda c: c["desde"], reverse=True)
    if filtro.get("ordem") == "antigas":
        todas.reverse()
    elif filtro.get("ordem") == "nome":
        todas.sort(key=lambda c: _sem_acento(c["titulo"]))
    elif filtro.get("ordem") == "etapa":
        todas.sort(key=lambda c: c["situacao"]["numero"], reverse=True)
    ultima = max((c for c in todas if c["id"] in mexeu and c["grupo"] != "canceladas"), key=lambda c: (mexeu[c["id"]], c["id"]), default=None)
    if not filtro and (primeira := next((c for c in todas if c["id"] == alto and c["grupo"] != "canceladas"), ultima)):
        todas = [{**c, "no_alto": True} if c is primeira else c for c in todas]          # mesmo quando está com outra pessoa
    todas.sort(key=lambda c: 0 if c.get("no_alto") else GRUPOS.index(c["grupo"]))
    paginas = max(1, -(-len(todas) // por))
    pagina = min(max(1, pagina), paginas)
    return {"compras": todas[(pagina - 1) * por:pagina * por], "pagina": pagina, "por": por, "total": len(todas), "todas": sem_filtro, "opcoes": opcoes, **dos_avisos,
            "quantas": {g: n for g in GRUPOS if (n := sum(c["grupo"] == g and not c.get("no_alto") for c in todas)) or g != "canceladas"}}


def completar(v: db.Conexao, compra: dict[str, Any]) -> dict[str, Any]:
    """Os itens, os campos preenchidos, os preços e o que veio com cada liberação: o que só a página de uma compra e a requisição precisam."""
    um = (compra["processo"]["id"],)
    compra["itens"] = [dict(l) for l in v.execute(
        "SELECT id, tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", um).fetchall()]
    compra["campos_gravados"] = [dict(l) for l in v.execute(
        "SELECT DISTINCT ON (etapa, campo) id, etapa, campo, valor, usuario_id, gravado_em FROM campo_da_compra WHERE processo_id = %s ORDER BY etapa, campo, id DESC", um).fetchall()]
    compra["porque_de_antes"] = bool(compra.get("trocas")) and any(l["campo"] == estudo_dispensado.POR_QUE and l["valor"] and l["id"] <= compra["trocas"][-1]["corte"]["campo"] for l in compra["campos_gravados"])
    compra["corrigido_antes"] = troca_do_item.o_que_corrigiu(v, compra)
    compra["sobre"] = max((l.pop("id") for l in compra["campos_gravados"]), default=0)          # a última linha do que a página mostra, lida junto com ele: é o que ela manda de volta ao salvar
    compra["campos"] = {}
    for l in compra["campos_gravados"]:
        if l["valor"] is not None and l["campo"] not in (*forma_da_compra.CAMPOS, *estudo_dispensado.CAMPOS, *obra.CAMPOS, troca_do_item.CANCELADO):          # estes já estão em compra["forma"], em compra["sem_estudo"] e em compra["obra"]
            compra["campos"].setdefault(l["etapa"], {})[l["campo"]] = l["valor"]
    # as etapas em que o nome do responsável foi escrito pela aprovação (_guardar_quem_assina). Ele é de quem enviou aquele documento, e ninguém o escolheu para a compra
    compra["nome_pela_aprovacao"] = [l["etapa"] for l in compra["campos_gravados"] if l["campo"] == "responsavel" and _veio_da_resposta(compra, l, l["etapa"])]
    compra["precos"] = pesquisa_de_precos.resumo(v, *um)
    compra["papeis"] = liberacoes_da_compra.papeis(v, *um)
    compra["pedido"] = complemento_do_pedido.do_banco(v, *um, compra["itens"])      # a entrega, o plano anual e a verba do Complete o pedido, que a requisição leva
    compra["pedido"]["entrega"] = obra.entrega(compra)
    compra["intencoes"] = intencoes_de_registro.a_gravada(v, *um, compra["itens"])          # a justificativa de seguir sem estudo a leva. Quem está comprando agora entra em ler
    return compra


def ler(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """A compra inteira para a página dela, ou None quando ela não existe ou é de outra secretaria."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        compra = _das_compras(v, [processo_id]).get(processo_id)
        if compra is None:
            return None
        completar(v, compra)
        compra["objeto"] = complemento_do_pedido.objeto_do_banco(v, processo_id)
        compra["guardado"] = complemento_do_pedido.telas_guardadas(v, usuario_id, processo_id)          # o que esta pessoa escreveu nas páginas da compra e ainda não gravou
        from contato import endereco_e_motivo  # ele lê a compra por este arquivo
        compra["de_antes"] = endereco_e_motivo.de_antes(v, compra)          # o documento enviado ou aprovado quando o endereço ou o motivo era outro
        compra["trocas_do_pedido"] = endereco_e_motivo.trocas(v, processo_id)          # o histórico diz quem mudou, o que era e o que ficou
        if etapas_da_compra.situar(compra)["momento"] == "numeros":
            from contato import publicacao_da_compra  # ela lê a compra por este arquivo
            compra["pregoeiro_de_antes"] = publicacao_da_compra.pregoeiro_de_antes(v, processo_id, compra["processo"]["secretaria_slug"])
    compra["inciso_i"], compra["estudo_anterior"] = _do_inciso_i(con, compra["itens"]), _estudo_anterior(con, compra)
    # o item de informática pede o parecer da Secretaria de Tecnologia (contato/passos_de_fora.py), e a obra tem regra própria de preço e de disputa (tela_dos_precos.DA_OBRA).
    # O catálogo é público, e o papel de quem só vê a compra não o lê
    do_catalogo = [i for i in compra["itens"] if i["codigo"] is not None]
    grupos = con.execute(
        "SELECT COALESCE(bool_or(grupo_nome ~* 'inform[áa]tica|tecnologia da informa|software'), false) AS de_informatica "
        "FROM item_do_catalogo_federal WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([i["tipo"] for i in do_catalogo], [int(i["codigo"]) for i in do_catalogo])).fetchone() if do_catalogo else {"de_informatica": False}
    compra["de_informatica"] = grupos["de_informatica"]
    _reconhece_a_obra(con, {processo_id: compra})
    _barra_a_dispensa(con, compra)
    compra["intencoes"] = intencoes_de_registro.ler(con, compra)          # quem mais está comprando o mesmo item, e a resposta da secretaria. Vem depois da obra, porque depende de com quem a compra está
    compra["pedido"]["entrega"] = obra.entrega(compra)          # em completar ainda não se sabia o que o catálogo diz do item
    pessoas = _quem_abriu(con, {processo_id: compra})
    quem_elabora = {tipo: quem_faz(compra["campos"].get(etapa, {}).get("responsavel"), pessoas, compra["processo"]["aberto_por"]) for tipo, etapa in etapas_da_compra.ETAPA_DO_DOCUMENTO.items()}
    # o responsável que a aprovação escreveu aparece na etapa e no documento. O histórico diz o que cada pessoa fez, e ninguém escreveu esse
    das_pessoas = [l for l in compra["campos_gravados"] if l["campo"] != troca_do_item.CANCELADO and l["campo"] != "responsavel" or l["campo"] == "responsavel" and l["etapa"] not in compra["nome_pela_aprovacao"]]
    return {**compra, "campos_gravados": das_pessoas, "pessoas": {str(k): p for k, p in pessoas.items()}, "quem_elabora": quem_elabora, "desde": _mudou_em(compra)}


def quem_faz(responsavel: str | None, pessoas: dict[int, dict[str, Any]], abriu: int | None) -> dict[str, str | None]:
    """{"nome", "cargo", "matricula", "portaria"} de quem elabora o documento, no formato que o redator recebe em `responsavel`: o responsável escrito na etapa, ou quem abriu a compra.
    Nome escrito que não é de ninguém do sistema, ou que é de duas pessoas, sai sem o cargo, e o documento mostra a lacuna."""
    if responsavel and responsavel.strip():
        dele = [p for p in pessoas.values() if p["nome"].strip().lower() == responsavel.strip().lower()]
        achado = dele[0] if len(dele) == 1 else {}
        return {"nome": responsavel.strip(), **{k: achado.get(k) for k in ("cargo", "matricula", "portaria")}}
    return {k: pessoas.get(abriu or 0, {}).get(k) for k in ("nome", "cargo", "matricula", "portaria")}


def _quem(usuario: acesso_do_piloto.Usuario) -> dict[str, Any]:
    return {"id": usuario.id, "papel": usuario.papel}


def _estudo_anterior(con: db.Conexao, compra: dict[str, Any]) -> dict[str, Any] | None:
    """{arquivo, pagina, quantidades}: onde o estudo apontado começa e o que ele diz da quantidade, enquanto quem aprova não respondeu. A leitura é da base de Contagem, que o papel restrito não lê."""
    if estudo_dispensado.caminho(compra) != estudo_dispensado.APROVAR or not (chave := estudo_dispensado.chave(compra)):
        return None
    m = compra["modelo"]
    l = con.execute("SELECT sequencial_documento AS arquivo, pagina_inicial AS pagina, texto FROM parte_do_documento_da_compra WHERE chave_compra = ANY(%s) AND tipo = 'estudo_tecnico' AND vigente "
                    "AND separacao = 'segura' ORDER BY chave_compra <> %s, sequencial_documento, ordem LIMIT 1", (m["linhas"] if m["chave_compra"] == chave else [chave], chave)).fetchone()
    return {"arquivo": l["arquivo"], "pagina": l["pagina"], "quantidades": sem_cpf(estudo_dispensado.quantidades_do_texto(l["texto"])) or ""} if l else None


def _do_inciso_i(con: db.Conexao, itens: list[dict[str, Any]]) -> bool:
    """Qual limite do art. 75 vale para a compra (contato/forma_da_compra.py). O grupo do item sai do catálogo, que o papel restrito não lê."""
    codigos = [int(i["codigo"]) for i in itens if i["codigo"] is not None and i["tipo"] == "servico"]
    grupos = {l["codigo"]: l["grupo_nome"] for l in con.execute("SELECT codigo, grupo_nome FROM item_do_catalogo_federal WHERE tipo = 'servico' AND codigo = ANY(%s)", (codigos,)).fetchall()} if codigos else {}
    return forma_da_compra.do_inciso_i([{**i, "grupo": grupos.get(int(i["codigo"])) if i["codigo"] is not None else None} for i in itens])


def do_cadastro(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O que a compra precisa saber do cadastro de usuários: quem abriu, se é do setor de compras, e quem aprova. É lido antes da gravação, porque o papel dela não lê o
    cadastro, e a regra de acesso do banco confere o aprovador de novo na hora de gravar."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        achado = v.execute("SELECT aberto_por, secretaria_id FROM processo WHERE id = %s", (processo_id,)).fetchone()
        itens = [dict(l) for l in v.execute("SELECT tipo, codigo, texto, descricao FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]
    if achado is None:
        raise CompraInvalida(FORA_DO_ALCANCE)
    dono = con.execute("SELECT papel, nome FROM usuario WHERE id = %s", (achado["aberto_por"],)).fetchone()
    compra: dict[str, Any] = {"processo": {}, "de_servico": [i for i in itens if i["tipo"] != "material"]}
    _reconhece_a_obra(con, {processo_id: compra})
    return {"itens": itens, "secretaria_id": achado["secretaria_id"], "inciso_i": _do_inciso_i(con, itens), "obra_no_catalogo": compra["obra_no_catalogo"], "so_obra": compra["so_obra"], "aberta_pelo_central": dono is not None and dono["papel"] == "central", "aberta_por": dono["nome"] if dono else None, "aprovadores": aprovadores(con, [achado["secretaria_id"]]).get(achado["secretaria_id"], {})}


def _nomes_de_quem_enviou(con: db.Conexao, usuario_id: int, processo_id: int, etapa: str) -> dict[int, str]:
    """{usuário: nome} de quem já enviou a etapa. É lido antes da gravação pelo mesmo motivo de do_cadastro: o papel que grava não lê o nome de ninguém."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        ids = [l["usuario_id"] for l in v.execute(
            "SELECT DISTINCT usuario_id FROM andamento_da_compra WHERE processo_id = %s AND etapa = %s AND acao = 'enviou'", (processo_id, etapa)).fetchall()]
    return {l["id"]: l["nome"] for l in con.execute("SELECT id, nome FROM usuario WHERE id = ANY(%s)", (ids,)).fetchall()}


def _veio_da_resposta(compra: dict[str, Any], linha: dict[str, Any], etapa: str) -> bool:
    """Se foi o sistema, e não uma pessoa, que escreveu ou tirou este responsável: a linha tem a hora e o autor da aprovação ou da devolução que a gravou."""
    return any(a["etapa"] == etapa and a["acao"] != "enviou" and (a["feito_em"], a["usuario_id"]) == (linha["gravado_em"], linha["usuario_id"]) for a in compra["andamentos"])


def _gravar_campo(a: db.Conexao, usuario_id: int, processo_id: int, etapa: str, campo: str, valor: str | None, agora: str) -> None:
    a.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, %s, %s, %s, %s, %s)",
              (processo_id, etapa, campo, valor, usuario_id, agora))


def _guardar_quem_assina(a: db.Conexao, compra: dict[str, Any], usuario_id: int, etapa: str, nome: str | None, agora: str) -> None:
    """A aprovação escreve o responsável que ficou em branco com o nome de quem enviou, que é o que sai no documento (contato/documento_em_pdf.py). Sem isso, mudar o cadastro
    depois trocaria o nome no documento aprovado. A devolução tira o que ela escreveu (`nome` vazio). O nome que uma pessoa escreveu na página não muda aqui."""
    numero = compra["processo"]["id"]
    tem = a.execute("SELECT valor, usuario_id, gravado_em FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND campo = 'responsavel' ORDER BY id DESC LIMIT 1",
                    (numero, etapa)).fetchone()
    antes = tem["valor"] if tem else None
    if nome != antes and (antes is None or _veio_da_resposta(compra, tem, etapa)):
        _gravar_campo(a, usuario_id, numero, etapa, "responsavel", nome, agora)


def decidir_o_caminho(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any]) -> bool:
    """A compra está na etapa do estudo, e a forma ou o modelo dela mudou: fica gravado se ela espera o estudo, a aprovação da justificativa ou a frase da secretaria (contato/estudo_dispensado.py).
    A emergência não espera nada disso, e passa aos preços aqui mesmo. Volta verdadeiro quando a compra deixou de esperar um estudo novo."""
    compra = completar(a, ler_para_gravar(a, processo_id, cadastro))
    if compra.get("dispensa_barrada"):
        _volta_para_trocar(a, usuario_id, processo_id, compra)
        return False
    if compra["modelo"] is None or compra["processo"]["etapa"] not in estudo_dispensado.ATE_O_ESTUDO:
        return False
    if estudo_dispensado.caminho(compra) == estudo_dispensado.TROCAR:          # a forma mudou, ou o tipo novo tem um limite em que o total cabe
        return _segue_com_a_forma(a, usuario_id, processo_id, compra, forma_da_compra.razao(compra) if forma_da_compra.gravada(compra) == forma_da_compra.DISPENSA else None)
    novo, agora = estudo_dispensado.que_caminho(compra), db.agora_iso()
    if novo == estudo_dispensado.SEGUIR and estudo_dispensado.motivo_confirmado(compra):          # sem o motivo confirmado ela espera por ele aqui, porque dos preços em diante os dados do pedido fecham
        depois = etapas_da_compra.depois_do_estudo(compra)
        _mover_em(a, usuario_id, processo_id, "avanco", depois, None)
        return True
    if novo == estudo_dispensado.caminho(compra):
        return False
    _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, novo, agora)
    return novo != estudo_dispensado.ESCREVER


def _segue_com_a_forma(a: db.Conexao, usuario_id: int, processo_id: int, compra: dict[str, Any], dizia: str | None) -> bool:
    """A compra que esperava outra forma, porque o total passou do limite da dispensa, já pode seguir. Ela vai para onde estaria sem a volta, com os preços fechados e a justificativa já aprovada, e só fica no estudo
    quando a forma nova pede um estudo ou outra justificativa. Volta verdadeiro quando a compra andou."""
    destino, novo = etapas_da_compra.depois_do_estudo(compra), estudo_dispensado.que_caminho(compra)
    _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, novo, db.agora_iso())
    if novo == estudo_dispensado.SEGUIR and not estudo_dispensado.motivo_confirmado(compra) or etapas_da_compra.para_onde_leva_a_forma({**compra, "processo": {**compra["processo"], "etapa": destino}}, dizia):
        return False
    _mover_em(a, usuario_id, processo_id, "avanco", destino, None)
    return True


def guardar_o_estudo_de_antes(a: db.Conexao, usuario_id: int, processo_id: int, era: str, chave: str) -> None:
    """O modelo acabou de ser escolhido, e com ele se sabe se há um estudo anterior da mesma coisa para apontar a quem aprova."""
    if chave != era:
        _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMPO, chave or None, db.agora_iso())


def mudar_o_tipo(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, ciente: bool = False) -> dict[str, Any]:
    """A pessoa diz se é obra, serviço de engenharia ou compra comum, e a compra vai para onde esse tipo pede (etapas_da_compra.para_onde_leva_o_tipo). A escolha de antes continua guardada, e o segundo
    clique não grava outra linha. A troca que faz a compra voltar de etapa só vale com `ciente`, que a página manda depois de perguntar: a página aberta desde antes não perguntou."""
    if tipo not in obra.TIPOS:
        raise CompraInvalida(f"o tipo da compra tem de ser um destes: {', '.join(obra.TIPOS)}")

    def o_que_muda(compra: dict[str, Any], *_: Any) -> dict[str, str | None]:
        if obra.tipo(compra) == tipo:
            return {}
        if not ciente and etapas_da_compra.o_tipo_faz_voltar(compra, tipo):
            raise CompraInvalida("Com esta mudança a compra volta para o estudo técnico. Aperte o botão de novo e confirme.")
        return {obra.TIPO: tipo}
    return _na_obra(con, usuario_id, processo_id, o_que_muda)


def _o_que_a_pagina_mostrava(a: db.Conexao, processo_id: int, etapa: str, sobre: int | None = None) -> dict[str, str | None]:
    """Os campos da etapa como estavam até a linha `sobre`, ou os de agora."""
    return {l["campo"]: l["valor"] for l in a.execute(
        "SELECT DISTINCT ON (campo) campo, valor FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND (%s::bigint IS NULL OR id <= %s) ORDER BY campo, id DESC", (processo_id, etapa, sobre, sobre)).fetchall()}


def _juntar_com_a_outra(a: db.Conexao, processo_id: int, etapa: str, limpos: dict[str, str | None], gravados: dict[str, str | None], sobre: int) -> tuple[dict[str, str | None], list[str], bool]:
    """O que grava quando a página pode estar velha: só o que a pessoa mudou nela (obra.juntar). Volta também os campos que as duas mudaram, e se outra pessoa gravou depois da linha `sobre`."""
    mostrava = _o_que_a_pagina_mostrava(a, processo_id, etapa, sobre)
    junto, batem = obra.juntar(limpos, mostrava, gravados)
    return junto, batem, any(gravados.get(c) not in (mostrava.get(c), limpos[c]) for c in limpos)


def anotar_a_obra(con: db.Conexao, usuario_id: int, processo_id: int, *, campos: Any, sobre: int | None = None) -> dict[str, Any]:
    """O que a secretaria informa quando os papéis da engenharia chegam: quais chegaram, o valor da planilha, a data-base, o prazo e o número do SEI. Campo vazio apaga, e o que já estava igual não grava
    outra linha.
    `sobre` é a última linha que a pessoa tinha na tela, como na correção de uma parte do documento (documentos_do_processo.corrigir_parte). Se outra pessoa gravou no meio, só entra o que esta mudou, e
    `de_outra` diz que a página dela estava velha. Se as duas mudaram o mesmo campo, nada é gravado: volta gravada=False, com o que ela escreveu, o que está gravado nos campos que `batem` e a linha de agora."""
    aceitos = {*obra.CAMPOS, "processo_no_sei"} - {obra.TIPO}
    if not isinstance(campos, dict) or not campos or set(campos) - aceitos:
        raise CompraInvalida(f"os campos da obra sao {sorted(aceitos)}")
    limpos, erro = obra.limpar(campos)
    sei = campos.get("processo_no_sei")
    if erro or sei is not None and (not isinstance(sei, str) or len(sei.strip()) > TAMANHO_DOS_CAMPOS["processo_no_sei"]):
        raise CompraInvalida(erro or f"O número do SEI vai até {TAMANHO_DOS_CAMPOS['processo_no_sei']} caracteres.")
    if "processo_no_sei" in campos:
        limpos["processo_no_sei"] = (sei or "").strip() or None
    volta: dict[str, Any] = {"gravada": True, "de_outra": False}

    def o_que_muda(compra: dict[str, Any], a: db.Conexao, gravados: dict[str, str | None]) -> dict[str, str | None]:
        if not obra.e_de_engenharia(compra):
            raise CompraInvalida("Esta compra agora é uma compra comum, e não espera os papéis da engenharia.")
        if limpos.get("processo_no_sei", 0) != 0 and etapas_da_compra.situar(compra)["momento"] == "pronto":
            limpos.pop("processo_no_sei")          # daqui em diante ele está entre os números do edital
        if sobre is None:
            return limpos
        junto, batem, volta["de_outra"] = _juntar_com_a_outra(a, processo_id, obra.ETAPA, limpos, gravados, sobre)
        if batem:
            volta.update(gravada=False, escrito=junto, batem={c: gravados.get(c) for c in batem}, sobre=compra["obra"].get("sobre", 0))
            return {}
        return junto
    return {**_na_obra(con, usuario_id, processo_id, o_que_muda), **volta}


def _na_obra(con: db.Conexao, usuario_id: int, processo_id: int, o_que_muda: Any) -> dict[str, Any]:
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = ler_para_gravar(a, processo_id, cadastro)
        if not etapas_da_compra.pode_mexer_na_obra(_quem(usuario), compra):
            raise CompraInvalida("Estes dados não mudam mais aqui: ou os números do edital já foram gravados, ou o seu perfil só responde.")
        gravados = _o_que_a_pagina_mostrava(a, processo_id, obra.ETAPA)
        era, agora = obra.tipo(compra), db.agora_iso()
        mudaram = {c: v for c, v in o_que_muda(compra, a, gravados).items() if v != gravados.get(c)}
        for campo, valor in mudaram.items():
            _gravar_campo(a, usuario_id, processo_id, obra.ETAPA, campo, valor, agora)
        if mudaram:
            compra = completar(a, ler_para_gravar(a, processo_id, cadastro))
            if obra.tipo(compra) != era:
                if vai := etapas_da_compra.para_onde_leva_o_tipo(compra, era):
                    _mover_em(a, usuario_id, processo_id, *vai)
            if obra.tipo(compra) != era or compra.get("dispensa_barrada"):          # o tipo muda o limite, e a planilha muda o valor
                decidir_o_caminho(a, usuario_id, processo_id, cadastro)          # a que deixou de ser obra volta a esperar o estudo ou a justificativa, pela forma dela
            _requisicao_em_dia(a, usuario_id, processo_id, cadastro)
        depois = etapas_da_compra.situar(ler_para_gravar(a, processo_id, cadastro))
    return {"mudou": bool(mudaram), "situacao": depois}


def mudar_a_forma(con: db.Conexao, usuario_id: int, processo_id: int, *, forma: str, motivo: str | None = None, visto: str | None = None) -> dict[str, Any]:
    """A pessoa diz a forma da compra, e a compra vai para a etapa que essa forma pede (etapas_da_compra.para_onde_leva_a_forma). Fica gravado quem escolheu e quando, e a escolha de antes continua guardada.
    `visto` é a forma que estava na tela: se outra pessoa mudou no meio, nada é gravado, e volta mudou=False. O segundo clique, com a mesma forma e o mesmo motivo, também não grava outra linha."""
    if forma not in forma_da_compra.FORMAS:
        raise CompraInvalida(f"a forma da compra tem de ser uma destas: {', '.join(forma_da_compra.FORMAS)}")
    limpo = forma_da_compra.motivo_limpo(motivo) if forma in (*forma_da_compra.PEDEM_MOTIVO, forma_da_compra.ATA) else ""
    if not limpo and forma in forma_da_compra.PEDEM_MOTIVO:
        raise CompraInvalida(forma_da_compra.PEDEM_MOTIVO[forma])
    if len(limpo) > forma_da_compra.TAMANHO_DO_MOTIVO:
        raise CompraInvalida(f"O motivo vai até {forma_da_compra.TAMANHO_DO_MOTIVO} caracteres.")
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = completar(a, ler_para_gravar(a, processo_id, cadastro))
        if not etapas_da_compra.pode_mudar_a_forma(_quem(usuario), compra):
            raise CompraInvalida("A forma desta compra não muda mais aqui: ou os números do edital já foram gravados, ou o seu perfil só responde.")
        if forma == forma_da_compra.DISPENSA and (impede := forma_da_compra.por_que_nao_cabe(compra)):
            raise CompraInvalida(f"{impede} Escolha outra forma.")
        dita, dizia = compra["forma"], forma_da_compra.razao(compra)
        if (dita.get("escolha") or {}).get("valor") == forma and (dita.get("motivo") or "") == limpo or visto is not None and visto != forma_da_compra.vista(compra):
            return {"mudou": False, "situacao": etapas_da_compra.situar(compra)}
        agora = db.agora_iso()
        _gravar_campo(a, usuario_id, processo_id, forma_da_compra.ETAPA, forma_da_compra.ESCOLHIDA, forma, agora)
        if (dita.get("motivo") or "") != limpo:
            _gravar_campo(a, usuario_id, processo_id, forma_da_compra.ETAPA, forma_da_compra.MOTIVO, limpo or None, agora)
        compra = completar(a, ler_para_gravar(a, processo_id, cadastro))
        if vai := etapas_da_compra.para_onde_leva_a_forma(compra, dizia):
            _mover_em(a, usuario_id, processo_id, *vai)
        decidir_o_caminho(a, usuario_id, processo_id, cadastro)
        _fim_sem_disputa(a, usuario_id, processo_id, cadastro)
        _requisicao_em_dia(a, usuario_id, processo_id, cadastro)
        depois = etapas_da_compra.situar(ler_para_gravar(a, processo_id, cadastro))
    return {"mudou": True, "situacao": depois}


def seguir_a_sugestao(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, bool]:
    """O motivo do pedido acabou de ser confirmado: a compra de emergência, que só esperava por ele, segue para os preços. Quem chama é o Complete o pedido (contato/tela_do_complemento.py). Nas outras
    formas nada anda sozinho: a pessoa confirma a forma na página da compra (02/01/2027)."""
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), do_cadastro(con, usuario_id, processo_id)
    if usuario is None:
        return {"andou": False}
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        return {"andou": seguir_a_sugestao_em(a, _quem(usuario), processo_id, cadastro)}


def seguir_a_sugestao_em(a: db.Conexao, quem: dict[str, Any], processo_id: int, cadastro: dict[str, Any]) -> bool:
    """Só muda a compra que está para começar o estudo. O estudo que alguém já começou continua, e o que a pessoa escolheu vale mais que a sugestão."""
    compra = ler_para_gravar(a, processo_id, cadastro)
    s = etapas_da_compra.situar(compra)
    if s["etapa"] != "estudo-tecnico" or s["momento"] not in ("escrever", "completar") or etapas_da_compra.SECRETARIA not in etapas_da_compra.faz_a_parte_de(quem, compra) or forma_da_compra.valor_fechado(compra):
        return False
    return decidir_o_caminho(a, quem["id"], processo_id, cadastro)


def justificar(con: db.Conexao, usuario_id: int, processo_id: int, *, porque: str) -> dict[str, Any]:
    """A secretaria diz por que a compra não precisa de estudo técnico, e a justificativa vai, ou volta, para quem aprova. Serve quando o sistema não tem um dado que explique, e quando quem aprova
    a devolveu. Volta feito=False quando a compra já não espera isso."""
    texto, (minimo, maximo) = forma_da_compra.motivo_limpo(porque), estudo_dispensado.TAMANHO_DO_PORQUE
    if len(texto) < minimo:
        raise CompraInvalida(estudo_dispensado.FALTA_O_PORQUE)
    if len(texto) > maximo:
        raise CompraInvalida(f"A frase vai até {maximo} caracteres.")
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), do_cadastro(con, usuario_id, processo_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    consulta = intencoes_de_registro.por_guardar(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = ler_para_gravar(a, processo_id, cadastro)
        if etapas_da_compra.SECRETARIA not in etapas_da_compra.faz_a_parte_de(_quem(usuario), compra):
            raise CompraInvalida(SO_QUEM_FAZ)
        if etapas_da_compra.situar(compra)["momento"] != "justificar":
            return {"feito": False, "situacao": etapas_da_compra.situar(compra)}
        if not forma_da_compra.pula_o_estudo(forma_da_compra.gravada(compra)):
            raise CompraInvalida("Esta compra precisa de um estudo técnico. Mande escrever o estudo.")
        intencoes_de_registro.guardar(a, usuario_id, processo_id, consulta)
        _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.POR_QUE, texto, agora := db.agora_iso())
        _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, estudo_dispensado.APROVAR, agora)
        depois = etapas_da_compra.situar(ler_para_gravar(a, processo_id, cadastro))
    return {"feito": True, "situacao": depois}


def _fechou_o_valor(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any]) -> tuple[str, str, str | None]:
    """O setor de compras fechou os preços: a forma que ninguém escolheu fica gravada pelo valor. A licitação sem estudo passa por ele agora, e depois vai direto ao termo, com o valor já fechado.
    A dispensa por valor que passou do limite volta ao estudo, para a pessoa escolher outra forma (Decisão 418)."""
    compra = completar(a, ler_para_gravar(a, processo_id, cadastro))
    if forma_da_compra.barrada(compra):
        return "devolucao", estudo_dispensado.ETAPA, forma_da_compra.por_que_nao_cabe(compra)
    dita, dela = compra["forma"], forma_da_compra.sugestao(compra)
    if dela and not dita.get("escolha") and dita.get("do_sistema") != dela[0]:
        _gravar_campo(a, usuario_id, processo_id, forma_da_compra.ETAPA, forma_da_compra.DO_SISTEMA, dela[0], db.agora_iso())
        dita["do_sistema"] = dela[0]
    if dela and not estudo_dispensado.tem_estudo(compra) and not forma_da_compra.pula_o_estudo(forma_da_compra.gravada(compra)):
        return "devolucao", "estudo-tecnico", f"{dela[1]} A licitação passa pelo estudo técnico. O valor fechado fica guardado."
    return "avanco", etapas_da_compra.PROXIMA["pesquisa-de-precos"], None


def proxima_versao(a: db.Conexao, processo_id: int, tipo: str) -> int:
    """O número da versão nova. A versão que vale pode não ser a de número maior, porque cada forma da compra tem as dela."""
    return a.execute("SELECT COALESCE(max(versao), 0) + 1 AS n FROM documento_do_processo WHERE processo_id = %s AND tipo = %s", (processo_id, tipo)).fetchone()["n"]


def _fim_sem_disputa(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any]) -> None:
    """A compra sem disputa chegou ao fim: os dois documentos dela já nascem abertos, dizendo o que se cola em cada um. O sistema ainda não os escreve, e um edital de pregão seria o papel errado."""
    compra = ler_para_gravar(a, processo_id, cadastro)
    forma = forma_da_compra.gravada(compra)
    if etapas_da_compra.situar(compra)["etapa"] != "edital" or not forma_da_compra.sem_disputa(forma):
        return
    for tipo in etapas_da_compra.DOCUMENTOS["edital"]:
        antes, agora, nome = compra["documentos"].get(tipo), db.agora_iso(), forma_da_compra.montado(forma)
        if antes and antes["redator"] == nome:          # a volta por outro motivo encontra o que a pessoa já colou
            continue
        novo = a.execute("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, redator, comecou_em, chamado_em) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                         (processo_id, tipo, proxima_versao(a, processo_id, tipo), usuario_id, nome, agora, agora)).fetchone()["id"]
        troca_do_dado.inserir_parte(a, processo_id, novo, usuario_id, "sistema", {
            "ordem": 1, "chave": "fora_do_pregao", "titulo": etapas_da_compra.nome_do_documento(compra, tipo), "estado": "pronta", "texto": forma_da_compra.do_fim(forma, tipo == "minuta_do_contrato"), "quadros": [], "avisos": [], "exigencias": []})
        a.execute("UPDATE documento_do_processo SET terminou_em = %s WHERE id = %s", (agora, novo))


def ler_para_gravar(a: db.Conexao, processo_id: int, cadastro: dict[str, Any]) -> dict[str, Any]:
    """A compra dentro da transação que vai gravar, com a trava já segura: é este retrato que diz se a ação cabe."""
    compra = _das_compras(a, [processo_id]).get(processo_id)
    if compra is None:
        raise CompraInvalida(FORA_DO_ALCANCE)
    compra["processo"].update({k: cadastro[k] for k in ("aberta_pelo_central", "aberta_por")})
    compra["aprovadores"], compra["inciso_i"] = cadastro["aprovadores"], cadastro.get("inciso_i", False)
    compra["estudo_anterior"] = cadastro.get("estudo_anterior")
    compra.update({k: cadastro.get(k, False) for k in ("obra_no_catalogo", "so_obra")})
    compra["de_obra"] = obra.e_de_engenharia(compra)
    if "inciso_i" in cadastro:          # sem o cadastro não se sabe o limite, e quem chama assim só pergunta a etapa
        _barra_a_dispensa(a, compra)
    return compra


def _barra_a_dispensa(v: db.Conexao, compra: dict[str, Any]) -> None:
    """A dispensa por valor com o total acima do limite é lida como parada no estudo técnico, à espera de outra forma, esteja onde estiver no banco (Decisão 418). Toda página e toda gravação perguntam a
    etapa a este retrato, e por isso nenhum documento dela é montado, enviado nem aprovado, nem por endereço direto, outra aba ou compra antiga. Nos preços ela segue até o setor de compras fechar o valor,
    e quem a faz voltar no banco é `_volta_para_trocar`. A que já tem os números gravados não muda mais, e a obra que espera a engenharia ainda não tem valor."""
    onde = compra["processo"]["etapa"]
    if (compra["modelo"] is None or compra.get("cancelada") or forma_da_compra.gravada(compra) != forma_da_compra.DISPENSA or onde == "pesquisa-de-precos" or obra.espera_a_engenharia(compra)
            or etapas_da_compra.etapa_na_tela(onde, True) == "pronto" and etapas_da_compra.numeros_gravados(compra)):
        return
    if "itens" not in compra:
        compra["precos"] = pesquisa_de_precos.resumo(v, compra["processo"]["id"])
        compra["itens"] = [dict(l) for l in v.execute("SELECT id, tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (compra["processo"]["id"],)).fetchall()]
    if forma_da_compra.barrada(compra):
        compra["dispensa_barrada"] = {"etapa": onde, "caminho": compra["sem_estudo"].get(estudo_dispensado.CAMINHO)}
        compra["sem_estudo"][estudo_dispensado.CAMINHO] = estudo_dispensado.TROCAR
        if onde not in estudo_dispensado.ATE_O_ESTUDO:
            compra["processo"]["etapa"] = estudo_dispensado.ETAPA


def _volta_para_trocar(a: db.Conexao, usuario_id: int, processo_id: int, compra: dict[str, Any]) -> None:
    """Grava a volta que `_barra_a_dispensa` mostra. O que já foi escrito, os preços e as aprovações ficam guardados."""
    era = compra["dispensa_barrada"]
    if era["caminho"] != estudo_dispensado.TROCAR:
        _gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, estudo_dispensado.TROCAR, db.agora_iso())
    if era["etapa"] not in estudo_dispensado.ATE_O_ESTUDO:
        _mover_em(a, usuario_id, processo_id, "devolucao", estudo_dispensado.ETAPA, forma_da_compra.por_que_nao_cabe(compra))


def andar(con: db.Conexao, usuario_id: int, processo_id: int, *, etapa: str, acao: str, por: str, motivo: str | None = None, liberacao: Any = None, visto: str | None = None) -> dict[str, Any]:
    """Envia, aprova ou devolve, e muda a etapa quando é a hora. Volta feito=False, sem gravar, quando a compra já não está naquele ponto: foi o segundo clique, ou outra
    pessoa andou com ela antes. `por` é de quem é a resposta. O setor de compras que faz a parte da secretaria grava por=secretaria, e o usuário diz quem apertou.
    `visto` diz o que estava na página de quem aprova o termo ou a justificativa de seguir sem estudo: o que mudou depois não foi lido.
    `liberacao` é o que veio escrito no papel da CCOAF, do jurídico ou da autoridade: {resposta, dia, numero, texto, arquivo} (contato/liberacoes_da_compra.py)."""
    if (acao == "devolveu") != isinstance(motivo, str) or (motivo is not None and not 1 <= len(motivo.strip()) <= TAMANHO_DO_MOTIVO):
        raise CompraInvalida(f"a devolucao leva o motivo, de 1 a {TAMANHO_DO_MOTIVO} caracteres, e as outras acoes nao levam")
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    if por not in ("secretaria", "aprovador") and usuario.papel != "central":
        raise CompraInvalida(SO_O_CENTRAL)
    dita = liberacoes_da_compra.conferir(por, acao, liberacao, motivo)
    cadastro = do_cadastro(con, usuario_id, processo_id)
    consulta = intencoes_de_registro.por_guardar(con, usuario_id, processo_id) if (etapa, acao) == (estudo_dispensado.ETAPA, "enviou") else None
    if etapa == estudo_dispensado.ETAPA and acao != "enviou":
        with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
            vista = _das_compras(v, [processo_id])[processo_id]
        cadastro["estudo_anterior"] = _estudo_anterior(con, vista)
    aprova_o_documento = acao == "aprovou" and por in ("compras", "aprovador")
    nomes = _nomes_de_quem_enviou(con, usuario_id, processo_id, etapa) if aprova_o_documento else {}
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = ler_para_gravar(a, processo_id, cadastro)
        ponto = etapas_da_compra.situar(compra)
        if compra.get("dispensa_barrada"):          # a aba aberta antes, ou a compra de antes do bloqueio
            if usuario.papel in etapas_da_compra.MUDAM_A_FORMA:
                _volta_para_trocar(a, usuario_id, processo_id, compra)
            return {"feito": False, "situacao": ponto}
        minhas = etapas_da_compra.faz_a_parte_de(_quem(usuario), compra)
        if por == "secretaria" and por not in minhas:
            raise CompraInvalida(SO_QUEM_FAZ)
        # com alguém nomeado, só ele responde pelo documento. Sem ninguém, responde o setor de compras
        if ponto["etapa"] == etapa and ponto["momento"] in ("aprovar", "justificativa") and por in ("compras", "aprovador") and (por != ponto["vez"] or por not in minhas):
            raise CompraInvalida(SO_QUEM_APROVA)
        if ponto["etapa"] != etapa or (ponto["momento"], acao, por) not in (CABE_NO_EDITAL if etapa == "edital" else CABE):
            return {"feito": False, "situacao": ponto}
        da_justificativa, aprova_o_termo = ponto["momento"] == "justificativa", acao == "aprovou" and etapa == troca_do_dado.DO_TERMO
        if da_justificativa:
            completar(a, compra)
            if acao == "aprovou" and visto != estudo_dispensado.vista(compra):          # ninguém aprova um texto que não estava na tela
                return {"feito": False, "situacao": ponto}
            if acao == "aprovou" and not estudo_dispensado.motivo_confirmado(compra):
                raise CompraInvalida(estudo_dispensado.FALTA_O_MOTIVO)
            if acao == "aprovou" and (impede := forma_da_compra.por_que_nao_aprova(compra)):
                raise CompraInvalida(impede)
            dita["texto"] = estudo_dispensado.justificativa(compra)
        elif visto is not None and visto != forma_da_compra.vista(compra):
            return {"feito": False, "situacao": ponto}
        if aprova_o_termo:
            dita["texto"] = estudo_dispensado.sem_licitacao(completar(a, compra)) or None
        if etapa == "edital" and (faltam := sum(compra["documentos"][t]["faltas"] - compra["documentos"][t]["faltas_da_capa"] for t in etapas_da_compra.DOCUMENTOS["edital"])):
            raise CompraInvalida(f"o edital e a minuta ainda tem {faltam} dado{'s' if faltam > 1 else ''} para preencher")
        if etapa == "edital" and (impede := troca_do_dado.o_que_impede_o_edital(a, compra)):
            raise CompraInvalida(impede)
        ultima_autorizacao = etapa == "aprovacoes" and acao == "aprovou" and por == etapas_da_compra.DAS_APROVACOES[-1]
        if por == "ordenador" and acao == "aprovou":
            dita["texto"] = "\n\n".join(x for x in (etapas_da_compra.atestado(compra, etapas_da_compra.ressalva_do_juridico(compra) or {}), dita["texto"] and f'Assinado por {dita["texto"]}.') if x)
        if etapa == "pesquisa-de-precos" and acao != "devolveu" and (impede := pesquisa_de_precos.o_que_impede(a, processo_id, acao)):
            raise CompraInvalida(impede)
        intencoes_de_registro.guardar(a, usuario_id, processo_id, consulta)
        novo = a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, motivo, resposta, dia, numero, texto, depois_do_movimento, usuario_id, feito_em) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                         (processo_id, etapa, acao, por, motivo.strip() if motivo else None, dita["resposta"], dita["dia"], dita["numero"], dita["texto"], compra["ultimo_movimento"],
                          usuario_id, agora := db.agora_iso())).fetchone()
        liberacoes_da_compra.guardar_arquivo(a, novo["id"], processo_id, dita["arquivo"])
        if aprova_o_documento or acao == "devolveu":
            _guardar_quem_assina(a, compra, usuario_id, etapa, nomes.get(etapas_da_compra.quem_enviou(compra, etapa) or 0), agora)
        if da_justificativa and acao == "devolveu":          # o estudo que não serviu não é apontado de novo
            _gravar_campo(a, usuario_id, processo_id, etapa, estudo_dispensado.CAMINHO, estudo_dispensado.DEVOLVIDA, agora)
            guardar_o_estudo_de_antes(a, usuario_id, processo_id, estudo_dispensado.chave(compra), "")
        volta_ao_edital = acao == "devolveu" and etapa == "aprovacoes"
        fechou = (acao == "aprovou" and (por in ("compras", "aprovador") and etapa != "requisicao" or por in ("orcamento", etapas_da_compra.DAS_APROVACOES[-1]))) or (acao == "enviou" and etapa == "edital")
        if volta_ao_edital:
            _mover_em(a, usuario_id, processo_id, "devolucao", "edital", motivo.strip())
        elif fechou:
            proxima = (troca_do_dado.o_termo_foi_aprovado(a, usuario_id, compra) if aprova_o_termo else None) or etapas_da_compra.PROXIMA[etapa]
            anda, porque = "avanco", None
            if etapa == "pesquisa-de-precos":
                anda, proxima, porque = _fechou_o_valor(a, usuario_id, processo_id, cadastro)
            elif etapa == "estudo-tecnico":
                proxima = etapas_da_compra.depois_do_estudo(completar(a, compra))
            _mover_em(a, usuario_id, processo_id, anda, etapas_da_compra.PARA_O_BANCO.get(proxima, proxima), porque)
            if anda == "devolucao":
                decidir_o_caminho(a, usuario_id, processo_id, cadastro)
            _fim_sem_disputa(a, usuario_id, processo_id, cadastro)
            if proxima == "requisicao":
                from contato import dotacao_da_compra, requisicao_no_banco  # eles leem a compra por este arquivo
                # o termo que voltou do edital e foi aprovado de novo já tem requisição: ela é montada de novo com o termo de agora, menos a parte que alguém corrigiu
                pronta = compra["documentos"].get("requisicao")
                mudou = dotacao_da_compra.depois_do_sim(a, compra) if pronta else None
                requisicao_no_banco.montar_em(a, usuario_id, processo_id, cadastro, pronta["id"] if pronta else None, termo_novo=True)
                if mudou:
                    _requisicao_para_corrigir(a, usuario_id, processo_id, compra, por, dotacao_da_compra.motivo_da_volta(mudou))
        if ultima_autorizacao:
            _refazer_a_data_do_edital(a, usuario_id, processo_id, compra["documentos"].get("edital"))
        depois = etapas_da_compra.situar(ler_para_gravar(a, processo_id, cadastro))
    return {"feito": True, "situacao": depois}


def voltar_a_requisicao(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any], motivo: str) -> None:
    """A verba mudou depois do sim da CCOAF: a compra volta para a requisição, já montada com a dotação de agora. A secretaria lê o motivo, confere e envia de novo."""
    from contato import requisicao_no_banco
    compra = ler_para_gravar(a, processo_id, cadastro)
    _mover_em(a, usuario_id, processo_id, "devolucao", "requisicao", motivo)
    requisicao_no_banco.montar_em(a, usuario_id, processo_id, cadastro, compra["documentos"]["requisicao"]["id"])
    _requisicao_para_corrigir(a, usuario_id, processo_id, compra, "compras", motivo)


def _requisicao_para_corrigir(a: db.Conexao, usuario_id: int, processo_id: int, compra: dict[str, Any], por: str, motivo: str) -> None:
    """O motivo de a requisição ter voltado, na etapa em que a compra já está. O nome que a aprovação de antes escreveu sai, como em toda devolução."""
    a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, motivo, depois_do_movimento, usuario_id, feito_em) "
              "SELECT %s, 'requisicao', 'devolveu', %s, %s, max(id), %s, %s FROM movimento_do_processo WHERE processo_id = %s", (processo_id, por, motivo, usuario_id, agora := db.agora_iso(), processo_id))
    _guardar_quem_assina(a, compra, usuario_id, "requisicao", None, agora)


def _refazer_a_data_do_edital(a: db.Conexao, usuario_id: int, processo_id: int, documento: dict[str, Any] | None) -> None:
    """A última autorização saiu hoje: a capa ganha a data da disputa contada de hoje, em outra linha, e o resto dela fica como a pessoa deixou."""
    capa = documento and a.execute("SELECT ordem, chave, titulo, texto, quadros, avisos, exigencias FROM parte_do_documento WHERE documento_id = %s AND chave = %s ORDER BY id DESC LIMIT 1",
                                   (documento["id"], etapas_da_compra.CAPA_DO_EDITAL)).fetchone()
    nova = capa and regras_do_edital.refazer_a_data(dict(capa), date.fromisoformat(db.agora_iso()[:10]))
    if nova:
        a.execute("INSERT INTO parte_do_documento (processo_id, documento_id, ordem, chave, titulo, estado, texto, quadros, avisos, exigencias, por, usuario_id, gravada_em) "
                  "VALUES (%s, %s, %s, %s, %s, 'pronta', %s, %s, %s, %s, 'sistema', %s, %s)",
                  (processo_id, documento["id"], nova["ordem"], nova["chave"], nova["titulo"], nova["texto"], Jsonb(nova["quadros"]), Jsonb(nova["avisos"]), Jsonb(nova["exigencias"]), usuario_id, db.agora_iso()))


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, etapa: str, campos: Any, sobre: int | None = None) -> dict[str, Any]:
    """Grava o responsável e o prazo de uma etapa, ou o número do processo no SEI (etapa pedido). Campo vazio apaga. O que já estava igual não grava outra linha.
    O nome que está num documento aprovado não muda, e a etapa que já acabou não recebe mais nada (etapas_da_compra.o_que_ja_nao_muda).
    `sobre` é a última linha que a pessoa tinha na tela, como em anotar_a_obra: só entra o que ela mudou, e o campo que as duas mudaram volta sem gravar nada."""
    if etapa not in etapas_da_compra.ORDEM or not isinstance(campos, dict) or not campos or set(campos) - set(TAMANHO_DOS_CAMPOS):
        raise CompraInvalida(f"os campos da compra sao {sorted(TAMANHO_DOS_CAMPOS)}, em uma das 9 etapas")
    limpos: dict[str, str | None] = {}
    for campo, valor in campos.items():
        if valor is not None and (not isinstance(valor, str) or len(valor.strip()) > TAMANHO_DOS_CAMPOS[campo]):
            raise CompraInvalida(f"{campo} tem de ser um texto de ate {TAMANHO_DOS_CAMPOS[campo]} caracteres")
        limpos[campo] = (valor or "").strip() or None
    if limpos.get("prazo"):
        try:
            date.fromisoformat(limpos["prazo"])
        except ValueError:
            raise CompraInvalida("o prazo tem de ser um dia do calendario") from None
    cadastro = do_cadastro(con, usuario_id, processo_id)
    batem: list[str] = []
    de_outra = False
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = ler_para_gravar(a, processo_id, cadastro)
        gravados = _o_que_a_pagina_mostrava(a, processo_id, etapa)
        if sobre is not None:
            limpos, batem, de_outra = _juntar_com_a_outra(a, processo_id, etapa, limpos, gravados, sobre)
        mudaram = [c for c, valor in limpos.items() if valor != gravados.get(c)]
        if "processo_no_sei" in mudaram and etapas_da_compra.situar(compra)["momento"] == "pronto":
            raise CompraInvalida("o número do SEI já está gravado com os do edital, e muda na página Pronto para publicar")
        travados = etapas_da_compra.o_que_ja_nao_muda(compra, etapa)
        if impede := next((travados[c] for c in mudaram if c in travados), None):
            raise CompraInvalida(impede)
        if batem:
            ultima = a.execute("SELECT max(id) AS id FROM campo_da_compra WHERE processo_id = %s", (processo_id,)).fetchone()["id"]
            return {"mudaram": [], "gravada": False, "de_outra": True, "escrito": limpos, "batem": {c: gravados.get(c) for c in batem}, "sobre": ultima}
        for campo in mudaram:
            _gravar_campo(a, usuario_id, processo_id, etapa, campo, limpos[campo], db.agora_iso())
        if mudaram:
            _requisicao_em_dia(a, usuario_id, processo_id, cadastro)
    return {"mudaram": mudaram, **({"gravada": True, "de_outra": de_outra} if sobre is not None else {})}


def _requisicao_em_dia(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any]) -> None:
    """O responsável, o prazo e o número do SEI estão escritos na requisição. Enquanto ela não foi enviada, o que muda na página da compra muda nela também."""
    compra = ler_para_gravar(a, processo_id, cadastro)
    ponto = etapas_da_compra.situar(compra)
    if ponto["etapa"] == "requisicao" and ponto["momento"] in ("conferir", "corrigir"):
        from contato import requisicao_no_banco
        requisicao_no_banco.montar_em(a, usuario_id, processo_id, cadastro, compra["documentos"]["requisicao"]["id"])
