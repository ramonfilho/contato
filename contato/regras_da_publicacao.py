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

from contato import forma_da_compra
from contato import regras_do_edital as regras

# o campo: (o rótulo na tela, como se fala dele)
CAMPOS = {"numero_do_edital": ("Número do edital", "o número do edital"), "numero_do_processo": ("Número do processo licitatório", "o número do processo"),
          "numero_do_pregao": ("Número do pregão eletrônico", "o número do pregão"), "processo_no_sei": ("Número do processo no SEI", "o número do processo no SEI"),
          "pregoeiro": ("Nome do pregoeiro", "o nome do pregoeiro")}
# a obra vai por concorrência, com agente de contratação, e o serviço comum de engenharia pode ir por pregão, com pregoeiro (Lei 14.133/2021, artigos 6º, XXXVIII e XLI, 8º e 29). O sistema não escolhe
DA_OBRA = {"numero_do_pregao": ("Número da concorrência ou do pregão eletrônico", "o número da concorrência ou do pregão"),
           "pregoeiro": ("Nome do agente de contratação ou do pregoeiro", "o nome do agente de contratação ou do pregoeiro")}
OBRIGATORIOS = ("numero_do_edital", "numero_do_processo", "numero_do_pregao", "processo_no_sei")
SEM_DISPUTA = ("numero_do_processo", "processo_no_sei")          # a compra sem licitação não tem edital, pregão nem dia da disputa


def obrigatorios(compra: Mapping[str, Any]) -> tuple[str, ...]:
    return SEM_DISPUTA if forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)) else OBRIGATORIOS


FALTA = re.compile(r"\[FALTA:\s*([^\]]+?)\s*\]")
PRAZO_CONTADO = "Prazo contado"
_NUMERO = r"(?!\d{1,2}/\d{1,2}/\d{2,4})((?:[a-z]{1,5}[ .-]?)?\d+(?:(?:\s?/\s?|[.-])\w+)*)"          # 15/2027, PE 15/2027 e 26.0.000001234-5. A data ("ABERTURA: 28/01/2027") não é número
_SIGLA = r"(?:\s*(?:[-–(]\s*)?(?:pac|pe|srp|(?:(?:para|por|com|pelo|sistema|de)\s+)*registro\s+de\s+pre[çc]os)\)?)?"
_ATE_O_NUMERO = rf"{_SIGLA}\s*(?:(?:\bn[^\d\s\[]*\s*)+|:\s*)(?!sei\b)"          # "Nº", "SRP Nº", "PARA REGISTRO DE PREÇOS Nº", "NÚMERO" ou dois-pontos
# o nome de cada número: primeiro o nome inteiro, depois os outros jeitos. Entre o nome e o número só passam as palavras escritas aqui. Com qualquer palavra no meio, a lei e o CNPJ viravam o número
NOMES_NA_CAPA = {"numero_do_edital": (r"edital\s+de\s+licita\w+", r"edital(?:\s+de\s+(?:(?:preg\w+|concorr\w+)(?:\s+eletr\w+)?|credenciamento|chamamento\s+p[úu]blico))?"),
                 "numero_do_processo": (r"processo\s+licitat\w+", r"processo(?:\s+administrativ\w+)?(?:\s+de\s+(?:licita\w+|compras?|contrata\w+|dispensa))?"),
                 "numero_do_pregao": (r"(?:preg\w+|concorr\w+)\s+eletr\w+", r"(?:preg\w+|concorr\w+)(?:\s+p[úu]blica|\s+presencial)?"),
                 "processo_no_sei": (r"processo\s+(?:(?:no|do)\s+)?sei", r"processo\s+administrativ\w+\s+sei")}
# os lugares de cada número, do mais certo para o menos certo: a linha que é só dele, com o nome inteiro, e depois cada nome no começo da linha, no meio dela depois de um traço, e num item de lista
LUGARES_DA_CAPA = {campo: [re.compile(rf"(^\s*{nomes[0]}\s+n[^\d\s\[]*\s*){_NUMERO}(?:[.,;]?|\s+[-–(].*)\s*$", re.IGNORECASE),
                           *(re.compile(rf"({comeco}{nome}{_ATE_O_NUMERO}){_NUMERO}", re.IGNORECASE) for nome in nomes for comeco in (r"(?:^\s*|\S\s*[-–|]\s*)", r"^\s*[-–|]\s*"))]
                   for campo, nomes in NOMES_NA_CAPA.items()}
LUGARES_DA_CAPA["pregoeiro"] = [re.compile(r"^\s*((?:pregoeiro\S*|agente de contrata\S+):\s*)([^\[]{1,119}?)\.?\s*$", re.IGNORECASE)]
FIM_DO_ALTO = re.compile(r"\s*objeto\b|.*torna p[úu]blica", re.IGNORECASE)


def nomes_dos_campos(compra: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    return {**CAMPOS, **(DA_OBRA if compra.get("de_obra") else {})}


def o_que_falta(compra: Mapping[str, Any], com_pregoeiro: bool = True, com_outros: bool = False) -> str:
    """A frase do que a última etapa pede. O pregoeiro só entra se a página tem o campo dele, e os outros são os dados que só este edital pede."""
    if forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)):
        return "Faltam só os números."
    nomes = ["os números", *([nomes_dos_campos(compra)["pregoeiro"][1]] if com_pregoeiro else []), *(["os outros dados do edital"] if com_outros else []), "o dia da disputa"]
    return f"Faltam {', '.join(nomes[:-1])} e {nomes[-1]}."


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
    """(o campo, o começo, o fim, o que está escrito) de cada número que alguém já escreveu na capa. A linha que é só do número, com o nome inteiro, vale na capa toda. Sem ela, vale o
    primeiro jeito de LUGARES_DA_CAPA que aparece no alto, antes do objeto e do preâmbulo. O campo que ainda tem [FALTA] no alto já tem o lugar dele, e ninguém procura outro."""
    achados: list[tuple[str, int, int, str]] = []
    linhas: list[tuple[int, str, bool]] = []
    onde, no_alto = 0, True
    for linha in texto.split("\n"):
        no_alto = no_alto and not FIM_DO_ALTO.match(linha)
        linhas.append((onde, linha, no_alto))
        onde += len(linha) + 1
    esperam = {campo_da_falta(m[1]) for _, linha, alto in linhas if alto for m in FALTA.finditer(linha)}
    for campo, (a_linha_dele, *outros) in LUGARES_DA_CAPA.items():
        ditos = [(campo, c + m.start(2), c + m.end(2), m[2]) for c, linha, _ in linhas if (m := a_linha_dele.search(linha))]
        for padrao in () if ditos or campo in esperam else outros:
            if ditos := [(campo, c + m.start(2), c + m.end(2), m[2]) for c, linha, alto in linhas if alto and (m := padrao.search(linha))]:
                ditos = [d for d in ditos if d[3] == ditos[0][3]]
                break
        achados += ditos
    livres: list[tuple[str, int, int, str]] = []          # dois campos nunca ficam com o mesmo pedaço do texto: a segunda troca comeria as letras de depois dele
    for lugar in sorted(achados, key=lambda l: l[1]):
        if not livres or lugar[1] >= livres[-1][2]:
            livres.append(lugar)
    return livres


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
