"""A conferência do edital e da minuta do contrato, toda por programa: a lei, a cláusula cortada, o que veio de outra compra e o que os dois textos dizem de diferente.

Entrada: as partes escritas ({ordem, chave, titulo, texto, quadros}). A lei: contato/dados/exigencias_no_edital.json diz, para cada exigência, as palavras do texto padrão que respondem
por ela. O programa procura essas palavras no texto como ele está agora, e diz o artigo, a parte e o parágrafo. Palavra que a pessoa apagou deixa a exigência sem lugar.
Saída: as exigências cumpridas e as sem lugar, o que foi tirado, e a lista do que diverge entre o termo aprovado, o edital e a minuta, campo por campo. Como se prova: tests/test_edital.py
e tests/test_quebras_do_texto.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato import anexo_do_termo as anexo
from contato import (
    exigencias_da_compra,
    ficha_do_termo,
    leitura_do_termo,
    quebras_do_texto,
    redator_ficha,
    texto_do_edital,
)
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
    das_sancoes = leitura_do_termo.paragrafos([p for p in partes if p["chave"] == "sancoes"])
    multas = {x for n in ficha_do_termo.multas(das_sancoes) for x in _PCT.findall(simples(das_sancoes[n - 1].texto))}
    if multas:
        sai["multa"] = multas
    indices = {m.group(0) for t in corpo if "reajust" in t for m in [re.search(r"\b(?:ipca(?!-)|inpc|igp-?m|incc|sinapi|fgv/dnit)\b", t)] if m}
    if indices:
        sai["índice de reajuste"] = indices
    tudo = [t for t in corpo if t]
    linhas = {simples(str(q["titulo"])): q["linhas"] for p in partes for q in p.get("quadros") or [] if q.get("cabeca") and q["cabeca"][0] == "Item"}
    if linhas:
        sai["quantidade de cada item"] = {f"item {l[0]}: {simples(str(l[2]))}" for ls in linhas.values() for l in ls}
    sai["critério de julgamento"] = {m.group(1) for t in tudo for m in re.finditer(r"menor preco (global|por item|por lote)", t)}
    ditas = " ".join(_de(partes, "condicoes_de_participacao")) + " ".join(simples(str(l[-1])) for k, ls in linhas.items() if "participacao" in k for l in ls)
    sai["participação da micro empresa"] = {nome for nome, padrao in (("cota", r"fica reservada a microempresas|com cota de"), ("exclusivo", r"somente poderao participar microempresas|so micro e pequena empresa"),
                                                                   ("ampla", r"a participacao e ampla|\bampla(?!, com cota)(?! participacao)")) if re.search(padrao, ditas)}
    if any("contrat" in t for t in tudo):
        sai["prorrogação do contrato"] = "prorrogável" if any(re.search(r"contrato podera ser prorrogado sucessivamente|prorrogad\w+[^.]{0,200}art\. ?107", t) for t in tudo) else ""
    marcos = {_marco(t) for t in _de(partes, "medicao_e_pagamento") if "pagamento" in t and re.search(r"sera (?:efetuado|realizado|feito)|efetuar", t) and _NUM.search(t)} - {""}
    if len(marcos) == 1:
        sai["de onde conta o prazo do pagamento"] = marcos
    if any(re.search(r"apresentara a amostra|amostra \| exigida", t) for t in [*tudo, *(simples(" | ".join(map(str, l))) for p in partes for q in p.get("quadros") or [] for l in q["linhas"])]):
        sai["amostra"] = "exigida"
    for papel in ("gestor", "fiscal"):
        if m := next((m for t in tudo if (m := re.search(rf"{papel} do contrato: (.+?)\.?$", t))), None):
            sai[f"{papel} do contrato"] = m.group(1)
    for nome, chave in (("prazo do recebimento definitivo", "definitivo"), ("prazo da troca do item recusado", "troca")):
        if prazos := {f"{int(m.group(1))} {m.group(2)}" for t in _de(partes, "medicao_e_pagamento", "execucao") if "garantia" not in t for m in re.finditer(redator_ficha.PRAZOS[chave], t)}:
            sai[nome] = prazos
    return {k: v for k, v in sai.items() if v}


def _marco(frase: str) -> str:
    """De onde o prazo conta, lido depois do número: a nota fiscal, o recebimento ou a execução."""
    frase = frase[n.end():] if (n := _NUM.search(frase)) else frase
    m = re.search(r"(?:contad\w+|a contar|a partir|apos|depois)([^.;]{0,90})", frase)
    achados = [(m.group(1).find(x), nome) for nome, xs in (("nota fiscal", ("nota", "documentos fisca", "fatura")), ("recebimento", ("receb", "atest")), ("execução", ("execu", "entrega", "prestacao"))) for x in xs if x in m.group(1)] if m else []
    return min(achados)[1] if achados else ""


OBRIGA = {"edital": ("objeto", "quantidade de cada item", "critério de julgamento", "participação da micro empresa", "garantia da contratação", "amostra", "documentos da proposta"),
          "minuta_do_contrato": ("objeto", "vigência do contrato", "garantia da contratação", "multa", "gestor do contrato", "fiscal do contrato", "prorrogação do contrato")}


def o_que_o_termo_diz(ficha: Mapping[str, Any], leitura: Any) -> dict[str, Any]:
    """Os mesmos campos de o_que_diz, tirados da ficha do termo aprovado. O que o termo não diz não entra, e não se cobra dos outros dois."""
    r, d = ficha["regras"], ficha["decide"]
    alvo = re.search(r"global|grupo|lote|item|itens|unitario", simples(d.get("julgamento") or ""))
    paga, vigencia = simples(r.get("pagamento", {}).get("valor", "")), _NUM.search(simples(r.get("vigencia", {}).get("valor", "")))
    prazo = _NUM.search(paga)
    multa = [set(_PCT.findall(simples(x["texto"]))) for k, x in r.items() if k.startswith("multa_")]
    return {k: v for k, v in {
        "objeto": simples(d.get("objeto") or ""), "critério de julgamento": {"global": "global", "grupo": "global", "lote": "por lote"}.get(alvo.group(0), "por item") if alvo else "",
        "participação da micro empresa": r.get("participacao", {}).get("valor", ""), "vigência do contrato": " ".join(vigencia.groups()) if vigencia else "",
        "prorrogação do contrato": "prorrogável" if "prorrogacao" in r and "instrumento" not in r else "", "prazo de pagamento": " ".join(prazo.groups()) if prazo else "",
        "de onde conta o prazo do pagamento": _marco(paga), "garantia da contratação": r.get("garantia_da_contratacao", {}).get("valor", "").rstrip("%") or ("" if leitura.fatos.get("garantia_exigida") else "não exigida"), "amostra": "exigida" if d["amostra"]["exige"] else "",
        "multa": set().union(*multa) if multa else "", "índice de reajuste": simples(r.get("reajuste", {}).get("valor", "")), "gestor do contrato": simples(r.get("gestor", {}).get("texto", "")),
        "fiscal do contrato": simples(r.get("fiscal", {}).get("texto", "")), "documentos da proposta": [p.texto for p in leitura.paragrafos if p.n in set(leitura.blocos.get("documentos_da_proposta") or [])]}.items() if v}


def _bate(campo: str, termo: Any, outro: Any) -> bool:
    if campo == "objeto":
        a, b = (set(re.findall(r"[a-z]{4,}", x)) for x in (termo, outro))
        return len(a.intersection(b)) >= 0.7 * min(len(a), len(b))
    if campo == "participação da micro empresa":
        return termo in outro
    if campo == "multa":                                       # o piso e o teto da lei (art. 156, § 3º) podem aparecer além dos percentuais do termo
        return termo <= outro | {"0,5", "30"} and outro <= termo | {"0,5", "30"}
    return outro == {termo} if isinstance(outro, set) else outro.rstrip(". ") == termo.rstrip(". ")


def quantidade_fora_do_termo(itens: Sequence[Mapping[str, Any]], termo: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """A quantidade do pedido que o termo não traz, e o nome do item cortado no meio de uma palavra."""
    texto = simples(" ".join(x for p in termo for x in _paragrafos(p)))
    numeros = {re.sub(r"^0+(?=\d)", "", n.replace(".", "")) for n in re.findall(r"\d+(?:\.\d{3})*", texto)}
    palavras, sai = set(re.findall(r"[a-z]{3,}", texto)), []
    for i in itens:
        q = str(i.get("quantidade") if i.get("quantidade") is not None else "").partition(".")[0]
        unidade_inteira = simples(str(i.get("unidade") or "unidade"))
        unidade = re.escape(unidade_inteira[:5])
        maior = max((int(n.replace(".", "")) for n in re.findall(rf"\b(\d+(?:\.\d{{3}})*) (?:\([^)]*\) )?(?:pacotes|unidades|pecas|{unidade})", texto)), default=0)
        gente_vezes_mes = q.isdigit() and re.search(r"mes|hora|diaria", unidade_inteira) and any(int(n) > 1 and int(q) % int(n) == 0 and str(int(q) // int(n)) in numeros for n in numeros if len(n) < 5)
        if texto and q and (q not in numeros and not gente_vezes_mes or (q == "1" and not re.search(rf"\b0?1 (?:\(uma?\) )?{unidade}", texto)) or (q == "1" and maior > 1)):
            sai.append({"o_que": f"a quantidade do item {i['numero']}", "pedido": f"{q} {i.get('unidade') or 'unidade'}", "termo": f"{maior} como a maior quantidade" if maior else "outra quantidade"})
        nome = simples(str(i.get("texto") or ""))
        fim = re.search(r"([a-z]{3,})$", nome)
        if texto and len(nome) >= 120 and fim and fim.group(1) not in palavras and any(p.startswith(fim.group(1)) for p in palavras):
            sai.append({"o_que": f"o nome do item {i['numero']}", "pedido": f"“{str(i['texto'])[-60:]}”, cortado no meio da palavra", "termo": "o nome inteiro"})
    return sai


LUGARES = (          # de trás para frente: o campo da ficha, o nome dele, a parte do edital e a parte do contrato em que ele tem de aparecer. Tudo aparece também no Anexo I, que é o termo inteiro
    ("valor_estimado", "o valor estimado", "capa", "preco"), ("data_base", "a data do orçamento estimado", "", "reajuste"), ("impedimento", "o prazo do impedimento de licitar", "sancoes", "sancoes"),
    ("inidoneidade", "o prazo da declaração de inidoneidade", "sancoes", "sancoes"), ("gestor", "o gestor do contrato", "gestao_e_fiscalizacao", "gestao_e_fiscalizacao"),
    ("fiscal", "o fiscal do contrato", "gestao_e_fiscalizacao", "gestao_e_fiscalizacao"), ("pagamento", "o prazo do pagamento", "medicao_e_pagamento", "medicao_e_pagamento"),
    ("medicao", "a conta do pagamento", "medicao_e_pagamento", "medicao_e_pagamento"), ("prazo", "o prazo da entrega", "execucao", "execucao"), ("vigencia", "a vigência do contrato", "", "vigencia"),
    ("repactuacao", "a repactuação da mão de obra", "termo_de_contrato", "reajuste"), ("participantes", "os órgãos que compram", "capa", "ata"))


def fora_do_lugar(ficha: Mapping[str, Any], tipo: str, partes: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Cada campo da ficha procurado, por valor, no lugar em que ele tem de aparecer. O que falta ou veio diferente reprova."""
    sai = []
    for campo, nome, do_edital, do_contrato in LUGARES:
        onde = do_edital if tipo == "edital" else do_contrato
        regra = ficha["regras"].get(campo) or {}
        valores = ficha.get("participantes") or [] if campo == "participantes" else ["repactuad"] if campo == "repactuacao" and regra else [x for x in (regra.get("texto") or "").split("; ") if x]
        if campo == "data_base" and valores:
            d, m, a = valores[0].split("/")
            valores = [f"{int(d)} de {_MESES[int(m) - 1]} de {a}"]
        texto = [simples(t) for p in partes if onde and str(p["chave"]).startswith(onde) for t in _paragrafos(p)]
        if texto:
            corrido = re.sub(r"\s+", " ", " ".join(texto))
            sai += [{"o_que": nome, "termo": v[:200], tipo: "outro valor ou nada sobre isso"} for v in valores if re.sub(r"\s+", " ", simples(v)).rstrip(" .") not in corrido]
    return sai


