"""A dotação da compra mora num lugar só, o complemento do pedido, e tudo o que a imprime sai de lá (28/12/2026).

Para que serve: na prova no ar a CCOAF respondeu que não havia dinheiro, a pessoa trocou o código nas partes 4 e 7 da requisição, e a tabela que se assina continuou com a dotação velha. A correção
gravava só o texto da parte, e a mesma dotação estava em três lugares: no pedido, na ficha dos documentos e no texto escrito à mão.
Entrada: a parte de um documento, antes e depois da correção da pessoa.
O que acontece:
1- o código que ela troca numa parte, de qualquer documento e em qualquer escrita, vira a dotação da compra, na forma única (contato/codigo_da_dotacao.py), com o nome da ação e da despesa que
   estão na lei do orçamento. Sem a unidade, vale a que a lei dá para a ação ou, quando a lei não está no banco, a que a compra já tinha. O que o sistema não lê é recusado;
2- a requisição inteira passa a dizer a dotação nova: o texto das partes 4 e 7, mesmo o que ela corrigiu à mão, a tabela da Previsão de Recursos, o texto para o SEI e o PDF. O edital e a minuta também;
3- o termo de referência aprovado com a dotação velha não vai ao edital: ele volta à secretaria, que troca o código, e é aprovado de novo;
4- a CCOAF diz que há dinheiro para a dotação que estava escrita. Trocada depois disso, a compra volta para a requisição, com o motivo na tela, e a resposta de antes deixa de valer:
   a secretaria confere e envia, o setor de compras aprova, e a CCOAF responde de novo.
Saída: a dotação gravada e as partes com ela. Quem usa: contato/documentos_do_processo.py, contato/requisicao_no_banco.py, contato/compra_em_andamento.py e contato/troca_do_dado.py.
Como se prova: tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import difflib
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from typing import Any

from contato import anexo_do_termo, complemento_do_pedido, db, etapas_da_compra, orcamento_da_prefeitura, previsao_de_recursos, troca_do_dado
from contato.codigo_da_dotacao import ESCREVA, achar, codigos, iguais, juntos, ler, mesma, numeros, parece, perto

CHAVE, NOME = "dotacao", "Dotação orçamentária"
SEM_CONFIRMAR = f"[FALTA: {complemento_do_pedido.CONFIRMAR[CHAVE]}]"
UMA_SO = "a compra tem uma dotação só. Deixe no texto apenas o código que vale"
NAO_LIDO = f"há número que o sistema não reconheceu na dotação. {ESCREVA}. O número que não é da dotação vai em outra linha"
VOLTOU = ("A dotação {} depois de a CCOAF responder que há dinheiro, e a resposta dela vale só para o que estava escrito. A requisição já diz a dotação nova. "
          "Confira e envie de novo, para a CCOAF responder outra vez.")


class DotacaoInvalida(ValueError):
    """A correção não pode virar a dotação da compra. O texto diz por quê, e nada é gravado."""


def _onde(codigo: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\d.]){re.escape(codigo)}(?!\d|\.\d)")


def _quantas(codigo: str, texto: str) -> int:
    """Quantas vezes o texto diz esta dotação, em qualquer escrita."""
    return sum(iguais(c.texto, codigo) for c in achar(texto)) if ler(codigo) else len(_onde(codigo).findall(texto))


def _sairam(antes: str, depois: str) -> list[str]:
    return [c for c in codigos(antes) if not _quantas(c, depois)]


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
    novos = _sairam(depois, antes)
    if not novos:
        return agora if agora and SEM_CONFIRMAR in antes and SEM_CONFIRMAR not in depois and _quantas(agora, depois) else None
    if len(novos) == 1 and iguais(novos[0], agora):          # o termo que voltou ainda dizia a de antes, e a pessoa escreveu nele a que vale
        return agora
    ficou = agora and _quantas(agora, depois) >= max(1, _quantas(agora, antes))
    if len(novos) > 1 or ficou:
        raise DotacaoInvalida(UMA_SO)
    return novos[0] if agora or len(codigos(depois)) == 1 else None


def _conferir_o_que_sobra(agora: str, antes: str, depois: str, novo: str | None, nomes: Collection[str] = ()) -> None:
    """Recusa a correção que mexe num pedaço da dotação que o sistema não leu. Sem isto a página dizia que corrigiu, e o papel saía com duas verbas (conferência de 31/12/2026).
    `nomes` são os da ação e da despesa que o sistema escreve depois do código, e o número de dentro deles não é da dotação."""
    for nome in nomes:
        antes, depois = antes.replace(nome, ""), depois.replace(nome, "")
    tinha, tem = juntos(antes), juntos(depois)
    da_compra = {n: q for n, q in (tinha - tem).items() if n in juntos(agora)}          # a compra gravada antes desta regra, com o pedaço que não se lê
    saiu_um = len(list(achar(depois))) < len(list(achar(antes)))
    if (tem if novo is not None else tem - tinha or da_compra) or _no_lugar_do_codigo(antes, depois) or perto(depois) - perto(antes) or parece(depois, saiu_um=saiu_um) - parece(antes, saiu_um=saiu_um):
        raise DotacaoInvalida(NAO_LIDO)


def _no_lugar_do_codigo(antes: str, depois: str) -> bool:
    """Se um código saiu de uma linha, nenhum entrou nela, e ficou ali um número que não estava antes: é o código novo numa escrita que o sistema não lê. Quem só apaga a frase não deixa número."""
    a, b = antes.split("\n"), depois.split("\n")
    for tipo, de, ate, para, fim in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        velho, novo = "\n".join(a[de:ate]), "\n".join(b[para:fim])
        if tipo == "replace" and len(list(achar(novo))) < len(list(achar(velho))) and numeros(novo) - numeros(velho):
            return True
    return False


def da_lei(con: db.Conexao, texto: str) -> dict[str, dict[str, Any]]:
    """{código: a dotação com os nomes que estão na lei do orçamento} de cada código do texto. Lê com a conexão da função, antes da transação da pessoa, que não alcança a lei."""
    return {c: achada for c in codigos(texto) if (achada := _na_lei(con, c))}


def _na_lei(con: db.Conexao, codigo: str) -> dict[str, Any] | None:
    """A do ano mais novo. A fonte é a que a pessoa escreveu ou, sem ela, a da lei. O código sem a unidade recebe a da ação, que na lei é de uma unidade só."""
    dela = ler(codigo)
    if dela is None or dela.outro:
        return None
    completada = None
    if not dela.unidade:
        dona = con.execute("SELECT unidade FROM dotacao_do_orcamento WHERE funcional = %s AND acao = %s ORDER BY ano DESC, ordem LIMIT 1", (f"{dela.funcao}.{dela.subfuncao}.{dela.programa}", dela.acao)).fetchone()
        if dona is None:
            return None
        dela = replace(dela, unidade=dona["unidade"])
        completada = {"codigo": dela.escrito}
    for l in con.execute("SELECT * FROM dotacao_do_orcamento WHERE unidade = %s ORDER BY ano DESC, ordem", (dela.unidade,)).fetchall():
        da_linha = ler(orcamento_da_prefeitura.codigo(l))
        if da_linha.pedacos[:5] == dela.pedacos[:5] and da_linha.natureza[:6] == dela.natureza[:6]:          # a lei vai até o elemento, e a pessoa pode dizer também o subelemento
            return {"codigo": dela.escrito, "acao": l["acao"], "nome_da_acao": orcamento_da_prefeitura.nome_em_portugues(l["nome_da_acao"]),
                    "natureza": orcamento_da_prefeitura.NATUREZAS.get(l["natureza"][:6], l["natureza"]), "fonte": dela.fonte or l["fonte"], "unidade": l["nome_da_unidade"], "ano": l["ano"], "compra": None}
    return completada


def _com_a_unidade(novo: str, agora: str, na_lei: Mapping[str, Mapping[str, Any]]) -> str:
    """O código que a pessoa escreveu sem a unidade, com a que a lei dá para a ação ou, sem a lei, com a da dotação que a compra já tem."""
    lido, de_agora = ler(novo), ler(agora)
    if lido is None or lido.unidade or lido.outro:
        return novo
    return str(na_lei[novo]["codigo"]) if novo in na_lei else replace(lido, unidade=de_agora.unidade if de_agora else "").escrito


def da_correcao(a: db.Conexao, usuario_id: int, processo_id: int, tipo: str, antes: str, depois: str, na_lei: Mapping[str, Mapping[str, Any]]) -> dict[str, Any] | None:
    """Grava a dotação que a pessoa escreveu numa parte. `na_lei` é o que da_lei achou para o texto novo. Volta {"antes", "valor", "velhos", "nomes"}, ou None quando a correção não mexeu nela.
    No registro de preços a dotação só sai no contrato (decreto 846/2023, artigo 18), e o código escrito no edital ou na minuta não é o da compra."""
    dela = historia(a, processo_id)
    agora = codigo_de_agora(dela)
    if tipo in etapas_da_compra.DOCUMENTOS["edital"] and dela and dela[0]["valor"].get("registro_de_precos"):
        return None
    novo = _codigo_novo(agora, antes, depois)
    _conferir_o_que_sobra(agora, antes, depois, novo, {_nomes(d) for d in (*(g["valor"] for g in dela), *na_lei.values())} - {""})
    if novo is None:
        return None
    pela_lei, novo = na_lei.get(novo), _com_a_unidade(novo, agora, na_lei)
    secretaria = a.execute("SELECT s.slug FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE p.id = %s", (processo_id,)).fetchone()["slug"]
    try:
        novo = complemento_do_pedido._codigo_conferido(novo, secretaria)
    except complemento_do_pedido.ComplementoInvalido as erro:
        raise DotacaoInvalida(str(erro)) from None
    valor = next(({**d, "codigo": novo} for g in dela for d in (g["valor"], *g["opcoes"]) if d.get("codigo") and iguais(d["codigo"], novo)), None) or pela_lei or {"codigo": novo}
    complemento_do_pedido._gravar_o_conferido(a, usuario_id, processo_id, [(CHAVE, None, dict(valor))])
    sairam = _sairam(antes, depois)
    return {"antes": agora or next(iter(sairam), ""), "valor": valor, **_velhas(dela, sairam)}


def _velhas(dela: Sequence[Mapping[str, Any]], sairam: Collection[str] = ()) -> dict[str, set[str]]:
    return {"velhos": {str(g["valor"]["codigo"]) for g in dela if g["valor"].get("codigo")} | set(sairam), "nomes": {_nomes(g["valor"]) for g in dela} - {""}}


def _com_a_de_agora(texto: str, valor: Mapping[str, Any], velhos: Collection[str], nomes: Collection[str]) -> str:
    """O texto com o código de agora no lugar dos que a compra já teve, em qualquer escrita e com menos ou mais pedaços. A que já é a de agora vai para a
    forma única, menos quando a pessoa escreveu palavras no meio dela, que ficam. O nome da ação e da despesa, escrito logo depois do código, troca junto."""
    novo = str(valor.get("codigo") or "")
    if not novo:
        return texto
    por_tamanho = lambda uns: sorted(uns, key=len, reverse=True)  # noqa: E731
    marcas = [(m.start(), m.end()) for velho in por_tamanho({v for v in velhos if v != novo and (ler(v) is None or ler(v).texto != v)}) for m in _onde(velho).finditer(texto)]          # o que foi gravado com palavras junto
    for c in achar(texto):
        e_o_de_agora = mesma(c.texto, novo)
        if not c.com_nome if iguais(c.texto, novo) else any(iguais(c.texto, v) or (not e_o_de_agora and mesma(c.texto, v)) for v in velhos):
            marcas.append((c.inicio, c.fim))
    saida, fim = [], 0
    for inicio, ate in sorted(marcas, key=lambda x: (x[0], -x[1])):
        if inicio < fim:
            continue
        nome = next((n for n in por_tamanho(nomes) if texto.startswith(n, ate)), "")
        saida += [texto[fim:inicio], (novo + _nomes(valor)) if nome else novo]
        fim = ate + len(nome)
    return "".join([*saida, texto[fim:]])


def na_parte(parte: Mapping[str, Any], valor: Mapping[str, Any], velhos: Collection[str], nomes: Collection[str]) -> dict[str, Any]:
    """A parte com a dotação de agora no texto e nos quadros. O resto fica como a pessoa escreveu."""
    troca = lambda c: _com_a_de_agora(c, valor, velhos, nomes) if isinstance(c, str) else c  # noqa: E731
    outros = [{**q, "linhas": [[troca(c) for c in linha] for linha in q["linhas"]]} for q in parte["quadros"] if q["titulo"] != previsao_de_recursos.QUADRO_DA_DOTACAO]
    da_dotacao = previsao_de_recursos.quadro_da_dotacao(valor) if parte["titulo"] == previsao_de_recursos.TITULO else []
    return {**parte, "texto": troca(parte["texto"] or ""), "quadros": [*da_dotacao, *outros]}


def na_parte_dela(a: db.Conexao, parte: Mapping[str, Any], processo_id: int, sairam: Collection[str] = ()) -> dict[str, Any]:
    """A parte da requisição que a pessoa já corrigiu à mão, com a dotação que vale agora."""
    dela = historia(a, processo_id)
    return na_parte(parte, dela[0]["valor"], **_velhas(dela, sairam)) if dela else dict(parte)


def nos_outros(a: db.Conexao, usuario_id: int, processo_id: int, compra: Mapping[str, Any], trocada: Mapping[str, Any]) -> None:
    """Os outros documentos que ainda mudam passam a dizer a mesma dotação. O que já foi enviado ou aprovado fica como está, e o Anexo I do edital segue o termo. A requisição é montada de novo
    por contato/requisicao_no_banco.py."""
    for tipo, documento in compra["documentos"].items():
        if tipo == "requisicao" or etapas_da_compra.estado_do_documento(compra, tipo) in ("enviado", "aprovado"):
            continue
        for p in troca_do_dado.partes_de_agora(a, documento["id"]):
            nova = na_parte(p, trocada["valor"], trocada["velhos"], trocada["nomes"])
            if p["estado"] == "pronta" and not anexo_do_termo.e_do_anexo(p["chave"]) and (nova["texto"], nova["quadros"]) != (p["texto"] or "", p["quadros"]):
                troca_do_dado.inserir_parte(a, processo_id, documento["id"], usuario_id, p["por"], nova)


def mudou_mesmo(trocada: Mapping[str, Any]) -> bool:
    """Se a dotação é outra. Só escrever a mesma de outro jeito não derruba a resposta da CCOAF."""
    return not iguais(trocada["antes"], trocada["valor"]["codigo"])


def na_ficha(ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, str]], trocada: Mapping[str, Any], origem: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """A ficha dos documentos passa a dizer a mesma dotação, e o que mudou nela é o que faz a página do edital mostrar o termo que ainda diz a velha."""
    novo, regras = trocada["valor"]["codigo"], dict(ficha.get("regras") or {})
    regras[CHAVE] = {**regras.get(CHAVE, {}), "texto": f"{NOME}: {novo}.", "origem": origem}
    resto = [dict(m) for m in mudou if m["chave"] != CHAVE]
    return {**ficha, "regras": regras}, resto + ([{"chave": CHAVE, "nome": NOME, "antes": trocada["antes"], "agora": novo}] if mudou_mesmo(trocada) else [])


def a_requisicao_diz_outra(a: db.Conexao, processo_id: int, partes: Sequence[Mapping[str, Any]]) -> str:
    """O código escrito na requisição, quando ele não é mais o da compra: ela precisa ser enviada e liberada de novo. Vazio quando os dois dizem o mesmo."""
    agora = codigo_de_agora(historia(a, processo_id))
    escritos = [c for p in partes if p["chave"] in ("dinheiro", "previsao") for c in codigos(p["texto"])]
    return escritos[0] if agora and escritos and not any(iguais(e, agora) for e in escritos) else ""


def motivo_da_volta(de: str, para: str) -> str:
    return VOLTOU.format(f"mudou de {de} para {para}" if de else f"{para} foi escrita")
