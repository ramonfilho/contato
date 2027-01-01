"""A chegada diária dos preços de compras concluídas ao banco do sistema de compras (27/12/2026).

    python -m contato.jobs.chegada_dos_precos --instancia venda --funcao carga-mapa-compras-banco       a rodada das 21:00, depois da carga das fontes fechadas

Para que serve: a pesquisa de preços só acha a compra que está na base, e a base precisa receber sozinha os contratos e os resultados novos. É o mesmo programa da primeira carga
(contato/envio_dos_precos.py), que só manda o preço novo ou mudado.
Quem chama: o fluxo das fontes fechadas (carga_mapa/fluxos/carga_tce_mg.yaml.tftpl), no mesmo contêiner, depois da carga que já existia. Nenhuma peça nova na nuvem.
Entrada: o pacote mais novo do Tribunal de Contas que o Mac já manda ao S3 (bruto/tce_mg/dt=AAAA-MM-DD/), os três últimos meses do Portal, no repositório de dados abertos do governo, e a
memória do que já foi mandado (bruto/precos_de_compras/memoria.db, no mesmo balde).
O que acontece: o pacote do Tribunal que já entrou inteiro e o arquivo do Portal com o mesmo tamanho não são lidos de novo, e por isso quase todo dia a rodada acaba em segundos. O que é novo
vai em lotes à função do banco. No fim, o mesmo repositório traz as compras por item do Catálogo Federal (contato/jobs/chegada_das_compras_por_item.py), com que o Novo pedido escolhe o item. A memória volta ao S3 também quando algo falha no meio, e a rodada seguinte continua dali. Sem memória nenhuma, os dois últimos anos vão de novo, e a gravação
pela chave não repete nada.
Saída: uma linha de JSON com os lidos, os novos e os lotes de cada fonte. A falha de uma fonte não para a outra, e no fim qualquer falha termina com o código 1, que vira e-mail pela regra
tarefa_parou_com_erro (carga_mapa/terraform/alerta.tf), a mesma das outras cargas. A rodada que não aconteceu sai no e-mail da conferência diária (contato/agendados.py).
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import envio_dos_precos as envio
from contato import fonte_fechada, precos_do_portal
from contato.jobs import base, chegada_das_compras_por_item
from contato.jobs.carga_fonte_fechada import cliente_s3, hoje

NOME = "chegada_dos_precos"
MEMORIA = "bruto/precos_de_compras/memoria.db"
PRAZO_DOS_ITENS_S = 1800        # depois dele nenhum outro mês das compras por item começa. O teto do comando é de 1 hora, e o que faltar entra na rodada seguinte


def _traz_a_memoria(s3: Any, balde: str, aqui: Path) -> envio.Memoria:
    if s3.list_objects_v2(Bucket=balde, Prefix=MEMORIA).get("KeyCount"):
        s3.download_file(balde, MEMORIA, str(aqui))
    return envio.Memoria(aqui)


def do_tribunal(s3: Any, balde: str, pasta: Path, memoria: envio.Memoria, anos: list[int]) -> tuple[Any, dict[str, str]]:
    """Os preços do pacote mais novo e a marca dele. Nada quando ele já entrou inteiro."""
    downloads, _ = fonte_fechada.downloads_completos(s3, balde, fonte_fechada.fonte("tce_mg"))
    if not downloads or memoria.marcas().get("tce_mg") == str(downloads[0].dia):
        return (), {}
    raiz = str(downloads[0].origem).removeprefix(f"s3://{balde}/").rstrip("/")
    for ano in anos:
        for tipo in ("contrato", "orgao"):
            nome = f"SICOM.{ano}.todos_municipios.{tipo}.zip"
            if s3.list_objects_v2(Bucket=balde, Prefix=f"{raiz}/{nome}").get("KeyCount"):       # em janeiro o ano novo ainda não tem arquivo
                s3.download_file(balde, f"{raiz}/{nome}", str(pasta / nome))
    tem = [a for a in anos if (pasta / f"SICOM.{a}.todos_municipios.contrato.zip").exists()]
    return envio.das_fontes(pasta, tem, None, ()), {"tce_mg": str(downloads[0].dia)}


def do_portal(pasta: Path, memoria: envio.Memoria, meses: tuple[str, str]) -> tuple[Any, dict[str, str]]:
    """Os preços dos meses que o governo refez, e o tamanho de cada arquivo, que é a marca dele."""
    ja_lidos = {nome: int(marca) for nome, marca in memoria.marcas().items() if nome.endswith(".csv.zip")}
    mudaram = precos_do_portal.baixar(pasta, *meses, ja_lidos=ja_lidos)
    return envio.das_fontes(None, (), pasta, mudaram), {a.name: str(a.stat().st_size) for a in pasta.glob("*.csv.zip")}


def rodada(s3: Any, balde: str, pedir: Callable[[str, dict], Any]) -> dict[str, dict[str, Any]]:
    """Uma fonte por vez. Devolve a conta de cada uma, com `parou` dizendo o que falhou."""
    dia, contas = hoje(), {}
    with tempfile.TemporaryDirectory() as t:
        memoria = _traz_a_memoria(s3, balde, Path(t) / "memoria.db")
        fontes = {"tribunal": lambda pasta: do_tribunal(s3, balde, pasta, memoria, [dia.year - 1, dia.year]), "portal": lambda pasta: do_portal(pasta, memoria, envio.meses_do_dia(dia))}
        for nome, trazer in fontes.items():
            pasta = Path(t) / nome
            pasta.mkdir()
            conta: dict[str, Any] = {"lidos": 0, "novos": 0, "lotes": 0, "parou": None}
            try:
                precos, marcas = trazer(pasta)
                if marcas or memoria.falta_contar():
                    conta = envio.enviar(pedir, memoria, precos)
                if not conta["parou"]:
                    memoria.marcar(marcas)
            except Exception as erro:  # noqa: BLE001  (a outra fonte roda, e a falha sai no fim com o código 1)
                conta["parou"] = f"{type(erro).__name__}: {erro}"[:300]
            contas[nome] = conta | {"mudou": bool(conta["novos"] or conta.get("lidos"))}
        memoria.con.close()
        if any(c["mudou"] for c in contas.values()):
            s3.put_object(Bucket=balde, Key=MEMORIA, Body=(Path(t) / "memoria.db").read_bytes())
    return contas


def das_compras_por_item(pedir: Callable[[str, dict], Any]) -> dict[str, Any]:
    """Os meses das compras por item que mudaram ou que nunca entraram, com a mesma conta das outras fontes. Um lote aqui é um mês."""
    try:
        meses = chegada_das_compras_por_item.rodada(pedir, None, hoje().strftime("%Y-%m"), time.monotonic() + PRAZO_DOS_ITENS_S)
    except Exception as erro:  # noqa: BLE001  (os preços já entraram, e a falha sai no fim com o código 1)
        return {"lidos": 0, "novos": 0, "lotes": 0, "parou": f"{type(erro).__name__}: {erro}"[:300], "mudou": False}
    textos = sum(m["textos"] for m in meses)
    return {"lidos": textos, "novos": textos, "lotes": len(meses), "parou": None, "mudou": bool(meses)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--balde", default=os.environ.get("CARGA_BALDE", ""), help="o balde dos downloads (o padrao e a variavel CARGA_BALDE)")
    parser.add_argument("--funcao", required=True, help="a funcao do banco do sistema de compras")
    pedido, resto = parser.parse_known_args(argv)
    if not pedido.balde:
        parser.error("falta o balde: --balde ou a variavel CARGA_BALDE")

    def corpo(cfg: Any, _con: Any) -> int:
        pedir = envio.pela_funcao(pedido.funcao)
        contas = rodada(cliente_s3(), pedido.balde, pedir)
        contas["compras por item"] = das_compras_por_item(pedir)
        print(f"[{NOME}] {cfg.instancia}: {json.dumps(contas, ensure_ascii=False, sort_keys=True)}", flush=True)
        if falhas := [f"{nome} ({conta['parou']})" for nome, conta in contas.items() if conta["parou"]]:
            raise RuntimeError("a chegada dos preços falhou em " + ", ".join(falhas))
        novos = sum(c["novos"] for c in contas.values())
        return base.Itens(novos, lidas=sum(c["lidos"] for c in contas.values()), gravadas=novos)

    return base.executar(NOME, corpo, resto, descricao="a chegada diária dos preços das compras concluídas ao banco do sistema de compras (--balde, --funcao)")


if __name__ == "__main__":
    raise SystemExit(main())
