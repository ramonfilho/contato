"""A ficha da compra tirada do termo de referência aprovado: o termo manda, e o edital e a minuta leem dela.

É a mesma ficha de contato/redator_ficha.py, com o mesmo formato: "regras" ({chave: {"texto", "origem", "valor"}}) e "decide" (objeto, julgamento e amostra). O redator preenche a ficha para
escrever o termo. Aqui ela sai do texto que a secretaria aprovou, porque a pessoa pode ter mudado uma frase, e a compra antiga não tem ficha guardada.
Entrada: a leitura do termo (contato/leitura_do_termo.py) e a compra. O que acontece: cada assunto tem uma pergunta e uma resposta só, achada pelas palavras, com a parte do termo de onde saiu.
Saída: a ficha. O que o termo não diz fica de fora dela. Quem usa: contato/edital.py e contato/edital_conferencia.py. Como se prova: tests/test_ficha_do_termo.py.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from contato import redator_ficha
from contato.redator_conferencia import simples

_N = r"\d{1,3}\s*(?:\([^)]{2,60}\)\s*)?(?:dias?(?:\s+(?:[uú]teis|corridos))?|horas?|meses|m[eê]s|anos?)"
_PAGA = re.compile(rf"(?i)pagamento[^.;]{{0,170}}?(?:em at[eé]|no prazo (?:m[aá]ximo )?de(?: at[eé])?|prazo de(?: at[eé])?)\s+({_N},?\s*(?:contad\w+\s+(?:a partir\s+)?d[aeo]s?|ap[oó]s|a partir d[aeo]s?|depois d[aeo]s?)\s+[^.;,]{{4,110}})")
_AMOSTRA = re.compile(rf"(?i)amostra[^.;]{{0,160}}?((?:em at[eé]|no prazo de(?: at[eé])?)\s+{_N}[^.;,]{{0,80}}(?:,\s*n[ao]s?\s+[A-ZÀ-Ý][^.;,]{{4,90}})?)")
_NOME = r"(?:[A-ZÀ-Ý][\wÀ-ÿ']+)(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ý][\wÀ-ÿ']+)+"
_NOMEADO = re.compile(rf"({_NOME})\s*[,–-]?\s*(?i:matr[ií]cula)\s*(?:n[°ºo.]*)?\s*([\d.]+(?:\s*-\s*\d)?)\.?\s*(\([^()]{{3,30}}\))?")
_ANOS = r"(\d{1,2}\s*(?:\([^)]{2,20}\)\s*)?anos?)"
_IMPEDIMENTO = re.compile(rf"(?i)prazo d[eo] impedimento de licitar[^.;]{{0,60}}?{_ANOS}|impedimento de licitar e contratar[^.;]{{0,60}}?prazo de {_ANOS}")
_INIDONEIDADE = re.compile(rf"(?i)prazo da declara[cç][aã]o de inidoneidade[^.;]{{0,60}}?{_ANOS}|declara[cç][aã]o de inidoneidade[^.;]{{0,60}}?prazo de {_ANOS}")
_TOTAL = re.compile(r"(?i)(?:custo|valor)\s+(?:(?:total|global|m[aá]ximo)\s+)?(?:estimado|total)[^$;]{0,110}?R\$\s*([\d.]+,\d\d)")
_DATA_BASE = re.compile(r"(?i)(?:data[- ]base|or[cç]amento estimado|pesquisa de pre[cç]os)[^.;]{0,140}?(\d{2}/\d{2}/\d{4})")
_REGIME = re.compile(r"(?i)regime de execu[cç][aã]o[^.;]{0,90}?(empreitada por pre[cç]o (?:unit[aá]rio|global)|empreitada integral|contrata[cç][aã]o por tarefa|fornecimento e presta[cç][aã]o de servi[cç]o associado)")
_PAPEL = r"certificad|laudo|ficha|catalogo|portfolio|folder|prospecto|registro|declarac|planilha|documentos|manual"
_COM_A_PROPOSTA = re.compile(r"(?:junt[oa]\w*|acompanha\w*|anex\w+)\s+(?:com\s+|a\s+|d[aeo]s?\s+)*(?:\w+\s+)?proposta|proposta[^.;:]{0,50}\b(?:acompanhada|instruida|vir com|contera?|trara)\b|com a proposta,? (?:a |o )?(?:licitante|empresa|fornecedor|proponente)")
SECRETARIAS = {"seduc": "Secretaria Municipal de Educação", "saude": "Secretaria Municipal de Saúde", "sms": "Secretaria Municipal de Saúde", "sead": "Secretaria Municipal de Administração",
               "defesa social": "Secretaria Municipal de Defesa Social", "semds": "Secretaria Municipal de Desenvolvimento Social", "sefaz": "Secretaria Municipal de Fazenda", "obras": "Secretaria Municipal de Obras e Serviços Urbanos",
               "semobs": "Secretaria Municipal de Obras e Serviços Urbanos", "transcon": "Autarquia Municipal de Trânsito e Transportes de Contagem (Transcon)", "funec": "Fundação de Ensino de Contagem (Funec)"}
ENTIDADES = {"transcon": "Autarquia Municipal de Trânsito e Transportes de Contagem (Transcon)", "funec": "Fundação de Ensino de Contagem (Funec)", "famuc": "Fundação de Assistência Médica e de Urgência de Contagem (Famuc)"}


def frases(ps: Sequence[Any], fora: Sequence[str] = ()) -> Iterator[tuple[Any, str, str]]:
    for p in ps:
        if p.chave not in fora:
            for f in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ý])", p.texto):
                yield p, f, simples(f)


def participacao(ps: Sequence[Any]) -> tuple[str, float, Any] | None:
    """(exclusivo, cota ou ampla, a parte reservada, o parágrafo), quando o termo decide. "Serão definidos no edital" não decide nada."""
    sim: dict[str, tuple[str, float, Any]] = {}
    nao = None
    for p, _, s in frases(ps, ("sancoes", "obrigacoes")):
        cota = re.search(r"\bcotas?\b", s)
        so_micro = re.search(r"(?:participacao|licitacao|item|itens|disputa)[^.;]{0,60}exclusiv\w+[^.;]{0,60}(?:micro|\bme\b)|exclusiv\w+ (?:de|para|a) (?:as )?(?:micro|me\b)", s)
        if not (cota or so_micro) or re.search(r"definid\w+ no edital|nao havendo|nao haver|se a mesma|sera dada a prioridade", s):
            continue
        if re.search(r"nao (?:se aplica|sera|havera|se adota|se mostra|cabe|ha)\b|\bafast\w+|inaplicav\w+|\bsem (?:reserva|cota)|ultrapassa o limite|supera o limite", s):
            nao = nao or ("ampla", 0.0, p)
        elif cota and re.search(r"reserva|reservad", s):
            pct = re.search(r"(\d{1,2}(?:,\d+)?) ?%", s)
            if "cota" not in sim or pct:
                sim["cota"] = ("cota", float(pct.group(1).replace(",", ".")) / 100 if pct else 0.25, p)
        elif so_micro and re.search(r"\b(?:sera|serao|e|sao|fica\w*|aplica-se|somente|havera)\b", s):
            sim.setdefault("exclusivo", ("exclusivo", 0.0, p))
    return sim.get("cota") or sim.get("exclusivo") or nao


def multas(ps: Sequence[Any]) -> list[int]:
    """Os parágrafos que fixam multa, com a frase que abre a lista deles. Na lista, a palavra "multa" só está na frase de cima."""
    sai: list[int] = []
    abre, secao = None, None
    for p in ps:
        s = simples(p.texto)
        if p.chave != secao:
            secao, abre = p.chave, None
        sancao = "sanc" in p.chave or re.search(r"sanc|penalid", simples(p.titulo)) is not None
        if re.search(r"\bmultas?\b", s) and (p.texto.rstrip().endswith(":") or (len(s) < 60 and "%" not in s)):
            abre = p
            continue
        if "§" in p.texto or not re.search(r"\d ?%", s) or re.search(r"cumulad|art\. ?125|clausula penal|detentor|empate|\bpena\b", s):
            continue
        if not (re.search(r"\bmulta\b", s) or (sancao and re.search(r"inexecuc|atraso|parcela|valor (?:total )?do contrato", s))):
            continue
        if abre is not None and abre.n not in sai and abre.texto.rstrip().endswith(":"):
            sai.append(abre.n)
        sai.append(p.n)
    return sorted(sai)


def documentos_da_proposta(ps: Sequence[Any], com_a_lista: Any) -> list[int]:
    fora = ("obrigacoes", "obrigacoes_da_contratada", "obrigacoes_do_contratante", "sancoes", "execucao", "gestao_e_fiscalizacao", "medicao_e_pagamento", "condicoes_gerais")
    ns = []
    for p in ps:
        s = simples(p.texto)
        if p.chave not in fora and _COM_A_PROPOSTA.search(s) and re.search(_PAPEL, s) and re.search(r"dever|sera|apresent|envi|exig", s) and not re.search(r"nao (?:sera|se) exig", s):
            ns.append(p.n)
    return com_a_lista(ps, ns) if ns else []


def subcontratacao(ps: Sequence[Any]) -> tuple[str, list[int]] | None:
    """(vedada ou permitida, a frase inteira que responde). A colagem de itens de lista não responde: vale o texto padrão, com a resposta."""
    for p in ps:
        s = simples(p.texto)
        if "subcontrat" not in s or "obrigac" in p.chave or "sanc" in p.chave:
            continue
        veda = re.search(r"vedad\w+[^.]{0,60}subcontrat|subcontrat[^.]{0,80}(?:vedad|nao (?:sera |e )?(?:admit|permit|aceit)|nao podera)|nao (?:sera |e |se )?(?:admit|permit|aceit)\w*[^.]{0,40}subcontrat|nao podera[^.]{0,40}subcontrat", s)
        pode = re.search(r"subcontrat[^.]{0,90}(?:admitid|permitid|autorizad|podera)|(?:admitid|permitid|podera)[^.]{0,60}subcontrat", s)
        if veda or pode:
            inteira = p.nivel != 9 and p.texto.rstrip(" ;").endswith(".") and len(s) > 40 and not re.search(r"motivos|abaixo", s)
            return "vedada" if veda else "permitida", [p.n] if inteira else []
    abre = next((p for p in ps if re.search(r"vedad\w+ a contratad[ao]\W*$", simples(p.texto))), None)
    return ("vedada", []) if abre and any("subcontrat" in simples(p.texto) for p in ps[abre.n:abre.n + 12]) else None


def _papel(texto: str) -> str:
    m = re.search(r"\b(suplente|gestao|gestora?|fiscaliza\w*|fiscal|fiscais)\b", simples(texto))
    return "" if not m or m.group(1) == "suplente" else "gestor" if m.group(1).startswith("gest") else "fiscal"


def servidores(ps: Sequence[Any], papel: str) -> str:
    """Os titulares que o termo nomeia, com a matrícula e, quando há mais de um, o órgão de cada um. O papel é o da primeira palavra do parágrafo."""
    achados = []
    for p in ps:
        if ("gest" in p.chave or "fiscal" in p.chave) and "ata" not in p.chave.split("_") and _papel(p.texto) == papel:
            for trecho in re.split(r"(?i)\bsuplentes?\b", p.texto)[:1]:
                achados += [(m.group(1), re.sub(r"\s", "", m.group(2)).rstrip("."), m.group(3) or "") for m in _NOMEADO.finditer(trecho)]
    return "; ".join(f"{n}, matrícula {mat}{' ' + o if o else ''}" for n, mat, o in dict.fromkeys(achados))


def orgaos(ps: Sequence[Any]) -> list[str]:
    """Os órgãos que compram junto: os que têm gestor ou fiscal próprio no termo, e as entidades que o objeto ou a execução nomeia."""
    sai = []
    for p in ps:
        if "gest" in p.chave and (m := re.search(r"\(([^()]{3,30})\)\W*$", p.texto)) and (nome := SECRETARIAS.get(simples(m.group(1)).strip(" ."))):
            sai.append(nome)
    sai += [nome for sigla, nome in ENTIDADES.items() if any(re.search(rf"\b{sigla}\b", simples(p.texto)) for p in ps if p.chave in ("objeto", "gestao_e_fiscalizacao", "execucao"))]
    return list(dict.fromkeys(sai))


def _tamanho(prazo: str) -> float:
    """O prazo em dias corridos, para dizer qual é o maior."""
    m = re.match(r"(\d+) (dias? uteis|dias?|horas?|mes|meses|anos?)", prazo)
    return float(m.group(1)) * {"dias uteis": 1.45, "dia util": 1.45, "hora": 1 / 24, "horas": 1 / 24, "mes": 30, "meses": 30, "ano": 365, "anos": 365}.get(m.group(2), 1.0) if m else 0.0


def contradicoes(ps: Sequence[Any]) -> list[tuple[str, list[str], str]]:
    """(a obrigação, as respostas diferentes, onde estão): o termo aprovado que dá dois prazos para a mesma coisa."""
    juntos: dict[str, dict[str, Any]] = {"a troca do item recusado": {}, "o aviso de atraso na entrega": {}, "a forma da entrega": {}}
    for p, _, s in frases(ps, ("sancoes", "justificativa", "solucao")):
        if "garantia" not in s and (m := re.search(redator_ficha.PRAZOS["troca"], s)):
            juntos["a troca do item recusado"].setdefault(f"{int(m.group(1))} {m.group(2)}", p)
        if re.search(r"comunic|avis", s) and re.search(r"atraso|entrega na data|impossibilit|nao seja possivel", s) and (m := re.search(_N, s)):
            juntos["o aviso de atraso na entrega"].setdefault(re.sub(r"\([^)]*\)\s*", "", m.group(0)).lstrip("0"), p)
        if re.search(r"entrega imediata e integral|entrega unica|em parcela unica", s) and not re.search(r"nao (?:sera|havera)[^.;]{0,30}entrega", s):
            juntos["a forma da entrega"].setdefault("de uma vez só", p)
        if re.search(r"(?:entreg|forneciment|prestad)[^.;]{0,60}(?:de forma |em )parcel(?:ada|as)", s) and "nao" not in s.split():
            juntos["a forma da entrega"].setdefault("em parcelas", p)
    juntos = {o: dict(sorted(r.items(), key=lambda x: _tamanho(x[0]), reverse=True)) for o, r in juntos.items()}
    return [(o, list(r), " e ".join(dict.fromkeys(f"“{p.titulo}”" for p in r.values()))) for o, r in juntos.items() if len(r) > 1]


def do_termo(leitura: Any, compra: Mapping[str, Any]) -> dict[str, Any]:
    """A ficha do termo aprovado. `leitura` é leitura_do_termo.Leitura, já com os parágrafos, os blocos, os valores e os fatos."""
    ps, v, fatos = leitura.paragrafos, leitura.valores, leitura.fatos
    r: dict[str, dict[str, str]] = {}

    def por(chave: str, texto: str, n: int | None, valor: str = "") -> None:
        if texto:
            r[chave] = {"texto": " ".join(texto.split()), "origem": f"termo de referência, seção “{ps[n - 1].titulo}”" if n else "termo de referência", **({"valor": valor} if valor else {})}

    def primeira(padrao: re.Pattern) -> tuple[Any, re.Match] | None:
        return next(((p, m) for p in ps if (m := padrao.search(p.texto))), None)

    def frase(vale: Any) -> Any:
        return next((p for p, _, s in frases(ps) if vale(s)), None)
    entrega, tudo = compra.get("entrega") or {}, simples(" ".join(p.texto for p in ps))
    for chave, nome in (("vigencia", "vigencia"), ("prazo", "prazo_de_entrega")):
        if nome in v:
            por(chave, v[nome][0], v[nome][1], v[nome][0])
    if a := primeira(_PAGA):
        por("pagamento", a[1].group(1), a[0].n, a[1].group(1))
    if fatos.get("amostra") and (a := primeira(_AMOSTRA)):
        por("amostra", a[1].group(1), a[0].n, a[1].group(1))
    if q := participacao(ps):
        por("participacao", q[2].texto, q[2].n, q[0])
        r["participacao"]["parte"] = str(q[1])
    das_multas = set(leitura.blocos.get("multas") or [])
    for n, p in enumerate((p for p in ps if p.n in das_multas and re.search(r"\d ?%", p.texto)), 1):
        por(f"multa_{n}", p.texto, p.n, re.search(r"\d{1,2}(?:,\d+)? ?%", p.texto).group(0).replace(" ", ""))
    if fatos.get("garantia_exigida"):
        for p, f, s in frases(ps):
            if "garantia" in s and re.search(r"art\.? ?96|modalidade|contrat|execucao", s) and not re.search(r"garantia do produto|tecnica", s) and (m := re.search(r"(\d{1,2}(?:,\d+)?)\s*%", f)):
                por("garantia_da_contratacao", f"{m.group(1)}% do valor inicial do contrato", p.n, m.group(1) + "%")
                break
    if p := frase(lambda s: re.search(r"nao sera formalizado (?:o |instrumento de |termo de )*contrato|contrato sera substituido pel[ao] nota de empenho", s)):
        por("instrumento", p.texto, p.n, "nota de empenho")
    if p := frase(lambda s: "prorrog" in s and re.search(r"contrat|vigencia", s) and not re.search(r"\bata\b|nao (?:sera|se|podera|havera|ha|cabe)\b", s) and re.search(r"arts?\.? ?10[67]|1(?:0|20) (?:\([^)]*\) )?(?:meses|anos)|decenal|sucessiv|(?:vigencia|contrato)[^.;]{0,80}poder\w+ ser prorrogad", s)):
        por("prorrogacao", p.texto, p.n, "prorrogável")
    if p := next((p for p, _, s in frases(ps, ("sancoes", "justificativa", "obrigacoes")) if re.search(r"\b(?:pag\w+|remunera\w+|medic\w+|faturad\w+)\b[^.;]{0,160}(?:proporcional|numero de|quantitativo de|quantidade (?:de|efetiv)|por (?:cada )?(?:posto|profissional|motofretista|escola|sessao|plantao))", s)
                  and re.search(r"efetivamente|ativ[oa]s?\b|proporcional", s) and len(p.texto) < 900 and p.nivel != 9), None):
        por("medicao", p.texto, p.n, "pelo que foi executado")
    if a := primeira(_REGIME):
        por("regime", a[1].group(1).lower(), a[0].n, a[1].group(1).lower())
    if (q := subcontratacao(ps)) is not None:
        por("subcontratacao", ps[q[1][0] - 1].texto if q[1] else q[0], q[1][0] if q[1] else None, q[0])
    for papel in ("gestor", "fiscal"):
        do_pedido = str(entrega.get(papel) or "")
        por(papel, do_pedido if do_pedido and simples(do_pedido) in tudo else servidores(ps, papel) or do_pedido, None)
    if m := re.search(r"\b(ipca(?!-)|inpc|igp-?m|incc|sinapi)\b", " ".join(s for _, _, s in frases(ps) if "reajust" in s)):
        por("reajuste", m.group(1).upper(), None, m.group(1).upper())
    for chave, padrao in (("impedimento", _IMPEDIMENTO), ("inidoneidade", _INIDONEIDADE)):
        if (a := primeira(padrao)) and not re.search(r"m[aá]ximo|at[eé]|m[ií]nimo", a[1].group(0)):
            por(chave, next(g for g in a[1].groups() if g), a[0].n, next(g for g in a[1].groups() if g))
    if a := next(((p, m) for p in ps if (p.chave == "valor_estimado" or "estimativ" in simples(p.titulo)) and (m := _TOTAL.search(p.texto))), None):
        por("valor_estimado", f"R$ {a[1].group(1)}", a[0].n, a[1].group(1))
    if a := primeira(_DATA_BASE):
        por("data_base", a[1].group(1), a[0].n, a[1].group(1))
    if p := frase(lambda s: re.search(r"repactua|convencao coletiva|dissidio", s) and re.search(r"mao de obra|salari|reajust|repactua", s)):
        por("repactuacao", p.texto, p.n, "convenção coletiva")
    return {"regras": r, "decide": {"objeto": (v.get("objeto") or ("",))[0], "julgamento": (v.get("criterio") or ("",))[0], "amostra": {"exige": bool(fatos.get("amostra"))}},
            "participantes": orgaos(ps), "contradicoes": contradicoes(ps)}
