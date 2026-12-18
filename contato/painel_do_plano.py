"""O painel do plano anual por secretaria (itens 10 e 11 do cartão do sistema 1), 18/12/2026.

Para que serve: cada secretaria vê as linhas do plano dela, com o que já virou compra publicada, o que já virou contrato e o que
passou da data desejada sem compra. O setor central vê todas as secretarias, inclusive as linhas que ainda não têm secretaria.
A planilha do item 11 sai da mesma lista, com o mesmo filtro da tela.
Entrada: o número do usuário logado. Tudo o mais já está gravado no banco do piloto: as linhas vivas do plano (item_do_plano_anual),
a secretaria de cada uma (secretaria_do_item_do_plano), as ligações vigentes (ligacao_do_plano_anual, do item 9) e as compras e
contratos a que elas apontam. Nada aqui chama modelo de IA nem a internet.
Processamento, em quatro passos:
1- As secretarias que o usuário enxerga vêm de `acesso_do_piloto.visao_do_usuario`, a mesma regra da busca. O setor central não leva
   lista e vê tudo. Quem é de secretaria só recebe linha da secretaria dele, e a linha de outra nem sai do banco.
2- Cada linha junta as ligações vigentes que existem para ela, de qualquer regra (`como`): o painel não conhece as regras. Uma regra
   nova que grave em ligacao_do_plano_anual aparece sozinha, sem mudança na tela.
3- Só a ligação com prova escrita conta (situacao "certa"). A situação da linha é "contrato" quando alguma ligação certa leva a um
   contrato, "compra" quando alguma leva a uma compra, e "sem_compra" (escrita "sem compra encontrada") quando nenhuma prova ligou a
   linha. Candidato em dúvida (palavras e valor, por exemplo) nem sai do banco: não entra em contagem, total, filtro, planilha nem tela.
   Linha sem prova nunca é dita "não comprada": o banco só sabe que não achou.
4- "Atrasada" é a definição do desenho do item 9: a linha passou da data desejada sem compra. Aqui quer dizer: a data desejada é
   anterior a hoje e nenhuma ligação certa leva a uma compra nem a um contrato. Vale para as linhas "sem_compra", e é uma marca à parte.
5- A chave `avisa_atraso_do_plano` da seção [cliente] de instancias/compras.toml liga e desliga o passo 4 para a prefeitura (18/12/2026, Ramon: "se a
   data do plano foi preenchida por formalidade, a gente já tira essa função de dizer se está atrasado [...] não precisa de apagar o código. A gente
   pode deixar isso como funcionalidade para outras prefeituras que sigam o plano mais à risca. Mas para essa, fica em stand-by."). Sem a chave, vale
   desligado. Desligada, nenhuma linha sai atrasada, a tela não mostra cartão, filtro nem etiqueta de atraso, e a planilha não leva a coluna. A data
   desejada continua como dado da linha.
Saída: `ler` devolve as linhas, `detalhe` devolve uma linha com cada ligação e a prova dela, e as funções de filtro, ordem, resumo e
total por secretaria que a tela e a planilha usam.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from contato import busca_do_piloto, db

# Situação: código, palavra na etiqueta, classe de cor e nome do ícone. A cor mora aqui e na folha tela.css, nunca na lógica.
SITUACOES = {
    "contrato": ("Com contrato", "ok", "check"),
    "compra": ("Com compra publicada", "info", "clock"),
    "sem_compra": ("Sem compra encontrada", "mute", "calendar"),
    "atrasada": ("Atrasada", "err", "x"),
}
SITUACOES_DA_LINHA = ("contrato", "compra", "sem_compra")
CHAVE_DO_ATRASO = "avisa_atraso_do_plano"   # a chave de [cliente] em instancias/compras.toml


def avisa_atraso(cfg: Any) -> bool:
    """A chave da prefeitura que liga o aviso de atraso. Ausente, ou qualquer valor que não seja true, vale desligado."""
    cliente = cfg.dados.get("cliente") if cfg is not None else None
    return isinstance(cliente, dict) and cliente.get(CHAVE_DO_ATRASO) is True


def situacoes_da(avisa: bool) -> tuple[str, ...]:
    """Os códigos de situação que a tela e a planilha mostram. Com o aviso desligado, "atrasada" não aparece em lugar nenhum."""
    return tuple(SITUACOES) if avisa else SITUACOES_DA_LINHA
AJUDA_DA_SITUACAO = {
    "contrato": "Alguma prova liga a linha a um contrato assinado.",
    "compra": "Alguma prova liga a linha a uma compra publicada, e nenhuma a um contrato.",
    "sem_compra": "Nenhuma prova ligou a linha a uma compra. Isso não quer dizer que ela não foi comprada.",
    "atrasada": "A data desejada já passou e nenhuma prova liga a linha a uma compra ou a um contrato.",
}
COMO_DA_LIGACAO = {
    "identificador": "o contrato traz a chave da compra",
    "edital": "o edital cita a linha do plano",
    "grupo": "o edital cita o grupo da contratação",
    "comparacao": "comparação de palavras, valor e data",
    "modelo": "leitura do modelo de IA",
}
SEM_SECRETARIA = "sem-secretaria"
ROTULO_SEM_SECRETARIA = "Sem secretaria"
ANO_INICIAL = 2026
ANOS = (2025, 2026, 2027)
POR_PAGINA = 25
FONTE_NOME = "Portal Nacional de Contratações Públicas"


@dataclass(frozen=True)
class Item:
    """Uma linha do plano anual como a tela a mostra. `compras` e `contratos` são listas de dicionários, uma por ligação vigente."""
    id: str
    objeto: str
    secretaria_slug: str
    secretaria: str
    valor: Decimal
    situacao: str
    atrasada: bool
    data_prevista: date | None
    ano: int
    ultima_leitura: date | None
    compras: tuple = ()
    contratos: tuple = ()
    ligacoes: tuple = ()
    historico: tuple = field(default_factory=tuple)
    id_pca: str = ""
    numero_item: int = 0
    fonte_nome: str = FONTE_NOME

    @property
    def situacao_rotulo(self) -> str:
        return SITUACOES[self.situacao][0]


chave_do_item = busca_do_piloto.chave_do_item


def _dia(texto: Any) -> date | None:
    try:
        return date.fromisoformat(str(texto)[:10]) if texto else None
    except ValueError:
        return None


def situacao_da_linha(ligacoes: Iterable[dict], data_desejada: date | None, hoje: date) -> tuple[str, bool]:
    """A situação e a marca de atraso de uma linha, pelas ligações vigentes dela (cada uma com tipo_alvo e situacao)."""
    ligacoes = list(ligacoes)
    certas = {l["tipo_alvo"] for l in ligacoes if l["situacao"] == "certa"}
    if "contrato" in certas:
        situacao = "contrato"
    elif "compra" in certas:
        situacao = "compra"
    else:
        situacao = "sem_compra"
    atrasada = situacao == "sem_compra" and data_desejada is not None and data_desejada < hoje
    return situacao, atrasada


# ---------------------------------------------------------------------------------------------------------
# O banco: o que a função do banco do piloto devolve (operações painel.plano e painel.detalhe).

def _hoje(hoje: Any) -> date:
    if isinstance(hoje, str):
        return date.fromisoformat(hoje)
    return hoje or dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()


def _compras_e_contratos(con: db.Conexao, ligacoes: list[dict]) -> tuple[dict, dict]:
    chaves_compra = sorted({l["chave_alvo"] for l in ligacoes if l["tipo_alvo"] == "compra"})
    chaves_contrato = sorted({l["chave_alvo"] for l in ligacoes if l["tipo_alvo"] == "contrato"})
    compras = {l["chave_origem"]: dict(l) for l in con.execute(
        "SELECT chave_origem, numero_da_compra, ano_da_compra, objeto, modalidade_nome, situacao, valor_estimado, valor_final, "
        "publicada_em, link_do_portal FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s::text[])", (chaves_compra,)).fetchall()}
    contratos = {(l["fonte"], l["chave_origem"]): dict(l) for l in con.execute(
        "SELECT c.fonte, c.chave_origem, c.objeto, c.valor, c.fornecedor, c.assinada_em, c.vigencia_fim, c.situacao, "
        "(SELECT min(k.link) FROM copia_do_contrato_do_cliente k WHERE k.contrato_fonte = c.fonte AND k.contrato_chave = c.chave_origem "
        "AND k.link IS NOT NULL) AS link FROM contrato_do_cliente c WHERE c.chave_origem = ANY(%s::text[])", (chaves_contrato,)).fetchall()}
    return compras, contratos


def _so_http(url: Any) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def _compra(l: dict, c: dict | None) -> dict:
    c = c or {}
    numero = f"{c['numero_da_compra']}/{c['ano_da_compra']}" if c.get("numero_da_compra") and c.get("ano_da_compra") else l["chave_alvo"]
    return {"chave": l["chave_alvo"], "numero": numero, "objeto": c.get("objeto"), "modalidade": c.get("modalidade_nome"),
            "situacao_da_compra": c.get("situacao"), "publicada_em": c.get("publicada_em"), "link": _so_http(c.get("link_do_portal")),
            "valor": c.get("valor_final") if c.get("valor_final") is not None else c.get("valor_estimado"),
            "ligacao": l["situacao"], "como": l["como"]}


def _contrato(l: dict, c: dict | None) -> dict:
    c = c or {}
    return {"chave": l["chave_alvo"], "fonte": l["fonte_do_alvo"], "objeto": c.get("objeto"), "fornecedor": c.get("fornecedor"),
            "valor": c.get("valor"), "assinada_em": c.get("assinada_em"), "vigencia_fim": c.get("vigencia_fim"),
            "situacao_do_contrato": c.get("situacao"), "link": _so_http(c.get("link")), "ligacao": l["situacao"], "como": l["como"]}


def _linhas_visiveis(con: db.Conexao, usuario_id: int, chave: str | None = None) -> tuple[bool, list[dict], list[dict]]:
    central, secretarias = busca_do_piloto.secretarias_visiveis(con, usuario_id)
    ids = sorted(s["id"] for s in secretarias)
    nomes = {s["id"]: s for s in secretarias}
    visivel = "" if central else " AND s.secretaria_id = ANY(%(ids)s::int[])"
    linhas = [dict(l) for l in con.execute(
        "SELECT i.id_pca, i.numero_item, i.ano, i.descricao, i.valor_total, i.data_desejada, i.lido_em, s.secretaria_id, s.nome_lido "
        "FROM item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item "
        f"WHERE i.retirado_em IS NULL{visivel} ORDER BY i.id_pca, i.numero_item", {"ids": ids}).fetchall()]
    for l in linhas:
        sec = nomes.get(l["secretaria_id"])
        l["secretaria_slug"], l["secretaria"] = (sec["slug"], sec["nome"]) if sec else (SEM_SECRETARIA, ROTULO_SEM_SECRETARIA)
        l["chave"] = chave_do_item(l["id_pca"], l["numero_item"])
    if chave is not None:
        linhas = [l for l in linhas if l["chave"] == chave]
    return central, linhas, secretarias


def _ligacoes_vigentes(con: db.Conexao, linhas: list[dict]) -> dict[tuple, list[dict]]:
    if not linhas:
        return {}
    planos = sorted({l["id_pca"] for l in linhas})
    por_linha: dict[tuple, list[dict]] = {}
    for l in con.execute(
            "SELECT id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, prova, motivo, calculada_em "
            "FROM ligacao_do_plano_anual WHERE vigente AND situacao = 'certa' AND id_pca = ANY(%s::text[]) "
            "ORDER BY id_pca, numero_item, tipo_alvo, situacao, chave_alvo", (planos,)).fetchall():
        por_linha.setdefault((l["id_pca"], l["numero_item"]), []).append(dict(l))
    return por_linha


def ler(con: db.Conexao, usuario_id: int, hoje: Any = None, avisa: bool = False) -> dict:
    """As linhas do plano que esse usuário pode ver, com a situação, a marca de atraso e as compras e contratos ligados."""
    dia = _hoje(hoje)
    _, linhas, _ = _linhas_visiveis(con, usuario_id)
    por_linha = _ligacoes_vigentes(con, linhas)
    todas = [x for v in por_linha.values() for x in v]
    visiveis = {(l["id_pca"], l["numero_item"]) for l in linhas}
    compras, contratos = _compras_e_contratos(con, [x for x in todas if (x["id_pca"], x["numero_item"]) in visiveis])
    itens = []
    for l in linhas:
        ligs = por_linha.get((l["id_pca"], l["numero_item"]), [])
        desejada = _dia(l["data_desejada"])
        situacao, atrasada = situacao_da_linha(ligs, desejada, dia)
        atrasada = atrasada and avisa
        itens.append({
            "chave": l["chave"], "id_pca": l["id_pca"], "numero_item": l["numero_item"], "ano": l["ano"], "objeto": l["descricao"] or "(sem descrição)",
            "secretaria_slug": l["secretaria_slug"], "secretaria": l["secretaria"], "valor": l["valor_total"],
            "data_desejada": desejada.isoformat() if desejada else None, "lido_em": l["lido_em"], "situacao": situacao, "atrasada": atrasada,
            "compras": [_compra(x, compras.get(x["chave_alvo"])) for x in ligs if x["tipo_alvo"] == "compra"],
            "contratos": [_contrato(x, contratos.get((x["fonte_do_alvo"], x["chave_alvo"]))) for x in ligs if x["tipo_alvo"] == "contrato"]})
    return {"hoje": dia.isoformat(), "avisa_atraso": avisa, "itens": itens}


def _prova(texto: Any) -> dict:
    try:
        dados = json.loads(texto) if isinstance(texto, str) else texto
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def _frase_da_prova(prova: dict) -> str | None:
    frase = prova.get("frase_do_edital")
    if isinstance(frase, str) and frase.strip():
        return frase.strip()[:400]
    if prova.get("chave_da_compra"):
        return f"Chave da compra no contrato: {prova['chave_da_compra']}"
    return None


def detalhe(con: db.Conexao, usuario_id: int, chave: str, hoje: Any = None, avisa: bool = False) -> dict | None:
    """Uma linha com cada ligação e a prova dela, ou None quando a chave não existe ou é de outra secretaria (o mesmo 404)."""
    if not isinstance(chave, str) or len(chave) > 40:
        return None
    dia = _hoje(hoje)
    _, linhas, _ = _linhas_visiveis(con, usuario_id, chave)
    if not linhas:
        return None
    linha = linhas[0]
    ligs = _ligacoes_vigentes(con, linhas).get((linha["id_pca"], linha["numero_item"]), [])
    compras, contratos = _compras_e_contratos(con, ligs)
    desejada = _dia(linha["data_desejada"])
    situacao, atrasada = situacao_da_linha(ligs, desejada, dia)
    atrasada = atrasada and avisa
    ligacoes = []
    for x in ligs:
        prova = _prova(x["prova"])
        alvo = (_compra(x, compras.get(x["chave_alvo"])) if x["tipo_alvo"] == "compra"
                else _contrato(x, contratos.get((x["fonte_do_alvo"], x["chave_alvo"]))))
        ligacoes.append({"tipo": x["tipo_alvo"], "alvo": alvo, "situacao": x["situacao"], "como": x["como"],
                         "como_texto": COMO_DA_LIGACAO.get(x["como"], x["como"]), "pontos": x["pontos"], "prova": _frase_da_prova(prova),
                         "calculada_em": x["calculada_em"]})
    historico = [{"quando": str(m["registrada_em"])[:10], "texto": {"novo": "Item incluído no plano anual", "alterado": "Item alterado no plano anual",
                                                                    "retirado": "Item retirado do plano anual"}.get(m["tipo"], m["tipo"])}
                 for m in con.execute("SELECT tipo, registrada_em FROM mudanca_do_plano_anual WHERE id_pca = %s AND numero_item = %s "
                                      "ORDER BY registrada_em DESC, id DESC", (linha["id_pca"], linha["numero_item"])).fetchall()]
    historico += [{"quando": str(x["calculada_em"])[:10], "texto": f"Ligação à {'compra' if x['tipo'] == 'compra' else 'contrato'} "
                   f"{x['alvo'].get('numero') or x['alvo']['chave']} calculada ({'certa' if x['situacao'] == 'certa' else 'em dúvida'})"}
                  for x in ligacoes]
    historico.sort(key=lambda h: h["quando"], reverse=True)
    return {"chave": chave, "id_pca": linha["id_pca"], "numero_item": linha["numero_item"], "ano": linha["ano"],
            "objeto": linha["descricao"] or "(sem descrição)", "secretaria_slug": linha["secretaria_slug"], "secretaria": linha["secretaria"],
            "nome_lido": linha["nome_lido"], "valor": linha["valor_total"], "data_desejada": desejada.isoformat() if desejada else None,
            "lido_em": linha["lido_em"], "situacao": situacao, "atrasada": atrasada, "ligacoes": ligacoes, "historico": historico,
            "hoje": dia.isoformat(), "avisa_atraso": avisa}


# ---------------------------------------------------------------------------------------------------------
# Da resposta da função do banco ao que a tela usa.

def item_do_dicionario(d: dict, avisa: bool = False) -> Item:
    ligs = tuple(d.get("ligacoes") or ())
    historico = tuple((_dia(h["quando"]), h["texto"]) for h in d.get("historico") or ())
    return Item(id=d["chave"], objeto=d["objeto"], secretaria_slug=d["secretaria_slug"], secretaria=d["secretaria"],
                valor=Decimal(str(d["valor"] if d["valor"] is not None else 0)), situacao=d["situacao"], atrasada=bool(d["atrasada"]) and avisa,
                data_prevista=_dia(d.get("data_desejada")), ano=int(d["ano"]), ultima_leitura=_dia(d.get("lido_em")),
                compras=tuple(d.get("compras") or ()), contratos=tuple(d.get("contratos") or ()), ligacoes=ligs, historico=historico,
                id_pca=d.get("id_pca", ""), numero_item=int(d.get("numero_item") or 0))


def texto_da_ligacao(ligacao: dict) -> str:
    """Uma compra ou um contrato ligado, em uma frase curta: o número."""
    nome = ligacao.get("numero") or ligacao.get("chave") or ""
    return str(nome)


# ---------------------------------------------------------------------------------------------------------
# Filtro, ordem, resumo e total por secretaria.

COLUNAS_DE_ORDEM = {"objeto": lambda i: i.objeto.lower(), "secretaria": lambda i: i.secretaria.lower(), "valor": lambda i: i.valor,
                    "situacao": lambda i: (SITUACOES_DA_LINHA.index(i.situacao), i.atrasada),
                    "data": lambda i: (i.data_prevista is None, i.data_prevista or date.max)}


def filtrar(itens: list[Item], *, ano: int, secretaria: str = "", situacao: str = "", vmin: Decimal | None = None,
            vmax: Decimal | None = None, texto: str = "") -> list[Item]:
    achados = [i for i in itens if i.ano == ano]
    if secretaria:
        achados = [i for i in achados if i.secretaria_slug == secretaria]
    if situacao == "atrasada":
        achados = [i for i in achados if i.atrasada]
    elif situacao:
        achados = [i for i in achados if i.situacao == situacao]
    if vmin is not None:
        achados = [i for i in achados if i.valor >= vmin]
    if vmax is not None:
        achados = [i for i in achados if i.valor <= vmax]
    if texto:
        t = texto.lower()
        achados = [i for i in achados if t in i.objeto.lower()]
    return achados


def ordenar(itens: list[Item], ordem: str, decrescente: bool) -> list[Item]:
    chave = COLUNAS_DE_ORDEM.get(ordem, COLUNAS_DE_ORDEM["data"])
    return sorted(itens, key=lambda i: (chave(i), i.id), reverse=decrescente)


def resumo(itens: list[Item]) -> dict:
    por_situacao = {s: 0 for s in SITUACOES}
    for i in itens:
        por_situacao[i.situacao] += 1
        por_situacao["atrasada"] += i.atrasada
    return {"itens": len(itens), "valor": sum((i.valor for i in itens), Decimal(0)), "por_situacao": por_situacao,
            "secretarias": len({i.secretaria_slug for i in itens})}


def por_secretaria(itens: list[Item]) -> list[dict]:
    """Uma linha por secretaria (a das linhas dadas), com o total e a contagem de cada situação. A ordem é a do nome."""
    grupos: dict[str, list[Item]] = {}
    for i in itens:
        grupos.setdefault(i.secretaria_slug, []).append(i)
    saida = [{"slug": slug, "nome": lista[0].secretaria, **resumo(lista)} for slug, lista in grupos.items()]
    return sorted(saida, key=lambda s: (s["slug"] == SEM_SECRETARIA, s["nome"].lower()))
