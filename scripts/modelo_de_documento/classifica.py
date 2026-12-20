"""O que cada arquivo é, lido do próprio texto (o rótulo do portal erra): tipo, secretaria, modalidade e número."""

import re
import unicodedata


def sa(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).upper()


def tipo(t):
    L = [x for x in (re.sub(r"\s+", " ", l).strip() for l in sa(t).splitlines()) if x]
    cab = "\n".join(L[:60])
    ini = "\n".join(L[:25])
    if len(L) < 3:
        cab = ini = sa(t)[:1500]
    m = re.search(r"ATO DE AUTORIZACAO|AUTORIZACAO DA AUTORIDADE COMPETENTE|RATIFICA|PARECER TECNICO|EXTRATO D", ini)
    if m and len(t) < 12000:
        if m[0] == "RATIFICA":
            return "ratificacao"
        if m[0].startswith(("ATO DE", "AUTORIZACAO DA")):
            return "autorizacao"
        return "outro"
    if re.search(r"^ERRATA|\nERRATA (N|AO|EDITAL)", ini):
        return "errata"
    pos = {}
    for k, p in dict(
        edital=r"\b(MINUTA D[EO] )?EDITAL( DE (LICITACAO|CREDENCIAMENTO|CHAMAMENTO|PREGAO|CONCORRENCIA)\w*| NUMERO| N| PROCESSO| CREDENCIAMENTO|\n)|\bCONCORRENCIA (ELETR\w+|PRESENCIAL|PUBLICA) N|\bPREGAO ELETR\w+ N|PROCESSO LICITATORIO N|^CREDENCIAMENTO N|CHAMADA PUBLICA N|CHAMAMENTO PUBLICO N",
        aviso=r"AVISO (DE )?DISPENSA|AVISO DE CONTRATACAO DIRETA",
        tr=r"TERMO DE REFERENCIA|PROJETO BASICO",
        etp=r"ESTUDO TECNICO PRELIMINAR",
        dfd=r"FORMALIZACAO D[AE] DEMANDA",
        riscos=r"(MAPA|GERENCIAMENTO) DE RISCOS",
        ata=r"^ATA DE REGISTRO|\nATA DE REGISTRO DE PRECOS N",
    ).items():
        m = re.search(p, cab)
        if m:
            pos[k] = m.start()
    if not pos:
        return "outro"
    a = min(pos, key=pos.get)
    return a


def secretaria(t):
    c = sa(t)[:6000]
    for nome, p in [
        ("TransCon", r"TRANSCON\b"),
        ("PARC", r"AUTARQUIA MUNICIPAL DE P(ARQUES|RACAS)|CONPARQ|\bPARC\b"),
        ("Educação", r"SECRETARIA MUNICIPAL DE EDUCACAO"),
        ("Serviços Urbanos", r"SECRETARIA MUNICIPAL (DE )?SERVICOS URBANOS|SMSU"),
        ("Obras", r"SECRETARIA MUNICIPAL DE OBRAS|SEMOBS"),
        ("Saúde", r"SECRETARIA MUNICIPAL DE SAUDE|FUNDO MUNICIPAL DE SAUDE"),
        (
            "Licitação e Contratos",
            r"SECRETARIA MUNICIPAL DE LICITACAO E CONTRATOS|SUBSECRETARIA DE LICITACAO E CONTRATOS",
        ),
        ("Habitação", r"SECRETARIA MUNICIPAL DE HABITACAO"),
        ("Procuradoria", r"PROCURADORIA-GERAL"),
    ]:
        m = re.search(p, c[:2500])
        if m:
            yield m.start(), nome


def sec(t):
    x = sorted(secretaria(t))
    return x[0][1] if x else None


def modalidade(t):
    c = re.sub(r"\s+", " ", sa(t)[:5000])
    r = []
    for nome, p in [
        ("concorrência eletrônica", r"CONCORRENCIA ELETR"),
        ("concorrência presencial", r"CONCORRENCIA (PRESENCIAL|PUBLICA)"),
        ("pregão eletrônico", r"PREGAO ELETR"),
        ("pregão presencial", r"PREGAO PRESENCIAL"),
        ("credenciamento", r"CREDENCIAMENTO N|EDITAL (DE )?CREDENCIAMENTO"),
        ("dispensa eletrônica", r"DISPENSA ELETR"),
        ("chamamento", r"CHAMAMENTO PUBLICO|CHAMADA PUBLICA"),
        ("leilão", r"\bLEILAO "),
    ]:
        m = re.search(p, c)
        if m:
            r.append((m.start(), nome))
    return min(r)[1] if r else None


def classifica(docs, txt):
    """Grava tipo, secretaria e modalidade em cada documento, lidos do texto em txt/<id>.txt."""
    for d in docs:
        t = (txt / f"{d['id']}.txt").read_text()
        d["tipo"] = tipo(t)
        d["secretaria"] = sec(t)
        d["modalidade"] = modalidade(t) if d["tipo"] in ("edital", "aviso") else None
