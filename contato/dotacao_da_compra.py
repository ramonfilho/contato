"""A dotação da compra mora num lugar só, o complemento do pedido, e tudo o que a imprime sai de lá (28/12/2026).

Para que serve: na prova no ar a CCOAF respondeu que não havia dinheiro, a pessoa trocou o código nas partes 4 e 7 da requisição, e a tabela que se assina continuou com a dotação velha. A correção
gravava só o texto da parte, e a mesma dotação estava em três lugares: no pedido, na ficha dos documentos e no texto escrito à mão.
Entrada: a parte de um documento, antes e depois da correção da pessoa.
O que acontece:
1- o código que ela troca numa parte, de qualquer documento, vira a dotação da compra, com o nome da ação e da despesa que estão na lei do orçamento;
2- a requisição inteira passa a dizer a dotação nova: o texto das partes 4 e 7, mesmo o que ela corrigiu à mão, a tabela da Previsão de Recursos, o texto para o SEI e o PDF;
3- o termo de referência aprovado com a dotação velha não vai ao edital: ele volta à secretaria, que troca o código, e é aprovado de novo;
4- depois que a CCOAF diz que há dinheiro, a resposta dela vale só para a dotação que estava escrita. A troca feita no edital ou na minuta passa pelo termo, que diz o código velho e volta à
   secretaria, e a requisição nova vai de novo ao setor de compras e à CCOAF. Quando o termo não diz código nenhum, não há por onde voltar, e a troca é recusada.
Saída: a dotação gravada e as partes com ela. Quem usa: contato/documentos_do_processo.py, contato/requisicao_no_banco.py e contato/troca_do_dado.py.
Como se prova: tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from contato import complemento_do_pedido, db, orcamento_da_prefeitura, previsao_de_recursos
from contato.requisicao_da_compra import DOTACAO

CHAVE, NOME = "dotacao", "Dotação orçamentária"
SEM_CONFIRMAR = f"[FALTA: {complemento_do_pedido.CONFIRMAR[CHAVE]}]"
UMA_SO = "a compra tem uma dotação só. Deixe no texto apenas o código que vale"
JA_LIBERADA = "a CCOAF confirmou o dinheiro para a dotação {}, e a resposta dela não vale para outra"
MUDA_JUNTO = "a compra tem uma dotação só. Escolha também a frase que diz a dotação de antes, ou corrija o código na parte dela"


class DotacaoInvalida(ValueError):
    """A correção não pode virar a dotação da compra. O texto diz por quê, e nada é gravado."""


def codigos(texto: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for m in DOTACAO.finditer(texto or "")))


def _onde(codigo: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\d.]){re.escape(codigo)}(?!\d|\.\d)")


def _nomes(valor: Mapping[str, Any]) -> str:
    """O que vem escrito depois do código: (Atenção básica, material de consumo)."""
    nomes = [n for n in (valor.get("nome_da_acao"), valor.get("natureza")) if n]
    return f" ({', '.join(nomes)})" if nomes else ""


def historia(v: db.Conexao, processo_id: int) -> list[dict[str, Any]]:
    """As dotações que a compra já teve, da mais nova para a mais velha. A primeira é a que vale."""
    return [g for g in complemento_do_pedido._gravadas(v, processo_id, todas=True) if g["assunto"] == CHAVE]


def codigo_de_agora(dela: Sequence[Mapping[str, Any]]) -> str:
    return str(dela[0]["valor"].get("codigo") or "") if dela else ""


def _codigo_novo(agora: str, antes: str, depois: str) -> str | None:
    """O código que a correção pôs no lugar do que valia, ou None quando ela não mexeu na dotação. Quem só tira o aviso de que falta confirmar confirma a mesma."""
    novos = [c for c in codigos(depois) if c not in codigos(antes)]
    if not novos:
        return agora if agora and SEM_CONFIRMAR in antes and SEM_CONFIRMAR not in depois and _onde(agora).search(depois) else None
    ficou = agora and len(_onde(agora).findall(depois)) >= max(1, len(_onde(agora).findall(antes)))
    if len(novos) > 1 or ficou:
        raise DotacaoInvalida(UMA_SO)
    return novos[0] if agora or codigos(depois) == novos else None


def _da_lei(v: db.Conexao, codigo: str) -> dict[str, Any] | None:
    """A dotação com os nomes que estão na lei do orçamento, a do ano mais novo."""
    for l in v.execute("SELECT * FROM dotacao_do_orcamento WHERE unidade = %s ORDER BY ano DESC, ordem", (codigo[:4],)).fetchall():
        if orcamento_da_prefeitura.codigo(l) == codigo:
            return {"codigo": codigo, "acao": l["acao"], "nome_da_acao": orcamento_da_prefeitura.nome_em_portugues(l["nome_da_acao"]),
                    "natureza": orcamento_da_prefeitura.NATUREZAS.get(l["natureza"][:6], l["natureza"]), "fonte": l["fonte"], "unidade": l["nome_da_unidade"], "ano": l["ano"], "compra": None}
    return None


def da_correcao(a: db.Conexao, usuario_id: int, processo_id: int, tipo: str, antes: str, depois: str, do_termo: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any] | None:
    """Grava a dotação que a pessoa escreveu numa parte. `do_termo` são as partes do termo aprovado, que o edital usa. Volta {"antes", "valor", "velhos", "nomes"}, ou None quando a correção não mexeu nela."""
    dela = historia(a, processo_id)
    agora = codigo_de_agora(dela)
    novo = _codigo_novo(agora, antes, depois)
    if novo is None:
        return None
    if agora and novo != agora and tipo in ("edital", "minuta_do_contrato") and not any(_onde(agora).search(p["texto"] or "") for p in do_termo):
        raise DotacaoInvalida(JA_LIBERADA.format(agora))
    secretaria = a.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE p.id = %s", (processo_id,)).fetchone()["slug"]
    try:
        novo = complemento_do_pedido._codigo_conferido(novo, secretaria)
    except complemento_do_pedido.ComplementoInvalido as erro:
        raise DotacaoInvalida(str(erro)) from None
    valor = next((d for g in dela for d in (g["valor"], *g["opcoes"]) if d.get("codigo") == novo), None) or _da_lei(a, novo) or {"codigo": novo}
    complemento_do_pedido._gravar_o_conferido(a, usuario_id, processo_id, [(CHAVE, None, valor)])
    sairam = [c for c in codigos(antes) if c not in codigos(depois)]
    return {"antes": agora or next(iter(sairam), ""), "valor": valor, **_velhas(dela, sairam)}


def _velhas(dela: Sequence[Mapping[str, Any]], sairam: Collection[str] = ()) -> dict[str, set[str]]:
    return {"velhos": {str(g["valor"]["codigo"]) for g in dela if g["valor"].get("codigo")} | set(sairam), "nomes": {_nomes(g["valor"]) for g in dela} - {""}}


def _com_a_de_agora(texto: str, valor: Mapping[str, Any], velhos: Collection[str], nomes: Collection[str]) -> str:
    """O texto com o código de agora no lugar dos que a compra já teve. O nome da ação e da despesa, escrito logo depois do código, troca junto."""
    novo, marca = str(valor.get("codigo") or ""), "\0"
    if not novo:
        return texto
    por_tamanho = lambda uns: sorted(uns, key=len, reverse=True)  # noqa: E731
    for velho in por_tamanho({*velhos, novo}):
        for nome in por_tamanho(nomes):
            texto = texto.replace(velho + nome, marca)
    for velho in por_tamanho(set(velhos) - {novo}):
        texto = _onde(velho).sub(novo, texto)
    return texto.replace(marca, novo + _nomes(valor))


def na_parte(parte: Mapping[str, Any], valor: Mapping[str, Any], velhos: Collection[str], nomes: Collection[str]) -> dict[str, Any]:
    """A parte com a dotação de agora no texto e nos quadros. O resto fica como a pessoa escreveu."""
    troca = lambda c: _com_a_de_agora(c, valor, velhos, nomes) if isinstance(c, str) else c  # noqa: E731
    outros = [{**q, "linhas": [[troca(c) for c in linha] for linha in q["linhas"]]} for q in parte["quadros"] if q["titulo"] != previsao_de_recursos.QUADRO_DA_DOTACAO]
    da_dotacao = previsao_de_recursos.quadro_da_dotacao(valor) if parte["chave"] == "previsao" else []
    return {**parte, "texto": troca(parte["texto"] or ""), "quadros": [*da_dotacao, *outros]}


def na_parte_dela(a: db.Conexao, parte: Mapping[str, Any], processo_id: int, sairam: Collection[str] = ()) -> dict[str, Any]:
    """A parte da requisição que a pessoa já corrigiu à mão, com a dotação que vale agora."""
    dela = historia(a, processo_id)
    return na_parte(parte, dela[0]["valor"], **_velhas(dela, sairam)) if dela else dict(parte)


def na_ficha(ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, str]], trocada: Mapping[str, Any], origem: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """A ficha dos documentos passa a dizer a mesma dotação, e o que mudou nela é o que faz a página do edital mostrar o termo que ainda diz a velha."""
    novo, regras = trocada["valor"]["codigo"], dict(ficha.get("regras") or {})
    regras[CHAVE] = {**regras.get(CHAVE, {}), "texto": f"{NOME}: {novo}.", "origem": origem}
    resto = [dict(m) for m in mudou if m["chave"] != CHAVE]
    return {**ficha, "regras": regras}, resto + ([{"chave": CHAVE, "nome": NOME, "antes": trocada["antes"], "agora": novo}] if trocada["antes"] != novo else [])


def a_requisicao_diz_outra(a: db.Conexao, processo_id: int, partes: Sequence[Mapping[str, Any]]) -> bool:
    """A requisição que a CCOAF liberou foi escrita com uma dotação que não é mais a da compra: ela precisa ser enviada e liberada de novo."""
    agora = codigo_de_agora(historia(a, processo_id))
    escritos = [c for p in partes if p["chave"] in ("dinheiro", "previsao") for c in codigos(p["texto"])]
    return bool(agora and escritos) and agora not in escritos
