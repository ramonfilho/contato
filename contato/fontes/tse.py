"""Os candidatos das eleições do TSE e os links de rede social que cada um declarou (método, seção 4 e 6).

Adaptado de dados/prospeccao/tse_redes_mg.py: aquele script só contava, e este grava nome, SQ_CANDIDATO e link.
Entrada: consulta_cand_<ano>.zip e rede_social_candidato_<ano>.zip de cada eleição de ELEICOES, de
https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/ (um CSV por UF dentro de cada zip, em latin-1).
As eleições são duas: a municipal de 2024 (prefeito, vice e vereador) e a geral de 2022 (presidente, governador,
senador, deputado federal, estadual e distrital), que entrou em 16/11/2026. Na municipal, o candidato fica ligado à
cidade ou ao órgão dela. Na geral, ele fica ligado ao estado (pessoa.uf, migração 0002), e o presidente e o vice ao
Brasil inteiro (uf BR, o CSV consulta_cand_2022_BR.csv). O Distrito Federal não tem eleição municipal, então no DF só
a geral é lida.
Quem cada instância guarda (16/11/2026): o partido guarda todo candidato que foi a voto, eleito ou não, das duas
eleições. A venda guarda só quem foi eleito e ocupa o cargo: prefeito, vice e vereador de 2024, e presidente,
vice-presidente, governador, vice, senador e deputado de 2022 (PAPEIS_DA_VENDA). Guardar não libera mensagem:
contato/envio.py continua recusando o que a linha legal proíbe em cada instância, e na venda
também os cargos da trava (envio.PAPEIS_FORA_DA_VENDA).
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
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from contato import db
from contato.fontes import comum

URL_BASE = "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/"
# A unidade eleitoral da eleição de presidente e vice: o TSE grava SG_UE BR e o CSV consulta_cand_<ano>_BR.csv.
UE_NACIONAL = "BR"
# A UF sem eleição municipal: Brasília não tem prefeito nem vereador, e o zip de 2024 não tem o CSV do DF.
SEM_ELEICAO_MUNICIPAL = ("DF",)


@dataclass(frozen=True)
class Eleicao:
    """Uma eleição do TSE: o ano e o tipo (municipal ou geral). Os nomes dos zips, da fonte e do conjunto saem do ano."""

    ano: int
    tipo: str

    @property
    def fonte(self) -> str:
        """O valor de pessoa.fonte, de forma_de_contato.origem e da marca em identidade_do_banco_e_ponto_de_parada_de_cada_fonte: tse_2024, tse_2022."""
        return f"tse_{self.ano}"

    @property
    def zip_candidatos(self) -> str:
        return f"consulta_cand_{self.ano}.zip"

    @property
    def zip_redes(self) -> str:
        return f"rede_social_candidato_{self.ano}.zip"

    @property
    def url_dataset(self) -> str:
        return f"https://dadosabertos.tse.jus.br/dataset/candidatos-{self.ano}"

    def tem(self, uf: str) -> bool:
        """Se a eleição tem candidatos na UF: a municipal em toda UF menos o DF, a geral em toda UF e no BR."""
        if self.tipo == "municipal":
            return uf in comum.UF_CODIGO and uf not in SEM_ELEICAO_MUNICIPAL
        return uf in comum.UF_CODIGO or uf == UE_NACIONAL


MUNICIPAL_2024 = Eleicao(2024, "municipal")
GERAL_2022 = Eleicao(2022, "geral")
ELEICOES = (MUNICIPAL_2024, GERAL_2022)
# Os nomes da eleição municipal de 2024, que eram os únicos antes de 16/11/2026.
ZIP_CANDIDATOS = MUNICIPAL_2024.zip_candidatos
ZIP_REDES = MUNICIPAL_2024.zip_redes
FONTE = MUNICIPAL_2024.fonte
URL_DATASET = MUNICIPAL_2024.url_dataset
ELEITO = ("ELEITO", "ELEITO POR QP", "ELEITO POR MÉDIA")
BASE_LEGAL_VENDA = "legitimo_interesse_LIA_v1"
# O papel do eleito por CD_CARGO. Os códigos 11 a 13 são da eleição municipal e os 1 a 10 da geral. O 1º e o 2º
# suplente de senador (9 e 10) saem "ELEITO" quando o senador da chapa ganha, e continuam suplentes.
CARGO_PAPEL_ELEITO = {
    "11": "prefeito", "12": "vice", "13": "vereador",
    "1": "presidente", "2": "vice_presidente", "3": "governador", "4": "vice_governador", "5": "senador",
    "6": "deputado_federal", "7": "deputado_estadual", "8": "deputado_distrital", "9": "suplente", "10": "suplente",
}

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
    for eleicao in ELEICOES:
        for nome in (eleicao.zip_candidatos, eleicao.zip_redes):
            comum.baixar(URL_BASE + nome, pasta / "tse" / nome)


def eleicoes_da_uf(uf: str) -> tuple[Eleicao, ...]:
    """As eleições que têm candidatos na UF, na ordem de ELEICOES. No DF só a geral, no BR só a de presidente."""
    return tuple(eleicao for eleicao in ELEICOES if eleicao.tem(uf))


def _linhas(caminho: Path, nome_csv: str) -> Iterator[dict]:
    with zipfile.ZipFile(caminho) as z, z.open(nome_csv) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin1", newline=""), delimiter=";")


def papel_publico(cargo: str, situacao: str) -> str | None:
    """O papel da tabela do desenho A.6. None quando a candidatura não foi a voto (#NULO), parou no 2º turno sem a linha
    do 2º turno, ou o cargo não está em CARGO_PAPEL_ELEITO."""
    if situacao in ELEITO:
        return CARGO_PAPEL_ELEITO.get(cargo)
    if cargo not in CARGO_PAPEL_ELEITO:
        return None
    if situacao == "SUPLENTE":
        return "suplente"
    if situacao == "NÃO ELEITO":
        return "nao_eleito"
    return None


def ler_candidatos(pasta: Path, uf: str = "MG", eleicao: Eleicao = MUNICIPAL_2024) -> dict[str, dict]:
    """Uma linha por SQ_CANDIDATO, com a situação do último turno. Não lê CPF, e-mail nem título."""
    candidatos: dict[str, dict] = {}
    for d in _linhas(pasta / "tse" / eleicao.zip_candidatos, f"consulta_cand_{eleicao.ano}_{uf}.csv"):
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
        normal = comum.normalizar_numero(numero)
        return normal if len(normal) in (10, 11) and not (len(normal) == 10 and normal[2] in "6789") else None
    if canal == "linkedin":
        if len(caminho) >= 2 and caminho[0].lower() in ("in", "company"):
            return f"{caminho[0].lower()}/{unquote(caminho[1]).lower()}"
        return None
    return None


def ler_links(pasta: Path, uf: str = "MG", eleicao: Eleicao = MUNICIPAL_2024) -> list[dict]:
    """Um dicionário por link declarado: sq, url, rede (a classificação) e endereco (None quando o canal não cabe em porta)."""
    saida = []
    for d in _linhas(pasta / "tse" / eleicao.zip_redes, f"rede_social_candidato_{eleicao.ano}_{uf}.csv"):
        url = d["DS_URL"].strip()
        rede = classificar_link(url)
        canal = CANAL_DO_PORTA.get(rede)
        saida.append({"sq": d["SQ_CANDIDATO"], "url": url, "rede": rede, "canal": canal,
                      "endereco": endereco_da_porta(canal, url) if canal else None})
    return saida


PAPEIS_TSE = frozenset(CARGO_PAPEL_ELEITO.values()) | {"nao_eleito", "suplente"}
# Os eleitos que ocupam o cargo, o presidente e o vice-presidente incluídos (uf BR, desde a v0.5.4). Ficam fora o
# suplente (o de vereador, o de deputado e o de senador, que sai "ELEITO" junto com a chapa) e o não eleito.
PAPEIS_DA_VENDA = frozenset({
    "prefeito", "vice", "vereador",
    "presidente", "vice_presidente",
    "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
})


def papeis_da_instancia(instancia: str) -> set[str]:
    """Os papéis do TSE que a instância grava (16/11/2026).

    A venda grava só os eleitos que ocupam o cargo (PAPEIS_DA_VENDA). O partido grava todos os papéis do TSE, prefeito
    e vice incluídos, e quem decide o contato é o envio: envio.conferir_linha_legal continua recusando no partido o
    agente público de envio.PAPEIS_NUNCA_NO_PARTIDO e, na venda, o papel de envio.PAPEIS_NUNCA_NA_VENDA."""
    if instancia == "venda":
        return set(PAPEIS_DA_VENDA)
    return set(PAPEIS_TSE)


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


def _lugar_municipal(c: dict, mapa: dict[str, str], orgaos: dict[tuple[str, str], list[str]]) -> tuple | None:
    """(cnpj_orgao, ibge, uf) do candidato da eleição municipal: o órgão quando a cidade tem um só do tipo do papel,
    senão a cidade. None quando a cidade do TSE não casou com nenhum município."""
    ibge = mapa.get(c["sg_ue"])
    if ibge is None:
        return None
    tipo_orgao = {"prefeito": "prefeitura", "vice": "prefeitura", "vereador": "camara"}.get(c["papel"])
    candidatos_orgao = orgaos.get((ibge, tipo_orgao), []) if tipo_orgao else []
    cnpj = candidatos_orgao[0] if len(candidatos_orgao) == 1 else None
    return cnpj, None if cnpj else ibge, None


def carregar(con: db.Conexao, instancia: str, candidatos: dict[str, dict], links: list[dict],
             eleicao: Eleicao = MUNICIPAL_2024) -> dict[str, int]:
    """Grava as pessoas dos papéis da instância e os links que cabem em porta. Rodar de novo não duplica (fonte + SQ_CANDIDATO).

    Na eleição municipal a pessoa fica no órgão ou na cidade. Na geral ela fica no estado (pessoa.uf = SG_UE, que é a
    UF, ou BR no presidente e no vice), sem órgão e sem cidade."""
    papeis = papeis_da_instancia(instancia)
    agora = db.agora_iso()
    municipal = eleicao.tipo == "municipal"
    mapa = mapa_sg_ue(con, candidatos) if municipal else {}
    orgaos = _orgaos_por_cidade(con) if municipal else {}
    base_legal = BASE_LEGAL_VENDA if instancia == "venda" else None
    contagem: Counter = Counter()
    if municipal:
        contagem["ues_sem_cidade"] = len({c["sg_ue"] for c in candidatos.values() if c["sg_ue"] not in mapa})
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
            if municipal:
                lugar = _lugar_municipal(c, mapa, orgaos)
                if lugar is None:
                    contagem["sem_cidade"] += 1
                    continue
            elif eleicao.tem(c["sg_ue"]):
                lugar = (None, None, c["sg_ue"])
            else:
                contagem["sem_estado"] += 1
                continue
            con.execute(
                "INSERT INTO pessoa (cnpj_orgao, ibge, uf, nome, cargo, papel_publico, fonte, id_fonte, url_fonte, base_legal, lido_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET cnpj_orgao = excluded.cnpj_orgao, "
                "ibge = excluded.ibge, uf = excluded.uf, nome = excluded.nome, cargo = excluded.cargo, "
                "papel_publico = excluded.papel_publico, url_fonte = excluded.url_fonte, base_legal = excluded.base_legal, "
                "lido_em = excluded.lido_em",
                (*lugar, c["nome"], c["cargo"], c["papel"], eleicao.fonte, c["sq"], eleicao.url_dataset, base_legal, agora),
            )
            ids[c["sq"]] = con.execute(
                "SELECT id FROM pessoa WHERE fonte = %s AND id_fonte = %s", (eleicao.fonte, c["sq"])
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
                    "INSERT INTO forma_de_contato (pessoa_id, canal, endereco, origem, fonte_url, lido_em) VALUES (%s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (pessoa_id, canal, endereco) WHERE pessoa_id IS NOT NULL DO UPDATE SET "
                    "fonte_url = excluded.fonte_url, lido_em = excluded.lido_em",
                    (pessoa_id, link["canal"], link["endereco"], eleicao.fonte, link["url"], agora),
                )
                contagem[f"porta_{link['canal']}"] += 1
        comum.gravar_marca(con, eleicao.fonte, comum.hoje())
        comum.gravar_contagem(con, f"{eleicao.fonte}.candidatos_lidos", len(candidatos))
        comum.gravar_contagem(con, f"{eleicao.fonte}.links_lidos", len(links))
    return dict(contagem)


def carregar_uf(con: db.Conexao, instancia: str, pasta: Path, uf: str) -> dict[str, int]:
    """Lê e grava todas as eleições da UF. As contagens saem com o nome da fonte na frente (tse_2022.pessoa_senador)."""
    if not eleicoes_da_uf(uf):
        raise ValueError(f"o TSE nao tem eleicao na UF {uf!r}")
    resultado: dict[str, int] = {}
    for eleicao in eleicoes_da_uf(uf):
        contagem = carregar(con, instancia, ler_candidatos(pasta, uf, eleicao), ler_links(pasta, uf, eleicao), eleicao)
        resultado.update({f"{eleicao.fonte}.{chave}": valor for chave, valor in contagem.items()})
    return resultado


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
    for eleicao in eleicoes_da_uf(args.uf):
        candidatos, links = ler_candidatos(pasta, args.uf, eleicao), ler_links(pasta, args.uf, eleicao)
        print(f"{eleicao.fonte} {args.uf}: {len(candidatos)} candidatos, {len(links)} links, {contar_links(links)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
