"""Junta as estruturas, tira dado pessoal e frase que coincide com a AGU, e grava o arquivo de dados.

O texto dos modelos da AGU é lido só para saber quais frases de Contagem coincidem com ele, e nenhuma palavra da AGU
entra no arquivo. A lista de nomes de servidor vem de um arquivo fora do git (argumento --nomes do montar.py).
"""

import glob
import html
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from scripts.modelo_de_documento import modelo as M
from scripts.modelo_de_documento.estruturas import _R as REVISADO, estruturas
from scripts.modelo_de_documento.itens import fichas, chave
from scripts.modelo_de_documento.segmenta import sa

CAMPOS = [
    (
        "numero_do_processo",
        r"\b(PROCESSO( ADMINISTRATIVO| LICITATORIO)?|PAC|P\.A\.C\.?)\b[^.\n]{0,40}?\bN?[º°O.]*\s*\d{2,}",
    ),
    (
        "numero_do_documento",
        r"\b(TR|ETP|EDITAL|PREGAO ELETRONICO|CONCORRENCIA( ELETRONICA)?|DISPENSA ELETRONICA|CREDENCIAMENTO)\s*(N\.?\s*[º°O.]*|:)\s*\d{1,4}",
    ),
    ("unidade_solicitante", r"(UNIDADE|AREA|SECRETARIA|ORGAO)S? (SOLICITANTE|REQUISITANTE|DEMANDANTE)S?\W.{0,50}"),
    ("codigo_do_item", r"\b(SIGMA|CATMAT|CATSER|CODIGO (DO |DE )?(ITEM|PRODUTO|MATERIAL|SERVICO|BR))\b.{0,80}?\d{4,}"),
    (
        "quantidade",
        r"\b(QUANTIDADES?|QUANTITATIVOS?|QUANTI?\.|QTDE?\.?)(?!\w).{0,80}?(?<![\d/.])\d{1,3}(\.\d{3})*(?![\d/])",
    ),
    ("valor", r"R\$\s*\d[\d.,]*"),
    ("dotacao_orcamentaria", r"\d{1,4}(\s*[-.]\s*\d{1,6}){4,}"),
    ("fonte_de_recursos", r"FONTES?( DE RECURSOS?)?\s*[:\-–]?\s*\d{3,}|\b0?\d{4,8}\s*[-–]\s*RECURSOS"),
    (
        "prazo_de_vigencia",
        r"(PRAZO DE VIGENCIA|VIGENCIA (DO CONTRATO|DA CONTRATACAO|DA ATA|DO CREDENCIAMENTO|CONTRATUAL)).{0,160}?\d{1,3}\s*(\([^)]*\))?\s*(MESES|MES|ANOS?|DIAS)",
    ),
    (
        "prazo_de_entrega_ou_execucao",
        r"(PRAZO.{0,120}?(ENTREG|FORNEC|EXECUCAO|EXECUTAD)|(ENTREG|FORNEC|EXECUCAO|EXECUTAD).{0,120}?(PRAZO|\bATE\b)).{0,120}?\d{1,3}\s*(\([^)]*\))?\s*(DIAS|HORAS|MESES)",
    ),
    ("prazo_de_pagamento", r"PAGAMENTO.{0,160}?\d{1,3}\s*(\([^)]*\))?\s*DIAS"),
    ("local_de_entrega_ou_execucao", r"\b(AV\.|AVENIDA|RUA|ALAMEDA|RODOVIA|PRACA)\s+[A-Z].{0,30}"),
    (
        "criterio_de_julgamento",
        r"(?:JULGAMENTO|CRITERIO|JULGAD[OA]S?|\bTIPO\b).{0,100}?(MENOR PRECO|MAIOR DESCONTO|TECNICA E PRECO|MELHOR TECNICA|MAIOR LANCE|MAIOR OFERTA|MAIOR RETORNO)",
    ),
    ("fundamento_da_contratacao_direta", r"ART(IGO|\.)?\s*7[459]\b"),
    ("indice_de_reajuste", r"\b(IPCA|INPC|IGP-?M|INCC|IST)\b"),
    ("percentual_de_multa", r"MULTA.{0,160}?\d+([.,]\d+)?\s*%"),
    ("percentual_da_garantia", r"GARANTIA.{0,160}?\d+([.,]\d+)?\s*%"),
    ("data_da_sessao", r"(SESSAO|ABERTURA|ENCERRAMENTO|INICIO|LIMITE|PROPOSTAS?).{0,120}?\d{1,2}/\d{1,2}/\d{4}"),
    ("plataforma", r"(LICITAR ?DIGITAL|PORTAL DE COMPRAS PUBLICAS|PORTALDECOMPRASPUBLICAS)"),
    ("nome_e_matricula_do_servidor", r"(MATRICULA|\bMATR?\b)[^\d\n]{0,12}\d"),
    (
        "cargo_do_servidor",
        r"\b(SECRETARI[OA] (MUNICIPAL|ADJUNT)|SUBSECRETARI[OA]|SUPERINTENDENTE|DIRETORA?|GERENTE|REFERENCIA TECNICA|ASSESSORA?|PRESIDENTE|COORDENADORA?)\b",
    ),
    ("contato", r"(@[A-Z]|\(?\b31\)?\s*\d{4,5}[-.\s]?\d{4})"),
    ("data_da_assinatura", r"(_+/\s*_+/|DATA:?|\d{1,2}/\d{1,2}/20\d\d|\d{1,2} DE [A-Z]+ DE 20\d\d)"),
]
CAMPOS = [(n, re.compile(r)) for n, r in CAMPOS]
VALORES = {"criterio_de_julgamento", "indice_de_reajuste", "plataforma"}
ASSINA = {
    "responsavel_pela_elaboracao",
    "de_acordo_da_superintendencia",
    "ciente_da_subsecretaria",
    "ciente_do_gestor_e_fiscal",
    "aprovacao_do_ordenador",
    "aprovacao",
}
SO_ASSINA = {"data_da_assinatura", "cargo_do_servidor", "nome_e_matricula_do_servidor", "contato"}
EXATO = REVISADO["erro_de_digitacao_no_titulo"]["trocas"]


