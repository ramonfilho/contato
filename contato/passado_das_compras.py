"""O que as compras antigas de Contagem dizem sobre a entrega e a dotação, para o pedido novo já vir preenchido (27/12/2026).

Entrada: o texto do edital, do termo e do estudo de cada compra, que a leitura dos documentos já guarda em texto_do_documento_da_compra.
Processamento: `do_texto` acha no texto o endereço onde o produto foi entregue, se a entrega foi de uma vez ou em partes, o prazo dela e as dotações escritas.
Prazo de troca do que veio com defeito não é prazo de entrega, e endereço longe da palavra entrega não conta (é o da sessão, o do protocolo ou o da empresa).
Saída: uma linha por compra em passado_da_compra (migração 0065). `atualizar` lê só a compra sem linha, ou com documento novo, e pode ser chamada até acabar.
Quem usa: contato/complemento_do_pedido.py, que procura ali as compras da mesma secretaria e do mesmo tipo de item.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from typing import Any

from contato import db

VERSAO = "3"                                  # muda quando a regra de leitura muda, e então todas as compras são lidas de novo
_VIA = r"(?:Rua|RUA|rua|R\.|Avenida|AVENIDA|avenida|Av\.?|AV\.?|Pra[çc]a|PRA[ÇC]A|Rodovia|RODOVIA|Alameda|Travessa|Estrada|Via|VIA)"
ENDERECO = re.compile(rf"\b({_VIA}\s+(?!de\s+entrega)[A-ZÀ-Ú0-9][^,;:\n]{{2,60}}?(?:,|\s-|\s–|\s)\s*(?:[Nn][º°o.]*\s*)?(\d{{1,5}}(?:\.\d{{3}})?|[Ss]/[Nn][º°]?))\b([^;\n]{{0,110}})")
CEP = re.compile(r"CEP\s*:?\s*(\d{2}\.?\d{3}\s*-?\s*\d{3})", re.IGNORECASE)
BAIRRO = re.compile(r"(?:Bairro|B\.)\s*:?\s*([A-ZÀ-Ú][\w\sÀ-ú.]{2,40}?)(?=\s*(?:[,;/(–-]|\.|Contagem|CEP|$))", re.IGNORECASE)
ENTREGA = re.compile(r"\bentreg(?:a|as|ue|ues|ar|ado|ada|ados|adas)\b", re.IGNORECASE)
NAO_E_ENTREGA = re.compile(r"v[íi]cio|defeito|recusad|substitui|troca|corre[çc]|garantia|assist[êe]ncia t[ée]cnica|amostra|proposta|impugna|esclarecimento|sess[ãa]o|nota fiscal|protocol", re.IGNORECASE)
PRAZO = re.compile(r"(\d{1,3})\s*(?:\([^)]{2,40}\)\s*)?dias?\b\s*(úteis|uteis|corridos)?", re.IGNORECASE)
FALA_DO_PRAZO = re.compile(r"prazo[^.]{0,60}\bentreg|entreg[^.]{0,90}\b(?:prazo|em at[ée]|no m[áa]ximo)", re.IGNORECASE)
DE_UMA_VEZ = re.compile(r"entrega\s+(?:ser[áa]\s+)?(?:[úu]nica|integral|imediata|total)|(?:de|em)\s+uma\s+(?:s[óo]|[úu]nica)\s+(?:vez|entrega|parcela|remessa)|parcela\s+[úu]nica\s+de\s+entrega", re.IGNORECASE)
EM_PARTES = re.compile(r"entregas?\s+(?:ser[ãáa]o?\s+)?(?:de\s+forma\s+)?parcelad|(?:forma|maneira)\s+parcelada|entregues?[^.]{0,40}parceladamente|(?:conforme|de acordo com)\s+a\s+(?:demanda|necessidade)", re.IGNORECASE)
PERIODOS = {"semanal": 7, "quinzenal": 15, "mensal": 30, "bimestral": 60, "trimestral": 90, "semestral": 180}
_RAIZES = "|".join(p[:-1] for p in PERIODOS)      # mensal, mensais e mensalmente
PERIODO = re.compile(rf"entregas?[^.]{{0,60}}\b({_RAIZES})(?:l|is|lmente)\b|\b({_RAIZES})(?:l|is|lmente)\b[^.]{{0,40}}entreg", re.IGNORECASE)
FALA_DE_DOTACAO = re.compile(r"dota[çc][õãoa]", re.IGNORECASE)
CODIGO = re.compile(r"(?<!\d)\d[\d.\s/–-]{18,48}\d")
DOTACAO = re.compile(r"^(1\d{3})(0[1-9]|1\d|2[0-8])(\d{3})(\d{4})(\d{4})([34][1-6]\d{2}\d{2})")


def _limpo(texto: str) -> str:
    return " ".join(texto.split()).strip(" ,.-–")


def chave_da_via(via: str, numero: str) -> tuple[str, str]:
    """A mesma rua escrita de dois jeitos (Rua Boa Ventura e R. Boaventura) tem a mesma chave."""
    return re.sub(r"\W", "", mapa_dos_acentos(via).lower())[-10:], numero


def mapa_dos_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def enderecos(texto: str) -> list[dict[str, str]]:
    """Os endereços de entrega, do mais citado ao menos: {via, numero, bairro, cep, texto}. Só entra o que está até 260 letras depois da palavra entrega."""
    achados: dict[tuple[str, str], dict[str, Any]] = {}
    for m in ENTREGA.finditer(texto):
        trecho = texto[m.start():m.start() + 330].replace("\n", " ")
        achado = ENDERECO.search(trecho)
        # a frase começa antes da palavra entrega: "o produto recusado será trocado no local de entrega, na Rua Outra, 10"
        da_frase = re.split(r"[.;]\s", texto[max(0, m.start() - 120):m.start()].replace("\n", " "))[-1]
        if achado is None or achado.start() > 260 or NAO_E_ENTREGA.search(da_frase + trecho[:achado.start()]):
            continue
        via, numero, resto = _limpo(achado.group(1).rsplit(achado.group(2), 1)[0]), achado.group(2).replace(".", ""), achado.group(3)
        via = re.sub(r"[\s,–-]+[Nn]?[º°o.]*$", "", via)
        cep, bairro = CEP.search(resto), BAIRRO.search(resto)
        chave = chave_da_via(via, numero)
        novo = achados.setdefault(chave, {"via": via, "numero": numero, "bairro": "", "cep": "", "vezes": 0})
        novo["vezes"] += 1
        novo["bairro"] = novo["bairro"] or (_limpo(bairro.group(1)) if bairro else "")
        novo["cep"] = novo["cep"] or (re.sub(r"\D", "", cep.group(1)) if cep else "")
    return sorted(achados.values(), key=lambda e: -e["vezes"])[:4]


def prazo(texto: str) -> dict[str, Any] | None:
    """O prazo de entrega que mais aparece: {dias, uteis}."""
    votos: Counter[tuple[int, bool]] = Counter()
    for m in FALA_DO_PRAZO.finditer(texto):
        trecho = texto[max(0, m.start() - 60):m.end() + 130]
        if NAO_E_ENTREGA.search(trecho):
            continue
        achado = PRAZO.search(texto[m.start():m.end() + 130])
        if achado and 1 <= int(achado.group(1)) <= 365:
            votos[(int(achado.group(1)), (achado.group(2) or "").lower().startswith(("ú", "u")))] += 1
    if not votos:
        return None
    (dias, uteis), _ = votos.most_common(1)[0]
    return {"dias": dias, "uteis": uteis}


def forma(texto: str) -> dict[str, Any] | None:
    """De uma vez ou em partes, com o intervalo em dias quando o texto diz: {partes: bool, cada_dias}."""
    uma, partes = len(DE_UMA_VEZ.findall(texto)), len(EM_PARTES.findall(texto))
    periodos = Counter((a or b).lower() + 'l' for a, b in PERIODO.findall(texto))
    if not (uma or partes or periodos):
        return None
    if uma > partes and not periodos:
        return {"partes": False, "cada_dias": None}
    return {"partes": True, "cada_dias": PERIODOS[periodos.most_common(1)[0][0]] if periodos else None}


def dotacoes(texto: str) -> list[str]:
    """Os códigos de dotação escritos perto da palavra, no formato unidade.função.subfunção.programa.ação.natureza, sem repetir e na ordem do texto."""
    achados: list[str] = []
    for m in FALA_DE_DOTACAO.finditer(texto):
        for bruto in CODIGO.findall(texto[m.start():m.start() + 1500]):
            if codigo := DOTACAO.match(re.sub(r"\D", "", bruto)):
                u, f, s, p, a, n = codigo.groups()
                achados.append(f"{u}.{f}.{s}.{p}.{a}.{n}")
    return list(dict.fromkeys(achados))


def do_texto(texto: str) -> dict[str, Any]:
    return {"enderecos": enderecos(texto), "prazo": prazo(texto), "forma": forma(texto), "dotacoes": dotacoes(texto)}


def atualizar(con: db.Conexao, limite: int = 50) -> dict[str, int]:
    """Lê até `limite` compras que ainda não têm linha, ou que ganharam texto novo depois dela. Volta quantas leu e quantas faltam."""
    falta = ("FROM (SELECT chave_compra, max(gravado_em) AS gravado_em FROM texto_do_documento_da_compra GROUP BY 1) t LEFT JOIN passado_da_compra p USING (chave_compra) "
             "WHERE p.chave_compra IS NULL OR p.versao <> %s OR p.lida_em < t.gravado_em")
    chaves = [l["chave_compra"] for l in con.execute(f"SELECT chave_compra {falta} ORDER BY t.gravado_em DESC, chave_compra LIMIT %s", (VERSAO, limite)).fetchall()]
    for chave in chaves:
        texto = "\n".join(l["texto"] or "" for l in con.execute(
            "SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s ORDER BY sequencial_documento", (chave,)).fetchall())
        lido = do_texto(texto)
        with db.escrever(con):
            con.execute("INSERT INTO passado_da_compra (chave_compra, enderecos, prazo, forma, dotacoes, versao, lida_em) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                        "ON CONFLICT (chave_compra) DO UPDATE SET enderecos = EXCLUDED.enderecos, prazo = EXCLUDED.prazo, forma = EXCLUDED.forma, dotacoes = EXCLUDED.dotacoes, "
                        "versao = EXCLUDED.versao, lida_em = EXCLUDED.lida_em",
                        (chave, *(json.dumps(lido[c], ensure_ascii=False) for c in ("enderecos", "prazo", "forma", "dotacoes")), VERSAO, db.agora_iso()))
    return {"lidas": len(chaves), "faltam": con.execute(f"SELECT count(*) AS n {falta}", (VERSAO,)).fetchone()["n"]}
