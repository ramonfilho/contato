"""A fala do programa sobre ele mesmo, que não pode sair num documento da prefeitura: "a ficha veda a subcontratação", "os fatos desta compra", "sugestão do sistema".

Entrada: um texto de documento. Processamento: INTERNA acha a expressão, e em_portugues() troca cada uma pela palavra que o documento usaria, sem tirar a frase. Saída: o texto trocado.
A ficha técnica, a ficha de segurança e as outras fichas de verdade nunca são fala do programa: em 27/12/2026 o filtro antigo ("na ficha") apagou 11 frases certas por causa delas.
Quem usa: contato/redator_conferencia.py, contato/redator_vicios.py e contato/redator.py. Como se prova: tests/test_redator_fala.py."""
from __future__ import annotations

import re

_ACAO = r"(?:veda|exige|prev[eê]|pede|fixa|define|manda|dispensa|permite|decid\w+|marca|traz|diz)"
_DELA = r"(?:\s+(?:da|desta|dessa|de)\s+(?:compra|contrata[cç][aã]o))?"
_FICHA_DE_VERDADE = r"(?!\s+(?:t[eé]cnicas?|cadastra\w+|catalogr\w+|individua\w+|m[eé]dicas?|cl[ií]nicas?|funciona\w+|financeiras?|limpas?|de\s+(?!compra|contrata)\w+|d[oa]s?\s+(?!compra|contrata)\w+))"
_COMPRA = r"compra (?:antiga|parecida|anterior que serviu)(?:\s+que serviu)?(?: de (?:modelo|refer[eê]ncia))?(?:, feita para outro uso)?"

# (a expressão, o que entra no lugar). A ordem vale: a mais comprida vem antes.
TROCAS: tuple[tuple[re.Pattern[str], str], ...] = tuple((re.compile(p, re.IGNORECASE), t) for p, t in (
    (r"\bexig[eê]ncia proposta neste estudo, medida pela prova\b", "exigência definida neste estudo"),
    (r"\s*\(?\bsugest[aã]o do sistema\b\)?", ""),
    (r"\b(?:os|estes) fatos (?:desta|da|dessa) (?:compra|contrata[cç][aã]o)\b", "os dados desta contratação"),
    (r"\bos fatos (?=(?:n[aã]o )?(?:trazem|informam|dizem|indicam|mostram)\b)", "os dados desta contratação "),
    (r"\bconforme os fatos\b", "conforme os dados desta contratação"),
    (rf"\bconforme a ficha\b{_FICHA_DE_VERDADE}{_DELA}", "conforme este documento"),
    (rf"\bficha{_DELA}(?=\s+(?:n[aã]o\s+)?{_ACAO}\b)", "FICHA"),
    (rf"\bna ficha\b{_FICHA_DE_VERDADE}{_DELA}", "neste documento"), (rf"\bpela ficha\b{_FICHA_DE_VERDADE}{_DELA}", "por este documento"),
    (rf"\bda ficha\b{_FICHA_DE_VERDADE}{_DELA}", "deste documento"), (rf"\b[àa] ficha\s+(?:da|desta|dessa)\s+(?:compra|contrata[cç][aã]o)\b", "este documento"),
    (rf"\ba {_COMPRA}\b", "a contratação semelhante consultada"), (rf"\bda {_COMPRA}\b", "da contratação semelhante consultada"), (rf"\b{_COMPRA}\b", "contratação semelhante"),
    (r"\bdocumento (?:antigo|que serviu)(?: de (?:modelo|refer[eê]ncia))?\b", "documento de contratação semelhante"),
    (r"\btexto (?:antigo|de refer[eê]ncia fornecido)\b", "documento de contratação semelhante"),
    (r"\b(?:o alerta|este alerta|o aviso) (?:do|deste) (?:sistema|programa)\b", "a conferência"),
    (r"\bo (?:sistema|programa) (?:sugeri\w+|preencheu|completou|escreveu|n[aã]o achou)\b", "este documento adotou"),
    (r"\b(?:modelo de linguagem|intelig[eê]ncia artificial escreveu|como modelo de ia)\b", ""),
))
# o que se acha no texto. "a ficha veda" se procura com o artigo, para não pegar "a ficha técnica exige"
INTERNA = re.compile("|".join([*(p.pattern for p, t in TROCAS if t != "FICHA"), rf"\b(?:a|esta) ficha{_DELA}\s+(?:n[aã]o\s+)?{_ACAO}\b"]), re.IGNORECASE)


def achar(texto: str) -> list[str]:
    """As expressões do programa que estão no texto, como estão escritas."""
    return list(dict.fromkeys(m.group(0).strip() for m in INTERNA.finditer(texto)))


def em_portugues(texto: str) -> str:
    """O mesmo texto, com a fala do programa trocada pela palavra do documento. Nenhuma frase sai."""
    for padrao, novo in TROCAS:
        if novo == "FICHA":
            texto = re.sub(rf"\b([Aa]|[Ee]sta) ficha{_DELA}(?=\s+(?:n[aã]o\s+)?{_ACAO}\b)", lambda m: "Este documento" if m.group(1)[0].isupper() else "este documento", texto)
        else:
            texto = padrao.sub(lambda m, novo=novo: novo[:1].upper() + novo[1:] if m.group(0)[:1].isupper() else novo, texto)
    return re.sub(r"\s+([.,;:])", r"\1", texto)
