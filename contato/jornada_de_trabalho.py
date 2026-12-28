"""O limite da jornada semanal nos documentos da compra (28/12/2026).

Para que serve: o posto de 44 horas deixou de existir, e nenhum documento pode pedir um. A Emenda Constitucional 141, publicada em 16/10/2026, diz no artigo 6º que dois meses depois "a duração do
trabalho normal não excederá a 42 (quarenta e duas) horas semanais", e que um ano depois disso o limite cai para 40. O texto foi lido no portal do Congresso em 27/12/2026.
Entrada: a compra que o redator lê e cada parte que vai ao banco. Processamento: a jornada de 41 a 44 horas por semana que passa do limite do dia vira o limite. Saída: o mesmo texto com o
número certo, e o aviso que diz à pessoa o que mudou e por qual norma. O curso de 44 horas, o prazo de 48 horas e a escala 12 por 36 não são jornada semanal, e ficam como estão.
Quem usa: contato/lambdas/redator.py, antes de escrever, e contato/troca_do_dado.py, em toda parte gravada. Como se prova: tests/test_jornada_de_trabalho.py."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

LIMITES = ((date(2026, 12, 16), 42, "quarenta e duas"), (date(2027, 12, 16), 40, "quarenta"))
NORMA = "Emenda Constitucional 141/2026, art. 6º"
_EXTENSO = {"quarenta e uma": 41, "quarenta e duas": 42, "quarenta e três": 43, "quarenta e tres": 43, "quarenta e quatro": 44}
_NUMERO = r"(?P<n>4[1-4]|quarenta e (?:uma|duas|tr[eê]s|quatro))(?P<entre>\s*\([^)]{2,30}\))?"
_HORAS = r"(?P<horas>\s*h(?:oras?|s)?\b(?:\s+de\s+trabalho)?)"
_SEMANAL = re.compile(rf"(?<![\d,.])(?:(?P<antes>\bjornadas?\b[^.;\n]{{0,40}}?\s|\bcarga hor[aá]ria semanal\b[^.;\n]{{0,20}}?\s){_NUMERO}{_HORAS}(?!\s*(?:mensais|por m[eê]s|/\s*m[eê]s))|"
                      rf"{_NUMERO.replace('?P<n>', '?P<n2>').replace('?P<entre>', '?P<entre2>')}{_HORAS.replace('?P<horas>', '?P<horas2>')}(?P<depois>\s*(?:semanais|semanal|por semana|na semana|/\s*sem\w*)))", re.IGNORECASE)


def limite(dia: date) -> tuple[int, str] | None:
    return next(((n, extenso) for de, n, extenso in reversed(LIMITES) if dia >= de), None)


def trocar(texto: str, dia: date) -> tuple[str, int]:
    """(o texto com a jornada no limite, a maior jornada que ele dizia). Sem nada a trocar, o texto volta igual, e a jornada é zero."""
    vale, dizia = limite(dia), 0
    if vale is None or not texto:
        return texto, 0

    def certa(m: re.Match[str]) -> str:
        nonlocal dizia
        n, entre, horas = m["n"] or m["n2"], m["entre"] or m["entre2"] or "", m["horas"] or m["horas2"]
        eram = int(n) if n.isdigit() else _EXTENSO[n.lower()]
        if eram <= vale[0]:
            return m[0]
        dizia = max(dizia, eram)
        entre = f" ({vale[1] if not entre.strip(' ()').isdigit() else vale[0]})" if entre else ""
        return f"{m['antes'] or ''}{vale[0] if n.isdigit() else vale[1]}{entre}{horas}{m['depois'] or ''}"
    return _SEMANAL.sub(certa, texto), dizia


def aviso(dizia: int, dia: date) -> dict[str, str]:
    vale = limite(dia)
    assert vale is not None
    adiante = [f", e a {n} a partir de {de:%d/%m/%Y}" for de, n, _ in LIMITES if de > dia]
    desde = next(de for de, n, _ in LIMITES if n == vale[0])
    return {"trecho": f"{vale[0]} horas", "porque": f"O pedido dizia {dizia} horas por semana. A jornada vai até {vale[0]} horas desde {desde:%d/%m/%Y}{''.join(adiante)} ({NORMA})."}


def em_tudo(valor: Any, dia: date) -> tuple[Any, int]:
    """O mesmo valor, com a jornada acertada em cada texto dele."""
    if isinstance(valor, str):
        return trocar(valor, dia)
    if isinstance(valor, Mapping):
        pares = {k: em_tudo(v, dia) for k, v in valor.items()}
        return {k: v for k, (v, _) in pares.items()}, max((n for _, n in pares.values()), default=0)
    if isinstance(valor, list):
        itens = [em_tudo(v, dia) for v in valor]
        return [v for v, _ in itens], max((n for _, n in itens), default=0)
    return valor, 0


def na_compra(compra: Mapping[str, Any], dia: date) -> tuple[dict[str, Any], int]:
    """A compra como o redator a lê, com o que a pessoa pediu dentro do limite, e a jornada que o pedido dizia. O pedido gravado não muda."""
    saem, dizia = dict(compra), 0
    for campo in ("titulo", "itens", "pedido", "objeto"):
        if saem.get(campo):
            saem[campo], n = em_tudo(saem[campo], dia)
            dizia = max(dizia, n)
    return saem, dizia


def na_parte(parte: Mapping[str, Any], dia: date, dizia: int = 0) -> dict[str, Any]:
    """A parte como ela vai ao banco. `dizia` é a jornada que já foi trocada no pedido: a parte que fala da jornada leva o aviso, mesmo que o texto dela já tenha nascido certo."""
    texto, n = trocar(parte.get("texto") or "", dia)
    quadros, m = em_tudo(parte.get("quadros") or [], dia)
    avisos, eram = list(parte.get("avisos") or []), max(n, m)
    if not eram and dizia and (vale := limite(dia)) and re.search(rf"\b{vale[0]}\s*(?:\([^)]*\)\s*)?h(?:oras?|s)?\b", f"{texto} {quadros}"):
        eram = dizia
    if eram and not any(NORMA in str(a.get("porque")) for a in avisos if isinstance(a, Mapping)):
        avisos.append(aviso(eram, dia))
    return {**parte, "texto": texto if parte.get("texto") else parte.get("texto"), "quadros": quadros, "avisos": avisos}
