"""A conferência do edital e da minuta do contrato, toda por programa: a lei, a cláusula cortada, o que veio de outra compra e o que os dois textos dizem de diferente.

Entrada: as partes escritas ({ordem, chave, titulo, texto, quadros}). A lei: contato/dados/exigencias_no_edital.json diz, para cada exigência, as palavras do texto padrão que respondem
por ela. O programa procura essas palavras no texto como ele está agora, e diz o artigo, a parte e o parágrafo. Palavra que a pessoa apagou deixa a exigência sem lugar.
Saída: as exigências cumpridas e as sem lugar, o que foi tirado, e a lista do que diverge entre o edital e a minuta. Como se prova: tests/test_edital.py
e tests/test_quebras_do_texto.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato import exigencias_da_compra, quebras_do_texto, texto_do_edital
from contato import redator_conferencia as conferencia
from contato.redator_conferencia import simples

LIGACOES = Path(__file__).parent / "dados" / "exigencias_no_edital.json"
DOCUMENTO = {"edital": "edital", "minuta_do_contrato": "contrato"}
_NUM = re.compile(r"(\d{1,3}) ?(?:\([^)]{2,40}\) ?)?(dias uteis|dias|meses|mes|anos?|horas)")
_PCT = re.compile(r"(\d{1,3}(?:,\d+)?) ?%")
_REAIS = re.compile(r"r\$ ?([\d.]+,\d\d)")


@lru_cache(maxsize=1)
def ligacoes() -> dict[str, dict[str, Any]]:
    return json.loads(LIGACOES.read_text(encoding="utf-8")) if LIGACOES.exists() else {}


@lru_cache(maxsize=4)
def exigencias(documento: str) -> tuple[dict[str, Any], ...]:
    todas = [*exigencias_da_compra.carregar(), *exigencias_da_compra.carregar_decisoes()]
    return tuple(e for e in todas if e["documento"] == documento and e["conferencia"] == "texto")


def grupo_da(familia: str) -> str:
    return "obras" if "obras" in familia else "pregao"


def _paragrafos(p: Mapping[str, Any]) -> list[str]:
    linhas = [t for t in (p.get("texto") or "").split("\n\n") if t.strip()]
    return linhas + [" | ".join(str(c) for c in l) for q in p.get("quadros") or [] for l in q["linhas"]]


def _responde(q: Mapping[str, Any], chave: str, texto: str) -> bool:
    if "t" in q:
        return simples(q["t"]) in texto
    return (not q["em"] or chave in q["em"]) and re.search(q["re"], texto) is not None


def conferir_a_lei(tipo: str, familia: str, partes: Sequence[Any], fatos: Mapping[str, bool], natureza: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(cumpridas, com o artigo e o lugar, e as que ficaram sem lugar). A exigência que não vale para esta compra não entra em nenhuma das duas."""
    lidas = [p if isinstance(p, Mapping) else p.dados() | {"quadros": p.quadros} for p in partes]
    textos = [(p, n, t, simples(t)) for p in lidas for n, t in enumerate(_paragrafos(p), 1)]
    fatos = {**fatos, natureza: True, familia: True}
    boas, faltam = [], []
    for e in exigencias(DOCUMENTO[tipo]):
        l = ligacoes().get(e["chave"])
        if l is None or grupo_da(familia) in l.get("fora", {}):
            continue
        valem, se = [q for q in l["palavras"] if texto_do_edital.vale(q["se"], fatos)], l.get("no_pregao") if grupo_da(familia) == "pregao" else None
        if (se is not None and not texto_do_edital.vale(se, fatos)) or (se is None and l["palavras"] and not valem):      # não vale para esta compra, como a regra do consórcio que o termo proibiu
            continue
        item = {"id": e["chave"], "texto": e["exigencia"], "fonte": conferencia.fonte_da_lei(e)}
        achado = next(((p, n, t) for q in valem for p, n, t, s in textos if _responde(q, p["chave"], s)), None)
        if achado:
            p, n, t = achado
            boas.append({**item, "onde": {"ordem": p["ordem"], "titulo": p["titulo"], "paragrafo": n, "trecho": t[:300]}})
        else:
            faltam.append({**item, "falta": "nenhum parágrafo responde por ela"})
    return boas, faltam


def quebras(partes: Sequence[Any]) -> list[dict[str, Any]]:
    """A cláusula que começa por vírgula, o número solto, a frase cortada e a numeração que pula, com a parte e o parágrafo. Documento com alguma está reprovado."""
    sai = []
    for p in (p if isinstance(p, Mapping) else p.dados() | {"quadros": p.quadros} for p in partes):
        textos = [t for t in (p.get("texto") or "").split("\n\n") if t.strip()]
        sai += [{"ordem": p["ordem"], "titulo": p["titulo"], "paragrafo": n, "trecho": textos[n - 1][:300], "porque": porque} for n, porque in quebras_do_texto.achar(textos, com_quadro=bool(p.get("quadros")))]
    return sai


