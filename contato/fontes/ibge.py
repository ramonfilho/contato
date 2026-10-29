"""Os municípios: código IBGE, nome, população, região imediata e o CNPJ da prefeitura (método, seção 4 e 6).

Duas fontes públicas, sem chave:
- a API de localidades do IBGE (servicodados.ibge.gov.br) dá o código de 7 dígitos, o nome e a região imediata.
- a API do Siconfi (apidatalake.tesouro.gov.br, rota entes) dá a população do exercício e o CNPJ da prefeitura.

    python -m contato.fontes.ibge baixar --uf MG --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from contato import db
from contato.fontes import comum

URL_LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{codigo}/municipios"
URL_SICONFI = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/entes"
FONTE = "ibge"


def arquivos(pasta: Path) -> tuple[Path, Path]:
    return pasta / "ibge" / "municipios.json", pasta / "ibge" / "siconfi_entes.json"


def baixar(uf: str, pasta: Path) -> None:
    """Grava os dois JSON na pasta de dados. O IBGE só aceita GET, e o Siconfi devolve o Brasil inteiro (uns 900 KB)."""
    localidades, siconfi = arquivos(pasta)
    for url, destino in ((URL_LOCALIDADES.format(codigo=comum.UF_CODIGO[uf]), localidades), (URL_SICONFI, siconfi)):
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.unlink(missing_ok=True)
        comum.baixar(url, destino)


def ler_municipios(uf: str, pasta: Path) -> list[dict]:
    """Junta as duas fontes pelo código IBGE. Levanta ValueError se um município do IBGE não tem linha no Siconfi."""
    localidades, siconfi = arquivos(pasta)
    entes = {
        str(item["cod_ibge"]): item
        for item in json.loads(siconfi.read_text(encoding="utf-8"))["items"]
        if item.get("uf") == uf and item.get("esfera") == "M"
    }
    saida = []
    for item in json.loads(localidades.read_text(encoding="utf-8")):
        ibge = str(item["id"])
        ente = entes.get(ibge)
        if ente is None:
            raise ValueError(f"o municipio {ibge} {item['nome']} do IBGE nao esta no Siconfi")
        regiao = item.get("regiao-imediata") or {}
        saida.append(
            {
                "ibge": ibge,
                "nome": item["nome"],
                "uf": uf,
                "populacao": int(ente["populacao"]) if ente.get("populacao") is not None else None,
                "regiao_imediata": regiao.get("nome"),
                "cnpj_prefeitura": str(ente["cnpj"]).zfill(14) if ente.get("cnpj") else None,
            }
        )
    return sorted(saida, key=lambda m: m["ibge"])


def carregar(con: sqlite3.Connection, municipios: list[dict]) -> int:
    """Grava a linha de cada cidade. Rodar de novo atualiza nome, população e região, e deixa sg_ue_tse, nota e onda como estão."""
    agora = db.agora_iso()
    with db.escrever(con):
        for m in municipios:
            con.execute(
                "INSERT INTO municipio (ibge, nome, uf, populacao, regiao_imediata, atualizado_em) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (ibge) DO UPDATE SET nome = excluded.nome, uf = excluded.uf, populacao = excluded.populacao, "
                "regiao_imediata = excluded.regiao_imediata, atualizado_em = excluded.atualizado_em",
                (m["ibge"], m["nome"], m["uf"], m["populacao"], m["regiao_imediata"], agora),
            )
        comum.gravar_marca(con, FONTE, comum.hoje())
        comum.gravar_contagem(con, "ibge.municipios_lidos", len(municipios))
    return len(municipios)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.ibge")
    parser.add_argument("comando", choices=("baixar",))
    parser.add_argument("--uf", default="MG", choices=sorted(comum.UF_CODIGO))
    parser.add_argument("--pasta-dados", default=None)
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    baixar(args.uf, pasta)
    print(f"ibge: {len(ler_municipios(args.uf, pasta))} municipios de {args.uf} em {pasta / 'ibge'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
