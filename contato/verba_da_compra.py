"""A verba da compra dentro dos documentos: a marca que fica guardada no texto e o código que aparece no lugar dela (31/12/2026).

Para que serve: a verba (a dotação orçamentária) é o código da lei do orçamento de onde sai o dinheiro. Ela é escolhida num campo só, e a compra aceita mais de uma. Antes, cada documento guardava uma
cópia do código, e a troca num lugar deixava o velho em outro. Agora o texto guardado traz só uma marca, e o código entra na hora de mostrar a página ou de gerar o PDF.
Entrada: o valor gravado do campo (complemento_do_pedido, assunto dotacao): a primeira verba com o código e os nomes que estão na lei, as outras em "outras", ou {"registro_de_precos": true}.
O que acontece:
1- `lista` diz as verbas da compra, uma vez cada uma e na forma única (contato/codigo_da_dotacao.py). O código antigo que ninguém consegue ler fica de fora, e o campo aparece vazio.
2- `guardar` troca o código pela marca antes de o sistema gravar um texto. `mostrar` troca a marca pelo código de agora.
Saída: o texto e os quadros da parte. Este arquivo não abre banco. Quem usa: contato/dotacao_da_compra.py, contato/complemento_do_pedido.py, contato/requisicao_da_compra.py, contato/edital.py,
contato/redator.py e a tela. Como se prova: tests/test_verba_da_compra.py e tests/test_dotacao_da_compra.py.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from contato import codigo_da_dotacao, fonte_do_dinheiro, previsao_de_recursos

COMECO = "[VERBA DA COMPRA"                       # o começo das duas marcas, que contato/compra_em_andamento.py conta
MARCA, FRASE = f"{COMECO}]", f"{COMECO}: a frase inteira]"
SEM_VERBA = "[FALTA: a dotação orçamentária]"
CONFIRMAR = "[FALTA: confirmar a dotação]"
NO_REGISTRO_DE_PRECOS = "A dotação orçamentária será indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18)."
EM_CADA_CONTRATO = "a ser indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18)"
CAMPOS = ("acao", "nome_da_acao", "natureza", "fonte", "unidade", "ano", "compra")
_NOMES = rf"[^\S\n]*\([^()\n]*(?:{'|'.join(map(re.escape, codigo_da_dotacao.NATUREZAS.values()))})\)"          # (Atenção básica, material de consumo), que o sistema escreve depois do código
_M = re.escape(MARCA)
_SEGUIDAS = re.compile(rf"{_M}(?:{_NOMES})?(?:(?:[\s,;]|\be\b|\n-)+{_M}(?:{_NOMES})?)*")


def escrito(verba: Mapping[str, Any]) -> str:
    """O código como ele sai no papel, com a fonte da lista oficial. O ano que uma compra antiga gravou no lugar dela não sai. Ela entra porque, na lei, a mesma ação e a mesma natureza podem ter até dez. Vazio quando não é um código de Contagem que se leia inteiro."""
    codigo = str(verba.get("codigo") or "")
    lido = codigo_da_dotacao.ler(codigo)
    if lido is None or lido.outro or not lido.acao or codigo_da_dotacao.tem_sobra(codigo):
        return ""
    fonte = fonte_do_dinheiro.oficial(verba.get("fonte"))
    return lido.escrito if lido.fonte or not fonte else f"{lido.escrito}{'.' if lido.natureza else ' - Fonte '}{fonte}"


def lista(valor: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """As verbas da compra, na ordem em que a pessoa as escolheu. Vazia no registro de preços e quando o código antigo não se lê."""
    valor, saem = valor or {}, {}
    for v in () if valor.get("registro_de_precos") else (valor, *(valor.get("outras") or ())):
        if codigo := escrito(v):
            lido = codigo_da_dotacao.ler(codigo)
            saem.setdefault(codigo, {"codigo": codigo, **{k: v.get(k) for k in CAMPOS}, "fonte": lido.fonte if lido else ""})
    return list(saem.values())


def valor_de(verbas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """O valor que o campo guarda. A primeira fica solta, no formato que o sistema já lia."""
    primeira, *outras = [dict(v) for v in verbas] or [{"codigo": ""}]
    return {**primeira, **({"outras": outras} if outras else {})}


def codigos(valor: Mapping[str, Any] | None) -> list[str]:
    return [v["codigo"] for v in lista(valor)]


def com_a_fonte(codigo: str, lei: Iterable[str], escolhida: str | None = None) -> tuple[str, str, list[str]]:
    """(o código sem a fonte, a fonte, as que a lei traz para ele). É por aqui que toda fonte entra no campo, venha da busca, do texto de um documento ou de uma compra antiga.
    `escolhida` é a que a pessoa marcou na lista, vazia quando ela não marcou nenhuma. Quando a página não perguntou, vale a regra de contato/fonte_do_dinheiro.py, e a fonte pode ficar vazia. O código que o sistema não lê volta como veio."""
    lido = codigo_da_dotacao.ler(codigo)
    if lido is None or not (sem := escrito({"codigo": replace(lido, fonte="").escrito})):
        return codigo, "", []
    lei = fonte_do_dinheiro.da_lei(sem, lei)
    return sem, fonte_do_dinheiro.oficial(escolhida) or fonte_do_dinheiro.escolher(lido.fonte if escolhida is None else "", lei), lei


def a_conferir(codigo: str, da_lei: Iterable[str]) -> str:
    """O número de oito algarismos escrito ao lado do código, quando a lei não o traz para ele. A página o mostra na lista das fontes, sem o marcar."""
    lido = codigo_da_dotacao.ler(codigo)
    return fonte_do_dinheiro.fora_da_lei(lido.fonte, list(da_lei)) if lido else ""


def inteiro(sem: str, fonte: str) -> str:
    return escrito({"codigo": sem, "fonte": fonte})


def juntas(ditos: list[str]) -> str:
    return " e ".join(x for x in (", ".join(ditos[:-1]), *ditos[-1:]) if x)


# nos documentos a frase da verba termina assim. Na página da compra este pedaço não sai (Ramon, 02/01/2027, ponto 73.10)
A_CONFIRMAR = ", a confirmar pela CCOAF antes da reserva"
SEM_O_SIM = " A secretaria ainda não confirmou."


def com_o_nome(valor: Mapping[str, Any] | None) -> str:
    """Como o histórico diz a verba: o nome que a página do pedido mostra, e o código. O código que a pessoa digitou, sem os nomes da lei, leva o nome do tipo de gasto que está nele."""
    if (valor or {}).get("registro_de_precos"):
        return "registro de preços"
    return juntas([", ".join(x for x in (nome(v) or codigo_da_dotacao.NATUREZAS.get(codigo_da_dotacao.ler(v["codigo"]).natureza, "").capitalize(), v["codigo"]) if x) for v in lista(valor)])


def nome(v: Mapping[str, Any]) -> str:
    """O nome da ação e o do tipo de gasto, como no quadro da página do pedido. Vazio quando a verba não traz nenhum."""
    return ". ".join(p[:1].upper() + p[1:] for p in (str(v.get("nome_da_acao") or ""), str(v.get("natureza") or "")) if p)


def em_linha(valor: Mapping[str, Any] | None) -> str:
    """O que entra no lugar da marca no meio de uma frase."""
    return EM_CADA_CONTRATO if (valor or {}).get("registro_de_precos") else juntas(codigos(valor)) or SEM_VERBA


def frase(valor: Mapping[str, Any] | None, confirmado: bool = True) -> str:
    """A frase pronta para o documento, com o nome da ação e da despesa de cada verba."""
    if (valor or {}).get("registro_de_precos"):
        return NO_REGISTRO_DE_PRECOS
    ditas = [v["codigo"] + (f" ({', '.join(nomes)})" if (nomes := [str(n) for n in (v.get("nome_da_acao"), v.get("natureza")) if n]) else "") for v in lista(valor)]
    if not ditas:
        return f"A despesa ainda não tem dotação: {SEM_VERBA}."
    varias = len(ditas) > 1
    if confirmado:
        return f"{'As dotações indicadas para a despesa são' if varias else 'A dotação indicada para a despesa é a'} {juntas(ditas)}{A_CONFIRMAR}."
    return f"{'As dotações sugeridas' if varias else 'A dotação sugerida'} pelo sistema para a despesa {'são' if varias else 'é a'} {juntas(ditas)}.{SEM_O_SIM}"


def _exatos(valor: Mapping[str, Any]) -> list[tuple[str, str]]:
    """O que `mostrar` escreve para este valor, e a marca de cada um, do mais comprido ao mais curto."""
    ditos = [(f"{frase(valor, False)} {CONFIRMAR}", FRASE), (frase(valor), FRASE), (frase(valor, False), FRASE), (em_linha(valor), MARCA)]
    return sorted(ditos, key=lambda d: -len(d[0]))


def marcar(texto: str, valores: Iterable[Mapping[str, Any]]) -> str:
    """O texto com a marca no lugar do que o sistema escreveu para cada um destes valores, letra por letra. É o avesso exato de `mostrar`."""
    for valor in ({}, *valores):
        for dito, marca in _exatos(valor):
            texto = re.sub(rf"(?<![\d.]){re.escape(dito)}(?!\d|\.\d)", lambda _m, marca=marca: marca, texto) if dito[:1].isdigit() else texto.replace(dito, marca)
    return texto.replace(NO_REGISTRO_DE_PRECOS, FRASE)


def os_codigos(texto: str) -> list[codigo_da_dotacao.Codigo]:
    """Os códigos de verba escritos num texto. O número da unidade solto e o código de fora de Contagem não contam."""
    return [c for c in codigo_da_dotacao.achar(texto) if c.acao]


def sem_os_codigos(texto: str) -> str:
    """O texto com a marca no lugar de cada código. As marcas seguidas viram uma só, porque a marca já traz todas as verbas."""
    saida, fim = [], 0
    for c in os_codigos(texto):
        saida += [texto[fim:c.inicio], MARCA]
        fim = c.fim
    return _SEGUIDAS.sub(MARCA, "".join([*saida, texto[fim:]]))


def guardar(texto: str, valores: Iterable[Mapping[str, Any]]) -> str:
    """O texto que o sistema grava: nenhum código fica nele, venha do redator, do termo copiado para o edital ou de um documento antigo."""
    return sem_os_codigos(marcar(texto, valores))


def mostrar(texto: str, um: Mapping[str, Any] | None) -> str:
    """O texto como a página e o PDF mostram. `um` é o que está gravado no campo: {"valor", "confirmado"}, ou None na compra em que ninguém abriu o campo ainda.
    O documento gravado antes de a marca existir ainda traz o código no texto, e ele também sai com a verba de agora."""
    valor, confirmado = (um["valor"], um["confirmado"]) if um else ({}, True)
    escolhida = bool(lista(valor) or valor.get("registro_de_precos"))
    texto = sem_os_codigos(texto) if escolhida else texto          # com o campo vazio, o código escrito num documento antigo continua à vista
    falta = "" if confirmado or not escolhida else f" {CONFIRMAR}"
    return texto.replace(FRASE, frase(valor, confirmado) + falta).replace(MARCA, em_linha(valor))


def _nas_celulas(parte: Mapping[str, Any], troca: Any) -> dict[str, Any]:
    quadros = [{**q, "linhas": [[troca(c) if isinstance(c, str) else c for c in linha] for linha in q["linhas"]]} for q in parte.get("quadros") or []
               if (parte.get("titulo"), q["titulo"]) != (previsao_de_recursos.TITULO, previsao_de_recursos.QUADRO_DA_DOTACAO)]          # a requisição antiga guardava a tabela
    return {**parte, "texto": troca(parte["texto"]) if parte.get("texto") else parte.get("texto"), "quadros": quadros}


def parte_para_guardar(parte: Mapping[str, Any], valores: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    valores = list(valores)
    return _nas_celulas(parte, lambda t: guardar(t, valores))


def tem(parte: Mapping[str, Any]) -> bool:
    """Se esta parte diz a verba da compra."""
    textos = [parte.get("texto") or "", *(c for q in parte.get("quadros") or [] for l in q["linhas"] for c in l if isinstance(c, str))]
    return any(COMECO in t or os_codigos(t) for t in textos)


def parte_na_tela(parte: Mapping[str, Any], um: Mapping[str, Any] | None) -> dict[str, Any]:
    """A parte como sai na página e no PDF. A tabela da dotação da Previsão de Recursos nunca fica guardada: ela é montada aqui."""
    nova = _nas_celulas(parte, lambda t: mostrar(t, um))
    if parte.get("titulo") == previsao_de_recursos.TITULO and parte.get("texto"):
        nova["quadros"] = [*previsao_de_recursos.quadro_da_dotacao(lista(um["valor"]) if um else []), *nova["quadros"]]
    return {**nova, "diz_a_verba": tem(parte)}
