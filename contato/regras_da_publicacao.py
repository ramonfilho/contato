"""O que só é obrigatório no Pronto para publicar: os números, o nome do pregoeiro, e a data da disputa contada de novo (27/12/2026).

Para que serve: os números do edital, do processo e do pregão só existem depois do parecer. Eles não seguram nenhuma etapa antes, e no fim entram no texto do edital e da minuta de uma vez.
Entrada: as partes do edital e da minuta como foram aprovadas, e o que o setor de compras digitou. Processamento: cada lugar reservado recebe o valor dele, e as datas da capa são contadas
de hoje pelos dias úteis do decreto municipal 973/2023, artigo 18 (contato/regras_do_edital.py). Saída: o texto preenchido, e o que ainda falta.
OS LUGARES RESERVADOS são três, e nada fora deles muda, porque documento aprovado não muda: o que está marcado como [FALTA: o que é], o número escrito no alto da capa (LUGARES_DA_CAPA),
e, na capa, a frase da abertura e o quadro das datas. Trocar um número depois preenche de novo o texto aprovado. Procurar o número velho no texto trocava também o decreto, o valor e o prazo.
Este arquivo não abre banco nem monta tela, para os dois lados poderem usá-lo. Quem grava é contato/publicacao_da_compra.py.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from typing import Any

from contato import regras_do_edital as regras

# o campo: (o rótulo na tela, como se fala dele)
CAMPOS = {"numero_do_edital": ("Número do edital", "o número do edital"), "numero_do_processo": ("Número do processo licitatório", "o número do processo"),
          "numero_do_pregao": ("Número do pregão eletrônico", "o número do pregão"), "processo_no_sei": ("Número do processo no SEI", "o número do processo no SEI"),
          "pregoeiro": ("Nome do pregoeiro", "o nome do pregoeiro")}
OBRIGATORIOS = ("numero_do_edital", "numero_do_processo", "numero_do_pregao", "processo_no_sei")
FALTA = re.compile(r"\[FALTA:\s*([^\]]+?)\s*\]")
PRAZO_CONTADO = "Prazo contado"
_NUMERO = r"(?!\d{1,2}/\d{1,2}/\d{2,4})((?:[a-z]{1,5}[ .-]?)?\d+(?:(?:\s?/\s?|[.-])\w+)*)"          # 15/2027, PE 15/2027 e 26.0.000001234-5. A data ("ABERTURA: 28/01/2027") não é número
_ATE_O_NUMERO = r"\b[^\d\[\n,;.]{0,50}?(?:\bn[^\d\s\[]*\s*|:\s*)"          # "SRP Nº", "PARA REGISTRO DE PREÇOS Nº", "NÚMERO" ou dois-pontos
# o lugar de um número no alto da capa: o nome dele no começo da linha, ou depois de um traço, e o número. O que vem depois na linha fica como a pessoa escreveu
NOMES_NA_CAPA = {"numero_do_edital": "edital", "numero_do_processo": r"processo(?! (?:(?:no|do) )?sei\b)", "numero_do_pregao": r"(?:preg\w+|concorr\w+)", "processo_no_sei": r"processo (?:(?:no|do) )?sei"}
LUGARES_DA_CAPA = {campo: re.compile(rf"((?:^|[-–|]\s*){nome}{_ATE_O_NUMERO}){_NUMERO}", re.IGNORECASE) for campo, nome in NOMES_NA_CAPA.items()}
LINHA_DO_PREGOEIRO = re.compile(r"((?:pregoeiro\S*|agente de contrata\S+):\s*)([^\[]{1,119}?)(\.?)", re.IGNORECASE)
FIM_DO_ALTO = re.compile(r"\s*objeto\b|.*torna p[úu]blica", re.IGNORECASE)


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def campo_da_falta(nome: str) -> str | None:
    """O campo que preenche um [FALTA: ...]. A data da sessão é o sistema que conta. None: é um dado que só aparece neste edital, e a tela pergunta com o nome dele."""
    n = _sem_acento(nome)
    if "pregoeir" in n or "agente de contratacao" in n:
        return "pregoeiro"
    if re.search(r"\b(data|dia)\b", n) and re.search(r"sessao|disputa|abertura", n):
        return "dia_da_disputa"
    if "numero" not in n:
        return None
    return ("processo_no_sei" if re.search(r"\bsei\b", n) else "numero_do_processo" if "processo" in n else "numero_do_pregao" if re.search(r"pregao|concorrencia|disputa", n)
            else "numero_do_edital" if "edital" in n else None)


def faltas(partes: Iterable[Mapping[str, Any]]) -> list[str]:
    """O que ainda falta no edital e na minuta, uma vez cada, na ordem em que aparece."""
    return list(dict.fromkeys(m.group(1) for p in partes for m in FALTA.finditer(p["texto"] or "")))


def ja_digitados(partes: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Os números que a pessoa já tinha escrito na capa, para a tela não perguntar de novo."""
    achados: dict[str, str] = {}
    for p in partes:
        for campo, _, _, dito in _lugares_da_capa(p["texto"] or "") if p["chave"] == "capa" else ():
            achados.setdefault(campo, dito)
    return achados