class Origem:
    """Tudo o que os dois textos podem dizer: o termo aprovado, a compra e o texto padrão da secretaria. O texto da compra antiga não é fonte de nada."""

    def __init__(self, termo: Sequence[Mapping[str, Any]], compra: Mapping[str, Any], antigo: str, familia: str, ano: int = 2026):
        do_termo = [t for p in termo for t in (p.get("titulo") or "", *_paragrafos(p))]
        do_padrao = [x.texto for s in texto_do_edital.familia(familia) for x in s.linhas]
        self.fatos = conferencia.Fatos([*do_termo, *do_padrao, json.dumps(compra, ensure_ascii=False, default=str)], ano)
        self.antigo = conferencia.Antigo(antigo)

    def problemas(self, texto: str) -> list[conferencia.Problema]:
        return [p for p in conferencia.problemas(texto, self.fatos, self.antigo) if p.tipo != "forma"]

    def limpar(self, parte: Any, do_padrao: Iterable[str]) -> list[dict[str, str]]:
        """Confere só o que não é texto padrão nem conta do programa, e troca por um campo o número ou o nome que não está no termo nem na compra."""
        if parte.chave in ("capa", "condicoes_de_participacao"):
            return []
        padrao, avisos, novos = set(do_padrao), [], []
        for t in parte.texto.split("\n\n"):
            marca = re.match(r"^\s*(?:\d[\d.]*\s|[a-z]{1,2}\)\s)?", t).group(0)
            corpo = t[len(marca):]
            if t not in padrao and self.problemas(corpo):
                limpo = conferencia.limpar(corpo, self.fatos, self.antigo)
                corpo, trocas = limpo if isinstance(limpo, tuple) else (limpo, [])
                avisos += [{"trecho": str(getattr(x, "trecho", x))[:300], "porque": str(getattr(x, "porque", "não está no termo nem na compra"))[:300]} for x in trocas]
            novos.append(marca + corpo)
        parte.texto = "\n\n".join(novos)
        return avisos


# --- o edital e a minuta dizem a mesma coisa -----------------------------------------------------------------------------------------------------------------
def _de(partes: Sequence[Mapping[str, Any]], *chaves: str) -> list[str]:
    return [simples(t) for p in partes if p["chave"] in chaves for t in (p.get("texto") or "").split("\n\n")]


def fixa_multa(texto: str) -> bool:
    """O parágrafo diz o percentual de uma multa do contrato. O percentual da lei penal não conta."""
    t = simples(texto)
    return "%" in t and re.search(r"multa", t) is not None and not re.search(r"pena -|codigo penal", t)


def o_que_diz(partes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Objeto, prazo, valor, pagamento, garantia, multa e índice, tirados do texto como ele está agora, e não do que o programa quis escrever."""
    sai: dict[str, Any] = {}
    objeto = " ".join(_de(partes, "objeto"))
    if m := re.search(r"(?:proposta mais vantajosa para|tem por objeto|objeto do presente edital e|objeto da licitacao e) (.+?)(?:, conforme|, nas condicoes|\. )", objeto):
        sai["objeto"] = re.sub(r"^(?:a|o|as|os) ", "", m.group(1)).strip()
    corpo = _de(partes, *{p["chave"] for p in partes if not p["chave"].startswith("ata")})
    vigencias = {" ".join(m.groups()) for t in corpo if "vigencia" in t and "contrato" in t and "ata" not in t.split() for m in [re.search(r"vigencia (?:do contrato )?(?:de|e de|sera de) " + _NUM.pattern, t)] if m}
    if vigencias:
        sai["vigência do contrato"] = vigencias
    valores = {m.group(1) for t in corpo if re.search(r"valor (?:total|estimado)", t) for m in [_REAIS.search(t)] if m}
    if valores:
        sai["valor estimado"] = valores
    pagamento = {" ".join(m.groups()) for t in _de(partes, "medicao_e_pagamento") if "pagamento" in t and re.search(r"sera (?:efetuado|realizado|feito)|efetuar", t) for m in _NUM.finditer(t)}
    if pagamento:
        sai["prazo de pagamento"] = pagamento
    entrega = {" ".join(m.groups()) for t in _de(partes, "execucao") if re.search(r"entreg|execu|inicio", t) and re.search(r"prazo|ate", t) for m in _NUM.finditer(t)}
    if entrega:
        sai["prazo de entrega ou de execução"] = entrega
    garantia = " ".join(_de(partes, "garantia_de_execucao", "garantia"))
    if garantia:
        sai["garantia da contratação"] = {"não exigida"} if re.search(r"nao (?:sera|havera|e) ?(?:exig|a exig)", garantia) else set(_PCT.findall(garantia)) or None
    multas = {x for t in _de(partes, "sancoes") if fixa_multa(t) for x in _PCT.findall(t)}
    if multas:
        sai["multa"] = multas
    indices = {m.group(0) for t in corpo if "reajust" in t for m in [re.search(r"\b(?:ipca(?!-)|inpc|igp-?m|incc|sinapi|fgv/dnit)\b", t)] if m}
    if indices:
        sai["índice de reajuste"] = indices
    return {k: v for k, v in sai.items() if v}


def comparar(documentos: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict[str, str]]:
    """O que os dois textos dizem de diferente. O que só um deles diz não é contradição."""
    (a, pa), (b, pb) = documentos.items()
    um, dois = o_que_diz(pa), o_que_diz(pb)

    def escreve(v: Any) -> str:
        return v if isinstance(v, str) else ", ".join(sorted(v))
    return [{"o_que": k, a: escreve(um[k]), b: escreve(dois[k])} for k in um if k in dois and um[k] != dois[k]]
