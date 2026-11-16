"""Os candidatos de 2024 e os links de rede social que cada um declarou ao TSE (método, seção 4 e 6).

Adaptado de dados/prospeccao/tse_redes_mg.py: aquele script só contava, e este grava nome, SQ_CANDIDATO e link.
Entrada: consulta_cand_2024.zip e rede_social_candidato_2024.zip, de
https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/ (um CSV por UF dentro de cada zip, em latin-1).
Nenhum perfil de rede social é aberto: o canal sai só do texto do link. CPF, e-mail e título de eleitor não são lidos.

    python -m contato.fontes.tse baixar --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from contato import db, envio, nao_contatar
from contato.fontes import comum

URL_BASE = "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/"
ZIP_CANDIDATOS = "consulta_cand_2024.zip"
ZIP_REDES = "rede_social_candidato_2024.zip"
FONTE = "tse_2024"
URL_DATASET = "https://dadosabertos.tse.jus.br/dataset/candidatos-2024"
ELEITO = ("ELEITO", "ELEITO POR QP", "ELEITO POR MÉDIA")
BASE_LEGAL_VENDA = "legitimo_interesse_LIA_v1"
CARGO_PAPEL_ELEITO = {"11": "prefeito", "12": "vice", "13": "vereador"}

KW = [
    ("whatsapp", ["wa.me", "whatsapp", "whastsapp", "whatsap", "w.app", "wa.link"]),
    ("instagram", ["instag", "instragr", "instrag", "instrgr", "intagr", "inatagr", "isntagr", "istagr", "instgr", "ig.me", "instagr.am"]),
    ("facebook", ["faceb", "facbo", "facdb", "dacebook", "fecebook", "fb.com", "fb.me", "fb.watch"]),
    ("tiktok", ["tiktok", "tictok", "tictoc", "titok", "tik tok", "tiktoc", "ktok.com"]),
    ("youtube", ["youtube", "youtu.be", "yotube", "youtub"]),
    ("x_twitter", ["twitter", "twiter", "twiiter"]),
    ("threads", ["threads.net", "threads.com", "threands"]),
    ("linkedin", ["linkedin", "lnkd.in"]),
    ("kwai", ["kwai"]),
    ("telegram", ["telegram", "telegran"]),
    ("agregador_links", ["linktr", "linkr.bio", "link.ee", "linklist", "taplink", "beacons.ai", "bio.link", "lnk.bio", "linkbio"]),
]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
TLD = {"com", "net", "org", "info", "site", "online", "app", "art", "blog", "live", "store", "shop", "link", "bio", "page",
       "digital", "tech", "social", "club", "xyz", "top", "website", "space", "pro", "vip", "ong", "adv", "eco", "edu"}
# Nomes de município que o TSE escreve diferente do IBGE (achados na carga de 28/10/2026, 3 das 853 cidades).
ALIAS_MUNICIPIO = {"DONA EUSEBIA": "DONA EUZEBIA", "BARAO DE MONTE ALTO": "BARAO DO MONTE ALTO", "SAO THOME DAS LETRAS": "SAO TOME DAS LETRAS"}
CANAL_DO_PORTA = {"instagram": "instagram", "facebook": "facebook", "whatsapp": "whatsapp", "linkedin": "linkedin"}


def baixar(pasta: Path) -> None:
    for nome in (ZIP_CANDIDATOS, ZIP_REDES):
        comum.baixar(URL_BASE + nome, pasta / "tse" / nome)


def _linhas(caminho: Path, nome_csv: str) -> Iterator[dict]:
    with zipfile.ZipFile(caminho) as z, z.open(nome_csv) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin1", newline=""), delimiter=";")


def papel_publico(cargo: str, situacao: str) -> str | None:
    """O papel da tabela do desenho A.6. None quando a candidatura não foi a voto (#NULO) ou o cargo não é de prefeito, vice e vereador."""
    if situacao in ELEITO:
        return CARGO_PAPEL_ELEITO.get(cargo)
    if cargo not in CARGO_PAPEL_ELEITO:
        return None
    if situacao == "SUPLENTE":
        return "suplente"
    if situacao == "NÃO ELEITO":
        return "nao_eleito"
    return None


def ler_candidatos(pasta: Path, uf: str = "MG") -> dict[str, dict]:
    """Uma linha por SQ_CANDIDATO, com a situação do último turno. Não lê CPF, e-mail nem título."""
    candidatos: dict[str, dict] = {}
    for d in _linhas(pasta / "tse" / ZIP_CANDIDATOS, f"consulta_cand_2024_{uf}.csv"):
        sq = d["SQ_CANDIDATO"]
        atual = candidatos.get(sq)
        if atual is not None and int(d["NR_TURNO"]) <= atual["turno"]:
            continue
        candidatos[sq] = {
            "sq": sq,
            "turno": int(d["NR_TURNO"]),
            "sg_ue": d["SG_UE"],
            "nm_ue": d["NM_UE"],
            "cd_cargo": d["CD_CARGO"],
            "cargo": d["DS_CARGO"],
            "nome": (d["NM_URNA_CANDIDATO"] or d["NM_CANDIDATO"]).strip(),
            "nome_completo": d["NM_CANDIDATO"].strip(),
            "situacao": d["DS_SIT_TOT_TURNO"],
            "papel": papel_publico(d["CD_CARGO"], d["DS_SIT_TOT_TURNO"]),
        }
    return candidatos


def _host(valor: str) -> tuple[str, str]:
    i = valor.find("http")
    s = valor[i:] if i >= 0 else "http://" + valor.lstrip("*'¿ -")
    s = s.split()[0] if s.split() else s
    try:
        host = (urlparse(s).hostname or "").lower()
    except ValueError:
        host = ""
    return re.sub(r"^(www\d?|ww|m|mobile|web|pt-br|pt|br|l|mbasic)\.", "", host).rstrip("."), s


def classificar_link(url: str) -> str:
    """A rede do link (instagram, facebook, whatsapp, linkedin, tiktok, youtube, x_twitter, site_proprio e outras), só pelo texto."""
    v = url.strip().lower()
    if not v:
        return "sem_endereco_reconhecivel"
    host, s = _host(v)
    if "safelinks.protection.outlook.com" in host:
        alvo = parse_qs(urlparse(s).query).get("url")
        if alvo:
            return classificar_link(unquote(alvo[0]))
    if EMAIL.fullmatch(v) or host in ("gmail.com", "hotmail.com", "yahoo.com.br", "outlook.com"):
        return "email_no_campo"
    if host in ("m.me", "fb"):
        return "facebook"
    if host in ("threads", "threads.net", "threads.com"):
        return "threads"
    if host == "t.me":
        return "telegram"
    if host in ("x.com", "twitter.com") or host.endswith(".x.com"):
        return "x_twitter"
    for categoria, palavras in KW:
        if any(p in v for p in palavras):
            return categoria
    if re.search(r"\.(gov|leg|jus|mp|def)\.br$", host):
        return "site_publico"
    if re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", host or "") and (host.rsplit(".", 1)[-1] in TLD or len(host.rsplit(".", 1)[-1]) == 2):
        return "site_proprio"
    return "sem_endereco_reconhecivel"


RESERVADOS = {"p", "reel", "reels", "explore", "stories", "tv", "share", "sharer", "sharer.php", "groups", "pages", "watch",
              "hashtag", "login", "accounts", "story.php", "photo", "photo.php", "permalink.php", "events", "people"}


def endereco_da_porta(canal: str, url: str) -> str | None:
    """O endereço no formato da porta: perfil em minúsculas e sem @, telefone só com dígitos. None quando o link não aponta para um perfil."""
    host, s = _host(url.strip())
    caminho = [p for p in urlparse(s).path.split("/") if p]
    if canal == "instagram":
        if caminho and caminho[0].lower() not in RESERVADOS:
            handle = unquote(caminho[0]).lstrip("@").strip().lower()
        else:
            m = re.search(r"instagram\.com/@?([a-z0-9._]+)", url.lower())
            handle = m.group(1) if m else ""
        if handle in RESERVADOS:  # link de post, reel ou story: não aponta para um perfil
            return None
        return handle if re.fullmatch(r"[a-z0-9._]{1,30}", handle or "") else None
    if canal == "facebook":
        if caminho and caminho[0].lower() == "profile.php":
            ident = parse_qs(urlparse(s).query).get("id")
            return f"profile.php?id={ident[0]}" if ident and ident[0].isdigit() else None
        if caminho and caminho[0].lower() not in RESERVADOS:
            handle = unquote(caminho[0]).lstrip("@").strip().lower()
            return handle if re.fullmatch(r"[a-z0-9._-]{1,80}", handle) else None
        return None
    if canal == "whatsapp":
        numero = None
        if host == "wa.me" and caminho:
            numero = caminho[0]
        else:
            alvo = parse_qs(urlparse(s).query).get("phone")
            numero = alvo[0] if alvo else None
        if not numero:
            return None
        normal = nao_contatar.normalizar_numero(numero)
        return normal if len(normal) in (10, 11) and not (len(normal) == 10 and normal[2] in "6789") else None
    if canal == "linkedin":
        if len(caminho) >= 2 and caminho[0].lower() in ("in", "company"):
            return f"{caminho[0].lower()}/{unquote(caminho[1]).lower()}"
        return None
    return None


def ler_links(pasta: Path, uf: str = "MG") -> list[dict]:
    """Um dicionário por link declarado: sq, url, rede (a classificação) e endereco (None quando o canal não cabe em porta)."""
    saida = []
    for d in _linhas(pasta / "tse" / ZIP_REDES, f"rede_social_candidato_2024_{uf}.csv"):
        url = d["DS_URL"].strip()
        rede = classificar_link(url)
        canal = CANAL_DO_PORTA.get(rede)
        saida.append({"sq": d["SQ_CANDIDATO"], "url": url, "rede": rede, "canal": canal,
                      "endereco": endereco_da_porta(canal, url) if canal else None})
    return saida


PAPEIS_TSE = frozenset({"prefeito", "vice", "vereador", "nao_eleito", "suplente"})


def papeis_da_instancia(instancia: str) -> set[str]:
    """Os papéis do TSE que a instância grava.

    A venda grava os cinco: os eleitos, os não eleitos e os suplentes (16/11/2026). Gravar não libera mensagem, porque
    o envio continua recusando a venda para nao_eleito e suplente (envio.PAPEIS_NUNCA_NA_VENDA, em conferir_linha_legal).
    O partido não grava o agente público que a linha legal proíbe no envio (envio.PAPEIS_NUNCA_NO_PARTIDO)."""
    if instancia == "venda":
        return set(PAPEIS_TSE)
    return set(PAPEIS_TSE - set(envio.PAPEIS_NUNCA_NO_PARTIDO))


def _orgaos_por_cidade(con: db.Conexao) -> dict[tuple[str, str], list[str]]:
    achados: dict[tuple[str, str], list[str]] = {}
    for linha in con.execute("SELECT cnpj, ibge, tipo FROM orgao WHERE tipo IN ('prefeitura', 'camara') ORDER BY cnpj"):
        achados.setdefault((linha["ibge"], linha["tipo"]), []).append(linha["cnpj"])
    return achados


def mapa_sg_ue(con: db.Conexao, candidatos: dict[str, dict]) -> dict[str, str]:
    """SG_UE do TSE para o código IBGE, casando o NM_UE com o nome do município sem acento e em maiúsculas (como o item 9 do método)."""
    por_nome: dict[str, list[str]] = {}
    for linha in con.execute("SELECT ibge, nome FROM municipio"):
        por_nome.setdefault(comum.sem_acento(linha["nome"]), []).append(linha["ibge"])
    mapa: dict[str, str] = {}
    for c in candidatos.values():
        if c["sg_ue"] in mapa:
            continue
        nome = comum.sem_acento(c["nm_ue"])
        ibges = por_nome.get(ALIAS_MUNICIPIO.get(nome, nome), [])
        if len(ibges) == 1:
            mapa[c["sg_ue"]] = ibges[0]
    return mapa


def carregar(con: db.Conexao, instancia: str, candidatos: dict[str, dict], links: list[dict]) -> dict[str, int]:
    """Grava as pessoas dos papéis da instância e os links que cabem em porta. Rodar de novo não duplica (fonte + SQ_CANDIDATO)."""
    papeis = papeis_da_instancia(instancia)
    agora = db.agora_iso()
    mapa = mapa_sg_ue(con, candidatos)
    orgaos = _orgaos_por_cidade(con)
    base_legal = BASE_LEGAL_VENDA if instancia == "venda" else None
    contagem: Counter = Counter()
    sem_cidade = {c["sg_ue"] for c in candidatos.values() if c["sg_ue"] not in mapa}
    contagem["ues_sem_cidade"] = len(sem_cidade)
    with db.escrever(con):
        for ue, ibge in mapa.items():
            con.execute("UPDATE municipio SET sg_ue_tse = %s WHERE ibge = %s", (ue, ibge))
        ids: dict[str, int] = {}
        for c in candidatos.values():
            if c["papel"] is None:
                contagem["sem_papel"] += 1
                continue
            if c["papel"] not in papeis:
                contagem["fora_da_instancia"] += 1
                continue
            ibge = mapa.get(c["sg_ue"])
            if ibge is None:
                contagem["sem_cidade"] += 1
                continue
            tipo_orgao = {"prefeito": "prefeitura", "vice": "prefeitura", "vereador": "camara"}.get(c["papel"])
            candidatos_orgao = orgaos.get((ibge, tipo_orgao), []) if tipo_orgao else []
            cnpj = candidatos_orgao[0] if len(candidatos_orgao) == 1 else None
            con.execute(
                "INSERT INTO pessoa (cnpj_orgao, ibge, nome, cargo, papel_publico, fonte, id_fonte, url_fonte, base_legal, lido_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET cnpj_orgao = excluded.cnpj_orgao, "
                "ibge = excluded.ibge, nome = excluded.nome, cargo = excluded.cargo, papel_publico = excluded.papel_publico, "
                "url_fonte = excluded.url_fonte, base_legal = excluded.base_legal, lido_em = excluded.lido_em",
                (cnpj, None if cnpj else ibge, c["nome"], c["cargo"], c["papel"], FONTE, c["sq"], URL_DATASET, base_legal, agora),
            )
            ids[c["sq"]] = con.execute(
                "SELECT id FROM pessoa WHERE fonte = %s AND id_fonte = %s", (FONTE, c["sq"])
            ).fetchone()[0]
            contagem[f"pessoa_{c['papel']}"] += 1
        vistas: set[tuple[int, str, str]] = set()
        for link in links:
            pessoa_id = ids.get(link["sq"])
            if pessoa_id is None:
                contagem["link_de_pessoa_fora"] += 1
            elif link["endereco"] is None:
                contagem["link_sem_canal_de_porta"] += 1
            elif (pessoa_id, link["canal"], link["endereco"]) in vistas:
                contagem["link_repetido_da_mesma_pessoa"] += 1
            else:
                vistas.add((pessoa_id, link["canal"], link["endereco"]))
                con.execute(
                    "INSERT INTO porta (pessoa_id, canal, endereco, origem, fonte_url, lido_em) VALUES (%s, %s, %s, 'tse_2024', %s, %s) "
                    "ON CONFLICT (pessoa_id, canal, endereco) WHERE pessoa_id IS NOT NULL DO UPDATE SET "
                    "fonte_url = excluded.fonte_url, lido_em = excluded.lido_em",
                    (pessoa_id, link["canal"], link["endereco"], link["url"], agora),
                )
                contagem[f"porta_{link['canal']}"] += 1
        comum.gravar_marca(con, FONTE, comum.hoje())
        comum.gravar_contagem(con, "tse_2024.candidatos_lidos", len(candidatos))
        comum.gravar_contagem(con, "tse_2024.links_lidos", len(links))
    return dict(contagem)


def contar_links(links: list[dict]) -> dict[str, int]:
    return dict(Counter(link["rede"] for link in links))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.tse")
    parser.add_argument("comando", choices=("baixar", "contar"))
    parser.add_argument("--uf", default="MG")
    parser.add_argument("--pasta-dados", default=None)
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    if args.comando == "baixar":
        baixar(pasta)
    candidatos, links = ler_candidatos(pasta, args.uf), ler_links(pasta, args.uf)
    print(f"tse_2024: {len(candidatos)} candidatos, {len(links)} links, {contar_links(links)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