def _lugares_da_capa(texto: str) -> list[tuple[str, int, int, str]]:
    """(o campo, o começo, o fim, o que está escrito) de cada número que alguém já escreveu no alto da capa, antes do objeto e do preâmbulo. Cada campo tem um lugar só, o primeiro."""
    achados: dict[str, tuple[str, int, int, str]] = {}
    onde = 0
    for linha in texto.split("\n"):
        if FIM_DO_ALTO.match(linha):
            break
        for campo, padrao in LUGARES_DA_CAPA.items():
            if campo not in achados and (m := padrao.search(linha)):
                achados[campo] = (campo, onde + m.start(2), onde + m.end(2), m[2])
        if "pregoeiro" not in achados and (m := LINHA_DO_PREGOEIRO.fullmatch(linha.strip())):
            comeco = onde + linha.index(m[1]) + len(m[1])
            achados["pregoeiro"] = ("pregoeiro", comeco, comeco + len(m[2]), m[2])
        onde += len(linha) + 1
    return sorted(achados.values(), key=lambda l: l[1])


def natureza(itens: Iterable[Mapping[str, Any]]) -> str:
    return regras.SERVICO if any(i["tipo"] == "servico" for i in itens) else regras.BENS


def dias_da_capa(partes: Iterable[Mapping[str, Any]]) -> int | None:
    """O prazo em dias úteis que o edital já diz, quando diz: ele conhece casos que o tipo do item não mostra, como a obra."""
    return next((int(m[1]) for p in partes for q in p["quadros"] for l in q["linhas"] if l and l[0] == PRAZO_CONTADO and (m := re.match(r"(\d+) dias úteis", str(l[1])))), None)


def calendario(itens: Iterable[Mapping[str, Any]], partes: Iterable[Mapping[str, Any]], de: date, disputa: date | None = None) -> regras.Calendario:
    """As datas contadas de `de`. Quem escolhe outro dia para a disputa muda também o último dia para impugnar."""
    c = regras.calendario(de, natureza(itens), refeito=True, dias=dias_da_capa(partes))
    return replace(c, disputa=disputa, limite_da_impugnacao=regras.somar_dias_uteis(disputa, -3)) if disputa and disputa != c.disputa else c


def com_os_outros(parte: Mapping[str, Any], outros: Mapping[str, str]) -> dict[str, Any]:
    """A parte com os dados que só este edital pede, e com os lugares dos números e da data ainda reservados. É dela que sai o texto a cada troca."""
    return {**parte, "texto": FALTA.sub(lambda m: (None if campo_da_falta(m[1]) else outros.get(m[1])) or m[0], parte["texto"] or "") or None}


def preencher(parte: Mapping[str, Any], valores: Mapping[str, str], c: regras.Calendario) -> dict[str, Any]:
    """A parte aprovada com cada lugar reservado preenchido. O texto em volta não é procurado nem trocado, mesmo quando repete um dos números."""
    dia, texto, quadros = regras.por_extenso(c.disputa), parte["texto"] or "", parte["quadros"]

    def da_falta(m: re.Match[str]) -> str:
        campo = campo_da_falta(m[1])
        return (dia if campo == "dia_da_disputa" else valores.get(campo or "")) or m[0]

    if parte["chave"] == "capa":
        for campo, comeco, fim, _ in reversed(_lugares_da_capa(texto)):
            if valores.get(campo):
                texto = texto[:comeco] + valores[campo] + texto[fim:]
        texto = re.sub(r"(torna pública a abertura, no dia )\d\d/\d\d/\d{4}", rf"\g<1>{dia}", texto)
        novas = {l[0]: l for l in regras.linhas_do_calendario(c)}
        quadros = [{**q, "linhas": [novas.get(l[0], l) if len(l) == 2 else l for l in q["linhas"]]} for q in quadros]
    return {**parte, "texto": FALTA.sub(da_falta, texto) or None, "quadros": quadros}
