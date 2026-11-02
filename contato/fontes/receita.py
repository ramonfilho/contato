"""Os órgãos públicos da Receita (CNAE 8411-6/00, administração pública em geral) com telefone e e-mail (método, seção 4 e 6).

Entrada: os zips mensais do cadastro de CNPJ (dados abertos da Receita), Estabelecimentos0..9, Empresas0..9 e Municipios.
O servidor aceita uma conexão por vez, então o download é sequencial e retoma de onde parou. O link público do
conjunto de dados traz o identificador de compartilhamento, que fica fora do repositório: a variável de ambiente
CONTATO_RECEITA_COMPARTILHAMENTO (https://dados.gov.br/dados/conjuntos-dados/cadastro-nacional-da-pessoa-juridica---cnpj).

Processamento, em três passos:
1- filtrar: lê cada Estabelecimentos<n>.zip em fluxo, sem extrair, e guarda só os estabelecimentos ativos da UF no CNAE alvo
   (é o filtra_estab.py de dados/sistemas/cnpj, virado função com teste).
2- razão social: lê os Empresas<n>.zip em fluxo e guarda a razão e a natureza jurídica dos CNPJ básicos que sobraram.
3- carregar: cada estabelecimento vira uma linha de orgao (com o tipo deduzido da razão), e o telefone 1, o telefone 2 e o
   e-mail viram portas de equipe (setor institucional, origem receita).

    python -m contato.fontes.receita baixar --mes 2026-10 --pasta-dados <pasta>
    python -m contato.fontes.receita filtrar --uf MG --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import zipfile
from base64 import b64encode
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from contato import db, nao_contatar
from contato.fontes import comum

URL_BASE = "https://arquivos.receitafederal.gov.br/public.php/webdav/Dados/Cadastros/CNPJ/{mes}/{nome}.zip"
VARIAVEL_COMPARTILHAMENTO = "CONTATO_RECEITA_COMPARTILHAMENTO"
URL_DATASET = "https://dados.gov.br/dados/conjuntos-dados/cadastro-nacional-da-pessoa-juridica---cnpj"
CNAE_ORGAO = "8411600"
PARTES = range(10)
COLUNAS = [
    "cnpj_basico", "ordem", "dv", "matriz", "fantasia", "situacao", "data_sit", "motivo", "cidade_ext", "pais",
    "data_inicio", "cnae_principal", "cnae_sec", "tipo_logr", "logr", "numero", "compl", "bairro", "cep", "uf",
    "municipio", "ddd1", "tel1", "ddd2", "tel2", "ddd_fax", "fax", "email", "sit_esp", "data_sit_esp",
]
SITUACAO_ATIVA = ("02", "2")
PADRAO_EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
NATUREZA_AUTARQUIA = ("1112", "1120")
NATUREZA_MUNICIPIO = "1244"
NATUREZA_CAMARA = "1066"
# Municípios que a tabela de municípios da Receita escreve diferente do IBGE (achados na carga de 28/10/2026, 10 estabelecimentos).
ALIAS_MUNICIPIO = {"AMPARO DA SERRA": "AMPARO DO SERRA", "BRASOPOLIS": "BRAZOPOLIS"}
csv.field_size_limit(10**7)


def cabecalho_autorizacao() -> dict[str, str]:
    """Basic com o identificador de compartilhamento como usuário e senha vazia. O valor nunca é impresso."""
    token = os.environ.get(VARIAVEL_COMPARTILHAMENTO, "")
    if not token:
        raise RuntimeError(f"defina {VARIAVEL_COMPARTILHAMENTO} com o identificador do link publico do cadastro de CNPJ")
    return {"Authorization": "Basic " + b64encode(f"{token}:".encode()).decode()}


def nomes_dos_zips() -> list[str]:
    return [f"Estabelecimentos{n}" for n in PARTES] + [f"Empresas{n}" for n in PARTES] + ["Municipios"]


def baixar(mes: str, pasta: Path) -> list[str]:
    """Baixa um zip de cada vez e devolve os nomes. Se a conexão cai, rode de novo: o arquivo parcial é retomado."""
    cabecalhos = cabecalho_autorizacao()
    feitos = []
    for nome in nomes_dos_zips():
        comum.baixar(URL_BASE.format(mes=mes, nome=nome), pasta / "receita" / f"{nome}.zip", cabecalhos=cabecalhos)
        feitos.append(nome)
    return feitos


def _primeiro_csv(z: zipfile.ZipFile) -> str:
    nomes = [n for n in z.namelist() if not n.endswith("/")]
    if not nomes:
        raise ValueError("zip vazio")
    return nomes[0]


def filtrar_estabelecimentos(zip_path: Path, uf: str, saida_csv: Path, cnaes: Iterable[str] = (CNAE_ORGAO,)) -> dict:
    """Lê um Estabelecimentos<n>.zip em fluxo e grava os ativos da UF nos CNAE alvo (30 colunas, ';', utf-8).

    Só as linhas que têm o texto ;"UF"; passam pelo leitor de CSV, o que corta quase todo o tempo. Devolve as contagens."""
    alvo = set(cnaes)
    marca = f';"{uf}";'.encode("latin-1")
    total = na_uf = ativas = alvo_n = erros = 0
    saida_csv.parent.mkdir(parents=True, exist_ok=True)
    # Grava num arquivo .parcial e só dá o nome final no fim: se o filtro cair no meio (zip truncado, Ctrl-C),
    # o CSV final não existe e o preparar refaz esta parte, em vez de pular uma parte pela metade.
    parcial = saida_csv.with_name(saida_csv.name + ".parcial")
    with zipfile.ZipFile(zip_path) as z, z.open(_primeiro_csv(z)) as bruto, open(parcial, "w", newline="", encoding="utf-8") as fo:
        escritor = csv.writer(fo, delimiter=";")
        escritor.writerow(COLUNAS)
        for linha in io.BufferedReader(bruto, 1 << 20):
            total += 1
            if marca not in linha:
                continue
            campos = next(csv.reader([linha.decode("latin-1")], delimiter=";", quotechar='"'), [])
            if len(campos) != len(COLUNAS):
                erros += 1
                continue
            if campos[19] != uf:
                continue
            na_uf += 1
            if campos[5] not in SITUACAO_ATIVA:
                continue
            ativas += 1
            if campos[11] in alvo:
                alvo_n += 1
                escritor.writerow(campos)
    parcial.replace(saida_csv)
    return {"linhas": total, "uf": na_uf, "uf_ativas": ativas, "alvo": alvo_n, "linhas_com_erro": erros}


def _csv_do_zip(zip_path: Path) -> Iterator[list[str]]:
    with zipfile.ZipFile(zip_path) as z, z.open(_primeiro_csv(z)) as f:
        yield from csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";", quotechar='"')


def ler_municipios_receita(zip_path: Path) -> dict[str, str]:
    """O código de município da Receita (que não é o do IBGE) para o nome em maiúsculas."""
    return {linha[0]: linha[1] for linha in _csv_do_zip(zip_path) if len(linha) >= 2}


def filtrar_empresas(zip_path: Path, basicos: set[str]) -> dict[str, tuple[str, str]]:
    """{cnpj_basico: (razao_social, natureza_juridica)} só dos CNPJ básicos pedidos."""
    achados = {}
    for linha in _csv_do_zip(zip_path):
        if len(linha) >= 3 and linha[0] in basicos:
            achados[linha[0]] = (linha[1].strip(), linha[2].strip())
    return achados


def classificar_tipo(razao: str, natureza: str = "", cnpj: str = "", prefeituras: Iterable[str] = ()) -> str:
    """O tipo do órgão (lista fechada de orgao.tipo) pela razão social e pela natureza jurídica da Receita."""
    r = comum.sem_acento(razao)
    prefeituras = prefeituras if isinstance(prefeituras, (set, frozenset)) else set(prefeituras)
    if prefeituras:
        # Com o Siconfi na mão, prefeitura é o CNPJ dele (a matriz). A filial e o fundo que repetem "Município de X" não são.
        if cnpj in prefeituras:
            return "prefeitura"
    elif natureza == NATUREZA_MUNICIPIO and r.startswith(("MUNICIPIO DE", "PREFEITURA MUNICIPAL")):
        return "prefeitura"
    if "CONSORCIO" in r:
        return "consorcio"
    if natureza == NATUREZA_CAMARA or r.startswith(("CAMARA MUNICIPAL", "CAMARA DE VEREADORES")):
        return "camara"
    if "FUNDO" in r and "SAUDE" in r:
        return "fundo_saude"
    if "FUNDO" in r and any(p in r for p in ("ASSISTENCIA", "ACAO SOCIAL", "DESENVOLVIMENTO SOCIAL", "CRIANCA")):
        return "fundo_assistencia"
    if "PREVIDENCIA" in r or re.search(r"\bRPPS\b", r):
        return "rpps"
    if re.search(r"\bSAAE\b|SERVICO AUTONOMO (DE )?(AGUA|SANEAMENTO)|AGUA E ESGOTO", r):
        return "saae"
    if natureza in NATUREZA_AUTARQUIA or "AUTARQUIA" in r:
        return "autarquia"
    return "outro"


def telefone_da_porta(ddd: str, numero: str) -> str | None:
    """DDD mais número, no formato que o CHECK de porta aceita (10 ou 11 dígitos, sem o 55). None quando não dá."""
    ddd, numero = re.sub(r"\D", "", ddd), re.sub(r"\D", "", numero)
    if len(ddd) > 2 and ddd.startswith("0"):  # a Receita grava 031, 034 (o zero do tronco) e às vezes 0035
        ddd = ddd.lstrip("0")
    if len(ddd) != 2 or not numero or int(ddd) < 11:
        return None
    normal = nao_contatar.normalizar_numero(ddd + numero)
    if len(normal) not in (10, 11) or (len(normal) == 10 and normal[2] in "6789"):
        return None
    return normal


def email_da_porta(texto: str) -> str | None:
    e = texto.strip().lower()
    return e if PADRAO_EMAIL.match(e) else None


def montar_orgaos(
    estabelecimentos: Iterable[dict],
    empresas: dict[str, tuple[str, str]],
    cidades_receita: dict[str, str],
    ibge_por_nome: dict[str, str],
    prefeituras: dict[str, str],
) -> tuple[list[dict], Counter]:
    """Junta estabelecimento, razão social e município. `prefeituras` é {ibge: cnpj} do Siconfi, e toda prefeitura dele entra,
    mesmo a que a Receita não trouxe no CNAE alvo (com a razão 'Municipio de X' e sem porta). O segundo valor são as contagens
    do que foi lido e do que foi recusado (telefone_invalido, email_invalido), para o aceite comparar com a fonte."""
    cnpjs_prefeitura = frozenset(prefeituras.values())
    orgaos: dict[str, dict] = {}
    descartes: Counter = Counter()
    for e in estabelecimentos:
        cnpj = e["cnpj_basico"] + e["ordem"] + e["dv"]
        cidade = comum.sem_acento(cidades_receita.get(e["municipio"], ""))
        ibge = ibge_por_nome.get(ALIAS_MUNICIPIO.get(cidade, cidade))
        if ibge is None:
            descartes["municipio_sem_ibge"] += 1
            continue
        razao, natureza = empresas.get(e["cnpj_basico"], (e["fantasia"].strip(), ""))
        if not razao:
            descartes["sem_razao"] += 1
            razao = f"CNPJ {cnpj}"
        portas = []
        eh_prefeitura = cnpj in cnpjs_prefeitura
        if eh_prefeitura and e["ddd1"].strip() and e["tel1"].strip():
            descartes["lido_prefeitura_telefone"] += 1
        if eh_prefeitura and e["email"].strip():
            descartes["lido_prefeitura_email"] += 1
        for ddd, tel in ((e["ddd1"], e["tel1"]), (e["ddd2"], e["tel2"])):
            numero = telefone_da_porta(ddd, tel) if ddd.strip() and tel.strip() else None
            if numero:
                portas.append(("telefone", numero))
            elif ddd.strip() and tel.strip():
                descartes["telefone_invalido"] += 1
        if e["email"].strip():
            email = email_da_porta(e["email"])
            if email:
                portas.append(("email", email))
            else:
                descartes["email_invalido"] += 1
        orgaos[cnpj] = {"cnpj": cnpj, "ibge": ibge, "razao": razao, "natureza": natureza, "portas": list(dict.fromkeys(portas)),
                        "tipo": classificar_tipo(razao, natureza, cnpj, cnpjs_prefeitura), "fonte": "receita"}
    for ibge, cnpj in prefeituras.items():
        if cnpj not in orgaos:
            descartes["prefeitura_so_no_siconfi"] += 1
            orgaos[cnpj] = {"cnpj": cnpj, "ibge": ibge, "razao": "MUNICIPIO (sem linha no CNAE alvo da Receita)", "natureza": NATUREZA_MUNICIPIO,
                            "portas": [], "tipo": "prefeitura", "fonte": "siconfi"}
    return sorted(orgaos.values(), key=lambda o: o["cnpj"]), descartes


def carregar(con: sqlite3.Connection, orgaos: list[dict], mes: str) -> dict[str, int]:
    """Grava orgao e as portas de equipe. Rodar de novo atualiza razão e tipo, e deixa site, portal, ordem e estado da porta como estão."""
    agora = db.agora_iso()
    contagem: Counter = Counter()
    with db.escrever(con):
        for o in orgaos:
            fonte = f"receita_{mes}" if o["fonte"] == "receita" else o["fonte"]
            con.execute(
                "INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (cnpj) DO UPDATE SET ibge = excluded.ibge, tipo = excluded.tipo, razao = excluded.razao, "
                "fonte = excluded.fonte, atualizado_em = excluded.atualizado_em",
                (o["cnpj"], o["ibge"], o["tipo"], o["razao"], fonte, agora),
            )
            contagem[f"orgao_{o['tipo']}"] += 1
            for canal, endereco in o["portas"]:
                con.execute(
                    "INSERT INTO porta (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) "
                    "VALUES (?, ?, ?, 'institucional', 'receita', ?, ?) "
                    "ON CONFLICT (cnpj_orgao, canal, endereco) WHERE cnpj_orgao IS NOT NULL DO UPDATE SET "
                    "fonte_url = excluded.fonte_url, lido_em = excluded.lido_em",
                    (o["cnpj"], canal, endereco, URL_DATASET, agora),
                )
                contagem[f"porta_{canal}"] += 1
        comum.gravar_marca(con, "receita", mes)
        comum.gravar_contagem(con, "receita.orgaos_lidos", len(orgaos))
    return dict(contagem)


def ler_filtrados(pasta: Path, uf: str) -> Iterator[dict]:
    for n in PARTES:
        arquivo = pasta / "receita" / "filtrado" / f"estab{n}_{uf}_alvo.csv"
        with open(arquivo, encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f, delimiter=";")


def preparar(pasta: Path, uf: str) -> dict:
    """Passos 1 e 2: filtra os dez Estabelecimentos e as dez Empresas da pasta. Devolve as contagens e grava um resumo em JSON."""
    saida = pasta / "receita" / "filtrado"
    arquivo_resumo = saida / f"resumo_{uf}.json"
    # A parte já filtrada numa rodada anterior é pulada, e a contagem dela continua no resumo daquela rodada.
    resumo: dict = json.loads(arquivo_resumo.read_text(encoding="utf-8")) if arquivo_resumo.exists() else {}
    resumo.setdefault("estabelecimentos", {})
    for n in PARTES:
        csv_n = saida / f"estab{n}_{uf}_alvo.csv"
        if not csv_n.exists():
            resumo["estabelecimentos"][n] = filtrar_estabelecimentos(pasta / "receita" / f"Estabelecimentos{n}.zip", uf, csv_n)
    basicos = {e["cnpj_basico"] for e in ler_filtrados(pasta, uf)}
    empresas: dict[str, tuple[str, str]] = {}
    destino = saida / f"empresas_{uf}.csv"
    if not destino.exists():
        for n in PARTES:
            empresas.update(filtrar_empresas(pasta / "receita" / f"Empresas{n}.zip", basicos))
        parcial = destino.with_name(destino.name + ".parcial")
        with open(parcial, "w", newline="", encoding="utf-8") as fo:
            escritor = csv.writer(fo, delimiter=";")
            escritor.writerows((b, r, nat) for b, (r, nat) in sorted(empresas.items()))
        parcial.replace(destino)
    resumo["cnpj_basicos"] = len(basicos)
    arquivo_resumo.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
    return resumo


def ler_empresas_filtradas(pasta: Path, uf: str) -> dict[str, tuple[str, str]]:
    with open(pasta / "receita" / "filtrado" / f"empresas_{uf}.csv", encoding="utf-8", newline="") as f:
        return {linha[0]: (linha[1], linha[2]) for linha in csv.reader(f, delimiter=";")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.receita")
    parser.add_argument("comando", choices=("baixar", "filtrar"))
    parser.add_argument("--uf", default="MG")
    parser.add_argument("--mes", default="2026-10")
    parser.add_argument("--pasta-dados", default=None)
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    if args.comando == "baixar":
        print("baixados:", ", ".join(baixar(args.mes, pasta)))
    else:
        print(json.dumps(preparar(pasta, args.uf), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
