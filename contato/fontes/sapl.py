"""Os vereadores da legislatura 2025-2028 que a câmara publica pela API do SAPL (método, seção 4 e 6).

O SAPL (Sistema de Apoio ao Processo Legislativo, software livre das câmaras) responde em sapl.<cidade>.<uf>.leg.br/api/.
Em 17/10/2026 a sondagem das 853 câmaras de Minas achou 215 endereços no ar, 169 com a legislatura cadastrada e 1.875 vereadores.

Entrada: o nome de cada município (o endereço é o nome sem acento, minúsculo e sem espaço).
Processamento: por câmara, três GET (a legislatura que começa em 2025-01-01, os mandatos dela e os parlamentares), e uma linha por
vereador com nome parlamentar, telefone, celular e e-mail. O resultado de cada câmara fica em sapl/resultado.json, e uma segunda
rodada só chama as câmaras que faltam.
Saída: a carga grava a pessoa e as portas (e-mail e telefone) no banco. Quando o nome parlamentar casa, sem sobra, com um
vereador eleito do TSE da mesma cidade, as portas vão para a pessoa do TSE e nenhuma linha duplicada nasce.

    python -m contato.fontes.sapl coletar --uf MG --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from contato import db
from contato.fontes import comum, tse
from contato.fontes.receita import email_da_porta, telefone_da_porta

FONTE = "sapl"
ANO_LEGISLATURA = "2025"  # a legislatura 2025-2028 começa em 2025-01-01 ou 2025-01-02, conforme a câmara cadastrou
CAMPOS_CSV = ["slug", "id", "nome_parlamentar", "telefone", "celular", "email"]
BASE_LEGAL_VENDA = tse.BASE_LEGAL_VENDA


def slug_da_cidade(nome: str) -> str:
    """aguasformosas para 'Águas Formosas': o nome sem acento, minúsculo e só com letras e dígitos."""
    return re.sub(r"[^a-z0-9]", "", comum.sem_acento(nome).lower())


def base_url(slug: str, uf: str) -> str:
    return f"https://sapl.{slug}.{uf.lower()}.leg.br/api/parlamentares"


def _get(url: str, timeout: float = 12.0) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": comum.USER_AGENT, "Accept": "application/json", **comum.SEM_COMPRESSAO})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        corpo = resposta.read()
    if corpo[:2] == b"\x1f\x8b":
        corpo = gzip.decompress(corpo)
    return json.loads(corpo.decode("utf-8"))


def _paginas(url: str, buscar: Callable[[str], dict] = _get) -> list[dict]:
    itens: list[dict] = []
    while url:
        dados = buscar(url)
        itens.extend(dados.get("results", []))
        url = (dados.get("pagination", {}).get("links", {}) or {}).get("next")
    return itens


def coletar_camara(slug: str, uf: str, buscar: Callable[[str], dict] = _get) -> dict:
    """{'status': 'ok'|'sem_legislatura'|'fora_do_ar', 'vereadores': [...]} de uma câmara."""
    base = base_url(slug, uf)
    try:
        legislaturas = _paginas(f"{base}/legislatura/?page_size=50", buscar)
        atual = next((x for x in legislaturas if (x.get("data_inicio") or "").startswith(ANO_LEGISLATURA)), None)
        if atual is None:
            return {"status": "sem_legislatura", "vereadores": []}
        mandatos = _paginas(f"{base}/mandato/?legislatura={atual['id']}&page_size=100", buscar)
        ids = {m["parlamentar"] for m in mandatos}
        parlamentares = _paginas(f"{base}/parlamentar/?page_size=100", buscar)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
        return {"status": "fora_do_ar", "vereadores": []}
    vereadores = [
        {"slug": slug, "id": p["id"], "nome_parlamentar": (p.get("nome_parlamentar") or "").strip(),
         "telefone": (p.get("telefone") or "").strip(), "celular": (p.get("telefone_celular") or "").strip(),
         "email": (p.get("email") or "").strip()}
        for p in parlamentares
        if p["id"] in ids
    ]
    return {"status": "ok", "vereadores": vereadores}


def coletar(slugs: list[str], uf: str, pasta: Path, *, limite_s: float = 500.0, trabalhadores: int = 24) -> dict:
    """Chama as câmaras que ainda não estão em sapl/resultado.json, até o limite de tempo, e grava o resultado e o CSV."""
    destino = pasta / "sapl" / "resultado.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    resultado = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {}
    falta = [s for s in slugs if s not in resultado]
    fim = time.monotonic() + limite_s
    with ThreadPoolExecutor(max_workers=trabalhadores) as pool:
        for slug, r in zip(falta, pool.map(lambda s: coletar_camara(s, uf) if time.monotonic() < fim else None, falta)):
            if r is not None:
                resultado[slug] = r
    destino.write_text(json.dumps(resultado, ensure_ascii=False), encoding="utf-8")
    linhas = [v for r in resultado.values() for v in r["vereadores"]]
    with open(pasta / "sapl" / f"vereadores_{uf}.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS_CSV, delimiter=",")
        escritor.writeheader()
        escritor.writerows(linhas)
    return {"camaras": len(slugs), "ja_chamadas": len(resultado), "faltam": len([s for s in slugs if s not in resultado]),
            "estados": dict(Counter(r["status"] for r in resultado.values())), "vereadores": len(linhas)}


def ler_csv(caminho: Path) -> list[dict]:
    with open(caminho, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _ddd_da_cidade(con: db.Conexao, ibge: str) -> str | None:
    """O DDD da cidade, do primeiro telefone da prefeitura (o SAPL publica telefone de vereador muitas vezes sem DDD)."""
    linha = con.execute(
        "SELECT p.endereco FROM forma_de_contato p JOIN orgao o ON o.cnpj = p.cnpj_orgao "
        "WHERE o.ibge = %s AND o.tipo = 'prefeitura' AND p.canal = 'telefone' ORDER BY p.id LIMIT 1",
        (ibge,),
    ).fetchone()
    return linha[0][:2] if linha else None


def _telefone(texto: str, ddd: str | None) -> str | None:
    digitos = re.sub(r"\D", "", texto)
    if not digitos:
        return None
    if len(digitos) in (8, 9) and ddd:
        digitos = ddd + digitos
    return telefone_da_porta(digitos[:2], digitos[2:]) if len(digitos) >= 10 else None


def _chave_nome(nome: str) -> str:
    return comum.sem_acento(nome)


LOTE_DA_TRANSACAO = 50  # vereadores por transação: perto de 1 s com a trava de escrita, medido a 60 vereadores por segundo


def carregar(con: db.Conexao, instancia: str, vereadores: list[dict], uf: str = "MG") -> dict[str, int]:
    """Grava as portas do SAPL na pessoa do TSE que casa pelo nome (mesma cidade, igualdade exata e sem sobra),
    e cria a pessoa fonte sapl quando não casa. Rodar de novo não duplica."""
    if "vereador" not in tse.papeis_da_instancia(instancia):
        return {"vereador_fora_da_instancia": len(vereadores)}
    agora = db.agora_iso()
    ibge_por_slug = {slug_da_cidade(m["nome"]): m["ibge"] for m in con.execute("SELECT ibge, nome FROM municipio")}
    camaras: dict[str, list[str]] = {}
    for linha in con.execute("SELECT cnpj, ibge FROM orgao WHERE tipo = 'camara' ORDER BY cnpj"):
        camaras.setdefault(linha["ibge"], []).append(linha["cnpj"])
    do_tse: dict[tuple[str, str], list[int]] = {}
    for linha in con.execute(
        "SELECT p.id, p.nome, COALESCE(p.ibge, o.ibge) AS ibge FROM pessoa p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao "
        "WHERE p.fonte = 'tse_2024' AND p.papel_publico = 'vereador'"
    ):
        do_tse.setdefault((linha["ibge"], _chave_nome(linha["nome"])), []).append(linha["id"])
    contagem: Counter = Counter()
    # Uma transação curta por lote, em vez de uma por UF. A transação segura a trava única de escrita do banco
    # (db.escrever), e a da UF inteira a segurava por até 26 s, com os seis contêineres do SAPL em fila: em 09 e
    # 10/12/2026 a função do banco morreu no limite dela esperando, e um contêiner caiu no lock_timeout. Cada linha é
    # gravada por chave (ON CONFLICT), então a carga que para no meio é completada pela rodada seguinte, e a marca e
    # as contagens só são gravadas no fim, depois do último lote.
    for inicio in range(0, len(vereadores), LOTE_DA_TRANSACAO):
        with db.escrever(con):
            for v in vereadores[inicio:inicio + LOTE_DA_TRANSACAO]:
                ibge = ibge_por_slug.get(v["slug"])
                if ibge is None:
                    contagem["slug_sem_cidade"] += 1
                    continue
                contagem["vereadores_lidos"] += 1
                candidatos = do_tse.get((ibge, _chave_nome(v["nome_parlamentar"])), [])
                if len(candidatos) == 1:
                    pessoa_id = candidatos[0]
                    contagem["casados_com_tse"] += 1
                else:
                    cnpj = camaras.get(ibge, [])
                    cnpj = cnpj[0] if len(cnpj) == 1 else None
                    con.execute(
                        "INSERT INTO pessoa (cnpj_orgao, ibge, nome, cargo, papel_publico, fonte, id_fonte, url_fonte, base_legal, lido_em) "
                        "VALUES (%s, %s, %s, 'Vereador', 'vereador', 'sapl', %s, %s, %s, %s) "
                        "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET nome = excluded.nome, "
                        "url_fonte = excluded.url_fonte, lido_em = excluded.lido_em",
                        (cnpj, None if cnpj else ibge, v["nome_parlamentar"], f"{v['slug']}:{v['id']}",
                         f"https://sapl.{v['slug']}.{uf.lower()}.leg.br/parlamentar/{v['id']}",
                         BASE_LEGAL_VENDA if instancia == "venda" else None, agora),
                    )
                    pessoa_id = con.execute(
                        "SELECT id FROM pessoa WHERE fonte = 'sapl' AND id_fonte = %s", (f"{v['slug']}:{v['id']}",)
                    ).fetchone()[0]
                    contagem["pessoa_nova"] += 1
                ddd = _ddd_da_cidade(con, ibge)
                portas = []
                email = email_da_porta(v["email"]) if v["email"] else None
                if email:
                    portas.append(("email", email))
                elif v["email"]:
                    contagem["email_invalido"] += 1
                for campo in ("telefone", "celular"):
                    if v[campo]:
                        numero = _telefone(v[campo], ddd)
                        if numero:
                            portas.append(("telefone", numero))
                        else:
                            contagem["telefone_sem_ddd_ou_invalido"] += 1
                for canal, endereco in dict.fromkeys(portas):
                    con.execute(
                        "INSERT INTO forma_de_contato (pessoa_id, canal, endereco, origem, fonte_url, lido_em) VALUES (%s, %s, %s, 'sapl', %s, %s) "
                        "ON CONFLICT (pessoa_id, canal, endereco) WHERE pessoa_id IS NOT NULL DO UPDATE SET "
                        "fonte_url = excluded.fonte_url, lido_em = excluded.lido_em",
                        (pessoa_id, canal, endereco, f"{base_url(v['slug'], uf)}/parlamentar/{v['id']}/", agora),
                    )
                    contagem[f"porta_{canal}"] += 1
    with db.escrever(con):
        comum.gravar_marca(con, FONTE, comum.hoje())
        comum.gravar_contagem(con, "sapl.vereadores_lidos", contagem["vereadores_lidos"])
        comum.gravar_contagem(con, "sapl.vereadores_casados_com_tse", contagem["casados_com_tse"])
    return dict(contagem)


def nomes_dos_municipios(uf: str, pasta: Path, instancia: str, url: str | None = None) -> list[str]:
    """Os nomes dos municípios da UF, para o coletar montar o endereço de cada câmara. Vêm do IBGE baixado na pasta. Sem
    os arquivos do dia (o IBGE fora do ar, como em 14/12/2026), vêm da tabela municipio do banco, que a última carga do
    IBGE que passou gravou, numa conexão só de leitura. O cadastro de municípios quase nunca muda de um dia para o outro."""
    from contato import config
    from contato.fontes import ibge as fonte_ibge

    try:
        return [m["nome"] for m in fonte_ibge.ler_municipios(uf, pasta)]
    except FileNotFoundError as erro:
        sem_arquivo = erro
    if url is None:
        url = db.url_da_config(config.carregar(instancia))
    con = db.conectar_leitura(instancia, url)
    try:
        nomes = [linha["nome"] for linha in con.execute("SELECT nome FROM municipio WHERE uf = %s ORDER BY ibge", (uf,))]
    finally:
        con.close()
    if not nomes:
        raise FileNotFoundError(f"sem o IBGE do dia na pasta e sem municipio de {uf} no banco") from sem_arquivo
    print(f"sapl: IBGE do dia ausente em {pasta / 'ibge'}, {len(nomes)} municipios de {uf} lidos do banco", file=sys.stderr)
    return nomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.sapl")
    parser.add_argument("comando", choices=("coletar",))
    parser.add_argument("--uf", default="MG")
    parser.add_argument("--pasta-dados", default=None)
    parser.add_argument("--limite-s", type=float, default=500.0)
    parser.add_argument("--instancia", default="venda",
                        help="o banco que da os nomes dos municipios quando o IBGE do dia nao foi baixado")
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    slugs = [slug_da_cidade(nome) for nome in nomes_dos_municipios(args.uf, pasta, args.instancia)]
    print(json.dumps(coletar(slugs, args.uf, pasta, limite_s=args.limite_s), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
