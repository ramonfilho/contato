"""Refaz contato/centros_do_sentido.json, os três vetores médios que a nota de sentido desconta (24/12/2026).

Para que serve: todo vetor do modelo tem uma parte grande que é igual em qualquer texto, e o que separa um assunto do outro é pouco. Sem descontar essa
parte, a compra de texto genérico fica alta para qualquer pedido, e a cada compra que entra na base a certa perde lugar.
Entrada: --compras, o arquivo JSON com as compras da base (o que a operação leitura.pagina devolve, conjunto compras), e o modelo da função
carga-mapa-compras-sentido no Mac (o cache do Hugging Face, na revisão de carga_mapa/sentido/sentido.py). Os pedidos são as paráfrases que já estão em
scripts/gabarito_do_sinal_da_base_de_leitura.py. Nenhum pedido de prova cega entra aqui.
O que acontece: a média dos vetores dos pedidos, a média do primeiro vetor das compras e a média do segundo.
Saída: contato/centros_do_sentido.json, sem texto de pedido nem de compra.
Quando rodar de novo: quando mudar o modelo ou a regra do texto sem padrão. A média quase não muda com a base: a das 246 compras de 23/12/2026 e a das 704
de 24/12/2026 têm cosseno 0,9993.

Uso: python3 scripts/centros_do_sentido.py --compras compras.json        (um Python com torch e transformers)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts"), str(RAIZ / "carga_mapa" / "sentido")]

import gabarito_do_sinal_da_base_de_leitura as sinal  # noqa: E402

from contato import vetor_de_sentido as vs  # noqa: E402
from contato.objeto_da_compra import sem_texto_padrao  # noqa: E402

CACHE = Path.home() / ".cache/huggingface/hub/models--intfloat--multilingual-e5-base/snapshots"


def pedidos() -> list[str]:
    listas = (sinal.PROVA_COMPROU_SEM_TRANSCON_E_FUNEC, sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC, sinal.GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC,
              sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC)
    return [*sinal.PARAFRASES_DA_CALIBRACAO.values(), *(c["parafrase"] for lista in listas for c in lista)]


def media(vetores: list[list[float]]) -> str:
    return base64.b64encode(struct.pack(f"<{vs.DIMENSOES}f", *(sum(coluna) / len(vetores) for coluna in zip(*vetores, strict=True)))).decode("ascii")


def main() -> None:
    uso = argparse.ArgumentParser()
    uso.add_argument("--compras", type=Path, required=True)
    uso.add_argument("--cnpj", default=sinal.CNPJ_MUNICIPIO, help="só as compras deste órgão entram na média")
    uso.add_argument("--saida", type=Path, default=vs.CENTROS)
    a = uso.parse_args()
    import sentido                       # noqa: PLC0415 - o torch só entra aqui
    pasta = CACHE / sentido.REVISAO
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    sentido.PASTA_DO_MODELO = str(pasta)
    objetos = [c["objeto"] for c in json.loads(a.compras.read_text(encoding="utf-8")) if c["cnpj_orgao"] == a.cnpj and (c["objeto"] or "").strip()]
    do_pedido = sentido.vetores(pedidos(), vs.TIPO_PEDIDO)
    da_compra = sentido.vetores(objetos, vs.TIPO_COMPRA)
    sem_padrao = sentido.vetores([sem_texto_padrao(o) for o in objetos], vs.TIPO_COMPRA)
    a.saida.write_text(json.dumps({
        "modelo": vs.MODELO, "dimensoes": vs.DIMENSOES, "regra_sem_padrao": vs.REGRA_SEM_PADRAO, "feito_em": time.strftime("%Y-%m-%d"),
        "pedidos": len(do_pedido), "compras": len(da_compra),
        "pedido": media(do_pedido), "compra": media(da_compra), "compra_sem_padrao": media(sem_padrao)}, indent=1) + "\n", encoding="utf-8")
    print(f"{a.saida}: {len(do_pedido)} pedidos e {len(da_compra)} compras")


if __name__ == "__main__":
    main()