def agu(pasta):
    """Sequências de 5 palavras dos modelos da AGU (os .docx da pasta), só para comparar."""
    G = set()
    for f in sorted(glob.glob(str(Path(pasta) / "*.docx"))):
        x = zipfile.ZipFile(f).read("word/document.xml").decode("utf8")
        for p in re.findall(r"<w:p[ >].*?</w:p>", x, re.S):
            t = html.unescape("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)))
            k = chave(fichas(t))
            G.update(zip(*[k[i:] for i in range(5)]))
            if 3 < len(k) < 5:
                G.add(k)
    return G


def lei(arquivo):
    t = open(arquivo, encoding="latin-1").read()
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    k = chave(fichas(re.sub(r"\s+", " ", t)))
    return set(zip(*[k[i:] for i in range(5)]))


def parte(k, G):
    g = list(zip(*[k[i:] for i in range(5)])) if len(k) >= 5 else [k]
    return sum(x in G for x in g) / max(1, len(g))


class Nomes:
    """Lista de nomes de servidor, lida de um arquivo JSON fora do git: nomes (expressões que viram {nome}, sem
    diferença de maiúscula), nome_entre_campos (expressões que viram {nome} como estão) e bloco_de_assinatura
    (expressões que tiram a frase inteira)."""

    def __init__(self, arquivo):
        d = json.loads(Path(arquivo).read_text())
        self.nomes = list(d["nomes"])
        self.entre_campos = list(d.get("nome_entre_campos", []))
        self.bloco = re.compile("|".join(["Assinado de forma digital"] + list(d.get("bloco_de_assinatura", []))), re.I)


def limpo(t, campos, nomes):
    """Tira nome, matricula, CPF, e-mail e telefone. Devolve None quando a frase e so bloco de assinatura."""
    if nomes.bloco.search(t):
        return None
    c = list(campos)
    for n in nomes.nomes:
        t, q = re.subn(n, "{nome}", t, flags=re.I)
        if q:
            c.append({"tipo": "nome"})
    for n in nomes.entre_campos:
        t = re.sub(n, "{nome}", t)
    if "{nome}" in t and not any(x["tipo"] == "nome" for x in c):
        c.append({"tipo": "nome"})
    t, q = re.subn(r"\{texto\}@[\w.\-]+\w|[\w.\-]+@[\w.\-]+\w", "{email}", t)
    if q:
        c.append({"tipo": "email"})
    t, q = re.subn(r"\(?\b31\)?\s*(\{numero\}|\d{4,5}[-.\s]?\d{4}\b)", "{telefone}", t)
    if q:
        c.append({"tipo": "telefone"})
    t, q = re.subn(
        r"(?i)(matr[ií]cula:?\s*(?:n[º°o.]*\s*)?)(\d[\d.\-]{3,}|\{numero\}|\{texto\}°?\s*\{numero\})",
        r"\1{matricula}",
        t,
    )
    if q:
        c.append({"tipo": "matricula"})
    t = re.sub(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "{cpf}", t)
    # a lista de campos segue as chaves do texto, na ordem: um campo por chave
    fila = list(c)
    alinhados = []
    for nome in re.findall(r"\{(\w+)\}", t):
        j = next((i for i, x in enumerate(fila) if x["tipo"] == nome), None)
        alinhados.append(fila.pop(j) if j is not None else {"tipo": nome})
    return t, alinhados


TIPO = {
    "tr": "termo_de_referencia",
    "etp": "estudo_tecnico_preliminar",
    "edital": "edital",
    "aviso": "aviso_de_dispensa_eletronica",
}
NOME = REVISADO["nome_do_modelo"]["nomes"]
ORDEM = ["termo_de_referencia", "estudo_tecnico_preliminar", "edital", "aviso_de_dispensa_eletronica"]


def acerta(t):
    for a, b in EXATO.items():
        t = t.replace(a, b)
    return t


PERTO = re.compile(r"(ENTREG|LOCAL|ENDERECO|SITUAD|SEDE|ALMOXARIF|REALIZAD|INSTALAD|PRESTAD)")
COMO = {
    "PORTAL DE COMPRAS PUBLICAS": "Portal de Compras Públicas",
    "PORTALDECOMPRASPUBLICAS": "Portal de Compras Públicas",
    "LICITAR DIGITAL": "Licitar Digital",
    "LICITARDIGITAL": "Licitar Digital",
    "MENOR PRECO": "menor preço",
    "MAIOR DESCONTO": "maior desconto",
    "TECNICA E PRECO": "técnica e preço",
    "MELHOR TECNICA": "melhor técnica",
    "MAIOR LANCE": "maior lance",
    "MAIOR OFERTA": "maior oferta",
    "MAIOR RETORNO": "maior retorno",
    "IGPM": "IGP-M",
}
DIAS = re.compile(r"(\d{1,3})\s*(\([^)]*\))?\s*(DIAS( UTEIS| CORRIDOS)?|HORAS|MESES|MES|ANOS?)\b")
PCT = re.compile(r"\d+([.,]\d+)?\s*%")


def valor_de(nome, m, u):
    """valor lido no campo. None quando o campo nao tem valor que se compare."""
    if nome in VALORES:
        v = re.sub(r"\s+", " ", m[1])
        return COMO.get(v, v)
    if nome.startswith("prazo_"):
        z = list(DIAS.finditer(u[m.start() : m.end() + 12]))
        return f"{int(z[-1][1])} {z[-1][3].lower().replace('uteis', 'úteis')}" if z else None
    if nome.startswith("percentual_"):
        z = list(PCT.finditer(m[0]))
        return z[-1][0].replace(" ", "") if z else None
    if nome in (
        "valor",
        "dotacao_orcamentaria",
        "fonte_de_recursos",
        "numero_do_processo",
        "numero_do_documento",
        "data_da_sessao",
    ):
        return re.sub(r"\D", "", m[0])
    if nome in ("codigo_do_item", "quantidade"):
        return re.findall(r"\d[\d.]*", m[0])[-1]
    if nome in ("unidade_solicitante", "local_de_entrega_ou_execucao"):
        return re.sub(r"\W+", " ", m[0])[:34].strip()
    return None


def campos_da(textos):
    """Campo entra quando aparece em metade ou mais dos documentos que tem a secao (minimo 2) e muda de um para outro.
    O campo com o mesmo valor em 90% ou mais dos documentos e texto fixo e nao entra."""
    n = len(textos)
    C = Counter()
    V = defaultdict(Counter)
    for t in textos:
        u = sa(t)
        for nome, r in CAMPOS:
            m = list(r.finditer(u))
            if nome == "local_de_entrega_ou_execucao":  # endereco do rodape da TransCon nao e local de entrega
                m = [
                    x
                    for x in m
                    if not u[x.start() :].startswith(("AVENIDA BABITA", "AV. BABITA", "RUA BABITA"))
                    or PERTO.search(u[max(0, x.start() - 100) : x.start()])
                ]
            if m:
                C[nome] += 1
            for v in sorted({valor_de(nome, x, u) for x in m} - {None}):
                V[nome][v] += 1  # ordem fixa: o desempate do most_common depende dela
    R = []
    for nome, _ in CAMPOS:
        if C[nome] < max(2, n / 2):
            continue
        if nome not in VALORES and V[nome] and V[nome].most_common(1)[0][1] >= 0.9 * C[nome]:
            continue
        e = {"nome": nome, "documentos": C[nome]}
        if nome in VALORES or nome.startswith(("prazo_", "percentual_")):
            e["valores_vistos"] = [{"valor": v, "documentos": q} for v, q in V[nome].most_common(5)]
        R.append(e)
    return R


def frases_de(F, A, L, cont, nomes):
    R = []
    fora = 0
    for f in F:
        z = limpo(f["texto"], f["campos"], nomes)
        if z is None:
            cont["bloco de assinatura"] += 1
            continue
        t, c = z
        k = chave(fichas(re.sub(r"\{\w+\}", "", t)))
        cont["frases"] += 1
        if len(k) >= 5 and parte(k, A) >= 0.6 and parte(k, L) < 0.6:
            fora += 1
            cont["agu"] += 1
            continue
        e = {"texto": t, "documentos": f["documentos"]}
        if c:
            e["campos"] = c
        R.append(e)
    return R, fora


def por(D, tem, chv):
    """Conta a secao por secretaria ou modalidade, so quando a estrutura junta mais de uma."""
    T = Counter(d[chv] or "sem modalidade no arquivo" for d in D)
    if len(T) < 2:
        return None
    Q = Counter(d[chv] or "sem modalidade no arquivo" for d in D if d["id"] + d["origem"] in tem)
    return {k: {"documentos": Q[k], "de": T[k]} for k, _ in T.most_common()}


def documento(d, DOC):
    x = DOC.get(d["id"], {})
    return {
        "id": d["id"],
        "origem": d["origem"],
        "secretaria": d["secretaria"],
        "modalidade": d["modalidade"],
        "leitura": d["extracao"],
        "paginas": d["paginas"],
        "sha256": x.get("sha"),
    }


REGRAS = {
    "secao": "A seção entra no modelo quando aparece em 10% ou mais dos documentos da estrutura, e em pelo menos 2. O resto fica em titulos_raros.",
    "frase": "A frase entra quando aparece em metade ou mais dos documentos que têm a seção, e em pelo menos 3. O que muda de um documento para outro vira campo entre chaves.",
    "campo": "O campo entra quando aparece em metade ou mais dos documentos que têm a seção, em pelo menos 2, e muda de um documento para outro. O critério de julgamento, o índice de reajuste e a plataforma entram sempre, com os valores vistos.",
    "fora": "Nome, matrícula, CPF, e-mail e telefone viram campo. Frase que coincide com os modelos da AGU e não é texto da Lei 14.133 fica fora, e a seção guarda só a quantidade.",
}


def escreve(R, todos, DOC, pasta_agu, arquivo_lei, nomes, versao):
    """R: {estrutura: resultado de modelo.monta}. todos: a lista do secoes.json. DOC: {id: documento do docs.json}.
    Devolve o dicionário do arquivo de dados e a contagem de frases."""
    A = agu(pasta_agu)
    L = lei(arquivo_lei)
    cont = Counter()
    mod = []
    for e in sorted(R, key=lambda e: (ORDEM.index(TIPO[R[e]["tipo"]]), -R[e]["documentos"], e)):
        r = R[e]
        D = r["D"]
        P = M.secoes_da_estrutura(r["tipo"], D)
        lit = defaultdict(Counter)
        for X in P:
            for l in X:
                lit[l[0]][l[1]] += 1
        secs = []
        for o, s in enumerate(r["secoes"], 1):
            F, fora = frases_de([] if s["chave"] in ASSINA else s["frases"], A, L, cont, nomes)
            g = defaultdict(Counter)
            for t, q in lit[s["chave"]].items():
                g[M.norma(t)][t] += q
            vistos = sorted(((c.most_common(1)[0][0], sum(c.values())) for c in g.values()), key=lambda z: -z[1])
            cs = campos_da(["\n".join(i) for i in s["_itens"].values()])
            if s["chave"] not in ASSINA:
                cs = [c for c in cs if c["nome"] not in SO_ASSINA]
            x = {
                "ordem": o,
                "chave": s["chave"],
                "titulo": acerta(s["titulo"]),
                "documentos": s["documentos"],
                "titulos_vistos": [{"titulo": t, "documentos": q} for t, q in vistos],
            }
            for nome, chv in (("por_secretaria", "secretaria"), ("por_modalidade", "modalidade")):
                z = por(D, set(s["_tem"]), chv)
                if z:
                    x[nome] = z
            x["frases"] = F
            x["campos"] = cs
            if fora:
                x["frases_fora_por_coincidir_com_a_agu"] = fora
            secs.append(x)
        AF, af = frases_de(r["abertura"]["frases"], A, L, cont, nomes)
        ab = {"documentos": r["abertura"]["documentos"], "frases": AF}
        if af:
            ab["frases_fora_por_coincidir_com_a_agu"] = af
        mod.append(
            {
                "id": e,
                "tipo": TIPO[r["tipo"]],
                "nome": NOME[e],
                "documentos": r["documentos"],
                "avulsos": sum(d["origem"] == "avulso" for d in D),
                "embutidos": sum(d["origem"] != "avulso" for d in D),
                "secretarias": dict(Counter(d["secretaria"] for d in D).most_common()),
                "modalidades": dict(Counter(d["modalidade"] or "sem modalidade no arquivo" for d in D).most_common()),
                "abertura": ab,
                "secoes": secs,
                "titulos_raros": [
                    {"titulo": t, "documentos": q} for t, q in sorted(r["raras"].items(), key=lambda z: (-z[1], z[0]))
                ],
                "fontes": [documento(d, DOC) for d in sorted(D, key=lambda d: d["id"])],
            }
        )
    E = estruturas(todos)
    propria = []
    for i, e in E.items():
        if not e:
            d = todos[i]
            propria.append(
                {
                    "tipo": TIPO[d["tipo"]],
                    **documento(d, DOC),
                    "titulos": [acerta(M.titulo_limpo(s["titulo"])) for s in d["secoes"]],
                }
            )
    T = Counter()
    for m in mod:
        T[m["tipo"]] += m["documentos"]
    for d in propria:
        T[d["tipo"]] += 1
    J = {
        "versao": versao,
        "orgao": "contagem",
        "documentos_por_tipo": {k: T[k] for k in ORDEM},
        "regras": REGRAS,
        "modelos": mod,
        "estrutura_propria": sorted(propria, key=lambda d: (ORDEM.index(d["tipo"]), d["id"])),
    }
    return J, cont