_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")


def comparar_os_tres(ficha: Mapping[str, Any], tipo: str, partes: Sequence[Any], outro: Sequence[Mapping[str, Any]], itens: Sequence[Mapping[str, Any]], termo: Sequence[Mapping[str, Any]], leitura: Any) -> list[dict[str, str]]:
    """O termo aprovado contra este documento, o termo contra o outro, e um contra o outro. Uma lista vazia é a aprovação, e cada divergência traz o que cada texto diz."""
    estas = [p if isinstance(p, Mapping) else p.dados() | {"quadros": p.quadros} for p in partes]
    um_do_outro = {"edital": "minuta_do_contrato", "minuta_do_contrato": "edital"}[tipo]
    do_termo, sai = o_que_o_termo_diz(ficha, leitura), quantidade_fora_do_termo(itens, termo)
    sai += anexo.conferir(estas, termo, tipo == "edital")
    for nome, textos in ((tipo, estas), (um_do_outro, list(outro))):
        if not textos:
            continue
        sai += fora_do_lugar(ficha, nome, [p for p in textos if not str(p["chave"]).startswith(anexo.PREFIXO)])
        diz, corrido = o_que_diz([p for p in textos if not str(p["chave"]).startswith(anexo.PREFIXO)]), simples(" ".join(t for p in textos for t in _paragrafos(p)))
        so_ata = nome == "minuta_do_contrato" and all(str(p["chave"]).startswith("ata") for p in textos)
        for campo, certo in do_termo.items():
            if campo == "documentos da proposta":
                faltam = [t for t in certo if simples(t)[:60].rstrip(" :;.") not in corrido] if nome == "edital" else []
                if faltam:
                    sai.append({"o_que": campo, "termo": faltam[0][:300], nome: "nada sobre isso"})
            elif campo not in diz:
                if campo in OBRIGA[nome] and not so_ata:
                    sai.append({"o_que": campo, "termo": _escreve(certo), nome: "nada sobre isso"})
            elif not _bate(campo, certo, diz[campo]) and not so_ata:
                sai.append({"o_que": campo, "termo": _escreve(certo), nome: _escreve(diz[campo])})
        if len(diz.get("critério de julgamento") or ()) > 1:
            sai.append({"o_que": "critério de julgamento", nome: f"mais de um: {_escreve(diz['critério de julgamento'])}"})
    if outro:
        sai += [d for d in comparar({t: [p for p in x if not str(p["chave"]).startswith(anexo.PREFIXO)] for t, x in ((tipo, estas), (um_do_outro, outro))}) if d["o_que"] not in {x["o_que"] for x in sai}]
    return sai


def comparar(documentos: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict[str, str]]:
    """O que os dois textos dizem de diferente. O que só um deles diz não é contradição."""
    (a, pa), (b, pb) = documentos.items()
    um, dois = o_que_diz(pa), o_que_diz(pb)
    return [{"o_que": k, a: _escreve(um[k]), b: _escreve(dois[k])} for k in um if k in dois and not (um[k] == dois[k] or k == "multa" and _bate(k, um[k], dois[k]))]


def _escreve(v: Any) -> str:
    return v if isinstance(v, str) else ", ".join(sorted(v))
